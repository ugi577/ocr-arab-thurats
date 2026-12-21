#!/usr/bin/env bash
# Kemas folder skill/ocr-arab-thurats menjadi ZIP untuk marketplace skill (mis. Agensi).
# Keluaran: dist/ocr-arab-thurats-skill.zip (folder dist/ diabaikan git).
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR/skill"
mkdir -p "$REPO_DIR/dist"
rm -f "$REPO_DIR/dist/ocr-arab-thurats-skill.zip"
chmod +x ocr-arab-thurats/scripts/*
zip -rq -X "$REPO_DIR/dist/ocr-arab-thurats-skill.zip" ocr-arab-thurats -x '*.DS_Store' '*/__pycache__/*'
echo "$REPO_DIR/dist/ocr-arab-thurats-skill.zip"
