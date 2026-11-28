"""HTTP-level tests: authentication, role-based authorization, ownership, validation, idempotent checkout."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.db import get_db
from app.main import app


@pytest.fixture()
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    db.commit = db.flush  # keep everything inside the rolled-back test transaction
    yield TestClient(app)
    app.dependency_overrides.clear()


def login(client, email):
    r = client.post("/api/auth/login", json={"email": email, "password": "NovaShip#2026"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_requires_auth(client):
    assert client.get("/api/cart").status_code == 401
    assert client.post("/api/chat/conversations").status_code == 401


def test_bad_password(client):
    assert client.post("/api/auth/login", json={"email": "lea@demo.novaship.io", "password": "wrong"}).status_code == 401


def test_customer_cannot_use_admin(client):
    h = login(client, "lea@demo.novaship.io")
    assert client.get("/api/admin/dashboard", headers=h).status_code == 403
    assert client.get("/api/admin/agent-config", headers=h).status_code == 403


def test_support_can_use_inbox_but_not_config(client):
    h = login(client, "support@novaship.io")
    assert client.get("/api/admin/tickets", headers=h).status_code == 200
    assert client.get("/api/admin/agent-config", headers=h).status_code == 403


def test_order_ownership_enforced(client):
    karim = login(client, "karim@demo.novaship.io")
    num = client.get("/api/orders", headers=karim).json()[0]["order_number"]
    lea = login(client, "lea@demo.novaship.io")
    r = client.get(f"/api/orders/{num}", headers=lea)
    assert r.status_code == 404 and r.json()["error"]["code"] == "order_not_found"


def test_conversation_ownership(client):
    lea = login(client, "lea@demo.novaship.io")
    cid = client.post("/api/chat/conversations", headers=lea).json()["id"]
    karim = login(client, "karim@demo.novaship.io")
    assert client.get(f"/api/chat/conversations/{cid}/messages", headers=karim).status_code == 404


def test_catalog_public_and_paginated(client):
    r = client.get("/api/products", params={"category": "shoes", "max_price": 60, "sort": "price_asc", "page_size": 5})
    items = r.json()["items"]
    assert len(items) == 5 and items == sorted(items, key=lambda p: p["price"]) and all(p["category_slug"] == "shoes" for p in items)
    assert client.get("/api/images/product/1.svg").headers["content-type"].startswith("image/svg")


def test_web_checkout_idempotent(client):
    h = login(client, "maya@demo.novaship.io")
    p = client.get("/api/products", params={"category": "home", "page_size": 1}).json()["items"][0]
    detail = client.get(f"/api/products/{p['product_id']}").json()
    v = next(v for v in detail["variants"] if v["available"] > 0)
    assert client.post("/api/cart/items", json={"variant_id": v["variant_id"], "quantity": 1}, headers=h).status_code == 200
    addr = client.get("/api/profile", headers=h).json()["addresses"][0]["id"]
    q = client.post("/api/checkout/quote", json={"address_id": addr, "shipping_method": "standard", "payment_method": "cod"}, headers=h).json()
    key = uuid.uuid4().hex
    r1 = client.post("/api/checkout/confirm", json={"quote": q["quote"]}, headers={**h, "Idempotency-Key": key})
    r2 = client.post("/api/checkout/confirm", json={"quote": q["quote"]}, headers={**h, "Idempotency-Key": key})
    assert r1.status_code == 200 and r2.json()["idempotent_replay"] is True
    assert r1.json()["order"]["order_number"] == r2.json()["order"]["order_number"]


def test_validation_errors_are_clean(client):
    h = login(client, "lea@demo.novaship.io")
    r = client.post("/api/cart/items", json={"variant_id": "x", "quantity": 500}, headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"


def test_chat_message_too_long(client):
    h = login(client, "lea@demo.novaship.io")
    cid = client.post("/api/chat/conversations", headers=h).json()["id"]
    r = client.post(f"/api/chat/conversations/{cid}/messages", json={"message": "x" * 5000}, headers=h)
    assert r.status_code == 422
