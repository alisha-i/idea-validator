"""Trace store (M13): one JSON-lines file per run on the trace volume, plus an in-memory run index.

The file is the source of truth (append-only, survives restarts, easy to copy for a replay); the index is rebuilt from
the files at start-up. The per-run status/cost row for the UI lives in the gateway's ``traces_index`` table (Postgres).
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from contracts import TraceRecord

SAFE_RUN_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


@dataclass
class RunSummary:
    run_id: str
    steps: int = 0
    agents: set[str] = field(default_factory=set)
    models: set[str] = field(default_factory=set)
    cost_usd: float = 0.0
    tokens: int = 0
    errors: int = 0
    cache_hits: int = 0
    latency_ms: float = 0.0
    verdict: str | None = None
    first_ts: str | None = None
    last_ts: str | None = None

    def add(self, r: TraceRecord) -> None:
        self.steps += 1
        self.agents.add(r.agent)
        if r.model:
            self.models.add(r.model)
        self.cost_usd = round(self.cost_usd + r.cost_usd, 6)
        self.tokens += r.tokens_in + r.tokens_out
        self.errors += 1 if r.error else 0
        self.cache_hits += 1 if r.cache_hit else 0
        self.latency_ms = round(self.latency_ms + r.latency_ms, 1)
        ts = r.ts.isoformat()
        self.first_ts = min(self.first_ts or ts, ts)
        self.last_ts = max(self.last_ts or ts, ts)
        v = verdict_of(r)
        if v:
            self.verdict = v

    def as_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "steps": self.steps,
            "agents": sorted(self.agents),
            "models": sorted(self.models),
            "cost_usd": self.cost_usd,
            "tokens": self.tokens,
            "errors": self.errors,
            "cache_hits": self.cache_hits,
            "latency_ms": self.latency_ms,
            "verdict": self.verdict,
            "first_ts": self.first_ts,
            "last_ts": self.last_ts,
        }


def verdict_of(r: TraceRecord) -> str | None:
    """The verdict engine's span output carries the verdict (``{"verdict": "GO", ...}``)."""
    if r.agent == "verdict_engine" and r.tool == "verdict":
        out = r.output
        if isinstance(out, str):
            try:
                out = json.loads(out)
            except json.JSONDecodeError:
                return None
        if isinstance(out, dict):
            return out.get("verdict")
    return None


class TraceStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.index: dict[str, RunSummary] = {}
        for f in sorted(self.root.glob("*.jsonl")):
            for r in self._read(f):
                self.index.setdefault(r.run_id, RunSummary(r.run_id)).add(r)

    def path(self, run_id: str) -> Path:
        if not SAFE_RUN_ID.match(run_id):  # run ids become file names → no path tricks
            raise ValueError("invalid run id")
        return self.root / f"{run_id}.jsonl"

    def append(self, records: list[TraceRecord]) -> int:
        with self._lock:
            for r in records:
                with self.path(r.run_id).open("a", encoding="utf-8") as fh:
                    fh.write(r.model_dump_json() + "\n")
                self.index.setdefault(r.run_id, RunSummary(r.run_id)).add(r)
        return len(records)

    def _read(self, f: Path) -> list[TraceRecord]:
        out = []
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    out.append(TraceRecord.model_validate_json(line))
                except ValueError:
                    continue  # a torn last line after a crash is skipped, never fatal
        return out

    def trace(self, run_id: str) -> list[TraceRecord]:
        p = self.path(run_id)
        if not p.exists():
            return []
        return sorted(self._read(p), key=lambda r: (r.ts, r.step_id))

    def runs(self, limit: int = 50) -> list[dict[str, Any]]:
        items = sorted(self.index.values(), key=lambda s: s.last_ts or "", reverse=True)
        return [s.as_dict() for s in items[:limit]]

    def writable(self) -> bool:
        try:
            probe = self.root / ".probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return True
        except OSError:
            return False
