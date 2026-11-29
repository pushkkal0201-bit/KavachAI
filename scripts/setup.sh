#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/../p0"
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m alembic upgrade head
