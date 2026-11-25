#!/usr/bin/env bash
# Bring up infrastructure, apply migrations, then start the API.
set -euo pipefail

cd "$(dirname "$0")/.."

if ! docker info >/dev/null 2>&1; then
  echo "Docker daemon is not running. Start Docker Desktop first." >&2
  exit 1
fi

docker compose up -d db redis minio

echo "Waiting for Postgres..."
for _ in $(seq 1 40); do
  if docker compose exec -T db pg_isready -U reforge -d reforge >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

uv run alembic -c apps/api/alembic.ini upgrade head
exec uv run uvicorn reforge_api.main:app --reload --host 127.0.0.1 --port 8000
