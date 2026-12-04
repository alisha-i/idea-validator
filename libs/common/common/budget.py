"""Per-run budgets (Guide §7): caps on cost, tokens, steps and pages.

Over budget ⇒ stop, or ask the user before an expensive step (U4).
"""

from __future__ import annotations

from dataclasses import dataclass, field


class BudgetExceeded(Exception):
    def __init__(self, what: str, used: float, limit: float):
        super().__init__(f"{what} budget exceeded: {used:g} > {limit:g}")
        self.what, self.used, self.limit = what, used, limit


@dataclass
class Budget:
    max_cost_usd: float = 0.05
    max_tokens: int = 60_000
    max_steps: int = 80
    max_pages: int = 30
    cost_usd: float = 0.0
    tokens: int = 0
    steps: int = 0
    pages: int = 0
    approved_extra_usd: float = 0.0
    history: list[str] = field(default_factory=list)

    @property
    def limit_usd(self) -> float:
        return self.max_cost_usd + self.approved_extra_usd

    @property
    def remaining_usd(self) -> float:
        return max(0.0, self.limit_usd - self.cost_usd)

    def would_exceed(self, estimate_usd: float) -> bool:
        return self.cost_usd + estimate_usd > self.limit_usd + 1e-12

    def approve_extra(self, usd: float) -> None:
        self.approved_extra_usd += usd
        self.history.append(f"approved +${usd:.4f}")

    def charge(self, cost_usd: float = 0.0, tokens: int = 0, steps: int = 1, pages: int = 0) -> None:
        self.cost_usd += cost_usd
        self.tokens += tokens
        self.steps += steps
        self.pages += pages
        if self.cost_usd > self.limit_usd + 1e-12:
            raise BudgetExceeded("cost", round(self.cost_usd, 6), self.limit_usd)
        if self.tokens > self.max_tokens:
            raise BudgetExceeded("tokens", self.tokens, self.max_tokens)
        if self.steps > self.max_steps:
            raise BudgetExceeded("steps", self.steps, self.max_steps)
        if self.pages > self.max_pages:
            raise BudgetExceeded("pages", self.pages, self.max_pages)

    def snapshot(self) -> dict[str, float]:
        return {
            "cost_usd": round(self.cost_usd, 6),
            "budget_usd": round(self.limit_usd, 6),
            "tokens": self.tokens,
            "steps": self.steps,
            "pages": self.pages,
        }
