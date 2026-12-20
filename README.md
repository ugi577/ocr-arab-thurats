# ocr-arab-thurats

OCR for classical Arabic books (*kutub turāth*): scanned PDFs and page photos → **right-to-left Word (`.docx`)**, Markdown, plain text, structured JSON, and fixed-layout EPUB.

Bahasa Indonesia: [README.id.md](README.id.md)

A vision model reads the page; deterministic checkers then point at the places that are easy to get wrong (harakat, dotted letters, Qur'an quotations, numbers). **The output is material for proofreading (*murājaʿa*), not a finished text.** Every item in `laporan.md` should be checked against the page image.

## Why

General OCR engines do poorly on classical Arabic print: full vowelling, commentary layouts (matn / sharḥ / ḥāshiya), margin notes, two-column poetry, Jawi/Pegon script. This tool is built for those books:

- **Layout-aware output.** By default one PDF page becomes one Word page with the same paper size, running heads, page numbers, poetry columns, RTL tables, and the footnote apparatus below the rule.
- **Never silently "corrects" the text.** `arab.rapikan` only removes invisible characters and unifies encodings. `periksa`, `banding`, and `ayat.verifikasi` only report. Fixes always go back to the image or to a human.
- **Qur'an verses are verified, never OCR'd.** Quoted verses are checked against a digital mushaf you provide (`$OCR_ARAB_MUSHAF`).
- **Two readers, one diff.** `--kedua` reads every page with a second model and records where they disagree.
- **Model-agnostic.** Gemini, Claude, or OpenAI over API; or the Claude Code, Codex, Antigravity, and OpenCode CLIs on a subscription; or any AI agent working from a generated `TUGAS.md`, with no API at all.
- **Measurable.** `ukur` computes CER, WER, and harakat error rate (DER) against a reference text. `sintetis` builds synthetic Arabic benchmarks.

Profiles: classical Arabic, Jawi/Pegon (`چ ڠ ڤ ڬ ݢ ڽ ۏ`), bilingual translations, and manuscripts. Categories include mushaf, hadith, matn, sharḥ, and ḥāshiya.

## Install

The command-line tool is `ocr-thurats` (the older name `ocr-arab` still works) and the Python package is `ocr_arab`.

```bash
pip install ocr-arab-thurats            # or: uv tool install ocr-arab-thurats
```

From source:

```bash
git clone https://github.com/ugi577/ocr-arab-thurats.git && cd ocr-arab-thurats
python3 -m venv .venv
.venv/bin/pip install -e .
# optional extras: claude, openai, mcp, weasyprint, semua (all)
```

Put API keys outside the repo, in environment variables or `~/.config/ocr-arab/env`:

```
GEMINI_API_KEY=...
```

## Quick start

```bash
ocr-arab cek-pdf book.pdf                     # scanned or digital? is the text layer healthy? (no API)
ocr-arab baca book.pdf -o out/ --halaman 1-20 --kitab "صحيح البخاري"
ocr-arab periksa text.md                      # check any Arabic text (no API)
ocr-arab gabung out/                          # rebuild Word/MD/TXT after you edit the JSON (no API)
ocr-arab ubah out/ -o book.epub --ke epub-fxl # fixed-layout EPUB with a selectable text layer
```

`baca` writes per-page JSON (it resumes after interruption), `manifest.json`, `hasil.docx`, `hasil.md`, `hasil.txt`, and `laporan.md`, the list of places to review.

| Command | What it does |
|---|---|
| `cek-pdf` | Analyse a PDF: scan/digital, page size, 2-up spreads, crop box, Arabic text-layer health |
| `siapkan` | Prepare page images and `sumber.json` for an agent to read (no API) |
| `baca` | OCR through a vision model → JSON + Word + Markdown + text + report |
| `ulang` | Re-read only the pages that raised warnings, with a before/after diff |
| `ubah` | Convert both ways: PDF/photo → Word/text, or Word/text/JSON → PDF/PNG/Word/text |
| `gabung`, `word` | Re-check edited JSON and rebuild the outputs |
| `periksa` | Report suspicious spots in Arabic text (`.md`, `.txt`, `.docx`, `.json`) |
| `ukur` | CER / WER / DER against a reference |
| `sintetis` | Build a synthetic Arabic dataset and benchmark (PDF + PNG + ground truth) |
| `kontrak` | Export the shared JSON contract: transcription rules, schema v2, prompt templates |
| `layani` | Local HTTP API (default `127.0.0.1:8765`) |
| `mcp` | MCP server over stdio |

Full documentation of every option (in Indonesian) is in [README.id.md](README.id.md).

## Use from code

```python
from ocr_arab import arab, ayat, citra, kitab, word
laporan = arab.periksa(teks)   # report only, never changes the text
```

Architecture: the deterministic core (`skema`, `arab`, `ayat`, `citra`, `kitab`, `word`, `epub`) never touches the network. `model.py` is the only module that does, so the core can sit behind a desktop sidecar, an HTTP API, or a mobile app. `app/` contains an experimental Capacitor (Android) client.

## Privacy

Every reading path sends page images to a model provider. Do not use it on documents that contain personal data.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests
```

The tests never call the network; they use fake clients. The sample scans in `tests/data` come from the public-domain Leiden edition of *Ṣaḥīḥ al-Bukhārī* (1862); see `tests/data/SUMBER.md`.

## Contributing

Help is welcome, especially from people who read classical Arabic, Jawi, or Pegon: test pages from public-domain books, reports of misread letters or layouts, English translations of the docs, and code. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the issues labelled [`good first issue`](https://github.com/ugi577/ocr-arab-thurats/labels/good%20first%20issue).

## License

MIT, see [LICENSE](LICENSE). One required dependency, [PyMuPDF](https://pymupdf.readthedocs.io/), is AGPL-3.0. If you redistribute a bundle that includes it, its terms apply to that bundle.

## Credit

Created by **ahmadbs · [Syajarah](https://syajarah.com)** (kontak@syajarah.com). Copyright (c) 2026 ahmadbs (Syajarah).

You may use, modify, and sell this software. The MIT License requires that the copyright notice and license text above stay in every copy or substantial portion of it, including forks and derived apps. Please keep [NOTICE](NOTICE) as well and, if your app has an "About" or credits screen, mention: *"OCR engine: ocr-arab-thurats by ahmadbs (Syajarah)"*.
