FROM node:22-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070 AS ui
WORKDIR /src
COPY app/client/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund --maxsockets=6 --fetch-timeout=30000
COPY app/client/ ./
RUN npm run build

FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS python
FROM python AS deps
COPY app/server/requirements.lock .
RUN python -m venv /venv && /venv/bin/pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.lock

FROM python
WORKDIR /srv
ENV PATH=/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=deps /venv /venv
COPY app/server/*.py app/server/entrances.json deploy/serve.py app/server/
COPY app/server/migrations/ app/server/migrations/
COPY fitcore/ fitcore/
COPY prompts/ prompts/
COPY CLAUDE.md ./
COPY schema/ schema/
# run_check 校验单卡路径，hydrate 从卡头读取来源、许可、哈希。
COPY looks_db/ looks_db/
COPY items_db/ items_db/
COPY DATA/data/ DATA/data/
COPY build/ build/
COPY --from=ui /src/dist static/
USER 10001:10001
CMD ["uvicorn", "app.server.serve:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers", "--no-access-log"]
