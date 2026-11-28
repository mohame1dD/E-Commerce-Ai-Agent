"""Delivery feasibility, estimates and delivery-slot capacity management."""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import (
    Address, DeliveryReservation, DeliverySlot, DeliveryZone, ShippingMethod, Warehouse, ZoneTransit,
)
from app.services.common import ServiceError, utcnow

SLOT_HOLD_MINUTES = 15
WAREHOUSE_OFF_WEEKDAYS = {6}  # Sunday
PARTS_OF_DAY = {"morning": (6, 12), "afternoon": (12, 18), "evening": (17, 23)}


def is_working_day(zone: DeliveryZone, d: dt.date) -> bool:
    return d.weekday() not in (zone.non_working_weekdays or []) and d not in (zone.holidays or [])


def add_working_days(zone: DeliveryZone, start: dt.date, n: int) -> dt.date:
    d = start
    while not is_working_day(zone, d):
        d += dt.timedelta(days=1)
    added = 0
    while added < n:
        d += dt.timedelta(days=1)
        if is_working_day(zone, d):
            added += 1
    return d


def dispatch_date(wh: Warehouse, now: dt.datetime | None = None) -> dt.date:
    now = (now or utcnow()).astimezone(ZoneInfo(wh.timezone))
    d = now.date()
    if d.weekday() in WAREHOUSE_OFF_WEEKDAYS or now.hour >= wh.cutoff_hour:
        d += dt.timedelta(days=1)
    while d.weekday() in WAREHOUSE_OFF_WEEKDAYS:
        d += dt.timedelta(days=1)
    for _ in range(max(wh.processing_days - 1, 0)):
        d += dt.timedelta(days=1)
        while d.weekday() in WAREHOUSE_OFF_WEEKDAYS:
            d += dt.timedelta(days=1)
    return d


def zone_for_address(db: Session, addr: Address) -> DeliveryZone:
    if addr.zone_id:
        return db.get(DeliveryZone, addr.zone_id)
    zone = db.scalars(select(DeliveryZone).where(DeliveryZone.country == addr.country)).all()
    for z in zone:
        if addr.city.strip().lower() in [c.lower() for c in z.cities]:
            return z
    raise ServiceError("address_not_covered", f"We do not deliver to {addr.city}, {addr.country} yet.")


def estimate_for(db: Session, zone: DeliveryZone, warehouse_ids: set[int], method: ShippingMethod,
                 now: dt.datetime | None = None) -> dict:
    """Estimated delivery window for a consolidated shipment (slowest warehouse wins)."""
    worst_from = worst_to = None
    slowest = None
    for wid in warehouse_ids:
        wh = db.get(Warehouse, wid)
        tr = db.scalar(select(ZoneTransit).where(ZoneTransit.zone_id == zone.id, ZoneTransit.warehouse_id == wid,
                                                 ZoneTransit.method_id == method.id))
        if tr is None:
            raise ServiceError("method_unavailable", f"{method.name} is not available for this destination.")
        ship = dispatch_date(wh, now)
        f = add_working_days(zone, ship, tr.min_days)
        t = add_working_days(zone, ship, tr.max_days)
        if worst_from is None or f > worst_from:
            worst_from, slowest = f, wh
        if worst_to is None or t > worst_to:
            worst_to = t
    return {"method": method.code, "method_name": method.name, "estimated_from": worst_from, "estimated_to": worst_to,
            "ships_from": slowest.code if slowest else None, "is_estimate": True}


def earliest_slot_date(db: Session, zone: DeliveryZone, warehouse_ids: set[int], now=None) -> dt.date:
    method = db.scalar(select(ShippingMethod).where(ShippingMethod.code == "scheduled"))
    return estimate_for(db, zone, warehouse_ids, method, now)["estimated_from"]


def release_expired_holds(db: Session) -> int:
    expired = db.scalars(select(DeliveryReservation).where(DeliveryReservation.status == "held",
                                                            DeliveryReservation.expires_at < utcnow())
                         .with_for_update(of=DeliveryReservation, skip_locked=True)).all()
    for r in expired:
        r.status = "released"
        db.execute(update(DeliverySlot).where(DeliverySlot.id == r.slot_id, DeliverySlot.reserved_count > 0)
                   .values(reserved_count=DeliverySlot.reserved_count - 1))
    return len(expired)


def slot_dict(s: DeliverySlot) -> dict:
    return {"slot_id": s.id, "date": s.date.isoformat(), "weekday": s.date.strftime("%A"),
            "window": f"{s.start_time.strftime('%H:%M')}-{s.end_time.strftime('%H:%M')}",
            "remaining_capacity": max(s.capacity - s.reserved_count, 0), "zone": s.zone.code}


def available_slots(db: Session, zone: DeliveryZone, warehouse_ids: set[int], *, date_from: dt.date | None = None,
                    date_to: dt.date | None = None, part_of_day: str | None = None, limit: int = 12,
                    now: dt.datetime | None = None) -> dict:
    if not zone.supports_slots:
        raise ServiceError("slots_unavailable", f"Scheduled delivery windows are not available in {zone.name}.")
    release_expired_holds(db)
    earliest = earliest_slot_date(db, zone, warehouse_ids, now)
    local = (now or utcnow()).astimezone(ZoneInfo(zone.timezone))
    start = max(earliest, date_from or earliest)
    end = date_to or (start + dt.timedelta(days=14))
    q = select(DeliverySlot).where(DeliverySlot.zone_id == zone.id, DeliverySlot.date >= start, DeliverySlot.date <= end,
                                   DeliverySlot.is_blocked.is_(False), DeliverySlot.reserved_count < DeliverySlot.capacity)
    slots = []
    for s in db.scalars(q.order_by(DeliverySlot.date, DeliverySlot.start_time)):
        if s.date == local.date() and s.start_time.hour <= local.hour + 2:
            continue
        if part_of_day in PARTS_OF_DAY:
            lo, hi = PARTS_OF_DAY[part_of_day]
            if not (lo <= s.start_time.hour < hi):
                continue
        slots.append(s)
    result = {"zone": zone.code, "zone_timezone": zone.timezone, "earliest_possible_date": earliest.isoformat(),
              "slots": [slot_dict(s) for s in slots[:limit]]}
    requested_too_early = date_from is not None and date_from < earliest
    if requested_too_early:
        result["note"] = (f"The requested date {date_from.isoformat()} is earlier than the earliest possible "
                          f"delivery date {earliest.isoformat()} for these items.")
    if not slots:
        # Suggest nearest valid alternatives without the date/part-of-day constraint.
        alt = db.scalars(select(DeliverySlot).where(
            DeliverySlot.zone_id == zone.id, DeliverySlot.date >= earliest, DeliverySlot.is_blocked.is_(False),
            DeliverySlot.reserved_count < DeliverySlot.capacity).order_by(DeliverySlot.date, DeliverySlot.start_time).limit(40)).all()
        if date_from:
            alt.sort(key=lambda s: (abs((s.date - date_from).days), s.start_time))
        result["alternatives"] = [slot_dict(s) for s in alt[:6]]
        result["requested_unavailable"] = True
    return result


def hold_slot(db: Session, customer_id: int, slot_id: int, hold_token: str) -> DeliveryReservation:
    """Temporarily hold capacity (15 min) while the customer reviews the order summary."""
    existing = db.scalar(select(DeliveryReservation).where(DeliveryReservation.hold_token == hold_token,
                                                           DeliveryReservation.status == "held"))
    if existing and existing.slot_id == slot_id:
        existing.expires_at = utcnow() + dt.timedelta(minutes=SLOT_HOLD_MINUTES)
        return existing
    if existing:
        release_reservation(db, existing)
    slot = db.scalar(select(DeliverySlot).where(DeliverySlot.id == slot_id).with_for_update(of=DeliverySlot))
    if not slot or slot.is_blocked:
        raise ServiceError("slot_not_found", "That delivery slot does not exist or is no longer offered.")
    if slot.reserved_count >= slot.capacity:
        raise ServiceError("slot_full", "That delivery slot has just filled up.")
    slot.reserved_count += 1
    r = DeliveryReservation(slot_id=slot.id, customer_id=customer_id, status="held", hold_token=hold_token,
                            expires_at=utcnow() + dt.timedelta(minutes=SLOT_HOLD_MINUTES))
    db.add(r)
    db.flush()
    return r


def release_reservation(db: Session, r: DeliveryReservation) -> None:
    if r.status in ("held", "confirmed"):
        r.status = "released"
        db.execute(update(DeliverySlot).where(DeliverySlot.id == r.slot_id, DeliverySlot.reserved_count > 0)
                   .values(reserved_count=DeliverySlot.reserved_count - 1))


def validate_slot_for(db: Session, slot: DeliverySlot, zone: DeliveryZone, warehouse_ids: set[int]) -> None:
    if slot.zone_id != zone.id:
        raise ServiceError("slot_wrong_zone", "That slot belongs to a different delivery zone than the address.")
    earliest = earliest_slot_date(db, zone, warehouse_ids)
    if slot.date < earliest:
        raise ServiceError("slot_too_early", f"Items cannot arrive before {earliest.isoformat()}.",
                           earliest_possible_date=earliest.isoformat())
