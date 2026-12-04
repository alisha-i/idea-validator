"""Scouts tests: every request goes through M5, failures are isolated per source, records reach the KB."""

import json

import httpx
import pytest
from kbcore.testing import GH_ISSUE, GH_REPO, HN_ASK, HN_SHOW, PH, REDDIT

from src.main import app
from src.runner import scout

pytestmark = pytest.mark.asyncio


class Net:
    """Fake M5 + fake KB on one transport. Upstream answers are wrapped exactly like M5 /fetch returns them."""

    def __init__(self, fail: set[str] | None = None, rate_limit_once: bool = False):
        self.fail = fail or set()
        self.rate_limit_once = rate_limit_once
        self.m5_calls: list[dict] = []
        self.kb_batches: list[dict] = []

    def upstream(self, url: str, body: dict) -> tuple[int, dict]:
        if "algolia" in url:
            return 200, {"hits": [HN_SHOW["payload"], HN_ASK["payload"]]}
        if "api.github.com/search/repositories" in url:
            return 200, {"items": [GH_REPO["payload"]]}
        if "api.github.com/search/issues" in url:
            return 200, {"items": [GH_ISSUE["payload"], {**GH_ISSUE["payload"], "id": 5, "pull_request": {}}]}
        if "oauth.reddit.com" in url:
            return 200, {"data": {"children": [REDDIT["payload"]], "after": None}}
        if "producthunt" in url:
            return 200, {"data": {"posts": {"edges": [{"node": PH["payload"]}], "pageInfo": {"hasNextPage": False}}}}
        return 404, {}

    def handler(self, req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content or b"{}")
        if req.url.host == "tools":
            self.m5_calls.append(body)
            if self.rate_limit_once:
                self.rate_limit_once = False
                return httpx.Response(429, json={"detail": "rate limited"})
            if any(f in body["url"] for f in self.fail):
                return httpx.Response(502, json={"detail": "upstream error"})
            status, js = self.upstream(body["url"], body)
            return httpx.Response(
                200,
                json={
                    "ok": status == 200,
                    "status": status,
                    "json": js,
                    "sanitized": {"removed": 1 if "algolia" in body["url"] else 0},
                },
            )
        if req.url.host == "kb":
            self.kb_batches.append(body)
            return httpx.Response(
                200,
                json={
                    "stored": len(body["records"]),
                    "ingest": {"added": len(body["records"]), "merged": 0} if body["ingest_now"] else {},
                },
            )
        return httpx.Response(404)


async def run(net: Net, **kw):
    return await scout(
        kw.pop("sources", ["hackernews", "github", "reddit", "producthunt"]),
        kw.pop("query", None),
        kw.pop("limit", 50),
        kw.pop("ingest_now", False),
        "http://tools",
        "http://kb",
        transport=httpx.MockTransport(net.handler),
        **kw,
    )


async def test_all_sources_collect_through_m5_and_deliver_to_kb():
    net = Net()
    out = await run(net)
    assert all(s["ok"] for s in out["sources"].values())
    assert out["sources"]["github"]["records"] == 2  # repo + issue; the pull request is skipped
    assert out["records"] == sum(s["records"] for s in out["sources"].values()) and out["kb"]["stored"] == out["records"]
    assert all(c["url"].startswith("https://") for c in net.m5_calls)  # every call went to M5's /fetch
    assert out["injections_removed"] > 0


async def test_one_failing_source_does_not_stop_the_others():
    net = Net(fail={"oauth.reddit.com"})
    out = await run(net)
    assert out["sources"]["reddit"]["ok"] is False and "502" in out["sources"]["reddit"]["error"]
    assert out["sources"]["hackernews"]["ok"] and out["sources"]["github"]["ok"]
    assert out["kb"]["stored"] > 0


async def test_rate_limit_is_retried():
    net = Net(rate_limit_once=True)
    out = await run(net, sources=["hackernews"], query="study planner")
    assert out["sources"]["hackernews"]["ok"] and len(net.m5_calls) >= 3


async def test_on_demand_query_and_ingest_now():
    net = Net()
    out = await run(net, sources=["github"], query="study planner", ingest_now=True)
    q = net.m5_calls[0]["params"]["q"]
    assert q.startswith("study planner")
    assert net.kb_batches[0]["ingest_now"] is True and out["kb"]["ingest"]["added"] == 2


async def test_producthunt_uses_graphql_post():
    net = Net()
    await run(net, sources=["producthunt"])
    assert net.m5_calls[0]["method"] == "POST" and "posts" in net.m5_calls[0]["json"]["query"]


async def test_http_api_and_unknown_source():
    net = Net()
    app.state.transport = httpx.MockTransport(net.handler)
    import src.main as m

    m.M5_URL, m.KB_URL = "http://tools", "http://kb"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://s") as c:
        r = await c.post("/scout", json={"query": "planner", "sources": ["hackernews"], "limit": 5})
        assert r.status_code == 200 and r.json()["records"] == 2
        assert (await c.post("/scout", json={"sources": ["twitter"]})).status_code == 422
        assert "scouts_records_total" in (await c.get("/metrics")).text
    del app.state.transport


async def test_targeted_issue_collection_for_given_repos(monkeypatch):
    import src.runner as runner

    monkeypatch.setattr(runner, "scouts_config", lambda: {"github": {"repo_queries": [], "issue_queries": [],
                                                                     "issue_repos": ["acme/syllabix", "devco/standup-bot"]}})
    net = Net()
    out = await run(net, sources=["github"])
    qs = [c["params"]["q"] for c in net.m5_calls]
    assert qs == ["repo:acme/syllabix is:issue comments:>1", "repo:devco/standup-bot is:issue comments:>1"]
    assert out["sources"]["github"]["ok"]
