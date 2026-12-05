# Jenkins with Docker CLI, kubectl, kustomize and Python - runs the delivery pipeline locally (Guide 8.2).
FROM jenkins/jenkins:2.580.2-lts-jdk21
USER root
RUN apt-get update && apt-get install -y --no-install-recommends docker-cli python3 python3-venv python3-pip git curl \
 && curl -sSLo /usr/local/bin/kubectl https://dl.k8s.io/release/v1.35.0/bin/linux/amd64/kubectl && chmod +x /usr/local/bin/kubectl \
 && curl -sSL https://github.com/kubernetes-sigs/kustomize/releases/download/kustomize%2Fv5.5.0/kustomize_v5.5.0_linux_amd64.tar.gz | tar xz -C /usr/local/bin \
 && rm -rf /var/lib/apt/lists/*
USER jenkins
RUN jenkins-plugin-cli --plugins workflow-aggregator git credentials-binding timestamper pipeline-stage-view
