#!/usr/bin/env bash
# FamilyShrub launcher.
# Usage: familyshrub [file.ged]        -> the FamilyShrub window (your last tree, or that file)
#        familyshrub --check [--online] -> headless checks (--online also tries the live WikiTree API)
set -euo pipefail
HERE="$(dirname "$(readlink -f "$0")")"
PY="${FAMILYSHRUB_PYTHON:-python3}"
case "${1:-}" in
  --check) shift; QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-offscreen}" exec "$PY" "$HERE/_familyshrub_check.py" "$@" ;;
  *)       exec "$PY" "$HERE/familyshrub.py" "$@" ;;
esac
