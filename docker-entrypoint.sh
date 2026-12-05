#!/bin/sh
set -eu

python -m backend.cli migrate

if [ "${SHRAMIK_SEED_ON_START:-true}" = "true" ]; then
    python -m backend.cli seed
fi

exec uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-8000}"
