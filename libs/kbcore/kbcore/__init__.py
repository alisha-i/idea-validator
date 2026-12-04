"""Knowledge-base core shared by M4 scouts (raw store), M6 KB service and M6i ingestion jobs."""

from .db import create_pool, migrate
from .embed import DIM, get_embedder
from .ingest import IngestStats, ingest_pending, ingest_records, store_raw
from .normalize import canonical_url, normalize, tag_niches
from .search import Filters, hybrid_search
from .stats import kb_stats

__all__ = [
    "DIM",
    "Filters",
    "IngestStats",
    "canonical_url",
    "create_pool",
    "get_embedder",
    "hybrid_search",
    "ingest_pending",
    "ingest_records",
    "kb_stats",
    "migrate",
    "normalize",
    "store_raw",
    "tag_niches",
]
