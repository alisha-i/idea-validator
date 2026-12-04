"""M7 Niche & Trend Analyst.

1. **Cluster** card embeddings (cosine k-means, k-means++ init, fixed seed → repeatable) into niches.
2. **Name** each niche from its most distinctive words (class-based TF-IDF); an LLM may turn them into a nicer name.
3. **Time series** per month: launches (new products) and mentions (issues, HN/Reddit posts) from each evidence segment's date.
4. **Status**: rising (activity in the last 6 months ≥ 25 % above the 6 months before), saturated (large niche, many mature
   products, not growing), otherwise flat.
5. **Gaps**: complaint / feature-request chunks grouped by shared words; each gap keeps the chunk ids as evidence.
Everything is written to ``niches``, ``niche_stats``, ``gaps`` and ``cards.niche_id`` in one transaction.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import asyncpg
import numpy as np
from kbcore.ingest import chunk_kinds

WORD = re.compile(r"[a-z][a-z0-9+#]{2,}")
STOP = set(
    """the and for with that this from your you are can our not has have but all any its into one more what when
which will about also just like than then them they their there these those using use used app apps tool tools
simple easy open source free based built make made new get via way all-in-one self-hosted github project projects
platform web based support supports feature features please add would great could should issue bug version
need needs want don't doesn't it's i'm i've etc yet very really still other only some""".split()
)
COMPLAINT = re.compile(
    r"\b(slow|annoying|hate|wish|missing|no way|can't|cannot|frustrat|pain|broken|expensive|"
    r"hard to|struggl|manual|tedious|lack|would be (great|nice)|please add|feature request|"
    r"support for|doesn't work|does not work|not working|crash|confusing)",
    re.I,
)
# repository chores are not product needs ("Link broken in readme.md", "typo in docs", "bump lodash")
CHORE = re.compile(
    r"\b(readme|typo|broken link|link (is )?broken|dead link|documentation|docs?|changelog|license|dependabot|"
    r"bump(ed|s)? |deprecat|ci (fails|failing|is red)|unit tests?|lint)\b",
    re.I,
)
LAUNCH_KINDS = {"repo", "launch"}
MENTION_KINDS = {"issue", "story", "post"}


@dataclass
class CardRow:
    id: str
    name: str
    summary: str
    published: date | None
    signals: dict[str, Any]
    vec: np.ndarray


@dataclass
class Niche:
    id: str
    terms: list[str]
    name: str
    description: str
    card_ids: list[str]
    centroid: np.ndarray
    months: dict[str, tuple[int, int]] = field(default_factory=dict)
    growth: float = 0.0
    slope: float = 0.0
    competition: float = 0.0
    status: str = "flat"
    named_by: str = "terms"


# --------------------------------------------------------------------------- clustering
def choose_k(n: int) -> int:
    return max(2, min(30, round(math.sqrt(n / 4)))) if n >= 8 else max(1, n // 3)


def kmeans(x: np.ndarray, k: int, iters: int = 50, seed: int = 7) -> tuple[np.ndarray, np.ndarray]:
    """Spherical k-means on L2-normalised rows. Deterministic for a given seed."""
    rng = np.random.default_rng(seed)
    n = len(x)
    k = min(k, n)
    centers = [x[rng.integers(n)]]
    for _ in range(1, k):  # k-means++ seeding
        sims = np.max(x @ np.array(centers).T, axis=1)
        d2 = np.clip(1 - sims, 1e-9, None) ** 2
        centers.append(x[rng.choice(n, p=d2 / d2.sum())])
    c = np.array(centers)
    labels = np.zeros(n, dtype=int)
    for _ in range(iters):
        new = np.argmax(x @ c.T, axis=1)
        if np.array_equal(new, labels) and _ > 0:
            break
        labels = new
        for j in range(k):
            members = x[labels == j]
            if len(members):
                v = members.mean(axis=0)
                c[j] = v / (np.linalg.norm(v) or 1)
    return labels, c


def tokens(text: str) -> list[str]:
    return [w for w in WORD.findall(text.lower()) if w not in STOP]


def distinctive_terms(docs_by_cluster: dict[int, list[str]], top: int = 8) -> dict[int, list[str]]:
    """Class-based TF-IDF: words frequent in this cluster and rare in the others."""
    tf: dict[int, Counter[str]] = {}
    for c, docs in docs_by_cluster.items():
        counts: Counter[str] = Counter()
        for d in docs:
            name, _, rest = d.partition("\n")
            counts.update(set(tokens(rest)))
            counts.update({w: 2 for w in set(tokens(name))})  # a word in the product NAME counts double
        tf[c] = counts
    df: Counter[str] = Counter()
    for counts in tf.values():
        df.update({w for w, n in counts.items() if n >= 2})
    n_clusters = len(tf)
    out = {}
    for c, counts in tf.items():
        size = max(len(docs_by_cluster[c]), 1)
        scored = sorted(((n / size) * math.log(1 + n_clusters / (1 + df[w])), w) for w, n in counts.items() if n >= 2)
        out[c] = [w for _, w in reversed(scored[-top:])]
    return out


# --------------------------------------------------------------------------- trends
def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def last_months(ref: date, n: int) -> list[str]:
    y, m = ref.year, ref.month
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(out))


def trend(months: dict[str, tuple[int, int]], ref: date) -> tuple[float, float]:
    """(growth, normalised slope) over the last 12 months of launches + mentions."""
    keys = last_months(ref, 12)
    series = np.array([sum(months.get(k, (0, 0))) for k in keys], dtype=float)
    recent, earlier = series[6:].sum(), series[:6].sum()
    growth = (recent - earlier) / max(earlier, 1.0)
    mean = series.mean() or 1.0
    slope = float(np.polyfit(np.arange(12), series, 1)[0] / mean) if series.any() else 0.0
    return round(float(growth), 3), round(slope, 4)


def classify(size: int, growth: float, recent_activity: int, competition: float, size_p75: float) -> str:
    if growth >= 0.25 and recent_activity >= 3:
        return "rising"
    if size >= size_p75 and competition >= 0.3 and growth < 0.25:
        return "saturated"
    return "flat"


def maturity(signals: dict[str, Any]) -> bool:
    return (signals.get("stars") or 0) >= 500 or (signals.get("points") or 0) >= 150 or (signals.get("votes") or 0) >= 300


# --------------------------------------------------------------------------- gaps
def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3 and not w.endswith("ss"):
            return w[: -len(suf)]
    return w


BOILERPLATE = re.compile(
    r"(preflight checklist|i have searched|existing issues|steps to reproduce|expected behaviou?r|"
    r"actual behaviou?r|describe the bug|is your feature request related|additional context|"
    r"environment|version:|os:|\[x\]|\[ \]|please describe|👍|upvote|this issue consolidates|"
    r"\bupdate:|we're excited|thanks for|thank you)",
    re.I,
)
_MD = re.compile(r"(`{1,3}[^`]*`{1,3}|!?\[([^\]]*)\]\([^)]*\)|^#+\s*|[*_>#|]+)", re.M)


TEMPLATE_PREFIX = re.compile(
    r"^(describe (your|the) (feature request|solution you'?d like|the problem)|"
    r"feature request|is your feature request related to a problem\??( please describe)?|"
    r"what problem does this solve|summary|description|problem|request)\s*[:.\-]?\s*",
    re.I,
)


def clean_sentence(text: str) -> str:
    t = _MD.sub(lambda m: m.group(2) or " ", text)
    t = re.sub(r"^(\[[^\]]{1,30}\]\s*)+", "", re.sub(r"\s+", " ", t).strip())  # "[Feature request] …", "[wsl2] …"
    t = TEMPLATE_PREFIX.sub("", t)
    t = re.sub(r"^(hello|hi|hey|dear \w+)( (team|all|there|everyone|guys|folks))?[,!.]?\s+", "", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" -:.")
    return t


def gap_title(chunks: list[dict[str, Any]]) -> str:
    """The clearest sentence of the group: no template boilerplate, not too long, not too short."""
    candidates = []
    for ch in chunks:
        for sent in re.split(r"(?<=[.!?])\s+", ch["text"])[:3]:
            s = clean_sentence(sent)
            if 15 <= len(s) <= 140 and not BOILERPLATE.search(s):
                candidates.append(s)
    if not candidates:
        return clean_sentence(chunks[0]["text"])[:120]
    return min(candidates, key=lambda s: (not COMPLAINT.search(s), abs(len(s) - 70)))


def gap_tokens(text: str) -> set[str]:
    """Complaints about the same thing use different word forms ("exporting", "export") → light stemming here."""
    return {_stem(w) for w in tokens(text)}


def group_complaints(chunks: list[dict[str, Any]], max_gaps: int = 5) -> list[dict[str, Any]]:
    """Greedy grouping of complaints by shared words; strongest groups first.
    One record counts once: a long issue split into many chunks is ONE complaint (its first complaint chunk), while
    two different issues merged into the same product card are two complaints."""
    first_per_card: dict[str, dict[str, Any]] = {}
    for ch in sorted(chunks, key=lambda c: (c["chunk_id"].split("#")[0], int(c["chunk_id"].split("#c")[1]))):
        first_per_card.setdefault(ch.get("unit") or ch["chunk_id"].split("#")[0], ch)
    groups: list[dict[str, Any]] = []
    for ch in sorted(first_per_card.values(), key=lambda c: -c["weight"]):
        toks = gap_tokens(ch["text"])
        if not toks:
            continue
        best, best_j = None, 0.0
        for g in groups:
            j = len(toks & g["tokens"]) / len(toks | g["tokens"])
            if j > best_j:
                best, best_j = g, j
        if best is not None and best_j >= 0.18:
            best["chunks"].append(ch)
            best["tokens"] |= toks
        else:
            groups.append({"chunks": [ch], "tokens": toks})
    out = []
    for g in groups:
        title = gap_title(g["chunks"])
        weight = sum(c["weight"] for c in g["chunks"])
        out.append(
            {
                "title": title,
                "evidence_ids": [c["chunk_id"] for c in g["chunks"]][:8],
                "mentions": len(g["chunks"]),
                "products": sorted({c["name"] for c in g["chunks"] if c["name"]})[:5],
                "strength": round(len(g["chunks"]) * (1 + math.log1p(weight)), 3),
            }
        )
    out.sort(key=lambda g: -g["strength"])
    return out[:max_gaps]


# --------------------------------------------------------------------------- pipeline
async def load_cards(pool: asyncpg.Pool) -> tuple[list[CardRow], dict[str, list[dict[str, Any]]]]:
    async with pool.acquire() as c:
        rows = await c.fetch(
            """SELECT k.id, k.name, k.summary, k.published_at, k.signals, ch.embedding
               FROM cards k JOIN chunks ch ON ch.card_id = k.id AND ch.idx = 0"""
        )
    cards, segments = [], {}
    for r in rows:
        sig = json.loads(r["signals"]) if isinstance(r["signals"], str) else dict(r["signals"])
        segments[r["id"]] = sig.pop("segments", [])
        cards.append(CardRow(r["id"], r["name"], r["summary"], r["published_at"], sig, np.asarray(r["embedding"], dtype=float)))
    return cards, segments


async def complaint_chunks(pool: asyncpg.Pool, segments: dict[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    """Complaint text = chunks that come from a MENTION (issue, HN story, Reddit post) and read like a complaint;
    a product's own description is never counted as a complaint about it."""
    kinds = {cid: chunk_kinds(segs) for cid, segs in segments.items()}
    async with pool.acquire() as c:
        rows = await c.fetch(
            """SELECT ch.chunk_id, ch.card_id, ch.idx, ch.text, k.name, k.signals->'reactions' AS r,
                      COALESCE(k.signals->>'show_hn', 'false') = 'true' AS show_hn,
                      k.signals->'comments' AS cm
               FROM chunks ch JOIN cards k ON k.id = ch.card_id WHERE ch.idx > 0"""
        )
    by_card: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        ks = kinds.get(r["card_id"], [])
        kind, seg = ks[r["idx"]] if r["idx"] < len(ks) else ("", -1)
        if kind in MENTION_KINDS and COMPLAINT.search(r["text"]) and not CHORE.search(r["text"]):
            w = int(json.loads(r["r"]) if r["r"] else 0) + int(json.loads(r["cm"]) if r["cm"] else 0)
            by_card[r["card_id"]].append(
                {
                    "chunk_id": r["chunk_id"],
                    "text": r["text"],
                    # an issue names its repo ("owner/repo: title"); a discussion title ("Rust, Zig, or C?") is not
                    # a product name → no product for that complaint
                    "name": r["name"] if (kind == "issue" or r["show_hn"] or any(k in LAUNCH_KINDS for k, _ in ks)) else "",
                    "weight": w,
                    "unit": f"{r['card_id']}/{seg}",
                }
            )
    return by_card


ATTACH_MIN_SIM = 0.35  # an issue-only card joins a niche only if it is this close to the niche centre


_BUILT = re.compile(r"^\s*(i|we)('ve)? (built|made|launched|created|shipped)\b", re.I)


def is_product(segs: list[dict[str, Any]], card: CardRow | None = None) -> bool:
    """Only cards that describe a product are clustered: a repo, a Product Hunt launch, a Show HN post or a
    "I built …" Reddit post. Issues and ordinary HN / Reddit discussions are evidence, not products
    (Day 3 with real HN data: discussion threads such as "Rust, Zig, or C?" were being treated as products)."""
    if not segs:
        return True
    if any(s.get("kind") in LAUNCH_KINDS for s in segs):
        return True
    if card is not None and card.signals.get("show_hn"):
        return True
    return any(s.get("kind") == "post" and _BUILT.search(s.get("text", "")) for s in segs)


def build_niches(
    cards: list[CardRow], segments: dict[str, list[dict[str, Any]]], k: int | None = None, ref: date | None = None
) -> list[Niche]:
    """Cluster PRODUCT cards; attach issue-only cards (complaints about unrelated big projects are common in issue
    search results) to the nearest niche only when they are clearly similar — otherwise they stay unassigned."""
    if not cards:
        return []
    products = [c for c in cards if is_product(segments.get(c.id, []), c)]
    loose = [c for c in cards if not is_product(segments.get(c.id, []), c)]
    if len(products) < 2:
        products, loose = cards, []

    def norm(rows: list[CardRow]) -> np.ndarray:
        m = np.array([c.vec for c in rows])
        return m / np.clip(np.linalg.norm(m, axis=1, keepdims=True), 1e-9, None)

    labels, centers = kmeans(norm(products), k or choose_k(len(products)))
    docs: dict[int, list[str]] = defaultdict(list)
    members: dict[int, list[CardRow]] = defaultdict(list)
    for c, lab in zip(products, labels, strict=True):
        docs[int(lab)].append(f"{c.name}\n{c.summary}")
        members[int(lab)].append(c)
    if loose:
        sims = norm(loose) @ centers.T
        for c, row in zip(loose, sims, strict=True):
            j = int(np.argmax(row))
            if row[j] >= ATTACH_MIN_SIM:
                members[j].append(c)
    terms = distinctive_terms(docs)
    ref = ref or max((c.published for c in cards if c.published), default=date.today())
    niches: list[Niche] = []
    for lab, ms in members.items():
        months: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for c in ms:
            for s in segments.get(c.id, []):
                d = s.get("date")
                if not d:
                    continue
                key = d[:7]
                if s.get("kind") in LAUNCH_KINDS:
                    months[key][0] += 1
                elif s.get("kind") in MENTION_KINDS:
                    months[key][1] += 1
        tl = []
        for w in terms.get(lab) or ["misc"]:
            if all(_stem(w) != _stem(x) for x in tl):  # "flashcards" and "flashcard" → one word
                tl.append(w)
        nid = "niche_" + hashlib.sha1(" ".join(sorted(tl[:3])).encode()).hexdigest()[:8]
        name = ", ".join(tl[:3]).capitalize()
        n = Niche(
            id=nid,
            terms=tl,
            name=name,
            description=f"Products about {', '.join(tl[:5])}",
            card_ids=[c.id for c in ms],
            centroid=centers[lab],
            months={k: (v[0], v[1]) for k, v in months.items()},
        )
        n.growth, n.slope = trend(n.months, ref)
        n.competition = round(sum(maturity(c.signals) for c in ms) / len(ms), 3)
        niches.append(n)
    sizes = sorted(len(n.card_ids) for n in niches)
    p75 = sizes[int(0.75 * (len(sizes) - 1))] if sizes else 0
    for n in niches:
        recent = sum(sum(n.months.get(k, (0, 0))) for k in last_months(ref, 6))
        n.status = classify(len(n.card_ids), n.growth, recent, n.competition, p75)
    # unique ids even if two clusters share their top words
    seen: Counter[str] = Counter()
    for n in niches:
        seen[n.id] += 1
        if seen[n.id] > 1:
            n.id = f"{n.id}{seen[n.id]}"
    return sorted(niches, key=lambda n: -len(n.card_ids))


async def save(pool: asyncpg.Pool, niches: list[Niche], gaps: dict[str, list[dict[str, Any]]]) -> None:
    async with pool.acquire() as c, c.transaction():
        await c.execute("UPDATE cards SET niche_id = NULL")
        await c.execute("DELETE FROM gaps")
        await c.execute("DELETE FROM niche_stats")
        await c.execute("DELETE FROM niches")
        for n in niches:
            await c.execute(
                """INSERT INTO niches (id, name, description, size, trend_slope, growth, competition, status, keywords,
                                       centroid, named_by) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)""",
                n.id,
                n.name,
                n.description,
                len(n.card_ids),
                n.slope,
                n.growth,
                n.competition,
                n.status,
                n.terms,
                n.centroid.astype(float).tolist(),
                n.named_by,
            )
            await c.executemany(
                "INSERT INTO niche_stats (niche_id, month, launches, mentions) VALUES ($1, $2, $3, $4)",
                [(n.id, date(int(k[:4]), int(k[5:7]), 1), v[0], v[1]) for k, v in sorted(n.months.items())],
            )
            await c.execute("UPDATE cards SET niche_id = $1 WHERE id = ANY($2::text[])", n.id, n.card_ids)
            for i, g in enumerate(gaps.get(n.id, [])):
                await c.execute(
                    """INSERT INTO gaps (id, niche_id, title, evidence_ids, strength, mentions, products)
                       VALUES ($1,$2,$3,$4,$5,$6,$7)""",
                    f"gap_{n.id[6:]}_{i}",
                    n.id,
                    g["title"],
                    g["evidence_ids"],
                    g["strength"],
                    g["mentions"],
                    g["products"],
                )


async def analyze(pool: asyncpg.Pool, k: int | None = None, namer: Any = None) -> dict[str, Any]:
    cards, segments = await load_cards(pool)
    niches = build_niches(cards, segments, k)
    complaints = await complaint_chunks(pool, segments)
    gaps = {n.id: group_complaints([ch for cid in n.card_ids for ch in complaints.get(cid, [])]) for n in niches}
    if namer is not None:
        by_id = {c.id: c for c in cards}
        for n in niches:
            examples = [by_id[cid] for cid in n.card_ids[:6]]
            named = await namer(n.terms, [f"{e.name}: {e.summary[:120]}" for e in examples])
            if named:
                n.name, n.description, n.named_by = named[0][:60], named[1][:240], "llm"
    await save(pool, niches, gaps)
    return {
        "cards": len(cards),
        "niches": len(niches),
        "status": dict(Counter(n.status for n in niches)),
        "gaps": sum(len(v) for v in gaps.values()),
        "largest": [{"id": n.id, "name": n.name, "size": len(n.card_ids), "status": n.status} for n in niches[:5]],
    }
