# -*- coding: utf-8 -*-
"""Uji tanpa jaringan: .venv/bin/python -m unittest discover -s tests"""
import json
import os
import tempfile
import unittest
from unittest import mock

from docx import Document
from docx.oxml.ns import qn
from PIL import Image, ImageDraw
import pymupdf

from ocr_arab import arab, ayat, citra, kitab, model, pdf, sintetis, skema, ubah, ukur, ulang, word
from ocr_arab.cli import main

# Uji tak boleh terpengaruh berkas env pengguna (~/.config/ocr-arab/env): model bawaan/cadangan di sana
# bisa membuat uji memanggil jaringan.
model.KUNCI_GLOBAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'tidak-ada.env')
for _k in ('OCR_ARAB_MODEL', 'OCR_ARAB_MODEL_CADANGAN'):
    os.environ.pop(_k, None)

MUSHAF = ayat.cari_berkas()


def _stream_claude(hasil, sumber='none', batas=None):
    """Keluaran `claude -p --output-format stream-json --verbose` tiruan: init → rate_limit_event → result."""
    baris = [{'type': 'system', 'subtype': 'init', 'apiKeySource': sumber}]
    if batas is not None:
        baris.append({'type': 'rate_limit_event', 'rate_limit_info': batas})
    baris.append(dict({'type': 'result', 'subtype': 'success', 'is_error': False}, **hasil))
    return '\n'.join(json.dumps(b) for b in baris)


class Rapikan(unittest.TestCase):
    def test_buang_tak_kasatmata_dan_bentuk_presentasi(self):
        self.assertEqual(arab.rapikan('‏قال‎  ﻻ'), 'قال لا')
        self.assertEqual(arab.rapikan('کتاب'), 'كتاب')

    def test_kurung_ayat_dan_lambang_tidak_disentuh(self):
        s = '﴿قُلْ هُوَ اللَّهُ أَحَدٌ﴾ ﷺ'
        self.assertEqual(arab.rapikan(s), s)

    def test_kata_tidak_berubah(self):
        s = 'بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ ـ ١٢٣'
        self.assertEqual(arab.tanpa_harakat(arab.rapikan(s)), arab.tanpa_harakat(s))

    def test_profil_pegon_menjaga_huruf_jawi(self):
        s = 'چارا ڠاجي ڤݢون ڽاتا ۏالید'
        self.assertEqual(arab.rapikan(s, profil='pegon'), s)


class Periksa(unittest.TestCase):
    def test_teks_bersih(self):
        self.assertEqual(arab.periksa('قَالَ الْمُصَنِّفُ رَحِمَهُ اللَّهُ: [البقرة: ٢٥] (١)'), [])

    def test_temuan(self):
        def ada(s, kunci, **kw):
            hasil = arab.periksa(s, **kw)
            self.assertTrue(any(kunci in p for p in hasil), (kunci, hasil))
        ada('قال the مصنف', 'LATIN')
        ada('﴿قل هو الله أحد', 'KURUNG TIMPANG')
        ada('كَِتاب', 'HARAKAT GANDA')
        ada('اللّّهُ', 'SYADDAH GANDA')
        ada('قال َكتاب', 'HARAKAT TANPA HURUF')
        ada('فی البيت', 'YA PERSIA')
        ada('صفحة ۴۵', 'ANGKA PERSIA')
        ada('صفحة 12 و ١٣', 'ANGKA CAMPUR')
        ada('قال قال قال قال', 'BERULANG')
        ada('هذا ⟦كتب⟧ جديد', 'RAGU')
        ada('وهذاكلامطويلجدابلامسافاتبينالكلمات', 'TERLALU PANJANG')
        ada('قال Привет', 'SKRIP ASING')
        ada('نص \ufffd مكسور', 'RUSAK')

    def test_profil_pegon_dan_dwibahasa(self):
        self.assertEqual(arab.periksa('فی چنتوه ڠاجي ڤݢون', profil='pegon'), [])
        self.assertEqual(arab.periksa('قَالَ الْمُصَنِّفُ artinya berkata pengarang 12 و ١٣', profil='dwibahasa'), [])

    def test_tag_markdown_dari_markitdown_bukan_latin(self):
        self.assertEqual(arab.periksa('**<u>مصحف التبيان</u>**<br>قال'), [])

    def test_syaddah_plus_vokal_bukan_harakat_ganda(self):
        self.assertEqual(arab.periksa('إِنَّ اللَّهَ رَبُّنَا'), [])


class Banding(unittest.TestCase):
    def test_sepakat(self):
        self.assertEqual(arab.banding('قال زيد', 'قال زيد'), [])

    def test_jenis_selisih(self):
        s = arab.banding('قَالَ زَيْدٌ كَلَامًا', 'قَالَ زَيْدٍ كَلَامًا')
        self.assertEqual([(x['a'], x['b'], x['jenis']) for x in s], [('زَيْدٌ', 'زَيْدٍ', 'harakat')])
        s = arab.banding('في سورة البقرة: ٦٣', 'في سورة البقرة: ٦٥')
        self.assertEqual((s[0]['a'], s[0]['b'], s[0]['jenis']), ('٦٣', '٦٥', 'huruf'))


@unittest.skipUnless(MUSHAF, 'berkas mushaf tidak ada di mesin ini')
class Ayat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = ayat.Mushaf(MUSHAF)

    def test_kutipan_benar_lolos(self):
        self.assertEqual(ayat.verifikasi('قوله ﴿وَنَحْنُ لَهُ عَابِدُونَ﴾ [البقرة: ١٣٨]', self.m), [])
        self.assertEqual(ayat.verifikasi('﴿الرحمن الرحيم مالك يوم الدين﴾', self.m), [])

    def test_diringkas_vs_salah_baca(self):
        p = ayat.verifikasi('﴿قَالَ فِرْعَوْنُ مَا عَلِمْتُ لَكُم﴾', self.m)
        self.assertIn('DIRINGKAS', p[0])
        p = ayat.verifikasi('﴿أَيْنَمَا مَعَدَوْهُ﴾', self.m)
        self.assertIn('TAK ADA DI MUSHAF', p[0])

    def test_salah_baca_nyata_juz1_tertangkap(self):
        p = ayat.verifikasi('﴿بِمَا فَتَحَ اللَّهُ عَلَيْهِمْ لِيُحَاجُّوكُمْ﴾', self.m)
        self.assertEqual(len(p), 1)
        self.assertIn('TAK ADA DI MUSHAF', p[0])
        self.assertIn('2:76', p[0])


class Citra(unittest.TestCase):
    def _halaman(self, w=2900, h=4100, latar='white', bingkai=False):
        im = Image.new('RGB', (w, h), latar)
        d = ImageDraw.Draw(im)
        if bingkai:
            d.rectangle((120, 120, 140, h - 120), fill='black')
            d.rectangle((w - 140, 120, w - 120, h - 120), fill='black')
        for y in range(300, h - 300, 120):
            d.rectangle((300, y, w - 300, y + 40), fill='black')
        return im

    def test_siapkan_pas_anggaran(self):
        potongan = citra.siapkan(self._halaman())
        self.assertGreater(len(potongan), 1)
        for p in potongan:
            self.assertLessEqual(max(p.size), citra.MAKS_SISI)
            self.assertLessEqual(p.width * p.height, citra.MAKS_LUAS * 1.01)

    def test_pita_kebal_garis_bingkai_vertikal(self):
        im = self._halaman(bingkai=True)
        potongan = citra.pita(im)
        self.assertGreater(len(potongan), 1)

    def test_pangkas_putih_kertas_kuning_dan_kosong(self):
        self.assertEqual(citra.siapkan(Image.new('RGB', (1000, 1400), 'white')), [])
        self.assertEqual(citra.siapkan(Image.new('RGB', (1000, 1400), (210, 200, 180))), [])
        kuning = self._halaman(w=1000, h=1400, latar=(195, 185, 165))
        hasil = citra.pangkas_putih(kuning)
        self.assertIsNotNone(hasil)
        self.assertLess(hasil.width, 1000)
        # halaman 1-bit berkerapatan tinta sangat rendah (<2%, mis. judul bab / teks jarang) tidak dianggap kosong
        jarang = Image.new('RGB', (2000, 3000), 'white')
        d = ImageDraw.Draw(jarang)
        d.rectangle((700, 400, 1300, 425), fill='black')
        d.rectangle((700, 600, 1300, 625), fill='black')
        self.assertGreaterEqual(len(citra.siapkan(jarang)), 1)

    def test_belah_halaman_urutan_kanan_dulu(self):
        im = Image.new('RGB', (2000, 1200), 'white')
        d = ImageDraw.Draw(im)
        # sisi kanan merah tua (tanda), sisi kiri biru tua
        d.rectangle((1200, 200, 1800, 1000), fill=(150, 20, 20))
        d.rectangle((200, 200, 800, 1000), fill=(20, 20, 150))
        belahan = citra.belah_halaman(im)
        self.assertEqual([s for s, _ in belahan], ['kanan', 'kiri'])
        # cek piksel tengah tiap belahan: kanan harus dominan merah, kiri dominan biru
        rk, gk, bk = belahan[0][1].getpixel((belahan[0][1].width // 2, 600))
        rl, gl, bl = belahan[1][1].getpixel((belahan[1][1].width // 2, 600))
        self.assertGreater(rk, bk)
        self.assertGreater(bl, rl)

    def test_lipat_strip_lebar(self):
        im = Image.new('RGB', (2400, 400), 'white')
        dilipat = citra.lipat(im)
        self.assertGreater(dilipat.height, im.height)
        self.assertLess(dilipat.width, im.width)

    def test_periksa_pdf_dan_geometri(self):
        with tempfile.TemporaryDirectory() as t:
            pdf_path = os.path.join(t, 'contoh.pdf')
            doc = pymupdf.open()
            p1 = doc.new_page(width=450, height=665)
            p1.draw_rect(pymupdf.Rect(50, 50, 400, 100), fill=(0, 0, 0))
            doc.save(pdf_path)
            doc.close()
            info = citra.periksa_pdf(pdf_path)
            self.assertEqual(info['halaman'], 1)
            self.assertEqual(info['jenis'], 'scan')
            self.assertFalse(info['dua_halaman'])
            self.assertAlmostEqual(info['lebar_pt'], 450.0, delta=0.5)

    def _folder_sintetis(self, t, n_pdf, n_png):
        """Tata folder `ocr-arab sintetis`: x.pdf + citra x-pNNN.png yang namanya sama dengan halaman PDF."""
        doc = pymupdf.open()
        for _ in range(n_pdf):
            doc.new_page(width=300, height=400).draw_rect(pymupdf.Rect(30, 30, 270, 60), fill=(0, 0, 0))
        doc.save(os.path.join(t, 'x.pdf'))
        doc.close()
        for i in range(1, n_png + 1):
            self._halaman(w=800, h=1200).save(os.path.join(t, f'x-p{i:03d}.png'))

    def test_urai_masukan_nama_ganda_satu_sumber(self):
        with tempfile.TemporaryDirectory() as t:
            self._folder_sintetis(t, n_pdf=3, n_png=2)
            with self.assertWarns(UserWarning) as cm:
                unit = list(citra.urai_masukan([t], dpi=72, dengan_info=True))
            self.assertEqual([(n, i['berkas']) for n, _, i in unit],
                             [('x-p001', 'x-p001.png'), ('x-p002', 'x-p002.png'), ('x-p003', 'x.pdf')])
            pesan = [str(w.message) for w in cm.warnings]
            self.assertEqual(len(pesan), 2)
            self.assertTrue(pesan[0].startswith('x-p001: nama unit ganda (dari x.pdf)'))

    def test_cli_baca_folder_sintetis_tiap_halaman_sekali(self):
        # dulu PNG dan render PDF bernama sama sama-sama dibaca (biaya model 2×) dan render PDF menimpa JSON-nya
        klien_tiruan = _KlienPalsu([_hal_palsu('بسم الله الرحمن الرحيم')] * 2)
        with tempfile.TemporaryDirectory() as t:
            ds, out = os.path.join(t, 'ds'), os.path.join(t, 'out')
            os.makedirs(ds)
            self._folder_sintetis(ds, n_pdf=2, n_png=2)
            with mock.patch('ocr_arab.cli.buat_klien', return_value=klien_tiruan), self.assertWarns(UserWarning):
                main(['baca', ds, '-o', out, '--model', 'm', '--tanpa-docx'])
            self.assertEqual(len(klien_tiruan.panggilan), 2)
            with open(os.path.join(out, 'manifest.json'), encoding='utf-8') as f:
                m = json.load(f)
            self.assertEqual([h['sumber']['berkas'] for h in m['halaman']], ['x-p001.png', 'x-p002.png'])


class _KlienPalsu:
    """Meniru client.interactions.create: jawaban diambil berurutan dari daftar."""
    def __init__(self, jawaban):
        self.jawaban, self.panggilan = list(jawaban), []
        self.interactions = self

    def create(self, **kw):
        self.panggilan.append(kw)
        j = self.jawaban.pop(0)
        if isinstance(j, Exception):
            raise j
        usage = {'total_input_tokens': 1200, 'total_output_tokens': 350}
        return type('R', (), {
            'output_text': j if isinstance(j, str) else json.dumps(j),
            'status': 'completed',
            'usage': usage,
        })()


class Model(unittest.TestCase):
    def test_klien_gemini_berbatas_waktu_dan_tanpa_ulang_diam_diam_sdk(self):
        # Kuota habis: SDK mematuhi Retry-After (berjam-jam) tanpa pesan bila pengulangannya tidak dimatikan.
        from google import genai
        opsi = model.opsi_http_gemini()
        self.assertEqual(opsi['retry_options'], {'attempts': 1})
        self.assertEqual(opsi['timeout'], model.BATAS_WAKTU_MODEL * 1000)
        with mock.patch.dict(os.environ, {'OCR_ARAB_BATAS_WAKTU': '45'}):
            self.assertEqual(model.opsi_http_gemini()['timeout'], 45000)
        with mock.patch.dict(os.environ, {'GEMINI_API_KEY': 'kunci-uji'}), \
                mock.patch.object(genai, 'Client') as buat:
            model.klien('gemini-4-hydrogen')
        self.assertEqual(buat.call_args.kwargs['http_options'], opsi)

    def test_kuota_harian_habis_tidak_diulang(self):
        class Kuota(Exception):
            status_code = 429

        harian = Kuota('Rate limit exceeded (limit: 20 requests per day on Free Tier). Please retry in 8h47m24s')
        k = _KlienPalsu([harian, {'ok': 1}])
        with self.assertRaisesRegex(RuntimeError, r'setelah 1× percobaan.*per day'):
            model.baca_json_rinci([Image.new('RGB', (10, 10), 'white')], 'p', {'type': 'object'}, model='m', klien_=k, jeda=0)
        self.assertEqual(len(k.panggilan), 1)
        k = _KlienPalsu([Kuota('Rate limit exceeded: requests per minute'), {'ok': 1}])     # per menit: tetap diulang
        data, meta = model.baca_json_rinci([Image.new('RGB', (10, 10), 'white')], 'p', {'type': 'object'}, model='m', klien_=k, jeda=0)
        self.assertEqual((data, meta['percobaan']), ({'ok': 1}, 2))

    def test_bentuk_permintaan_resolusi_thinking_dan_ulang_saat_gagal(self):
        k = _KlienPalsu([RuntimeError('503'), '{"terpotong', {'ok': 1}])
        im = Image.new('RGB', (10, 10), 'white')
        data, meta = model.baca_json_rinci(
            [im], 'p', {'type': 'object'}, model='m', klien_=k, jeda=0,
            resolusi='ultra_high', thinking_level='medium',
        )
        self.assertEqual(data, {'ok': 1})
        self.assertEqual(meta['token_masuk'], 1200)
        self.assertEqual(meta['token_keluar'], 350)
        self.assertEqual(meta['percobaan'], 3)
        self.assertEqual(len(k.panggilan), 3)
        kw = k.panggilan[0]
        self.assertEqual(kw['model'], 'm')
        self.assertEqual([x['type'] for x in kw['input']], ['text', 'image'])
        self.assertEqual(kw['input'][1]['mime_type'], 'image/png')
        self.assertEqual(kw['input'][1]['resolution'], 'ultra_high')
        self.assertEqual(kw['generation_config'], {'thinking_level': 'medium'})
        self.assertEqual(kw['response_format']['mime_type'], 'application/json')
        self.assertIs(kw['store'], False)

    def test_galat_fatal_tidak_diulang(self):
        e = RuntimeError('kunci salah')
        e.code = 403
        k = _KlienPalsu([e, {'ok': 1}])
        with self.assertRaises(RuntimeError):
            model.baca_json([], 'p', {}, klien_=k, jeda=0)
        self.assertEqual(len(k.panggilan), 1)


class _ClaudePalsu:
    """Meniru client.beta.messages.stream(...) → context manager dengan get_final_message()."""
    def __init__(self, teks, stop='end_turn'):
        self.teks, self.stop, self.panggilan = teks, stop, []
        self.beta = self.messages = self

    def stream(self, **kw):
        self.panggilan.append(kw)
        blok = type('B', (), {'type': 'text', 'text': self.teks})()
        usage = type('U', (), {'input_tokens': 10, 'cache_creation_input_tokens': 5,
                               'cache_read_input_tokens': 0, 'output_tokens': 7})()
        pesan = type('M', (), {'content': [blok], 'usage': usage, 'stop_reason': self.stop})()
        induk = self

        class _S:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get_final_message(self):
                return pesan
        induk.terakhir = _S()
        return induk.terakhir


class _OpenAIPalsu:
    def __init__(self, teks):
        self.teks, self.panggilan = teks, []
        self.responses = self

    def create(self, **kw):
        self.panggilan.append(kw)
        return type('R', (), {'output_text': self.teks, 'usage': {'input_tokens': 3, 'output_tokens': 4}})()


class Penyedia(unittest.TestCase):
    SKEMA = {'type': 'object', 'properties': {'a': {'type': 'object', 'properties': {}}}}

    def test_penyedia_dari_nama_model(self):
        self.assertEqual(model.penyedia('gemini-4-hydrogen'), 'gemini')
        self.assertEqual(model.penyedia('claude-opus-5-5'), 'claude')
        self.assertEqual(model.penyedia('gpt-5'), 'openai')
        self.assertEqual(model.penyedia('o4-mini'), 'openai')
        self.assertEqual(model.penyedia('langganan:agy:gemini-4-neon-high'), 'langganan')
        self.assertEqual(model.penyedia('tokenku'), 'tokenku')
        self.assertEqual(model.penyedia('tokenku:claude-opus-5-5'), 'tokenku')
        self.assertEqual(model.penyedia('m'), 'gemini')         # nama tak dikenal: kompatibel lama
        with self.assertRaises(SystemExit):
            model._urai_langganan('langganan:tidakada')

    def test_tokenku_vision_forced_tool_dan_usage(self):
        im = Image.new('RGB', (10, 10), 'white')
        dilihat = {}

        def kirim(body):
            dilihat['body'] = body
            return {'type': 'message', 'stop_reason': 'tool_use',
                    'content': [{'type': 'tool_use', 'name': 'halaman', 'input': {'a': {}, 'ok': 7}}],
                    'usage': {'input_tokens': 20, 'cache_read_input_tokens': 5, 'output_tokens': 9},
                    'tokenku': {'tokens_charged': 30}}
        data, meta = model.baca_json_rinci([im, im], 'p', self.SKEMA, model='tokenku:claude-haiku-5-5',
                                           klien_=kirim, jeda=0, cadangan='')
        self.assertEqual(data, {'a': {}, 'ok': 7})
        self.assertEqual((meta['token_masuk'], meta['token_keluar']), (25, 9))
        b = dilihat['body']
        self.assertEqual(b['model'], 'claude-haiku-5-5')        # prefiks tokenku: dilucuti
        self.assertEqual(b['tool_choice'], {'type': 'tool', 'name': 'halaman'})
        self.assertIs(b['tools'][0]['input_schema']['additionalProperties'], False)   # skema ketat
        jenis = [c['type'] for c in b['messages'][0]['content']]
        self.assertEqual(jenis, ['image', 'image', 'text'])     # dua gambar lalu prompt

    def test_tokenku_jawaban_teks_dan_batas_saldo(self):
        im = Image.new('RGB', (10, 10), 'white')
        # tanpa tool_use: ambil dari blok teks (toleran pagar ```)
        def teks(body):
            return {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': '```json\n{"ok": 1}\n```'}],
                    'usage': {'input_tokens': 4, 'output_tokens': 2}}
        data, _ = model.baca_json_rinci([im], 'p', self.SKEMA, model='tokenku', klien_=teks, jeda=0, cadangan='')
        self.assertEqual(data, {'ok': 1})

        # pool token habis → fatal (tidak diulang), kode batas_langganan
        def habis(body):
            raise model.GalatModel('tokenku 402: insufficient balance', code='batas_langganan')
        try:
            k = {'n': 0}

            def hitung(body):
                k['n'] += 1
                return habis(body)
            with self.assertRaises(RuntimeError):
                model.baca_json_rinci([im], 'p', self.SKEMA, model='tokenku', klien_=hitung, jeda=0, cadangan='')
            self.assertEqual(k['n'], 1)
        finally:
            model._TUMBANG.clear()

    def test_tokenku_klien_butuh_env(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('TOKENKU_BASE_URL', None)
            os.environ.pop('TOKENKU_API_KEY', None)
            with self.assertRaisesRegex(SystemExit, 'TOKENKU_BASE_URL'):
                model.klien('tokenku:claude-haiku-5-5')
        with mock.patch.dict(os.environ, {'TOKENKU_BASE_URL': 'https://x/v1/pkg_a', 'TOKENKU_API_KEY': 'tku_x'}):
            self.assertTrue(callable(model.klien('tokenku')))

    def test_skema_ketat_tidak_mengubah_asli(self):
        ketat = model.skema_ketat(self.SKEMA)
        self.assertIs(ketat['additionalProperties'], False)
        self.assertIs(ketat['properties']['a']['additionalProperties'], False)
        self.assertNotIn('additionalProperties', self.SKEMA)

    def test_claude_gambar_skema_effort_dan_fallback(self):
        k = _ClaudePalsu('{"ok": 1}')
        im = Image.new('RGB', (10, 10), 'white')
        data, meta = model.baca_json_rinci([im], 'p', self.SKEMA, model='claude-opus-5-5', klien_=k,
                                           jeda=0, thinking_level='minimal')
        self.assertEqual(data, {'ok': 1})
        self.assertEqual((meta['penyedia'], meta['token_masuk'], meta['token_keluar']), ('claude', 15, 7))
        kw = k.panggilan[0]
        isi = kw['messages'][0]['content']
        self.assertEqual([x['type'] for x in isi], ['image', 'text'])
        self.assertEqual(isi[0]['source']['media_type'], 'image/png')
        self.assertEqual(kw['output_config']['format']['type'], 'json_schema')
        self.assertIs(kw['output_config']['format']['schema']['additionalProperties'], False)
        self.assertEqual(kw['output_config']['effort'], 'low')
        self.assertEqual(kw['fallbacks'], 'default')

    def test_claude_menolak_tidak_diulang(self):
        k = _ClaudePalsu('', stop='refusal')
        with self.assertRaises(RuntimeError):
            model.baca_json([], 'p', {}, model='claude-sonnet-4-6', klien_=k, jeda=0)
        self.assertEqual(len(k.panggilan), 1)
        self.assertNotIn('fallbacks', k.panggilan[0])

    def test_openai_gambar_dan_strict(self):
        k = _OpenAIPalsu('{"ok": 2}')
        im = Image.new('RGB', (10, 10), 'white')
        data, meta = model.baca_json_rinci([im], 'p', self.SKEMA, model='gpt-5', klien_=k, jeda=0)
        self.assertEqual(data, {'ok': 2})
        self.assertEqual(meta['token_masuk'], 3)
        kw = k.panggilan[0]
        isi = kw['input'][0]['content']
        self.assertEqual([x['type'] for x in isi], ['input_text', 'input_image'])
        self.assertTrue(isi[1]['image_url'].startswith('data:image/png;base64,'))
        self.assertIs(kw['text']['format']['strict'], True)
        self.assertNotIn('reasoning', kw)

    def test_langganan_cli_membaca_berkas_sendiri(self):
        dilihat = {}

        def jalankan(args, cwd):
            dilihat['args'] = args
            dilihat['berkas'] = sorted(os.listdir(cwd))
            return _stream_claude({'structured_output': {'ok': 3},
                                   'usage': {'input_tokens': 4, 'cache_read_input_tokens': 100, 'output_tokens': 9}})
        im = Image.new('RGB', (10, 10), 'white')
        data, meta = model.baca_json_rinci([im, im], 'p', self.SKEMA, model='langganan:claude:haiku',
                                           klien_=jalankan, jeda=0)
        self.assertEqual(data, {'ok': 3})
        self.assertEqual((meta['token_masuk'], meta['token_keluar']), (104, 9))
        a = dilihat['args']
        self.assertEqual(a[:2], ['claude', '-p'])
        self.assertIn('1.png', a[2])
        self.assertEqual(dilihat['berkas'], ['1.png', '2.png'])
        self.assertEqual(a[a.index('--model') + 1], 'haiku')
        self.assertIn('--strict-mcp-config', a)
        self.assertIs(json.loads(a[a.index('--json-schema') + 1])['additionalProperties'], False)
        self.assertEqual(a[a.index('--output-format') + 1:a.index('--output-format') + 3], ['stream-json', '--verbose'])

    def test_claude_langganan_tanpa_kunci_api_di_env_subproses(self):
        hasil = type('R', (), {'returncode': 0, 'stdout': 'ok', 'stderr': ''})()
        env_uji = {'ANTHROPIC_API_KEY': 'sk-uji', 'ANTHROPIC_AUTH_TOKEN': 'tok-uji', 'OCR_ARAB_PENANDA': '1'}
        with mock.patch.dict(os.environ, env_uji), \
                mock.patch('ocr_arab.model.subprocess.run', return_value=hasil) as run:
            model._jalankan_cli(['claude', '-p', 'x'], '.')
            env = run.call_args.kwargs['env']
            self.assertNotIn('ANTHROPIC_API_KEY', env)
            self.assertNotIn('ANTHROPIC_AUTH_TOKEN', env)
            self.assertEqual(env['OCR_ARAB_PENANDA'], '1')
            self.assertIs(run.call_args.kwargs['stdin'], model.subprocess.DEVNULL)   # codex membaca stdin bila terbuka
            model._jalankan_cli(['agy', '-p', 'x'], '.')
            self.assertIsNone(run.call_args.kwargs['env'])     # agy mewarisi env apa adanya
            with mock.patch.dict(os.environ, {'OPENAI_API_KEY': 'sk-uji', 'GEMINI_API_KEY': 'g-uji'}):
                model._jalankan_cli(['codex', 'exec'], '.')
                self.assertNotIn('OPENAI_API_KEY', run.call_args.kwargs['env'])   # paksa login ChatGPT
                model._jalankan_cli(['opencode', 'run'], '.')
                env = run.call_args.kwargs['env']
                self.assertNotIn('GEMINI_API_KEY', env)                            # tak menagih penyedia lewat env
                self.assertEqual(json.loads(env['OPENCODE_CONFIG_CONTENT'])['permission']['*'], 'deny')   # tanpa alat
                self.assertEqual(env['OPENCODE_DISABLE_PROJECT_CONFIG'], '1')
                self.assertEqual(run.call_args.kwargs['timeout'], 300)

    def test_codex_exec_skema_lampiran_dan_batas_pemakaian(self):
        im = Image.new('RGB', (10, 10), 'white')
        dilihat = {}

        def codex_ok(args, cwd):
            dilihat['args'] = args
            with open(args[args.index('--output-schema') + 1], encoding='utf-8') as f:
                dilihat['skema'] = json.load(f)
            with open(args[args.index('-o') + 1], 'w', encoding='utf-8') as f:
                json.dump({'ok': 5}, f)
            return '\n'.join(json.dumps(e) for e in (
                {'type': 'thread.started'}, {'type': 'error', 'message': 'Reconnecting... 1/5'},
                {'type': 'turn.completed', 'usage': {'input_tokens': 7, 'cached_input_tokens': 3, 'output_tokens': 2}}))
        data, meta = model.baca_json_rinci([im, im], 'p', self.SKEMA, model='langganan:codex:gpt-uji',
                                           klien_=codex_ok, jeda=0, cadangan='')
        self.assertEqual(data, {'ok': 5})
        self.assertEqual((meta['token_masuk'], meta['token_keluar']), (10, 2))
        a = dilihat['args']
        self.assertEqual(a[:2], ['codex', 'exec'])
        self.assertEqual(a[a.index('-m') + 1], 'gpt-uji')
        self.assertEqual(a.count('-i'), 2)
        self.assertEqual(a[a.index('--sandbox') + 1], 'read-only')
        self.assertIn('--ephemeral', a)
        for c in ('features.shell_tool=false', 'features.unified_exec=false', 'web_search="disabled"'):
            self.assertEqual(a[a.index(c) - 1], '-c')     # tanpa shell & web
        self.assertIs(dilihat['skema']['additionalProperties'], False)

        def codex_habis(args, cwd):
            pesan = "You've hit your usage limit. Upgrade to Plus to continue using Codex, or try again at Dec 27th."
            return '\n'.join(json.dumps(e) for e in ({'type': 'error', 'message': pesan},
                                                     {'type': 'turn.failed', 'error': {'message': pesan}}))
        try:
            with self.assertRaises(RuntimeError) as cm:
                model.baca_json_rinci([im], 'p', self.SKEMA, model='langganan:codex', klien_=codex_habis,
                                      jeda=0, cadangan='')
            self.assertEqual(cm.exception.__cause__.code, 'batas_langganan')
        finally:
            model._TUMBANG.clear()

    def test_opencode_model_gratis_dan_penjaganya(self):
        im = Image.new('RGB', (10, 10), 'white')

        def oc(teks, cost=0):
            def jalankan(args, cwd):
                jalankan.args = args
                return '\n'.join(json.dumps(e) for e in (
                    {'type': 'step_start', 'part': {}},
                    {'type': 'text', 'part': {'type': 'text', 'text': teks}},
                    {'type': 'step_finish', 'part': {'cost': cost, 'tokens': {'input': 9, 'output': 4,
                                                                             'cache': {'read': 1}}}}))
            return jalankan
        j = oc('```json\n{"ok": 6}\n```')
        data, meta = model.baca_json_rinci([im, im], 'p', self.SKEMA, model='langganan:opencode', klien_=j,
                                           jeda=0, cadangan='')
        self.assertEqual(data, {'ok': 6})
        self.assertEqual((meta['token_masuk'], meta['token_keluar']), (10, 4))
        self.assertEqual(j.args[:3], ['opencode', 'run', '--standalone'])    # konfigurasi tanpa-alat hanya berlaku di sini
        self.assertEqual(j.args[j.args.index('-m') + 1], model._OPENCODE_BAWAAN)
        self.assertEqual(j.args.count('-f'), 2)
        self.assertIn('"additionalProperties": false', j.args[-1])     # skema ikut di prompt
        def oc_habis(args, cwd):     # bentuk galat asli OpenCode saat jatah gratis habis (28 Nov 2026)
            return json.dumps({'type': 'error', 'error': {
                'type': 'provider.free-limit', 'message': 'Free usage limit reached. Connect a provider or subscribe'}})
        try:
            for jalankan, kode in ((oc('{"ok": 1}', cost=0.01), 'kredit'),
                                   (oc('Maaf, model ini tidak mendukung input gambar.'), 'tanpa_gambar'),
                                   (oc_habis, 'batas_langganan')):
                with self.subTest(kode=kode), self.assertRaises(RuntimeError) as cm:
                    model.baca_json_rinci([im], 'p', self.SKEMA, model='langganan:opencode:opencode/uji',
                                          klien_=jalankan, jeda=0, cadangan='')
                self.assertEqual(cm.exception.__cause__.code, kode)
        finally:
            model._TUMBANG.clear()

    def test_rantai_cadangan_dicoba_berurutan(self):
        im = Image.new('RGB', (10, 10), 'white')

        def gagal(args, cwd):
            return _stream_claude({'is_error': True, 'result': 'limit'},
                                  batas={'status': 'rejected', 'isUsingOverage': False})
        try:
            data, meta = model.baca_json_rinci(
                [im], 'p', self.SKEMA, model='langganan:claude', klien_=gagal, jeda=0, coba=1,
                cadangan='gemini-uji, langganan:opencode:opencode/uji',
                klien_cadangan={'gemini-uji': _KlienPalsu([RuntimeError('503 high demand')]),
                                'langganan:opencode:opencode/uji': lambda a, c: json.dumps(
                                    {'type': 'text', 'part': {'text': '{"ok": 7}'}})})
            self.assertEqual(data, {'ok': 7})
            self.assertEqual((meta['model'], meta['cadangan_dari']), ('langganan:opencode:opencode/uji', 'langganan:claude'))
            self.assertIn('gemini-uji: model gagal', meta['alasan_cadangan'])
        finally:
            model._TUMBANG.clear()

    def test_claude_ditolak_bila_bukan_kuota_langganan(self):
        im = Image.new('RGB', (10, 10), 'white')
        aman = {'status': 'allowed', 'isUsingOverage': False, 'overageStatus': 'rejected'}
        kasus = [
            (_stream_claude({'structured_output': {'ok': 1}}, sumber='ANTHROPIC_API_KEY'), 'bukan_langganan'),
            (json.dumps({'is_error': False, 'structured_output': {'ok': 1}}), 'bukan_langganan'),   # tanpa init
            (_stream_claude({'structured_output': {'ok': 1}}, batas=dict(aman, isUsingOverage=True)), 'kredit'),
            (_stream_claude({'is_error': True, 'result': 'limit'}, batas=dict(aman, status='rejected')),
             'batas_langganan'),
        ]
        for keluaran, kode in kasus:
            panggilan = []

            def jalankan(args, cwd, keluaran=keluaran):
                panggilan.append(args)
                return keluaran
            with self.subTest(kode=kode), self.assertRaises(RuntimeError) as cm:
                model.baca_json_rinci([im], 'p', self.SKEMA, model='langganan:claude', klien_=jalankan,
                                      jeda=0, cadangan='')
            self.assertEqual(cm.exception.__cause__.code, kode)
            self.assertEqual(len(panggilan), 1)        # fatal: tidak diulang
        model._TUMBANG.clear()
        data, _ = model.baca_json_rinci([im], 'p', self.SKEMA, model='langganan:claude', jeda=0, cadangan='',
                                        klien_=lambda a, c: _stream_claude({'structured_output': {'ok': 2}}, batas=aman))
        self.assertEqual(data, {'ok': 2})

    def test_cadangan_saat_batas_langganan_claude_habis(self):
        im = Image.new('RGB', (10, 10), 'white')
        utama = []

        def claude_habis(args, cwd):
            utama.append(args)
            return _stream_claude({'is_error': True, 'result': 'limit'},
                                  batas={'status': 'rejected', 'isUsingOverage': False, 'resetsAt': 1795877400})
        gemini = _KlienPalsu([{'ok': 'cadangan-1'}, {'ok': 'cadangan-2'}])
        try:
            data, meta = model.baca_json_rinci([im], 'p', self.SKEMA, model='langganan:claude', klien_=claude_habis,
                                               cadangan='gemini-uji', klien_cadangan=gemini, jeda=0)
            self.assertEqual(data, {'ok': 'cadangan-1'})
            self.assertEqual((meta['model'], meta['cadangan_dari']), ('gemini-uji', 'langganan:claude'))
            self.assertIn('batas langganan Claude habis', meta['alasan_cadangan'])
            self.assertEqual(len(utama), 1)
            # halaman berikutnya: Claude yang tumbang dilewati, langsung ke cadangan
            data, meta = model.baca_json_rinci([im], 'p', self.SKEMA, model='langganan:claude', klien_=claude_habis,
                                               cadangan='gemini-uji', klien_cadangan=gemini, jeda=0)
            self.assertEqual(data, {'ok': 'cadangan-2'})
            self.assertIn('langganan:claude dilewati:', meta['alasan_cadangan'])
            self.assertEqual(len(utama), 1)
            # setelah LAMA_TUMBANG lewat, model utama dicoba lagi
            with mock.patch.object(model, 'LAMA_TUMBANG', 0):
                with self.assertRaises(RuntimeError) as cm:    # cadangan tiruan sudah tak punya jawaban
                    model.baca_json_rinci([im], 'p', self.SKEMA, model='langganan:claude', klien_=claude_habis,
                                          cadangan='gemini-uji', klien_cadangan=gemini, jeda=0, coba=1)
                self.assertIn('batas langganan Claude habis', str(cm.exception))     # alasan utama tetap terbaca
                self.assertIn('semua model gagal', str(cm.exception))
                self.assertIn('gemini-uji:', str(cm.exception))
                self.assertIsInstance(cm.exception.__cause__.__cause__, IndexError)
            self.assertEqual(len(utama), 2)
            # kunci cadangan tak ada: halaman ini gagal (RuntimeError), proses tidak berhenti (SystemExit)
            model._TUMBANG.clear()
            with mock.patch.dict(os.environ):
                os.environ.pop('GEMINI_API_KEY', None)
                with self.assertRaisesRegex(RuntimeError, 'GEMINI_API_KEY belum ada'):
                    model.baca_json_rinci([im], 'p', self.SKEMA, model='langganan:claude', klien_=claude_habis,
                                          cadangan='gemini-4-hydrogen', jeda=0)
            # tanpa cadangan: galat model utama naik apa adanya
            with self.assertRaisesRegex(RuntimeError, 'batas langganan'):
                model.baca_json_rinci([im], 'p', self.SKEMA, model='langganan:claude', klien_=claude_habis,
                                      cadangan='', jeda=0)
        finally:
            model._TUMBANG.clear()

    def test_halaman_hasil_cadangan_diberi_peringatan(self):
        meta = {'model': 'gemini-uji', 'cadangan_dari': 'langganan:claude', 'alasan_cadangan': 'batas habis'}
        d = kitab.baca_halaman([Image.new('RGB', (10, 10), 'white')], model='langganan:claude',
                               baca=lambda g, p, s, model=None: (_hal_palsu('بسم الله'), meta))
        self.assertTrue(d['peringatan'][0].startswith('DIBACA MODEL CADANGAN (gemini-uji)'))
        self.assertEqual(d['meta']['cadangan_dari'], 'langganan:claude')

    def test_langganan_gagal_dan_jawaban_teks(self):
        def gagal(args, cwd):
            return json.dumps({'status': 'ERROR', 'response': 'kuota habis'})
        with self.assertRaises(RuntimeError):
            model.baca_json([], 'p', {}, model='langganan:agy', klien_=gagal, jeda=0, coba=1)

        def ditolak(args, cwd):
            return json.dumps({'status': 'SUCCESS', 'response': '',
                               'denied_actions': [{'action': 'read_file'}]})
        with self.assertRaisesRegex(RuntimeError, 'izin'):
            model.baca_json([], 'p', {}, model='langganan:agy', klien_=ditolak, jeda=0, coba=1)

        im = Image.new('RGB', (10, 10), 'white')

        def teks(args, cwd):
            self.assertNotIn('--model', args)
            izin = json.loads(args[args.index('--settings') + 1])['permissions']['allow']
            self.assertEqual(izin, [f'read_file({os.path.join(cwd, "1.png")})'])
            return json.dumps({'status': 'SUCCESS', 'response': '{"ok": 4}\n', 'usage': {}})
        self.assertEqual(model.baca_json([im], 'p', {}, model='langganan:agy', klien_=teks, jeda=0), {'ok': 4})


class SkemaDanUrut(unittest.TestCase):
    def test_urut_alami_lebih_dari_999_dan_belahan_rtl(self):
        nama = ['kitab-p1000', 'kitab-p002-kiri', 'kitab-p002-kanan', 'kitab-p099', 'kitab-p100']
        self.assertEqual(
            sorted(nama, key=skema.kunci_urut_halaman),
            ['kitab-p002-kanan', 'kitab-p002-kiri', 'kitab-p099', 'kitab-p100', 'kitab-p1000'],
        )

    def test_kompatibel_v1_ke_v2(self):
        v1 = {'halaman': '٥', 'kepala': 'باب', 'matan': ['## فصل', 'الشطر الأول *** الشطر الثاني', 'قال زيد'], 'hamisy': ['(١) بيان']}
        v2 = skema.normalisasi_halaman(v1)
        self.assertEqual(v2['versi'], skema.VERSI_SKEMA)
        self.assertEqual([b['jenis'] for b in v2['blok']], ['judul', 'syair', 'paragraf'])
        self.assertEqual(v2['blok'][1]['shadr'], 'الشطر الأول')
        self.assertEqual(v2['blok'][1]['ajuz'], 'الشطر الثاني')


class Kitab(unittest.TestCase):
    def test_dua_bacaan_melaporkan_selisih_dan_simpan_bacaan_kedua(self):
        a = {
            'halaman': '١٢',
            'kepala': 'باب الفاعل',
            'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'atas_tengah', 'ada_garis_hamisy': True},
            'blok': [
                {'jenis': 'judul', 'rata': 'tengah', 'teks': 'باب', 'shadr': '', 'ajuz': '', 'baris_tabel': []},
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'قال ‏زَيْدٌ ⟦كلاما⟧ (١)', 'shadr': '', 'ajuz': '', 'baris_tabel': []},
            ],
            'hamisy': ['(١) انظر: ٦٣'],
            'tepi': [],
        }
        b = json.loads(json.dumps(a))
        b['blok'][1]['teks'] = 'قال زَيْدٍ ⟦كلاما⟧ (١)'
        b['hamisy'] = ['(١) انظر: ٦٥']
        jawab = [a, b]
        d = kitab.baca_halaman([], model='x', kedua='y', baca=lambda g, p, s, model=None: jawab.pop(0))
        self.assertEqual(d['matan'][1], 'قال زَيْدٌ ⟦كلاما⟧ (١)')
        self.assertIsNotNone(d.get('bacaan_kedua'))
        self.assertEqual(len(d.get('selisih', [])), 2)
        jenis = sorted(p.split(':')[0].split(' setelah')[0] for p in d['peringatan'])
        self.assertEqual(jenis, ['BEDA BACA (harakat)', 'BEDA BACA (huruf)', 'RAGU (ditandai model)'])
        md = kitab.ke_markdown('p001', d)
        self.assertIn('hal. ١٢', md)
        self.assertIn('---', md)
        txt = kitab.ke_teks('p001', d)
        self.assertIn('باب الفاعل', txt)


class WordEkspor(unittest.TestCase):
    def _contoh_halaman(self):
        return [
            skema.normalisasi_halaman(
                {
                    'halaman': '١',
                    'kepala': 'شرح الورقات',
                    'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'atas_kiri', 'ada_garis_hamisy': True},
                    'blok': [
                        {'jenis': 'judul', 'rata': 'tengah', 'teks': 'بسم الله الرحمن الرحيم', 'shadr': '', 'ajuz': '', 'baris_tabel': []},
                        {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'قَالَ الْمُصَنِّفُ ﴿قُلْ هُوَ اللَّهُ أَحَدٌ﴾ و ⟦كلمة⟧.', 'shadr': '', 'ajuz': '', 'baris_tabel': []},
                        {'jenis': 'syair', 'rata': 'tengah', 'teks': '', 'shadr': 'يَقُولُ رَاجِي رَحْمَةِ الْغَفُورِ', 'ajuz': 'دَوْمًا سُلَيْمَانُ هُوَ الْجَمْزُورِي', 'baris_tabel': []},
                        {'jenis': 'tabel', 'rata': 'tengah', 'teks': '', 'shadr': '', 'ajuz': '', 'baris_tabel': [['القسم', 'الحكم'], ['الأول', 'واجب']]},
                    ],
                    'hamisy': ['(١) انظر الأصل ص ١٥.'],
                    'tepi': ['فائدة مهمة في الهامش'],
                },
                sumber={'lebar_pt': 450.0, 'tinggi_pt': 665.0, 'halaman_pdf': 1},
            ),
            skema.normalisasi_halaman(
                {
                    'halaman': '٢',
                    'kepala': 'شرح الورقات',
                    'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'bawah_tengah', 'ada_garis_hamisy': False},
                    'blok': [
                        {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'الفصل الثاني في بيان الأصول.', 'shadr': '', 'ajuz': '', 'baris_tabel': []},
                    ],
                    'hamisy': [],
                    'tepi': [],
                },
                sumber={'lebar_pt': 450.0, 'tinggi_pt': 665.0, 'halaman_pdf': 2},
            ),
        ]

    def test_word_replika_dimensi_rtl_syair_tabel_dan_ekstrak(self):
        with tempfile.TemporaryDirectory() as t:
            jalur = os.path.join(t, 'kitab.docx')
            word.bangun_docx(self._contoh_halaman(), jalur, mode='replika', warna_ayat='marun')
            doc = Document(jalur)
            # ukuran kertas mengikuti PDF sumber (450 × 665 pt)
            self.assertAlmostEqual(doc.sections[0].page_width.pt, 450.0, delta=1.0)
            self.assertAlmostEqual(doc.sections[0].page_height.pt, 665.0, delta=1.0)
            # semua tabel memakai w:bidiVisual (kolom kanan→kiri)
            self.assertGreaterEqual(len(doc.tables), 3)  # kepala 3-kolom, syair 2-kolom, tabel, tepi
            for tbl in doc.tables:
                self.assertIsNotNone(tbl._tbl.tblPr.find(qn('w:bidiVisual')))
            teks = word.ekstrak_teks_docx(jalur)
            self.assertIn('بسم الله الرحمن الرحيم', teks)
            self.assertIn('يَقُولُ رَاجِي', teks)
            self.assertIn('انظر الأصل', teks)
            self.assertIn('فائدة مهمة', teks)
            self.assertIn('الفصل الثاني', teks)

    def test_word_mengalir(self):
        with tempfile.TemporaryDirectory() as t:
            jalur = os.path.join(t, 'mengalir.docx')
            word.bangun_docx(self._contoh_halaman(), jalur, mode='mengalir', ukuran_kertas='A4', tandai_ragu=False)
            doc = Document(jalur)
            self.assertAlmostEqual(doc.sections[0].page_width.cm, 21.0, delta=0.2)
            self.assertIn('[ص ١]', word.ekstrak_teks_docx(jalur))


class Cli(unittest.TestCase):
    def test_siapkan_gabung_word_dan_periksa_docx(self):
        with tempfile.TemporaryDirectory() as t:
            img_path = os.path.join(t, 'a.png')
            Citra()._halaman().save(img_path)
            main(['siapkan', img_path, '-o', os.path.join(t, 'k')])
            self.assertTrue(any(n.startswith('a-') for n in os.listdir(os.path.join(t, 'k'))))
            self.assertTrue(os.path.isfile(os.path.join(t, 'k', 'sumber.json')))

            # uji gabung + word + periksa pada berkas .docx
            out_dir = os.path.join(t, 'hasil')
            os.makedirs(out_dir)
            d = WordEkspor()._contoh_halaman()[0]
            with open(os.path.join(out_dir, 'kitab-p001.json'), 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)
            main(['gabung', out_dir])
            self.assertTrue(os.path.isfile(os.path.join(out_dir, 'manifest.json')))
            self.assertTrue(os.path.isfile(os.path.join(out_dir, 'hasil.docx')))
            self.assertTrue(os.path.isfile(os.path.join(out_dir, 'hasil.txt')))
            self.assertTrue(os.path.isfile(os.path.join(out_dir, 'hasil.md')))

            # hasil.docx punya ⟦كلمة⟧ → periksa harus keluar kode 1
            with self.assertRaises(SystemExit) as c:
                main(['periksa', os.path.join(out_dir, 'hasil.docx')])
            self.assertEqual(c.exception.code, 1)

            # bangun versi mengalir lewat subperintah word
            mengalir = os.path.join(t, 'm.docx')
            main(['word', out_dir, '-o', mengalir, '--mode', 'mengalir', '--bersih'])
            self.assertTrue(os.path.isfile(mengalir))

    def test_tugas_agen_lalu_gabung_memakai_sumber(self):
        """Jalur tanpa API: siapkan → agen menulis JSON di folder citra → gabung (geometri dari sumber.json)."""
        with tempfile.TemporaryDirectory() as t:
            img_path = os.path.join(t, 'a.png')
            Citra()._halaman().save(img_path)
            k = os.path.join(t, 'k')
            main(['siapkan', img_path, '-o', k, '--kitab', 'شرح ابن عقيل', '--profil', 'pegon'])
            with open(os.path.join(k, 'TUGAS.md'), encoding='utf-8') as f:
                tugas = f.read()
            self.assertIn('`a.json` ←', tugas)
            self.assertIn('شرح ابن عقيل', tugas)
            self.assertIn('JAWI / PEGON', tugas)
            self.assertIn('"tata_letak"', tugas)
            self.assertIn(f'ocr-arab gabung {k}', tugas)

            d = {'halaman': '١', 'kepala': '', 'blok': [{'jenis': 'paragraf', 'teks': 'بسم الله'}],
                 'hamisy': [], 'tepi': [], 'meta': {'model': 'agen-uji'}}
            with open(os.path.join(k, 'a.json'), 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)
            main(['gabung', k])
            with open(os.path.join(k, 'a.json'), encoding='utf-8') as f:
                hasil = json.load(f)
            with open(os.path.join(k, 'sumber.json'), encoding='utf-8') as f:
                sumber = json.load(f)
            self.assertEqual(hasil['sumber'], sumber['a'])
            self.assertEqual(hasil['meta'], {'model': 'agen-uji'})
            self.assertTrue(os.path.isfile(os.path.join(k, 'hasil.docx')))


class Ukur(unittest.TestCase):
    def test_identik_dan_rapikan_aman(self):
        ref = 'قَالَ الْمُصَنِّفُ رَحِمَهُ اللَّهُ: لا بأس.'
        # beda hanya karakter tak kasatmata & bentuk presentasi → setelah arab.rapikan = identik
        has = '‏قَالَ‎ الْمُصَنِّفُ رَحِمَهُ اللَّهُ: ﻻ بأس.'
        r = ukur.ukur(has, ref)
        self.assertEqual((r['cer'], r['wer'], r['der']), (0.0, 0.0, 0.0))
        self.assertEqual(r['selisih_terbesar'], [])

    def test_tidak_normalisasi_hamzah_atau_ta_marbutah_diam_diam(self):
        r = ukur.ukur('احمد مدرسه', 'أحمد مدرسة')
        self.assertGreater(r['cer'], 0.0)
        self.assertEqual(r['wer'], 1.0)

    def test_der_harakat_dan_opsi_abaikan_harakat(self):
        ref = 'قَالَ زَيْدٌ كَلَامًا'
        has = 'قَالَ زَيْدٍ كَلَامًا'
        r = ukur.ukur(has, ref)
        self.assertGreater(r['cer'], 0.0)
        self.assertAlmostEqual(r['wer'], 1 / 3, places=4)
        self.assertEqual(r['harakat_salah'], 1)
        self.assertGreater(r['der'], 0.0)
        self.assertEqual(r['selisih_terbesar'][0]['jenis'], 'harakat')

        # opsi eksplisit --abaikan-harakat: CER/WER = 0, tapi DER tetap melaporkan galat harakat
        r_tanpa = ukur.ukur(has, ref, abaikan_harakat=True)
        self.assertEqual((r_tanpa['cer'], r_tanpa['wer']), (0.0, 0.0))
        self.assertEqual(r_tanpa['harakat_salah'], 1)
        self.assertGreater(r_tanpa['der'], 0.0)

    def test_der_selaraskan_huruf_dasar_saat_ada_sisip_hapus(self):
        # satu kata hilang di tengah, tetapi harakat huruf yang terselaraskan identik → DER = 0
        ref = 'بِسْمِ اللَّهِ الرَّحْمَنِ الرَّحِيمِ'
        has = 'بِسْمِ اللَّهِ الرَّحِيمِ'
        r = ukur.ukur(has, ref)
        self.assertGreater(r['wer'], 0.0)
        self.assertEqual(r['harakat_salah'], 0)
        self.assertEqual(r['der'], 0.0)

    def test_selisih_terbesar_maks_10_dan_cli_multi_format(self):
        import contextlib
        import io
        baris_ref = [f'السطر رقم {i} قال زيد كلاما طويلا' for i in range(1, 15)]
        baris_has = [f'السطر رقم {i} قال عمر حديثا مختلفا جدا' if i <= 12 else b
                     for i, b in enumerate(baris_ref, 1)]
        r = ukur.ukur('\n'.join(baris_has), '\n'.join(baris_ref))
        self.assertEqual(len(r['selisih_terbesar']), 10)
        # terurut menurun menurut bobot
        bobot = [x['bobot'] for x in r['selisih_terbesar']]
        self.assertEqual(bobot, sorted(bobot, reverse=True))

        with tempfile.TemporaryDirectory() as t:
            ref_txt = os.path.join(t, 'ref.txt')
            has_json = os.path.join(t, 'has.json')
            has_docx = os.path.join(t, 'has.docx')
            with open(ref_txt, 'w', encoding='utf-8') as f:
                f.write('قَالَ زَيْدٌ كَلَامًا')
            d = skema.normalisasi_halaman({'matan': ['قَالَ زَيْدٍ كَلَامًا'], 'hamisy': []})
            with open(has_json, 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)
            word.bangun_docx([d], has_docx, mode='mengalir')

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                main(['ukur', has_json, ref_txt, '--json'])
            data = json.loads(buf.getvalue())
            self.assertEqual(data['harakat_salah'], 1)
            self.assertGreater(data['der'], 0.0)

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                main(['ukur', has_docx, ref_txt, '--abaikan-harakat'])
            keluaran = buf2.getvalue()
            self.assertIn('CER', keluaran)
            self.assertIn('WER', keluaran)
            self.assertIn('DER', keluaran)

    def test_ukur_hanya_matan_folder_json_dan_markdown(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as t:
            out_dir = os.path.join(t, 'ocr')
            os.makedirs(out_dir)
            d1 = skema.normalisasi_halaman({
                'halaman': '٦٣',
                'kepala': 'منهاج الطالبين',
                'blok': [
                    {'jenis': 'judul', 'rata': 'tengah', 'teks': 'بسم الله الرحمن الرحيم', 'shadr': '', 'ajuz': '', 'baris_tabel': []},
                    {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'الحمد لله البر الجواد', 'shadr': '', 'ajuz': '', 'baris_tabel': []},
                    {'jenis': 'pemisah', 'rata': 'tengah', 'teks': '', 'shadr': '', 'ajuz': '', 'baris_tabel': []},
                ],
                'hamisy': ['(١) قوله في المنهاج حاشية طويلة جدا'],
                'tepi': ['حاشية جانبية'],
            })
            d2 = skema.normalisasi_halaman({
                'halaman': '٦٤',
                'kepala': 'منهاج الطالبين',
                'blok': [{'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'كتاب الطهارة', 'shadr': '', 'ajuz': '', 'baris_tabel': []}],
                'hamisy': ['(١) الطهارة في اللغة النظافة'],
                'tepi': [],
            })
            with open(os.path.join(out_dir, 'kitab-p063.json'), 'w', encoding='utf-8') as f:
                json.dump(d1, f, ensure_ascii=False)
            with open(os.path.join(out_dir, 'kitab-p064.json'), 'w', encoding='utf-8') as f:
                json.dump(d2, f, ensure_ascii=False)
            md_path = os.path.join(out_dir, 'hasil.md')
            with open(md_path, 'w', encoding='utf-8') as f:
                f.write(kitab.ke_markdown('kitab-p063', d1) + '\n' + kitab.ke_markdown('kitab-p064', d2))
            ref_path = os.path.join(t, 'ref.txt')
            with open(ref_path, 'w', encoding='utf-8') as f:
                f.write('بسم الله الرحمن الرحيم\nالحمد لله البر الجواد\nكتاب الطهارة\n')

            # folder JSON dengan --hanya-matan -> CER & WER = 0.0 (hamisy/tepi/pemisah terbuang)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                main(['ukur', out_dir, ref_path, '--hanya-matan', '--json'])
            data = json.loads(buf.getvalue())
            self.assertEqual((data['cer'], data['wer']), (0.0, 0.0))
            self.assertTrue(data['hanya_matan'])

            # Markdown hasil ke_markdown dengan --hanya-matan -> CER & WER = 0.0
            buf_md = io.StringIO()
            with contextlib.redirect_stdout(buf_md):
                main(['ukur', md_path, ref_path, '--hanya-matan', '--json'])
            data_md = json.loads(buf_md.getvalue())
            self.assertEqual((data_md['cer'], data_md['wer']), (0.0, 0.0))

    def test_ukur_opsi_eksplisit_tanda_baca_nomor_catatan_alif_dan_kasus_minhaj(self):
        import contextlib
        import io
        # Default tetap ketat (tidak menyatukan alif / tanda baca / nomor catatan diam-diam)
        has_minhaj = (
            'ٱلْحَمْدُ للهِ ٱلْبَرِّ(١) ٱلْجَوَادِ(٢) ، ٱلَّذِي جَلَّتْ نِعَمُهُ عَنِ ٱلْإِحْصَاءِ(٣) '
            'بِٱلْأَعْدَادِ ، … فَحَيْثُ أَقُولُ : ( فِي ٱلْأَظْهَرِ ) [٢] — « ٱلْمُحَرَّرُ » ؛ '
            '﴿ وَأَنزَلْنَا مِنَ ٱلسَّمَاءِ مَاءً طَهُورًا ﴾(٤) .'
        )
        ref_shamela = (
            'الحمد لله البر الجواد الذي جلت نعمه عن الإحصاء بالأعداد '
            'فحيث أقول في الأظهر المحرر '
            '{وأنزلنا من السماء ماء طهورا}'
        )
        r_bawaan = ukur.ukur(has_minhaj, ref_shamela, abaikan_harakat=True)
        self.assertFalse(r_bawaan['abaikan_tanda_baca'])
        self.assertFalse(r_bawaan['abaikan_nomor_catatan'])
        self.assertFalse(r_bawaan['satukan_alif'])
        self.assertGreater(r_bawaan['cer'], 0.25)

        # Aktifkan hanya nomor catatan: tanda baca & alif wasla tetap terhitung
        r_cat = ukur.ukur(has_minhaj, ref_shamela, abaikan_harakat=True, abaikan_nomor_catatan=True)
        self.assertGreater(r_cat['cer'], 0.1)
        self.assertNotIn('(١)', ukur.hapus_nomor_catatan(has_minhaj))
        self.assertNotIn('[٢]', ukur.hapus_nomor_catatan(has_minhaj))
        self.assertEqual(ukur.hapus_nomor_catatan('قال(3) نعم[12]'), 'قال نعم')

        # Aktifkan hanya tanda baca (tanpa nomor catatan): angka 1/2/3 tetap tersisa
        self.assertIn('١', ukur.hapus_tanda_baca('ٱلْبَرِّ(١) ،'))
        self.assertEqual(ukur.satukan_alif('ٱ أ إ آ ا\u0654'), 'ا ا ا ا ا')

        # Gabungan semua opsi eksplisit pada kasus Minhaj -> identik 0.0
        r_bersih = ukur.ukur(
            has_minhaj,
            ref_shamela,
            abaikan_harakat=True,
            abaikan_tanda_baca=True,
            abaikan_nomor_catatan=True,
            satukan_alif=True,
        )
        self.assertEqual((r_bersih['cer'], r_bersih['wer']), (0.0, 0.0))

        # CLI melaporkan opsi aktif di keluaran teks dan JSON
        with tempfile.TemporaryDirectory() as t:
            p_has = os.path.join(t, 'has.txt')
            p_ref = os.path.join(t, 'ref.txt')
            with open(p_has, 'w', encoding='utf-8') as f:
                f.write(has_minhaj)
            with open(p_ref, 'w', encoding='utf-8') as f:
                f.write(ref_shamela)

            buf_json = io.StringIO()
            with contextlib.redirect_stdout(buf_json):
                main([
                    'ukur', p_has, p_ref,
                    '--abaikan-harakat', '--abaikan-tanda-baca', '--abaikan-nomor-catatan', '--satukan-alif',
                    '--json',
                ])
            j = json.loads(buf_json.getvalue())
            self.assertEqual((j['cer'], j['wer']), (0.0, 0.0))
            self.assertEqual(
                j['opsi_aktif'],
                ['--abaikan-harakat', '--abaikan-tanda-baca', '--abaikan-nomor-catatan', '--satukan-alif'],
            )
            self.assertTrue(j['abaikan_tanda_baca'])
            self.assertTrue(j['abaikan_nomor_catatan'])
            self.assertTrue(j['satukan_alif'])

            buf_txt = io.StringIO()
            with contextlib.redirect_stdout(buf_txt):
                main([
                    'ukur', p_has, p_ref,
                    '--abaikan-harakat', '--abaikan-tanda-baca', '--abaikan-nomor-catatan', '--satukan-alif',
                ])
            out = buf_txt.getvalue()
            self.assertIn('Opsi aktif', out)
            self.assertIn('--abaikan-tanda-baca', out)
            self.assertIn('--abaikan-nomor-catatan', out)
            self.assertIn('--satukan-alif', out)


class IsolasiPdf(unittest.TestCase):
    def test_hanya_pdf_py_mengimpor_pymupdf(self):
        import ast
        folder = os.path.dirname(pdf.__file__)
        pengimpor_pymupdf = []
        pengimpor_weasyprint = []
        for nama in sorted(os.listdir(folder)):
            if not nama.endswith('.py'):
                continue
            with open(os.path.join(folder, nama), encoding='utf-8') as f:
                pohon = ast.parse(f.read(), filename=nama)
            for node in ast.walk(pohon):
                if isinstance(node, ast.Import):
                    if any(a.name in ('pymupdf', 'fitz') or a.name.startswith('pymupdf.') for a in node.names):
                        pengimpor_pymupdf.append(nama)
                    if any(a.name == 'weasyprint' or a.name.startswith('weasyprint.') for a in node.names):
                        pengimpor_weasyprint.append(nama)
                elif isinstance(node, ast.ImportFrom):
                    mod_nama = node.module or ''
                    if mod_nama in ('pymupdf', 'fitz') or mod_nama.startswith('pymupdf.'):
                        pengimpor_pymupdf.append(nama)
                    if mod_nama == 'weasyprint' or mod_nama.startswith('weasyprint.'):
                        pengimpor_weasyprint.append(nama)
        self.assertEqual(sorted(set(pengimpor_pymupdf)), ['pdf.py'])
        self.assertEqual(sorted(set(pengimpor_weasyprint)), ['pdf.py'])

    def test_fungsi_tipis_pdf_dan_delegasi_citra(self):
        with tempfile.TemporaryDirectory() as t:
            pdf_path = os.path.join(t, 'uji.pdf')
            doc = pymupdf.open()
            p1 = doc.new_page(width=400, height=600)
            p1.insert_text((50, 100), 'Hello page 1')
            p2 = doc.new_page(width=400, height=600)
            p2.insert_text((50, 100), 'Hello page 2')
            doc.save(pdf_path)
            doc.close()

            self.assertEqual(pdf.jumlah_halaman(pdf_path), 2)
            teks = pdf.ekstrak_teks(pdf_path, pilih={2})
            self.assertEqual(len(teks), 1)
            self.assertEqual(teks[0][0], 2)
            self.assertIn('Hello page 2', teks[0][1])

            sampel = pdf.ekstrak_sampel(pdf_path, sampel=5)
            self.assertEqual(sampel['halaman'], 2)
            self.assertEqual(len(sampel['sampel']), 2)

            halaman = list(citra.halaman_pdf(pdf_path, pilih={1}, dpi=72, dengan_info=True))
            self.assertEqual(len(halaman), 1)
            no, im, info = halaman[0]
            self.assertEqual(no, 1)
            self.assertEqual(info['total_halaman'], 2)
            self.assertGreater(im.width, 0)


class DetektorPdf(unittest.TestCase):
    def test_teks_arab_sehat(self):
        teks = (
            'بسم الله الرحمن الرحيم الحمد لله رب العالمين والصلاة والسلام على رسول الله صلى الله عليه وسلم '
            'قال المصنف رحمه الله تعالى في هذا الكتاب المبارك إن العلم نور يهدي إلى الحق '
            'وهذه المسألة مهمة جدا في أصول الفقه والحديث والتفسير.'
        )
        r = pdf.analisis_lapisan_teks(teks)
        self.assertEqual(r['status'], 'sehat')
        self.assertGreaterEqual(r['skor'], 90.0)
        self.assertEqual(r['masalah'], [])

    def test_teks_arab_terbalik_huruf_dan_kata(self):
        # huruf terbalik (visual-order): ة/ى di awal kata, kata fungsi terbalik, akhiran ـلا
        terbalik = (
            'مسب هللا نمحرلا ميحرلا لاق فنصملا همحر هللا يف اذه باتكلا '
            'ةلأسملا ةمهمللا ىلع ةحفصلا نم ةروسلا ةيبرعلا يتلا ناك يف باتكلا'
        )
        r = pdf.analisis_lapisan_teks(terbalik)
        self.assertEqual(r['status'], 'terbalik')
        self.assertIn('terbalik', r['masalah'])
        self.assertLess(r['skor'], 60.0)

        # urutan kata terbalik (huruf benar tapi kata dari kiri ke kanan)
        kata_balik = 'الرحيم الرحمن الله بسم وسلم عليه الله صلى عنه الله رضي الكريم القرآن'
        r2 = pdf.analisis_lapisan_teks(kata_balik)
        self.assertIn('terbalik', r2['masalah'])

    def test_presentation_forms_terdeteksi(self):
        # Arabic Presentation Forms-B (U+FE70–U+FEFC)
        pf_teks = 'ﺑﺴﻢ ﺍﻟﻠﻪ ﺍﻟﺮﺣﻤﻦ ﺍﻟﺮﺣﻴﻢ ﻗﺎﻝ ﺍﻟﻤﺼﻨﻒ ﺭﺣﻤﻪ ﺍﻟﻠﻪ ﺗﻌﺎﻟﻰ ﻓﻲ ﻫﺬﺍ ﺍﻟﻜﺘﺎﺏ'
        r = pdf.analisis_lapisan_teks(pf_teks)
        self.assertIn('presentation_forms', r['masalah'])
        self.assertGreater(r['rincian']['presentation_forms'], 20)
        self.assertLess(r['skor'], 75.0)

    def test_tounicode_rusak_arab_korup_dan_sampah_ascii(self):
        # Pola nyata PDF Arab lama dengan ToUnicode korup (angka/tanwin terjepit dalam kata)
        korup = 'واًمٕمٔمامء وم٢مذا ُم٤م يم٤مٟم٧م اًمؽمسمٞم٦م قمغم احل٥م واحلؼ واخلػم واًمٗمْمٞمٚم٦م اؾمت٘م٤مم'
        r = pdf.analisis_lapisan_teks(korup)
        self.assertIn('tounicode_rusak', r['masalah'])
        self.assertLess(r['skor'], 60.0)

        # Pola nyata karakter U+FFFD / PUA
        fffd = 'بسم الله الرحمن الرحيم \ufffd\ufffd\ufffd\ufffd\ufffd\ufffd قال المصنف في الكتاب'
        r2 = pdf.analisis_lapisan_teks(fffd)
        self.assertIn('tounicode_rusak', r2['masalah'])

        # Pola nyata sampah simbol ASCII dari OCR/ToUnicode rusak
        sampah = "o d* fr-*ry rfi, t :r >$ odi- n(-$ dy\\ CiUrXtrb i ,a-.a .lf CsG\\ {)\\ ) & \\^e & 549r.rbi!\\"
        r3 = pdf.analisis_lapisan_teks(sampah)
        self.assertEqual(r3['status'], 'tounicode_rusak')
        self.assertLess(r3['skor'], 50.0)

    def test_ligatur_terbalik_pdf_digital(self):
        teks = (
            'ودرس المؤلف هذه المسألة في األدلة القرآنية واحلديثية على هؤالء األعالم '
            'والثقافة اإلسالمية في األصول والفقه واحلمد لله رب العالمين.'
        )
        r = pdf.analisis_lapisan_teks(teks)
        self.assertIn('ligatur_terbalik', r['masalah'])
        self.assertLess(r['skor'], 75.0)

    def test_cek_pdf_json_dan_saran_markitdown_vs_ocr(self):
        import contextlib
        import io
        from unittest import mock

        with tempfile.TemporaryDirectory() as t:
            pdf_path = os.path.join(t, 'uji.pdf')
            doc = pymupdf.open()
            doc.new_page(width=450, height=665)
            doc.save(pdf_path)
            doc.close()

            sampel_sehat = {
                'berkas': 'sehat.pdf',
                'halaman': 1,
                'sampel': [{
                    'halaman': 1, 'lebar_pt': 450.0, 'tinggi_pt': 665.0,
                    'teks': 'بسم الله الرحمن الرحيم الحمد لله رب العالمين قال المصنف رحمه الله تعالى في هذا الكتاب المبارك إن العلم نور يهدي إلى الحق.',
                    'pakai_cropbox': False, 'jumlah_gambar': 0,
                }],
            }
            with mock.patch.object(pdf, 'ekstrak_sampel', return_value=sampel_sehat):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    main(['cek-pdf', pdf_path, '--json'])
                hasil = json.loads(buf.getvalue())[0]
                self.assertEqual(hasil['lapisan_teks']['status'], 'sehat')
                self.assertIn('markitdown', hasil['rekomendasi'])

            sampel_rusak = {
                'berkas': 'rusak.pdf',
                'halaman': 1,
                'sampel': [{
                    'halaman': 1, 'lebar_pt': 450.0, 'tinggi_pt': 665.0,
                    'teks': 'مسب هللا نمحرلا ميحرلا لاق فنصملا همحر هللا يف اذه باتكلا ةلأسملا ةمهمللا ىلع ةحفصلا نم ةروسلا ةيبرعلا يتلا ناك يف باتكلا',
                    'pakai_cropbox': False, 'jumlah_gambar': 0,
                }],
            }
            with mock.patch.object(pdf, 'ekstrak_sampel', return_value=sampel_rusak):
                buf2 = io.StringIO()
                with contextlib.redirect_stdout(buf2):
                    main(['cek-pdf', pdf_path])
                teks_cli = buf2.getvalue()
                self.assertIn('terbalik', teks_cli)
                self.assertIn('ocr-arab baca', teks_cli)


class PemeriksaTajam(unittest.TestCase):
    def test_catatan_kaki_seimbang_dan_timpang(self):
        # seimbang: (١) dan (٢) berpasangan (termasuk digit Arab-Indic vs Latin)
        self.assertEqual(
            arab.periksa_catatan_kaki(['قال المصنف (١) وزاد (٢).'], ['(١) انظر الأصل.', '2- بيان آخر.']),
            [],
        )
        # daftar bernomor di awal baris tanpa hamisy bukan catatan kaki
        self.assertEqual(
            arab.periksa_catatan_kaki(['(١) المسألة الأولى.', '(٢) المسألة الثانية.'], []),
            [],
        )
        # penanda di matan tanpa hamisy
        p1 = arab.periksa_catatan_kaki(['قال المصنف (١) في كتابه (٣).'], ['(١) الأصل.'])
        self.assertEqual(len(p1), 1)
        self.assertIn('CATATAN KAKI TIMPANG', p1[0])
        self.assertIn('(٣)', p1[0])
        # hamisy tanpa penanda di matan
        p2 = arab.periksa_catatan_kaki(['قال المصنف (١).'], ['(١) الأصل.', '(٢) زيادة.'])
        self.assertEqual(len(p2), 1)
        self.assertIn('CATATAN KAKI TIMPANG', p2[0])
        self.assertIn('(٢)', p2[0])

    def test_kontinuitas_halaman_dan_laporan_gabung(self):
        urut_sehat = [
            {'nama': 'p001', 'halaman': '١'},
            {'nama': 'p002', 'halaman': '٢'},
            {'nama': 'p003', 'halaman': ''},
            {'nama': 'p004', 'halaman': '٤'},
        ]
        self.assertEqual(kitab.periksa_kontinuitas_halaman(urut_sehat), [])

        bermasalah = [
            {'nama': 'p001', 'halaman': '١٠'},
            {'nama': 'p002', 'halaman': '١٣'},   # loncat
            {'nama': 'p003', 'halaman': '١١'},   # mundur
            {'nama': 'p004', 'halaman': '١١'},   # ganda
        ]
        p = kitab.periksa_kontinuitas_halaman(bermasalah)
        gabung_teks = '\n'.join(p)
        self.assertIn('NOMOR HALAMAN LONCAT', gabung_teks)
        self.assertIn('NOMOR HALAMAN MUNDUR', gabung_teks)
        self.assertIn('NOMOR HALAMAN GANDA', gabung_teks)

        # integrasi gabung -> masuk ke laporan.md
        with tempfile.TemporaryDirectory() as t:
            for item in bermasalah:
                d = skema.normalisasi_halaman({'halaman': item['halaman'], 'matan': ['بسم الله'], 'hamisy': []})
                with open(os.path.join(t, f"{item['nama']}.json"), 'w', encoding='utf-8') as f:
                    json.dump(d, f, ensure_ascii=False)
            main(['gabung', t, '--tanpa-docx'])
            with open(os.path.join(t, 'laporan.md'), encoding='utf-8') as f:
                lap = f.read()
            self.assertIn('Kontinuitas nomor halaman', lap)
            self.assertIn('NOMOR HALAMAN LONCAT', lap)
            self.assertIn('NOMOR HALAMAN MUNDUR', lap)
            self.assertIn('NOMOR HALAMAN GANDA', lap)

    def test_validasi_rujukan_surah_ayat(self):
        self.assertEqual(len(ayat.NAMA_SURAH), 114)
        # tanpa mushaf: dilewati
        self.assertEqual(ayat.verifikasi_rujukan('[البقرة: ٩٩٩]', None), [])

        # uji dengan mushaf tiruan lokal (tanpa ketergantungan berkas luar)
        with tempfile.TemporaryDirectory() as t:
            jalur_m = os.path.join(t, 'mushaf_mini.json')
            data_m = {
                'ayat': [
                    [1, 1, 'بسم الله الرحمن الرحيم'],
                    [1, 7, 'صراط الذين أنعمت عليهم'],
                    [2, 255, 'الله لا إله إلا هو الحي القيوم'],
                    [2, 286, 'لا يكلف الله نفسا إلا وسعها'],
                    [112, 4, 'ولم يكن له كفوا أحد'],
                ]
            }
            with open(jalur_m, 'w', encoding='utf-8') as f:
                json.dump(data_m, f, ensure_ascii=False)
            m = ayat.Mushaf(jalur_m)

            # sah & rujukan kitab non-Quran (tidak boleh false positive)
            self.assertEqual(
                ayat.verifikasi_rujukan('قوله [البقرة: ٢٥٥] و[سورة الفاتحة: ٧] و[صحيح البخاري: ٣٠٠٠]', m),
                [],
            )
            # melebihi jumlah ayat surah
            p = ayat.verifikasi_rujukan('انظر [البقرة: ٢٨٧] و[سورة الفاتحة: ٨] و[الإخلاص: ٥]', m)
            self.assertEqual(len(p), 3)
            for pesan in p:
                self.assertIn('RUJUKAN AYAT MELEBIHI SURAH', pesan)
            # rentang ayat dengan ujung melampaui
            p2 = ayat.verifikasi_rujukan('[البقرة: ٢٨٥-٢٩٠]', m)
            self.assertEqual(len(p2), 1)
            self.assertIn('286', p2[0])


class UbahKonversi(unittest.TestCase):
    def test_urai_markdown_dan_konversi_md_ke_pdf_png_docx_txt(self):
        halaman_asli = WordEkspor()._contoh_halaman()
        teks_md = (
            kitab.ke_markdown('kitab-p001', halaman_asli[0])
            + '\n'
            + kitab.ke_markdown('kitab-p002', halaman_asli[1])
        )
        with tempfile.TemporaryDirectory() as t:
            md_path = os.path.join(t, 'hasil.md')
            with open(md_path, 'w', encoding='utf-8') as f:
                f.write(teks_md)

            out_dir = os.path.join(t, 'keluar')
            main(['ubah', md_path, '-o', out_dir, '--ke', 'pdf,png,docx,txt', '--ukuran', 'A4', '--dpi', '120'])

            pdf_out = os.path.join(out_dir, 'hasil.pdf')
            docx_out = os.path.join(out_dir, 'hasil.docx')
            txt_out = os.path.join(out_dir, 'hasil.txt')
            self.assertTrue(os.path.isfile(pdf_out))
            self.assertTrue(os.path.isfile(docx_out))
            self.assertTrue(os.path.isfile(txt_out))
            self.assertEqual(pdf.jumlah_halaman(pdf_out), 2)
            # Ukuran kertas A4 (~595.3 x 841.9 pt) saat sumber.json tidak ada
            sampel = pdf.ekstrak_sampel(pdf_out, sampel=2)['sampel']
            self.assertAlmostEqual(sampel[0]['lebar_pt'], 21.0 * 72.0 / 2.54, delta=1.5)

            png_files = sorted(n for n in os.listdir(out_dir) if n.endswith('.png'))
            self.assertEqual(len(png_files), 2)
            with Image.open(os.path.join(out_dir, png_files[0])) as im_png:
                self.assertGreater(im_png.width, 100)

            # Teks PDF memuat huruf Arab yang tersambung/terbaca & isi kedua halaman
            teks_pdf = '\n'.join(txt for _, txt in pdf.ekstrak_teks(pdf_out))
            self.assertTrue(len(teks_pdf.strip()) > 30)

            # Konversi .docx -> .txt (tanpa API)
            txt_dari_docx = os.path.join(t, 'dari_docx.txt')
            main(['ubah', docx_out, '-o', txt_dari_docx, '--ke', 'txt'])
            self.assertTrue(os.path.isfile(txt_dari_docx))
            with open(txt_dari_docx, encoding='utf-8') as f:
                isi_txt = f.read()
            self.assertIn('بسم الله الرحمن الرحيم', isi_txt)
            self.assertIn('الفصل الثاني', isi_txt)

    def test_sumber_json_menentukan_ukuran_kertas_pdf(self):
        with tempfile.TemporaryDirectory() as t:
            md_path = os.path.join(t, 'contoh.md')
            with open(md_path, 'w', encoding='utf-8') as f:
                f.write('<!-- hal-001 · hal. ١ -->\n\n## باب العلم\n\nقال المصنف رحمه الله.\n')
            with open(os.path.join(t, 'sumber.json'), 'w', encoding='utf-8') as f:
                json.dump({'hal-001': {'lebar_pt': 420.0, 'tinggi_pt': 610.0}}, f)
            pdf_out = os.path.join(t, 'keluar.pdf')
            main(['ubah', md_path, '-o', pdf_out, '--ke', 'pdf', '--ukuran', 'A4'])
            sampel = pdf.ekstrak_sampel(pdf_out, sampel=1)['sampel'][0]
            self.assertAlmostEqual(sampel['lebar_pt'], 420.0, delta=1.0)
            self.assertAlmostEqual(sampel['tinggi_pt'], 610.0, delta=1.0)

    def test_json_folder_ke_pdf_dan_kombinasi_tidak_masuk_akal(self):
        with tempfile.TemporaryDirectory() as t:
            ocr_dir = os.path.join(t, 'ocr')
            os.makedirs(ocr_dir)
            d = WordEkspor()._contoh_halaman()[0]
            with open(os.path.join(ocr_dir, 'kitab-p001.json'), 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)
            pdf_out = os.path.join(t, 'kitab.pdf')
            main(['ubah', ocr_dir, '-o', pdf_out, '--ke', 'pdf'])
            self.assertTrue(os.path.isfile(pdf_out))
            self.assertEqual(pdf.jumlah_halaman(pdf_out), 1)

            # Kombinasi tidak masuk akal wajib galat jelas
            img_path = os.path.join(t, 'foto.png')
            Citra()._halaman(w=400, h=600).save(img_path)
            txt_path = os.path.join(t, 'teks.txt')
            with open(txt_path, 'w', encoding='utf-8') as f:
                f.write('قال زيد\n')
            pdf_in = os.path.join(t, 'in.pdf')
            doc = pymupdf.open()
            doc.new_page(width=400, height=600)
            doc.save(pdf_in)
            doc.close()

            for argv in (
                ['ubah', img_path, '-o', os.path.join(t, 'o1.png'), '--ke', 'png'],
                ['ubah', img_path, '-o', os.path.join(t, 'o2.pdf'), '--ke', 'pdf'],
                ['ubah', pdf_in, '-o', os.path.join(t, 'o3.pdf'), '--ke', 'pdf'],
                ['ubah', pdf_in, '-o', os.path.join(t, 'o4.png'), '--ke', 'png'],
                ['ubah', txt_path, '-o', os.path.join(t, 'o5.txt'), '--ke', 'txt'],
                ['ubah', img_path, '-o', os.path.join(t, 'o6'), '--ke', 'tidakada'],
            ):
                with self.assertRaises(SystemExit) as ctx:
                    main(argv)
                self.assertIn('ERROR:', str(ctx.exception))

    def test_ubah_visual_dan_baca_keluaran_pdf_pakai_klien_tiruan(self):
        from unittest import mock

        palsu_hal = {
            'halaman': '١',
            'kepala': 'باب',
            'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'atas_tengah', 'ada_garis_hamisy': False},
            'blok': [{'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'بسم الله الرحمن الرحيم', 'shadr': '', 'ajuz': '', 'baris_tabel': []}],
            'hamisy': [],
            'tepi': [],
        }
        klien_tiruan = _KlienPalsu([palsu_hal, palsu_hal])
        with tempfile.TemporaryDirectory() as t:
            img_path = os.path.join(t, 'hal1.png')
            Citra()._halaman(w=800, h=1200).save(img_path)

            out_baca = os.path.join(t, 'out_baca')
            with mock.patch('ocr_arab.cli.buat_klien', return_value=klien_tiruan):
                main([
                    'baca', img_path, '-o', out_baca, '--model', 'm',
                    '--keluaran', 'docx,md,txt,pdf',
                ])
            self.assertEqual(len(klien_tiruan.panggilan), 1)
            for nama in ('hasil.docx', 'hasil.md', 'hasil.txt', 'hasil.pdf', 'manifest.json'):
                self.assertTrue(os.path.isfile(os.path.join(out_baca, nama)), nama)

            out_ubah = os.path.join(t, 'out_ubah')
            with mock.patch('ocr_arab.cli.buat_klien', return_value=klien_tiruan):
                main([
                    'ubah', img_path, '-o', out_ubah, '--ke', 'md,pdf',
                    '--model', 'm', '--kitab', 'المنهاج',
                ])
            self.assertEqual(len(klien_tiruan.panggilan), 2)
            with open(os.path.join(out_ubah, 'hasil.md'), encoding='utf-8') as f:
                self.assertIn('بسم الله الرحمن الرحيم', f.read())
            self.assertTrue(os.path.isfile(os.path.join(out_ubah, 'hasil.pdf')))
            self.assertFalse(os.path.exists(os.path.join(out_ubah, 'hasil.docx')))

            # mode mengalir + teks panjang melimpah jadi multi-halaman PDF
            teks_panjang = '\n'.join(['قَالَ الْمُصَنِّفُ رَحِمَهُ اللَّهُ تَعَالَى هَذَا كَلَامٌ طَوِيلٌ.'] * 80)
            txt_panjang = os.path.join(t, 'panjang.txt')
            with open(txt_panjang, 'w', encoding='utf-8') as f:
                f.write(teks_panjang)
            pdf_panjang = os.path.join(t, 'panjang.pdf')
            main(['ubah', txt_panjang, '-o', pdf_panjang, '--ke', 'pdf', '--mode', 'mengalir', '--ukuran', 'A5'])
            self.assertGreater(pdf.jumlah_halaman(pdf_panjang), 1)


class KategoriKitab(unittest.TestCase):
    def test_skema_dan_prompt_umum_identik_byte_per_byte(self):
        import hashlib
        s_v2 = json.dumps(skema.SKEMA_HALAMAN_V2, ensure_ascii=False, indent=1).encode('utf-8')
        s_umum = json.dumps(skema.skema_halaman('umum'), ensure_ascii=False, indent=1).encode('utf-8')
        self.assertEqual(s_v2, s_umum)
        self.assertEqual(
            hashlib.sha256(s_umum).hexdigest(),
            'd31c4bb31f821ab6a04502bd1d5f733b93469c36c1432cd28a587a2097601010',
        )
        self.assertEqual(kitab.prompt('منهاج', 1, 'arab', True), kitab.prompt('منهاج', 1, 'arab', True, kategori='umum'))
        self.assertEqual(kitab.prompt('منهاج', 1, 'arab', False), kitab.prompt('منهاج', 1, 'arab', False, kategori='umum'))

        # Kategori berlapis menambah field `lapisan` secara opsional pada blok & tepi tanpa mengubah SKEMA_HALAMAN_V2
        for kat in ('matan_syarah', 'matan_syarah_hasyiah'):
            s_lap = skema.skema_halaman(kat)
            props = s_lap['properties']['blok']['items']['properties']
            self.assertIn('lapisan', props)
            self.assertEqual(props['lapisan']['enum'], ['matan', 'syarah', 'hasyiah'])
            tepi_items = s_lap['properties']['tepi']['items']
            self.assertEqual(tepi_items['type'], 'object')
            self.assertEqual(tepi_items['properties']['lapisan']['enum'], ['matan', 'syarah', 'hasyiah'])
        self.assertNotIn('lapisan', skema.SKEMA_HALAMAN_V2['properties']['blok']['items']['properties'])
        self.assertEqual(skema.SKEMA_HALAMAN_V2['properties']['tepi']['items']['type'], 'string')

        # Setiap kategori sah muncul aturannya di prompt
        for kat, kata_kunci in (
            ('matan', 'MATAN MURNI'),
            ('matan_syarah', 'MATAN + SYARAH'),
            ('matan_syarah', 'قوله'),
            ('matan_syarah', 'jangan menggabungkan seluruh halaman'),
            ('matan_syarah_hasyiah', 'HASYIAH'),
            ('matan_syarah_hasyiah', 'قوله'),
            ('matan_syarah_hasyiah', 'jangan menggabungkan seluruh halaman'),
            ('syarah', 'SYARAH'),
            ('hasyiah', 'HASYIAH'),
            ('hadits', 'sanad'),
            ('mushaf', 'MUSHAF'),
        ):
            self.assertIn(kata_kunci, kitab.prompt(kategori=kat))

    def test_normalisasi_lapisan_dan_kompatibilitas_lama(self):
        raw = {
            'halaman': '١',
            'kepala': '',
            'blok': [
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'متن الكتاب', 'lapisan': 'matan'},
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'شرح المصنف', 'lapisan': 'syarah'},
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'حاشية العالم', 'lapisan': 'hasyiah'},
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'بلا طبقة', 'lapisan': 'salah_isi'},
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'قديم'},
            ],
            'hamisy': [],
            'tepi': [],
        }
        d = skema.normalisasi_halaman(raw)
        self.assertEqual(d['blok'][0].get('lapisan'), 'matan')
        self.assertEqual(d['blok'][1].get('lapisan'), 'syarah')
        self.assertEqual(d['blok'][2].get('lapisan'), 'hasyiah')
        self.assertNotIn('lapisan', d['blok'][3])
        self.assertNotIn('lapisan', d['blok'][4])

    def test_siapkan_tugas_gabung_manifest_dan_mushaf_wajib_verifikasi(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as t:
            img_path = os.path.join(t, 'hal.png')
            Citra()._halaman(w=800, h=1200).save(img_path)
            k = os.path.join(t, 'k')
            main(['siapkan', img_path, '-o', k, '--kategori', 'matan_syarah'])
            with open(os.path.join(k, 'TUGAS.md'), encoding='utf-8') as f:
                tugas = f.read()
            self.assertIn('MATAN + SYARAH', tugas)
            self.assertIn('"lapisan"', tugas)

            d = {
                'halaman': '١',
                'kepala': '',
                'blok': [
                    {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': '﴿قُلْ هُوَ اللَّهُ أَحَدٌ﴾ ١', 'lapisan': 'matan'},
                ],
                'hamisy': [],
                'tepi': [],
            }
            with open(os.path.join(k, 'hal.json'), 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)

            # Tanpa data mushaf + kategori mushaf -> peringatan keras di periksa_halaman & laporan.md
            with mock.patch('ocr_arab.ayat.cari_berkas', return_value=None):
                main(['gabung', k, '--kategori', 'mushaf', '--tanpa-docx'])
            with open(os.path.join(k, 'manifest.json'), encoding='utf-8') as f:
                man = json.load(f)
            self.assertEqual(man['kategori'], 'mushaf')
            with open(os.path.join(k, 'laporan.md'), encoding='utf-8') as f:
                lap = f.read()
            self.assertIn('PERINGATAN KERAS', lap)

            # Dengan mushaf tiruan -> verifikasi berjalan tanpa mengubah teks asli
            mushaf_p = os.path.join(t, 'mushaf.json')
            with open(mushaf_p, 'w', encoding='utf-8') as f:
                json.dump({'ayat': [[112, 1, 'قُلْ هُوَ اللَّهُ أَحَدٌ']]}, f, ensure_ascii=False)
            main(['gabung', k, '--kategori', 'mushaf', '--mushaf', mushaf_p, '--tanpa-docx'])
            with open(os.path.join(k, 'hal.json'), encoding='utf-8') as f:
                d_akhir = json.load(f)
            self.assertEqual(d_akhir['blok'][0]['teks'], '﴿قُلْ هُوَ اللَّهُ أَحَدٌ﴾ ١')
            self.assertFalse(any('PERINGATAN KERAS' in p for p in d_akhir['peringatan']))

    def test_word_md_dan_ukur_bedakan_lapisan(self):
        import contextlib
        import io

        d = skema.normalisasi_halaman({
            'halaman': '١',
            'kepala': '',
            'blok': [
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'قَالَ الْمُصَنِّفُ', 'lapisan': 'matan'},
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'أَيْ قَوْلُهُ فِي الْأَصْلِ', 'lapisan': 'syarah'},
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'تَنْبِيهٌ مُهِمٌّ', 'lapisan': 'hasyiah'},
            ],
            'hamisy': [],
            'tepi': [],
        })
        md = kitab.ke_markdown('p001', d)
        self.assertIn('<!-- lapisan: matan -->', md)
        self.assertIn('**قَالَ الْمُصَنِّفُ**', md)
        self.assertIn('<small>تَنْبِيهٌ مُهِمٌّ</small>', md)
        # Round-trip urai_markdown memulihkan lapisan
        d_ulang = skema.urai_markdown_ke_halaman(md)[0]
        self.assertEqual([b.get('lapisan') for b in d_ulang['blok']], ['matan', 'syarah', 'hasyiah'])
        self.assertEqual(d_ulang['blok'][0]['teks'], 'قَالَ الْمُصَنِّفُ')
        self.assertEqual(d_ulang['blok'][2]['teks'], 'تَنْبِيهٌ مُهِمٌّ')

        with tempfile.TemporaryDirectory() as t:
            for mode in ('replika', 'mengalir'):
                docx_p = os.path.join(t, f'{mode}.docx')
                word.bangun_docx([d], docx_p, mode=mode, kategori='matan_syarah_hasyiah')
                doc = Document(docx_p)
                par_matan = next(p for p in doc.paragraphs if 'قَالَ الْمُصَنِّفُ' in p.text)
                par_syarah = next(p for p in doc.paragraphs if 'أَيْ قَوْلُهُ' in p.text)
                par_hasyiah = next(p for p in doc.paragraphs if 'تَنْبِيهٌ مُهِمٌّ' in p.text)
                self.assertTrue(par_matan.runs[0].font.bold)
                self.assertFalse(par_syarah.runs[0].font.bold)
                self.assertLess(par_hasyiah.runs[0].font.size.pt, par_syarah.runs[0].font.size.pt)

            json_p = os.path.join(t, 'h.json')
            md_p = os.path.join(t, 'h.md')
            ref_p = os.path.join(t, 'ref.txt')
            with open(json_p, 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)
            with open(md_p, 'w', encoding='utf-8') as f:
                f.write(md)
            with open(ref_p, 'w', encoding='utf-8') as f:
                f.write('قَالَ الْمُصَنِّفُ\n')

            for masukan in (json_p, md_p):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    main(['ukur', masukan, ref_p, '--hanya-matan', '--json'])
                res = json.loads(buf.getvalue())
                self.assertEqual((res['cer'], res['wer']), (0.0, 0.0))

    def test_lapisan_pada_tepi_dan_kompatibilitas(self):
        import contextlib
        import io

        d = skema.normalisasi_halaman({
            'halaman': '١',
            'kepala': '',
            'blok': [
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'قوله تعالى', 'lapisan': 'hasyiah'},
            ],
            'hamisy': [],
            'tepi': [
                {'teks': '﴿الْحَمْدُ لِلَّهِ﴾', 'lapisan': 'matan'},
                {'teks': 'الثناء الكامل لله', 'lapisan': 'syarah'},
                'حاشية قديمة نصية',
                {'teks': 'بلا طبقة صالحة', 'lapisan': 'ngawur'},
            ],
        })
        self.assertEqual(d['tepi'][0], {'teks': '﴿الْحَمْدُ لِلَّهِ﴾', 'lapisan': 'matan'})
        self.assertEqual(d['tepi'][1], {'teks': 'الثناء الكامل لله', 'lapisan': 'syarah'})
        self.assertEqual(d['tepi'][2], 'حاشية قديمة نصية')
        self.assertEqual(d['tepi'][3], 'بلا طبقة صالحة')

        md = kitab.ke_markdown('p001', d)
        self.assertIn('<!-- catatan tepi -->', md)
        self.assertIn('**﴿الْحَمْدُ لِلَّهِ﴾**', md)
        d_ulang = skema.urai_markdown_ke_halaman(md)[0]
        self.assertEqual(d_ulang['tepi'][0], {'teks': '﴿الْحَمْدُ لِلَّهِ﴾', 'lapisan': 'matan'})
        self.assertEqual(d_ulang['tepi'][1], {'teks': 'الثناء الكامل لله', 'lapisan': 'syarah'})
        self.assertEqual(d_ulang['tepi'][2], 'حاشية قديمة نصية')

        txt = kitab.ke_teks('p001', d)
        self.assertIn('﴿الْحَمْدُ لِلَّهِ﴾', txt)
        self.assertIn('الثناء الكامل لله', txt)
        self.assertIn('حاشية قديمة نصية', txt)

        # periksa_halaman & teks_penuh_halaman tidak gagal pada tepi campuran
        peringatan = kitab.periksa_halaman(d)
        self.assertIsInstance(peringatan, list)
        self.assertIn('﴿الْحَمْدُ لِلَّهِ﴾', skema.teks_penuh_halaman(d))

        # ukur --hanya-matan mengambil tepi berlapis matan dan membuang syarah/hasyiah
        with tempfile.TemporaryDirectory() as t:
            json_p = os.path.join(t, 'h.json')
            md_p = os.path.join(t, 'h.md')
            ref_p = os.path.join(t, 'ref.txt')
            pdf_p = os.path.join(t, 'h.pdf')
            with open(json_p, 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)
            with open(md_p, 'w', encoding='utf-8') as f:
                f.write(md)
            with open(ref_p, 'w', encoding='utf-8') as f:
                f.write('﴿الْحَمْدُ لِلَّهِ﴾\n')
            for masukan in (json_p, md_p):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    main(['ukur', masukan, ref_p, '--hanya-matan', '--json'])
                res = json.loads(buf.getvalue())
                self.assertEqual((res['cer'], res['wer']), (0.0, 0.0))
            pdf.bangun_pdf([d], pdf_p)
            self.assertTrue(os.path.exists(pdf_p))

            # Word replika & mengalir membedakan lapisan pada tepi; mengalir mengurutkan matan -> syarah -> hasyiah
            docx_rep = os.path.join(t, 'rep.docx')
            docx_meng = os.path.join(t, 'meng.docx')
            word.bangun_docx([d], docx_rep, mode='replika', kategori='matan_syarah_hasyiah')
            word.bangun_docx([d], docx_meng, mode='mengalir', kategori='matan_syarah_hasyiah')

            doc_rep = Document(docx_rep)
            sel_tepi = doc_rep.tables[-1].cell(0, 0)
            self.assertTrue(sel_tepi.paragraphs[0].runs[0].font.bold)  # matan di tepi
            self.assertFalse(sel_tepi.paragraphs[1].runs[0].font.bold)  # syarah di tepi

            doc_meng = Document(docx_meng)
            teks_pars = [p.text for p in doc_meng.paragraphs if p.text.strip()]
            idx_matan = next(i for i, x in enumerate(teks_pars) if '﴿الْحَمْدُ لِلَّهِ﴾' in x)
            idx_syarah = next(i for i, x in enumerate(teks_pars) if 'الثناء الكامل لله' in x)
            idx_hasyiah = next(i for i, x in enumerate(teks_pars) if 'قوله تعالى' in x)
            self.assertLess(idx_matan, idx_syarah)
            self.assertLess(idx_syarah, idx_hasyiah)
            self.assertIn('— المتن —', teks_pars)
            self.assertIn('— الشرح —', teks_pars)
            self.assertIn('— الحاشية —', teks_pars)


class SisiHalaman(unittest.TestCase):
    def _buat_ganda(self, w=2000, h=1400, bayangan_lipatan=True):
        im = Image.new('RGB', (w, h), 'white')
        d = ImageDraw.Draw(im)
        if bayangan_lipatan:
            # Lembah lipatan jilid gelap di tengah
            for dx in range(-18, 19):
                c = 150 + abs(dx) * 5
                d.line((w // 2 + dx, 0, w // 2 + dx, h), fill=(c, c, c))
        # Blok halaman kanan dan blok halaman kiri
        for y in range(200, h - 200, 70):
            d.rectangle((w // 2 + 110, y, w - 130, y + 26), fill='black')
            d.rectangle((130, y, w // 2 - 110, y + 26), fill='black')
        return im

    def _buat_tunggal(self, sisi=None, w=900, h=1300):
        im = Image.new('RGB', (w, h), 'white')
        d = ImageDraw.Draw(im)
        if sisi == 'kanan':
            # Kitab Arab kanan: sisi jilid di kiri (margin sempit + bayangan jilid kiri), nomor di pojok kanan atas
            for x in range(0, 24):
                c = 160 + x * 4
                d.line((x, 0, x, h), fill=(c, c, c))
            x0, x1 = 60, w - 180
            d.rectangle((w - 150, 40, w - 105, 65), fill='black')
        elif sisi == 'kiri':
            # Kitab Arab kiri: sisi jilid di kanan (margin sempit + bayangan jilid kanan), nomor di pojok kiri atas
            for x in range(w - 24, w):
                c = 160 + (w - 1 - x) * 4
                d.line((x, 0, x, h), fill=(c, c, c))
            x0, x1 = 180, w - 60
            d.rectangle((105, 40, 150, 65), fill='black')
        else:
            # Simetris / ragu
            x0, x1 = 140, w - 140
        for y in range(180, h - 180, 65):
            d.rectangle((x0, y, x1, y + 22), fill='black')
        return im

    def test_taksir_sisi_sintetis_ganda_kanan_kiri_dan_ragu(self):
        ganda = citra.taksir_sisi(self._buat_ganda())
        self.assertEqual(ganda['tata'], 'ganda')
        self.assertIsNone(ganda['sisi'])
        self.assertGreaterEqual(ganda['keyakinan'], 0.7)

        # Ganda hampir bujur sangkar (rasio 1.15) dengan lipatan/celah tengah tetap terdeteksi ganda
        ganda_sempit = citra.taksir_sisi(self._buat_ganda(w=1500, h=1300))
        self.assertEqual(ganda_sempit['tata'], 'ganda')

        kanan = citra.taksir_sisi(self._buat_tunggal('kanan'))
        self.assertEqual(kanan['tata'], 'tunggal')
        self.assertEqual(kanan['sisi'], 'kanan')
        self.assertGreaterEqual(kanan['keyakinan'], 0.7)

        kiri = citra.taksir_sisi(self._buat_tunggal('kiri'))
        self.assertEqual(kiri['tata'], 'tunggal')
        self.assertEqual(kiri['sisi'], 'kiri')
        self.assertGreaterEqual(kiri['keyakinan'], 0.7)

        ragu = citra.taksir_sisi(self._buat_tunggal(None))
        self.assertEqual(ragu['tata'], 'tunggal')
        self.assertIsNone(ragu['sisi'])
        self.assertLessEqual(ragu['keyakinan'], 0.45)

    def test_taksir_sisi_berbingkai_dan_sampel_nyata(self):
        # Sintetis halaman berbingkai + catatan tepi luar (margin terluar tampak simetris)
        for sisi, bx0, bx1, tx0, tx1 in (
            ('kanan', 85, 720, 745, 935),
            ('kiri', 280, 915, 65, 255),
        ):
            im = Image.new('RGB', (1000, 1300), 'white')
            d = ImageDraw.Draw(im)
            d.rectangle((bx0, 140, bx1, 1180), outline='black', width=3)
            for y in range(180, 1140, 48):
                d.rectangle((bx0 + 25, y, bx1 - 25, y + 18), fill='black')
                d.rectangle((tx0, y, tx1, y + 14), fill='black')
            res = citra.taksir_sisi(im)
            self.assertEqual(res['tata'], 'tunggal')
            self.assertEqual(res['sisi'], sisi)
            self.assertGreaterEqual(res['keyakinan'], 0.7)

        # Sampel nyata: Shahih al-Bukhari edisi Leiden (Krehl, 1862), jld. 1 hal. 31 (kiri) & 32 (kanan) — domain publik
        data_dir = os.path.join(os.path.dirname(__file__), 'data')
        for berkas, sisi_harapan in (('bukhari-leiden-kanan.png', 'kanan'), ('bukhari-leiden-kiri.png', 'kiri')):
            jalur = os.path.join(data_dir, berkas)
            im = Image.open(jalur)
            res = citra.taksir_sisi(im)
            self.assertEqual(res['tata'], 'tunggal')
            self.assertEqual(res['sisi'], sisi_harapan)
            self.assertGreaterEqual(res['keyakinan'], 0.7)

    def test_siapkan_sisi_belah_otomatis_sumber_manifest_dan_cek_pdf(self):
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as t:
            ganda_p = os.path.join(t, 'spread.png')
            kanan_p = os.path.join(t, 'kanan.png')
            self._buat_ganda().save(ganda_p)
            self._buat_tunggal('kanan').save(kanan_p)

            # --belah otomatis memakai taksir_sisi dan membelah ke -kanan & -kiri
            out_s = os.path.join(t, 'siap')
            main(['siapkan', ganda_p, '-o', out_s, '--belah', 'otomatis'])
            self.assertTrue(os.path.isfile(os.path.join(out_s, 'spread-kanan.png')))
            self.assertTrue(os.path.isfile(os.path.join(out_s, 'spread-kiri.png')))
            with open(os.path.join(out_s, 'sumber.json'), encoding='utf-8') as f:
                sumber = json.load(f)
            self.assertEqual(sumber['spread-kanan']['tata'], 'tunggal')
            self.assertEqual(sumber['spread-kanan']['sisi'], 'kanan')
            self.assertEqual(sumber['spread-kiri']['sisi'], 'kiri')
            self.assertIn('keyakinan', sumber['spread-kanan'])

            # --sisi ganda juga membelah; gabung meneruskan tata/sisi/keyakinan ke manifest.json
            out_g = os.path.join(t, 'ganda')
            main(['siapkan', kanan_p, '-o', out_g, '--sisi', 'kiri'])
            with open(os.path.join(out_g, 'sumber.json'), encoding='utf-8') as f:
                s_kiri = json.load(f)
            self.assertEqual(s_kiri['kanan']['sisi'], 'kiri')
            d = {'halaman': '١', 'kepala': '', 'blok': [{'jenis': 'paragraf', 'teks': 'بسم الله'}], 'hamisy': [], 'tepi': []}
            with open(os.path.join(out_g, 'kanan.json'), 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)
            main(['gabung', out_g, '--tanpa-docx'])
            with open(os.path.join(out_g, 'manifest.json'), encoding='utf-8') as f:
                man = json.load(f)
            self.assertEqual(man['halaman'][0]['sisi'], 'kiri')
            self.assertEqual(man['halaman'][0]['tata'], 'tunggal')
            self.assertIn('keyakinan', man['halaman'][0])

            # cek-pdf menampilkan ringkasan sisi halaman
            pdf_p = os.path.join(t, 'gabung.pdf')
            doc = pymupdf.open()
            for im_p in (kanan_p, os.path.join(t, 'kiri_src.png')):
                if not os.path.exists(im_p):
                    self._buat_tunggal('kiri').save(im_p)
                with Image.open(im_p) as im:
                    pg = doc.new_page(width=im.width * 72 / 150, height=im.height * 72 / 150)
                pg.insert_image(pg.rect, filename=im_p)
            doc.save(pdf_p)
            doc.close()

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                main(['cek-pdf', pdf_p])
            teks_cek = buf.getvalue()
            self.assertIn('sisi halaman:', teks_cek)
            self.assertIn('tunggal-kanan=1', teks_cek)
            self.assertIn('tunggal-kiri=1', teks_cek)

    def test_word_replika_cermin_margin_sesuai_sisi(self):
        hal = [
            skema.normalisasi_halaman(
                {'halaman': '١', 'kepala': '', 'blok': [{'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'صفحة يمنى'}], 'hamisy': [], 'tepi': []},
                sumber={'lebar_pt': 450.0, 'tinggi_pt': 650.0, 'sisi': 'kanan'},
            ),
            skema.normalisasi_halaman(
                {'halaman': '٢', 'kepala': '', 'blok': [{'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'صفحة يسرى'}], 'hamisy': [], 'tepi': []},
                sumber={'lebar_pt': 450.0, 'tinggi_pt': 650.0, 'sisi': 'kiri'},
            ),
            skema.normalisasi_halaman(
                {'halaman': '٣', 'kepala': '', 'blok': [{'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'صفحة محايدة'}], 'hamisy': [], 'tepi': []},
                sumber={'lebar_pt': 450.0, 'tinggi_pt': 650.0, 'sisi': None},
            ),
        ]
        with tempfile.TemporaryDirectory() as t:
            out_docx = os.path.join(t, 'cermin.docx')
            word.bangun_docx(hal, out_docx, mode='replika')
            doc = Document(out_docx)
            self.assertEqual(len(doc.sections), 3)
            # Kanan: margin kiri (dalam) < margin kanan (luar)
            self.assertLess(doc.sections[0].left_margin.pt, doc.sections[0].right_margin.pt)
            # Kiri: margin kanan (dalam) < margin kiri (luar)
            self.assertLess(doc.sections[1].right_margin.pt, doc.sections[1].left_margin.pt)
            # Simetris bila sisi tidak diketahui
            self.assertAlmostEqual(doc.sections[2].left_margin.pt, doc.sections[2].right_margin.pt, delta=0.1)


class MatanInlineDanNomorRagu(unittest.TestCase):
    def test_pisah_matan_inline_dan_preservasi_teks(self):
        teks_ayat = 'يعلمون ﴿وما يشعرون﴾ ثم قال ﴿في قلوبهم مرض﴾ والله أعلم (١)'
        seg = kitab.pisah_matan_inline(teks_ayat, penanda='otomatis')
        self.assertEqual(''.join(t for _, t in seg), teks_ayat)
        self.assertEqual(
            [t for j, t in seg if j == 'matan'],
            ['﴿وما يشعرون﴾', '﴿في قلوبهم مرض﴾'],
        )

        # Penanda kurung: tangkap (…), lewati nomor catatan kaki (١) dan lemma (قوله …) di hasyiah
        teks_syarah = '(قالوا أنؤمن) أى لا نفعل (١) و(الا انهم هم السفهاء) ردا عليهم'
        seg_k = skema.pisah_matan_inline(teks_syarah, penanda='kurung', lapisan='syarah')
        self.assertEqual(''.join(t for _, t in seg_k), teks_syarah)
        self.assertEqual(
            [t for j, t in seg_k if j == 'matan'],
            ['(قالوا أنؤمن)', '(الا انهم هم السفهاء)'],
        )

        teks_hasyiah = '(قوله قالوا) أى فيما بينهم ﴿وما يشعرون﴾ (١) شرح'
        seg_h_oto = skema.pisah_matan_inline(teks_hasyiah, penanda='otomatis', lapisan='hasyiah')
        self.assertEqual(''.join(t for _, t in seg_h_oto), teks_hasyiah)
        self.assertEqual([t for j, t in seg_h_oto if j == 'matan'], ['﴿وما يشعرون﴾'])

        seg_h_kur = skema.pisah_matan_inline(teks_hasyiah, penanda='kurung', lapisan='hasyiah')
        self.assertEqual(''.join(t for _, t in seg_h_kur), teks_hasyiah)
        self.assertEqual([t for j, t in seg_h_kur if j == 'matan'], ['﴿وما يشعرون﴾'])

        # Guillemet dan tidak
        teks_g = 'شرح «متن الكتاب» و﴿آية﴾'
        seg_g = skema.pisah_matan_inline(teks_g, penanda='guillemet')
        self.assertEqual(''.join(t for _, t in seg_g), teks_g)
        self.assertEqual([t for j, t in seg_g if j == 'matan'], ['«متن الكتاب»', '﴿آية﴾'])
        self.assertEqual(skema.pisah_matan_inline(teks_g, penanda='tidak'), [('syarah', teks_g)])

    def test_aturan_kategori_pertahankan_kurung_dan_manifest_penanda(self):
        p_ms = kitab.prompt('الشاوي', 1, 'arab', True, kategori='matan_syarah_hasyiah')
        self.assertIn('PERTAHANKAN kurung/penanda matan', p_ms)
        self.assertIn('JANGAN memecah paragraf syarah', p_ms)

        with tempfile.TemporaryDirectory() as t:
            d = skema.normalisasi_halaman({
                'halaman': '١',
                'blok': [{'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'قال ﴿قل هو الله أحد﴾'}],
                'hamisy': [],
                'tepi': [],
            })
            with open(os.path.join(t, 'p001.json'), 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)
            main(['gabung', t, '--tanpa-docx', '--penanda-matan', 'guillemet'])
            with open(os.path.join(t, 'manifest.json'), encoding='utf-8') as f:
                man = json.load(f)
            self.assertEqual(man['penanda_matan'], 'guillemet')

    def test_word_md_ukur_dan_laporan_matan_inline(self):
        d = skema.normalisasi_halaman({
            'halaman': '٤٠',
            'blok': [
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': '(قوله قالوا) أى فيما بينهم', 'lapisan': 'hasyiah'},
            ],
            'tepi': [
                {'teks': 'يعلمون ﴿وما يشعرون﴾ ثم ﴿في قلوبهم مرض﴾ شك ونفاق', 'lapisan': 'syarah'},
            ],
            'hamisy': [],
        })
        self.assertEqual(kitab.hitung_matan_inline_halaman(d, kategori='matan_syarah_hasyiah'), 2)
        self.assertEqual(
            kitab.teks_matan_halaman(d, penanda_matan='otomatis', kategori='matan_syarah_hasyiah'),
            ['﴿وما يشعرون﴾', '﴿في قلوبهم مرض﴾'],
        )
        md_str = kitab.ke_markdown('p011', d, penanda_matan='otomatis', kategori='matan_syarah_hasyiah')
        self.assertIn('**﴿وما يشعرون﴾**', md_str)
        self.assertIn('**﴿في قلوبهم مرض﴾**', md_str)

        with tempfile.TemporaryDirectory() as t:
            with open(os.path.join(t, 'p011.json'), 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)
            main(['gabung', t, '--kategori', 'matan_syarah_hasyiah', '--mode', 'mengalir'])
            doc = Document(os.path.join(t, 'hasil.docx'))
            paragraf_syarah = [p for p in doc.paragraphs if 'وما يشعرون' in p.text]
            self.assertEqual(len(paragraf_syarah), 1)  # tetap satu paragraf, tidak dipecah
            run_ayat = [r for r in paragraf_syarah[0].runs if 'وما يشعرون' in r.text]
            self.assertTrue(run_ayat and all(r.font.bold for r in run_ayat))
            self.assertEqual(str(run_ayat[0].font.color.rgb), 'A11D2E')

            with open(os.path.join(t, 'manifest.json'), encoding='utf-8') as f:
                man = json.load(f)
            self.assertEqual(man['jumlah_matan_inline'], 2)
            self.assertEqual(man['halaman'][0]['jumlah_matan_inline'], 2)
            with open(os.path.join(t, 'laporan.md'), encoding='utf-8') as f:
                lap = f.read()
            self.assertIn('Ringkasan matan inline', lap)
            self.assertIn('2 segmen', lap)

            ref_p = os.path.join(t, 'ref.txt')
            with open(ref_p, 'w', encoding='utf-8') as f:
                f.write('﴿وما يشعرون﴾\n﴿في قلوبهم مرض﴾\n')
            import contextlib
            import io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                main(['ukur', t, ref_p, '--hanya-matan', '--json'])
            res = json.loads(buf.getvalue())
            self.assertEqual(res['cer'], 0.0)

    def test_nomor_halaman_ragu_dan_tak_terbaca(self):
        self.assertEqual(kitab._nomor_halaman_int('⟦٤٤⟧'), 44)
        self.assertIsNone(kitab._nomor_halaman_int('⟦؟⟧'))

        p_loncat = kitab.periksa_kontinuitas_halaman([
            {'nama': 'p011', 'halaman': '٤٠'},
            {'nama': 'p012', 'halaman': '⟦٤٤⟧'},
        ])
        self.assertEqual(len(p_loncat), 1)
        self.assertIn('NOMOR HALAMAN LONCAT', p_loncat[0])
        self.assertIn('40', p_loncat[0])
        self.assertIn('44', p_loncat[0])
        self.assertIn('ragu', p_loncat[0])

        p_mundur = kitab.periksa_kontinuitas_halaman([
            {'nama': 'p011', 'halaman': '٢٠'},
            {'nama': 'p012', 'halaman': '١١'},
        ])
        self.assertEqual(len(p_mundur), 1)
        self.assertIn('NOMOR HALAMAN MUNDUR', p_mundur[0])
        self.assertIn('20', p_mundur[0])
        self.assertIn('11', p_mundur[0])

        p_tak_terbaca = kitab.periksa_kontinuitas_halaman([
            {'nama': 'p011', 'halaman': '٤٠'},
            {'nama': 'p012', 'halaman': '⟦؟⟧'},
            {'nama': 'p013', 'halaman': '٤٢'},
        ])
        self.assertEqual(len(p_tak_terbaca), 1)
        self.assertIn('TAK TERBACA', p_tak_terbaca[0])
        self.assertIn('ragu', p_tak_terbaca[0])

    def test_dugaan_salah_cetak_skema_normalisasi_laporan_word_siapkan(self):
        # Skema bawaan tidak memuat dugaan_salah_cetak; aktif hanya bila diminta
        self.assertNotIn('dugaan_salah_cetak', skema.skema_halaman('umum')['properties'])
        s_sc = skema.skema_halaman('umum', tandai_salah_cetak=True)
        self.assertIn('dugaan_salah_cetak', s_sc['properties'])
        self.assertNotIn('dugaan_salah_cetak', s_sc['required'])

        # Normalisasi membuang entri rusak & meloloskan JSON lama
        d_lama = skema.normalisasi_halaman({'halaman': '١', 'matan': ['بسم الله'], 'hamisy': []})
        self.assertNotIn('dugaan_salah_cetak', d_lama)
        d_rusak = skema.normalisasi_halaman({
            'halaman': '١',
            'matan': ['كلمة مخربطة'],
            'hamisy': [],
            'dugaan_salah_cetak': [
                'bukan-dict',
                {'tertulis': '', 'usulan': 'x', 'alasan': 'y', 'lokasi': 'z'},
                {'tertulis': 'مخربطة', 'usulan': 'مضبوطة', 'alasan': 'huruf tertukar', 'lokasi': 'blok: كلمة مخربطة'},
            ],
        })
        self.assertEqual(len(d_rusak['dugaan_salah_cetak']), 1)

        # Klien tiruan baca dengan --tandai-salah-cetak: teks utama TIDAK diubah, laporan & Word & manifest tercatat
        im = Image.new('RGB', (400, 300), 'white')
        with tempfile.TemporaryDirectory() as t:
            img_p = os.path.join(t, 'hal1.png')
            im.save(img_p)

            def mock_baca(gambar, prompt_str, skema_p, model=None, resolusi='high', thinking_level=None):
                self.assertIn('dugaan_salah_cetak', prompt_str)
                self.assertIn('dugaan_salah_cetak', skema_p['properties'])
                return {
                    'halaman': '١',
                    'kepala': '',
                    'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'atas_tengah', 'ada_garis_hamisy': False},
                    'blok': [{'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'هذا نص مخربطة في الطباعة'}],
                    'hamisy': [],
                    'tepi': [],
                    'dugaan_salah_cetak': [
                        {'tertulis': 'مخربطة', 'usulan': 'مضبوطة', 'alasan': 'salah cetak huruf', 'lokasi': 'blok: نص مخربطة'},
                    ],
                }, {'model': 'mock', 'token_masuk': 10, 'token_keluar': 10}

            d_res = kitab.baca_halaman([im], baca=mock_baca, tandai_salah_cetak=True)
            self.assertIn('مخربطة', d_res['blok'][0]['teks'])  # teks asli tidak diubah
            self.assertTrue(any('DUGAAN SALAH CETAK: tertulis «مخربطة» → mungkin «مضبوطة»' in p for p in d_res['peringatan']))

            out_dir = os.path.join(t, 'out')
            os.makedirs(out_dir)
            with open(os.path.join(out_dir, 'hal1.json'), 'w', encoding='utf-8') as f:
                json.dump(d_res, f, ensure_ascii=False)
            main(['gabung', out_dir, '--tandai-salah-cetak'])

            with open(os.path.join(out_dir, 'manifest.json'), encoding='utf-8') as f:
                man = json.load(f)
            self.assertEqual(man['jumlah_salah_cetak'], 1)
            self.assertEqual(man['halaman'][0]['jumlah_salah_cetak'], 1)
            with open(os.path.join(out_dir, 'laporan.md'), encoding='utf-8') as f:
                self.assertIn('DUGAAN SALAH CETAK: tertulis «مخربطة» → mungkin «مضبوطة»', f.read())

            doc = Document(os.path.join(out_dir, 'hasil.docx'))
            self.assertIn('مخربطة', word.ekstrak_teks_docx(os.path.join(out_dir, 'hasil.docx')))
            run_sc = [r for p in doc.paragraphs for r in p.runs if r.text == 'مخربطة']
            self.assertTrue(run_sc and run_sc[0].font.highlight_color is not None)

            # siapkan --tandai-salah-cetak menulis instruksi ke TUGAS.md
            siap_dir = os.path.join(t, 'siap')
            main(['siapkan', img_p, '-o', siap_dir, '--tandai-salah-cetak'])
            with open(os.path.join(siap_dir, 'TUGAS.md'), encoding='utf-8') as f:
                tugas = f.read()
            self.assertIn('dugaan_salah_cetak', tugas)

    def test_kontrak_bersama_deterministik(self):
        with tempfile.TemporaryDirectory() as t:
            out1 = os.path.join(t, 'sub', 'kontrak1.json')
            out2 = os.path.join(t, 'kontrak2.json')
            main(['kontrak', '-o', out1])
            main(['kontrak', '-o', out2])
            with open(out1, encoding='utf-8') as f1, open(out2, encoding='utf-8') as f2:
                raw1, raw2 = f1.read(), f2.read()
            self.assertEqual(raw1, raw2)
            data = json.loads(raw1)
            self.assertEqual(data['versi_skema'], skema.VERSI_SKEMA)
            self.assertEqual(data['kategori_sah'], list(skema.KATEGORI_SAH))
            self.assertEqual(data['profil_sah'], list(skema.PROFIL_SAH))
            self.assertIn(kitab.ATURAN_ARAB, data['aturan_arab'])
            self.assertIn('{{KONTEKS}}', data['templat_prompt']['tata_letak'])
            self.assertIn('{{JUMLAH_GAMBAR}}', data['templat_prompt']['tata_letak'])
            self.assertEqual(set(data['aturan_kategori'].keys()), set(skema.KATEGORI_SAH))
            self.assertEqual(set(data['aturan_profil'].keys()), set(skema.PROFIL_SAH))
            self.assertEqual(set(data['skema_halaman']['bawaan'].keys()), set(skema.KATEGORI_SAH))
            self.assertEqual(set(data['skema_halaman']['dengan_salah_cetak'].keys()), set(skema.KATEGORI_SAH))
            self.assertEqual(data['skema_halaman']['bawaan']['umum'], skema.SKEMA_HALAMAN_V2)
            self.assertIn('dugaan_salah_cetak', data['skema_halaman']['dengan_salah_cetak']['umum']['properties'])
            self.assertIn('lapisan', data['skema_halaman']['bawaan']['matan_syarah']['properties']['blok']['items']['properties'])


def _hal_palsu(teks):
    return {
        'halaman': '١',
        'kepala': '',
        'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'atas_tengah', 'ada_garis_hamisy': False},
        'blok': [{'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': teks, 'shadr': '', 'ajuz': '', 'baris_tabel': []}],
        'hamisy': [],
        'tepi': [],
    }


class Ulang(unittest.TestCase):
    TEKS_RUSAK = 'قال قال قال قال قال المصنف رحمه الله'
    TEKS_BERSIH = 'قال المصنف رحمه الله تعالى'

    def test_prompt_tanpa_audit_identik(self):
        self.assertEqual(kitab.prompt('المنهاج'), kitab.prompt('المنهاج', audit=''))
        p = kitab.prompt('المنهاج', audit=ulang.teks_audit(['KATA BERULANG']))
        self.assertIn('AUDIT BACA ULANG', p)
        self.assertIn('- KATA BERULANG', p)

    def test_teks_audit_dibatasi(self):
        self.assertEqual(ulang.teks_audit([]), '')
        t = ulang.teks_audit([f'P{i} ' + 'x' * 400 for i in range(40)])
        self.assertIn('… dan 10 peringatan lain', t)
        self.assertNotIn('x' * 301, t)

    def test_pilih_halaman_saring_dan_cadangan_tidak_menimpa(self):
        with tempfile.TemporaryDirectory() as t:
            for nama, per, no in (('a-p001', ['BEDA BACA (huruf) …'], 1), ('a-p002', [], 2),
                                  ('a-p003', ['KATA BERULANG'], 3)):
                with open(os.path.join(t, f'{nama}.json'), 'w', encoding='utf-8') as f:
                    json.dump({'peringatan': per, 'sumber': {'halaman_pdf': no}, 'blok': []}, f)
            self.assertEqual([n for n, _, _ in ulang.pilih_halaman(t)], ['a-p001', 'a-p003'])
            self.assertEqual([n for n, _, _ in ulang.pilih_halaman(t, hanya=['BEDA BACA'])], ['a-p001'])
            self.assertEqual([n for n, _, _ in ulang.pilih_halaman(t, halaman={3})], ['a-p003'])
            c1 = ulang.cadangkan_dan_terapkan(t, 'a-p001', {'peringatan': [], 'v': 2})
            c2 = ulang.cadangkan_dan_terapkan(t, 'a-p001', {'peringatan': [], 'v': 3})
            self.assertNotEqual(c1, c2)
            with open(c1, encoding='utf-8') as f:
                self.assertEqual(json.load(f)['peringatan'], ['BEDA BACA (huruf) …'])
            with open(c2, encoding='utf-8') as f:
                self.assertEqual(json.load(f)['v'], 2)

    def test_cli_ulang_pakai_klien_tiruan(self):
        from unittest import mock

        klien_tiruan = _KlienPalsu([_hal_palsu(self.TEKS_RUSAK), _hal_palsu(self.TEKS_BERSIH),
                                    _hal_palsu(self.TEKS_BERSIH)])
        with tempfile.TemporaryDirectory() as t:
            img = os.path.join(t, 'hal1.png')
            Citra()._halaman(w=800, h=1200).save(img)
            out = os.path.join(t, 'out')
            with mock.patch('ocr_arab.cli.buat_klien', return_value=klien_tiruan):
                main(['baca', img, '-o', out, '--model', 'm', '--tanpa-docx'])
            with open(os.path.join(out, 'hal1.json'), encoding='utf-8') as f:
                lama = json.load(f)
            self.assertTrue(lama['peringatan'])

            # tanpa --terapkan: JSON asli tidak disentuh
            with mock.patch('ocr_arab.cli.buat_klien', return_value=klien_tiruan):
                main(['ulang', out, '--masukan', img, '--model', 'm'])
            self.assertIn('AUDIT BACA ULANG', json.dumps(klien_tiruan.panggilan[1], ensure_ascii=False, default=str))
            with open(os.path.join(out, 'hal1.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f), lama)
            with open(os.path.join(out, 'ulang', 'ulang.json'), encoding='utf-8') as f:
                r = json.load(f)
            self.assertFalse(r['diterapkan'])
            self.assertEqual(r['halaman'][0]['jumlah_peringatan_baru'], 0)
            self.assertTrue(r['halaman'][0]['selisih'])
            with open(os.path.join(out, 'ulang', 'laporan-ulang.md'), encoding='utf-8') as f:
                self.assertIn('belum diterapkan', f.read())

            # --terapkan: JSON diganti, lama dicadangkan, keluaran dibangun ulang
            with mock.patch('ocr_arab.cli.buat_klien', return_value=klien_tiruan):
                main(['ulang', out, '--masukan', img, '--model', 'm', '--terapkan'])
            with open(os.path.join(out, 'hal1.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f)['peringatan'], [])
            with open(os.path.join(out, 'ulang', 'lama', 'hal1.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f), lama)
            with open(os.path.join(out, 'hasil.md'), encoding='utf-8') as f:
                self.assertIn(self.TEKS_BERSIH, f.read())

            # sudah bersih: tidak ada panggilan model lagi
            main(['ulang', out, '--masukan', img, '--model', 'm'])
            self.assertEqual(len(klien_tiruan.panggilan), 3)

    def test_cli_ulang_tanpa_citra_keluar_galat(self):
        with tempfile.TemporaryDirectory() as t:
            with open(os.path.join(t, 'x-p001.json'), 'w', encoding='utf-8') as f:
                json.dump({'peringatan': ['KATA BERULANG'], 'blok': []}, f)
            with self.assertRaises(SystemExit) as ctx:
                main(['ulang', t, '--model', 'm'])
            self.assertEqual(ctx.exception.code, 1)
            with open(os.path.join(t, 'ulang', 'ulang.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f)['citra_tidak_ditemukan'], ['x-p001'])


class PdfBisaDicari(unittest.TestCase):
    def test_bangun_pdf_cari_lapisan_tak_terlihat_rtl(self):
        palsu_hal = {
            'halaman': '١',
            'kepala': 'كتاب الفقه',
            'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'atas_tengah', 'ada_garis_hamisy': False},
            'blok': [
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'بسم الله الرحمن الرحيم', 'shadr': '', 'ajuz': '', 'baris_tabel': []},
                {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'الحمد لله رب العالمين', 'shadr': '', 'ajuz': '', 'baris_tabel': []},
            ],
            'hamisy': ['هذا هامش توضيحي'],
            'tepi': [],
        }
        with tempfile.TemporaryDirectory() as t:
            im = Citra()._halaman(w=800, h=1200)
            out_pdf = os.path.join(t, 'cari.pdf')
            pdf.bangun_pdf_cari([(im, palsu_hal)], out_pdf)
            self.assertTrue(os.path.isfile(out_pdf))

            doc = pymupdf.open(out_pdf)
            self.assertEqual(len(doc), 1)
            page = doc[0]
            self.assertEqual(len(page.get_images()), 1)
            teks = page.get_text()
            self.assertIn('بسم الله الرحمن الرحيم', teks)
            self.assertIn('الحمد لله رب العالمين', teks)
            self.assertIn('هذا هامش توضيحي', teks)
            self.assertTrue(page.search_for('الرحمن'))
            analisis = pdf.analisis_lapisan_teks(teks)
            self.assertEqual(analisis['status'], 'sehat')
            stream = b''.join(doc.xref_stream(x) for x in page.get_contents())
            self.assertIn(b'3 Tr', stream)
            doc.close()

    def test_baca_dan_ubah_ke_pdf_cari(self):
        from unittest import mock

        palsu_hal = {
            'halaman': '٢',
            'kepala': 'باب',
            'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'atas_tengah', 'ada_garis_hamisy': False},
            'blok': [{'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'قال المصنف رحمه الله تعالى', 'shadr': '', 'ajuz': '', 'baris_tabel': []}],
            'hamisy': [],
            'tepi': [],
        }
        klien_tiruan = _KlienPalsu([palsu_hal, palsu_hal])
        with tempfile.TemporaryDirectory() as t:
            img_path = os.path.join(t, 'hal1.png')
            Citra()._halaman(w=800, h=1200).save(img_path)

            out_baca = os.path.join(t, 'out_baca')
            with mock.patch('ocr_arab.cli.buat_klien', return_value=klien_tiruan):
                main(['baca', img_path, '-o', out_baca, '--model', 'm', '--keluaran', 'md,pdf-cari'])
            cari_baca = os.path.join(out_baca, 'hasil-cari.pdf')
            self.assertTrue(os.path.isfile(cari_baca))
            # Lapisan tak terlihat dibungkus per lebar halaman (font cakupan penuh bisa lebih lebar):
            # yang diuji isi & urutan kata, bukan letak pindah baris.
            teks_baca = ' '.join(pdf.ekstrak_teks(cari_baca)[0][1].split())
            self.assertIn('قال المصنف رحمه الله تعالى', teks_baca)

            out_ubah = os.path.join(t, 'out_ubah')
            with mock.patch('ocr_arab.cli.buat_klien', return_value=klien_tiruan):
                main(['ubah', img_path, '-o', out_ubah, '--ke', 'pdf-cari', '--model', 'm'])
            cari_ubah = os.path.join(out_ubah, 'hasil-cari.pdf')
            self.assertTrue(os.path.isfile(cari_ubah))
            teks_ubah = ' '.join(pdf.ekstrak_teks(cari_ubah)[0][1].split())
            self.assertIn('قال المصنف رحمه الله تعالى', teks_ubah)


class LayananHttp(unittest.TestCase):
    def _req(self, port, method, path, body=None, headers=None):
        import urllib.error
        import urllib.request

        url = f'http://127.0.0.1:{port}{path}'
        req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def test_kesehatan_kontrak_cek_pdf_baca_ubah_dan_keamanan(self):
        import base64
        import io
        import threading
        from ocr_arab import layanan

        palsu_hal = {
            'halaman': '١',
            'kepala': 'باب',
            'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'atas_tengah', 'ada_garis_hamisy': False},
            'blok': [{'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'بسم الله الرحمن الرحيم', 'shadr': '', 'ajuz': '', 'baris_tabel': []}],
            'hamisy': [],
            'tepi': [],
        }
        klien_tiruan = _KlienPalsu([palsu_hal])
        srv = layanan.buat_server(
            host='127.0.0.1',
            port=0,
            token='rahasia-uji',
            maks_unggah=2 * 1024 * 1024,
            klien_pabrik=lambda _m: klien_tiruan,
            senyap=True,
        )
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            # Tanpa token → 401
            st, _, _ = self._req(port, 'GET', '/kesehatan')
            self.assertEqual(st, 401)

            hdr = {'Authorization': 'Bearer rahasia-uji'}

            # GET /kesehatan
            st, _, raw = self._req(port, 'GET', '/kesehatan', headers=hdr)
            self.assertEqual(st, 200)
            kes = json.loads(raw.decode('utf-8'))
            self.assertEqual(kes['status'], 'ok')
            self.assertTrue(kes['autentikasi'])
            self.assertNotIn('rahasia-uji', raw.decode('utf-8'))

            # GET /kontrak
            st, _, raw = self._req(port, 'GET', '/kontrak', headers=hdr)
            self.assertEqual(st, 200)
            kon = json.loads(raw.decode('utf-8'))
            self.assertEqual(kon['versi_kontrak'], 1)
            self.assertIn('aturan_arab', kon)

            # POST /cek-pdf (PDF sintetis)
            doc = pymupdf.open()
            pg = doc.new_page(width=400, height=600)
            pg.insert_text((50, 100), 'Hello PDF')
            pdf_bytes = doc.tobytes()
            doc.close()

            st, _, raw = self._req(
                port,
                'POST',
                '/cek-pdf',
                body=pdf_bytes,
                headers={**hdr, 'Content-Type': 'application/pdf'},
            )
            self.assertEqual(st, 200)
            cek = json.loads(raw.decode('utf-8'))
            self.assertEqual(cek['halaman'], 1)

            # POST /baca (gambar sintetis + klien tiruan)
            buf = io.BytesIO()
            Citra()._halaman(w=800, h=1200).save(buf, format='PNG')
            payload_baca = json.dumps({
                'nama_berkas': 'hal1.png',
                'berkas_base64': base64.b64encode(buf.getvalue()).decode('ascii'),
                'model': 'gemini-4-hydrogen',
            }).encode('utf-8')
            st, _, raw = self._req(
                port,
                'POST',
                '/baca',
                body=payload_baca,
                headers={**hdr, 'Content-Type': 'application/json'},
            )
            self.assertEqual(st, 200)
            res_baca = json.loads(raw.decode('utf-8'))
            self.assertEqual(len(res_baca['halaman']), 1)
            self.assertIn('بسم الله الرحمن الرحيم', res_baca['halaman'][0]['blok'][0]['teks'])
            self.assertEqual(res_baca['manifest']['jumlah_halaman'], 1)

            # POST /ubah (JSON → docx & md)
            for fmt, penanda in (('docx', b'PK'), ('md', 'بسم الله الرحمن الرحيم'.encode('utf-8'))):
                payload_ubah = json.dumps({
                    'masukan': [palsu_hal],
                    'format': fmt,
                }).encode('utf-8')
                st, _, raw = self._req(
                    port,
                    'POST',
                    '/ubah',
                    body=payload_ubah,
                    headers={**hdr, 'Content-Type': 'application/json'},
                )
                self.assertEqual(st, 200)
                self.assertTrue(penanda in raw if fmt == 'md' else raw.startswith(penanda))

            # Batas ukuran unggahan → 413
            import http.client
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
            conn.putrequest('POST', '/cek-pdf')
            conn.putheader('Authorization', 'Bearer rahasia-uji')
            conn.putheader('Content-Type', 'application/pdf')
            conn.putheader('Content-Length', str(2 * 1024 * 1024 + 10))
            conn.endheaders()
            resp = conn.getresponse()
            self.assertEqual(resp.status, 413)
            conn.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_tolak_host_lan_tanpa_token(self):
        from unittest import mock
        from ocr_arab import layanan

        for host in ('0.0.0.0', '192.168.1.10', ''):
            with mock.patch.dict(os.environ, {'OCR_ARAB_TOKEN': ''}, clear=False):
                with self.assertRaises(ValueError) as ctx:
                    layanan.buat_server(host=host, port=0, token=None)
                self.assertIn('wajib memakai token', str(ctx.exception))

        with mock.patch.dict(os.environ, {'OCR_ARAB_TOKEN': ''}, clear=False):
            with self.assertRaises(SystemExit) as ctx:
                main(['layani', '--host', '0.0.0.0'])
            self.assertIn('wajib memakai token', str(ctx.exception))

        # Dengan token eksplisit diizinkan
        srv = layanan.buat_server(host='0.0.0.0', port=0, token='rahasia-lan', senyap=True)
        try:
            self.assertEqual(srv.token, 'rahasia-lan')
        finally:
            srv.server_close()

    def test_deteksi_ip_lan_dan_cetak_url_lan(self):
        import contextlib
        import io
        from unittest import mock
        from ocr_arab import layanan

        fake_sock = mock.MagicMock()
        fake_sock.__enter__.return_value = fake_sock
        fake_sock.getsockname.return_value = ('192.168.1.42', 54321)
        with mock.patch('ocr_arab.layanan.socket.socket', return_value=fake_sock):
            self.assertEqual(layanan._deteksi_ip_lan(), '192.168.1.42')

        with (
            mock.patch('ocr_arab.layanan.socket.socket', side_effect=OSError('no route')),
            mock.patch('ocr_arab.layanan.socket.gethostbyname', side_effect=OSError('no host')),
        ):
            self.assertIsNone(layanan._deteksi_ip_lan())

        srv_palsu = mock.MagicMock()
        srv_palsu.server_address = ('0.0.0.0', 8765)
        srv_palsu.token = 'rahasia'
        srv_palsu.model_bawaan = 'langganan:claude'

        buf = io.StringIO()
        with (
            mock.patch('ocr_arab.layanan.buat_server', return_value=srv_palsu),
            mock.patch('ocr_arab.layanan._deteksi_ip_lan', return_value='192.168.1.42'),
            contextlib.redirect_stdout(buf),
        ):
            layanan.jalankan_server(host='0.0.0.0', port=8765, token='rahasia', model='langganan:claude')
        out = buf.getvalue()
        self.assertIn('ocr-arab layani: http://0.0.0.0:8765 · model: langganan:claude (token aktif)', out)
        self.assertIn('ocr-arab layani (LAN): http://192.168.1.42:8765', out)

        buf2 = io.StringIO()
        with (
            mock.patch('ocr_arab.layanan.buat_server', return_value=srv_palsu),
            mock.patch('ocr_arab.layanan._deteksi_ip_lan', return_value=None),
            contextlib.redirect_stdout(buf2),
        ):
            layanan.jalankan_server(host='0.0.0.0', port=8765, token='rahasia', model='langganan:claude')
        self.assertNotIn('(LAN)', buf2.getvalue())

    def test_cors_options_dan_model_langganan_tanpa_api_key(self):
        import base64
        import io
        import threading
        from ocr_arab import layanan

        palsu_hal = {
            'halaman': '٢',
            'kepala': 'فصل',
            'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'atas_tengah', 'ada_garis_hamisy': False},
            'blok': [{'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'الحمد لله رب العالمين', 'shadr': '', 'ajuz': '', 'baris_tabel': []}],
            'hamisy': [],
            'tepi': [],
        }
        model_terpanggil = []
        args_terpanggil = []

        def jalankan_tiruan(args, _cwd):
            args_terpanggil.append(args)
            hasil = {'structured_output': palsu_hal, 'usage': {'input_tokens': 12, 'output_tokens': 24}}
            if args[0] == 'claude':     # claude: stream-json berpenjaga langganan; agy: JSON tunggal
                return _stream_claude(hasil)
            return json.dumps(dict(hasil, status='SUCCESS'))

        def pabrik_tiruan(nama_model):
            model_terpanggil.append(nama_model)
            return jalankan_tiruan

        srv = layanan.buat_server(
            host='127.0.0.1',
            port=0,
            token='tok-lan',
            model='langganan:claude',
            klien_pabrik=pabrik_tiruan,
            senyap=True,
        )
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            # Preflight CORS OPTIONS (tanpa token tetap diizinkan browser/WebView)
            st, hdrs, _ = self._req(port, 'OPTIONS', '/baca')
            self.assertEqual(st, 204)
            self.assertEqual(hdrs.get('Access-Control-Allow-Origin'), '*')
            self.assertIn('Authorization', hdrs.get('Access-Control-Allow-Headers', ''))
            self.assertIn('Content-Type', hdrs.get('Access-Control-Allow-Headers', ''))
            self.assertIn('OPTIONS', hdrs.get('Access-Control-Allow-Methods', ''))

            # 401 tetap membawa header CORS agar WebView bisa membaca galatnya
            st, hdrs, _ = self._req(port, 'GET', '/kesehatan')
            self.assertEqual(st, 401)
            self.assertEqual(hdrs.get('Access-Control-Allow-Origin'), '*')

            hdr = {'Authorization': 'Bearer tok-lan'}
            for endpoint in ('/kesehatan', '/sehat'):
                st, hdrs, raw = self._req(port, 'GET', endpoint, headers=hdr)
                self.assertEqual(st, 200)
                self.assertEqual(hdrs.get('Access-Control-Allow-Origin'), '*')
                kes = json.loads(raw.decode('utf-8'))
                self.assertEqual(kes['model_bawaan'], 'langganan:claude')
                self.assertEqual(kes['penyedia_bawaan'], 'langganan')

            buf = io.BytesIO()
            Citra()._halaman(w=800, h=1200).save(buf, format='PNG')
            b64 = base64.b64encode(buf.getvalue()).decode('ascii')

            # POST /baca tanpa field model → memakai langganan:claude bawaan server
            st, hdrs, raw = self._req(
                port,
                'POST',
                '/baca',
                body=json.dumps({'nama_berkas': 'hal2.png', 'berkas_base64': b64}).encode('utf-8'),
                headers={**hdr, 'Content-Type': 'application/json'},
            )
            self.assertEqual(st, 200)
            self.assertEqual(hdrs.get('Access-Control-Allow-Origin'), '*')
            res = json.loads(raw.decode('utf-8'))
            self.assertEqual(model_terpanggil[0], 'langganan:claude')
            self.assertEqual(args_terpanggil[0][0], 'claude')
            self.assertEqual(res['halaman'][0]['meta']['penyedia'], 'langganan')
            self.assertEqual(res['halaman'][0]['meta']['model'], 'langganan:claude')

            # POST /baca dengan model eksplisit langganan:agy
            st, hdrs, raw = self._req(
                port,
                'POST',
                '/baca',
                body=json.dumps({
                    'nama_berkas': 'hal2.png',
                    'berkas_base64': b64,
                    'model': 'langganan:agy',
                }).encode('utf-8'),
                headers={**hdr, 'Content-Type': 'application/json'},
            )
            self.assertEqual(st, 200)
            self.assertEqual(hdrs.get('Access-Control-Allow-Origin'), '*')
            res_agy = json.loads(raw.decode('utf-8'))
            self.assertEqual(model_terpanggil[1], 'langganan:agy')
            self.assertEqual(args_terpanggil[1][0], 'agy')
            self.assertEqual(res_agy['halaman'][0]['meta']['model'], 'langganan:agy')
        finally:
            srv.shutdown()
            srv.server_close()


class McpServer(unittest.TestCase):
    def test_daftar_tools_dan_panggil_kontrak_periksa_tanpa_jaringan(self):
        import io
        from ocr_arab import mcp_server

        masukan = io.StringIO(
            '\n'.join([
                json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}}),
                json.dumps({'jsonrpc': '2.0', 'method': 'notifications/initialized'}),
                json.dumps({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}),
                json.dumps({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'kontrak', 'arguments': {}}}),
                json.dumps({
                    'jsonrpc': '2.0',
                    'id': 4,
                    'method': 'tools/call',
                    'params': {'name': 'periksa', 'arguments': {'teks': 'بسم الله ⟦كلمة⟧ الرحمن'}},
                }),
            ]) + '\n'
        )
        keluaran = io.StringIO()
        mcp_server.layani_stdio(stdin=masukan, stdout=keluaran)

        baris = [json.loads(x) for x in keluaran.getvalue().splitlines() if x.strip()]
        self.assertEqual([b['id'] for b in baris], [1, 2, 3, 4])

        # Daftar tools
        nama_tools = [t['name'] for t in baris[1]['result']['tools']]
        self.assertEqual(nama_tools, ['cek_pdf', 'baca', 'periksa', 'ukur', 'ubah', 'kontrak', 'ulang'])

        # Panggilan kontrak
        self.assertFalse(baris[2]['result']['isError'])
        kon = json.loads(baris[2]['result']['content'][0]['text'])
        self.assertEqual(kon['versi_kontrak'], 1)
        self.assertIn('aturan_arab', kon)

        # Panggilan periksa
        self.assertFalse(baris[3]['result']['isError'])
        per = json.loads(baris[3]['result']['content'][0]['text'])
        self.assertEqual(per['jumlah_peringatan'], 1)
        self.assertTrue(any('⟦كلمة⟧' in p for p in per['hasil'][0]['peringatan']))


class WeasyPrintPdf(unittest.TestCase):
    def _halaman_lengkap(self):
        return [
            skema.normalisasi_halaman(
                {
                    'halaman': '١',
                    'kepala': 'شرح الورقات في أصول الفقه',
                    'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'atas_kiri', 'ada_garis_hamisy': True},
                    'blok': [
                        {'jenis': 'judul', 'rata': 'tengah', 'teks': 'باب أصول الفقه'},
                        {'jenis': 'subjudul', 'rata': 'kanan', 'teks': 'فصل في تعريف الفقه'},
                        {
                            'jenis': 'paragraf',
                            'rata': 'rata_kanan_kiri',
                            'teks': (
                                'بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ، الْحَمْدُ لِلَّهِ رَبِّ الْعَالَمِينَ وَالصَّلَاةُ وَالسَّلَامُ عَلَى رَسُولِ اللَّهِ. '
                                'قَالَ الْمُصَنِّفُ رَحِمَهُ اللَّهُ تَعَالَى: ﴿قُلْ هُوَ اللَّهُ أَحَدٌ﴾ وَكَلِمَةُ ⟦مُبْهَمَةٌ⟧.'
                            ),
                        },
                        {
                            'jenis': 'syair',
                            'rata': 'tengah',
                            'shadr': 'يَقُولُ رَاجِي رَحْمَةِ الْغَفُورِ',
                            'ajuz': 'دَوْمًا سُلَيْمَانُ هُوَ الْجَمْزُورِي',
                        },
                        {
                            'jenis': 'tabel',
                            'rata': 'tengah',
                            'baris_tabel': [['القسم', 'الحكم'], ['الواجب', 'ما يثاب على فعله']],
                        },
                    ],
                    'hamisy': ['(١) انظر شرح المحلي على الورقات ص ١٥.'],
                    'tepi': ['فائدة جليلة في حاشية الكتاب'],
                },
                sumber={'lebar_pt': 450.0, 'tinggi_pt': 665.0, 'halaman_pdf': 1, 'sisi': 'kanan'},
            ),
            skema.normalisasi_halaman(
                {
                    'halaman': '٢',
                    'kepala': 'شرح الورقات في أصول الفقه',
                    'tata_letak': {'jenis': 'kitab', 'kolom': 1, 'posisi_nomor': 'bawah_tengah', 'ada_garis_hamisy': False},
                    'blok': [
                        {'jenis': 'subjudul', 'rata': 'kanan', 'teks': 'فصل في أقسام الكلام'},
                        {
                            'jenis': 'paragraf',
                            'rata': 'rata_kanan_kiri',
                            'teks': (
                                'أَقْسَامُ الْكَلَامِ اسْمٌ وَفِعْلٌ وَحَرْفٌ جَاءَ لِمَعْنًى، وَالْحَمْدُ لِلَّهِ رَبِّ الْعَالَمِينَ فِي الْبِدَايَةِ وَالنِّهَايَةِ.'
                            ),
                        },
                    ],
                    'hamisy': [],
                    'tepi': [],
                },
                sumber={'lebar_pt': 450.0, 'tinggi_pt': 665.0, 'halaman_pdf': 2, 'sisi': 'kiri'},
            ),
        ]

    @unittest.skipUnless(pdf.weasyprint_tersedia(), 'WeasyPrint tidak tersedia di lingkungan ini')
    def test_replika_dan_mengalir_bookmark_dan_lapisan_sehat(self):
        halaman = self._halaman_lengkap()
        with tempfile.TemporaryDirectory() as t:
            ocr_dir = os.path.join(t, 'ocr')
            os.makedirs(ocr_dir)
            for idx, d in enumerate(halaman, 1):
                with open(os.path.join(ocr_dir, f'kitab-p{idx:03d}.json'), 'w', encoding='utf-8') as f:
                    json.dump(d, f, ensure_ascii=False)

            pdf_rep = os.path.join(t, 'replika.pdf')
            main(['ubah', ocr_dir, '-o', pdf_rep, '--ke', 'pdf', '--mode', 'replika', '--mesin-pdf', 'weasyprint', '--warna-ayat', 'marun'])
            with open(pdf_rep, 'rb') as f:
                self.assertTrue(f.read(5).startswith(b'%PDF-'))
            self.assertEqual(pdf.jumlah_halaman(pdf_rep), 2)
            sampel_rep = pdf.ekstrak_sampel(pdf_rep, sampel=2)['sampel']
            self.assertAlmostEqual(sampel_rep[0]['lebar_pt'], 450.0, delta=1.5)
            self.assertAlmostEqual(sampel_rep[0]['tinggi_pt'], 665.0, delta=1.5)
            teks_rep = '\n'.join(txt for _, txt in pdf.ekstrak_teks(pdf_rep))
            an_rep = pdf.analisis_lapisan_teks(teks_rep)
            self.assertEqual(an_rep['status'], 'sehat', an_rep)

            pdf_meng = os.path.join(t, 'mengalir.pdf')
            main([
                'ubah', ocr_dir, '-o', pdf_meng, '--ke', 'pdf',
                '--mode', 'mengalir', '--ukuran', 'A5', '--mesin-pdf', 'weasyprint',
                '--sampul', '--daftar-isi', '--kitab', 'شرح الورقات', '--pengarang', 'إمام الحرمين',
            ])
            with open(pdf_meng, 'rb') as f:
                self.assertTrue(f.read(5).startswith(b'%PDF-'))
            self.assertGreaterEqual(pdf.jumlah_halaman(pdf_meng), 3)
            toc = pdf.daftar_bookmark(pdf_meng)
            self.assertTrue(toc)
            judul_toc = [item[1] for item in toc]
            self.assertTrue(any('فهرس المحتويات' in j for j in judul_toc), judul_toc)
            self.assertTrue(any('باب أصول الفقه' in j for j in judul_toc), judul_toc)
            self.assertTrue(any('فصل في أقسام الكلام' in j for j in judul_toc), judul_toc)
            teks_meng = '\n'.join(txt for _, txt in pdf.ekstrak_teks(pdf_meng))
            self.assertIn('شرح الورقات', teks_meng)
            self.assertIn('إمام الحرمين', teks_meng)
            self.assertIn('فهرس المحتويات', teks_meng)
            an_meng = pdf.analisis_lapisan_teks(teks_meng)
            self.assertEqual(an_meng['status'], 'sehat', an_meng)

    def test_fallback_otomatis_ke_pymupdf_dan_tolak_weasyprint_hilang(self):
        from unittest import mock

        hal = [self._halaman_lengkap()[0]]
        with tempfile.TemporaryDirectory() as t:
            pdf_oto = os.path.join(t, 'oto.pdf')
            with (
                mock.patch('ocr_arab.pdf.weasyprint_tersedia', return_value=False),
                mock.patch('ocr_arab.pdf._bangun_pdf_pymupdf', wraps=pdf._bangun_pdf_pymupdf) as spy_pymupdf,
            ):
                pdf.bangun_pdf(hal, pdf_oto, mesin_pdf='otomatis')
                self.assertEqual(spy_pymupdf.call_count, 1)
            with open(pdf_oto, 'rb') as f:
                self.assertTrue(f.read(5).startswith(b'%PDF-'))

            with mock.patch('ocr_arab.pdf.weasyprint_tersedia', return_value=False):
                with self.assertRaises(RuntimeError) as ctx:
                    pdf.bangun_pdf(hal, os.path.join(t, 'gagal.pdf'), mesin_pdf='weasyprint')
                self.assertIn('weasyprint', str(ctx.exception).lower())

            pdf_py = os.path.join(t, 'eksplisit_pymupdf.pdf')
            with mock.patch('ocr_arab.pdf._bangun_pdf_weasyprint') as spy_wp:
                pdf.bangun_pdf(hal, pdf_py, mesin_pdf='pymupdf')
                self.assertEqual(spy_wp.call_count, 0)
            self.assertTrue(os.path.isfile(pdf_py))

    @unittest.skipUnless(pdf._cari_cli_weasyprint(), 'CLI weasyprint tidak tersedia di lingkungan ini')
    def test_fallback_cli_weasyprint_saat_modul_tidak_terpasang(self):
        from unittest import mock

        hal = [self._halaman_lengkap()[0]]
        with tempfile.TemporaryDirectory() as t:
            pdf_cli = os.path.join(t, 'via_cli.pdf')
            with mock.patch('ocr_arab.pdf._impor_weasyprint', return_value=None):
                self.assertTrue(pdf.weasyprint_tersedia())
                pdf.bangun_pdf(hal, pdf_cli, mesin_pdf='weasyprint')
            with open(pdf_cli, 'rb') as f:
                self.assertTrue(f.read(5).startswith(b'%PDF-'))
            self.assertEqual(pdf.jumlah_halaman(pdf_cli), 1)

    @unittest.skipUnless(pdf.weasyprint_tersedia(), 'WeasyPrint tidak tersedia di lingkungan ini')
    def test_layanan_ubah_pdf_weasyprint(self):
        import threading
        import urllib.request
        from ocr_arab import layanan

        srv = layanan.buat_server(host='127.0.0.1', port=0, token='tok-pdf', senyap=True)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            payload = json.dumps({
                'masukan': [self._halaman_lengkap()[0]],
                'format': 'pdf',
                'mode': 'mengalir',
                'ukuran': 'A5',
                'mesin_pdf': 'weasyprint',
                'sampul': True,
                'daftar_isi': True,
                'judul_kitab': 'كتاب الأصول',
                'pengarang': 'المؤلف',
            }).encode('utf-8')
            req = urllib.request.Request(
                f'http://127.0.0.1:{port}/ubah',
                data=payload,
                method='POST',
                headers={'Authorization': 'Bearer tok-pdf', 'Content-Type': 'application/json'},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                self.assertEqual(resp.status, 200)
                data = resp.read()
            self.assertTrue(data.startswith(b'%PDF-'))
        finally:
            srv.shutdown()
            srv.server_close()


class SintetisDataset(unittest.TestCase):
    @unittest.skipUnless(pdf.weasyprint_tersedia(), 'WeasyPrint tidak tersedia di lingkungan ini')
    def test_sintetis_txt_md_json_folder_dan_ukur_ground_truth(self):
        import contextlib
        import io

        teks_asal = (
            'بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ، الْحَمْدُ لِلَّهِ رَبِّ الْعَالَمِينَ وَالصَّلَاةُ وَالسَّلَامُ عَلَى رَسُولِ اللَّهِ.\n\n'
            'كِتَابُ الطَّهَارَةِ: الْمِيَاهُ الَّتِي يَجُوزُ التَّطْهِيرُ بِهَا سَبْعُ مِيَاهٍ: '
            'مَاءُ السَّمَاءِ وَمَاءُ الْبَحْرِ وَمَاءُ النَّهْرِ وَمَاءُ الْبِئْرِ وَمَاءُ الْعَيْنِ وَمَاءُ الثَّلْجِ وَمَاءُ الْبَرَدِ، '
            'ثُمَّ الْمِيَاهُ عَلَى أَرْبَعَةِ أَقْسَامٍ: طَاهِرٌ مُطَهِّرٌ غَيْرُ مَكْرُوهٍ وَهُوَ الْمَاءُ الْمُطْلَقُ.\n'
        )
        with tempfile.TemporaryDirectory() as t:
            txt_p = os.path.join(t, 'kitab_uji.txt')
            with open(txt_p, 'w', encoding='utf-8') as f:
                f.write(teks_asal)

            out_txt = os.path.join(t, 'ds_txt')
            res = sintetis.bangun_dataset_sintetis(txt_p, out_txt, ukuran='A5', mode='mengalir', dpi=150)
            self.assertTrue(os.path.isfile(res['pdf']))
            with open(res['pdf'], 'rb') as f:
                self.assertTrue(f.read(5).startswith(b'%PDF-'))
            teks_pdf = '\n'.join(txt for _, txt in pdf.ekstrak_teks(res['pdf']))
            self.assertEqual(pdf.analisis_lapisan_teks(teks_pdf)['status'], 'sehat')
            self.assertNotIn('a', teks_pdf)
            self.assertTrue(res['gambar'] and all(os.path.isfile(p) for p in res['gambar']))
            self.assertTrue(os.path.isfile(res['sumber_json']))
            self.assertTrue(os.path.isfile(res['manifest_json']))
            self.assertTrue(os.path.isfile(res['gt_md']))
            self.assertTrue(os.path.isfile(res['gt_txt']))
            self.assertEqual(len(res['gt_json']), 1)

            with open(res['gt_json'][0], encoding='utf-8') as f:
                gt_d = json.load(f)
            self.assertEqual(gt_d['versi'], skema.VERSI_SKEMA)
            self.assertIn('blok', gt_d)
            with open(res['manifest_json'], encoding='utf-8') as f:
                man = json.load(f)
            self.assertEqual(man['sintetis']['ukuran'], 'A5')
            self.assertEqual(man['sintetis']['mode'], 'mengalir')

            # Integrasi ukur mandiri: gt/hasil.txt vs teks asal harus identik (CER/WER/DER = 0.0)
            with open(res['gt_txt'], encoding='utf-8') as f:
                gt_txt_isi = f.read()
            m_ukur = ukur.ukur(gt_txt_isi, teks_asal)
            self.assertEqual((m_ukur['cer'], m_ukur['wer'], m_ukur['der']), (0.0, 0.0, 0.0))

            buf_ukur = io.StringIO()
            with contextlib.redirect_stdout(buf_ukur):
                main(['ukur', res['gt_txt'], txt_p, '--json'])
            j_ukur = json.loads(buf_ukur.getvalue())
            self.assertEqual((j_ukur['cer'], j_ukur['wer'], j_ukur['der']), (0.0, 0.0, 0.0))

            # Uji masukan .md + CLI `ocr-arab sintetis --json` + folder MD
            md_dir = os.path.join(t, 'folder_md')
            os.makedirs(md_dir)
            md_p = os.path.join(md_dir, 'hal-001.md')
            with open(md_p, 'w', encoding='utf-8') as f:
                f.write('<!-- hal-001 · hal. ١ -->\n\n## باب العلم\n\nقال المصنف رحمه الله تعالى هذا باب نافع.\n')
            out_cli = os.path.join(t, 'ds_cli')
            buf_cli = io.StringIO()
            with contextlib.redirect_stdout(buf_cli):
                main([
                    'sintetis', md_dir, '-o', out_cli,
                    '--ukuran', 'B5', '--mode', 'replika', '--dpi', '120',
                    '--profil', 'arab', '--json',
                ])
            j_cli = json.loads(buf_cli.getvalue())
            self.assertEqual(j_cli['ukuran'], 'B5')
            self.assertEqual(j_cli['mode'], 'replika')
            self.assertEqual(j_cli['jumlah_halaman_pdf'], 1)
            self.assertTrue(os.path.isfile(os.path.join(out_cli, 'gt', 'hasil.txt')))

            # Uji masukan .json v2
            out_json = os.path.join(t, 'ds_json')
            res_json = sintetis.bangun_dataset_sintetis(res['gt_json'][0], out_json, ukuran='A4', dpi=120)
            self.assertEqual(res_json['ukuran'], 'A4')
            self.assertTrue(os.path.isfile(res_json['pdf']))

    @unittest.skipUnless(pdf.weasyprint_tersedia(), 'WeasyPrint tidak tersedia di lingkungan ini')
    def test_sintetis_degradasi_deterministik(self):
        with tempfile.TemporaryDirectory() as t:
            txt_p = os.path.join(t, 'naskah.txt')
            with open(txt_p, 'w', encoding='utf-8') as f:
                f.write('بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ قَالَ الْمُصَنِّفُ رَحِمَهُ اللَّهُ تَعَالَى.')

            d_none = os.path.join(t, 'deg_tidak')
            d_ringan1 = os.path.join(t, 'deg_ringan_1')
            d_ringan2 = os.path.join(t, 'deg_ringan_2')
            d_benih99 = os.path.join(t, 'deg_benih99')

            main(['sintetis', txt_p, '-o', d_none, '--dpi', '120', '--degradasi', 'tidak'])
            main(['sintetis', txt_p, '-o', d_ringan1, '--dpi', '120', '--degradasi', 'ringan', '--benih', '7'])
            main(['sintetis', txt_p, '-o', d_ringan2, '--dpi', '120', '--degradasi', 'ringan', '--benih', '7'])
            main(['sintetis', txt_p, '-o', d_benih99, '--dpi', '120', '--degradasi', 'ringan', '--benih', '99'])

            with open(os.path.join(d_none, 'naskah-p001.png'), 'rb') as f:
                b_none = f.read()
            with open(os.path.join(d_ringan1, 'naskah-p001.png'), 'rb') as f:
                b_r1 = f.read()
            with open(os.path.join(d_ringan2, 'naskah-p001.png'), 'rb') as f:
                b_r2 = f.read()
            with open(os.path.join(d_benih99, 'naskah-p001.png'), 'rb') as f:
                b_b99 = f.read()

            self.assertEqual(b_r1, b_r2)
            self.assertNotEqual(b_none, b_r1)
            self.assertNotEqual(b_r1, b_b99)

            im_sedang = sintetis.degradasi_citra(Image.new('RGB', (400, 300), 'white'), tingkat='sedang', benih=7)
            self.assertEqual(im_sedang.size, (400, 300))


class PemeriksaOrtografiArab(unittest.TestCase):
    """Pemeriksa galat khas OCR Arab (hanya melapor). Diukur 27 Nov 2026: 0 salah-lapor pada
    6.236 ayat mushaf (77 ribu kata, rasm Utsmani) dan ±1.000 kata kitab Shamela."""

    def _ada(self, s, kunci, **kw):
        hasil = arab.periksa(s, **kw)
        self.assertTrue(any(p.startswith(kunci) for p in hasil), (s, kunci, hasil))

    def _tidak(self, s, kunci, **kw):
        hasil = arab.periksa(s, **kw)
        self.assertFalse(any(p.startswith(kunci) for p in hasil), (s, kunci, hasil))

    def test_tanwin_di_tengah_kata(self):
        self._ada('هذا كتٌاب جديد', 'TANWIN DI TENGAH')
        self._ada('في العلٍم النافع', 'TANWIN DI TENGAH')
        for baku in ('كِتَابًا مَوْقُوتًا', 'هُدًى لِلْمُتَّقِينَ', 'شَيْئًا', 'مُصَفًّى', 'رَحْمَةً',
                     'سَمَاءً', 'كتاباً', 'نَبَؤٌاْ', 'ٱمۡرُؤٌاْ'):
            self._tidak(baku, 'TANWIN DI TENGAH')

    def test_ta_marbuthah_dan_alif_maqsurah_di_tengah_kata(self):
        self._ada('قال رحمةالله عليه', 'ة/ى DI TENGAH')
        self._ada('وقف علىالباب', 'ة/ى DI TENGAH')
        for baku in ('هُدَىٰهُمْ', 'ٱلتَّوْرَىٰةَ', 'عَلَى الباب', 'رحمة الله'):
            self._tidak(baku, 'ة/ى DI TENGAH')

    def test_huruf_tunggal_terpisah(self):
        self._ada('و قال المصنف', 'HURUF TUNGGAL')
        self._ada('ب سم الله', 'HURUF TUNGGAL')
        self._ada('في ا لكتاب', 'HURUF TUNGGAL')
        for baku in ('وقال المصنف', 'صفحة 12 و ١٣', 'و (هذا) المذكور', 'انتهى ا هـ', 'انظر ص ١٥', 'ح وحدثنا'):
            self._tidak(baku, 'HURUF TUNGGAL')

    def test_tanda_baca_latin_dalam_konteks_arab(self):
        self._ada('قال المصنف, رحمه الله', 'TANDA BACA LATIN')
        self._ada('أخرجه البخاري (٢), ومسلم', 'TANDA BACA LATIN')
        self._ada('هل هذا صحيح?', 'TANDA BACA LATIN')
        self._tidak('قال المصنف، رحمه الله؟', 'TANDA BACA LATIN')
        self._tidak('قال (Brockelmann, GAL I, 123) رحمه الله', 'TANDA BACA LATIN')

    def test_profil_non_arab_tidak_terganggu(self):
        # Jawi/Pegon: «د» (di) dan «ک» (ke) memang berdiri sendiri; dwibahasa: tanda baca Latin sah.
        self.assertEqual(arab.periksa('د سيني اد ک ڤاسر', profil='pegon'), [])
        self.assertEqual(arab.periksa('قَالَ الْمُصَنِّفُ, artinya: berkata pengarang?', profil='dwibahasa'), [])

    @unittest.skipUnless(MUSHAF, 'berkas mushaf tidak ada di mesin ini')
    def test_mushaf_utuh_tanpa_salah_lapor(self):
        m = ayat.Mushaf(MUSHAF)
        baru = ('TANWIN DI TENGAH', 'ة/ى DI TENGAH', 'HURUF TUNGGAL', 'TANDA BACA LATIN')
        salah = [
            (s, a, p) for s, a, t in m.ayat
            for p in arab.periksa(arab.rapikan(t)) if p.startswith(baru)
        ]
        self.assertEqual(salah, [])

    def test_cek_pdf_tanwin_alif_bukan_tounicode_rusak(self):
        benar = ('إِنَّ الصَّلَاةَ كَانَتْ عَلَى الْمُؤْمِنِينَ كِتَابًا مَوْقُوتًا وَكَانَ اللَّهُ عَلِيمًا حَكِيمًا '
                 'وَاذْكُرُوا اللَّهَ ذِكْرًا كَثِيرًا إِنَّا فَتَحْنَا لَكَ فَتْحًا مُبِينًا ') * 2
        self.assertEqual(pdf.analisis_lapisan_teks(benar)['status'], 'sehat')
        rusak = 'كتٌاب جدٍيد في العلٌم ' * 6 + 'الحمد لله رب العالمين ' * 3
        self.assertEqual(pdf.analisis_lapisan_teks(rusak)['status'], 'tounicode_rusak')


class ArahTeksDwibahasa(unittest.TestCase):
    def _halaman(self):
        return skema.normalisasi_halaman({'blok': [
            {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri', 'teks': 'بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ.'},
            {'jenis': 'paragraf', 'rata': 'rata_kanan_kiri',
             'teks': 'Dengan menyebut nama Allah, Tuhan semesta alam (QS. Al-Fatihah: 1-2).'},
        ], 'hamisy': ['(1) Lihat Tafsir Ibnu Katsir, juz 1, hlm. 20.']}, profil='dwibahasa')

    def test_arah_teks_mayoritas_huruf(self):
        self.assertEqual(arab.arah_teks('Dengan menyebut nama Allah (QS. 1:1).'), 'ltr')
        self.assertEqual(arab.arah_teks('قال المصنف ISBN 978'), 'rtl')
        self.assertEqual(arab.arah_teks('١٢٣'), 'rtl')
        self.assertEqual(arab.arah_teks(''), 'rtl')

    def test_segmen_arah_run_word(self):
        self.assertEqual(word.segmen_arah('Allah, Tuhan semesta alam.', rtl_paragraf=False),
                         [('Allah, Tuhan semesta alam.', False)])
        arab_saja = 'قَالَ: ﴿الْحَمْدُ لِلَّهِ﴾ (١).'
        self.assertEqual(word.segmen_arah(arab_saja, rtl_paragraf=True), [(arab_saja, True)])
        self.assertEqual(word.segmen_arah('رقم ISBN 978-3 في الكتاب', rtl_paragraf=True),
                         [('رقم ', True), ('ISBN', False), (' 978-3 في الكتاب', True)])

    def test_word_paragraf_latin_ltr_paragraf_arab_tetap_rtl(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, 'dwi.docx')
            word.bangun_docx([self._halaman()], p, mode='mengalir')
            doc = Document(p)

            def bidi(par):
                return par._p.pPr.find(qn('w:bidi')).get(qn('w:val'))

            par = {x.text: x for x in doc.paragraphs if x.text.strip()}
            self.assertEqual(bidi(par['بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ.']), '1')
            latin = par['Dengan menyebut nama Allah, Tuhan semesta alam (QS. Al-Fatihah: 1-2).']
            self.assertEqual(bidi(latin), '0')
            run_rtl = [r.text for r in latin.runs if r._r.rPr.find(qn('w:rtl')).get(qn('w:val')) == '1']
            self.assertEqual(run_rtl, [])        # spasi & koma tidak lagi jadi run RTL tersendiri
            self.assertEqual(bidi(par['(1) Lihat Tafsir Ibnu Katsir, juz 1, hlm. 20.']), '0')

    def test_word_sel_tabel_latin_ltr_sel_arab_tetap_rtl(self):
        hal = skema.normalisasi_halaman({'blok': [
            {'jenis': 'tabel', 'rata': 'tengah', 'teks': '',
             'baris_tabel': [['الكلمة', 'Makna'], ['الْحَمْدُ', 'Pujian (sanjungan).']]},
        ]}, profil='dwibahasa')
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, 'tabel.docx')
            word.bangun_docx([hal], p, mode='mengalir')
            tabel = [tb for tb in Document(p).tables if 'Makna' in [c.text for c in tb.rows[0].cells]][0]

            def bidi(par):
                return par._p.pPr.find(qn('w:bidi')).get(qn('w:val'))

            arah = {c.text: bidi(c.paragraphs[0]) for r in tabel.rows for c in r.cells}
            self.assertEqual(arah['الكلمة'], '1')
            self.assertEqual(arah['الْحَمْدُ'], '1')
            self.assertEqual(arah['Makna'], '0')
            self.assertEqual(arah['Pujian (sanjungan).'], '0')   # titik & kurung tidak pindah sisi

    def test_html_pdf_blok_latin_diberi_dir_ltr(self):
        d = self._halaman()
        for fungsi in (pdf._halaman_ke_html, pdf._halaman_ke_html_weasyprint):
            html = fungsi(d)
            self.assertIn('<p dir="ltr" class="paragraf"', html)
            self.assertIn('<p dir="ltr" class="hamisy"', html)
            self.assertEqual(html.count('dir="ltr"'), 2)
            self.assertTrue(html.startswith('<div dir="rtl" class="halaman">'))


class LapisanTeksPdfArab(unittest.TestCase):
    _TEKS = ('بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ، الْحَمْدُ لِلَّهِ رَبِّ الْعَالَمِينَ، وَالصَّلَاةُ وَالسَّلَامُ '
             'عَلَى سَيِّدِنَا مُحَمَّدٍ وَعَلَى آلِهِ وَصَحْبِهِ أَجْمَعِينَ. وَالْمُؤْمِنُونَ يُصَلُّونَ عَلَى النَّبِيِّ.')

    @unittest.skipUnless(pdf._impor_weasyprint() is not None, 'modul Python WeasyPrint tidak tersedia')
    def test_weasyprint_tounicode_berharakat_dan_garis_hamisy_di_halaman(self):
        import weasyprint.pdf as wp_pdf

        self.assertTrue(getattr(wp_pdf.build_fonts_dictionary, '_ocr_arab_peta_glyph', False))
        d = skema.normalisasi_halaman({'blok': [{'jenis': 'paragraf', 'teks': self._TEKS}], 'hamisy': ['(١) حاشية']})
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, 'wp.pdf')
            pdf.bangun_pdf([d], p, mode='mengalir', ukuran_kertas='A5', mesin_pdf='weasyprint')
            ekstrak = '\n'.join(x for _, x in pdf.ekstrak_teks(p))
            self.assertNotIn('﻿', ekstrak)            # dulu ±24 U+FEFF menyusup ke dalam kata
            self.assertNotRegex(ekstrak, '[A-Za-z]')        # tidak ada glyph bocor jadi ASCII
            r = ukur.ukur(ekstrak, self._TEKS + '\n(١) حاشية')
            self.assertLess(r['der'], 0.04, r)              # sebelum koreksi ±6%
            doc = pymupdf.open(p)
            lebar = doc[0].rect.width
            garis = [g['rect'] for g in doc[0].get_drawings()]
            doc.close()
            self.assertTrue(garis)
            self.assertTrue(all(g.x0 >= 0 and g.x1 <= lebar for g in garis), (garis, lebar))

    def test_peta_glyph_ke_teks_dari_cmap_dan_bentuk_presentasi(self):
        try:
            from fontTools.ttLib import TTFont
        except ImportError:
            self.skipTest('fontTools tidak terpasang')
        jalur = pdf._cari_font_arab()[0]
        if not jalur:
            self.skipTest('font Arab sistem tidak ditemukan')
        with open(jalur, 'rb') as f:
            peta = pdf.peta_glyph_ke_teks(f.read())
        tt = TTFont(jalur, fontNumber=0, lazy=True)
        cmap = tt.getBestCmap()
        gid = {n: i for i, n in enumerate(tt.getGlyphOrder())}
        self.assertEqual(peta[gid[cmap[ord('ب')]]], 'ب')
        self.assertEqual(peta[gid[cmap[0x0650]]], 'ِ')
        if 0xFE91 in cmap and cmap[0xFE91] != cmap[ord('ب')]:
            self.assertEqual(peta[gid[cmap[0xFE91]]], 'ب')     # bentuk awal ﺑ → huruf dasar
        if 0xFDFA in cmap:
            self.assertEqual(peta[gid[cmap[0xFDFA]]], 'ﷺ')     # lambang tidak diurai NFKC

    def test_pdf_cari_tanda_baca_tidak_hilang_dan_font_disubset(self):
        jalur, f = pdf._cari_font_arab()
        if not jalur or not all(f.has_glyph(ord(c)) for c in '()«»[]:'):
            self.skipTest('tidak ada font sistem bercakupan tanda baca lengkap')
        d = {'blok': [{'jenis': 'paragraf', 'teks': 'قال «الحمد لله» (١) [البقرة: ٢]'}], 'hamisy': [], 'tepi': []}
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, 'cari.pdf')
            pdf.bangun_pdf_cari([(Citra()._halaman(w=1600, h=2400), d)], p)
            teks = ' '.join(pdf.ekstrak_teks(p)[0][1].split())
            for c in '«»()[]:':
                self.assertIn(c, teks)                       # dulu diganti spasi (Geeza Pro)
            self.assertLess(os.path.getsize(p), 1_500_000)  # font ikut di-subset


if __name__ == '__main__':
    unittest.main()
