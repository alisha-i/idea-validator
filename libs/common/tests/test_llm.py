"""LLM client: schema validation, retry, budget, tracing, record/replay, unavailable → None."""

import json

import httpx
import pytest
from pydantic import BaseModel

from common import Budget, LLMClient, MemoryEventSink, Tracer, list_prompts, load_prompt

pytestmark = pytest.mark.asyncio


class Out(BaseModel):
    name: str
    score: int


def server(replies: list[str], calls: list[dict]):
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(json.loads(req.content))
        content = replies[min(len(calls) - 1, len(replies) - 1)]
        return httpx.Response(
            200, json={"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 1000, "completion_tokens": 200}}
        )

    return httpx.MockTransport(handler)


def client(replies, calls, **kw):
    return LLMClient(base_url="https://llm", api_key="k", model="m", transport=server(replies, calls), **kw)


PROMPT = load_prompt("niche_namer")


async def test_valid_json_is_parsed_traced_and_charged():
    calls: list[dict] = []
    tracer = Tracer("r", MemoryEventSink(), agentops_url="", stdout=False)
    budget = Budget(max_cost_usd=1)
    out = await client(['Sure! {"name": "Habit trackers", "score": 4}'], calls).json(
        PROMPT, Out, agent="namer", tracer=tracer, budget=budget, terms="habit", examples="-"
    )
    assert out == Out(name="Habit trackers", score=4)
    assert calls[0]["temperature"] == 0 and calls[0]["response_format"] == {"type": "json_object"}
    assert "JSON schema" in calls[0]["messages"][0]["content"]
    rec = tracer.records[0]
    assert rec.tool == "niche_namer@v1" and rec.tokens_in == 1000 and rec.cost_usd > 0
    assert budget.cost_usd == pytest.approx(rec.cost_usd)


async def test_invalid_output_is_retried_once_then_succeeds():
    calls: list[dict] = []
    out = await client(['{"name": "x"}', '{"name": "x", "score": 2}'], calls).json(
        PROMPT, Out, agent="a", terms="t", examples="e"
    )
    assert out.score == 2 and len(calls) == 2
    assert "not valid" in calls[1]["messages"][-1]["content"]


async def test_invalid_twice_returns_none():
    calls: list[dict] = []
    out = await client(["no json here", "still nothing"], calls).json(PROMPT, Out, agent="a", terms="t", examples="e")
    assert out is None and len(calls) == 2


async def test_unconfigured_client_is_unavailable():
    c = LLMClient(base_url="", api_key="", model="", record_mode="off")
    assert not c.available
    assert await c.json(PROMPT, Out, agent="a", terms="t", examples="e") is None


async def test_budget_blocks_the_call_before_spending():
    calls: list[dict] = []
    tracer = Tracer("r", MemoryEventSink(), agentops_url="", stdout=False)
    out = await client(['{"name":"x","score":1}'], calls).json(
        PROMPT, Out, agent="a", tracer=tracer, budget=Budget(max_cost_usd=0.0000001), terms="t", examples="e"
    )
    assert out is None and calls == []
    assert tracer.records[0].tool == "budget"


async def test_record_then_replay_without_network(tmp_path):
    calls: list[dict] = []
    rec = client(['{"name":"Recorded","score":3}'], calls, record_mode="record", record_dir=tmp_path)
    assert (await rec.json(PROMPT, Out, agent="a", terms="t", examples="e")).name == "Recorded"
    replay = LLMClient(base_url="", api_key="", model="m", record_mode="replay", record_dir=tmp_path)
    assert replay.available
    assert (await replay.json(PROMPT, Out, agent="a", terms="t", examples="e")).name == "Recorded"
    assert await replay.json(PROMPT, Out, agent="a", terms="other", examples="e") is None  # not recorded


async def test_http_error_returns_none_without_retry():
    calls: list[dict] = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503)

    c = LLMClient(base_url="https://llm", api_key="k", model="m", transport=httpx.MockTransport(handler))
    assert await c.json(PROMPT, Out, agent="a", terms="t", examples="e") is None and len(calls) == 1


async def test_prompt_registry_lists_versions():
    ids = {p["id"] for p in list_prompts()}
    assert {"ideator@v1", "skeptic@v1", "critic@v1", "gap_analyst@v1", "niche_namer@v1"} <= ids


async def test_endpoint_for_each_provider():
    """Groq blocked a sign-up (Day 3b), so the client must work with other free OpenAI-compatible providers."""
    cases = {
        "https://api.groq.com/openai": "https://api.groq.com/openai/v1/chat/completions",
        "https://generativelanguage.googleapis.com/v1beta/openai/": (
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
        ),
        "https://models.github.ai/inference": "https://models.github.ai/inference/chat/completions",
        "https://openrouter.ai/api": "https://openrouter.ai/api/v1/chat/completions",
        "https://openrouter.ai/api/v1": "https://openrouter.ai/api/v1/chat/completions",
        "http://model-server:8080": "http://model-server:8080/v1/chat/completions",
    }
    for base, url in cases.items():
        assert LLMClient(base_url=base, model="m", record_mode="off").endpoint() == url


async def test_gemini_uses_native_endpoint_with_key_header():
    """AI Studio "AQ." keys get 403 on the OpenAI-compatible path as Bearer tokens (Day 3b) → native generateContent."""
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "thinking…", "thought": True}, {"text": '{"ok": true}'}]}}],
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 4},
            },
        )

    llm = LLMClient(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        api_key="AQ.test",
        model="gemini-2.5-flash",
        transport=httpx.MockTransport(handler),
        record_mode="off",
    )
    content, tin, tout = await llm._chat([{"role": "system", "content": "Be brief."}, {"role": "user", "content": "hi"}], 50)
    req = seen[0]
    body = json.loads(req.content)
    assert str(req.url) == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    assert req.headers["x-goog-api-key"] == "AQ.test" and "authorization" not in req.headers
    assert body["systemInstruction"]["parts"][0]["text"] == "Be brief."
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert (content, tin, tout) == ('{"ok": true}', 12, 4)


async def test_non_json_reply_is_explained():
    llm = LLMClient(
        base_url="https://models.github.ai/inference",
        api_key="k",
        model="openai/gpt-4.1-mini",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, text="", headers={"content-type": "text/plain"})),
        record_mode="off",
    )
    with pytest.raises(Exception, match="non-JSON reply .* HTTP 200, content-type=text/plain, 0 bytes"):
        await llm._chat([{"role": "user", "content": "hi"}], 20)


async def test_empty_answer_from_a_reasoning_model_is_a_failure_not_none():
    """OpenRouter's free router picked a reasoning model that spent all tokens thinking: content=None (Day 3b)."""
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(
            200,
            json={
                "model": "x/thinker:free",
                "choices": [{"message": {"content": None, "reasoning": "..."}, "finish_reason": "length"}],
            },
        )

    llm = LLMClient(
        base_url="https://openrouter.ai/api",
        api_key="k",
        model="openrouter/free",
        transport=httpx.MockTransport(handler),
        record_mode="off",
    )
    with pytest.raises(Exception, match="empty answer .*finish_reason=length"):
        await llm._chat([{"role": "user", "content": "hi"}], 50)
    assert seen[0]["reasoning"]["effort"] == "low" and seen[0]["max_tokens"] == 50 + 1024
