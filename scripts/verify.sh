#!/bin/sh
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
venv=${QUANT_VERIFY_VENV:-${XDG_CACHE_HOME:-$HOME/.cache}/quant-rows/venv}
if [ ! -x "$venv/bin/python" ]; then python3 -m venv "$venv"; fi
if ! "$venv/bin/python" - "$root/scripts/requirements.txt" <<'PY'
import sys
from importlib.metadata import version, PackageNotFoundError
try:
    matches = all(version(pkg) == pin for pkg, pin in
                  (line.strip().split("==") for line in open(sys.argv[1]) if line.strip()))
except PackageNotFoundError:
    matches = False
sys.exit(0 if matches else 1)
PY
then
    "$venv/bin/python" -m pip install -r "$root/scripts/requirements.txt"
fi
exec "$venv/bin/python" "$root/scripts/verify.py" "$@"
