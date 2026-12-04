"""M6i ingestion job — runs as a Kubernetes CronJob (and by hand).

    python -m ingestion pending                 # ingest raw items the scouts stored (CronJob)
    python -m ingestion import  data/snapshot/raw.jsonl.gz
    python -m ingestion export  data/snapshot/raw.jsonl.gz
    python -m ingestion stats

Repeatable without duplicates: card ids come from canonical URLs and unchanged records are skipped.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from kbcore import create_pool, ingest_pending, kb_stats, migrate
from kbcore.snapshot import export_raw, import_snapshot


async def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="ingestion")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pending")
    sub.add_parser("stats")
    for name in ("import", "export"):
        p = sub.add_parser(name)
        p.add_argument("path", type=Path)
    args = ap.parse_args(argv)

    pool = await create_pool()
    try:
        await migrate(pool)
        if args.cmd == "pending":
            out = (await ingest_pending(pool)).as_dict()
        elif args.cmd == "import":
            out = (await import_snapshot(pool, args.path)).as_dict()
        elif args.cmd == "export":
            out = {"exported": await export_raw(pool, args.path), "path": str(args.path)}
        else:
            out = await kb_stats(pool)
        print(json.dumps(out, default=str, indent=2))
        return 0
    finally:
        await pool.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
