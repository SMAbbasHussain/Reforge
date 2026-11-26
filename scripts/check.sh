#!/usr/bin/env bash
# Reforge phase gate. Fails on the first red check.
set -euo pipefail

cd "$(dirname "$0")/.."

echo "== ruff =="
uv run ruff check apps packages tests

echo "== mypy =="
uv run mypy apps/api/src packages/blueprint-schema/src packages/provenance/src packages/observability/src

echo "== test strength audit =="
uv run python scripts/audit_test_strength.py

echo "== pytest =="
uv run pytest -q

if [ -d node_modules ] || [ -d apps/web/node_modules ]; then
  echo "== web lint =="
  npm --workspace apps/web run lint
  echo "== web typecheck =="
  npm --workspace apps/web run typecheck
else
  echo "== web typecheck skipped (dependencies not installed) =="
  echo "   run: npm install"
fi
