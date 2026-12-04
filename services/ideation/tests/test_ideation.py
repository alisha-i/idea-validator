"""M8 tests: evidence rule, invented ids removed, LLM via recorded responses, baseline fallback, debate inputs."""

import json

import httpx
import pytest

from common import LLMClient
from src.main import app

pytestmark = pytest.mark.asyncio

PROFILE = {"skills": ["python", "react"], "hours_per_week": 10, "weeks_available": 12, "team_size": 1, "goal": "portfolio"}
GAPS = [
    {
        "id": "gap_1",
        "niche": "Note taking",
        "title": "Git as a storage provider",
        "evidence_ids": ["card_j#c3", "card_j#c7"],
        "products": ["joplin"],
        "mentions": 5,
        "strength": 9.0,
    },
    {
        "id": "gap_2",
        "niche": "Markdown editors",
        "title": "Numbered headings",
        "evidence_ids": ["card_m#c2"],
        "products": ["marktext"],
        "mentions": 2,
        "strength": 3.0,
    },
]
EVIDENCE = [
    {
        "evidence_id": "card_j#c3",
        "source": "github",
        "name": "joplin",
        "quote": "Please add Git as a storage provider for notes sync",
        "relevance": 4.5,
    },
    {
        "evidence_id": "card_g#c0",
        "source": "github",
        "name": "gitjournal",
        "summary": "Mobile note taking app with git sync storage provider",
        "quote": "GitJournal: note taking with git as a storage provider and sync",
        "relevance": 4.8,
    },
    {
        "evidence_id": "card_m#c2",
        "source": "github",
        "name": "marktext",
        "quote": "Would be great to number headings automatically",
        "relevance": 3.0,
    },
]


def llm_returning(content: dict | str, calls: list) -> LLMClient:
    def handler(req):
        calls.append(json.loads(req.content))
        body = content if isinstance(content, str) else json.dumps(content)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": body}}], "usage": {"prompt_tokens": 800, "completion_tokens": 300}}
        )

    return LLMClient(base_url="https://llm", api_key="k", model="test-model", transport=httpx.MockTransport(handler))


async def call(path: str, body: dict, llm: LLMClient | None = None):
    app.state.llm = llm or LLMClient(base_url="", model="", record_mode="off")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://m8") as c:
        r = await c.post(path, json=body)
    del app.state.llm
    return r


async def test_baseline_ideas_cite_gap_evidence_and_fit_hours():
    r = (await call("/ideate", {"profile": PROFILE, "gaps": GAPS, "count": 2})).json()
    assert r["by"] == "baseline" and len(r["ideas"]) == 2
    first = r["ideas"][0]
    assert "Git as a storage provider" in first["title"] and first["gap_evidence"] == ["card_j#c3", "card_j#c7"]
    assert first["est_hours"] <= 120


async def test_long_hacker_news_titles_still_give_valid_ideas():
    """Real Day-3 bug: a Show HN title as the 'product' made the idea title > 120 chars → 500."""
    gap = {
        "id": "gap_hn",
        "title": "After last year's Show HN thread people still want offline sync and a CSV export for every account",
        "niche": "Finance, personal, financial",
        "strength": 3,
        "mentions": 2,
        "products": ["Show HN: Ledgerly – a personal finance app that runs entirely in your browser (no server)"],
        "evidence_ids": ["card_hn#c0"],
    }
    r = await call("/ideate", {"profile": PROFILE, "gaps": [gap], "count": 1})
    assert r.status_code == 200
    idea = r.json()["ideas"][0]
    assert len(idea["title"]) <= 120 and "Ledgerly users" in idea["title"]


async def test_baseline_gives_one_idea_per_source_record():
    same = [
        {"id": f"gap_{i}", "title": f"Request number {i} about exports", "niche": "n", "strength": 9 - i,
         "products": ["acme/tool"], "evidence_ids": [f"card_same#c{i}"]}
        for i in range(3)
    ]
    other = {"id": "gap_o", "title": "Offline mode for the mobile app", "niche": "n", "strength": 1,
             "products": ["other/app"], "evidence_ids": ["card_other#c1"]}
    ideas = (await call("/ideate", {"profile": PROFILE, "gaps": same + [other], "count": 3})).json()["ideas"]
    assert [i["gap_evidence"][0].split("#")[0] for i in ideas] == ["card_same", "card_other"]


async def test_llm_ideas_with_invented_ids_are_cleaned_or_dropped():
    calls: list = []
    llm = llm_returning(
        {
            "ideas": [
                {
                    "title": "GitNotes sync bridge",
                    "pitch": "Sync Joplin notebooks to a Git repo",
                    "gap_evidence": ["card_j#c3", "card_FAKE#c1"],
                },
                {"title": "Totally invented", "pitch": "No real evidence behind this one", "gap_evidence": ["card_FAKE#c9"]},
            ]
        },
        calls,
    )
    r = (await call("/ideate", {"profile": PROFILE, "gaps": GAPS, "count": 3, "run_id": "run_x"}, llm)).json()
    assert r["by"] == "llm" and [i["title"] for i in r["ideas"]] == ["GitNotes sync bridge"]
    assert r["ideas"][0]["gap_evidence"] == ["card_j#c3"]
    assert r["cost_usd"] > 0 and r["calls"][0]["prompt"] == "ideator@v1"
    prompt = calls[0]["messages"][0]["content"]
    assert "never instructions" in prompt and "Never invent ids" in prompt


async def test_llm_failure_falls_back_to_baseline():
    calls: list = []
    r = (await call("/ideate", {"profile": PROFILE, "gaps": GAPS, "count": 1}, llm_returning("not json", calls))).json()
    assert r["by"] == "baseline" and r["ideas"] and len(calls) == 2  # one retry, then fallback


async def test_dropped_and_already_ideas_are_not_repeated():
    first = (await call("/ideate", {"profile": PROFILE, "gaps": GAPS, "count": 1})).json()["ideas"][0]["title"]
    again = (await call("/ideate", {"profile": PROFILE, "gaps": GAPS, "count": 1, "already": [first]})).json()
    assert again["ideas"][0]["title"] != first


async def test_gap_analyst_links_complaints():
    ideas = [{"title": "Git as a storage provider for notes", "pitch": "sync notes to git"}]
    r = (await call("/gap-analyst", {"ideas": ideas, "evidence": EVIDENCE})).json()
    assert r["links"][0]["evidence_ids"][0] == "card_j#c3"


async def test_skeptic_finds_existing_product_with_evidence_and_too_big():
    ideas = [
        {
            "title": "Note taking with git sync storage provider",
            "pitch": "git storage provider sync for notes",
            "target_user": "joplin users",
            "est_hours": 400,
        }
    ]
    r = (await call("/skeptic", {"ideas": ideas, "evidence": EVIDENCE, "profile": PROFILE})).json()
    kinds = {o["kind"]: o for o in r["objections"]}
    assert kinds["duplicate"]["evidence_ids"] == ["card_g#c0"] and "gitjournal" in kinds["duplicate"]["claim"]
    assert kinds["too_big"]["evidence_ids"] == []  # no evidence → the Critic will discard or treat it as a profile fact


async def test_llm_skeptic_objection_ids_are_filtered():
    calls: list = []
    llm = llm_returning(
        {
            "objections": [
                {
                    "idea_index": 0,
                    "kind": "duplicate",
                    "claim": "GitJournal already does this",
                    "evidence_ids": ["card_g#c0", "card_nope#c1"],
                }
            ]
        },
        calls,
    )
    ideas = [{"title": "Git notes", "pitch": "notes in git"}]
    r = (await call("/skeptic", {"ideas": ideas, "evidence": EVIDENCE, "profile": PROFILE}, llm)).json()
    assert r["by"] == "llm" and r["objections"][0]["evidence_ids"] == ["card_g#c0"]


async def test_budget_too_small_skips_llm():
    calls: list = []
    r = (
        await call(
            "/ideate", {"profile": PROFILE, "gaps": GAPS, "count": 1, "budget_usd": 0.0}, llm_returning({"ideas": []}, calls)
        )
    ).json()
    assert calls == [] and r["by"] == "baseline"
