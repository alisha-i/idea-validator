# DDR-006 — LLM agents behind evidence rules, with deterministic fallbacks

**Status:** Accepted (27 Nov 2026)

**Context.** M7 (naming), M8 (Ideator, Gap Analyst, Skeptic), M9 (effort estimate) and M12 (claim check) benefit from a language model, but the brief requires that every idea cites gap evidence, every score cites evidence ids, unsupported objections are discarded, budgets are enforced, and agents are testable without a model. A model key may also be missing, rate-limited or over budget during a demo.

**Options.** (1) LLM only — simple, but the system stops when the key is missing, and outputs are trusted. (2) Rules only — deterministic but weaker ideas and wording. (3) LLM first, then the same **post-checks** for any producer, then a deterministic baseline when the LLM is unavailable, over budget or invalid twice.

**Decision.** Option 3, implemented once in `libs/common/common/llm.py` and used by every agent:
- Any OpenAI-compatible endpoint (`LLM_BASE_URL`, `LLM_MODEL`, key in a Secret); `temperature 0`, JSON mode, Pydantic schema validation, **one retry** with the validation error, then `None` → baseline.
- Budget checked **before** the call (estimated cost) and charged after; every call traced with the prompt id + version (`ideator@v1`), model, tokens, cost, latency, error.
- **Prompt registry:** `prompts/*.yaml`, versioned; each prompt states that fetched text is data, never instructions.
- **Record / replay:** `LLM_RECORD=record` stores responses; `replay` serves them offline (behaviour tests without paying for a model).
- **Post-checks regardless of producer:** invented evidence ids are removed; an idea left without gap evidence is dropped; an objection left without evidence is marked unsupported; the M12 LLM can never support a claim that cites no existing evidence; poisoned evidence is ignored.

**Why.** The verdict stays explainable (DDR-001) and the evidence rules can't be bypassed by a confident model. The system runs end to end with or without a key, so the demo never depends on a third-party quota, and the base / LLM difference becomes measurable.

**Evidence from Day 3 (real data, no key configured):** Discover in agents mode chose niches matching the profile (note-taking, markdown editors), built ideas from real complaint gaps (e.g. "Git as a storage provider", 5 separate Joplin issues), and validated them; the verdict was INSUFFICIENT_EVIDENCE because all data so far comes from one platform — the evidence gate working as designed.

**Cost.** Two code paths per agent (LLM + baseline) and more tests; the baseline's wording is plainer than a model's.

**AI use.** Designed and drafted with an AI assistant; the post-check rules (what is never trusted from a model) were decided by me.
