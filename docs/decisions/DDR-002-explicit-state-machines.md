# DDR-002 — Orchestrate agents with small explicit state machines

**Status:** Accepted (27 Nov 2026)

**Context.** M3 must run Discover and Validate as *testable* state machines with parallel agents, retries, timeouts, stopping at budget and asking the user, re-running only what changed, and tracing every decision. The guide warns against "one long prompt that does everything".

**Options.** (1) A framework graph runtime (e.g. LangGraph). (2) One big async function per workflow. (3) A ~150-line state-machine runner of our own: states, an allowed-transition table, one async handler per state.

**Decision.** Option 3 (`services/orchestrator/src/fsm.py`).
- The runner **enforces the transition table** (`IllegalTransition`), charges one step per state against the budget, and writes a `decision` trace record for every transition.
- Waiting for the user (approval, clarifying answer) is an `asyncio.Future` delivered by the HTTP layer, with a timeout.
- Follow-up runs reuse the Validate machine: what-if re-scores **only** the dimensions the change touches; a challenge re-scores nothing.
- Downstream calls go through one `Services` class, so behaviour tests swap in the real engine + rubric baseline in-process (no network, no model).

**Why.** Every path is visible in one table (easy to explain in the viva), unit tests cover the guide's failure cases (invalid JSON, timeout, empty source, poisoned page, budget stop), and there is no framework magic to debug in 5 days.

**Cost.** We write our own checkpointing if we need resumable runs after a pod restart (not required by the brief; noted as a known limit).

**AI use.** Drafted with an AI assistant; transition table and failure policy reviewed and adjusted by me.
