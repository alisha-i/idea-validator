"""Step 6 of M10t — the comparison table: rubric baseline vs base model vs fine-tuned vs hosted (Guide §6.3).

    python -m finetune.evaluate baseline                                # M10's rule-based scorer (no model)
    python -m finetune.evaluate teacher                                 # the teacher's draft labels (before your edits)
    python -m finetune.evaluate predictions --name base      --file eval/results/finetune/pred_base.jsonl
    python -m finetune.evaluate predictions --name finetuned --file eval/results/finetune/pred_finetuned.jsonl
    python -m finetune.evaluate model  --url http://localhost:8081      # the GGUF model in the llama.cpp container (CPU)
    python -m finetune.evaluate hosted --limit 40                       # LLM_BASE_URL / LLM_MODEL / LLM_API_KEY, resumable
    python -m finetune.evaluate table                                   # writes comparison.md + comparison.json

Every backend is scored on the SAME hand-checked test examples against YOUR labels:
  MAE · within 1 point · valid JSON · real evidence ids · abstain agreement · latency · cost per score.
Raw outputs are cached per backend (raw_<name>.jsonl) so a rate limit only pauses the run.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import time
from pathlib import Path
from typing import Any

from .common import DATA, ROOT, read_jsonl, scorer_module, write_jsonl

OUT = ROOT / "eval" / "results" / "finetune"
ORDER = ["baseline", "base", "finetuned", "hosted", "teacher"]
LABELS = {
    "baseline": "Rubric baseline (code, no model)",
    "base": "Base Qwen2.5-1.5B-Instruct (no fine-tuning)",
    "finetuned": "Fine-tuned Qwen2.5-1.5B (QLoRA, ours)",
    "model": "Fine-tuned GGUF in llama.cpp (CPU, served)",
    "hosted": "Hosted model (OpenRouter)",
    "teacher": "Teacher draft labels (Claude, hosted)",
}


def test_set(allow_unchecked: bool = False) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """(example, gold label) pairs. Gold = your hand-checked label; drafts only when previewing."""
    examples = [e for e in read_jsonl(DATA / "examples.jsonl") if e["split"] == "test"]
    checks = {c["example_id"]: c["human"] for c in read_jsonl(DATA / "human_checks.jsonl")}
    drafts = {d["example_id"]: d["draft"] for d in read_jsonl(DATA / "draft_labels.jsonl")}
    pairs = []
    for ex in examples:
        gold = checks.get(ex["example_id"]) or (drafts.get(ex["example_id"]) if allow_unchecked else None)
        if gold:
            pairs.append((ex, gold))
    return pairs


def judge(text: str | None, ex: dict[str, Any], scorer: Any) -> dict[str, Any]:
    """Score one raw model output the way M10 would treat it."""
    out: dict[str, Any] = {"valid_json": False, "real_ids": False, "schema_valid": False, "score": None, "abstained": None}
    if not text:
        return out
    m = re.search(r"\{.*\}", text, re.S)
    try:
        obj = json.loads(m.group()) if m else None
    except json.JSONDecodeError:
        obj = None
    if not isinstance(obj, dict) or "score" not in obj:
        return out
    out["valid_json"] = True
    valid = {e["evidence_id"] for e in ex["evidence"]}
    cited = [i for i in obj.get("evidence_ids", []) if isinstance(i, str)]
    abstained = bool(obj.get("abstained"))
    out["real_ids"] = abstained or (bool(cited) and all(i in valid for i in cited))
    req = scorer.ScoreIn(**{k: ex[k] for k in ("dimension", "rubric_version", "idea", "profile", "evidence", "features")})
    parsed = scorer.parse_and_validate(text, req, "eval")
    if parsed is not None:
        out.update(schema_valid=True, score=float(parsed["score"]), abstained=bool(parsed.get("abstained")))
    return out


def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    scored = [r for r in rows if r["schema_valid"] and not r["abstained"] and not r["gold_abstained"]]
    errs = [abs(r["score"] - r["gold"]) for r in scored]
    lat = [r["latency_ms"] for r in rows if r.get("latency_ms") is not None]
    return {
        "n": n,
        "mae": round(statistics.mean(errs), 3) if errs else None,
        "within_1": round(sum(e <= 1 for e in errs) / len(errs), 3) if errs else None,
        "valid_json": round(sum(r["valid_json"] for r in rows) / n, 3) if n else None,
        "real_evidence_ids": round(sum(r["real_ids"] for r in rows) / n, 3) if n else None,
        "schema_valid": round(sum(r["schema_valid"] for r in rows) / n, 3) if n else None,
        "abstain_agreement": round(sum((r["abstained"] or False) == r["gold_abstained"] for r in rows) / n, 3) if n else None,
        "latency_ms_p50": round(statistics.median(lat), 1) if lat else None,
        "cost_per_score_usd": round(sum(r.get("cost_usd", 0) for r in rows) / n, 6) if n else None,
    }


def save(name: str, rows: list[dict[str, Any]], meta: dict[str, Any]) -> dict[str, Any]:
    OUT.mkdir(parents=True, exist_ok=True)
    write_jsonl(OUT / f"rows_{name}.jsonl", rows)
    res = {"backend": name, "label": LABELS.get(name, name), **meta, **metrics(rows)}
    (OUT / f"metrics_{name}.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=2))
    return res


def row(ex: dict[str, Any], gold: dict[str, Any], j: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {
        "example_id": ex["example_id"],
        "dimension": ex["dimension"],
        "gold": gold["score"],
        "gold_abstained": bool(gold["abstained"]),
        **j,
        **extra,
    }


def run_static(name: str, pairs: list[tuple[dict[str, Any], dict[str, Any]]], scorer: Any) -> dict[str, Any]:
    """baseline / teacher: labels already computed, converted to the model's JSON text and judged identically."""
    drafts = {d["example_id"]: d["draft"] for d in read_jsonl(DATA / "draft_labels.jsonl")}
    rows = []
    for ex, gold in pairs:
        lab = ex["baseline"] if name == "baseline" else drafts[ex["example_id"]]
        rows.append(row(ex, gold, judge(json.dumps(lab), ex, scorer), latency_ms=0.0, cost_usd=0.0))
    return save(name, rows, {"source": "rule-based M10 heuristic" if name == "baseline" else "draft_labels.jsonl"})


def run_predictions(name: str, path: Path, pairs: list[tuple[dict[str, Any], dict[str, Any]]], scorer: Any) -> dict[str, Any]:
    preds = {p["example_id"]: p for p in read_jsonl(path)}
    rows = []
    for ex, gold in pairs:
        p = preds.get(ex["example_id"], {})
        rows.append(row(ex, gold, judge(p.get("text"), ex, scorer), latency_ms=p.get("latency_ms"), cost_usd=0.0))
    meta = {
        "source": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
        "note": "latency measured on the Kaggle T4 GPU, not comparable with CPU serving",
    }
    return save(name, rows, meta)


async def run_live(
    name: str,
    url: str,
    model: str,
    key: str,
    price: float,
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    scorer: Any,
    limit: int | None,
) -> dict[str, Any]:
    cache_path = OUT / f"raw_{name}.jsonl"
    cache = {r["example_id"]: r for r in read_jsonl(cache_path)}
    todo = [ex for ex, _ in pairs if ex["example_id"] not in cache][: limit or None]
    for ex in todo:
        req = scorer.ScoreIn(**{k: ex[k] for k in ("dimension", "rubric_version", "idea", "profile", "evidence", "features")})
        t0 = time.perf_counter()
        try:
            text, tin, tout = await scorer.call_chat(url, model, scorer.build_messages(req), key)
        except Exception as e:  # rate limit or server down → stop, keep what we have
            print(f"stopped at {ex['example_id']}: {e}")
            break
        cache[ex["example_id"]] = {
            "example_id": ex["example_id"],
            "text": text,
            "latency_ms": (time.perf_counter() - t0) * 1000,
            "cost_usd": (tin + tout) / 1000 * price,
        }
        write_jsonl(cache_path, cache.values())
    done = [(ex, g) for ex, g in pairs if ex["example_id"] in cache]
    rows = [
        row(
            ex,
            g,
            judge(cache[ex["example_id"]]["text"], ex, scorer),
            latency_ms=cache[ex["example_id"]]["latency_ms"],
            cost_usd=cache[ex["example_id"]]["cost_usd"],
        )
        for ex, g in done
    ]
    if len(done) < len(pairs):
        print(f"{len(done)}/{len(pairs)} done — run the same command again to continue")
    return save(name, rows, {"source": f"{url} model={model}", "complete": len(done) == len(pairs)})


def table() -> str:
    found = {p.stem.removeprefix("metrics_"): json.loads(p.read_text(encoding="utf-8")) for p in OUT.glob("metrics_*.json")}
    keys = [k for k in ORDER + ["model"] if k in found] + sorted(set(found) - set(ORDER) - {"model"})

    def f(v: Any, pct: bool = False) -> str:
        if v is None:
            return "—"
        return f"{v * 100:.0f} %" if pct else str(v)

    lines = [
        "| Backend | n | MAE ↓ | within 1 ↑ | valid JSON ↑ | real evidence ids ↑ | abstain agree ↑ "
        "| latency p50 (ms) | cost / score |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for k in keys:
        m = found[k]
        lines.append(
            f"| {m['label']} | {m['n']} | {f(m['mae'])} | {f(m['within_1'], True)} | {f(m['valid_json'], True)} | "
            f"{f(m['real_evidence_ids'], True)} | {f(m['abstain_agreement'], True)} | {f(m['latency_ms_p50'])} | "
            f"${m['cost_per_score_usd']:.5f} |"
        )
    md = "\n".join(lines)
    (OUT / "comparison.md").write_text("# M10 scorer comparison (hand-checked test set)\n\n" + md + "\n", encoding="utf-8")
    (OUT / "comparison.json").write_text(json.dumps({k: found[k] for k in keys}, indent=2) + "\n", encoding="utf-8")
    print(md)
    return md


def worst_cases(a: str = "finetuned", b: str = "base", n: int = 5) -> list[dict[str, Any]]:
    """Examples where `a` was further from your label than `b` — material for "a case where fine-tuning didn't help"."""
    ra = {r["example_id"]: r for r in read_jsonl(OUT / f"rows_{a}.jsonl")}
    rb = {r["example_id"]: r for r in read_jsonl(OUT / f"rows_{b}.jsonl")}
    out = []
    for k, x in ra.items():
        y = rb.get(k)
        if y and x["score"] is not None and y["score"] is not None and not x["gold_abstained"]:
            out.append(
                {
                    "example_id": k,
                    "gold": x["gold"],
                    a: x["score"],
                    b: y["score"],
                    "delta": abs(x["score"] - x["gold"]) - abs(y["score"] - y["gold"]),
                }
            )
    return sorted(out, key=lambda r: -r["delta"])[:n]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("backend", choices=["baseline", "teacher", "predictions", "model", "hosted", "table", "worst"])
    ap.add_argument("--name", default="finetuned")
    ap.add_argument("--file", type=Path)
    ap.add_argument("--url", default=os.environ.get("MODEL_URL", "http://localhost:8081"))
    ap.add_argument("--limit", type=int)
    ap.add_argument("--allow-unchecked", action="store_true", help="preview with draft labels before the hand check")
    args = ap.parse_args()
    if args.backend == "table":
        table()
        return
    if args.backend == "worst":
        print(json.dumps(worst_cases(), indent=2))
        return
    scorer = scorer_module()
    pairs = test_set(args.allow_unchecked)
    if not pairs:
        raise SystemExit("no hand-checked test examples yet — run: python -m finetune.review  (or --allow-unchecked)")
    if args.backend in ("baseline", "teacher"):
        run_static(args.backend, pairs, scorer)
    elif args.backend == "predictions":
        if not args.file:
            raise SystemExit("--file is required")
        run_predictions(args.name, args.file, pairs, scorer)
    elif args.backend == "model":
        asyncio.run(
            run_live("model", args.url, os.environ.get("MODEL_NAME", "scorer-lora@v1"), "", 0.0, pairs, scorer, args.limit)
        )
    else:
        asyncio.run(
            run_live(
                "hosted",
                os.environ["LLM_BASE_URL"],
                os.environ["LLM_MODEL"],
                os.environ.get("LLM_API_KEY", ""),
                float(os.environ.get("HOSTED_PRICE_PER_1K", "0.0006")),
                pairs,
                scorer,
                args.limit,
            )
        )


if __name__ == "__main__":
    main()
