"""Prometheus metrics derived from trace records — what the Grafana dashboard plots (Guide §7.3).

cost per verdict = rate(agentops_cost_usd_total) / rate(agentops_verdicts_total)
latency per agent = histogram_quantile(0.95, agentops_step_latency_seconds_bucket) by agent
cache hit rate    = agentops_cache_hits_total / agentops_trace_records_total{kind="llm_call"}
fallbacks         = agentops_scores_total{backend!="fine-tuned"}
approvals         = agentops_approvals_total{decision}
(blocked injections come straight from M5: tools_injection_detected_total)
"""

from __future__ import annotations

import json

from prometheus_client import Counter, Histogram

from contracts import TraceRecord

RECORDS = Counter("agentops_trace_records_total", "Trace records received", ["agent", "kind"])
LATENCY = Histogram(
    "agentops_step_latency_seconds",
    "Latency per agent step",
    ["agent", "kind"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60),
)
COST = Counter("agentops_cost_usd_total", "Model + tool spend in USD", ["agent"])
TOKENS = Counter("agentops_tokens_total", "Tokens", ["agent", "direction"])
ERRORS = Counter("agentops_errors_total", "Steps that ended in an error", ["agent"])
CACHE = Counter("agentops_cache_hits_total", "Steps answered from a cache", ["agent"])
SCORES = Counter("agentops_scores_total", "Dimension scores by the backend that produced them", ["backend"])
VERDICTS = Counter("agentops_verdicts_total", "Verdicts produced", ["verdict"])
APPROVALS = Counter("agentops_approvals_total", "Deep-search approvals", ["decision"])


def backend_of(model: str | None) -> str:
    m = (model or "").lower()
    if m.startswith("model:"):
        return "fine-tuned"
    if m.startswith("hosted:"):
        return "hosted"
    if "baseline" in m or "heuristic" in m:
        return "rubric-baseline"
    return "none" if not m or m == "none" else "other"


def _out(r: TraceRecord) -> object:
    if isinstance(r.output, str):
        try:
            return json.loads(r.output)
        except json.JSONDecodeError:
            return r.output
    return r.output


def observe(r: TraceRecord) -> None:
    RECORDS.labels(r.agent, r.kind.value).inc()
    LATENCY.labels(r.agent, r.kind.value).observe(max(r.latency_ms, 0) / 1000)
    if r.cost_usd:
        COST.labels(r.agent).inc(r.cost_usd)
    if r.tokens_in:
        TOKENS.labels(r.agent, "in").inc(r.tokens_in)
    if r.tokens_out:
        TOKENS.labels(r.agent, "out").inc(r.tokens_out)
    if r.error:
        ERRORS.labels(r.agent).inc()
    if r.cache_hit:
        CACHE.labels(r.agent).inc()
    if r.tool == "score" and r.kind.value == "llm_call":
        SCORES.labels(backend_of(r.model)).inc()
    out = _out(r)
    if r.agent == "verdict_engine" and r.tool == "verdict" and isinstance(out, dict) and out.get("verdict"):
        VERDICTS.labels(str(out["verdict"])).inc()
    if r.tool == "approval" and isinstance(out, str) and out in ("approved", "declined"):
        APPROVALS.labels(out).inc()
