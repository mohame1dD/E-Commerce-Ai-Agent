"""Returns, delivery problem reports, support tickets and human handoff."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Conversation, Customer, Message, Order, OrderItem, Product, ReturnRequest, SupportTicket, TicketMessage,
)
from app.services import orders
from app.services.common import ServiceError, audit, fmt_money, gen_code, money, utcnow

RETURN_WINDOW_DAYS = 30
CHANGE_OF_MIND_FEE = Decimal("3.99")
DEFECT_REASONS = {"damaged", "defective", "wrong_item"}
RETURN_REASONS = {"wrong_size", "changed_mind", "not_as_described", "damaged", "defective", "wrong_item", "other"}
PROBLEM_TYPES = {"missing_package", "damaged_item", "wrong_item", "late_delivery", "other"}


def return_eligibility(db: Session, customer: Customer, order_number: str, order_item_id: int | None = None,
                       reason: str | None = None) -> dict:
    o = orders.get_owned_order(db, customer.id, order_number)
    s = o.shipment
    if o.status != "delivered" or not s or not s.delivered_at:
        return {"order_number": o.order_number, "eligible": False,
                "reason": "Returns are possible once the order has been delivered." if o.status != "cancelled" else "This order was cancelled.",
                "items": []}
    days = (utcnow() - s.delivered_at).days
    window_left = RETURN_WINDOW_DAYS - days
    items = []
    for i in o.items:
        if i.status != "active" or (order_item_id and i.id != order_item_id):
            continue
        p = db.get(Product, i.product_id)
        returned = db.scalar(select(func.coalesce(func.sum(ReturnRequest.quantity), 0)).where(
            ReturnRequest.order_item_id == i.id, ReturnRequest.status != "rejected"))
        final_sale = bool(p.specs.get("final_sale")) or "earring" in p.name.lower()
        defect = reason in DEFECT_REASONS
        ok, why = True, None
        if window_left < 0:
            ok, why = False, f"The 30-day return window ended {abs(window_left)} days ago."
        elif final_sale and not defect:
            ok, why = False, "This item is final sale / non-returnable unless it arrived damaged or incorrect."
        elif returned >= i.quantity:
            ok, why = False, "A return has already been requested for this item."
        refund = money(i.unit_price) * (i.quantity - returned)
        fee = Decimal("0") if defect else CHANGE_OF_MIND_FEE
        items.append({"order_item_id": i.id, "name": i.product_name, "size": i.size, "color": i.color,
                      "returnable_quantity": max(i.quantity - returned, 0), "eligible": ok, "reason": why,
                      "estimated_refund": fmt_money(max(refund - fee, Decimal("0"))) if ok else None,
                      "return_fee": fmt_money(fee)})
    return {"order_number": o.order_number, "delivered_on": s.delivered_at.date().isoformat(), "days_since_delivery": days,
            "window_days_left": max(window_left, 0), "eligible": any(i["eligible"] for i in items), "items": items,
            "refund_method": "original payment method (5-10 business days)" if o.payment_method == "card_sim" else "store credit or bank transfer via support",
            "note": "Refunds are issued by the customer care team after the item is received and inspected."}


def request_return(db: Session, customer: Customer, order_number: str, order_item_id: int, reason: str, quantity: int = 1,
                   details: str | None = None, actor: str = "customer") -> dict:
    if reason not in RETURN_REASONS:
        raise ServiceError("invalid_reason", f"Reason must be one of {sorted(RETURN_REASONS)}.")
    el = return_eligibility(db, customer, order_number, order_item_id, reason)
    item = next((i for i in el["items"] if i["order_item_id"] == order_item_id), None)
    if not item:
        raise ServiceError("item_not_found", "That item is not on this order.")
    if not item["eligible"]:
        raise ServiceError("not_returnable", item["reason"] or el.get("reason") or "Not eligible.")
    if not 1 <= quantity <= item["returnable_quantity"]:
        raise ServiceError("invalid_quantity", f"You can return up to {item['returnable_quantity']}.")
    o = orders.get_owned_order(db, customer.id, order_number)
    oi = db.get(OrderItem, order_item_id)
    fee = Decimal("0") if reason in DEFECT_REASONS else CHANGE_OF_MIND_FEE
    est = max(money(oi.unit_price) * quantity - fee, Decimal("0"))
    r = ReturnRequest(rma_number=gen_code("RMA-", 7), order_id=o.id, order_item_id=oi.id, customer_id=customer.id, reason=reason,
                      details=(details or "")[:1000] or None, quantity=quantity, status="requested", estimated_refund=est)
    db.add(r)
    audit(db, "return.requested", actor_user_id=customer.user_id, actor_type=actor, entity_type="order", entity_id=o.order_number,
          details={"item": oi.id, "reason": reason})
    db.flush()
    return {"rma_number": r.rma_number, "status": r.status, "item": oi.product_name, "quantity": quantity,
            "estimated_refund": fmt_money(est), "return_fee": fmt_money(fee),
            "next_steps": "A courier will collect the item within 3 working days. The refund is issued after inspection.",
            "refund_approved": False}


def _ticket_number() -> str:
    return gen_code("TCK-", 6)


def create_ticket(db: Session, customer: Customer, *, subject: str, category: str, description: str, order_number: str | None = None,
                  priority: str = "normal", conversation_id: int | None = None, actor: str = "customer",
                  handoff_summary: dict | None = None, attachment_ids: list[int] | None = None) -> SupportTicket:
    from app.services import attachments as att_svc
    att_ids = [a.id for a in att_svc.owned(db, customer.id, attachment_ids or [])]
    order_id = None
    if order_number:
        order_id = orders.get_owned_order(db, customer.id, order_number).id
    t = SupportTicket(ticket_number=_ticket_number(), customer_id=customer.id, order_id=order_id, subject=subject[:200],
                      category=category, priority=priority if priority in ("low", "normal", "high", "urgent") else "normal",
                      conversation_id=conversation_id, is_handoff=handoff_summary is not None, handoff_summary=handoff_summary)
    db.add(t)
    db.flush()
    db.add(TicketMessage(ticket_id=t.id, author_type="customer" if actor == "customer" else "assistant", body=description[:4000],
                         attachment_ids=att_ids))
    audit(db, "ticket.created", actor_user_id=customer.user_id, actor_type=actor, entity_type="ticket", entity_id=t.ticket_number,
          details={"category": category})
    db.flush()
    return t


def report_problem(db: Session, customer: Customer, order_number: str, problem_type: str, description: str,
                   conversation_id: int | None = None, actor: str = "customer", attachment_ids: list[int] | None = None) -> dict:
    if problem_type not in PROBLEM_TYPES:
        raise ServiceError("invalid_problem", f"problem_type must be one of {sorted(PROBLEM_TYPES)}")
    o = orders.get_owned_order(db, customer.id, order_number)
    s = o.shipment
    if problem_type == "missing_package":
        if o.status != "delivered":
            raise ServiceError("not_delivered", "The order is not marked as delivered yet, so it can't be reported missing. "
                               "You can track it or report a late delivery instead.")
        if s.delivered_at and (utcnow() - s.delivered_at).days > 7:
            raise ServiceError("too_late", "Missing packages must be reported within 7 days of the delivery date.")
    if problem_type in ("damaged_item", "wrong_item"):
        if o.status != "delivered":
            raise ServiceError("not_delivered", "This order hasn't been delivered yet.")
        if s.delivered_at and (utcnow() - s.delivered_at).days > 7:
            raise ServiceError("too_late", "Damaged or wrong items must be reported within 7 days of delivery.")
    cat = {"missing_package": "missing", "damaged_item": "damaged", "wrong_item": "wrong_item", "late_delivery": "delivery"}.get(problem_type, "other")
    pri = "high" if problem_type in ("missing_package", "damaged_item", "wrong_item") else "normal"
    t = create_ticket(db, customer, subject=f"{problem_type.replace('_', ' ').title()} - {o.order_number}", category=cat,
                      description=description, order_number=o.order_number, priority=pri, conversation_id=conversation_id, actor=actor,
                      attachment_ids=attachment_ids)
    return {"ticket_number": t.ticket_number, "category": cat, "evidence_images": len(attachment_ids or []), "priority": pri, "order_number": o.order_number,
            "next_steps": {"missing": "The team opens an investigation with the courier (3-5 business days) and then decides on a reship or refund.",
                           "damaged": "The team reviews the report and offers a replacement or refund. Photos help.",
                           "wrong_item": "The team reviews the report; return shipping for wrong items is free."}.get(cat, "Our team will reply within one working day."),
            "resolution_decided_by": "customer care team"}


def handoff(db: Session, customer: Customer, conversation: Conversation, *, reason: str, problem: str, order_number: str | None,
            actions_attempted: list[str], suggested_next_step: str, priority: str = "normal") -> dict:
    recent = db.scalars(select(Message).where(Message.conversation_id == conversation.id, Message.role.in_(("user", "assistant")))
                        .order_by(Message.id.desc()).limit(10)).all()
    summary = {
        "verified_customer": {"customer_id": customer.id, "name": customer.user.full_name, "email": customer.user.email,
                              "verified_via": "authenticated session"},
        "order_number": order_number, "reason_for_transfer": reason, "problem_description": problem,
        "relevant_conversation": [{"role": m.role, "text": m.content[:400]} for m in reversed(recent)],
        "conversation_summary": conversation.summary,
        "actions_already_attempted": actions_attempted[:10], "suggested_next_step": suggested_next_step,
        "created_at": utcnow().isoformat(),
    }
    t = create_ticket(db, customer, subject=f"Assistant handoff: {reason[:150]}", category="handoff", description=problem,
                      order_number=order_number, priority=priority, conversation_id=conversation.id, actor="assistant",
                      handoff_summary=summary)
    conversation.status = "handed_off"
    return {"ticket_number": t.ticket_number, "status": "open", "expected_response": "within one working day",
            "handoff_summary": summary}


def employee_reply(db: Session, ticket: SupportTicket, user_id: int, body: str, new_status: str | None = None) -> TicketMessage:
    from app.services.notifications import notify
    m = TicketMessage(ticket_id=ticket.id, author_type="employee", author_user_id=user_id, body=body[:4000])
    db.add(m)
    if new_status in ("open", "pending", "resolved", "closed"):
        ticket.status = new_status
    elif ticket.status == "open":
        ticket.status = "pending"
    ticket.assigned_to = ticket.assigned_to or user_id
    cust = db.get(Customer, ticket.customer_id)
    notify(db, cust, "support_reply", f"New reply on {ticket.ticket_number}", body[:240], {"ticket_number": ticket.ticket_number})
    audit(db, "ticket.reply", actor_user_id=user_id, actor_type="employee", entity_type="ticket", entity_id=ticket.ticket_number)
    db.flush()
    return m
