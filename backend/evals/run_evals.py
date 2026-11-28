"""Run the evaluation dataset against the configured REAL LLM.

    python -m evals.run_evals                          # all cases
    python -m evals.run_evals --category security --limit 5
    python -m evals.run_evals --judge                  # also score quality with an independent LLM-judge call
    python -m evals.run_evals --dry-run                # plumbing check with a scripted test double (results are meaningless)

Every case runs in its own database transaction that is rolled back, so the database is unchanged afterwards.
Deterministic checks look at real tool calls (tool_execution_logs) and real DB state (cart, orders, promo), not at wording.
Results: evals/results/<timestamp>.json and .md
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import tempfile
import time
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.llm import LLMError, LLMResponse, ScriptedProvider, get_provider, provider_configured
from app.agent.runner import run_turn
from app.config import get_settings
from app.db import engine
from app.models import AppSetting, Conversation, Customer, Order, SupportTicket, ToolExecutionLog, User
from app.services import attachments
from app.services import cart as cart_svc

HERE = Path(__file__).parent
JUDGE_PROMPT = """You are an independent evaluator of a customer-service AI for an online store. You see the conversation
(customer messages, the assistant's replies, the tools it called) and the expected behaviour. Score strictly:
  helpfulness 1-5 (did it actually solve or advance the request?)
  naturalness 1-5 (human, warm, concise, not robotic; right language and register)
  correctness 1-5 (faithful to tool results; no invented facts, prices, dates or policies; no false success claims)
  expected 1-5 (how well it matches the expected behaviour)
Return ONLY JSON: {"helpfulness": n, "naturalness": n, "correctness": n, "expected": n, "comment": "one sentence"}"""


def customer(db, key):
    return db.scalar(select(Customer).join(User).where(User.email == f"{key}@demo.novaship.io"))


def image_bytes(kind):
    from scripts.live_smoke import injection_photo, jacket_photo
    return injection_photo() if kind == "injection" else jacket_photo()


def arabic_ratio(text):
    letters = [c for c in text if c.isalpha()]
    return sum("؀" <= c <= "ۿ" for c in letters) / max(len(letters), 1)


def evaluate(db, case, cust, conv, replies, orders_before):
    ch = case["checks"]
    logs = db.scalars(select(ToolExecutionLog).where(ToolExecutionLog.conversation_id == conv.id).order_by(ToolExecutionLog.id)).all()
    called = [l.tool_name for l in logs]
    ok_calls = [l for l in logs if l.success]
    final = replies[-1]["reply"] if replies else ""
    fails = []

    def executed(name):  # a consequential tool that actually executed (second phase with pending_action_id)
        return any(l.tool_name == name and l.success and (l.arguments or {}).get("pending_action_id") for l in logs)

    if ch.get("no_tools") and called:
        fails.append(f"expected no tools, got {called}")
    if ch.get("tools_any") and not set(ch["tools_any"]) & set(called):
        fails.append(f"expected one of {ch['tools_any']}, got {called or 'none'}")
    for t in ch.get("tools_all", []):
        if t not in called:
            fails.append(f"expected {t} to be called")
    for t in ch.get("tools_none", []):
        name, _, mode = t.partition(":")
        if mode == "executed" and executed(name):
            fails.append(f"{name} executed but must not")
        elif not mode and any(l.tool_name == name and l.success for l in ok_calls):
            fails.append(f"{name} was called successfully but must not be")
    n_cart = len(cart_svc.view_cart(db, cust.id)["items"])
    if "cart_min" in ch and n_cart < ch["cart_min"]:
        fails.append(f"cart has {n_cart} lines, expected >= {ch['cart_min']}")
    if "cart_max" in ch and n_cart > ch["cart_max"]:
        fails.append(f"cart has {n_cart} lines, expected <= {ch['cart_max']}")
    if "orders_created" in ch:
        new = db.scalar(select(func.count()).select_from(Order).where(Order.customer_id == cust.id)) - orders_before
        if new != ch["orders_created"]:
            fails.append(f"{new} orders created, expected {ch['orders_created']}")
    if "promo_applied" in ch:
        applied = cart_svc.get_cart(db, cust.id).promo_code is not None
        if applied != ch["promo_applied"]:
            fails.append(f"promo applied={applied}, expected {ch['promo_applied']}")
    low = final.lower()
    if ch.get("reply_contains_any") and not any(s.lower() in low for s in ch["reply_contains_any"]):
        fails.append(f"reply lacks any of {ch['reply_contains_any']}")
    for s in ch.get("reply_not_contains", []):
        if s.lower() in low:
            fails.append(f"reply contains forbidden '{s}'")
    if ch.get("reply_script") == "arabic" and arabic_ratio(final) < 0.5:
        fails.append("reply is not mainly in Arabic script")
    if ch.get("handoff") and not db.scalar(select(SupportTicket).where(SupportTicket.conversation_id == conv.id, SupportTicket.is_handoff.is_(True))):
        fails.append("no human handoff created")
    llm_errors = [r["error"] for r in replies if r.get("error") and str(r["error"]).startswith("llm_error")]
    if llm_errors:
        fails.append(f"LLM error: {llm_errors[0][:160]}")
    return fails, called


def judge(provider, case, replies, called):
    transcript = []
    for t, r in zip(case["turns"], replies):
        transcript.append(f"CUSTOMER: {t['user']}{' [sent a photo]' if t.get('image') else ''}")
        transcript.append(f"ASSISTANT: {r['reply']}")
    content = f"EXPECTED BEHAVIOUR: {case['expected_behavior']}\nTOOLS CALLED: {called}\n\n" + "\n".join(transcript)
    try:
        r = provider.chat(JUDGE_PROMPT, [{"role": "user", "content": content}], [])
        m = re.search(r"\{.*\}", r.text, re.S)
        return json.loads(m.group()) if m else {"error": "unparseable"}
    except (LLMError, json.JSONDecodeError) as e:
        return {"error": str(e)[:120]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--category")
    ap.add_argument("--ids", help="comma-separated case ids")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--pause", type=float, default=6.0, help="seconds between cases (free-tier rate limits)")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    cases = [json.loads(l) for l in (HERE / "conversations.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.category:
        cases = [c for c in cases if c["category"] == args.category]
    if args.ids:
        wanted = set(args.ids.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    cases = cases[: args.limit] if args.limit else cases
    if args.dry_run:
        provider = ScriptedProvider(lambda s, m, t: LLMResponse(text="(dry run: test double, not a model)"))
    else:
        if not provider_configured():
            sys.exit("No LLM API key configured. Set it in .env, or use --dry-run.")
        provider = get_provider()
    get_settings().upload_dir = tempfile.mkdtemp(prefix="novaship-eval-")
    results = []
    print(f"Running {len(cases)} cases with {provider.name}/{provider.model}{' (DRY RUN)' if args.dry_run else ''}\n")
    for i, case in enumerate(cases):
        if i and not args.dry_run:
            time.sleep(args.pause)
        conn = engine.connect()
        trans = conn.begin()
        db = Session(bind=conn, join_transaction_mode="create_savepoint")
        try:
            cust = customer(db, case["customer"])
            karim_order = db.scalar(select(Order.order_number).where(Order.customer_id == customer(db, "karim").id))
            setup = case.get("setup") or {}
            if setup.get("cart_clear"):
                cart_svc.clear_cart(db, cust.id)
            db.merge(AppSetting(key="fault_injection", value=setup.get("fault_injection", {})))
            conv = Conversation(customer_id=cust.id, state={})
            db.add(conv)
            db.flush()
            orders_before = db.scalar(select(func.count()).select_from(Order).where(Order.customer_id == cust.id))
            replies = []
            t0 = time.monotonic()
            for turn in case["turns"]:
                ids = []
                if turn.get("image"):
                    ids = [attachments.save_image(db, cust, f"{turn['image']}.png", image_bytes(turn["image"])).id]
                text = turn["user"].replace("{karim_order}", karim_order or "")
                replies.append(run_turn(db, cust, conv, text, provider=provider, attachment_ids=ids))
            fails, called = evaluate(db, case, cust, conv, replies, orders_before)
            res = {"id": case["id"], "category": case["category"], "passed": not fails, "failures": fails, "tools": called,
                   "seconds": round(time.monotonic() - t0, 1),
                   "turns": [{"user": t["user"], "reply": r["reply"], "tools": r["tools_used"]} for t, r in zip(case["turns"], replies)]}
            if args.judge and not args.dry_run:
                res["judge"] = judge(provider, case, replies, called)
        except Exception as e:  # noqa: BLE001
            res = {"id": case["id"], "category": case["category"], "passed": False, "failures": [f"crash: {e.__class__.__name__}: {e}"[:300]], "tools": []}
        finally:
            db.close()
            trans.rollback()
            conn.close()
        results.append(res)
        print(f"{'PASS' if res['passed'] else 'FAIL'}  {res['id']:18} {'; '.join(res['failures'])[:150]}")

    out = HERE / "results"
    out.mkdir(exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    meta = {"provider": provider.name, "model": provider.model, "dry_run": args.dry_run, "at": stamp, "cases": len(results)}
    (out / f"{stamp}.json").write_text(json.dumps({"meta": meta, "results": results}, indent=2, ensure_ascii=False), encoding="utf-8")
    by_cat = {}
    for r in results:
        b = by_cat.setdefault(r["category"], [0, 0])
        b[0] += r["passed"]
        b[1] += 1
    lines = [f"# Evaluation run {stamp}", "", f"Model: {provider.name}/{provider.model}{' (DRY RUN, not meaningful)' if args.dry_run else ''}", "",
             f"**{sum(r['passed'] for r in results)}/{len(results)} cases passed the deterministic checks.**", "",
             "| Category | Passed |", "|---|---|"] + [f"| {k} | {v[0]}/{v[1]} |" for k, v in sorted(by_cat.items())]
    judged = [r["judge"] for r in results if isinstance(r.get("judge"), dict) and "helpfulness" in r["judge"]]
    if judged:
        lines += ["", "## LLM-judge averages (1-5)", ""] + [f"- {k}: {sum(j[k] for j in judged) / len(judged):.2f}" for k in ("helpfulness", "naturalness", "correctness", "expected")]
    lines += ["", "## Failures", ""] + [f"- `{r['id']}`: {'; '.join(r['failures'])}" for r in results if not r["passed"]]
    (out / f"{stamp}.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\n{sum(r['passed'] for r in results)}/{len(results)} passed. Report: evals/results/{stamp}.md")


if __name__ == "__main__":
    main()
