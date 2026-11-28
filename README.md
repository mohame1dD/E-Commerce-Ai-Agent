# NovaShip

An AI-powered e-commerce and shipment platform for a fictional international fashion store. Customers shop on a normal
website **or** talk to **Nova**, a multimodal LLM agent that searches the catalogue (also from photos), manages the cart,
books delivery windows, places orders, tracks and reschedules shipments, handles returns and complaints, and hands off to a
human when needed. In English, French, Arabic, Lebanese Arabic and Arabizi.

Both channels use the same backend and database, so anything Nova does shows up on the website and in the admin dashboard.

## Highlights

* **Real LLM agent with native tool calling.** Anthropic, OpenAI or Google Gemini (configurable, with automatic fallback
  models). There are no keyword rules or conversation trees: the model interprets messages and chooses among 40 backend tools.
* **Multimodal:** customers attach photos in the chat; images are sanitised and passed to the model. There's also a visual
  product search on the shop page.
* **Deterministic business core:** prices, discounts, fees, stock, slot capacity and eligibility are computed by backend code
  with database transactions, row locks and idempotency keys, never by the model.
* **Backend-enforced confirmations:** orders, cancellations, changes, rescheduling, address changes and returns run in two
  steps and only execute when the customer's own latest message confirms (see `docs/ARCHITECTURE.md`).
* **Structured memory:** product lists, cart lines, slots, orders, images and pending actions are tracked with real ids;
  long conversations are summarised; long-term preferences require consent and can be viewed and deleted.
* **RAG** over versioned, approved policy documents with source priority and citations.
* **Proactive notifications:** delays, failed deliveries, dispatch, back in stock, support replies.
* **Admin and support:** dashboard, products, inventory, customers, orders, shipment simulator, delivery slots, knowledge
  base, agent configuration with fault injection, support inbox with handoff summaries, monitoring, audit log.

## Tech stack
React 18, Vite, Tailwind CSS · Python, FastAPI, SQLAlchemy 2, Alembic · PostgreSQL 16 + pgvector · Pillow (image
sanitising) · Pytest, Playwright · Docker Compose.

## Quick start

Full Windows instructions: `docs/WINDOWS_SETUP.md`.

1. Create `backend/.env` from `.env.example` and add **one** LLM key, e.g.
   ```
   LLM_PROVIDER=google
   LLM_MODEL=gemini-3.6-flash
   LLM_FALLBACK_MODELS=gemini-3.1-flash-lite,gemini-3.7-flash
   GOOGLE_API_KEY=...
   ```
2. **With Docker:** `docker compose up --build`, then open http://localhost:8080.
3. **Without Docker for the app** (database still in Docker):
   ```
   docker run -d --name novaship-db -e POSTGRES_USER=novaship -e POSTGRES_PASSWORD=novaship -e POSTGRES_DB=novaship -p 5432:5432 pgvector/pgvector:pg16
   cd backend && pip install -r requirements.txt && alembic upgrade head && python -m seed.seed --reset
   uvicorn app.main:app --reload --port 8000
   cd frontend && npm install && npm run dev        # http://localhost:5173
   ```
4. Sign in as `lea@demo.novaship.io` / `NovaShip#2026` and press **Ask Nova**. Admin: `admin@novaship.io`.
   Walkthrough of all 12 required scenarios: `docs/DEMO_GUIDE.md`.

Check your LLM setup at any time: `python -m scripts.check_llm` (which models answer, latency, tool calling).

## Testing

| What | Command | Result on the build machine |
|---|---|---|
| Backend unit, integration and agent-flow tests (real PostgreSQL; scripted LLM test double drives the real tools) | `cd backend && pytest` | 83 passed |
| LLM provider wire formats (Anthropic, OpenAI, Gemini: text, images, tools, retries, fallback) | included above | passed |
| Live smoke test against the real LLM (6 checks, rolled back) | `python -m scripts.live_smoke` | 6/6 passed with Gemini on the author's machine |
| Evaluation set: 169 conversations (33 multi-turn) with deterministic checks on tools and DB state, optional LLM judge | `python -m evals.run_evals [--judge]` | Runner verified with `--dry-run`; **a live run must be done with an API key** |
| Browser visual tests: 31 pages × 7 viewports with automated layout checks | `python frontend/visual-tests/run_visual.py` | 217/217 clean (see `docs/VISUAL_TESTING_REPORT.md`) |

Tests need a PostgreSQL database `novaship_test` (with pgvector) owned by `novaship`; it's migrated and seeded automatically.

## Documentation
* `docs/ARCHITECTURE.md`: system and agent architecture diagrams, design decisions, simulated integrations
* `docs/ER_DIAGRAM.md`: database ER diagram (38 tables, generated from the models)
* `docs/API.md` and `docs/openapi.json`: API reference (interactive at http://localhost:8000/docs)
* `docs/AGENT_TOOLS.md`: every agent tool, its parameters and its confirmation behaviour
* `docs/WINDOWS_SETUP.md`, `docs/DEMO_GUIDE.md`, `docs/VISUAL_TESTING_REPORT.md`, `PROGRESS.md`

Regenerate the generated docs with `cd backend && python -m scripts.gen_docs`.

## Project structure
```
backend/
  app/agent/       llm.py (providers), runner.py (agent loop), tools.py (40 tools), state.py, prompts.py
  app/services/    catalog, cart, orders, delivery, shipments, support, knowledge (RAG), attachments, visual_search, ...
  app/api/         customer.py, chat.py (incl. SSE + uploads), admin.py, images.py
  alembic/         migrations      seed/  synthetic data + knowledge-base documents
  tests/           pytest suite    evals/ dataset + runner    scripts/ chat CLI, live smoke, model check, fixtures, docs
frontend/
  src/components/  Layout, Chat (attachments, streaming), validated UI blocks, ui kit
  src/pages/       shop, checkout, orders, account, admin/
  visual-tests/    Playwright visual test runner
docs/              architecture, ER diagram, API, tools, setup, demo, visual report, screenshots
```

## Simulated parts (clearly not real integrations)
Payments (cash on delivery or "online card (simulated)"; no card data is ever collected), carrier events (moved by admin
simulator buttons), product data and images (synthetic; images are generated and labelled "illustrative"). Notifications
are real in-app notifications; no email/SMS provider is connected.

## Known limitations
* The 169-conversation evaluation hasn't been run against a live model yet (the build machine has no LLM access); run it
  with your key. The 6-check live smoke test passed with Gemini.
* The offline embedding fallback (`EMBEDDING_PROVIDER=local`) is lexical (character n-grams), not truly semantic. Set
  `EMBEDDING_PROVIDER=openai` or `google` for multilingual semantic search, then `POST /api/admin/reindex`.
* Free LLM tiers (e.g. Gemini free) can be slow or busy at peak times; fallback models help, a paid tier helps more.
* Assistant streaming sends live progress events; the final text is chunked after it's generated, not streamed token by token.
* Rate limiting is in-memory (single instance). Multiple instances would need Redis.
* Docker images couldn't be built on the build machine (Docker Hub blocked); `docker compose config` validates and the
  same image (pgvector/pgvector:pg16) was used successfully on Windows.
* Visual tests ran in Chromium only.
* Consolidated shipments: an order with items from several warehouses ships as one parcel from the slowest warehouse.
