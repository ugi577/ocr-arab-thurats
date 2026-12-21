#!/usr/bin/env bash
# Install the ocr-arab-thurats engine once, into a private virtual environment.
# Network: downloads ocr-arab-thurats and its dependencies from PyPI. Nothing else.
set -euo pipefail

VERSION="${OCR_THURATS_VERSION:-0.2.1}"
HOME_DIR="${OCR_THURATS_HOME:-$HOME/.local/share/ocr-thurats-skill}"
VENV="$HOME_DIR/venv"

PY=""
for c in python3.13 python3.12 python3.11 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
    PY="$c"; break
  fi
done
if [[ -z "$PY" ]]; then
  echo "Python 3.11 or newer is required." >&2
  exit 1
fi

if [[ -x "$VENV/bin/ocr-thurats" ]] && "$VENV/bin/python" -c "import importlib.metadata as m, sys; sys.exit(0 if m.version('ocr-arab-thurats') == '$VERSION' else 1)" 2>/dev/null; then
  echo "$VENV/bin/ocr-thurats"
  exit 0
fi

mkdir -p "$HOME_DIR"
"$PY" -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet --only-binary pymupdf "ocr-arab-thurats==$VERSION"
echo "$VENV/bin/ocr-thurats"
