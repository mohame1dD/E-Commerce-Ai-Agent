from __future__ import annotations

import datetime as dt
import secrets
import string
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models import AuditLog


class ServiceError(Exception):
    """A business-rule or validation failure that is safe to show to the customer/LLM."""

    def __init__(self, code: str, message: str, status: int = 400, **details):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details

    def to_dict(self) -> dict:
        d = {"code": self.code, "message": self.message}
        if self.details:
            d["details"] = self.details
        return d


def money(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def fmt_money(v) -> float:
    return float(money(v))


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def local_now(tz: str) -> dt.datetime:
    return dt.datetime.now(ZoneInfo(tz))


def gen_code(prefix: str, n: int = 8) -> str:
    alphabet = string.ascii_uppercase + string.digits
    return prefix + "".join(secrets.choice(alphabet) for _ in range(n))


def audit(db: Session, action: str, *, actor_user_id: int | None, actor_type: str, entity_type: str | None = None,
          entity_id=None, details: dict | None = None, ip: str | None = None) -> None:
    db.add(AuditLog(actor_user_id=actor_user_id, actor_type=actor_type, action=action, entity_type=entity_type,
                    entity_id=str(entity_id) if entity_id is not None else None, details=details or {}, ip=ip))
