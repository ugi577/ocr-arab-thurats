# -*- coding: utf-8 -*-
"""Citra siap-baca: PDF/foto → potongan yang pas anggaran piksel model.

Model vision menyusutkan sendiri gambar yang sisi terpanjangnya >1568 px atau
luasnya >±1,15 MP. Halaman scan 12 MP yang dikirim utuh dikecilkan lima kali
tanpa kendali kita — huruf Arab berharakat jadi tak terbaca. Di sini penyusutan
dilakukan SEKALI (Lanczos + penajaman ringan) setelah tepi putih dipangkas dan
halaman tinggi dipotong jadi pita, sehingga seluruh piksel jatuh pada teks.

Menangani kasus nyata koleksi kitab PDF:
- `cropbox != mediabox` dan multi-strip image (CamScanner / kitab turats):
  dirender lewat PyMuPDF agar 100% sesuai tampilan PDF.
- Halaman ganda 2-up / spread (landscape): dibelah otomatis/manual berurutan
  KANAN dulu lalu KIRI (RTL Arab).
- Kertas kuning / scan redup: ambang pangkas adaptif tanpa merusak deteksi halaman kosong.
- Garis bingkai vertikal / bintik debu: profil pemotong pita memakai 80% tengah halaman.
"""
import math
import os
import warnings

from PIL import Image, ImageFilter, ImageOps

from . import pdf

MAKS_SISI = 1568
MAKS_LUAS = 1_150_000
TUMPANG = 0.04
TEPI = 20
RASIO_BELAH_OTOMATIS = 1.25
SISI_SAH = ('otomatis', 'kanan', 'kiri', 'ganda')
EKST_GAMBAR = ('.png', '.jpg', '.jpeg', '.webp', '.tif', '.tiff', '.bmp', '.heic', '.heif')


def ukuran_setelah_api(w, h):
    s = min(1.0, MAKS_SISI / max(w, h), math.sqrt(MAKS_LUAS / (w * h)))
    return max(1, round(w * s)), max(1, round(h * s))


def taksir_token(im):
    w, h = ukuran_setelah_api(*im.size)
    return math.ceil(w * h / 750)


def _persentil_hist(hist, fraksi):
    total = sum(hist)
    if total == 0:
        return 255
    target = total * fraksi
    akum = 0
    for nilai, jumlah in enumerate(hist):
        akum += jumlah
        if akum >= target:
            return nilai
    return 255


def pangkas_putih(im, ambang=None, tepi=TEPI):
    """Buang tepi putih/kertas. None bila citra tanpa tinta (halaman/zona kosong).
    `ambang=None` memakai ambang adaptif berbasis kecerahan latar kertas (p85),
    aman untuk halaman cetak 1-bit berkerapatan tinta rendah (<2%) maupun kertas kuning."""
    abu = im.convert('L')
    if ambang is None:
        p85 = _persentil_hist(abu.histogram(), 0.85)
        ambang = 175 if p85 >= 230 else max(60, int(p85 - 45))
    tinta = abu.point(lambda v: 255 if v < ambang else 0)
    tinta = tinta.filter(ImageFilter.MinFilter(3))
    kotak = tinta.getbbox()
    if not kotak:
        return None
    x0, y0, x1, y1 = kotak
    if (x1 - x0) * (y1 - y0) < 0.002 * im.width * im.height:
        return None
    w, h = im.size
    return im.crop((max(0, x0 - tepi), max(0, y0 - tepi), min(w, x1 + tepi), min(h, y1 + tepi)))


def pas(im, tajam=True):
    """Susutkan ke anggaran (tidak pernah memperbesar), lalu tajamkan ringan."""
    w, h = ukuran_setelah_api(*im.size)
    if (w, h) == im.size:
        return im
    keluar = im.resize((w, h), Image.LANCZOS, reducing_gap=3.0)
    if tajam:
        keluar = keluar.filter(ImageFilter.UnsharpMask(radius=1.2, percent=70, threshold=3))
    return keluar


def _baris_putih_terdekat(profil, y, jangkau):
    """Cari baris paling terang (paling sedikit tinta) di sekitar `y`."""
    h = len(profil)
    terbaik, nilai = y, -1.0
    for d in range(0, jangkau + 1):
        for yy in (y - d, y + d):
            if 0 <= yy < h:
                v = profil[yy] - d * 0.02
                if v > nilai:
                    terbaik, nilai = yy, v
        if nilai >= 252:
            break
    return terbaik


def _profil_baris_tengah(abu):
    """Rata-rata kecerahan tiap baris di 80% tengah lebar halaman.
    Kebal terhadap garis bingkai vertikal di tepi dan bintik debu tunggal."""
    w, h = abu.size
    x0 = int(w * 0.10)
    x1 = max(x0 + 1, int(w * 0.90))
    tengah = abu.crop((x0, 0, x1, h))
    # susutkan lebar ke 1 kolom dengan BOX = rata-rata eksak per baris, sangat cepat di C
    kolom = tengah.resize((1, h), Image.BOX)
    return list(kolom.tobytes())


def pita(im, tumpang=TUMPANG):
    """Citra tinggi → pita mendatar yang masing-masing habis-pas anggaran; titik
    potong dicari di baris putih terdekat agar baris teks tidak terpenggal."""
    w, h = im.size
    skala = min(1.0, MAKS_SISI / w)
    tinggi_ideal = int(MAKS_LUAS / (w * skala) / skala)
    tinggi_ideal = min(tinggi_ideal, int(MAKS_SISI / skala))
    n = max(1, math.ceil(h / (tinggi_ideal * 1.25)))
    if n == 1:
        return [im]
    langkah = h / n
    abu = im.convert('L')
    profil = _profil_baris_tengah(abu)
    hasil, y0 = [], 0
    for k in range(1, n + 1):
        y1 = h if k == n else _baris_putih_terdekat(profil, int(k * langkah), int(langkah * 0.25))
        a = max(0, y0 - int(tumpang * langkah)) if k > 1 else 0
        b = min(h, y1 + int(tumpang * langkah)) if k < n else h
        hasil.append(im.crop((0, a, w, b)))
        y0 = y1
    return hasil


def lipat(im, tumpang=TUMPANG, jarak=28):
    """Strip lebar dilipat dua: paruh KANAN di atas, paruh KIRI di bawah (RTL).
    Memperbesar huruf ±1,4–1,6× pada anggaran piksel yang sama untuk baca ulang."""
    w, h = im.size
    if w < 2 * h:
        return im
    setengah = w // 2
    lebih = int(tumpang * w)
    kanan = im.crop((setengah - lebih, 0, w, h))
    kiri = im.crop((0, 0, setengah + lebih, h))
    lebar = max(kanan.width, kiri.width)
    keluar = Image.new('RGB', (lebar, h * 2 + jarak), 'white')
    keluar.paste(kanan, (lebar - kanan.width, 0))
    keluar.paste(kiri, (lebar - kiri.width, h + jarak))
    garis = Image.new('RGB', (lebar, 4), (170, 170, 170))
    keluar.paste(garis, (0, h + jarak // 2 - 2))
    return keluar


def belah_halaman(im, tumpang=0.015):
    """Belah halaman ganda (2-up / spread) menjadi [('kanan', im1), ('kiri', im2)].
    Urutan KANAN dulu lalu KIRI sesuai kitab Arab RTL. Titik belah dicari di kolom
    paling terang pada 44%–56% lebar tengah."""
    w, h = im.size
    abu = im.convert('L')
    y0, y1 = int(h * 0.10), max(int(h * 0.10) + 1, int(h * 0.90))
    baris = abu.crop((0, y0, w, y1)).resize((w, 1), Image.BOX)
    profil = list(baris.tobytes())
    a, b = int(w * 0.44), int(w * 0.56)
    tengah = w // 2
    x_belah = max(range(a, max(a + 1, b)), key=lambda x: profil[x] - abs(x - tengah) * 0.02)
    lebih = int(w * tumpang)
    kanan = im.crop((max(0, x_belah - lebih), 0, w, h))
    kiri = im.crop((0, 0, min(w, x_belah + lebih), h))
    return [('kanan', kanan), ('kiri', kiri)]


def _cari_nomor_terisolasi(abu, ambang, bagian):
    """Cari kluster tinta sempit terisolasi di pita kepala/kaki halaman (kandidat nomor halaman).
    Mengembalikan 'kanan' | 'kiri' | None."""
    w, h = abu.size
    if w < 40 or h < 80:
        return None
    if bagian == 'atas':
        y_a, y_b = int(h * 0.01), int(h * 0.14)
        langkah = 1
    else:
        y_a, y_b = int(h * 0.86), int(h * 0.99)
        langkah = -1
    if y_b <= y_a:
        return None

    pita_tinta = abu.crop((0, y_a, w, y_b)).point(lambda v: 255 if v < ambang else 0)
    baris_padat = [v / 255.0 for v in pita_tinta.resize((1, y_b - y_a), Image.BOX).tobytes()]
    n_r = len(baris_padat)
    indeks = range(n_r) if langkah == 1 else range(n_r - 1, -1, -1)

    # Temukan pita baris bertinta pertama dari tepi luar yang dipisahkan celah putih dari badan teks
    mulai = None
    akhir = None
    for idx in indeks:
        ada = baris_padat[idx] >= 0.003
        if mulai is None:
            if ada:
                mulai = idx
                akhir = idx
        else:
            if ada:
                akhir = idx
            else:
                break
    if mulai is None:
        return None

    # Hitung jarak celah putih setelah pita tersebut sebelum teks berikutnya (bila masih di dalam zona)
    y_band0 = y_a + min(mulai, akhir)
    y_band1 = y_a + max(mulai, akhir) + 1
    celah_wajib = max(4, int(h * 0.012))
    if langkah == 1:
        batas_cek = min(n_r, akhir + 1 + celah_wajib)
        if any(baris_padat[j] >= 0.005 for j in range(akhir + 1, batas_cek)):
            return None
        # Pastikan memang masih ada teks di bawahnya (bukan satu-satunya isi halaman)
        if (y_band1 - y_band0) > int(h * 0.05):
            return None
    else:
        batas_cek = max(-1, akhir - 1 - celah_wajib)
        if any(baris_padat[j] >= 0.005 for j in range(akhir - 1, batas_cek, -1)):
            return None
        if (y_band1 - y_band0) > int(h * 0.05):
            return None

    kol_band = [
        v / 255.0
        for v in pita_tinta.crop((0, min(mulai, akhir), w, max(mulai, akhir) + 1)).resize((w, 1), Image.BOX).tobytes()
    ]
    aktif = [x for x in range(int(w * 0.03), int(w * 0.97)) if kol_band[x] >= 0.04]
    if not aktif:
        return None
    rentang = aktif[-1] - aktif[0]
    if rentang > int(w * 0.14):
        return None
    pusat = (aktif[0] + aktif[-1]) / (2.0 * w)
    if pusat >= 0.68:
        return 'kanan'
    if pusat <= 0.32:
        return 'kiri'
    return None


def taksir_sisi(im):
    """Deteksi deterministik tata halaman & sisi jilid kitab Arab tanpa jaringan.
    Mengembalikan `{'tata': 'tunggal'|'ganda', 'sisi': 'kanan'|'kiri'|None, 'keyakinan': 0..1, 'dasar': [...]}`.

    - Halaman ganda (`2-up / spread`): rasio aspek + celah/bayangan lipatan tengah di antara dua blok teks.
    - Halaman tunggal: kitab Arab dibuka dari kanan (halaman kanan = sisi pertama pasangan dengan
      jilid di tepi kiri dan tepi luar di kanan; halaman kiri = jilid di tepi kanan, tepi luar di kiri).
      Jika sinyal lemah/meragukan, kembalikan `sisi: None` dengan keyakinan rendah.
    """
    w, h = im.size
    if w <= 0 or h <= 0:
        return {'tata': 'tunggal', 'sisi': None, 'keyakinan': 0.0, 'dasar': ['citra_kosong']}
    rasio = w / max(1.0, float(h))
    abu = im.convert('L')
    p85 = _persentil_hist(abu.histogram(), 0.85)
    ambang = 175 if p85 >= 230 else max(60, int(p85 - 45))

    y0_mid, y1_mid = int(h * 0.12), max(int(h * 0.12) + 1, int(h * 0.88))
    mid_abu = abu.crop((0, y0_mid, w, y1_mid))
    prof_cerah = list(mid_abu.resize((w, 1), Image.BOX).tobytes())
    tinta_mid = mid_abu.point(lambda v: 255 if v < ambang else 0)
    prof_tinta = [v / 255.0 for v in tinta_mid.resize((w, 1), Image.BOX).tobytes()]

    if max(prof_tinta, default=0.0) < 0.01:
        if rasio > RASIO_BELAH_OTOMATIS:
            return {'tata': 'ganda', 'sisi': None, 'keyakinan': 0.70, 'dasar': ['rasio_lebar']}
        return {'tata': 'tunggal', 'sisi': None, 'keyakinan': 0.10, 'dasar': ['halaman_kosong']}

    # 1. Deteksi ganda (rasio aspek + celah terang atau bayangan lipatan di tengah)
    kiri_slice = prof_tinta[int(w * 0.12):int(w * 0.42)]
    kanan_slice = prof_tinta[int(w * 0.58):int(w * 0.88)]
    tengah_tinta = prof_tinta[int(w * 0.45):max(int(w * 0.45) + 1, int(w * 0.55))]
    tengah_cerah = prof_cerah[int(w * 0.45):max(int(w * 0.45) + 1, int(w * 0.55))]
    kiri_cerah = prof_cerah[int(w * 0.15):int(w * 0.42)]
    kanan_cerah = prof_cerah[int(w * 0.58):int(w * 0.85)]

    mean_tinta_kiri = sum(kiri_slice) / max(1, len(kiri_slice))
    mean_tinta_kanan = sum(kanan_slice) / max(1, len(kanan_slice))
    min_tinta_tengah = min(tengah_tinta, default=0.0)
    mean_cerah_kiri = sum(kiri_cerah) / max(1, len(kiri_cerah))
    mean_cerah_kanan = sum(kanan_cerah) / max(1, len(kanan_cerah))
    min_cerah_tengah = min(tengah_cerah, default=255)
    max_cerah_tengah = max(tengah_cerah, default=0)

    ada_dua_blok = mean_tinta_kiri >= 0.025 and mean_tinta_kanan >= 0.025
    ada_celah_terang = ada_dua_blok and (
        min_tinta_tengah <= min(mean_tinta_kiri, mean_tinta_kanan) * 0.25
        or max_cerah_tengah >= max(mean_cerah_kiri, mean_cerah_kanan) + 6
    )
    ada_lembah_lipatan = ada_dua_blok and (
        min_cerah_tengah + 10 < min(mean_cerah_kiri, mean_cerah_kanan)
    )

    if rasio > RASIO_BELAH_OTOMATIS or (rasio >= 1.05 and (ada_celah_terang or ada_lembah_lipatan)):
        dasar = []
        skor_ganda = 0.0
        if rasio > RASIO_BELAH_OTOMATIS:
            dasar.append('rasio_lebar')
            skor_ganda += min(0.65, 0.45 + (rasio - RASIO_BELAH_OTOMATIS) * 0.5)
        if ada_celah_terang:
            dasar.append('celah_tengah')
            skor_ganda += 0.25
        if ada_lembah_lipatan:
            dasar.append('bayangan_lipatan_tengah')
            skor_ganda += 0.25
        return {
            'tata': 'ganda',
            'sisi': None,
            'keyakinan': round(min(0.99, max(0.65, skor_ganda)), 2),
            'dasar': dasar or ['rasio_lebar'],
        }

    # 2. Tunggal: sinyal bayangan jilid, asimetri margin, dan posisi nomor halaman
    skor_kanan = 0.0
    skor_kiri = 0.0
    dasar = []

    lebar_tepi = max(2, int(w * 0.04))
    cerah_tepi_kiri = sum(prof_cerah[:lebar_tepi]) / lebar_tepi
    cerah_tepi_kanan = sum(prof_cerah[w - lebar_tepi:]) / lebar_tepi
    beda_tepi = cerah_tepi_kanan - cerah_tepi_kiri
    if abs(beda_tepi) >= 10.0 and min(cerah_tepi_kiri, cerah_tepi_kanan) < p85 - 12:
        bobot = min(0.35, 0.16 + abs(beda_tepi) / 120.0)
        if beda_tepi > 0:
            skor_kanan += bobot
            dasar.append('bayangan_jilid_kiri')
        else:
            skor_kiri += bobot
            dasar.append('bayangan_jilid_kanan')

    # 2b. Deteksi garis bingkai vertikal (kitab berbingkai / hasyiah di luar bingkai)
    # Pakai jendela 3 piksel agar garis tipis yang sedikit miring tetap terdeteksi.
    kol_bingkai = [
        x for x in range(1, w - 1)
        if max(prof_tinta[x - 1], prof_tinta[x], prof_tinta[x + 1]) >= 0.50
    ]
    kluster_bingkai = []
    for x in kol_bingkai:
        if not kluster_bingkai or x - kluster_bingkai[-1][-1] > max(6, int(w * 0.015)):
            kluster_bingkai.append([x])
        else:
            kluster_bingkai[-1].append(x)
    ada_bingkai_asimetris = False
    if len(kluster_bingkai) >= 2:
        bx0 = kluster_bingkai[0][0]
        bx1 = kluster_bingkai[-1][-1]
        if (bx1 - bx0) >= w * 0.35:
            jarak_kiri = bx0
            jarak_kanan = (w - 1) - bx1
            selisih_b = jarak_kanan - jarak_kiri
            asimetri_b = selisih_b / max(1.0, float(jarak_kiri + jarak_kanan))
            if abs(asimetri_b) >= 0.15 and abs(selisih_b) >= max(12, int(w * 0.03)):
                ada_bingkai_asimetris = True
                bobot = min(0.45, 0.22 + abs(asimetri_b) * 0.5)
                if selisih_b > 0:
                    skor_kanan += bobot
                    dasar.append('bingkai_geser_kiri')
                else:
                    skor_kiri += bobot
                    dasar.append('bingkai_geser_kanan')

    # Lewati strip tipis bayangan jilid di tepi ekstrem bila diikuti jeda putih sebelum blok teks
    if not ada_bingkai_asimetris:
        batas_cari_kiri = 0
        for x in range(int(w * 0.01), int(w * 0.08)):
            if prof_tinta[x] < 0.01:
                batas_cari_kiri = x
                break
        batas_cari_kanan = w - 1
        for x in range(w - 1 - int(w * 0.01), w - 1 - int(w * 0.08), -1):
            if prof_tinta[x] < 0.01:
                batas_cari_kanan = x
                break

        x0 = next((x for x in range(batas_cari_kiri, w) if prof_tinta[x] >= 0.015), None)
        x1 = next((x for x in range(batas_cari_kanan, -1, -1) if prof_tinta[x] >= 0.015), None)
        if x0 is not None and x1 is not None and x1 > x0:
            margin_kiri = x0
            margin_kanan = (w - 1) - x1
            total_m = max(1.0, float(margin_kiri + margin_kanan))
            asimetri = (margin_kanan - margin_kiri) / total_m
            selisih_px = abs(margin_kanan - margin_kiri)
            if abs(asimetri) >= 0.05 and selisih_px >= max(3, int(w * 0.007)):
                bobot = min(0.40, 0.16 + abs(asimetri) * 0.7)
                if asimetri > 0:
                    skor_kanan += bobot
                    dasar.append('margin_jilid_kiri_sempit')
                else:
                    skor_kiri += bobot
                    dasar.append('margin_jilid_kanan_sempit')

    for nama_pita in ('atas', 'bawah'):
        sisi_no = _cari_nomor_terisolasi(abu, ambang, nama_pita)
        if sisi_no == 'kanan':
            skor_kanan += 0.22
            dasar.append(f'nomor_{nama_pita}_kanan')
        elif sisi_no == 'kiri':
            skor_kiri += 0.22
            dasar.append(f'nomor_{nama_pita}_kiri')

    selisih = skor_kanan - skor_kiri
    if abs(selisih) < 0.15:
        return {
            'tata': 'tunggal',
            'sisi': None,
            'keyakinan': round(max(0.10, min(0.45, 0.25 + abs(selisih))), 2),
            'dasar': dasar or ['margin_simetris'],
        }
    return {
        'tata': 'tunggal',
        'sisi': 'kanan' if selisih > 0 else 'kiri',
        'keyakinan': round(min(0.98, 0.50 + abs(selisih)), 2),
        'dasar': dasar,
    }


def siapkan(im, lipatkan=False):
    """Satu halaman/foto → daftar citra siap-baca berurutan atas→bawah ([] bila kosong)."""
    im = pangkas_putih(im.convert('RGB'))
    if im is None:
        return []
    potongan = [lipat(im)] if (lipatkan and im.width > 2 * im.height) else pita(im)
    return [pas(p) for p in potongan]


def buka_gambar(jalur):
    try:
        im = Image.open(jalur)
    except Exception as e:
        if str(jalur).lower().endswith(('.heic', '.heif')):
            raise SystemExit(
                f'ERROR: format HEIC/HEIF tidak didukung Pillow di mesin ini ({e}). '
                'Pasang pillow-heif atau konversi ke PNG/JPG terlebih dahulu.'
            ) from e
        raise
    im = ImageOps.exif_transpose(im)      # foto HP: hormati orientasi EXIF
    return im.convert('RGB')


def halaman_pdf(jalur, pilih=None, dpi=300, dengan_info=False):
    """Hasilkan (nomor_halaman, citra) atau (nomor_halaman, citra, info) bila `dengan_info=True`.
    Didelegasikan ke modul adaptor tunggal `pdf.py`."""
    yield from pdf.baca_halaman_citra(jalur, pilih=pilih, dpi=dpi, dengan_info=dengan_info)


def periksa_pdf(jalur, sampel=12):
    """Analisis cepat berkas PDF tanpa OCR: dimensi, rasio 2-up, teks digital vs scan,
    cropbox, serta skor kesehatan lapisan teks Arab PDF."""
    data = pdf.ekstrak_sampel(jalur, sampel=sampel)
    n = data['halaman']
    if n == 0:
        return {
            'berkas': data['berkas'],
            'halaman': 0,
            'jenis': 'kosong',
            'lapisan_teks': pdf.analisis_lapisan_teks(''),
            'rekomendasi': 'PDF kosong',
        }
    daftar = data['sampel']
    lebar = sorted(h['lebar_pt'] for h in daftar)
    tinggi = sorted(h['tinggi_pt'] for h in daftar)
    rasio = sorted(h['lebar_pt'] / max(1.0, h['tinggi_pt']) for h in daftar)
    n_teks = sum(1 for h in daftar if len(h['teks'].strip()) >= 80)
    n_crop = sum(1 for h in daftar if h['pakai_cropbox'])
    n_multi_img = sum(1 for h in daftar if h['jumlah_gambar'] > 1)
    med_w = lebar[len(lebar) // 2]
    med_h = tinggi[len(tinggi) // 2]
    med_r = rasio[len(rasio) // 2]
    dua_halaman = med_r > RASIO_BELAH_OTOMATIS

    sisi_halaman = {'tunggal_kanan': 0, 'tunggal_kiri': 0, 'tunggal_ragu': 0, 'ganda': 0}
    for h in daftar:
        im_sampel = h.get('citra')
        if im_sampel is not None:
            ts = taksir_sisi(im_sampel)
        else:
            r_h = h['lebar_pt'] / max(1.0, h['tinggi_pt'])
            ts = {'tata': 'ganda' if r_h > RASIO_BELAH_OTOMATIS else 'tunggal', 'sisi': None}
        if ts['tata'] == 'ganda':
            sisi_halaman['ganda'] += 1
        elif ts.get('sisi') == 'kanan':
            sisi_halaman['tunggal_kanan'] += 1
        elif ts.get('sisi') == 'kiri':
            sisi_halaman['tunggal_kiri'] += 1
        else:
            sisi_halaman['tunggal_ragu'] += 1
    if sisi_halaman['ganda'] > len(daftar) / 2:
        dua_halaman = True

    teks_gabung = '\n'.join(h['teks'] for h in daftar if h['teks'].strip())
    lapisan = pdf.analisis_lapisan_teks(teks_gabung)

    if n_teks == len(daftar):
        jenis = 'digital'
        if lapisan['status'] in ('sehat', 'non_arab'):
            rek = 'markitdown (lapisan teks sehat; jalankan ocr-arab periksa sesudahnya)'
        else:
            cmd = 'ocr-arab baca --belah ya' if dua_halaman else 'ocr-arab baca'
            rek = f"{cmd} (lapisan teks PDF {lapisan['status']}, skor {lapisan['skor']}/100)"
    elif n_teks == 0:
        jenis = 'scan'
        rek = 'ocr-arab baca --belah ya' if dua_halaman else 'ocr-arab baca'
    else:
        jenis = 'campuran'
        if lapisan['status'] not in ('sehat', 'non_arab', 'kosong'):
            cmd = 'ocr-arab baca --belah otomatis' if dua_halaman else 'ocr-arab baca'
            rek = f"{cmd} (campuran; lapisan teks {lapisan['status']}, skor {lapisan['skor']}/100)"
        else:
            rek = 'ocr-arab baca --belah otomatis' if dua_halaman else 'ocr-arab baca'
    return {
        'berkas': data['berkas'],
        'halaman': n,
        'sampel_dicek': len(daftar),
        'lebar_pt': round(med_w, 1),
        'tinggi_pt': round(med_h, 1),
        'lebar_mm': round(med_w * 25.4 / 72.0, 1),
        'tinggi_mm': round(med_h * 25.4 / 72.0, 1),
        'rasio': round(med_r, 2),
        'dua_halaman': dua_halaman,
        'sisi_halaman': sisi_halaman,
        'pakai_cropbox': n_crop > 0,
        'multi_gambar': n_multi_img > 0,
        'jenis': jenis,
        'lapisan_teks': lapisan,
        'rekomendasi': rek,
    }


def _perlu_belah(im, belah, sisi='otomatis', info_sisi=None):
    if belah == 'ya' or sisi == 'ganda':
        return True
    if belah == 'otomatis':
        ts = info_sisi if info_sisi is not None else taksir_sisi(im)
        return ts.get('tata') == 'ganda'
    return False


def _info_dengan_sisi(info, im, belah='tidak', sisi='otomatis'):
    ts = taksir_sisi(im)
    dibelah = _perlu_belah(im, belah, sisi=sisi, info_sisi=ts)
    if not dibelah and sisi in ('kanan', 'kiri'):
        tata = 'tunggal'
        sisi_hlm = sisi
        keyakinan = 1.0
    elif dibelah:
        tata = 'ganda'
        sisi_hlm = None
        keyakinan = 1.0 if (belah == 'ya' or sisi == 'ganda') else float(ts.get('keyakinan', 0.8))
    else:
        tata = ts['tata']
        sisi_hlm = ts.get('sisi')
        keyakinan = float(ts.get('keyakinan', 0.25))
    hasil = dict(info, tata=tata, sisi=sisi_hlm, keyakinan=round(keyakinan, 2))
    return dibelah, hasil, ts


def urai_masukan(jalur_list, pilih=None, dpi=300, belah='tidak', dengan_info=False, sisi='otomatis'):
    """Berkas PDF/gambar/folder → hasilkan (nama_unit, citra) atau (nama_unit, citra, info).
    nama_unit: '<stem>-p007' (atau 4 digit bila ≥1000 hal); bila dibelah: '...-kanan', '...-kiri'.

    Satu nama unit = satu sumber. Nama ganda — mis. folder `ocr-arab sintetis` yang memuat
    `x-p001.png` sekaligus `x.pdf` halaman 1 — hanya dipakai yang pertama menurut urutan masukan
    (isi folder diurut abjad, jadi citra `x-pNNN.png` mendahului `x.pdf`); sisanya dilewati dengan
    peringatan. Tanpa ini halaman yang sama dibaca dua kali dan bacaan belakangan menimpa JSON-nya."""
    terpakai = set()
    for unit in _urai_masukan(jalur_list, pilih, dpi=dpi, belah=belah, dengan_info=dengan_info, sisi=sisi):
        if unit[0] in terpakai:
            asal = f" (dari {unit[2].get('berkas')})" if dengan_info else ''
            warnings.warn(f'{unit[0]}: nama unit ganda{asal}, dilewati — satu sumber per halaman', stacklevel=2)
            continue
        terpakai.add(unit[0])
        yield unit


def _urai_masukan(jalur_list, pilih=None, dpi=300, belah='tidak', dengan_info=False, sisi='otomatis'):
    for jalur in jalur_list:
        if os.path.isdir(jalur):
            isi = sorted(os.path.join(jalur, n) for n in os.listdir(jalur)
                         if n.lower().endswith(EKST_GAMBAR + ('.pdf',)))
            yield from _urai_masukan(isi, pilih, dpi=dpi, belah=belah, dengan_info=dengan_info, sisi=sisi)
        elif jalur.lower().endswith('.pdf'):
            stem = os.path.splitext(os.path.basename(jalur))[0]
            for no, im, info in halaman_pdf(jalur, pilih, dpi=dpi, dengan_info=True):
                lebar_pad = max(3, len(str(info['total_halaman'])))
                dasar = f'{stem}-p{no:0{lebar_pad}d}'
                dibelah, info_hlm, ts = _info_dengan_sisi(info, im, belah=belah, sisi=sisi)
                if dibelah:
                    keyak_b = round(float(ts.get('keyakinan', 0.8)) if belah == 'otomatis' else 1.0, 2)
                    for sisi_b, bagian in belah_halaman(im):
                        info_b = dict(
                            info_hlm,
                            belahan=sisi_b,
                            tata='tunggal',
                            sisi=sisi_b,
                            keyakinan=keyak_b,
                            lebar_pt=round(info['lebar_pt'] / 2.0, 2),
                        )
                        yield (f'{dasar}-{sisi_b}', bagian, info_b) if dengan_info else (f'{dasar}-{sisi_b}', bagian)
                else:
                    yield (dasar, im, info_hlm) if dengan_info else (dasar, im)
        elif jalur.lower().endswith(EKST_GAMBAR):
            im = buka_gambar(jalur)
            stem = os.path.splitext(os.path.basename(jalur))[0]
            info = {
                'berkas': os.path.basename(jalur),
                'halaman_pdf': None,
                'total_halaman': 1,
                'belahan': None,
                'lebar_pt': round(im.width * 72.0 / 300.0, 2),
                'tinggi_pt': round(im.height * 72.0 / 300.0, 2),
                'rotasi': 0,
                'metode': 'gambar',
            }
            dibelah, info_hlm, ts = _info_dengan_sisi(info, im, belah=belah, sisi=sisi)
            if dibelah:
                keyak_b = round(float(ts.get('keyakinan', 0.8)) if belah == 'otomatis' else 1.0, 2)
                for sisi_b, bagian in belah_halaman(im):
                    info_b = dict(
                        info_hlm,
                        belahan=sisi_b,
                        tata='tunggal',
                        sisi=sisi_b,
                        keyakinan=keyak_b,
                        lebar_pt=round(info['lebar_pt'] / 2.0, 2),
                    )
                    yield (f'{stem}-{sisi_b}', bagian, info_b) if dengan_info else (f'{stem}-{sisi_b}', bagian)
            else:
                yield (stem, im, info_hlm) if dengan_info else (stem, im)
        else:
            raise SystemExit(f'ERROR: bukan PDF/gambar/folder: {jalur}')
