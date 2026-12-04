# M9 Validation agents (four parallel scorers) — build from the repo root:  docker build -f services/validators/Dockerfile -t validators:<sha> .
FROM python:3.12.8-slim AS build
WORKDIR /app
COPY libs/ /libs/
COPY services/validators/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt /libs/contracts /libs/common

FROM python:3.12.8-slim
# security: patch OS packages of the base image (Trivy CRITICAL gate, e.g. perl CVE-2026-8376)
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/validators/src/ ./src/
COPY prompts/ /prompts/
COPY rubrics/ /rubrics/
ENV RUBRIC_DIR=/rubrics
ENV PROMPTS_DIR=/prompts PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
