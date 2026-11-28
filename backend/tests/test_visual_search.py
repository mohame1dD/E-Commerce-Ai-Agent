"""Visual search: LLM output is parsed, validated against the catalog vocabulary, then matched to real products."""
import pytest

from app.agent.llm import LLMResponse, ScriptedProvider
from app.config import get_settings
from app.services import attachments as att_svc
from app.services.common import ServiceError
from app.services.visual_search import _parse, visual_search
from tests.conftest import get_customer
from tests.test_multimodal import jpeg_bytes


@pytest.fixture(autouse=True)
def tmp_uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "upload_dir", str(tmp_path / "u"))


def fake(text):
    seen = {}

    def script(system, messages, tools):
        seen["content"] = messages[-1]["content"]
        seen["tools"] = tools
        return LLMResponse(text=text)
    return ScriptedProvider(script), seen


def test_photo_to_real_products(db):
    lea = get_customer(db, "lea")
    a = att_svc.save_image(db, lea, "j.jpg", jpeg_bytes())
    prov, seen = fake('```json\n{"is_product": true, "item_type": "bomber jacket", "category": "mens-clothing", "gender": "men", '
                      '"colors": ["black", "Purple-ish"], "attributes": ["zip", "ribbed cuffs"], "description": "A black bomber."}\n```')
    r = visual_search(db, lea, a.id, max_price=80, provider=prov)
    assert any(p["type"] == "image" for p in seen["content"]) and seen["tools"] == []
    assert r["attributes"]["colors"] == ["Black"]  # unknown colour dropped, case normalised
    assert r["items"] and all(p["price"] <= 80 and p["category_slug"] == "mens-clothing" for p in r["items"])


def test_non_product_photo(db):
    lea = get_customer(db, "lea")
    a = att_svc.save_image(db, lea, "cat.jpg", jpeg_bytes())
    prov, _ = fake('{"is_product": false, "item_type": "", "colors": [], "attributes": [], "description": "A cat"}')
    r = visual_search(db, lea, a.id, provider=prov)
    assert r["items"] == [] and "doesn't seem to show a product" in r["note"]


def test_invalid_model_output_and_injection_values_are_sanitised():
    with pytest.raises(ServiceError):
        _parse("sorry I can't")
    a = _parse('{"item_type": "shoe; DROP TABLE products", "category": "weapons", "gender": "robot", "colors": ["Red"], "attributes": ["<script>"]}')
    assert a.category is None and a.gender is None and ";" not in a.item_type and "<" not in a.attributes[0]


def test_cannot_search_with_someone_elses_photo(db):
    a = att_svc.save_image(db, get_customer(db, "lea"), "x.jpg", jpeg_bytes())
    with pytest.raises(ServiceError):
        visual_search(db, get_customer(db, "karim"), a.id, provider=fake("{}")[0])
