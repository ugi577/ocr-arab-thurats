# -*- coding: utf-8 -*-
"""Pengukuran akurasi OCR Arab (CER, WER, DER harakat) tanpa jaringan.

Normalisasi masukan HANYA lewat `arab.rapikan` agar kesalahan bacaan nyata
(seperti alif/hamzah, ta marbutah, atau harakat) tidak tersamarkan diam-diam.
Opsi `abaikan_harakat=True` harus dipilih secara eksplisit bila ingin mengukur
CER/WER tanpa harakat.
"""
import difflib
import re
import unicodedata

from . import arab, skema as sk

# Tanda harakat/diakritik Arab (tanpa tatwil `ـ`, karena tatwil bukan harakat)
_HARAKAT = re.compile('[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]')
# Huruf dasar Arab & Pegon/Jawi yang dapat membawa harakat
_HURUF_ARAB = re.compile('[\u0621-\u064a\u066e-\u066f\u0671-\u06d3\u06d5\u0750-\u077f\u08a0-\u08ff]')
_BATAS_DP_LANGSUNG = 2_000_000


def _levenshtein_dp(a, b):
    """Jarak edit Levenshtein eksak dengan memori O(min(len(a), len(b)))."""
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        curr = [i]
        prev_diag = prev[0]
        for j, cb in enumerate(b, 1):
            atas = prev[j]
            kiri = curr[j - 1]
            biaya = prev_diag if ca == cb else min(prev_diag, atas, kiri) + 1
            curr.append(biaya)
            prev_diag = atas
        prev = curr
    return prev[-1]


def jarak_edit(a, b):
    """Jarak Levenshtein untuk string atau urutan token."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) * len(b) <= _BATAS_DP_LANGSUNG:
        return _levenshtein_dp(a, b)
    # Teks sangat panjang: selaraskan bagian identik dulu lalu hitung eksak per segmen beda
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    total = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            continue
        x, y = a[i1:i2], b[j1:j2]
        if len(x) * len(y) <= _BATAS_DP_LANGSUNG:
            total += _levenshtein_dp(x, y)
        else:
            total += max(len(x), len(y))
    return total


def _pecah_unit_harakat(teks):
    """Pecah teks menjadi [(huruf_dasar, harakat_kanonik), ...]."""
    unit = []
    for c in teks:
        if _HARAKAT.match(c):
            if unit:
                unit[-1][1].append(c)
        else:
            unit.append([c, []])
    return [(ch, unicodedata.normalize('NFC', ''.join(h))) for ch, h in unit]


def _banding_unit_harakat(u_ref, u_has):
    """Selaraskan dua daftar unit `(huruf_dasar, harakat)` dan hitung (selaras, salah, berharakat_ref)."""
    d_ref = [ch for ch, _ in u_ref]
    d_has = [ch for ch, _ in u_has]
    sm = difflib.SequenceMatcher(None, d_ref, d_has, autojunk=False)
    selaras = salah = berharakat_ref = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != 'equal':
            continue
        for k in range(i2 - i1):
            ch_ref, h_ref = u_ref[i1 + k]
            _, h_has = u_has[j1 + k]
            if _HURUF_ARAB.match(ch_ref) or h_ref or h_has:
                selaras += 1
                if h_ref:
                    berharakat_ref += 1
                if h_ref != h_has:
                    salah += 1
    return selaras, salah, berharakat_ref


def hitung_der(hasil, pembanding):
    """Hitung DER (Diacritic Error Rate): selaraskan kata berdasarkan huruf dasar
    terlebih dahulu (agar kata berawalan sama seperti الرحمن/الرحيم tidak salah pasang),
    lalu bandingkan tanda harakat pada setiap huruf Arab yang terselaraskan."""
    kata_ref = pembanding.split()
    kata_has = hasil.split()
    dasar_kata_ref = [''.join(ch for ch, _ in _pecah_unit_harakat(k)) for k in kata_ref]
    dasar_kata_has = [''.join(ch for ch, _ in _pecah_unit_harakat(k)) for k in kata_has]

    sm = difflib.SequenceMatcher(None, dasar_kata_ref, dasar_kata_has, autojunk=False)
    selaras = salah = berharakat_ref = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            for kr, kh in zip(kata_ref[i1:i2], kata_has[j1:j2]):
                s1, s2, s3 = _banding_unit_harakat(_pecah_unit_harakat(kr), _pecah_unit_harakat(kh))
                selaras += s1
                salah += s2
                berharakat_ref += s3
        elif tag == 'replace':
            seg_ref = ' '.join(kata_ref[i1:i2])
            seg_has = ' '.join(kata_has[j1:j2])
            s1, s2, s3 = _banding_unit_harakat(_pecah_unit_harakat(seg_ref), _pecah_unit_harakat(seg_has))
            selaras += s1
            salah += s2
            berharakat_ref += s3

    der = (salah / selaras) if selaras else 0.0
    return {
        'der': der,
        'harakat_salah': salah,
        'huruf_selaras': selaras,
        'huruf_berharakat_pembanding': berharakat_ref,
    }


def _token_dengan_baris(teks):
    """Daftar (kata, nomor_baris_1_based) menjaga letak baris untuk laporan selisih."""
    hasil = []
    for no_baris, baris in enumerate(teks.split('\n'), 1):
        for kata in baris.split():
            hasil.append((kata, no_baris))
    return hasil


def _ringkas_potongan(s, maks=160):
    if len(s) <= maks:
        return s
    return s[:maks - 1] + '…'


_KOMENTAR_HTML = re.compile(r'^\s*<!--.*?-->\s*$')
_KEPALA_MD = re.compile(r'^\s*#{1,6}\s+')
_NOMOR_CATATAN = re.compile(r'\(\s*[0-9٠-٩]+\s*\)|\[\s*[0-9٠-٩]+\s*\]')
_PETA_ALIF = str.maketrans({'ٱ': 'ا', 'أ': 'ا', 'إ': 'ا', 'آ': 'ا'})


def _rapikan_baris(teks):
    """Rapatkan spasi horizontal per baris dan buang baris kosong."""
    baris = (' '.join(b.split()) for b in (teks or '').splitlines())
    return '\n'.join(b for b in baris if b)


def hapus_nomor_catatan(teks):
    """Buang penanda nomor catatan kaki inline seperti `(١)`, `[٢]`, `(3)`."""
    return _rapikan_baris(_NOMOR_CATATAN.sub('', teks or ''))


def hapus_tanda_baca(teks):
    """Buang tanda baca Arab/Latin dan tatwil (`ـ`), lalu rapatkan spasi per baris."""
    bersih = ''.join(
        ' ' if (unicodedata.category(c).startswith('P') or c in 'ـ~+=|<>') else c
        for c in (teks or '')
    )
    return _rapikan_baris(bersih)


def satukan_alif(teks):
    """Satukan variasi alif (`ٱ أ إ آ` → `ا`)."""
    return unicodedata.normalize('NFC', teks or '').translate(_PETA_ALIF)


def _terapkan_opsi_ukur(teks, abaikan_nomor_catatan=False, abaikan_tanda_baca=False, satukan_alif_opsi=False):
    if abaikan_nomor_catatan:
        teks = hapus_nomor_catatan(teks)
    if abaikan_tanda_baca:
        teks = hapus_tanda_baca(teks)
    if satukan_alif_opsi:
        teks = satukan_alif(teks)
    return teks


def ekstrak_matan_markdown(teks, penanda_matan='otomatis'):
    """Ambil hanya bagian matan dari berkas Markdown keluaran `ocr-arab` (`ke_markdown`).
    Membuang komentar halaman/kepala (`<!-- ... -->`), catatan tepi (`<!-- catatan tepi -->`),
    hamisy (setelah garis `---` di tiap halaman), garis pemisah `***`, dan tanda heading `#`.
    Bila dokumen memakai penanda `<!-- lapisan: ... -->`, ambil blok `lapisan: matan` ditambah
    segmen matan inline dari blok/tepi `syarah`/`hasyiah` sesuai `penanda_matan`."""
    baris_list = (teks or '').splitlines()
    ada_lapisan = any(
        _KOMENTAR_HTML.match(b) and b.strip()[4:-3].strip().lower().startswith('lapisan:')
        for b in baris_list
    )
    hasil = []
    lewati = False
    zona_tepi = False
    lapisan_aktif = None
    for baris in baris_list:
        s = baris.strip()
        if _KOMENTAR_HTML.match(baris):
            isi = s[4:-3].strip().lower()
            if isi == 'catatan tepi':
                lewati = True
                zona_tepi = True
                lapisan_aktif = None
            elif isi.startswith('lapisan:'):
                lapisan_aktif = isi.split(':', 1)[1].strip()
            elif not isi.startswith('kepala:'):
                # komentar pembuka halaman baru (<!-- nama · hal. ... -->)
                lewati = False
                zona_tepi = False
                lapisan_aktif = None
            continue
        if s == '---':
            lewati = True
            zona_tepi = False
            lapisan_aktif = None
            continue
        if lewati and not (ada_lapisan and zona_tepi and lapisan_aktif == 'matan'):
            continue
        if s in ('***', '___'):
            continue
        if ada_lapisan and lapisan_aktif != 'matan':
            if penanda_matan != 'tidak' and lapisan_aktif in ('syarah', 'hasyiah'):
                t_raw = s[2:].strip() if s.startswith('> ') else s
                if t_raw.startswith('<small>') and t_raw.endswith('</small>'):
                    t_raw = t_raw[7:-8].strip()
                t_raw = t_raw.replace('**', '')
                for jenis, seg in sk.pisah_matan_inline(t_raw, penanda=penanda_matan, lapisan=lapisan_aktif):
                    if jenis == 'matan' and seg.strip():
                        hasil.append(seg.strip())
            continue
        if s.startswith('> '):
            baris = s[2:]
        else:
            baris = _KEPALA_MD.sub('', baris)
        t_clean = baris.strip()
        if ada_lapisan:
            if t_clean.startswith('**') and t_clean.endswith('**') and len(t_clean) > 4:
                t_clean = t_clean[2:-2].strip()
            elif t_clean.startswith('<small>') and t_clean.endswith('</small>'):
                t_clean = t_clean[7:-8].strip()
        if t_clean:
            hasil.append(t_clean)
    return '\n'.join(hasil)


def selisih_terbesar(hasil, pembanding, maks=10):
    """Temukan hingga `maks` selisih terbesar per lokasi (diurutkan menurut bobot jarak karakter)."""
    tok_ref = _token_dengan_baris(pembanding)
    tok_has = _token_dengan_baris(hasil)
    kata_ref = [k for k, _ in tok_ref]
    kata_has = [k for k, _ in tok_has]

    sm = difflib.SequenceMatcher(None, kata_ref, kata_has, autojunk=False)
    daftar = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            continue
        seg_ref = ' '.join(kata_ref[i1:i2])
        seg_has = ' '.join(kata_has[j1:j2])
        bobot = jarak_edit(seg_has, seg_ref)
        if tag == 'delete':
            jenis = 'kurang'
        elif tag == 'insert':
            jenis = 'lebih'
        elif arab.tanpa_harakat(seg_has) == arab.tanpa_harakat(seg_ref):
            jenis = 'harakat'
        else:
            jenis = 'ganti'
        baris_ref = tok_ref[i1][1] if i1 < len(tok_ref) else (tok_ref[-1][1] if tok_ref else 1)
        baris_has = tok_has[j1][1] if j1 < len(tok_has) else (tok_has[-1][1] if tok_has else 1)
        sebelum = ' '.join(kata_ref[max(0, i1 - 3):i1])
        daftar.append({
            'baris_pembanding': baris_ref,
            'baris_hasil': baris_has,
            'posisi_kata': i1 + 1,
            'jenis': jenis,
            'bobot': bobot,
            'sebelum': sebelum,
            'hasil': _ringkas_potongan(seg_has),
            'pembanding': _ringkas_potongan(seg_ref),
        })

    daftar.sort(key=lambda x: (-x['bobot'], x['posisi_kata']))
    return daftar[:max(0, int(maks))]


def ukur(
    hasil,
    pembanding,
    profil='arab',
    abaikan_harakat=False,
    abaikan_tanda_baca=False,
    abaikan_nomor_catatan=False,
    satukan_alif=False,
    maks_selisih=10,
):
    """Hitung CER, WER, DER, dan selisih terbesar antara teks `hasil` dan `pembanding`.
    Normalisasi bawaan HANYA lewat `arab.rapikan`; opsi tambahan bersifat eksplisit (default mati)."""
    has_rapi = _terapkan_opsi_ukur(
        arab.rapikan(hasil, profil=profil),
        abaikan_nomor_catatan=abaikan_nomor_catatan,
        abaikan_tanda_baca=abaikan_tanda_baca,
        satukan_alif_opsi=satukan_alif,
    )
    ref_rapi = _terapkan_opsi_ukur(
        arab.rapikan(pembanding, profil=profil),
        abaikan_nomor_catatan=abaikan_nomor_catatan,
        abaikan_tanda_baca=abaikan_tanda_baca,
        satukan_alif_opsi=satukan_alif,
    )

    info_der = hitung_der(has_rapi, ref_rapi)

    if abaikan_harakat:
        has_u = arab.tanpa_harakat(has_rapi)
        ref_u = arab.tanpa_harakat(ref_rapi)
    else:
        has_u = has_rapi
        ref_u = ref_rapi

    edit_kar = jarak_edit(has_u, ref_u)
    n_kar_ref = len(ref_u)
    cer = (edit_kar / n_kar_ref) if n_kar_ref else (0.0 if not has_u else 1.0)

    kata_has = has_u.split()
    kata_ref = ref_u.split()
    edit_kata = jarak_edit(kata_has, kata_ref)
    n_kata_ref = len(kata_ref)
    wer = (edit_kata / n_kata_ref) if n_kata_ref else (0.0 if not kata_has else 1.0)

    terbesar = selisih_terbesar(has_u, ref_u, maks=maks_selisih)

    return {
        'cer': round(cer, 6),
        'wer': round(wer, 6),
        'der': round(info_der['der'], 6),
        'abaikan_harakat': bool(abaikan_harakat),
        'abaikan_tanda_baca': bool(abaikan_tanda_baca),
        'abaikan_nomor_catatan': bool(abaikan_nomor_catatan),
        'satukan_alif': bool(satukan_alif),
        'profil': profil,
        'karakter_edit': edit_kar,
        'karakter_pembanding': n_kar_ref,
        'karakter_hasil': len(has_u),
        'kata_edit': edit_kata,
        'kata_pembanding': n_kata_ref,
        'kata_hasil': len(kata_has),
        'harakat_salah': info_der['harakat_salah'],
        'huruf_selaras': info_der['huruf_selaras'],
        'huruf_berharakat_pembanding': info_der['huruf_berharakat_pembanding'],
        'selisih_terbesar': terbesar,
    }
