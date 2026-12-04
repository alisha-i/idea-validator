"""Threshold tuning on the labelled set (D §5.4): T_go, T_no and the floor, before/after confusion matrices.

Works offline on an evaluation report: every row stores the exact engine input (``verdict_request`` from the trace), so
each candidate threshold set is applied with the REAL M11 code (services/verdict/src/engine) — no re-scoring, no model.

Objective = agreement − 2 × false-GO rate (a false GO is the costly mistake). Ties go to the candidate closest to the
current thresholds. Leave-one-out estimates how much of the gain is over-fitting to 30 ideas.
"""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

import yaml

from contracts import VerdictRequest

from . import metrics
from .common import RESULTS, ROOT, read_json, verdict_engine, write_json

CONFIG = ROOT / "config" / "verdict.yaml"


def grid() -> list[tuple[float, float, float]]:
    t_go = [x / 2 for x in range(110, 165, 5)]  # 55.0 … 80.0 step 2.5
    t_no = [x / 2 for x in range(70, 125, 5)]  # 35.0 … 60.0 step 2.5
    floors = [1.0, 1.5, 2.0]
    return [(g, n, f) for g, n, f in itertools.product(t_go, t_no, floors) if n < g - 4.9]


def predictions(rows: list[dict[str, Any]], candidates: list[tuple[float, float, float]]) -> dict[tuple, list[str]]:
    eng = verdict_engine()
    base = eng.load_config(CONFIG)
    reqs = [VerdictRequest.model_validate(r["verdict_request"]) for r in rows]
    out = {}
    for g, n, f in candidates:
        cfg = base.model_copy(update={"thresholds": base.thresholds.model_copy(update={"T_go": g, "T_no": n, "floor": f})})
        out[(g, n, f)] = [eng.decide(q, cfg, with_whatif=False).verdict.value for q in reqs]
    return out


def best(
    cands: list[tuple[float, float, float]],
    preds: dict[tuple, list[str]],
    expected: list[str],
    current: tuple[float, float, float],
    idx: list[int] | None = None,
) -> tuple[tuple[float, float, float], dict[str, Any]]:
    use = idx if idx is not None else list(range(len(expected)))
    ranked = []
    for c in cands:
        s = metrics.summarize([(expected[i], preds[c][i]) for i in use])
        dist = abs(c[0] - current[0]) + abs(c[1] - current[1]) + 10 * abs(c[2] - current[2])
        ranked.append((-metrics.objective(s), dist, c, s))
    ranked.sort(key=lambda t: (t[0], t[1]))
    return ranked[0][2], ranked[0][3]


def tune(report_path: Path, out: Path | None = None, apply: bool = False) -> dict[str, Any]:
    report = read_json(report_path)
    rows = [r for r in report["rows"] if r.get("verdict_request")]
    expected = [r["expected"] for r in rows]
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    th = cfg["thresholds"]
    current = (float(th["T_go"]), float(th["T_no"]), float(th["floor"]))
    cands = sorted(set(grid()) | {current})
    preds = predictions(rows, cands)
    before = metrics.summarize(list(zip(expected, preds[current], strict=True)))
    chosen, after = best(cands, preds, expected, current)
    loo = []  # leave-one-out: tune without idea i, then predict idea i
    for i in range(len(rows)):
        c, _ = best(cands, preds, expected, current, [j for j in range(len(rows)) if j != i])
        loo.append((expected[i], preds[c][i]))
    loo_s = metrics.summarize(loo)
    result = {
        "report": report_path.name,
        "ideas": len(rows),
        "candidates": len(cands),
        "objective": "agreement - 2 x false-GO rate",
        "before": {"thresholds": dict(zip(("T_go", "T_no", "floor"), current, strict=True)), **before},
        "after": {"thresholds": dict(zip(("T_go", "T_no", "floor"), chosen, strict=True)), **after},
        "leave_one_out": {"agreement": loo_s["agreement"], "false_go": loo_s["false_go"]},
        "changed": [
            {"id": r["id"], "expected": e, "before": preds[current][i], "after": preds[chosen][i]}
            for i, (r, e) in enumerate(zip(rows, expected, strict=True))
            if preds[current][i] != preds[chosen][i]
        ],
        "applied": False,
    }
    if apply and chosen != current:
        text = CONFIG.read_text(encoding="utf-8")
        for k, old, new in zip(("T_go", "T_no", "floor"), current, chosen, strict=True):
            text = text.replace(f"  {k}: {_fmt(old)}", f"  {k}: {_fmt(new)}", 1)
        CONFIG.write_text(text, encoding="utf-8")
        result["applied"] = True
    sweep = []  # T_go alone, the other thresholds as configured — the trade-off a reader can see at a glance
    for g in sorted({c[0] for c in cands}):
        key = (g, current[1], current[2])
        if key in preds:
            s = metrics.summarize(list(zip(expected, preds[key], strict=True)))
            sweep.append({"T_go": g, "agreement": s["agreement"], "false_go": s["false_go"], "missed_go": s["missed_go"]})
    result["t_go_sweep"] = sweep
    out = out or RESULTS / "evaluation" / "tuning.json"
    write_json(out, result)
    md = "\n\n".join(
        [
            "# Threshold tuning (labelled set)",
            metrics.confusion_markdown(before, f"Before — T_go {current[0]}, T_no {current[1]}, floor {current[2]}"),
            metrics.confusion_markdown(after, f"After — T_go {chosen[0]}, T_no {chosen[1]}, floor {chosen[2]}"),
            f"Leave-one-out agreement {loo_s['agreement']:.0%} (false GO {loo_s['false_go']}): "
            "the honest estimate for new ideas.",
            "| T_go | agreement | false GO | missed GO |\n|---|---|---|---|\n"
            + "\n".join(f"| {r['T_go']} | {r['agreement']:.0%} | {r['false_go']} | {r['missed_go']} |" for r in sweep
                        if r["T_go"] in (65.0, 67.5, 70.0, 72.5, 75.0, 77.5, 80.0)),
        ]
    )
    out.with_suffix(".md").write_text(md + "\n", encoding="utf-8")
    print(md)
    return result


def _fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)
