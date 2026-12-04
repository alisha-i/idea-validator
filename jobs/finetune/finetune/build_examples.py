"""Step 1 of M10t — build (idea, evidence, dimension) examples from the real knowledge base.

    KB_DATABASE_URL=postgresql://app:app@localhost:5432/kb  python -m finetune.build_examples

For every seed idea in data/ideas.yaml:
  1. retrieve evidence with the SAME hybrid search the system uses at runtime (kbcore.hybrid_search),
  2. compute features with the SAME code the M9 validators use (common.features + validators.all_features),
  3. keep only the features each dimension's rubric lists (validators.features_for),
  4. record the rubric-baseline score (M10 heuristic) as a reference — NOT as the label.

Output: data/examples.jsonl (one row per idea × dimension), each with its split (by idea).
Labels are added in step 2 (draft labels) and step 3 (human check).
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

import yaml

from .common import DATA, DIMENSIONS, ROOT, RUBRIC_SET, assign_splits, idea_hash, labelled_eval_hashes, load_module, write_jsonl

EVIDENCE_K = 10  # matches what M9 sends to M10 (≤ 20) while keeping prompts under ~2k tokens


def load_seeds(path: Path) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    profiles, ideas = doc["profiles"], doc["ideas"]
    banned = labelled_eval_hashes()
    leaked = [i["id"] for i in ideas if idea_hash(i["text"]) in banned]
    if leaked:
        raise SystemExit(f"ideas {leaked} are in eval/labelled/ — they may never be used for training")
    ids = [i["id"] for i in ideas]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate idea ids in ideas.yaml")
    return profiles, ideas


def trim(e: dict[str, Any]) -> dict[str, Any]:
    keep = ("evidence_id", "card_id", "quote", "source", "url", "name", "relevance")
    return {k: e[k] for k in keep if k in e}


async def build(seeds: Path, out: Path) -> dict[str, Any]:
    from kbcore import create_pool, hybrid_search

    from common.features import compute_features
    from contracts import Dimension, StudentProfile

    validators = load_module("validators_main", ROOT / "services" / "validators" / "src" / "main.py")
    heuristic = load_module("scorer_heuristic", ROOT / "services" / "scorer" / "src" / "heuristic.py")
    profiles, ideas = load_seeds(seeds)
    splits_by_idea = assign_splits([i["id"] for i in ideas])
    pool = await create_pool()
    rows: list[dict[str, Any]] = []
    try:
        for idea in ideas:
            prof_raw = profiles[idea["profile"]]
            profile = StudentProfile.model_validate(prof_raw)
            res = await hybrid_search(pool, idea["text"], k=EVIDENCE_K)
            evidence = [trim(e) for e in res["results"]]
            _, base = compute_features(idea["text"], profile, evidence)
            feats = validators.all_features(idea["text"], profile, evidence, base, None)
            for dim in DIMENSIONS:
                f = validators.features_for(Dimension(dim), feats)
                ref = heuristic.score(dim, idea["text"], prof_raw, evidence, f)
                rows.append(
                    {
                        "example_id": f"{idea['id']}:{dim}",
                        "idea_id": idea["id"],
                        "split": splits_by_idea[idea["id"]],
                        "dimension": dim,
                        "rubric_version": f"{dim}@{RUBRIC_SET}",
                        "idea": idea["text"],
                        "profile": prof_raw,
                        "features": f,
                        "evidence": evidence,
                        "baseline": {k: ref[k] for k in ("score", "confidence", "evidence_ids", "reason", "abstained")},
                    }
                )
    finally:
        await pool.close()
    n = write_jsonl(out, rows)
    splits = {s: sum(1 for r in rows if r["split"] == s) for s in ("train", "val", "test")}
    shown = out.relative_to(ROOT) if out.is_relative_to(ROOT) else out
    return {"examples": n, "ideas": len(ideas), "splits": splits, "out": str(shown)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=Path, default=DATA / "ideas.yaml")
    ap.add_argument("--out", type=Path, default=DATA / "examples.jsonl")
    ap.add_argument("--force", action="store_true", help="overwrite examples that already have labels")
    args = ap.parse_args()
    if args.out.exists() and (DATA / "draft_labels.jsonl").exists() and not args.force:
        # The labels were written against THIS evidence. A rebuild (new snapshot, new search code) changes the evidence,
        # so the old labels would no longer match — label_draft would then fail loudly. Freeze unless relabelling.
        raise SystemExit(f"{args.out} is frozen: draft labels exist for it. Use --out elsewhere, or --force and relabel.")
    print(json.dumps(asyncio.run(build(args.seeds, args.out)), indent=2))


if __name__ == "__main__":
    main()
