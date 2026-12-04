"""scripts/replay.py: re-executes recorded verdict requests and flags any difference."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import httpx

spec = importlib.util.spec_from_file_location("replay", Path(__file__).resolve().parents[3] / "scripts" / "replay.py")
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)

RECORDS = [
    {"step_id": 1, "kind": "tool_call", "agent": "retriever", "tool": "search_kb"},
    {
        "step_id": 9,
        "kind": "decision",
        "agent": "verdict_engine",
        "tool": "verdict_request",
        "input": {"idea_id": "i", "scores": []},
        "output": {"verdict": "PIVOT", "score": 61.25, "stability": "STABLE"},
    },
]


def client(answer: dict) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=answer)))


def test_identical_replay_matches() -> None:
    n, problems = replay.replay(RECORDS, "http://verdict", client({"verdict": "PIVOT", "score": 61.25, "stability": "STABLE"}))
    assert n == 1 and problems == []


def test_a_changed_engine_is_caught() -> None:
    n, problems = replay.replay(RECORDS, "http://verdict", client({"verdict": "GO", "score": 70.1, "stability": "STABLE"}))
    assert n == 1 and any("verdict" in p for p in problems) and any("score" in p for p in problems)


def test_timeline_lists_every_step() -> None:
    assert len(replay.timeline(RECORDS)) == 2
