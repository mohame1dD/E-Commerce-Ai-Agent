"""Product catalog: hybrid search (semantic + full-text + structured filters), details, comparison,
inventory and recommendations."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Category, DeliveryZone, Inventory, Product, ProductVariant, Review, ShippingMethod, Warehouse,
)
from app.services import delivery
from app.services.common import ServiceError, fmt_money, money
from app.services.embeddings import embed

SORTS = {"relevance", "price_asc", "price_desc", "rating", "newest", "discount"}


def unit_price(p: Product) -> Decimal:
    return money(Decimal(p.base_price) * (1 - Decimal(p.discount_pct) / 100))


def image_url(p: Product, color_hex: str | None = None) -> str:
    hexv = (color_hex or p.image_style.get("hex", "#888888")).lstrip("#")
    return f"/api/images/product/{p.id}.svg?c={hexv}"


def variant_available(v: ProductVariant) -> int:
    return sum(max(i.on_hand - i.reserved, 0) for i in v.inventory) if v.is_active else 0


def product_summary(p: Product, *, delivery_info: dict | None = None) -> dict:
    colors: dict[str, str] = {}
    sizes: list[str] = []
    in_stock = False
    for v in p.variants:
        colors.setdefault(v.color, v.color_hex)
        if v.size not in sizes:
            sizes.append(v.size)
        if variant_available(v) > 0:
            in_stock = True
    d = {
        "product_id": p.id, "sku": p.sku, "name": p.name, "category": p.category.name, "category_slug": p.category.slug,
        "gender": p.gender, "price": fmt_money(unit_price(p)), "original_price": fmt_money(p.base_price),
        "discount_pct": float(p.discount_pct), "on_sale": float(p.discount_pct) > 0,
        "rating": float(p.rating), "review_count": p.review_count,
        "colors": [{"name": k, "hex": v} for k, v in colors.items()], "sizes": sizes, "in_stock": in_stock,
        "image_url": image_url(p), "image_is_illustrative": True,
        "short_description": p.description[:160] + ("..." if len(p.description) > 160 else ""),
        "ships_from": p.warehouse.code,
    }
    if delivery_info:
        d["delivery"] = delivery_info
    return d


def product_detail(p: Product) -> dict:
    d = product_summary(p)
    d.update({
        "description": p.description, "specs": p.specs, "occasions": p.occasions,
        "discount_eligible": p.discount_eligible, "final_sale": bool(p.specs.get("final_sale")),
        "variants": [{"variant_id": v.id, "sku": v.sku, "size": v.size, "color": v.color, "color_hex": v.color_hex,
                      "available": variant_available(v), "image_url": image_url(p, v.color_hex)} for v in p.variants if v.is_active],
    })
    return d


def _load(db: Session, ids: list[int]) -> dict[int, Product]:
    if not ids:
        return {}
    rows = db.scalars(select(Product).where(Product.id.in_(ids), Product.is_active.is_(True))
                      .options(selectinload(Product.variants).selectinload(ProductVariant.inventory))).all()
    return {p.id: p for p in rows}


def get_product(db: Session, product_id: int) -> Product:
    p = _load(db, [product_id]).get(product_id)
    if not p:
        raise ServiceError("product_not_found", f"Product {product_id} does not exist.", status=404)
    return p


def fastest_arrival_by_warehouse(db: Session, zone: DeliveryZone) -> dict[int, dict]:
    """For each warehouse: the latest guaranteed-ish arrival using the fastest method, and earliest open slot."""
    out = {}
    methods = db.scalars(select(ShippingMethod).where(ShippingMethod.is_active.is_(True))).all()
    for wh in db.scalars(select(Warehouse)).all():
        best = None
        for m in methods:
            if m.code == "scheduled":
                continue
            try:
                est = delivery.estimate_for(db, zone, {wh.id}, m)
            except ServiceError:
                continue
            if best is None or est["estimated_to"] < best["estimated_to"]:
                best = est
        slot_date = None
        if zone.supports_slots:
            try:
                res = delivery.available_slots(db, zone, {wh.id}, limit=1)
                if res["slots"]:
                    slot_date = dt.date.fromisoformat(res["slots"][0]["date"])
            except ServiceError:
                pass
        if best:
            out[wh.id] = {"fastest_method": best["method"], "estimated_from": best["estimated_from"],
                          "estimated_to": best["estimated_to"], "earliest_scheduled_slot_date": slot_date}
    return out


def search_products(db: Session, *, query: str | None = None, category: str | None = None, gender: str | None = None,
                    min_price: float | None = None, max_price: float | None = None, colors: list[str] | None = None,
                    size: str | None = None, in_stock_only: bool = True, on_sale: bool | None = None,
                    occasion: str | None = None, min_rating: float | None = None, sort: str = "relevance",
                    deliver_by: dt.date | None = None, zone: DeliveryZone | None = None,
                    exclude_ids: list[int] | None = None, limit: int = 6, offset: int = 0) -> dict:
    limit = max(1, min(limit, 48))
    sort = sort if sort in SORTS else "relevance"
    params: dict = {}
    where = ["p.is_active"]
    price_expr = "ROUND(p.base_price * (1 - p.discount_pct / 100), 2)"
    if category:
        where.append("(c.slug = :cat OR c.name ILIKE :catname)")
        params.update(cat=category, catname=category)
    if gender in ("men", "women"):
        where.append("p.gender IN (:gender, 'unisex')")
        params["gender"] = gender
    if min_price is not None:
        where.append(f"{price_expr} >= :minp")
        params["minp"] = min_price
    if max_price is not None:
        where.append(f"{price_expr} <= :maxp")
        params["maxp"] = max_price
    if on_sale:
        where.append("p.discount_pct > 0")
    if min_rating:
        where.append("p.rating >= :minr")
        params["minr"] = min_rating
    if occasion:
        where.append(":occ = ANY(p.occasions)")
        params["occ"] = occasion.lower()
    if exclude_ids:
        where.append("NOT (p.id = ANY(:excl))")
        params["excl"] = list(exclude_ids)
    vfilters = []
    if colors:
        ors = []
        for i, c in enumerate(colors[:5]):
            ors.append(f"v.color ILIKE :col{i}")
            params[f"col{i}"] = c.strip()
        vfilters.append("(" + " OR ".join(ors) + ")")
    if size:
        vfilters.append("v.size ILIKE :size")
        params["size"] = size.strip()
    stock_clause = "AND EXISTS (SELECT 1 FROM inventory i WHERE i.variant_id = v.id AND i.on_hand - i.reserved > 0)" if in_stock_only else ""
    if vfilters or in_stock_only:
        where.append(f"EXISTS (SELECT 1 FROM product_variants v WHERE v.product_id = p.id AND v.is_active "
                     f"{'AND ' + ' AND '.join(vfilters) if vfilters else ''} {stock_clause})")

    delivery_map: dict[int, dict] = {}
    if deliver_by is not None:
        zone = zone or db.scalar(select(DeliveryZone).where(DeliveryZone.code == "LB-GBEY"))
        delivery_map = fastest_arrival_by_warehouse(db, zone)
        feasible = [wid for wid, info in delivery_map.items()
                    if info["estimated_to"] <= deliver_by or (info["earliest_scheduled_slot_date"] and info["earliest_scheduled_slot_date"] <= deliver_by)]
        if not feasible:
            return {"total": 0, "items": [], "note": f"No warehouse can deliver to {zone.name} by {deliver_by.isoformat()}."}
        where.append("p.warehouse_id = ANY(:whs)")
        params["whs"] = feasible

    score = "0"
    q = (query or "").strip()
    if q:
        params["qvec"] = str(embed(q))
        words = [w for w in re.findall(r"\w+", q.lower()) if len(w) > 1][:10]
        params["tsq"] = " | ".join(words)
        ts = "ts_rank(p.search_tsv, to_tsquery('simple', :tsq))" if words else "0"
        score = f"(0.55 * (1 - (p.embedding <=> CAST(:qvec AS vector))) + 0.45 * LEAST({ts} * 4, 1))"
    order = {
        "relevance": f"{score} DESC, p.rating DESC" if q else "p.rating DESC, p.review_count DESC",
        "price_asc": f"{price_expr} ASC", "price_desc": f"{price_expr} DESC", "rating": "p.rating DESC, p.review_count DESC",
        "newest": "p.created_at DESC, p.id DESC", "discount": "p.discount_pct DESC",
    }[sort]
    base = f"FROM products p JOIN categories c ON c.id = p.category_id WHERE {' AND '.join(where)}"
    total = db.execute(text(f"SELECT COUNT(*) {base}"), params).scalar_one()
    min_score_clause = ""
    rows = db.execute(text(f"SELECT p.id, {score} AS score {base} {min_score_clause} ORDER BY {order} LIMIT :lim OFFSET :off"),
                      {**params, "lim": limit, "off": offset}).all()
    ids = [r[0] for r in rows]
    prods = _load(db, ids)
    items = []
    for pid in ids:
        p = prods[pid]
        info = None
        if deliver_by is not None and p.warehouse_id in delivery_map:
            m = delivery_map[p.warehouse_id]
            info = {"fastest_method": m["fastest_method"], "estimated_arrival_by": m["estimated_to"].isoformat(),
                    "earliest_scheduled_slot_date": m["earliest_scheduled_slot_date"].isoformat() if m["earliest_scheduled_slot_date"] else None,
                    "is_estimate": True}
        items.append(product_summary(p, delivery_info=info))
    return {"total": total, "items": items}


def compare_products(db: Session, product_ids: list[int]) -> dict:
    if not 2 <= len(product_ids) <= 4:
        raise ServiceError("invalid_comparison", "Compare between 2 and 4 products.")
    prods = _load(db, product_ids)
    missing = [i for i in product_ids if i not in prods]
    if missing:
        raise ServiceError("product_not_found", f"Products not found: {missing}")
    rows = [product_detail(prods[i]) for i in product_ids]
    spec_keys: list[str] = []
    for r in rows:
        for k in r["specs"]:
            if k not in spec_keys and k != "final_sale":
                spec_keys.append(k)
    return {"products": [{k: r[k] for k in ("product_id", "name", "price", "original_price", "rating", "review_count",
                                              "sizes", "colors", "in_stock", "image_url", "ships_from", "specs")} for r in rows],
            "attributes": ["price", "rating", "sizes", "colors", "in_stock", "ships_from"] + spec_keys}


def inventory_for(db: Session, product_id: int, size: str | None = None, color: str | None = None) -> dict:
    p = get_product(db, product_id)
    vs = []
    for v in p.variants:
        if size and v.size.lower() != size.lower():
            continue
        if color and color.lower() not in v.color.lower():
            continue
        vs.append({"variant_id": v.id, "size": v.size, "color": v.color, "available": variant_available(v)})
    return {"product_id": p.id, "name": p.name, "variants": vs,
            "matched": bool(vs), "any_available": any(v["available"] > 0 for v in vs)}


def reviews_for(db: Session, product_id: int, limit: int = 5) -> dict:
    p = get_product(db, product_id)
    rows = db.scalars(select(Review).where(Review.product_id == product_id).order_by(Review.created_at.desc()).limit(limit)).all()
    dist = dict(db.execute(select(Review.rating, func.count()).where(Review.product_id == product_id).group_by(Review.rating)).all())
    return {"product_id": p.id, "name": p.name, "average_rating": float(p.rating), "review_count": p.review_count,
            "rating_distribution": {str(k): dist.get(k, 0) for k in range(5, 0, -1)},
            "reviews_are_customer_content": True,
            "reviews": [{"rating": r.rating, "title": r.title, "body": r.body, "author": r.author_name,
                         "date": r.created_at.date().isoformat()} for r in rows]}


COMPLEMENTS = {
    "jacket": ["pants", "tshirt", "shoe", "scarf"], "blazer": ["shirt", "pants", "shoe", "tie"],
    "shirt": ["pants", "belt", "shoe"], "tshirt": ["pants", "shoe", "cap"], "hoodie": ["pants", "shoe", "cap"],
    "pants": ["tshirt", "shirt", "shoe", "belt"], "dress": ["heel", "crossbody", "jewel"], "skirt": ["shirt", "heel", "crossbody"],
    "shoe": ["shorts", "tshirt", "pants"], "boot": ["pants", "jacket"], "heel": ["dress", "crossbody", "jewel"],
    "shorts": ["tshirt", "shoe"], "backpack": ["sleeve", "powerbank"], "phone": ["cable", "powerbank", "earbuds"],
    "earbuds": ["phone", "cable"], "blanket": ["cushion", "candle"], "candle": ["mug", "blanket"],
}


def recommend(db: Session, *, mode: str, product_id: int | None = None, budget: float | None = None,
              gender: str | None = None, occasion: str | None = None, limit: int = 4) -> dict:
    limit = max(1, min(limit, 8))
    if mode in ("similar", "cheaper", "complementary") and not product_id:
        raise ServiceError("missing_product", "product_id is required for this recommendation mode.")
    if mode in ("similar", "cheaper"):
        base = get_product(db, product_id)
        price = unit_price(base)
        cond = ["p.is_active", "p.id <> :pid", "p.category_id = :cat"]
        params = {"pid": base.id, "cat": base.category_id, "vec": str(list(base.embedding)) if base.embedding is not None else None}
        if mode == "cheaper":
            cond.append("ROUND(p.base_price * (1 - p.discount_pct / 100), 2) < :price")
            params["price"] = float(price)
        if budget:
            cond.append("ROUND(p.base_price * (1 - p.discount_pct / 100), 2) <= :budget")
            params["budget"] = budget
        sil = base.image_style.get("silhouette")
        cond.append("EXISTS (SELECT 1 FROM product_variants v JOIN inventory i ON i.variant_id = v.id WHERE v.product_id = p.id AND i.on_hand - i.reserved > 0)")
        order = "(p.image_style->>'silhouette' = :sil) DESC, p.embedding <=> CAST(:vec AS vector)"
        params["sil"] = sil
        ids = [r[0] for r in db.execute(text(f"SELECT p.id FROM products p WHERE {' AND '.join(cond)} ORDER BY {order} LIMIT :lim"),
                                        {**params, "lim": limit}).all()]
        prods = _load(db, ids)
        return {"mode": mode, "based_on": {"product_id": base.id, "name": base.name, "price": fmt_money(price)},
                "items": [product_summary(prods[i]) for i in ids]}
    if mode == "complementary":
        base = get_product(db, product_id)
        sils = COMPLEMENTS.get(base.image_style.get("silhouette"), ["tshirt", "pants", "shoe"])
        items = []
        for sil in sils:
            row = db.execute(text("""SELECT p.id FROM products p WHERE p.is_active AND p.image_style->>'silhouette' = :sil
                AND p.gender IN (:g, 'unisex') AND (CAST(:b AS numeric) IS NULL OR ROUND(p.base_price*(1-p.discount_pct/100),2) <= :b)
                AND EXISTS (SELECT 1 FROM product_variants v JOIN inventory i ON i.variant_id=v.id WHERE v.product_id=p.id AND i.on_hand-i.reserved>0)
                ORDER BY p.rating DESC, p.embedding <=> CAST(:vec AS vector) LIMIT 1"""),
                {"sil": sil, "g": base.gender if base.gender != "unisex" else (gender or "unisex"), "b": budget,
                 "vec": str(list(base.embedding))}).first()
            if row:
                items.append(row[0])
        prods = _load(db, items)
        return {"mode": mode, "based_on": {"product_id": base.id, "name": base.name},
                "items": [product_summary(prods[i]) for i in items[:limit]]}
    if mode == "outfit":
        occ = (occasion or "casual").lower()
        g = gender if gender in ("men", "women") else "women"
        slots = ["dress", "heel", "crossbody", "jewel"] if g == "women" and occ in ("wedding", "party", "formal", "date night") else \
            (["blazer", "shirt", "pants", "shoe", "tie"] if occ in ("wedding", "formal") else ["jacket", "tshirt", "pants", "shoe"])
        remaining = budget
        chosen = []
        for sil in slots:
            row = db.execute(text("""SELECT p.id, ROUND(p.base_price*(1-p.discount_pct/100),2) AS price FROM products p
                WHERE p.is_active AND p.image_style->>'silhouette' = :sil AND p.gender IN (:g, 'unisex')
                AND (CAST(:occ AS text) = ANY(p.occasions) OR CAST(:sil AS text) IN ('shoe','pants','tshirt'))
                AND (CAST(:rem AS numeric) IS NULL OR ROUND(p.base_price*(1-p.discount_pct/100),2) <= :rem)
                AND EXISTS (SELECT 1 FROM product_variants v JOIN inventory i ON i.variant_id=v.id WHERE v.product_id=p.id AND i.on_hand-i.reserved>0)
                ORDER BY (CAST(:occ AS text) = ANY(p.occasions)) DESC, p.rating DESC LIMIT 1"""),
                {"sil": sil, "g": g, "occ": occ, "rem": (remaining / max(len(slots) - len(chosen), 1) * 1.6) if remaining else None}).first()
            if row:
                chosen.append(row[0])
                if remaining is not None:
                    remaining -= float(row[1])
        prods = _load(db, chosen)
        items = [product_summary(prods[i]) for i in chosen]
        dropped = []
        while budget is not None and items and sum(i["price"] for i in items) > budget:
            dropped.append(items.pop()["name"])  # drop the least essential (last) piece
        return {"mode": mode, "occasion": occ, "items": items, "outfit_total": round(sum(i["price"] for i in items), 2),
                "budget": budget, "within_budget": budget is None or sum(i["price"] for i in items) <= budget,
                "dropped_to_fit_budget": dropped}
    raise ServiceError("invalid_mode", "mode must be one of similar, cheaper, complementary, outfit")


def resolve_variant(db: Session, product_id: int, size: str | None, color: str | None) -> ProductVariant:
    p = get_product(db, product_id)
    cands = [v for v in p.variants if v.is_active]
    if size:
        cands = [v for v in cands if v.size.lower() == size.lower().strip()]
    if color:
        exact = [v for v in cands if v.color.lower() == color.lower().strip()]
        cands = exact or [v for v in cands if color.lower().strip() in v.color.lower()]
    sizes = sorted({v.size for v in p.variants})
    colors = sorted({v.color for v in p.variants})
    if not cands:
        raise ServiceError("variant_not_found", f"{p.name} is not offered in that size/colour.",
                           available_sizes=sizes, available_colors=colors)
    if len(cands) > 1:
        missing = []
        if len({v.size for v in cands}) > 1:
            missing.append("size")
        if len({v.color for v in cands}) > 1:
            missing.append("color")
        raise ServiceError("variant_ambiguous", f"Please specify {' and '.join(missing)} for {p.name}.",
                           missing=missing, available_sizes=sorted({v.size for v in cands}),
                           available_colors=sorted({v.color for v in cands}))
    return cands[0]


def list_categories(db: Session) -> list[dict]:
    return [{"slug": c.slug, "name": c.name} for c in db.scalars(select(Category).order_by(Category.id))]
