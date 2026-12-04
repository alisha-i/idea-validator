"""Turn raw scout records into idea cards (M6i): one mapper per source, niche tagging, canonical URLs."""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import yaml


def _repo_root(levels: int) -> Path:
    """Repo root when running from a checkout; "/" inside the slim images, where the Dockerfile copies config,
    rubrics and prompts to /config, /rubrics and /prompts (/app/src/main.py has too few parents — Day 3b crash)."""
    parents = Path(__file__).resolve().parents
    return parents[levels] if len(parents) > levels else Path("/")


MIN_TEXT = 25  # characters of meaningful text below which a record is dropped as too thin


@dataclass
class CardDraft:
    source: str
    external_id: str
    kind: str
    name: str
    summary: str
    url: str
    text: str
    problem: str = ""
    customer: str = ""
    published_at: date | None = None
    signals: dict[str, Any] = field(default_factory=dict)
    niche_tags: list[str] = field(default_factory=list)
    canonical_url: str = ""
    stage: str = "unknown"

    @property
    def card_id(self) -> str:
        return "card_" + hashlib.sha1(self.canonical_url.encode()).hexdigest()[:12]

    @property
    def content_hash(self) -> str:
        return hashlib.sha1(f"{self.name}|{self.summary}|{self.text}".lower().encode()).hexdigest()


_WS = re.compile(r"\s+")
_TRACKING = re.compile(r"^(utm_|ref$|ref_|fbclid|gclid)")


def clean(s: str | None, n: int | None = None) -> str:
    s = _WS.sub(" ", (s or "")).strip()
    return s[:n] if n else s


def canonical_url(url: str) -> str:
    """Lower-case host, drop www, fragments, tracking params and trailing slashes; GitHub repo URLs reduced to owner/repo."""
    try:
        p = urlsplit(url.strip())
    except ValueError:
        return url
    host = (p.hostname or "").lower().removeprefix("www.")
    path = p.path.rstrip("/")
    if host == "github.com":
        parts = [x for x in path.split("/") if x]
        if len(parts) >= 2:
            path = "/" + "/".join(parts[:2]).lower()
    query = "&".join(q for q in p.query.split("&") if q and not _TRACKING.match(q.split("=")[0]))
    return urlunsplit(("https", host, path, query, ""))


def _date(v: Any) -> date | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, tz=UTC).date()
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).date()
    except ValueError:
        return None


@lru_cache(maxsize=1)
def taxonomy() -> dict[str, list[str]]:
    path = Path(os.environ.get("NICHES_CONFIG", _repo_root(3) / "config" / "niches.yaml"))
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8"))["niches"]


def tag_niches(text: str, extra: list[str] | None = None, max_tags: int = 3) -> list[str]:
    t = " " + re.sub(r"[^a-z0-9\- ]", " ", text.lower()) + " "
    scores = []
    for niche, words in taxonomy().items():
        hits = sum(t.count(f" {w} ") for w in words)
        hits += sum(2 for e in (extra or []) if e.lower() in words or e.lower() == niche)
        if hits:
            scores.append((hits, niche))
    scores.sort(key=lambda x: (-x[0], x[1]))
    return [n for _, n in scores[:max_tags]]


# --------------------------------------------------------------------------- per-source mappers
def from_hackernews(kind: str, p: dict[str, Any]) -> CardDraft | None:
    title = clean(p.get("title"))
    if not title:
        return None
    body = clean(p.get("story_text") or p.get("text") or "")
    is_show = title.lower().startswith("show hn")
    name = re.sub(r"^(show|ask|launch) hn\s*[:\-–]\s*", "", title, flags=re.I)
    hn_url = f"https://news.ycombinator.com/item?id={p.get('objectID') or p.get('id')}"
    url = p.get("url") or hn_url
    summary = name.split(" – ")[-1] if " – " in name else name
    return CardDraft(
        source="hackernews",
        external_id=str(p.get("objectID") or p.get("id")),
        kind=kind,
        name=clean(name.split(" – ")[0], 200),
        summary=clean(summary, 400),
        url=url,
        text=clean(f"{title}. {body}", 6000),
        problem=body[:400] if not is_show else "",
        published_at=_date(p.get("created_at_i") or p.get("time") or p.get("created_at")),
        signals={
            "points": p.get("points") or p.get("score") or 0,
            "comments": p.get("num_comments") or p.get("descendants") or 0,
            "hn_url": hn_url,
            "show_hn": is_show,
        },
        stage="launched" if is_show else "unknown",
    )


def from_github(kind: str, p: dict[str, Any]) -> CardDraft | None:
    if kind == "repo":
        desc = clean(p.get("description"))
        if not desc:
            return None
        topics = p.get("topics") or []
        return CardDraft(
            source="github",
            external_id=str(p["id"]),
            kind="repo",
            name=clean(p.get("name"), 200),
            summary=clean(desc, 400),
            url=p.get("html_url", ""),
            text=clean(f"{p.get('name')}: {desc}. Topics: {', '.join(topics)}", 6000),
            published_at=_date(p.get("created_at")),
            niche_tags=[],
            signals={
                "stars": p.get("stargazers_count", 0),
                "forks": p.get("forks_count", 0),
                "topics": topics,
                "open_issues": p.get("open_issues_count", 0),
                "pushed_at": p.get("pushed_at"),
            },
            stage="launched",
        )
    # issue → a user complaint / feature request about a product (strong demand & gap evidence)
    title = clean(p.get("title"))
    body = clean(re.sub(r"```.*?```", " ", p.get("body") or "", flags=re.S), 1500)
    repo_url = p.get("repository_url", "").replace("api.github.com/repos", "github.com")
    repo = "/".join(repo_url.rstrip("/").split("/")[-2:]) if repo_url else ""
    if not title:
        return None
    return CardDraft(
        source="github",
        external_id=str(p["id"]),
        kind="issue",
        name=clean(f"{repo}: {title}", 200),
        summary=clean(title, 400),
        url=p.get("html_url", ""),
        text=clean(f"{title}. {body}", 6000),
        problem=clean(title, 400),
        published_at=_date(p.get("created_at")),
        signals={
            "reactions": (p.get("reactions") or {}).get("total_count", 0),
            "comments": p.get("comments", 0),
            "repo": repo,
            "labels": [lbl.get("name") for lbl in p.get("labels", []) if isinstance(lbl, dict)],
        },
    )


def from_reddit(kind: str, p: dict[str, Any]) -> CardDraft | None:
    d = p.get("data", p)
    title = clean(d.get("title"))
    if not title:
        return None
    body = clean(d.get("selftext"), 3000)
    permalink = "https://www.reddit.com" + d.get("permalink", "")
    ext = d.get("url_overridden_by_dest") or d.get("url") or permalink
    url = ext if ext and "reddit.com" not in ext else permalink
    return CardDraft(
        source="reddit",
        external_id=str(d.get("id")),
        kind="post",
        name=clean(title, 200),
        summary=clean(body[:300] or title, 400),
        url=url,
        text=clean(f"{title}. {body}", 6000),
        problem=clean(title, 400) if "?" in title or not body else "",
        published_at=_date(d.get("created_utc")),
        signals={
            "score": d.get("score", 0),
            "comments": d.get("num_comments", 0),
            "subreddit": d.get("subreddit"),
            "permalink": permalink,
        },
    )


def from_producthunt(kind: str, p: dict[str, Any]) -> CardDraft | None:
    name, tagline = clean(p.get("name")), clean(p.get("tagline"))
    if not name:
        return None
    topics = [e["node"]["name"] for e in (p.get("topics") or {}).get("edges", []) if e.get("node")]
    return CardDraft(
        source="producthunt",
        external_id=str(p.get("id")),
        kind="launch",
        name=name,
        summary=tagline,
        url=p.get("website") or p.get("url", ""),
        text=clean(f"{name}: {tagline}. {p.get('description') or ''}", 6000),
        published_at=_date(p.get("createdAt")),
        signals={"votes": p.get("votesCount", 0), "topics": topics, "ph_url": p.get("url")},
        stage="launched",
    )


MAPPERS = {"hackernews": from_hackernews, "github": from_github, "reddit": from_reddit, "producthunt": from_producthunt}


def normalize(source: str, kind: str, payload: dict[str, Any]) -> CardDraft | None:
    mapper = MAPPERS.get(source)
    draft = mapper(kind, payload) if mapper else None
    if draft is None or len(draft.text) < MIN_TEXT or not draft.url:
        return None
    draft.canonical_url = canonical_url(draft.url)
    extra = list(draft.signals.get("topics") or [])
    draft.niche_tags = tag_niches(f"{draft.name} {draft.summary} {draft.text}", extra)
    return draft
