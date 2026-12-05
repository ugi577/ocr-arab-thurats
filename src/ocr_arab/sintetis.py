# -*- coding: utf-8 -*-
"""Generator dataset sintetis & benchmark Arab (`ocr-arab sintetis`) tanpa jaringan.

Merender teks/Markdown/JSON ground-truth menjadi PDF Arab RTL tajam melalui
`pdf.bangun_pdf(..., mesin_pdf='weasyprint')`, merendernya menjadi PNG halaman
(dengan opsi degradasi scan deterministik berbasis Pillow), serta menyiapkan
ground-truth terstruktur (`gt/*.json`, `gt/hasil.md`, `gt/hasil.txt`),
`sumber.json`, dan `manifest.json` agar langsung siap diuji dengan
`ocr-arab baca` dan `ocr-arab ukur`.
"""
import json
import os
import random

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from . import kitab, pdf, skema as sk, ubah

DEGRADASI_SAH = ('tidak', 'ringan', 'sedang')
UKURAN_SAH = ('A5', 'B5', 'A4')
MODE_SAH = ('replika', 'mengalir')


def _stem_dasar(jalur_list):
    for j in jalur_list:
        bersih = os.path.normpath(str(j))
        if os.path.isdir(bersih):
            dasar = os.path.basename(bersih)
        else:
            dasar = os.path.splitext(os.path.basename(bersih))[0]
        if dasar:
            return dasar
    return 'sintetis'


def _muat_masukan_gt(masukan, profil='arab'):
    """Muat masukan ground-truth (`.txt`/`.md`/`.json` atau folder JSON/MD) menjadi `(halaman_list, stem)`."""
    if isinstance(masukan, (str, os.PathLike)):
        jalur_list = [os.fspath(masukan)]
    else:
        jalur_list = [os.fspath(x) for x in (masukan or [])]
    if not jalur_list:
        raise SystemExit('ERROR: berkas atau folder masukan harus diisi.')

    halaman_list = []
    for jalur in jalur_list:
        if not os.path.exists(jalur):
            raise SystemExit(f'ERROR: masukan tidak ditemukan: {jalur}')
        if os.path.isdir(jalur):
            isi = os.listdir(jalur)
            json_hlm = [
                n for n in isi
                if n.endswith('.json') and n not in sk.BERKAS_META_JSON
            ]
            if json_hlm:
                daftar, _ = ubah.muat_masukan_lokal([jalur], profil=profil)
                halaman_list.extend(daftar)
                continue
            md_txt = sorted(
                (n for n in isi if n.lower().endswith(('.md', '.txt'))),
                key=lambda n: sk.kunci_urut_halaman(os.path.splitext(n)[0]),
            )
            if md_txt:
                sumber_map = ubah.muat_sumber_folder(jalur)
                for n in md_txt:
                    stem_n = os.path.splitext(n)[0]
                    with open(os.path.join(jalur, n), encoding='utf-8') as f:
                        teks = f.read()
                    halaman_list.extend(
                        sk.urai_markdown_ke_halaman(
                            teks, profil=profil, nama_dasar=stem_n, sumber_map=sumber_map,
                        )
                    )
                continue
            raise SystemExit(
                f'ERROR: folder masukan tidak berisi halaman JSON maupun MD/TXT: {jalur}'
            )

        rendah = jalur.lower()
        if not rendah.endswith(('.txt', '.md', '.json')):
            raise SystemExit(
                f'ERROR: format masukan sintetis tidak didukung: {jalur}. '
                'Didukung: .txt, .md, .json, atau folder halaman JSON/MD.'
            )
        daftar, _ = ubah.muat_masukan_lokal([jalur], profil=profil)
        halaman_list.extend(daftar)

    if not halaman_list:
        raise SystemExit('ERROR: masukan ground-truth kosong.')
    return halaman_list, _stem_dasar(jalur_list)


def degradasi_citra(im, tingkat='tidak', benih=42):
    """Terapkan simulasi degradasi scan deterministik via Pillow (`tidak` | `ringan` | `sedang`)."""
    t = str(tingkat or 'tidak').strip().lower()
    if t not in DEGRADASI_SAH:
        raise ValueError(f'tingkat degradasi tidak dikenal: {tingkat!r}. Pilihan: {", ".join(DEGRADASI_SAH)}')
    rgb = im.convert('RGB')
    if t == 'tidak':
        return rgb.copy()

    rng = random.Random(int(benih))
    if t == 'ringan':
        sudut = rng.choice((-1, 1)) * rng.uniform(0.15, 0.4)
        latar_putar = (250, 248, 243)
        radius_blur = 0.45
        delta_grain = 8
        alpha_grain = 0.03
        rasio_bintik = 0.0005
        maks_bintik = 4000
        abu_min, abu_maks = 160, 225
        kontras = 0.92
        kecerahan = 0.99
    else:
        sudut = rng.choice((-1, 1)) * rng.uniform(0.45, 0.8)
        latar_putar = (244, 239, 228)
        radius_blur = 0.8
        delta_grain = 14
        alpha_grain = 0.06
        rasio_bintik = 0.0015
        maks_bintik = 9000
        abu_min, abu_maks = 120, 200
        kontras = 0.82
        kecerahan = 0.97

    hasil = rgb.rotate(sudut, resample=Image.Resampling.BICUBIC, fillcolor=latar_putar)
    hasil = hasil.filter(ImageFilter.GaussianBlur(radius=radius_blur))

    # Grain kertas ringan deterministik dari ubin 128x128 agar cepat pada citra resolusi tinggi
    sisi_ubin = 128
    ubin = Image.new('RGB', (sisi_ubin, sisi_ubin))
    ubin.putdata([
        (
            max(0, min(255, 246 + rng.randint(-delta_grain, delta_grain))),
            max(0, min(255, 243 + rng.randint(-delta_grain, delta_grain))),
            max(0, min(255, 235 + rng.randint(-delta_grain, delta_grain))),
        )
        for _ in range(sisi_ubin * sisi_ubin)
    ])
    grain = ubin.resize(hasil.size, Image.Resampling.BILINEAR)
    hasil = Image.blend(hasil, grain, alpha_grain)

    # Bintik debu/serat kertas ringan
    w, h = hasil.size
    n_bintik = max(20, min(maks_bintik, int(w * h * rasio_bintik)))
    draw = ImageDraw.Draw(hasil)
    for _ in range(n_bintik):
        x = rng.randint(0, max(0, w - 1))
        y = rng.randint(0, max(0, h - 1))
        g = rng.randint(abu_min, abu_maks)
        draw.point((x, y), fill=(g, g, max(0, g - 6)))

    hasil = ImageEnhance.Contrast(hasil).enhance(kontras)
    hasil = ImageEnhance.Brightness(hasil).enhance(kecerahan)
    return hasil


def bangun_dataset_sintetis(
    masukan,
    keluar,
    ukuran='A5',
    font=None,
    ukuran_font=None,
    mode='mengalir',
    dpi=200,
    degradasi='tidak',
    benih=42,
    profil='arab',
    nama=None,
    mesin_pdf='weasyprint',
):
    """Bangun dataset sintetis Arab lengkap (`<nama>.pdf`, `<nama>-pNNN.png`, `gt/`, `sumber.json`, `manifest.json`)."""
    ukuran_norm = str(ukuran or 'A5').strip().upper()
    if ukuran_norm not in UKURAN_SAH:
        raise ValueError(f'ukuran tidak dikenal: {ukuran!r}. Pilihan: {", ".join(UKURAN_SAH)}')
    mode_norm = str(mode or 'mengalir').strip().lower()
    if mode_norm not in MODE_SAH:
        raise ValueError(f'mode tidak dikenal: {mode!r}. Pilihan: {", ".join(MODE_SAH)}')
    deg_norm = str(degradasi or 'tidak').strip().lower()
    if deg_norm not in DEGRADASI_SAH:
        raise ValueError(f'degradasi tidak dikenal: {degradasi!r}. Pilihan: {", ".join(DEGRADASI_SAH)}')
    if profil not in sk.PROFIL_SAH:
        raise ValueError(f'profil tidak dikenal: {profil!r}. Pilihan: {", ".join(sk.PROFIL_SAH)}')

    keluar_str = os.fspath(keluar)
    if os.path.isfile(keluar_str):
        raise SystemExit(f'ERROR: tujuan keluaran sintetis harus berupa folder, bukan berkas: {keluar_str}')
    os.makedirs(keluar_str, exist_ok=True)
    gt_dir = os.path.join(keluar_str, 'gt')
    os.makedirs(gt_dir, exist_ok=True)

    halaman_gt, stem_default = _muat_masukan_gt(masukan, profil=profil)
    nama_dasar = (nama or stem_default or 'sintetis').strip() or 'sintetis'

    jalur_pdf = os.path.join(keluar_str, f'{nama_dasar}.pdf')
    pdf.bangun_pdf(
        halaman_gt,
        jalur_pdf,
        mode=mode_norm,
        ukuran_kertas=ukuran_norm,
        ukuran_dasar=ukuran_font,
        tandai_ragu=False,
        mesin_pdf=mesin_pdf,
        font=font,
    )

    dpi_int = max(72, int(dpi or 200))
    png_list = pdf.render_pdf_ke_png(jalur_pdf, keluar_str, stem=nama_dasar, dpi=dpi_int)
    if deg_norm != 'tidak':
        for idx, p_png in enumerate(png_list):
            with Image.open(p_png) as im_asli:
                im_deg = degradasi_citra(im_asli, tingkat=deg_norm, benih=int(benih) + idx)
            im_deg.save(p_png, 'PNG', optimize=True)

    info_pdf = pdf.ekstrak_sampel(jalur_pdf, sampel=max(1, len(png_list)))
    sampel_pdf = info_pdf.get('sampel') or []
    w_std, h_std = pdf.UKURAN_KERTAS_PT[ukuran_norm]

    sumber_json = {}
    for idx, p_png in enumerate(png_list, 1):
        nama_png = os.path.splitext(os.path.basename(p_png))[0]
        sp = sampel_pdf[idx - 1] if idx - 1 < len(sampel_pdf) else {}
        sumber_json[nama_png] = {
            'berkas': os.path.basename(jalur_pdf),
            'halaman_pdf': idx,
            'total_halaman': len(png_list),
            'belahan': None,
            'lebar_pt': round(float(sp.get('lebar_pt', w_std)), 2),
            'tinggi_pt': round(float(sp.get('tinggi_pt', h_std)), 2),
            'rotasi': 0,
            'metode': 'sintetis',
        }
    jalur_sumber = os.path.join(keluar_str, 'sumber.json')
    with open(jalur_sumber, 'w', encoding='utf-8') as f:
        json.dump(sumber_json, f, ensure_ascii=False, indent=1)

    pad_gt = max(3, len(str(len(halaman_gt))))
    gt_json_list, entri_manifest, md_list, txt_list = [], [], [], []
    for idx, d in enumerate(halaman_gt, 1):
        nama_gt = f'{nama_dasar}-p{idx:0{pad_gt}d}'
        sumber_gt = d.get('sumber') or sumber_json.get(nama_gt) or {
            'berkas': os.path.basename(jalur_pdf),
            'halaman_pdf': idx,
            'total_halaman': len(png_list),
            'lebar_pt': round(float(w_std), 2),
            'tinggi_pt': round(float(h_std), 2),
        }
        d_norm = sk.normalisasi_halaman(d, profil=profil, sumber=sumber_gt)
        jalur_gt = os.path.join(gt_dir, f'{nama_gt}.json')
        with open(jalur_gt, 'w', encoding='utf-8') as f:
            json.dump(d_norm, f, ensure_ascii=False, indent=1)
        gt_json_list.append(jalur_gt)
        entri_manifest.append(dict(d_norm, nama=nama_gt))
        md_list.append(kitab.ke_markdown(nama_gt, d_norm))
        txt_list.append(kitab.ke_teks(nama_gt, d_norm))

    jalur_gt_md = os.path.join(gt_dir, 'hasil.md')
    with open(jalur_gt_md, 'w', encoding='utf-8') as f:
        f.write('\n'.join(md_list))
    jalur_gt_txt = os.path.join(gt_dir, 'hasil.txt')
    with open(jalur_gt_txt, 'w', encoding='utf-8') as f:
        f.write('\n'.join(txt_list))

    manifest = sk.bangun_manifest(entri_manifest, profil=profil)
    manifest['sintetis'] = {
        'nama': nama_dasar,
        'pdf': os.path.basename(jalur_pdf),
        'gambar': [os.path.basename(p) for p in png_list],
        'gt_dir': 'gt',
        'gt_json': [os.path.relpath(p, keluar_str) for p in gt_json_list],
        'gt_md': 'gt/hasil.md',
        'gt_txt': 'gt/hasil.txt',
        'ukuran': ukuran_norm,
        'mode': mode_norm,
        'dpi': dpi_int,
        'degradasi': deg_norm,
        'benih': int(benih),
        'font': font,
        'ukuran_font': ukuran_font,
        'mesin_pdf': mesin_pdf,
        'jumlah_halaman_pdf': len(png_list),
        'jumlah_halaman_gt': len(halaman_gt),
    }
    jalur_manifest = os.path.join(keluar_str, 'manifest.json')
    with open(jalur_manifest, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)

    return {
        'keluar': keluar_str,
        'nama': nama_dasar,
        'pdf': jalur_pdf,
        'gambar': png_list,
        'gt_dir': gt_dir,
        'gt_json': gt_json_list,
        'gt_md': jalur_gt_md,
        'gt_txt': jalur_gt_txt,
        'sumber_json': jalur_sumber,
        'manifest_json': jalur_manifest,
        'jumlah_halaman_pdf': len(png_list),
        'jumlah_halaman_gt': len(halaman_gt),
        'ukuran': ukuran_norm,
        'mode': mode_norm,
        'dpi': dpi_int,
        'degradasi': deg_norm,
        'benih': int(benih),
        'profil': profil,
        'mesin_pdf': mesin_pdf,
    }
