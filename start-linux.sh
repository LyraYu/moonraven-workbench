#!/bin/sh
# Moon Raven Workbench - Linux launcher: ./start-linux.sh  (Ctrl+C to stop)
cd "$(dirname "$0")" || exit 1
PY=python3
"$PY" -c 'import sys; assert sys.version_info >= (3, 9)' 2>/dev/null || { echo "Needs Python 3.9 or newer."; exit 1; }
(sleep 2; xdg-open "http://127.0.0.1:8765" >/dev/null 2>&1) &
exec "$PY" review_server.py
