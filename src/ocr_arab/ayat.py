# -*- coding: utf-8 -*-
"""Verifikasi kutipan ﴿…﴾ terhadap mushaf digital — hanya melapor, tidak mengganti.

Teks Al-Quran tidak boleh bergantung pada bacaan gambar. Setiap kutipan dicari
di mushaf; yang tidak ketemu dilaporkan beserta ayat terdekatnya, supaya
penyunting mengambil teks dari mushaf, bukan dari OCR.

Berkas mushaf: JSON {"ayat": [[surah, ayat, teks], …]} (format
Mutasyabihat-ai public/data/mushaf-arab.json).
"""
import difflib
import json
import os
import re

from .arab import inti, kasar, ke_angka_int

KUTIP = re.compile('﴿([^﴿﴾]+)﴾')
RUJUKAN = re.compile(r'\[([^\]\[0-9٠-٩:：/]+?)\s*[:：/]\s*([0-9٠-٩]+(?:\s*[-–—،,]\s*[0-9٠-٩]+)*)\s*\]')
_CALON = (
    '~/Projects/Mutasyabihat-ai/public/data/mushaf-arab.json',
    '~/projects/Mutasyabihat-ai/public/data/mushaf-arab.json',
    '~/proyek/Mutasyabihat-ai/public/data/mushaf-arab.json',
)

# 114 nama surah Al-Quran urut 1..114
NAMA_SURAH = (
    'الفاتحة', 'البقرة', 'آل عمران', 'النساء', 'المائدة', 'الأنعام', 'الأعراف', 'الأنفال',
    'التوبة', 'يونس', 'هود', 'يوسف', 'الرعد', 'إبراهيم', 'الحجر', 'النحل',
    'الإسراء', 'الكهف', 'مريم', 'طه', 'الأنبياء', 'الحج', 'المؤمنون', 'النور',
    'الفرقان', 'الشعراء', 'النمل', 'القصص', 'العنكبوت', 'الروم', 'لقمان', 'السجدة',
    'الأحزاب', 'سبأ', 'فاطر', 'يس', 'الصافات', 'ص', 'الزمر', 'غافر',
    'فصلت', 'الشورى', 'الزخرف', 'الدخان', 'الجاثية', 'الأحقاف', 'محمد', 'الفتح',
    'الحجرات', 'ق', 'الذاريات', 'الطور', 'النجم', 'القمر', 'الرحمن', 'الواقعة',
    'الحديد', 'المجادلة', 'الحشر', 'الممتحنة', 'الصف', 'الجمعة', 'المنافقون', 'التغابن',
    'الطلاق', 'التحريم', 'الملك', 'القلم', 'الحاقة', 'المعارج', 'نوح', 'الجن',
    'المزمل', 'المدثر', 'القيامة', 'الإنسان', 'المرسلات', 'النبأ', 'النازعات', 'عبس',
    'التكوير', 'الانفطار', 'المطففين', 'الانشقاق', 'البروج', 'الطارق', 'الأعلى', 'الغاشية',
    'الفجر', 'البلد', 'الشمس', 'الليل', 'الضحى', 'الشرح', 'التين', 'العلق',
    'القدر', 'البينة', 'الزلزلة', 'العاديات', 'القارعة', 'التكاثر', 'العصر', 'الهمزة',
    'الفيل', 'قريش', 'الماعون', 'الكوثر', 'الكافرون', 'النصر', 'المسد', 'الإخلاص',
    'الفلق', 'الناس',
)

_ALIAS_SURAH = {
    'براءة': 9, 'براءه': 9,
    'بني إسرائيل': 17, 'بني اسرائيل': 17,
    'المؤمن': 40, 'مؤمن': 40,
    'حم السجدة': 41, 'السجده': 32,
    'القتال': 47,
    'المجادل': 58,
    'تبارك': 67,
    'ن': 68,
    'الدهر': 76,
    'عم': 78,
    'الانشراح': 94, 'ألم نشرح': 94, 'الم نشرح': 94,
    'اقرأ': 96,
    'إنا أنزلناه': 97,
    'لم يكن': 98,
    'الزلزال': 99, 'زلزال': 99,
    'لإيلاف قريش': 106, 'لايلاف قريش': 106,
    'أرأيت': 107,
    'تبت': 111, 'اللهب': 111, 'لهب': 111,
    'التوحيد': 112, 'قل هو الله أحد': 112,
}


def _bangun_peta_surah():
    peta = {}
    for nomor, nama in enumerate(NAMA_SURAH, 1):
        k = inti(nama)
        peta[k] = nomor
        if k.startswith('ال') and len(k) > 3:
            peta.setdefault(k[2:], nomor)
    for alias, nomor in _ALIAS_SURAH.items():
        peta.setdefault(inti(alias), nomor)
    return peta


_PETA_SURAH = _bangun_peta_surah()


def _cari_nomor_surah(nama):
    k = inti(nama)
    if k.startswith('سوره '):
        k = k[5:].strip()
    elif k.startswith('سور '):
        k = k[4:].strip()
    return _PETA_SURAH.get(k)


def cari_berkas(jalur=None):
    """Jalur mushaf: argumen → $OCR_ARAB_MUSHAF → lokasi bawaan. None bila tak ada."""
    for j in (jalur, os.environ.get('OCR_ARAB_MUSHAF'), *_CALON):
        if j and os.path.isfile(os.path.expanduser(j)):
            return os.path.expanduser(j)
    return None


class Mushaf:
    def __init__(self, jalur):
        with open(jalur, encoding='utf-8') as f:
            self.ayat = [tuple(x) for x in json.load(f)['ayat']]
        self._inti = [inti(t) for _, _, t in self.ayat]
        self._kasar = [kasar(t) for _, _, t in self.ayat]
        self._surah = {}
        self.jumlah_ayat = {}
        for (s, a, _), ti, tk in zip(self.ayat, self._inti, self._kasar):
            if a > self.jumlah_ayat.get(s, 0):
                self.jumlah_ayat[s] = a
            d = self._surah.setdefault(s, [[], []])
            d[0].append(ti)
            d[1].append(tk)
        self._surah = {s: (' '.join(a), ''.join(b)) for s, (a, b) in self._surah.items()}
        self._kata = {}
        for i, ti in enumerate(self._inti):
            for k in set(ti.split()):
                self._kata.setdefault(k, []).append(i)

    def cari(self, frasa):
        """→ [(surah, ayat|None, 'wajar'|'kasar')]; ayat None = melintasi batas ayat."""
        q, qk = inti(frasa), kasar(frasa)
        if not q:
            return []
        hasil = [(s, a, 'wajar') for (s, a, _), ti in zip(self.ayat, self._inti) if q in ti]
        if not hasil and len(qk) >= 4:
            hasil = [(s, a, 'kasar') for (s, a, _), tk in zip(self.ayat, self._kasar) if qk in tk]
        if not hasil:
            hasil = [(s, None, 'wajar') for s, (ti, _) in self._surah.items() if q in ti]
        if not hasil and len(qk) >= 4:
            hasil = [(s, None, 'kasar') for s, (_, tk) in self._surah.items() if qk in tk]
        return hasil

    def terdekat(self, frasa, calon=40):
        """Ayat yang paling menutupi frasa → (surah, ayat, tertutup 0..1, teks) | None."""
        q = inti(frasa)
        hitung = {}
        for k in set(q.split()):
            for i in self._kata.get(k, ()):
                hitung[i] = hitung.get(i, 0) + 1
        terbaik = None
        for i in sorted(hitung, key=hitung.get, reverse=True)[:calon]:
            sm = difflib.SequenceMatcher(None, q, self._inti[i], autojunk=False)
            tutup = sum(b.size for b in sm.get_matching_blocks()) / max(1, len(q))
            if terbaik is None or tutup > terbaik[2]:
                s, a, t = self.ayat[i]
                terbaik = (s, a, tutup, t)
        return terbaik


def _kata_berurutan(kutipan, ayat_teks):
    """True bila tiap kata kutipan (≥2 kata) muncul di ayat dengan urutan yang sama."""
    q = [kasar(k) for k in inti(kutipan).split()]
    sisa = iter(kasar(a) for a in inti(ayat_teks).split())
    # kata mushaf boleh berawalan huruf sambung (وَقَالَ ↔ قَالَ): maks 2 huruf di depan
    sama = lambda k, a: a == k or (a.endswith(k) and len(a) - len(k) <= 2 and len(k) >= 2)
    return len(q) >= 2 and all(any(sama(k, a) for a in sisa) for k in q)


def verifikasi_rujukan(teks, mushaf):
    """Periksa rujukan `[سورة: آية]` apakah nomor ayatnya melebihi jumlah ayat surah di mushaf.
    Bila `mushaf` None, dilewati ([]). Hanya melapor, tidak mengubah teks."""
    if mushaf is None:
        return []
    p = []
    for m in RUJUKAN.finditer(teks):
        nama_raw, angka_raw = m.group(1).strip(), m.group(2).strip()
        no_surah = _cari_nomor_surah(nama_raw)
        if no_surah is None or no_surah not in mushaf.jumlah_ayat:
            continue
        maks_ayat = mushaf.jumlah_ayat[no_surah]
        nomor_list = [ke_angka_int(tok) for tok in re.findall(r'[0-9٠-٩]+', angka_raw)]
        melampaui = [no for no in nomor_list if no is not None and (no < 1 or no > maks_ayat)]
        if melampaui:
            nama_baku = NAMA_SURAH[no_surah - 1]
            p.append(
                f'RUJUKAN AYAT MELEBIHI SURAH: {m.group(0)} — سورة {nama_baku} ({no_surah}) '
                f'hanya memiliki {maks_ayat} ayat'
            )
    return p


def verifikasi(teks, mushaf):
    """Periksa semua ﴿…﴾ dan rujukan `[سورة: آية]` dalam teks → daftar peringatan."""
    p = []
    for m in KUTIP.finditer(teks):
        for potong in re.split(r'[۝*…]|\.\.\.', m.group(1)):   # beberapa ayat; «…» = bagian dilompati
            potong = re.sub(r'[\[\]()،,.…0-9٠-٩]', ' ', potong).strip()
            if len(inti(potong).split()) < 2:
                continue
            # cocok kasar (rasm imla'i di kitab vs Utsmani di mushaf) dianggap ada:
            # melaporkannya membanjiri laporan pada hampir setiap kutipan
            if not mushaf.cari(potong):
                dekat = mushaf.terdekat(potong)
                pesan = f'AYAT TAK ADA DI MUSHAF: ﴿{potong[:60]}﴾'
                if dekat and _kata_berurutan(potong, dekat[3]):
                    # semua KATA kutipan ada di ayat itu, berurutan: kata dilompati, bukan salah baca.
                    # (tingkat kata, bukan huruf: «أَيْنَمَا مَعَدَوْهُ» lolos tingkat huruf di 4:78)
                    pesan = (f'AYAT DIRINGKAS (kata dilompati, cek apakah memang begitu di cetakan) '
                             f'{dekat[0]}:{dekat[1]}: ﴿{potong[:60]}﴾ — mushaf: {dekat[3][:90]}')
                elif dekat and dekat[2] >= 0.6:
                    pesan += f' — terdekat {dekat[0]}:{dekat[1]} ({dekat[2]:.0%}): {dekat[3][:90]}'
                p.append(pesan)
    p.extend(verifikasi_rujukan(teks, mushaf))
    return p
