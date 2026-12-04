"""M13 component tests: storing traces, run index, replay source, registry, metrics, safety."""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACE_DIR", str(tmp_path / "traces"))
    monkeypatch.setenv("INTERNAL_TOKEN", "secret")
    import src.main as m

    importlib.reload(m)
    with TestClient(m.app) as c:
        yield c, m


H = {"X-Internal-Token": "secret"}


def rec(step: int, **kw) -> dict:
    base = {
        "run_id": "run_a1",
        "step_id": step,
        "agent": "retriever",
        "kind": "tool_call",
        "tool": "search_kb",
        "latency_ms": 120.0,
    }
    return base | kw


def test_stores_records_and_builds_run_summary(client) -> None:
    c, _ = client
    body = [
        rec(1),
        rec(
            2,
            agent="demand_scorer",
            kind="llm_call",
            tool="score",
            model="model:scorer-lora@v1",
            cost_usd=0.0004,
            tokens_in=900,
            tokens_out=40,
        ),
        rec(3, agent="competition_scorer", kind="llm_call", tool="score", model="hosted:x", cost_usd=0.001, error="timeout"),
        rec(4, agent="verdict_engine", kind="decision", tool="verdict", output={"verdict": "PIVOT", "score": 61.0}),
    ]
    assert c.post("/trace", json=body, headers=H).json() == {"stored": 4}
    runs = c.get("/runs").json()
    s = runs[0]
    assert s["run_id"] == "run_a1" and s["steps"] == 4 and s["verdict"] == "PIVOT"
    assert s["cost_usd"] == 0.0014 and s["tokens"] == 940 and s["errors"] == 1
    assert "model:scorer-lora@v1" in s["models"]
    trace = c.get("/runs/run_a1/trace").json()["records"]
    assert [r["step_id"] for r in trace] == [1, 2, 3, 4]


def test_metrics_feed_the_dashboard(client) -> None:
    c, _ = client
    c.post(
        "/trace",
        json=[
            rec(1, agent="demand_scorer", kind="llm_call", tool="score", model="rubric-baseline@v1"),
            rec(2, agent="verdict_engine", kind="decision", tool="verdict", output='{"verdict": "GO"}'),
            rec(3, agent="orchestrator", kind="decision", tool="approval", output="declined"),
        ],
        headers=H,
    )
    text = c.get("/metrics").text
    assert 'agentops_scores_total{backend="rubric-baseline"} 1.0' in text
    assert 'agentops_verdicts_total{verdict="GO"} 1.0' in text
    assert 'agentops_approvals_total{decision="declined"} 1.0' in text
    assert "agentops_step_latency_seconds_bucket" in text


def test_index_survives_a_restart(client, tmp_path, monkeypatch) -> None:
    c, m = client
    c.post("/trace", json=rec(1), headers=H)
    importlib.reload(m)  # new process: index rebuilt from the trace files
    with TestClient(m.app) as c2:
        assert c2.get("/runs").json()[0]["run_id"] == "run_a1"


def test_rejects_bad_token_bad_records_and_path_tricks(client) -> None:
    c, _ = client
    assert c.post("/trace", json=rec(1)).status_code == 401
    assert c.post("/trace", json={"run_id": "x"}, headers=H).status_code == 422
    assert c.post("/trace", json=rec(1, run_id="../../etc/passwd"), headers=H).status_code == 422
    assert c.get("/runs/nope/trace").status_code == 404


def test_registry_lists_versioned_prompts_and_rubrics(client) -> None:
    c, _ = client
    reg = c.get("/registry").json()
    dims = {r["dimension"] for r in reg["rubrics"]}
    assert dims == {"demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"}
    assert all(r["anchors"] == 6 and len(r["sha"]) == 12 for r in reg["rubrics"])
    assert any(p["id"].startswith("ideator@v") for p in reg["prompts"])


def test_health_and_ready(client) -> None:
    c, _ = client
    assert c.get("/health").json() == {"status": "ok"}
    assert c.get("/ready").status_code == 200


def test_dashboard_only_queries_metrics_that_exist() -> None:
    """Typos in a Grafana query fail silently (an empty panel) — check every metric name against the real ones."""
    import json
    import re
    from pathlib import Path

    from src import telemetry

    root = Path(__file__).resolve().parents[3]
    dash = json.loads((root / "k8s" / "base" / "monitoring" / "dashboard-agenticops.json").read_text(encoding="utf-8"))
    names = re.compile(r"\b([a-z]+_[a-z_]+?)(?:_bucket)?\b(?=[\[{(])")
    used = {m for p in dash["panels"] for t in p["targets"] for m in names.findall(t["expr"])}
    used -= {"histogram_quantile", "clamp_min"}
    from prometheus_client import Counter, Histogram

    metrics = [c for c in vars(telemetry).values() if isinstance(c, Counter | Histogram)]
    known = {c._name + ("_total" if isinstance(c, Counter) else "") for c in metrics}
    known |= {"tools_injections_blocked_total", "gateway_requests_total"}  # exported by M5 and the gateway
    assert used <= known, used - known
