# Changelog

## Unreleased

- Agent skill package in `skill/ocr-arab-thurats/` (SKILL.md, setup script, English references) for skill marketplaces; `scripts/buat-zip-skill.sh` builds the ZIP.

## 0.2.1 (21 December 2026)

- New command name `ocr-thurats`; `ocr-arab` still works as an alias.
- Package metadata for PyPI (`pip install ocr-arab-thurats`), CONTRIBUTING guide, issue templates, and a release workflow.

## 0.2.0 (5 December 2026)

- First public release: OCR of classical Arabic pages to RTL Word, Markdown, text, JSON v2, and fixed-layout EPUB; deterministic checkers; CER/WER/DER measurement; local HTTP API and MCP server.
- `requires-python >= 3.11` (needed by `google-genai` 3.x).
