"""Shopping cart and deterministic pricing (subtotal, promotions, shipping fees, totals)."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.models import (
    Address, Cart, CartItem, Customer, DeliveryZone, Order, Product, ProductVariant, Promotion, ShippingMethod,
)
from app.services import catalog, delivery
from app.services.common import ServiceError, audit, fmt_money, money, utcnow

MAX_QTY = 20


def get_cart(db: Session, customer_id: int, lock: bool = False) -> Cart:
    q = select(Cart).where(Cart.customer_id == customer_id)
    if lock:
        q = q.with_for_update(of=Cart)
    cart = db.scalar(q)
    if not cart:
        cart = Cart(customer_id=customer_id)
        db.add(cart)
        db.flush()
    return cart


def _variant(db: Session, variant_id: int) -> ProductVariant:
    v = db.scalar(select(ProductVariant).where(ProductVariant.id == variant_id)
                  .options(selectinload(ProductVariant.inventory), selectinload(ProductVariant.product)))
    if not v or not v.is_active or not v.product.is_active:
        raise ServiceError("variant_not_found", "That product option is not available.", status=404)
    return v


def shipping_fee(method: ShippingMethod, zone: DeliveryZone, merch_after_discount: Decimal, free_shipping_promo: bool) -> Decimal:
    fee = money(Decimal(method.base_fee) * Decimal(zone.fee_multiplier))
    if method.free_shipping_eligible and (merch_after_discount >= Decimal(str(get_settings().free_shipping_threshold)) or free_shipping_promo):
        return Decimal("0.00")
    return fee


def validate_promo(db: Session, customer_id: int, code: str, lines: list[dict], subtotal: Decimal) -> dict:
    code = (code or "").strip().upper()
    promo = db.scalar(select(Promotion).where(func.upper(Promotion.code) == code))
    if not promo or not promo.is_active:
        return {"valid": False, "code": code, "reason": "This promotion code does not exist or is not active."}
    now = utcnow()
    if not (promo.starts_at <= now <= promo.ends_at):
        return {"valid": False, "code": code, "reason": "This promotion code has expired or has not started yet."}
    used = db.scalar(select(func.count()).select_from(Order).where(Order.customer_id == customer_id,
                                                                   func.upper(Order.promo_code) == code,
                                                                   Order.status != "cancelled"))
    if used >= promo.max_uses_per_customer:
        return {"valid": False, "code": code, "reason": "You have already used this promotion code."}
    if subtotal < Decimal(promo.min_subtotal):
        return {"valid": False, "code": code,
                "reason": f"This code needs a subtotal of at least ${fmt_money(promo.min_subtotal):.2f}.",
                "amount_missing": fmt_money(Decimal(promo.min_subtotal) - subtotal)}
    discount = Decimal("0")
    free_ship = False
    if promo.kind == "percent":
        eligible = sum((Decimal(str(l["line_total"])) for l in lines
                        if l["discount_eligible"] and (promo.category_id is None or l["category_id"] == promo.category_id)), Decimal("0"))
        if eligible == 0:
            return {"valid": False, "code": code, "reason": "No items in the cart are eligible for this code."}
        discount = money(eligible * Decimal(promo.value) / 100)
    elif promo.kind == "fixed":
        discount = min(money(promo.value), subtotal)
    elif promo.kind == "free_shipping":
        free_ship = True
    return {"valid": True, "code": promo.code, "description": promo.description, "discount": fmt_money(discount),
            "free_shipping": free_ship, "_discount": discount}


def price_lines(db: Session, items: list[tuple[ProductVariant, int]]) -> list[dict]:
    lines = []
    for v, qty in items:
        p = v.product
        unit = catalog.unit_price(p)
        avail = catalog.variant_available(v)
        lines.append({"variant_id": v.id, "product_id": p.id, "name": p.name, "size": v.size, "color": v.color,
                      "color_hex": v.color_hex, "quantity": qty, "unit_price": fmt_money(unit),
                      "original_unit_price": fmt_money(p.base_price), "line_total": fmt_money(unit * qty),
                      "available": avail, "stock_ok": avail >= qty, "discount_eligible": p.discount_eligible,
                      "category_id": p.category_id, "warehouse_id": p.warehouse_id,
                      "image_url": catalog.image_url(p, v.color_hex)})
    return lines


def compute_totals(db: Session, customer_id: int, lines: list[dict], *, zone: DeliveryZone | None,
                   method: ShippingMethod | None, promo_code: str | None) -> dict:
    subtotal = sum((Decimal(str(l["line_total"])) for l in lines), Decimal("0"))
    promo = None
    discount = Decimal("0")
    free_ship_promo = False
    if promo_code and lines:
        promo = validate_promo(db, customer_id, promo_code, lines, subtotal)
        if promo["valid"]:
            discount = promo.pop("_discount")
            free_ship_promo = promo["free_shipping"]
    after = subtotal - discount
    threshold = Decimal(str(get_settings().free_shipping_threshold))
    fee = None
    if zone and method and lines:
        fee = shipping_fee(method, zone, after, free_ship_promo)
    total = after + (fee or Decimal("0"))
    return {
        "subtotal": fmt_money(subtotal), "discount": fmt_money(discount), "promo": promo,
        "shipping_method": method.code if method else None,
        "shipping_fee": fmt_money(fee) if fee is not None else None,
        "total": fmt_money(total), "currency": get_settings().currency,
        "free_shipping": {"threshold": float(threshold), "qualifies": after >= threshold or free_ship_promo,
                          "amount_remaining": fmt_money(max(threshold - after, Decimal("0"))),
                          "applies_to": ["standard", "scheduled"]},
        "totals_computed_by": "backend",
    }


def default_address(db: Session, customer_id: int) -> Address | None:
    return db.scalar(select(Address).where(Address.customer_id == customer_id)
                     .order_by(Address.is_default.desc(), Address.id).limit(1))


def view_cart(db: Session, customer_id: int, *, address_id: int | None = None, method_code: str | None = "standard",
              promo_code: str | None = None) -> dict:
    cart = get_cart(db, customer_id)
    items = db.scalars(select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.id)
                       .options(selectinload(CartItem.variant).selectinload(ProductVariant.inventory),
                                selectinload(CartItem.variant).selectinload(ProductVariant.product))).all()
    lines = price_lines(db, [(i.variant, i.quantity) for i in items])
    for line, it in zip(lines, items):
        line["cart_item_id"] = it.id
    addr = None
    if address_id:
        addr = db.get(Address, address_id)
        if not addr or addr.customer_id != customer_id:
            raise ServiceError("address_not_found", "Address not found on your account.", status=404)
    else:
        addr = default_address(db, customer_id)
    zone = None
    if addr:
        try:
            zone = delivery.zone_for_address(db, addr)
        except ServiceError:
            zone = None
    method = db.scalar(select(ShippingMethod).where(ShippingMethod.code == (method_code or "standard")))
    totals = compute_totals(db, customer_id, lines, zone=zone, method=method, promo_code=promo_code or cart.promo_code)
    return {"cart_id": cart.id, "items": lines, "item_count": sum(l["quantity"] for l in lines),
            "address_used_for_shipping_estimate": {"address_id": addr.id, "label": addr.label, "city": addr.city} if addr else None,
            "stock_issues": [l for l in lines if not l["stock_ok"]], **totals}


def add_item(db: Session, customer: Customer, variant_id: int, quantity: int = 1, *, actor: str = "customer") -> dict:
    if not 1 <= quantity <= MAX_QTY:
        raise ServiceError("invalid_quantity", f"Quantity must be between 1 and {MAX_QTY}.")
    v = _variant(db, variant_id)
    cart = get_cart(db, customer.id, lock=True)
    item = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.variant_id == v.id))
    new_qty = quantity + (item.quantity if item else 0)
    avail = catalog.variant_available(v)
    if avail <= 0:
        raise ServiceError("out_of_stock", f"{v.product.name} ({v.size}, {v.color}) is out of stock.")
    if new_qty > min(avail, MAX_QTY):
        raise ServiceError("insufficient_stock", f"Only {avail} available for {v.product.name} ({v.size}, {v.color}).", available=avail)
    if item:
        item.quantity = new_qty
    else:
        db.add(CartItem(cart_id=cart.id, variant_id=v.id, quantity=quantity))
    cart.updated_at = utcnow()
    audit(db, "cart.add", actor_user_id=customer.user_id, actor_type=actor, entity_type="variant", entity_id=v.id, details={"qty": quantity})
    db.flush()
    return {"added": {"variant_id": v.id, "product_id": v.product_id, "name": v.product.name, "size": v.size,
                      "color": v.color, "quantity_in_cart": new_qty}}


def _item(db: Session, customer_id: int, cart_item_id: int) -> CartItem:
    item = db.get(CartItem, cart_item_id)
    cart = get_cart(db, customer_id)
    if not item or item.cart_id != cart.id:
        raise ServiceError("cart_item_not_found", "That item is not in your cart.", status=404)
    return item


def update_item(db: Session, customer: Customer, cart_item_id: int, *, quantity: int | None = None, size: str | None = None,
                color: str | None = None, actor: str = "customer") -> dict:
    item = _item(db, customer.id, cart_item_id)
    v = item.variant
    if size or color:
        nv = catalog.resolve_variant(db, v.product_id, size or v.size, color or v.color)
        if nv.id != v.id:
            existing = db.scalar(select(CartItem).where(CartItem.cart_id == item.cart_id, CartItem.variant_id == nv.id))
            qty = quantity or item.quantity
            if catalog.variant_available(nv) < qty + (existing.quantity if existing else 0):
                raise ServiceError("insufficient_stock", f"{nv.product.name} in {nv.size}/{nv.color} has only "
                                   f"{catalog.variant_available(nv)} available.", available=catalog.variant_available(nv))
            if existing:
                existing.quantity += qty
                db.delete(item)
                item = existing
            else:
                item.variant_id = nv.id
                item.quantity = qty
            v = nv
    if quantity is not None and not (size or color):
        if not 1 <= quantity <= MAX_QTY:
            raise ServiceError("invalid_quantity", f"Quantity must be between 1 and {MAX_QTY}.")
        avail = catalog.variant_available(v)
        if quantity > avail:
            raise ServiceError("insufficient_stock", f"Only {avail} available.", available=avail)
        item.quantity = quantity
    audit(db, "cart.update", actor_user_id=customer.user_id, actor_type=actor, entity_type="cart_item", entity_id=item.id,
          details={"quantity": quantity, "size": size, "color": color})
    db.flush()
    return {"updated": {"cart_item_id": item.id, "variant_id": v.id, "name": v.product.name, "size": v.size,
                        "color": v.color, "quantity": item.quantity}}


def remove_items(db: Session, customer: Customer, cart_item_ids: list[int], actor: str = "customer") -> dict:
    removed = []
    for cid in cart_item_ids:
        item = _item(db, customer.id, cid)
        removed.append({"cart_item_id": item.id, "name": item.variant.product.name, "size": item.variant.size,
                        "color": item.variant.color})
        db.delete(item)
    audit(db, "cart.remove", actor_user_id=customer.user_id, actor_type=actor, details={"ids": cart_item_ids})
    db.flush()
    return {"removed": removed}


def set_promo(db: Session, customer: Customer, code: str | None) -> dict:
    cart = get_cart(db, customer.id)
    if not code:
        cart.promo_code = None
        return {"promo_code": None}
    view = view_cart(db, customer.id, promo_code=code)
    if not view["promo"] or not view["promo"]["valid"]:
        raise ServiceError("promo_invalid", (view["promo"] or {}).get("reason", "Code not valid."))
    cart.promo_code = view["promo"]["code"]
    return {"promo_code": cart.promo_code, "promo": view["promo"]}


def clear_cart(db: Session, customer_id: int) -> None:
    cart = get_cart(db, customer_id)
    db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()
    cart.promo_code = None
