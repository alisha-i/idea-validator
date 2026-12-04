# Evaluation harness + drift reports (M13) — build from the repo root:
#   docker build -f jobs/evaluation/Dockerfile -t evaluation:<sha> .
# Runs as the nightly evaluation Job and the drift CronJob. Uses the real M11 engine code for threshold tuning.
FROM python:3.12.8-slim AS build
WORKDIR /app
COPY libs/ /libs/
COPY jobs/evaluation/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt /libs/contracts

FROM python:3.12.8-slim
# security: patch OS packages of the base image (Trivy CRITICAL gate, e.g. perl CVE-2026-8376)
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY jobs/evaluation/evaluation/ ./evaluation/
COPY services/verdict/src/ ./services/verdict/src/
COPY config/verdict.yaml ./config/verdict.yaml
COPY eval/labelled/ ./eval/labelled/
COPY eval/baseline_eval.json ./eval/baseline_eval.json
RUN mkdir -p eval/results && chown -R 10001 eval/results
ENV REPO_ROOT=/app PYTHONUNBUFFERED=1
USER 10001
ENTRYPOINT ["python", "-m", "evaluation"]
CMD ["drift"]
