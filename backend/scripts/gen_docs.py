"""Generate docs that must match the code exactly: ER diagram (from SQLAlchemy metadata), API reference and OpenAPI JSON
(from FastAPI), agent tool reference (from the tool registry).   python -m scripts.gen_docs"""
import json
from pathlib import Path

from app.agent.tools import TOOLS, _simplify
from app.db import Base
from app.main import app
from app import models  # noqa: F401

DOCS = Path(__file__).resolve().parents[2] / "docs"


def er():
    lines = ["# Database ER diagram", "", "Generated from the SQLAlchemy models (`backend/app/models.py`) by `python -m scripts.gen_docs`.",
             f"{len(Base.metadata.tables)} tables. Render with any Mermaid viewer (GitHub, VS Code, mermaid.live).", "", "```mermaid", "erDiagram"]
    rels = set()
    for t in sorted(Base.metadata.tables.values(), key=lambda t: t.name):
        lines.append(f"  {t.name} {{")
        for c in t.columns:
            typ = str(c.type).split("(")[0].replace(" ", "_").replace("[]", "_array").lower() or "col"
            typ = {"vector": "vector384", "tsvector": "tsvector"}.get(typ, typ)
            key = "PK" if c.primary_key else ("FK" if c.foreign_keys else ("UK" if c.unique else ""))
            lines.append(f"    {typ} {c.name}{' ' + key if key else ''}")
            for fk in c.foreign_keys:
                rels.add((fk.column.table.name, t.name, c.name))
        lines.append("  }")
    for parent, child, col in sorted(rels):
        lines.append(f'  {parent} ||--o{{ {child} : "{col}"')
    lines.append("```")
    (DOCS / "ER_DIAGRAM.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def api():
    spec = app.openapi()
    (DOCS / "openapi.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    lines = ["# API reference", "", "Generated from the FastAPI app. Interactive docs: run the backend and open http://localhost:8000/docs.",
             "Full machine-readable spec: `docs/openapi.json`.", "",
             "Auth: `POST /api/auth/login` returns a JWT; send `Authorization: Bearer <token>`. Roles: customer, support, admin.",
             "Errors: `{\"error\": {\"code\", \"message\", \"details?\"}}` with a meaningful HTTP status.", ""]
    groups = {}
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            tag = (op.get("tags") or ["other"])[0]
            groups.setdefault(tag, []).append((path, method.upper(), (op.get("summary") or "").strip(), (op.get("description") or "").strip().split("\n")[0]))
    for tag, rows in groups.items():
        lines += [f"## {tag}", "", "| Method | Path | Summary |", "|---|---|---|"]
        lines += [f"| {m} | `{p}` | {d or s} |" for p, m, s, d in rows]
        lines.append("")
    (DOCS / "API.md").write_text("\n".join(lines), encoding="utf-8")


def tools():
    lines = ["# Agent tools", "", f"{len(TOOLS)} tools exposed to the LLM through native tool calling. Generated from `backend/app/agent/tools.py`.", "",
             "All tools act only for the authenticated customer (the model never chooses whose data it reads), validate input with pydantic,",
             "run inside a database savepoint, have a statement timeout, return structured JSON (`ok` + data or `error.code/message`)",
             "and are logged in `tool_execution_logs`; state-changing services also write `audit_logs`.", "",
             "**Two-step tools** (marked *needs confirmation*) first validate and create a pending action shown to the customer;",
             "they only execute when called again with `pending_action_id` and `customer_confirmation_quote`, which the backend checks",
             "against the customer's latest message, and only if the pending action was created in an earlier turn.", ""]
    for cat in ["product", "customer", "cart", "order", "shipment", "support", "conversation"]:
        lines += [f"## {cat.title()} tools", ""]
        for t in [t for t in TOOLS.values() if t.category == cat]:
            params = _simplify(t.args.model_json_schema()).get("properties", {})
            lines += [f"### `{t.name}`{' (needs confirmation)' if t.consequential or 'pending_action_id' in params else ''}", "", t.description.replace("\n", " "), ""]
            if params:
                lines += ["| Parameter | Type | Description |", "|---|---|---|"]
                for k, v in params.items():
                    typ = v.get("type", "") + (f" ({', '.join(map(str, v['enum']))})" if v.get("enum") else "")
                    lines.append(f"| `{k}` | {typ} | {v.get('description', '').replace('|', '/')} |")
                lines.append("")
    (DOCS / "AGENT_TOOLS.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    DOCS.mkdir(exist_ok=True)
    er()
    api()
    tools()
    print("Wrote docs/ER_DIAGRAM.md, docs/API.md, docs/openapi.json, docs/AGENT_TOOLS.md")
