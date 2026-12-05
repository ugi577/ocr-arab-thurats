# -*- coding: utf-8 -*-
"""Konversi dua arah `ocr-arab ubah` (tanpa jaringan untuk arah lokal word/teks/json ↔ pdf/png/word/teks)."""
import json
import os
import tempfile

from . import arab, citra, epub, kitab, pdf, skema as sk, word

FORMAT_FXL = ('epub-fxl', 'fxl-json')          # Kontrak EPUB FXL v1 (docs/KONTRAK-EPUB-FXL.md)
FORMAT_KELUARAN_SAH = ('docx', 'md', 'txt', 'pdf', 'pdf-cari', 'png') + FORMAT_FXL
FORMAT_BACA_SAH = ('docx', 'md', 'txt', 'pdf', 'pdf-cari') + FORMAT_FXL
EKST_TEKS_WORD = ('.docx', '.md', '.txt', '.json')
NAMA_HASIL_FXL = {'epub-fxl': 'hasil-fxl.epub', 'fxl-json': 'hasil-fxl.json'}
EKST_FXL = {'epub-fxl': '.epub', 'fxl-json': '.json'}
LAPISAN_TEKS_SAH = ('otomatis', 'pdf', 'ocr')
DPI_FXL_MAKS = 220                              # citra EPUB dibatasi sisi 2200 px; render lebih tajam sia-sia


def urai_format_keluaran(teks, sah=FORMAT_KELUARAN_SAH, tanpa_docx=False):
    """Urai string format dipisah koma (mis. 'docx,md,txt,pdf') menjadi daftar terurut unik."""
    bagian = [x.strip().lower() for x in str(teks or '').split(',') if x.strip()]
    if not bagian:
        raise SystemExit('ERROR: format keluaran tidak boleh kosong.')
    hasil = []
    for fmt in bagian:
        if fmt not in sah:
            raise SystemExit(
                f'ERROR: format keluaran tidak dikenal: {fmt!r}. Pilihan: {", ".join(sah)}'
            )
        if fmt not in hasil:
            hasil.append(fmt)
    if tanpa_docx and 'docx' in hasil:
        hasil.remove('docx')
    if not hasil:
        raise SystemExit('ERROR: tidak ada format keluaran tersisa setelah --tanpa-docx.')
    return hasil


def _ekst_normal(jalur):
    rendah = jalur.lower()
    if rendah.endswith(('.jpg', '.jpeg')):
        return 'jpg'
    if rendah.endswith(('.tif', '.tiff')):
        return 'tif'
    if rendah.endswith(('.heic', '.heif')):
        return 'heic'
    return os.path.splitext(rendah)[1].lstrip('.')


def klasifikasi_masukan(jalur_list, ke_list):
    """Kenali arah konversi dari ekstensi masukan & validasi kombinasi dengan `ke_list`.
    Mengembalikan 'visual' (pdf/foto → jalur `baca`) atau 'lokal' (word/teks/json → tanpa API)."""
    if not jalur_list:
        raise SystemExit('ERROR: berkas atau folder masukan harus diisi.')
    kelompok = set()
    ekst_visual = set()
    ekst_lokal = set()

    for jalur in jalur_list:
        if not os.path.exists(jalur):
            raise SystemExit(f'ERROR: berkas/folder masukan tidak ditemukan: {jalur}')
        if os.path.isdir(jalur):
            isi = sorted(os.listdir(jalur))
            ada_json_hlm = any(
                n.endswith('.json') and n not in sk.BERKAS_META_JSON
                for n in isi
            )
            if ada_json_hlm:
                kelompok.add('lokal')
                ekst_lokal.add('json')
                continue
            visual_dlm = [
                n for n in isi
                if n.lower().endswith(citra.EKST_GAMBAR + ('.pdf',))
            ]
            if visual_dlm:
                kelompok.add('visual')
                for n in visual_dlm:
                    ekst_visual.add(_ekst_normal(n))
                continue
            raise SystemExit(
                f'ERROR: folder masukan tidak berisi halaman JSON maupun PDF/gambar: {jalur}'
            )

        rendah = jalur.lower()
        if rendah.endswith('.pdf') or rendah.endswith(citra.EKST_GAMBAR):
            kelompok.add('visual')
            ekst_visual.add(_ekst_normal(jalur))
        elif rendah.endswith(EKST_TEKS_WORD):
            kelompok.add('lokal')
            ekst_lokal.add(_ekst_normal(jalur))
        else:
            raise SystemExit(
                f'ERROR: format masukan tidak didukung: {jalur}. '
                'Didukung: .pdf, gambar, .docx, .md, .txt, .json, atau folder keluaran.'
            )

    if len(kelompok) > 1:
        raise SystemExit(
            'ERROR: tidak dapat mencampur masukan PDF/foto dengan masukan Word/teks/JSON dalam satu perintah.'
        )

    arah = next(iter(kelompok))
    if arah == 'visual':
        if not any(f in ('docx', 'md', 'txt', 'pdf-cari') + FORMAT_FXL for f in ke_list):
            raise SystemExit(
                f'ERROR: kombinasi konversi tidak masuk akal ({", ".join(sorted(ekst_visual))} → '
                f'{", ".join(ke_list)}): masukan PDF/foto harus menyertakan tujuan teks/Word/pdf-cari/epub-fxl.'
            )
        if len(ekst_visual) == 1:
            satu = next(iter(ekst_visual))
            if satu in ke_list:
                raise SystemExit(
                    f'ERROR: kombinasi konversi tidak masuk akal: format masukan dan tujuan sama ({satu}).'
                )
    else:
        if len(ekst_lokal) == 1:
            satu = next(iter(ekst_lokal))
            if satu in ('docx', 'md', 'txt') and ke_list == [satu]:
                raise SystemExit(
                    f'ERROR: kombinasi konversi tidak masuk akal: format masukan dan tujuan sama ({satu}).'
                )
    return arah


def muat_sumber_folder(folder):
    """Muat `sumber.json` dari folder bila tersedia; kembalikan {} bila tidak ada."""
    if not folder or not os.path.isdir(folder):
        return {}
    jalur = os.path.join(folder, 'sumber.json')
    if not os.path.isfile(jalur):
        return {}
    with open(jalur, encoding='utf-8') as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def muat_masukan_lokal(jalur_list, profil='arab'):
    """Ubah daftar masukan `.docx`/`.md`/`.txt`/`.json`/folder menjadi `(halaman_list, nama_list)`."""
    halaman_list = []
    nama_list = []
    for jalur in jalur_list:
        if os.path.isdir(jalur):
            sumber_map = muat_sumber_folder(jalur)
            nama_dir = sorted(
                (n[:-5] for n in os.listdir(jalur)
                 if n.endswith('.json') and n not in sk.BERKAS_META_JSON),
                key=sk.kunci_urut_halaman,
            )
            for nama in nama_dir:
                with open(os.path.join(jalur, f'{nama}.json'), encoding='utf-8') as f:
                    d = json.load(f)
                sumber = None if d.get('sumber') else sumber_map.get(nama)
                halaman_list.append(sk.normalisasi_halaman(d, profil=profil, sumber=sumber))
                nama_list.append(nama)
        elif jalur.lower().endswith('.json'):
            sumber_map = muat_sumber_folder(os.path.dirname(os.path.abspath(jalur)))
            stem = os.path.splitext(os.path.basename(jalur))[0]
            daftar = word.muat_halaman_dari_jalur(jalur)
            for idx, d in enumerate(daftar, 1):
                nama = stem if len(daftar) == 1 else f'{stem}-p{idx:03d}'
                sumber = None if d.get('sumber') else sumber_map.get(nama) or sumber_map.get(stem)
                halaman_list.append(sk.normalisasi_halaman(d, profil=profil, sumber=sumber))
                nama_list.append(nama)
        elif jalur.lower().endswith(('.md', '.txt')):
            sumber_map = muat_sumber_folder(os.path.dirname(os.path.abspath(jalur)))
            stem = os.path.splitext(os.path.basename(jalur))[0]
            with open(jalur, encoding='utf-8') as f:
                teks = f.read()
            daftar = sk.urai_markdown_ke_halaman(
                teks, profil=profil, nama_dasar=stem, sumber_map=sumber_map,
            )
            for idx, d in enumerate(daftar, 1):
                halaman_list.append(d)
                nama_list.append(stem if len(daftar) == 1 else f'{stem}-p{idx:03d}')
        elif jalur.lower().endswith('.docx'):
            sumber_map = muat_sumber_folder(os.path.dirname(os.path.abspath(jalur)))
            stem = os.path.splitext(os.path.basename(jalur))[0]
            teks = word.ekstrak_teks_docx(jalur)
            daftar = sk.urai_markdown_ke_halaman(
                teks, profil=profil, nama_dasar=stem, sumber_map=sumber_map,
            )
            for idx, d in enumerate(daftar, 1):
                halaman_list.append(d)
                nama_list.append(stem if len(daftar) == 1 else f'{stem}-p{idx:03d}')
        else:
            raise SystemExit(f'ERROR: format masukan lokal tidak didukung: {jalur}')
    return halaman_list, nama_list


def _tulis_md_dan_txt(halaman_list, nama_list, jalur_md=None, jalur_txt=None,
                      penanda_matan='otomatis', kategori='umum'):
    if jalur_md:
        induk = os.path.dirname(os.path.abspath(jalur_md))
        if induk:
            os.makedirs(induk, exist_ok=True)
        with open(jalur_md, 'w', encoding='utf-8') as f:
            f.write('\n'.join(
                kitab.ke_markdown(n, d, penanda_matan=penanda_matan, kategori=kategori)
                for n, d in zip(nama_list, halaman_list)
            ))
    if jalur_txt:
        induk = os.path.dirname(os.path.abspath(jalur_txt))
        if induk:
            os.makedirs(induk, exist_ok=True)
        with open(jalur_txt, 'w', encoding='utf-8') as f:
            f.write('\n'.join(kitab.ke_teks(n, d) for n, d in zip(nama_list, halaman_list)))


def cari_citra_halaman(folder, nama, d, dpi=200):
    """Cari citra scan asal untuk `pdf-cari`: cek `<nama>.png` di folder, lalu `sumber.berkas`."""
    if folder and os.path.isdir(folder):
        for kand in (f'{nama}.png', f'{nama}-1.png'):
            p = os.path.join(folder, kand)
            if os.path.isfile(p):
                return p
    sumber = (d or {}).get('sumber') or {}
    berkas = sumber.get('berkas')
    if berkas:
        calon = [berkas]
        if folder and os.path.isdir(folder):
            calon.append(os.path.join(folder, berkas))
        for j in calon:
            if not os.path.isfile(j):
                continue
            if j.lower().endswith('.pdf'):
                no_hlm = sumber.get('halaman_pdf')
                pilih = {int(no_hlm)} if no_hlm else None
                belahan = sumber.get('belahan')
                for _, im, info in citra.urai_masukan(
                    [j], pilih=pilih, dpi=dpi,
                    belah='ya' if belahan else 'tidak',
                    dengan_info=True,
                ):
                    if belahan and info.get('belahan') != belahan:
                        continue
                    return im
            elif j.lower().endswith(citra.EKST_GAMBAR):
                return citra.buka_gambar(j)
    return None


def adalah_berkas_tunggal(keluar, ke_list):
    """True bila `-o` menunjuk SATU berkas tujuan (bukan folder) untuk satu-satunya format di `ke_list`."""
    keluar_str = str(keluar)
    if len(ke_list) != 1 or os.path.isdir(keluar_str):
        return False
    fmt = ke_list[0]
    rendah = keluar_str.lower()
    return (
        rendah.endswith(f'.{fmt}')
        or (fmt == 'pdf-cari' and rendah.endswith('.pdf'))
        or (fmt in EKST_FXL and rendah.endswith(EKST_FXL[fmt]))
    )


def _nama_hasil(fmt):
    if fmt == 'pdf-cari':
        return 'hasil-cari.pdf'
    return NAMA_HASIL_FXL.get(fmt) or f'hasil.{fmt}'


def ringkasan_fxl(halaman_fxl):
    """Satu baris laporan sumber teks tiap halaman FXL (kejujuran label: mana yang tepat, mana taksiran)."""
    r = epub.ringkasan_sumber(halaman_fxl)
    return (
        f"fxl: {len(halaman_fxl)} halaman · pdf {r['pdf']} (posisi tepat) · "
        f"ocr-taksiran {r['ocr-taksiran']} (posisi baris ditaksir) · kosong {r['kosong']} (hanya gambar)"
    )


def tulis_fxl(halaman_fxl, target, judul=None, pengarang=None, tanpa_harakat=False):
    """Tulis `epub-fxl` dan/atau `fxl-json` ke jalur di `target` ({format: jalur}); kembalikan daftar jalur.
    `tanpa_harakat`: lapisan teks EPUB dan sidecar ditulis gundul (harakat, tanda waqaf, dan tatwil dibuang;
    huruf tidak diubah) — citra halaman dan JSON hasil OCR tetap utuh. Pilihan pemakai, bawaan mati."""
    if tanpa_harakat:
        halaman_fxl = [
            dict(h, baris=[dict(b, teks=arab.tanpa_harakat(str(b.get('teks') or ''))) for b in h.get('baris') or []])
            for h in halaman_fxl
        ]
    keluaran = []
    if 'epub-fxl' in target:
        epub.bangun_epub_fxl(halaman_fxl, target['epub-fxl'], judul=judul, pengarang=pengarang)
        keluaran.append(target['epub-fxl'])
    if 'fxl-json' in target:
        epub.tulis_sidecar_fxl(halaman_fxl, target['fxl-json'], judul=judul)
        keluaran.append(target['fxl-json'])
    return keluaran


def tentukan_lapisan_teks(jalur_list, mode='otomatis', sampel=12):
    """Sumber lapisan teks untuk PDF → FXL: `'pdf'` (lapisan teks PDF, tanpa model) atau `'ocr'`.
    `otomatis` memilih `'pdf'` hanya bila SEMUA masukan PDF yang ≥ 80% halaman sampelnya berteks dan
    lapisan teksnya `sehat`/`non_arab` menurut `pdf.analisis_lapisan_teks`; selain itu `'ocr'`."""
    if mode in ('pdf', 'ocr'):
        return mode
    if mode != 'otomatis':
        raise SystemExit(f'ERROR: --lapisan-teks tidak dikenal: {mode!r}. Pilihan: {", ".join(LAPISAN_TEKS_SAH)}')
    for jalur in jalur_list:
        if not str(jalur).lower().endswith('.pdf') or not os.path.isfile(jalur):
            return 'ocr'
        daftar = pdf.ekstrak_sampel(jalur, sampel=sampel).get('sampel') or []
        if not daftar:
            return 'ocr'
        berteks = [h['teks'] for h in daftar if len(''.join(h['teks'].split())) >= 20]
        if len(berteks) < 0.8 * len(daftar):
            return 'ocr'
        if pdf.analisis_lapisan_teks('\n'.join(berteks))['status'] not in ('sehat', 'non_arab'):
            return 'ocr'
    return 'pdf'


def jalur_fxl(jalur_list, keluar, ke_list, mode='otomatis'):
    """Jalur konversi masukan visual ke FXL — dipakai bersama CLI `ubah` dan tool MCP `ubah`:
    None  = bukan konversi khusus FXL (ada tujuan lain; alur lama berlaku);
    'pdf' = semua masukan PDF berlapisan teks layak → `pdf_ke_fxl` tanpa model;
    'ocr' = harus lewat `baca` (model). Di jalur ini `-o` wajib folder: berkas `.epub`/`.json` ditolak."""
    if not ke_list or not all(f in FORMAT_FXL for f in ke_list):
        return None
    if all(str(m).lower().endswith('.pdf') for m in jalur_list) and tentukan_lapisan_teks(jalur_list, mode) == 'pdf':
        return 'pdf'
    if str(keluar).lower().endswith(('.epub', '.json')):
        raise SystemExit(
            'ERROR: masukan ini perlu OCR (bukan PDF digital berlapisan teks sehat, atau --lapisan-teks ocr): '
            'beri -o <folder> — halaman JSON, hasil-fxl.epub, dan hasil-fxl.json ditulis ke folder itu.'
        )
    return 'ocr'


def pdf_ke_fxl(jalur_list, keluar, ke_list, pilih=None, dpi=150, judul=None, pengarang=None, tanpa_harakat=False):
    """PDF digital → `epub-fxl`/`fxl-json` TANPA model: citra halaman 1:1 + baris dari lapisan teks PDF.
    Halaman tanpa lapisan teks menjadi `kosong` (hanya gambar). Mengembalikan `(daftar_jalur, halaman_fxl)`."""
    pdf_list = [j for j in jalur_list if str(j).lower().endswith('.pdf')]
    if len(pdf_list) != 1 or len(jalur_list) != 1:
        raise SystemExit('ERROR: konversi PDF → epub-fxl/fxl-json tanpa OCR menerima tepat satu berkas PDF per perintah.')
    ke_fxl = [f for f in ke_list if f in FORMAT_FXL]
    if not ke_fxl or len(ke_fxl) != len(ke_list):
        raise SystemExit('ERROR: jalur tanpa OCR hanya untuk tujuan epub-fxl dan/atau fxl-json.')
    jalur = pdf_list[0]
    keluar_str = str(keluar)
    if adalah_berkas_tunggal(keluar_str, ke_fxl):
        target = {ke_fxl[0]: keluar_str}
    else:
        os.makedirs(keluar_str, exist_ok=True)
        target = {f: os.path.join(keluar_str, NAMA_HASIL_FXL[f]) for f in ke_fxl}
    dpi = max(72, min(int(dpi or 150), DPI_FXL_MAKS))
    baris_per_hal = {no: baris for no, _info, baris in pdf.baris_teks_pdf(jalur, pilih=pilih)}
    halaman_fxl = []
    for no, im, info in pdf.baca_halaman_citra(jalur, pilih=pilih, dpi=dpi, dengan_info=True):
        baris = baris_per_hal.get(no) or []
        halaman_fxl.append({
            'halaman_pdf': no,
            'belahan': None,
            'lebar_pt': info['lebar_pt'],
            'tinggi_pt': info['tinggi_pt'],
            'citra': epub.kemas_citra(im),
            'baris': baris,
            'sumber_teks': 'pdf' if baris else 'kosong',
        })
    if not halaman_fxl:
        raise SystemExit(f'ERROR: tidak ada halaman yang terpilih dari {jalur}.')
    judul = judul or os.path.splitext(os.path.basename(jalur))[0]
    return tulis_fxl(halaman_fxl, target, judul=judul, pengarang=pengarang, tanpa_harakat=tanpa_harakat), halaman_fxl


def ubah_lokal(
    jalur_list,
    keluar,
    ke_list,
    mode='replika',
    font=word.FONT_BAWAAN,
    ukuran='B5',
    ukuran_font=None,
    warna_ayat=None,
    bersih=False,
    profil='arab',
    kategori='umum',
    dpi=200,
    penanda_matan='otomatis',
    tandai_salah_cetak=False,
    mesin_pdf='otomatis',
    sampul=False,
    daftar_isi=False,
    judul_kitab=None,
    pengarang=None,
    epub_tanpa_harakat=False,
):
    """Konversi Word/Markdown/Teks/JSON ke docx/md/txt/pdf/pdf-cari/png/epub-fxl/fxl-json secara lokal
    tanpa jaringan."""
    halaman_list, nama_list = muat_masukan_lokal(jalur_list, profil=profil)
    keluar_str = str(keluar)
    berkas_tunggal = adalah_berkas_tunggal(keluar_str, ke_list)

    if berkas_tunggal:
        fmt = ke_list[0]
        target = {fmt: keluar_str}
    else:
        os.makedirs(keluar_str, exist_ok=True)
        target = {
            fmt: (keluar_str if fmt == 'png' else os.path.join(keluar_str, _nama_hasil(fmt)))
            for fmt in ke_list
        }

    keluaran = []
    if 'docx' in target:
        word.bangun_docx(
            halaman_list,
            target['docx'],
            mode=mode,
            font=font,
            ukuran_dasar=ukuran_font,
            warna_ayat=warna_ayat,
            tandai_ragu=not bersih,
            ukuran_kertas=ukuran,
            kategori=kategori,
            penanda_matan=penanda_matan,
            tandai_salah_cetak=tandai_salah_cetak,
        )
        keluaran.append(target['docx'])

    if 'md' in target or 'txt' in target:
        _tulis_md_dan_txt(
            halaman_list,
            nama_list,
            jalur_md=target.get('md'),
            jalur_txt=target.get('txt'),
            penanda_matan=penanda_matan,
            kategori=kategori,
        )
        if 'md' in target:
            keluaran.append(target['md'])
        if 'txt' in target:
            keluaran.append(target['txt'])

    if 'pdf' in target or 'png' in target:
        font_pdf = None if (not font or font == word.FONT_BAWAAN) else font
        if 'pdf' in target:
            jalur_pdf = target['pdf']
            pdf.bangun_pdf(
                halaman_list,
                jalur_pdf,
                mode=mode,
                ukuran_kertas=ukuran,
                ukuran_dasar=ukuran_font,
                warna_ayat=warna_ayat,
                tandai_ragu=not bersih,
                mesin_pdf=mesin_pdf,
                font=font_pdf,
                sampul=sampul,
                daftar_isi=daftar_isi,
                judul_kitab=judul_kitab,
                pengarang=pengarang,
                penanda_matan=penanda_matan,
                kategori=kategori,
            )
            keluaran.append(jalur_pdf)
            if 'png' in target:
                png_list = pdf.render_pdf_ke_png(jalur_pdf, target['png'], stem='hasil', dpi=dpi)
                keluaran.extend(png_list)
        else:
            with tempfile.TemporaryDirectory(prefix='ocr-arab-pdf-') as tmp_dir:
                tmp_pdf = os.path.join(tmp_dir, 'hasil.pdf')
                pdf.bangun_pdf(
                    halaman_list,
                    tmp_pdf,
                    mode=mode,
                    ukuran_kertas=ukuran,
                    ukuran_dasar=ukuran_font,
                    warna_ayat=warna_ayat,
                    tandai_ragu=not bersih,
                    mesin_pdf=mesin_pdf,
                    font=font_pdf,
                    sampul=sampul,
                    daftar_isi=daftar_isi,
                    judul_kitab=judul_kitab,
                    pengarang=pengarang,
                    penanda_matan=penanda_matan,
                    kategori=kategori,
                )
                png_list = pdf.render_pdf_ke_png(tmp_pdf, target['png'], stem='hasil', dpi=dpi)
                keluaran.extend(png_list)

    if 'pdf-cari' in target:
        folder_asal = next((j for j in jalur_list if os.path.isdir(j)), None)
        if not folder_asal and jalur_list:
            induk_j = os.path.dirname(os.path.abspath(jalur_list[0]))
            if os.path.isdir(induk_j):
                folder_asal = induk_j
        pasangan = [
            (cari_citra_halaman(folder_asal, nama, d, dpi=dpi), d)
            for nama, d in zip(nama_list, halaman_list)
        ]
        if not any(im is not None for im, _ in pasangan):
            raise SystemExit(
                'ERROR: format pdf-cari membutuhkan citra/PDF sumber asli '
                '(tidak ditemukan di folder atau metadata sumber).'
            )
        pdf.bangun_pdf_cari(pasangan, target['pdf-cari'], ukuran_kertas=ukuran, dpi=dpi)
        keluaran.append(target['pdf-cari'])

    if any(f in target for f in FORMAT_FXL):
        folder_asal = next((j for j in jalur_list if os.path.isdir(j)), None)
        if not folder_asal and jalur_list:
            induk_j = os.path.dirname(os.path.abspath(jalur_list[0]))
            if os.path.isdir(induk_j):
                folder_asal = induk_j
        halaman_fxl = [
            epub.halaman_fxl_dari_ocr(d, cari_citra_halaman(folder_asal, nama, d, dpi=dpi), dpi=dpi)
            for nama, d in zip(nama_list, halaman_list)
        ]
        if not any(h['citra'] for h in halaman_fxl):
            raise SystemExit(
                'ERROR: format epub-fxl/fxl-json membutuhkan citra/PDF sumber asli '
                '(tidak ditemukan di folder atau metadata sumber).'
            )
        keluaran.extend(tulis_fxl(
            halaman_fxl, {f: target[f] for f in FORMAT_FXL if f in target},
            judul=judul_kitab, pengarang=pengarang, tanpa_harakat=epub_tanpa_harakat,
        ))
        print(ringkasan_fxl(halaman_fxl))

    return keluaran
