# Peta Jalan `ocr-arab`

Tujuan: mesin OCR PDF/citra Arab → Word (`.docx`) & teks terstruktur yang maksimal kualitasnya, mudah diperbaiki saat ada kekurangan, agnostik terhadap agen AI mana pun, dan siap dibungkus menjadi aplikasi lintas platform (iOS, Android, macOS, Windows, Linux).

## Arsitektur Lintas Platform

```
[PDF / Foto / Scan]
        │
        ▼
  citra.py          (ekstrak/render cropbox-aman, belah 2-up RTL, pangkas adaptif, pita, lipat)
        │
        ▼
  model.py          (adaptor provider vision; satu-satunya modul jaringan; resolusi & thinking)
        │
        ▼
  kitab.py + skema.py   (JSON v2 terversi + manifest.json + profil arab/pegon/dwibahasa/manuskrip)
        │
        ├──► arab.py + ayat.py    (pemeriksa deterministik & verifikasi mushaf — hanya melapor)
        ├──► word.py              (ekspor .docx RTL: replika sesuai PDF [default] & mengalir)
        ├──► epub.py              (EPUB Fixed-Layout persis PDF + sidecar fxl-json; kontrak bersama SYAJARAH)
        ├──► cli.py               (CLI lintas agen & batch kitab besar)
        └──► [Batch 3] ulang + tinjau (re-OCR terarah + UI muraja'ah lokal + API kontrak app)
```

## Tahapan Batch

### Batch 1 — Pondasi Inti, Multi-Kitab & Ekspor Word RTL (Aktif)
- [x] Dokumen jangkar netral multi-agen (`AGENTS.md`, `docs/PLAN.md`).
- [x] Naikkan dependency SDK ke `google-genai>=3.2.0` + tambah `python-docx>=1.1`.
- [x] Kontrak data portabel JSON v2 + `manifest.json` (`skema.py`), tetap kompatibel v1 (`matan`/`hamisy`).
- [x] Perkuat `model.py`: `resolusi='high'` default (`ultra_high` didukung), `thinking_level`, pelacakan token `usage`, validasi respons & retry 429 + jitter.
- [x] Perkuat `citra.py` berdasarkan sampel nyata koleksi kitab (`~/Downloads/kitab`):
  - Perbaikan `halaman_pdf` untuk `cropbox != mediabox`, multi-strip image, 1-bit JBIG2/CCITT, dan layer `1x1` background.
  - Perbaikan bug `pita()` agar kebal garis bingkai vertikal dan debu.
  - Pangkas putih adaptif (aman untuk kertas kuning maupun halaman kosong).
  - Belah halaman ganda 2-up (`--belah ya|otomatis`) urutan kanan→kiri (RTL) + `lipat()`.
  - `periksa_pdf()` (`ocr-arab cek-pdf`) + padding nomor halaman dinamis (>999 halaman).
- [x] Dukungan profil naskah: `arab`, `pegon` (Jawi/Pegon Melayu-Jawa), `dwibahasa`, `manuskrip`.
- [x] Ekspor Word `.docx` RTL penuh (`word.py`): mode bawaan `replika` (ukuran kertas, 1 halaman scan = 1 halaman Word, tata letak sesuai PDF, syair 2 kolom `w:bidiVisual`, tabel RTL, catatan tepi, hamisy kanan) + mode `mengalir` + `ekstrak_teks_docx`.
- [x] CLI lengkap: `cek-pdf`, `siapkan`, `baca` (termasuk `--pekerja`), `gabung`, `word`, `periksa` (termasuk `.docx`/`.json`).

### Batch 2 — Pemeriksa Lebih Tajam & Pengukuran Akurasi Kuantitatif
- [x] Deteksi teks Arab terbalik, Presentation Forms, dan ToUnicode rusak pada PDF digital (`pdf.analisis_lapisan_teks` → `ocr-arab cek-pdf` teks & `--json`).
- [x] Cek catatan kaki timpang (nomor rujukan `(١)` di matan vs butir di hamisy) di `arab.py` & `kitab.py`.
- [x] Cek kontinuitas nomor halaman antar-JSON di `gabung` → `laporan.md` (loncat/mundur/ganda).
- [x] Validasi rujukan `[سورة: آية]` (nama surah & batas jumlah ayat dari mushaf) di `ayat.py`.
- [x] Alat ukur akurasi `ocr-arab ukur <hasil> <pembanding>` (CER, WER, DER harakat, top-10 selisih terbesar, `--abaikan-harakat`, `--json`) di `ukur.py`.
- [x] Isolasi seluruh pemanggilan `pymupdf` ke modul adaptor tunggal `pdf.py` (siap ditukar ke `pypdfium2`/PDFKit).
- [ ] Ukur baseline nyata pada 5–10 halaman sampel kitab berpembanding (Tibyan & sampel `~/Downloads/kitab`).

### Batch 3 — Siklus Perbaikan Kekurangan & Jembatan Aplikasi Lintas Platform
- [x] Batch 3a — Setelan jenis konversi dua arah (`ocr-arab ubah`, `baca --keluaran`, ekspor PDF/PNG RTL di `pdf.py`), setelan `--kategori` kitab & lapisan blok (`matan`/`syarah`/`hasyiah`), dan pengenalan sisi halaman deterministik (`citra.taksir_sisi`, `--sisi`, ringkasan `cek-pdf`, margin cermin Word `replika`).
- [x] Batch 3b — Lapisan pada `tepi` (kategori berlapis), aturan kategori berlapis untuk ta'liq & ayat, urutan `matan → syarah → hasyiah` pada Word `mengalir`, serta `taksir_sisi` untuk halaman berbingkai.
- [x] Batch 3c — Matan inline berpenanda kurung (`--penanda-matan`), pembedaan di Word/MD/`ukur`/`laporan.md`, pembacaan nomor halaman ragu `⟦…⟧` di `periksa_kontinuitas_halaman`, serta pelaporan dugaan salah cetak (`--tandai-salah-cetak`).
- [x] Batch 3d — `ocr-arab ulang <folder>` — re-OCR terarah hanya pada halaman berperingatan (`ultra_high`, model lebih kuat, prompt audit terfokus, diff sebelum/sesudah di `ulang/laporan-ulang.md`, `--terapkan` dengan cadangan).
- [ ] `ocr-arab tinjau <folder>` — antarmuka muraja'ah lokal side-by-side (gambar scan zoomable ↔ teks RTL editable + klik pilih A/B + klik salin mushaf + auto-rebuild JSON/MD/TXT/DOCX).
- [x] Batch 4 — PDF bisa-dicari (`pdf-cari`), server HTTP lokal (`ocr-arab layani` di `layanan.py`), server MCP stdio (`ocr-arab mcp` di `mcp_server.py`), dan pemasangan global (`scripts/pasang-global.sh`).

### Batch 5 — EPUB Fixed-Layout & Sidecar FXL (koordinasi dengan SYAJARAH Reader)
- [x] Kontrak bersama v1 `docs/KONTRAK-EPUB-FXL.md` (paket EPUB FXL, CSS lapisan teks, sidecar `fxl-json`, label sumber teks).
- [x] `epub.py`: penaksir posisi baris dari citra halaman (terukur), pengemas EPUB 3 *pre-paginated*, sidecar; `pdf.baris_teks_pdf` untuk PDF digital.
- [x] Format `epub-fxl` & `fxl-json` di `ubah --ke`, `baca --keluaran`, `gabung --keluaran`, dan tool MCP `ubah`; `ubah --lapisan-teks otomatis|pdf|ocr` (PDF digital sehat tanpa model).
- [ ] Ukur taksiran baris pada scan kitab nyata berpembanding dan buka hasilnya di Syajarah Reader (perangkat).
- [ ] Backlog kontrak Bagian 8: EPUB reflowable RTL dari JSON v2, `pdf-cari` berposisi taksiran, bbox baris dari model vision, isyarat ujung paragraf (dwibahasa/tabel), endpoint `layani`.
