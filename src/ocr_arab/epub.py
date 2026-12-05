# -*- coding: utf-8 -*-
"""EPUB 3 Fixed-Layout (`epub-fxl`) dan sidecar `fxl-json` — Kontrak EPUB FXL v1 (`docs/KONTRAK-EPUB-FXL.md`).

Satu halaman EPUB = citra halaman 1:1 + lapisan teks transparan per baris, sehingga PDF/scan bisa dipilih,
dicari, dan diterjemahkan seperti EPUB tanpa mengubah tata letak cetaknya.

- Deterministik, tanpa jaringan, tanpa PyMuPDF (akses PDF hanya lewat `pdf.py`).
- Tidak membetulkan bacaan: teks hanya dipindahkan ke baris; tak ada kata yang hilang, berubah, atau
  bertukar urutan.
- Hasil OCR (JSON v2) tidak membawa koordinat, jadi posisi barisnya DITAKSIR dari citra halaman
  (`taksir_baris_halaman`) dan selalu berlabel `ocr-taksiran`. Angka ukur dan batasnya ada di kontrak.
"""
import hashlib
import io
import json
import os
import re
import unicodedata
import zipfile
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from PIL import Image

from . import __version__, skema as sk

FORMAT_SIDECAR = sk.FORMAT_SIDECAR_FXL
VERSI_KONTRAK = 1
LABEL_UNVERIFIED = 'Unverified — Bukan Tashih'
SUMBER_TEKS_SAH = ('pdf', 'ocr-taksiran', 'kosong')
SISI_MAKS_CITRA = 2200
KUALITAS_JPG = 82
UKURAN_CADANGAN_PT = (498.9, 708.66)        # B5, hanya bila halaman tak punya ukuran maupun citra
_TANGGAL_ZIP = (1980, 1, 1, 0, 0, 0)
# Huruf Arab untuk menimbang arah buku (kontrak Bagian 2): tanpa harakat, angka, dan tanda baca.
_HURUF_ARAB_RE = re.compile('[' + ''.join(f'{chr(a)}-{chr(b)}' for a, b in (
    (0x0621, 0x064A), (0x0671, 0x06D3), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))) + ']')
_KONTROL_XML_RE = re.compile('[' + ''.join(f'{chr(a)}-{chr(b)}' for a, b in (
    (0x00, 0x08), (0x0B, 0x0C), (0x0E, 0x1F), (0xFFFE, 0xFFFF))) + ']')

# ---------------------------------------------------------------------------
# Taksiran posisi baris pada citra halaman (kode acuan kontrak, terukur 27 Nov 2026)
# ---------------------------------------------------------------------------

LEBAR_KERJA = 1000
LEBAR_MIRING = 500
_ARAB_RE = re.compile('[' + ''.join(f'{chr(a)}-{chr(b)}' for a, b in (
    (0x0600, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))) + ']')


def _ambang_otsu(hist):
    total = sum(hist)
    jumlah = sum(i * n for i, n in enumerate(hist))
    jumlah_b = berat_b = 0
    terbaik, ambang = -1.0, 127
    for i in range(256):
        berat_b += hist[i]
        if berat_b == 0:
            continue
        berat_f = total - berat_b
        if berat_f == 0:
            break
        jumlah_b += i * hist[i]
        rata_b = jumlah_b / berat_b
        rata_f = (jumlah - jumlah_b) / berat_f
        var = berat_b * berat_f * (rata_b - rata_f) ** 2
        if var > terbaik:
            terbaik, ambang = var, i
    return ambang


def _median(nilai):
    s = sorted(nilai)
    return s[len(s) // 2] if s else 0


def _biner(abu):
    """Citra abu → citra biner (255 = tinta) atau None bila halaman kosong / citra gelap-terbalik."""
    hist = abu.histogram()
    ambang = _ambang_otsu(hist)
    gelap = sum(hist[:ambang + 1])
    if gelap == 0 or gelap > 0.5 * abu.size[0] * abu.size[1]:
        return None
    return abu.point(lambda v: 255 if v <= ambang else 0)


def _profil_tinta(biner):
    """→ (jumlah piksel tinta tiap baris, daftar baris garis mendatar panjang). Baris garis mendatar
    (pemisah hamisy / bingkai) dinolkan agar tidak dihitung sebagai teks."""
    w, h = biner.size
    data = biner.tobytes()
    garis_panjang = int(w * 0.22)
    tinta, garis = [], []
    for y in range(h):
        baris = data[y * w:(y + 1) * w]
        n = baris.count(b'\xff')
        if n >= garis_panjang and max(len(s) for s in baris.split(b'\x00')) >= garis_panjang:
            n = 0
            garis.append(y)
        tinta.append(n)
    return tinta, garis


def taksir_miring(abu):
    """Taksir sudut miring halaman (derajat, −2..2) = sudut rotasi yang membuat profil baris paling tajam."""
    w0, h0 = abu.size
    skala = min(1.0, LEBAR_MIRING / w0)
    kecil = abu.resize((max(8, round(w0 * skala)), max(8, round(h0 * skala))), Image.BOX) if skala < 1.0 else abu
    b = _biner(kecil)
    if b is None:
        return 0.0

    def tajam(sudut):
        r = b.rotate(sudut, resample=Image.NEAREST, fillcolor=0) if sudut else b
        t, _ = _profil_tinta(r)
        return sum((t[i + 1] - t[i]) ** 2 for i in range(len(t) - 1))

    terbaik, nilai = 0.0, tajam(0.0)
    for i in range(-8, 9):
        s = i * 0.25
        if s and (v := tajam(s)) > nilai * 1.02:
            terbaik, nilai = s, v
    dasar = terbaik
    for i in range(-4, 5):
        s = dasar + i * 0.05
        if i and (v := tajam(s)) > nilai:
            terbaik, nilai = s, v
    return round(terbaik, 2)


def _pitch_lokal(t, lo=8):
    """Jarak antarbaris sebuah gumpalan = periode TERKECIL yang signifikan pada autokorelasi profil
    tintanya (kelipatan periode diabaikan). None bila gumpalan terlalu pendek / tak berperiode."""
    n = len(t)
    hi = min(int(0.75 * n), n - 2)
    if n < 36 or hi <= lo + 1:
        return None
    rata = sum(t) / n
    x = [v - rata for v in t]
    r0 = sum(v * v for v in x)
    if r0 <= 0:
        return None
    r = [1.0] + [sum(a * b for a, b in zip(x, x[lag:])) / r0 for lag in range(1, hi + 1)]
    puncak = [k for k in range(lo, hi) if r[k] > 0 and r[k] > r[k - 1] and r[k] >= r[k + 1]]
    if not puncak:
        return None
    r_maks = max(r[k] for k in puncak)
    if r_maks < 0.15:
        return None
    return next(k for k in puncak if r[k] >= 0.45 * r_maks)


def _halus(t, jendela):
    jendela = max(1, int(jendela)) | 1
    if jendela <= 1:
        return [float(v) for v in t]
    s, kum = [], [0.0]
    for v in t:
        kum.append(kum[-1] + v)
    r, n = jendela // 2, len(t)
    for i in range(n):
        a, b = max(0, i - r), min(n, i + r + 1)
        s.append((kum[b] - kum[a]) / (b - a))
    return s


def deteksi_pita(im, luruskan=True):
    """Citra halaman → daftar pita baris teks `[kiri, atas, kanan, bawah]` ternormalisasi 0..1."""
    return analisis_citra(im, luruskan=luruskan)['pita']


def analisis_citra(im, luruskan=True):
    """Citra halaman → {'pita': [[kiri, atas, kanan, bawah]…] ternormalisasi 0..1 urut atas→bawah,
    'garis': [y…] posisi garis mendatar panjang (pemisah hamisy/bingkai) ternormalisasi, 'miring': derajat}.
    Kebal garis bingkai vertikal, garis mendatar, bintik, baris berharakat yang saling menempel, dan
    kemiringan scan sampai ±2°."""
    kosong = {'pita': [], 'garis': [], 'miring': 0.0}
    abu = im.convert('L')
    w0, h0 = abu.size
    if w0 < 8 or h0 < 8:
        return kosong
    skala = min(1.0, LEBAR_KERJA / w0)
    if skala < 1.0:
        abu = abu.resize((max(8, round(w0 * skala)), max(8, round(h0 * skala))), Image.BOX)
    sudut = taksir_miring(abu) if luruskan else 0.0
    if sudut:
        abu = abu.rotate(sudut, resample=Image.BILINEAR, fillcolor=255)
    w, h = abu.size
    biner = _biner(abu)
    if biner is None:
        return kosong

    # 1) buang kolom garis bingkai vertikal (tinta menerus ≥ 45% tinggi halaman)
    kolom = biner.resize((w, 1), Image.BOX).tobytes()
    x = 0
    while x < w:
        if kolom[x] >= 115:                         # 0.45 * 255
            x1 = x
            while x1 + 1 < w and kolom[x1 + 1] >= 115:
                x1 += 1
            biner.paste(0, (max(0, x - 2), 0, min(w, x1 + 3), h))
            x = x1 + 1
        else:
            x += 1

    tinta, baris_garis = _profil_tinta(biner)
    min_tinta = max(2, int(w * 0.003))
    garis = []
    for y in baris_garis:                           # satukan baris garis yang berurutan → satu garis
        if not garis or y - garis[-1][1] > 2:
            garis.append([y, y])
        else:
            garis[-1][1] = y
    garis = [round((a + b) / 2 / h, 5) for a, b in garis]

    # 2) gumpalan = deret baris bertinta yang dipisah baris kosong (celah ≤ 2 baris dianggap menyatu)
    gumpal, y0 = [], None
    for y, n in enumerate(tinta + [0]):
        if n >= min_tinta and y0 is None:
            y0 = y
        elif n < min_tinta and y0 is not None:
            if gumpal and y0 - gumpal[-1][1] <= 2:
                gumpal[-1][1] = y
            else:
                gumpal.append([y0, y])
            y0 = None
    if not gumpal:
        return dict(kosong, garis=garis, miring=sudut)
    tinggi_med = _median([b - a for a, b in gumpal if b - a >= 6]) or _median([b - a for a, b in gumpal])

    # 3) serpihan tipis (harakat/titik lepas) disatukan ke gumpalan terdekat; yang terpencil & kecil dibuang
    rapi = []
    dekat = max(2, 0.12 * tinggi_med)
    for i, (a, b) in enumerate(gumpal):
        if b - a >= 0.30 * tinggi_med:
            rapi.append([a, b])
            continue
        celah_atas = a - rapi[-1][1] if rapi else 10 ** 6
        celah_bawah = gumpal[i + 1][0] - b if i + 1 < len(gumpal) else 10 ** 6
        if celah_atas <= dekat and celah_atas <= celah_bawah:
            rapi[-1][1] = b
        elif celah_bawah <= dekat:
            gumpal[i + 1][0] = a
        elif b - a >= 6:
            rapi.append([a, b])

    # 4) jarak antarbaris tiap gumpalan (matan dan hamisy berbeda ukuran huruf): autokorelasi profilnya
    #    sendiri; gumpalan pendek meminjam dari gumpalan terdekat yang punya.
    lokal = [_pitch_lokal(tinta[a:b]) for a, b in rapi]
    punya = [i for i, p in enumerate(lokal) if p]
    pita_y = []
    for i, (a, b) in enumerate(rapi):
        tinggi = b - a
        p, pinjam = lokal[i], False
        if not p and punya:
            tengah = (a + b) / 2
            j = min(punya, key=lambda k: abs((rapi[k][0] + rapi[k][1]) / 2 - tengah))
            p, pinjam = lokal[j], True
        if not p or tinggi < (1.7 if pinjam else 1.4) * p:
            pita_y.append((a, b))
            continue
        # 5) puncak profil halus = inti baris; puncak lemah yang dekat puncak kuat = harakat, bukan baris
        s = _halus(tinta[a:b], max(3, int(0.2 * p)))
        harap = max(1, int(round(tinggi / p)))     # jumlah baris yang dituntut tinggi gumpalan
        lokal_maks = [k for k in range(len(s)) if s[k] >= s[max(0, k - 1)] and s[k] >= s[min(len(s) - 1, k + 1)]]
        puncak = []
        for amb in ((0.30, 0.15, 0.06) if pinjam else (0.15, 0.06)):
            puncak = []
            for k in sorted((k for k in lokal_maks if s[k] >= amb * max(s)), key=lambda k: -s[k]):
                if all(abs(k - j) >= 0.6 * p for j in puncak):
                    puncak.append(k)
            if len(puncak) >= harap:
                break
        puncak.sort()
        if len(puncak) <= 1:
            pita_y.append((a, b))
            continue
        potong = [0]
        for k, j in zip(puncak, puncak[1:]):
            tengah = (k + j) / 2
            potong.append(min(range(k + 1, j), key=lambda y: (s[y], abs(y - tengah))) if j > k + 1 else j)
        potong.append(tinggi)
        pita_y.extend((a + potong[k], a + potong[k + 1]) for k in range(len(potong) - 1))

    # 6) rentang mendatar tinta tiap pita: kolom bertinta ≥ 2 piksel (bintik tunggal diabaikan)
    hasil = []
    for a, b in pita_y:
        if b - a < 2:
            continue
        kol = biner.crop((0, a, w, b)).resize((w, 1), Image.BOX).tobytes()
        amb_kol = min(254, int(255 * 1.5 / (b - a)))
        terisi = [x for x in range(w) if kol[x] > amb_kol]
        if not terisi:
            continue
        x0, x1 = max(0, terisi[0] - 1), min(w, terisi[-1] + 2)
        if x1 - x0 < 0.01 * w:
            continue
        hasil.append([round(x0 / w, 5), round(a / h, 5), round(x1 / w, 5), round(b / h, 5)])
    return {'pita': hasil, 'garis': garis, 'miring': sudut}


BOBOT_LATIN = 1.7      # terukur 27 Nov 2026: huruf Latin memakan ±1,7× kapasitas pita per karakter dibanding Arab


def lebar_teks(teks):
    """Taksiran lebar teks dalam satuan huruf Arab: harakat/tanda penggabung = 0, huruf/angka Latin =
    `BOBOT_LATIN`, selebihnya (huruf Arab, spasi, tanda baca) = 1."""
    total = 0.0
    for c in teks:
        if unicodedata.combining(c):
            continue
        total += BOBOT_LATIN if (c.isascii() and c.isalnum()) or 0x00C0 <= ord(c) <= 0x024F else 1.0
    return total


def blok_visual_halaman(d):
    """Halaman JSON v2 → daftar teks blok dalam urutan tampil atas→bawah (tanpa `tepi`)."""
    atas, bawah, _ = zona_halaman(d)
    return atas + bawah


def zona_halaman(d):
    """Halaman JSON v2 → (blok_atas, blok_bawah, tepi): teks di atas garis hamisy (kepala + isi utama),
    teks di bawah garis (hamisy + nomor bawah), dan catatan tepi (tanpa posisi baris)."""
    tata = d.get('tata_letak') or {}
    posisi = str(tata.get('posisi_nomor') or 'tidak_ada')
    nomor = str(d.get('halaman') or '').strip()
    kepala = str(d.get('kepala') or '').strip()
    atas = ' '.join(x for x in (kepala, nomor if posisi.startswith('atas') else '') if x)
    bagian = [atas] if atas else []
    for b in d.get('blok') or []:
        jenis = b.get('jenis')
        if jenis == 'syair':
            s = '    '.join(x for x in (b.get('shadr', ''), b.get('ajuz', '')) if x)
            if s:
                bagian.append(s)
        elif jenis == 'tabel':
            for baris in b.get('baris_tabel') or []:
                s = '  '.join(c for c in baris if c)
                if s:
                    bagian.append(s)
        elif b.get('teks'):
            bagian.extend(x for x in str(b['teks']).split('\n') if x.strip())
    if not d.get('blok'):
        bagian.extend(x for x in (d.get('matan') or []) if x)
    bawah = [str(x) for x in (d.get('hamisy') or []) if x]
    if nomor and posisi.startswith('bawah'):
        bawah.append(nomor)
    tepi = [(t.get('teks', '') if isinstance(t, dict) else str(t or '')) for t in (d.get('tepi') or [])]

    def rapi(daftar):
        return [' '.join(x.split()) for x in daftar if x and x.strip()]

    return rapi(bagian), rapi(bawah), rapi(tepi)


def _baris_cadangan(blok_list):
    """Tanpa pita (citra kosong/gagal dianalisis): tiap blok jadi satu kotak berurutan atas→bawah.
    Sama dengan tata letak cadangan konverter Dart SYAJARAH (`konverter_pdf_fxl_epub.dart`)."""
    blok_list = [b for b in blok_list if b and b.strip()]
    if not blok_list:
        return []
    tinggi = min(0.14, max(0.03, 0.82 / len(blok_list)))
    hasil = []
    for i, teks in enumerate(blok_list):
        atas = min(0.92, max(0.05, 0.08 + i * tinggi))
        bawah = min(0.96, max(atas + 0.02, atas + tinggi * 0.85))
        hasil.append({'teks': teks, 'bbox': [0.08, round(atas, 5), 0.92, round(bawah, 5)],
                      'rtl': bool(_ARAB_RE.search(teks)), 'kelas': 'tanpa-posisi'})
    return hasil


def taksir_baris_halaman(d, im):
    """Halaman JSON v2 (tanpa bbox) + citra halaman → baris FXL taksiran `[{'teks','bbox','rtl'[,'kelas']}]`.
    Jangkar: bila halaman punya hamisy dan citra punya garis mendatar di antara pita, teks utama hanya
    disebar ke pita di atas garis dan hamisy ke pita di bawahnya. Tidak ada kata yang hilang, berubah,
    atau bertukar urutan: gabungan teks hasil = teks (atas + bawah + tepi) halaman itu."""
    atas, bawah, tepi = zona_halaman(d)
    info = analisis_citra(im) if im is not None else {'pita': [], 'garis': []}
    pita = info['pita']
    # catatan tepi tidak punya posisi baris yang bisa ditaksir: ditumpuk tipis di tepi bawah halaman
    # supaya tetap ikut tercari/terjemah-halaman tanpa menutupi baris lain.
    t_tepi = max(0.0001, min(0.012, 0.06 / len(tepi))) if tepi else 0.0
    baris_tepi = []
    for i, teks in enumerate(tepi):
        y0 = round(min(0.9898, max(0.0, 0.99 - (len(tepi) - i) * t_tepi)), 5)
        y1 = round(max(y0 + 0.0001, min(0.99, 0.99 - (len(tepi) - i - 1) * t_tepi)), 5)
        baris_tepi.append({'teks': teks, 'bbox': [0.02, y0, 0.98, y1],
                           'rtl': bool(_ARAB_RE.search(teks)), 'kelas': 'tanpa-posisi'})
    if not pita:
        return _baris_cadangan(atas + bawah) + baris_tepi
    rasio = im.width / max(1, im.height)
    baris = None
    if atas and bawah:
        n_atas, n_bawah = sum(lebar_teks(x) for x in atas), sum(lebar_teks(x) for x in bawah)
        kap = [(p[2] - p[0]) * rasio / max(1e-6, p[3] - p[1]) for p in pita]
        calon = []
        for g in info['garis']:
            k = sum(1 for p in pita if (p[1] + p[3]) / 2 < g)
            if 0 < k < len(pita):
                calon.append((abs(sum(kap[:k]) / sum(kap) - n_atas / (n_atas + n_bawah)), k))
        if calon:
            k = min(calon)[1]
            baris = (sebar_teks_ke_pita(atas, pita[:k], rasio) + sebar_teks_ke_pita(bawah, pita[k:], rasio))
    if baris is None:
        baris = sebar_teks_ke_pita(atas + bawah, pita, rasio)
    return baris + baris_tepi


def sebar_teks_ke_pita(blok_list, pita_list, rasio_halaman=1.0):
    """Sebar teks blok (urutan baca) ke pita baris menurut kapasitas pita (lebar/tinggi).
    `rasio_halaman` = lebar_px / tinggi_px halaman. Hasil: [{'teks', 'bbox', 'rtl'}]."""
    blok_list = [b for b in blok_list if b and b.strip()]
    if not blok_list or not pita_list:
        return []
    kap = [max(1e-6, (p[2] - p[0]) * rasio_halaman / max(1e-6, p[3] - p[1])) for p in pita_list]
    m, nb = len(kap), len(blok_list)
    kum_c = [0.0]
    for c in kap:
        kum_c.append(kum_c[-1] + c)

    def sebar(kata, j0, j1):
        """Sebar daftar kata ke pita j0..j1-1 sebanding kapasitas; kembalikan {indeks_pita: [kata]}."""
        total_c = kum_c[j1] - kum_c[j0]
        total_n = sum(lebar_teks(k) + 1 for k in kata) or 1
        isi, sudah, j = {}, 0, j0
        for k in kata:
            ln = lebar_teks(k) + 1
            pos = (sudah + ln / 2) / total_n * total_c + kum_c[j0]
            while j < j1 - 1 and pos > kum_c[j + 1]:
                j += 1
            isi.setdefault(j, []).append(k)
            sudah += ln
        return isi

    if m < nb:                                      # pita lebih sedikit dari blok → sebar global tanpa batas blok
        isi = sebar([k for b in blok_list for k in b.split()], 0, m)
    else:
        # Pemrograman dinamis: tiap blok mendapat deret pita berurutan (≥ 1) yang jumlah kapasitasnya paling
        # dekat dengan kebutuhan blok; pita boleh dibiarkan kosong (ornamen/nomor yang tak ada di JSON)
        # dengan denda kapasitasnya sendiri. Lebar pita = rentang tinta, jadi baris akhir paragraf yang
        # pendek otomatis berkapasitas kecil.
        n_blok = [lebar_teks(b) + 1 for b in blok_list]
        padat = sum(n_blok) / kum_c[m]              # huruf per satuan kapasitas pada halaman/zona ini
        butuh = [n / padat for n in n_blok]
        INF = float('inf')
        f = [[INF] * (m + 1) for _ in range(nb + 1)]
        asal = [[None] * (m + 1) for _ in range(nb + 1)]
        f[0][0] = 0.0
        for b in range(nb + 1):
            for j in range(1, m + 1):
                if f[b][j - 1] + kap[j - 1] ** 2 < f[b][j]:          # pita j-1 dibiarkan kosong
                    f[b][j] = f[b][j - 1] + kap[j - 1] ** 2
                    asal[b][j] = ('kosong', j - 1)
                if b == 0:
                    continue
                for i in range(b - 1, j):                           # blok b-1 memakai pita i..j-1
                    if f[b - 1][i] == INF:
                        continue
                    biaya = f[b - 1][i] + (kum_c[j] - kum_c[i] - butuh[b - 1]) ** 2
                    if biaya < f[b][j]:
                        f[b][j] = biaya
                        asal[b][j] = ('blok', i)
        isi, b, j = {}, nb, m
        while j > 0 and asal[b][j] is not None:
            jenis, i = asal[b][j]
            if jenis == 'kosong':
                j = i
            else:
                isi.update(sebar(blok_list[b - 1].split(), i, j))
                b, j = b - 1, i

    hasil = []
    for j in sorted(isi):
        teks = ' '.join(isi[j])
        hasil.append({'teks': teks, 'bbox': list(pita_list[j]), 'rtl': bool(_ARAB_RE.search(teks))})
    return hasil


# ---------------------------------------------------------------------------
# Halaman FXL, paket EPUB 3 Fixed-Layout, dan sidecar `fxl-json`
# ---------------------------------------------------------------------------

def _buka_citra(im):
    """Citra halaman (PIL.Image | jalur | bytes) → PIL.Image, atau None."""
    if im is None:
        return None
    if isinstance(im, Image.Image):
        return im
    if isinstance(im, (bytes, bytearray)):
        gbr = Image.open(io.BytesIO(bytes(im)))
        gbr.load()
        return gbr
    if isinstance(im, str) and os.path.isfile(im):
        with Image.open(im) as gbr:
            gbr.load()
            return gbr.copy()
    return None


def kemas_citra(im, sisi_maks=SISI_MAKS_CITRA, kualitas=KUALITAS_JPG):
    """Citra halaman (PIL.Image | jalur | bytes JPEG) → bytes JPEG untuk EPUB (sisi terpanjang ≤ `sisi_maks`).
    `bytes` dikembalikan apa adanya; None bila citra tidak ada."""
    if im is None:
        return None
    if isinstance(im, (bytes, bytearray)):
        return bytes(im)
    gbr = _buka_citra(im)
    if gbr is None:
        return None
    if gbr.mode in ('1', 'L'):
        gbr = gbr.convert('L')
    elif gbr.mode in ('RGBA', 'LA', 'P') or 'transparency' in gbr.info:
        rgba = gbr.convert('RGBA')
        dasar = Image.new('RGB', rgba.size, (255, 255, 255))
        dasar.paste(rgba, mask=rgba.split()[-1])
        gbr = dasar
    elif gbr.mode != 'RGB':
        gbr = gbr.convert('RGB')
    w, h = gbr.size
    if max(w, h) > sisi_maks:
        f = sisi_maks / max(w, h)
        gbr = gbr.resize((max(1, round(w * f)), max(1, round(h * f))), Image.LANCZOS)
    buf = io.BytesIO()
    gbr.save(buf, format='JPEG', quality=int(kualitas), optimize=True)
    return buf.getvalue()


def halaman_fxl_dari_ocr(d, im=None, dpi=150):
    """Halaman JSON v2 hasil OCR + citra halaman → halaman FXL (posisi baris DITAKSIR dari citra).
    Ukuran pt dari `d['sumber']`; bila tak ada atau rasionya tak cocok dengan citra (halaman dibelah /
    dipangkas), diturunkan dari citra."""
    d = d or {}
    sumber = d.get('sumber') or {}
    gbr = _buka_citra(im)
    lebar_pt = float(sumber.get('lebar_pt') or 0)
    tinggi_pt = float(sumber.get('tinggi_pt') or 0)
    if gbr is not None:
        rasio = gbr.width / max(1, gbr.height)
        if lebar_pt <= 0 or tinggi_pt <= 0:
            tinggi_pt = gbr.height * 72.0 / max(36, int(dpi or 150))
            lebar_pt = tinggi_pt * rasio
        elif abs(lebar_pt / tinggi_pt - rasio) > 0.05 * rasio:
            lebar_pt = tinggi_pt * rasio
    elif lebar_pt <= 0 or tinggi_pt <= 0:
        lebar_pt, tinggi_pt = UKURAN_CADANGAN_PT
    baris = taksir_baris_halaman(d, gbr)
    return {
        'halaman_pdf': sumber.get('halaman_pdf'),
        'belahan': sumber.get('belahan'),
        'lebar_pt': round(lebar_pt, 2),
        'tinggi_pt': round(tinggi_pt, 2),
        # bytes JPEG yang sudah dikemas pemanggil dipakai apa adanya (tanpa kompresi ulang)
        'citra': bytes(im) if isinstance(im, (bytes, bytearray)) else kemas_citra(gbr),
        'baris': baris,
        'sumber_teks': 'ocr-taksiran' if baris else 'kosong',
    }


def gaya_baris(bbox, teks, lebar_px, tinggi_px):
    """Gaya CSS satu baris menurut Kontrak v1: kotak baris dalam px + `font-size` yang dikunci lebar
    (`clamp(min(0,78 × tinggi, lebar ÷ (0,45 × n)), 6, 48)`, n = karakter tak-penggabung)."""
    kiri, atas, kanan, bawah = bbox
    w = max(8.0, (kanan - kiri) * lebar_px)
    h = max(8.0, (bawah - atas) * tinggi_px)
    n = max(1, sum(1 for c in teks if not unicodedata.combining(c)))
    fs = min(48.0, max(6.0, min(0.78 * h, w / (0.45 * n))))
    return (f'left:{kiri * lebar_px:.1f}px;top:{atas * tinggi_px:.1f}px;width:{w:.1f}px;height:{h:.1f}px;'
            f'line-height:{h:.1f}px;font-size:{fs:.1f}px;')


def _xml(teks):
    """Teks → aman untuk XML (karakter kontrol tak sah dibuang; & < > " ' di-escape)."""
    return escape(_KONTROL_XML_RE.sub('', str(teks or '')), {'"': '&quot;', "'": '&apos;'})


def arah_buku(halaman_list, judul=''):
    """`rtl` bila huruf Arab ≥ 50% dari seluruh huruf (Arab + Latin) lapisan teks; tanpa huruf → dari judul.
    Harakat, angka, dan tanda baca tidak dihitung."""
    def hitung(teks):
        arab = len(_HURUF_ARAB_RE.findall(teks))
        latin = sum(1 for c in teks if (c.isascii() and c.isalpha()) or 0x00C0 <= ord(c) <= 0x024F)
        return arab, latin

    arab = latin = 0
    for h in halaman_list:
        for b in h.get('baris') or []:
            a, l = hitung(b.get('teks', ''))
            arab, latin = arab + a, latin + l
    if arab + latin == 0:
        arab, latin = hitung(judul or '')
    return 'rtl' if arab > 0 and arab >= latin else 'ltr'


def ringkasan_sumber(halaman_list):
    """Jumlah halaman per sumber teks → {'pdf': n, 'ocr-taksiran': n, 'kosong': n}."""
    hasil = {k: 0 for k in SUMBER_TEKS_SAH}
    for h in halaman_list:
        hasil[h.get('sumber_teks') if h.get('sumber_teks') in hasil else 'kosong'] += 1
    return hasil


_CSS_HALAMAN = '''    html, body {{ margin: 0; padding: 0; width: {w}px; height: {h}px; overflow: hidden; background: #FFFFFF; direction: ltr; }}
    .lembar {{ position: relative; width: {w}px; height: {h}px; }}
    .lembar img {{ position: absolute; left: 0; top: 0; width: {w}px; height: {h}px; display: block; pointer-events: none; user-select: none; -webkit-user-select: none; }}
    .baris {{ position: absolute; margin: 0; padding: 0; color: transparent; background: transparent; white-space: nowrap; text-align: justify; text-align-last: justify; overflow: visible; unicode-bidi: isolate; user-select: text; -webkit-user-select: text; cursor: text; }}
    ::selection {{ background: rgba(255, 213, 79, 0.35); }}'''


def _xhtml_halaman(h, nomor, kode, judul, bahasa):
    w = max(100, round(float(h.get('lebar_pt') or 0)))
    t = max(100, round(float(h.get('tinggi_pt') or 0)))
    isi = []
    if h.get('citra'):
        isi.append(f'    <img src="../images/page_{kode}.jpg" alt="Halaman {nomor}"/>')
    for b in h.get('baris') or []:
        teks = ' '.join(str(b.get('teks') or '').split())
        if not teks:
            continue
        arah = 'rtl' if b.get('rtl', bool(_ARAB_RE.search(teks))) else 'ltr'
        isi.append(f'    <p class="baris" dir="{arah}" style="{gaya_baris(b["bbox"], teks, w, t)}">{_xml(teks)}</p>')
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{bahasa}" dir="ltr">\n<head>\n'
        '  <meta charset="utf-8"/>\n'
        f'  <meta name="viewport" content="width={w}, height={t}"/>\n'
        f'  <title>{_xml(judul)} — {nomor}</title>\n  <style>\n'
        + _CSS_HALAMAN.format(w=w, h=t)
        + '\n  </style>\n</head>\n<body>\n  <div class="lembar">\n'
        + '\n'.join(isi)
        + ('\n' if isi else '')
        + '  </div>\n</body>\n</html>\n'
    )


def bangun_epub_fxl(halaman_list, jalur_keluar, judul=None, pengarang=None, arah=None, waktu=None):
    """Tulis EPUB 3 Fixed-Layout menurut Kontrak EPUB FXL v1: 1 halaman = citra 1:1 + lapisan teks
    transparan per baris. `halaman_list` = daftar halaman FXL (lihat `halaman_fxl_dari_ocr`).
    `arah` ('rtl'|'ltr') memaksa arah buku; `waktu` (datetime UTC) mengunci `dcterms:modified`.
    Mengembalikan {'jalur','halaman','ukuran_byte','arah','sumber': {...}}."""
    halaman_list = list(halaman_list or [])
    if not halaman_list:
        raise ValueError('EPUB FXL membutuhkan minimal satu halaman.')
    jalur_keluar = str(jalur_keluar)
    judul = (judul or '').strip() or os.path.splitext(os.path.basename(jalur_keluar))[0]
    arah = arah if arah in ('rtl', 'ltr') else arah_buku(halaman_list, judul)
    bahasa = 'ar' if arah == 'rtl' else 'id'
    waktu = waktu or datetime.now(timezone.utc)
    lebar_kode = max(4, len(str(len(halaman_list))))
    citra_pertama = next((h['citra'] for h in halaman_list if h.get('citra')), b'')
    sidik = hashlib.sha256(judul.encode('utf-8') + str(len(halaman_list)).encode() + citra_pertama).hexdigest()[:16]

    butir_manifest = ['    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>']
    butir_spine, butir_toc, butir_nomor, berkas = [], [], [], []
    for i, h in enumerate(halaman_list, 1):
        kode = f'{i:0{lebar_kode}d}'
        if h.get('citra'):
            berkas.append((f'OEBPS/images/page_{kode}.jpg', h['citra'], zipfile.ZIP_STORED))
            butir_manifest.append(f'    <item id="img_{kode}" href="images/page_{kode}.jpg" media-type="image/jpeg"/>')
        berkas.append((f'OEBPS/xhtml/page_{kode}.xhtml', _xhtml_halaman(h, i, kode, judul, bahasa), zipfile.ZIP_DEFLATED))
        butir_manifest.append(f'    <item id="page_{kode}" href="xhtml/page_{kode}.xhtml" media-type="application/xhtml+xml"/>')
        butir_spine.append(f'    <itemref idref="page_{kode}"/>')
        butir_toc.append(f'        <li><a href="xhtml/page_{kode}.xhtml">Halaman {i}</a></li>')
        butir_nomor.append(f'        <li><a href="xhtml/page_{kode}.xhtml">{i}</a></li>')

    pembuat = f'\n    <dc:creator>{_xml(pengarang)}</dc:creator>' if pengarang else ''
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<package xmlns="http://www.idpf.org/2007/opf" version="3.0" xml:lang="{bahasa}" unique-identifier="bookid">\n'
        '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'    <dc:identifier id="bookid">urn:syajarah:fxl:{sidik}</dc:identifier>\n'
        f'    <dc:title>{_xml(judul)}</dc:title>{pembuat}\n'
        f'    <dc:language>{bahasa}</dc:language>\n'
        f'    <dc:description>Konversi PDF ke Fixed-Layout EPUB 3 oleh ocr-arab ({LABEL_UNVERIFIED}).</dc:description>\n'
        f'    <meta property="dcterms:modified">{waktu.strftime("%Y-%m-%dT%H:%M:%SZ")}</meta>\n'
        '    <meta property="rendition:layout">pre-paginated</meta>\n'
        '    <meta property="rendition:orientation">auto</meta>\n'
        '    <meta property="rendition:spread">none</meta>\n'
        '  </metadata>\n  <manifest>\n' + '\n'.join(butir_manifest) + '\n  </manifest>\n'
        f'  <spine page-progression-direction="{arah}">\n' + '\n'.join(butir_spine) + '\n  </spine>\n</package>\n'
    )
    nav = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="id">\n'
        f'<head>\n  <meta charset="utf-8"/>\n  <title>Daftar Halaman — {_xml(judul)}</title>\n</head>\n<body>\n'
        '  <nav epub:type="toc" id="toc">\n    <h1>Daftar Halaman</h1>\n    <ol>\n' + '\n'.join(butir_toc) + '\n    </ol>\n  </nav>\n'
        '  <nav epub:type="page-list" hidden="hidden">\n    <ol>\n' + '\n'.join(butir_nomor) + '\n    </ol>\n  </nav>\n'
        '</body>\n</html>\n'
    )
    wadah = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n  <rootfiles>\n'
        '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
        '  </rootfiles>\n</container>\n'
    )

    induk = os.path.dirname(os.path.abspath(jalur_keluar))
    os.makedirs(induk, exist_ok=True)
    sementara = jalur_keluar + '.tmp'
    with zipfile.ZipFile(sementara, 'w') as z:
        def tulis(nama, data, kompresi):
            info = zipfile.ZipInfo(nama, date_time=_TANGGAL_ZIP)   # tanggal tetap → arsip deterministik
            info.compress_type = kompresi
            z.writestr(info, data)

        tulis('mimetype', 'application/epub+zip', zipfile.ZIP_STORED)   # wajib entri pertama, tanpa kompresi
        tulis('META-INF/container.xml', wadah, zipfile.ZIP_DEFLATED)
        tulis('OEBPS/content.opf', opf, zipfile.ZIP_DEFLATED)
        tulis('OEBPS/nav.xhtml', nav, zipfile.ZIP_DEFLATED)
        for nama, data, kompresi in berkas:
            tulis(nama, data, kompresi)
    os.replace(sementara, jalur_keluar)
    return {
        'jalur': jalur_keluar,
        'halaman': len(halaman_list),
        'ukuran_byte': os.path.getsize(jalur_keluar),
        'arah': arah,
        'sumber': ringkasan_sumber(halaman_list),
    }


def sidecar_fxl(halaman_list, judul=None, arah=None):
    """Sidecar `fxl-json` menurut Kontrak v1 Bagian 3: baris berkoordinat seluruh dokumen."""
    halaman_list = list(halaman_list or [])
    # `halaman` = nomor halaman PDF hanya bila SEMUA halaman bernomor PDF, tak dibelah, dan unik (selaras dengan
    # konverter yang merender PDF utuh); selain itu nomor urut, supaya tidak pernah ganda.
    nomor_pdf = [h.get('halaman_pdf') for h in halaman_list]
    pakai_nomor_pdf = (
        all(n and not h.get('belahan') for n, h in zip(nomor_pdf, halaman_list))
        and len(set(nomor_pdf)) == len(nomor_pdf)
    )
    pages = []
    for i, h in enumerate(halaman_list, 1):
        page = {
            'halaman': int(h['halaman_pdf']) if pakai_nomor_pdf else i,
            'lebar_pt': h.get('lebar_pt'),
            'tinggi_pt': h.get('tinggi_pt'),
            'sumber_teks': h.get('sumber_teks') if h.get('sumber_teks') in SUMBER_TEKS_SAH else 'kosong',
        }
        if not pakai_nomor_pdf and h.get('halaman_pdf'):
            page['halaman_pdf'] = int(h['halaman_pdf'])    # jejak ke halaman PDF asal saat `halaman` = nomor urut
        if h.get('belahan'):
            page['belahan'] = h['belahan']
        lines = []
        for b in h.get('baris') or []:
            teks = ' '.join(str(b.get('teks') or '').split())
            if not teks:
                continue
            baris = {'text': teks, 'bbox': [round(float(v), 5) for v in b['bbox']],
                     'rtl': bool(b.get('rtl', bool(_ARAB_RE.search(teks))))}
            if b.get('kelas'):
                baris['kelas'] = b['kelas']
            lines.append(baris)
        page['lines'] = lines
        pages.append(page)
    return {
        'format': FORMAT_SIDECAR,
        'versi': VERSI_KONTRAK,
        'pembuat': f'ocr-arab {__version__}',
        'judul': (judul or '').strip(),
        'arah': arah if arah in ('rtl', 'ltr') else arah_buku(halaman_list, judul or ''),
        'pages': pages,
    }


def tulis_sidecar_fxl(halaman_list, jalur_keluar, judul=None, arah=None):
    """Tulis sidecar `fxl-json` (UTF-8) dan kembalikan jalurnya."""
    jalur_keluar = str(jalur_keluar)
    induk = os.path.dirname(os.path.abspath(jalur_keluar))
    os.makedirs(induk, exist_ok=True)
    with open(jalur_keluar, 'w', encoding='utf-8') as f:
        json.dump(sidecar_fxl(halaman_list, judul=judul, arah=arah), f, ensure_ascii=False, indent=1)
    return jalur_keluar
