"""Order preparation, confirmation (transactional + idempotent), modification and cancellation."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Address, CartItem, Customer, DeliveryReservation, DeliverySlot, Inventory, Order, OrderItem, Payment,
    ProductVariant, Shipment, ShipmentEvent, ShippingMethod,
)
from app.services import cart as cart_svc
from app.services import catalog, delivery
from app.services.common import ServiceError, audit, fmt_money, gen_code, money, utcnow
from app.services.notifications import notify

PAYMENT_METHODS = {"cod": "Cash on delivery", "card_sim": "Online card payment (simulated)"}
COD_COUNTRIES = {"LB", "AE"}
COD_MAX = Decimal("300")
MODIFIABLE_ORDER_STATUSES = {"confirmed", "processing"}
PRE_PACK_SHIPMENT = {"order_confirmed", "processing"}
NOT_RESCHEDULABLE = {"out_for_delivery", "delivered", "returned", "cancelled"}
MAX_RESCHEDULES = 2


def _addr_snapshot(a: Address) -> dict:
    return {"address_id": a.id, "label": a.label, "recipient": a.recipient, "line1": a.line1, "line2": a.line2,
            "city": a.city, "region": a.region, "country": a.country, "postal_code": a.postal_code, "phone": a.phone}


def _customer_address(db: Session, customer_id: int, address_id: int) -> Address:
    a = db.get(Address, address_id)
    if not a or a.customer_id != customer_id:
        raise ServiceError("address_not_found", "That address is not saved on your account.", status=404)
    return a


def payment_options(country: str, total: Decimal) -> list[dict]:
    opts = [{"code": "card_sim", "name": PAYMENT_METHODS["card_sim"], "available": True, "simulated": True}]
    cod_ok = country in COD_COUNTRIES and total <= COD_MAX
    opts.insert(0, {"code": "cod", "name": PAYMENT_METHODS["cod"], "available": cod_ok,
                    "reason": None if cod_ok else ("Cash on delivery is only available in Lebanon and the UAE."
                                                    if country not in COD_COUNTRIES else "Cash on delivery is limited to orders up to $300.")})
    return opts


def _quote_hash(q: dict) -> str:
    core = {"items": [(i["variant_id"], i["quantity"], i["unit_price"]) for i in q["items"]], "total": q["total"],
            "shipping_fee": q["shipping_fee"], "discount": q["discount"], "slot_id": (q.get("slot") or {}).get("slot_id"),
            "address_id": q["address"]["address_id"], "method": q["shipping_method"], "payment": q["payment_method"]}
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()[:24]


def build_quote(db: Session, customer: Customer, *, address_id: int, method_code: str, payment_method: str | None,
                slot_id: int | None = None, promo_code: str | None = None, delivery_instructions: str | None = None,
                hold_token: str | None = None) -> dict:
    """Validate everything needed for an order and return a priced, checkable quote. Creates nothing."""
    view = cart_svc.view_cart(db, customer.id, address_id=address_id, method_code=method_code, promo_code=promo_code)
    if not view["items"]:
        raise ServiceError("cart_empty", "Your cart is empty.")
    if view["stock_issues"]:
        raise ServiceError("stock_changed", "Some items no longer have enough stock.",
                           items=[{"name": i["name"], "size": i["size"], "color": i["color"], "requested": i["quantity"],
                                   "available": i["available"]} for i in view["stock_issues"]])
    addr = _customer_address(db, customer.id, address_id)
    zone = delivery.zone_for_address(db, addr)
    method = db.scalar(select(ShippingMethod).where(ShippingMethod.code == method_code, ShippingMethod.is_active.is_(True)))
    if not method:
        raise ServiceError("invalid_method", "Shipping method must be standard, express or scheduled.")
    whs = {i["warehouse_id"] for i in view["items"]}
    est = delivery.estimate_for(db, zone, whs, method)
    slot_info = None
    if method.supports_slot:
        if not slot_id:
            raise ServiceError("slot_required", "Scheduled delivery needs a delivery slot. Retrieve available slots first.")
        slot = db.get(DeliverySlot, slot_id)
        if not slot or slot.is_blocked:
            raise ServiceError("slot_not_found", "That delivery slot is not available.")
        delivery.validate_slot_for(db, slot, zone, whs)
        held_by_me = hold_token and db.scalar(select(DeliveryReservation).where(
            DeliveryReservation.hold_token == hold_token, DeliveryReservation.slot_id == slot.id,
            DeliveryReservation.status == "held"))
        if not held_by_me and slot.reserved_count >= slot.capacity:
            raise ServiceError("slot_full", "That delivery slot is fully booked.")
        slot_info = delivery.slot_dict(slot)
        slot_info["confirmed_slot"] = True
    elif slot_id:
        raise ServiceError("slot_needs_scheduled", "Delivery slots require the 'scheduled' shipping method.")
    total = Decimal(str(view["total"]))
    pay_opts = payment_options(addr.country, total)
    if payment_method:
        opt = next((o for o in pay_opts if o["code"] == payment_method), None)
        if not opt:
            raise ServiceError("invalid_payment", "Payment method must be 'cod' or 'card_sim'.")
        if not opt["available"]:
            raise ServiceError("payment_unavailable", opt["reason"])
    if view.get("promo") and not view["promo"]["valid"]:
        promo_warning = view["promo"]["reason"]
    else:
        promo_warning = None
    instr = (delivery_instructions or "").strip()[:300] or None
    quote = {
        "items": [{k: i[k] for k in ("variant_id", "product_id", "name", "size", "color", "quantity", "unit_price",
                                     "line_total", "image_url")} for i in view["items"]],
        "subtotal": view["subtotal"], "discount": view["discount"],
        "promo_code": view["promo"]["code"] if view.get("promo") and view["promo"]["valid"] else None,
        "promo_warning": promo_warning,
        "shipping_method": method.code, "shipping_method_name": method.name, "shipping_fee": view["shipping_fee"],
        "total": view["total"], "currency": view["currency"],
        "address": _addr_snapshot(addr), "zone": zone.code,
        "delivery_estimate": {"from": est["estimated_from"].isoformat(), "to": est["estimated_to"].isoformat(),
                              "is_estimate": True} if not slot_info else None,
        "slot": slot_info, "payment_method": payment_method, "payment_options": pay_opts,
        "delivery_instructions": instr, "warehouses": sorted(whs),
    }
    quote["quote_hash"] = _quote_hash(quote)
    return quote


def diff_quotes(old: dict, new: dict) -> list[str]:
    changes = []
    if old["total"] != new["total"]:
        changes.append(f"Total changed from ${old['total']:.2f} to ${new['total']:.2f}.")
    old_prices = {i["variant_id"]: i["unit_price"] for i in old["items"]}
    for i in new["items"]:
        if i["variant_id"] in old_prices and old_prices[i["variant_id"]] != i["unit_price"]:
            changes.append(f"Price of {i['name']} changed from ${old_prices[i['variant_id']]:.2f} to ${i['unit_price']:.2f}.")
    if {(i["variant_id"], i["quantity"]) for i in old["items"]} != {(i["variant_id"], i["quantity"]) for i in new["items"]}:
        changes.append("The items in your cart changed.")
    if old["shipping_fee"] != new["shipping_fee"]:
        changes.append(f"Shipping fee changed from ${old['shipping_fee']:.2f} to ${new['shipping_fee']:.2f}.")
    return changes


def _reserve_inventory(db: Session, items: list[dict]) -> None:
    """Lock inventory rows in a stable order and reserve stock; raises if anything is short."""
    for it in sorted(items, key=lambda x: x["variant_id"]):
        rows = db.scalars(select(Inventory).where(Inventory.variant_id == it["variant_id"]).order_by(Inventory.id).with_for_update(of=Inventory)).all()
        need = it["quantity"]
        for inv in rows:
            free = inv.on_hand - inv.reserved
            take = min(free, need)
            if take > 0:
                inv.reserved += take
                need -= take
            if need == 0:
                break
        if need > 0:
            raise ServiceError("stock_changed", f"{it['name']} ({it['size']}, {it['color']}) just sold out.",
                               items=[{"name": it["name"], "requested": it["quantity"]}])


def _release_inventory(db: Session, variant_id: int, qty: int) -> None:
    for inv in db.scalars(select(Inventory).where(Inventory.variant_id == variant_id).with_for_update(of=Inventory)):
        give = min(inv.reserved, qty)
        inv.reserved -= give
        qty -= give
        if qty == 0:
            break


def confirm_order(db: Session, customer: Customer, quote: dict, *, idempotency_key: str, hold_token: str | None,
                  placed_via: str = "web") -> dict:
    """Create the order atomically. Idempotent on idempotency_key. Caller commits."""
    existing = db.scalar(select(Order).where(Order.idempotency_key == idempotency_key))
    if existing:
        if existing.customer_id != customer.id:
            raise ServiceError("forbidden", "Not allowed.", status=403)
        return {"order": order_view(db, existing), "idempotent_replay": True}
    if not quote.get("payment_method"):
        raise ServiceError("payment_required", "Choose a payment method before confirming.")
    fresh = build_quote(db, customer, address_id=quote["address"]["address_id"], method_code=quote["shipping_method"],
                        payment_method=quote["payment_method"], slot_id=(quote.get("slot") or {}).get("slot_id"),
                        promo_code=quote.get("promo_code"), delivery_instructions=quote.get("delivery_instructions"),
                        hold_token=hold_token)
    if fresh["quote_hash"] != quote["quote_hash"]:
        raise ServiceError("quote_changed", "Some order details changed since the summary was shown. Please review and confirm again.",
                           changes=diff_quotes(quote, fresh), new_quote=fresh)
    _reserve_inventory(db, fresh["items"])

    method = db.scalar(select(ShippingMethod).where(ShippingMethod.code == fresh["shipping_method"]))
    order = Order(order_number=gen_code("NS-", 8), customer_id=customer.id, status="confirmed",
                  address_id=fresh["address"]["address_id"], address_snapshot=fresh["address"], shipping_method_id=method.id,
                  subtotal=money(fresh["subtotal"]), discount_total=money(fresh["discount"]),
                  shipping_fee=money(fresh["shipping_fee"]), total=money(fresh["total"]), promo_code=fresh["promo_code"],
                  payment_method=fresh["payment_method"], idempotency_key=idempotency_key,
                  delivery_instructions=fresh["delivery_instructions"], placed_via=placed_via)
    db.add(order)
    db.flush()
    for it in fresh["items"]:
        db.add(OrderItem(order_id=order.id, variant_id=it["variant_id"], product_id=it["product_id"], product_name=it["name"],
                         size=it["size"], color=it["color"], unit_price=money(it["unit_price"]), quantity=it["quantity"],
                         line_total=money(it["line_total"])))
    db.add(Payment(order_id=order.id, method=order.payment_method,
                   status="pending_cod" if order.payment_method == "cod" else "authorized_sim",
                   amount=order.total, reference=gen_code("SIMPAY-", 10)))
    zone_code = fresh["zone"]
    from app.models import DeliveryZone
    zone = db.scalar(select(DeliveryZone).where(DeliveryZone.code == zone_code))
    est = delivery.estimate_for(db, zone, set(fresh["warehouses"]), method)
    slot_id = (fresh.get("slot") or {}).get("slot_id")
    ship = Shipment(order_id=order.id, tracking_number=gen_code("NSX", 10), warehouse_id=max(fresh["warehouses"], key=lambda w: w),
                    zone_id=zone.id, status="order_confirmed", method_code=method.code,
                    estimated_from=est["estimated_from"], estimated_to=est["estimated_to"], slot_id=slot_id)
    if est["ships_from"]:
        from app.models import Warehouse
        ship.warehouse_id = db.scalar(select(Warehouse.id).where(Warehouse.code == est["ships_from"]))
    db.add(ship)
    db.flush()
    if slot_id:
        slot = db.get(DeliverySlot, slot_id)
        ship.estimated_from = ship.estimated_to = slot.date
        held = db.scalar(select(DeliveryReservation).where(DeliveryReservation.hold_token == hold_token,
                                                           DeliveryReservation.slot_id == slot_id,
                                                           DeliveryReservation.status == "held").with_for_update(of=DeliveryReservation)) if hold_token else None
        if held:
            held.status, held.shipment_id, held.expires_at = "confirmed", ship.id, None
        else:
            slot = db.scalar(select(DeliverySlot).where(DeliverySlot.id == slot_id).with_for_update(of=DeliverySlot))
            if slot.reserved_count >= slot.capacity:
                raise ServiceError("slot_full", "That delivery slot has just filled up. Please choose another slot.")
            slot.reserved_count += 1
            db.add(DeliveryReservation(slot_id=slot_id, shipment_id=ship.id, customer_id=customer.id, status="confirmed"))
    db.add(ShipmentEvent(shipment_id=ship.id, status="order_confirmed", description="Order confirmed and sent to the warehouse.",
                         location=ship.warehouse.city if ship.warehouse else None))
    # remove ordered items from the cart
    cart = cart_svc.get_cart(db, customer.id)
    ordered = {i["variant_id"] for i in fresh["items"]}
    db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.variant_id.in_(ordered)).delete(synchronize_session=False)
    cart.promo_code = None
    audit(db, "order.created", actor_user_id=customer.user_id, actor_type=placed_via if placed_via == "assistant" else "customer",
          entity_type="order", entity_id=order.order_number, details={"total": fmt_money(order.total), "idempotency_key": idempotency_key})
    db.flush()
    when = (f"on {slot.date.strftime('%A %d %b')} between {fresh['slot']['window']}" if slot_id
            else f"between {ship.estimated_from.strftime('%d %b')} and {ship.estimated_to.strftime('%d %b')} (estimate)")
    notify(db, customer, "order_confirmed", f"Order {order.order_number} confirmed",
           f"Thanks! Your order total is ${fmt_money(order.total):.2f}. Delivery {when}.", {"order_number": order.order_number})
    db.refresh(order)
    return {"order": order_view(db, order), "idempotent_replay": False}


def get_owned_order(db: Session, customer_id: int, order_number: str, lock: bool = False) -> Order:
    q = select(Order).where(Order.order_number == order_number.strip().upper()).options(
        selectinload(Order.items), selectinload(Order.shipment).selectinload(Shipment.events))
    if lock:
        q = q.with_for_update(of=Order)
    o = db.scalar(q)
    # Same error whether it doesn't exist or belongs to someone else (no information leak).
    if not o or o.customer_id != customer_id:
        raise ServiceError("order_not_found", f"No order {order_number} was found on your account.", status=404)
    return o


def order_view(db: Session, o: Order, include_events: bool = True) -> dict:
    s = o.shipment
    ship = None
    if s:
        ship = {"tracking_number": s.tracking_number, "status": s.status, "method": s.method_code,
                "estimated_from": s.estimated_from.isoformat(), "estimated_to": s.estimated_to.isoformat(),
                "is_estimate": s.slot_id is None,
                "confirmed_slot": delivery.slot_dict(s.slot) if s.slot else None,
                "delivery_attempts": s.delivery_attempts, "reschedule_count": s.reschedule_count,
                "delay_reason": s.delay_reason, "delivered_at": s.delivered_at.isoformat() if s.delivered_at else None,
                "ships_from": s.warehouse.code if s.warehouse else None}
        if include_events:
            ship["events"] = [{"status": e.status, "description": e.description, "location": e.location,
                               "is_exception": e.is_exception, "at": e.occurred_at.isoformat()} for e in s.events]
    from app.models import Product
    items = []
    for i in o.items:
        p = db.get(Product, i.product_id)
        v = db.get(ProductVariant, i.variant_id)
        items.append({"order_item_id": i.id, "product_id": i.product_id, "variant_id": i.variant_id, "name": i.product_name,
                      "size": i.size, "color": i.color, "unit_price": fmt_money(i.unit_price), "quantity": i.quantity,
                      "line_total": fmt_money(i.line_total), "status": i.status,
                      "image_url": catalog.image_url(p, v.color_hex) if p and v else None})
    return {"order_number": o.order_number, "status": o.status, "placed_at": o.placed_at.isoformat(),
            "items": items, "subtotal": fmt_money(o.subtotal), "discount": fmt_money(o.discount_total),
            "shipping_fee": fmt_money(o.shipping_fee), "total": fmt_money(o.total), "currency": o.currency,
            "promo_code": o.promo_code, "payment_method": o.payment_method,
            "payment_status": o.payment.status if o.payment else None, "payment_is_simulated": True,
            "address": o.address_snapshot, "delivery_instructions": o.delivery_instructions,
            "shipping_method": o.shipping_method.code, "shipment": ship, "placed_via": o.placed_via}


def list_orders(db: Session, customer_id: int, limit: int = 10) -> list[dict]:
    rows = db.scalars(select(Order).where(Order.customer_id == customer_id).order_by(Order.placed_at.desc()).limit(limit)
                      .options(selectinload(Order.items), selectinload(Order.shipment))).all()
    return [{"order_number": o.order_number, "placed_at": o.placed_at.isoformat(), "status": o.status,
             "shipment_status": o.shipment.status if o.shipment else None, "total": fmt_money(o.total),
             "item_count": sum(i.quantity for i in o.items if i.status == "active"),
             "items": [{"name": i.product_name, "product_id": i.product_id, "size": i.size, "color": i.color} for i in o.items],
             "estimated_delivery": {"from": o.shipment.estimated_from.isoformat(), "to": o.shipment.estimated_to.isoformat()} if o.shipment else None}
            for o in rows]


def eligibility(db: Session, o: Order) -> dict:
    s = o.shipment
    ss = s.status if s else None
    pre_pack = o.status in MODIFIABLE_ORDER_STATUSES and ss in PRE_PACK_SHIPMENT
    out: dict = {"order_number": o.order_number, "order_status": o.status, "shipment_status": ss}

    def rule(ok: bool, reason: str | None):
        return {"allowed": ok, "reason": None if ok else reason}

    out["cancel"] = rule(pre_pack, "Orders can only be cancelled before they are packed." if o.status != "cancelled" else "Order is already cancelled.")
    out["modify_items"] = rule(pre_pack, "Items can only be changed before the order is packed.")
    out["change_address_any_zone"] = rule(pre_pack or ss == "packed", "The address can only be moved to another zone before the order ships.")
    out["change_address_same_zone"] = rule(ss in ("order_confirmed", "processing", "packed", "shipped", "in_transit", "at_local_distribution_center"),
                                           "The address can't be changed once the parcel is out for delivery or delivered.")
    resched_ok = ss is not None and ss not in NOT_RESCHEDULABLE and o.status != "cancelled" and (s.reschedule_count < MAX_RESCHEDULES)
    resched_reason = ("This shipment has already been rescheduled twice." if s and s.reschedule_count >= MAX_RESCHEDULES
                      else f"Deliveries can't be rescheduled when the shipment is {ss.replace('_', ' ') if ss else 'unknown'}.")
    out["reschedule"] = rule(resched_ok, resched_reason)
    out["add_instructions"] = rule(ss is not None and ss not in NOT_RESCHEDULABLE, "Instructions can't be added after the parcel is out for delivery.")
    out["request_redelivery"] = rule(ss == "delivery_failed" and s.delivery_attempts < 3, "Another attempt is only possible after a failed delivery (max 3 attempts).")
    return out


# ------------------------------------------------------------------ modification
def preview_modification(db: Session, customer: Customer, order_number: str, operations: list[dict]) -> dict:
    o = get_owned_order(db, customer.id, order_number)
    el = eligibility(db, o)
    if not el["modify_items"]["allowed"]:
        raise ServiceError("not_modifiable", el["modify_items"]["reason"])
    items = {i.id: {"variant_id": i.variant_id, "quantity": i.quantity, "status": i.status, "name": i.product_name} for i in o.items}
    adds: list[tuple[int, int]] = []
    results = []
    for op in operations:
        kind = op.get("op")
        try:
            if kind in ("change_variant", "remove_item", "change_quantity"):
                iid = int(op.get("order_item_id", 0))
                if iid not in items or items[iid]["status"] != "active":
                    raise ServiceError("item_not_found", f"Order item {iid} is not on this order.")
                cur = items[iid]
                if kind == "remove_item":
                    cur["status"] = "removed"
                elif kind == "change_quantity":
                    q = int(op.get("quantity", 0))
                    if not 1 <= q <= 20:
                        raise ServiceError("invalid_quantity", "Quantity must be between 1 and 20.")
                    cur["quantity"] = q
                else:
                    v = db.get(ProductVariant, cur["variant_id"])
                    nv = catalog.resolve_variant(db, v.product_id, op.get("size") or v.size, op.get("color") or v.color)
                    cur["variant_id"] = nv.id
                results.append({"op": op, "ok": True})
            elif kind == "add_item":
                vid, q = int(op.get("variant_id", 0)), int(op.get("quantity", 1))
                v = db.get(ProductVariant, vid)
                if not v:
                    raise ServiceError("variant_not_found", "That product option does not exist.")
                adds.append((vid, q))
                results.append({"op": op, "ok": True})
            else:
                raise ServiceError("invalid_operation", f"Unknown operation {kind}.")
        except ServiceError as e:
            results.append({"op": op, "ok": False, "error": e.to_dict()})
    # Stock check: compare new needs with current reservation held by this order.
    old_need: dict[int, int] = {}
    for i in o.items:
        if i.status == "active":
            old_need[i.variant_id] = old_need.get(i.variant_id, 0) + i.quantity
    new_need: dict[int, int] = {}
    for it in items.values():
        if it["status"] == "active":
            new_need[it["variant_id"]] = new_need.get(it["variant_id"], 0) + it["quantity"]
    for vid, q in adds:
        new_need[vid] = new_need.get(vid, 0) + q
    if not new_need:
        raise ServiceError("empty_order", "All items would be removed. Cancel the order instead.")
    pairs = []
    for vid, q in new_need.items():
        v = db.scalar(select(ProductVariant).where(ProductVariant.id == vid).options(selectinload(ProductVariant.inventory), selectinload(ProductVariant.product)))
        extra = q - old_need.get(vid, 0)
        if extra > 0 and catalog.variant_available(v) < extra:
            raise ServiceError("insufficient_stock", f"Not enough stock for {v.product.name} ({v.size}, {v.color}).",
                               available=catalog.variant_available(v))
        pairs.append((v, q))
    lines = cart_svc.price_lines(db, pairs)
    from app.models import DeliveryZone
    zone = db.get(DeliveryZone, o.shipment.zone_id)
    totals = cart_svc.compute_totals(db, customer.id, lines, zone=zone, method=o.shipping_method, promo_code=None)
    # Re-apply the order's original promo if still valid (ignoring its own use).
    discount = Decimal("0")
    promo_note = None
    if o.promo_code:
        from app.models import Promotion
        promo = db.scalar(select(Promotion).where(Promotion.code == o.promo_code))
        sub = Decimal(str(totals["subtotal"]))
        if promo and promo.kind == "percent" and sub >= Decimal(promo.min_subtotal):
            elig = sum((Decimal(str(l["line_total"])) for l in lines if l["discount_eligible"] and
                        (promo.category_id is None or l["category_id"] == promo.category_id)), Decimal("0"))
            discount = money(elig * Decimal(promo.value) / 100)
        elif promo and promo.kind == "fixed" and sub >= Decimal(promo.min_subtotal):
            discount = min(money(promo.value), sub)
        elif promo and promo.kind != "free_shipping":
            promo_note = f"Promo {o.promo_code} no longer applies to the new subtotal."
    sub = Decimal(str(totals["subtotal"]))
    fee = cart_svc.shipping_fee(o.shipping_method, zone, sub - discount, bool(o.promo_code and o.promo_code.upper() == "FREESHIP" and sub >= 25))
    new_total = sub - discount + fee
    return {"order_number": o.order_number, "operations": results,
            "new_items": [{k: l[k] for k in ("variant_id", "name", "size", "color", "quantity", "unit_price", "line_total")} for l in lines],
            "old_total": fmt_money(o.total), "new_subtotal": fmt_money(sub), "new_discount": fmt_money(discount),
            "new_shipping_fee": fmt_money(fee), "new_total": fmt_money(new_total),
            "difference": fmt_money(new_total - Decimal(o.total)), "promo_note": promo_note,
            "all_operations_valid": all(r["ok"] for r in results)}


def apply_modification(db: Session, customer: Customer, order_number: str, operations: list[dict], expected_total: float,
                       actor: str = "customer") -> dict:
    preview = preview_modification(db, customer, order_number, operations)
    if not preview["all_operations_valid"]:
        raise ServiceError("invalid_operations", "Some requested changes are not possible.", operations=preview["operations"])
    if abs(preview["new_total"] - expected_total) > 0.009:
        raise ServiceError("quote_changed", "The price changed since you reviewed it.", new_preview=preview)
    o = get_owned_order(db, customer.id, order_number, lock=True)
    # release old reservations, then reserve the new set atomically
    for i in o.items:
        if i.status == "active":
            _release_inventory(db, i.variant_id, i.quantity)
            i.status = "removed"
    db.flush()
    _reserve_inventory(db, [{**l, "name": l["name"]} for l in preview["new_items"]])
    for l in preview["new_items"]:
        v = db.get(ProductVariant, l["variant_id"])
        db.add(OrderItem(order_id=o.id, variant_id=v.id, product_id=v.product_id, product_name=l["name"], size=l["size"],
                         color=l["color"], unit_price=money(l["unit_price"]), quantity=l["quantity"], line_total=money(l["line_total"])))
    o.subtotal, o.discount_total = money(preview["new_subtotal"]), money(preview["new_discount"])
    o.shipping_fee, o.total = money(preview["new_shipping_fee"]), money(preview["new_total"])
    if preview["promo_note"]:
        o.promo_code = None
    if o.payment:
        o.payment.amount = o.total
    audit(db, "order.modified", actor_user_id=customer.user_id, actor_type=actor, entity_type="order", entity_id=o.order_number,
          details={"operations": operations, "new_total": preview["new_total"]})
    notify(db, customer, "order_modified", f"Order {o.order_number} updated", f"Your order was updated. New total: ${preview['new_total']:.2f}.",
           {"order_number": o.order_number})
    db.flush()
    db.refresh(o)
    return {"order": order_view(db, o), "difference": preview["difference"]}


def cancel_order(db: Session, customer: Customer, order_number: str, reason: str | None = None, actor: str = "customer") -> dict:
    o = get_owned_order(db, customer.id, order_number, lock=True)
    el = eligibility(db, o)
    if not el["cancel"]["allowed"]:
        raise ServiceError("not_cancellable", el["cancel"]["reason"])
    for i in o.items:
        if i.status == "active":
            _release_inventory(db, i.variant_id, i.quantity)
    s = o.shipment
    if s:
        for r in db.scalars(select(DeliveryReservation).where(DeliveryReservation.shipment_id == s.id, DeliveryReservation.status == "confirmed")):
            delivery.release_reservation(db, r)
        s.status = "cancelled"
        db.add(ShipmentEvent(shipment_id=s.id, status="cancelled", description="Order cancelled at the customer's request."))
    o.status = "cancelled"
    refund_note = None
    if o.payment:
        if o.payment.status in ("authorized_sim", "captured_sim"):
            o.payment.status = "refunded_sim"
            refund_note = "The simulated online payment was released in full."
        else:
            o.payment.status = "voided_sim"
    audit(db, "order.cancelled", actor_user_id=customer.user_id, actor_type=actor, entity_type="order", entity_id=o.order_number,
          details={"reason": reason})
    notify(db, customer, "order_cancelled", f"Order {o.order_number} cancelled", "Your order has been cancelled.", {"order_number": o.order_number})
    db.flush()
    return {"order_number": o.order_number, "status": "cancelled", "payment_note": refund_note}


def expected_arrival(db: Session, o: Order) -> dt.date:
    return o.shipment.estimated_to if o.shipment else o.placed_at.date()
