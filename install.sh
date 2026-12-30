#!/bin/sh
set -eu
cd "$(dirname "$0")"
python=${PYTHON:-python3}
"$python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11+ required")'
if [ ! -e .venv ]; then
    "$python" -m venv .venv
fi
.venv/bin/python -m pip install --no-deps .
printf '%s\n' 'Start the offline dashboard with .venv/bin/paarlauf ui' \
    'For provider probes, use .venv/bin/paarlauf ui --library and open Werkzeuge → Einrichtung.'
