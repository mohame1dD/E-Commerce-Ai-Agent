"""Ping LLM models with your key and show which ones answer right now (status, Google's message, latency).

    python -m scripts.check_llm
    python -m scripts.check_llm gemini-3.7-flash gemini-3.5-flash gemini-flash-latest
"""
from __future__ import annotations

import sys
import time

from app.agent.llm import LLMError, get_provider, provider_configured
from app.config import get_settings

TOOL = [{"name": "search_products", "description": "Search the catalog.",
         "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}]


def main():
    s = get_settings()
    if not provider_configured():
        sys.exit("No API key configured for LLM_PROVIDER in .env")
    models = sys.argv[1:] or [m for m in [s.llm_model, *s.llm_fallback_models.split(",")] if m.strip()] or [None]
    print(f"Provider: {s.llm_provider}\n")
    for m in dict.fromkeys(models):
        p = get_provider(model=m.strip() if m else None)
        p.fallbacks = lambda: []  # test each model on its own
        t0 = time.monotonic()
        try:
            r = p.chat("You are a shop assistant. Use the tool when asked to search.",
                       [{"role": "user", "content": "Search for black jackets."}], TOOL)
            used_tool = bool(r.tool_calls)
            print(f"OK    {p.model:28} {int((time.monotonic() - t0) * 1000):6} ms  tool call: {'yes' if used_tool else 'no'}")
        except LLMError as e:
            print(f"FAIL  {p.model:28} {int((time.monotonic() - t0) * 1000):6} ms  {str(e)[:220]}")
    print("\nPut a working model in LLM_MODEL and others in LLM_FALLBACK_MODELS (comma separated).")


if __name__ == "__main__":
    main()
