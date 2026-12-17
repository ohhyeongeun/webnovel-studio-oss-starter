FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY prompts ./prompts
COPY docker-entrypoint.py ./docker-entrypoint.py

RUN pip install --no-cache-dir . \
    && useradd --uid 1000 --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app

ENV WEBNOVEL_HOST=0.0.0.0
ENV WEBNOVEL_PORT=8000
ENV WEBNOVEL_DB_PATH=/app/data/webnovel.db

EXPOSE 8000
VOLUME ["/app/data"]

# USER를 지정하지 않는 이유: Compose의 ./data 바인드 마운트는 이미지 빌드 때의
# chown을 가리고, 없는 폴더는 Docker가 root 소유로 만들어 appuser가 SQLite를
# 열지 못합니다. 엔트리포인트가 root로 시작해 데이터 폴더 소유권을 appuser로
# 넘긴 뒤 권한을 버리고 실제 명령을 실행합니다 (--user로 시작하면 이 단계를 건너뜁니다).
ENTRYPOINT ["python", "/app/docker-entrypoint.py"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import http.client, os; c = http.client.HTTPConnection('127.0.0.1', int(os.getenv('WEBNOVEL_PORT', '8000')), timeout=3); c.request('GET', '/api/health'); r = c.getresponse(); raise SystemExit(0 if r.status in (200, 401) else 1)"

CMD ["webnovel-studio"]
