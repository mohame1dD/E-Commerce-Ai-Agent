"""Shipment tracking, rescheduling, address changes, instructions and an explicit event SIMULATOR."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Address, Customer, DeliveryReservation, DeliverySlot, DeliveryZone, Inventory, Order, Shipment, ShipmentEvent,
)
from app.services import delivery, orders
from app.services.common import ServiceError, audit, utcnow
from app.services.notifications import notify

FLOW = ["order_confirmed", "processing", "packed", "shipped", "in_transit", "at_local_distribution_center", "out_for_delivery", "delivered"]
STATUS_TEXT = {
    "order_confirmed": "Order confirmed", "processing": "Processing at the warehouse", "packed": "Packed and ready to ship",
    "shipped": "Shipped from the warehouse", "in_transit": "In transit", "at_local_distribution_center": "Arrived at the local distribution center",
    "out_for_delivery": "Out for delivery", "delivered": "Delivered", "delivery_failed": "Delivery attempt failed",
    "returned": "Returned to sender", "cancelled": "Cancelled",
}
ORDER_STATUS_FOR = {"processing": "processing", "packed": "packed", "shipped": "shipped", "in_transit": "shipped",
                    "at_local_distribution_center": "shipped", "out_for_delivery": "shipped", "delivered": "delivered",
                    "delivery_failed": "delivery_failed", "returned": "returned"}


def track(db: Session, customer: Customer, order_number: str) -> dict:
    o = orders.get_owned_order(db, customer.id, order_number)
    v = orders.order_view(db, o)
    s = v["shipment"]
    if not s:
        raise ServiceError("no_shipment", "This order has no shipment yet.")
    return {"order_number": o.order_number, "order_status": o.status, "tracking_number": s["tracking_number"],
            "status": s["status"], "status_text": STATUS_TEXT.get(s["status"], s["status"]),
            "estimated_from": s["estimated_from"], "estimated_to": s["estimated_to"], "is_estimate": s["is_estimate"],
            "confirmed_slot": s["confirmed_slot"], "delay_reason": s["delay_reason"], "delivery_attempts": s["delivery_attempts"],
            "events": s["events"], "items": [{"name": i["name"], "size": i["size"], "color": i["color"], "quantity": i["quantity"]} for i in v["items"] if i["status"] == "active"],
            "delivery_address": {"label": o.address_snapshot.get("label"), "city": o.address_snapshot.get("city")}}


def _zone(db: Session, s: Shipment) -> DeliveryZone:
    return db.get(DeliveryZone, s.zone_id)


def _remaining_transit_warehouses(s: Shipment) -> set[int]:
    return {s.warehouse_id}


def earliest_for_shipment(db: Session, s: Shipment) -> dt.date:
    """Earliest date a slot is physically possible given the shipment's current progress."""
    zone = _zone(db, s)
    today = utcnow().astimezone(__import__("zoneinfo").ZoneInfo(zone.timezone)).date()
    if s.status in ("at_local_distribution_center", "delivery_failed"):
        return delivery.add_working_days(zone, today, 1)
    if s.status in ("shipped", "in_transit"):
        return max(delivery.add_working_days(zone, today, 1), min(s.estimated_from, s.estimated_to))
    return delivery.earliest_slot_date(db, zone, _remaining_transit_warehouses(s))


def slots_for_order(db: Session, customer: Customer, order_number: str, *, date_from: dt.date | None, date_to: dt.date | None,
                    part_of_day: str | None) -> dict:
    o = orders.get_owned_order(db, customer.id, order_number)
    el = orders.eligibility(db, o)
    if not (el["reschedule"]["allowed"] or el["request_redelivery"]["allowed"]):
        raise ServiceError("not_reschedulable", el["reschedule"]["reason"])
    s = o.shipment
    zone = _zone(db, s)
    earliest = earliest_for_shipment(db, s)
    res = delivery.available_slots(db, zone, {s.warehouse_id}, date_from=max(date_from or earliest, earliest),
                                   date_to=date_to, part_of_day=part_of_day)
    res["earliest_possible_date"] = earliest.isoformat()
    if date_from and date_from < earliest:
        res["note"] = f"The parcel cannot reach you before {earliest.isoformat()}."
    res["order_number"] = o.order_number
    res["current"] = {"slot": delivery.slot_dict(s.slot) if s.slot else None,
                      "estimated_from": s.estimated_from.isoformat(), "estimated_to": s.estimated_to.isoformat()}
    res["reschedules_left"] = orders.MAX_RESCHEDULES - s.reschedule_count
    return res


def validate_reschedule(db: Session, customer: Customer, order_number: str, slot_id: int) -> tuple[Order, DeliverySlot]:
    o = orders.get_owned_order(db, customer.id, order_number)
    el = orders.eligibility(db, o)
    if not (el["reschedule"]["allowed"] or el["request_redelivery"]["allowed"]):
        raise ServiceError("not_reschedulable", el["reschedule"]["reason"])
    s = o.shipment
    slot = db.get(DeliverySlot, slot_id)
    if not slot or slot.is_blocked:
        raise ServiceError("slot_not_found", "That delivery slot is not offered.")
    if slot.zone_id != s.zone_id:
        raise ServiceError("slot_wrong_zone", "That slot is for a different delivery zone.")
    earliest = earliest_for_shipment(db, s)
    if slot.date < earliest:
        raise ServiceError("slot_too_early", f"The parcel cannot arrive before {earliest.isoformat()}.", earliest_possible_date=earliest.isoformat())
    if s.slot_id == slot.id:
        raise ServiceError("same_slot", "The delivery is already booked for that slot.")
    if slot.reserved_count >= slot.capacity:
        raise ServiceError("slot_full", "That slot is fully booked.")
    return o, slot


def reschedule(db: Session, customer: Customer, order_number: str, slot_id: int, actor: str = "customer") -> dict:
    o, _ = validate_reschedule(db, customer, order_number, slot_id)
    s = db.scalar(select(Shipment).where(Shipment.id == o.shipment.id).with_for_update(of=Shipment))
    slot = db.scalar(select(DeliverySlot).where(DeliverySlot.id == slot_id).with_for_update(of=DeliverySlot))
    if slot.reserved_count >= slot.capacity:
        raise ServiceError("slot_full", "That slot has just filled up.")
    for r in db.scalars(select(DeliveryReservation).where(DeliveryReservation.shipment_id == s.id, DeliveryReservation.status == "confirmed")):
        delivery.release_reservation(db, r)
    slot.reserved_count += 1
    db.add(DeliveryReservation(slot_id=slot.id, shipment_id=s.id, customer_id=customer.id, status="confirmed"))
    was_failed = s.status == "delivery_failed"
    old = (s.slot.date.isoformat() + " " + delivery.slot_dict(s.slot)["window"]) if s.slot else f"{s.estimated_from}..{s.estimated_to} (estimate)"
    s.slot_id, s.estimated_from, s.estimated_to = slot.id, slot.date, slot.date
    s.method_code = "scheduled"
    s.reschedule_count += 1
    window = delivery.slot_dict(slot)["window"]
    if was_failed:
        s.status = "at_local_distribution_center"
        o.status = "shipped"
        desc = f"Redelivery booked for {slot.date.isoformat()} {window}."
    else:
        desc = f"Delivery rescheduled to {slot.date.isoformat()} {window}."
    db.add(ShipmentEvent(shipment_id=s.id, status=s.status, description=desc))
    audit(db, "shipment.rescheduled", actor_user_id=customer.user_id, actor_type=actor, entity_type="order", entity_id=o.order_number,
          details={"from": old, "to_slot": slot.id})
    notify(db, customer, "delivery_rescheduled", f"Delivery for {o.order_number} rescheduled", desc, {"order_number": o.order_number})
    db.flush()
    return {"order_number": o.order_number, "previous": old, "new_slot": delivery.slot_dict(slot), "confirmed_slot": True,
            "reschedules_left": orders.MAX_RESCHEDULES - s.reschedule_count, "redelivery": was_failed}


def validate_address_change(db: Session, customer: Customer, order_number: str, address_id: int) -> tuple[Order, Address, DeliveryZone, bool]:
    o = orders.get_owned_order(db, customer.id, order_number)
    addr = db.get(Address, address_id)
    if not addr or addr.customer_id != customer.id:
        raise ServiceError("address_not_found", "That address is not saved on your account.")
    if o.address_id == addr.id:
        raise ServiceError("same_address", "The order is already going to that address.")
    zone = delivery.zone_for_address(db, addr)
    el = orders.eligibility(db, o)
    same_zone = zone.id == o.shipment.zone_id
    if same_zone:
        if not el["change_address_same_zone"]["allowed"]:
            raise ServiceError("address_locked", el["change_address_same_zone"]["reason"])
    elif not el["change_address_any_zone"]["allowed"]:
        raise ServiceError("address_zone_locked", "After shipping, the address can only be changed within the same delivery zone. "
                           "Contact support for other changes.")
    return o, addr, zone, same_zone


def update_address(db: Session, customer: Customer, order_number: str, address_id: int, actor: str = "customer") -> dict:
    o, addr, zone, same_zone = validate_address_change(db, customer, order_number, address_id)
    s = o.shipment
    notes = []
    if not same_zone:
        for r in db.scalars(select(DeliveryReservation).where(DeliveryReservation.shipment_id == s.id, DeliveryReservation.status == "confirmed")):
            delivery.release_reservation(db, r)
            notes.append("The previously booked delivery slot was released because the new address is in another zone.")
        s.slot_id = None
        s.zone_id = zone.id
        from app.models import ShippingMethod
        method = o.shipping_method if o.shipping_method.code != "scheduled" else db.scalar(select(ShippingMethod).where(ShippingMethod.code == "standard"))
        est = delivery.estimate_for(db, zone, {s.warehouse_id}, method)
        s.estimated_from, s.estimated_to, s.method_code = est["estimated_from"], est["estimated_to"], method.code
    o.address_id = addr.id
    o.address_snapshot = orders._addr_snapshot(addr)
    db.add(ShipmentEvent(shipment_id=s.id, status=s.status, description=f"Delivery address changed to {addr.label} ({addr.city})."))
    audit(db, "order.address_changed", actor_user_id=customer.user_id, actor_type=actor, entity_type="order", entity_id=o.order_number,
          details={"address_id": addr.id})
    db.flush()
    return {"order_number": o.order_number, "new_address": o.address_snapshot, "notes": notes,
            "estimated_from": s.estimated_from.isoformat(), "estimated_to": s.estimated_to.isoformat(),
            "confirmed_slot": delivery.slot_dict(s.slot) if s.slot_id and s.slot else None}


def add_instructions(db: Session, customer: Customer, order_number: str, instructions: str, actor: str = "customer") -> dict:
    o = orders.get_owned_order(db, customer.id, order_number)
    el = orders.eligibility(db, o)
    if not el["add_instructions"]["allowed"]:
        raise ServiceError("instructions_locked", el["add_instructions"]["reason"])
    text = " ".join(instructions.split())[:300]
    if not text:
        raise ServiceError("empty", "Instructions are empty.")
    o.delivery_instructions = text
    db.add(ShipmentEvent(shipment_id=o.shipment.id, status=o.shipment.status, description="Delivery instructions updated."))
    audit(db, "order.instructions", actor_user_id=customer.user_id, actor_type=actor, entity_type="order", entity_id=o.order_number)
    db.flush()
    return {"order_number": o.order_number, "delivery_instructions": text}


# ------------------------------------------------------------------ SIMULATOR (admin / demo only)
def _consume_inventory(db: Session, o: Order) -> None:
    for i in o.items:
        if i.status != "active":
            continue
        qty = i.quantity
        for inv in db.scalars(select(Inventory).where(Inventory.variant_id == i.variant_id).with_for_update(of=Inventory)):
            take = min(inv.reserved, qty)
            inv.reserved -= take
            inv.on_hand -= take
            qty -= take
            if not qty:
                break


def set_status(db: Session, s: Shipment, status: str, description: str | None = None, *, exception: bool = False,
               location: str | None = None) -> None:
    prev = s.status
    s.status = status
    o = db.get(Order, s.order_id)
    if status in ORDER_STATUS_FOR:
        o.status = ORDER_STATUS_FOR[status]
    if status == "shipped" and prev in ("order_confirmed", "processing", "packed"):
        _consume_inventory(db, o)
    if status == "delivered":
        s.delivered_at = utcnow()
        if o.payment and o.payment.status == "pending_cod":
            o.payment.status = "captured_sim"
    db.add(ShipmentEvent(shipment_id=s.id, status=status, description=description or STATUS_TEXT[status], is_exception=exception,
                         location=location))
    cust = db.get(Customer, o.customer_id)
    ntypes = {"shipped": ("shipment_dispatched", f"Order {o.order_number} has shipped"),
              "out_for_delivery": ("out_for_delivery", f"Order {o.order_number} is out for delivery"),
              "delivered": ("delivered", f"Order {o.order_number} was delivered"),
              "delivery_failed": ("delivery_failed", f"We couldn't deliver order {o.order_number}")}
    if status in ntypes:
        t, title = ntypes[status]
        notify(db, cust, t, title, description or STATUS_TEXT[status], {"order_number": o.order_number})


def advance(db: Session, s: Shipment) -> str:
    if s.status not in FLOW or s.status == "delivered":
        raise ServiceError("cannot_advance", f"Shipment in status {s.status} cannot be advanced.")
    nxt = FLOW[FLOW.index(s.status) + 1]
    if nxt == "out_for_delivery":
        s.delivery_attempts += 1
    set_status(db, s, nxt)
    return nxt


def simulate_failed_attempt(db: Session, s: Shipment, reason: str = "Recipient not available") -> None:
    if s.status != "out_for_delivery":
        raise ServiceError("invalid_state", "Only shipments out for delivery can fail an attempt.")
    for r in db.scalars(select(DeliveryReservation).where(DeliveryReservation.shipment_id == s.id, DeliveryReservation.status == "confirmed")):
        delivery.release_reservation(db, r)
    s.slot_id = None
    set_status(db, s, "delivery_failed", f"Delivery attempt {s.delivery_attempts} failed: {reason}. You can request another attempt.", exception=True)


def simulate_delay(db: Session, s: Shipment, days: int, reason: str) -> dict:
    """SIMULATED delay event: pushes the estimate, logs an exception and notifies with real alternative slots."""
    if s.status in ("delivered", "cancelled", "returned"):
        raise ServiceError("invalid_state", "Cannot delay a finished shipment.")
    zone = _zone(db, s)
    old_to = s.estimated_to
    s.estimated_from = delivery.add_working_days(zone, s.estimated_from, days)
    s.estimated_to = delivery.add_working_days(zone, s.estimated_to, days)
    s.delay_reason = reason
    had_slot = s.slot is not None
    if had_slot and s.slot.date < s.estimated_from:
        for r in db.scalars(select(DeliveryReservation).where(DeliveryReservation.shipment_id == s.id, DeliveryReservation.status == "confirmed")):
            delivery.release_reservation(db, r)
        s.slot_id = None
    db.add(ShipmentEvent(shipment_id=s.id, status=s.status, is_exception=True,
                         description=f"Delayed: {reason}. New estimate {s.estimated_from.isoformat()} to {s.estimated_to.isoformat()}."))
    db.flush()
    alts = []
    if zone.supports_slots:
        try:
            alts = delivery.available_slots(db, zone, {s.warehouse_id}, date_from=s.estimated_from, limit=4)["slots"]
        except ServiceError:
            alts = []
    o = db.get(Order, s.order_id)
    cust = db.get(Customer, o.customer_id)
    new_day = s.estimated_to.strftime("%A %d %b")
    body = (f"Your package has been delayed ({reason}) and is now expected by {new_day}."
            + (" Your previous delivery slot was released." if had_slot and s.slot_id is None else "")
            + (" Would you like to keep this date or choose one of the available delivery slots?" if alts else ""))
    notify(db, cust, "shipment_delayed", f"Order {o.order_number} is delayed", body,
           {"order_number": o.order_number, "previous_estimate_to": old_to.isoformat(), "new_estimate_to": s.estimated_to.isoformat(),
            "alternative_slots": alts, "simulated": True})
    return {"order_number": o.order_number, "new_estimate": [s.estimated_from.isoformat(), s.estimated_to.isoformat()], "alternatives": alts}
