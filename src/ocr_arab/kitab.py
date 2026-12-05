# -*- coding: utf-8 -*-
"""Baca satu halaman kitab → blok tata letak + matan + hamisy + tepi, dengan daftar peringatan.

`ATURAN_ARAB` dan `SKEMA` (v1) tetap diekspor untuk kompatibilitas pemakai lintas repo.
Pembaca utama kini mendukung `SKEMA_HALAMAN_V2` agar tata letak halaman PDF (judul,
perataan, syair 2 kolom, tabel, hamisy, catatan tepi, posisi nomor halaman) terekam utuh
untuk ekspor Word replika maupun aplikasi lintas platform.
"""
import re

from . import arab, ayat, skema as sk
from .model import baca_json, baca_json_rinci

ATURAN_ARAB = """ATURAN TRANSKRIPSI ARAB (wajib):
1. Salin persis yang tercetak, huruf demi huruf, dari KANAN ke KIRI. Jangan memperbaiki, melengkapi, meringkas, atau menerjemahkan. Salah cetak ikut disalin apa adanya.
2. Harakat: tulis hanya harakat yang tercetak. Jangan memberi harakat pada teks gundul, jangan membuang harakat yang ada. Perhatikan tasydid, tanwin, hamzah, dan titik huruf (ب ت ث ن ي / ج ح خ / ف ق).
3. Jangan melengkapi dari hafalan. Ayat, hadits, dan syair ditulis sebatas yang TERLIHAT di gambar, walau Anda hafal lanjutannya.
4. Angka ditulis seperti cetakan: angka Arab-Indic (٠١٢٣٤٥٦٧٨٩) tetap Arab-Indic. Baca tiap digit dengan teliti (٢/٣, ٥/٠, ٦/٧, ٧/٨ sering tertukar).
5. Kata yang tidak terbaca jelas: tulis bacaan terbaik DI DALAM ⟦…⟧. Yang sama sekali tak terbaca: ⟦؟⟧. Dilarang menebak diam-diam — lebih baik sepuluh tanda ⟦…⟧ daripada satu kata karangan.
6. Kutipan Al-Quran yang di cetakan diapit kurung ayat ditulis di dalam ﴿…﴾.
7. Bila beberapa gambar adalah potongan berurutan dari satu halaman dan baris terbawah satu gambar muncul lagi di atas gambar berikutnya (tumpang tindih), tulis baris itu satu kali.
8. Pakai huruf Arab baku (ي ك ه), tanpa karakter kendali arah, tanpa huruf Latin kecuali memang tercetak."""

_ATURAN_PROFIL = {
    'arab': '',
    'pegon': (
        'ATURAN TAMBAHAN KITAB JAWI / PEGON (Melayu / Jawa):\n'
        '- Pertahankan persis huruf khas Jawi/Pegon seperti چ ڠ ڤ ڬ ݢ ڽ ۏ ی bila tercetak; '
        'jangan mengubahnya menjadi huruf Arab lain.\n'
        '- Pertahankan ejaan Melayu/Jawa lama sebagaimana tercetak; jangan memodernkan ejaan.'
    ),
    'dwibahasa': (
        'ATURAN TAMBAHAN DWIBAHASA (Arab + Indonesia/Latin):\n'
        '- Salin baik teks Arab maupun teks Latin/terjemahan persis sesuai cetakan dan urutannya.'
    ),
    'manuskrip': (
        'ATURAN TAMBAHAN MANUSKRIP / TULISAN TANGAN:\n'
        '- Tulisan tangan/makhthuthat sering tidak memiliki titik lengkap atau ligatur rapat; '
        'setiap kata yang meragukan WAJIB ditaruh di dalam ⟦…⟧ daripada ditebak diam-diam.'
    ),
}

KATEGORI_SAH = sk.KATEGORI_SAH
pisah_matan_inline = sk.pisah_matan_inline

_ATURAN_KATEGORI = {
    'umum': '',
    'matan': (
        'ATURAN KATEGORI MATAN MURNI:\n'
        '- Satu lapisan teks utama (matan); hamisy hanya catatan kaki atau tahqiq.'
    ),
    'matan_syarah': (
        'ATURAN KATEGORI MATAN + SYARAH:\n'
        '- Bedakan matan dan syarah baik pada isi badan (`blok`) maupun isi bingkai/kolom pinggir (`tepi`): '
        'isi field `lapisan` setiap blok dan setiap item `tepi` (`{"teks": ..., "lapisan": ...}`) '
        'dengan "matan" atau "syarah".\n'
        '- Ayat ﴿…﴾ atau teks matan di dalam syarah: pisahkan sebagai blok/item `tepi` tersendiri ("matan") '
        'bila tercetak terpisah (mis. potongan yang disyarah); bila menyatu di dalam kalimat syarah, biarkan di "syarah" — '
        'PERTAHANKAN kurung/penanda matan (﴿…﴾, (…), «…») persis seperti tercetak dan JANGAN memecah paragraf syarah '
        'menjadi blok-blok kecil hanya karena ada ayat/matan di dalamnya.\n'
        '- Syarah bergaya ta\'liq dipecah satu blok per "(قوله …)" atau penanda serupa (قال/أقول/قوله); '
        'jangan menggabungkan seluruh halaman menjadi satu paragraf.'
    ),
    'matan_syarah_hasyiah': (
        'ATURAN KATEGORI MATAN + SYARAH + HASYIAH:\n'
        '- Tiga lapisan ("matan", "syarah", "hasyiah"): isi badan (`blok`) maupun isi bingkai/kolom pinggir (`tepi`) '
        'masing-masing diberi field `lapisan` sesuai isinya (setiap item `tepi` berbentuk `{"teks": ..., "lapisan": ...}`; '
        'letak fisik matan/syarah/hasyiah di badan atau pinggir mengikuti cetakan).\n'
        '- Ayat ﴿…﴾ atau matan yang menyatu di dalam kalimat syarah/tafsir biarkan di "syarah" — '
        'PERTAHANKAN kurung/penanda matan (﴿…﴾, (…), «…») persis seperti tercetak dan JANGAN memecah paragraf syarah '
        'menjadi blok-blok kecil hanya karena ada ayat/matan di dalamnya.\n'
        '- Hasyiah/syarah bergaya ta\'liq dipecah satu blok per "(قوله …)" atau penanda serupa (قال/أقول/قوله); '
        'jangan menggabungkan seluruh halaman menjadi satu paragraf.'
    ),
    'syarah': (
        'ATURAN KATEGORI SYARAH:\n'
        '- Satu lapisan teks utama (syarah); kutipan matan yang disyarah ditandai sebagai blok jenis \'kutipan\'.\n'
        '- Bila matan menyatu di dalam kalimat syarah, pertahankan kurung/penanda matan (﴿…﴾, (…), «…») persis seperti tercetak '
        'dan jangan memecah paragraf syarah karenanya.'
    ),
    'hasyiah': (
        'ATURAN KATEGORI HASYIAH:\n'
        '- Satu lapisan teks utama (hasyiah); kutipan matan/syarah yang dikomentari ditandai sebagai blok jenis \'kutipan\'.'
    ),
    'hadits': (
        'ATURAN KATEGORI KITAB HADITS:\n'
        '- Jaga nomor hadits, sanad, matan hadits, dan takhrij di hamisy; jangan menyingkat sanad.'
    ),
    'mushaf': (
        'ATURAN KATEGORI MUSHAF:\n'
        '- Tandai ayat dengan ﴿…﴾ beserta nomor ayatnya persis cetakan; salin apa adanya tanpa mengganti dari hafalan.'
    ),
}

# Skema v1 — dipertahankan untuk kompatibilitas mundur pemakai lama
SKEMA = {
    'type': 'object',
    'properties': {
        'halaman': {'type': 'string', 'description': 'Nomor halaman buku seperti tercetak, atau string kosong.'},
        'kepala': {'type': 'string', 'description': 'Kepala berjalan (judul kitab/bab di tepi atas), atau string kosong.'},
        'matan': {
            'type': 'array', 'items': {'type': 'string'},
            'description': 'Teks utama, satu butir per paragraf cetakan, urut. Judul/subjudul diawali "## ". '
                           'Syair: satu bait per butir, dua syathr dipisah " *** ".',
        },
        'hamisy': {
            'type': 'array', 'items': {'type': 'string'},
            'description': 'Catatan kaki/hamisy/hasyiyah (di bawah garis atau di tepi), satu butir per catatan, '
                           'nomor catatan ditulis seperti cetakan di awal butir.',
        },
    },
    'required': ['halaman', 'kepala', 'matan', 'hamisy'],
}


_ATURAN_SALAH_CETAK = (
    'ATURAN DUGAAN SALAH CETAK (HANYA MELAPOR):\n'
    '- Tetap salin teks PERSIS seperti tercetak di `blok`/`tepi`/`hamisy` — JANGAN mengoreksi teks utama.\n'
    '- Isi field opsional `dugaan_salah_cetak` (daftar objek `{tertulis, usulan, alasan, lokasi}`) HANYA untuk kata '
    'yang TERBACA JELAS di gambar tetapi jelas salah cetak penerbit / tidak bermakna dalam bahasa Arab.\n'
    '- JANGAN masukkan variasi ejaan/rasm/kitabah lama (seperti ى/ي di akhir kata, penulisan hamzah ا/أ/إ/ئ/ؤ, '
    'ta marbuthah/ha, atau qiraat yang sah) dan JANGAN masukkan kata yang tidak terbaca jelas di gambar '
    '(kata ragu/buram tetap ditandai ⟦…⟧, bukan salah cetak).\n'
    '- Cantumkan `lokasi` berupa `blok`/`tepi`/`hamisy` + potongan konteks singkat. Jika tidak ada yang jelas salah cetak, kosongkan `[]`.'
)


ATURAN_TATA_LETAK = """ATURAN TATA LETAK & PEMISAHAN BLOK:
- 'halaman': nomor halaman buku persis cetakan (kosong jika tidak ada). Catat posisinya di 'tata_letak.posisi_nomor'.
- 'kepala': kepala berjalan di tepi atas (kosong jika tidak ada).
- 'blok': isi utama berurutan atas→bawah (dan kanan→kiri jika 2 kolom):
  • 'judul' / 'subjudul': judul kitab, bab, atau fashl; isi 'rata' ('tengah' bila di tengah, 'kanan' bila rata kanan).
  • 'paragraf': satu butir per paragraf cetakan; 'rata' biasanya 'rata_kanan_kiri' (atau 'tengah'/'kanan' jika memang begitu di cetakan).
  • 'syair': satu bait per butir; isi 'shadr' (belahan kanan) dan 'ajuz' (belahan kiri), kosongkan 'teks'.
  • 'tabel': isi 'baris_tabel' (daftar baris, tiap baris = daftar sel dari KANAN ke KIRI), kosongkan 'teks'.
  • 'kutipan': blok kutipan/basmalah/doa tersendiri yang menjorok atau berbingkai.
  • 'pemisah': garis/ornamen pemisah antar bagian (kosongkan 'teks').
- 'hamisy': catatan kaki di bawah garis pemisah halaman, satu butir per catatan, nomor catatan di awal butir. Tanda rujukan di matan, mis. (١), tetap ditulis di tempatnya.
- 'tepi': catatan pinggir / hasyiyah di samping kanan atau kiri badan utama (kosongkan [] jika tidak ada).
- Bila ada kata sambung tunggal di pojok kiri bawah halaman kitab lama (ta'qibah/catchword), JANGAN digabungkan ke kalimat akhir paragraf.
- Halaman kosong / tanpa teks: set tata_letak.jenis='kosong' dan kosongkan semua daftar."""


def prompt(
    konteks='', jumlah_gambar=1, profil='arab', tata_letak=True, kategori='umum', tandai_salah_cetak=False,
    audit='',
):
    """audit: blok instruksi tambahan untuk baca ulang terarah (`ocr-arab ulang`); kosong = prompt biasa."""
    kepala = 'Anda penyalin naskah Arab yang sangat teliti.'
    if konteks:
        kepala += f' Kitab: {konteks}.'
    bagian = [x for x in (_ATURAN_PROFIL.get(profil, ''), _ATURAN_KATEGORI.get(kategori, ''),
                          _ATURAN_SALAH_CETAK if tandai_salah_cetak else '', audit) if x]
    blok_tambahan = ('\n\n' + '\n\n'.join(bagian)) if bagian else ''

    if not tata_letak:
        return f"""{kepala}
Transkripsikan satu halaman berikut ({jumlah_gambar} gambar, urut atas→bawah).

{ATURAN_ARAB}{blok_tambahan}

PEMISAHAN:
- 'matan' = teks utama halaman. 'hamisy' = catatan kaki di bawah garis pemisah dan catatan di tepi halaman.
- Tanda rujukan catatan kaki di dalam matan, mis. (١), ditulis di tempatnya.
- Halaman tanpa teks: semua daftar kosong.
Kembalikan JSON sesuai skema."""

    return f"""{kepala}
Transkripsikan satu halaman berikut ({jumlah_gambar} gambar, urut atas→bawah) dengan mempertahankan TATA LETAK aslinya.

{ATURAN_ARAB}{blok_tambahan}

{ATURAN_TATA_LETAK}
Kembalikan JSON valid sesuai skema."""


def ekspor_kontrak():
    """Bangun kontrak JSON deterministik (aturan, skema, templat prompt) untuk pemakai lintas bahasa/aplikasi."""
    from . import __version__

    return {
        'versi_kontrak': 1,
        'versi_paket': __version__,
        'versi_skema': sk.VERSI_SKEMA,
        'kategori_sah': list(sk.KATEGORI_SAH),
        'kategori_berlapis': list(sk.KATEGORI_BERLAPIS),
        'profil_sah': list(sk.PROFIL_SAH),
        'lapisan_sah': list(sk.LAPISAN_SAH),
        'penanda_matan_sah': list(sk.PENANDA_MATAN_SAH),
        'aturan_arab': ATURAN_ARAB,
        'aturan_profil': dict(_ATURAN_PROFIL),
        'aturan_kategori': dict(_ATURAN_KATEGORI),
        'aturan_tata_letak': ATURAN_TATA_LETAK,
        'aturan_salah_cetak': _ATURAN_SALAH_CETAK,
        'templat_prompt': {
            'tata_letak': prompt(konteks='{{KONTEKS}}', jumlah_gambar='{{JUMLAH_GAMBAR}}', tata_letak=True),
            'tata_letak_tanpa_konteks': prompt(konteks='', jumlah_gambar='{{JUMLAH_GAMBAR}}', tata_letak=True),
            'sederhana': prompt(konteks='{{KONTEKS}}', jumlah_gambar='{{JUMLAH_GAMBAR}}', tata_letak=False),
            'sederhana_tanpa_konteks': prompt(konteks='', jumlah_gambar='{{JUMLAH_GAMBAR}}', tata_letak=False),
        },
        'skema_halaman': {
            'bawaan': {k: sk.skema_halaman(k, tandai_salah_cetak=False) for k in sk.KATEGORI_SAH},
            'dengan_salah_cetak': {k: sk.skema_halaman(k, tandai_salah_cetak=True) for k in sk.KATEGORI_SAH},
        },
    }


def _gabung(d):
    return sk.teks_penuh_halaman(d)


def _ekstrak_matan_inline_teks(teks, penanda_matan='otomatis', kategori='umum', lapisan=None):
    return [
        seg
        for jenis, seg in sk.pisah_matan_inline(teks, penanda=penanda_matan, kategori=kategori, lapisan=lapisan)
        if jenis == 'matan'
    ]


def teks_matan_halaman(d, penanda_matan='otomatis', kategori='umum'):
    """Daftar teks matan/blok utama halaman (tanpa hamisy, tepi, kepala, nomor halaman, atau pemisah).
    Jika ada blok yang membawa field `lapisan`, ambil blok `lapisan == 'matan'` ditambah segmen matan inline
    dari blok/tepi syarah/hasyiah sesuai `penanda_matan`."""
    bagian = []
    ada_lapisan = False
    if d.get('blok'):
        ada_lapisan = any(b.get('lapisan') in sk.LAPISAN_SAH for b in d['blok'])
        for b in d['blok']:
            jenis = b.get('jenis')
            if jenis == 'pemisah':
                continue
            lap = b.get('lapisan')
            if jenis == 'syair':
                s = ' '.join(x for x in (b.get('shadr', ''), b.get('ajuz', '')) if x)
                if not s:
                    continue
                if not ada_lapisan or lap == 'matan':
                    bagian.append(s)
                elif penanda_matan != 'tidak':
                    bagian.extend(_ekstrak_matan_inline_teks(s, penanda_matan, kategori, lap))
            elif jenis == 'tabel':
                for row in b.get('baris_tabel', []):
                    s = ' '.join(c for c in row if c)
                    if not s:
                        continue
                    if not ada_lapisan or lap == 'matan':
                        bagian.append(s)
                    elif penanda_matan != 'tidak':
                        bagian.extend(_ekstrak_matan_inline_teks(s, penanda_matan, kategori, lap))
            else:
                t = b.get('teks', '')
                if not t:
                    continue
                if not ada_lapisan or lap == 'matan':
                    bagian.append(t)
                elif penanda_matan != 'tidak':
                    bagian.extend(_ekstrak_matan_inline_teks(t, penanda_matan, kategori, lap))
    else:
        bagian.extend(x for x in (d.get('matan', []) or []) if str(x).strip() not in ('---', '***', '___'))
    for t in d.get('tepi') or []:
        lap_t = sk.lapisan_tepi(t)
        teks_t = sk.teks_tepi(t)
        if not teks_t:
            continue
        if lap_t == 'matan':
            bagian.append(teks_t)
        elif penanda_matan != 'tidak' and (ada_lapisan or lap_t is not None or kategori != 'umum' or penanda_matan != 'otomatis'):
            bagian.extend(_ekstrak_matan_inline_teks(teks_t, penanda_matan, kategori, lap_t))
    return bagian


_teks_matan_halaman = teks_matan_halaman
hitung_matan_inline_halaman = sk.hitung_matan_inline_halaman


_HIASAN_NOMOR = re.compile(r'[\s\-–—_.,:/()\[\]«»⟦⟧صصفحة]+')


def _nomor_halaman_int(teks):
    """Ekstrak nomor halaman bulat dari teks nomor halaman cetak (termasuk angka di dalam ⟦…⟧), atau None bila bukan angka."""
    bersih = _HIASAN_NOMOR.sub('', str(teks or ''))
    if not bersih or len(bersih) > 5:
        return None
    return arab.ke_angka_int(bersih)


def periksa_kontinuitas_halaman(daftar_entri):
    """Periksa urutan nomor halaman antar berkas JSON (loncat, mundur, ganda, termasuk nomor ragu ⟦…⟧).
    Hanya MELAPOR, tidak mengubah nomor halaman."""
    peringatan = []
    prev = None          # (idx, nama, no, ragu)
    terlihat = {}        # no -> (nama pertama, ragu)
    for idx, e in enumerate(daftar_entri):
        nama = e.get('nama') or f'halaman#{idx + 1}'
        raw_hal = str(e.get('halaman', '') or '')
        ragu = '⟦' in raw_hal or '⟧' in raw_hal
        no = _nomor_halaman_int(raw_hal)
        if no is None:
            if ragu:
                peringatan.append(
                    f'NOMOR HALAMAN TAK TERBACA (ragu): {nama} ({raw_hal.strip()})'
                )
            continue
        label_cur = f'{no} [ragu]' if ragu else f'{no}'
        if no in terlihat:
            nama_awal, ragu_awal = terlihat[no]
            suf_awal = ' [ragu]' if ragu_awal else ''
            peringatan.append(
                f'NOMOR HALAMAN GANDA: {nama} bernomor {label_cur} (sudah muncul di {nama_awal}{suf_awal})'
            )
        elif prev is not None:
            prev_idx, prev_nama, prev_no, prev_ragu = prev
            label_prev = f'{prev_no} [ragu]' if prev_ragu else f'{prev_no}'
            selisih_idx = idx - prev_idx
            if no < prev_no:
                peringatan.append(
                    f'NOMOR HALAMAN MUNDUR: {prev_nama} ({label_prev}) → {nama} ({label_cur})'
                )
            elif no > prev_no + selisih_idx:
                if selisih_idx == 1:
                    peringatan.append(
                        f'NOMOR HALAMAN LONCAT: {prev_nama} ({label_prev}) → {nama} ({label_cur}) '
                        f'(hilang {no - prev_no - 1} halaman)'
                    )
                else:
                    peringatan.append(
                        f'NOMOR HALAMAN LONCAT: {prev_nama} ({label_prev}) → {nama} ({label_cur}) '
                        f'(selisih +{no - prev_no}, melewati {selisih_idx - 1} halaman tanpa nomor)'
                    )
        terlihat.setdefault(no, (nama, ragu))
        prev = (idx, nama, no, ragu)
    return peringatan


def _panggil_baca(baca, gambar, p, skema_pakai, model, resolusi, thinking_level):
    """Panggil callable `baca`: dukung baik baca_json_rinci maupun mock/callable sederhana."""
    if baca is baca_json:
        return baca_json_rinci(
            gambar, p, skema_pakai, model=model, resolusi=resolusi, thinking_level=thinking_level,
        )
    if baca is baca_json_rinci:
        return baca_json_rinci(
            gambar, p, skema_pakai, model=model, resolusi=resolusi, thinking_level=thinking_level,
        )
    hasil = baca(gambar, p, skema_pakai, model=model)
    if isinstance(hasil, tuple) and len(hasil) == 2 and isinstance(hasil[0], dict):
        return hasil
    return hasil, None


def _mushaf_untuk_kategori(mushaf, kategori):
    if mushaf is not None or kategori != 'mushaf':
        return mushaf
    jalur = ayat.cari_berkas()
    return ayat.Mushaf(jalur) if jalur else None


def _peringatan_salah_cetak(d):
    hasil = []
    for item in d.get('dugaan_salah_cetak') or []:
        if not isinstance(item, dict) or not item.get('tertulis'):
            continue
        alasan = item.get('alasan') or 'dugaan salah cetak'
        usulan = item.get('usulan') or '؟'
        lokasi = f" [{item['lokasi']}]" if item.get('lokasi') else ''
        hasil.append(f"DUGAAN SALAH CETAK: tertulis «{item['tertulis']}» → mungkin «{usulan}» ({alasan}){lokasi}")
    return hasil


def periksa_halaman(d, mushaf=None, profil='arab', kategori='umum'):
    """Jalankan ulang semua pemeriksa deterministik atas dict halaman (tanpa API).
    Mempertahankan catatan `BEDA BACA` yang sudah ada dari bacaan kedua."""
    mushaf = _mushaf_untuk_kategori(mushaf, kategori)
    teks = _gabung(d)
    peringatan = arab.periksa(teks, profil=profil)
    peringatan += arab.periksa_catatan_kaki(_teks_matan_halaman(d), d.get('hamisy') or [])
    if mushaf is not None:
        peringatan += ayat.verifikasi(teks, mushaf)
    elif kategori == 'mushaf':
        peringatan.append(
            'PERINGATAN KERAS (MUSHAF): data mushaf digital tidak ditemukan — '
            'ayat.verifikasi wajib dijalankan untuk kategori mushaf'
        )
    peringatan += _peringatan_salah_cetak(d)
    for s in d.get('selisih') or []:
        peringatan.append(
            f"BEDA BACA ({s['jenis']}) setelah «{s['sebelum']}»: «{s['a']}» ↔ «{s['b']}»"
        )
    return peringatan


def baca_halaman(
    gambar,
    model=None,
    kedua=None,
    konteks='',
    mushaf=None,
    baca=baca_json,
    sumber=None,
    profil='arab',
    resolusi='high',
    thinking_level=None,
    tata_letak=True,
    kategori='umum',
    tandai_salah_cetak=False,
    audit='',
):
    """gambar: daftar citra siap-baca satu halaman. kedua: model bacaan kedua (None = sekali baca).
    → dict halaman JSON v2 (kompatibel v1: selalu memuat halaman, kepala, matan, hamisy, peringatan)."""
    mushaf = _mushaf_untuk_kategori(mushaf, kategori)
    skema_pakai = sk.skema_halaman(kategori, tandai_salah_cetak=tandai_salah_cetak) if tata_letak else SKEMA
    p = prompt(
        konteks, len(gambar), profil=profil, tata_letak=tata_letak,
        kategori=kategori, tandai_salah_cetak=tandai_salah_cetak, audit=audit,
    )
    raw, meta = _panggil_baca(baca, gambar, p, skema_pakai, model, resolusi, thinking_level)
    d = sk.normalisasi_halaman(raw, profil=profil, sumber=sumber, meta=meta)
    teks = _gabung(d)
    peringatan = arab.periksa(teks, profil=profil)
    peringatan += arab.periksa_catatan_kaki(_teks_matan_halaman(d), d.get('hamisy') or [])
    if mushaf is not None:
        peringatan += ayat.verifikasi(teks, mushaf)
    elif kategori == 'mushaf':
        peringatan.append(
            'PERINGATAN KERAS (MUSHAF): data mushaf digital tidak ditemukan — '
            'ayat.verifikasi wajib dijalankan untuk kategori mushaf'
        )
    peringatan += _peringatan_salah_cetak(d)
    if (meta or {}).get('cadangan_dari'):
        # terlihat di laporan & terpilih `ocr-arab ulang` untuk dibaca ulang model utama setelah pulih
        peringatan.insert(0, f"DIBACA MODEL CADANGAN ({meta.get('model')}): model utama {meta['cadangan_dari']} "
                             f"gagal — {str(meta.get('alasan_cadangan', ''))[:160]}")
    if kedua:
        raw2, meta2 = _panggil_baca(baca, gambar, p, skema_pakai, kedua, resolusi, thinking_level)
        d2 = sk.normalisasi_halaman(raw2, profil=profil)
        teks2 = _gabung(d2)
        selisih = arab.banding(teks, teks2)
        d['selisih'] = selisih
        if selisih:
            d['bacaan_kedua'] = {
                'model': (meta2 or {}).get('model') or kedua,
                'blok': d2['blok'],
                'matan': d2['matan'],
                'hamisy': d2['hamisy'],
                'tepi': d2['tepi'],
            }
        for s in selisih:
            peringatan.append(
                f"BEDA BACA ({s['jenis']}) setelah «{s['sebelum']}»: «{s['a']}» ↔ «{s['b']}»"
            )
    d['peringatan'] = peringatan
    return d


def _tandai_matan_inline_md(teks, penanda_matan='otomatis', kategori='umum', lapisan=None):
    if not teks or penanda_matan == 'tidak' or lapisan == 'matan':
        return teks
    if kategori == 'umum' and penanda_matan == 'otomatis' and lapisan is None:
        return teks
    segmen = sk.pisah_matan_inline(teks, penanda=penanda_matan, kategori=kategori, lapisan=lapisan)
    return ''.join(f'**{s}**' if j == 'matan' else s for j, s in segmen)


def ke_markdown(nama, d, penanda_matan='otomatis', kategori='umum'):
    baris = [f'<!-- {nama}' + (f' · hal. {d["halaman"]}' if d.get('halaman') else '') + ' -->']
    if d.get('kepala'):
        baris.append(f'<!-- kepala: {d["kepala"]} -->')
    baris.append('')
    blok = sk.blok_dari_halaman(d)
    for b in blok:
        jenis = b.get('jenis', 'paragraf')
        lapisan = b.get('lapisan')
        if lapisan in sk.LAPISAN_SAH and jenis != 'pemisah':
            baris.append(f'<!-- lapisan: {lapisan} -->')
        if jenis == 'judul':
            baris += [f'## {b["teks"]}', '']
        elif jenis == 'subjudul':
            baris += [f'### {b["teks"]}', '']
        elif jenis == 'syair':
            baris += [f'{b.get("shadr", "")} *** {b.get("ajuz", "")}'.strip(), '']
        elif jenis == 'tabel':
            rows = b.get('baris_tabel', [])
            if rows:
                lebar = max(len(r) for r in rows)
                for idx, r in enumerate(rows):
                    sel = r + [''] * (lebar - len(r))
                    baris.append('| ' + ' | '.join(sel) + ' |')
                    if idx == 0:
                        baris.append('| ' + ' | '.join(['---'] * lebar) + ' |')
                baris.append('')
        elif jenis == 'kutipan':
            teks_k = _tandai_matan_inline_md(b['teks'], penanda_matan, kategori, lapisan)
            if lapisan == 'matan':
                teks_k = f'**{teks_k}**'
            elif lapisan == 'hasyiah':
                teks_k = f'<small>{teks_k}</small>'
            baris += [f'> {teks_k}', '']
        elif jenis == 'pemisah':
            baris += ['***', '']
        else:
            teks_p = _tandai_matan_inline_md(b.get('teks', ''), penanda_matan, kategori, lapisan)
            if lapisan == 'matan':
                teks_p = f'**{teks_p}**'
            elif lapisan == 'hasyiah':
                teks_p = f'<small>{teks_p}</small>'
            baris += [teks_p, '']
    if d.get('tepi'):
        baris += ['<!-- catatan tepi -->', '']
        for t in d['tepi']:
            lap = sk.lapisan_tepi(t)
            teks_t = _tandai_matan_inline_md(sk.teks_tepi(t), penanda_matan, kategori, lap)
            if lap:
                baris.append(f'<!-- lapisan: {lap} -->')
            if lap == 'matan':
                teks_t = f'**{teks_t}**'
            elif lap == 'hasyiah':
                teks_t = f'<small>{teks_t}</small>'
            baris += [f'> {teks_t}', '']
    if d.get('hamisy'):
        baris += ['---', '']
        for c in d['hamisy']:
            baris += [c, '']
    return '\n'.join(baris)


def ke_teks(nama, d):
    """Teks polos bersih (tanpa komentar HTML Markdown) — mudah ditempel ke editor mana pun."""
    baris = []
    if d.get('kepala') or d.get('halaman'):
        tajuk = ' — '.join(x for x in (d.get('kepala', ''), d.get('halaman', '')) if x)
        baris += [f'[{tajuk}]', '']
    for b in sk.blok_dari_halaman(d):
        jenis = b.get('jenis', 'paragraf')
        if jenis == 'syair':
            baris.append(f'{b.get("shadr", "")}   ***   {b.get("ajuz", "")}'.strip())
        elif jenis == 'tabel':
            for r in b.get('baris_tabel', []):
                baris.append('\t'.join(r))
        elif jenis == 'pemisah':
            baris.append('──────────')
        else:
            baris.append(b.get('teks', ''))
        baris.append('')
    if d.get('tepi'):
        baris.append('[هامش جانبي]')
        baris.extend(sk.teks_tepi(t) for t in d['tepi'])
        baris.append('')
    if d.get('hamisy'):
        baris.append('──────────')
        baris.extend(d['hamisy'])
        baris.append('')
    return '\n'.join(baris).strip() + '\n'
