# DDR-003 — The gateway owns application data; runs report back through a callback

**Status:** Accepted (27 Nov 2026)

**Context.** M2 (Postgres + Redis) needs a layered backend (routes → services → repositories). Runs are long and asynchronous; the browser needs live progress, and results must be persisted even if nobody is watching.

**Options.** (1) Every service writes to Postgres directly. (2) The orchestrator returns results only through Redis and the gateway persists them when a client polls. (3) The gateway alone owns application tables; the orchestrator posts the final result to an internal, token-protected callback; live progress goes through a Redis stream per run.

**Decision.** Option 3.
- `POST /internal/runs/{id}/result` (header `X-Internal-Token`, a K8s Secret) persists the verdict, dimension scores and cost, and fills the cache.
- Live events: `run:{id}:events` Redis stream → `GET /runs/{id}/events` (SSE, replay from `Last-Event-ID`, so reconnects lose nothing).
- **Cache key** = `verdict:{idea-hash}:u={user}:p={profile_version}:r={rubric_set}:e={engine}` — a profile edit or a rubric/engine change can never serve a stale verdict. Hits are flagged in the API and shown in the UI.

**Why.** One owner per table keeps migrations simple (Alembic, tested on real Postgres 16); persistence never depends on a browser being open; SSE through Redis works across gateway replicas (the HPA scales the gateway).

**Cost.** One extra internal hop per run, and the callback must be idempotent (it is: saving a verdict replaces the previous one for that version).

**AI use.** Drafted with an AI assistant; data ownership and cache-key design decided by me.
