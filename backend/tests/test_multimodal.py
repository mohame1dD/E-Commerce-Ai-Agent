"""Image upload security and image flow through the agent loop (scripted LLM test double)."""
import base64
import io

import pytest
from PIL import Image
from sqlalchemy import select

from app.agent.runner import run_turn
from app.config import get_settings
from app.models import ChatAttachment, Order, TicketMessage
from app.services import attachments as att_svc
from app.services.common import ServiceError
from tests.conftest import get_customer, scripted


@pytest.fixture(autouse=True)
def tmp_uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "upload_dir", str(tmp_path / "uploads"))


def jpeg_bytes(w=800, h=600, color=(20, 20, 20), exif_gps=False) -> bytes:
    img = Image.new("RGB", (w, h), color)
    buf = io.BytesIO()
    if exif_gps:
        exif = Image.Exif()
        exif[0x010F] = "SecretCam"  # Make
        exif[0x8825] = {2: (33.0, 53.0, 0.0)}  # GPSInfo
        img.save(buf, "JPEG", exif=exif)
    else:
        img.save(buf, "JPEG")
    return buf.getvalue()


def png_rgba() -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (300, 300), (200, 30, 90, 120)).save(buf, "PNG")
    return buf.getvalue()


def test_upload_reencodes_strips_metadata_and_resizes(db):
    lea = get_customer(db, "lea")
    a = att_svc.save_image(db, lea, "photo.jpg", jpeg_bytes(4000, 3000, exif_gps=True))
    data = att_svc.read_bytes(a)
    img = Image.open(io.BytesIO(data))
    assert img.format == "JPEG" and max(img.size) <= get_settings().image_max_side
    assert len(img.getexif()) == 0  # camera make + GPS removed
    assert (a.width, a.height) == img.size and a.media_type == "image/jpeg"


def test_png_with_transparency_is_flattened(db):
    a = att_svc.save_image(db, get_customer(db, "lea"), "x.png", png_rgba())
    assert Image.open(io.BytesIO(att_svc.read_bytes(a))).mode == "RGB"


@pytest.mark.parametrize("payload,code", [
    (b"this is not an image, just text renamed to .jpg", "invalid_image"),
    (b"", "empty_file"),
])
def test_rejects_non_images(db, payload, code):
    with pytest.raises(ServiceError) as e:
        att_svc.save_image(db, get_customer(db, "lea"), "fake.jpg", payload)
    assert e.value.code == code


def test_rejects_oversized_file(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_image_mb", 0.01)
    with pytest.raises(ServiceError) as e:
        att_svc.save_image(db, get_customer(db, "lea"), "big.jpg", jpeg_bytes(1200, 1200, color=(1, 2, 3)) + b"0" * 20000)
    assert e.value.code == "file_too_large"


def test_rejects_decompression_bomb(db):
    buf = io.BytesIO()
    Image.new("1", (10000, 10000)).save(buf, "PNG")  # tiny file, 100M pixels
    with pytest.raises(ServiceError) as e:
        att_svc.save_image(db, get_customer(db, "lea"), "bomb.png", buf.getvalue())
    assert e.value.code in ("image_too_large", "invalid_image")


def test_image_reaches_llm_as_real_pixels(db, lea, conv_factory):
    a = att_svc.save_image(db, lea, "jacket.jpg", jpeg_bytes())
    conv = conv_factory(lea)
    prov, sc = scripted(["I can see a dark item."])
    captured = {}
    orig = sc.__call__

    def spy(system, messages, tools):
        captured["last"] = messages[-1]
        return orig(system, messages, tools)
    prov.script = spy
    run_turn(db, lea, conv, "find me something like this", provider=prov, attachment_ids=[a.id])
    parts = captured["last"]["content"]
    img = next(p for p in parts if p["type"] == "image")
    assert base64.b64decode(img["data"]) == att_svc.read_bytes(a)
    assert any(f"attachment_id={a.id}" in p.get("text", "") and "find me something like this" in p.get("text", "") for p in parts)
    assert f"attachment_id={a.id}" in sc.systems[0]  # also tracked in structured state
    assert db.get(ChatAttachment, a.id).conversation_id == conv.id


def test_image_only_message(db, lea, conv_factory):
    a = att_svc.save_image(db, lea, "x.jpg", jpeg_bytes())
    conv = conv_factory(lea)
    prov, _ = scripted(["Nice bag! Want similar ones?"])
    r = run_turn(db, lea, conv, "", provider=prov, attachment_ids=[a.id])
    assert r["reply"].startswith("Nice bag") and conv.title == "Photo from customer"


def test_empty_message_without_image_rejected(db, lea, conv_factory):
    with pytest.raises(ServiceError):
        run_turn(db, lea, conv_factory(lea), "   ", provider=scripted(["x"])[0])


def test_cannot_use_another_customers_image(db, lea, karim, conv_factory):
    a = att_svc.save_image(db, lea, "mine.jpg", jpeg_bytes())
    with pytest.raises(ServiceError) as e:
        run_turn(db, karim, conv_factory(karim), "what's this", provider=scripted(["x"])[0], attachment_ids=[a.id])
    assert e.value.code == "attachment_not_found"


def test_too_many_images(db, lea, conv_factory, monkeypatch):
    ids = [att_svc.save_image(db, lea, f"{i}.jpg", jpeg_bytes(50, 50)).id for i in range(5)]
    with pytest.raises(ServiceError) as e:
        run_turn(db, lea, conv_factory(lea), "look", provider=scripted(["x"])[0], attachment_ids=ids)
    assert e.value.code == "too_many_images"


def test_vision_disabled(db, lea, conv_factory, monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_supports_vision", False)
    a = att_svc.save_image(db, lea, "x.jpg", jpeg_bytes())
    with pytest.raises(ServiceError) as e:
        run_turn(db, lea, conv_factory(lea), "look", provider=scripted(["x"])[0], attachment_ids=[a.id])
    assert e.value.code == "vision_unavailable"


def test_old_images_become_placeholders(db, lea, conv_factory):
    conv = conv_factory(lea)
    ids = []
    for i in range(3):
        a = att_svc.save_image(db, lea, f"{i}.jpg", jpeg_bytes(60, 60, color=(i * 40, 0, 0)))
        ids.append(a.id)
        run_turn(db, lea, conv, f"photo {i}", provider=scripted([f"seen {i}"])[0], attachment_ids=[a.id])
    seen = {}
    prov, sc = scripted(["ok"])
    orig = sc.__call__
    prov.script = lambda s, m, t: (seen.setdefault("m", m), orig(s, m, t))[1]
    run_turn(db, lea, conv, "compare the last two photos", provider=prov)
    user_msgs = [m for m in seen["m"] if m["role"] == "user"]
    first = user_msgs[0]["content"]
    assert isinstance(first, str) and f"attachment_id={ids[0]}" in first and "not re-sent" in first
    assert all(any(p["type"] == "image" for p in m["content"]) for m in user_msgs[1:3])


def test_photo_to_catalog_search(db, lea, conv_factory):
    """The model reads the photo and turns what it sees into a structured catalog search."""
    a = att_svc.save_image(db, lea, "street-style.jpg", jpeg_bytes())
    prov, _ = scripted([[("search_products", {"query": "black bomber jacket zip", "colors": ["Black"], "category": "mens-clothing", "max_price": 60})],
                        "This looks like a black bomber jacket. Here are similar ones from our catalog."])
    r = run_turn(db, lea, conv_factory(lea), "do you have something like this under $60?", provider=prov, attachment_ids=[a.id])
    cards = next(b for b in r["blocks"] if b["type"] == "product_cards")["data"]["products"]
    assert cards and all(p["price"] <= 60 and "Black" in [c["name"] for c in p["colors"]] for p in cards)


def test_damage_photo_attached_as_evidence(db, karim, conv_factory):
    o = db.scalar(select(Order).where(Order.customer_id == karim.id, Order.status == "delivered"))
    a = att_svc.save_image(db, karim, "broken-case.jpg", jpeg_bytes())
    prov, _ = scripted([[("report_delivery_problem", {"order_number": o.order_number, "problem_type": "damaged_item",
                                                      "description": "Earbuds case arrived cracked (see photo).", "attachment_ids": [a.id]})],
                        "I've reported it with your photo."])
    r = run_turn(db, karim, conv_factory(karim), "my earbuds arrived broken, look", provider=prov, attachment_ids=[a.id])
    assert r["tools_used"] == ["report_delivery_problem:ok"]
    tm = db.scalar(select(TicketMessage).order_by(TicketMessage.id.desc()))
    assert tm.attachment_ids == [a.id]


def test_tool_cannot_attach_foreign_image(db, lea, karim, conv_factory):
    o = db.scalar(select(Order).where(Order.customer_id == karim.id, Order.status == "delivered"))
    foreign = att_svc.save_image(db, lea, "lea.jpg", jpeg_bytes())
    prov, _ = scripted([[("report_delivery_problem", {"order_number": o.order_number, "problem_type": "damaged_item",
                                                      "description": "x", "attachment_ids": [foreign.id]})], "ok"])
    r = run_turn(db, karim, conv_factory(karim), "broken", provider=prov)
    assert r["tools_used"] == ["report_delivery_problem:attachment_not_found"]


def test_attachment_http_endpoints(db):
    from fastapi.testclient import TestClient
    from app.db import get_db
    from app.main import app
    app.dependency_overrides[get_db] = lambda: db
    db.commit = db.flush
    try:
        c = TestClient(app)
        tok = lambda e: {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": e, "password": "NovaShip#2026"}).json()["token"]}  # noqa: E731
        lea, karim, sup = tok("lea@demo.novaship.io"), tok("karim@demo.novaship.io"), tok("support@novaship.io")
        r = c.post("/api/chat/attachments", files={"file": ("p.jpg", jpeg_bytes(), "image/jpeg")}, headers=lea)
        assert r.status_code == 200
        aid = r.json()["attachment_id"]
        assert c.get(f"/api/chat/attachments/{aid}", headers=lea).headers["content-type"] == "image/jpeg"
        assert c.get(f"/api/chat/attachments/{aid}", headers=karim).status_code == 404
        assert c.get(f"/api/chat/attachments/{aid}", headers=sup).status_code == 200
        assert c.get(f"/api/chat/attachments/{aid}").status_code == 401
        bad = c.post("/api/chat/attachments", files={"file": ("evil.png", b"<script>alert(1)</script>", "image/png")}, headers=lea)
        assert bad.status_code == 415 and bad.json()["error"]["code"] == "invalid_image"
    finally:
        app.dependency_overrides.clear()
