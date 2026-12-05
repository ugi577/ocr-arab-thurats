# -*- coding: utf-8 -*-
"""Uji EPUB Fixed-Layout & sidecar FXL (Kontrak EPUB FXL v1, `docs/KONTRAK-EPUB-FXL.md`) — tanpa jaringan."""
import io
import json
import os
import tempfile
import unicodedata
import unittest
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from unittest import mock

from PIL import Image, ImageDraw
import pymupdf

from ocr_arab import arab, epub, mcp_server, pdf, skema, ubah
from ocr_arab import model as _model_ocr
from ocr_arab.cli import main

# Uji tak boleh terpengaruh berkas env pengguna (~/.config/ocr-arab/env): lihat test_ocr_arab.py.
_model_ocr.KUNCI_GLOBAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'tidak-ada.env')
for _k in ('OCR_ARAB_MODEL', 'OCR_ARAB_MODEL_CADANGAN'):
    os.environ.pop(_k, None)

NS = {
    'o': 'http://www.idpf.org/2007/opf',
    'dc': 'http://purl.org/dc/elements/1.1/',
    'c': 'urn:oasis:names:tc:opendocument:xmlns:container',
    'h': 'http://www.w3.org/1999/xhtml',
    'e': 'http://www.idpf.org/2007/ops',
}
WAKTU = datetime(2026, 11, 27, 10, 0, 0, tzinfo=timezone.utc)

PARAGRAF_1 = (
    'الْمِيَاهُ الَّتِي يَجُوزُ بِهَا التَّطْهِيرُ سَبْعُ مِيَاهٍ: مَاءُ السَّمَاءِ، وَمَاءُ الْبَحْرِ، وَمَاءُ النَّهْرِ، '
    'وَمَاءُ الْبِئْرِ، وَمَاءُ الْعَيْنِ، وَمَاءُ الثَّلْجِ، وَمَاءُ الْبَرَدِ. ثُمَّ الْمِيَاهُ عَلَى أَرْبَعَةِ أَقْسَامٍ: '
    'طَاهِرٌ مُطَهِّرٌ غَيْرُ مَكْرُوهٍ وَهُوَ الْمَاءُ الْمُطْلَقُ، وَطَاهِرٌ مُطَهِّرٌ مَكْرُوهٌ وَهُوَ الْمَاءُ الْمُشَمَّسُ (١)، '
    'وَطَاهِرٌ غَيْرُ مُطَهِّرٍ وَهُوَ الْمَاءُ الْمُسْتَعْمَلُ وَالْمُتَغَيِّرُ بِمَا خَالَطَهُ مِنَ الطَّاهِرَاتِ.'
)
PARAGRAF_2 = (
    'وَمَاءٌ نَجِسٌ وَهُوَ الَّذِي حَلَّتْ فِيهِ نَجَاسَةٌ وَهُوَ دُونَ الْقُلَّتَيْنِ، أَوْ كَانَ قُلَّتَيْنِ فَتَغَيَّرَ. '
    'وَالْقُلَّتَانِ خَمْسُمِائَةِ رِطْلٍ بَغْدَادِيٍّ تَقْرِيبًا فِي الْأَصَحِّ.'
)
HAMISY_1 = '(١) أي المسخن بالشمس في إناء منطبع في بلد حار، وكراهته طبية لا شرعية عند بعضهم.'


def _blok(jenis, teks='', rata='rata_kanan_kiri', shadr='', ajuz='', baris_tabel=None):
    return {'jenis': jenis, 'rata': rata, 'teks': teks, 'shadr': shadr, 'ajuz': ajuz, 'baris_tabel': baris_tabel or []}


def _halaman_kitab(sumber=None, tepi=None):
    mentah = {
        'halaman': '١٢',
        'kepala': 'كتاب الطهارة',
        'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'atas_tengah', 'ada_garis_hamisy': True},
        'blok': [_blok('judul', 'بَابُ الْمِيَاهِ', rata='tengah'), _blok('paragraf', PARAGRAF_1), _blok('paragraf', PARAGRAF_2)],
        'hamisy': [HAMISY_1],
        'tepi': tepi or [],
    }
    return skema.normalisasi_halaman(mentah, profil='arab', sumber=sumber or {'lebar_pt': 420.0, 'tinggi_pt': 595.0})


def _halaman_campur():
    mentah = {
        'halaman': '7',
        'kepala': '',
        'tata_letak': {'jenis': 'syair', 'kolom': 2, 'posisi_nomor': 'bawah_tengah', 'ada_garis_hamisy': False},
        'blok': [
            _blok('judul', 'Bab Air', rata='tengah'),
            _blok('syair', shadr='قِفَا نَبْكِ مِنْ ذِكْرَى حَبِيبٍ وَمَنْزِلِ', ajuz='بِسِقْطِ اللِّوَى بَيْنَ الدَّخُولِ فَحَوْمَلِ'),
            _blok('tabel', baris_tabel=[['الكلمة', 'Makna'], ['الْحَمْدُ', 'Pujian (sanjungan).']]),
            _blok('paragraf', 'Air yang boleh dipakai bersuci ada tujuh macam.\nBaris kedua paragraf ini.'),
        ],
        'hamisy': [],
        'tepi': ['حاشية جانبية أولى', {'teks': 'catatan tepi kedua', 'lapisan': 'syarah'}],
    }
    return skema.normalisasi_halaman(mentah, profil='dwibahasa', sumber={'lebar_pt': 400.0, 'tinggi_pt': 560.0})


def _citra_bergaris(n=8, w=800, h=1100, garis_setelah=None, bingkai=False, akhir_pendek=True):
    """Halaman sintetis: `n` "baris teks" (deretan balok kata pendek), opsional garis hamisy & bingkai."""
    im = Image.new('L', (w, h), 255)
    g = ImageDraw.Draw(im)
    kiri, kanan = int(w * 0.12), int(w * 0.88)
    y, kotak = int(h * 0.10), []
    for i in range(n):
        x1 = kanan
        batas_kiri = kiri + (int((kanan - kiri) * 0.55) if (akhir_pendek and i == n - 1) else 0)
        k = 0
        while x1 - 46 >= batas_kiri:                     # "kata" 46 px, celah 14 px, tinggi 16 px
            g.rectangle((x1 - 46, y, x1, y + 16), fill=0)
            if k % 3 == 0:                                # "harakat" kecil di atas sebagian kata
                g.rectangle((x1 - 30, y - 5, x1 - 22, y - 3), fill=0)
            x1 -= 60
            k += 1
        kotak.append((y - 5, y + 16))
        y += 44
        if garis_setelah is not None and i == garis_setelah - 1:
            g.rectangle((int(w * 0.45), y - 14, kanan, y - 13), fill=0)   # garis hamisy tipis & panjang
    if bingkai:
        g.rectangle((int(w * 0.05), int(h * 0.04), int(w * 0.95), int(h * 0.96)), outline=0, width=3)
    return im, kotak


def _pdf_latin(jalur, halaman=2):
    doc = pymupdf.open()
    for no in range(1, halaman + 1):
        hal = doc.new_page(width=400, height=600)
        hal.insert_text((40, 60), f'Baris pertama halaman {no} untuk uji lapisan teks digital.', fontsize=12)
        hal.insert_text((40, 90), 'Baris kedua yang lebih pendek.', fontsize=12)
    doc.save(jalur)
    doc.close()


def _pdf_gambar_saja(jalur):
    im, _ = _citra_bergaris(n=6, w=600, h=800)
    buf = io.BytesIO()
    im.save(buf, format='PNG')
    doc = pymupdf.open()
    hal = doc.new_page(width=300, height=400)
    hal.insert_image(hal.rect, stream=buf.getvalue())
    doc.save(jalur)
    doc.close()


def _kata(baris_list):
    return ' '.join(b['teks'] for b in baris_list).split()


def _periksa_paket(uji, jalur):
    """Pemeriksaan struktur Kontrak v1 Bagian 2; kembalikan (zip, opf, daftar nama xhtml halaman)."""
    z = zipfile.ZipFile(jalur)
    info = z.infolist()
    uji.assertEqual(info[0].filename, 'mimetype')
    uji.assertEqual(info[0].compress_type, zipfile.ZIP_STORED)
    uji.assertEqual(z.read('mimetype'), b'application/epub+zip')
    wadah = ET.fromstring(z.read('META-INF/container.xml'))
    uji.assertEqual(wadah.find('c:rootfiles/c:rootfile', NS).get('full-path'), 'OEBPS/content.opf')
    opf = ET.fromstring(z.read('OEBPS/content.opf'))
    meta = {m.get('property'): m.text for m in opf.findall('o:metadata/o:meta', NS)}
    uji.assertEqual(meta['rendition:layout'], 'pre-paginated')
    uji.assertEqual(meta['rendition:orientation'], 'auto')
    uji.assertEqual(meta['rendition:spread'], 'none')
    uji.assertIn('dcterms:modified', meta)
    uji.assertTrue(opf.find('o:metadata/dc:identifier', NS).text.startswith('urn:syajarah:fxl:'))
    uji.assertIn('Unverified — Bukan Tashih', opf.find('o:metadata/dc:description', NS).text)
    for butir in opf.find('o:manifest', NS):
        uji.assertIn('OEBPS/' + butir.get('href'), z.namelist())
    nav = ET.fromstring(z.read('OEBPS/nav.xhtml'))
    jenis_nav = {n.get('{%s}type' % NS['e']) for n in nav.iter('{%s}nav' % NS['h'])}
    uji.assertEqual(jenis_nav, {'toc', 'page-list'})
    halaman = sorted(n for n in z.namelist() if n.startswith('OEBPS/xhtml/'))
    for n in halaman:
        ET.fromstring(z.read(n))                         # tiap XHTML harus terurai sebagai XML
    uji.assertEqual(len(opf.findall('o:spine/o:itemref', NS)), len(halaman))
    return z, opf, halaman


class PaketEpubFxl(unittest.TestCase):
    def _halaman_fxl(self, teks='السلام عليكم ورحمة الله', rtl=True):
        im, _ = _citra_bergaris(n=4, w=420, h=595)
        return {
            'halaman_pdf': 1, 'belahan': None, 'lebar_pt': 420.0, 'tinggi_pt': 595.0,
            'citra': epub.kemas_citra(im), 'sumber_teks': 'pdf',
            'baris': [{'teks': teks, 'bbox': [0.1, 0.2, 0.9, 0.24], 'rtl': rtl},
                      {'teks': 'teks & <tanda> "kutip"', 'bbox': [0.1, 0.3, 0.6, 0.34], 'rtl': False}],
        }

    def test_struktur_paket_sesuai_kontrak(self):
        with tempfile.TemporaryDirectory() as t:
            jalur = os.path.join(t, 'kitab.epub')
            kosong = dict(self._halaman_fxl(), citra=None, baris=[], sumber_teks='kosong', halaman_pdf=2)
            info = epub.bangun_epub_fxl([self._halaman_fxl(), kosong], jalur, judul='متن الغاية', pengarang='أبو شجاع', waktu=WAKTU)
            self.assertEqual((info['halaman'], info['arah']), (2, 'rtl'))
            self.assertEqual(info['sumber'], {'pdf': 1, 'ocr-taksiran': 0, 'kosong': 1})
            self.assertFalse(os.path.exists(jalur + '.tmp'))
            z, opf, halaman = _periksa_paket(self, jalur)
            self.assertEqual(opf.find('o:spine', NS).get('page-progression-direction'), 'rtl')
            self.assertEqual(opf.find('o:metadata/dc:language', NS).text, 'ar')
            self.assertEqual(opf.find('o:metadata/dc:title', NS).text, 'متن الغاية')
            self.assertEqual(opf.find('o:metadata/dc:creator', NS).text, 'أبو شجاع')
            self.assertEqual(halaman, ['OEBPS/xhtml/page_0001.xhtml', 'OEBPS/xhtml/page_0002.xhtml'])
            self.assertIn('OEBPS/images/page_0001.jpg', z.namelist())
            self.assertNotIn('OEBPS/images/page_0002.jpg', z.namelist())     # halaman tanpa citra tetap ditulis
            h1 = z.read(halaman[0]).decode('utf-8')
            dok = ET.fromstring(h1)
            lembar = dok.find('.//h:div[@class="lembar"]', NS)
            self.assertEqual(lembar[0].tag, '{%s}img' % NS['h'])              # citra dulu, lalu baris berurutan
            baris = lembar.findall('h:p[@class="baris"]', NS)
            self.assertEqual([b.get('dir') for b in baris], ['rtl', 'ltr'])
            self.assertEqual(baris[0].text, 'السلام عليكم ورحمة الله')
            self.assertEqual(baris[1].text, 'teks & <tanda> "kutip"')         # di-escape, terurai kembali utuh
            self.assertIn('content="width=420, height=595"', h1)
            for wajib in ('white-space: nowrap', 'text-align-last: justify', 'color: transparent', 'unicode-bidi: isolate'):
                self.assertIn(wajib, h1)

    def test_arah_ltr_untuk_teks_latin_dan_bisa_dipaksa(self):
        with tempfile.TemporaryDirectory() as t:
            latin = self._halaman_fxl(teks='Air yang boleh dipakai bersuci ada tujuh macam', rtl=False)
            info = epub.bangun_epub_fxl([latin], os.path.join(t, 'a.epub'), judul='Fikih', waktu=WAKTU)
            self.assertEqual(info['arah'], 'ltr')
            _, opf, _ = _periksa_paket(self, os.path.join(t, 'a.epub'))
            self.assertEqual(opf.find('o:metadata/dc:language', NS).text, 'id')
            self.assertEqual(epub.bangun_epub_fxl([latin], os.path.join(t, 'b.epub'), arah='rtl', waktu=WAKTU)['arah'], 'rtl')
        campur = [{'baris': [{'teks': 'كتاب'}, {'teks': 'terjemahan panjang berbahasa Indonesia'}]}]
        self.assertEqual(epub.arah_buku(campur), 'ltr')                       # Arab < 50% huruf
        self.assertEqual(epub.arah_buku([{'baris': []}], judul='كتاب الطهارة'), 'rtl')

    def test_gaya_baris_rumus_kontrak(self):
        teks = 'بِسْمِ اللَّهِ'                                                 # 8 karakter tak-penggabung
        n = sum(1 for c in teks if not unicodedata.combining(c))
        self.assertEqual(n, 8)
        gaya = epub.gaya_baris([0.1, 0.2, 0.9, 0.25], teks, 400, 600)        # w=320, h=30
        self.assertEqual(gaya, 'left:40.0px;top:120.0px;width:320.0px;height:30.0px;line-height:30.0px;font-size:23.4px;')
        panjang = 'ا' * 100                                                   # w/(0,45·n) = 320/45 = 7,1
        self.assertIn('font-size:7.1px;', epub.gaya_baris([0.1, 0.2, 0.9, 0.25], panjang, 400, 600))
        self.assertIn('font-size:6.0px;', epub.gaya_baris([0.1, 0.2, 0.9, 0.25], 'ا' * 500, 400, 600))   # batas bawah
        self.assertIn('font-size:48.0px;', epub.gaya_baris([0.0, 0.0, 1.0, 0.5], 'اب', 800, 1200))        # batas atas
        kecil = epub.gaya_baris([0.5, 0.5, 0.505, 0.502], 'ا', 400, 600)      # lebar/tinggi minimum 8 px
        self.assertIn('width:8.0px;height:8.0px;line-height:8.0px;', kecil)

    def test_paket_deterministik(self):
        with tempfile.TemporaryDirectory() as t:
            a, b = os.path.join(t, 'a.epub'), os.path.join(t, 'b.epub')
            epub.bangun_epub_fxl([self._halaman_fxl()], a, judul='x', waktu=WAKTU)
            epub.bangun_epub_fxl([self._halaman_fxl()], b, judul='x', waktu=WAKTU)
            with open(a, 'rb') as fa, open(b, 'rb') as fb:
                self.assertEqual(fa.read(), fb.read())

    def test_kemas_citra(self):
        besar = Image.new('RGB', (3000, 4400), 'white')
        with Image.open(io.BytesIO(epub.kemas_citra(besar))) as im:
            self.assertEqual((im.format, max(im.size), im.mode), ('JPEG', 2200, 'RGB'))
        with Image.open(io.BytesIO(epub.kemas_citra(Image.new('1', (100, 140), 1)))) as im:
            self.assertEqual(im.mode, 'L')
        tembus = Image.new('RGBA', (20, 20), (0, 0, 0, 0))                    # transparan → putih, bukan hitam
        with Image.open(io.BytesIO(epub.kemas_citra(tembus))) as im:
            self.assertGreater(im.convert('L').getpixel((10, 10)), 240)
        self.assertEqual(epub.kemas_citra(b'jpeg-apa-adanya'), b'jpeg-apa-adanya')
        self.assertIsNone(epub.kemas_citra(None))


class SidecarFxl(unittest.TestCase):
    def test_sidecar_kontrak_v1(self):
        im, _ = _citra_bergaris(n=9, w=840, h=1190, garis_setelah=7)
        h1 = epub.halaman_fxl_dari_ocr(_halaman_kitab(sumber={'halaman_pdf': 5, 'lebar_pt': 420.0, 'tinggi_pt': 595.0}), im)
        h2 = epub.halaman_fxl_dari_ocr(_halaman_campur(), None)
        belah = dict(h1, halaman_pdf=9, belahan='kanan')
        sc = json.loads(json.dumps(epub.sidecar_fxl([h1, h2, belah], judul='متن'), ensure_ascii=False))
        self.assertEqual((sc['format'], sc['versi'], sc['judul'], sc['arah']), ('syajarah-fxl-sidecar', 1, 'متن', 'rtl'))
        self.assertTrue(sc['pembuat'].startswith('ocr-arab '))
        p1, p2, p3 = sc['pages']
        self.assertEqual((p1['halaman'], p1['sumber_teks'], p1['lebar_pt'], p1['tinggi_pt']), (1, 'ocr-taksiran', 420.0, 595.0))
        self.assertEqual(p2['halaman'], 2)                                    # daftar campuran → nomor urut
        self.assertEqual((p3['halaman'], p3['halaman_pdf'], p3['belahan']), (3, 9, 'kanan'))
        self.assertNotIn('belahan', p1)
        for p in sc['pages']:
            self.assertTrue(p['lines'])
            for ln in p['lines']:
                self.assertTrue(ln['text'])
                k, a, kn, b = ln['bbox']
                self.assertTrue(0 <= k < kn <= 1 and 0 <= a < b <= 1, ln)
                self.assertIsInstance(ln['rtl'], bool)
        self.assertTrue(all(ln.get('kelas') == 'tanpa-posisi' for ln in p2['lines']))      # tanpa citra → cadangan
        self.assertFalse(any('kelas' in ln for ln in p1['lines']))

    def test_ukuran_pt_mengikuti_citra_bila_rasio_tak_cocok(self):
        im, _ = _citra_bergaris(n=4, w=400, h=800)                            # belahan: separuh lebar halaman PDF
        h = epub.halaman_fxl_dari_ocr(_halaman_kitab(sumber={'lebar_pt': 800.0, 'tinggi_pt': 800.0, 'belahan': 'kanan'}), im)
        self.assertEqual((h['lebar_pt'], h['tinggi_pt'], h['belahan']), (400.0, 800.0, 'kanan'))
        tanpa = skema.normalisasi_halaman({'halaman': '', 'kepala': '', 'blok': [], 'hamisy': [], 'tepi': []}, profil='arab')
        h = epub.halaman_fxl_dari_ocr(tanpa, im, dpi=100)
        self.assertEqual((h['lebar_pt'], h['tinggi_pt'], h['sumber_teks'], h['baris']), (288.0, 576.0, 'kosong', []))


class TaksiranBaris(unittest.TestCase):
    def test_invarian_kata_tidak_hilang_atau_bertukar(self):
        bergaris, _ = _citra_bergaris(n=9, w=840, h=1190, garis_setelah=7)
        citra_list = (bergaris, Image.new('RGB', (600, 800), 'white'), None)
        for d in (_halaman_kitab(), _halaman_kitab(tepi=['حاشية']), _halaman_campur()):
            atas, bawah, tepi = epub.zona_halaman(d)
            harap = ' '.join(atas + bawah + tepi).split()
            self.assertTrue(harap)
            for im in citra_list:
                baris = epub.taksir_baris_halaman(d, im)
                self.assertEqual(_kata(baris), harap)                         # tak ada kata hilang/berubah/bertukar
                for b in baris:
                    k, a, kn, bw = b['bbox']
                    self.assertTrue(0 <= k < kn <= 1 and 0 <= a < bw <= 1, b)
        kosong = skema.normalisasi_halaman({'halaman': '', 'kepala': '', 'blok': [], 'hamisy': [], 'tepi': []}, profil='arab')
        self.assertEqual(epub.taksir_baris_halaman(kosong, bergaris), [])

    def test_zona_dan_jangkar_garis_hamisy(self):
        d = _halaman_kitab()
        atas, bawah, tepi = epub.zona_halaman(d)
        self.assertEqual(atas[0], 'كتاب الطهارة ١٢')                          # kepala + nomor (posisi atas)
        self.assertEqual((len(atas), bawah, tepi), (4, [HAMISY_1], []))
        im, kotak = _citra_bergaris(n=9, w=840, h=1190, garis_setelah=7)      # 7 baris isi, garis, 2 baris hamisy
        info = epub.analisis_citra(im)
        self.assertEqual(len(info['pita']), 9)
        self.assertEqual(len(info['garis']), 1)
        baris = epub.taksir_baris_halaman(d, im)
        y_garis = info['garis'][0]
        di_bawah = [b for b in baris if (b['bbox'][1] + b['bbox'][3]) / 2 > y_garis]
        self.assertEqual(_kata(di_bawah), HAMISY_1.split())                   # hamisy hanya di bawah garis
        self.assertEqual(_kata(baris[:1]), 'كتاب الطهارة ١٢'.split())          # kepala di pita pertama

    def test_deteksi_pita_citra_sintetis(self):
        im, kotak = _citra_bergaris(n=10, w=900, h=1300, garis_setelah=8, bingkai=True)
        info = epub.analisis_citra(im)
        pita = info['pita']
        self.assertEqual(len(pita), 10)
        self.assertEqual(len(info['garis']), 3)          # tepi atas bingkai, garis hamisy, tepi bawah bingkai
        self.assertEqual(sum(1 for g in info['garis'] if pita[0][1] < g < pita[-1][3]), 1)   # hanya garis hamisy di antara pita
        self.assertEqual(pita, sorted(pita, key=lambda p: p[1]))
        for (kiri, atas, kanan, bawah), (y0, y1) in zip(pita, kotak):
            self.assertAlmostEqual(atas, y0 / 1300, delta=0.006)
            self.assertAlmostEqual(bawah, (y1 + 1) / 1300, delta=0.006)
            self.assertGreater(kiri, 0.09)                                    # bingkai tegak tidak ikut terhitung
            self.assertLess(kanan, 0.91)
        self.assertLess(pita[-1][2] - pita[-1][0], 0.6 * (pita[0][2] - pita[0][0]))   # baris akhir pendek
        miring = im.rotate(0.5, resample=Image.BILINEAR, fillcolor=255)
        self.assertAlmostEqual(len(epub.analisis_citra(miring)['pita']), 10, delta=1)
        self.assertEqual(epub.analisis_citra(Image.new('L', (300, 400), 255))['pita'], [])    # halaman kosong
        self.assertEqual(epub.analisis_citra(Image.new('L', (300, 400), 0))['pita'], [])      # citra gelap

    def test_lebar_teks_dan_sebar(self):
        self.assertEqual(epub.lebar_teks('بِسْمِ'), 3.0)                       # harakat tidak memakan lebar
        self.assertAlmostEqual(epub.lebar_teks('ab 1'), 1.7 * 3 + 1)          # huruf/angka Latin 1,7×
        pita = [[0.1, 0.10, 0.9, 0.14], [0.1, 0.16, 0.9, 0.20], [0.5, 0.22, 0.9, 0.26], [0.1, 0.30, 0.9, 0.34]]
        blok = ['satu dua tiga empat lima enam tujuh delapan sembilan sepuluh', 'penutup pendek saja']
        baris = epub.sebar_teks_ke_pita(blok, pita, rasio_halaman=0.7)
        self.assertEqual(_kata(baris), ' '.join(blok).split())
        self.assertEqual(baris[-1]['teks'], 'penutup pendek saja')            # blok baru mulai di pita baru
        self.assertEqual(baris[-1]['bbox'], pita[3])
        sedikit = epub.sebar_teks_ke_pita(['a b', 'c d', 'e f'], pita[:2], rasio_halaman=0.7)   # pita < blok
        self.assertEqual(_kata(sedikit), 'a b c d e f'.split())

    @unittest.skipUnless(pdf.weasyprint_tersedia(), 'WeasyPrint tidak tersedia di lingkungan ini')
    def test_ketepatan_taksiran_terhadap_baris_pdf_asli(self):
        d = _halaman_kitab()
        with tempfile.TemporaryDirectory() as t:
            jalur = os.path.join(t, 'uji.pdf')
            pdf.bangun_pdf([d], jalur, mode='replika', mesin_pdf='weasyprint')
            with pymupdf.open(jalur) as doc:
                hal = doc[0]
                r = hal.rect
                asli = sorted(
                    ((ln['bbox'][1] + ln['bbox'][3]) / 2 / r.height, len(''.join(sp['text'] for sp in ln['spans']).split()))
                    for blok in hal.get_text('dict')['blocks'] if blok.get('type') == 0
                    for ln in blok['lines'] if ''.join(sp['text'] for sp in ln['spans']).strip()
                )
                pix = hal.get_pixmap(dpi=150)
                im = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        pita = epub.analisis_citra(im)['pita']
        self.assertLessEqual(abs(len(pita) - len(asli)), 2)
        indeks_asli = [k for k, (_, n) in enumerate(asli) for _ in range(n)]
        benar = total = pos = 0
        for b in epub.taksir_baris_halaman(d, im):
            cy = (b['bbox'][1] + b['bbox'][3]) / 2
            k_taksir = min(range(len(asli)), key=lambda k: abs(asli[k][0] - cy))
            for _ in b['teks'].split():
                if pos < len(indeks_asli):
                    total += 1
                    benar += indeks_asli[pos] == k_taksir
                pos += 1
        self.assertGreaterEqual(benar / max(1, total), 0.70, f'{benar}/{total} kata di baris yang tepat')


class BarisPdfDanLapisanTeks(unittest.TestCase):
    def test_baris_teks_pdf_digital(self):
        with tempfile.TemporaryDirectory() as t:
            jalur = os.path.join(t, 'latin.pdf')
            _pdf_latin(jalur, halaman=2)
            hasil = list(pdf.baris_teks_pdf(jalur))
            self.assertEqual([no for no, _, _ in hasil], [1, 2])
            no, info, baris = hasil[1]
            self.assertEqual((info['lebar_pt'], info['tinggi_pt'], info['status']), (400.0, 600.0, 'non_arab'))
            self.assertEqual([b['teks'] for b in baris],
                             ['Baris pertama halaman 2 untuk uji lapisan teks digital.', 'Baris kedua yang lebih pendek.'])
            for b in baris:
                k, a, kn, bw = b['bbox']
                self.assertTrue(0 <= k < kn <= 1 and 0 <= a < bw <= 1)
                self.assertFalse(b['rtl'])
            self.assertAlmostEqual(baris[0]['bbox'][0], 0.1, delta=0.01)       # x=40 dari lebar 400
            self.assertLess(baris[0]['bbox'][3], baris[1]['bbox'][3])
            self.assertEqual([no for no, _, _ in pdf.baris_teks_pdf(jalur, pilih={2})], [2])

    def test_baris_teks_pdf_halaman_berotasi(self):
        with tempfile.TemporaryDirectory() as t:
            jalur = os.path.join(t, 'putar.pdf')
            doc = pymupdf.open()
            hal = doc.new_page(width=400, height=600)
            hal.insert_text((40, 60), 'Halaman ini diputar sembilan puluh derajat.', fontsize=12)
            hal.set_rotation(90)
            doc.save(jalur)
            doc.close()
            (_, info, baris), = list(pdf.baris_teks_pdf(jalur))
            self.assertEqual((info['lebar_pt'], info['tinggi_pt']), (600.0, 400.0))   # ukuran halaman TAMPIL
            k, a, kn, bw = baris[0]['bbox']
            self.assertGreater(k, 0.8)                                         # baris kini tegak di sisi kanan
            self.assertGreater(bw - a, kn - k)

    def test_tentukan_lapisan_teks(self):
        with tempfile.TemporaryDirectory() as t:
            digital, scan = os.path.join(t, 'digital.pdf'), os.path.join(t, 'scan.pdf')
            _pdf_latin(digital)
            _pdf_gambar_saja(scan)
            self.assertEqual(ubah.tentukan_lapisan_teks([digital], 'otomatis'), 'pdf')
            self.assertEqual(ubah.tentukan_lapisan_teks([scan], 'otomatis'), 'ocr')
            self.assertEqual(ubah.tentukan_lapisan_teks([digital, scan], 'otomatis'), 'ocr')
            self.assertEqual(ubah.tentukan_lapisan_teks([scan], 'pdf'), 'pdf')
            self.assertEqual(ubah.tentukan_lapisan_teks([digital], 'ocr'), 'ocr')
            with self.assertRaises(SystemExit):
                ubah.tentukan_lapisan_teks([digital], 'entah')

    def test_format_baru_terdaftar(self):
        for fmt in ('epub-fxl', 'fxl-json'):
            self.assertIn(fmt, ubah.FORMAT_KELUARAN_SAH)
            self.assertIn(fmt, ubah.FORMAT_BACA_SAH)
        self.assertEqual(ubah.urai_format_keluaran('epub-fxl,fxl-json,epub-fxl'), ['epub-fxl', 'fxl-json'])
        with tempfile.TemporaryDirectory() as t:
            jalur = os.path.join(t, 'a.pdf')
            _pdf_latin(jalur, halaman=1)
            self.assertEqual(ubah.klasifikasi_masukan([jalur], ['epub-fxl']), 'visual')
            self.assertTrue(ubah.adalah_berkas_tunggal(os.path.join(t, 'x.epub'), ['epub-fxl']))
            self.assertTrue(ubah.adalah_berkas_tunggal(os.path.join(t, 'x.json'), ['fxl-json']))
            self.assertFalse(ubah.adalah_berkas_tunggal(t, ['epub-fxl']))
            self.assertFalse(ubah.adalah_berkas_tunggal(os.path.join(t, 'x.epub'), ['epub-fxl', 'fxl-json']))


class CliEpubFxl(unittest.TestCase):
    def _tanpa_model(self):
        """Tambalan: jalur ini tidak boleh membuat klien model maupun memuat kunci API."""
        return (
            mock.patch('ocr_arab.cli.buat_klien', side_effect=AssertionError('klien model tidak boleh dibuat')),
            mock.patch('ocr_arab.cli.muat_kunci', side_effect=AssertionError('kunci API tidak boleh dimuat')),
        )

    def test_ubah_pdf_digital_ke_epub_tanpa_model(self):
        with tempfile.TemporaryDirectory() as t:
            sumber, keluar = os.path.join(t, 'kitab.pdf'), os.path.join(t, 'kitab.epub')
            _pdf_latin(sumber, halaman=3)
            a, b = self._tanpa_model()
            with a, b:
                main(['ubah', sumber, '-o', keluar, '--ke', 'epub-fxl', '--halaman', '2-3'])
            z, opf, halaman = _periksa_paket(self, keluar)
            self.assertEqual(len(halaman), 2)                                 # --halaman 2-3
            self.assertEqual(opf.find('o:spine', NS).get('page-progression-direction'), 'ltr')
            self.assertEqual(opf.find('o:metadata/dc:title', NS).text, 'kitab')
            dok = ET.fromstring(z.read(halaman[0]))
            teks = [p.text for p in dok.iter('{%s}p' % NS['h'])]
            self.assertEqual(teks, ['Baris pertama halaman 2 untuk uji lapisan teks digital.', 'Baris kedua yang lebih pendek.'])
            self.assertIn('content="width=400, height=600"', z.read(halaman[0]).decode('utf-8'))

    def test_ubah_pdf_digital_ke_folder_dengan_sidecar(self):
        with tempfile.TemporaryDirectory() as t:
            sumber, keluar = os.path.join(t, 'kitab.pdf'), os.path.join(t, 'keluar')
            _pdf_latin(sumber, halaman=2)
            a, b = self._tanpa_model()
            with a, b:
                main(['ubah', sumber, '-o', keluar, '--ke', 'epub-fxl,fxl-json', '--lapisan-teks', 'pdf', '--kitab', 'Judul Uji'])
            hasil = [os.path.join(keluar, 'hasil-fxl.epub'), os.path.join(keluar, 'hasil-fxl.json')]
            _periksa_paket(self, hasil[0])
            with open(hasil[1], encoding='utf-8') as f:
                sc = json.load(f)
            self.assertEqual((sc['judul'], sc['arah'], [p['halaman'] for p in sc['pages']]), ('Judul Uji', 'ltr', [1, 2]))
            self.assertTrue(all(p['sumber_teks'] == 'pdf' and len(p['lines']) == 2 for p in sc['pages']))

    def test_ubah_pdf_scan_paksa_pdf_menjadi_halaman_kosong(self):
        with tempfile.TemporaryDirectory() as t:
            sumber, keluar = os.path.join(t, 'scan.pdf'), os.path.join(t, 'scan.json')
            _pdf_gambar_saja(sumber)
            a, b = self._tanpa_model()
            with a, b:
                main(['ubah', sumber, '-o', keluar, '--ke', 'fxl-json', '--lapisan-teks', 'pdf'])
            with open(keluar, encoding='utf-8') as f:
                sc = json.load(f)
            self.assertEqual([(p['sumber_teks'], p['lines']) for p in sc['pages']], [('kosong', [])])

    def test_ubah_pdf_scan_otomatis_menuntut_folder(self):
        with tempfile.TemporaryDirectory() as t:
            sumber = os.path.join(t, 'scan.pdf')
            _pdf_gambar_saja(sumber)
            a, b = self._tanpa_model()
            with a, b, self.assertRaises(SystemExit) as galat:
                main(['ubah', sumber, '-o', os.path.join(t, 'scan.epub'), '--ke', 'epub-fxl'])
            self.assertIn('perlu OCR', str(galat.exception))

    def _folder_ocr(self, t):
        folder = os.path.join(t, 'ocr')
        os.makedirs(folder)
        im, _ = _citra_bergaris(n=9, w=840, h=1190, garis_setelah=7)
        for nama, d in (('kitab-p001', _halaman_kitab()), ('kitab-p002', _halaman_campur())):
            with open(os.path.join(folder, f'{nama}.json'), 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)
            im.save(os.path.join(folder, f'{nama}.png'))
        return folder

    def test_ubah_folder_ocr_ke_epub_dan_sidecar_lalu_gabung(self):
        with tempfile.TemporaryDirectory() as t:
            folder, keluar = self._folder_ocr(t), os.path.join(t, 'keluar')
            main(['ubah', folder, '-o', keluar, '--ke', 'epub-fxl,fxl-json', '--kitab', 'متن'])
            hasil = [os.path.join(keluar, 'hasil-fxl.epub'), os.path.join(keluar, 'hasil-fxl.json')]
            z, opf, halaman = _periksa_paket(self, hasil[0])
            self.assertEqual(len(halaman), 2)
            self.assertEqual(opf.find('o:spine', NS).get('page-progression-direction'), 'rtl')
            with open(hasil[1], encoding='utf-8') as f:
                sc = json.load(f)
            self.assertEqual([p['sumber_teks'] for p in sc['pages']], ['ocr-taksiran', 'ocr-taksiran'])
            # teks di EPUB = teks di sidecar = teks halaman OCR (urutan sama)
            for nama_x, p, d in zip(halaman, sc['pages'], (_halaman_kitab(), _halaman_campur())):
                dok = ET.fromstring(z.read(nama_x))
                teks_epub = [e.text for e in dok.iter('{%s}p' % NS['h'])]
                self.assertEqual(teks_epub, [ln['text'] for ln in p['lines']])
                atas, bawah, tepi = epub.zona_halaman(d)
                self.assertEqual(' '.join(teks_epub).split(), ' '.join(atas + bawah + tepi).split())

            tunggal = os.path.join(t, 'satu.epub')
            main(['ubah', folder, '-o', tunggal, '--ke', 'epub-fxl'])
            _periksa_paket(self, tunggal)

            main(['gabung', folder, '--keluaran', 'epub-fxl,fxl-json', '--tanpa-docx'])
            _periksa_paket(self, os.path.join(folder, 'hasil-fxl.epub'))
            self.assertTrue(os.path.isfile(os.path.join(folder, 'hasil-fxl.json')))
            self.assertTrue(os.path.isfile(os.path.join(folder, 'laporan.md')))

    def test_opsi_epub_tanpa_harakat(self):
        # Pilihan pemakai: lapisan teks EPUB + sidecar gundul; bawaan tetap berharakat; JSON OCR tak disentuh.
        with tempfile.TemporaryDirectory() as t:
            folder = self._folder_ocr(t)
            sebelum = {n: open(os.path.join(folder, n), 'rb').read() for n in os.listdir(folder) if n.endswith('.json')}

            def teks_keluaran(nama, *opsi):
                keluar = os.path.join(t, nama)
                main(['ubah', folder, '-o', keluar, '--ke', 'epub-fxl,fxl-json', *opsi])
                z, _, halaman = _periksa_paket(self, os.path.join(keluar, 'hasil-fxl.epub'))
                epub_ = [e.text for x in halaman for e in ET.fromstring(z.read(x)).iter('{%s}p' % NS['h'])]
                with open(os.path.join(keluar, 'hasil-fxl.json'), encoding='utf-8') as f:
                    sidecar = [ln['text'] for p in json.load(f)['pages'] for ln in p['lines']]
                return epub_, sidecar

            asli, sc_asli = teks_keluaran('asli')
            gundul, sc_gundul = teks_keluaran('gundul', '--epub-tanpa-harakat')
            self.assertEqual(asli, sc_asli)
            self.assertEqual(gundul, sc_gundul)
            self.assertNotEqual(asli, gundul)                                  # contoh memang berharakat
            self.assertEqual(gundul, [arab.tanpa_harakat(x) for x in asli])    # hanya tanda yang dibuang
            self.assertFalse(any(unicodedata.combining(c) for x in gundul for c in x))
            for n, isi in sebelum.items():
                with open(os.path.join(folder, n), 'rb') as f:
                    self.assertEqual(f.read(), isi)

    def test_ubah_teks_tanpa_citra_ditolak_jelas(self):
        with tempfile.TemporaryDirectory() as t:
            md = os.path.join(t, 'hasil.md')
            with open(md, 'w', encoding='utf-8') as f:
                f.write('# باب\n\nنص تجريبي قصير.\n')
            with self.assertRaises(SystemExit) as galat:
                main(['ubah', md, '-o', os.path.join(t, 'x.epub'), '--ke', 'epub-fxl'])
            self.assertIn('membutuhkan citra/PDF sumber asli', str(galat.exception))

    def test_mcp_ubah_pdf_digital_tanpa_model(self):
        with tempfile.TemporaryDirectory() as t:
            sumber, keluar = os.path.join(t, 'kitab.pdf'), os.path.join(t, 'kitab.epub')
            _pdf_latin(sumber, halaman=1)
            with mock.patch('ocr_arab.cli.cmd_baca', side_effect=AssertionError('tidak boleh lewat OCR')):
                resp = mcp_server.tangani_pesan({
                    'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                    'params': {'name': 'ubah', 'arguments': {'masukan': [sumber], 'keluar': keluar, 'ke': 'epub-fxl'}},
                })
            self.assertFalse(resp['result']['isError'], resp)
            isi = json.loads(resp['result']['content'][0]['text'])
            self.assertEqual(isi['keluaran'], [keluar])
            self.assertIn('pdf 1', isi['ringkasan'])
            _periksa_paket(self, keluar)
        alat = {a['name']: a for a in mcp_server.TOOLS}
        self.assertIn('epub-fxl', alat['ubah']['inputSchema']['properties']['ke']['description'])
        self.assertIn('lapisan_teks', alat['ubah']['inputSchema']['properties'])


class TemuanTinjauanKedua(unittest.TestCase):
    """Regresi atas temuan peninjau kedua (27 Nov 2026) pada cabang `ugi577/epub-fxl`."""

    def _folder_ocr(self, t):
        folder = os.path.join(t, 'ocr')
        os.makedirs(folder)
        im, _ = _citra_bergaris(n=9, w=840, h=1190, garis_setelah=7)
        with open(os.path.join(folder, 'kitab-p001.json'), 'w', encoding='utf-8') as f:
            json.dump(_halaman_kitab(), f, ensure_ascii=False)
        im.save(os.path.join(folder, 'kitab-p001.png'))
        return folder

    def test_sidecar_di_folder_hasil_tidak_dibaca_sebagai_halaman(self):
        from ocr_arab import ulang, word
        with tempfile.TemporaryDirectory() as t:
            folder = self._folder_ocr(t)
            main(['gabung', folder, '--keluaran', 'epub-fxl,fxl-json', '--tanpa-docx'])
            sidecar = os.path.join(folder, 'hasil-fxl.json')
            with open(sidecar, encoding='utf-8') as f:
                awal = f.read()
            self.assertEqual(json.loads(awal)['format'], 'syajarah-fxl-sidecar')
            # jalankan ulang semua pemindai folder: sidecar tidak boleh jadi halaman hantu / tertimpa
            main(['gabung', folder, '--keluaran', 'md,epub-fxl,fxl-json', '--tanpa-docx'])
            with open(os.path.join(folder, 'manifest.json'), encoding='utf-8') as f:
                manifest = json.load(f)
            self.assertEqual([h['nama'] for h in manifest['halaman']], ['kitab-p001'])
            with open(sidecar, encoding='utf-8') as f:
                self.assertEqual(json.load(f)['format'], 'syajarah-fxl-sidecar')
            main(['ubah', folder, '-o', os.path.join(t, 'lagi'), '--ke', 'epub-fxl,fxl-json'])
            with open(os.path.join(t, 'lagi', 'hasil-fxl.json'), encoding='utf-8') as f:
                self.assertEqual(len(json.load(f)['pages']), 1)
            self.assertEqual(len(word.muat_halaman_dari_jalur(folder)), 1)
            self.assertEqual(len(ubah.muat_masukan_lokal([folder])[1]), 1)
            self.assertIn('hasil-fxl.json', skema.BERKAS_META_JSON)
            self.assertTrue(skema.BERKAS_META_JSON <= set(ulang._BERKAS_META))
            # sidecar bernama bebas di folder hasil tidak boleh ditimpa `gabung`
            bebas = os.path.join(folder, 'kitabku.json')
            with open(bebas, 'w', encoding='utf-8') as f:
                f.write(awal)
            main(['gabung', folder, '--keluaran', 'md', '--tanpa-docx'])
            with open(bebas, encoding='utf-8') as f:
                self.assertEqual(f.read(), awal)
            with open(os.path.join(folder, 'manifest.json'), encoding='utf-8') as f:
                self.assertEqual([h['nama'] for h in json.load(f)['halaman']], ['kitab-p001'])

    def test_mcp_ubah_scan_ke_berkas_epub_ditolak_tanpa_ocr(self):
        with tempfile.TemporaryDirectory() as t:
            scan, keluar = os.path.join(t, 'scan.pdf'), os.path.join(t, 'scan.epub')
            _pdf_gambar_saja(scan)
            with mock.patch('ocr_arab.cli.cmd_baca', side_effect=AssertionError('tidak boleh lewat OCR')) as baca:
                resp = mcp_server.tangani_pesan({
                    'jsonrpc': '2.0', 'id': 7, 'method': 'tools/call',
                    'params': {'name': 'ubah', 'arguments': {'masukan': [scan], 'keluar': keluar, 'ke': 'epub-fxl'}},
                })
            self.assertFalse(baca.called)
            self.assertTrue(resp['result']['isError'])
            self.assertIn('perlu OCR', resp['result']['content'][0]['text'])
            self.assertFalse(os.path.exists(keluar))
            self.assertEqual(ubah.jalur_fxl([scan], os.path.join(t, 'folder'), ['epub-fxl']), 'ocr')
            self.assertIsNone(ubah.jalur_fxl([scan], keluar, ['docx', 'epub-fxl']))

    def test_baris_teks_pdf_kotak_gepeng_dibuang(self):
        with tempfile.TemporaryDirectory() as t:
            jalur = os.path.join(t, 'kecil.pdf')
            doc = pymupdf.open()
            hal = doc.new_page(width=2000, height=2000)
            hal.insert_text((100, 100), '.', fontsize=0.01)
            hal.insert_text((100, 300), 'Baris normal yang terbaca.', fontsize=12)
            doc.save(jalur)
            doc.close()
            (_, _, baris), = list(pdf.baris_teks_pdf(jalur))
            self.assertTrue(baris)
            for b in baris:
                k, a, kn, bw = b['bbox']
                self.assertTrue(k < kn and a < bw, b)

    def test_sidecar_nomor_halaman_unik(self):
        def hal(no, belahan=None):
            return {'halaman_pdf': no, 'belahan': belahan, 'lebar_pt': 400.0, 'tinggi_pt': 600.0, 'citra': None,
                    'baris': [], 'sumber_teks': 'kosong'}
        self.assertEqual([p['halaman'] for p in epub.sidecar_fxl([hal(5), hal(6), hal(9)])['pages']], [5, 6, 9])
        campur = epub.sidecar_fxl([hal(1, 'kanan'), hal(1, 'kiri'), hal(2)])['pages']
        self.assertEqual([p['halaman'] for p in campur], [1, 2, 3])
        self.assertEqual([(p.get('halaman_pdf'), p.get('belahan')) for p in campur], [(1, 'kanan'), (1, 'kiri'), (2, None)])
        self.assertEqual([p['halaman'] for p in epub.sidecar_fxl([hal(1), hal(None), hal(2)])['pages']], [1, 2, 3])
        self.assertEqual([p['halaman'] for p in epub.sidecar_fxl([hal(1), hal(1)])['pages']], [1, 2])   # dua berkas PDF

    def test_arah_buku_menghitung_huruf_bukan_harakat(self):
        arab_berharakat = [{'baris': [{'teks': '\u0628\u0650\u0633\u0652' * 75}]}]       # 150 huruf + 150 harakat
        latin = [{'baris': [{'teks': 'a' * 200}]}]
        self.assertEqual(epub.arah_buku(arab_berharakat + latin), 'ltr')                  # 150 huruf Arab < 200 Latin
        self.assertEqual(epub.arah_buku(arab_berharakat + [{'baris': [{'teks': 'a' * 150}]}]), 'rtl')
        self.assertEqual(epub.arah_buku([{'baris': [{'teks': '\u0661\u0662\u0663 (\u0664)'}]}], judul='Daftar'), 'ltr')  # angka saja

    def test_tepi_sangat_banyak_tetap_berkotak_sah(self):
        mentah = {'halaman': '', 'kepala': '', 'blok': [_blok('paragraf', 'نص')], 'hamisy': [],
                  'tepi': [f'catatan {i}' for i in range(6500)]}
        d = skema.normalisasi_halaman(mentah, profil='arab')
        baris = epub.taksir_baris_halaman(d, None)
        self.assertEqual(len(baris), 6501)
        for b in baris:
            k, a, kn, bw = b['bbox']
            self.assertTrue(0 <= k < kn <= 1 and 0 <= a < bw <= 1, b)


if __name__ == '__main__':
    unittest.main()
