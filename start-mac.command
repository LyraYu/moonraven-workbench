#!/bin/bash
# Moon Raven Workbench - Mac launcher. Double-click to start; close this window to stop.
# 第一次打开如果 Mac 说"无法验证开发者"：右键这个文件 → 打开 → 打开。
cd "$(dirname "$0")" || exit 1
PY=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; assert sys.version_info >= (3, 9)' 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "Python 3.9 or newer was not found. Install it from https://www.python.org/downloads/ and run this again."
  echo "没有找到 Python 3.9 以上的版本。去 python.org 装一个，再双击这个文件。"
  read -r -p "Press Enter to close." _
  exit 1
fi
(sleep 2; open "http://127.0.0.1:8765") &
exec "$PY" review_server.py
