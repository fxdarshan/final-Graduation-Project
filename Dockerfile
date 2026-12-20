# One container: the app and its embedding model (architecture section 21).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH=/app/.venv/bin:$PATH \
    PORT=8000 \
    DATA_DIR=/data \
    MODEL_CACHE=/app/.cache/models \
    REQUIRE_MODEL=1

WORKDIR /app
RUN pip install --no-cache-dir uv==0.12.19

# 1. Dependencies: rebuilt only when the lock file changes.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

# 2. The model, about 550 MB: downloaded here, so a restart never needs the network.
COPY src/supportdesk/corpus/embedder.py /tmp/embedder.py
RUN python -c "import sys; sys.path.insert(0, '/tmp'); from pathlib import Path; import embedder; sys.exit(0 if embedder.load(Path('/app/.cache/models'), allow_download=True) else 1)"

# 3. The code.
COPY src/ src/
COPY data/ data/
COPY config/ config/
ENV APP_ROOT=/app
COPY scripts/docker-entrypoint.sh /usr/local/bin/
RUN uv sync --locked --no-dev --no-editable --no-cache \
    && chmod 0755 /usr/local/bin/docker-entrypoint.sh \
    && useradd --system --uid 10001 --home-dir /app app \
    && chown -R app:app /app/.cache

EXPOSE 8000
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["python", "-m", "supportdesk"]
