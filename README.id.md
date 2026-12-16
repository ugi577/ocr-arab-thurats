# ocr-arab-thurats

Perintah CLI: `ocr-arab` · paket Python: `ocr_arab`.

> English: [README.md](README.md)

Mesin OCR PDF/citra Arab → **Word (`.docx`) RTL**, **Markdown**, **teks polos**, dan **JSON terstruktur** untuk semua proyek kitab & aplikasi lintas platform.
Agnostik terhadap agen AI (dapat dipakai agen mana pun, CLI, maupun dibungkus API untuk aplikasi iOS/Android/Desktop).

Model vision membaca; pemeriksa deterministik menunjukkan tempat yang rawan.
**Hasilnya bahan muraja'ah, bukan teks jadi** — setiap butir `laporan.md` wajib dicek ke gambar.

## Pilih alat

| Berkas | Alat |
|---|---|
| PDF yang teksnya digital & benar (cek dulu!) | `ocr-arab cek-pdf berkas.pdf` → bila digital bersih, boleh `markitdown` lalu `ocr-arab periksa` |
| PDF scan, foto halaman, manuskrip, kitab Pegon/Jawi | `ocr-arab baca` |
| Kitab yang ada di Shamela | ambil dari Shamela; scan hanya untuk cek silang |
| Teks Arab dari mana pun (`.md`, `.txt`, `.docx`, `.json`) | `ocr-arab periksa berkas` |
| PDF/scan yang ingin dibaca & diterjemahkan seperti EPUB dengan tata letak persis aslinya | `ocr-arab ubah … --ke epub-fxl` (bagian 2d) |

## Pasang (sekali per mesin)

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
# Opsional: mesin PDF WeasyPrint (juga mendukung CLI `weasyprint` dari Homebrew):
.venv/bin/pip install -e ".[weasyprint]"
```

Atau global dengan `uv`:

```bash
uv tool install --editable /jalur/ke/ocr-arab
```

## Siapa yang membaca gambar — pilih salah satu

| Jalur | `--model` | Butuh |
|---|---|---|
| Langganan Claude (CLI Claude Code) | `langganan:claude` atau `langganan:claude:opus` | `claude` sudah login; **tanpa API key** |
| Langganan Antigravity (CLI `agy`) | `langganan:agy` atau `langganan:agy:gemini-4-neon-high` | `agy` sudah login; **tanpa API key** |
| Codex (CLI `codex`, login ChatGPT gratis/langganan) | `langganan:codex` atau `langganan:codex:<model>` | `codex` login ChatGPT; `OPENAI_API_KEY` dibuang dari env subproses |
| OpenCode model gratis (CLI `opencode`) | `langganan:opencode` (bawaan `opencode/hy4-flash-free`) atau `langganan:opencode:<penyedia/model>` | `opencode`; ditolak bila `cost > 0` |
| Gateway tokenku.ai.id | `tokenku` atau `tokenku:claude-opus-5-5` | `TOKENKU_BASE_URL` (base URL paket) + `TOKENKU_API_KEY`; **tanpa SDK** (HTTP langsung) |
| API Gemini | `gemini-…` (bawaan) | `GEMINI_API_KEY` |
| API Anthropic | `claude-opus-5-5`, `claude-sonnet-5-5`, … | `ANTHROPIC_API_KEY` (atau `ant auth login`) + `pip install -e ".[claude]"` |
| API OpenAI | `gpt-…`, `o4-…` | `OPENAI_API_KEY` + `pip install -e ".[openai]"` |
| Agen di aplikasi (GPT, Claude, Antigravity app) | — | tidak ada: `siapkan` lalu suruh agen mengerjakan `TUGAS.md` (bagian 4) |

`--kedua` boleh beda penyedia (mis. `--model langganan:claude --kedua langganan:agy`): dua mesin yang berbeda
lebih jarang sepakat pada kesalahan yang sama.

Terukur 20 Nov 2026 pada 1 halaman scan Arab: `langganan:claude` ±10 detik, ±11 ribu token;
`langganan:agy` ±165 detik, ±35 ribu token. Jalur langganan memakai kuota langganan, jalur API ditagih per token.

**`langganan:claude` dijaga hanya memakai kuota langganan.** `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, dan
penanda Bedrock/Vertex dibuang dari env subproses `claude`. Keluaran `stream-json` diperiksa tiap halaman.
Panggilan ditolak (tanpa diulang) bila `apiKeySource` bukan `none` (artinya bukan login langganan) atau extra
usage berbayar terpakai (`isUsingOverage`). Status batas `rejected` dilaporkan sebagai "batas langganan Claude
habis".

**Codex dan OpenCode dijalankan tanpa alat.** Gambar dilampirkan langsung, jadi model tak perlu menjalankan
apa pun. Codex: `--sandbox read-only --ephemeral` + `features.shell_tool=false`, `features.unified_exec=false`,
`web_search="disabled"`. OpenCode: `--standalone` + konfigurasi izin `*`/`shell`/`edit`/`webfetch`/`execute`
= `deny`. Tanpa ini (terlihat 28 Nov 2026) model gratis OpenCode menjalankan perintah shell yang diminta teks
prompt, lalu mencoba lewat automation saat shell ditolak. "Usage limit"/"free-limit" dipetakan ke batas habis:
model dilewati dan halaman pindah ke cadangan. Hasil uji model OpenCode gratis 28 Nov: `hy4-flash-free` dan
`deepseek-v4.1-flash-free` membaca halaman gundul dengan benar; `nemotron-3.5-super-vl-free` **mengarang
teks**; `beam-free`, `iceman-free`, `seaglass-alpha-free`, `flint-40b-free` tidak menerima gambar.

**Gateway tokenku** (`tokenku:<model>`) memanggil format Anthropic Messages lewat HTTP langsung (urllib, tanpa
SDK), skema JSON ditegakkan dengan *forced tool*. Satu panggilan vision per halaman — **jauh lebih hemat token
daripada lewat agen** `langganan:opencode` (yang menambah system-prompt + skema tool per tugas). Base URL paket
(mis. `https://api.tokenku.ai.id/<kode>/v1/pkg_<id>`) dan kunci `tku_…` di `~/.config/ocr-arab/env`. Pool token
habis (`insufficient`/`balance`/dsb.) diperlakukan sebagai batas habis → dilewati, halaman pindah ke cadangan.

**Model cadangan.** `OCR_ARAB_MODEL_CADANGAN` (satu model atau daftar dipisah koma, dicoba berurutan) membaca
halaman yang gagal dibaca model utama, mis. saat batas langganan Claude habis. Model yang batas/kuotanya habis dilewati 15 menit (`model.LAMA_TUMBANG`), lalu dicoba
lagi. Halaman hasil cadangan ditandai `[cadangan: …]` di log, `meta.cadangan_dari` di JSON, dan peringatan
"DIBACA MODEL CADANGAN", sehingga `ocr-arab ulang` bisa membacanya ulang dengan model utama setelah pulih.

Kunci API (bila memakai jalur API) ditaruh di luar repo mana pun, di `~/.config/ocr-arab/env`:

```bash
GEMINI_API_KEY=...
ANTHROPIC_API_KEY=...                # hanya untuk jalur API claude-…; tidak pernah dipakai langganan:claude
OPENAI_API_KEY=...
OCR_ARAB_MODEL=langganan:claude      # opsional: model bawaan bila --model tidak diberikan
OCR_ARAB_MODEL_CADANGAN=gemini-4-hydrogen,langganan:codex   # opsional: cadangan berurutan bila model utama gagal
TOKENKU_BASE_URL=https://api.tokenku.ai.id/<kode>/v1/pkg_<id>   # opsional: gateway tokenku (tokenku:<model>)
TOKENKU_API_KEY=tku_...
OCR_ARAB_MUSHAF=/jalur/mushaf-arab.json
```

## Perintah Utama

### 1. Cek PDF dulu (tanpa API)

```bash
ocr-arab cek-pdf kitab.pdf
ocr-arab cek-pdf kitab.pdf --json
```

Melaporkan jumlah halaman, ukuran asli (mm/pt), jenis (`scan` / `digital` / `campuran`), skor kesehatan lapisan teks Arab PDF (sehat, urutan terbalik, Presentation Forms, atau ToUnicode rusak), apakah 2 halaman per lembar (`2-HALAMAN/SPREAD`), ringkasan sisi halaman (`tunggal-kanan`, `tunggal-kiri`, `ganda`), `CROPBOX`, dan saran perintah (`markitdown` bila sehat, `ocr-arab baca` bila rusak/scan).

### 2. Konversi PDF/gambar → Word & Teks

```bash
ocr-arab baca kitab.pdf -o keluar/ --halaman 1-20 --model langganan:claude --kedua langganan:agy --kitab "شرح ابن عقيل"
```

Keluaran di `keluar/`:
- `<nama>-pNNN.json` — data terstruktur v2 per halaman (aman bila terputus; otomatis resume, pakai `--timpa` untuk mengulang)
- `manifest.json` — indeks & metadata seluruh dokumen (ramah agen & aplikasi lintas platform)
- **`hasil.docx`** — **default mode `replika`**: 1 halaman PDF = 1 halaman Word, ukuran kertas & tata letak mengikuti PDF (kepala berjalan, posisi nomor halaman, perataan paragraf, syair 2 kolom RTL, tabel RTL, catatan tepi, hamisy di bawah garis kanan, sorotan kuning untuk `⟦…⟧`)
- `hasil.md` & `hasil.txt` — Markdown dan teks polos bersih
- `laporan.md` — daftar tempat rawan untuk muraja'ah

Opsi penting `baca`:
- `--mode replika|mengalir` — `replika` (bawaan, sama dengan PDF + margin cermin bila sisi diketahui) atau `mengalir` (kontinyu siap edit/layout)
- `--belah tidak|ya|otomatis` — belah halaman ganda 2-up (urutan **kanan dulu lalu kiri** sesuai Arab RTL; `otomatis` memakai detektor `citra.taksir_sisi`)
- `--sisi otomatis|kanan|kiri|ganda` — kenali atau tetapkan sisi halaman (`ganda` = belah 2-up); hasil dicatat di `sumber.json` & `manifest.json`
- `--profil arab|pegon|dwibahasa|manuskrip` — mendukung kitab Arab klasik, Jawi/Pegon Melayu-Jawa (`چ ڠ ڤ ڬ ݢ ڽ ۏ`), kitab terjemahan dwibahasa, dan manuskrip
- `--kategori umum|mushaf|hadits|matan|matan_syarah|matan_syarah_hasyiah|syarah|hasyiah` — aturan khusus jenis kitab, field opsional `lapisan`, dan wajib verifikasi pada `mushaf`
- `--penanda-matan otomatis|ayat|kurung|guillemet|tidak` — bedakan matan inline di dalam paragraf syarah (`otomatis` menangkap `﴿…﴾`; `kurung` menangkap `(…)` kecuali `(قوله …)` di hasyiah & nomor catatan kaki `(١)`; `guillemet` menangkap `«…»`; tersedia di `baca`, `gabung`, `word`, `ubah`, `ukur`)
- `--tandai-salah-cetak` — minta model melaporkan dugaan salah cetak penerbit di `dugaan_salah_cetak` & `laporan.md` (hanya melapor, teks tetap persis cetakan; tersedia di `baca`, `siapkan`, `ubah`, `gabung`, `word`)
- `--keluaran docx,md,txt,pdf` — pilih format keluaran (bawaan `docx,md,txt`; `--tanpa-docx` tetap berfungsi); juga `pdf-cari`, `epub-fxl`, `fxl-json` (bagian 2d)
- `--mesin-pdf otomatis|weasyprint|pymupdf` — pilih mesin PDF (bawaan `otomatis`: memakai WeasyPrint bila tersedia, fallback otomatis ke PyMuPDF; tersedia di `baca`, `ubah`, `gabung`)
- `--sampul`, `--daftar-isi`, `--pengarang "…"` — tambahkan halaman sampul, daftar isi ber-tautan (`فهرس المحتويات`), dan PDF outline/bookmarks otomatis pada `--mode mengalir` (judul dari `--kitab`)
- `--resolusi high|ultra_high|medium|low` — bawaan `high` (detail harakat & titik huruf)
- `--thinking minimal|low|medium|high` — opsional untuk halaman rumit
- `--pekerja 3` — proses paralel multi-halaman untuk kitab tebal
- `--kedua [MODEL]` — baca dua kali dan catat selisihnya (sangat dianjurkan untuk teks berharakat & angka)
- `--font "Traditional Arabic"` / `--warna-ayat marun` / `--bersih` / `--tanpa-docx`

### 2b. Konversi dua arah (`ocr-arab ubah`)

```bash
# PDF / foto → Word & teks (diteruskan ke jalur `baca`, memakai model):
ocr-arab ubah kitab.pdf -o keluar/ --ke docx,md,txt,pdf --kategori matan_syarah --sisi otomatis

# Word / Markdown / Teks / JSON / folder → PDF / PNG / Word / teks (TANPA API):
ocr-arab ubah hasil.md -o hasil_pdf/ --ke pdf,png --ukuran B5
ocr-arab ubah kitab.docx -o kitab.txt --ke txt
```

Arah `docx`/`md`/`txt`/`json`/folder → `pdf`/`png`/`docx`/`md`/`txt` berjalan 100% lokal tanpa API (PDF dibuat dengan WeasyPrint bila tersedia atau PyMuPDF RTL shaping di `pdf.py`; ukuran kertas diambil dari `sumber.json` bila ada atau `--ukuran B5|A4|A5`). Kombinasi yang tidak masuk akal (mis. `.png --ke png`) ditolak dengan galat jelas.

Catatan mutu keluaran (diukur 27 Nov 2026):
- Paragraf berhuruf Latin mayoritas (terjemahan kitab dwibahasa) ditulis kiri-ke-kanan di PDF dan Word; paragraf Arab tetap kanan-ke-kiri.
- Lapisan teks PDF WeasyPrint untuk Arab berharakat dipetakan ulang per glyph dari tabel font (DER ekstraksi ±1–2%). Tanda baca di ujung baris dan urutan angka masih bisa tertukar saat disalin — itu cara pengekstrak PDF menata ulang baris RTL, bukan teks sumbernya. Untuk teks persis, pakai `hasil.md`/`hasil.txt`/`hasil.docx`.
- `pdf-cari` memilih font sistem yang punya semua tanda baca (Arial Unicode / Amiri / Noto Naskh) lalu men-subset-nya, sehingga `(١)`, `«…»`, `[…]` ikut bisa dicari.

### 2c. Generator dataset sintetis & benchmark Arab (`ocr-arab sintetis`)

```bash
# Buat PDF + citra halaman PNG + ground-truth terstruktur dari berkas .txt/.md/.json atau folder:
ocr-arab sintetis kitab.txt -o dataset_uji/ --ukuran A5 --mode mengalir --dpi 200
# Simulasikan scan nyata secara deterministik & cetak ringkasan JSON:
ocr-arab sintetis bab1.md -o dataset_scan/ --degradasi ringan --benih 7 --profil arab --json
```

Menghasilkan `<nama>.pdf` (lewat WeasyPrint), `<nama>-pNNN.png`, `sumber.json`, `manifest.json`, serta sub-folder `gt/` (`gt/<nama>-pNNN.json`, `gt/hasil.md`, `gt/hasil.txt`) sehingga langsung siap diuji dengan `ocr-arab baca` dan diukur akurasinya dengan `ocr-arab ukur`:

```bash
ocr-arab baca dataset_uji/ -o hasil_uji/ --model gemini-4-hydrogen
ocr-arab ukur hasil_uji/ dataset_uji/gt/        # folder lawan folder: teks halaman dibandingkan setara
```

`baca` pada folder dataset membaca citra `<nama>-pNNN.png` (simulasi scan, termasuk `--degradasi`). Halaman `<nama>.pdf` yang namanya sama dilewati dengan peringatan, jadi tiap halaman dibaca sekali. Untuk mengukur render PDF bersih, berikan PDF-nya langsung: `ocr-arab baca dataset_uji/<nama>.pdf -o hasil_bersih/`. (`--halaman` hanya menyaring halaman PDF, bukan berkas citra.)

Pada `--mode mengalir` teks dialirkan ulang, jadi `gt/<nama>-pNNN.json` adalah halaman SUMBER, bukan halaman PNG — bandingkan per dokumen (seperti contoh di atas). Bila ground-truth memuat kepala/nomor halaman dan ingin 1 halaman sumber = 1 PNG, pakai `--mode replika`.

Opsi `sintetis`:
- `--ukuran A5|B5|A4` (bawaan `A5`), `--mode mengalir|replika` (bawaan `mengalir`), `--dpi N` (bawaan `200`)
- `--font "Nama Font"`, `--ukuran-font PT`
- `--degradasi tidak|ringan|sedang` (bawaan `tidak`: rotasi mikro, blur Gaussian, grain/bintik kertas, kontras via Pillow) + `--benih N` (bawaan `42`)
- `--profil arab|pegon|dwibahasa|manuskrip` (bawaan `arab`), `--mesin-pdf weasyprint|pymupdf` (bawaan `weasyprint`), `--json`

### 2d. EPUB Fixed-Layout persis PDF (`epub-fxl`) & sidecar `fxl-json`

Membuat EPUB 3 *fixed-layout*: tiap halaman = gambar halaman asli 1:1 + lapisan teks transparan per baris. Tata letak cetak (matan, garis, hamisy, bingkai) utuh, tetapi teksnya bisa dipilih, dicari, disalin, dan dilempar ke penerjemah seperti EPUB biasa. Kontrak bersama dengan aplikasi SYAJARAH: [`docs/KONTRAK-EPUB-FXL.md`](docs/KONTRAK-EPUB-FXL.md).

```bash
# PDF digital sehat → EPUB tanpa model/API (teks & posisi dari lapisan teks PDF)
ocr-arab ubah kitab.pdf -o kitab.epub --ke epub-fxl

# PDF scan → OCR lewat model, lalu EPUB + sidecar (posisi baris = taksiran)
ocr-arab ubah scan.pdf -o keluar/ --ke epub-fxl,fxl-json --model langganan:claude
ocr-arab baca scan.pdf -o keluar/ --keluaran docx,md,txt,epub-fxl,fxl-json

# Dari folder hasil OCR yang sudah dimuraja'ah (tanpa API)
ocr-arab ubah keluar/ -o kitab.epub --ke epub-fxl
ocr-arab gabung keluar/ --keluaran docx,md,txt,epub-fxl,fxl-json
```

- Keluaran: `hasil-fxl.epub` dan `hasil-fxl.json` (atau berkas `.epub`/`.json` yang disebut di `-o`). Di folder hasil, `hasil-fxl.json` bukan halaman: `gabung`/`ubah`/`word`/`ulang` melewatinya saat dijalankan ulang.
- `--lapisan-teks otomatis|pdf|ocr` (hanya `ubah` dengan masukan satu PDF dan tujuan `epub-fxl`/`fxl-json`): `otomatis` memakai lapisan teks PDF bila ≥ 80% halaman sampel berteks dan lapisannya sehat, selain itu OCR; `pdf` tidak pernah memanggil model (halaman tanpa teks hanya gambar); `ocr` selalu lewat model. Di jalur OCR `-o` adalah folder.
- `--epub-tanpa-harakat` (`baca`, `ubah`, `gabung`; MCP: `epub_tanpa_harakat`): lapisan teks `epub-fxl` dan sidecar `fxl-json` ditulis gundul — harakat, tanda waqaf, dan tatwil dibuang, huruf tidak diubah. Citra halaman dan JSON hasil OCR tetap utuh. Bawaan mati. Berguna bila harakat hasil OCR belum dimuraja'ah (pencarian teks jadi tidak bergantung pada harakat yang mungkin salah).
- Tiap perintah mencetak sumber teks per halaman: `pdf` (posisi tepat), `ocr-taksiran` (teks dari OCR, posisi baris ditaksir dari citra), `kosong` (hanya gambar).
- Folder hasil harus bisa menemukan citra halaman: PNG hasil `siapkan` di folder itu, atau PDF asal (`sumber.berkas`) di folder kerja/folder hasil. Tanpa citra, `epub-fxl`/`fxl-json` ditolak (`ubah`) atau dilewati dengan peringatan (`gabung`).
- Sidecar `fxl-json` dipakai konverter SYAJARAH untuk PDF scan: `./scripts/konversi_pdf_ke_fxl_epub.sh --input scan.pdf --output scan.epub --ocr-json keluar/hasil-fxl.json`.

Posisi baris hasil OCR adalah **taksiran** (OCR tidak membawa koordinat): pita baris dideteksi dari citra halaman, lalu kata dibagi ke pita menurut urutan baca — tak ada kata yang hilang, berubah, atau bertukar urutan. Terukur 27 Nov 2026 terhadap baris asli PDF sintetis (kata di baris yang tepat · dalam jarak satu baris):

| Bahan uji | Tepat | ±1 baris |
|---|---|---|
| 5 halaman Arab (matan berharakat + hamisy), 150 dpi | 89,6% | 98,3% |
| sama, 300 dpi | 91,4% | 99,1% |
| sama, 100 dpi | 85,3% | 92,6% |
| sama, 150 dpi diputar 0,4° + buram | 74,5% | 91,7% |
| 1 halaman dwibahasa bertabel (Arab + Latin) | 33,3% | 80,0% |

Halaman bertabel/dwibahasa berselang-seling, berbingkai dengan kolom tepi, dan syair dua kolom hanya mendapat taksiran kasar; **belum diukur pada scan kitab nyata**. Teks hasil OCR tetap bahan muraja'ah — metadata EPUB mencatat `Unverified — Bukan Tashih`.

### 3. Bangun ulang Word / periksa ulang setelah disunting (tanpa API)

```bash
# Ubah mode replika ↔ mengalir atau ganti font tanpa panggil API lagi:
ocr-arab word keluar/ -o kitab-mengalir.docx --mode mengalir --ukuran B5 --bersih

# Sesudah menyunting <nama>-pNNN.json, cek ulang & perbarui MD/TXT/DOCX/laporan:
ocr-arab gabung keluar/
```

### 3b. Baca ulang terarah halaman berperingatan (`ocr-arab ulang`)

```bash
# Hanya halaman yang punya peringatan di laporan.md dibaca ulang (bawaan ultra_high + prompt audit):
ocr-arab ulang keluar/ --masukan kitab.pdf --model claude-opus-5-5
# Saring jenis peringatan / halaman tertentu:
ocr-arab ulang keluar/ --masukan kitab.pdf --hanya "BEDA BACA,⟦" --halaman 10-20
# Setelah laporan diff dicek ke gambar, terapkan (JSON lama dicadangkan di keluar/ulang/lama/):
ocr-arab ulang keluar/ --masukan kitab.pdf --model claude-opus-5-5 --terapkan
```

Tanpa `--terapkan`, bacaan baru hanya ditulis ke `keluar/ulang/<nama>.json` + `laporan-ulang.md` (peringatan hilang/baru dan tabel selisih kata lama ↔ baru) + `ulang.json`; hasil asli tidak disentuh. Folder hasil `siapkan` tidak perlu `--masukan` (PNG-nya dipakai). Samakan `--belah`/`--dpi` dengan saat `baca` agar nama halaman cocok. Profil, kategori, dan penanda matan diambil dari `manifest.json`.

### 4. Agen mana pun membaca sendiri (tanpa API, tanpa CLI)

```bash
ocr-arab siapkan kitab.pdf -o citra/ --halaman 1-10 --belah otomatis --kitab "شرح ابن عقيل"
```

`citra/` berisi gambar siap-baca, `sumber.json`, dan **`TUGAS.md`**: aturan transkripsi, daftar halaman → gambar,
dan skema JSON. Beri tahu agen (GPT, Claude, Antigravity, di aplikasi mana pun): *"kerjakan citra/TUGAS.md"*.
Agen menulis `<nama>.json` per halaman di folder itu, lalu:

```bash
ocr-arab gabung citra/          # → hasil.docx (replika, ukuran dari sumber.json), hasil.md, hasil.txt, laporan.md
ocr-arab periksa hasil.docx hasil.md
ocr-arab periksa kitab-jawi.docx --profil pegon
```

`periksa` (dan `laporan.md` tiap `baca`/`gabung`) hanya MELAPOR, tidak mengubah teks. Selain ⟦ragu⟧, kurung timpang, harakat/syaddah ganda, huruf Latin/skrip asing, angka campur, dan kata berulang, kini juga galat khas OCR Arab:
- `TANWIN DI TENGAH KATA` («كتٌاب»; «كِتَابًا», «هُدًى», dan alif zaidah Utsmani tidak dilaporkan)
- `ة/ى DI TENGAH KATA` («رحمةالله» — spasi hilang; rasm «هُدَىٰهُمْ» dikecualikan)
- `HURUF TUNGGAL TERPISAH` («و قال», «ا لكتاب» — spasi palsu setelah huruf tak bersambung; «ا هـ» dikecualikan)
- `TANDA BACA LATIN setelah huruf Arab` («قال,» → pastikan ، ؛ ؟; koma di teks Latin tidak dilaporkan)

Profil `pegon` melewati keempatnya (د/ک Jawi memang berdiri sendiri); profil `dwibahasa` melewati cek tanda baca Latin. Diukur 27 Nov 2026: 0 salah-lapor pada seluruh mushaf (6.236 ayat) dan ±1.000 kata kitab Shamela. Halaman berperingatan ini otomatis menjadi sasaran `ocr-arab ulang`.

### 5. Ukur akurasi OCR (CER, WER, DER harakat — tanpa API)

```bash
ocr-arab ukur hasil.md pembanding.txt
ocr-arab ukur hasil.docx pembanding.md --abaikan-harakat --json
ocr-arab ukur keluar/ pembanding.txt --hanya-matan --abaikan-harakat --abaikan-tanda-baca --abaikan-nomor-catatan --satukan-alif
```

Menghitung CER, WER, DER (galat harakat setelah penyelarasan huruf dasar), serta menampilkan 10 selisih terbesar per lokasi. Masukan mendukung folder hasil OCR, `.md`, `.txt`, `.docx`, dan `.json`. Normalisasi bawaan hanya lewat `arab.rapikan`; penyederhanaan tambahan hanya aktif bila diminta eksplisit:
- `--hanya-matan` — ekstrak hanya matan (buang hamisy, catatan tepi, kepala, dan nomor halaman)
- `--abaikan-harakat` — hitung CER/WER tanpa harakat (DER tetap dilaporkan dari teks berharakat)
- `--abaikan-tanda-baca` — abaikan tanda baca (`، . : ؛ ؟ ! « » ( ) [ ] { } - …` dll.) dan tatwil saat menghitung
- `--abaikan-nomor-catatan` — abaikan penanda nomor catatan kaki inline seperti `(١)`, `[٢]`, `(3)`
- `--satukan-alif` — satukan variasi alif (`ٱ أ إ آ` → `ا`)
- `--maks-selisih N` & `--json` — atur jumlah selisih terbesar atau cetak JSON (termasuk `opsi_aktif`)

## Dipakai dari kode / aplikasi lain

```python
from ocr_arab import arab, ayat, citra, epub, kitab, pdf, sintetis, skema, ubah, ukur, word
from ocr_arab.kitab import ATURAN_ARAB          # aturan transkripsi Arab bersama
from ocr_arab.model import baca_json, baca_json_rinci
```

Kontrak data JSON v2 dan `manifest.json` didefinisikan di `src/ocr_arab/skema.py` sehingga dapat langsung dikonsumsi oleh backend API, aplikasi desktop, maupun aplikasi iOS/Android.

## Pakai dari mana saja

### 1. Pemasangan global (dari direktori mana saja)

Jalankan skrip pemasangan agar perintah `ocr-arab` tersedia secara global tanpa `sudo`:

```bash
./scripts/pasang-global.sh
```

Skrip ini membuat venv terisolasi di `~/.local/share/ocr-arab`, memasang paket secara editable (`pip install -e . --only-binary pymupdf`), dan menautkan `ocr-arab` ke `/usr/local/bin` (jika dapat ditulis tanpa `sudo`) atau `~/.local/bin`. Setelah itu `ocr-arab` dapat dipanggil dari folder mana saja:

```bash
cd /jalur/proyek-lain
ocr-arab cek-pdf kitab.pdf
ocr-arab baca kitab.pdf -o keluar/ --keluaran docx,md,txt,pdf-cari
```

### 2. Dari repo atau proyek Python lain

Di dalam virtualenv proyek lain, pasang langsung secara editable tanpa menyalin kode:

```bash
pip install -e /jalur/ke/ocr-arab --only-binary pymupdf
```

### 3. Sebagai server MCP (`ocr-arab mcp`)

`ocr-arab mcp` menjalankan server Model Context Protocol (JSON-RPC 2.0 lewat `stdio`) dengan 7 tool: `cek_pdf`, `baca`, `periksa`, `ukur`, `ubah`, `kontrak`, dan `ulang`.

Contoh konfigurasi klien MCP (Claude Desktop, Cursor, Antigravity, dll.):

```json
{
  "mcpServers": {
    "ocr-arab": {
      "command": "ocr-arab",
      "args": ["mcp"]
    }
  }
}
```

### 4. Sebagai HTTP API lokal (`ocr-arab layani`)

Jalankan server HTTP lokal (bawaan hanya mengikat `127.0.0.1:8765`, mendukung CORS untuk WebView/aplikasi, dan tidak pernah mengembalikan kunci API):

```bash
OCR_ARAB_TOKEN=rahasia-lokal ocr-arab layani --host 127.0.0.1 --port 8765
```

#### Pakai dari HP lewat Wi-Fi

Jalankan server di Mac agar aplikasi Android di folder [`app/`](app/README.md) bisa mengirim foto halaman tanpa menaruh kunci API di HP (Mac bisa memakai `langganan:claude` / `langganan:agy`):

1. **Jalankan server di Mac** (host selain `127.0.0.1`/`localhost` wajib memakai `--token` atau `OCR_ARAB_TOKEN`):

   ```bash
   ocr-arab layani --host 0.0.0.0 --token <rahasia> --model langganan:claude
   # atau memakai Antigravity:
   ocr-arab layani --host 0.0.0.0 --token <rahasia> --model langganan:agy
   ```

   Saat mulai di `0.0.0.0`, server otomatis mencetak URL LAN yang siap dipakai, misalnya:

   ```text
   ocr-arab layani: http://0.0.0.0:8765 · model: langganan:claude (token aktif)
   ocr-arab layani (LAN): http://192.168.1.10:8765
   ```

2. **Isi setelan di aplikasi HP**: buka tab **Setelan**, masukkan **URL server** `http://<IP-Mac>:8765` dan **Token server** `<rahasia>`, lalu tekan **Uji sambungan**. Kunci API di HP tidak perlu diisi.
3. **Catatan jaringan & firewall**:
   - Gunakan mode LAN ini **hanya di jaringan Wi-Fi rumah atau pondok yang tepercaya**.
   - Saat pertama kali menerima sambungan masuk, **firewall macOS** mungkin memunculkan dialog izin — pilih **Allow** agar HP dapat menjangkau port `8765`.
   - Untuk akses dari luar Wi-Fi rumah/pondok, gunakan tunnel terenkripsi seperti Tailscale atau Cloudflare Tunnel (`cloudflared tunnel --url http://127.0.0.1:8765`).

Endpoint yang tersedia:
- `GET /kesehatan` — status server dan versi
- `GET /kontrak` — kontrak JSON bersama (aturan transkripsi, skema v2, templat prompt)
- `POST /cek-pdf` — analisis PDF (multipart/base64) tanpa API
- `POST /baca` — unggah gambar/PDF + setelan → JSON halaman + manifest
- `POST /ubah` — konversi JSON/teks → `docx` / `md` / `txt` / `pdf`

Contoh pemanggilan:

```bash
curl -s http://127.0.0.1:8765/kesehatan
curl -s http://127.0.0.1:8765/kontrak | head -c 200
```

## Batas

- **Jangan untuk berkas berisi data pribadi/santri nyata** — semua jalur (API, CLI langganan, agen di aplikasi) mengirim gambar ke layanan model.
- Mushaf tidak di-OCR — teks Al-Quran selalu diambil dari mushaf digital.
- Verifikasi ayat memakai berkas mushaf JSON yang ditunjuk `$OCR_ARAB_MUSHAF`.

## Uji

```bash
.venv/bin/python -m unittest discover -s tests
```

## Lisensi & kredit

MIT, lihat [LICENSE](LICENSE). Satu dependency wajib, [PyMuPDF](https://pymupdf.readthedocs.io/), berlisensi AGPL-3.0; bila Anda mendistribusikan paket yang ikut menyertakannya, syarat AGPL berlaku untuk paket itu.

Dibuat oleh **ahmadbs · [Syajarah](https://syajarah.com)** (kontak@syajarah.com). Copyright (c) 2026 ahmadbs (Syajarah).

Boleh dipakai, diubah, dan dijual. Lisensi MIT mewajibkan pemberitahuan hak cipta dan teks lisensi di atas tetap ada di setiap salinan atau bagian substansialnya, termasuk fork dan aplikasi turunan. Mohon sertakan juga berkas [NOTICE](NOTICE) dan, bila aplikasi Anda punya layar "Tentang"/kredit, cantumkan: *"Mesin OCR: ocr-arab-thurats oleh ahmadbs (Syajarah)"*.
