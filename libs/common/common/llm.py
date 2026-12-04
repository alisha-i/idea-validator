"""LLM client for the agents (M7 naming, M8 ideation, M12 critic).

* Any OpenAI-compatible endpoint (``LLM_BASE_URL``, ``LLM_API_KEY``, ``LLM_MODEL``) — e.g. Groq, OpenRouter, a local
  llama.cpp server. No key → ``available`` is False and callers use their deterministic baseline.
* Output must parse as JSON and validate against a Pydantic schema; invalid → one retry with the error → ``None``.
* Every call is budgeted (checked before, charged after) and traced (prompt id + version, model, tokens, cost, latency).
* Record / replay (Guide §7 "record model responses once and replay them in tests"):
  ``LLM_RECORD=record`` saves each response under ``LLM_RECORD_DIR`` keyed by a hash of the request;
  ``LLM_RECORD=replay`` serves only from those files (no network, free, deterministic).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

import httpx
import yaml
from pydantic import BaseModel, ValidationError

from contracts import TraceKind

from .budget import Budget
from .tracing import Tracer


def _repo_root(levels: int) -> Path:
    """Repo root when running from a checkout; "/" inside the slim images, where the Dockerfile copies config,
    rubrics and prompts to /config, /rubrics and /prompts (/app/src/main.py has too few parents — Day 3b crash)."""
    parents = Path(__file__).resolve().parents
    return parents[levels] if len(parents) > levels else Path("/")


T = TypeVar("T", bound=BaseModel)
PROMPTS_DIR = Path(os.environ.get("PROMPTS_DIR", _repo_root(3) / "prompts"))


@dataclass
class Prompt:
    """A versioned prompt from the registry (``prompts/<name>.yaml``)."""

    name: str
    version: int
    system: str
    user: str

    @property
    def id(self) -> str:
        return f"{self.name}@v{self.version}"

    def render(self, **kw: Any) -> tuple[str, str]:
        return self.system.format(**kw), self.user.format(**kw)


def load_prompt(name: str, directory: Path | None = None) -> Prompt:
    data = yaml.safe_load(((directory or PROMPTS_DIR) / f"{name}.yaml").read_text(encoding="utf-8"))
    return Prompt(name=data["name"], version=int(data["version"]), system=data["system"], user=data["user"])


def list_prompts(directory: Path | None = None) -> list[dict[str, Any]]:
    out = []
    for p in sorted((directory or PROMPTS_DIR).glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        out.append({"id": f"{d['name']}@v{d['version']}", "file": p.name, "purpose": d.get("purpose", "")})
    return out


class LLMUnavailable(Exception):
    pass


class LLMClient:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        price_in_per_1k: float | None = None,
        price_out_per_1k: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        record_mode: str | None = None,
        record_dir: Path | None = None,
        timeout_s: float = 45.0,
    ):
        env = os.environ
        self.last_model = ""
        self.base_url = (base_url if base_url is not None else env.get("LLM_BASE_URL", "")).rstrip("/")
        self.api_key = api_key if api_key is not None else env.get("LLM_API_KEY", "")
        self.model = model if model is not None else env.get("LLM_MODEL", "")
        self.price_in = price_in_per_1k if price_in_per_1k is not None else float(env.get("LLM_PRICE_IN_PER_1K", "0.0005"))
        self.price_out = price_out_per_1k if price_out_per_1k is not None else float(env.get("LLM_PRICE_OUT_PER_1K", "0.0015"))
        self.transport = transport
        self.record_mode = record_mode if record_mode is not None else env.get("LLM_RECORD", "off")
        self.record_dir = Path(record_dir) if record_dir else Path(env.get("LLM_RECORD_DIR", "eval/recordings"))
        self.timeout_s = timeout_s

    @property
    def available(self) -> bool:
        return self.record_mode == "replay" or bool(self.base_url and self.model)

    @property
    def name(self) -> str:
        return f"{self.model or 'none'}" + ("(replay)" if self.record_mode == "replay" else "")

    # ------------------------------------------------------------------ transport
    def _key(self, messages: list[dict[str, str]]) -> str:
        raw = json.dumps({"model": self.model, "messages": messages}, sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()[:20]

    def endpoint(self) -> str:
        """Chat-completions URL for any OpenAI-compatible provider:
        Groq ``https://api.groq.com/openai``            → …/openai/v1/chat/completions
        Gemini ``…googleapis.com/v1beta/openai``         → …/v1beta/openai/chat/completions
        GitHub Models ``https://models.github.ai/inference`` → …/inference/chat/completions
        OpenRouter ``https://openrouter.ai/api`` or ``…/api/v1`` → …/api/v1/chat/completions"""
        base = self.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        if re.search(r"/(v\d+[a-z0-9]*(/openai)?|inference)$", base):
            return base + "/chat/completions"
        return base + "/v1/chat/completions"

    async def _openai_compatible(self, messages: list[dict[str, str]], max_tokens: int) -> tuple[str, int, int]:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        if any(m in self.model for m in ("gpt-oss", "gemini")):  # reasoning models: keep thinking short so the
            body["reasoning_effort"] = os.environ.get("LLM_REASONING_EFFORT", "low")  # JSON answer fits max_tokens
            body["max_tokens"] = max_tokens + 1024
        if "openrouter.ai" in self.base_url:  # openrouter/free may route to a reasoning model: room + low effort
            body["reasoning"] = {"effort": os.environ.get("LLM_REASONING_EFFORT", "low"), "exclude": True}
            body["max_tokens"] = max_tokens + 1024
        url = self.endpoint()
        async with httpx.AsyncClient(timeout=self.timeout_s, transport=self.transport) as c:
            r = await c.post(url, json=body, headers=headers)
            if r.status_code == 400 and "response_format" in r.text:  # some servers don't support JSON mode
                body.pop("response_format")
                r = await c.post(url, json=body, headers=headers)
        r.raise_for_status()
        try:
            data = r.json()
        except ValueError as e:  # e.g. an HTML page or an empty body with 200 — say what actually came back
            raise LLMUnavailable(
                f"non-JSON reply from {url}: HTTP {r.status_code}, content-type={r.headers.get('content-type', '?')}, "
                f"{len(r.content)} bytes, starts with: {r.text[:300]!r}"
            ) from e
        usage = data.get("usage") or {}
        choice = (data.get("choices") or [{}])[0]
        content = (choice.get("message") or {}).get("content")
        if not content:  # e.g. a reasoning model spent every token thinking → treat like a failed call
            raise LLMUnavailable(
                f"empty answer (finish_reason={choice.get('finish_reason')}, model={data.get('model', self.model)})"
            )
        self.last_model = str(data.get("model") or self.model)  # the model a router actually used
        return content, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))

    async def _gemini_native(self, messages: list[dict[str, str]], max_tokens: int) -> tuple[str, int, int]:
        """Gemini through its native endpoint. AI Studio now issues "AQ." auth keys, which the OpenAI-compatible
        path rejects with 403 when sent as a Bearer token (Day 3b, my key: /models worked, chat did not); the
        native generateContent endpoint takes them in the x-goog-api-key header."""
        root = self.base_url.split("/v1beta")[0].split("/v1/")[0].rstrip("/")
        url = f"{root}/v1beta/models/{self.model.removeprefix('models/')}:generateContent"
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        contents = [
            {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
            for m in messages
            if m["role"] != "system"
        ]
        thinking: dict[str, Any] = {"thinkingBudget": 0} if "2.5-flash" in self.model else {"thinkingLevel": "low"}
        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": 0,
                "maxOutputTokens": max_tokens + 1024,  # thinking tokens count here too
                "responseMimeType": "application/json",
                "thinkingConfig": thinking,
            },
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        async with httpx.AsyncClient(timeout=self.timeout_s, transport=self.transport) as c:
            r = await c.post(url, json=body, headers=headers)
            if r.status_code == 400 and "thinking" in r.text.lower():  # model without thinking controls
                body["generationConfig"].pop("thinkingConfig")
                r = await c.post(url, json=body, headers=headers)
        r.raise_for_status()
        data = r.json()
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        content = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        usage = data.get("usageMetadata", {})
        return content, int(usage.get("promptTokenCount", 0)), int(usage.get("candidatesTokenCount", 0))

    async def _chat(self, messages: list[dict[str, str]], max_tokens: int) -> tuple[str, int, int]:
        key = self._key(messages)
        path = self.record_dir / f"{key}.json"
        if self.record_mode == "replay":
            if not path.exists():
                raise LLMUnavailable(f"no recording {path.name}")
            rec = json.loads(path.read_text(encoding="utf-8"))
            return rec["content"], rec.get("tokens_in", 0), rec.get("tokens_out", 0)
        if not (self.base_url and self.model):
            raise LLMUnavailable("LLM_BASE_URL / LLM_MODEL not configured")
        if "generativelanguage.googleapis.com" in self.base_url:
            content, tin, tout = await self._gemini_native(messages, max_tokens)
        else:
            content, tin, tout = await self._openai_compatible(messages, max_tokens)
        if self.record_mode == "record":
            self.record_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(
                    {"model": self.model, "messages": messages, "content": content, "tokens_in": tin, "tokens_out": tout},
                    indent=1,
                ),
                encoding="utf-8",
            )
        return content, tin, tout

    def cost(self, tin: int, tout: int) -> float:
        return round(tin / 1000 * self.price_in + tout / 1000 * self.price_out, 6)

    # ------------------------------------------------------------------ public API
    async def json(
        self,
        prompt: Prompt,
        schema: type[T],
        *,
        agent: str,
        tracer: Tracer | None = None,
        budget: Budget | None = None,
        max_tokens: int = 900,
        est_tokens: int = 1500,
        **variables: Any,
    ) -> T | None:
        """Ask for JSON matching ``schema``. Returns None when unavailable, over budget, or invalid twice."""
        if not self.available:
            return None
        if budget is not None and budget.would_exceed(self.cost(est_tokens, max_tokens // 2)):
            if tracer:
                await tracer.record(
                    agent, TraceKind.DECISION, tool="budget", input=prompt.id, output="skipped LLM call: would exceed budget"
                )
            return None
        system, user = prompt.render(**variables)
        system += (
            "\n\nReply with ONE JSON object only. JSON schema:\n"
            + json.dumps(schema.model_json_schema(), separators=(",", ":"))[:3000]
        )
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        for attempt in range(2):
            t0 = time.perf_counter()
            err: str | None = None
            out: T | None = None
            tin = tout = 0
            content = ""
            try:
                content, tin, tout = await self._chat(messages, max_tokens)
                out = schema.model_validate(_extract_json(content))
            except (ValidationError, ValueError) as e:
                err = f"invalid output: {str(e)[:300]}"
            except (httpx.HTTPError, LLMUnavailable, KeyError) as e:
                err = f"{type(e).__name__}: {str(e)[:200]}"
            cost = self.cost(tin, tout)
            if budget is not None and (tin or tout):
                budget.charge(cost_usd=cost, tokens=tin + tout, steps=0)
            if tracer:
                await tracer.record(
                    agent,
                    TraceKind.LLM_CALL,
                    tool=prompt.id,
                    model=self.name,
                    input=user[:1500],
                    output=content[:1500] if content else None,
                    tokens_in=tin,
                    tokens_out=tout,
                    cost_usd=cost,
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    retries=attempt,
                    error=err,
                )
            if out is not None:
                return out
            if err and not err.startswith("invalid output"):
                return None  # transport / config problem: retrying the same request won't help
            messages = messages + [
                {"role": "assistant", "content": content[:2000]},
                {"role": "user", "content": f"That was not valid ({err}). Reply with valid JSON only."},
            ]
        return None


def _extract_json(text: str) -> Any:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON object in the reply")
    return json.loads(m.group())
