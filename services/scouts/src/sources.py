"""Source connectors (M4). Each returns raw records {source, kind, external_id, payload}.

Connectors never touch the internet directly: every request is a call to M5 ``/fetch``.
A connector may stop early (rate limit, error) and return what it has — one failing source never
stops the others (see ``runner.collect``).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

log = logging.getLogger("scouts")


class M5Error(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"M5 {status}: {detail}")
        self.status = status


class M5:
    """Client for the Tool Layer. Retries 429 with back-off; anything else is raised to the connector."""

    def __init__(
        self, base_url: str, transport: httpx.AsyncBaseTransport | None = None, max_retries: int = 3, run_id: str | None = None
    ):
        self.base_url, self.transport, self.max_retries, self.run_id = base_url.rstrip("/"), transport, max_retries, run_id
        self.calls = 0
        self.injections = 0

    async def get(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        source: str = "",
        method: str = "GET",
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        payload = {"url": url, "params": params or {}, "source": source, "method": method, "run_id": self.run_id}
        if json_body is not None:
            payload["json"] = json_body
        for attempt in range(self.max_retries + 1):
            self.calls += 1
            async with httpx.AsyncClient(timeout=60, transport=self.transport) as c:
                r = await c.post(f"{self.base_url}/fetch", json=payload)
            if r.status_code == 429 and attempt < self.max_retries:
                await asyncio.sleep(min(30, 2**attempt))
                continue
            if r.status_code != 200:
                raise M5Error(r.status_code, r.text[:200])
            body = r.json()
            self.injections += body.get("sanitized", {}).get("removed", 0)
            if not body.get("ok"):
                raise M5Error(body.get("status", 502), f"upstream returned {body.get('status')}")
            return body.get("json") if body.get("json") is not None else body.get("text")
        raise M5Error(429, "rate limited")


@dataclass
class SourceResult:
    source: str
    records: list[dict[str, Any]] = field(default_factory=list)
    requests: int = 0
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


class Source(Protocol):
    name: str

    async def collect(self, m5: M5, cfg: dict[str, Any], query: str | None, limit: int) -> SourceResult: ...


def rec(source: str, kind: str, ext: Any, payload: dict[str, Any]) -> dict[str, Any]:
    return {"source": source, "kind": kind, "external_id": str(ext), "payload": payload}


class HackerNews:
    name = "hackernews"
    API = "https://hn.algolia.com/api/v1"

    async def collect(self, m5: M5, cfg: dict[str, Any], query: str | None, limit: int) -> SourceResult:
        res = SourceResult(self.name)
        plans: list[tuple[str, dict[str, Any]]] = []
        if query:
            plans += [("search", {"query": query, "tags": "story", "hitsPerPage": 50, "page": p}) for p in range(2)]
        else:
            plans += [
                ("search_by_date", {"tags": t, "hitsPerPage": 100, "page": p})
                for t in cfg.get("tags", [])
                for p in range(cfg.get("pages_per_tag", 1))
            ]
            plans += [
                ("search", {"query": q, "tags": "story", "hitsPerPage": 100, "page": p})
                for q in cfg.get("queries", [])
                for p in range(cfg.get("pages_per_query", 1))
            ]
        seen: set[str] = set()
        try:
            for endpoint, params in plans:
                data = await m5.get(f"{self.API}/{endpoint}", params, source=self.name)
                res.requests += 1
                for h in (data or {}).get("hits", []):
                    if h.get("objectID") in seen or not h.get("title"):
                        continue
                    seen.add(h["objectID"])
                    res.records.append(rec(self.name, "story", h["objectID"], h))
                if len(res.records) >= limit:
                    break
        except M5Error as e:
            res.error = str(e)
        res.records = res.records[:limit]
        return res


class GitHub:
    name = "github"
    API = "https://api.github.com"

    async def collect(self, m5: M5, cfg: dict[str, Any], query: str | None, limit: int) -> SourceResult:
        res = SourceResult(self.name)
        repo_q = [query] if query else cfg.get("repo_queries", [])
        issue_q = [query] if query else cfg.get("issue_queries", [])
        plans: list[tuple[str, str, int]] = []
        for q in repo_q:
            plans += [
                ("repositories", f"{q} in:name,description,topics {cfg.get('repo_qualifier', '')}".strip(), p + 1)
                for p in range(1 if query else cfg.get("repo_pages", 1))
            ]
        for q in issue_q:
            plans += [
                ("issues", f'"{q}" {cfg.get("issue_qualifier", "is:issue")}'.strip(), p + 1)
                for p in range(1 if query else cfg.get("issue_pages", 1))
            ]
        # targeted complaints: the most discussed issues of specific products (e.g. the top repos of each M7 niche)
        if not query:
            plans += [("issues", f"repo:{r} is:issue comments:>1", 1) for r in cfg.get("issue_repos", [])]
        seen: set[str] = set()
        try:
            for kind, q, page in plans:
                sort = "stars" if kind == "repositories" else "reactions"
                data = await m5.get(
                    f"{self.API}/search/{kind}", {"q": q, "sort": sort, "per_page": 100, "page": page}, source=self.name
                )
                res.requests += 1
                for item in (data or {}).get("items", []):
                    k = "repo" if kind == "repositories" else "issue"
                    if k == "issue" and "pull_request" in item:
                        continue
                    key = f"{k}:{item['id']}"
                    if key in seen:
                        continue
                    seen.add(key)
                    res.records.append(rec(self.name, k, item["id"], item))
                if len(res.records) >= limit:
                    break
        except M5Error as e:
            res.error = str(e)
        res.records = res.records[:limit]
        return res


class Reddit:
    name = "reddit"
    API = "https://oauth.reddit.com"

    async def collect(self, m5: M5, cfg: dict[str, Any], query: str | None, limit: int) -> SourceResult:
        res = SourceResult(self.name)
        try:
            if query:
                data = await m5.get(
                    f"{self.API}/search", {"q": query, "sort": "relevance", "limit": 100, "type": "link"}, source=self.name
                )
                res.requests += 1
                res.records += [
                    rec(self.name, "post", c["data"]["id"], c) for c in (data or {}).get("data", {}).get("children", [])
                ]
            else:
                for sub in cfg.get("subreddits", []):
                    after = None
                    for _ in range(cfg.get("pages", 1)):
                        params = {"limit": cfg.get("limit", 100), **({"after": after} if after else {})}
                        data = await m5.get(f"{self.API}/r/{sub}/{cfg.get('listing', 'new')}", params, source=self.name)
                        res.requests += 1
                        listing = (data or {}).get("data", {})
                        res.records += [
                            rec(self.name, "post", c["data"]["id"], c)
                            for c in listing.get("children", [])
                            if not c["data"].get("over_18") and not c["data"].get("stickied")
                        ]
                        after = listing.get("after")
                        if not after:
                            break
                    if len(res.records) >= limit:
                        break
        except M5Error as e:
            res.error = str(e)
        res.records = res.records[:limit]
        return res


PH_QUERY = """query($first:Int!,$after:String){ posts(order:NEWEST, first:$first, after:$after){ pageInfo{ endCursor hasNextPage }
 edges{ node{ id name tagline description url website votesCount createdAt topics(first:5){ edges{ node{ name } } } } } } }"""


class ProductHunt:
    name = "producthunt"
    API = "https://api.producthunt.com/v2/api/graphql"

    async def collect(self, m5: M5, cfg: dict[str, Any], query: str | None, limit: int) -> SourceResult:
        res = SourceResult(self.name)
        after = None
        try:
            for _ in range(cfg.get("pages", 1)):
                data = await m5.get(
                    self.API,
                    source=self.name,
                    method="POST",
                    json_body={"query": PH_QUERY, "variables": {"first": cfg.get("per_page", 20), "after": after}},
                )
                res.requests += 1
                posts = (data or {}).get("data", {}).get("posts", {})
                for e in posts.get("edges", []):
                    n = e["node"]
                    if query and query.lower() not in f"{n.get('name')} {n.get('tagline')}".lower():
                        continue
                    res.records.append(rec(self.name, "launch", n["id"], n))
                if not posts.get("pageInfo", {}).get("hasNextPage") or len(res.records) >= limit:
                    break
                after = posts["pageInfo"]["endCursor"]
        except M5Error as e:
            res.error = str(e)
        res.records = res.records[:limit]
        return res


SOURCES: dict[str, Source] = {s.name: s for s in (HackerNews(), GitHub(), Reddit(), ProductHunt())}
