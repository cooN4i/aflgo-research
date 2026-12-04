FROM docker:29.2.0-cli AS docker_cli

FROM python:3.10-slim

# Install Docker CLI, git, tar, gzip, curl
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    git \
    tar \
    gzip \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=docker_cli /usr/local/bin/docker /usr/local/bin/docker

RUN pip install --no-cache-dir pyyaml scipy numpy

WORKDIR /benchmark
COPY docker/orchestrator/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]

