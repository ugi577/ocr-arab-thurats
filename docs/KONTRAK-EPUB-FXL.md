# Kontrak EPUB Fixed-Layout & Sidecar FXL v1 (SYAJARAH ↔ `ocr-arab`)

Tanggal: `2026-11-27` (Asia/Jakarta) · Versi kontrak: **1**

Dokumen ini adalah **satu sumber kebenaran** untuk fitur "PDF berfungsi seperti EPUB / PDF → EPUB dengan tata letak persis PDF" yang dikerjakan di dua repo:

| Pelaksana | Tempat | Peran |
|---|---|---|
| Aplikasi Syajarah Reader | konverter Dart di aplikasi (PDFium lewat `pdfrx`, MIT) | Konversi di dalam aplikasi (flagship non-E-Ink) dan CLI Dart untuk **PDF digital**; membuka hasil EPUB FXL lewat `foliate-js`. |
| `ocr-arab` (repo saudara, alat desktop/CLI/MCP) | `src/ocr_arab/epub.py` + `ocr-arab ubah/baca/gabung` | Konversi **PDF scan** (lewat OCR) dan PDF digital di Mac/desktop; menghasilkan `epub-fxl` dan sidecar `fxl-json`. |

Kontrak ini juga dipakai oleh aplikasi Syajarah Reader. Mengubah kontrak berarti menaikkan versi dan menyesuaikan kedua pelaksana; pelaksana tidak boleh menyimpang diam-diam.

Pagar yang tetap berlaku: PyMuPDF (`AGPL-3.0`) hanya hidup di `ocr-arab/src/ocr_arab/pdf.py` dan tidak pernah masuk APK; seluruh teks hasil ekstraksi/OCR berplafon `Unverified` (`K-32`); teks Al-Qur'an canonical tidak berasal dari jalur ini.

## 1. Koordinat

- Semua kotak ditulis `[kiri, atas, kanan, bawah]`, pecahan `0..1` terhadap halaman, titik asal kiri-atas. `kiri < kanan`, `atas < bawah`.
- Satu halaman EPUB = satu halaman PDF (atau satu belahan bila halaman 2-up dibelah). Ukuran kanvas halaman dalam piksel CSS: `W = round(lebar_pt)`, `H = round(tinggi_pt)` (minimum 100).

## 2. Paket EPUB FXL

```
mimetype                      entri PERTAMA, tanpa kompresi, isi persis: application/epub+zip
META-INF/container.xml        menunjuk OEBPS/content.opf
OEBPS/content.opf             EPUB 3.0
OEBPS/nav.xhtml               nav epub:type="toc" + nav epub:type="page-list"
OEBPS/xhtml/page_NNNN.xhtml   satu per halaman (NNNN = nomor urut 4 digit atau lebih)
OEBPS/images/page_NNNN.jpg    citra halaman 1:1 (JPEG; sisi terpanjang maksimum 2200 px)
```

`content.opf` wajib memuat: `dc:identifier` unik (`urn:syajarah:fxl:…`), `dc:title`, `dc:language`, `dc:description` yang mengandung frasa **`Unverified — Bukan Tashih`**, `dcterms:modified`, `rendition:layout` = `pre-paginated`, `rendition:orientation` = `auto`, `rendition:spread` = `none`, dan `<spine page-progression-direction="rtl|ltr">`.

Arah buku: `rtl` dan bahasa `ar` bila huruf Arab ≥ 50% dari seluruh huruf (Arab + Latin) pada lapisan teks; selain itu `ltr` dan `id`. Bila lapisan teks tidak memuat huruf, pakai judul. Pemanggil boleh memaksa arah. Yang dihitung hanya huruf — Arab: `U+0621–U+064A`, `U+0671–U+06D3`, `U+FB50–U+FDFF`, `U+FE70–U+FEFF`; Latin: `A–Z`, `a–z`, `U+00C0–U+024F` — harakat, angka, dan tanda baca tidak dihitung.

Halaman XHTML (kelas dan urutan elemen adalah bagian kontrak):

```html
<div class="lembar">
  <img src="../images/page_0001.jpg" alt="Halaman 1"/>
  <p class="baris" dir="rtl" style="left:37.0px;top:93.0px;width:346.0px;height:24.0px;line-height:24.0px;font-size:11.6px;">teks satu baris</p>
</div>
```

```css
html, body { margin:0; padding:0; width:Wpx; height:Hpx; overflow:hidden; background:#FFFFFF; direction:ltr; }
.lembar { position:relative; width:Wpx; height:Hpx; }
.lembar img { position:absolute; left:0; top:0; width:Wpx; height:Hpx; display:block; pointer-events:none; user-select:none; -webkit-user-select:none; }
.baris { position:absolute; margin:0; padding:0; color:transparent; background:transparent;
         white-space:nowrap; text-align:justify; text-align-last:justify; overflow:visible;
         unicode-bidi:isolate; user-select:text; -webkit-user-select:text; cursor:text; }
::selection { background: rgba(255, 213, 79, 0.35); }
```

Aturan tiap baris:

- Satu elemen `<p class="baris">` = **satu baris cetak utuh** dalam urutan logis (bukan per huruf/kata), `dir` = `rtl` bila baris memuat huruf Arab, selain itu `ltr`. Urutan elemen = urutan baca.
- `left/top/width/height` dari kotak baris × `W`/`H` (lebar dan tinggi minimum 8 px), `line-height` = `height`.
- `font-size = clamp(min(0,78 × height, width ÷ (0,45 × n)), 6, 48)` px, dengan `n` = jumlah karakter tak-penggabung pada teks baris (harakat tidak dihitung, minimum 1).

Alasan aturan terakhir dan `text-align-last: justify` (terukur 27 Nov 2026 di mesin render Chromium): dengan `white-space: pre` dan `font-size = 0,78 × tinggi` saja, teks transparan memakai font perangkat yang lebarnya berbeda dari font cetak, sehingga meluber melewati kotak dan seleksi tidak jatuh di kata yang ditekan. Dengan ukuran font yang dikunci lebar lalu diratakan penuh, teks menempati tepat rentang baris pada gambar.

## 3. Sidecar `fxl-json`

Satu berkas JSON UTF-8 yang memuat baris berkoordinat seluruh dokumen. Dibaca konverter Dart lewat `--ocr-json` (di dalam aplikasi: `pathOcrSidecarJson`) untuk halaman PDF yang tidak punya lapisan teks.

```json
{
  "format": "syajarah-fxl-sidecar",
  "versi": 1,
  "pembuat": "ocr-arab 0.2.0",
  "judul": "…",
  "arah": "rtl",
  "pages": [
    {
      "halaman": 1,
      "lebar_pt": 420.0,
      "tinggi_pt": 595.0,
      "sumber_teks": "ocr-taksiran",
      "lines": [
        {"text": "…", "bbox": [0.088, 0.156, 0.912, 0.197], "rtl": true}
      ]
    }
  ]
}
```

- Wajib: `pages[].halaman`, `pages[].lines[].text`, `pages[].lines[].bbox`. Selebihnya informatif; pembaca wajib mengabaikan kunci yang tidak dikenalnya.
- `pages[].halaman` selalu unik. Nilainya nomor halaman PDF (mulai 1) hanya bila seluruh halaman berasal dari satu PDF tanpa dibelah; selain itu (dibelah 2-up, berkas gambar, beberapa berkas) nomor urut mulai 1, dan tiap halaman membawa `halaman_pdf` bila diketahui.
- `sumber_teks`: `pdf` (teks dan posisi dari lapisan teks PDF), `ocr-taksiran` (teks dari OCR, posisi baris ditaksir — Bagian 5), atau `kosong`.
- Baris boleh membawa `"kelas": "tanpa-posisi"` (catatan tepi atau tata letak cadangan): teksnya sah, kotaknya tidak bermakna.
- Bila halaman dibelah (2-up), satu halaman PDF menghasilkan dua halaman OCR; sidecar semacam itu membawa `belahan` dan **tidak** selaras dengan konverter yang merender halaman PDF utuh.

## 4. Sumber teks dan label kejujuran

| Sumber | Teks | Posisi baris | Label |
|---|---|---|---|
| Lapisan teks PDF yang sehat | apa adanya, hanya penyatuan bentuk tulisan (Presentation Forms → huruf dasar) | tepat | `pdf` |
| Hasil OCR JSON v2 `ocr-arab` | bacaan model, bahan muraja'ah | taksiran | `ocr-taksiran` |
| Tidak ada | — | — | `kosong` (halaman hanya gambar) |

Tidak ada langkah yang membetulkan bacaan: konversi hanya memindahkan teks ke baris. Jumlah halaman per sumber wajib dilaporkan pembuat (keluaran perintah) agar pengguna tahu bagian mana yang hanya taksiran.

## 5. Taksiran posisi baris untuk halaman scan

OCR `ocr-arab` (JSON v2) tidak membawa koordinat. Posisi baris ditaksir secara deterministik dari citra halaman, tanpa jaringan:

1. Luruskan kemiringan (±2°), binerkan (Otsu), buang garis bingkai tegak dan garis mendatar panjang (garis mendatar dicatat sebagai calon garis hamisy).
2. Profil tinta per baris piksel → gumpalan; jarak antarbaris tiap gumpalan = periode terkecil yang signifikan pada autokorelasi profilnya (matan dan hamisy berbeda ukuran huruf); gumpalan dibelah di lembah antar-puncak. Hasilnya **pita baris** beserta rentang mendatar tintanya.
3. Teks halaman dipecah menjadi blok dalam urutan tampil (kepala + nomor atas → blok isi → hamisy → nomor bawah). Bila halaman punya hamisy dan ada garis mendatar di antara pita, isi utama hanya disebar ke pita di atas garis dan hamisy ke pita di bawahnya.
4. Tiap blok mendapat deret pita berurutan yang jumlah kapasitasnya (`lebar ÷ tinggi` pita) paling dekat dengan panjang teksnya (pemrograman dinamis; huruf Latin berbobot 1,7× huruf Arab; harakat berbobot 0), lalu kata-katanya dibagi ke pita itu sebanding kapasitas.
5. Catatan tepi tidak ditaksir posisinya (`tanpa-posisi`). Bila tidak ada pita yang terdeteksi, dipakai tata letak cadangan (satu kotak per blok).

Kode acuan: `src/ocr_arab/epub.py` (`taksir_baris_halaman`). Invarian wajib: gabungan teks seluruh baris hasil = teks halaman (isi atas + bawah + tepi), **tanpa kata hilang, berubah, atau bertukar urutan**.

Terukur 27 Nov 2026 (kata yang jatuh di baris cetak yang tepat · dalam jarak satu baris; baris asli diambil dari lapisan teks PDF sintetis, citra dirender ulang dan ditaksir tanpa melihat lapisan itu):

| Bahan uji | Tepat | ±1 baris |
|---|---|---|
| 5 halaman Arab (matan berharakat + hamisy), 150 dpi | 89,6% | 98,3% |
| sama, 300 dpi | 91,4% | 99,1% |
| sama, 100 dpi | 85,3% | 92,6% |
| sama, 150 dpi diputar 0,4° + buram | 74,5% | 91,7% |
| 1 halaman dwibahasa bertabel (Arab + Latin) | 33,3% | 80,0% |

Batas yang diketahui: halaman bertabel/dwibahasa berselang-seling, halaman berbingkai dengan kolom tepi (hasyiah di pinggir), syair dua kolom, dan scan ber-noise berat hanya mendapat taksiran kasar. Belum diukur pada scan kitab nyata berpembanding. Karena itu keluaran jalur ini selalu berlabel `ocr-taksiran`.

## 6. Perintah `ocr-arab`

```bash
# PDF digital sehat → EPUB FXL tanpa model/API (teks dan posisi dari lapisan teks PDF)
ocr-arab ubah kitab.pdf -o kitab.epub --ke epub-fxl

# PDF scan → OCR lewat model, lalu EPUB FXL + sidecar (posisi baris = taksiran)
ocr-arab ubah scan.pdf -o keluar/ --ke epub-fxl,fxl-json --model langganan:claude
ocr-arab baca scan.pdf -o keluar/ --keluaran docx,md,txt,epub-fxl,fxl-json

# Dari folder hasil OCR yang sudah dimuraja'ah (tanpa API)
ocr-arab ubah keluar/ -o kitab.epub --ke epub-fxl
ocr-arab gabung keluar/ --keluaran docx,md,txt,epub-fxl,fxl-json
```

- Format baru: `epub-fxl` (→ `hasil-fxl.epub`, atau berkas `.epub` yang disebut di `-o`) dan `fxl-json` (→ `hasil-fxl.json`). Di folder hasil OCR, `hasil-fxl.json` (dan JSON apa pun ber-`format` sidecar) bukan halaman: pemindai halaman melewatinya dan `gabung` tidak menimpanya.
- `ubah --lapisan-teks otomatis|pdf|ocr` (bawaan `otomatis`) hanya berlaku bila masukan PDF dan seluruh tujuan adalah `epub-fxl`/`fxl-json`: `pdf` = tanpa model, baris dari lapisan teks PDF (halaman tanpa teks menjadi `kosong`; tepat satu PDF per perintah); `ocr` = selalu lewat `baca` (di jalur ini `-o` adalah folder); `otomatis` = `pdf` bila ≥ 80% halaman sampel berteks dan lapisan teksnya `sehat`/`non_arab` menurut pemeriksa `cek-pdf`, selain itu `ocr`.
- Tiap perintah mencetak satu baris ringkasan sumber teks, mis. `fxl: 12 halaman · pdf 0 (posisi tepat) · ocr-taksiran 11 (posisi baris ditaksir) · kosong 1 (hanya gambar)`.

Pemakaian di sisi SYAJARAH untuk PDF scan (aplikasi merender gambar sendiri, teks dari sidecar):

```bash
./scripts/konversi_pdf_ke_fxl_epub.sh --input scan.pdf --output scan.epub --ocr-json keluar/hasil-fxl.json
```

## 7. Kriteria terima lintas repo

1. EPUB hasil kedua pelaksana lolos pemeriksaan struktur Bagian 2 (entri `mimetype` pertama tanpa kompresi, OPF/nav/XHTML terurai sebagai XML, `pre-paginated`, arah spine benar, tiap butir manifest ada di arsip).
2. `hasil-fxl.json` buatan `ocr-arab` terbaca konverter Dart: untuk halaman tanpa lapisan teks, jumlah `<p class="baris">` dan teksnya sama dengan `lines` halaman itu di sidecar.
3. Invarian kata Bagian 5 lulus pada uji `ocr-arab`.
4. Gate tiap repo lulus: `ocr-arab` → `.venv/bin/python -m unittest discover -s tests`; SYAJARAH → `flutter analyze` dan `flutter test`.

## 8. Di luar lingkup v1 (backlog)

- EPUB reflowable RTL terstruktur dari JSON v2 (untuk terjemah satu kitab penuh; Jalur 3).
- `pdf-cari` `ocr-arab` memakai posisi baris taksiran yang sama.
- Mode Native E-Ink SYAJARAH memakai sidecar untuk seleksi langsung di PDF scan tanpa konversi.
- Koordinat baris langsung dari model vision (bbox per baris) dan isyarat ujung paragraf untuk halaman dwibahasa/bertabel.
- Endpoint `POST /ubah` `ocr-arab layani` untuk `epub-fxl`.
