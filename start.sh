#!/usr/bin/env sh
# Start unter Linux/macOS:  ./start.sh  bzw.  ./start.sh --demo
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
fi
[ -f config.ini ] || cp config.example.ini config.ini
PYTHONUNBUFFERED=1 exec .venv/bin/python src/app.py "$@"
