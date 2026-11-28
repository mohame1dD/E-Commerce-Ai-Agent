"""Multilingual embeddings.

Providers:
  * openai  - text-embedding-3-small (multilingual), dimensions=384
  * google  - text-embedding-004 (multilingual), output_dimensionality=384
  * local   - offline fallback: hashed character n-grams. Works for any script (Latin, Arabic,
              Arabizi) and needs no GPU or download, but is lexical rather than truly semantic.
All providers emit 384-dim L2-normalised vectors so they share the same pgvector columns.
Switching providers requires re-indexing (admin endpoint /api/admin/reindex).
"""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata

import httpx

from app.config import get_settings

DIM = 384
_ARABIC_DIACRITICS = re.compile(r"[ً-ْٰـ]")


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text.lower())
    text = _ARABIC_DIACRITICS.sub("", text)
    text = re.sub("[إأآا]", "ا", text)
    text = text.replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"\s+", " ", text).strip()


def _local_embed(text: str) -> list[float]:
    vec = [0.0] * DIM
    t = _normalize(text)
    words = re.findall(r"\w+", t)
    feats: list[tuple[str, float]] = [(f"w:{w}", 2.0) for w in words]
    for w in words:
        padded = f"#{w}#"
        for n in (3, 4):
            for i in range(len(padded) - n + 1):
                feats.append((f"c{n}:{padded[i:i + n]}", 1.0))
    for f, weight in feats:
        h = hashlib.blake2b(f.encode(), digest_size=8).digest()
        idx = int.from_bytes(h[:4], "little") % DIM
        sign = 1.0 if h[4] & 1 else -1.0
        vec[idx] += sign * weight
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _openai_embed(texts: list[str]) -> list[list[float]]:
    s = get_settings()
    r = httpx.post(f"{s.openai_base_url}/embeddings", timeout=30,
                   headers={"Authorization": f"Bearer {s.openai_api_key}"},
                   json={"model": "text-embedding-3-small", "input": texts, "dimensions": DIM})
    r.raise_for_status()
    return [d["embedding"] for d in r.json()["data"]]


def _google_embed(texts: list[str]) -> list[list[float]]:
    s = get_settings()
    reqs = [{"model": "models/text-embedding-004", "content": {"parts": [{"text": t}]}, "outputDimensionality": DIM} for t in texts]
    r = httpx.post("https://generativelanguage.googleapis.com/v1beta/models/text-embedding-004:batchEmbedContents",
                   params={"key": s.google_api_key}, json={"requests": reqs}, timeout=30)
    r.raise_for_status()
    out = []
    for e in r.json()["embeddings"]:
        v = e["values"]
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append([x / n for x in v])
    return out


def embed_many(texts: list[str]) -> list[list[float]]:
    provider = get_settings().embedding_provider
    if provider == "openai":
        out = []
        for i in range(0, len(texts), 96):
            out.extend(_openai_embed(texts[i:i + 96]))
        return out
    if provider == "google":
        out = []
        for i in range(0, len(texts), 96):
            out.extend(_google_embed(texts[i:i + 96]))
        return out
    return [_local_embed(t) for t in texts]


def embed(text: str) -> list[float]:
    try:
        return embed_many([text])[0]
    except Exception:  # remote embedding failure -> degrade gracefully to local
        return _local_embed(text)
