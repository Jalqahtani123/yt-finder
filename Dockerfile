# syntax=docker/dockerfile:1
FROM --platform=$BUILDPLATFORM node:22-bookworm-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build
# Which repository this copy came from, so that Settings can look for updates there. Only owner/name leaves this stage.
# The brackets make it optional: a downloaded copy has no .git folder.
COPY frontend/package.json .gi[t]/confi[g] /origin/
RUN sed -n 's#^[[:space:]]*url = .*github\.com[:/]\([^/]*/[^/]*\)$#\1#p' /origin/config 2>/dev/null \
  | head -n 1 | sed 's/\.git$//' > /repository.txt

FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    PATH=/venv/bin:$PATH \
    UV_PROJECT_ENVIRONMENT=/venv \
    PLAYWRIGHT_BROWSERS_PATH=/browsers \
    HOME=/tmp \
    DATA_DIR=/data
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
# From Docker Hub like the other images, so that a server that cannot reach ghcr.io can still build this.
RUN --mount=from=astral/uv:0.8,source=/uv,target=/bin/uv \
  uv sync --frozen --no-dev --no-install-project --no-cache
# DejaVu is for PDF briefs, Git for installing plugins, libatomic for Playwright, Chromium for the live browser.
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-dejavu-core git libatomic1 \
 && playwright install --with-deps --only-shell chromium \
 && rm -rf /var/lib/apt/lists/*
COPY backend/scoutos ./scoutos
COPY --from=web /src/backend/scoutos/static ./scoutos/static
COPY --from=web /repository.txt ./scoutos/repository.txt
COPY --chmod=755 docker/entrypoint.sh /entrypoint.sh
# Set when the image is published. Settings then says to download the next version, not to build it.
ARG SCOUTOS_IMAGE=
ENV SCOUTOS_IMAGE=$SCOUTOS_IMAGE
VOLUME /data
EXPOSE 8088
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD ["python", "-c", "import os,urllib.request as r; r.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT','8088')}/api/health\", timeout=4)"]
ENTRYPOINT ["/entrypoint.sh"]
CMD ["python", "-m", "scoutos.cli", "serve"]
