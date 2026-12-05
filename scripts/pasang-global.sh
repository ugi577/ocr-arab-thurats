#!/usr/bin/env bash
set -euo pipefail

# Pasang ocr-arab secara global tanpa sudo:
# - venv terisolasi di ~/.local/share/ocr-arab (bisa diubah via --prefix / OCR_ARAB_VENV)
# - pip install -e <repo> --only-binary pymupdf
# - symlink ocr-arab ke /usr/local/bin (jika bisa ditulis tanpa sudo) atau ~/.local/bin

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX=""
EXTRAS="${OCR_ARAB_EXTRAS:-}"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --prefix)
            PREFIX="${2:?--prefix butuh jalur direktori}"
            shift 2
            ;;
        --extras)
            EXTRAS="${2:?--extras butuh daftar ekstra, mis. semua}"
            shift 2
            ;;
        -h|--help)
            cat <<'EOF'
Pemakaian: scripts/pasang-global.sh [--prefix DIR] [--extras EKSTRA]

Opsi:
  --prefix DIR     Pasang venv di DIR/share/ocr-arab dan symlink di DIR/bin
  --extras EKSTRA  Ekstra pip opsional (mis. semua, claude, openai, mcp)
EOF
            exit 0
            ;;
        *)
            echo "Opsi tidak dikenal: $1" >&2
            exit 2
            ;;
    esac
done

if ! command -v python3 >/dev/null 2>&1; then
    echo "Galat: python3 tidak ditemukan di PATH." >&2
    exit 1
fi

if [[ -n "$PREFIX" ]]; then
    VENV_DIR="${PREFIX}/share/ocr-arab"
    BIN_DIR="${PREFIX}/bin"
else
    VENV_DIR="${OCR_ARAB_VENV:-${HOME}/.local/share/ocr-arab}"
    if [[ -n "${OCR_ARAB_BIN:-}" ]]; then
        BIN_DIR="$OCR_ARAB_BIN"
    elif [[ -d /usr/local/bin && -w /usr/local/bin ]]; then
        BIN_DIR="/usr/local/bin"
    else
        BIN_DIR="${HOME}/.local/bin"
    fi
fi

echo "Membuat venv di: $VENV_DIR"
python3 -m venv "$VENV_DIR"

TARGET="$REPO_DIR"
if [[ -n "$EXTRAS" ]]; then
    TARGET="${REPO_DIR}[${EXTRAS}]"
fi

echo "Memasang paket dari: $TARGET"
"${VENV_DIR}/bin/pip" install -e "$TARGET" --only-binary pymupdf

mkdir -p "$BIN_DIR"
ln -sf "${VENV_DIR}/bin/ocr-arab" "${BIN_DIR}/ocr-arab"
echo "Symlink dibuat: ${BIN_DIR}/ocr-arab -> ${VENV_DIR}/bin/ocr-arab"

case ":${PATH}:" in
    *":${BIN_DIR}:"*) ;;
    *)
        echo "Catatan: ${BIN_DIR} belum ada di PATH. Tambahkan ke shell Anda:"
        echo "  export PATH=\"${BIN_DIR}:\$PATH\""
        ;;
esac
