# DDR-008 — AgenticOps: trace files + replay, evaluation through the public API, static Prometheus

**Status:** Accepted (28 Nov 2026)

**Context.** M13 must trace every step under one run id, replay a stored run, keep a prompt/rubric registry, evaluate the
system on labelled ideas (K8s Job + nightly Jenkins, compared with a baseline), produce drift reports and a dashboard —
for a solo project with three days left, on a laptop cluster.

**Options.**
1. *Trace storage:* a new Postgres schema in M13 · an observability product (Jaeger/Langfuse) · **append-only JSON-lines
   files per run on a PVC**, with the per-run index already in the gateway's `traces_index` table.
2. *Replay:* re-run the whole workflow with recorded tool/LLM responses · **re-execute the decisions from the recorded
   inputs** (the verdict engine's full input is traced unclipped; M11 is deterministic, so the output must match).
3. *Evaluation:* call the orchestrator directly · **drive the public API like a user** (register, profile, validate, answer,
   decline deep search), so auth, rate limits, the input rail, cache and SSE are part of what is evaluated.
4. *Prometheus discovery:* kubernetes_sd with RBAC · **static targets by service name** (same file for compose and K8s).

**Decision.** The bold option in each row. Metrics are derived from trace records in M13 (cost, tokens, latency per
agent, scores by backend, verdicts, approvals) so one Grafana dashboard covers every agent without adding metrics to each
service. Tuning applies candidate thresholds with the real engine package (`services/verdict/src/engine`) on the traced
inputs, so no re-scoring is needed; it reports a leave-one-out estimate and never changes `config/verdict.yaml` unless
run with `--apply`.

**Consequences.** Files are trivial to copy for a replay and survive restarts; one writer only (Recreate strategy, RWO
volume). Replay proves determinism of the decision layer, not of the model calls (those are recorded, not re-run).
Evaluation through the API found real bugs a direct call would have hidden (the token expiry and rate limit the harness
now handles like the UI does) and two rule gaps in the gates (Session 6 of the AI log). Static scrape targets mean a new
service needs one line in `prometheus.yml`.

**AI use.** Implemented with an AI assistant, which also proposed keeping T_go = 70 after tuning (instead of applying 77.5); I confirm or change that decision before submission.
