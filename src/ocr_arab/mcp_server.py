# -*- coding: utf-8 -*-
"""Server MCP (Model Context Protocol) melalui stdio (`ocr-arab mcp`).

Menyediakan 7 tool pembungkus tipis di atas inti/CLI `ocr-arab`:
  cek_pdf, baca, periksa, ukur, ubah, kontrak, ulang.
Mengimplementasikan JSON-RPC 2.0 stdio secara langsung agar dapat berjalan
tanpa ketergantungan eksternal (ekstra opsional `[mcp]` tetap tersedia).
"""
import argparse
import json
import os
import sys

from . import __version__, arab, ayat, citra, kitab, layanan, skema as sk, ubah as mod_ubah, ukur as mod_ukur, word

TOOLS = [
    {
        'name': 'cek_pdf',
        'description': 'Analisis berkas PDF Arab (scan/digital, ukuran, 2-up, cropbox, kesehatan lapisan teks) tanpa API.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'masukan': {'type': 'string', 'description': 'Jalur berkas PDF.'},
                'sampel': {'type': 'integer', 'default': 12, 'description': 'Jumlah halaman sampel.'},
            },
            'required': ['masukan'],
        },
    },
    {
        'name': 'baca',
        'description': 'Jalankan OCR PDF/citra Arab lewat model vision ke JSON v2, DOCX, MD, TXT, pdf-cari, epub-fxl, atau fxl-json.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'masukan': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Daftar berkas/folder masukan.'},
                'keluar': {'type': 'string', 'description': 'Folder keluaran.'},
                'halaman': {'type': 'string', 'description': 'Rentang halaman, mis. 1-5,8.'},
                'model': {'type': 'string', 'description': 'Nama model vision.'},
                'kedua': {'type': 'string', 'description': 'Model bacaan kedua (opsional).'},
                'resolusi': {'type': 'string', 'default': 'high'},
                'thinking': {'type': 'string'},
                'kitab': {'type': 'string', 'default': ''},
                'profil': {'type': 'string', 'default': 'arab'},
                'kategori': {'type': 'string', 'default': 'umum'},
                'penanda_matan': {'type': 'string', 'default': 'otomatis'},
                'belah': {'type': 'string', 'default': 'tidak'},
                'sisi': {'type': 'string', 'default': 'otomatis'},
                'dpi': {'type': 'integer', 'default': 300},
                'keluaran': {'type': 'string', 'default': 'docx,md,txt'},
                'tandai_salah_cetak': {'type': 'boolean', 'default': False},
                'timpa': {'type': 'boolean', 'default': False},
            },
            'required': ['masukan', 'keluar'],
        },
    },
    {
        'name': 'periksa',
        'description': 'Periksa teks Arab (.md/.txt/.docx/.json atau teks langsung) tanpa API.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'masukan': {
                    'type': 'array',
                    'items': {'type': 'string'},
                    'description': 'Daftar jalur berkas (.md/.txt/.docx/.json).',
                },
                'teks': {'type': 'string', 'description': 'Teks Arab langsung (alternatif dari masukan berkas).'},
                'profil': {'type': 'string', 'default': 'arab'},
                'mushaf': {'type': 'string', 'description': 'Jalur JSON mushaf opsional.'},
            },
        },
    },
    {
        'name': 'ukur',
        'description': 'Ukur akurasi OCR (CER, WER, DER harakat) terhadap berkas/folder pembanding tanpa API.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'hasil': {'type': 'string', 'description': 'Jalur berkas/folder hasil OCR.'},
                'pembanding': {'type': 'string', 'description': 'Jalur berkas/folder pembanding.'},
                'profil': {'type': 'string', 'default': 'arab'},
                'hanya_matan': {'type': 'boolean', 'default': False},
                'penanda_matan': {'type': 'string', 'default': 'otomatis'},
                'abaikan_harakat': {'type': 'boolean', 'default': False},
                'abaikan_tanda_baca': {'type': 'boolean', 'default': False},
                'abaikan_nomor_catatan': {'type': 'boolean', 'default': False},
                'satukan_alif': {'type': 'boolean', 'default': False},
                'maks_selisih': {'type': 'integer', 'default': 10},
            },
            'required': ['hasil', 'pembanding'],
        },
    },
    {
        'name': 'ubah',
        'description': 'Konversi dua arah: PDF/foto → Word/teks/pdf-cari/epub-fxl atau Word/teks/JSON → PDF/PNG/Word/teks/epub-fxl. '
                       'PDF digital sehat → epub-fxl/fxl-json berjalan tanpa model (EPUB Fixed-Layout persis PDF).',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'masukan': {'type': 'array', 'items': {'type': 'string'}},
                'keluar': {'type': 'string'},
                'ke': {'type': 'string', 'description': 'Format tujuan dipisah koma: docx,md,txt,pdf,pdf-cari,png,epub-fxl,fxl-json.'},
                'lapisan_teks': {'type': 'string', 'default': 'otomatis',
                                 'description': 'Sumber teks PDF → epub-fxl/fxl-json: otomatis | pdf (tanpa model) | ocr.'},
                'epub_tanpa_harakat': {'type': 'boolean', 'default': False,
                                       'description': 'epub-fxl/fxl-json: lapisan teks ditulis tanpa harakat.'},
                'mode': {'type': 'string', 'default': 'replika'},
                'ukuran': {'type': 'string', 'default': 'B5'},
                'profil': {'type': 'string', 'default': 'arab'},
                'kategori': {'type': 'string', 'default': 'umum'},
                'penanda_matan': {'type': 'string', 'default': 'otomatis'},
                'dpi': {'type': 'integer', 'default': 200},
            },
            'required': ['masukan', 'keluar', 'ke'],
        },
    },
    {
        'name': 'kontrak',
        'description': 'Ekspor kontrak JSON bersama (aturan transkripsi, skema v2, templat prompt) tanpa API.',
        'inputSchema': {'type': 'object', 'properties': {}},
    },
    {
        'name': 'ulang',
        'description': 'Baca ulang terarah halaman berperingatan pada folder hasil OCR.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'folder': {'type': 'string', 'description': 'Folder hasil OCR.'},
                'masukan': {'type': 'array', 'items': {'type': 'string'}, 'description': 'PDF/gambar asal.'},
                'model': {'type': 'string'},
                'kedua': {'type': 'string'},
                'resolusi': {'type': 'string', 'default': 'ultra_high'},
                'hanya': {'type': 'string'},
                'halaman': {'type': 'string'},
                'nama': {'type': 'string'},
                'terapkan': {'type': 'boolean', 'default': False},
            },
            'required': ['folder'],
        },
    },
]


def _daftar_str(val):
    if val is None:
        return []
    if isinstance(val, str):
        return [val]
    return [str(x) for x in val]


def _tool_cek_pdf(args):
    jalur = args.get('masukan')
    if not jalur or not os.path.isfile(jalur):
        raise ValueError(f'berkas PDF tidak ditemukan: {jalur!r}')
    return citra.periksa_pdf(jalur, sampel=int(args.get('sampel') or 12))


def _tool_kontrak(_args):
    return kitab.ekspor_kontrak()


def _tool_periksa(args):
    from . import cli

    profil = args.get('profil') or 'arab'
    mushaf = cli._mushaf(args.get('mushaf'))
    teks_langsung = args.get('teks')
    if teks_langsung is not None and not args.get('masukan'):
        p = arab.periksa(teks_langsung, profil=profil) + (ayat.verifikasi(teks_langsung, mushaf) if mushaf else [])
        return {'jumlah_peringatan': len(p), 'hasil': [{'sumber': '<teks>', 'peringatan': p}]}

    masukan = _daftar_str(args.get('masukan'))
    if not masukan:
        raise ValueError('parameter `masukan` atau `teks` wajib diisi')

    hasil = []
    total = 0
    for jalur in masukan:
        if not os.path.exists(jalur):
            raise ValueError(f'berkas tidak ditemukan: {jalur}')
        if jalur.lower().endswith('.json'):
            with open(jalur, encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict):
                p = kitab.periksa_halaman(data, mushaf=mushaf, profil=profil)
            else:
                halaman_list = [x for x in data if isinstance(x, dict)]
                p = []
                for h in halaman_list:
                    p.extend(kitab.periksa_halaman(h, mushaf=mushaf, profil=profil))
                p.extend(kitab.periksa_kontinuitas_halaman(halaman_list))
        else:
            teks = cli._baca_teks_berkas(jalur)
            p = arab.periksa(teks, profil=profil) + (ayat.verifikasi(teks, mushaf) if mushaf else [])
        total += len(p)
        hasil.append({'sumber': jalur, 'peringatan': p})
    return {'jumlah_peringatan': total, 'hasil': hasil}


def _tool_ukur(args):
    from . import cli

    hasil_j = args['hasil']
    pembanding_j = args['pembanding']
    for j in (hasil_j, pembanding_j):
        if not os.path.exists(j):
            raise ValueError(f'berkas/folder tidak ditemukan: {j}')
    hanya_matan = bool(args.get('hanya_matan', False))
    penanda_matan = args.get('penanda_matan') or 'otomatis'
    teks_hasil = cli._baca_teks_berkas(hasil_j, hanya_matan=hanya_matan, penanda_matan=penanda_matan)
    teks_pemb = cli._baca_teks_berkas(pembanding_j, hanya_matan=hanya_matan, penanda_matan=penanda_matan)
    return mod_ukur.ukur(
        teks_hasil,
        teks_pemb,
        profil=args.get('profil') or 'arab',
        abaikan_harakat=bool(args.get('abaikan_harakat', False)),
        abaikan_tanda_baca=bool(args.get('abaikan_tanda_baca', False)),
        abaikan_nomor_catatan=bool(args.get('abaikan_nomor_catatan', False)),
        satukan_alif=bool(args.get('satukan_alif', False)),
        maks_selisih=int(args.get('maks_selisih') or 10),
    )


def _tool_baca(args):
    from . import cli

    keluar = args['keluar']
    ns = argparse.Namespace(
        masukan=_daftar_str(args.get('masukan')),
        keluar=keluar,
        halaman=args.get('halaman'),
        model=args.get('model'),
        kedua=args.get('kedua'),
        resolusi=args.get('resolusi') or 'high',
        thinking=args.get('thinking'),
        kitab=args.get('kitab') or '',
        profil=args.get('profil') or 'arab',
        kategori=args.get('kategori') or 'umum',
        penanda_matan=args.get('penanda_matan') or 'otomatis',
        belah=args.get('belah') or 'tidak',
        sisi=args.get('sisi') or 'otomatis',
        dpi=int(args.get('dpi') or 300),
        mushaf=args.get('mushaf'),
        pekerja=int(args.get('pekerja') or 1),
        mode=args.get('mode') or 'replika',
        font=args.get('font') or word.FONT_BAWAAN,
        ukuran=args.get('ukuran') or 'B5',
        warna_ayat=args.get('warna_ayat'),
        bersih=bool(args.get('bersih', False)),
        tandai_salah_cetak=bool(args.get('tandai_salah_cetak', False)),
        tanpa_docx=bool(args.get('tanpa_docx', False)),
        keluaran=args.get('keluaran') or 'docx,md,txt',
        skema_lama=bool(args.get('skema_lama', False)),
        timpa=bool(args.get('timpa', False)),
        mesin_pdf=args.get('mesin_pdf') or 'otomatis',
        sampul=bool(args.get('sampul', False)),
        daftar_isi=bool(args.get('daftar_isi', False)),
        pengarang=args.get('pengarang'),
        epub_tanpa_harakat=bool(args.get('epub_tanpa_harakat', False)),
    )
    cli.cmd_baca(ns)
    man_path = os.path.join(keluar, 'manifest.json')
    if os.path.isfile(man_path):
        with open(man_path, encoding='utf-8') as f:
            return json.load(f)
    return {'keluar': keluar}


def _tool_ubah(args):
    from . import cli

    masukan = _daftar_str(args.get('masukan'))
    keluar = args['keluar']
    ke = args['ke']
    ke_list = mod_ubah.urai_format_keluaran(ke, sah=mod_ubah.FORMAT_KELUARAN_SAH)
    arah = mod_ubah.klasifikasi_masukan(masukan, ke_list)
    if arah == 'visual':
        # PDF digital berlapisan teks sehat → EPUB FXL tanpa model; penjaga yang sama dengan `ocr-arab ubah`
        # (jalur OCR menolak `keluar` berupa berkas .epub/.json).
        if mod_ubah.jalur_fxl(masukan, keluar, ke_list, args.get('lapisan_teks') or 'otomatis') == 'pdf':
            keluaran, halaman_fxl = mod_ubah.pdf_ke_fxl(
                masukan, keluar, ke_list,
                pilih=cli._urai_halaman(args.get('halaman')),
                dpi=int(args.get('dpi') or 150),
                judul=args.get('kitab') or None,
                pengarang=args.get('pengarang'),
                tanpa_harakat=bool(args.get('epub_tanpa_harakat', False)),
            )
            return {'keluaran': keluaran, 'ringkasan': mod_ubah.ringkasan_fxl(halaman_fxl)}
        return _tool_baca(dict(args, keluaran=','.join(ke_list)))
    ns = argparse.Namespace(
        masukan=masukan,
        keluar=keluar,
        ke=ke,
        mode=args.get('mode') or 'replika',
        font=args.get('font') or word.FONT_BAWAAN,
        ukuran=args.get('ukuran') or 'B5',
        ukuran_font=args.get('ukuran_font'),
        warna_ayat=args.get('warna_ayat'),
        bersih=bool(args.get('bersih', False)),
        tandai_salah_cetak=bool(args.get('tandai_salah_cetak', False)),
        profil=args.get('profil') or 'arab',
        kategori=args.get('kategori') or 'umum',
        penanda_matan=args.get('penanda_matan') or 'otomatis',
        dpi=int(args.get('dpi') or 200),
        tanpa_docx=False,
        kitab=args.get('kitab') or '',
        mesin_pdf=args.get('mesin_pdf') or 'otomatis',
        sampul=bool(args.get('sampul', False)),
        daftar_isi=bool(args.get('daftar_isi', False)),
        pengarang=args.get('pengarang'),
        epub_tanpa_harakat=bool(args.get('epub_tanpa_harakat', False)),
    )
    keluaran = cli.cmd_ubah(ns)
    return {'keluaran': keluaran}


def _tool_ulang(args):
    from . import cli

    folder = args['folder']
    ns = argparse.Namespace(
        folder=folder,
        masukan=_daftar_str(args.get('masukan')) or None,
        model=args.get('model'),
        kedua=args.get('kedua'),
        resolusi=args.get('resolusi') or 'ultra_high',
        thinking=args.get('thinking'),
        hanya=args.get('hanya'),
        halaman=args.get('halaman'),
        nama=args.get('nama'),
        kitab=args.get('kitab') or '',
        profil=args.get('profil'),
        kategori=args.get('kategori'),
        penanda_matan=args.get('penanda_matan'),
        tandai_salah_cetak=bool(args.get('tandai_salah_cetak', False)),
        belah=args.get('belah') or 'tidak',
        sisi=args.get('sisi') or 'otomatis',
        dpi=int(args.get('dpi') or 300),
        mushaf=args.get('mushaf'),
        mode=args.get('mode') or 'replika',
        skema_lama=bool(args.get('skema_lama', False)),
        terapkan=bool(args.get('terapkan', False)),
    )
    cli.cmd_ulang(ns)
    ulang_json = os.path.join(folder, 'ulang', 'ulang.json')
    if os.path.isfile(ulang_json):
        with open(ulang_json, encoding='utf-8') as f:
            return json.load(f)
    return {'folder': folder}


_DISPATCH = {
    'cek_pdf': _tool_cek_pdf,
    'baca': _tool_baca,
    'periksa': _tool_periksa,
    'ukur': _tool_ukur,
    'ubah': _tool_ubah,
    'kontrak': _tool_kontrak,
    'ulang': _tool_ulang,
}


def tangani_pesan(pesan):
    """Proses satu pesan JSON-RPC 2.0 MCP; kembalikan dict respons atau None untuk notifikasi."""
    req_id = pesan.get('id')
    method = pesan.get('method', '')
    params = pesan.get('params') or {}

    if method.startswith('notifications/') or req_id is None and method == 'initialized':
        return None

    def _ok(result):
        return {'jsonrpc': '2.0', 'id': req_id, 'result': result}

    def _err(code, message):
        return {'jsonrpc': '2.0', 'id': req_id, 'error': {'code': code, 'message': layanan._saring_rahasia(message)}}

    if method == 'initialize':
        return _ok({
            'protocolVersion': '2024-11-05',
            'capabilities': {'tools': {}},
            'serverInfo': {'name': 'ocr-arab', 'version': __version__},
        })
    if method == 'ping':
        return _ok({})
    if method == 'tools/list':
        return _ok({'tools': TOOLS})
    if method == 'tools/call':
        nama = params.get('name')
        args = params.get('arguments') or {}
        if nama not in _DISPATCH:
            return _err(-32601, f'tool tidak dikenal: {nama!r}')
        try:
            hasil = _DISPATCH[nama](args)
            return _ok({
                'content': [{'type': 'text', 'text': json.dumps(hasil, ensure_ascii=False)}],
                'isError': False,
            })
        except (Exception, SystemExit) as e:  # noqa: BLE001
            return _ok({
                'content': [{'type': 'text', 'text': layanan._saring_rahasia(e)}],
                'isError': True,
            })
    return _err(-32601, f'metode tidak dikenal: {method!r}')


def layani_stdio(stdin=None, stdout=None):
    """Baca JSON-RPC baris demi baris dari `stdin` dan tulis respons ke `stdout`."""
    masukan = stdin or sys.stdin
    keluaran = stdout or sys.stdout
    for baris in masukan:
        baris = baris.strip()
        if not baris:
            continue
        try:
            pesan = json.loads(baris)
        except json.JSONDecodeError as e:
            resp = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': str(e)}}
            keluaran.write(json.dumps(resp, ensure_ascii=False) + '\n')
            keluaran.flush()
            continue
        resp = tangani_pesan(pesan)
        if resp is not None:
            keluaran.write(json.dumps(resp, ensure_ascii=False) + '\n')
            keluaran.flush()
