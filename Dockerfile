# Kavach: one container serving the web app and the API.
#   docker build -t kavach .
#   docker run -p 8000:8000 -e DATABASE_URL=... -e KAVACH_VAULT_KEY=... -e KAVACH_LOOKUP_KEY=... -e KAVACH_EVIDENCE_KEY=... kavach
# Settings: docs/configuration.md. Migrations run at start-up.

# 1. Build the web app
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 2. Run the API, which also serves the built web app
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    KAVACH_FRONTEND_DIST=/app/frontend/dist \
    PORT=8000
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist /app/frontend/dist
# Run as an unprivileged user. Data lives in Postgres; keys come from the environment (a keys folder is used only
# in demo mode when no key is set).
RUN useradd --create-home kavach && mkdir -p keys && chown -R kavach /app
USER kavach
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
