"""asyncpg pool with pgvector, and an idempotent schema migration."""

from __future__ import annotations

import os
from pathlib import Path

import asyncpg
from pgvector.asyncpg import register_vector

SCHEMA_VERSION = "kb@2"
SCHEMA = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")


def dsn() -> str:
    url = os.environ.get("KB_DATABASE_URL") or os.environ.get("DATABASE_URL") or "postgresql://app:app@postgres:5432/kb"
    return url.replace("postgresql+asyncpg://", "postgresql://")


async def _init(conn: asyncpg.Connection) -> None:
    await register_vector(conn)


async def create_pool(url: str | None = None, min_size: int = 1, max_size: int = 8) -> asyncpg.Pool:
    url = url or dsn()
    # the extension must exist before connections register the vector codec
    conn = await asyncpg.connect(url)
    try:
        await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    finally:
        await conn.close()
    return await asyncpg.create_pool(url, min_size=min_size, max_size=max_size, init=_init)


async def migrate(pool: asyncpg.Pool) -> str:
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(4242)")  # one migrator at a time
        await conn.execute(SCHEMA)
        await conn.execute(
            "INSERT INTO kb_meta(key, value) VALUES ('schema', $1) " "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
            SCHEMA_VERSION,
        )
    return SCHEMA_VERSION
