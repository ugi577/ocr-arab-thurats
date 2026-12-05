# -*- coding: utf-8 -*-
"""Kontrak data terversi & portable (JSON v2 + manifest) untuk lintas agen & lintas platform.

Skema ini menjadi satu sumber kebenaran antara mesin OCR (Python), agen AI mana pun,
pengekspor Word/Markdown/Teks, serta antarmuka aplikasi masa depan (iOS, Android, Desktop).
Tetap kompatibel mundur dengan berkas JSON v1 (`halaman`, `kepala`, `matan`, `hamisy`).
"""
import copy
import re

from . import arab

VERSI_SKEMA = 2
# Berkas JSON di folder hasil yang BUKAN halaman OCR: jangan dipindai/ditimpa sebagai halaman.
BERKAS_META_JSON = frozenset({'manifest.json', 'sumber.json', 'hasil-fxl.json'})
FORMAT_SIDECAR_FXL = 'syajarah-fxl-sidecar'       # Kontrak EPUB FXL v1 (docs/KONTRAK-EPUB-FXL.md)
PROFIL_SAH = ('arab', 'pegon', 'dwibahasa', 'manuskrip')
KATEGORI_SAH = (
    'umum', 'mushaf', 'hadits', 'matan',
    'matan_syarah', 'matan_syarah_hasyiah', 'syarah', 'hasyiah',
)
KATEGORI_BERLAPIS = ('matan_syarah', 'matan_syarah_hasyiah')
LAPISAN_SAH = ('matan', 'syarah', 'hasyiah')
PENANDA_MATAN_SAH = ('otomatis', 'ayat', 'kurung', 'guillemet', 'tidak')
JENIS_HALAMAN = ('kitab', 'sampul', 'daftar_isi', 'syair', 'tabel', 'kosong')
POSISI_NOMOR = (
    'atas_tengah', 'atas_kanan', 'atas_kiri',
    'bawah_tengah', 'bawah_kanan', 'bawah_kiri', 'tidak_ada',
)
JENIS_BLOK = ('judul', 'subjudul', 'paragraf', 'syair', 'tabel', 'kutipan', 'pemisah')
RATA_SAH = ('kanan', 'tengah', 'kiri', 'rata_kanan_kiri')

SKEMA_HALAMAN_V2 = {
    'type': 'object',
    'properties': {
        'halaman': {
            'type': 'string',
            'description': 'Nomor halaman buku seperti tercetak, atau string kosong.',
        },
        'kepala': {
            'type': 'string',
            'description': 'Kepala berjalan (judul kitab/bab di tepi atas), atau string kosong.',
        },
        'tata_letak': {
            'type': 'object',
            'description': 'Ciri tata letak halaman seperti tercetak pada PDF/scan.',
            'properties': {
                'jenis': {'type': 'string', 'enum': list(JENIS_HALAMAN)},
                'kolom': {'type': 'integer', 'description': 'Jumlah kolom teks utama (1 atau 2).'},
                'posisi_nomor': {'type': 'string', 'enum': list(POSISI_NOMOR)},
                'ada_garis_hamisy': {'type': 'boolean'},
            },
            'required': ['jenis', 'kolom', 'posisi_nomor', 'ada_garis_hamisy'],
        },
        'blok': {
            'type': 'array',
            'description': 'Daftar blok isi utama berurutan atas→bawah (dan kanan→kiri).',
            'items': {
                'type': 'object',
                'properties': {
                    'jenis': {'type': 'string', 'enum': list(JENIS_BLOK)},
                    'rata': {'type': 'string', 'enum': list(RATA_SAH)},
                    'teks': {
                        'type': 'string',
                        'description': 'Isi teks blok. Kosongkan untuk pemisah/syair/tabel.',
                    },
                    'shadr': {
                        'type': 'string',
                        'description': 'Khusus jenis syair: belahan kanan bait. Selain syair, kosongkan.',
                    },
                    'ajuz': {
                        'type': 'string',
                        'description': 'Khusus jenis syair: belahan kiri bait. Selain syair, kosongkan.',
                    },
                    'baris_tabel': {
                        'type': 'array',
                        'description': 'Khusus jenis tabel: daftar baris (tiap baris = daftar sel kanan→kiri).',
                        'items': {
                            'type': 'array',
                            'items': {'type': 'string'},
                        },
                    },
                },
                'required': ['jenis', 'rata', 'teks', 'shadr', 'ajuz', 'baris_tabel'],
            },
        },
        'hamisy': {
            'type': 'array',
            'items': {'type': 'string'},
            'description': 'Catatan kaki di bawah garis pemisah, satu butir per catatan, nomor di awal.',
        },
        'tepi': {
            'type': 'array',
            'items': {'type': 'string'},
            'description': 'Catatan pinggir / hasyiyah di tepi kanan atau kiri halaman (di luar matan), atau [].',
        },
    },
    'required': ['halaman', 'kepala', 'tata_letak', 'blok', 'hamisy', 'tepi'],
}

_TATA_LETAK_BAWAAN = {
    'jenis': 'kitab',
    'kolom': 1,
    'posisi_nomor': 'atas_tengah',
    'ada_garis_hamisy': False,
}


def skema_halaman(kategori='umum', tandai_salah_cetak=False):
    """Kembalikan skema JSON v2 untuk kategori ini.
    Kategori `umum` dan kategori satu-lapisan memakai `SKEMA_HALAMAN_V2` persis.
    Kategori berlapis (`matan_syarah`, `matan_syarah_hasyiah`) menambah field `lapisan` pada blok dan tepi.
    Jika `tandai_salah_cetak=True`, tambah field opsional `dugaan_salah_cetak`."""
    if kategori not in KATEGORI_BERLAPIS and not tandai_salah_cetak:
        return SKEMA_HALAMAN_V2
    s = copy.deepcopy(SKEMA_HALAMAN_V2)
    if kategori in KATEGORI_BERLAPIS:
        s['properties']['blok']['items']['properties']['lapisan'] = {
            'type': 'string',
            'enum': list(LAPISAN_SAH),
            'description': 'Lapisan teks blok pada kitab berlapis: matan | syarah | hasyiah.',
        }
        s['properties']['blok']['items']['required'].append('lapisan')
        s['properties']['tepi']['items'] = {
            'type': 'object',
            'properties': {
                'teks': {'type': 'string', 'description': 'Isi teks catatan tepi / pinggir.'},
                'lapisan': {
                    'type': 'string',
                    'enum': list(LAPISAN_SAH),
                    'description': 'Lapisan teks pada catatan tepi: matan | syarah | hasyiah.',
                },
            },
            'required': ['teks', 'lapisan'],
        }
    if tandai_salah_cetak:
        s['properties']['dugaan_salah_cetak'] = {
            'type': 'array',
            'description': (
                'Daftar dugaan salah cetak penerbit yang terbaca jelas tapi keliru/tidak bermakna; '
                'kosongkan [] jika tidak ada.'
            ),
            'items': {
                'type': 'object',
                'properties': {
                    'tertulis': {'type': 'string', 'description': 'Kata/frasa persis seperti tercetak.'},
                    'usulan': {'type': 'string', 'description': 'Dugaan bentuk yang dimaksud.'},
                    'alasan': {'type': 'string', 'description': 'Alasan singkat mengapa jelas salah cetak.'},
                    'lokasi': {'type': 'string', 'description': 'Lokasi (blok/tepi/hamisy + potongan konteks).'},
                },
                'required': ['tertulis', 'usulan', 'alasan', 'lokasi'],
            },
        }
    return s


def teks_tepi(item):
    """Ambil teks dari item `tepi` (mendukung string lama maupun objek `{'teks', 'lapisan'}`)."""
    if isinstance(item, dict):
        return str(item.get('teks', '') or '')
    return str(item or '')


def lapisan_tepi(item):
    """Ambil lapisan sah dari item `tepi` bila berupa objek berlapis, atau None."""
    if isinstance(item, dict):
        lap = item.get('lapisan')
        return lap if lap in LAPISAN_SAH else None
    return None


def _rapi_daftar(daftar, profil='arab'):
    hasil = []
    for x in daftar or []:
        t = arab.rapikan(str(x), profil=profil)
        if t:
            hasil.append(t)
    return hasil


def _rapi_tepi(daftar, profil='arab'):
    """Normalisasi item `tepi` yang boleh berupa string (lama) maupun `{'teks', 'lapisan'}`."""
    hasil = []
    for x in daftar or []:
        if isinstance(x, dict):
            t = arab.rapikan(str(x.get('teks', '') or ''), profil=profil)
            if not t:
                continue
            lap = x.get('lapisan')
            if lap in LAPISAN_SAH:
                hasil.append({'teks': t, 'lapisan': lap})
            else:
                hasil.append(t)
        else:
            t = arab.rapikan(str(x), profil=profil)
            if t:
                hasil.append(t)
    return hasil


def _rapi_blok(raw_blok, profil='arab'):
    hasil = []
    for b in raw_blok or []:
        if not isinstance(b, dict):
            continue
        jenis = b.get('jenis', 'paragraf')
        if jenis not in JENIS_BLOK:
            jenis = 'paragraf'
        rata = b.get('rata', 'rata_kanan_kiri')
        if rata not in RATA_SAH:
            rata = 'tengah' if jenis in ('judul', 'syair') else 'rata_kanan_kiri'
        teks = arab.rapikan(b.get('teks', '') or '', profil=profil)
        shadr = arab.rapikan(b.get('shadr', '') or '', profil=profil)
        ajuz = arab.rapikan(b.get('ajuz', '') or '', profil=profil)
        baris_tabel = []
        for row in b.get('baris_tabel', []) or []:
            if isinstance(row, list):
                sel = [arab.rapikan(str(c or ''), profil=profil) for c in row]
                if any(sel):
                    baris_tabel.append(sel)

        lapisan = b.get('lapisan')
        lapisan_sah = lapisan if lapisan in LAPISAN_SAH else None

        if jenis == 'syair':
            if not shadr and not ajuz and '***' in teks:
                k, _, l = teks.partition('***')
                shadr, ajuz = arab.rapikan(k, profil=profil), arab.rapikan(l, profil=profil)
                teks = ''
            if not shadr and not ajuz:
                if teks:
                    entri = {'jenis': 'paragraf', 'rata': rata, 'teks': teks}
                    if lapisan_sah:
                        entri['lapisan'] = lapisan_sah
                    hasil.append(entri)
                continue
            entri = {'jenis': 'syair', 'rata': 'tengah', 'shadr': shadr, 'ajuz': ajuz}
            if lapisan_sah:
                entri['lapisan'] = lapisan_sah
            hasil.append(entri)
        elif jenis == 'tabel':
            if not baris_tabel:
                if teks:
                    entri = {'jenis': 'paragraf', 'rata': rata, 'teks': teks}
                    if lapisan_sah:
                        entri['lapisan'] = lapisan_sah
                    hasil.append(entri)
                continue
            entri = {'jenis': 'tabel', 'rata': rata, 'baris_tabel': baris_tabel}
            if lapisan_sah:
                entri['lapisan'] = lapisan_sah
            hasil.append(entri)
        elif jenis == 'pemisah':
            hasil.append({'jenis': 'pemisah', 'rata': 'tengah'})
        else:
            if not teks:
                continue
            entri = {'jenis': jenis, 'rata': rata, 'teks': teks}
            if lapisan_sah:
                entri['lapisan'] = lapisan_sah
            hasil.append(entri)
    return hasil


def blok_dari_matan(matan, profil='arab'):
    """Konversi daftar string `matan` (v1) menjadi daftar blok terstruktur (v2)."""
    hasil = []
    for raw in matan or []:
        t = arab.rapikan(str(raw), profil=profil)
        if not t:
            continue
        if t.startswith('### '):
            hasil.append({'jenis': 'subjudul', 'rata': 'kanan', 'teks': t[4:].strip()})
        elif t.startswith('## '):
            hasil.append({'jenis': 'judul', 'rata': 'tengah', 'teks': t[3:].strip()})
        elif t.startswith('# '):
            hasil.append({'jenis': 'judul', 'rata': 'tengah', 'teks': t[2:].strip()})
        elif t in ('---', '***', '___'):
            hasil.append({'jenis': 'pemisah', 'rata': 'tengah'})
        elif t.startswith('> '):
            hasil.append({'jenis': 'kutipan', 'rata': 'tengah', 'teks': t[2:].strip()})
        elif ' *** ' in t or '***' in t:
            k, _, l = t.partition('***')
            hasil.append({
                'jenis': 'syair',
                'rata': 'tengah',
                'shadr': arab.rapikan(k, profil=profil),
                'ajuz': arab.rapikan(l, profil=profil),
            })
        else:
            hasil.append({'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': t})
    return hasil


def matan_dari_blok(blok):
    """Turunkan daftar string `matan` (kompatibel v1) dari daftar blok v2."""
    hasil = []
    for b in blok or []:
        jenis = b.get('jenis', 'paragraf')
        if jenis == 'judul':
            t = b.get('teks', '').strip()
            if t:
                hasil.append(f'## {t}')
        elif jenis == 'subjudul':
            t = b.get('teks', '').strip()
            if t:
                hasil.append(f'### {t}')
        elif jenis == 'syair':
            shadr, ajuz = b.get('shadr', '').strip(), b.get('ajuz', '').strip()
            if shadr or ajuz:
                hasil.append(f'{shadr} *** {ajuz}'.strip())
        elif jenis == 'tabel':
            for row in b.get('baris_tabel', []):
                hasil.append(' | '.join(row))
        elif jenis == 'pemisah':
            hasil.append('---')
        else:
            t = b.get('teks', '').strip()
            if t:
                hasil.append(t)
    return hasil


def blok_dari_halaman(d, profil='arab'):
    """Ambil daftar blok terstruktur dari dict halaman v1 maupun v2."""
    if d.get('blok'):
        return _rapi_blok(d['blok'], profil=profil)
    return blok_dari_matan(d.get('matan', []), profil=profil)


_KOMENTAR_MD = re.compile(r'^<!--\s*(.+?)\s*-->$')
_BARIS_TABEL_MD = re.compile(r'^\|.*\|$')
_PEMISAH_TABEL_MD = re.compile(r'^[\s|:\-]+$')
_POLA_CATATAN_AWAL = re.compile(r'^(?:\([٠-٩0-9]{1,3}\)|\[[٠-٩0-9]{1,3}\]|[٠-٩0-9]{1,3}\s*[\)\-\.\/:]|=)')


def _sumber_untuk_halaman(nama, sumber_map):
    if not isinstance(sumber_map, dict) or not sumber_map:
        return None
    if nama and isinstance(sumber_map.get(nama), dict):
        return dict(sumber_map[nama])
    for v in sumber_map.values():
        if isinstance(v, dict) and v.get('lebar_pt') and v.get('tinggi_pt'):
            return {'lebar_pt': v['lebar_pt'], 'tinggi_pt': v['tinggi_pt']}
    return None


def _susun_halaman_dari_urai(buf, profil='arab', sumber_map=None):
    blok = []
    matan_buf = []
    lapisan_list = []

    def _flush_matan():
        nonlocal matan_buf, lapisan_list
        if not matan_buf:
            return
        bersih_buf = []
        for teks_m, lap in zip(matan_buf, lapisan_list):
            t_strip = teks_m.strip()
            if lap == 'matan':
                if t_strip.startswith('> **') and t_strip.endswith('**') and len(t_strip) > 6:
                    teks_m = '> ' + t_strip[4:-2]
                elif t_strip.startswith('**') and t_strip.endswith('**') and len(t_strip) > 4:
                    teks_m = t_strip[2:-2]
            elif lap == 'hasyiah':
                if t_strip.startswith('> <small>') and t_strip.endswith('</small>'):
                    teks_m = '> ' + t_strip[9:-8]
                elif t_strip.startswith('<small>') and t_strip.endswith('</small>'):
                    teks_m = t_strip[7:-8]
            bersih_buf.append(teks_m)
        hasil = blok_dari_matan(bersih_buf, profil=profil)
        for b, lap in zip(hasil, lapisan_list):
            if lap and b.get('jenis') != 'pemisah':
                b['lapisan'] = lap
        blok.extend(hasil)
        matan_buf = []
        lapisan_list = []

    for item in buf['items']:
        if item[0] == 'tabel':
            _flush_matan()
            b = {'jenis': 'tabel', 'rata': 'tengah', 'baris_tabel': item[1]}
            if item[2]:
                b['lapisan'] = item[2]
            blok.append(b)
        else:
            matan_buf.append(item[1])
            lapisan_list.append(item[2])
    _flush_matan()

    raw = {
        'halaman': buf['halaman'],
        'kepala': buf['kepala'],
        'blok': blok,
        'hamisy': buf['hamisy'],
        'tepi': buf['tepi'],
    }
    return normalisasi_halaman(raw, profil=profil, sumber=_sumber_untuk_halaman(buf['nama'], sumber_map))


def urai_markdown_ke_halaman(teks, profil='arab', nama_dasar='halaman', sumber_map=None):
    """Urai teks Markdown atau teks polos menjadi daftar dict halaman JSON v2.
    Mendukung format `kitab.ke_markdown` (komentar halaman/kepala/catatan tepi, tabel,
    syair `***`, kutipan `> `, hamisy setelah `---`) maupun Markdown/teks polos biasa."""
    baris_list = (teks or '').splitlines()

    def _buat_buf(nama, hal=''):
        return {
            'nama': nama,
            'halaman': hal,
            'kepala': '',
            'items': [],
            'tepi': [],
            'hamisy': [],
            'zona': 'matan',
            'lapisan_aktif': None,
            'dari_komentar': False,
        }

    hasil_buf = []
    buf = _buat_buf(nama_dasar)
    ada_penanda_hal = False
    i = 0
    n = len(baris_list)

    while i < n:
        mentah = baris_list[i]
        s = mentah.strip()

        m_kom = _KOMENTAR_MD.match(s)
        if m_kom:
            isi = m_kom.group(1).strip()
            isi_l = isi.lower()
            if isi_l.startswith('kepala:'):
                buf['kepala'] = isi.split(':', 1)[1].strip()
            elif isi_l == 'catatan tepi':
                buf['zona'] = 'tepi'
            elif isi_l.startswith('lapisan:'):
                lap = isi.split(':', 1)[1].strip().lower()
                buf['lapisan_aktif'] = lap if lap in ('matan', 'syarah', 'hasyiah') else None
            else:
                if ada_penanda_hal or buf['items'] or buf['tepi'] or buf['hamisy'] or buf['kepala'] or buf['halaman']:
                    hasil_buf.append(buf)
                nama_baru, _, hal_part = isi.partition('·')
                hal_baru = ''
                if hal_part.strip().lower().startswith('hal.'):
                    hal_baru = hal_part.strip()[4:].strip()
                buf = _buat_buf(nama_baru.strip() or nama_dasar, hal_baru)
                buf['dari_komentar'] = True
                ada_penanda_hal = True
            i += 1
            continue

        if not s:
            i += 1
            continue

        if s == '[هامش جانبي]' and buf['zona'] == 'matan':
            buf['zona'] = 'tepi'
            buf['lapisan_aktif'] = None
            i += 1
            continue

        if (s == '---' or (len(s) >= 3 and set(s) == {'─'})) and buf['zona'] == 'matan':
            # Pada keluaran ke_markdown, `---` selalu memulai zona hamisy.
            # Pada teks polos / ke_teks, perlakukan sebagai hamisy jika baris berikutnya bernomor catatan.
            jadikan_hamisy = buf['dari_komentar'] and s == '---'
            if not jadikan_hamisy:
                for j in range(i + 1, n):
                    nxt = baris_list[j].strip()
                    if not nxt:
                        continue
                    jadikan_hamisy = bool(_POLA_CATATAN_AWAL.match(nxt))
                    break
            if jadikan_hamisy:
                buf['zona'] = 'hamisy'
                buf['lapisan_aktif'] = None
                i += 1
                continue
            if len(s) >= 3 and set(s) == {'─'}:
                buf['items'].append(('teks', '---', None))
                i += 1
                continue

        if buf['zona'] == 'tepi':
            teks_tepi_str = s[2:].strip() if s.startswith('> ') else s
            if teks_tepi_str == '---':
                buf['zona'] = 'hamisy'
                buf['lapisan_aktif'] = None
            elif teks_tepi_str:
                lap = buf['lapisan_aktif']
                if lap == 'matan' and teks_tepi_str.startswith('**') and teks_tepi_str.endswith('**') and len(teks_tepi_str) > 4:
                    teks_tepi_str = teks_tepi_str[2:-2]
                elif lap == 'hasyiah' and teks_tepi_str.startswith('<small>') and teks_tepi_str.endswith('</small>'):
                    teks_tepi_str = teks_tepi_str[7:-8]
                if lap in LAPISAN_SAH:
                    buf['tepi'].append({'teks': teks_tepi_str, 'lapisan': lap})
                else:
                    buf['tepi'].append(teks_tepi_str)
                buf['lapisan_aktif'] = None
            i += 1
            continue

        if buf['zona'] == 'hamisy':
            buf['hamisy'].append(s)
            i += 1
            continue

        if _BARIS_TABEL_MD.match(s):
            rows = []
            while i < n and _BARIS_TABEL_MD.match(baris_list[i].strip()):
                baris_t = baris_list[i].strip()
                sel = [c.strip() for c in baris_t.strip('|').split('|')]
                if not _PEMISAH_TABEL_MD.match(baris_t):
                    rows.append(sel)
                i += 1
            if rows:
                buf['items'].append(('tabel', rows, buf['lapisan_aktif']))
                buf['lapisan_aktif'] = None
            continue

        buf['items'].append(('teks', mentah, buf['lapisan_aktif']))
        buf['lapisan_aktif'] = None
        i += 1

    if buf['items'] or buf['tepi'] or buf['hamisy'] or buf['kepala'] or buf['halaman'] or not hasil_buf:
        hasil_buf.append(buf)

    return [_susun_halaman_dari_urai(b, profil=profil, sumber_map=sumber_map) for b in hasil_buf]


def teks_penuh_halaman(d):
    """Gabungkan seluruh teks utama + tepi + hamisy halaman untuk periksa()/banding()."""
    bagian = []
    if d.get('blok'):
        for b in d['blok']:
            jenis = b.get('jenis')
            if jenis == 'syair':
                s = ' '.join(x for x in (b.get('shadr', ''), b.get('ajuz', '')) if x)
                if s:
                    bagian.append(s)
            elif jenis == 'tabel':
                for row in b.get('baris_tabel', []):
                    s = ' '.join(c for c in row if c)
                    if s:
                        bagian.append(s)
            else:
                t = b.get('teks', '')
                if t:
                    bagian.append(t)
    else:
        bagian.extend(d.get('matan', []) or [])
    bagian.extend(teks_tepi(x) for x in (d.get('tepi', []) or []))
    bagian.extend(d.get('hamisy', []) or [])
    return '\n'.join(x for x in bagian if x)


def _rapi_salah_cetak(daftar, profil='arab'):
    """Normalisasi daftar dugaan salah cetak; buang entri rusak atau tanpa `tertulis`."""
    if not isinstance(daftar, list):
        return []
    hasil = []
    for item in daftar:
        if not isinstance(item, dict):
            continue
        tertulis = arab.rapikan(str(item.get('tertulis', '') or ''), profil=profil)
        if not tertulis:
            continue
        hasil.append({
            'tertulis': tertulis,
            'usulan': arab.rapikan(str(item.get('usulan', '') or ''), profil=profil),
            'alasan': str(item.get('alasan', '') or '').strip(),
            'lokasi': arab.rapikan(str(item.get('lokasi', '') or ''), profil=profil),
        })
    return hasil


def normalisasi_halaman(raw, profil='arab', sumber=None, meta=None):
    """Bangun dict halaman JSON v2 yang bersih, konsisten, dan kompatibel mundur v1."""
    halaman = arab.rapikan(raw.get('halaman', '') or '', profil=profil)
    kepala = arab.rapikan(raw.get('kepala', '') or '', profil=profil)
    hamisy = _rapi_daftar(raw.get('hamisy', []), profil=profil)
    tepi = _rapi_tepi(raw.get('tepi', []), profil=profil)

    if 'blok' in raw and raw['blok'] is not None:
        blok = _rapi_blok(raw.get('blok'), profil=profil)
        matan = matan_dari_blok(blok)
    else:
        matan = _rapi_daftar(raw.get('matan', []), profil=profil)
        blok = blok_dari_matan(matan, profil=profil)

    tl_raw = raw.get('tata_letak') if isinstance(raw.get('tata_letak'), dict) else {}
    jenis_hlm = tl_raw.get('jenis', 'kitab')
    if jenis_hlm not in JENIS_HALAMAN:
        jenis_hlm = 'kosong' if not (blok or hamisy or tepi) else 'kitab'
    posisi = tl_raw.get('posisi_nomor', 'atas_tengah' if halaman else 'tidak_ada')
    if posisi not in POSISI_NOMOR:
        posisi = 'atas_tengah' if halaman else 'tidak_ada'
    try:
        kolom = max(1, min(4, int(tl_raw.get('kolom', 1))))
    except (TypeError, ValueError):
        kolom = 1
    ada_garis = bool(tl_raw.get('ada_garis_hamisy', bool(hamisy)))

    hasil = {
        'versi': VERSI_SKEMA,
        'halaman': halaman,
        'kepala': kepala,
        'tata_letak': {
            'jenis': jenis_hlm,
            'kolom': kolom,
            'posisi_nomor': posisi,
            'ada_garis_hamisy': ada_garis,
        },
        'blok': blok,
        'matan': matan,
        'hamisy': hamisy,
        'tepi': tepi,
        'peringatan': list(raw.get('peringatan', []) or []),
    }
    if sumber:
        hasil['sumber'] = dict(sumber)
    elif isinstance(raw.get('sumber'), dict):
        hasil['sumber'] = dict(raw['sumber'])
    if meta:
        hasil['meta'] = dict(meta)
    elif isinstance(raw.get('meta'), dict):
        hasil['meta'] = dict(raw['meta'])
    if raw.get('selisih') is not None:
        hasil['selisih'] = raw['selisih']
    if raw.get('bacaan_kedua') is not None:
        hasil['bacaan_kedua'] = raw['bacaan_kedua']
    salah_cetak = _rapi_salah_cetak(raw.get('dugaan_salah_cetak'), profil=profil)
    if salah_cetak:
        hasil['dugaan_salah_cetak'] = salah_cetak
    return hasil


_URUT_BELAH = {'kanan': 0, 'kiri': 1}
_PECAH_ANGKA = re.compile(r'(\d+)')


def kunci_urut_halaman(nama):
    """Kunci pengurutan alami untuk nama berkas halaman (>999 hal & belahan RTL kanan→kiri)."""
    belah = -1
    dasar = nama
    for akhiran, idx in _URUT_BELAH.items():
        if dasar.endswith(f'-{akhiran}'):
            dasar = dasar[:-len(akhiran) - 1]
            belah = idx
            break
    bagian = [
        (0, int(tok)) if tok.isdigit() else (1, tok.lower())
        for tok in _PECAH_ANGKA.split(dasar)
        if tok
    ]
    return (bagian, belah)


_POLA_AYAT_INLINE = r'﴿[^﴿﴾]+﴾'
_POLA_KURUNG_INLINE = r'\([^()]+\)'
_POLA_GUILLEMET_INLINE = r'«[^«»]+»'
_NOMOR_CATATAN_KURUNG = re.compile(r'^\(\s*[٠-٩0-9]{1,4}\s*\)$')
_LEMMA_QAULUHU = re.compile(r'^\(\s*قوله(?:\s|$|[)\u064b-\u065f])')
_ADA_HURUF = re.compile(r'[\u0621-\u064a\u066e-\u06d5A-Za-z]')


def _adalah_matan_inline(tok, penanda, lapisan=None):
    if tok.startswith('﴿') and tok.endswith('﴾'):
        return True
    if tok.startswith('«') and tok.endswith('»'):
        return penanda == 'guillemet'
    if tok.startswith('(') and tok.endswith(')'):
        if penanda != 'kurung':
            return False
        if _NOMOR_CATATAN_KURUNG.match(tok):
            return False
        if not _ADA_HURUF.search(tok):
            return False
        if lapisan == 'hasyiah' and _LEMMA_QAULUHU.match(tok):
            return False
        return True
    return False


def pisah_matan_inline(teks, penanda='otomatis', kategori='umum', lapisan=None):
    """Pecah `teks` menjadi daftar segmen `[('matan'|'syarah', teks), ...]` tanpa mengubah isi teks.
    Concatenation semua segmen selalu identik dengan `teks` asli."""
    if not teks:
        return []
    if penanda == 'tidak' or penanda not in PENANDA_MATAN_SAH:
        return [('syarah', teks)]

    pola_bagian = [_POLA_AYAT_INLINE]
    if penanda == 'kurung':
        pola_bagian.append(_POLA_KURUNG_INLINE)
    elif penanda == 'guillemet':
        pola_bagian.append(_POLA_GUILLEMET_INLINE)
    pola = re.compile('(' + '|'.join(pola_bagian) + ')')

    hasil = []
    for tok in pola.split(teks):
        if not tok:
            continue
        jenis = 'matan' if _adalah_matan_inline(tok, penanda, lapisan=lapisan) else 'syarah'
        if hasil and hasil[-1][0] == jenis == 'syarah':
            hasil[-1] = ('syarah', hasil[-1][1] + tok)
        else:
            hasil.append((jenis, tok))
    return hasil


def hitung_matan_inline_halaman(d, penanda_matan='otomatis', kategori='umum'):
    """Hitung jumlah segmen matan inline di luar blok/tepi yang sudah berlapis `matan`."""
    if penanda_matan == 'tidak':
        return 0
    total = 0
    for b in d.get('blok') or []:
        if b.get('lapisan') == 'matan' or b.get('jenis') == 'pemisah':
            continue
        lap = b.get('lapisan')
        if b.get('jenis') == 'syair':
            for k in ('shadr', 'ajuz'):
                total += sum(
                    1 for j, _ in pisah_matan_inline(b.get(k, ''), penanda=penanda_matan, kategori=kategori, lapisan=lap)
                    if j == 'matan'
                )
        elif b.get('jenis') == 'tabel':
            for row in b.get('baris_tabel', []):
                for sel in row:
                    total += sum(
                        1 for j, _ in pisah_matan_inline(sel, penanda=penanda_matan, kategori=kategori, lapisan=lap)
                        if j == 'matan'
                    )
        else:
            total += sum(
                1 for j, _ in pisah_matan_inline(b.get('teks', ''), penanda=penanda_matan, kategori=kategori, lapisan=lap)
                if j == 'matan'
            )
    if not d.get('blok') and d.get('matan'):
        for m in d.get('matan') or []:
            total += sum(
                1 for j, _ in pisah_matan_inline(str(m), penanda=penanda_matan, kategori=kategori)
                if j == 'matan'
            )
    for t in d.get('tepi') or []:
        if lapisan_tepi(t) == 'matan':
            continue
        total += sum(
            1 for j, _ in pisah_matan_inline(teks_tepi(t), penanda=penanda_matan, kategori=kategori, lapisan=lapisan_tepi(t))
            if j == 'matan'
        )
    return total


def bangun_manifest(daftar_entri, profil='arab', gagal=None, kategori='umum', penanda_matan='otomatis'):
    """Bangun struktur `manifest.json` untuk dokumen hasil OCR (lintas agen & lintas platform)."""
    total_peringatan = sum(len(e.get('peringatan', [])) for e in daftar_entri)
    token_masuk = sum((e.get('meta') or {}).get('token_masuk', 0) for e in daftar_entri)
    token_keluar = sum((e.get('meta') or {}).get('token_keluar', 0) for e in daftar_entri)
    total_matan_inline = 0
    total_salah_cetak = 0
    ringkas = []
    for e in daftar_entri:
        sumber_e = e.get('sumber')
        jml_inline = hitung_matan_inline_halaman(e, penanda_matan=penanda_matan, kategori=kategori)
        total_matan_inline += jml_inline
        jml_sc = len(e.get('dugaan_salah_cetak') or [])
        total_salah_cetak += jml_sc
        entri_r = {
            'nama': e['nama'],
            'berkas_json': f"{e['nama']}.json",
            'halaman': e.get('halaman', ''),
            'jenis': (e.get('tata_letak') or {}).get('jenis', 'kitab'),
            'jumlah_peringatan': len(e.get('peringatan', [])),
            'jumlah_matan_inline': jml_inline,
            'jumlah_salah_cetak': jml_sc,
            'sumber': sumber_e,
        }
        if isinstance(sumber_e, dict) and any(k in sumber_e for k in ('tata', 'sisi', 'keyakinan')):
            entri_r['tata'] = sumber_e.get('tata')
            entri_r['sisi'] = sumber_e.get('sisi')
            entri_r['keyakinan'] = sumber_e.get('keyakinan')
        ringkas.append(entri_r)
    return {
        'versi': VERSI_SKEMA,
        'profil': profil,
        'kategori': kategori if kategori in KATEGORI_SAH else 'umum',
        'penanda_matan': penanda_matan if penanda_matan in PENANDA_MATAN_SAH else 'otomatis',
        'jumlah_halaman': len(daftar_entri),
        'jumlah_peringatan': total_peringatan,
        'jumlah_matan_inline': total_matan_inline,
        'jumlah_salah_cetak': total_salah_cetak,
        'token_masuk': token_masuk,
        'token_keluar': token_keluar,
        'gagal': list(gagal or []),
        'halaman': ringkas,
    }
