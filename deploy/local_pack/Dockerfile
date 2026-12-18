# Local pack: dashboard, models, Yahoo/SET readers and a seeded database.
# Build context is the repository root; see Dockerfile.dockerignore for the file list.
FROM postgres:16-alpine AS db
COPY deploy/local_pack/roles.sql /docker-entrypoint-initdb.d/01-roles.sql
COPY deploy/local_pack/restore.sh /docker-entrypoint-initdb.d/02-restore.sh
COPY deploy/local_pack/seed/cn340.dump /seed/cn340.dump

FROM python:3.11-slim-bookworm AS app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*
# CPU wheels only: the default Linux index would add several GB of CUDA libraries.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
        --extra-index-url https://pypi.org/simple torch==2.14.0 torchvision==0.29.2 \
    && cd /usr/local/lib/python3.11/site-packages/torch && rm -rf test include \
    && find bin -type f ! -name torch_shm_manager -delete
COPY deploy/local_pack/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
# Libraries the headless shell links to. `--with-deps` would add 200 MB of GPU drivers and fonts.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libasound2 libatk-bridge2.0-0 libatk1.0-0 \
        libatspi2.0-0 libcups2 libdbus-1-3 libdrm2 libgbm1 libglib2.0-0 libnspr4 libnss3 libx11-6 \
        libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2 fonts-liberation \
    && rm -rf /var/lib/apt/lists/* \
    && playwright install --only-shell chromium \
    && ! ldd /opt/playwright/chromium_headless_shell-*/*/*headless*shell | grep "not found"

RUN useradd --create-home --uid 1000 app && mkdir -p data outputs && chown app:app data outputs
COPY api api
COPY public public
COPY configs configs
COPY docs/XD_LEDGER_VERIFICATION.md docs/
COPY scripts scripts
COPY src src
COPY deploy/local_pack/start.sh /usr/local/bin/start-local-pack
COPY --chown=app:app deploy/local_pack/seed/outputs outputs

USER app
EXPOSE 7860
CMD ["sh", "/usr/local/bin/start-local-pack"]
