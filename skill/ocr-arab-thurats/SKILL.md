---
name: ocr-arab-thurats
description: Turns scanned classical Arabic books (kutub turath) and page photos into right-to-left Word, Markdown, plain text, JSON and fixed-layout EPUB, with checkers that list every spot to proofread. Use it when someone wants to OCR, transcribe, digitize or convert an Arabic kitab, a Jawi or Pegon text, a sharh or hashiya page, or a scanned Arabic PDF into an editable document.
when_to_use: OCR an Arabic PDF or photo, transcribe a kitab page, digitize a classical Arabic book, convert a scanned Arabic PDF to Word or EPUB, proofread Arabic OCR output, check harakat or Qur'an quotations in Arabic text.
argument-hint: "<book.pdf | page.png | folder> [pages, e.g. 1-10]"
---

# ocr-arab-thurats

OCR for classical Arabic print: full vowelling (harakat), matn / sharh / hashiya layouts,
margin notes, two-column poetry, RTL tables, Jawi and Pegon letters.

**You (the agent) read the page images yourself with your own vision.** No API key, no
extra account and no per-page cost. The local tool only prepares the images, gives you
the transcription rules and the JSON schema, then builds the documents and runs the
checkers.

Engine: [ocr-arab-thurats](https://github.com/ugi577/ocr-arab-thurats) (MIT) by
ahmadbs (Syajarah), installed from PyPI by `scripts/setup.sh`.

## Before you start

1. **Privacy.** The page images go to the model you are running on. Do not process
   documents that hold personal data (names, ID numbers, phone numbers, photos of
   people). Ask the user if you are unsure.
2. **Network use (disclosed).** `scripts/setup.sh` downloads the `ocr-arab-thurats`
   package and its dependencies (Pillow, PyMuPDF, python-docx, google-genai) from PyPI
   once, into a private virtual environment. Nothing else in this skill touches the
   network. Page images are never uploaded anywhere by the tool in this workflow.
3. **Requirements.** Python 3.11 or newer.

## Setup (once)

```bash
bash scripts/setup.sh            # prints the path of the ocr-thurats command
```

Then use `scripts/ocr-thurats` (a wrapper around that private install) for every command
below. If `ocr-thurats` or `ocr-arab` is already on the PATH, you may use it directly.
On Windows without bash: `py -m venv .ocr && .ocr\Scripts\pip install ocr-arab-thurats==0.2.1`
and call `.ocr\Scripts\ocr-thurats`.

## Workflow

### 1. Look at the input (optional, fast)

```bash
scripts/ocr-thurats cek-pdf book.pdf
```

Reports whether the PDF is a scan or has a text layer, page size, and two-page spreads.
If the PDF already has a healthy Arabic text layer, tell the user: OCR may not be needed.

### 2. Prepare page images and the task file

```bash
scripts/ocr-thurats siapkan book.pdf -o work/ --halaman 1-10 --belah otomatis \
  --kitab "<book title>" [--profil arab|pegon|dwibahasa|manuskrip] \
  [--kategori umum|mushaf|hadits|matan|matan_syarah|matan_syarah_hasyiah|syarah|hasyiah]
```

- `--halaman` picks pages (e.g. `1-10`, `3,5,9`). Work in batches of about 10 pages.
- `--belah otomatis` splits two-up spreads (right page first).
- Photos or a folder of images work too: `siapkan page1.jpg page2.jpg -o work/`.

`work/` now holds the page PNGs, `sumber.json` and **`TUGAS.md`**.

### 3. Transcribe each page (your part)

Open `work/TUGAS.md`. It is written in Indonesian; the English summary of its rules is in
[references/transcription-rules.md](references/transcription-rules.md), and the JSON
fields are explained in [references/page-json.md](references/page-json.md).
`TUGAS.md` is the authority if the two ever differ.

For every line in its page list:

1. View the image (all numbered pieces `-1`, `-2`, … top to bottom make one page).
2. Write `work/<name>.json` following the schema, plus `"meta": {"model": "<your model name>"}`.
3. Never overwrite a JSON file that already exists; continue from the first missing page.

Hard rules (the whole value of the tool depends on them):

- Copy exactly what is printed, letter by letter. Do not correct, complete, summarise
  or translate. Printer's errors stay as printed.
- Write only the harakat that are printed. Never add vowels to unvowelled text.
- Never complete a verse, hadith or line of poetry from memory.
- Any word you are not sure of goes inside `⟦…⟧`; an unreadable word is `⟦؟⟧`.
  Ten `⟦…⟧` marks are better than one invented word.

### 4. Build the documents

```bash
scripts/ocr-thurats gabung work/                       # hasil.docx, hasil.md, hasil.txt, laporan.md
scripts/ocr-thurats gabung work/ --keluaran docx,md,txt,epub-fxl   # add a fixed-layout EPUB
```

Useful options: `--mode mengalir` (flowing text instead of a page-by-page replica),
`--ukuran A5|B5|A4`, `--font "<font installed on the machine>"`, `--kategori`, `--profil`.

### 5. Report and proofread

Give the user the output files and the items in `work/laporan.md`. Every item there must be
checked against the page image. The checkers **only report**; they never change the text.
To fix a reading, look at the image again, edit that page's JSON, and run `gabung` again.

Other checks, all offline:

```bash
scripts/ocr-thurats periksa work/hasil.docx           # suspicious spots in any Arabic text
scripts/ocr-thurats periksa text.docx --profil pegon  # Jawi / Pegon text
scripts/ocr-thurats ukur work/hasil.txt reference.txt # CER / WER / harakat error rate
```

Qur'an quotations are never OCR'd into a "corrected" form. To verify them, the user must
supply their own digital mushaf JSON file and pass `--mushaf <file>` (or set
`OCR_ARAB_MUSHAF`). This skill does not ship any Qur'an text.

See [references/commands.md](references/commands.md) for every command.

## Self-test

```bash
scripts/ocr-thurats siapkan assets/sample-page.png -o /tmp/ocr-selftest --kategori hadits --kitab "صحيح البخاري"
```

Transcribe the one page, run `gabung`, and compare. The sample is a page of the
public-domain Leiden edition of Sahih al-Bukhari (1862).

## Optional: API mode

If the user already has their own Gemini, Claude or OpenAI API key and wants unattended
runs, `scripts/ocr-thurats baca book.pdf -o out/ --model <model>` reads the pages through
that API (key from an environment variable). This sends page images to that provider and
is billed to the user's own key. The default workflow above needs none of this.

## Licence and credit

The engine is MIT licensed. Keep the copyright notice. Suggested credit line:
"OCR engine: ocr-arab-thurats by ahmadbs (Syajarah)". Contact: admin@syajarah.com.
PyMuPDF, a dependency installed from PyPI, is AGPL-3.0; this skill does not bundle it.
