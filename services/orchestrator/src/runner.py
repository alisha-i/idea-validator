"""Starts workflows as background tasks, tracks them, and reports results to the gateway."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from common import Budget, BudgetExceeded, EventSink, Tracer

from .clients import Services
from .config import get_settings
from .fsm import Context, RunControl
from .workflows.discover import DiscoverWorkflow
from .workflows.validate import ValidateWorkflow

log = logging.getLogger("orchestrator")


@dataclass
class ActiveRun:
    run_id: str
    kind: str
    control: RunControl
    task: asyncio.Task | None = None
    status: str = "running"
    ctx: Context | None = None
    started: float = field(default_factory=time.perf_counter)


class Runner:
    def __init__(self, sink: EventSink, services: Services | None = None):
        self.sink = sink
        self.services = services or Services()
        self.runs: dict[str, ActiveRun] = {}

    def start(self, payload: dict[str, Any]) -> ActiveRun:
        run_id = payload["run_id"]
        if run_id in self.runs:  # idempotent: the gateway may retry
            return self.runs[run_id]
        ar = ActiveRun(run_id=run_id, kind=payload["kind"], control=RunControl())
        self.runs[run_id] = ar
        ar.task = asyncio.create_task(self._execute(ar, payload))
        return ar

    def workflow_for(self, kind: str):
        return DiscoverWorkflow(self.services) if kind == "discover" else ValidateWorkflow(self.services)

    async def _execute(self, ar: ActiveRun, payload: dict[str, Any]) -> None:
        s = get_settings()
        budget = Budget(
            max_cost_usd=float(payload.get("budget_usd") or s.default_budget_usd),
            max_tokens=s.max_tokens,
            max_steps=s.max_steps,
            max_pages=s.max_pages,
        )
        tracer = Tracer(ar.run_id, self.sink, agentops_url=s.agentops_url)
        ctx = Context(run_id=ar.run_id, payload=payload, tracer=tracer, sink=self.sink, budget=budget, control=ar.control)
        ar.ctx = ctx
        status, result, error = "succeeded", None, None
        await self.sink.emit(ar.run_id, "run_started", {"kind": ar.kind, **budget.snapshot()}, agent="orchestrator")
        try:
            await self.workflow_for(ar.kind).run(ctx)
            result = ctx.data.get("result")
        except BudgetExceeded as e:
            status, error = "failed", f"Stopped: {e}. Raise the budget or approve more spend."
        except asyncio.CancelledError:
            status, error = "cancelled", "run cancelled"
        except Exception as e:  # never leave a run hanging
            log.exception("run %s failed", ar.run_id)
            status, error = "failed", f"{type(e).__name__}: {e}"
        ar.status = status
        latency = (time.perf_counter() - ar.started) * 1000
        if error:
            await self.sink.emit(ar.run_id, "error", {"message": error}, agent="orchestrator")
        await tracer.flush()
        if result is not None:
            result = result | {"trace_steps": len(tracer.records)}
        cb = payload.get("callback_url")
        if cb:
            try:
                await self.services.callback(
                    cb,
                    {
                        "status": status,
                        "cost_usd": round(budget.cost_usd, 6),
                        "latency_ms": round(latency, 1),
                        "result": result,
                        "error": error,
                    },
                )
            except Exception as e:
                log.error("callback for %s failed: %s", ar.run_id, e)
                await self.sink.emit(ar.run_id, "done", {"status": "failed", "error": "callback failed"})
        else:
            await self.sink.emit(ar.run_id, "done", {"status": status})
