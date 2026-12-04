FROM node:22-alpine AS frontend-build
WORKDIR /src
COPY webapp/frontend/package*.json ./
RUN npm ci
COPY webapp/frontend/ ./
RUN npm run build

FROM python:3.12-slim AS backend-build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY webapp/backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt
COPY webapp/backend/ ./
COPY --from=frontend-build /src/../backend/static ./static
COPY --from=frontend-build /src/package.json ./web-package.json
RUN date -u +%Y-%m-%dT%H:%M:%SZ > /app/build-date.txt

FROM python:3.12-slim AS runtime
ENV DATA_DIR=/data PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY --from=backend-build /install /usr/local
COPY --from=backend-build /app /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 app \
    && mkdir -p /data \
    && chown -R app:app /data
USER app
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2)"
CMD ["sh", "-c", "python -c 'from main import migrate; migrate()' && exec uvicorn main:app --host 0.0.0.0 --port 8000"]
