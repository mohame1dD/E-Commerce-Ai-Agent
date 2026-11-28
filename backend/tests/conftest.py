"""Test fixtures. Tests run against a real PostgreSQL + pgvector database (novaship_test), migrated with Alembic and
seeded with the same synthetic data. Every test runs inside a transaction that is rolled back afterwards."""
import os

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://novaship:novaship@localhost:5432/novaship_test")
os.environ.setdefault("JWT_SECRET", "test-secret-test-secret-test-secret-123")

import json  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.agent.llm import LLMResponse, ScriptedProvider, ToolCall  # noqa: E402
from app.db import engine  # noqa: E402
from app.models import Conversation, Customer, User  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def database():
    env = {**os.environ}
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True, capture_output=True)
    subprocess.run([sys.executable, "-m", "seed.seed"], cwd=ROOT, env=env, check=True, capture_output=True)
    yield


@pytest.fixture()
def db():
    conn = engine.connect()
    trans = conn.begin()
    s = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        yield s
    finally:
        s.close()
        trans.rollback()
        conn.close()


def get_customer(db, key: str) -> Customer:
    return db.scalar(select(Customer).join(User).where(User.email == f"{key}@demo.novaship.io"))


@pytest.fixture()
def lea(db):
    return get_customer(db, "lea")


@pytest.fixture()
def karim(db):
    return get_customer(db, "karim")


@pytest.fixture()
def conv_factory(db):
    def make(customer):
        c = Conversation(customer_id=customer.id, state={})
        db.add(c)
        db.flush()
        return c
    return make


def tool_results(messages, name=None):
    """All tool results (parsed) in the message list, optionally filtered by tool name."""
    calls = {}
    out = []
    for m in messages:
        if m["role"] == "assistant":
            for tc in m.get("tool_calls") or []:
                calls[tc["id"]] = tc["name"]
        if m["role"] == "tool" and (name is None or calls.get(m["tool_call_id"]) == name):
            out.append(json.loads(m["content"]))
    return out


class Script:
    """Scripted test double: each step is a list of (tool_name, args or callable(messages)->args) or a final text."""

    def __init__(self, steps):
        self.steps = list(steps)
        self.calls = 0
        self.systems = []

    def __call__(self, system, messages, tools):
        self.systems.append(system)
        self.calls += 1
        if not self.steps:
            return LLMResponse(text="(script exhausted)")
        step = self.steps.pop(0)
        if callable(step) and not isinstance(step, (list, str)):
            step = step(messages)
        if isinstance(step, str):
            return LLMResponse(text=step, input_tokens=100, output_tokens=20)
        tcs = []
        for i, (name, args) in enumerate(step):
            if callable(args):
                args = args(messages)
            tcs.append(ToolCall(id=f"t{self.calls}_{i}", name=name, arguments=args))
        return LLMResponse(tool_calls=tcs, input_tokens=100, output_tokens=20)


def scripted(steps) -> tuple[ScriptedProvider, Script]:
    sc = Script(steps)
    return ScriptedProvider(sc), sc


@pytest.fixture(autouse=True)
def reset_rate_limits():
    from app.security import limiter
    limiter._hits.clear()
    yield
