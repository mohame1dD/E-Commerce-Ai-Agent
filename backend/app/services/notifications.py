"""Event-driven in-app notifications that respect customer preferences."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Customer, Notification

# notification type -> preference key (None = transactional, always delivered in-app)
PREF_FOR_TYPE = {
    "order_confirmed": None, "order_cancelled": None, "order_modified": None,
    "shipment_dispatched": "shipping_updates", "shipment_delayed": "shipping_updates",
    "out_for_delivery": "shipping_updates", "delivery_failed": None, "delivered": "shipping_updates",
    "delivery_rescheduled": "shipping_updates", "slot_changed": None,
    "back_in_stock": "back_in_stock", "return_update": None, "support_reply": None, "promotion": "promotions",
}
DEFAULT_PREFS = {"shipping_updates": True, "back_in_stock": True, "promotions": False}


def prefs_for(c: Customer) -> dict:
    return {**DEFAULT_PREFS, **(c.notification_prefs or {})}


def notify(db: Session, customer: Customer, type_: str, title: str, body: str, data: dict | None = None) -> Notification | None:
    key = PREF_FOR_TYPE.get(type_)
    if key and not prefs_for(customer).get(key, True):
        return None
    n = Notification(customer_id=customer.id, type=type_, title=title, body=body, data=data or {})
    db.add(n)
    db.flush()
    return n
