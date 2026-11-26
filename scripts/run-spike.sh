#!/usr/bin/env bash
# Milestone 0 headless spike. Extra arguments pass through to run_spike.py.
set -euo pipefail
cd "$(dirname "$0")/.."
exec uv run python scripts/run_spike.py "$@"
