"""Wire-format tests for the three real LLM providers. HTTP is intercepted, so these verify the exact request bodies we send
(text, images, tool calls, tool results, tool schemas) and how responses are parsed, without network access or API keys."""
import json

import httpx
import pytest

from app.agent import llm
from app.config import get_settings

IMG = {"type": "image", "media_type": "image/jpeg", "data": "QUJD"}
CONV = [
    {"role": "user", "content": [IMG, {"type": "text", "text": "find this jacket"}]},
    {"role": "assistant", "content": "Searching", "tool_calls": [{"id": "c1", "name": "search_products", "arguments": {"query": "black bomber jacket"}}]},
    {"role": "tool", "tool_call_id": "c1", "name": "search_products", "content": json.dumps({"ok": True, "total_matches": 3})},
]
TOOLS = [{"name": "search_products", "description": "Search", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}]


class Capture:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, url, json=None, headers=None, params=None, timeout=None):
        self.calls.append({"url": url, "json": json, "headers": headers, "params": params})
        status, body = self.responses.pop(0)
        return httpx.Response(status, json=body, request=httpx.Request("POST", url))


@pytest.fixture()
def keys(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "anthropic_api_key", "test-a")
    monkeypatch.setattr(s, "openai_api_key", "test-o")
    monkeypatch.setattr(s, "google_api_key", "test-g")
    monkeypatch.setattr(llm.time, "sleep", lambda *_: None)
    return s


def test_anthropic_wire_format(monkeypatch, keys):
    cap = Capture([(200, {"content": [{"type": "text", "text": "Found some"}, {"type": "tool_use", "id": "tu2", "name": "search_products", "input": {"query": "x"}}],
                          "stop_reason": "tool_use", "usage": {"input_tokens": 50, "output_tokens": 9, "cache_read_input_tokens": 10}})])
    monkeypatch.setattr(llm.httpx, "post", cap)
    r = llm.AnthropicProvider(model="claude-test").chat("SYS", CONV, TOOLS)
    body = cap.calls[0]["json"]
    assert cap.calls[0]["url"].endswith("/v1/messages") and cap.calls[0]["headers"]["x-api-key"] == "test-a"
    user = body["messages"][0]["content"]
    assert user[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}}
    assert user[1] == {"type": "text", "text": "find this jacket"}
    assert body["messages"][1]["content"][1]["type"] == "tool_use" and body["messages"][1]["content"][1]["input"] == {"query": "black bomber jacket"}
    assert body["messages"][2]["content"][0]["type"] == "tool_result" and body["messages"][2]["content"][0]["tool_use_id"] == "c1"
    assert body["tools"][0]["input_schema"]["required"] == ["query"]
    assert body["system"][0]["text"] == "SYS"
    assert r.text == "Found some" and r.tool_calls[0].name == "search_products" and r.tool_calls[0].arguments == {"query": "x"}
    assert r.input_tokens == 60 and r.output_tokens == 9


def test_openai_wire_format(monkeypatch, keys):
    cap = Capture([(200, {"choices": [{"message": {"content": None, "tool_calls": [{"id": "x1", "type": "function", "function": {"name": "search_products", "arguments": "{\"query\": \"y\"}"}}]},
                                       "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 70, "completion_tokens": 5}})])
    monkeypatch.setattr(llm.httpx, "post", cap)
    r = llm.OpenAIProvider(model="gpt-test").chat("SYS", CONV, TOOLS)
    body = cap.calls[0]["json"]
    assert body["messages"][0] == {"role": "system", "content": "SYS"}
    user = body["messages"][1]["content"]
    assert user[0]["type"] == "image_url" and user[0]["image_url"]["url"] == "data:image/jpeg;base64,QUJD"
    assert user[1] == {"type": "text", "text": "find this jacket"}
    assert json.loads(body["messages"][2]["tool_calls"][0]["function"]["arguments"]) == {"query": "black bomber jacket"}
    assert body["messages"][3] == {"role": "tool", "tool_call_id": "c1", "content": CONV[2]["content"]}
    assert body["tools"][0]["function"]["parameters"]["properties"]["query"]["type"] == "string"
    assert r.tool_calls[0].arguments == {"query": "y"} and r.input_tokens == 70


def test_gemini_wire_format(monkeypatch, keys):
    cap = Capture([(200, {"candidates": [{"content": {"parts": [{"text": "ok "}, {"functionCall": {"name": "search_products", "args": {"query": "z"}}}]},
                                          "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 4}})])
    monkeypatch.setattr(llm.httpx, "post", cap)
    r = llm.GoogleProvider(model="gemini-test").chat("SYS", CONV, TOOLS)
    body = cap.calls[0]["json"]
    assert cap.calls[0]["headers"] == {"x-goog-api-key": "test-g"} and not cap.calls[0]["params"] and "gemini-test:generateContent" in cap.calls[0]["url"]
    parts = body["contents"][0]["parts"]
    assert parts[0] == {"inlineData": {"mimeType": "image/jpeg", "data": "QUJD"}} and parts[1] == {"text": "find this jacket"}
    assert body["contents"][1]["role"] == "model" and body["contents"][1]["parts"][1]["functionCall"]["name"] == "search_products"
    assert body["contents"][2]["parts"][0]["functionResponse"]["response"] == {"ok": True, "total_matches": 3}
    decl = body["tools"][0]["functionDeclarations"][0]["parameters"]
    assert decl["type"] == "OBJECT" and decl["properties"]["query"]["type"] == "STRING"
    assert r.text == "ok " and r.tool_calls[0].arguments == {"query": "z"} and r.output_tokens == 4


def test_retry_on_transient_then_success(monkeypatch, keys):
    cap = Capture([(529, {"error": "overloaded"}), (200, {"content": [{"type": "text", "text": "hi"}], "usage": {}})])
    monkeypatch.setattr(llm.httpx, "post", cap)
    assert llm.AnthropicProvider().chat("S", [{"role": "user", "content": "hi"}], []).text == "hi"
    assert len(cap.calls) == 2


def test_client_error_not_retried(monkeypatch, keys):
    cap = Capture([(400, {"error": {"message": "bad image"}})])
    monkeypatch.setattr(llm.httpx, "post", cap)
    with pytest.raises(llm.LLMError):
        llm.OpenAIProvider().chat("S", [{"role": "user", "content": "hi"}], [])
    assert len(cap.calls) == 1


def test_missing_key_is_reported(monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "")
    with pytest.raises(llm.LLMError, match="ANTHROPIC_API_KEY"):
        llm.AnthropicProvider().chat("S", [{"role": "user", "content": "hi"}], [])


def test_real_tool_schemas_are_accepted_by_every_converter(monkeypatch, keys):
    """All 40 generated tool schemas must convert for each provider (Gemini uses a restricted schema subset)."""
    from app.agent.tools import tool_schemas
    schemas = tool_schemas()
    assert len(schemas) >= 40
    for t in schemas:
        g = llm._gemini_schema(t["parameters"])
        assert g["type"] == "OBJECT"
        assert "anyOf" not in json.dumps(t["parameters"]) and "$ref" not in json.dumps(t["parameters"])


def test_gemini_thought_signature_is_echoed_back(monkeypatch, keys):
    """Gemini 3 returns a thoughtSignature with function calls; the next request must send it back unchanged."""
    from app.agent.runner import run_turn  # noqa: F401  (import check)
    first = {"candidates": [{"content": {"role": "model", "parts": [
        {"functionCall": {"name": "search_products", "args": {"query": "jacket"}}, "thoughtSignature": "SIG123"}]}}], "usageMetadata": {}}
    second = {"candidates": [{"content": {"parts": [{"text": "Here you go"}]}}], "usageMetadata": {}}
    cap = Capture([(200, first), (200, second)])
    monkeypatch.setattr(llm.httpx, "post", cap)
    p = llm.GoogleProvider(model="gemini-test")
    r1 = p.chat("S", [{"role": "user", "content": "jackets"}], TOOLS)
    msgs = [{"role": "user", "content": "jackets"},
            {"role": "assistant", "content": None, "raw": r1.raw,
             "tool_calls": [{"id": tc.id, "name": tc.name, "arguments": tc.arguments} for tc in r1.tool_calls]},
            {"role": "tool", "tool_call_id": r1.tool_calls[0].id, "name": "search_products", "content": "{\"ok\": true}"}]
    p.chat("S", msgs, TOOLS)
    model_turn = cap.calls[1]["json"]["contents"][1]
    assert model_turn["role"] == "model" and model_turn["parts"][0]["thoughtSignature"] == "SIG123"


def test_gemini_thought_parts_not_shown_to_customer(monkeypatch, keys):
    cap = Capture([(200, {"candidates": [{"content": {"parts": [{"text": "internal reasoning", "thought": True}, {"text": "Hello!"}]}}], "usageMetadata": {}})])
    monkeypatch.setattr(llm.httpx, "post", cap)
    assert llm.GoogleProvider().chat("S", [{"role": "user", "content": "hi"}], []).text == "Hello!"


def test_429_waits_for_the_delay_google_asks_for(monkeypatch, keys):
    waits = []
    monkeypatch.setattr(llm.time, "sleep", waits.append)
    quota = {"error": {"code": 429, "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "17s"}]}}
    cap = Capture([(429, quota), (200, {"candidates": [{"content": {"parts": [{"text": "ok"}]}}], "usageMetadata": {}})])
    monkeypatch.setattr(llm.httpx, "post", cap)
    assert llm.GoogleProvider().chat("S", [{"role": "user", "content": "hi"}], []).text == "ok"
    assert waits == [17.0]


def test_busy_model_falls_back_to_next(monkeypatch, keys):
    monkeypatch.setattr(keys, "llm_fallback_models", "gemini-b,gemini-c")
    ok = {"candidates": [{"content": {"parts": [{"text": "hi from c"}]}}], "usageMetadata": {}}
    busy = {"error": {"code": 503, "message": "The model is overloaded. Please try again later."}}
    cap = Capture([(503, busy)] * 3 + [(503, busy)] * 3 + [(200, ok)])
    monkeypatch.setattr(llm.httpx, "post", cap)
    p = llm.GoogleProvider(model="gemini-a")
    r = p.chat("S", [{"role": "user", "content": "hi"}], [])
    assert r.text == "hi from c" and r.model_used == "gemini-c" and p.model == "gemini-c"
    assert [c["url"].split("/models/")[1].split(":")[0] for c in cap.calls] == ["gemini-a"] * 3 + ["gemini-b"] * 3 + ["gemini-c"]


def test_all_busy_reports_googles_messages(monkeypatch, keys):
    monkeypatch.setattr(keys, "llm_fallback_models", "gemini-b")
    busy = {"error": {"code": 503, "message": "The model is overloaded."}}
    monkeypatch.setattr(llm.httpx, "post", Capture([(503, busy)] * 6))
    with pytest.raises(llm.LLMError) as e:
        llm.GoogleProvider(model="gemini-a").chat("S", [{"role": "user", "content": "hi"}], [])
    assert "gemini-a returned 503" in str(e.value) and "gemini-b returned 503" in str(e.value) and "overloaded" in str(e.value)


def test_no_fallback_mid_turn_after_model_specific_parts(monkeypatch, keys):
    monkeypatch.setattr(keys, "llm_fallback_models", "gemini-b")
    monkeypatch.setattr(llm.httpx, "post", Capture([(503, {"error": {"message": "busy"}})] * 3))
    msgs = [{"role": "user", "content": "x"}, {"role": "assistant", "content": None, "raw": {"provider": "google", "parts": [{"text": "a"}]}, "tool_calls": []}]
    with pytest.raises(llm.LLMError):
        llm.GoogleProvider(model="gemini-a").chat("S", msgs, [])


def test_empty_tools_not_sent(monkeypatch, keys):
    cap = Capture([(200, {"candidates": [{"content": {"parts": [{"text": "hi"}]}}], "usageMetadata": {}})] + [(200, {"content": [{"type": "text", "text": "hi"}], "usage": {}})] + [(200, {"choices": [{"message": {"content": "hi"}}], "usage": {}})])
    monkeypatch.setattr(llm.httpx, "post", cap)
    llm.GoogleProvider().chat("S", [{"role": "user", "content": "hi"}], [])
    llm.AnthropicProvider().chat("S", [{"role": "user", "content": "hi"}], [])
    llm.OpenAIProvider().chat("S", [{"role": "user", "content": "hi"}], [])
    assert all("tools" not in c["json"] for c in cap.calls)
