"""A tiny, testable state-machine runner.

Each workflow declares its states, the allowed transitions, and one async handler per state.
The runner enforces the transition table, traces every decision, applies the step budget and
stops cleanly on errors — so workflow logic stays plain and unit-testable.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Generic, TypeVar

from common import Budget, BudgetExceeded, EventSink, Tracer
from contracts import TraceKind

S = TypeVar("S", bound=Enum)


class IllegalTransition(Exception):
    pass


class RunControl:
    """Lets the HTTP layer deliver approvals and answers to a waiting workflow."""

    def __init__(self) -> None:
        self._approval: asyncio.Future[bool] | None = None
        self._answers: dict[str, asyncio.Future[str]] = {}
        self.cancelled = False

    def expect_approval(self) -> asyncio.Future[bool]:
        self._approval = asyncio.get_running_loop().create_future()
        return self._approval

    def approve(self, value: bool) -> bool:
        if self._approval and not self._approval.done():
            self._approval.set_result(value)
            return True
        return False

    def expect_answer(self, question_id: str) -> asyncio.Future[str]:
        fut = asyncio.get_running_loop().create_future()
        self._answers[question_id] = fut
        return fut

    def answer(self, question_id: str, value: str) -> bool:
        fut = self._answers.get(question_id)
        if fut and not fut.done():
            fut.set_result(value)
            return True
        return False

    @property
    def waiting_for(self) -> str | None:
        if self._approval and not self._approval.done():
            return "approval"
        if any(not f.done() for f in self._answers.values()):
            return "answer"
        return None


@dataclass
class Context:
    run_id: str
    payload: dict[str, Any]
    tracer: Tracer
    sink: EventSink
    budget: Budget
    control: RunControl
    data: dict[str, Any] = field(default_factory=dict)
    path: list[str] = field(default_factory=list)

    async def emit(self, type_: str, data: dict[str, Any] | None = None, agent: str | None = None) -> None:
        await self.sink.emit(self.run_id, type_, data, agent=agent)

    async def cost_update(self) -> None:
        await self.emit("cost_update", self.budget.snapshot())


Handler = Callable[[Context], Awaitable[Enum]]


class StateMachine(Generic[S]):
    name = "workflow"

    def __init__(self, start: S, terminal: set[S], transitions: dict[S, set[S]], handlers: dict[S, Handler]):
        self.start, self.terminal, self.transitions, self.handlers = start, terminal, transitions, handlers
        missing = [s for s in transitions if s not in handlers and s not in terminal]
        if missing:
            raise ValueError(f"no handler for states: {missing}")

    async def run(self, ctx: Context) -> S:
        state = self.start
        while state not in self.terminal:
            if ctx.control.cancelled:
                raise asyncio.CancelledError()
            ctx.path.append(state.value)
            await ctx.emit("agent_started", {"state": state.value}, agent=f"{self.name}:{state.value}")
            try:
                ctx.budget.charge(steps=1)
                nxt = await self.handlers[state](ctx)
            except BudgetExceeded as e:
                await ctx.tracer.record(
                    self.name, TraceKind.DECISION, tool="budget", input=ctx.budget.snapshot(), output=str(e), error=str(e)
                )
                raise
            if nxt not in self.transitions.get(state, set()):
                raise IllegalTransition(f"{state.value} → {nxt.value} is not allowed")
            await ctx.tracer.record(self.name, TraceKind.DECISION, tool="transition", input=state.value, output=nxt.value)
            await ctx.emit("agent_finished", {"state": state.value, "next": nxt.value}, agent=f"{self.name}:{state.value}")
            state = nxt
        ctx.path.append(state.value)
        return state
