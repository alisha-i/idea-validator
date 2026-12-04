# M6 Knowledge Base — build from the repo root:  docker build -f services/kb/Dockerfile -t kb:<sha> .
# WITH_MODELS=1 bakes bge-small-en-v1.5 + the MiniLM cross-encoder into the image (runs offline in the cluster).
FROM python:3.12.8-slim AS build
ARG WITH_MODELS=1
WORKDIR /app
COPY libs/ /libs/
COPY services/kb/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt /libs/kbcore \
 && if [ "$WITH_MODELS" = "1" ]; then pip install --no-cache-dir --prefix=/install "sentence-transformers==3.3.1" \
      --extra-index-url https://download.pytorch.org/whl/cpu "torch==2.5.1+cpu"; fi

FROM python:3.12.8-slim
# security: patch OS packages of the base image (Trivy CRITICAL gate, e.g. perl CVE-2026-8376)
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
ARG WITH_MODELS=1
RUN useradd -m -u 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/kb/src/ ./src/
COPY config/niches.yaml /config/niches.yaml
ENV NICHES_CONFIG=/config/niches.yaml HF_HOME=/models PYTHONUNBUFFERED=1
RUN mkdir -p /models && chown 10001 /models
USER 10001
RUN if [ "$WITH_MODELS" = "1" ]; then python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; \
SentenceTransformer('BAAI/bge-small-en-v1.5'); CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')"; fi
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
