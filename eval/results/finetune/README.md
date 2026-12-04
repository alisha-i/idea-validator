# Fine-tuning evaluation results (M10)

Filled by `python -m finetune.evaluate ...` (see `jobs/finetune/README.md` §4):
`metrics_<backend>.json`, `rows_<backend>.jsonl` (per example), `comparison.md` / `comparison.json` (the table),
plus the Kaggle outputs `pred_base.jsonl`, `pred_finetuned.jsonl`, `training_log.json`.
All numbers are measured on the hand-checked test set (11 ideas × 6 dimensions, never seen in training).
