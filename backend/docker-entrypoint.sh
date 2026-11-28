#!/bin/sh
set -e
echo "Waiting for PostgreSQL..."
python - <<'PY'
import time, psycopg, os
url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
for i in range(60):
    try:
        psycopg.connect(url, connect_timeout=3).close(); break
    except Exception:
        time.sleep(1)
else:
    raise SystemExit("PostgreSQL not reachable")
PY
alembic upgrade head
python -m seed.seed || true   # seeds only an empty database
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
