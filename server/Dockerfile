# Build from the repo root:  docker build -f server/Dockerfile -t scoretime-server .
FROM python:3.12-slim
WORKDIR /app
COPY server/requirements.txt server/requirements.txt
RUN pip install --no-cache-dir -r server/requirements.txt
COPY shared shared
COPY server server
ENV SCORETIME_DB=/data/scoretime.db
VOLUME /data
WORKDIR /app/server
EXPOSE 8000
# Only the reverse proxy can reach the container (see docker-compose.yml), so trust its X-Forwarded-* headers.
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
