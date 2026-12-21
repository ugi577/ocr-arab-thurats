# Page JSON (schema v2), one file per page

Write `work/<name>.json` for each entry in the page list of `TUGAS.md`. The exact JSON
Schema is printed at the end of `TUGAS.md`; `ocr-thurats kontrak` exports it too.

```json
{
  "halaman": "٣٢",
  "kepala": "كتاب العلم ٣",
  "tata_letak": {
    "jenis": "kitab",
    "kolom": 1,
    "posisi_nomor": "atas_kiri",
    "ada_garis_hamisy": false
  },
  "blok": [
    {"jenis": "judul", "rata": "tengah", "teks": "باب فضل العلم", "shadr": "", "ajuz": "", "baris_tabel": []},
    {"jenis": "paragraf", "rata": "rata_kanan_kiri", "teks": "…", "shadr": "", "ajuz": "", "baris_tabel": []},
    {"jenis": "syair", "rata": "tengah", "teks": "", "shadr": "…", "ajuz": "…", "baris_tabel": []}
  ],
  "hamisy": ["(١) …"],
  "tepi": [],
  "meta": {"model": "<your model name>"}
}
```

| Field | Meaning |
|---|---|
| `halaman` | Printed page number, or `""` |
| `kepala` | Running head, or `""` |
| `tata_letak.jenis` | `kitab`, `sampul` (cover), `daftar_isi` (contents), `syair`, `tabel`, `kosong` (blank) |
| `tata_letak.kolom` | 1 or 2 text columns |
| `tata_letak.posisi_nomor` | `atas_tengah`, `atas_kanan`, `atas_kiri`, `bawah_tengah`, `bawah_kanan`, `bawah_kiri`, `tidak_ada` |
| `tata_letak.ada_garis_hamisy` | Is there a footnote separator rule? |
| `blok[].jenis` | `judul`, `subjudul`, `paragraf`, `syair`, `tabel`, `kutipan`, `pemisah` |
| `blok[].rata` | `kanan`, `tengah`, `kiri`, `rata_kanan_kiri` (justified) |
| `blok[].lapisan` | Only for `matan_syarah` / `matan_syarah_hasyiah`: `matan`, `syarah`, `hasyiah` |
| `hamisy` | Footnotes below the rule |
| `tepi` | Margin notes; with layered categories each item is `{"teks": …, "lapisan": …}` |

All six top-level keys and all six `blok` keys are required, even when empty.
