# Multi-stage Dockerfile for production

# Build stage
FROM python:3.11-slim AS builder

WORKDIR /app

# Install uv for fast dependency installation
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy dependency files
COPY pyproject.toml README.md ./

# Pre-install CPU-only torch/torchvision before the main install.
# Without this, uv resolves torch from PyPI and pulls ~2.5 GB of NVIDIA CUDA
# packages (nvidia-cublas, nvidia-cudnn, etc.) which exhausts CI disk space.
# Installing from the +cpu wheel index first satisfies the torch dependency
# so the subsequent full install skips re-downloading it.
RUN uv pip install --system --no-cache \
    --index-url https://download.pytorch.org/whl/cpu \
    "torch>=2.0.0" "torchvision>=0.15.0"

# Install all remaining project dependencies
RUN uv pip install --system --no-cache .

# Download spaCy model required by Presidio PII detection
RUN python -m spacy download en_core_web_lg

# Runtime stage
FROM python:3.11-slim

WORKDIR /app

# Install runtime dependencies
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy application code
COPY app/ ./app/
COPY alembic/ ./alembic/
COPY alembic.ini ./
COPY scripts/ ./scripts/

# Create non-root user
RUN useradd -m -u 1000 preto && chown -R preto:preto /app
USER preto

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import requests; requests.get('http://localhost:8000/api/v1/health')"

# Run application
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
