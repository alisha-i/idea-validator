# models/ (git-ignored weights)

Put the fine-tuned scorer here as **`scorer-q4_k_m.gguf`** (from the Kaggle notebook output, or the GitHub Release
asset `scorer-q4_k_m.gguf`). `*.gguf` is in `.gitignore` — weights never go into git (Guide §6.2).

Then:
```
docker compose --profile model up -d --build model-server      # local dev, port 8081
# set SCORER_MODE=model and MODEL_URL=http://model-server:8080 in .env, then: docker compose up -d scorer
```
For Kubernetes see `k8s/overlays/local-model` (the `model-server` image is built from this folder).
