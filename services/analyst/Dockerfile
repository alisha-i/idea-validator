# M7 Niche & Trend Analyst — build from the repo root:  docker build -f services/analyst/Dockerfile -t analyst:<sha> .
FROM python:3.12.8-slim AS build
WORKDIR /app
COPY libs/ /libs/
COPY services/analyst/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt /libs/contracts /libs/common /libs/kbcore

FROM python:3.12.8-slim
# security: patch OS packages of the base image (Trivy CRITICAL gate, e.g. perl CVE-2026-8376)
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/analyst/src/ ./src/
COPY prompts/ /prompts/
COPY config/niches.yaml /config/niches.yaml
ENV NICHES_CONFIG=/config/niches.yaml
ENV PROMPTS_DIR=/prompts PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
