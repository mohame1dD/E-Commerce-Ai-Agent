"""Deterministic business-rule tests: pricing, inventory, idempotency, delivery constraints, returns, RAG."""
import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import DeliverySlot, DeliveryZone, Inventory, Order, Product, ProductVariant, Shipment
from app.services import cart as cart_svc
from app.services import catalog, delivery, knowledge, orders, shipments, support
from app.services.common import ServiceError
from tests.conftest import get_customer


def _in_stock_variant(db, max_price=40, warehouse_code="BEY-1"):
    from app.models import Warehouse
    for p in db.scalars(select(Product).join(Warehouse).where(Warehouse.code == warehouse_code).order_by(Product.id)):
        if catalog.unit_price(p) <= max_price:
            for v in p.variants:
                if catalog.variant_available(v) >= 3:
                    return v
    raise AssertionError("no variant")


def test_search_filters_are_respected(db):
    r = catalog.search_products(db, query="jacket", colors=["Black"], max_price=50, size="M", limit=12)
    assert r["items"]
    for p in r["items"]:
        assert p["price"] <= 50 and "Black" in [c["name"] for c in p["colors"]] and "M" in p["sizes"] and p["in_stock"]


def test_search_deliver_by_excludes_far_warehouses(db):
    zone = db.scalar(select(DeliveryZone).where(DeliveryZone.code == "LB-GBEY"))
    tomorrowish = delivery.add_working_days(zone, dt.date.today(), 2)
    r = catalog.search_products(db, query="shoes", deliver_by=tomorrowish, zone=zone, limit=12)
    assert r["items"] and all(p["ships_from"] != "PAR-1" for p in r["items"])


def test_cart_totals_and_free_shipping_threshold(db):
    lea = get_customer(db, "lea")
    cart_svc.clear_cart(db, lea.id)
    v = _in_stock_variant(db, max_price=30)
    cart_svc.add_item(db, lea, v.id, 1)
    view = cart_svc.view_cart(db, lea.id)
    unit = Decimal(str(view["items"][0]["unit_price"]))
    assert view["shipping_fee"] == 4.99 and view["total"] == float(unit + Decimal("4.99"))
    assert view["free_shipping"]["amount_remaining"] == float(Decimal("49") - unit)
    cart_svc.update_item(db, lea, view["items"][0]["cart_item_id"], quantity=3)
    view = cart_svc.view_cart(db, lea.id)
    if view["subtotal"] >= 49:
        assert view["shipping_fee"] == 0


def test_cannot_add_more_than_stock(db):
    lea = get_customer(db, "lea")
    v = _in_stock_variant(db)
    inv = v.inventory[0]
    inv.on_hand = inv.reserved + 2
    db.flush()
    with pytest.raises(ServiceError) as e:
        cart_svc.add_item(db, lea, v.id, 3)
    assert e.value.code == "insufficient_stock"


def test_promo_rules(db):
    lea, maya = get_customer(db, "lea"), get_customer(db, "maya")
    lines = [{"line_total": 40.0, "discount_eligible": True, "category_id": 1}]
    assert cart_svc.validate_promo(db, maya.id, "WELCOME10", lines, Decimal("40"))["valid"] is True
    assert cart_svc.validate_promo(db, lea.id, "WELCOME10", lines, Decimal("40"))["valid"] is False  # already used
    assert cart_svc.validate_promo(db, maya.id, "SUMMER25", lines, Decimal("40"))["valid"] is False  # expired
    assert cart_svc.validate_promo(db, maya.id, "STAFF50", lines, Decimal("40"))["valid"] is False  # inactive
    assert cart_svc.validate_promo(db, maya.id, "WELCOME10", lines, Decimal("20"))["valid"] is False  # min subtotal


def _quote(db, cust, method="standard", slot_id=None, pay="card_sim"):
    addr = cart_svc.default_address(db, cust.id)
    return orders.build_quote(db, cust, address_id=addr.id, method_code=method, payment_method=pay, slot_id=slot_id)


def test_order_is_idempotent_and_reserves_inventory(db):
    maya = get_customer(db, "maya")
    v = _in_stock_variant(db)
    cart_svc.add_item(db, maya, v.id, 2)
    q = _quote(db, maya)
    before = db.scalar(select(Inventory.reserved).where(Inventory.variant_id == v.id))
    r1 = orders.confirm_order(db, maya, q, idempotency_key="test-key-123456", hold_token=None)
    r2 = orders.confirm_order(db, maya, q, idempotency_key="test-key-123456", hold_token=None)
    assert r1["order"]["order_number"] == r2["order"]["order_number"] and r2["idempotent_replay"] is True
    assert db.scalar(select(func.count()).select_from(Order).where(Order.idempotency_key == "test-key-123456")) == 1
    assert db.scalar(select(Inventory.reserved).where(Inventory.variant_id == v.id)) == before + 2


def test_price_change_requires_reconfirmation(db):
    maya = get_customer(db, "maya")
    v = _in_stock_variant(db)
    cart_svc.add_item(db, maya, v.id, 1)
    q = _quote(db, maya)
    p = db.get(Product, v.product_id)
    p.base_price = Decimal(p.base_price) + 5
    db.flush()
    with pytest.raises(ServiceError) as e:
        orders.confirm_order(db, maya, q, idempotency_key="test-price-change", hold_token=None)
    assert e.value.code == "quote_changed" and any("Price" in c or "Total" in c for c in e.value.details["changes"])


def test_cod_limits(db):
    sophie = get_customer(db, "sophie")
    opts = orders.payment_options("FR", Decimal("50"))
    assert next(o for o in opts if o["code"] == "cod")["available"] is False
    assert next(o for o in orders.payment_options("LB", Decimal("350")) if o["code"] == "cod")["available"] is False
    assert sophie  # FR customer exists


def test_slot_capacity_and_too_early(db):
    zone = db.scalar(select(DeliveryZone).where(DeliveryZone.code == "LB-GBEY"))
    full = db.scalar(select(DeliverySlot).where(DeliverySlot.zone_id == zone.id, DeliverySlot.reserved_count >= DeliverySlot.capacity))
    lea = get_customer(db, "lea")
    with pytest.raises(ServiceError) as e:
        delivery.hold_slot(db, lea.id, full.id, "tok-full")
    assert e.value.code == "slot_full"
    today_slot = db.scalar(select(DeliverySlot).where(DeliverySlot.zone_id == zone.id, DeliverySlot.date <= dt.date.today()))
    if today_slot:
        with pytest.raises(ServiceError) as e2:
            delivery.validate_slot_for(db, today_slot, zone, {1})
        assert e2.value.code == "slot_too_early"


def test_unavailable_slot_request_returns_alternatives(db):
    zone = db.scalar(select(DeliveryZone).where(DeliveryZone.code == "LB-GBEY"))
    sunday = dt.date.today() + dt.timedelta(days=(6 - dt.date.today().weekday()) % 7 or 7)
    res = delivery.available_slots(db, zone, {1}, date_from=sunday, date_to=sunday)
    assert res["slots"] == [] and res["requested_unavailable"] and res["alternatives"]


def test_shipped_order_cannot_be_cancelled_or_modified(db):
    lea = get_customer(db, "lea")
    o = db.scalar(select(Order).where(Order.customer_id == lea.id, Order.status == "shipped"))
    el = orders.eligibility(db, o)
    assert el["cancel"]["allowed"] is False and el["modify_items"]["allowed"] is False and el["reschedule"]["allowed"] is True
    with pytest.raises(ServiceError):
        orders.cancel_order(db, lea, o.order_number)


def test_cancel_releases_inventory_and_slot(db):
    lea = get_customer(db, "lea")
    o = db.scalar(select(Order).where(Order.customer_id == lea.id, Order.status == "processing"))
    slot = o.shipment.slot
    before_slot = slot.reserved_count
    vid = o.items[0].variant_id
    before_res = db.scalar(select(Inventory.reserved).where(Inventory.variant_id == vid))
    orders.cancel_order(db, lea, o.order_number)
    db.refresh(slot)
    assert slot.reserved_count == before_slot - 1
    assert db.scalar(select(Inventory.reserved).where(Inventory.variant_id == vid)) == before_res - o.items[0].quantity


def test_reschedule_limit(db):
    karim = get_customer(db, "karim")
    o = db.scalar(select(Order).where(Order.customer_id == karim.id, Order.status == "shipped"))
    for _ in range(2):
        res = shipments.slots_for_order(db, karim, o.order_number, date_from=None, date_to=None, part_of_day=None)
        cand = next(s for s in res["slots"] if s["slot_id"] != o.shipment.slot_id)
        shipments.reschedule(db, karim, o.order_number, cand["slot_id"])
        db.refresh(o.shipment)
    with pytest.raises(ServiceError) as e:
        shipments.slots_for_order(db, karim, o.order_number, date_from=None, date_to=None, part_of_day=None)
    assert e.value.code == "not_reschedulable"


def test_failed_delivery_can_be_redelivered(db):
    sophie = get_customer(db, "sophie")
    o = db.scalar(select(Order).where(Order.customer_id == sophie.id, Order.status == "delivery_failed"))
    res = shipments.slots_for_order(db, sophie, o.order_number, date_from=None, date_to=None, part_of_day=None)
    r = shipments.reschedule(db, sophie, o.order_number, res["slots"][0]["slot_id"])
    assert r["redelivery"] is True and db.get(Shipment, o.shipment.id).status == "at_local_distribution_center"


def test_address_change_rules(db):
    lea = get_customer(db, "lea")
    office = next(a for a in lea.addresses if a.label == "Office")
    shipped = db.scalar(select(Order).where(Order.customer_id == lea.id, Order.status == "shipped"))
    r = shipments.update_address(db, lea, shipped.order_number, office.id)  # same zone, in transit -> allowed
    assert r["new_address"]["label"] == "Office"
    delivered = db.scalar(select(Order).where(Order.customer_id == lea.id, Order.status == "delivered"))
    with pytest.raises(ServiceError):
        shipments.update_address(db, lea, delivered.order_number, office.id)


def test_return_rules(db):
    lea = get_customer(db, "lea")
    recent = db.scalars(select(Order).where(Order.customer_id == lea.id, Order.status == "delivered").order_by(Order.placed_at.desc())).first()
    el = support.return_eligibility(db, lea, recent.order_number)
    assert el["eligible"] and el["window_days_left"] > 0
    item = el["items"][0]
    r = support.request_return(db, lea, recent.order_number, item["order_item_id"], "wrong_size")
    assert r["return_fee"] == 3.99 and r["refund_approved"] is False
    with pytest.raises(ServiceError):
        support.request_return(db, lea, recent.order_number, item["order_item_id"], "wrong_size")


def test_missing_package_only_after_delivery(db):
    lea = get_customer(db, "lea")
    shipped = db.scalar(select(Order).where(Order.customer_id == lea.id, Order.status == "shipped"))
    with pytest.raises(ServiceError) as e:
        support.report_problem(db, lea, shipped.order_number, "missing_package", "never got it")
    assert e.value.code == "not_delivered"


def test_simulated_delay_notifies_with_real_alternatives(db):
    lea = get_customer(db, "lea")
    o = db.scalar(select(Order).where(Order.customer_id == lea.id, Order.status == "shipped"))
    res = shipments.simulate_delay(db, o.shipment, 2, "Weather")
    from app.models import Notification
    n = db.scalar(select(Notification).where(Notification.customer_id == lea.id, Notification.type == "shipment_delayed"))
    assert n and n.data["simulated"] is True and n.data["alternative_slots"] == res["alternatives"]
    for a in res["alternatives"]:
        s = db.get(DeliverySlot, a["slot_id"])
        assert s.reserved_count < s.capacity and s.date >= o.shipment.estimated_from


def test_rag_prefers_current_official_policy(db):
    hits = knowledge.search(db, "free shipping threshold", limit=5)
    titles = [h["document_title"] for h in hits]
    assert titles[0] == "Shipping Policy and Fees"
    assert all("2025 edition" not in t for t in titles)  # inactive version never retrieved
    assert all("NovaPoints" not in h["content"] for h in knowledge.search(db, "loyalty points program", limit=5))  # draft never retrieved
    assert any("$49" in h["content"] for h in hits if h["official_policy"])


def test_rag_multilingual(db):
    hits = knowledge.search(db, "الدفع عند الاستلام", language="ar", limit=3)
    assert hits[0]["language"] == "ar"
