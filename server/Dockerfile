# Build from the repo root:  docker build -f server/Dockerfile -t scoretime-server .
# The golf helper for the simulator PC (a single Windows program, golf-helper/)
FROM golang:1.25-alpine AS golf
ARG PUBLIC_URL=https://score.hardynetworks.net
WORKDIR /src
COPY golf-helper .
# -p 1 keeps memory low on small servers
RUN GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -p 1 -trimpath \
    -ldflags "-s -w -X main.defaultServer=${PUBLIC_URL}" -o /ScoreTimeGolf.exe . \
    && sed -n 's/^[[:space:]]*version[[:space:]]*= "\(.*\)".*/\1/p' main.go > /golf-helper-version.txt

FROM python:3.12-slim
WORKDIR /app
COPY server/requirements.txt server/requirements.txt
RUN pip install --no-cache-dir -r server/requirements.txt
COPY shared shared
COPY server server
COPY --from=golf /ScoreTimeGolf.exe /golf-helper-version.txt server/downloads/
# Just enough of .git to know which commit this is (Settings > Software updates).
# Without a .git folder, e.g. from a downloaded zip, the version is just unknown.
RUN --mount=type=bind,target=/ctx mkdir .git && cd /ctx/.git && cp -r HEAD packed-refs refs /app/.git/ || true
ENV SCORETIME_DB=/data/scoretime.db
VOLUME /data
WORKDIR /app/server
EXPOSE 8000
# Only the reverse proxy can reach the container (see docker-compose.yml), so trust its X-Forwarded-* headers.
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
