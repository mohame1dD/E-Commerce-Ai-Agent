"""Assistant chat API (synchronous and Server-Sent-Events streaming)."""
from __future__ import annotations

import json
import queue
import threading

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.llm import LLMError, provider_configured
from app.agent.runner import run_turn
from app.config import get_settings
from app.db import SessionLocal, get_db
from app.models import AppSetting, ChatAttachment, Conversation, Customer, Message, User
from app.security import client_ip, current_customer, current_user, limiter
from app.services import attachments as att_svc
from app.services.common import ServiceError

router = APIRouter(prefix="/chat")


def _conv(db: Session, c: Customer, cid: int) -> Conversation:
    conv = db.get(Conversation, cid)
    if not conv or conv.customer_id != c.id:
        raise HTTPException(404, "Conversation not found")
    return conv


def msg_out(m: Message) -> dict:
    ids = (m.meta or {}).get("attachments") or []
    return {"id": m.id, "role": m.role, "content": m.content, "blocks": m.blocks or [], "created_at": m.created_at.isoformat(),
            "feedback": m.feedback, "attachments": [{"attachment_id": i, "url": f"/api/chat/attachments/{i}"} for i in ids]}


@router.post("/attachments")
async def upload(file: UploadFile = File(...), c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    """Upload one image for the assistant. Returns an attachment_id to send with a message."""
    limiter.check(f"upload:{c.id}", 30)
    data = await file.read(int(get_settings().max_image_mb * 1024 * 1024) + 1)
    att = att_svc.save_image(db, c, file.filename or "image", data)
    db.commit()
    return att_svc.public_meta(att)


@router.get("/attachments/{aid}")
def get_attachment(aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    att = db.get(ChatAttachment, aid)
    allowed = att is not None and (user.role.name in ("admin", "support") or
                                   (user.customer is not None and att.customer_id == user.customer.id))
    if not allowed:
        raise HTTPException(404, "Image not found")
    return Response(att_svc.read_bytes(att), media_type=att.media_type,
                    headers={"Cache-Control": "private, max-age=3600", "Content-Disposition": "inline"})


@router.get("/status")
def status(db: Session = Depends(get_db)):
    s = get_settings()
    cfg = (db.get(AppSetting, "agent") or AppSetting(value={})).value
    prov = cfg.get("provider") or s.llm_provider
    return {"provider": prov, "configured": provider_configured(prov), "model": cfg.get("model") or s.llm_model or None}


@router.get("/conversations")
def conversations(c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    rows = db.scalars(select(Conversation).where(Conversation.customer_id == c.id).order_by(Conversation.updated_at.desc()).limit(30)).all()
    return [{"id": r.id, "title": r.title, "status": r.status, "updated_at": r.updated_at.isoformat()} for r in rows]


@router.post("/conversations")
def new_conversation(c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    conv = Conversation(customer_id=c.id, state={})
    db.add(conv)
    db.commit()
    return {"id": conv.id, "title": conv.title, "status": conv.status}


@router.get("/conversations/{cid}/messages")
def messages(cid: int, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    conv = _conv(db, c, cid)
    rows = db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)).all()
    return {"conversation": {"id": conv.id, "title": conv.title, "status": conv.status}, "messages": [msg_out(m) for m in rows]}


@router.delete("/conversations/{cid}")
def delete_conversation(cid: int, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    db.delete(_conv(db, c, cid))
    db.commit()
    return {"deleted": True}


class ChatIn(BaseModel):
    message: str = Field("", max_length=4000)
    attachment_ids: list[int] = Field(default_factory=list, max_length=8)
    meta: dict | None = None


def _clean_meta(meta: dict | None) -> dict:
    meta = meta or {}
    out = {}
    if isinstance(meta.get("confirm_action_id"), str) and len(meta["confirm_action_id"]) < 20:
        out["confirm_action_id"] = meta["confirm_action_id"]
    if isinstance(meta.get("source"), str):
        out["source"] = meta["source"][:30]
    return out


@router.post("/conversations/{cid}/messages")
def send(cid: int, body: ChatIn, request: Request, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    limiter.check(f"chat:{c.id}", get_settings().rate_limit_chat_per_minute)
    conv = _conv(db, c, cid)
    try:
        res = run_turn(db, c, conv, body.message, meta=_clean_meta(body.meta), attachment_ids=body.attachment_ids)
        db.commit()
    except ServiceError:
        db.rollback()
        raise
    except LLMError as e:
        db.rollback()
        raise HTTPException(503, f"Assistant unavailable: {e}")
    m = db.get(Message, res["message_id"])
    return {"message": msg_out(m), "tools_used": res["tools_used"], "latency_ms": res["latency_ms"]}


@router.post("/conversations/{cid}/stream")
def stream(cid: int, body: ChatIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    """SSE: live progress events (thinking / tool use), then the final message. Text is sent in chunks once grounded."""
    limiter.check(f"chat:{c.id}", get_settings().rate_limit_chat_per_minute)
    _conv(db, c, cid)
    customer_id = c.id
    q: queue.Queue = queue.Queue()

    def worker():
        s = SessionLocal()
        try:
            cust = s.get(Customer, customer_id)
            conv = s.get(Conversation, cid)
            res = run_turn(s, cust, conv, body.message, meta=_clean_meta(body.meta), on_event=q.put, attachment_ids=body.attachment_ids)
            s.commit()
            m = s.get(Message, res["message_id"])
            q.put({"type": "final", "message": msg_out(m), "tools_used": res["tools_used"]})
        except ServiceError as e:
            s.rollback()
            q.put({"type": "error", "error": e.to_dict()})
        except Exception as e:  # noqa: BLE001
            s.rollback()
            q.put({"type": "error", "error": {"code": "internal_error", "message": "The assistant failed to respond. Please retry."}})
            import logging
            logging.getLogger("novaship.chat").exception("stream failed: %s", e)
        finally:
            s.close()
            q.put(None)

    threading.Thread(target=worker, daemon=True).start()

    def gen():
        while True:
            ev = q.get()
            if ev is None:
                break
            if ev["type"] == "final":
                text = ev["message"]["content"]
                words = text.split(" ")
                for i in range(0, len(words), 6):
                    yield f"data: {json.dumps({'type': 'delta', 'text': ' '.join(words[i:i + 6]) + (' ' if i + 6 < len(words) else '')})}\n\n"
            yield f"data: {json.dumps(ev, default=str)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class FeedbackIn(BaseModel):
    value: int = Field(..., ge=-1, le=1)


@router.post("/messages/{mid}/feedback")
def feedback(mid: int, body: FeedbackIn, c: Customer = Depends(current_customer), db: Session = Depends(get_db)):
    m = db.get(Message, mid)
    if not m or m.role != "assistant":
        raise HTTPException(404, "Not found")
    _conv(db, c, m.conversation_id)
    m.feedback = body.value or None
    db.commit()
    return {"ok": True}
