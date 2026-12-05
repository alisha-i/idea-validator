# M10 scorer comparison (hand-checked test set)

| Backend | n | MAE ↓ | within 1 ↑ | valid JSON ↑ | real evidence ids ↑ | abstain agree ↑ | latency p50 (ms) | cost / score |
|---|---|---|---|---|---|---|---|---|
| Rubric baseline (code, no model) | 66 | 1.071 | 70 % | 100 % | 100 % | 96 % | 0.0 | $0.00000 |
| Base Qwen2.5-1.5B-Instruct (no fine-tuning) | 66 | 1.987 | 40 % | 65 % | 58 % | 96 % | 2988.6 | $0.00000 |
| Fine-tuned Qwen2.5-1.5B (QLoRA, ours) | 66 | 0.825 | 86 % | 100 % | 100 % | 96 % | 1223.3 | $0.00000 |
| Hosted model (OpenRouter) | 45 | — | — | 4 % | 4 % | 93 % | 4190.0 | $0.00100 |
| Teacher draft labels (Claude, hosted) | 66 | 0.056 | 100 % | 100 % | 100 % | 100 % | 0.0 | $0.00000 |
