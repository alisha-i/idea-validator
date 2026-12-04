#!/usr/bin/env python3
"""End-to-end smoke test against a running system (docker-compose, local processes or the K8s cluster).

    python scripts/smoke_test.py --api http://localhost:8000

Walks the main user stories: register → profile → validate (answers questions / approvals) → live events →
verdict card → what-if v2 → challenge → discover → history → compare. Exit code 1 on any failure.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid

import httpx

IDEA = ("A study planner for university students that reads the course outline and builds a weekly revision "
        "schedule with reminders, so planning revision for many courses is no longer tedious.")


def ok(cond: bool, msg: str) -> None:
    print(("  ✔ " if cond else "  ✘ ") + msg)
    if not cond:
        sys.exit(1)


def follow(c: httpx.Client, h: dict, run_id: str, auto_answer: str = "100", approve: bool = True,
           timeout: float = 90) -> dict:
    """Read the SSE stream, answer questions / approvals automatically, return the final run."""
    seen: list[str] = []
    deadline = time.time() + timeout
    with c.stream("GET", f"/runs/{run_id}/events", headers=h, timeout=timeout) as resp:
        for line in resp.iter_lines():
            if time.time() > deadline:
                break
            if not line.startswith("data:"):
                continue
            ev = json.loads(line[5:])
            if not ev.get("type"):  # keep-alive "ping" (sent after 15 s without events, e.g. while an LLM thinks)
                continue
            seen.append(ev["type"])
            if ev["type"] == "question":
                c.post(f"/runs/{run_id}/answer", headers=h,
                       json={"question_id": ev["data"]["question_id"], "answer": auto_answer})
            elif ev["type"] == "approval_required":
                c.post(f"/runs/{run_id}/approve", headers=h, json={"approve": approve})
            elif ev["type"] == "done":
                break
    run = c.get(f"/runs/{run_id}", headers=h).json()
    run["_events"] = seen
    return run


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    args = ap.parse_args()
    c = httpx.Client(base_url=args.api, timeout=30)
    print(f"Smoke test against {args.api}")

    ok(c.get("/health").json().get("status") == "ok", "gateway /health")
    ok(c.get("/ready").status_code == 200, "gateway /ready (database + redis reachable)")

    email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/auth/register", json={"email": email, "password": "smoke-test-pass", "name": "Smoke"})
    ok(r.status_code == 201, "U1 register")
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    p = c.put("/profile", headers=h, json={"skills": ["python", "react"], "hours_per_week": 10, "weeks_available": 12,
                                           "team_size": 1, "compute": "laptop", "goal": "portfolio",
                                           "interests": ["edtech"]})
    ok(p.status_code == 200 and p.json()["profile_version"] == 1, "U1 profile saved")

    run = c.post("/validate", headers=h, json={"idea": IDEA}).json()
    ok(run["status"] in ("running", "succeeded"), f"U5 validate started ({run['run_id']})")
    final = follow(c, h, run["run_id"])
    ok(final["status"] == "succeeded", f"run finished: {final['status']} {final.get('error') or ''}")
    ev = final["_events"]
    ok("agent_started" in ev and "llm_call" in ev, "U3 live agent + model-call events streamed")
    ok("cost_update" in ev, "U3 spend streamed")
    v = final["result"]["verdict"]
    ok(v["verdict"] in ("GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"), f"U6 verdict card: {v['verdict']} "
       f"score={v.get('score')} stability={v.get('stability')}")
    ok(len(v["scores"]) == 6 and "gates" in v and "weights" in v, "U6 card has six scores, gates, weights")
    idea_id = run["idea_id"]

    cached = c.post("/validate", headers=h, json={"idea": IDEA}).json()
    cached = c.get(f"/runs/{cached['run_id']}", headers=h).json()
    ok(cached["cache_hit"] is True, "M2 cache hit visible on identical request")

    if v.get("what_would_make_go"):
        w = c.post(f"/ideas/{idea_id}/whatif", headers=h, json={"change_index": 0}).json()
        wf = follow(c, h, w["run_id"])
        ok(wf["status"] == "succeeded" and wf["result"]["verdict"]["version"] == 2, "U7 what-if → version 2")
    else:
        print("  • U7 skipped (already a stable GO)")

    ch = c.post(f"/ideas/{idea_id}/challenge", headers=h,
                json={"dimension": "learning", "claim": "This idea will win a Nobel prize"}).json()
    cf = follow(c, h, ch["run_id"])
    ok(cf["status"] == "succeeded" and cf["result"]["challenge"]["decision"] in ("defended", "removed"),
       f"U8 challenge → {cf['result']['challenge']['decision']}")

    d = c.post("/discover", headers=h, json={"niche": "edtech", "count": 3}).json()
    df = follow(c, h, d["run_id"], timeout=120)
    ideas = (df.get("result") or {}).get("ideas", [])
    ok(df["status"] == "succeeded" and ideas and all("verdict" in i for i in ideas),
       f"U2 discover → {len(ideas)} ranked ideas with verdicts")

    hist = c.get("/ideas", headers=h).json()
    ok(len(hist) >= 2, f"U9 history lists {len(hist)} ideas")
    versions = c.get(f"/ideas/{idea_id}/versions", headers=h).json()
    ok(len(versions) >= 2, f"U9 versions listed ({len(versions)})")
    cmp_ = c.get(f"/compare?a={hist[0]['id']}&b={idea_id}", headers=h)
    ok(cmp_.status_code == 200 and len(cmp_.json()["dimensions"]) == 6, "U9 compare on six dimensions")
    ok("gateway_requests_total" in c.get("/metrics").text, "metrics exposed")
    print("SMOKE TEST PASSED")


if __name__ == "__main__":
    main()
