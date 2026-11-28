"""Talk to the real agent from a terminal (uses the configured LLM provider and the development database).

    python -m scripts.chat_cli --email lea@demo.novaship.io

Commands:  /image <path> [message]   attach an image (JPEG/PNG/WEBP/GIF)
           /new                      start a new conversation
           /state                    print the structured conversation state
           /quit
Every turn is COMMITTED: carts, orders and reschedules you confirm really change the dev database.
"""
from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path

from sqlalchemy import select

from app.agent.llm import LLMError, get_provider, provider_configured
from app.agent.runner import run_turn
from app.db import SessionLocal
from app.models import Conversation, Customer, User
from app.services import attachments
from app.services.common import ServiceError


def describe_blocks(blocks: list[dict]) -> str:
    out = []
    for b in blocks:
        d = b["data"]
        if b["type"] == "product_cards":
            out += [f"    [{pos}] #{p['product_id']} {p['name']} ${p['price']:.2f}" for pos, p in zip(d.get("positions", range(1, 99)), d["products"])]
        elif b["type"] == "delivery_slots":
            sl = d["slots"] or d.get("alternatives", [])
            out += [f"    slot {s['slot_id']}: {s['weekday']} {s['date']} {s['window']}" for s in sl[:8]]
        elif b["type"] in ("order_summary", "confirmation"):
            out.append(f"    <{b['type']}> pending_action={d.get('pending_action_id')}")
        else:
            out.append(f"    <{b['type']}>")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", default="lea@demo.novaship.io")
    ap.add_argument("--provider", default=None)
    args = ap.parse_args()
    if not provider_configured(args.provider):
        sys.exit("No API key configured for the selected LLM provider. Set ANTHROPIC_API_KEY / OPENAI_API_KEY / GOOGLE_API_KEY in .env.")
    db = SessionLocal()
    cust = db.scalar(select(Customer).join(User).where(User.email == args.email))
    if not cust:
        sys.exit(f"No customer {args.email}")
    provider = get_provider(args.provider)
    conv = Conversation(customer_id=cust.id, state={})
    db.add(conv)
    db.commit()
    print(f"Chatting as {cust.user.full_name} via {provider.name}/{provider.model}. Conversation {conv.id}. /quit to exit.")
    while True:
        try:
            line = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            continue
        if line == "/quit":
            break
        if line == "/new":
            conv = Conversation(customer_id=cust.id, state={})
            db.add(conv)
            db.commit()
            print(f"(new conversation {conv.id})")
            continue
        if line == "/state":
            db.refresh(conv)
            print(json.dumps(conv.state, indent=2, ensure_ascii=False)[:4000])
            continue
        ids, text = [], line
        if line.startswith("/image "):
            parts = shlex.split(line[7:])
            path, text = Path(parts[0]), " ".join(parts[1:])
            try:
                att = attachments.save_image(db, cust, path.name, path.read_bytes())
                db.commit()
                ids = [att.id]
                print(f"(attached image {att.id}, {att.width}x{att.height})")
            except (OSError, ServiceError) as e:
                print(f"(image rejected: {e})")
                continue
        try:
            res = run_turn(db, cust, conv, text, provider=provider, attachment_ids=ids)
            db.commit()
        except (ServiceError, LLMError) as e:
            db.rollback()
            print(f"(error: {e})")
            continue
        print(f"\nnova> {res['reply']}")
        if res["blocks"]:
            print(describe_blocks(res["blocks"]))
        print(f"    tools: {', '.join(res['tools_used']) or 'none'} | {res['latency_ms']} ms")


if __name__ == "__main__":
    main()
