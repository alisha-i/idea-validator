"""M11 Verdict Engine service — POST /verdict, POST /whatif, /health, /ready, /metrics."""

from __future__ import annotations

import time

from fastapi import FastAPI
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.responses import Response

from contracts import Verdict, VerdictRequest, WhatIfChange, WhatIfRequest

from .engine import decide, get_config, what_would_make_go

VERDICTS = Counter("verdict_total", "Verdicts produced", ["verdict", "stability"])
LATENCY = Histogram("verdict_latency_seconds", "Verdict computation latency")

app = FastAPI(title="M11 Verdict Engine", version="1.0.0",
              description="Deterministic rules that turn six evidence-backed scores into a verdict. No LLM.")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    cfg = get_config()  # fails (→ 500) if the ConfigMap is missing or invalid
    return {"status": "ready", "engine": cfg.engine_version, "weights": cfg.weights_version}


@app.post("/verdict", response_model=Verdict)
def verdict(req: VerdictRequest) -> Verdict:
    t0 = time.perf_counter()
    v = decide(req, get_config())
    LATENCY.observe(time.perf_counter() - t0)
    VERDICTS.labels(v.verdict.value, v.stability.value).inc()
    return v


@app.post("/whatif", response_model=list[WhatIfChange])
def whatif(req: WhatIfRequest) -> list[WhatIfChange]:
    return what_would_make_go(req, get_config())


@app.get("/config")
def config() -> dict:
    """Read-only view of the active rules (shown on the verdict card)."""
    return get_config().model_dump(mode="json")


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
