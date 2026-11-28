# NovaShip architecture

## System overview

```mermaid
flowchart LR
  subgraph Browser
    UI["React + Vite + Tailwind<br/>shop, checkout, orders, support,<br/>profile, admin, Nova chat"]
  end
  subgraph Backend["FastAPI backend (Python)"]
    API["REST API + SSE<br/>auth, RBAC, rate limits,<br/>validation, security headers"]
    AGENT["Agent runner<br/>stateful tool-calling loop"]
    TOOLS["40 tools<br/>pydantic schemas"]
    SVC["Business services<br/>catalog, cart, pricing, orders,<br/>delivery, shipments, returns,<br/>support, RAG, notifications"]
    LLM["LLM client<br/>Anthropic / OpenAI / Gemini<br/>tools + images, retries, fallback"]
  end
  DB[("PostgreSQL 16 + pgvector<br/>38 tables")]
  FILES[("Uploaded images<br/>re-encoded, private")]
  EXT["External LLM API"]

  UI -- "JSON / multipart / SSE" --> API
  API --> AGENT
  API --> SVC
  AGENT --> LLM --> EXT
  AGENT --> TOOLS --> SVC
  SVC --> DB
  API --> FILES
```

The website and Nova use **the same services and database**: an item Nova adds to the cart is in the website cart, an order
Nova places shows up in My orders and the admin dashboard, and so on.

## The agent loop

```mermaid
sequenceDiagram
  participant C as Customer
  participant A as API (auth, validation, rate limit)
  participant R as Agent runner
  participant L as LLM
  participant T as Tools / services
  participant D as Database
  C->>A: message (+ optional photos)
  A->>R: authenticated customer, conversation
  R->>D: load recent messages, structured state, summary
  loop until answer or limits (8 steps, 16 tool calls, 90 s)
    R->>L: system rules + context + state + history + tool schemas
    L-->>R: text and/or tool calls (possibly several)
    R->>T: validate args, run each in a DB savepoint (timeout)
    T->>D: real queries / transactions
    T-->>R: structured result or error
    R->>R: update state, collect UI blocks, log tool trace
  end
  R->>R: output validation (secret leak filter, price grounding check)
  R->>D: save reply, blocks, metrics, state
  R-->>C: reply + validated UI blocks (cards, tables, slots, ticket)
```

### Who decides what

| The LLM decides | The backend decides (deterministic code) |
|---|---|
| What the customer means, in any language or register | Who the customer is (JWT), and what they may access |
| Whether to answer directly, ask a question or call tools | Prices, discounts, shipping fees and totals |
| Which tools to call and with which arguments | Stock, reservations and slot capacity (row locks) |
| How to phrase the answer, empathy, language | Eligibility rules (cancel, modify, reschedule, return) |
| What it sees in a photo | Whether a consequential action may execute (confirmation rules) |

### Structured conversation state
`app/agent/state.py` keeps, per conversation: the last product list with positions (for "the second one"), products discussed
(including which were recommended), cart lines with ids, shown delivery slots, the active order, images the customer sent,
pending actions awaiting confirmation, and a short working memory (goal, missing information). It is rendered into the prompt
every turn, so references never depend on raw history alone.

### Consequential actions (two-step, enforced in code)
1. The tool is called without `pending_action_id`: it validates eligibility, computes the exact outcome, stores a pending
   action and shows the customer a summary with Confirm buttons. Nothing changes.
2. On a later turn the tool is called with `pending_action_id` and `customer_confirmation_quote`. The backend checks the
   pending action exists, isn't expired (15 min / 3 turns), was created in an **earlier** turn, and that the quote appears in
   the customer's **latest** message. Only then does it execute the **stored** payload (the model can't change it).
Order confirmation also revalidates stock, prices and slots; if anything changed it returns the differences and asks again.
Orders are created in one transaction with an idempotency key, so retries or timeouts never duplicate an order.

### Memory
* Short term: recent messages + structured state. Long conversations are compacted: older messages are summarised by the
  model (ids, goals, pending items preserved). A summary is context only, never authorisation.
* Long term: preferences (size, colours, budget, delivery times...) only with explicit consent, fully viewable, editable and
  deletable by the customer (profile page or by asking Nova).

### Images (multimodal)
Uploads are decoded and re-encoded with Pillow (proves it's an image, strips EXIF/GPS, bounds size), stored outside the web
root and served only to the owner or staff. The current turn's images and the last two image turns are sent to the model as
real pixels; older images become text placeholders to save tokens. Text inside images is treated as untrusted data.
Visual product search asks the model for structured attributes (category, colours, style words) which the backend validates
against the catalogue vocabulary before running a normal hybrid search.

### Search and RAG
* Products: one SQL query combining pgvector cosine similarity, PostgreSQL full-text rank and structured filters (category,
  gender, price, colour, size, rating, sale), live stock, and delivery feasibility (warehouse transit times to the customer's zone).
* Knowledge base: markdown/txt/pdf/docx ingestion, heading-aware chunking, embeddings, versioning (one approved version per
  document key), approval workflow, priority (official policy 100 > FAQ 50 > blog 10), effective dates. Only approved,
  current documents are searchable; results carry a source id that the UI shows as a source chip.

### Reliability
LLM calls: timeouts, bounded retries honouring the provider's retry delay, automatic fallback to other models when busy.
Tools: per-tool savepoint (a failing tool can't corrupt the turn), statement timeout, structured errors, fault injection for
testing. If the model fails mid-turn, the reply states exactly what was already done.

### Security
JWT auth, roles (customer, support, admin) checked on every endpoint, ownership checks that return the same "not found" for
other customers' data, rate limits (login, chat, uploads), input validation everywhere, output validation of LLM replies,
validated UI blocks (the model never produces HTML), audit logs for every state change, no card data ever collected.

## Simulated integrations
| Integration | In this project |
|---|---|
| Payment | Simulated: cash on delivery or "online card (simulated)"; no card data, no real charge |
| Carrier / shipment events | Simulated: admin buttons advance shipments, cause delays or failed attempts |
| Notifications | Real in-app notifications; no email/SMS/push provider |
| Product images | Generated illustrative SVGs, clearly labelled |
| Products, customers, orders | Synthetic seed data |
