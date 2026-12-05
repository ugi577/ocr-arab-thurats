# -*- coding: utf-8 -*-
"""Adaptor PDF tunggal — seluruh pemanggilan `pymupdf` diisolasi di berkas ini.

Tujuan isolasi: PyMuPDF berlisensi AGPL-3.0. Dengan mengumpulkan seluruh
akses PDF ke fungsi-fungsi tipis di modul ini, edisi lintas-platform/komersial
kelak cukup menukar implementasi modul ini ke `pypdfium2` (Apache 2.0),
`pypdf` (BSD), Apple PDFKit, atau Android PdfRenderer tanpa mengubah modul lain.
"""
import contextlib
import html as html_mod
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata

from PIL import Image

from . import arab, skema as sk

BACKEND = 'pymupdf'
MESIN_PDF_SAH = ('otomatis', 'weasyprint', 'pymupdf')
FONT_WEASYPRINT_BAWAAN = (
    'Amiri',
    'Scheherazade New',
    'Noto Naskh Arabic',
    'Geeza Pro',
    'Arial',
    'serif',
)
_FONT_GENERIK_CSS = frozenset({'serif', 'sans-serif', 'monospace', 'cursive', 'fantasy', 'system-ui'})
_DIREKTORI_LIB_MACOS = ('/opt/homebrew/lib', '/usr/local/lib')
_KANDIDAT_CLI_WEASYPRINT = ('/opt/homebrew/bin/weasyprint', '/usr/local/bin/weasyprint')
_BFCHAR_KOSONG_RE = re.compile(rb'(<[0-9a-fA-F]+>) <>')

UKURAN_KERTAS_PT = {
    'B5': (17.6 * 72.0 / 2.54, 25.0 * 72.0 / 2.54),
    'A4': (21.0 * 72.0 / 2.54, 29.7 * 72.0 / 2.54),
    'A5': (14.8 * 72.0 / 2.54, 21.0 * 72.0 / 2.54),
}
_WARNA_AYAT_HEX = {
    'marun': '#a11d2e',
    'hijau': '#145a32',
    'biru': '#1b4f72',
    'hitam': '#1a1a1a',
}
_TOKEN_SEGMEN_HTML = re.compile(r'(⟦[^⟦⟧]*⟧|﴿[^﴿﴾]*﴾)')

_HURUF_ARAB_RE = re.compile('[\u0621-\u064a\u0671-\u06d3]')
_KATA_ARAB_RE = re.compile('[\u0621-\u064a]+')
_ANGKA_DI_TENGAH_ARAB = re.compile(
    r'[\u0621-\u064a][\u064b-\u065f\u0640]*[٠-٩0-9][\u064b-\u065f\u0640]*[\u0621-\u064a]'
)
_HARAKAT_KORUP = re.compile(r'[\u0656-\u065f]|[\u064b-\u0650\u0652]{2}|^[\u064b-\u065f]')
_LIGATUR_TERBALIK = re.compile(
    r'ا[أإآ]ل|احل[\u0621-\u064a]{2,}|اخل[\u0621-\u064a]{2,}|اعم[\u0621-\u064a]{2,}'
    r'|هؤالء|إجالله|إسالم|أعالم|(?:^|\s)ألن(?=\s|$)|إلال'
)

_KATA_NORMAL = frozenset({
    'في', 'من', 'على', 'إلى', 'الى', 'عن', 'هذا', 'التي', 'الذي', 'الله',
    'قال', 'كان', 'أو', 'او', 'أن', 'إن', 'لا', 'هو', 'هي', 'بعد', 'قبل',
    'عليه', 'وسلم', 'صلى', 'تعالى', 'كتاب', 'إلا', 'الا', 'وهو', 'كما',
    'بين', 'عند', 'غير', 'ذلك', 'تلك', 'الذين', 'إنما', 'انما', 'فإن',
    'فان', 'لأن', 'لان', 'مع', 'قد', 'لم', 'لن', 'ثم', 'بل', 'حتى',
})
_KATA_TERBALIK = frozenset(
    k[::-1] for k in _KATA_NORMAL if k[::-1] != k and k[::-1] not in _KATA_NORMAL
)
_FRASA_TERBALIK = (
    'الرحمن الله بسم',
    'الرحيم الرحمن الله',
    'وسلم عليه الله صلى',
    'عليه الله صلى',
    'عنه الله رضي',
    'عنهم الله رضي',
    'العالمين رب لله الحمد',
    'الكريم القرآن',
)
_AKHIR_LA_WAJAR = frozenset({
    'مثلا', 'فعلا', 'أصلا', 'اصلا', 'فضلا', 'أولا', 'اولا', 'قليلا', 'طويلا',
    'رجلا', 'كاملا', 'جزيلا', 'قائلا', 'عاملا', 'جاعلا', 'رسولا', 'عاجلا',
    'آجلا', 'باطلا', 'حاصلا', 'نازلا', 'شاملا', 'جاهلا', 'عاقلا', 'غافلا',
    'سائلا', 'دليلا', 'خليلا', 'جميلا', 'ثقيلا', 'متصلا', 'منفصلا', 'مجملا',
    'مفصلا', 'مستقبلا', 'مستقلا', 'معتدلا', 'أهلا', 'سهلا', 'لولا', 'عملا',
    'أملا', 'حلالا', 'ضلالا', 'جلالا', 'رجالا', 'مثالا', 'كمالا', 'جمالا',
    'سؤالا', 'مقالا', 'احتمالا', 'استدلالا', 'اعتدالا', 'استقلالا', 'خيالا',
    'محالا', 'أفعالا', 'أقوالا', 'أحوالا', 'أمثالا', 'أعمالا', 'إجمالا',
    'إشكالا', 'إبطالا', 'إرسالا', 'إنزالا', 'إهمالا',
})


def _is_presentation_form(c):
    """True bila `c` berada di blok Arabic Presentation Forms-A/B (U+FB50–U+FDFF / U+FE70–U+FEFF),
    kecuali kurung ayat ﴿﴾ (FD3E–FD3F), lambang penghormatan (FDF0–FDFF), dan BOM (FEFF)."""
    o = ord(c)
    if 0xFB50 <= o <= 0xFDFF:
        return o not in (0xFD3E, 0xFD3F) and not (0xFDF0 <= o <= 0xFDFF)
    if 0xFE70 <= o <= 0xFEFF:
        return o != 0xFEFF
    return False


def _is_karakter_rusak(c):
    """True bila `c` adalah U+FFFD, Private Use Area, atau karakter kontrol tak sah."""
    o = ord(c)
    if c == '\ufffd' or 0xE000 <= o <= 0xF8FF:
        return True
    if o < 32 and c not in ('\t', '\n', '\r', '\f'):
        return True
    if 0x7F <= o <= 0x9F:
        return True
    return False


def analisis_lapisan_teks(teks):
    """Nilai kesehatan lapisan teks digital PDF Arab (0..100, tanpa jaringan).

    Mendeteksi 4 masalah utama:
    - `presentation_forms`: pemakaian glyph U+FB50–U+FDFF / U+FE70–U+FEFF
    - `tounicode_rusak`: U+FFFD/PUA, simbol sampah, atau huruf Arab tercampur angka/tanda korup
    - `terbalik`: urutan huruf atau urutan kata Arab terbalik (visual-order RTL)
    - `ligatur_terbalik`: ligatur PDF terbalik (األدلة، احلديث، اإلسالمية، هؤالء)
    """
    teks = teks or ''
    non_spasi = [c for c in teks if not c.isspace()]
    n_nonspasi = len(non_spasi)
    if n_nonspasi < 20:
        return {
            'status': 'kosong',
            'skor': 0.0,
            'masalah': [],
            'penjelasan': ['Lapisan teks kosong atau terlalu sedikit'],
            'rincian': {
                'panjang': n_nonspasi,
                'huruf_arab': 0,
                'presentation_forms': 0,
                'rasio_presentation_forms': 0.0,
                'karakter_rusak': 0,
                'rasio_karakter_rusak': 0.0,
                'kata_korup_tounicode': 0,
                'rasio_kata_korup': 0.0,
                'rasio_simbol_sampah': 0.0,
                'skor_terbalik': 0.0,
                'ta_marbutah_awal': 0,
                'kata_normal': 0,
                'kata_terbalik': 0,
                'ligatur_terbalik': 0,
            },
        }

    n_pf = sum(1 for c in non_spasi if _is_presentation_form(c))
    n_rusak = sum(1 for c in non_spasi if _is_karakter_rusak(c))
    n_arab_dasar = sum(1 for c in non_spasi if _HURUF_ARAB_RE.match(c))
    n_simbol = sum(
        1 for c in non_spasi
        if not c.isalnum() and not (0x0600 <= ord(c) <= 0x06FF) and not _is_presentation_form(c)
        and c not in '،؛؟«»﴿﴾()[]{}.,:;!?"\'-–—…'
    )
    n_tanda_baca_total = sum(
        1 for c in non_spasi
        if not c.isalnum() and not (0x0600 <= ord(c) <= 0x06FF) and not _is_presentation_form(c)
    )

    rasio_pf = n_pf / max(1, n_arab_dasar + n_pf)
    rasio_rusak = n_rusak / n_nonspasi
    rasio_simbol = n_tanda_baca_total / n_nonspasi

    masalah = []
    penjelasan = []
    skor = 100.0

    # Kasus tidak ada teks Arab (hanya Latin / simbol sampah)
    if n_arab_dasar + n_pf < 10:
        n_latin = sum(1 for c in non_spasi if 'A' <= c <= 'Z' or 'a' <= c <= 'z')
        token = teks.split()
        kata_campur = sum(
            1 for tok in token
            if re.search(r'[A-Za-z]', tok) and re.search(r'[^A-Za-z0-9.,;:!?\'\"()\-–—/]', tok)
        )
        rasio_campur = kata_campur / max(1, len(token))
        if rasio_rusak >= 0.02 or rasio_simbol >= 0.25 or rasio_campur >= 0.20 or (n_simbol / n_nonspasi) >= 0.12:
            masalah.append('tounicode_rusak')
            penjelasan.append(
                f'Lapisan teks berisi karakter sampah/ToUnicode rusak '
                f'(simbol {rasio_simbol:.0%}, rusak {n_rusak})'
            )
            skor = max(0.0, 100.0 - min(85.0, rasio_simbol * 160 + rasio_rusak * 200 + rasio_campur * 100 + 25))
            status = 'tounicode_rusak'
        elif n_latin >= 10:
            penjelasan.append('Lapisan teks non-Arab terbaca (Latin)')
            skor = 85.0
            status = 'non_arab'
        else:
            masalah.append('tounicode_rusak')
            penjelasan.append('Lapisan teks tidak membentuk kata terbaca')
            skor = 15.0
            status = 'tounicode_rusak'
        return {
            'status': status,
            'skor': round(skor, 1),
            'masalah': masalah,
            'penjelasan': penjelasan,
            'rincian': {
                'panjang': n_nonspasi,
                'huruf_arab': n_arab_dasar,
                'presentation_forms': n_pf,
                'rasio_presentation_forms': round(rasio_pf, 4),
                'karakter_rusak': n_rusak,
                'rasio_karakter_rusak': round(rasio_rusak, 4),
                'kata_korup_tounicode': 0,
                'rasio_kata_korup': 0.0,
                'rasio_simbol_sampah': round(rasio_simbol, 4),
                'skor_terbalik': 0.0,
                'ta_marbutah_awal': 0,
                'kata_normal': 0,
                'kata_terbalik': 0,
                'ligatur_terbalik': 0,
            },
        }

    # 1. Cek Presentation Forms (U+FB50–U+FDFF / U+FE70–U+FEFF)
    if rasio_pf >= 0.05 or n_pf >= 10:
        masalah.append('presentation_forms')
        penjelasan.append(f'Mengandung Arabic Presentation Forms ({n_pf} karakter, {rasio_pf:.0%})')
        skor -= min(55.0, rasio_pf * 65.0 + 25.0)

    # Normalisasi sementara hanya untuk analisis arah & pola kata (tanpa membuang laporan PF)
    teks_norm = ''.join(
        unicodedata.normalize('NFKC', c) if _is_presentation_form(c) else c
        for c in teks
    )
    teks_polos = arab.tanpa_harakat(teks_norm)

    # 2. Cek ToUnicode rusak pada kata Arab (angka/tanwin/tanda korup terjepit di dalam kata)
    token_mentah = teks_norm.split()
    token_arab_mentah = [tok for tok in token_mentah if _HURUF_ARAB_RE.search(tok)]
    kata_korup = 0
    for tok in token_arab_mentah:
        if (
            _ANGKA_DI_TENGAH_ARAB.search(tok)
            or arab.kata_tanwin_tengah(tok)
            or _HARAKAT_KORUP.search(tok)
        ):
            kata_korup += 1
    rasio_korup = kata_korup / max(1, len(token_arab_mentah))
    if rasio_rusak >= 0.01 or (n_rusak >= 5 and rasio_rusak >= 0.005) or rasio_korup >= 0.08 or rasio_simbol >= 0.30:
        masalah.append('tounicode_rusak')
        sebab = []
        if n_rusak:
            sebab.append(f'{n_rusak} karakter rusak/PUA')
        if kata_korup:
            sebab.append(f'{kata_korup}/{len(token_arab_mentah)} kata Arab korup ({rasio_korup:.0%})')
        if rasio_simbol >= 0.30:
            sebab.append(f'simbol {rasio_simbol:.0%}')
        penjelasan.append('ToUnicode rusak: ' + ', '.join(sebab))
        skor -= min(75.0, max(rasio_rusak * 220.0, rasio_korup * 130.0, rasio_simbol * 90.0) + 30.0)

    # 3. Cek urutan terbalik (huruf terbalik & urutan kata terbalik)
    kata_arab = _KATA_ARAB_RE.findall(teks_polos)
    ta_awal = sum(1 for k in kata_arab if len(k) >= 2 and k[0] in ('ة', 'ى'))
    ta_akhir = sum(1 for k in kata_arab if len(k) >= 2 and k[-1] in ('ة', 'ى'))
    ta_total = ta_awal + ta_akhir

    awal_al = sum(1 for k in kata_arab if len(k) >= 4 and k.startswith('ال'))
    akhir_la = sum(
        1 for k in kata_arab
        if len(k) >= 4 and k.endswith('لا') and k not in _AKHIR_LA_WAJAR
    )

    n_norm = sum(1 for k in kata_arab if k in _KATA_NORMAL)
    n_balik = sum(1 for k in kata_arab if k in _KATA_TERBALIK)

    teks_spasi = ' '.join(kata_arab)
    n_frasa_balik = sum(teks_spasi.count(fr) for fr in _FRASA_TERBALIK)

    sinyal = 0.0
    if ta_awal >= 2 and ta_awal / max(1, ta_total) >= 0.35:
        sinyal += 0.65 if ta_awal / max(1, ta_total) >= 0.65 else 0.45
    if awal_al + akhir_la >= 4 and akhir_la > awal_al and akhir_la / (awal_al + akhir_la) >= 0.60:
        sinyal += 0.40
    if n_balik >= 3 and n_balik > n_norm:
        sinyal += 0.65 if n_balik >= 2 * max(1, n_norm) else 0.45
    if n_frasa_balik >= 2 or (n_frasa_balik >= 1 and len(kata_arab) <= 15):
        sinyal += 0.55

    skor_terbalik = min(1.0, sinyal)
    if skor_terbalik >= 0.40:
        masalah.append('terbalik')
        rinci = []
        if ta_awal >= 2:
            rinci.append(f'ة/ى di awal kata {ta_awal}×')
        if n_balik > n_norm and n_balik >= 3:
            rinci.append(f'kata terbalik {n_balik} vs normal {n_norm}')
        if akhir_la > awal_al and awal_al + akhir_la >= 4:
            rinci.append(f'akhiran ـلا {akhir_la}× vs awalan الـ {awal_al}×')
        if n_frasa_balik:
            rinci.append(f'urutan kata terbalik {n_frasa_balik}×')
        penjelasan.append('Urutan teks Arab terbalik: ' + ', '.join(rinci))
        skor -= min(70.0, skor_terbalik * 65.0 + 25.0)

    # 4. Cek ligatur PDF terbalik (األدلة، احلديث، اإلسالمية، هؤالء)
    n_lig = len(_LIGATUR_TERBALIK.findall(teks_polos))
    if n_lig >= 2 and (n_lig >= 3 or n_lig / max(1, len(kata_arab)) >= 0.015):
        masalah.append('ligatur_terbalik')
        penjelasan.append(f'Ligatur Arab terbalik di lapisan teks ({n_lig}×, mis. األ/احل/اإل)')
        skor -= min(45.0, n_lig * 4.0 + 20.0)

    skor = max(0.0, min(100.0, skor))
    if not masalah and skor >= 75.0:
        status = 'sehat'
        penjelasan.append('Lapisan teks Arab digital sehat')
    elif len(masalah) == 1:
        status = 'terbalik' if masalah[0] == 'ligatur_terbalik' else masalah[0]
    else:
        status = 'rusak'

    return {
        'status': status,
        'skor': round(skor, 1),
        'masalah': masalah,
        'penjelasan': penjelasan,
        'rincian': {
            'panjang': n_nonspasi,
            'huruf_arab': n_arab_dasar,
            'presentation_forms': n_pf,
            'rasio_presentation_forms': round(rasio_pf, 4),
            'karakter_rusak': n_rusak,
            'rasio_karakter_rusak': round(rasio_rusak, 4),
            'kata_korup_tounicode': kata_korup,
            'rasio_kata_korup': round(rasio_korup, 4),
            'rasio_simbol_sampah': round(rasio_simbol, 4),
            'skor_terbalik': round(skor_terbalik, 3),
            'ta_marbutah_awal': ta_awal,
            'kata_normal': n_norm,
            'kata_terbalik': n_balik,
            'ligatur_terbalik': n_lig,
        },
    }


def _aman_ekstrak_langsung(doc, hal, imgs):
    """True bila satu gambar tertanam mewakili seluruh halaman secara eksak tanpa crop/layer."""
    if len(imgs) != 1:
        return False
    xref, smask, w, h, bpc, cs, _, _, flt, _ = imgs[0]
    if smask or bpc == 1 or flt in ('CCITTFaxDecode', 'JBIG2Decode'):
        return False
    if abs(hal.cropbox.width - hal.mediabox.width) > 2 or abs(hal.cropbox.height - hal.mediabox.height) > 2:
        return False
    kotak = hal.get_image_rects(xref)
    if not kotak or abs(kotak[0].get_area()) < 0.85 * abs(hal.rect.get_area()):
        return False
    if len(hal.get_text('text').strip()) > 20:
        return False
    return True


def jumlah_halaman(jalur):
    """Jumlah halaman berkas PDF."""
    import pymupdf
    with pymupdf.open(jalur) as doc:
        return len(doc)


def ekstrak_teks(jalur, pilih=None):
    """Ambil teks lapisan digital per halaman → [(nomor_halaman, teks), ...]."""
    import pymupdf
    hasil = []
    with pymupdf.open(jalur) as doc:
        for i, hal in enumerate(doc, 1):
            if pilih and i not in pilih:
                continue
            hasil.append((i, hal.get_text('text')))
    return hasil


def baris_teks_pdf(jalur, pilih=None):
    """Baris lapisan teks digital per halaman → `(nomor_halaman, info, baris_list)`.

    `info` = {'lebar_pt', 'tinggi_pt', 'status', 'skor'} (`status`/`skor` dari `analisis_lapisan_teks`).
    `baris_list` = [{'teks', 'bbox': [kiri, atas, kanan, bawah] pecahan 0..1 halaman tampil, 'rtl'}] dalam
    urutan ekstraksi. Teks hanya dirapikan (`arab.rapikan`: bentuk presentasi → huruf dasar), tidak
    dibetulkan. Dipakai `epub-fxl` untuk PDF digital (Kontrak EPUB FXL v1)."""
    import pymupdf
    with pymupdf.open(jalur) as doc:
        for i, hal in enumerate(doc, 1):
            if pilih and i not in pilih:
                continue
            r = hal.rect
            lebar, tinggi = float(r.width), float(r.height)
            analisis = analisis_lapisan_teks(hal.get_text('text'))
            baris = []
            if lebar > 0 and tinggi > 0:
                putar = hal.rotation_matrix          # koordinat ekstraksi = halaman tak-diputar
                for blok in hal.get_text('dict').get('blocks', []):
                    if blok.get('type') != 0:
                        continue
                    for ln in blok.get('lines', []):
                        teks = ' '.join(arab.rapikan(''.join(sp.get('text', '') for sp in ln.get('spans', []))).split())
                        if not teks:
                            continue
                        k = (pymupdf.Rect(ln['bbox']) * putar).normalize()
                        kotak = [
                            round(min(1.0, max(0.0, (k.x0 - r.x0) / lebar)), 5),
                            round(min(1.0, max(0.0, (k.y0 - r.y0) / tinggi)), 5),
                            round(min(1.0, max(0.0, (k.x1 - r.x0) / lebar)), 5),
                            round(min(1.0, max(0.0, (k.y1 - r.y0) / tinggi)), 5),
                        ]
                        if kotak[0] >= kotak[2] or kotak[1] >= kotak[3]:     # gepeng setelah dibulatkan
                            continue
                        baris.append({
                            'teks': teks,
                            'bbox': kotak,
                            'rtl': bool(_HURUF_ARAB_RE.search(teks)),
                        })
            info = {
                'lebar_pt': round(lebar, 2),
                'tinggi_pt': round(tinggi, 2),
                'status': analisis['status'],
                'skor': analisis['skor'],
            }
            yield i, info, baris


def baca_halaman_citra(jalur, pilih=None, dpi=300, dengan_info=False):
    """Hasilkan (nomor_halaman, citra) atau (nomor_halaman, citra, info) bila `dengan_info=True`.
    Gambar tertanam dipakai langsung hanya bila 1 gambar utuh tanpa cropbox/smask/1-bit;
    selebihnya dirender pada `dpi` agar 100% sesuai tampilan PDF."""
    import pymupdf
    nama_berkas = os.path.basename(jalur)
    with pymupdf.open(jalur) as doc:
        total = len(doc)
        for i, hal in enumerate(doc, 1):
            if pilih and i not in pilih:
                continue
            im = None
            metode = 'render'
            imgs = hal.get_images(full=True)
            if _aman_ekstrak_langsung(doc, hal, imgs):
                xref = imgs[0][0]
                try:
                    im = Image.open(io.BytesIO(doc.extract_image(xref)['image']))
                    im.load()
                    if hal.rotation:
                        im = im.rotate(-hal.rotation, expand=True)
                    metode = 'ekstrak'
                except Exception:
                    im = None
            if im is None:
                pix = hal.get_pixmap(dpi=dpi)
                im = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
            im = im.convert('RGB')
            if dengan_info:
                r = hal.rect
                info = {
                    'berkas': nama_berkas,
                    'halaman_pdf': i,
                    'total_halaman': total,
                    'belahan': None,
                    'lebar_pt': round(float(r.width), 2),
                    'tinggi_pt': round(float(r.height), 2),
                    'rotasi': int(hal.rotation),
                    'metode': metode,
                }
                yield i, im, info
            else:
                yield i, im


def ekstrak_sampel(jalur, sampel=12):
    """Ambil metadata & lapisan teks sampel halaman PDF secara merata untuk analisis cepat."""
    import pymupdf
    with pymupdf.open(jalur) as doc:
        n = len(doc)
        if n == 0:
            return {'berkas': os.path.basename(jalur), 'halaman': 0, 'sampel': []}
        langkah = max(1, n // max(1, sampel))
        indeks = list(range(0, n, langkah))[:sampel]
        daftar = []
        for idx in indeks:
            hal = doc[idx]
            r = hal.rect
            pakai_crop = (
                abs(hal.cropbox.width - hal.mediabox.width) > 2
                or abs(hal.cropbox.height - hal.mediabox.height) > 2
            )
            pix = hal.get_pixmap(dpi=72)
            im_sampel = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
            daftar.append({
                'halaman': idx + 1,
                'lebar_pt': float(r.width),
                'tinggi_pt': float(r.height),
                'teks': hal.get_text('text'),
                'pakai_cropbox': pakai_crop,
                'jumlah_gambar': len(hal.get_images(full=True)),
                'citra': im_sampel,
            })
        return {
            'berkas': os.path.basename(jalur),
            'halaman': n,
            'sampel': daftar,
        }


def _urai_warna_hex(warna):
    if not warna:
        return None
    s = str(warna).strip().lower()
    if s in _WARNA_AYAT_HEX:
        return _WARNA_AYAT_HEX[s]
    if s.startswith('#') and len(s) == 7 and all(c in '0123456789abcdef' for c in s[1:]):
        return s
    return None


def _format_teks_html(teks, warna_ayat_hex=None, tandai_ragu=True):
    if not teks:
        return ''
    bagian = []
    for seg in _TOKEN_SEGMEN_HTML.split(str(teks)):
        if not seg:
            continue
        isi = html_mod.escape(seg).replace('\n', '<br/>')
        if tandai_ragu and seg.startswith('⟦') and seg.endswith('⟧'):
            bagian.append(f'<span class="ragu">{isi}</span>')
        elif warna_ayat_hex and seg.startswith('﴿') and seg.endswith('﴾'):
            bagian.append(f'<span class="ayat" style="color:{warna_ayat_hex};">{isi}</span>')
        else:
            bagian.append(isi)
    return ''.join(bagian)


def _attr_arah(teks):
    """Atribut `dir="ltr"` untuk blok berhuruf Latin mayoritas (terjemahan kitab dwibahasa) agar
    tanda baca akhir tidak melompat ke kiri; blok Arab tetap mewarisi `dir="rtl"` halaman."""
    return ' dir="ltr"' if arab.arah_teks(teks) == 'ltr' else ''


def _dimensi_halaman_pt(d, ukuran_kertas='B5'):
    sumber = d.get('sumber') or {}
    if sumber.get('lebar_pt') and sumber.get('tinggi_pt'):
        w = max(200.0, min(1440.0, float(sumber['lebar_pt'])))
        h = max(250.0, min(1584.0, float(sumber['tinggi_pt'])))
        return w, h
    return UKURAN_KERTAS_PT.get(str(ukuran_kertas or 'B5').upper(), UKURAN_KERTAS_PT['B5'])


def _teks_panjang_halaman(d):
    total = 0
    for b in d.get('blok') or []:
        total += len(b.get('teks', '') or '') + len(b.get('shadr', '') or '') + len(b.get('ajuz', '') or '')
        for row in b.get('baris_tabel') or []:
            total += sum(len(str(c or '')) for c in row)
    for m in d.get('matan') or []:
        total += len(str(m or ''))
    total += sum(len(str(x or '')) for x in (d.get('hamisy') or []))
    total += sum(
        len(str(x.get('teks', '') if isinstance(x, dict) else (x or '')))
        for x in (d.get('tepi') or [])
    )
    return total


def _taksir_font_pdf(d, lebar_pt, ukuran_dasar=None):
    if ukuran_dasar is not None:
        return float(ukuran_dasar)
    if lebar_pt < 380:
        dasar = 11.5
    elif lebar_pt < 520:
        dasar = 13.0
    else:
        dasar = 14.5
    panjang = _teks_panjang_halaman(d)
    if panjang > 2400:
        dasar -= 1.5
    elif panjang > 1700:
        dasar -= 0.75
    return max(9.5, dasar)


def _blok_halaman_efektif(d):
    if d.get('blok'):
        return d['blok']
    hasil = []
    for raw in d.get('matan') or []:
        t = str(raw or '').strip()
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
        elif '***' in t:
            k, _, l = t.partition('***')
            hasil.append({'jenis': 'syair', 'rata': 'tengah', 'shadr': k.strip(), 'ajuz': l.strip()})
        else:
            hasil.append({'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': t})
    return hasil


def _render_tajuk_pdf_html(kepala, nomor, posisi, bagian):
    ada_nomor = bool(nomor) and posisi.startswith(f'{bagian}_')
    teks_kiri = nomor if (ada_nomor and posisi.endswith('_kiri')) else ''
    teks_tengah = ''
    teks_kanan = nomor if (ada_nomor and posisi.endswith('_kanan')) else ''

    if bagian == 'atas':
        if kepala and ada_nomor and posisi == 'atas_tengah':
            teks_tengah = f'{kepala}   —   {nomor}'
        elif kepala:
            teks_tengah = kepala
        elif ada_nomor and posisi == 'atas_tengah':
            teks_tengah = nomor
    elif bagian == 'bawah':
        if ada_nomor and posisi == 'bawah_tengah':
            teks_tengah = f'— {nomor} —'

    if not (teks_kiri or teks_tengah or teks_kanan):
        return ''

    if teks_kiri or teks_kanan:
        # Tabel HTML MuPDF menata sel kiri→kanan, jadi urutan DOM: kiri, tengah, kanan
        return (
            f'<table class="tajuk tajuk-{bagian}"><tr>'
            f'<td style="text-align:left;">{html_mod.escape(teks_kiri)}</td>'
            f'<td style="text-align:center;">{html_mod.escape(teks_tengah)}</td>'
            f'<td style="text-align:right;">{html_mod.escape(teks_kanan)}</td>'
            f'</tr></table>'
        )
    return f'<div class="tajuk tajuk-{bagian}">{html_mod.escape(teks_tengah)}</div>'


def _halaman_ke_html(d, warna_ayat_hex=None, tandai_ragu=True, mode='replika', tampilkan_kosong=True):
    tl = d.get('tata_letak') or {}
    jenis_hlm = tl.get('jenis', 'kitab')
    posisi = tl.get('posisi_nomor', 'atas_tengah' if d.get('halaman') else 'tidak_ada')
    blok = _blok_halaman_efektif(d)
    hamisy = d.get('hamisy') or []
    tepi = d.get('tepi') or []

    bagian = []
    if mode == 'replika':
        atas = _render_tajuk_pdf_html(d.get('kepala', ''), d.get('halaman', ''), posisi, 'atas')
        if atas:
            bagian.append(atas)
    elif d.get('halaman'):
        bagian.append(f'<div class="tajuk tajuk-atas">[ص {html_mod.escape(str(d["halaman"]))}]</div>')

    if not (blok or hamisy or tepi):
        if mode == 'replika' and tampilkan_kosong:
            bagian.append('<p class="kosong">— صفحة فارغة —</p>')
    else:
        i = 0
        while i < len(blok):
            b = blok[i]
            jenis = b.get('jenis', 'paragraf')
            rata = b.get('rata', 'rata_kanan_kiri')
            if jenis_hlm == 'sampul' and rata == 'rata_kanan_kiri':
                rata = 'tengah'
            align = {'tengah': 'center', 'kanan': 'right', 'kiri': 'left'}.get(rata, 'justify')
            lapisan = b.get('lapisan')
            cls_lap = f' lapisan-{lapisan}' if lapisan in ('matan', 'syarah', 'hasyiah') else ''

            if jenis == 'syair':
                baris_syair = []
                while (
                    i < len(blok)
                    and blok[i].get('jenis') == 'syair'
                    and blok[i].get('lapisan') == lapisan
                ):
                    sb = blok[i]
                    shadr = _format_teks_html(sb.get('shadr', ''), warna_ayat_hex, tandai_ragu)
                    ajuz = _format_teks_html(sb.get('ajuz', ''), warna_ayat_hex, tandai_ragu)
                    # Kolom HTML MuPDF kiri→kanan: ajuz di kiri, shadr di kanan
                    baris_syair.append(f'<tr><td>{ajuz}</td><td>{shadr}</td></tr>')
                    i += 1
                bagian.append(f'<table class="syair{cls_lap}">{"".join(baris_syair)}</table>')
                continue
            elif jenis == 'tabel':
                rows = b.get('baris_tabel') or []
                if rows:
                    kol = max(len(r) for r in rows)
                    html_rows = []
                    for r_idx, row in enumerate(rows):
                        padded = [row[c] if c < len(row) else '' for c in range(kol)]
                        tag = 'th' if r_idx == 0 else 'td'
                        sel_html = ''.join(
                            f'<{tag}{_attr_arah(c)}>{_format_teks_html(c, warna_ayat_hex, tandai_ragu)}</{tag}>'
                            for c in reversed(padded)
                        )
                        html_rows.append(f'<tr>{sel_html}</tr>')
                    bagian.append(f'<table class="tabel{cls_lap}">{"".join(html_rows)}</table>')
            elif jenis == 'judul':
                isi = _format_teks_html(b.get('teks', ''), warna_ayat_hex, tandai_ragu)
                bagian.append(
                    f'<h2{_attr_arah(b.get("teks", ""))} class="judul{cls_lap}" style="text-align:{align};">{isi}</h2>'
                )
            elif jenis == 'subjudul':
                isi = _format_teks_html(b.get('teks', ''), warna_ayat_hex, tandai_ragu)
                bagian.append(
                    f'<h3{_attr_arah(b.get("teks", ""))} class="subjudul{cls_lap}" style="text-align:{align};">{isi}</h3>'
                )
            elif jenis == 'kutipan':
                isi = _format_teks_html(b.get('teks', ''), warna_ayat_hex, tandai_ragu)
                bagian.append(
                    f'<p{_attr_arah(b.get("teks", ""))} class="kutipan{cls_lap}" style="text-align:{align};">{isi}</p>'
                )
            elif jenis == 'pemisah':
                bagian.append('<div class="pemisah">──────────</div>')
            else:
                isi = _format_teks_html(b.get('teks', ''), warna_ayat_hex, tandai_ragu)
                bagian.append(
                    f'<p{_attr_arah(b.get("teks", ""))} class="paragraf{cls_lap}" style="text-align:{align};">{isi}</p>'
                )
            i += 1

        if tepi:
            butir_html = []
            for t in tepi:
                teks_t = t.get('teks', '') if isinstance(t, dict) else str(t or '')
                lap_t = t.get('lapisan') if isinstance(t, dict) else None
                cls_t = f' lapisan-{lap_t}' if lap_t in ('matan', 'syarah', 'hasyiah') else ''
                butir_html.append(
                    f'<p{_attr_arah(teks_t)} class="tepi-butir{cls_t}">'
                    f'{_format_teks_html(teks_t, warna_ayat_hex, tandai_ragu)}</p>'
                )
            bagian.append(f'<div class="tepi">{"".join(butir_html)}</div>')

        if hamisy:
            bagian.append('<div class="garis-hamisy"></div>')
            for c in hamisy:
                isi_h = _format_teks_html(c, warna_ayat_hex, tandai_ragu)
                bagian.append(f'<p{_attr_arah(c)} class="hamisy">{isi_h}</p>')

    if mode == 'replika':
        bawah = _render_tajuk_pdf_html('', d.get('halaman', ''), posisi, 'bawah')
        if bawah:
            bagian.append(bawah)

    return f'<div dir="rtl" class="halaman">{"".join(bagian)}</div>'


def _css_pdf(ukuran_font):
    uk_judul = round(ukuran_font + 3.0, 2)
    uk_sub = round(ukuran_font + 1.5, 2)
    uk_hamisy = round(max(8.5, ukuran_font - 2.2), 2)
    uk_tajuk = round(max(8.5, ukuran_font - 2.5), 2)
    uk_hasyiah = round(max(8.5, ukuran_font - 2.0), 2)
    return f"""
body {{ font-size: {ukuran_font}pt; line-height: 1.45; color: #1a1a1a; }}
div.tajuk {{ width: 100%; font-size: {uk_tajuk}pt; color: #666666; text-align: center; }}
div.tajuk-atas {{ margin-bottom: 6pt; }}
div.tajuk-bawah {{ margin-top: 6pt; }}
table.tajuk {{ width: 100%; border-collapse: collapse; font-size: {uk_tajuk}pt; color: #666666; }}
table.tajuk-atas {{ margin-bottom: 6pt; }}
table.tajuk-bawah {{ margin-top: 6pt; }}
table.tajuk td {{ width: 33.3%; padding: 0; }}
h2.judul {{ font-size: {uk_judul}pt; font-weight: bold; margin: 4pt 0 5pt 0; }}
h3.subjudul {{ font-size: {uk_sub}pt; font-weight: bold; margin: 4pt 0 3pt 0; }}
p.paragraf {{ margin: 0 0 4pt 0; }}
p.kutipan {{ margin: 3pt 14pt 4pt 14pt; }}
p.kosong {{ text-align: center; color: #666666; font-style: italic; margin-top: 24pt; }}
div.pemisah {{ text-align: center; color: #666666; font-size: {uk_tajuk}pt; margin: 4pt 0; }}
table.syair {{ width: 100%; border-collapse: collapse; margin: 4pt 0; }}
table.syair td {{ width: 50%; text-align: center; padding: 1.5pt 4pt; }}
table.tabel {{ width: 100%; border-collapse: collapse; margin: 4pt 0; font-size: {round(max(9.0, ukuran_font - 1.0), 2)}pt; }}
table.tabel th, table.tabel td {{ border: 0.6pt solid #999999; padding: 3pt 5pt; text-align: right; }}
table.tabel th {{ text-align: center; font-weight: bold; background-color: #f3f3f3; }}
div.tepi {{ border: 0.6pt solid #cccccc; background-color: #f8f7f2; padding: 4pt 6pt; margin: 4pt 0; font-size: {uk_hamisy}pt; }}
p.tepi-butir {{ margin: 0 0 2pt 0; text-align: justify; }}
div.garis-hamisy {{ width: 38%; margin-left: auto; margin-right: 0; border-bottom: 0.8pt solid #444444; margin-top: 6pt; margin-bottom: 3pt; }}
p.hamisy {{ font-size: {uk_hamisy}pt; line-height: 1.3; margin: 0 0 2pt 0; text-align: justify; }}
span.ragu {{ color: #b45309; font-weight: bold; }}
.lapisan-matan {{ font-weight: bold; }}
.lapisan-hasyiah {{ font-size: {uk_hasyiah}pt; line-height: 1.3; }}
"""


def _margin_halaman_pt(w_pt, h_pt, mode='replika', sisi=None):
    if mode != 'replika':
        pt_cm = 72.0 / 2.54
        return 2.0 * pt_cm, 2.2 * pt_cm, 2.2 * pt_cm, 2.0 * pt_cm
    m_lr = max(28.0, min(56.0, w_pt * 0.085))
    m_tb = max(26.0, min(52.0, h_pt * 0.075))
    if sisi == 'kanan':
        return round(m_lr * 0.80, 2), round(m_lr * 1.20, 2), m_tb, m_tb
    if sisi == 'kiri':
        return round(m_lr * 1.20, 2), round(m_lr * 0.80, 2), m_tb, m_tb
    return m_lr, m_lr, m_tb, m_tb


def _impor_weasyprint():
    """Muat modul `weasyprint` secara aman (mengatasi pencarian dylib Homebrew di macOS)."""
    mod = sys.modules.get('weasyprint')
    if mod is not None and hasattr(mod, 'HTML'):
        _pasang_perbaikan_tounicode()
        return mod

    dlopen_asli = None
    cffi_ffi = None
    if sys.platform == 'darwin':
        try:
            import cffi

            cffi_ffi = cffi.FFI
            dlopen_asli = cffi_ffi.dlopen
            dir_kandidat = [
                d for d in os.environ.get('DYLD_FALLBACK_LIBRARY_PATH', '').split(os.pathsep) if d
            ]
            for d in _DIREKTORI_LIB_MACOS:
                if os.path.isdir(d) and d not in dir_kandidat:
                    dir_kandidat.append(d)

            def _dlopen_macos(self, name, flags=0):
                try:
                    return dlopen_asli(self, name, flags)
                except OSError:
                    if isinstance(name, str) and '/' not in name:
                        for folder in dir_kandidat:
                            kand = os.path.join(folder, name)
                            if os.path.exists(kand):
                                return dlopen_asli(self, kand, flags)
                    raise

            cffi_ffi.dlopen = _dlopen_macos
        except Exception:
            cffi_ffi = None
            dlopen_asli = None

    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            import weasyprint  # type: ignore[import-not-found]
        _pasang_perbaikan_tounicode()
        return weasyprint
    except Exception:
        for k in list(sys.modules):
            if k == 'weasyprint' or k.startswith('weasyprint.'):
                sys.modules.pop(k, None)
        return None
    finally:
        if cffi_ffi is not None and dlopen_asli is not None:
            cffi_ffi.dlopen = dlopen_asli


_HURUF_BLOK_ARAB_RE = re.compile('[؀-ۿݐ-ݿࢠ-ࣿ]')
_CACHE_PETA_GLYPH = {}


def _bentuk_presentasi_diurai(c):
    """True bila `c` bentuk presentasi Arab yang aman diurai NFKC ke huruf dasarnya
    (lambang ﷺ ﷻ ﷲ dan kurung ayat ﴿﴾ dibiarkan, selaras dengan `arab._bentuk_dasar`)."""
    o = ord(c)
    if 0xFDF0 <= o <= 0xFDFF or o in (0xFD3E, 0xFD3F):
        return False
    return 0xFB50 <= o <= 0xFDFF or 0xFE70 <= o <= 0xFEFC


def peta_glyph_ke_teks(isi_font, indeks=0):
    """Peta `glyph_id → teks` yang DIGAMBAR glyph itu, bebas konteks: dari cmap (huruf dasar
    didahulukan atas bentuk presentasi) lalu diturunkan lewat GSUB (substitusi tunggal/alternatif
    = huruf sama; ligatur = gabungan komponen). Dipakai untuk membetulkan ToUnicode WeasyPrint."""
    from fontTools.ttLib import TTFont

    tt = TTFont(io.BytesIO(isi_font), fontNumber=int(indeks or 0), lazy=True)
    gid = {n: i for i, n in enumerate(tt.getGlyphOrder())}
    peta, prioritas = {}, {}
    for cp, nama in (tt.getBestCmap() or {}).items():
        g = gid.get(nama)
        if g is None:
            continue
        c = chr(cp)
        pf = _bentuk_presentasi_diurai(c)
        teks = unicodedata.normalize('NFKC', c) if pf else c
        if g not in peta or int(pf) < prioritas[g]:
            peta[g], prioritas[g] = teks, int(pf)
    if 'GSUB' not in tt:
        return peta
    daftar = getattr(getattr(tt['GSUB'].table, 'LookupList', None), 'Lookup', None) or []
    subtabel = []
    for lk in daftar:
        for st in lk.SubTable:
            if lk.LookupType == 7:
                subtabel.append((st.ExtensionLookupType, st.ExtSubTable))
            else:
                subtabel.append((lk.LookupType, st))
    for _ in range(6):     # ulangi sampai tetap: rantai init → init.alt → ligatur
        berubah = False
        for tipe, st in subtabel:
            if tipe == 1:
                pasangan = getattr(st, 'mapping', {}).items()
            elif tipe == 3:
                pasangan = ((a, b) for a, alt in getattr(st, 'alternates', {}).items() for b in alt)
            elif tipe == 4:
                for awal, ligs in getattr(st, 'ligatures', {}).items():
                    for lig in ligs:
                        komp = [gid.get(k) for k in [awal] + list(lig.Component)]
                        g_lig = gid.get(lig.LigGlyph)
                        if g_lig is not None and g_lig not in peta and all(k in peta for k in komp):
                            peta[g_lig] = ''.join(peta[k] for k in komp)
                            berubah = True
                continue
            else:
                continue
            for a, b in pasangan:
                ga, gb = gid.get(a), gid.get(b)
                if ga in peta and gb is not None and gb not in peta:
                    peta[gb] = peta[ga]
                    berubah = True
        if not berubah:
            break
    return peta


def _koreksi_tounicode_fonts(fonts):
    """WeasyPrint memetakan tiap glyph ke teks KLASTER pada perjumpaan pertamanya: glyph harakat
    bisa terpetakan ke «بِ» dan glyph huruf ke '' atau «لّ» untuk seluruh dokumen (lapisan teks Arab
    berharakat rusak). Glyph yang menggambar huruf/harakat Arab dipetakan ulang ke teks bebas
    konteksnya; kurung tercermin, Latin, dan lambang ﷺ tetap memakai pemetaan WeasyPrint."""
    for font in list(fonts.values()):
        to_unicode = getattr(font, 'to_unicode', None)
        isi = getattr(font, 'file_content', None)
        if not to_unicode or not isi or getattr(font, 'bitmap', False):
            continue
        kunci = getattr(font, 'hash', None) or hash(isi)
        peta = _CACHE_PETA_GLYPH.get(kunci)
        if peta is None:
            try:
                peta = peta_glyph_ke_teks(isi, getattr(font, 'index', 0) or 0)
            except Exception:
                peta = {}
            if len(_CACHE_PETA_GLYPH) >= 32:
                _CACHE_PETA_GLYPH.clear()
            _CACHE_PETA_GLYPH[kunci] = peta
        for g, lama in list(to_unicode.items()):
            baru = peta.get(g)
            if baru and baru != lama and (not lama or _HURUF_BLOK_ARAB_RE.search(baru)):
                to_unicode[g] = baru


def _pasang_perbaikan_tounicode():
    """Bungkus `weasyprint.pdf.build_fonts_dictionary` (sekali, idempoten) agar ToUnicode dikoreksi
    sebelum font ditanam. Gagal apa pun → perilaku WeasyPrint asli tetap berjalan."""
    try:
        import weasyprint.pdf as wp_pdf  # type: ignore[import-not-found]
    except Exception:
        return False
    asli = getattr(wp_pdf, 'build_fonts_dictionary', None)
    if asli is None:
        return False
    if getattr(asli, '_ocr_arab_peta_glyph', False):
        return True

    def build_fonts_dictionary(pdf_obj, fonts, *args, **kwargs):
        with contextlib.suppress(Exception):
            _koreksi_tounicode_fonts(fonts)
        return asli(pdf_obj, fonts, *args, **kwargs)

    build_fonts_dictionary._ocr_arab_peta_glyph = True
    build_fonts_dictionary.__wrapped__ = asli
    wp_pdf.build_fonts_dictionary = build_fonts_dictionary
    return True


def _cari_cli_weasyprint():
    """Temukan biner CLI `weasyprint` (mis. `/opt/homebrew/bin/weasyprint`) bila modul Python tak terpasang."""
    jalur = shutil.which('weasyprint')
    if jalur and os.access(jalur, os.X_OK):
        return jalur
    for kand in _KANDIDAT_CLI_WEASYPRINT:
        if os.path.isfile(kand) and os.access(kand, os.X_OK):
            return kand
    return None


def weasyprint_tersedia():
    """True bila mesin rendering WeasyPrint tersedia (modul Python atau biner CLI)."""
    return _impor_weasyprint() is not None or _cari_cli_weasyprint() is not None


def daftar_bookmark(jalur):
    """Ambil daftar outline/bookmark PDF `[[level, judul, halaman], ...]` melalui PyMuPDF."""
    import pymupdf

    with pymupdf.open(jalur) as doc:
        return doc.get_toc()


def _css_escape_string(teks):
    return (
        str(teks or '')
        .replace('\\', '\\\\')
        .replace('"', '\\"')
        .replace('\r', ' ')
        .replace('\n', ' ')
    )


def _rantai_font_weasyprint(font=None):
    urutan = []
    if font:
        for bagian in str(font).split(','):
            nama = bagian.strip().strip('"').strip("'")
            if nama and nama not in urutan:
                urutan.append(nama)
    for bawaan in FONT_WEASYPRINT_BAWAAN:
        if bawaan not in urutan:
            urutan.append(bawaan)
    return ', '.join(
        f if f.lower() in _FONT_GENERIK_CSS else f'"{_css_escape_string(f)}"'
        for f in urutan
    )


def _format_teks_html_weasyprint(
    teks,
    warna_ayat_hex=None,
    tandai_ragu=True,
    penanda_matan='otomatis',
    kategori='umum',
    lapisan=None,
):
    if not teks:
        return ''
    pakai_inline = (
        penanda_matan != 'tidak'
        and lapisan != 'matan'
        and (kategori != 'umum' or penanda_matan != 'otomatis' or lapisan is not None)
    )
    if not pakai_inline:
        return _format_teks_html(teks, warna_ayat_hex=warna_ayat_hex, tandai_ragu=tandai_ragu)
    warna_matan = warna_ayat_hex or _WARNA_AYAT_HEX['marun']
    bagian = []
    for jenis, seg in sk.pisah_matan_inline(
        str(teks), penanda=penanda_matan, kategori=kategori, lapisan=lapisan,
    ):
        if not seg:
            continue
        if jenis == 'matan':
            isi = _format_teks_html(seg, warna_ayat_hex=warna_matan, tandai_ragu=tandai_ragu)
            bagian.append(f'<span class="matan-inline" style="color:{warna_matan};">{isi}</span>')
        else:
            bagian.append(_format_teks_html(seg, warna_ayat_hex=warna_ayat_hex, tandai_ragu=tandai_ragu))
    return ''.join(bagian)


def _render_tajuk_weasyprint_html(kepala, nomor, posisi, bagian):
    ada_nomor = bool(nomor) and posisi.startswith(f'{bagian}_')
    teks_kiri = nomor if (ada_nomor and posisi.endswith('_kiri')) else ''
    teks_tengah = ''
    teks_kanan = nomor if (ada_nomor and posisi.endswith('_kanan')) else ''

    if bagian == 'atas':
        if kepala and ada_nomor and posisi == 'atas_tengah':
            teks_tengah = f'{kepala} \u00a0\u2014\u00a0 {nomor}'
        elif kepala:
            teks_tengah = kepala
        elif ada_nomor and posisi == 'atas_tengah':
            teks_tengah = nomor
    elif bagian == 'bawah':
        if ada_nomor and posisi == 'bawah_tengah':
            teks_tengah = f'\u2014 {nomor} \u2014'

    if not (teks_kiri or teks_tengah or teks_kanan):
        return ''

    if teks_kiri or teks_kanan:
        # WeasyPrint menghormati `direction: rtl` pada tabel: kolom DOM pertama di kanan
        return (
            f'<table class="tajuk tajuk-{bagian}"><tr>'
            f'<td style="text-align:right;">{html_mod.escape(teks_kanan)}</td>'
            f'<td style="text-align:center;">{html_mod.escape(teks_tengah)}</td>'
            f'<td style="text-align:left;">{html_mod.escape(teks_kiri)}</td>'
            f'</tr></table>'
        )
    return f'<div class="tajuk tajuk-{bagian}">{html_mod.escape(teks_tengah)}</div>'


def _halaman_ke_html_weasyprint(
    d,
    warna_ayat_hex=None,
    tandai_ragu=True,
    mode='replika',
    tampilkan_kosong=True,
    penanda_matan='otomatis',
    kategori='umum',
    toc_items=None,
):
    tl = d.get('tata_letak') or {}
    jenis_hlm = tl.get('jenis', 'kitab')
    posisi = tl.get('posisi_nomor', 'atas_tengah' if d.get('halaman') else 'tidak_ada')
    blok = _blok_halaman_efektif(d)
    hamisy = d.get('hamisy') or []
    tepi = d.get('tepi') or []

    bagian = []
    if mode == 'replika':
        atas = _render_tajuk_weasyprint_html(d.get('kepala', ''), d.get('halaman', ''), posisi, 'atas')
        if atas:
            bagian.append(atas)
    elif d.get('halaman'):
        bagian.append(f'<div class="tajuk tajuk-atas">[ص {html_mod.escape(str(d["halaman"]))}]</div>')

    if not (blok or hamisy or tepi):
        if mode == 'replika' and tampilkan_kosong:
            bagian.append('<p class="kosong">— صفحة فارغة —</p>')
    else:
        i = 0
        while i < len(blok):
            b = blok[i]
            jenis = b.get('jenis', 'paragraf')
            rata = b.get('rata', 'rata_kanan_kiri')
            if jenis_hlm == 'sampul' and rata == 'rata_kanan_kiri':
                rata = 'tengah'
            align = {'tengah': 'center', 'kanan': 'right', 'kiri': 'left'}.get(rata, 'justify')
            lapisan = b.get('lapisan')
            cls_lap = f' lapisan-{lapisan}' if lapisan in ('matan', 'syarah', 'hasyiah') else ''

            if jenis == 'syair':
                baris_syair = []
                while (
                    i < len(blok)
                    and blok[i].get('jenis') == 'syair'
                    and blok[i].get('lapisan') == lapisan
                ):
                    sb = blok[i]
                    shadr = _format_teks_html_weasyprint(
                        sb.get('shadr', ''), warna_ayat_hex, tandai_ragu, penanda_matan, kategori, lapisan,
                    )
                    ajuz = _format_teks_html_weasyprint(
                        sb.get('ajuz', ''), warna_ayat_hex, tandai_ragu, penanda_matan, kategori, lapisan,
                    )
                    # WeasyPrint RTL: shadr di kolom pertama (kanan), ajuz di kolom kedua (kiri)
                    baris_syair.append(f'<tr><td class="shadr">{shadr}</td><td class="ajuz">{ajuz}</td></tr>')
                    i += 1
                bagian.append(f'<table class="syair{cls_lap}">{"".join(baris_syair)}</table>')
                continue
            elif jenis == 'tabel':
                rows = b.get('baris_tabel') or []
                if rows:
                    kol = max(len(r) for r in rows)
                    html_rows = []
                    for r_idx, row in enumerate(rows):
                        padded = [row[c] if c < len(row) else '' for c in range(kol)]
                        tag = 'th' if r_idx == 0 else 'td'
                        sel_html = ''.join(
                            f'<{tag}{_attr_arah(c)}>'
                            f'{_format_teks_html_weasyprint(c, warna_ayat_hex, tandai_ragu, penanda_matan, kategori, lapisan)}'
                            f'</{tag}>'
                            for c in padded
                        )
                        html_rows.append(f'<tr>{sel_html}</tr>')
                    bagian.append(f'<table class="tabel{cls_lap}">{"".join(html_rows)}</table>')
            elif jenis in ('judul', 'subjudul'):
                teks_mentah = b.get('teks', '')
                isi = _format_teks_html_weasyprint(
                    teks_mentah, warna_ayat_hex, tandai_ragu, penanda_matan, kategori, lapisan,
                )
                id_attr = ''
                if toc_items is not None and str(teks_mentah).strip():
                    anchor = f'toc-{len(toc_items) + 1}'
                    toc_items.append((1 if jenis == 'judul' else 2, str(teks_mentah).strip(), anchor))
                    id_attr = f' id="{anchor}"'
                tag = 'h2' if jenis == 'judul' else 'h3'
                bagian.append(
                    f'<{tag}{id_attr}{_attr_arah(teks_mentah)} class="{jenis}{cls_lap}" '
                    f'style="text-align:{align};">{isi}</{tag}>'
                )
            elif jenis == 'kutipan':
                isi = _format_teks_html_weasyprint(
                    b.get('teks', ''), warna_ayat_hex, tandai_ragu, penanda_matan, kategori, lapisan,
                )
                bagian.append(
                    f'<p{_attr_arah(b.get("teks", ""))} class="kutipan{cls_lap}" style="text-align:{align};">{isi}</p>'
                )
            elif jenis == 'pemisah':
                bagian.append('<div class="pemisah">──────────</div>')
            else:
                isi = _format_teks_html_weasyprint(
                    b.get('teks', ''), warna_ayat_hex, tandai_ragu, penanda_matan, kategori, lapisan,
                )
                bagian.append(
                    f'<p{_attr_arah(b.get("teks", ""))} class="paragraf{cls_lap}" style="text-align:{align};">{isi}</p>'
                )
            i += 1

        if tepi:
            butir_html = []
            for t in tepi:
                teks_t = t.get('teks', '') if isinstance(t, dict) else str(t or '')
                lap_t = t.get('lapisan') if isinstance(t, dict) else None
                cls_t = f' lapisan-{lap_t}' if lap_t in ('matan', 'syarah', 'hasyiah') else ''
                isi_t = _format_teks_html_weasyprint(
                    teks_t, warna_ayat_hex, tandai_ragu, penanda_matan, kategori, lap_t,
                )
                butir_html.append(f'<p{_attr_arah(teks_t)} class="tepi-butir{cls_t}">{isi_t}</p>')
            bagian.append(f'<div class="tepi">{"".join(butir_html)}</div>')

        if hamisy:
            bagian.append('<div class="garis-hamisy"></div>')
            for c in hamisy:
                isi_h = _format_teks_html_weasyprint(
                    c, warna_ayat_hex, tandai_ragu, penanda_matan, kategori, None,
                )
                bagian.append(f'<p{_attr_arah(c)} class="hamisy">{isi_h}</p>')

    if mode == 'replika':
        bawah = _render_tajuk_weasyprint_html('', d.get('halaman', ''), posisi, 'bawah')
        if bawah:
            bagian.append(bawah)

    return f'<div dir="rtl" class="halaman">{"".join(bagian)}</div>'


def _perbaiki_tounicode_weasyprint(_doc, pdf_obj):
    """Ganti entri CMap kosong `<XXXX> <>` menjadi `<XXXX> <feff>` agar PyMuPDF/viewer
    tidak menerjemahkan glyph ID mentah klaster Arab (mis. 0x0061) menjadi ASCII `'a'`."""
    for obj in getattr(pdf_obj, 'objects', ()) or ():
        stream = getattr(obj, 'stream', None)
        if isinstance(stream, list) and any(isinstance(x, bytes) and b'beginbfchar' in x for x in stream):
            stream[:] = [
                (_BFCHAR_KOSONG_RE.sub(rb'\1 <feff>', x) if isinstance(x, bytes) else x)
                for x in stream
            ]


def _render_html_weasyprint(html_str, jalur_keluar):
    """Render string HTML/CSS menjadi PDF melalui WeasyPrint (in-process atau CLI fallback)."""
    wp = _impor_weasyprint()
    if wp is not None:
        opts = {}
        # pdf_tags=True menghasilkan ToUnicode yang sehat pada font Arab berharakat (mis. Amiri)
        if 'pdf_tags' in getattr(wp, 'DEFAULT_OPTIONS', {}):
            opts['pdf_tags'] = True
        wp.HTML(string=html_str).write_pdf(
            jalur_keluar, finisher=_perbaiki_tounicode_weasyprint, **opts,
        )
        return jalur_keluar

    cli_bin = _cari_cli_weasyprint()
    if not cli_bin:
        raise RuntimeError(
            'WeasyPrint tidak tersedia. Pasang dengan `pip install "ocr-arab[weasyprint]"` '
            'atau `brew install weasyprint`.'
        )

    env = os.environ.copy()
    if sys.platform == 'darwin':
        lib_lama = [p for p in env.get('DYLD_FALLBACK_LIBRARY_PATH', '').split(os.pathsep) if p]
        for d in _DIREKTORI_LIB_MACOS:
            if os.path.isdir(d) and d not in lib_lama:
                lib_lama.append(d)
        if lib_lama:
            env['DYLD_FALLBACK_LIBRARY_PATH'] = os.pathsep.join(lib_lama)

    with tempfile.TemporaryDirectory(prefix='ocr-arab-wp-') as tmp_dir:
        tmp_html = os.path.join(tmp_dir, 'dokumen.html')
        with open(tmp_html, 'w', encoding='utf-8') as f:
            f.write(html_str)
        res = subprocess.run(
            [cli_bin, '--pdf-tags', tmp_html, jalur_keluar],
            capture_output=True,
            text=True,
            env=env,
        )
        if res.returncode != 0 and '--pdf-tags' in (res.stderr or ''):
            res = subprocess.run(
                [cli_bin, tmp_html, jalur_keluar],
                capture_output=True,
                text=True,
                env=env,
            )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or '').strip()
            raise RuntimeError(f'WeasyPrint gagal merender PDF: {err}')
    return jalur_keluar


def _bangun_pdf_weasyprint(
    halaman_list,
    jalur_keluar,
    mode='replika',
    ukuran_kertas='B5',
    ukuran_dasar=None,
    warna_ayat=None,
    tandai_ragu=True,
    tampilkan_kosong=True,
    font=None,
    sampul=False,
    daftar_isi=False,
    judul_kitab=None,
    pengarang=None,
    penanda_matan='otomatis',
    kategori='umum',
):
    """Bangun berkas PDF Arab RTL berkualitas penerbitan melalui WeasyPrint."""
    warna_hex = _urai_warna_hex(warna_ayat)
    rantai_font = _rantai_font_weasyprint(font)
    uk_kode = str(ukuran_kertas or 'B5').upper()
    w_std, h_std = UKURAN_KERTAS_PT.get(uk_kode, UKURAN_KERTAS_PT['B5'])

    if not halaman_list:
        html_kosong = (
            '<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8">'
            f'<style>@page {{ size: {w_std:.2f}pt {h_std:.2f}pt; margin: 36pt; }}'
            f'body {{ direction: rtl; font-family: {rantai_font}; }}</style>'
            '</head><body></body></html>'
        )
        return _render_html_weasyprint(html_kosong, jalur_keluar)

    uk_dasar = float(ukuran_dasar) if ukuran_dasar is not None else 13.5
    css_dasar = _css_pdf(uk_dasar)
    css_tambahan = f"""
body {{ font-family: {rantai_font}; direction: rtl; line-height: 1.5; }}
h1, h2, h3 {{ font-weight: bold; break-after: avoid; }}
h1 {{ bookmark-level: 1; }}
h2.judul {{ bookmark-level: 2; }}
h3.subjudul {{ bookmark-level: 3; }}
div.garis-hamisy {{ width: 38%; margin-right: 0; margin-left: 0; border-bottom: none; border-top: 0.8pt solid #444444; margin-top: 6pt; margin-bottom: 3pt; }}
table.syair, div.tepi, table.tabel {{ break-inside: avoid; }}
table.syair td.shadr {{ text-align: left; padding-left: 10pt; }}
table.syair td.ajuz {{ text-align: right; padding-right: 10pt; }}
span.matan-inline {{ font-weight: bold; }}
"""

    if mode == 'mengalir':
        m_kiri, m_kanan, m_atas, m_bawah = _margin_halaman_pt(w_std, h_std, mode='mengalir')
        header_teks = (judul_kitab or '').strip()
        if not header_teks:
            header_teks = next((str(d.get('kepala', '')).strip() for d in halaman_list if str(d.get('kepala', '')).strip()), '')
        page_css = f"""
@page {{
  size: {w_std:.2f}pt {h_std:.2f}pt;
  margin: {m_atas:.2f}pt {m_kanan:.2f}pt {m_bawah:.2f}pt {m_kiri:.2f}pt;
  @top-center {{
    content: "{_css_escape_string(header_teks)}";
    font-family: {rantai_font};
    font-size: 9pt;
    color: #666666;
  }}
  @bottom-center {{
    content: "— " counter(page) " —";
    font-family: {rantai_font};
    font-size: 9pt;
    color: #555555;
  }}
}}
@page sampul {{
  size: {w_std:.2f}pt {h_std:.2f}pt;
  margin: {m_atas:.2f}pt {m_kanan:.2f}pt {m_bawah:.2f}pt {m_kiri:.2f}pt;
  @top-center {{ content: none; }}
  @bottom-center {{ content: none; }}
}}
@page daftar_isi {{
  size: {w_std:.2f}pt {h_std:.2f}pt;
  margin: {m_atas:.2f}pt {m_kanan:.2f}pt {m_bawah:.2f}pt {m_kiri:.2f}pt;
  @top-center {{ content: none; }}
  @bottom-center {{
    content: "— " counter(page) " —";
    font-family: {rantai_font};
    font-size: 9pt;
    color: #555555;
  }}
}}
section.sampul {{ page: sampul; break-after: page; text-align: center; padding-top: 85pt; }}
div.sampul-bingkai {{ border: 1.5pt double #145a32; padding: 36pt 22pt; margin: 0 10pt; background-color: #fbfaf6; }}
div.sampul-ornamen, div.sampul-ornamen-bawah {{ color: #b45309; font-size: 13pt; }}
h1.judul-sampul {{ font-size: {round(uk_dasar + 8.5, 2)}pt; color: #145a32; margin: 20pt 0 10pt 0; bookmark-level: 1; }}
p.pengarang-sampul {{ font-size: {round(uk_dasar + 1.5, 2)}pt; color: #333333; margin: 0 0 18pt 0; }}
section.daftar-isi {{ page: daftar_isi; break-after: page; }}
h1.judul-daftar-isi {{ text-align: center; font-size: {round(uk_dasar + 4.0, 2)}pt; color: #145a32; border-bottom: 1pt solid #b45309; padding-bottom: 6pt; margin-bottom: 12pt; bookmark-level: 1; }}
ul.toc-list {{ list-style: none; padding: 0; margin: 0; }}
ul.toc-list li {{ margin: 4pt 0; border-bottom: 0.4pt dotted #cccccc; padding-bottom: 2pt; }}
ul.toc-list li.toc-lvl-2 {{ padding-right: 16pt; font-size: {round(max(9.5, uk_dasar - 1.0), 2)}pt; }}
ul.toc-list a {{ text-decoration: none; color: #1a1a1a; display: flex; justify-content: space-between; }}
ul.toc-list a::after {{ content: target-counter(attr(href), page); color: #555555; margin-right: 8pt; }}
p.toc-kosong {{ text-align: center; color: #666666; font-style: italic; }}
"""
        toc_items = []
        isi_badan = ''.join(
            _halaman_ke_html_weasyprint(
                d,
                warna_ayat_hex=warna_hex,
                tandai_ragu=tandai_ragu,
                mode='mengalir',
                tampilkan_kosong=False,
                penanda_matan=penanda_matan,
                kategori=kategori,
                toc_items=toc_items,
            )
            for d in halaman_list
        )
        bagian_awal = []
        if sampul:
            judul_sampul = (judul_kitab or '').strip()
            if not judul_sampul:
                judul_sampul = header_teks or (toc_items[0][1] if toc_items else 'كتاب عربي')
            pengarang_html = (
                f'<p class="pengarang-sampul">{html_mod.escape(str(pengarang).strip())}</p>'
                if pengarang and str(pengarang).strip()
                else ''
            )
            bagian_awal.append(
                '<section class="sampul"><div class="sampul-bingkai">'
                '<div class="sampul-ornamen">۞ ═══ ۞</div>'
                f'<h1 class="judul-sampul">{html_mod.escape(judul_sampul)}</h1>'
                f'{pengarang_html}'
                '<div class="sampul-ornamen-bawah">۞ ═══ ۞</div>'
                '</div></section>'
            )
        if daftar_isi:
            if toc_items:
                butir_toc = ''.join(
                    f'<li class="toc-lvl-{lvl}"><a href="#{anchor}">'
                    f'<span class="toc-judul">{html_mod.escape(teks_j)}</span></a></li>'
                    for lvl, teks_j, anchor in toc_items
                )
                isi_toc = f'<ul class="toc-list">{butir_toc}</ul>'
            else:
                isi_toc = '<p class="toc-kosong">— لا توجد عناوين —</p>'
            bagian_awal.append(
                '<section class="daftar-isi">'
                '<h1 class="judul-daftar-isi">فهرس المحتويات</h1>'
                f'{isi_toc}</section>'
            )
        html_lengkap = (
            '<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8">'
            f'<style>{css_dasar}{css_tambahan}{page_css}</style></head>'
            f'<body>{"".join(bagian_awal)}<main class="konten-mengalir">{isi_badan}</main></body></html>'
        )
        return _render_html_weasyprint(html_lengkap, jalur_keluar)

    # mode == 'replika': 1 halaman sumber = 1 halaman PDF sesuai dimensi & margin cermin
    aturan_page = []
    seksi_halaman = []
    for idx, d in enumerate(halaman_list, 1):
        w_pt, h_pt = _dimensi_halaman_pt(d, ukuran_kertas)
        sisi = (d.get('sumber') or {}).get('sisi')
        m_kiri, m_kanan, m_atas, m_bawah = _margin_halaman_pt(w_pt, h_pt, mode='replika', sisi=sisi)
        uk = _taksir_font_pdf(d, w_pt, ukuran_dasar=ukuran_dasar)
        aturan_page.append(
            f'@page hal_{idx} {{ size: {w_pt:.2f}pt {h_pt:.2f}pt; '
            f'margin: {m_atas:.2f}pt {m_kanan:.2f}pt {m_bawah:.2f}pt {m_kiri:.2f}pt; }}'
        )
        isi_hal = _halaman_ke_html_weasyprint(
            d,
            warna_ayat_hex=warna_hex,
            tandai_ragu=tandai_ragu,
            mode='replika',
            tampilkan_kosong=tampilkan_kosong,
            penanda_matan=penanda_matan,
            kategori=kategori,
        )
        seksi_halaman.append(
            f'<section class="halaman-replika" style="page: hal_{idx}; font-size: {uk}pt;">{isi_hal}</section>'
        )

    css_replika = css_dasar + css_tambahan + '\n'.join(aturan_page)
    html_lengkap = (
        '<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8">'
        f'<style>{css_replika}</style></head>'
        f'<body>{"".join(seksi_halaman)}</body></html>'
    )
    return _render_html_weasyprint(html_lengkap, jalur_keluar)


def _bangun_pdf_pymupdf(
    halaman_list,
    jalur_keluar,
    mode='replika',
    ukuran_kertas='B5',
    ukuran_dasar=None,
    warna_ayat=None,
    tandai_ragu=True,
    tampilkan_kosong=True,
):
    """Bangun berkas `.pdf` Arab RTL melalui PyMuPDF Story/insert_htmlbox."""
    import pymupdf

    warna_hex = _urai_warna_hex(warna_ayat)
    doc = pymupdf.open()
    if not halaman_list:
        w_pt, h_pt = UKURAN_KERTAS_PT.get(str(ukuran_kertas or 'B5').upper(), UKURAN_KERTAS_PT['B5'])
        doc.new_page(width=w_pt, height=h_pt)
        doc.save(jalur_keluar)
        doc.close()
        return jalur_keluar

    if mode == 'mengalir':
        w_pt, h_pt = UKURAN_KERTAS_PT.get(str(ukuran_kertas or 'B5').upper(), UKURAN_KERTAS_PT['B5'])
        m_kiri, m_kanan, m_atas, m_bawah = _margin_halaman_pt(w_pt, h_pt, mode='mengalir')
        uk = float(ukuran_dasar) if ukuran_dasar is not None else 13.5
        isi = ''.join(
            _halaman_ke_html(
                d, warna_ayat_hex=warna_hex, tandai_ragu=tandai_ragu,
                mode='mengalir', tampilkan_kosong=False,
            )
            for d in halaman_list
        )
        story = pymupdf.Story(html=isi, user_css=_css_pdf(uk))
        mediabox = pymupdf.Rect(0, 0, w_pt, h_pt)
        where = pymupdf.Rect(m_kiri, m_atas, w_pt - m_kanan, h_pt - m_bawah)
        story_doc = story.write_with_links(lambda rect_num, filled: (mediabox, where, None))
        doc.insert_pdf(story_doc)
        story_doc.close()
    else:
        for d in halaman_list:
            w_pt, h_pt = _dimensi_halaman_pt(d, ukuran_kertas)
            sisi = (d.get('sumber') or {}).get('sisi')
            m_kiri, m_kanan, m_atas, m_bawah = _margin_halaman_pt(w_pt, h_pt, mode='replika', sisi=sisi)
            uk = _taksir_font_pdf(d, w_pt, ukuran_dasar=ukuran_dasar)
            css = _css_pdf(uk)
            html_hal = _halaman_ke_html(
                d, warna_ayat_hex=warna_hex, tandai_ragu=tandai_ragu,
                mode='replika', tampilkan_kosong=tampilkan_kosong,
            )
            page = doc.new_page(width=w_pt, height=h_pt)
            rect = pymupdf.Rect(m_kiri, m_atas, w_pt - m_kanan, h_pt - m_bawah)
            spare, _ = page.insert_htmlbox(rect, html_hal, css=css, scale_low=0.70)
            if spare < 0:
                doc.delete_page(len(doc) - 1)
                story = pymupdf.Story(html=html_hal, user_css=css)
                mediabox = pymupdf.Rect(0, 0, w_pt, h_pt)
                story_doc = story.write_with_links(lambda rect_num, filled, mb=mediabox, r=rect: (mb, r, None))
                doc.insert_pdf(story_doc)
                story_doc.close()

    doc.save(jalur_keluar)
    doc.close()
    return jalur_keluar


def bangun_pdf(
    halaman_list,
    jalur_keluar,
    mode='replika',
    ukuran_kertas='B5',
    ukuran_dasar=None,
    warna_ayat=None,
    tandai_ragu=True,
    tampilkan_kosong=True,
    mesin_pdf='otomatis',
    font=None,
    sampul=False,
    daftar_isi=False,
    judul_kitab=None,
    pengarang=None,
    penanda_matan='otomatis',
    kategori='umum',
):
    """Bangun berkas `.pdf` Arab RTL melalui WeasyPrint atau PyMuPDF.
    Seluruh pemanggilan `pymupdf` dan `weasyprint` tetap terisolasi di modul `pdf.py`."""
    mesin = str(mesin_pdf or 'otomatis').strip().lower()
    if mesin not in MESIN_PDF_SAH:
        raise ValueError(f'mesin_pdf tidak dikenal: {mesin_pdf!r}. Pilihan: {", ".join(MESIN_PDF_SAH)}')

    induk = os.path.dirname(os.path.abspath(jalur_keluar))
    if induk:
        os.makedirs(induk, exist_ok=True)

    pakai_weasyprint = False
    if mesin == 'weasyprint':
        if not weasyprint_tersedia():
            raise RuntimeError(
                'Mesin PDF weasyprint diminta tetapi tidak tersedia. '
                'Pasang dengan `pip install "ocr-arab[weasyprint]"` atau pilih `--mesin-pdf pymupdf`.'
            )
        pakai_weasyprint = True
    elif mesin == 'otomatis':
        pakai_weasyprint = weasyprint_tersedia()

    if pakai_weasyprint:
        return _bangun_pdf_weasyprint(
            halaman_list,
            jalur_keluar,
            mode=mode,
            ukuran_kertas=ukuran_kertas,
            ukuran_dasar=ukuran_dasar,
            warna_ayat=warna_ayat,
            tandai_ragu=tandai_ragu,
            tampilkan_kosong=tampilkan_kosong,
            font=font,
            sampul=sampul,
            daftar_isi=daftar_isi,
            judul_kitab=judul_kitab,
            pengarang=pengarang,
            penanda_matan=penanda_matan,
            kategori=kategori,
        )

    return _bangun_pdf_pymupdf(
        halaman_list,
        jalur_keluar,
        mode=mode,
        ukuran_kertas=ukuran_kertas,
        ukuran_dasar=ukuran_dasar,
        warna_ayat=warna_ayat,
        tandai_ragu=tandai_ragu,
        tampilkan_kosong=tampilkan_kosong,
    )


def render_pdf_ke_png(jalur_pdf, keluar, stem='hasil', dpi=200):
    """Render setiap halaman berkas PDF menjadi citra `.png` dan kembalikan daftar jalurnya."""
    halaman = list(baca_halaman_citra(jalur_pdf, dpi=dpi, dengan_info=True))
    if not halaman:
        return []
    lebar_pad = max(3, len(str(len(halaman))))
    keluar_str = str(keluar)
    if keluar_str.lower().endswith('.png'):
        induk = os.path.dirname(os.path.abspath(keluar_str))
        if induk:
            os.makedirs(induk, exist_ok=True)
        if len(halaman) == 1:
            halaman[0][1].save(keluar_str, 'PNG', optimize=True)
            return [keluar_str]
        dasar = os.path.splitext(keluar_str)[0]
        hasil = []
        for no, im, _ in halaman:
            p = f'{dasar}-p{no:0{lebar_pad}d}.png'
            im.save(p, 'PNG', optimize=True)
            hasil.append(p)
        return hasil

    os.makedirs(keluar_str, exist_ok=True)
    hasil = []
    for no, im, _ in halaman:
        p = os.path.join(keluar_str, f'{stem}-p{no:0{lebar_pad}d}.png')
        im.save(p, 'PNG', optimize=True)
        hasil.append(p)
    return hasil


_KANDIDAT_FONT_ARAB = (
    # Urutan = preferensi bila cakupan glyph sama. Lapisan teks `pdf-cari` tidak terlihat, jadi
    # yang menentukan adalah CAKUPAN (huruf, harakat, angka, DAN tanda baca), bukan rupa glyph.
    '/Library/Fonts/Arial Unicode.ttf',
    '/System/Library/Fonts/Supplemental/Arial Unicode.ttf',
    os.path.expanduser('~/Library/Fonts/Amiri-Regular.ttf'),
    '/Library/Fonts/Amiri-Regular.ttf',
    '/usr/share/fonts/opentype/fonts-hosny-amiri/Amiri-Regular.ttf',
    '/usr/share/fonts/truetype/fonts-hosny-amiri/Amiri-Regular.ttf',
    '/usr/share/fonts/truetype/amiri/Amiri-Regular.ttf',
    os.path.expanduser('~/.local/share/fonts/Amiri-Regular.ttf'),
    '/System/Library/Fonts/GeezaPro.ttc',
    '/System/Library/Fonts/Supplemental/DecoTypeNaskh.ttc',
    '/System/Library/Fonts/Supplemental/Arial.ttf',
    '/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf',
    '/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    'C:/Windows/Fonts/arialuni.ttf',
    'C:/Windows/Fonts/arial.ttf',
    'C:/Windows/Fonts/tahoma.ttf',
)
# Karakter yang wajib terwakili di lapisan teks: tanpa glyph, karakter itu dulu diganti spasi
# (Geeza Pro tidak punya ( ) [ ] « » : , ! - → penanda catatan (١) dan kutipan «…» hilang dari pencarian).
_UJI_CAKUPAN_FONT = 'ابتثجحخدذرزسشصضطظعغفقكلمنهويءأإآؤئةى' + 'ًٌٍَُِّْٰ' + '٠١٢٣٤٥٦٧٨٩0123456789' + '()[]«»:،؛؟.,!-'
_CACHE_FONT_ARAB = {}


def _cari_font_arab():
    """Cari font sistem untuk lapisan teks tak terlihat: wajib punya huruf Arab dasar, lalu dipilih
    yang cakupan glyph-nya (harakat, angka, tanda baca) paling lengkap; seri = urutan kandidat."""
    import pymupdf

    if 'hasil' in _CACHE_FONT_ARAB:
        jalur = _CACHE_FONT_ARAB['hasil']
        return (jalur, pymupdf.Font(fontfile=jalur)) if jalur else (None, None)

    terbaik, skor_terbaik = None, -1
    for jalur in _KANDIDAT_FONT_ARAB:
        if not os.path.isfile(jalur):
            continue
        try:
            f = pymupdf.Font(fontfile=jalur)
            if not (f.has_glyph(ord('ب')) and f.has_glyph(ord('ا'))):
                continue
            skor = sum(1 for c in _UJI_CAKUPAN_FONT if f.has_glyph(ord(c)))
        except Exception:
            continue
        if skor > skor_terbaik:
            terbaik, skor_terbaik = jalur, skor
            if skor == len(_UJI_CAKUPAN_FONT):
                break
    _CACHE_FONT_ARAB['hasil'] = terbaik
    return (terbaik, pymupdf.Font(fontfile=terbaik)) if terbaik else (None, None)


def _bungkus_baris_pdf(teks, lebar_maks, font_obj=None, fontsize=11.0):
    """Pecah paragraf panjang menjadi beberapa baris agar muat di lebar halaman."""
    kata_list = (teks or '').split()
    if not kata_list:
        return []
    baris_list = []
    cur = []
    for kata in kata_list:
        calon = ' '.join(cur + [kata])
        lebar = font_obj.text_length(calon, fontsize=fontsize) if font_obj else len(calon) * fontsize * 0.55
        if cur and lebar > lebar_maks:
            baris_list.append(' '.join(cur))
            cur = [kata]
        else:
            cur.append(kata)
    if cur:
        baris_list.append(' '.join(cur))
    return baris_list


def bangun_pdf_cari(pasangan_halaman, jalur_keluar, ukuran_kertas='B5', dpi=150):
    """Bangun PDF bisa-dicari (searchable PDF): citra scan asli + lapisan teks tak terlihat (render_mode 3).

    `pasangan_halaman` adalah daftar `(im_atau_jalur, dict_halaman)`.
    Urutan teks Arab dibalik ke urutan visual agar `get_text()` / salin-tempel / pencarian
    menghasilkan urutan logis RTL yang benar. Seluruh pemanggilan `pymupdf` tetap di `pdf.py`.
    """
    import pymupdf

    induk = os.path.dirname(os.path.abspath(jalur_keluar))
    if induk:
        os.makedirs(induk, exist_ok=True)

    font_path, font_obj = _cari_font_arab()
    doc = pymupdf.open()

    if not pasangan_halaman:
        w_pt, h_pt = UKURAN_KERTAS_PT.get(str(ukuran_kertas or 'B5').upper(), UKURAN_KERTAS_PT['B5'])
        doc.new_page(width=w_pt, height=h_pt)
        doc.save(jalur_keluar)
        doc.close()
        return jalur_keluar

    for im_sumber, d in pasangan_halaman:
        im = None
        tutup_im = False
        if isinstance(im_sumber, str) and os.path.isfile(im_sumber):
            im = Image.open(im_sumber)
            tutup_im = True
        elif isinstance(im_sumber, Image.Image):
            im = im_sumber

        sumber = (d or {}).get('sumber') or {}
        if sumber.get('lebar_pt') and sumber.get('tinggi_pt'):
            w_pt, h_pt = float(sumber['lebar_pt']), float(sumber['tinggi_pt'])
        elif im is not None:
            w_pt = round(im.width * 72.0 / max(72, int(dpi or 150)), 2)
            h_pt = round(im.height * 72.0 / max(72, int(dpi or 150)), 2)
        else:
            w_pt, h_pt = _dimensi_halaman_pt(d or {}, ukuran_kertas)

        page = doc.new_page(width=w_pt, height=h_pt)
        if im is not None:
            buf = io.BytesIO()
            if im.mode in ('1', 'L'):
                im.save(buf, format='PNG', optimize=True)
            else:
                (im.convert('RGB') if im.mode != 'RGB' else im).save(buf, format='JPEG', quality=90)
            page.insert_image(page.rect, stream=buf.getvalue())
            if tutup_im:
                im.close()

        teks_penuh = sk.teks_penuh_halaman(d or {})
        if not teks_penuh.strip():
            continue

        if font_path:
            page.insert_font(fontname='arab', fontfile=font_path)
            nama_font = 'arab'
        else:
            nama_font = 'helv'

        margin = max(18.0, min(36.0, w_pt * 0.05))
        lebar_maks = max(60.0, w_pt - 2 * margin)
        tinggi_maks = max(60.0, h_pt - 2 * margin)

        # Pilih ukuran font agar semua baris muat di halaman
        fs = 11.0
        baris_semua = []
        for fs_coba in (11.0, 9.5, 8.0, 6.5, 5.0):
            fs = fs_coba
            baris_semua = []
            for p_baris in teks_penuh.splitlines():
                p_baris = p_baris.strip()
                if not p_baris:
                    continue
                baris_semua.extend(_bungkus_baris_pdf(p_baris, lebar_maks, font_obj=font_obj, fontsize=fs))
            if len(baris_semua) * (fs * 1.35) <= tinggi_maks or fs_coba == 5.0:
                break

        langkah_y = min(fs * 1.35, tinggi_maks / max(1, len(baris_semua)))
        y = margin + fs
        for baris in baris_semua:
            if y > h_pt - margin:
                break
            if font_obj is not None:
                bersih = ''.join(c if (c.isspace() or font_obj.has_glyph(ord(c))) else ' ' for c in baris).strip()
            else:
                bersih = baris.strip()
            if not bersih:
                y += langkah_y
                continue
            if _HURUF_ARAB_RE.search(bersih):
                visual = bersih[::-1]
                lebar_teks = font_obj.text_length(bersih, fontsize=fs) if font_obj else len(bersih) * fs * 0.5
                x = max(margin, w_pt - margin - lebar_teks)
            else:
                visual = bersih
                x = margin
            page.insert_text((x, y), visual, fontname=nama_font, fontsize=fs, render_mode=3)
            y += langkah_y

    if font_path:
        # Tanpa subset, font utuh ikut tertanam di tiap PDF (Arial Unicode ±22 MB → PDF ±15 MB).
        with contextlib.suppress(Exception):
            doc.subset_fonts()
    doc.save(jalur_keluar, deflate=True, garbage=3)
    doc.close()
    return jalur_keluar
