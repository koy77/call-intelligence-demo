#!/usr/bin/env sh
set -e

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
    python - <<'PY'
import os
import sys
import time

import psycopg

url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
last_error = None
for _ in range(60):
    try:
        with psycopg.connect(url, connect_timeout=3):
            sys.exit(0)
    except Exception as exc:  # pragma: no cover - startup retry
        last_error = exc
        time.sleep(1)
sys.exit(f"database is not reachable: {last_error}")
PY
    alembic upgrade head
fi

exec "$@"
