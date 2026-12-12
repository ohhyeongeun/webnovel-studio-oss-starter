FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY prompts ./prompts

RUN pip install --no-cache-dir .

ENV WEBNOVEL_HOST=0.0.0.0
ENV WEBNOVEL_PORT=8000
ENV WEBNOVEL_DB_PATH=/app/data/webnovel.db

EXPOSE 8000
VOLUME ["/app/data"]

CMD ["webnovel-studio"]
