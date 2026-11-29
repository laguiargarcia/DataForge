#!/usr/bin/env bash
# pre-commit hook (df-iy12): marcas.py --bd when arquitetura/ is committed; fails the commit on a mark
# that names a closed or unknown bead. Fails open, with a skip line, when bd is not on PATH (CI) or
# when bd fails or times out (marcas exit 2), so a slow bd never blocks a commit.
set -uo pipefail
if ! command -v bd >/dev/null 2>&1; then
  echo "marcas: --bd check skipped (bd not on PATH)"
  exit 0
fi
"${PYTHON:-python3}" "${0%/*}/marcas.py" --bd
rc=$?
if [[ "$rc" -eq 2 ]]; then
  echo "marcas: --bd check skipped (bd failed or timed out)"
  exit 0
fi
exit "$rc"
