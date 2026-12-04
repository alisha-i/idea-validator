"""Embeddings (384 dimensions).

* ``bge``  — BAAI/bge-small-en-v1.5 via sentence-transformers (production; downloaded at image build)
* ``hash`` — deterministic feature-hashing embedder (no download): used in tests, CI and as an offline fallback

Both produce L2-normalised 384-d vectors, so the database schema never changes; each chunk records
which embedder produced it, and ingestion re-embeds chunks made by a different embedder.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
from functools import lru_cache
from typing import Protocol

DIM = 384
_WORD = re.compile(r"[a-z0-9]+")
_STOP = set(
    "a an the and or for to of in on with that this is are be by from as at it its your you our we i my "
    "me so but not can will just have has had do does was were been".split()
)


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbedder:
    """Signed feature hashing of unigrams + bigrams + character trigrams of each word."""

    name = "hash-384@v1"

    def _features(self, text: str) -> list[str]:
        words = [w for w in _WORD.findall(text.lower()) if w not in _STOP]
        feats = list(words)
        feats += [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)]
        for w in words:
            p = f"#{w}#"
            feats += [p[i : i + 3] for i in range(len(p) - 2)] if len(w) > 3 else []
        return feats

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * DIM
            for f in self._features(t):
                h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "big")
                weight = 1.0 if "_" not in f and "#" not in f else 0.5
                v[h % DIM] += weight if (h >> 32) & 1 else -weight
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class BgeEmbedder:
    name = "bge-small-en-v1.5"

    def __init__(self) -> None:
        from sentence_transformers import SentenceTransformer  # heavy import only when used

        self.model = SentenceTransformer("BAAI/bge-small-en-v1.5", device="cpu")

    def embed(self, texts: list[str]) -> list[list[float]]:
        vecs = self.model.encode(texts, normalize_embeddings=True, batch_size=64, show_progress_bar=False)
        return [list(map(float, v)) for v in vecs]


@lru_cache(maxsize=2)
def get_embedder(kind: str | None = None) -> Embedder:
    kind = kind or os.environ.get("EMBEDDER", "hash")
    if kind == "bge":
        try:
            return BgeEmbedder()
        except Exception:  # model unavailable (offline) → deterministic fallback, recorded on every chunk
            return HashingEmbedder()
    return HashingEmbedder()
