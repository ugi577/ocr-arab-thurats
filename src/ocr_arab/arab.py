# -*- coding: utf-8 -*-
"""Teks Arab hasil OCR: rapikan (tanpa mengubah isi), periksa (deterministik), banding.

Tidak ada fungsi di sini yang «membetulkan» bacaan. `rapikan` hanya membuang
karakter tak kasatmata dan menyatukan bentuk penulisan; `periksa` dan `banding`
hanya MELAPOR — keputusan tetap pada manusia.
"""
import difflib
import re
import unicodedata

# harakat, tanda waqaf, super-alif, tatwil, tanda kecil Utsmani
_TANDA = re.compile('[ؐ-ًؚ-ٰٟۖ-ۭـ]')
# kendali arah + lebar-nol: tak terlihat, merusak pencarian dan diff
_TAK_KASATMATA = re.compile('[\u200b\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]')
# huruf Persia/Urdu yang sering dipakai model sebagai ganti huruf Arab
_PETA = str.maketrans({'ک': 'ك', 'ھ': 'ه', 'ہ': 'ه'})
# profil pegon/jawi: biarkan huruf Jawi/Pegon khas (چ ڠ ڤ ڬ ݢ ڽ ۏ ی), tetap satukan bentuk he/kaf
_PETA_PEGON = str.maketrans({'ک': 'ك', 'ھ': 'ه', 'ہ': 'ه'})

RAGU = re.compile('⟦([^⟦⟧]*)⟧')


def _bentuk_dasar(c):
    """Bentuk presentasi (ﻻ ﺏ ﭐ …) → huruf dasar. ﴿ ﴾ (FD3E/FD3F) dan lambang
    ﷺ ﷻ ﷲ (FDF0–FDFD) sengaja dibiarkan."""
    o = ord(c)
    if 0xFB50 <= o <= 0xFD3D or 0xFD50 <= o <= 0xFDCF or 0xFE70 <= o <= 0xFEFC:
        return unicodedata.normalize('NFKC', c)
    return c


def rapikan(s, profil='arab'):
    """Normalisasi aman: karakter tak kasatmata dibuang, bentuk presentasi dan
    huruf Persia disatukan, NFC, spasi ganda dirapatkan. Kata tidak diubah."""
    peta = _PETA_PEGON if profil == 'pegon' else _PETA
    s = _TAK_KASATMATA.sub('', s)
    s = ''.join(_bentuk_dasar(c) for c in s).translate(peta)
    s = unicodedata.normalize('NFC', s)
    s = re.sub('[ \t\u00a0]+', ' ', s)
    return '\n'.join(b.strip() for b in s.split('\n')).strip()


def tanpa_harakat(s):
    return _TANDA.sub('', unicodedata.normalize('NFC', s))


def arah_teks(s):
    """'ltr' bila huruf berarah kiri-ke-kanan (Latin dsb.) LEBIH BANYAK daripada huruf Arab/Ibrani,
    selain itu 'rtl' (bawaan alat ini, termasuk teks tanpa huruf). Hanya untuk tata letak keluaran
    (paragraf terjemahan Latin di kitab dwibahasa); teks tidak diubah."""
    n_kiri = n_kanan = 0
    for c in str(s or ''):
        b = unicodedata.bidirectional(c)
        if b == 'L':
            n_kiri += 1
        elif b in ('R', 'AL'):
            n_kanan += 1
    return 'ltr' if n_kiri > n_kanan else 'rtl'


def inti(s):
    """Normalisasi wajar untuk pencarian: tanpa harakat, alif/ya/ta marbutah disatukan."""
    s = tanpa_harakat(s)
    for a, b in (('أ', 'ا'), ('إ', 'ا'), ('آ', 'ا'), ('ٱ', 'ا'), ('ى', 'ي'), ('ة', 'ه')):
        s = s.replace(a, b)
    return re.sub(r'\s+', ' ', s).strip()


def kasar(s):
    """Normalisasi kasar (rasm Utsmani vs imla'i): alif, hamzah, alif maqsurah dan
    spasi dibuang. Cocok-kasar berarti «ada», bukan «persis»."""
    s = s.replace('وٰ', 'ا').replace('ى', 'ا')
    s = inti(s)
    return re.sub('[اءئؤ\\s]', '', s)


def _contoh(s, pola, maks=3):
    """Kata-kata (utuh) yang memuat kecocokan pola — untuk pesan peringatan."""
    hasil = []
    for m in re.finditer(pola, s):
        a = s.rfind(' ', 0, m.start()) + 1
        b = s.find(' ', m.end())
        kata = s[a:b if b != -1 else len(s)].strip()
        if kata and kata not in hasil:
            hasil.append(kata)
        if len(hasil) >= maks:
            break
    return '، '.join(f'«{k}»' for k in hasil)


_HURUF = 'ء-غف-يٱ-ۓۺ-ۼ'     # huruf Arab (tanpa tatwil)
_TANDA_KECIL = 'ؐ-ًؚ-ٰٟۖ-ۭ'        # harakat & tanda kecil Utsmani
_TANWIN_LALU_HURUF = re.compile(f'([ًٌٍ])[{_TANDA_KECIL}]*([{_HURUF}])')
_TA_MARBUTHAH_LALU_HURUF = re.compile(f'ة[{_TANDA_KECIL}]*[{_HURUF}]')
_ALIF_MAQSURAH_LALU_HURUF = re.compile(f'ى([{_TANDA_KECIL}]*)[{_HURUF}]')
_ADA_HURUF = re.compile(f'[{_HURUF}]')
_TANDA_BACA_LATIN = re.compile('[,;?]')
_HURUF_LATIN = re.compile('[A-Za-zÀ-ɏ]')
# Proklitik/huruf tak-bersambung yang tidak pernah berdiri sendiri sebagai kata Arab:
# «و قال», «ب سم», «ا لكتاب», «د ار» = spasi palsu di dalam/antara kata (galat khas OCR Arab).
_HURUF_TAK_BERDIRI = frozenset('وفبلكادذرز')
_SINGKATAN_SETELAH_ALIF = ('هـ', 'ه')        # «ا هـ» = singkatan انتهى, bukan galat


def kata_tanwin_tengah(s):
    """Kata yang tanwinnya diikuti huruf lain di dalam kata yang sama. «كِتَابًا» dan «هُدًى»
    (fathatan + alif/alif maqsurah penutup kata) adalah ejaan baku, tidak dilaporkan."""
    hasil = []
    for tok in s.split():
        for m in _TANWIN_LALU_HURUF.finditer(tok):
            sisa = tok[m.end():]
            penutup = not _ADA_HURUF.search(sisa)
            baku = (
                (m.group(1) == 'ً' and m.group(2) in 'اى' and penutup)
                # rasm Utsmani: alif zaidah bertanda bulat kecil «نَبَؤٌاْ» / «ٱمۡرُؤٌاْ»
                or (m.group(2) == 'ا' and sisa[:1] in ('۟', '۠', 'ْ') and penutup)
            )
            if not baku:
                hasil.append(tok)
                break
    return hasil


def _kata_akhiran_di_tengah(s):
    """Kata yang memuat ة/ى diikuti huruf lain (huruf akhir kata di tengah kata → spasi hilang
    atau salah baca). Rasm Utsmani «هُدَىٰهُمْ» (ى + alif kecil/hamzah) dikecualikan."""
    hasil = []
    for tok in s.split():
        if _TA_MARBUTHAH_LALU_HURUF.search(tok):
            hasil.append(tok)
            continue
        for m in _ALIF_MAQSURAH_LALU_HURUF.finditer(tok):
            if 'ٰ' in m.group(1) or 'ٔ' in m.group(1):
                continue
            hasil.append(tok)
            break
    return hasil


def _tanda_baca_latin_konteks_arab(s):
    """Kata/potongan yang memuat , ; ? Latin dengan huruf kuat terdekat di kirinya huruf Arab
    (melewati angka, kurung, kutip, spasi): «قال,» «(٢),» «»,». Koma di teks Latin tidak dilaporkan."""
    hasil = []
    for m in _TANDA_BACA_LATIN.finditer(s):
        i = m.start() - 1
        while i >= 0 and not (_ADA_HURUF.match(s[i]) or _HURUF_LATIN.match(s[i])) and m.start() - i <= 12:
            i -= 1
        if i >= 0 and _ADA_HURUF.match(s[i]):
            a = s.rfind(' ', 0, i) + 1
            hasil.append(s[a:m.end()].strip())
    return hasil


def _huruf_tunggal_terpisah(s):
    """Pasangan «huruf-tunggal kata-berikut» untuk huruf yang tak pernah berdiri sendiri."""
    hasil = []
    for baris in s.splitlines():
        tok = baris.split()
        for i, t in enumerate(tok[:-1]):
            dasar = _TANDA.sub('', t)
            if len(dasar) != 1 or dasar not in _HURUF_TAK_BERDIRI:
                continue
            berikut = tok[i + 1]
            if not _ADA_HURUF.match(berikut):
                continue
            if dasar == 'ا' and _TANDA.sub('', berikut).rstrip('.,،:؛)»]') in _SINGKATAN_SETELAH_ALIF:
                continue
            hasil.append(f'{t} {berikut}')
    return hasil


_PASANGAN = (('﴿', '﴾'), ('(', ')'), ('[', ']'), ('«', '»'), ('⟦', '⟧'))
_VOKAL = 'ً-ِْ'      # tanwin, fathah, dhammah, kasrah, sukun (tanpa syaddah)
_SKRIP_ASING = re.compile('[\u0400-\u04FF\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]')
_DIGIT_ARAB = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')
_PENANDA_MATAN = re.compile(r'\(([٠-٩0-9]{1,3})\)')
_NOMOR_HAMISY = re.compile(r'^\s*(?:\(([٠-٩0-9]{1,3})\)|\[([٠-٩0-9]{1,3})\]|([٠-٩0-9]{1,3})\s*[\)\-\.\/:])')


def ke_angka_int(s):
    """Konversi string digit Arab-Indic/Persia/Latin murni menjadi int, atau None."""
    t = str(s or '').strip().translate(_DIGIT_ARAB)
    return int(t) if t.isdigit() else None


def periksa_catatan_kaki(matan, hamisy):
    """Deteksi ketimpangan antara penanda rujukan `(١)` di matan dan butir bernomor di hamisy.
    Hanya MELAPOR, tidak mengubah teks."""
    daftar_matan = [matan] if isinstance(matan, str) else list(matan or [])
    daftar_hamisy = [hamisy] if isinstance(hamisy, str) else list(hamisy or [])

    hamisy_map = {}
    for item in daftar_hamisy:
        for baris in str(item or '').splitlines():
            m = _NOMOR_HAMISY.match(baris)
            if not m:
                continue
            raw = m.group(1) or m.group(2) or m.group(3)
            no = ke_angka_int(raw)
            if no is not None and no not in hamisy_map:
                hamisy_map[no] = f'({raw})'

    ada_hamisy = bool(hamisy_map)
    matan_map = {}
    for item in daftar_matan:
        for baris in str(item or '').splitlines():
            for m in _PENANDA_MATAN.finditer(baris):
                # Penomoran daftar di awal paragraf saat halaman tanpa hamisy bukan catatan kaki
                awalan = baris[:m.start()].strip()
                if not ada_hamisy and (not awalan or awalan in ('#', '##', '###', '-', '*', '•')):
                    continue
                raw = m.group(1)
                no = ke_angka_int(raw)
                if no is not None and no not in matan_map:
                    matan_map[no] = f'({raw})'

    peringatan = []
    tanpa_hamisy = [matan_map[n] for n in sorted(set(matan_map) - set(hamisy_map))]
    tanpa_matan = [hamisy_map[n] for n in sorted(set(hamisy_map) - set(matan_map))]
    if tanpa_hamisy:
        peringatan.append('CATATAN KAKI TIMPANG: penanda di matan tanpa hamisy: ' + '، '.join(tanpa_hamisy))
    if tanpa_matan:
        peringatan.append('CATATAN KAKI TIMPANG: nomor di hamisy tanpa rujukan di matan: ' + '، '.join(tanpa_matan))
    return peringatan


def periksa(s, profil='arab'):
    """Tanda-tanda bacaan bermasalah yang bisa dideteksi tanpa melihat gambar.
    Mengembalikan daftar peringatan (kosong = tidak ada yang mencurigakan).
    profil: 'arab' | 'pegon' | 'dwibahasa' | 'manuskrip'."""
    p = []
    for m in RAGU.finditer(s):
        p.append(f'RAGU (ditandai model): ⟦{m.group(1)}⟧')
    # tag HTML (<u>, <br>) dari markitdown/Word bukan teks — jangan dianggap huruf Latin
    tanpa_tag = re.sub(r'</?[A-Za-z][^<>]*>', ' ', s)
    if profil != 'dwibahasa' and re.search('[A-Za-z]', tanpa_tag):
        p.append('HURUF LATIN di tengah teks: ' + _contoh(tanpa_tag, '[A-Za-z]+'))
    if _SKRIP_ASING.search(tanpa_tag):
        p.append('KARAKTER SKRIP ASING (Cyrillic/CJK): ' + _contoh(tanpa_tag, _SKRIP_ASING.pattern))
    if '\ufffd' in s:
        p.append('KARAKTER RUSAK (U+FFFD)')
    for buka, tutup in _PASANGAN:
        if s.count(buka) != s.count(tutup):
            p.append(f'KURUNG TIMPANG: {buka} {s.count(buka)}× vs {tutup} {s.count(tutup)}×')
    if re.search(f'[{_VOKAL}][{_VOKAL}]', s):
        p.append('HARAKAT GANDA pada satu huruf: ' + _contoh(s, f'[{_VOKAL}][{_VOKAL}]'))
    if 'ّّ' in s:
        p.append('SYADDAH GANDA pada satu huruf: ' + _contoh(s, 'ّّ'))
    if re.search(f'(?:^|\\s)[{_VOKAL}ّ]', s):
        p.append('HARAKAT TANPA HURUF di awal kata: ' + _contoh(s, f'(?:^|\\s)[{_VOKAL}ّ]\\S*'))
    # Ortografi Arab baku (Jawi/Pegon punya kaidah sendiri → dilewati pada profil pegon)
    if profil != 'pegon':
        kata = kata_tanwin_tengah(s)
        if kata:
            p.append('TANWIN DI TENGAH KATA: ' + '، '.join(f'«{k}»' for k in kata[:3]))
        kata = _kata_akhiran_di_tengah(s)
        if kata:
            p.append('ة/ى DI TENGAH KATA (spasi hilang atau salah baca?): '
                     + '، '.join(f'«{k}»' for k in kata[:3]))
        pasangan = _huruf_tunggal_terpisah(s)
        if pasangan:
            p.append('HURUF TUNGGAL TERPISAH (spasi palsu di dalam kata?): '
                     + '، '.join(f'«{k}»' for k in pasangan[:3]))
    if profil not in ('pegon', 'dwibahasa'):
        kata = _tanda_baca_latin_konteks_arab(s)
        if kata:
            p.append('TANDA BACA LATIN setelah huruf Arab (pastikan ، ؛ ؟): '
                     + '، '.join(f'«{k}»' for k in list(dict.fromkeys(kata))[:3]))
    if profil != 'pegon' and 'ی' in s:
        p.append('YA PERSIA (ی) — pastikan ي atau ى: ' + _contoh(s, 'ی'))
    if re.search('[۰-۹]', s):
        p.append('ANGKA PERSIA (۰-۹) — pastikan Arab-Indic ٠-٩: ' + _contoh(s, '[۰-۹]+'))
    if profil != 'dwibahasa' and re.search('[0-9]', s) and re.search('[٠-٩]', s):
        p.append('ANGKA CAMPUR Latin dan Arab-Indic: ' + _contoh(s, '[0-9]+'))
    if re.search(r'(?:^|\s)(\S{2,})(?: \1){3,}(?=\s|$)', s):
        p.append('KATA BERULANG ≥4× berturut (gejala model mengulang): '
                 + _contoh(s, r'(?:^|\s)(\S{2,})(?: \1){3,}'))
    elif re.search(r'((?:\S+ ){3,8})\1{2,}', s):
        p.append('FRASA BERULANG ≥3× berturut (gejala model mengulang)')
    panjang = [k for k in tanpa_harakat(s).split() if len(re.sub('[^ء-يچڠڤڬݢڽۏ]', '', k)) > 15]
    if panjang:
        p.append('KATA TERLALU PANJANG (spasi hilang?): ' + '، '.join(f'«{k}»' for k in panjang[:3]))
    return p


def banding(a, b):
    """Selisih dua bacaan atas gambar yang sama, per kata.
    → [{'a', 'b', 'jenis': 'harakat'|'huruf', 'sebelum'}]. Kosong = dua bacaan sepakat.
    Sepakat bukan bukti benar, tetapi selisih hampir selalu menunjuk tempat yang rawan."""
    ka, kb = a.split(), b.split()
    hasil = []
    sm = difflib.SequenceMatcher(None, ka, kb, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            continue
        x, y = ' '.join(ka[i1:i2]), ' '.join(kb[j1:j2])
        hasil.append({
            'a': x, 'b': y,
            'jenis': 'harakat' if tanpa_harakat(x) == tanpa_harakat(y) else 'huruf',
            'sebelum': ' '.join(ka[max(0, i1 - 3):i1]),
        })
    return hasil
