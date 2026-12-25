#!/bin/sh
# Set up and start ChairGuide on macOS or Linux.
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "ChairGuide needs Python 3.12 or newer: https://www.python.org/downloads/"
  exit 1
fi
exec python3 launch.py "$@"
