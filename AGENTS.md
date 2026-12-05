# ocr-arab — aturan bersama untuk semua agen & pengembang

Alat dan pustaka inti bersama untuk OCR PDF/citra Arab → Word (`.docx`) & teks terstruktur.
**Repo ini bersifat netral (agnostik agen):** dapat digunakan dan dikembangkan oleh agen AI mana pun maupun manusia, tanpa mengikat ke satu agen atau satu lingkungan saja.

## Prinsip Inti (Wajib Dijaga)

- **Tidak ada fungsi yang membetulkan bacaan secara otomatis tanpa gambar/manusia.** `arab.rapikan` hanya membuang karakter tak kasatmata dan menyatukan bentuk penulisan; `arab.periksa`, `arab.banding`, dan `ayat.verifikasi` hanya **melapor**. Perbaikan selalu lewat baca ulang ke gambar atau muraja'ah manusia.
- **Umum lintas kitab.** Skema khusus satu kitab (zona mushaf tertentu, bingkai khusus, parser rujukan khusus) tetap tinggal di repo pemakainya; di sini hanya mesin umum yang berlaku untuk kitab Arab klasik, Jawi/Pegon, dwibahasa, syair, tabel, dan manuskrip.
- **Siap lintas platform (iOS / Android / Desktop OS).** Jaga pemisahan batas arsitektur berikut:
  - *Inti deterministik & kontrak data* (`skema.py`, `arab.py`, `ayat.py`, `citra.py`, `kitab.py`, `word.py`): tanpa jaringan, serialisasi JSON v2 terversi + `manifest.json` stabil yang mudah dipakai backend API, desktop sidecar (Tauri/Electron/Python), maupun klien mobile (iOS/Android).
  - *Adaptor model vision* (`model.py`): **satu-satunya berkas yang menyentuh jaringan**. Semua fungsi membaca menerima callable/provider agar mudah diganti model/provider atau dibungkus layanan API.
  - *CLI* (`cli.py`): pembungkus tipis di atas inti, mendukung keluaran ramah mesin (`--json`, `manifest.json`).
- **Kompatibilitas mundur.** Pemakai lama (`arab`, `ayat`, `citra`, `kitab.ATURAN_ARAB`, `kitab.SKEMA`, `model.baca_json`, JSON v1) tidak boleh rusak saat menambah fitur v2.
- **Kunci & privasi.** Kunci API tidak pernah masuk repo — baca dari env var, `.env`, atau `~/.config/ocr-arab/env`. Jangan kirim berkas berisi data pribadi/santri nyata ke API eksternal.

## Dokumen Jangkar & Gate

- Peta jalan: `docs/PLAN.md`.
- **Gate wajib sebelum commit:** `.venv/bin/python -m unittest discover -s tests` (uji **tidak boleh** memanggil jaringan — gunakan klien tiruan).
- Mengubah `ATURAN_ARAB` atau skema JSON berdampak ke semua pemakai — jaga kompatibilitas v1 dan ukur ulang pada halaman berpembanding bila tersedia.
