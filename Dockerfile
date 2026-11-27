# syntax=docker/dockerfile:1.7

# -----------------------------------------------------------------------------
# Stage 1: build dependencies into a wheelhouse
# -----------------------------------------------------------------------------
FROM python:3.11-slim AS builder

WORKDIR /build

# Build tools needed for any C-extension deps
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        gcc \
    && rm -rf /var/lib/apt/lists/*

COPY Backend/requirements.txt ./requirements.txt

# Build wheels once so the runtime image stays slim & reproducible
RUN pip install --upgrade pip wheel \
 && pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt

# -----------------------------------------------------------------------------
# Stage 2: runtime
# -----------------------------------------------------------------------------
FROM python:3.11-slim AS runtime

# Non-root user for safety
RUN groupadd --system megatron && \
    useradd  --system --gid megatron --create-home --home-dir /home/megatron megatron

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    HOME=/home/megatron

WORKDIR /app

# Runtime system deps (curl for HEALTHCHECK, ca-certificates for OpenAI)
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Install pre-built wheels
COPY --from=builder /wheels /wheels
COPY Backend/requirements.txt ./Backend/requirements.txt
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r Backend/requirements.txt \
 && rm -rf /wheels

# Copy frontend + backend
COPY index.html           ./index.html
COPY Backend/             ./Backend/

# The MiniTron token must be mounted at runtime, NOT baked in.
# Mount it as: -v ~/.minitron_token:/home/megatron/.minitron_token:ro
# Same for tron.json if it contains secrets:
# Mount as:   -v $(pwd)/Backend/tron.json:/app/Backend/tron.json:ro

# Give the non-root user ownership of the app dir (logs are written here)
RUN chown -R megatron:megatron /app

USER megatron

WORKDIR /app/Backend

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT}/health" || exit 1

# Use exec form so signals reach Flask
CMD ["python3", "megatron_server.py"]
