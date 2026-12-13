# Sandbox image for running repository tests (Phase 4).
#
# Build from the repository root:
#   docker build -f docker/sandbox.Dockerfile -t ai-swe-sandbox:py3.12 docker
#
# The container runs with no network, so every dependency must be in this image.
# Currently that is only pytest: repositories needing other packages are not
# supported yet (see docs/DECISIONS.md, DEC-014).
#
# The base image is pinned by digest (the multi-platform index for python:3.12-slim,
# resolved 2026-12-13) so builds are reproducible. A pin does not receive security
# updates by itself: refresh it periodically with
#   docker buildx imagetools inspect python:3.12-slim
# then rebuild this image and run the Docker-marked sandbox tests.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN pip install "pytest==9.1.1" \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin sandbox \
    && mkdir -p /opt/sandbox /work

COPY sandbox_entry.py /opt/sandbox/entry.py
RUN chmod 0444 /opt/sandbox/entry.py && chmod 0555 /opt/sandbox

USER 10001:10001
WORKDIR /work
