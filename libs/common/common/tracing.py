"""Trace records (Guide §2.3) for every agent step, tool call, model call and decision.

Each record is written as a JSON line to stdout (collected by the cluster) and, when
``AGENTOPS_URL`` is set, sent to M13. Live-relevant records are also emitted as run events.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx

from contracts import TraceKind, TraceRecord

from .events import EventSink

log = logging.getLogger("trace")


class Tracer:
    def __init__(self, run_id: str, sink: EventSink | None = None, agentops_url: str | None = None, stdout: bool = True):
        self.run_id = run_id
        self.sink = sink
        self.agentops_url = agentops_url if agentops_url is not None else os.environ.get("AGENTOPS_URL", "")
        self.stdout = stdout
        self._step = 0
        self.records: list[TraceRecord] = []
        self._tasks: set[asyncio.Task] = set()

    def next_id(self) -> int:
        self._step += 1
        return self._step

    async def record(
        self,
        agent: str,
        kind: TraceKind,
        *,
        tool: str | None = None,
        input: Any = None,
        output: Any = None,
        parent_step: int | None = None,
        tokens_in: int = 0,
        tokens_out: int = 0,
        cost_usd: float = 0.0,
        latency_ms: float = 0.0,
        retries: int = 0,
        model: str | None = None,
        cache_hit: bool = False,
        error: str | None = None,
        step_id: int | None = None,
        clip: bool = True,
    ) -> TraceRecord:
        """``clip=False`` keeps input/output whole — used for records a replay must re-execute (verdict requests)."""
        keep = (lambda x: x) if not clip else _clip
        rec = TraceRecord(
            run_id=self.run_id,
            step_id=step_id or self.next_id(),
            parent_step=parent_step,
            agent=agent,
            kind=kind,
            tool=tool,
            input=keep(input),
            output=keep(output),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=cost_usd,
            latency_ms=round(latency_ms, 1),
            retries=retries,
            model=model,
            cache_hit=cache_hit,
            error=error,
        )
        self.records.append(rec)
        if self.stdout:
            sys.stdout.write(json.dumps({"trace": rec.model_dump(mode="json")}, default=str) + "\n")
        if self.sink:
            await self.sink.emit(
                self.run_id,
                kind.value,
                {
                    "step_id": rec.step_id,
                    "tool": tool,
                    "model": model,
                    "cost_usd": cost_usd,
                    "latency_ms": rec.latency_ms,
                    "cache_hit": cache_hit,
                    "error": error,
                    "tokens": tokens_in + tokens_out,
                    "summary": _summary(output),
                },
                agent=agent,
            )
        if self.agentops_url:
            t = asyncio.create_task(self._ship(rec))
            self._tasks.add(t)
            t.add_done_callback(self._tasks.discard)
        return rec

    async def _ship(self, rec: TraceRecord) -> None:
        try:
            token = os.environ.get("INTERNAL_TOKEN", "")
            async with httpx.AsyncClient(timeout=3.0) as c:
                await c.post(f"{self.agentops_url}/trace", json=rec.model_dump(mode="json"),
                             headers={"X-Internal-Token": token} if token else {})
        except Exception as e:  # tracing must never break a run
            log.warning("trace ship failed: %s", e)

    @asynccontextmanager
    async def span(
        self, agent: str, tool: str, input: Any = None, kind: TraceKind = TraceKind.TOOL_CALL, parent_step: int | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        """``async with tracer.span(...) as s: s["output"] = ...`` — records latency and errors."""
        t0 = time.perf_counter()
        state: dict[str, Any] = {
            "output": None,
            "cost_usd": 0.0,
            "tokens_in": 0,
            "tokens_out": 0,
            "model": None,
            "cache_hit": False,
            "retries": 0,
        }
        err: str | None = None
        try:
            yield state
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            raise
        finally:
            await self.record(
                agent,
                kind,
                tool=tool,
                input=input,
                output=state["output"],
                parent_step=parent_step,
                tokens_in=state["tokens_in"],
                tokens_out=state["tokens_out"],
                cost_usd=state["cost_usd"],
                latency_ms=(time.perf_counter() - t0) * 1000,
                retries=state["retries"],
                model=state["model"],
                cache_hit=state["cache_hit"],
                error=err,
            )

    async def flush(self) -> None:
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)


def _clip(x: Any, n: int = 4000) -> Any:
    if x is None:
        return None
    if isinstance(x, (int, float, bool)):
        return x
    s = x if isinstance(x, str) else json.dumps(x, default=str)
    return s if len(s) <= n else s[:n] + "…"


def _summary(x: Any) -> str:
    if x is None:
        return ""
    s = x if isinstance(x, str) else json.dumps(x, default=str)
    return s[:160]
