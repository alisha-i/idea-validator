"""Step 2 of M10t — draft labels with a hosted model using the rubric (Guide §6.1).

Two ways to produce data/draft_labels.jsonl (same output format):

    python -m finetune.label_draft teacher      # expand data/teacher_labels.yaml (labels written by Claude in session 4)
    python -m finetune.label_draft llm           # ask any OpenAI-compatible model (LLM_BASE_URL/LLM_MODEL/LLM_API_KEY)
                                                 # resumable: answers are cached in data/llm_label_cache.jsonl

Every draft label is checked before it is kept: score in 0..5 in half steps, confidence in 0..1, evidence ids
must exist in that example's evidence, a non-abstained label must cite at least one id (the system's evidence rule).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
from typing import Any

import yaml

from .common import DATA, read_jsonl, scorer_module, write_jsonl

TEACHER_MODEL = "claude-opus-5.5 (hosted teacher, session 4)"


class LabelError(ValueError):
    pass


def validate_label(ex: dict[str, Any], label: dict[str, Any]) -> dict[str, Any]:
    """Apply the evidence rule and the rubric scale. Raises LabelError on anything the scorer would reject."""
    valid = {e["evidence_id"] for e in ex["evidence"]}
    abstained = bool(label.get("abstained", False))
    score = float(label.get("score", 0))
    conf = float(label.get("confidence", 0))
    ids = list(label.get("evidence_ids", []))
    if not 0 <= score <= 5 or (score * 2) != int(score * 2):
        raise LabelError(f"{ex['example_id']}: score {score} is not 0..5 in half steps")
    if not 0 <= conf <= 1:
        raise LabelError(f"{ex['example_id']}: confidence {conf} outside 0..1")
    unknown = [i for i in ids if i not in valid]
    if unknown:
        raise LabelError(f"{ex['example_id']}: evidence ids not in the example: {unknown}")
    if not abstained and not ids:
        raise LabelError(f"{ex['example_id']}: non-abstained label without evidence ids")
    if abstained and (score or conf or ids):
        raise LabelError(f"{ex['example_id']}: an abstained label has score 0, confidence 0 and no ids")
    reason = str(label.get("reason", "")).strip()
    if not reason:
        raise LabelError(f"{ex['example_id']}: empty reason")
    return {"score": score, "confidence": round(conf, 2), "evidence_ids": ids, "reason": reason, "abstained": abstained}


def from_teacher(examples: list[dict[str, Any]], path: Path) -> list[dict[str, Any]]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    out = []
    for ex in examples:
        try:
            entry = raw[ex["idea_id"]][ex["dimension"]]
        except KeyError as e:
            raise LabelError(f"teacher file has no label for {ex['example_id']}") from e
        score, conf, cited, reason, *rest = entry
        # evidence ids (current format) or positions in the evidence list (first draft format)
        ids = [ex["evidence"][c]["evidence_id"] if isinstance(c, int) else str(c) for c in cited]
        label = validate_label(
            ex, {"score": score, "confidence": conf, "evidence_ids": ids, "reason": reason, "abstained": bool(rest and rest[0])}
        )
        out.append({"example_id": ex["example_id"], "draft": label, "draft_model": TEACHER_MODEL})
    return out


async def from_llm(examples: list[dict[str, Any]], cache_path: Path, limit: int | None) -> list[dict[str, Any]]:
    """One request per example with the exact scorer prompt; cached so a free-tier daily limit just pauses the job."""
    import httpx

    scorer = scorer_module()
    base, model, key = os.environ["LLM_BASE_URL"], os.environ["LLM_MODEL"], os.environ.get("LLM_API_KEY", "")
    cache = {r["example_id"]: r for r in read_jsonl(cache_path)}
    todo = [ex for ex in examples if ex["example_id"] not in cache][: limit or None]
    async with httpx.AsyncClient(timeout=60) as client:
        for ex in todo:
            req = scorer.ScoreIn(**{k: ex[k] for k in ("dimension", "rubric_version", "idea", "profile", "evidence", "features")})
            r = await client.post(
                scorer.chat_url(base),
                headers={"Authorization": f"Bearer {key}"} if key else {},
                json={"model": model, "messages": scorer.build_messages(req), "temperature": 0, "max_tokens": 300},
            )
            if r.status_code == 429:
                print("rate limited — stopping; run again later to continue (cache keeps finished examples)")
                break
            r.raise_for_status()
            cache[ex["example_id"]] = {"example_id": ex["example_id"], "text": r.json()["choices"][0]["message"]["content"]}
            write_jsonl(cache_path, cache.values())
    out = []
    for ex in examples:
        hit = cache.get(ex["example_id"])
        if not hit:
            continue
        parsed = scorer.parse_and_validate(
            hit["text"],
            scorer.ScoreIn(**{k: ex[k] for k in ("dimension", "rubric_version", "idea", "profile", "evidence", "features")}),
            model,
        )
        if parsed is None:
            print(f"skip {ex['example_id']}: model output failed validation")
            continue
        out.append({"example_id": ex["example_id"], "draft": validate_label(ex, parsed), "draft_model": f"hosted:{model}"})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source", choices=["teacher", "llm"])
    ap.add_argument("--examples", type=Path, default=DATA / "examples.jsonl")
    ap.add_argument("--teacher", type=Path, default=DATA / "teacher_labels.yaml")
    ap.add_argument("--out", type=Path, default=DATA / "draft_labels.jsonl")
    ap.add_argument("--limit", type=int, default=None, help="llm mode: at most N new requests this run")
    args = ap.parse_args()
    examples = read_jsonl(args.examples)
    if args.source == "teacher":
        labels = from_teacher(examples, args.teacher)
    else:
        labels = asyncio.run(from_llm(examples, DATA / "llm_label_cache.jsonl", args.limit))
    n = write_jsonl(args.out, labels)
    print(json.dumps({"draft_labels": n, "of": len(examples), "out": str(args.out)}))


if __name__ == "__main__":
    main()
