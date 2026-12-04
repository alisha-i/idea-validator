"""Evaluation harness CLI (M13) — also the entrypoint of the K8s evaluation Job and the drift CronJob.

python -m evaluation run   --api http://localhost:8000 --agentops http://localhost:8090 [--tag before]
python -m evaluation tune  eval/results/evaluation/eval_latest.json [--apply]
python -m evaluation drift
python -m evaluation check eval/results/evaluation/eval_latest.json        # nightly gate vs eval/baseline_eval.json
python -m evaluation baseline eval/results/evaluation/eval_latest.json     # store a new baseline (after review)
python -m evaluation review                                                # confirm the drafted labels by hand
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import sys
from pathlib import Path

from . import check, drift, review, run, tune
from .common import BASELINE


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="evaluation")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--api", default=os.environ.get("API_URL", "http://localhost:8000"))
    r.add_argument("--agentops", default=os.environ.get("AGENTOPS_URL", ""))
    r.add_argument("--tag", default="latest")
    r.add_argument("--limit", type=int)
    r.add_argument("--approve", action="store_true", help="approve deep searches (needs internet via M5)")
    t = sub.add_parser("tune")
    t.add_argument("report", type=Path)
    t.add_argument("--apply", action="store_true")
    sub.add_parser("drift")
    c = sub.add_parser("check")
    c.add_argument("report", type=Path)
    b = sub.add_parser("baseline")
    b.add_argument("report", type=Path)
    sub.add_parser("review")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        rep = run.run_eval(a.api, a.agentops or None, run.default_out(a.tag), approve=a.approve, limit=a.limit)
        if a.tag != "latest":
            shutil.copy(run.default_out(a.tag), run.default_out("latest"))
        return 0 if not rep["errors"] else 1
    if a.cmd == "tune":
        tune.tune(a.report, apply=a.apply)
        return 0
    if a.cmd == "drift":
        asyncio.run(drift.drift())
        return 0
    if a.cmd == "check":
        return check.check(a.report)
    if a.cmd == "baseline":
        shutil.copy(a.report, BASELINE)
        print(f"baseline stored: {BASELINE}")
        return 0
    review.review()
    return 0


if __name__ == "__main__":
    sys.exit(main())
