# -*- coding: utf-8 -*-
"""Server HTTP lokal (`ocr-arab layani`) — stdlib `http.server` tanpa dependensi tambahan.

Endpoint:
  GET  /kesehatan   → status layanan, versi & model bawaan (`/sehat` sebagai alias)
  GET  /kontrak     → kontrak JSON bersama (`kitab.ekspor_kontrak()`)
  POST /cek-pdf     → analisis PDF tanpa API (`citra.periksa_pdf`)
  POST /baca        → OCR gambar/PDF lewat jalur `model.py` → JSON halaman + manifest
  POST /ubah        → konversi JSON/teks → docx/md/txt/pdf tanpa API

Keamanan:
  - Bawaan hanya mengikat `127.0.0.1` (localhost).
  - Host selain `127.0.0.1`/`localhost`/`::1` (mis. `0.0.0.0`) WAJIB memakai token (`--token` atau env `OCR_ARAB_TOKEN`).
  - Token dikirim lewat `Authorization: Bearer <token>` atau `X-OCR-Arab-Token`.
  - Tidak pernah mengembalikan kunci API pada respons maupun pesan galat.
  - Batas ukuran unggahan bawaan 50 MiB (`OCR_ARAB_MAX_BYTES`).
"""
import base64
from email.parser import BytesParser
from email.policy import default as _EMAIL_POLICY
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
import tempfile

from . import __version__, arab, ayat, citra, kitab, model as mod, pdf, skema as sk, word

BATAS_UNGGAH_BAWAAN = 50 * 1024 * 1024  # 50 MiB
_HOST_LOKAL = ('127.0.0.1', 'localhost', '::1')
_ENV_RAHASIA = ('GEMINI_API_KEY', 'ANTHROPIC_API_KEY', 'OPENAI_API_KEY', 'OCR_ARAB_TOKEN')
_CONTENT_TYPES = {
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'pdf': 'application/pdf',
    'md': 'text/markdown; charset=utf-8',
    'txt': 'text/plain; charset=utf-8',
}


def _host_lokal(host):
    return (host or '').strip().lower() in _HOST_LOKAL


def _deteksi_ip_lan():
    """Deteksi IP lokal LAN lewat tabel rute OS tanpa paket jaringan internet; gagal → None."""
    for target in (('10.255.255.255', 1), ('192.168.1.1', 1), ('172.16.0.1', 1)):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(target)
                ip = s.getsockname()[0]
                if ip and not ip.startswith('127.') and ip != '0.0.0.0':
                    return ip
        except OSError:
            continue
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith('127.') and ip != '0.0.0.0':
            return ip
    except OSError:
        pass
    return None


def _saring_rahasia(pesan):
    """Pastikan nilai kunci API / token tidak pernah bocor ke respons HTTP."""
    teks = str(pesan or '')
    for nama in _ENV_RAHASIA:
        val = os.environ.get(nama, '')
        if val:
            teks = teks.replace(val, '***')
    return teks


def _urai_bool(val, bawaan=False):
    if val is None:
        return bawaan
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ('1', 'true', 'ya', 'yes', 'on')


def _urai_halaman_str(s):
    if not s:
        return None
    pilih = set()
    for bagian in str(s).split(','):
        a, _, b = bagian.partition('-')
        if a.strip():
            pilih.update(range(int(a), int(b or a) + 1))
    return pilih or None


def _urai_multipart(content_type, body):
    """Urai `multipart/form-data` tanpa modul `cgi` yang sudah usang."""
    kepala = f'Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n'.encode('latin-1')
    msg = BytesParser(policy=_EMAIL_POLICY).parsebytes(kepala + body)
    bidang = {}
    berkas = []
    if not msg.is_multipart():
        return bidang, berkas
    for part in msg.iter_parts():
        nama = part.get_param('name', header='content-disposition')
        nama_berkas = part.get_filename()
        payload = part.get_payload(decode=True) or b''
        if nama_berkas is not None:
            berkas.append((nama or 'file', nama_berkas, payload))
        elif nama:
            bidang[nama] = payload.decode('utf-8', errors='replace')
    return bidang, berkas


def _ekstrak_berkas_dan_opsi(content_type, body):
    """Kembalikan `(nama_berkas, bytes_berkas, opsi_dict)` dari multipart, JSON base64, atau raw bytes."""
    ct = (content_type or '').split(';', 1)[0].strip().lower()
    if ct == 'multipart/form-data':
        bidang, berkas = _urai_multipart(content_type, body)
        if not berkas:
            return None, None, bidang
        _, nama_berkas, data = berkas[0]
        return os.path.basename(nama_berkas or 'unggah.bin'), data, bidang
    if ct == 'application/json':
        data = json.loads(body.decode('utf-8')) if body else {}
        if not isinstance(data, dict):
            raise ValueError('badan JSON harus berupa objek')
        b64 = data.get('berkas_base64') or data.get('pdf_base64') or data.get('gambar_base64')
        raw = base64.b64decode(b64) if b64 else None
        nama = os.path.basename(str(data.get('nama_berkas') or data.get('nama') or 'unggah.pdf'))
        return nama, raw, data
    nama = 'unggah.pdf' if ct == 'application/pdf' else 'unggah.png'
    return nama, body, {}


class _Handler(BaseHTTPRequestHandler):
    server_version = f'ocr-arab/{__version__}'

    def log_message(self, format, *args):
        # Jangan cetak header/token ke log; cukup ringkasan standar jika bukan mode senyap
        if getattr(self.server, 'senyap', False):
            return
        super().log_message(format, *args)

    def _kirim_cors_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Authorization, X-OCR-Arab-Token')
        self.send_header('Access-Control-Max-Age', '86400')

    def _kirim_json(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self._kirim_cors_headers()
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _kirim_bytes(self, status, data, content_type, nama_berkas=None):
        self.send_response(status)
        self._kirim_cors_headers()
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        if nama_berkas:
            self.send_header('Content-Disposition', f'attachment; filename="{nama_berkas}"')
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self.send_response(204)
        self._kirim_cors_headers()
        self.send_header('Content-Length', '0')
        self.end_headers()

    def _cek_token(self):
        token = getattr(self.server, 'token', '') or ''
        if not token:
            return True
        auth = self.headers.get('Authorization', '')
        kandidat = ''
        if auth.lower().startswith('bearer '):
            kandidat = auth[7:].strip()
        elif self.headers.get('X-OCR-Arab-Token'):
            kandidat = self.headers.get('X-OCR-Arab-Token', '').strip()
        if not kandidat or not hmac.compare_digest(kandidat, token):
            self._kirim_json(401, {'error': 'tidak sah: token diperlukan'})
            return False
        return True

    def _baca_body(self):
        maks = getattr(self.server, 'maks_unggah', BATAS_UNGGAH_BAWAAN)
        cl_str = self.headers.get('Content-Length')
        if cl_str is not None:
            try:
                cl = int(cl_str)
            except ValueError:
                self._kirim_json(400, {'error': 'Content-Length tidak sah'})
                return None
            if cl < 0:
                self._kirim_json(400, {'error': 'Content-Length tidak sah'})
                return None
            if cl > maks:
                self._kirim_json(413, {'error': f'ukuran unggahan melebihi batas ({maks} byte)'})
                return None
            return self.rfile.read(cl)
        # Fallback bila Content-Length tidak ada
        data = self.rfile.read(maks + 1)
        if len(data) > maks:
            self._kirim_json(413, {'error': f'ukuran unggahan melebihi batas ({maks} byte)'})
            return None
        return data

    def do_GET(self):
        if not self._cek_token():
            return
        jalur = self.path.split('?', 1)[0]
        if jalur in ('/kesehatan', '/sehat'):
            model_bawaan = getattr(self.server, 'model_bawaan', None) or mod.model_bawaan()
            self._kirim_json(200, {
                'status': 'ok',
                'versi': __version__,
                'backend_pdf': pdf.BACKEND,
                'autentikasi': bool(getattr(self.server, 'token', '')),
                'model_bawaan': model_bawaan,
                'penyedia_bawaan': mod.penyedia(model_bawaan),
            })
            return
        if jalur == '/kontrak':
            self._kirim_json(200, kitab.ekspor_kontrak())
            return
        self._kirim_json(404, {'error': f'endpoint tidak ditemukan: {jalur}'})

    def do_POST(self):
        if not self._cek_token():
            return
        jalur = self.path.split('?', 1)[0]
        body = self._baca_body()
        if body is None:
            return
        try:
            if jalur == '/cek-pdf':
                self._tangani_cek_pdf(body)
            elif jalur == '/baca':
                self._tangani_baca(body)
            elif jalur == '/ubah':
                self._tangani_ubah(body)
            else:
                self._kirim_json(404, {'error': f'endpoint tidak ditemukan: {jalur}'})
        except ValueError as e:
            self._kirim_json(400, {'error': _saring_rahasia(e)})
        except SystemExit as e:
            self._kirim_json(400, {'error': _saring_rahasia(e)})
        except Exception as e:  # noqa: BLE001 — laporkan galat bersih tanpa membocorkan kunci API
            self._kirim_json(500, {'error': _saring_rahasia(e)})

    def _tangani_cek_pdf(self, body):
        nama, data, opsi = _ekstrak_berkas_dan_opsi(self.headers.get('Content-Type', ''), body)
        if not data:
            raise ValueError('berkas PDF wajib diunggah')
        sampel = int(opsi.get('sampel') or 12)
        with tempfile.TemporaryDirectory(prefix='ocr-arab-cek-') as tmp:
            jalur_pdf = os.path.join(tmp, nama if nama.lower().endswith('.pdf') else 'unggah.pdf')
            with open(jalur_pdf, 'wb') as f:
                f.write(data)
            hasil = citra.periksa_pdf(jalur_pdf, sampel=sampel)
        hasil['berkas'] = nama
        self._kirim_json(200, hasil)

    def _tangani_baca(self, body):
        nama, data, opsi = _ekstrak_berkas_dan_opsi(self.headers.get('Content-Type', ''), body)
        if not data:
            raise ValueError('berkas gambar atau PDF wajib diunggah')

        mod.muat_kunci()
        utama = opsi.get('model') or getattr(self.server, 'model_bawaan', None) or mod.model_bawaan()
        kedua_raw = opsi.get('kedua')
        kedua = (kedua_raw or utama) if kedua_raw is not None and kedua_raw != '' else (
            utama if kedua_raw == '' else None
        )
        resolusi = opsi.get('resolusi') or 'high'
        if resolusi not in mod.RESOLUSI_SAH:
            raise ValueError(f'resolusi tidak sah: {resolusi!r}')
        thinking = opsi.get('thinking') or None
        if thinking and thinking not in mod.THINKING_SAH:
            raise ValueError(f'thinking tidak sah: {thinking!r}')
        profil = opsi.get('profil') or 'arab'
        if profil not in sk.PROFIL_SAH:
            raise ValueError(f'profil tidak sah: {profil!r}')
        kategori = opsi.get('kategori') or 'umum'
        if kategori not in sk.KATEGORI_SAH:
            raise ValueError(f'kategori tidak sah: {kategori!r}')
        penanda_matan = opsi.get('penanda_matan') or 'otomatis'
        belah = opsi.get('belah') or 'tidak'
        sisi = opsi.get('sisi') or 'otomatis'
        dpi = int(opsi.get('dpi') or 300)
        konteks = opsi.get('kitab') or ''
        tandai_salah_cetak = _urai_bool(opsi.get('tandai_salah_cetak'), False)
        pilih = _urai_halaman_str(opsi.get('halaman'))

        pabrik = getattr(self.server, 'klien_pabrik', None) or mod.klien
        klien_map = {}
        for m in (utama, kedua):
            if m and mod.penyedia(m) not in klien_map:
                klien_map[mod.penyedia(m)] = pabrik(m)

        def baca_fn(gambar, p, skema_pakai, model=None):
            model = model or utama
            return mod.baca_json_rinci(
                gambar,
                p,
                skema_pakai,
                model=model,
                klien_=klien_map[mod.penyedia(model)],
                resolusi=resolusi,
                thinking_level=thinking,
            )

        with tempfile.TemporaryDirectory(prefix='ocr-arab-baca-') as tmp:
            ekst = os.path.splitext(nama)[1].lower()
            if ekst != '.pdf' and ekst not in citra.EKST_GAMBAR:
                nama = f'{nama}.png'
            jalur_masukan = os.path.join(tmp, nama)
            with open(jalur_masukan, 'wb') as f:
                f.write(data)

            halaman_keluar = []
            for nama_unit, im, info in citra.urai_masukan(
                [jalur_masukan], pilih, dpi=dpi, belah=belah, dengan_info=True, sisi=sisi,
            ):
                potongan = citra.siapkan(im)
                if not potongan:
                    d = sk.normalisasi_halaman(
                        {
                            'halaman': '',
                            'kepala': '',
                            'tata_letak': {
                                'jenis': 'kosong',
                                'kolom': 1,
                                'posisi_nomor': 'tidak_ada',
                                'ada_garis_hamisy': False,
                            },
                            'blok': [],
                            'hamisy': [],
                            'tepi': [],
                        },
                        profil=profil,
                        sumber=info,
                    )
                else:
                    d = kitab.baca_halaman(
                        potongan,
                        model=utama,
                        kedua=kedua,
                        konteks=konteks,
                        baca=baca_fn,
                        sumber=info,
                        profil=profil,
                        resolusi=resolusi,
                        thinking_level=thinking,
                        kategori=kategori,
                        tandai_salah_cetak=tandai_salah_cetak,
                    )
                halaman_keluar.append(dict(d, nama=nama_unit))

        manifest = sk.bangun_manifest(
            halaman_keluar, profil=profil, kategori=kategori, penanda_matan=penanda_matan,
        )
        self._kirim_json(200, {'manifest': manifest, 'halaman': halaman_keluar})

    def _tangani_ubah(self, body):
        if not body:
            raise ValueError('badan JSON tidak boleh kosong')
        data = json.loads(body.decode('utf-8'))
        if not isinstance(data, dict):
            raise ValueError('badan JSON harus berupa objek')

        fmt = str(data.get('format') or data.get('ke') or 'docx').strip().lower()
        if fmt not in ('docx', 'md', 'txt', 'pdf'):
            raise ValueError(f'format keluaran tidak didukung: {fmt!r}. Pilihan: docx, md, txt, pdf')
        profil = data.get('profil') or 'arab'
        kategori = data.get('kategori') or 'umum'
        penanda_matan = data.get('penanda_matan') or 'otomatis'
        mode = data.get('mode') or 'replika'
        ukuran = data.get('ukuran') or 'B5'
        font = data.get('font') or word.FONT_BAWAAN
        ukuran_font = data.get('ukuran_font')
        warna_ayat = data.get('warna_ayat')
        bersih = bool(data.get('bersih', False))
        tandai_salah_cetak = bool(data.get('tandai_salah_cetak', False))
        mesin_pdf = str(data.get('mesin_pdf') or 'otomatis').strip().lower()
        if mesin_pdf not in pdf.MESIN_PDF_SAH:
            raise ValueError(
                f'mesin_pdf tidak dikenal: {mesin_pdf!r}. Pilihan: {", ".join(pdf.MESIN_PDF_SAH)}'
            )
        sampul = bool(data.get('sampul', False))
        daftar_isi = bool(data.get('daftar_isi', False))
        judul_kitab = data.get('judul_kitab') or None
        pengarang = data.get('pengarang') or None

        masukan = data.get('masukan')
        if masukan is None:
            raise ValueError('field `masukan` wajib diisi (teks/markdown, objek halaman, atau daftar halaman)')

        if isinstance(masukan, str):
            halaman_list = sk.urai_markdown_ke_halaman(masukan, profil=profil, nama_dasar='halaman')
        elif isinstance(masukan, dict):
            halaman_list = [sk.normalisasi_halaman(masukan, profil=profil)]
        elif isinstance(masukan, list):
            halaman_list = [sk.normalisasi_halaman(x, profil=profil) for x in masukan]
        else:
            raise ValueError('field `masukan` harus berupa string, objek JSON halaman, atau array halaman')

        nama_list = [
            str(x.get('nama') or f'halaman-p{idx:03d}')
            for idx, x in enumerate(halaman_list, 1)
        ]

        if fmt == 'md':
            teks = '\n'.join(
                kitab.ke_markdown(n, d, penanda_matan=penanda_matan, kategori=kategori)
                for n, d in zip(nama_list, halaman_list)
            )
            self._kirim_bytes(200, teks.encode('utf-8'), _CONTENT_TYPES['md'], 'hasil.md')
            return
        if fmt == 'txt':
            teks = '\n'.join(kitab.ke_teks(n, d) for n, d in zip(nama_list, halaman_list))
            self._kirim_bytes(200, teks.encode('utf-8'), _CONTENT_TYPES['txt'], 'hasil.txt')
            return

        with tempfile.TemporaryDirectory(prefix='ocr-arab-ubah-') as tmp:
            jalur_keluar = os.path.join(tmp, f'hasil.{fmt}')
            if fmt == 'docx':
                word.bangun_docx(
                    halaman_list,
                    jalur_keluar,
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
            else:
                font_pdf = None if (not font or font == word.FONT_BAWAAN) else font
                pdf.bangun_pdf(
                    halaman_list,
                    jalur_keluar,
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
            with open(jalur_keluar, 'rb') as f:
                hasil_bytes = f.read()
        self._kirim_bytes(200, hasil_bytes, _CONTENT_TYPES[fmt], f'hasil.{fmt}')


def buat_server(host='127.0.0.1', port=8765, token=None, maks_unggah=None, klien_pabrik=None, senyap=False, model=None):
    """Buat instance `ThreadingHTTPServer` lokal untuk `ocr-arab layani`."""
    token_akhir = (token if token is not None else os.environ.get('OCR_ARAB_TOKEN', '')).strip()
    if not _host_lokal(host) and not token_akhir:
        raise ValueError(
            'ERROR: --host selain 127.0.0.1/localhost wajib memakai token '
            '(--token <rahasia> atau env OCR_ARAB_TOKEN).'
        )
    srv = ThreadingHTTPServer((host, int(port)), _Handler)
    srv.token = token_akhir
    if maks_unggah is None:
        maks_env = os.environ.get('OCR_ARAB_MAX_BYTES')
        maks_unggah = int(maks_env) if maks_env else BATAS_UNGGAH_BAWAAN
    srv.maks_unggah = int(maks_unggah)
    srv.klien_pabrik = klien_pabrik
    srv.senyap = senyap
    srv.model_bawaan = model
    return srv


def jalankan_server(host='127.0.0.1', port=8765, token=None, maks_unggah=None, model=None):
    """Jalankan server HTTP lokal hingga dihentikan (Ctrl+C)."""
    mod.muat_kunci()
    try:
        srv = buat_server(host=host, port=port, token=token, maks_unggah=maks_unggah, model=model)
    except ValueError as e:
        raise SystemExit(str(e))
    h_asli, p_asli = srv.server_address[:2]
    m_bawaan = srv.model_bawaan or mod.model_bawaan()
    print(
        f'ocr-arab layani: http://{h_asli}:{p_asli} · model: {m_bawaan}'
        + (' (token aktif)' if srv.token else ' (tanpa token)')
    )
    if (host or '').strip() in ('', '0.0.0.0', '::') or h_asli in ('0.0.0.0', '::'):
        ip_lan = _deteksi_ip_lan()
        if ip_lan:
            print(f'ocr-arab layani (LAN): http://{ip_lan}:{p_asli}')
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
