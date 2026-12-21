# Commands

All commands run as `scripts/ocr-thurats <command>` (alias `ocr-arab`). Add `-h` to any
command for its full options. Only `baca` and `ulang` call a model API, and only when the
user chooses API mode with their own key.

| Command | Network | What it does |
|---|---|---|
| `cek-pdf <pdf>… [--json]` | no | Scan or digital, page size, two-up spreads, crop box, Arabic text-layer health |
| `siapkan <pdf\|image\|folder>… -o DIR` | no | Page images + `sumber.json` + `TUGAS.md` for the agent to read |
| `gabung <dir>` | no | Re-check the page JSON and build `hasil.docx`, `hasil.md`, `hasil.txt`, `laporan.md` (`--keluaran docx,md,txt,pdf,pdf-cari,png,epub-fxl,fxl-json`) |
| `word <dir\|file.json> -o OUT.docx` | no | RTL Word export only |
| `ubah <input>… -o OUT --ke …` | no for text→document; yes for image→text (API mode) | Convert both ways; a digital PDF → `epub-fxl` needs no OCR |
| `periksa <file>…` | no | Report suspicious spots in Arabic text (`.md`, `.txt`, `.docx`, `.json`); `--profil pegon` for Jawi/Pegon; `--mushaf FILE` to verify Qur'an quotes |
| `ukur <result> <reference>` | no | CER, WER and harakat error rate (DER); `--abaikan-harakat` |
| `sintetis <input> -o DIR` | no | Synthetic Arabic benchmark pages with ground truth |
| `kontrak` | no | Export the shared JSON contract (rules, schema v2, prompt templates) |
| `baca <input>… -o DIR --model M` | yes (user's own key) | OCR through Gemini / Claude / OpenAI API |
| `ulang <dir> [--terapkan]` | yes (user's own key) | Re-read only pages with warnings and show a before/after diff |

## What `periksa` and `laporan.md` flag

`⟦…⟧` doubtful words, unbalanced brackets, doubled harakat or shadda, Latin or foreign
script, mixed digit systems, repeated words, tanwin in the middle of a word, ة / ى in the
middle of a word (a missing space), and a single detached letter after a non-joining
letter (a false space). They only report; nothing is changed.

## Output files

- `hasil.docx`: right-to-left Word. Default `--mode replika` keeps one printed page per Word
  page with the same paper size, running heads, page numbers, poetry columns and footnotes.
  `--mode mengalir` gives flowing text.
- `hasil.md`, `hasil.txt`: text with page markers.
- `manifest.json`: index and metadata of the whole document.
- `laporan.md`: the list of places to check against the image.
- `hasil-fxl.epub`: fixed-layout EPUB, each page the original image with an invisible,
  selectable and searchable text layer.
