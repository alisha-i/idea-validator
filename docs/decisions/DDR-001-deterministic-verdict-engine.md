# DDR-001 — The verdict comes from plain code, not from a model

**Status:** Accepted (27 Nov 2026)

**Context.** The brief requires that "the language model never outputs the verdict". LLM judges drift unless the rubric is locked and evidence is required, and close weighted totals flip under small changes. We need a verdict that is explainable, repeatable and testable.

**Options.** (1) Ask an LLM for the verdict directly. (2) LLM gives scores, LLM combines them. (3) LLM gives evidence-backed scores; a deterministic program (M11) applies gates, weights, thresholds, confidence, challenge penalties, sensitivity and what-if.

**Decision.** Option 3. M11 is a set of pure functions (`services/verdict/src/engine/core.py`, `whatif.py`) with all rules in a ConfigMap (`config/verdict.yaml`, validated on load: weights per goal must sum to 100, T_no ≤ T_go).

Additional rules we had to define because the brief leaves them open:
- **Abstentions.** One abstained dimension is scored at a neutral 2.5 with confidence 0 and reported in `missing`; more than one → INSUFFICIENT_EVIDENCE.
- **Weakest dimension.** Lowest score; ties go to the dimension with the larger weight. On a floor breach, the breaching dimension is named.
- **Sensitivity.** 12 runs (each weight ±20 %, difference shared proportionally) + 2 runs (least-confident score ±1, ties → larger weight) = 14. Runs re-check the score-dependent duplicate gate.
- **What-if.** Candidates are evaluated by the full engine (never estimated): gate fixes first, then single dimensions in 0.5 steps, then pairs; ranked by "stable GO" first, then smallest change. Each suggestion carries `apply_scores` / `apply_facts`, so applying it is exact.
- **Rounding.** Scores are rounded to 4 decimals before comparison so float noise can never flip a verdict.

**Why.** Determinism makes every gate and threshold edge unit-testable (62 tests, 98 % coverage, Hypothesis property tests for determinism and monotonicity). The worked example from the brief is a golden test.

**Cost.** Rules need tuning on a labelled set (Phase 7) instead of "letting the model decide"; we report the before/after confusion matrix.

**AI use.** Engine and tests drafted with an AI assistant; rules, edge cases and the abstention policy reviewed and decided by me.
