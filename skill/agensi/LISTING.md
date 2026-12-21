# Bahan listing Agensi — ocr-arab-thurats

Belum didaftarkan, belum ada balasan ke email Agensi. Langkah itu menunggu keputusan Ahmed.

## Paket

- Folder skill: `skill/ocr-arab-thurats/` (SKILL.md, scripts/, references/, assets/, LICENSE, NOTICE).
- ZIP: `bash scripts/buat-zip-skill.sh` → `dist/ocr-arab-thurats-skill.zip` (±130 KB).
- Cara kerja: agen pembeli sendiri yang membaca gambar halaman (jalur `siapkan` → `TUGAS.md` → `gabung`).
  Tidak ada API key, tidak ada biaya per halaman untuk Ahmed maupun pembeli. Mode API (`baca`) hanya
  opsional dan memakai kunci pembeli sendiri.
- Diuji 21 Des 2026 di Linux, Python 3.13: `setup.sh` memasang `ocr-arab-thurats==0.2.1` dari PyPI,
  `siapkan` + `gabung` + `periksa` jalan pada halaman contoh, keluaran docx/md/txt/epub-fxl terbentuk.
  Belum diuji di macOS/Windows dan belum diuji oleh agen selain Claude.

## Lisensi & isi

- Kode: MIT, hak cipta ahmadbs (Syajarah). Boleh dijual; NOTICE dan LICENSE ikut di ZIP.
- Tidak ada font KFGQPC, teks mushaf, teks Bayaanul, atau data santri di paket. Verifikasi ayat hanya
  bila pembeli menyediakan berkas mushaf sendiri (`--mushaf`).
- Contoh halaman: Ṣaḥīḥ al-Bukhārī edisi Leiden 1862 (domain publik).
- PyMuPDF (AGPL-3.0) tidak dibundel; dipasang pembeli dari PyPI.

## Catatan dari halaman agensi.io/sell (dibaca 21 Des 2026)

- Skill = SKILL.md + berkas pendukung dalam ZIP; ada pemindaian keamanan + tinjauan AI 24–48 jam.
- "No undisclosed network calls": unduhan PyPI di `setup.sh` sudah disebut di SKILL.md.
- "Repackaged free skills are rejected": mesinnya gratis di GitHub/PyPI. Ahmed pemilik aslinya, tapi
  peninjau bisa menilainya sebagai paket ulang bila dijual berbayar.
- Bagi hasil 70% untuk kreator. Skill berbayar perlu KYC dan metode payout. Untuk Indonesia (di luar
  EEA/UK/AS/Kanada dll.) payout dibayar dalam USDC di Solana lewat Zoneless, minimal $3,50.

## Usulan harga

Keputusan Ahmed (21 Des 2026): **gratis**.

- Kode yang sama gratis di GitHub dan PyPI, jadi harga berbayar mudah dinilai "paket ulang" dan
  pembeli bisa mendapatkannya tanpa membayar.
- Gratis tidak butuh KYC dan payout kripto.
- Nilainya: jangkauan (klaim Agensi 215rb pengunjung/bulan), kredit "Syajarah", dan masukan dari
  pemakai Arab/Jawi/Pegon.
- Bila tetap ingin berbayar: $4,99 sekali beli (sekitar Rp80rb), bersih ±$3,49 per penjualan setelah
  potongan 30%. Langganan bulanan tidak cocok untuk alat yang berjalan di komputer pembeli.

---

## Listing copy (English, paste into Agensi)

**Name:** ocr-arab-thurats

**Price:** Free

**Tagline:** OCR for classical Arabic books, read by your own agent, with checkers for proofreading.

**Short description:**
Turns scanned classical Arabic books (kutub turath) and page photos into right-to-left Word,
Markdown, text, JSON and fixed-layout EPUB. Your agent reads the pages with its own vision, so no
API key and no per-page cost; deterministic checkers then list every spot to proofread.

**Description:**
General OCR engines struggle with classical Arabic print: full harakat, matn / sharh / hashiya
layouts, margin notes, two-column poetry and Jawi/Pegon letters. This skill is built for those books.

- Your agent reads each page under strict copy-exactly rules: no silent corrections, only printed
  harakat, doubtful words marked ⟦…⟧, no completing verses or hadith from memory.
- Layout-aware Word output: one printed page per Word page, same paper size, running heads, page
  numbers, poetry columns, RTL tables and footnotes. Or flowing text, Markdown, plain text, JSON.
- Fixed-layout EPUB: the original page image with a selectable, searchable text layer.
- Offline checkers flag likely OCR errors (tanwin mid-word, missing spaces before ة/ى, detached
  letters, doubled harakat, stray Latin, mixed digits) and only report, never change the text.
- Profiles for classical Arabic, Jawi/Pegon, bilingual books and manuscripts; categories for
  mushaf, hadith, matn, sharh and hashiya with layer tagging.
- Measure quality with CER, WER and harakat error rate against a reference text.

**Requirements:** Python 3.11+, an agent that can read images and run shell commands (Claude Code,
Codex, Cursor and similar). The setup script installs the open-source engine from PyPI once.

**Privacy:** page images are read by the model your agent runs on. Do not use it on documents
with personal data.

**Tags:** arabic, ocr, rtl, docx, epub, islamic-studies, manuscripts, jawi, transcription, proofreading

**Author:** ahmadbs · Syajarah — admin@syajarah.com — https://github.com/ugi577/ocr-arab-thurats
