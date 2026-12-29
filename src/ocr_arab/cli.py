# -*- coding: utf-8 -*-
"""ocr-arab — mesin OCR PDF/citra Arab ke Word (.docx) & teks terstruktur.

  ocr-arab cek-pdf <pdf>… [--json]                                   (tanpa API: analisis PDF)
  ocr-arab siapkan <pdf|gambar|folder>… -o DIR [--halaman] [--belah] (tanpa API: citra siap-baca + TUGAS.md)
  ocr-arab baca    <pdf|gambar|folder>… -o DIR [--model M] [opsi]    (OCR → JSON + DOCX + MD + TXT + laporan)
  ocr-arab ubah    <masukan>… -o OUT --ke docx,md,txt,pdf,png        (konversi dua arah: visual↔teks & lokal)
  ocr-arab ubah    <pdf|dir-hasil> -o OUT --ke epub-fxl,fxl-json     (EPUB Fixed-Layout persis PDF + sidecar; PDF digital tanpa API)
  ocr-arab ulang   <dir-hasil> [--masukan PDF…] [--model M] [--terapkan] (re-OCR terarah halaman berperingatan + diff)
  ocr-arab gabung  <dir-json> [--mushaf] [--profil] [--mode]         (tanpa API: cek ulang & bangun keluaran)
  ocr-arab word    <dir-json|file.json> -o OUT.docx [--mode]         (tanpa API: ekspor .docx RTL)
  ocr-arab sintetis <masukan> -o DIR [--ukuran A5] [--degradasi ...] (tanpa API: dataset & benchmark sintetis)
  ocr-arab periksa <berkas.md|txt|docx|json>… [--profil] [--mushaf]  (tanpa API: pemeriksa teks)
  ocr-arab ukur    <hasil> <pembanding> [--abaikan-harakat] [--json] (tanpa API: CER/WER/DER)

Model untuk `baca` (penyedia dipilih dari nama): gemini-… · claude-… · gpt-… (API key), atau
langganan:claude[:model] · langganan:agy[:model] (CLI agen yang sudah login langganan, tanpa API key).
Tanpa model sama sekali: `siapkan`, lalu agen mana pun mengerjakan TUGAS.md, lalu `gabung`.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import sys

from . import arab, ayat, citra, epub, kitab, layanan, mcp_server, pdf, sintetis, skema as sk, ubah, ukur, ulang, word
from .model import (
    RESOLUSI_SAH,
    THINKING_SAH,
    baca_json_rinci,
    klien as buat_klien,
    model_bawaan,
    model_cadangan,
    muat_kunci,
    penyedia,
)

_BERKAS_META = sk.BERKAS_META_JSON


def _tanda_cadangan(d):
    """' [cadangan: M]' bila halaman ini dibaca model cadangan karena model utama gagal."""
    meta = d.get('meta') or {}
    return f" [cadangan: {meta.get('model')}]" if meta.get('cadangan_dari') else ''


def _urai_halaman(s):
    """'3-10,14' → {3,…,10,14}; None bila kosong."""
    if not s:
        return None
    pilih = set()
    for bagian in s.split(','):
        a, _, b = bagian.partition('-')
        pilih.update(range(int(a), int(b or a) + 1))
    return pilih


def _mushaf(jalur):
    j = ayat.cari_berkas(jalur)
    if jalur and not j:
        sys.exit(f'ERROR: berkas mushaf tidak ditemukan: {jalur}')
    return ayat.Mushaf(j) if j else None


def _daftar_nama_json(keluar):
    return sorted(
        (x[:-5] for x in os.listdir(keluar) if x.endswith('.json') and x not in _BERKAS_META),
        key=sk.kunci_urut_halaman,
    )


def cmd_cek_pdf(a):
    hasil = []
    for jalur in a.masukan:
        if not os.path.isfile(jalur) or not jalur.lower().endswith('.pdf'):
            sys.exit(f'ERROR: bukan berkas PDF: {jalur}')
        hasil.append(citra.periksa_pdf(jalur, sampel=a.sampel))
    if a.json:
        print(json.dumps(hasil, ensure_ascii=False, indent=2))
        return
    for r in hasil:
        tanda = []
        if r.get('dua_halaman'):
            tanda.append('2-HALAMAN/SPREAD')
        if r.get('pakai_cropbox'):
            tanda.append('CROPBOX')
        if r.get('multi_gambar'):
            tanda.append('MULTI-GAMBAR')
        info_tanda = f" [{', '.join(tanda)}]" if tanda else ''
        print(f"{r['berkas']}: {r['halaman']} hal · {r.get('jenis', '?')} · "
              f"{r.get('lebar_mm', 0)}×{r.get('tinggi_mm', 0)} mm (rasio {r.get('rasio', 0)}){info_tanda}")
        lt = r.get('lapisan_teks')
        if lt and r.get('jenis') in ('digital', 'campuran'):
            ket = '; '.join(lt.get('penjelasan') or [])
            print(f"  lapisan teks: {lt['status']} (skor {lt['skor']}/100)" + (f" — {ket}" if ket else ''))
        sh = r.get('sisi_halaman')
        if sh:
            print(
                f"  sisi halaman: tunggal-kanan={sh.get('tunggal_kanan', 0)}, "
                f"tunggal-kiri={sh.get('tunggal_kiri', 0)}, ganda={sh.get('ganda', 0)}"
                + (f", ragu={sh['tunggal_ragu']}" if sh.get('tunggal_ragu') else '')
            )
        print(f"  → saran: {r['rekomendasi']}")


def cmd_siapkan(a):
    os.makedirs(a.keluar, exist_ok=True)
    total = 0
    indeks_sumber, citra_halaman = {}, {}
    for nama, im, info in citra.urai_masukan(
        a.masukan, _urai_halaman(a.halaman), dpi=a.dpi, belah=a.belah, dengan_info=True, sisi=a.sisi,
    ):
        indeks_sumber[nama] = info
        potongan = citra.siapkan(im, lipatkan=a.lipat)
        if not potongan:
            print(f'{nama}: kosong, dilewati')
            continue
        for k, p in enumerate(potongan, 1):
            akhiran = f'-{k}' if len(potongan) > 1 else ''
            p.save(os.path.join(a.keluar, f'{nama}{akhiran}.png'), 'PNG', optimize=True)
            total += citra.taksir_token(p)
        print(f'{nama}: {len(potongan)} citra')
        citra_halaman[nama] = [f'{nama}-{k}.png' if len(potongan) > 1 else f'{nama}.png'
                               for k in range(1, len(potongan) + 1)]
    with open(os.path.join(a.keluar, 'sumber.json'), 'w', encoding='utf-8') as f:
        json.dump(indeks_sumber, f, ensure_ascii=False, indent=1)
    with open(os.path.join(a.keluar, 'TUGAS.md'), 'w', encoding='utf-8') as f:
        f.write(_tugas_agen(
            a.keluar, citra_halaman, konteks=a.kitab, profil=a.profil,
            kategori=a.kategori, tandai_salah_cetak=a.tandai_salah_cetak,
        ))
    print(f'→ {a.keluar}/  (±{total} token bila tiap citra dibaca sekali) · TUGAS.md untuk agen')


def _tugas_agen(folder, citra_halaman, konteks='', profil='arab', kategori='umum', tandai_salah_cetak=False):
    """Instruksi mandiri agar agen AI mana pun (Claude, GPT, Antigravity, …) membaca citra sendiri
    lalu menulis JSON halaman yang sama bentuknya dengan hasil `ocr-arab baca`."""
    daftar = '\n'.join(f'- `{nama}.json` ← ' + ', '.join(f'`{c}`' for c in berkas)
                       for nama, berkas in citra_halaman.items())
    petunjuk = kitab.prompt(
        konteks, profil=profil, kategori=kategori, tandai_salah_cetak=tandai_salah_cetak,
    ).rsplit('\n', 1)[0]
    skema_json = json.dumps(
        sk.skema_halaman(kategori, tandai_salah_cetak=tandai_salah_cetak), ensure_ascii=False, indent=1,
    )
    return f"""# Tugas OCR — {len(citra_halaman)} halaman

Untuk agen AI mana pun. Anda sendiri yang membaca gambar; tidak perlu API key.

## Langkah
1. Untuk setiap baris di **Daftar halaman**: buka semua gambarnya (urut atas→bawah; potongan
   bernomor -1, -2, … adalah satu halaman), lalu tulis berkas JSON-nya di folder ini.
   Isi JSON mengikuti **Skema** di bawah, ditambah `"meta": {{"model": "<nama model Anda>"}}`.
2. Berkas JSON yang sudah ada jangan ditimpa — lanjutkan dari halaman yang belum ada.
3. Jangan memperbaiki bacaan dan jangan menebak diam-diam: kata ragu ditulis di dalam ⟦…⟧.
4. Setelah semua halaman selesai, jalankan:
   `ocr-arab gabung {folder}` → `hasil.docx`, `hasil.md`, `hasil.txt`, `laporan.md`.
5. Laporkan isi `laporan.md`: setiap butirnya wajib dicek ke gambar.

## Petunjuk menyalin
{petunjuk}

## Daftar halaman
{daftar}

## Skema
```json
{skema_json}
```
"""


def _gabung_keluaran(
    keluar,
    profil='arab',
    mushaf=None,
    periksa_ulang=False,
    buat_docx=True,
    mode='replika',
    font=word.FONT_BAWAAN,
    ukuran_kertas='B5',
    warna_ayat=None,
    tandai_ragu=True,
    gagal=None,
    keluaran=None,
    dpi=200,
    kategori='umum',
    penanda_matan='otomatis',
    tandai_salah_cetak=False,
    citra_per_nama=None,
    mesin_pdf='otomatis',
    sampul=False,
    daftar_isi=False,
    judul_kitab=None,
    pengarang=None,
    epub_tanpa_harakat=False,
):
    """Semua <nama>.json di folder → manifest.json + hasil.md + hasil.txt + laporan.md (+ hasil.docx/pdf/png)."""
    if keluaran is None:
        fmt_list = ['docx', 'md', 'txt']
        if not buat_docx:
            fmt_list.remove('docx')
    else:
        fmt_list = list(keluaran)
        if not buat_docx and 'docx' in fmt_list:
            fmt_list.remove('docx')

    if kategori == 'mushaf' and mushaf is None:
        j_mushaf = ayat.cari_berkas()
        if j_mushaf:
            mushaf = ayat.Mushaf(j_mushaf)

    md, txt, laporan, daftar_d, entri_manifest = [], [], [], [], []
    n, np = 0, 0
    indeks_sumber = {}
    jalur_sumber = os.path.join(keluar, 'sumber.json')
    if os.path.isfile(jalur_sumber):      # folder hasil `siapkan` yang JSON-nya ditulis agen
        with open(jalur_sumber, encoding='utf-8') as f:
            indeks_sumber = json.load(f)
    for nama in _daftar_nama_json(keluar):
        jalur = os.path.join(keluar, f'{nama}.json')
        with open(jalur, encoding='utf-8') as f:
            d = json.load(f)
        if isinstance(d, dict) and d.get('format') == sk.FORMAT_SIDECAR_FXL:
            continue                # sidecar fxl-json bernama bebas di folder hasil: bukan halaman, jangan ditimpa
        if periksa_ulang:
            d = sk.normalisasi_halaman(
                d, profil=profil, sumber=None if d.get('sumber') else indeks_sumber.get(nama))
            d['peringatan'] = kitab.periksa_halaman(d, mushaf=mushaf, profil=profil, kategori=kategori)
            with open(jalur, 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
        daftar_d.append(d)
        entri_manifest.append(dict(d, nama=nama))
        md.append(kitab.ke_markdown(nama, d, penanda_matan=penanda_matan, kategori=kategori))
        txt.append(kitab.ke_teks(nama, d))
        n += 1
        if d.get('peringatan'):
            np += len(d['peringatan'])
            laporan.append(f'## {nama}\n' + '\n'.join(f'- {p}' for p in d['peringatan']))

    peringatan_kontinuitas = kitab.periksa_kontinuitas_halaman(entri_manifest)
    np += len(peringatan_kontinuitas)

    manifest = sk.bangun_manifest(
        entri_manifest, profil=profil, gagal=gagal, kategori=kategori, penanda_matan=penanda_matan,
    )
    with open(os.path.join(keluar, 'manifest.json'), 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)

    keluaran_list = []
    if 'md' in fmt_list:
        jalur_md = os.path.join(keluar, 'hasil.md')
        with open(jalur_md, 'w', encoding='utf-8') as f:
            f.write('\n'.join(md))
        keluaran_list.append(jalur_md)
    if 'txt' in fmt_list:
        jalur_txt = os.path.join(keluar, 'hasil.txt')
        with open(jalur_txt, 'w', encoding='utf-8') as f:
            f.write('\n'.join(txt))
        keluaran_list.append(jalur_txt)

    bagian_mushaf = ''
    if kategori == 'mushaf' and mushaf is None:
        bagian_mushaf = (
            '## PERINGATAN KERAS — Data Mushaf Tidak Ditemukan\n'
            '- Kategori `mushaf` mewajibkan `ayat.verifikasi`, namun berkas data mushaf tidak tersedia '
            '(`$OCR_ARAB_MUSHAF` / `mushaf-arab.json`). Seluruh kutipan ﴿…﴾ WAJIB diverifikasi manual.\n\n'
        )
        if n == 0:
            np += 1

    bagian_gagal = ''
    if gagal:
        bagian_gagal = '## Halaman gagal OCR\n' + '\n'.join(f'- {g}' for g in gagal) + '\n\n'
    bagian_kontinuitas = ''
    if peringatan_kontinuitas:
        bagian_kontinuitas = (
            '## Kontinuitas nomor halaman\n'
            + '\n'.join(f'- {p}' for p in peringatan_kontinuitas)
            + '\n\n'
        )
    bagian_matan_inline = ''
    total_inline = manifest.get('jumlah_matan_inline', 0)
    if total_inline or (kategori != 'umum' and penanda_matan != 'tidak'):
        baris_inline = [
            f"- `{h['nama']}`: {h.get('jumlah_matan_inline', 0)} segmen"
            for h in manifest.get('halaman', [])
        ]
        baris_inline.append(f'- Total: {total_inline} segmen')
        bagian_matan_inline = (
            f'## Ringkasan matan inline (`penanda: {manifest.get("penanda_matan", penanda_matan)}`)\n'
            + '\n'.join(baris_inline)
            + '\n\n'
        )
    jalur_lap = os.path.join(keluar, 'laporan.md')
    with open(jalur_lap, 'w', encoding='utf-8') as f:
        f.write(
            f'# Laporan OCR — {n} halaman, {np} peringatan\n\n'
            'Setiap butir = tempat yang WAJIB dicek ke gambar. Halaman tanpa butir belum tentu benar.\n\n'
            + bagian_mushaf
            + bagian_gagal
            + bagian_kontinuitas
            + bagian_matan_inline
            + '\n\n'.join(laporan)
            + '\n'
        )
    keluaran_list.append(jalur_lap)

    if 'docx' in fmt_list and daftar_d:
        jalur_docx = os.path.join(keluar, 'hasil.docx')
        word.bangun_docx(
            daftar_d,
            jalur_docx,
            mode=mode,
            font=font,
            warna_ayat=warna_ayat,
            tandai_ragu=tandai_ragu,
            ukuran_kertas=ukuran_kertas,
            kategori=kategori,
            penanda_matan=penanda_matan,
            tandai_salah_cetak=tandai_salah_cetak or (tandai_ragu and any(x.get('dugaan_salah_cetak') for x in daftar_d)),
        )
        keluaran_list.insert(0, jalur_docx)

    if ('pdf' in fmt_list or 'png' in fmt_list) and daftar_d:
        jalur_pdf = os.path.join(keluar, 'hasil.pdf')
        font_pdf = None if (not font or font == word.FONT_BAWAAN) else font
        if 'pdf' in fmt_list:
            pdf.bangun_pdf(
                daftar_d,
                jalur_pdf,
                mode=mode,
                ukuran_kertas=ukuran_kertas,
                warna_ayat=warna_ayat,
                tandai_ragu=tandai_ragu,
                mesin_pdf=mesin_pdf,
                font=font_pdf,
                sampul=sampul,
                daftar_isi=daftar_isi,
                judul_kitab=judul_kitab,
                pengarang=pengarang,
                penanda_matan=penanda_matan,
                kategori=kategori,
            )
            keluaran_list.append(jalur_pdf)
            if 'png' in fmt_list:
                keluaran_list.extend(pdf.render_pdf_ke_png(jalur_pdf, keluar, stem='hasil', dpi=dpi))
        else:
            import tempfile
            with tempfile.TemporaryDirectory(prefix='ocr-arab-pdf-') as tmp_dir:
                tmp_pdf = os.path.join(tmp_dir, 'hasil.pdf')
                pdf.bangun_pdf(
                    daftar_d,
                    tmp_pdf,
                    mode=mode,
                    ukuran_kertas=ukuran_kertas,
                    warna_ayat=warna_ayat,
                    tandai_ragu=tandai_ragu,
                    mesin_pdf=mesin_pdf,
                    font=font_pdf,
                    sampul=sampul,
                    daftar_isi=daftar_isi,
                    judul_kitab=judul_kitab,
                    pengarang=pengarang,
                    penanda_matan=penanda_matan,
                    kategori=kategori,
                )
                keluaran_list.extend(pdf.render_pdf_ke_png(tmp_pdf, keluar, stem='hasil', dpi=dpi))

    if 'pdf-cari' in fmt_list and daftar_d:
        jalur_cari = os.path.join(keluar, 'hasil-cari.pdf')
        peta = citra_per_nama or {}
        pasangan = [
            (
                peta.get(h['nama']) or ubah.cari_citra_halaman(keluar, h['nama'], d, dpi=dpi),
                d,
            )
            for h, d in zip(entri_manifest, daftar_d)
        ]
        pdf.bangun_pdf_cari(pasangan, jalur_cari, ukuran_kertas=ukuran_kertas, dpi=dpi)
        keluaran_list.append(jalur_cari)

    baris_fxl = ''
    if any(f in fmt_list for f in ubah.FORMAT_FXL) and daftar_d:
        peta = citra_per_nama or {}
        halaman_fxl = [
            epub.halaman_fxl_dari_ocr(
                d, peta.get(h['nama']) or ubah.cari_citra_halaman(keluar, h['nama'], d, dpi=dpi), dpi=dpi)
            for h, d in zip(entri_manifest, daftar_d)
        ]
        if any(h['citra'] for h in halaman_fxl):
            keluaran_list.extend(ubah.tulis_fxl(
                halaman_fxl,
                {f: os.path.join(keluar, ubah.NAMA_HASIL_FXL[f]) for f in ubah.FORMAT_FXL if f in fmt_list},
                judul=judul_kitab, pengarang=pengarang, tanpa_harakat=epub_tanpa_harakat,
            ))
            baris_fxl = ubah.ringkasan_fxl(halaman_fxl)
        else:
            baris_fxl = ('PERINGATAN: epub-fxl/fxl-json dilewati — citra/PDF sumber asli tidak ditemukan '
                         '(taruh PDF asal di folder hasil atau jalankan dari folder PDF itu).')

    print(f"→ {' · '.join(keluaran_list)} ({n} halaman, {np} peringatan)")
    if baris_fxl:
        print(baris_fxl)
    return manifest


def cmd_baca(a):
    fmt_keluaran = ubah.urai_format_keluaran(
        getattr(a, 'keluaran', 'docx,md,txt'),
        sah=ubah.FORMAT_KELUARAN_SAH if getattr(a, '_dari_ubah', False) else ubah.FORMAT_BACA_SAH,
        tanpa_docx=a.tanpa_docx,
    )
    os.makedirs(a.keluar, exist_ok=True)
    muat_kunci()
    utama = a.model or model_bawaan()
    kedua = (a.kedua or utama) if a.kedua is not None else None
    mushaf = _mushaf(a.mushaf)
    klien = {}                      # satu klien per penyedia; bacaan kedua boleh beda penyedia
    for m in (utama, kedua):
        if m and penyedia(m) not in klien:
            klien[penyedia(m)] = buat_klien(m)

    def baca(gambar, p, skema_pakai, model=None):
        model = model or utama
        return baca_json_rinci(
            gambar,
            p,
            skema_pakai,
            model=model,
            klien_=klien[penyedia(model)],
            resolusi=a.resolusi,
            thinking_level=a.thinking,
        )

    print(
        f'model: {utama} · resolusi: {a.resolusi} · profil: {a.profil} · kategori: {a.kategori}'
        + (f' · cadangan: {model_cadangan()}' if model_cadangan() and model_cadangan() != utama else '')
        + (f' · bacaan kedua: {kedua}' if kedua else '')
        + (' · verifikasi ayat: aktif' if mushaf else ' · verifikasi ayat: mati (mushaf tak ditemukan)')
    )

    antrean = []
    citra_per_nama = {}
    for nama, im, info in citra.urai_masukan(
        a.masukan, _urai_halaman(a.halaman), dpi=a.dpi, belah=a.belah, dengan_info=True, sisi=a.sisi,
    ):
        if 'pdf-cari' in fmt_keluaran:
            citra_per_nama[nama] = im
        elif any(f in fmt_keluaran for f in ubah.FORMAT_FXL):
            citra_per_nama[nama] = epub.kemas_citra(im)      # bytes JPEG, bukan Image utuh: hemat memori
        jalur = os.path.join(a.keluar, f'{nama}.json')
        if os.path.exists(jalur) and not a.timpa:
            print(f'{nama}: sudah ada (pakai --timpa untuk ulang)')
            continue
        potongan = citra.siapkan(im)
        if not potongan:
            d_kosong = sk.normalisasi_halaman(
                {'halaman': '', 'kepala': '', 'tata_letak': {'jenis': 'kosong', 'kolom': 1, 'posisi_nomor': 'tidak_ada', 'ada_garis_hamisy': False}, 'blok': [], 'hamisy': [], 'tepi': []},
                profil=a.profil,
                sumber=info,
            )
            with open(jalur, 'w', encoding='utf-8') as f:
                json.dump(d_kosong, f, ensure_ascii=False, indent=1)
            print(f'{nama}: halaman kosong (direkam untuk menjaga urutan halaman)')
            continue
        antrean.append((nama, jalur, potongan, info))

    gagal = []

    def _kerja(item):
        nama, jalur, potongan, info = item
        d = kitab.baca_halaman(
            potongan,
            model=utama,
            kedua=kedua,
            konteks=a.kitab,
            mushaf=mushaf,
            baca=baca,
            sumber=info,
            profil=a.profil,
            resolusi=a.resolusi,
            thinking_level=a.thinking,
            tata_letak=not a.skema_lama,
            kategori=a.kategori,
            tandai_salah_cetak=a.tandai_salah_cetak,
        )
        with open(jalur, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        return nama, d

    pekerja = max(1, int(a.pekerja or 1))
    if pekerja == 1:
        for item in antrean:
            nama, _, potongan, _ = item
            print(f'{nama}: {len(potongan)} citra → {utama}…', end=' ', flush=True)
            try:
                _, d = _kerja(item)
                print((f'{len(d["peringatan"])} peringatan' if d['peringatan'] else 'bersih') + _tanda_cadangan(d))
            except RuntimeError as e:
                print(f'GAGAL: {e}')
                gagal.append(f'{nama}: {e}')
    else:
        with ThreadPoolExecutor(max_workers=pekerja) as pool:
            fut_map = {pool.submit(_kerja, item): item[0] for item in antrean}
            for fut in as_completed(fut_map):
                nama = fut_map[fut]
                try:
                    _, d = fut.result()
                    print(f'{nama}: ' + (f'{len(d["peringatan"])} peringatan' if d['peringatan'] else 'bersih')
                          + _tanda_cadangan(d))
                except RuntimeError as e:
                    print(f'{nama}: GAGAL: {e}')
                    gagal.append(f'{nama}: {e}')

    _gabung_keluaran(
        a.keluar,
        profil=a.profil,
        mushaf=mushaf,
        buat_docx=not a.tanpa_docx,
        mode=a.mode,
        font=a.font,
        ukuran_kertas=getattr(a, 'ukuran', 'B5'),
        warna_ayat=a.warna_ayat,
        tandai_ragu=not a.bersih,
        gagal=gagal,
        keluaran=fmt_keluaran,
        dpi=a.dpi,
        kategori=a.kategori,
        penanda_matan=a.penanda_matan,
        tandai_salah_cetak=a.tandai_salah_cetak,
        citra_per_nama=citra_per_nama,
        mesin_pdf=getattr(a, 'mesin_pdf', 'otomatis'),
        sampul=bool(getattr(a, 'sampul', False)),
        daftar_isi=bool(getattr(a, 'daftar_isi', False)),
        judul_kitab=(getattr(a, 'kitab', '') or None),
        pengarang=getattr(a, 'pengarang', None),
        epub_tanpa_harakat=getattr(a, 'epub_tanpa_harakat', False),
    )


def cmd_ulang(a):
    folder = a.folder
    if not os.path.isdir(folder):
        sys.exit(f'ERROR: bukan folder hasil: {folder}')
    man = ulang.muat_manifest(folder)
    profil = a.profil or man.get('profil') or 'arab'
    kategori = a.kategori or man.get('kategori') or 'umum'
    penanda_matan = a.penanda_matan or man.get('penanda_matan') or 'otomatis'
    hanya = [x for x in (a.hanya or '').split(',') if x]
    nama_pilih = {x for x in (a.nama or '').split(',') if x} or None
    kandidat = ulang.pilih_halaman(folder, hanya=hanya, halaman=_urai_halaman(a.halaman), nama=nama_pilih)
    if not kandidat:
        print('tidak ada halaman berperingatan yang cocok — tidak ada yang dibaca ulang')
        return

    # cari citra tiap kandidat: dari --masukan (render ulang) atau PNG hasil `siapkan` di folder
    citra_kandidat = {}
    if a.masukan:
        perlu = {n for n, _, _ in kandidat}
        no_pdf = {(d.get('sumber') or {}).get('halaman_pdf') for _, d, _ in kandidat}
        pilih = None if None in no_pdf else no_pdf
        for nama, im, info in citra.urai_masukan(
            a.masukan, pilih, dpi=a.dpi, belah=a.belah, dengan_info=True, sisi=a.sisi,
        ):
            if nama in perlu:
                citra_kandidat[nama] = (citra.siapkan(im), info)
    else:
        for n, _, _ in kandidat:
            potongan = ulang.citra_folder(folder, n)
            if potongan:
                citra_kandidat[n] = (potongan, None)

    utama = a.model or model_bawaan()
    kedua = (a.kedua or utama) if a.kedua is not None else None
    mushaf = _mushaf(a.mushaf)
    klien = {}
    if any(citra_kandidat.get(n, ([], None))[0] for n, _, _ in kandidat):
        muat_kunci()             # klien hanya dibuat bila memang ada citra yang akan dibaca
        for m in (utama, kedua):
            if m and penyedia(m) not in klien:
                klien[penyedia(m)] = buat_klien(m)

    def baca(gambar, p, skema_pakai, model=None):
        model = model or utama
        return baca_json_rinci(
            gambar, p, skema_pakai, model=model, klien_=klien[penyedia(model)],
            resolusi=a.resolusi, thinking_level=a.thinking,
        )

    print(f'ulang: {len(kandidat)} halaman berperingatan · model: {utama} · resolusi: {a.resolusi}'
          + (f' · bacaan kedua: {kedua}' if kedua else ''))
    dir_ulang = os.path.join(folder, ulang.SUBFOLDER)
    os.makedirs(dir_ulang, exist_ok=True)
    ringkasan, hilang, gagal, baru_per_nama = [], [], [], {}
    for n, d_lama, terpilih in kandidat:
        if n not in citra_kandidat or not citra_kandidat[n][0]:
            print(f'{n}: citra tidak ditemukan — beri --masukan <pdf/gambar> asal')
            hilang.append(n)
            continue
        potongan, info = citra_kandidat[n]
        print(f'{n}: {len(terpilih)} peringatan → {utama}…', end=' ', flush=True)
        try:
            d_baru = kitab.baca_halaman(
                potongan, model=utama, kedua=kedua, konteks=a.kitab, mushaf=mushaf, baca=baca,
                sumber=d_lama.get('sumber') or info, profil=profil, resolusi=a.resolusi,
                thinking_level=a.thinking, tata_letak=not a.skema_lama, kategori=kategori,
                tandai_salah_cetak=a.tandai_salah_cetak or 'dugaan_salah_cetak' in d_lama,
                audit=ulang.teks_audit(terpilih),
            )
        except RuntimeError as e:
            print(f'GAGAL: {e}')
            gagal.append(f'{n}: {e}')
            continue
        with open(os.path.join(dir_ulang, f'{n}.json'), 'w', encoding='utf-8') as f:
            json.dump(d_baru, f, ensure_ascii=False, indent=1)
        r = ulang.bandingkan(n, d_lama, d_baru)
        ringkasan.append(r)
        baru_per_nama[n] = d_baru
        print(f"peringatan {r['jumlah_peringatan_lama']} → {r['jumlah_peringatan_baru']}, "
              f"selisih kata {len(r['selisih'])}")

    if a.terapkan:
        for n, d_baru in baru_per_nama.items():
            ulang.cadangkan_dan_terapkan(folder, n, d_baru)
    with open(os.path.join(dir_ulang, 'ulang.json'), 'w', encoding='utf-8') as f:
        json.dump({
            'model': utama, 'kedua': kedua, 'resolusi': a.resolusi, 'hanya': hanya,
            'diterapkan': bool(a.terapkan and baru_per_nama),
            'citra_tidak_ditemukan': hilang, 'gagal': gagal, 'halaman': ringkasan,
        }, f, ensure_ascii=False, indent=1)
    jalur_lap = os.path.join(dir_ulang, 'laporan-ulang.md')
    with open(jalur_lap, 'w', encoding='utf-8') as f:
        f.write(ulang.laporan_md(ringkasan, diterapkan=bool(a.terapkan and baru_per_nama)))

    if a.terapkan and baru_per_nama:
        _gabung_keluaran(
            folder, profil=profil, mushaf=mushaf, mode=a.mode, kategori=kategori,
            penanda_matan=penanda_matan, tandai_salah_cetak=a.tandai_salah_cetak,
        )
    status = 'diterapkan' if a.terapkan and baru_per_nama else 'belum diterapkan (pakai --terapkan)'
    print(f'→ {jalur_lap} ({len(ringkasan)} halaman dibaca ulang, {status})')
    if hilang or gagal:
        sys.exit(1)


def cmd_ubah(a):
    ke_list = ubah.urai_format_keluaran(a.ke, sah=ubah.FORMAT_KELUARAN_SAH, tanpa_docx=a.tanpa_docx)
    arah = ubah.klasifikasi_masukan(a.masukan, ke_list)
    if arah == 'visual':
        # PDF → EPUB FXL: lapisan teks PDF yang sehat dipakai langsung, tanpa model/API; selain itu lewat `baca`
        # (`jalur_fxl` menolak -o berupa berkas di jalur OCR).
        if ubah.jalur_fxl(a.masukan, a.keluar, ke_list, getattr(a, 'lapisan_teks', 'otomatis')) == 'pdf':
            hasil, halaman_fxl = ubah.pdf_ke_fxl(
                a.masukan, a.keluar, ke_list,
                pilih=_urai_halaman(getattr(a, 'halaman', None)),
                dpi=a.dpi,
                judul=(getattr(a, 'kitab', '') or None),
                pengarang=getattr(a, 'pengarang', None),
                tanpa_harakat=getattr(a, 'epub_tanpa_harakat', False),
            )
            print(f"→ {' · '.join(hasil)}")
            print(ubah.ringkasan_fxl(halaman_fxl))
            return hasil
        a.keluaran = ','.join(ke_list)
        a._dari_ubah = True
        return cmd_baca(a)
    hasil = ubah.ubah_lokal(
        a.masukan,
        a.keluar,
        ke_list,
        mode=a.mode,
        font=a.font,
        ukuran=a.ukuran,
        ukuran_font=a.ukuran_font,
        warna_ayat=a.warna_ayat,
        bersih=a.bersih,
        profil=a.profil,
        kategori=a.kategori,
        dpi=a.dpi,
        penanda_matan=a.penanda_matan,
        tandai_salah_cetak=a.tandai_salah_cetak,
        mesin_pdf=getattr(a, 'mesin_pdf', 'otomatis'),
        sampul=bool(getattr(a, 'sampul', False)),
        daftar_isi=bool(getattr(a, 'daftar_isi', False)),
        judul_kitab=(getattr(a, 'kitab', '') or None),
        pengarang=getattr(a, 'pengarang', None),
        epub_tanpa_harakat=getattr(a, 'epub_tanpa_harakat', False),
    )
    print(f"→ {' · '.join(hasil)}")
    return hasil


def cmd_gabung(a):
    if not os.path.isdir(a.folder):
        sys.exit(f'ERROR: bukan folder hasil OCR: {a.folder}')
    mushaf = _mushaf(a.mushaf)
    keluaran = (
        ubah.urai_format_keluaran(a.keluaran, sah=ubah.FORMAT_KELUARAN_SAH, tanpa_docx=a.tanpa_docx)
        if getattr(a, 'keluaran', None)
        else None
    )
    _gabung_keluaran(
        a.folder,
        profil=a.profil,
        mushaf=mushaf,
        periksa_ulang=True,
        buat_docx=not a.tanpa_docx,
        mode=a.mode,
        font=a.font,
        ukuran_kertas=a.ukuran,
        warna_ayat=a.warna_ayat,
        tandai_ragu=not a.bersih,
        keluaran=keluaran,
        kategori=a.kategori,
        penanda_matan=a.penanda_matan,
        tandai_salah_cetak=a.tandai_salah_cetak,
        mesin_pdf=getattr(a, 'mesin_pdf', 'otomatis'),
        sampul=bool(getattr(a, 'sampul', False)),
        daftar_isi=bool(getattr(a, 'daftar_isi', False)),
        judul_kitab=(getattr(a, 'kitab', '') or None),
        pengarang=getattr(a, 'pengarang', None),
        epub_tanpa_harakat=getattr(a, 'epub_tanpa_harakat', False),
    )


def cmd_word(a):
    daftar = word.muat_halaman_dari_jalur(a.masukan)
    jalur = word.bangun_docx(
        daftar,
        a.keluar,
        mode=a.mode,
        font=a.font,
        ukuran_dasar=a.ukuran_font,
        warna_ayat=a.warna_ayat,
        tandai_ragu=not a.bersih,
        ukuran_kertas=a.ukuran,
        tampilkan_kosong=not a.lewati_kosong,
        kategori=a.kategori,
        penanda_matan=a.penanda_matan,
        tandai_salah_cetak=a.tandai_salah_cetak,
    )
    print(f'→ {jalur} ({len(daftar)} halaman · mode: {a.mode})')


def _baca_teks_berkas(jalur, hanya_matan=False, penanda_matan='otomatis'):
    if os.path.isdir(jalur):
        daftar = word.muat_halaman_dari_jalur(jalur)
        if hanya_matan:
            return '\n'.join(
                '\n'.join(kitab.teks_matan_halaman(x, penanda_matan=penanda_matan))
                for x in daftar
            )
        return '\n'.join(sk.teks_penuh_halaman(x) for x in daftar)
    rendah = jalur.lower()
    if rendah.endswith('.docx'):
        return word.ekstrak_teks_docx(jalur)
    if rendah.endswith('.json'):
        with open(jalur, encoding='utf-8') as f:
            data = json.load(f)
        daftar = [data] if isinstance(data, dict) else [x for x in data if isinstance(x, dict)]
        if hanya_matan:
            return '\n'.join(
                '\n'.join(kitab.teks_matan_halaman(x, penanda_matan=penanda_matan))
                for x in daftar
            )
        return '\n'.join(sk.teks_penuh_halaman(x) for x in daftar)
    with open(jalur, encoding='utf-8') as f:
        teks = f.read()
    if hanya_matan and rendah.endswith('.md'):
        return ukur.ekstrak_matan_markdown(teks, penanda_matan=penanda_matan)
    return teks


def cmd_periksa(a):
    mushaf = _mushaf(a.mushaf)
    total = 0
    for jalur in a.masukan:
        if jalur.lower().endswith('.json'):
            with open(jalur, encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict):
                p = kitab.periksa_halaman(data, mushaf=mushaf, profil=a.profil)
            else:
                halaman_list = [x for x in data if isinstance(x, dict)]
                p = []
                for h in halaman_list:
                    p.extend(kitab.periksa_halaman(h, mushaf=mushaf, profil=a.profil))
                p.extend(kitab.periksa_kontinuitas_halaman(halaman_list))
        else:
            teks = _baca_teks_berkas(jalur)
            p = arab.periksa(teks, profil=a.profil) + (ayat.verifikasi(teks, mushaf) if mushaf else [])
        total += len(p)
        print(f'{jalur}: {len(p)} peringatan')
        for x in p:
            print(f'  - {x}')
    sys.exit(1 if total else 0)


def cmd_ukur(a):
    for jalur in (a.hasil, a.pembanding):
        if not os.path.exists(jalur):
            sys.exit(f'ERROR: berkas/folder tidak ditemukan: {jalur}')
    penanda_matan = getattr(a, 'penanda_matan', 'otomatis')
    teks_hasil = _baca_teks_berkas(a.hasil, hanya_matan=a.hanya_matan, penanda_matan=penanda_matan)
    teks_pembanding = _baca_teks_berkas(a.pembanding, hanya_matan=a.hanya_matan, penanda_matan=penanda_matan)
    r = ukur.ukur(
        teks_hasil,
        teks_pembanding,
        profil=a.profil,
        abaikan_harakat=a.abaikan_harakat,
        abaikan_tanda_baca=a.abaikan_tanda_baca,
        abaikan_nomor_catatan=a.abaikan_nomor_catatan,
        satukan_alif=a.satukan_alif,
        maks_selisih=a.maks_selisih,
    )
    opsi_aktif = [
        bendera
        for aktif, bendera in (
            (a.hanya_matan, '--hanya-matan'),
            (a.abaikan_harakat, '--abaikan-harakat'),
            (a.abaikan_tanda_baca, '--abaikan-tanda-baca'),
            (a.abaikan_nomor_catatan, '--abaikan-nomor-catatan'),
            (a.satukan_alif, '--satukan-alif'),
        )
        if aktif
    ]
    r['berkas_hasil'] = a.hasil
    r['berkas_pembanding'] = a.pembanding
    r['hanya_matan'] = bool(a.hanya_matan)
    r['opsi_aktif'] = opsi_aktif
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return
    catatan_harakat = ' (tanpa harakat)' if r['abaikan_harakat'] else ''
    catatan_der = ' [pembanding gundul]' if r['huruf_berharakat_pembanding'] == 0 else ''
    print(f"Hasil      : {a.hasil}" + (' [hanya matan]' if r['hanya_matan'] else ''))
    print(f"Pembanding : {a.pembanding}")
    print(f"Opsi aktif : {' '.join(opsi_aktif) if opsi_aktif else 'tidak ada (normalisasi aman saja)'}")
    print(f"CER{catatan_harakat:<16}: {r['cer'] * 100:.2f}% ({r['karakter_edit']} / {r['karakter_pembanding']} karakter)")
    print(f"WER{catatan_harakat:<16}: {r['wer'] * 100:.2f}% ({r['kata_edit']} / {r['kata_pembanding']} kata)")
    print(f"DER (harakat)      : {r['der'] * 100:.2f}% ({r['harakat_salah']} / {r['huruf_selaras']} huruf selaras){catatan_der}")
    selisih = r['selisih_terbesar']
    if not selisih:
        print('Selisih    : tidak ada (identik)')
        return
    print(f'Top {len(selisih)} selisih terbesar:')
    for idx, s in enumerate(selisih, 1):
        konteks = f" setelah «{s['sebelum']}»" if s['sebelum'] else ''
        print(
            f"  {idx}. [baris {s['baris_pembanding']}→{s['baris_hasil']}, {s['jenis']}, bobot {s['bobot']}]"
            f"{konteks}: «{s['hasil']}» ↔ «{s['pembanding']}»"
        )


def cmd_kontrak(a):
    data = kitab.ekspor_kontrak()
    teks = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    if a.keluar and a.keluar != '-':
        induk = os.path.dirname(os.path.abspath(a.keluar))
        if induk:
            os.makedirs(induk, exist_ok=True)
        with open(a.keluar, 'w', encoding='utf-8') as f:
            f.write(teks)
        print(f'→ {a.keluar}')
    else:
        print(teks, end='')


def cmd_layani(a):
    layanan.jalankan_server(
        host=a.host,
        port=a.port,
        token=a.token,
        maks_unggah=a.maks_unggah,
        model=a.model,
    )


def cmd_mcp(_a):
    mcp_server.layani_stdio()


def cmd_sintetis(a):
    try:
        hasil = sintetis.bangun_dataset_sintetis(
            a.masukan,
            a.keluar,
            ukuran=a.ukuran,
            font=a.font,
            ukuran_font=a.ukuran_font,
            mode=a.mode,
            dpi=a.dpi,
            degradasi=a.degradasi,
            benih=a.benih,
            profil=a.profil,
            mesin_pdf=a.mesin_pdf,
        )
    except (RuntimeError, ValueError) as e:      # mis. WeasyPrint belum terpasang
        sys.exit(f'ERROR: {e}')
    if a.json:
        print(json.dumps(hasil, ensure_ascii=False, indent=2))
        return
    print(
        f"→ {hasil['keluar']}/ ({hasil['jumlah_halaman_pdf']} hal PDF/PNG, "
        f"gt: {hasil['jumlah_halaman_gt']} hal · degradasi: {hasil['degradasi']})"
    )


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog='ocr-arab',
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest='perintah', required=True)

    c = sub.add_parser('cek-pdf', help='inspect PDF text layers, page sizes, two-page spreads and crop boxes offline')
    c.add_argument('masukan', nargs='+', help='one or more PDF files')
    c.add_argument('--sampel', type=int, default=12, help='number of pages to sample per PDF (default: %(default)s)')
    c.add_argument('--json', action='store_true', help='print the results as JSON')
    c.set_defaults(f=cmd_cek_pdf)

    s = sub.add_parser('siapkan', help='buat citra siap-baca + sumber.json (tanpa API)')
    s.add_argument('masukan', nargs='+')
    s.add_argument('-o', '--keluar', required=True)
    s.add_argument('--halaman')
    s.add_argument('--dpi', type=int, default=300)
    s.add_argument('--belah', choices=('tidak', 'ya', 'otomatis'), default='tidak',
                   help='belah halaman ganda 2-up RTL (kanan dulu lalu kiri)')
    s.add_argument('--sisi', choices=citra.SISI_SAH, default='otomatis',
                   help='sisi halaman: otomatis (bawaan) | kanan | kiri | ganda (belah 2-up)')
    s.add_argument('--lipat', action='store_true', help='lipat strip lebar untuk huruf lebih besar')
    s.add_argument('--kitab', default='', help='nama kitab/konteks untuk TUGAS.md')
    s.add_argument('--profil', choices=sk.PROFIL_SAH, default='arab',
                   help='profil naskah untuk TUGAS.md: arab (bawaan) | pegon | dwibahasa | manuskrip')
    s.add_argument('--kategori', choices=sk.KATEGORI_SAH, default='umum',
                   help='kategori kitab untuk TUGAS.md: umum (bawaan) | mushaf | hadits | matan | matan_syarah | matan_syarah_hasyiah | syarah | hasyiah')
    s.add_argument('--tandai-salah-cetak', action='store_true',
                   help='minta model melaporkan dugaan salah cetak penerbit di TUGAS.md (hanya melapor, tanpa koreksi)')
    s.set_defaults(f=cmd_siapkan)

    b = sub.add_parser('baca', help='OCR lewat model vision → JSON + hasil.docx + hasil.md + hasil.txt + laporan.md')
    b.add_argument('masukan', nargs='+')
    b.add_argument('-o', '--keluar', required=True)
    b.add_argument('--halaman', help='halaman PDF, mis. 3-10,14')
    b.add_argument('--model', help='model utama: gemini-… | claude-… | gpt-… | langganan:claude[:M] | '
                                   'langganan:agy[:M] | langganan:codex[:M] | langganan:opencode[:P/M] '
                                   '(bawaan: $OCR_ARAB_MODEL atau gemini-4-hydrogen; cadangan: '
                                   '$OCR_ARAB_MODEL_CADANGAN, daftar dipisah koma)')
    b.add_argument('--kedua', nargs='?', const='', default=None, metavar='MODEL',
                   help='baca dua kali dan laporkan selisihnya; MODEL kosong = model yang sama, '
                        'beda penyedia = saling cek lebih kuat')
    b.add_argument('--resolusi', choices=RESOLUSI_SAH, default='high',
                   help='resolusi citra API (bawaan: high; ultra_high untuk tulisan sangat halus)')
    b.add_argument('--thinking', choices=THINKING_SAH, default=None,
                   help='tingkat penalaran model (opsional: minimal/low/medium/high)')
    b.add_argument('--kitab', default='', help='nama kitab/konteks untuk prompt')
    b.add_argument('--profil', choices=sk.PROFIL_SAH, default='arab',
                   help='profil naskah: arab (bawaan) | pegon | dwibahasa | manuskrip')
    b.add_argument('--kategori', choices=sk.KATEGORI_SAH, default='umum',
                   help='kategori kitab: umum (bawaan) | mushaf | hadits | matan | matan_syarah | matan_syarah_hasyiah | syarah | hasyiah')
    b.add_argument('--penanda-matan', choices=sk.PENANDA_MATAN_SAH, default='otomatis',
                   help='penanda matan inline di dalam syarah: otomatis (bawaan) | ayat | kurung | guillemet | tidak')
    b.add_argument('--belah', choices=('tidak', 'ya', 'otomatis'), default='tidak',
                   help='belah halaman ganda 2-up RTL (kanan dulu lalu kiri)')
    b.add_argument('--sisi', choices=citra.SISI_SAH, default='otomatis',
                   help='sisi halaman: otomatis (bawaan) | kanan | kiri | ganda (belah 2-up)')
    b.add_argument('--dpi', type=int, default=300, help='DPI render PDF (bawaan: 300)')
    b.add_argument('--mushaf', help='JSON mushaf untuk verifikasi ﴿…﴾')
    b.add_argument('--pekerja', type=int, default=1, help='jumlah pekerja paralel (bawaan: 1)')
    b.add_argument('--mode', choices=('replika', 'mengalir'), default='replika',
                   help='tata letak Word: replika (bawaan, sama dengan PDF) | mengalir')
    b.add_argument('--font', default=word.FONT_BAWAAN, help='font Arab untuk Word')
    b.add_argument('--warna-ayat', default=None, help='warna opsional kutipan ﴿…﴾ (marun/hijau/#HEX)')
    b.add_argument('--bersih', action='store_true', help='jangan sorot kuning ⟦…⟧ di Word')
    b.add_argument('--tandai-salah-cetak', action='store_true',
                   help='minta model melaporkan dugaan salah cetak penerbit (hanya melapor, teks tetap persis cetakan)')
    b.add_argument('--tanpa-docx', action='store_true', help='lewati pembuatan hasil.docx')
    b.add_argument('--keluaran', default='docx,md,txt',
                   help='format keluaran dipisah koma: docx,md,txt,pdf,pdf-cari,epub-fxl,fxl-json (bawaan: docx,md,txt)')
    b.add_argument('--mesin-pdf', choices=pdf.MESIN_PDF_SAH, default='otomatis',
                   help='mesin pembuat PDF: otomatis (bawaan, WeasyPrint bila tersedia) | weasyprint | pymupdf')
    b.add_argument('--sampul', action='store_true', help='tambahkan halaman sampul (untuk PDF mode mengalir)')
    b.add_argument('--daftar-isi', action='store_true', help='tambahkan halaman daftar isi (untuk PDF mode mengalir)')
    b.add_argument('--pengarang', default=None, help='nama pengarang pada sampul PDF')
    b.add_argument('--epub-tanpa-harakat', action='store_true',
                   help='epub-fxl/fxl-json: lapisan teks ditulis tanpa harakat (citra halaman & JSON OCR tetap utuh)')
    b.add_argument('--skema-lama', action='store_true', help='pakai skema v1 sederhana tanpa blok tata letak')
    b.add_argument('--timpa', action='store_true', help='ulang halaman yang sudah ada')
    b.set_defaults(f=cmd_baca)

    ub = sub.add_parser('ubah', help='konversi dua arah: PDF/foto→Word/teks (OCR) atau Word/teks/JSON→PDF/PNG/Word/teks (tanpa API)')
    ub.add_argument('masukan', nargs='+')
    ub.add_argument('-o', '--keluar', required=True, help='berkas tujuan atau folder keluaran')
    ub.add_argument('--ke', required=True,
                    help='format tujuan dipisah koma: docx,md,txt,pdf,pdf-cari,png,epub-fxl,fxl-json')
    ub.add_argument('--lapisan-teks', choices=ubah.LAPISAN_TEKS_SAH, default='otomatis',
                    help='sumber teks PDF → epub-fxl/fxl-json: otomatis (bawaan: lapisan teks PDF bila digital & sehat, '
                         'selain itu OCR) | pdf (tanpa model; halaman tanpa teks hanya gambar) | ocr (selalu lewat model)')
    ub.add_argument('--ukuran', choices=('B5', 'A4', 'A5'), default='B5',
                    help='ukuran kertas bila sumber.json tidak ada (bawaan: B5)')
    ub.add_argument('--mode', choices=('replika', 'mengalir'), default='replika')
    ub.add_argument('--font', default=word.FONT_BAWAAN)
    ub.add_argument('--ukuran-font', type=float, default=None, help='paksa ukuran font badan (pt)')
    ub.add_argument('--warna-ayat', default=None, help='warna kutipan ﴿…﴾ (marun/hijau/biru/#HEX)')
    ub.add_argument('--bersih', action='store_true', help='jangan sorot ⟦…⟧')
    ub.add_argument('--tandai-salah-cetak', action='store_true',
                    help='laporkan/sorot dugaan salah cetak penerbit (hanya melapor, teks tetap persis cetakan)')
    ub.add_argument('--profil', choices=sk.PROFIL_SAH, default='arab')
    ub.add_argument('--kategori', choices=sk.KATEGORI_SAH, default='umum',
                    help='kategori kitab: umum (bawaan) | mushaf | hadits | matan | matan_syarah | matan_syarah_hasyiah | syarah | hasyiah')
    ub.add_argument('--penanda-matan', choices=sk.PENANDA_MATAN_SAH, default='otomatis',
                    help='penanda matan inline di dalam syarah: otomatis (bawaan) | ayat | kurung | guillemet | tidak')
    ub.add_argument('--halaman', help='halaman PDF, mis. 3-10,14 (untuk masukan PDF)')
    ub.add_argument('--model', help='model untuk masukan PDF/foto')
    ub.add_argument('--kedua', nargs='?', const='', default=None, metavar='MODEL',
                    help='bacaan kedua untuk masukan PDF/foto')
    ub.add_argument('--resolusi', choices=RESOLUSI_SAH, default='high')
    ub.add_argument('--thinking', choices=THINKING_SAH, default=None)
    ub.add_argument('--kitab', default='', help='nama kitab/konteks untuk prompt/sampul PDF')
    ub.add_argument('--belah', choices=('tidak', 'ya', 'otomatis'), default='tidak')
    ub.add_argument('--sisi', choices=citra.SISI_SAH, default='otomatis',
                    help='sisi halaman: otomatis (bawaan) | kanan | kiri | ganda (belah 2-up)')
    ub.add_argument('--dpi', type=int, default=300, help='DPI render PDF (bawaan: 300; 200 untuk keluaran PNG lokal)')
    ub.add_argument('--mushaf', help='JSON mushaf untuk verifikasi ﴿…﴾')
    ub.add_argument('--pekerja', type=int, default=1)
    ub.add_argument('--tanpa-docx', action='store_true')
    ub.add_argument('--mesin-pdf', choices=pdf.MESIN_PDF_SAH, default='otomatis',
                    help='mesin pembuat PDF: otomatis (bawaan) | weasyprint | pymupdf')
    ub.add_argument('--sampul', action='store_true', help='tambahkan halaman sampul (PDF mengalir)')
    ub.add_argument('--daftar-isi', action='store_true', help='tambahkan halaman daftar isi (PDF mengalir)')
    ub.add_argument('--pengarang', default=None, help='nama pengarang pada sampul PDF')
    ub.add_argument('--epub-tanpa-harakat', action='store_true',
                    help='epub-fxl/fxl-json: lapisan teks ditulis tanpa harakat (citra halaman & JSON OCR tetap utuh)')
    ub.add_argument('--skema-lama', action='store_true')
    ub.add_argument('--timpa', action='store_true')
    ub.set_defaults(f=cmd_ubah)

    g = sub.add_parser('gabung', help='periksa ulang JSON hasil suntingan & bangun ulang Word/MD/TXT/laporan (tanpa API)')
    g.add_argument('folder', help='folder keluaran hasil ocr-arab baca')
    g.add_argument('--profil', choices=sk.PROFIL_SAH, default='arab')
    g.add_argument('--kategori', choices=sk.KATEGORI_SAH, default='umum')
    g.add_argument('--penanda-matan', choices=sk.PENANDA_MATAN_SAH, default='otomatis')
    g.add_argument('--mushaf')
    g.add_argument('--mode', choices=('replika', 'mengalir'), default='replika')
    g.add_argument('--font', default=word.FONT_BAWAAN)
    g.add_argument('--ukuran', choices=('B5', 'A4', 'A5'), default='B5')
    g.add_argument('--warna-ayat', default=None)
    g.add_argument('--bersih', action='store_true')
    g.add_argument('--tandai-salah-cetak', action='store_true')
    g.add_argument('--tanpa-docx', action='store_true')
    g.add_argument('--keluaran', default=None,
                   help='format keluaran opsional dipisah koma: docx,md,txt,pdf,pdf-cari,png,epub-fxl,fxl-json '
                        '(bawaan: docx,md,txt)')
    g.add_argument('--kitab', default='', help='judul kitab untuk sampul/running header PDF')
    g.add_argument('--mesin-pdf', choices=pdf.MESIN_PDF_SAH, default='otomatis',
                   help='mesin pembuat PDF: otomatis (bawaan) | weasyprint | pymupdf')
    g.add_argument('--sampul', action='store_true', help='tambahkan halaman sampul (PDF mengalir)')
    g.add_argument('--daftar-isi', action='store_true', help='tambahkan halaman daftar isi (PDF mengalir)')
    g.add_argument('--pengarang', default=None, help='nama pengarang pada sampul PDF')
    g.add_argument('--epub-tanpa-harakat', action='store_true',
                   help='epub-fxl/fxl-json: lapisan teks ditulis tanpa harakat (citra halaman & JSON OCR tetap utuh)')
    g.set_defaults(f=cmd_gabung)

    w = sub.add_parser('word', help='ekspor folder/berkas JSON ke Word (.docx) RTL (tanpa API)')
    w.add_argument('masukan', help='folder keluaran OCR atau berkas .json')
    w.add_argument('-o', '--keluar', required=True, help='jalur berkas .docx tujuan')
    w.add_argument('--mode', choices=('replika', 'mengalir'), default='replika',
                   help='replika (bawaan: 1 hal PDF = 1 hal Word, ukuran & tata letak sesuai PDF) | mengalir')
    w.add_argument('--font', default=word.FONT_BAWAAN)
    w.add_argument('--ukuran', choices=('B5', 'A4', 'A5'), default='B5',
                   help='ukuran kertas bawaan untuk mode mengalir atau gambar tanpa dimensi PDF')
    w.add_argument('--ukuran-font', type=float, default=None, help='paksa ukuran font badan (pt)')
    w.add_argument('--warna-ayat', default=None, help='warna kutipan ﴿…﴾ (marun/hijau/biru/#HEX)')
    w.add_argument('--bersih', action='store_true', help='jangan sorot kuning ⟦…⟧')
    w.add_argument('--tandai-salah-cetak', action='store_true', help='sorot kata dugaan salah cetak di Word')
    w.add_argument('--lewati-kosong', action='store_true', help='jangan tulis penanda pada halaman kosong')
    w.add_argument('--kategori', choices=sk.KATEGORI_SAH, default='umum')
    w.add_argument('--penanda-matan', choices=sk.PENANDA_MATAN_SAH, default='otomatis')
    w.set_defaults(f=cmd_word)

    p = sub.add_parser('periksa', help='check Arabic text offline and report potential errors')
    p.add_argument('masukan', nargs='+', help='one or more Arabic text files (.md, .txt, .docx or .json)')
    p.add_argument('--profil', choices=sk.PROFIL_SAH, default='arab', help='text profile (default: %(default)s)')
    p.add_argument('--mushaf', help='path to a mushaf JSON file for checking Quran quotations')
    p.set_defaults(f=cmd_periksa)

    u = sub.add_parser('ukur', help='measure character, word and diacritic error rates against a reference')
    u.add_argument('hasil', help='OCR output directory or file (.md, .txt, .docx or .json)')
    u.add_argument('pembanding', help='reference directory or file (.md, .txt, .docx or .json)')
    u.add_argument('--profil', choices=sk.PROFIL_SAH, default='arab', help='text profile (default: %(default)s)')
    u.add_argument('--abaikan-harakat', action='store_true',
                   help='ignore diacritics (harakat) for CER and WER but keep them for DER')
    u.add_argument('--abaikan-tanda-baca', action='store_true',
                   help='ignore punctuation and tatweel (ـ)')
    u.add_argument('--abaikan-nomor-catatan', action='store_true',
                   help='ignore inline footnote markers such as (١), [٢] and (3)')
    u.add_argument('--satukan-alif', action='store_true',
                   help='treat alif variants (ٱ أ إ آ) as ا')
    u.add_argument('--hanya-matan', action='store_true',
                   help='compare only the main text (matan) in directories, .json files and .md files')
    u.add_argument('--penanda-matan', choices=sk.PENANDA_MATAN_SAH, default='otomatis',
                   help='inline marker for extracting the main text with --hanya-matan (default: %(default)s)')
    u.add_argument('--maks-selisih', type=int, default=10,
                   help='limit the number of largest differences shown (default: %(default)s)')
    u.add_argument('--json', action='store_true', help='print the results as JSON')
    u.set_defaults(f=cmd_ukur)

    ul = sub.add_parser('ulang', help='re-OCR terarah hanya halaman berperingatan + laporan diff sebelum/sesudah')
    ul.add_argument('folder', help='folder hasil `baca`/`gabung` (berisi <nama>.json)')
    ul.add_argument('--masukan', nargs='+', help='PDF/gambar/folder asal untuk render ulang '
                                                '(bawaan: PNG hasil `siapkan` di folder itu)')
    ul.add_argument('--model', help='model baca ulang (sebaiknya lebih kuat dari bacaan pertama)')
    ul.add_argument('--kedua', nargs='?', const='', default=None, metavar='MODEL',
                    help='bacaan kedua pada baca ulang; MODEL kosong = model yang sama')
    ul.add_argument('--resolusi', choices=RESOLUSI_SAH, default='ultra_high',
                    help='resolusi citra API (bawaan: ultra_high)')
    ul.add_argument('--thinking', choices=THINKING_SAH, default=None)
    ul.add_argument('--hanya', help='hanya peringatan yang memuat salah satu teks ini, dipisah koma '
                                    '(mis. "BEDA BACA,⟦")')
    ul.add_argument('--halaman', help='batasi ke halaman PDF, mis. 3-10,14')
    ul.add_argument('--nama', help='batasi ke nama JSON tertentu, dipisah koma')
    ul.add_argument('--kitab', default='', help='nama kitab/konteks untuk prompt')
    ul.add_argument('--profil', choices=sk.PROFIL_SAH, default=None, help='bawaan: dari manifest.json')
    ul.add_argument('--kategori', choices=sk.KATEGORI_SAH, default=None, help='bawaan: dari manifest.json')
    ul.add_argument('--penanda-matan', choices=sk.PENANDA_MATAN_SAH, default=None,
                    help='bawaan: dari manifest.json')
    ul.add_argument('--tandai-salah-cetak', action='store_true',
                    help='minta laporan dugaan salah cetak (otomatis aktif bila JSON lama memakainya)')
    ul.add_argument('--belah', choices=('tidak', 'ya', 'otomatis'), default='tidak',
                    help='samakan dengan saat `baca` agar nama halaman cocok')
    ul.add_argument('--sisi', choices=citra.SISI_SAH, default='otomatis')
    ul.add_argument('--dpi', type=int, default=300)
    ul.add_argument('--mushaf', help='JSON mushaf untuk verifikasi ﴿…﴾')
    ul.add_argument('--mode', choices=('replika', 'mengalir'), default='replika',
                    help='tata letak Word saat --terapkan membangun ulang keluaran')
    ul.add_argument('--skema-lama', action='store_true', help='pakai skema v1 sederhana')
    ul.add_argument('--terapkan', action='store_true',
                    help='timpa <nama>.json dengan bacaan baru (lama dicadangkan di ulang/lama/) '
                         'lalu bangun ulang keluaran; tanpa ini hanya menulis ulang/<nama>.json + laporan')
    ul.set_defaults(f=cmd_ulang)

    k = sub.add_parser('kontrak', help='ekspor kontrak JSON (aturan, skema, templat prompt) tanpa API')
    k.add_argument('-o', '--keluar', default='-', help='jalur berkas .json tujuan (bawaan: stdout)')
    k.set_defaults(f=cmd_kontrak)

    ly = sub.add_parser('layani', help='jalankan server HTTP lokal (bawaan 127.0.0.1:8765)')
    ly.add_argument('--host', default='127.0.0.1', help='alamat host (bawaan: 127.0.0.1; pakai 0.0.0.0 untuk Wi-Fi)')
    ly.add_argument('--port', type=int, default=8765, help='port HTTP (bawaan: 8765)')
    ly.add_argument('--token', default=None,
                    help='token akses (wajib bila --host selain 127.0.0.1/localhost; bawaan: env OCR_ARAB_TOKEN)')
    ly.add_argument('--maks-unggah', type=int, default=None, help='batas ukuran unggahan (byte)')
    ly.add_argument('--model', default=None,
                    help='model bawaan server, mis. langganan:claude | langganan:agy '
                         '(bawaan: $OCR_ARAB_MODEL atau gemini-4-hydrogen)')
    ly.set_defaults(f=cmd_layani)

    mc = sub.add_parser('mcp', help='jalankan server MCP melalui stdio (tanpa jaringan untuk tool lokal)')
    mc.set_defaults(f=cmd_mcp)

    si = sub.add_parser('sintetis', help='bangun dataset sintetis & benchmark Arab (PDF + PNG + GT) tanpa API')
    si.add_argument('masukan', nargs='+', help='berkas (.txt/.md/.json) atau folder halaman JSON/MD')
    si.add_argument('-o', '--keluar', required=True, help='folder tujuan dataset sintetis')
    si.add_argument('--ukuran', choices=sintetis.UKURAN_SAH, default='A5', help='ukuran kertas (bawaan: A5)')
    si.add_argument('--font', default=None, help='nama font Arab untuk rendering WeasyPrint (opsional)')
    si.add_argument('--ukuran-font', type=float, default=None, help='ukuran font dasar dalam pt (opsional)')
    si.add_argument('--mode', choices=sintetis.MODE_SAH, default='mengalir', help='tata letak PDF: mengalir (bawaan) | replika')
    si.add_argument('--dpi', type=int, default=200, help='DPI render halaman PNG (bawaan: 200)')
    si.add_argument('--degradasi', choices=sintetis.DEGRADASI_SAH, default='tidak',
                    help='simulasi degradasi scan via Pillow: tidak (bawaan) | ringan | sedang')
    si.add_argument('--benih', type=int, default=42, help='seed deterministik untuk degradasi (bawaan: 42)')
    si.add_argument('--profil', choices=sk.PROFIL_SAH, default='arab',
                    help='profil naskah: arab (bawaan) | pegon | dwibahasa | manuskrip')
    si.add_argument('--mesin-pdf', choices=('weasyprint', 'pymupdf'), default='weasyprint',
                    help='mesin render: weasyprint (bawaan, harakat paling rapi) | pymupdf (cadangan tanpa WeasyPrint)')
    si.add_argument('--json', action='store_true', help='cetak ringkasan JSON')
    si.set_defaults(f=cmd_sintetis)

    a = ap.parse_args(argv)
    a.f(a)


if __name__ == '__main__':
    main()
