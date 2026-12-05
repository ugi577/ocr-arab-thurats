# -*- coding: utf-8 -*-
"""Inti deterministik `ocr-arab ulang`: pilih halaman berperingatan, susun instruksi audit,
bandingkan bacaan lama ↔ baru, dan tulis laporan. Tanpa jaringan — pemanggilan model ada di cli/model.

Prinsip: baca ulang selalu ke gambar; hasil baru tidak pernah menimpa diam-diam.
Tanpa `--terapkan`, bacaan baru hanya ditaruh di `<folder>/ulang/` untuk ditinjau manusia."""
import json
import os

from . import arab, skema as sk

SUBFOLDER = 'ulang'
_BERKAS_META = sk.BERKAS_META_JSON
MAKS_PERINGATAN_AUDIT = 30
MAKS_PANJANG_PERINGATAN = 300


def daftar_json(folder):
    return sorted(
        (x[:-5] for x in os.listdir(folder) if x.endswith('.json') and x not in _BERKAS_META),
        key=sk.kunci_urut_halaman,
    )


def muat_manifest(folder):
    j = os.path.join(folder, 'manifest.json')
    if not os.path.isfile(j):
        return {}
    with open(j, encoding='utf-8') as f:
        return json.load(f)


def _cocok(peringatan, hanya):
    if not hanya:
        return list(peringatan)
    return [p for p in peringatan if any(h in p for h in hanya)]


def pilih_halaman(folder, hanya=None, halaman=None, nama=None):
    """→ [(nama, d, peringatan_terpilih)] untuk halaman yang memuat peringatan.
    hanya: daftar potongan teks (mis. ['BEDA BACA', '⟦']) — peringatan harus memuat salah satunya.
    halaman: himpunan nomor halaman PDF (dari `sumber.halaman_pdf`). nama: himpunan nama JSON."""
    hasil = []
    for n in daftar_json(folder):
        if nama and n not in nama:
            continue
        with open(os.path.join(folder, f'{n}.json'), encoding='utf-8') as f:
            d = json.load(f)
        if halaman:
            no = (d.get('sumber') or {}).get('halaman_pdf')
            if no not in halaman:
                continue
        terpilih = _cocok(d.get('peringatan') or [], hanya)
        if terpilih:
            hasil.append((n, d, terpilih))
    return hasil


def teks_audit(peringatan):
    """Blok instruksi tambahan prompt untuk baca ulang terarah. Tidak menyebut jawaban yang diharapkan."""
    if not peringatan:
        return ''
    butir = []
    for p in peringatan[:MAKS_PERINGATAN_AUDIT]:
        p = ' '.join(str(p).split())
        if len(p) > MAKS_PANJANG_PERINGATAN:
            p = p[:MAKS_PANJANG_PERINGATAN] + '…'
        butir.append(f'- {p}')
    if len(peringatan) > MAKS_PERINGATAN_AUDIT:
        butir.append(f'- … dan {len(peringatan) - MAKS_PERINGATAN_AUDIT} peringatan lain')
    return (
        'AUDIT BACA ULANG: bacaan sebelumnya atas halaman ini memicu peringatan pemeriksa berikut.\n'
        'Salin seluruh halaman dari awal seperti biasa, tetapi periksa tempat-tempat ini dengan sangat '
        'teliti langsung ke gambar. Peringatan bisa saja keliru: bila gambar memang tertulis demikian, '
        'salin persis apa adanya — jangan mengubah teks hanya agar peringatan hilang. Kata yang tetap '
        'tidak terbaca jelas ditulis di dalam ⟦…⟧.\n'
        + '\n'.join(butir)
    )


def citra_folder(folder, nama):
    """Citra siap-baca hasil `siapkan` untuk satu halaman: <nama>.png atau <nama>-1.png, -2.png, …"""
    from PIL import Image

    tunggal = os.path.join(folder, f'{nama}.png')
    if os.path.isfile(tunggal):
        return [Image.open(tunggal).convert('RGB')]
    hasil, k = [], 1
    while os.path.isfile(os.path.join(folder, f'{nama}-{k}.png')):
        hasil.append(Image.open(os.path.join(folder, f'{nama}-{k}.png')).convert('RGB'))
        k += 1
    return hasil


def bandingkan(nama, lama, baru):
    """Ringkasan perbandingan dua dict halaman (lama ↔ baru) atas gambar yang sama."""
    p_lama = list(lama.get('peringatan') or [])
    p_baru = list(baru.get('peringatan') or [])
    return {
        'nama': nama,
        'model_lama': (lama.get('meta') or {}).get('model'),
        'model_baru': (baru.get('meta') or {}).get('model'),
        'jumlah_peringatan_lama': len(p_lama),
        'jumlah_peringatan_baru': len(p_baru),
        'teratasi': [p for p in p_lama if p not in p_baru],
        'muncul_baru': [p for p in p_baru if p not in p_lama],
        'selisih': arab.banding(sk.teks_penuh_halaman(lama), sk.teks_penuh_halaman(baru)),
    }


def laporan_md(ringkasan, diterapkan=False):
    baris = [
        '# Laporan baca ulang (`ocr-arab ulang`)',
        '',
        ('Bacaan baru **sudah diterapkan** ke folder hasil; versi lama dicadangkan di `ulang/lama/`.'
         if diterapkan else
         'Bacaan baru ada di `ulang/<nama>.json` dan **belum diterapkan**. Cek tiap selisih ke gambar, '
         'lalu jalankan ulang dengan `--terapkan` atau salin manual JSON yang dipilih.'),
        '',
    ]
    for r in ringkasan:
        baris.append(f"## {r['nama']}")
        baris.append(
            f"- model: {r['model_lama'] or '?'} → {r['model_baru'] or '?'} · peringatan: "
            f"{r['jumlah_peringatan_lama']} → {r['jumlah_peringatan_baru']} · selisih kata: {len(r['selisih'])}"
        )
        for p in r['teratasi']:
            baris.append(f'- ✓ hilang: {p}')
        for p in r['muncul_baru']:
            baris.append(f'- ✗ baru: {p}')
        if r['selisih']:
            baris.append('')
            baris.append('| setelah | lama | baru | jenis |')
            baris.append('|---|---|---|---|')
            for s in r['selisih']:
                sel = [s['sebelum'], s['a'], s['b'], s['jenis']]
                baris.append('| ' + ' | '.join(x.replace('|', '¦') or '∅' for x in sel) + ' |')
        baris.append('')
    return '\n'.join(baris)


def cadangkan_dan_terapkan(folder, nama, d_baru):
    """Salin <nama>.json lama ke ulang/lama/ (tanpa menimpa cadangan sebelumnya), lalu tulis bacaan baru."""
    jalur = os.path.join(folder, f'{nama}.json')
    dir_lama = os.path.join(folder, SUBFOLDER, 'lama')
    os.makedirs(dir_lama, exist_ok=True)
    tujuan = os.path.join(dir_lama, f'{nama}.json')
    k = 1
    while os.path.exists(tujuan):
        tujuan = os.path.join(dir_lama, f'{nama}.{k}.json')
        k += 1
    if os.path.isfile(jalur):
        with open(jalur, encoding='utf-8') as f:
            isi_lama = f.read()
        with open(tujuan, 'w', encoding='utf-8') as f:
            f.write(isi_lama)
    with open(jalur, 'w', encoding='utf-8') as f:
        json.dump(d_baru, f, ensure_ascii=False, indent=1)
    return tujuan
