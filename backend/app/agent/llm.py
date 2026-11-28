"""Provider-neutral LLM client with native tool calling for Anthropic, OpenAI and Google Gemini.

Internal message format (provider independent):
  {"role": "user", "content": str | [{"type": "text", "text": str} | {"type": "image", "media_type": str, "data": base64}]}
  {"role": "assistant", "content": str | None, "tool_calls": [{"id", "name", "arguments": dict}]}
  {"role": "tool", "tool_call_id": str, "name": str, "content": str}
"""
from __future__ import annotations

import copy
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

import httpx

from app.config import get_settings

DEFAULT_MODELS = {"anthropic": "claude-sonnet-5-5", "openai": "gpt-4.1-mini", "google": "gemini-3.8-flash"}
# Approximate USD per 1M tokens (input, output). Used for *estimated* cost only; edit to match your contract.
PRICING = {"claude-haiku": (1.0, 5.0), "claude-sonnet": (3.0, 15.0), "claude-opus": (5.0, 25.0),
           "gpt-4.1-mini": (0.4, 1.6), "gpt-4.1": (2.0, 8.0), "gpt-4o-mini": (0.15, 0.6), "gpt-4o": (2.5, 10.0),
           "gemini-2.5-flash": (0.3, 2.5), "gemini-2.5-pro": (1.25, 10.0)}


class LLMError(Exception):
    def __init__(self, message: str, retryable: bool = False, retry_after: float | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


MAX_RETRY_WAIT = 30.0


def _error_detail(r: httpx.Response) -> str:
    try:
        err = r.json().get("error")
        msg = err.get("message") if isinstance(err, dict) else err
        return str(msg or r.text)[:300]
    except ValueError:
        return r.text[:300] or "(no details)"


def _retry_after(r: httpx.Response) -> float | None:
    """Seconds the provider asked us to wait: Retry-After header, or Google's RetryInfo.retryDelay ("17s")."""
    h = r.headers.get("retry-after")
    if h:
        try:
            return float(h)
        except ValueError:
            pass
    try:
        for d in (r.json().get("error", {}) or {}).get("details", []) or []:
            delay = d.get("retryDelay")
            if isinstance(delay, str) and delay.endswith("s"):
                return float(delay[:-1])
    except (ValueError, AttributeError):
        pass
    return None


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    stop_reason: str | None = None
    # Provider-native assistant content that must be echoed back verbatim on the next call
    # (Gemini 3 "thoughtSignature" parts). {"provider": "google", "parts": [...]}
    raw: dict | None = None
    model_used: str | None = None


def text_of(content) -> str:
    """Plain text of a message content (string or list of parts)."""
    if isinstance(content, str):
        return content
    return "\n".join(p.get("text", "") for p in content or [] if p.get("type") == "text")


def _parts(content) -> list[dict]:
    return [{"type": "text", "text": content}] if isinstance(content, str) else list(content or [])


def anthropic_user_content(content):
    if isinstance(content, str):
        return content
    out = []
    for p in sorted(_parts(content), key=lambda x: x["type"] != "image"):  # images before text, as Anthropic recommends
        if p["type"] == "image":
            out.append({"type": "image", "source": {"type": "base64", "media_type": p["media_type"], "data": p["data"]}})
        elif p.get("text"):
            out.append({"type": "text", "text": p["text"]})
    return out


def openai_user_content(content):
    if isinstance(content, str):
        return content
    out = []
    for p in _parts(content):
        if p["type"] == "image":
            out.append({"type": "image_url", "image_url": {"url": f"data:{p['media_type']};base64,{p['data']}", "detail": "auto"}})
        elif p.get("text"):
            out.append({"type": "text", "text": p["text"]})
    return out


def gemini_user_parts(content) -> list[dict]:
    out = []
    for p in _parts(content):
        if p["type"] == "image":
            out.append({"inlineData": {"mimeType": p["media_type"], "data": p["data"]}})
        elif p.get("text"):
            out.append({"text": p["text"]})
    return out or [{"text": "..."}]


def estimate_cost(model: str, inp: int, out: int) -> float:
    rate = next((v for k, v in sorted(PRICING.items(), key=lambda kv: -len(kv[0])) if model.startswith(k)), (3.0, 15.0))
    return round(inp / 1e6 * rate[0] + out / 1e6 * rate[1], 6)


class Provider:
    name = "base"

    def __init__(self, model: str | None = None, temperature: float | None = None):
        s = get_settings()
        self.model = model or s.llm_model or DEFAULT_MODELS.get(self.name, "")
        self.temperature = s.llm_temperature if temperature is None else temperature
        self.max_tokens = s.llm_max_output_tokens
        self.timeout = s.llm_timeout_seconds

    def fallbacks(self) -> list[str]:
        s = get_settings()
        models = [m.strip() for m in s.llm_fallback_models.split(",") if m.strip()]
        return [m for m in models if m != self.model]

    def chat(self, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse:
        try:
            return self._chat_with_retries(system, messages, tools)
        except LLMError as e:
            # Only switch model before this turn has model-specific content (e.g. Gemini thought signatures).
            if not e.retryable or any(m.get("raw") for m in messages if m.get("role") == "assistant"):
                raise
            errors = [str(e)]
            for alt in self.fallbacks():
                original, self.model = self.model, alt
                try:
                    out = self._chat_with_retries(system, messages, tools)
                    out.model_used = alt
                    return out  # stay on the working model for the rest of this turn
                except LLMError as e2:
                    errors.append(str(e2))
                    if not e2.retryable:
                        self.model = original
                        raise
            raise LLMError(" | ".join(errors), retryable=True)

    def _chat_with_retries(self, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse:
        last: Exception | None = None
        for attempt in range(3):  # bounded retries for transient errors only
            try:
                return self._chat(system, messages, tools)
            except LLMError as e:
                last = e
                if not e.retryable or attempt == 2:
                    raise
                time.sleep(min(e.retry_after, MAX_RETRY_WAIT) if e.retry_after else 1.5 * (2 ** attempt))
                continue
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last = LLMError(f"network error: {e.__class__.__name__}", retryable=True)
            if attempt < 2:
                time.sleep(1.5 * (2 ** attempt))
        raise last or LLMError("LLM call failed")

    def _post(self, url: str, payload: dict, headers: dict, params: dict | None = None) -> dict:
        r = httpx.post(url, json=payload, headers=headers, params=params, timeout=self.timeout)
        if r.status_code >= 400:
            detail = _error_detail(r)
            if r.status_code in (429, 500, 502, 503, 504, 529):
                hint = "rate limit or quota reached" if r.status_code == 429 else "provider busy"
                raise LLMError(f"{self.model} returned {r.status_code} ({hint}): {detail}", retryable=True,
                               retry_after=_retry_after(r))
            raise LLMError(f"{self.model} returned {r.status_code}: {detail}")
        return r.json()

    def _chat(self, system, messages, tools) -> LLMResponse:  # pragma: no cover
        raise NotImplementedError


class AnthropicProvider(Provider):
    name = "anthropic"

    def _chat(self, system, messages, tools):
        s = get_settings()
        if not s.anthropic_api_key:
            raise LLMError("ANTHROPIC_API_KEY is not configured")
        conv: list[dict] = []
        for m in messages:
            if m["role"] == "user":
                conv.append({"role": "user", "content": anthropic_user_content(m["content"])})
            elif m["role"] == "assistant":
                blocks = []
                if m.get("content"):
                    blocks.append({"type": "text", "text": m["content"]})
                for tc in m.get("tool_calls") or []:
                    blocks.append({"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": tc["arguments"]})
                conv.append({"role": "assistant", "content": blocks or [{"type": "text", "text": "..."}]})
            elif m["role"] == "tool":
                block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
                if conv and conv[-1]["role"] == "user" and isinstance(conv[-1]["content"], list) and conv[-1]["content"] and conv[-1]["content"][0].get("type") == "tool_result":
                    conv[-1]["content"].append(block)
                else:
                    conv.append({"role": "user", "content": [block]})
        payload = {"model": self.model, "max_tokens": self.max_tokens, "temperature": self.temperature,
                   "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                   "messages": conv}
        if tools:
            payload["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]
        data = self._post(f"{s.anthropic_base_url.rstrip('/')}/v1/messages", payload,
                          {"x-api-key": s.anthropic_api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        out = LLMResponse(stop_reason=data.get("stop_reason"))
        for b in data.get("content", []):
            if b["type"] == "text":
                out.text += b["text"]
            elif b["type"] == "tool_use":
                out.tool_calls.append(ToolCall(b["id"], b["name"], b.get("input") or {}))
        u = data.get("usage", {})
        out.input_tokens = u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
        out.output_tokens = u.get("output_tokens", 0)
        return out


class OpenAIProvider(Provider):
    name = "openai"

    def _chat(self, system, messages, tools):
        s = get_settings()
        if not s.openai_api_key:
            raise LLMError("OPENAI_API_KEY is not configured")
        conv = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "user":
                conv.append({"role": "user", "content": openai_user_content(m["content"])})
            elif m["role"] == "assistant":
                msg = {"role": "assistant", "content": m.get("content") or None}
                if m.get("tool_calls"):
                    msg["tool_calls"] = [{"id": tc["id"], "type": "function",
                                          "function": {"name": tc["name"], "arguments": json.dumps(tc["arguments"])}} for tc in m["tool_calls"]]
                conv.append(msg)
            elif m["role"] == "tool":
                conv.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        payload = {"model": self.model, "messages": conv, "temperature": self.temperature, "max_tokens": self.max_tokens}
        if tools:
            payload["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                                  "parameters": t["parameters"]}} for t in tools]
            payload["parallel_tool_calls"] = True
        data = self._post(f"{s.openai_base_url.rstrip('/')}/chat/completions", payload,
                          {"Authorization": f"Bearer {s.openai_api_key}"})
        choice = data["choices"][0]
        msg = choice["message"]
        out = LLMResponse(text=msg.get("content") or "", stop_reason=choice.get("finish_reason"))
        for tc in msg.get("tool_calls") or []:
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {"_invalid_json": tc["function"].get("arguments")}
            out.tool_calls.append(ToolCall(tc["id"], tc["function"]["name"], args))
        u = data.get("usage", {})
        out.input_tokens, out.output_tokens = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
        return out


def _gemini_schema(schema: dict) -> dict:
    allowed = {"type", "description", "enum", "items", "properties", "required", "format", "nullable"}
    s = {k: copy.deepcopy(v) for k, v in schema.items() if k in allowed}
    if "type" in s:
        s["type"] = s["type"].upper()
    if "properties" in s:
        s["properties"] = {k: _gemini_schema(v) for k, v in s["properties"].items()}
    if "items" in s:
        s["items"] = _gemini_schema(s["items"])
    return s


class GoogleProvider(Provider):
    name = "google"

    def _chat(self, system, messages, tools):
        s = get_settings()
        if not s.google_api_key:
            raise LLMError("GOOGLE_API_KEY is not configured")
        contents = []
        for m in messages:
            if m["role"] == "user":
                contents.append({"role": "user", "parts": gemini_user_parts(m["content"])})
            elif m["role"] == "assistant":
                raw = m.get("raw") or {}
                if raw.get("provider") == "google" and raw.get("parts"):
                    contents.append({"role": "model", "parts": raw["parts"]})  # verbatim, keeps thoughtSignature
                    continue
                parts = []
                if m.get("content"):
                    parts.append({"text": m["content"]})
                for tc in m.get("tool_calls") or []:
                    parts.append({"functionCall": {"name": tc["name"], "args": tc["arguments"]}})
                contents.append({"role": "model", "parts": parts or [{"text": "..."}]})
            elif m["role"] == "tool":
                try:
                    resp = json.loads(m["content"])
                except json.JSONDecodeError:
                    resp = {"result": m["content"]}
                part = {"functionResponse": {"name": m["name"], "response": resp if isinstance(resp, dict) else {"result": resp}}}
                if contents and contents[-1]["role"] == "user" and "functionResponse" in contents[-1]["parts"][0]:
                    contents[-1]["parts"].append(part)
                else:
                    contents.append({"role": "user", "parts": [part]})
        payload = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
                   "generationConfig": {"temperature": self.temperature, "maxOutputTokens": self.max_tokens}}
        if tools:
            payload["tools"] = [{"functionDeclarations": [{"name": t["name"], "description": t["description"],
                                                           "parameters": _gemini_schema(t["parameters"])} for t in tools]}]
        # Key goes in the x-goog-api-key header (Google's recommended way; also keeps it out of URLs and logs).
        data = self._post(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                          payload, {"x-goog-api-key": s.google_api_key})
        cands = data.get("candidates") or []
        if not cands:
            raise LLMError(f"Gemini returned no candidates: {json.dumps(data.get('promptFeedback', {}))[:200]}")
        out = LLMResponse(stop_reason=cands[0].get("finishReason"))
        raw_parts = cands[0].get("content", {}).get("parts", [])
        out.raw = {"provider": "google", "parts": raw_parts}
        for p in raw_parts:
            if "text" in p and not p.get("thought"):
                out.text += p["text"]
            if "functionCall" in p:
                out.tool_calls.append(ToolCall("call_" + uuid.uuid4().hex[:12], p["functionCall"]["name"], p["functionCall"].get("args") or {}))
        u = data.get("usageMetadata", {})
        out.input_tokens, out.output_tokens = u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0)
        return out


class ScriptedProvider(Provider):
    """TEST DOUBLE ONLY. Replays scripted tool calls so the agent loop, tools, state and guardrails can be tested
    deterministically without network access. It can never be selected through configuration."""
    name = "scripted"

    def __init__(self, script: Callable[[str, list[dict], list[dict]], LLMResponse]):
        super().__init__(model="scripted-test-double", temperature=0)
        self.script = script

    def chat(self, system, messages, tools):
        return self.script(system, messages, tools)


PROVIDERS = {"anthropic": AnthropicProvider, "openai": OpenAIProvider, "google": GoogleProvider}


def get_provider(name: str | None = None, model: str | None = None, temperature: float | None = None) -> Provider:
    name = (name or get_settings().llm_provider).lower()
    if name not in PROVIDERS:
        raise LLMError(f"Unknown LLM provider '{name}'. Use anthropic, openai or google.")
    return PROVIDERS[name](model=model, temperature=temperature)


def provider_configured(name: str | None = None) -> bool:
    s = get_settings()
    name = (name or s.llm_provider).lower()
    return bool({"anthropic": s.anthropic_api_key, "openai": s.openai_api_key, "google": s.google_api_key}.get(name))
