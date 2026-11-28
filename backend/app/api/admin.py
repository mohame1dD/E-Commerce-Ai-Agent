"""Administrator and support-employee API."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from app.agent.llm import DEFAULT_MODELS, provider_configured
from app.db import get_db
from app.models import (
    AgentTurn, AppSetting, AuditLog, Conversation, Customer, DeliverySlot, DeliveryZone, Inventory, KnowledgeChunk,
    KnowledgeDocument, Message, Notification, Order, Product, ProductVariant, Shipment, StockAlert, SupportTicket,
    ToolExecutionLog, User,
)
from app.security import require_roles
from app.services import catalog, knowledge, orders, shipments, support
from app.services.common import ServiceError, audit, fmt_money, utcnow
from app.services.embeddings import embed_many
from app.services.notifications import notify

router = APIRouter(prefix="/admin")
staff = require_roles("admin", "support")
admin_only = require_roles("admin")


# ------------------------------------------------------------------ dashboard & monitoring
@router.get("/dashboard")
def dashboard(u: User = Depends(staff), db: Session = Depends(get_db)):
    since = utcnow() - dt.timedelta(days=30)
    q = lambda sql, **p: db.execute(text(sql), p).scalar()  # noqa: E731
    revenue = q("SELECT COALESCE(SUM(total),0) FROM orders WHERE status <> 'cancelled' AND placed_at >= :s", s=since)
    by_status = dict(db.execute(text("SELECT status, COUNT(*) FROM shipments GROUP BY status")).all())
    daily = db.execute(text("""SELECT to_char(date_trunc('day', placed_at), 'YYYY-MM-DD') d, COUNT(*), COALESCE(SUM(total),0)
                               FROM orders WHERE placed_at >= :s GROUP BY 1 ORDER BY 1"""), {"s": since}).all()
    low_stock = q("SELECT COUNT(*) FROM inventory WHERE on_hand - reserved BETWEEN 1 AND 3")
    out_stock = q("SELECT COUNT(*) FROM inventory WHERE on_hand - reserved <= 0")
    return {"orders_30d": q("SELECT COUNT(*) FROM orders WHERE placed_at >= :s", s=since), "revenue_30d": float(revenue),
            "orders_via_assistant_30d": q("SELECT COUNT(*) FROM orders WHERE placed_at >= :s AND placed_via='assistant'", s=since),
            "open_tickets": q("SELECT COUNT(*) FROM support_tickets WHERE status IN ('open','pending')"),
            "customers": q("SELECT COUNT(*) FROM customers"), "products": q("SELECT COUNT(*) FROM products WHERE is_active"),
            "low_stock_variants": low_stock, "out_of_stock_variants": out_stock, "shipments_by_status": by_status,
            "daily_orders": [{"date": d, "orders": n, "revenue": float(r)} for d, n, r in daily],
            "conversations_30d": q("SELECT COUNT(*) FROM conversations WHERE created_at >= :s", s=since)}


@router.get("/monitoring")
def monitoring(u: User = Depends(admin_only), db: Session = Depends(get_db)):
    q = lambda sql: db.execute(text(sql)).scalar()  # noqa: E731
    tools = db.execute(text("""SELECT tool_name, COUNT(*) n, SUM(CASE WHEN success THEN 1 ELSE 0 END) ok, ROUND(AVG(latency_ms)) avg_ms
                               FROM tool_execution_logs GROUP BY tool_name ORDER BY n DESC""")).all()
    turns = db.execute(text("""SELECT COUNT(*), COALESCE(AVG(latency_ms),0), COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0),
                               COALESCE(SUM(estimated_cost_usd),0), SUM(CASE WHEN error IS NOT NULL THEN 1 ELSE 0 END),
                               COALESCE(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms),0) FROM agent_turns""")).one()
    return {
        "total_conversations": q("SELECT COUNT(*) FROM conversations"),
        "agent_turns": turns[0], "avg_response_latency_ms": round(float(turns[1])), "p95_response_latency_ms": round(float(turns[6])),
        "input_tokens": int(turns[2]), "output_tokens": int(turns[3]), "estimated_llm_cost_usd": round(float(turns[4]), 4),
        "turns_with_errors": int(turns[5] or 0),
        "successful_tool_calls": q("SELECT COUNT(*) FROM tool_execution_logs WHERE success"),
        "failed_tool_calls": q("SELECT COUNT(*) FROM tool_execution_logs WHERE NOT success"),
        "orders_placed_by_assistant": q("SELECT COUNT(*) FROM orders WHERE placed_via='assistant'"),
        "failed_order_operations": q("SELECT COUNT(*) FROM tool_execution_logs WHERE NOT success AND tool_name IN ('confirm_order','prepare_order','modify_order','cancel_order')"),
        "human_handoffs": q("SELECT COUNT(*) FROM support_tickets WHERE is_handoff"),
        "feedback_positive": q("SELECT COUNT(*) FROM messages WHERE feedback = 1"),
        "feedback_negative": q("SELECT COUNT(*) FROM messages WHERE feedback = -1"),
        "tools": [{"tool": t, "calls": n, "success": int(ok), "avg_latency_ms": int(ms or 0)} for t, n, ok, ms in tools],
        "note": "All figures are computed live from the database. LLM cost is an estimate based on configurable per-model rates.",
    }


@router.get("/tool-logs")
def tool_logs(limit: int = 100, tool: str | None = None, u: User = Depends(admin_only), db: Session = Depends(get_db)):
    qy = select(ToolExecutionLog).order_by(ToolExecutionLog.id.desc()).limit(min(limit, 500))
    if tool:
        qy = qy.where(ToolExecutionLog.tool_name == tool)
    return [{"id": r.id, "at": r.created_at.isoformat(), "conversation_id": r.conversation_id, "tool": r.tool_name, "arguments": r.arguments,
             "success": r.success, "error_code": r.error_code, "latency_ms": r.latency_ms, "result": r.result_summary} for r in db.scalars(qy)]


@router.get("/agent-turns")
def agent_turns(limit: int = 100, u: User = Depends(admin_only), db: Session = Depends(get_db)):
    return [{"id": t.id, "at": t.created_at.isoformat(), "conversation_id": t.conversation_id, "provider": t.provider, "model": t.model,
             "latency_ms": t.latency_ms, "iterations": t.iterations, "tool_calls": t.tool_calls, "input_tokens": t.input_tokens,
             "output_tokens": t.output_tokens, "estimated_cost_usd": float(t.estimated_cost_usd), "actions": t.action_summary, "error": t.error}
            for t in db.scalars(select(AgentTurn).order_by(AgentTurn.id.desc()).limit(min(limit, 500)))]


@router.get("/audit-logs")
def audit_logs(limit: int = 200, action: str | None = None, u: User = Depends(admin_only), db: Session = Depends(get_db)):
    qy = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 1000))
    if action:
        qy = qy.where(AuditLog.action.ilike(f"%{action}%"))
    return [{"id": a.id, "at": a.created_at.isoformat(), "actor_user_id": a.actor_user_id, "actor_type": a.actor_type, "action": a.action,
             "entity_type": a.entity_type, "entity_id": a.entity_id, "details": a.details, "ip": a.ip} for a in db.scalars(qy)]


@router.get("/conversations/{cid}")
def conversation(cid: int, u: User = Depends(staff), db: Session = Depends(get_db)):
    conv = db.get(Conversation, cid)
    if not conv:
        raise HTTPException(404)
    msgs = db.scalars(select(Message).where(Message.conversation_id == cid).order_by(Message.id)).all()
    return {"id": conv.id, "title": conv.title, "summary": conv.summary, "state": conv.state,
            "messages": [{"role": m.role, "content": m.content, "blocks": [b["type"] for b in m.blocks or []], "at": m.created_at.isoformat(),
                          "meta": m.meta} for m in msgs]}


# ------------------------------------------------------------------ products & inventory
@router.get("/products")
def products(q: str | None = None, page: int = 1, u: User = Depends(staff), db: Session = Depends(get_db)):
    qy = select(Product).order_by(Product.id)
    if q:
        qy = qy.where(Product.name.ilike(f"%{q}%") | Product.sku.ilike(f"%{q}%"))
    total = db.scalar(select(func.count()).select_from(qy.subquery()))
    rows = db.scalars(qy.offset((page - 1) * 25).limit(25).options(selectinload(Product.variants).selectinload(ProductVariant.inventory))).all()
    return {"total": total, "items": [{"id": p.id, "sku": p.sku, "name": p.name, "category": p.category.name, "base_price": float(p.base_price),
                                       "discount_pct": float(p.discount_pct), "price": fmt_money(catalog.unit_price(p)), "is_active": p.is_active,
                                       "discount_eligible": p.discount_eligible, "rating": float(p.rating), "warehouse": p.warehouse.code,
                                       "stock": sum(catalog.variant_available(v) for v in p.variants), "image_url": catalog.image_url(p)} for p in rows]}


class ProductPatch(BaseModel):
    name: str | None = Field(None, min_length=3, max_length=200)
    base_price: float | None = Field(None, ge=0.5, le=5000)
    discount_pct: float | None = Field(None, ge=0, lt=90)
    is_active: bool | None = None
    discount_eligible: bool | None = None
    description: str | None = Field(None, max_length=4000)


@router.patch("/products/{pid}")
def patch_product(pid: int, body: ProductPatch, u: User = Depends(admin_only), db: Session = Depends(get_db)):
    p = db.get(Product, pid)
    if not p:
        raise HTTPException(404)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(p, k, Decimal(str(v)) if k in ("base_price", "discount_pct") else v)
    if "name" in changes or "description" in changes:
        p.embedding = embed_many([f"{p.name}. {p.category.name}. {p.keywords}. {p.description}"])[0]
    audit(db, "admin.product_update", actor_user_id=u.id, actor_type="admin", entity_type="product", entity_id=pid, details=changes)
    db.commit()
    return {"ok": True}


@router.get("/inventory")
def inventory(q: str | None = None, low_only: bool = False, page: int = 1, u: User = Depends(staff), db: Session = Depends(get_db)):
    sql = """SELECT i.id, v.id vid, v.sku, p.name, v.size, v.color, i.on_hand, i.reserved, w.code
             FROM inventory i JOIN product_variants v ON v.id=i.variant_id JOIN products p ON p.id=v.product_id JOIN warehouses w ON w.id=i.warehouse_id
             WHERE (CAST(:q AS text) IS NULL OR p.name ILIKE :ql OR v.sku ILIKE :ql) AND (NOT :low OR i.on_hand - i.reserved <= 3)
             ORDER BY (i.on_hand - i.reserved), p.name LIMIT 50 OFFSET :off"""
    rows = db.execute(text(sql), {"q": q, "ql": f"%{q}%", "low": low_only, "off": (page - 1) * 50}).all()
    return [{"inventory_id": r[0], "variant_id": r[1], "sku": r[2], "product": r[3], "size": r[4], "color": r[5], "on_hand": r[6],
             "reserved": r[7], "available": r[6] - r[7], "warehouse": r[8]} for r in rows]


class InvPatch(BaseModel):
    on_hand: int = Field(..., ge=0, le=100000)


@router.patch("/inventory/{iid}")
def patch_inventory(iid: int, body: InvPatch, u: User = Depends(admin_only), db: Session = Depends(get_db)):
    inv = db.scalar(select(Inventory).where(Inventory.id == iid).with_for_update(of=Inventory))
    if not inv:
        raise HTTPException(404)
    if body.on_hand < inv.reserved:
        raise HTTPException(422, f"on_hand cannot be below reserved quantity ({inv.reserved}).")
    was_available = inv.on_hand - inv.reserved
    inv.on_hand = body.on_hand
    notified = 0
    if was_available <= 0 < inv.on_hand - inv.reserved:  # back in stock -> notify subscribers
        v = db.get(ProductVariant, inv.variant_id)
        for a in db.scalars(select(StockAlert).where(StockAlert.variant_id == v.id, StockAlert.notified_at.is_(None))):
            cust = db.get(Customer, a.customer_id)
            if notify(db, cust, "back_in_stock", f"{v.product.name} is back in stock",
                      f"{v.product.name} ({v.size}, {v.color}) is available again.", {"product_id": v.product_id, "variant_id": v.id}):
                notified += 1
            a.notified_at = utcnow()
    audit(db, "admin.inventory_update", actor_user_id=u.id, actor_type="admin", entity_type="inventory", entity_id=iid, details={"on_hand": body.on_hand})
    db.commit()
    return {"ok": True, "back_in_stock_notifications": notified}


# ------------------------------------------------------------------ customers & orders
@router.get("/customers")
def customers(u: User = Depends(staff), db: Session = Depends(get_db)):
    rows = db.execute(text("""SELECT c.id, us.full_name, us.email, us.preferred_language, c.memory_consent, COUNT(o.id), COALESCE(SUM(o.total),0)
                              FROM customers c JOIN users us ON us.id=c.user_id LEFT JOIN orders o ON o.customer_id=c.id
                              GROUP BY c.id, us.full_name, us.email, us.preferred_language, c.memory_consent ORDER BY c.id""")).all()
    return [{"id": r[0], "name": r[1], "email": r[2], "language": r[3], "memory_consent": r[4], "orders": r[5], "lifetime_value": float(r[6])} for r in rows]


@router.get("/orders")
def all_orders(status: str | None = None, q: str | None = None, u: User = Depends(staff), db: Session = Depends(get_db)):
    qy = select(Order).order_by(Order.placed_at.desc()).limit(200).options(selectinload(Order.shipment), selectinload(Order.items))
    if status:
        qy = qy.where(Order.status == status)
    if q:
        qy = qy.where(Order.order_number.ilike(f"%{q}%"))
    out = []
    for o in db.scalars(qy):
        cust = db.get(Customer, o.customer_id)
        out.append({"order_number": o.order_number, "customer": cust.user.full_name, "placed_at": o.placed_at.isoformat(), "status": o.status,
                    "shipment_status": o.shipment.status if o.shipment else None, "total": fmt_money(o.total), "payment": o.payment_method,
                    "via": o.placed_via, "items": sum(i.quantity for i in o.items if i.status == "active")})
    return out


@router.get("/orders/{num}")
def admin_order(num: str, u: User = Depends(staff), db: Session = Depends(get_db)):
    o = db.scalar(select(Order).where(Order.order_number == num))
    if not o:
        raise HTTPException(404)
    cust = db.get(Customer, o.customer_id)
    return {**orders.order_view(db, o), "customer": {"id": cust.id, "name": cust.user.full_name, "email": cust.user.email},
            "eligibility": orders.eligibility(db, o)}


# ------------------------------------------------------------------ shipments (SIMULATED carrier events)
@router.get("/shipments")
def all_shipments(status: str | None = None, u: User = Depends(staff), db: Session = Depends(get_db)):
    qy = select(Shipment).order_by(Shipment.updated_at.desc()).limit(200)
    if status:
        qy = qy.where(Shipment.status == status)
    out = []
    for s in db.scalars(qy):
        o = db.get(Order, s.order_id)
        out.append({"id": s.id, "order_number": o.order_number, "tracking_number": s.tracking_number, "status": s.status, "method": s.method_code,
                    "estimated_from": s.estimated_from.isoformat(), "estimated_to": s.estimated_to.isoformat(),
                    "slot": shipments.delivery.slot_dict(s.slot) if s.slot else None, "attempts": s.delivery_attempts,
                    "delay_reason": s.delay_reason, "warehouse": s.warehouse.code if s.warehouse else None})
    return out


class ShipmentAction(BaseModel):
    action: str = Field(..., pattern="^(advance|delay|fail_attempt)$")
    days: int = Field(1, ge=1, le=10)
    reason: str = Field("Carrier capacity issue", max_length=200)


def _post_event_to_chat(db: Session, s: Shipment, text_: str):
    """Put the proactive notice into the customer's latest conversation so the assistant has the context."""
    o = db.get(Order, s.order_id)
    conv = db.scalar(select(Conversation).where(Conversation.customer_id == o.customer_id).order_by(Conversation.updated_at.desc()))
    if conv:
        db.add(Message(conversation_id=conv.id, role="event", content=text_, meta={"order_number": o.order_number}))


@router.post("/shipments/{sid}/simulate")
def simulate(sid: int, body: ShipmentAction, u: User = Depends(admin_only), db: Session = Depends(get_db)):
    s = db.get(Shipment, sid)
    if not s:
        raise HTTPException(404)
    if body.action == "advance":
        res = {"new_status": shipments.advance(db, s)}
    elif body.action == "delay":
        res = shipments.simulate_delay(db, s, body.days, body.reason)
        _post_event_to_chat(db, s, f"Order {res['order_number']} delayed ({body.reason}); new estimate {res['new_estimate'][0]} to {res['new_estimate'][1]}. "
                                   f"{len(res['alternatives'])} alternative slots were offered.")
    else:
        shipments.simulate_failed_attempt(db, s, body.reason)
        res = {"new_status": "delivery_failed"}
        _post_event_to_chat(db, s, f"Delivery attempt failed for order {db.get(Order, s.order_id).order_number}: {body.reason}.")
    audit(db, f"sim.shipment_{body.action}", actor_user_id=u.id, actor_type="admin", entity_type="shipment", entity_id=sid, details=body.model_dump())
    db.commit()
    return {**res, "simulated": True}


# ------------------------------------------------------------------ delivery slots
@router.get("/slots")
def slots(zone: str = "LB-GBEY", date_from: dt.date | None = None, u: User = Depends(staff), db: Session = Depends(get_db)):
    z = db.scalar(select(DeliveryZone).where(DeliveryZone.code == zone))
    if not z:
        raise HTTPException(404, "zone")
    start = date_from or dt.date.today()
    rows = db.scalars(select(DeliverySlot).where(DeliverySlot.zone_id == z.id, DeliverySlot.date >= start, DeliverySlot.date <= start + dt.timedelta(days=13))
                      .order_by(DeliverySlot.date, DeliverySlot.start_time)).all()
    return {"zone": {"code": z.code, "name": z.name}, "zones": [x.code for x in db.scalars(select(DeliveryZone))],
            "slots": [{"id": s.id, "date": s.date.isoformat(), "weekday": s.date.strftime("%a"), "window": f"{s.start_time:%H:%M}-{s.end_time:%H:%M}",
                       "capacity": s.capacity, "reserved": s.reserved_count, "blocked": s.is_blocked} for s in rows]}


class SlotPatch(BaseModel):
    capacity: int | None = Field(None, ge=0, le=500)
    is_blocked: bool | None = None


@router.patch("/slots/{sid}")
def patch_slot(sid: int, body: SlotPatch, u: User = Depends(admin_only), db: Session = Depends(get_db)):
    s = db.scalar(select(DeliverySlot).where(DeliverySlot.id == sid).with_for_update(of=DeliverySlot))
    if not s:
        raise HTTPException(404)
    if body.capacity is not None:
        if body.capacity < s.reserved_count:
            raise HTTPException(422, f"Capacity can't go below current reservations ({s.reserved_count}).")
        s.capacity = body.capacity
    if body.is_blocked is not None:
        s.is_blocked = body.is_blocked
    audit(db, "admin.slot_update", actor_user_id=u.id, actor_type="admin", entity_type="slot", entity_id=sid, details=body.model_dump(exclude_none=True))
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ knowledge base
def doc_out(d: KnowledgeDocument, chunks: int | None = None) -> dict:
    return {"id": d.id, "doc_key": d.doc_key, "title": d.title, "category": d.category, "language": d.language, "version": d.version,
            "status": d.status, "priority": d.priority, "source": d.source, "effective_from": d.effective_from.isoformat() if d.effective_from else None,
            "updated_at": d.created_at.isoformat(), "approved_at": d.approved_at.isoformat() if d.approved_at else None, "chunks": chunks}


@router.get("/kb")
def kb_list(u: User = Depends(staff), db: Session = Depends(get_db)):
    counts = dict(db.execute(select(KnowledgeChunk.document_id, func.count()).group_by(KnowledgeChunk.document_id)).all())
    return [doc_out(d, counts.get(d.id, 0)) for d in db.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.doc_key, KnowledgeDocument.version.desc()))]


@router.get("/kb/{did}")
def kb_get(did: int, u: User = Depends(staff), db: Session = Depends(get_db)):
    d = db.get(KnowledgeDocument, did)
    if not d:
        raise HTTPException(404)
    return {**doc_out(d), "content": d.content}


@router.post("/kb/upload")
async def kb_upload(file: UploadFile = File(...), doc_key: str = Form(...), title: str = Form(...), category: str = Form(...),
                    language: str = Form("en"), priority: int = Form(50), effective_from: str | None = Form(None),
                    u: User = Depends(admin_only), db: Session = Depends(get_db)):
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "File too large (max 5 MB)")
    content = knowledge.extract_text(file.filename or "", data)
    meta, body = knowledge.parse_frontmatter(content)
    if not body.strip():
        raise HTTPException(422, "No text could be extracted from the file.")
    d = knowledge.create_document(db, doc_key=doc_key, title=title, category=category, content=body, language=language, priority=priority,
                                  source=f"upload/{file.filename}", status="draft", user_id=u.id,
                                  effective_from=dt.date.fromisoformat(effective_from) if effective_from else None)
    db.commit()
    return doc_out(d)


class KBIn(BaseModel):
    doc_key: str
    title: str = Field(..., min_length=3, max_length=200)
    category: str
    content: str = Field(..., min_length=10, max_length=200000)
    language: str = "en"
    priority: int = Field(50, ge=0, le=100)
    effective_from: dt.date | None = None


@router.post("/kb")
def kb_create(body: KBIn, u: User = Depends(admin_only), db: Session = Depends(get_db)):
    d = knowledge.create_document(db, doc_key=body.doc_key, title=body.title, category=body.category, content=body.content, language=body.language,
                                  priority=body.priority, source="admin-editor", status="draft", user_id=u.id, effective_from=body.effective_from)
    db.commit()
    return doc_out(d)


class KBStatus(BaseModel):
    status: str = Field(..., pattern="^(approved|inactive|draft)$")


@router.post("/kb/{did}/status")
def kb_status(did: int, body: KBStatus, u: User = Depends(admin_only), db: Session = Depends(get_db)):
    d = db.get(KnowledgeDocument, did)
    if not d:
        raise HTTPException(404)
    if body.status == "approved":
        knowledge.approve_document(db, d, u.id)
    else:
        d.status = body.status
    audit(db, f"kb.{body.status}", actor_user_id=u.id, actor_type="admin", entity_type="knowledge_document", entity_id=did)
    db.commit()
    return doc_out(d)


@router.post("/reindex")
def reindex(u: User = Depends(admin_only), db: Session = Depends(get_db)):
    """Re-embed products and KB chunks (needed after switching EMBEDDING_PROVIDER)."""
    prods = db.scalars(select(Product)).all()
    for i in range(0, len(prods), 64):
        batch = prods[i:i + 64]
        for p, v in zip(batch, embed_many([f"{p.name}. {p.category.name}. {p.keywords}. Occasions: {', '.join(p.occasions)}. {p.description}" for p in batch])):
            p.embedding = v
    for d in db.scalars(select(KnowledgeDocument)):
        knowledge.index_document(db, d)
    db.commit()
    return {"products": len(prods), "ok": True}


# ------------------------------------------------------------------ agent configuration
class AgentCfg(BaseModel):
    provider: str | None = Field(None, pattern="^(anthropic|openai|google)$")
    model: str | None = Field(None, max_length=80)
    temperature: float | None = Field(None, ge=0, le=1.5)
    max_tool_calls: int | None = Field(None, ge=1, le=40)
    max_iterations: int | None = Field(None, ge=1, le=15)
    handoff_enabled: bool | None = None
    fault_injection: dict[str, str] | None = Field(None, description="Testing only: {tool_name: 'timeout'|'error'}")


@router.get("/agent-config")
def get_agent_cfg(u: User = Depends(admin_only), db: Session = Depends(get_db)):
    from app.agent.tools import TOOLS
    from app.config import get_settings
    cfg = (db.get(AppSetting, "agent") or AppSetting(value={})).value
    faults = (db.get(AppSetting, "fault_injection") or AppSetting(value={})).value
    s = get_settings()
    return {"config": cfg, "fault_injection": faults, "env_provider": s.llm_provider, "default_models": DEFAULT_MODELS,
            "providers_configured": {p: provider_configured(p) for p in ("anthropic", "openai", "google")},
            "embedding_provider": s.embedding_provider,
            "tools": [{"name": t.name, "category": t.category, "consequential": t.consequential, "description": t.description} for t in TOOLS.values()]}


@router.put("/agent-config")
def put_agent_cfg(body: AgentCfg, u: User = Depends(admin_only), db: Session = Depends(get_db)):
    row = db.get(AppSetting, "agent") or AppSetting(key="agent", value={})
    vals = body.model_dump(exclude_none=True, exclude={"fault_injection"})
    row.value = {**row.value, **vals}
    db.merge(row)
    if body.fault_injection is not None:
        from app.agent.tools import TOOLS
        clean = {k: v for k, v in body.fault_injection.items() if k in TOOLS and v in ("timeout", "error")}
        fi = db.get(AppSetting, "fault_injection") or AppSetting(key="fault_injection", value={})
        fi.value = clean
        db.merge(fi)
    audit(db, "admin.agent_config", actor_user_id=u.id, actor_type="admin", details=body.model_dump(exclude_none=True))
    db.commit()
    return get_agent_cfg(u, db)


# ------------------------------------------------------------------ support inbox
@router.get("/tickets")
def tickets(status: str | None = None, u: User = Depends(staff), db: Session = Depends(get_db)):
    qy = select(SupportTicket).order_by(SupportTicket.updated_at.desc()).limit(200)
    if status:
        qy = qy.where(SupportTicket.status == status)
    out = []
    for t in db.scalars(qy):
        cust = db.get(Customer, t.customer_id)
        o = db.get(Order, t.order_id) if t.order_id else None
        out.append({"ticket_number": t.ticket_number, "subject": t.subject, "category": t.category, "status": t.status, "priority": t.priority,
                    "is_handoff": t.is_handoff, "customer": cust.user.full_name, "order_number": o.order_number if o else None,
                    "updated_at": t.updated_at.isoformat()})
    return out


@router.get("/tickets/{num}")
def ticket(num: str, u: User = Depends(staff), db: Session = Depends(get_db)):
    t = db.scalar(select(SupportTicket).where(SupportTicket.ticket_number == num))
    if not t:
        raise HTTPException(404)
    cust = db.get(Customer, t.customer_id)
    o = db.get(Order, t.order_id) if t.order_id else None
    return {"ticket_number": t.ticket_number, "subject": t.subject, "category": t.category, "status": t.status, "priority": t.priority,
            "is_handoff": t.is_handoff, "handoff_summary": t.handoff_summary, "conversation_id": t.conversation_id,
            "customer": {"id": cust.id, "name": cust.user.full_name, "email": cust.user.email},
            "order": orders.order_view(db, o, include_events=False) if o else None,
            "messages": [{"author_type": m.author_type, "body": m.body, "created_at": m.created_at.isoformat(),
                          "attachment_ids": m.attachment_ids or []} for m in t.messages]}


class ReplyIn(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)
    status: str | None = Field(None, pattern="^(open|pending|resolved|closed)$")


@router.post("/tickets/{num}/reply")
def reply(num: str, body: ReplyIn, u: User = Depends(staff), db: Session = Depends(get_db)):
    t = db.scalar(select(SupportTicket).where(SupportTicket.ticket_number == num))
    if not t:
        raise HTTPException(404)
    support.employee_reply(db, t, u.id, body.body, body.status)
    db.commit()
    return ticket(num, u, db)
