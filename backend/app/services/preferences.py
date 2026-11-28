"""Long-term customer preferences (memory). Stored only with explicit consent; fully viewable and deletable."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Customer, CustomerPreference
from app.services.common import ServiceError, audit

ALLOWED_KEYS = {
    "clothing_size": "Usual clothing size (e.g. M)",
    "shoe_size": "Usual shoe size (EU)",
    "pants_size": "Usual waist size",
    "preferred_language": "Preferred language code (en, ar, fr, ar-LB)",
    "preferred_colors": "List of preferred colours",
    "favorite_categories": "List of favourite category slugs",
    "usual_budget": "Typical budget per item in USD",
    "preferred_delivery_times": "Preferred delivery window(s), e.g. 'after 18:00' or 'afternoon'",
    "style_notes": "Short free-text style notes",
}


def get_prefs(db: Session, customer: Customer) -> dict:
    rows = db.scalars(select(CustomerPreference).where(CustomerPreference.customer_id == customer.id)).all()
    return {"memory_consent": customer.memory_consent,
            "preferences": {r.key: r.value for r in rows},
            "allowed_keys": ALLOWED_KEYS}


def set_pref(db: Session, customer: Customer, key: str, value, source: str = "customer") -> dict:
    if key not in ALLOWED_KEYS:
        raise ServiceError("invalid_key", f"Unknown preference '{key}'.", allowed=list(ALLOWED_KEYS))
    if not customer.memory_consent:
        raise ServiceError("consent_required", "The customer has not consented to saving preferences.")
    if isinstance(value, str):
        value = value.strip()[:200]
    if isinstance(value, list):
        value = [str(v).strip()[:40] for v in value][:10]
    row = db.scalar(select(CustomerPreference).where(CustomerPreference.customer_id == customer.id, CustomerPreference.key == key))
    if row:
        row.value, row.source = value, source
    else:
        db.add(CustomerPreference(customer_id=customer.id, key=key, value=value, source=source))
    audit(db, "preferences.set", actor_user_id=customer.user_id, actor_type=source, entity_type="preference", entity_id=key)
    db.flush()
    return {"saved": {key: value}}


def delete_pref(db: Session, customer: Customer, key: str | None, source: str = "customer") -> dict:
    q = db.query(CustomerPreference).filter(CustomerPreference.customer_id == customer.id)
    if key:
        q = q.filter(CustomerPreference.key == key)
    n = q.delete()
    audit(db, "preferences.delete", actor_user_id=customer.user_id, actor_type=source, details={"key": key or "*"})
    return {"deleted": n}
