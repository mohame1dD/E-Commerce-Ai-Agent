"""Customer-facing REST API: auth, catalog, cart, checkout, orders, shipments, returns, support, profile, notifications."""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import (
    Address, Cart, Customer, DeliveryZone, Notification, ReturnRequest, Role, SupportTicket, TicketMessage, User,
)
from app.security import (
    client_ip, create_token, current_customer, current_user, hash_password, limiter, verify_password,
)
from app.services import cart as cart_svc
from app.services import catalog, delivery, orders, preferences, shipments, support
from app.services.common import ServiceError, audit

router = APIRouter()


# ------------------------------------------------------------------ auth
class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=200)


class RegisterIn(LoginIn):
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=200)
    preferred_language: Literal["en", "ar", "fr", "ar-LB"] = "en"


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role.name, "preferred_language": u.preferred_language}


@router.post("/auth/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    limiter.check(f"login:{client_ip(request)}", get_settings().rate_limit_login_per_minute)
    u = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if not u or not u.is_active or not verify_password(body.password, u.password_hash):
        audit(db, "auth.login_failed", actor_user_id=None, actor_type="anonymous", details={"email": body.email}, ip=client_ip(request))
        db.commit()
        raise HTTPException(401, "Invalid email or password")
    audit(db, "auth.login", actor_user_id=u.id, actor_type=u.role.name, ip=client_ip(request))
    db.commit()
    return {"token": create_token(u), "user": user_out(u)}


@router.post("/auth/register")
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    limiter.check(f"register:{client_ip(request)}", 5)
    if db.scalar(select(User).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(409, "An account with this email already exists")
    role = db.scalar(select(Role).where(Role.name == "customer"))
    u = User(email=body.email.lower(), password_hash=hash_password(body.password), full_name=body.full_name, role_id=role.id,
             preferred_language=body.preferred_language)
    db.add(u)
    db.flush()
    c = Customer(user_id=u.id, notification_prefs={"shipping_updates": True, "back_in_stock": True, "promotions": False})
    db.add(c)
    db.flush()
    db.add(Cart(customer_id=c.id))
    audit(db, "auth.register", actor_user_id=u.id, actor_type="customer", ip=client_ip(request))
    db.commit()
    db.refresh(u)
    return {"token": create_token(u), "user": user_out(u)}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return user_out(user)


# ------------------------------------------------------------------ catalog
@router.get("/categories")
def categories(db: Session = Depends(get_db)):
    return catalog.list_categories(db)


@router.get("/products")
def products(q: str | None = None, category: str | None = None, gender: str | None = None, min_price: float | None = None,
             max_price: float | None = None, color: str | None = None, size: str | None = None, sort: str = "relevance",
             on_sale: bool | None = None, in_stock: bool = True, page: int = 1, page_size: int = 24, db: Session = Depends(get_db)):
    page_size = max(1, min(page_size, 48))
    res = catalog.search_products(db, query=q, category=category, gender=gender, min_price=min_price, max_price=max_price,
                                  colors=[c for c in (color or "").split(",") if c] or None, size=size, sort=sort, on_sale=on_sale,
                                  in_stock_only=in_stock, limit=page_size, offset=(max(page, 1) - 1) * page_size)
    return {"total": res["total"], "page": page, "page_size": page_size, "items": res["items"]}


class VisualSearchIn(BaseModel):
    attachment_id: int
    max_price: float | None = Field(None, ge=0)


@router.post("/products/visual-search")
def visual_search(body: VisualSearchIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    """Find similar products from a photo uploaded via /api/chat/attachments."""
    from app.agent.llm import LLMError
    from app.services.visual_search import visual_search as vs
    limiter.check(f"visual:{c.id}", 10)
    try:
        return vs(db, c, body.attachment_id, max_price=body.max_price)
    except LLMError:
        raise HTTPException(503, "Photo search is temporarily unavailable. Please try again in a minute.")


@router.get("/products/{product_id}")
def product(product_id: int, db: Session = Depends(get_db)):
    return catalog.product_detail(catalog.get_product(db, product_id))


@router.get("/products/{product_id}/reviews")
def product_reviews(product_id: int, limit: int = 10, db: Session = Depends(get_db)):
    return catalog.reviews_for(db, product_id, min(limit, 50))


@router.get("/products/{product_id}/related")
def related(product_id: int, db: Session = Depends(get_db)):
    return {"similar": catalog.recommend(db, mode="similar", product_id=product_id, limit=4)["items"],
            "complementary": catalog.recommend(db, mode="complementary", product_id=product_id, limit=4)["items"]}


# ------------------------------------------------------------------ cart
class CartAddIn(BaseModel):
    variant_id: int
    quantity: int = Field(1, ge=1, le=20)


class CartUpdateIn(BaseModel):
    quantity: int | None = Field(None, ge=1, le=20)
    size: str | None = None
    color: str | None = None


@router.get("/cart")
def get_cart(address_id: int | None = None, method: str = "standard", c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    return cart_svc.view_cart(db, c.id, address_id=address_id, method_code=method)


@router.post("/cart/items")
def add_cart(body: CartAddIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = cart_svc.add_item(db, c, body.variant_id, body.quantity)
    db.commit()
    return r


@router.patch("/cart/items/{item_id}")
def update_cart(item_id: int, body: CartUpdateIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = cart_svc.update_item(db, c, item_id, quantity=body.quantity, size=body.size, color=body.color)
    db.commit()
    return r


@router.delete("/cart/items/{item_id}")
def delete_cart(item_id: int, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = cart_svc.remove_items(db, c, [item_id])
    db.commit()
    return r


class PromoIn(BaseModel):
    code: str | None = Field(None, max_length=32)


@router.post("/cart/promo")
def promo(body: PromoIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = cart_svc.set_promo(db, c, body.code)
    db.commit()
    return r


# ------------------------------------------------------------------ checkout
@router.get("/checkout/estimates")
def estimates(address_id: int, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    from app.models import ShippingMethod
    addr = orders._customer_address(db, c.id, address_id)
    zone = delivery.zone_for_address(db, addr)
    view = cart_svc.view_cart(db, c.id, address_id=address_id)
    whs = {i["warehouse_id"] for i in view["items"]}
    if not whs:
        return {"options": []}
    out = []
    for m in db.scalars(select(ShippingMethod).where(ShippingMethod.is_active.is_(True)).order_by(ShippingMethod.id)):
        e = delivery.estimate_for(db, zone, whs, m)
        v = cart_svc.view_cart(db, c.id, address_id=address_id, method_code=m.code)
        out.append({"method": m.code, "name": m.name, "fee": v["shipping_fee"], "estimated_from": e["estimated_from"].isoformat(),
                    "estimated_to": e["estimated_to"].isoformat(), "supports_slot": m.supports_slot})
    return {"zone": zone.code, "zone_name": zone.name, "options": out,
            "payment_options": orders.payment_options(addr.country, __import__("decimal").Decimal(str(view["total"])))}


@router.get("/checkout/slots")
def checkout_slots(address_id: int, date_from: dt.date | None = None, date_to: dt.date | None = None, part_of_day: str | None = None,
                   c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    addr = orders._customer_address(db, c.id, address_id)
    zone = delivery.zone_for_address(db, addr)
    view = cart_svc.view_cart(db, c.id, address_id=address_id)
    whs = {i["warehouse_id"] for i in view["items"]}
    if not whs:
        raise ServiceError("cart_empty", "Your cart is empty.")
    r = delivery.available_slots(db, zone, whs, date_from=date_from, date_to=date_to, part_of_day=part_of_day, limit=60)
    db.commit()
    return r


class QuoteIn(BaseModel):
    address_id: int
    shipping_method: Literal["standard", "express", "scheduled"]
    slot_id: int | None = None
    payment_method: Literal["cod", "card_sim"] | None = None
    promo_code: str | None = None
    delivery_instructions: str | None = Field(None, max_length=300)
    hold_token: str | None = None


@router.post("/checkout/quote")
def checkout_quote(body: QuoteIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    token = body.hold_token or uuid.uuid4().hex
    if body.shipping_method == "scheduled" and body.slot_id:
        delivery.hold_slot(db, c.id, body.slot_id, token)
    q = orders.build_quote(db, c, address_id=body.address_id, method_code=body.shipping_method, payment_method=body.payment_method,
                           slot_id=body.slot_id, promo_code=body.promo_code, delivery_instructions=body.delivery_instructions, hold_token=token)
    db.commit()
    return {"quote": q, "hold_token": token}


class ConfirmIn(BaseModel):
    quote: dict
    hold_token: str | None = None


@router.post("/checkout/confirm")
def checkout_confirm(body: ConfirmIn, idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=80),
                     c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = orders.confirm_order(db, c, body.quote, idempotency_key=idempotency_key, hold_token=body.hold_token, placed_via="web")
    db.commit()
    return r


# ------------------------------------------------------------------ orders & shipments
@router.get("/orders")
def my_orders(c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    return orders.list_orders(db, c.id, 50)


@router.get("/orders/{num}")
def my_order(num: str, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    o = orders.get_owned_order(db, c.id, num)
    return {**orders.order_view(db, o), "eligibility": orders.eligibility(db, o)}


@router.get("/orders/{num}/slots")
def order_slots(num: str, date_from: dt.date | None = None, part_of_day: str | None = None, c: Customer = Depends(current_customer),
                db: Session = Depends(get_db)):
    return shipments.slots_for_order(db, c, num, date_from=date_from, date_to=None, part_of_day=part_of_day)


class SlotIn(BaseModel):
    slot_id: int


@router.post("/orders/{num}/reschedule")
def order_reschedule(num: str, body: SlotIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = shipments.reschedule(db, c, num, body.slot_id)
    db.commit()
    return r


class AddrIn(BaseModel):
    address_id: int


@router.post("/orders/{num}/address")
def order_address(num: str, body: AddrIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = shipments.update_address(db, c, num, body.address_id)
    db.commit()
    return r


class InstrIn(BaseModel):
    instructions: str = Field(..., min_length=1, max_length=300)


@router.post("/orders/{num}/instructions")
def order_instructions(num: str, body: InstrIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = shipments.add_instructions(db, c, num, body.instructions)
    db.commit()
    return r


class CancelIn(BaseModel):
    reason: str | None = Field(None, max_length=200)


@router.post("/orders/{num}/cancel")
def order_cancel(num: str, body: CancelIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = orders.cancel_order(db, c, num, body.reason)
    db.commit()
    return r


class ModifyIn(BaseModel):
    operations: list[dict]
    expected_total: float | None = None


@router.post("/orders/{num}/modify/preview")
def order_modify_preview(num: str, body: ModifyIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    return orders.preview_modification(db, c, num, body.operations)


@router.post("/orders/{num}/modify/apply")
def order_modify_apply(num: str, body: ModifyIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    if body.expected_total is None:
        raise HTTPException(422, "expected_total is required (from the preview)")
    r = orders.apply_modification(db, c, num, body.operations, body.expected_total)
    db.commit()
    return r


@router.get("/orders/{num}/return-eligibility")
def return_el(num: str, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    return support.return_eligibility(db, c, num)


class ReturnIn(BaseModel):
    order_number: str
    order_item_id: int
    reason: str
    quantity: int = Field(1, ge=1, le=20)
    details: str | None = Field(None, max_length=1000)


@router.post("/returns")
def create_return(body: ReturnIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = support.request_return(db, c, body.order_number, body.order_item_id, body.reason, body.quantity, body.details)
    db.commit()
    return r


@router.get("/returns")
def my_returns(c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    rows = db.scalars(select(ReturnRequest).where(ReturnRequest.customer_id == c.id).order_by(ReturnRequest.id.desc())).all()
    from app.models import Order, OrderItem
    return [{"rma_number": r.rma_number, "status": r.status, "reason": r.reason, "quantity": r.quantity,
             "estimated_refund": float(r.estimated_refund), "created_at": r.created_at.isoformat(),
             "order_number": db.get(Order, r.order_id).order_number, "item": db.get(OrderItem, r.order_item_id).product_name} for r in rows]


class ProblemIn(BaseModel):
    problem_type: str
    description: str = Field(..., min_length=3, max_length=2000)


@router.post("/orders/{num}/problem")
def order_problem(num: str, body: ProblemIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = support.report_problem(db, c, num, body.problem_type, body.description)
    db.commit()
    return r


class TicketIn(BaseModel):
    subject: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=3, max_length=4000)
    category: str = "other"
    order_number: str | None = None


def ticket_out(db: Session, t: SupportTicket, with_messages: bool = False) -> dict:
    from app.models import Order
    d = {"ticket_number": t.ticket_number, "subject": t.subject, "category": t.category, "status": t.status, "priority": t.priority,
         "is_handoff": t.is_handoff, "created_at": t.created_at.isoformat(), "updated_at": t.updated_at.isoformat(),
         "order_number": db.get(Order, t.order_id).order_number if t.order_id else None}
    if with_messages:
        d["messages"] = [{"author_type": m.author_type, "body": m.body, "created_at": m.created_at.isoformat()} for m in t.messages]
    return d


@router.post("/support/tickets")
def new_ticket(body: TicketIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    t = support.create_ticket(db, c, subject=body.subject, category=body.category, description=body.description, order_number=body.order_number)
    db.commit()
    return ticket_out(db, t)


@router.get("/support/tickets")
def my_tickets(c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    return [ticket_out(db, t) for t in db.scalars(select(SupportTicket).where(SupportTicket.customer_id == c.id).order_by(SupportTicket.id.desc()))]


def _my_ticket(db, c, num) -> SupportTicket:
    t = db.scalar(select(SupportTicket).where(SupportTicket.ticket_number == num))
    if not t or t.customer_id != c.id:
        raise HTTPException(404, "Ticket not found")
    return t


@router.get("/support/tickets/{num}")
def my_ticket(num: str, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    return ticket_out(db, _my_ticket(db, c, num), True)


class TicketMsgIn(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)


@router.post("/support/tickets/{num}/messages")
def my_ticket_reply(num: str, body: TicketMsgIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    t = _my_ticket(db, c, num)
    db.add(TicketMessage(ticket_id=t.id, author_type="customer", body=body.body))
    if t.status in ("resolved", "pending"):
        t.status = "open"
    db.commit()
    return ticket_out(db, t, True)


# ------------------------------------------------------------------ profile, preferences, notifications
def address_out(db, a: Address) -> dict:
    try:
        z = delivery.zone_for_address(db, a)
        zone = {"zone": z.code, "zone_name": z.name, "covered": True}
    except ServiceError:
        zone = {"covered": False}
    return {"id": a.id, "label": a.label, "recipient": a.recipient, "line1": a.line1, "line2": a.line2, "city": a.city,
            "country": a.country, "phone": a.phone, "is_default": a.is_default, **zone}


@router.get("/profile")
def profile(c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    from app.services.notifications import prefs_for
    return {"user": user_out(c.user), "timezone": c.timezone, "phone": c.phone, "memory_consent": c.memory_consent,
            "history_consent": c.history_consent, "notification_prefs": prefs_for(c),
            "addresses": [address_out(db, a) for a in c.addresses]}


class ProfileIn(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=120)
    preferred_language: Literal["en", "ar", "fr", "ar-LB"] | None = None
    memory_consent: bool | None = None
    history_consent: bool | None = None
    notification_prefs: dict[str, bool] | None = None


@router.put("/profile")
def update_profile(body: ProfileIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    if body.full_name:
        c.user.full_name = body.full_name
    if body.preferred_language:
        c.user.preferred_language = body.preferred_language
    if body.memory_consent is not None:
        c.memory_consent = body.memory_consent
        if not body.memory_consent:
            preferences.delete_pref(db, c, None)
    if body.history_consent is not None:
        c.history_consent = body.history_consent
    if body.notification_prefs is not None:
        allowed = {"shipping_updates", "back_in_stock", "promotions"}
        c.notification_prefs = {**(c.notification_prefs or {}), **{k: bool(v) for k, v in body.notification_prefs.items() if k in allowed}}
    audit(db, "profile.update", actor_user_id=c.user_id, actor_type="customer", details=body.model_dump(exclude_none=True))
    db.commit()
    return profile(c, db)


class AddressIn(BaseModel):
    label: str = Field(..., min_length=1, max_length=40)
    recipient: str = Field(..., min_length=2, max_length=120)
    line1: str = Field(..., min_length=3, max_length=200)
    line2: str | None = Field(None, max_length=200)
    city: str = Field(..., min_length=2, max_length=80)
    country: Literal["LB", "AE", "FR"]
    phone: str | None = Field(None, max_length=40)
    is_default: bool = False


@router.post("/profile/addresses")
def add_address(body: AddressIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    a = Address(customer_id=c.id, **body.model_dump())
    try:
        a.zone_id = delivery.zone_for_address(db, a).id
    except ServiceError as e:
        raise HTTPException(422, e.message)
    if body.is_default:
        for other in c.addresses:
            other.is_default = False
    db.add(a)
    db.commit()
    return address_out(db, a)


@router.get("/profile/preferences")
def get_preferences(c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    return preferences.get_prefs(db, c)


class PrefIn(BaseModel):
    key: str
    value: str | float | list[str]


@router.put("/profile/preferences")
def put_preference(body: PrefIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = preferences.set_pref(db, c, body.key, body.value)
    db.commit()
    return r


@router.delete("/profile/preferences/{key}")
def delete_preference(key: str, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    r = preferences.delete_pref(db, c, None if key == "_all" else key)
    db.commit()
    return r


@router.get("/notifications")
def notifications(c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    rows = db.scalars(select(Notification).where(Notification.customer_id == c.id).order_by(Notification.id.desc()).limit(50)).all()
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.customer_id == c.id, Notification.read_at.is_(None)))
    return {"unread": unread, "items": [{"id": n.id, "type": n.type, "title": n.title, "body": n.body, "data": n.data,
                                         "read": n.read_at is not None, "created_at": n.created_at.isoformat()} for n in rows]}


@router.post("/notifications/{nid}/read")
def read_notification(nid: int, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    n = db.get(Notification, nid)
    if not n or n.customer_id != c.id:
        raise HTTPException(404, "Not found")
    n.read_at = n.read_at or dt.datetime.now(dt.timezone.utc)
    db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
def read_all(c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    db.query(Notification).filter(Notification.customer_id == c.id, Notification.read_at.is_(None)).update(
        {Notification.read_at: dt.datetime.now(dt.timezone.utc)})
    db.commit()
    return {"ok": True}


@router.get("/zones")
def zones(db: Session = Depends(get_db)):
    return [{"code": z.code, "name": z.name, "country": z.country, "cities": z.cities} for z in db.scalars(select(DeliveryZone))]
