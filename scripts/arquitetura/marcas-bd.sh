#!/usr/bin/env bash
# pre-commit hook (df-iy12): marcas.py --bd when arquitetura/ is committed; fails the commit on a mark
# that names a closed or unknown bead. Fails open, with a skip line, when bd is not on PATH (CI).
set -euo pipefail
if ! command -v bd >/dev/null 2>&1; then
  echo "marcas: --bd check skipped (bd not on PATH)"
  exit 0
fi
exec "${PYTHON:-python3}" "${0%/*}/marcas.py" --bd
