# DDR-007 — Fine-tuned scorer: teacher labels, QLoRA on Qwen2.5-1.5B, GGUF on llama.cpp

**Status:** Accepted (28 Nov 2026) — results table pending the Kaggle run

**Context.** M10 needs a 1B–3B model fine-tuned with LoRA/QLoRA, in its own container, scoring `(idea, evidence,
dimension)` against a rubric as JSON, with ≥ 300 training examples, ≥ 60 hand-checked, split by idea, and a comparison of
base vs fine-tuned vs hosted. I have no local GPU, a free hosted LLM limited to 50 requests/day, and 4 days left.

**Options.**
1. *Labels:* (a) label 300 examples by hand — too slow; (b) hosted free model — 324 requests ≈ 7 days of quota;
   (c) a strong hosted **teacher** (Claude, in the AI session) drafts all labels with the rubric and the evidence, and I
   hand-check the 66 test examples. The `label_draft llm` path stays in the repo for reproduction.
2. *Base model:* Llama-3.2-1B, Qwen2.5-1.5B-Instruct, Qwen2.5-3B. 3B is slower on CPU and tighter on a T4 at 2k tokens;
   1B follows JSON instructions less reliably in my experience.
3. *Training:* Unsloth (4-bit QLoRA, fast on a free T4, GGUF export built in) vs plain PEFT + TRL.
4. *Serving:* llama.cpp server (OpenAI-compatible API, CPU, GGUF) vs vLLM (GPU) vs Ollama.

**Decision.** 1(c) teacher drafts + my hand check · Qwen2.5-1.5B-Instruct · Unsloth QLoRA (r = 16, α = 16, lr 2e-4,
3 epochs, batch 2 × 4, loss on the assistant JSON only) on Kaggle · merged and quantised to **GGUF q4_k_m** · served by
**llama.cpp** in `services/model-server`, the weights baked into the image from the git-ignored `models/` folder. The
existing M10 FastAPI service is the wrapper: model → (invalid? retry once) → hosted → rubric baseline, each fallback
logged and counted.

**Guards built in (tested in CI, `jobs/finetune/tests`).**
- Split by idea with a fixed sha256 order; no idea in two splits; the test set is hand-checked only (≥ 60) or `prepare` stops.
- The training prompt is produced by the scorer's own `build_messages` → identical bytes at training and serving time;
  the rubric version in it must equal `RUBRIC_SET_VERSION` (a real bug caught: the data first said `@v1`, the system `@r1`).
- Every label obeys the evidence rule (cited ids exist in that example, or abstain) — the same rule the scorer enforces.
- `eval/labelled/` ideas are refused by the dataset builder.

**Why.** It is the only path that fits free hardware and the deadline while still giving a real distillation story
(strong teacher → small student) and a measurable comparison against the rubric baseline, the base model and a hosted model.

**Cost / risks.** Teacher labels carry the teacher's biases, and my hand check starts from them (anchoring) — reported in
the evaluation. The model image is ~1 GB. Kaggle needs a phone-verified account for internet access. If the GGUF export
fails on Kaggle, the notebook falls back to llama.cpp's converter (q8_0).

**AI use.** The pipeline, notebook and teacher labels were produced with an AI assistant (Claude); the hand-checked test
labels, the decision to accept teacher labels, and the final table are mine.
