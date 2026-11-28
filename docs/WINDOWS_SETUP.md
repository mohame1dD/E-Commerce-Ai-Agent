# Windows setup

Tested path: Windows 10/11, Python 3.12 or 3.13, Node.js 20+, Docker Desktop. No GPU needed; the language model runs in the
provider's cloud.

## Option A: everything in Docker (simplest)

1. Install Docker Desktop and start it (wait for "Engine running").
2. Create `backend\.env` (see "API key" below). Only the LLM lines are needed; Docker sets the database address.
3. In the project folder:
   ```
   docker compose up --build
   ```
4. Open http://localhost:8080 (website) and http://localhost:8000/docs (API).
   The first start migrates and seeds the database automatically.

To reset all data: `docker compose down -v` then `docker compose up`.

## Option B: database in Docker, app run locally (best for development)

1. Database:
   ```
   docker run -d --name novaship-db -e POSTGRES_USER=novaship -e POSTGRES_PASSWORD=novaship -e POSTGRES_DB=novaship -p 5432:5432 pgvector/pgvector:pg16
   ```
   After a restart: `docker start novaship-db`.
2. Backend (CMD or PowerShell, in `backend\`):
   ```
   pip install -r requirements.txt
   alembic upgrade head
   python -m seed.seed --reset
   uvicorn app.main:app --reload --port 8000
   ```
3. Frontend (a second terminal, in `frontend\`):
   ```
   npm install
   npm run dev
   ```
   Open http://localhost:5173. The dev server forwards `/api` to the backend.

## API key (`backend\.env`)

Create the file with Notepad (`notepad .env` from the `backend` folder; make sure it isn't saved as `.env.txt`):
```
LLM_PROVIDER=google
LLM_MODEL=gemini-3.6-flash
LLM_FALLBACK_MODELS=gemini-3.1-flash-lite,gemini-3.7-flash,gemini-3.5-flash
GOOGLE_API_KEY=your-key
DATABASE_URL=postgresql+psycopg://novaship:novaship@127.0.0.1:5432/novaship?connect_timeout=10
```
Anthropic and OpenAI work the same way (`LLM_PROVIDER=anthropic` + `ANTHROPIC_API_KEY`, or `openai` + `OPENAI_API_KEY`).
Check which models your key can use right now: `python -m scripts.check_llm`.

## Common problems

| Symptom | Cause and fix |
|---|---|
| `alembic upgrade head` hangs or "connection timeout" | Database not running: start Docker Desktop, `docker start novaship-db` |
| `No API key configured` | `.env` missing the key, saved as `.env.txt`, or still contains the placeholder |
| `returned 404 ... no longer available` | Model retired: change `LLM_MODEL` (see `scripts.check_llm`) |
| `returned 503 (provider busy)` / `429` | Provider overloaded or free-tier limit: fallbacks kick in automatically; wait or use another model |
| `-replace was unexpected at this time` | A PowerShell command typed in CMD: type `powershell` first, or edit `.env` in Notepad |
| Chat says "Language model not configured" | The backend can't see an API key for the selected provider |
