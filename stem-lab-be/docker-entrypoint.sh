#!/bin/sh
set -eu

alembic upgrade head
python -m app.scripts.sync_problems
exec uvicorn app.main:app --host 0.0.0.0 --port 8001 --workers 2 --proxy-headers
