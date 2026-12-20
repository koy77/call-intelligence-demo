#!/usr/bin/env bash
# Full e2e against a disposable compose stack. Wipes the compose volumes.
set -euo pipefail
cd "$(dirname "$0")/.."

PY=${PY:-python3}

if [ "${E2E_NO_UP:-0}" != "1" ]; then
  docker compose down -v --remove-orphans >/dev/null 2>&1 || true
  docker compose up -d --build
fi

"$PY" scripts/e2e.py
