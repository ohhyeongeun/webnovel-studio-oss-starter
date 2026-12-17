FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY prompts ./prompts

RUN pip install --no-cache-dir . \
    && useradd --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app

ENV WEBNOVEL_HOST=0.0.0.0
ENV WEBNOVEL_PORT=8000
ENV WEBNOVEL_DB_PATH=/app/data/webnovel.db

EXPOSE 8000
VOLUME ["/app/data"]

USER appuser

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import http.client, os; c = http.client.HTTPConnection('127.0.0.1', int(os.getenv('WEBNOVEL_PORT', '8000')), timeout=3); c.request('GET', '/api/health'); r = c.getresponse(); raise SystemExit(0 if r.status in (200, 401) else 1)"

CMD ["webnovel-studio"]
