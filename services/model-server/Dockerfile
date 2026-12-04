# M10 model server — the fine-tuned scorer (GGUF, CPU) behind llama.cpp's OpenAI-compatible API.
# The weights are NOT in git (Guide §6.2): download the .gguf from the GitHub Release into models/, then build with
# models/ as the context:
#     docker build -f services/model-server/Dockerfile -t localhost:5001/model-server:<sha> models
# The M10 scorer service (FastAPI wrapper, services/scorer) calls this at MODEL_URL with SCORER_MODE=model.
# Pinned llama.cpp release (CPU build); bump deliberately and re-run the evaluation.
FROM ghcr.io/ggml-org/llama.cpp:server-b9603
COPY scorer-q4_k_m.gguf /models/scorer.gguf
ENV LLAMA_ARG_MODEL=/models/scorer.gguf \
    LLAMA_ARG_ALIAS=scorer-lora@v1 \
    LLAMA_ARG_HOST=0.0.0.0 \
    LLAMA_ARG_PORT=8080 \
    LLAMA_ARG_CTX_SIZE=4096 \
    LLAMA_ARG_N_PARALLEL=2 \
    LLAMA_ARG_JINJA=1
USER 10001
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --start-period=60s CMD ["curl", "-fsS", "http://127.0.0.1:8080/health"]
