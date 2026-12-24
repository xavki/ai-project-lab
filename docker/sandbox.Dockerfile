# Sandbox image for the commands and tests that agents run (SANDBOX_BACKEND=docker).
# AI Project Lab itself runs on the host; this image only isolates those commands.
#
# Pinned for reproducibility: the base image by tag AND digest (Python 3.12.15 on Debian 12 "bookworm"),
# and the Python tools by exact version. To update, change the tag and its digest together:
#   docker buildx imagetools inspect python:<tag>
# nodejs, npm and git come from the bookworm repositories (the release is fixed by the base image).
FROM python:3.12.15-slim-bookworm@sha256:54c85f3c47607a77f32adec749d3c81d1348bf25833671f512b26a9b6d778cb3

RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs npm git \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pytest==9.1.1 ruff==0.16.9 mypy==2.3.1

# Non-root user 1000:1000. The sandbox also passes a numeric non-root --user (the host user on Linux/macOS,
# 1000:1000 on Windows), so custom images run non-root too.
RUN useradd --create-home --uid 1000 --user-group agent
USER 1000:1000
WORKDIR /workspace
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 CI=1
