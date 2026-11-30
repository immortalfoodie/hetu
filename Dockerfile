# Hetu — production image. Playwright's image ships Chromium + system libraries for the server-side browser agent.
FROM mcr.microsoft.com/playwright/python:v1.65.2-noble

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HETU_DEV=0 HETU_FORCE_HTTPS=1 HETU_HEADLESS=1 \
    HETU_MAX_BROWSERS=2 HETU_BROWSER_IDLE_TTL=180 HETU_FORM_IDLE_TTL=600 HETU_MAX_SESSIONS=200 \
    HETU_HOST=127.0.0.1 HETU_PORT=8000 HETU_BASE_URL=http://127.0.0.1:8000 HETU_ALLOWED_ORIGINS=http://127.0.0.1:8000

WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir pip==26.3 && python -m pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY frontend ./frontend
COPY sandbox ./sandbox
COPY docs ./docs

# Run as a non-root user; only data/ (audit log) is writable.
RUN useradd --create-home --uid 10001 hetu && mkdir -p /app/data && chown -R hetu /app/data
USER hetu

WORKDIR /app/backend
EXPOSE 8000
# ONE worker only: sessions and the PII vault live in memory by design.
# --proxy-headers + --forwarded-allow-ips: trust X-Forwarded-* ONLY from the reverse proxy's address.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--limit-concurrency", "64", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1,172.16.0.0/12", "--no-server-header"]
