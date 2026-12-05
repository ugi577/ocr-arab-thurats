# -*- coding: utf-8 -*-
"""Ekspor hasil OCR Arab ke berkas Microsoft Word (.docx) RTL penuh.

Dua mode tata letak:
- `replika` (BAWAAN): 1 halaman PDF/scan = 1 halaman Word; ukuran kertas otomatis
  mengikuti dimensi PDF asli (`sumber.lebar_pt` × `sumber.tinggi_pt`); posisi kepala,
  nomor halaman, perataan blok, syair 2 kolom (shadr kanan / ajuz kiri), tabel RTL,
  catatan tepi, dan hamisy mengikuti tata letak cetakan.
- `mengalir`: ukuran kertas seragam (default B5 kitab, bisa A4/A5), tanpa page break
  paksa antar halaman — siap untuk suntingan, tahqiq, terjemah, atau layout ulang.

XML OpenXML yang dipakai (`w:bidi`, `w:rtl`, `w:bidiVisual`, `w:rFonts`, `w:szCs`,
`w:bCs`, `w:lang w:bidi="ar-SA"`) kompatibel di Microsoft Word (macOS/Windows/iOS/Android),
LibreOffice, dan Google Docs.
"""
import json
import os
import re
import unicodedata

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_COLOR_INDEX, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from . import arab, skema as sk

FONT_BAWAAN = 'Traditional Arabic'
WARNA_TEKS = RGBColor(0x1A, 0x1A, 0x1A)
WARNA_ABU = RGBColor(0x66, 0x66, 0x66)
WARNA_PRESET = {
    'marun': RGBColor(0xA1, 0x1D, 0x2E),
    'hijau': RGBColor(0x14, 0x5A, 0x32),
    'biru': RGBColor(0x1B, 0x4F, 0x72),
    'hitam': WARNA_TEKS,
}
UKURAN_KERTAS_CM = {
    'B5': (17.6, 25.0),
    'A4': (21.0, 29.7),
    'A5': (14.8, 21.0),
}

_TOKEN_SEGMEN = re.compile(r'(⟦[^⟦⟧]*⟧|﴿[^﴿﴾]*﴾)')


def _urai_warna(warna):
    if not warna:
        return None
    if isinstance(warna, RGBColor):
        return warna
    s = str(warna).strip().lower()
    if s in WARNA_PRESET:
        return WARNA_PRESET[s]
    s = s.lstrip('#')
    if len(s) == 6 and all(c in '0123456789abcdef' for c in s):
        return RGBColor(int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    return None


def _set_section_rtl(sec):
    sectPr = sec._sectPr
    bidi = sectPr.find(qn('w:bidi'))
    if bidi is None:
        bidi = OxmlElement('w:bidi')
        sectPr.append(bidi)
    bidi.set(qn('w:val'), '1')


def _atur_ukuran_section(sec, lebar_pt, tinggi_pt, mode='replika', sisi=None):
    """Set ukuran halaman & margin proporsional pada section Word.
    Pada mode `replika`, cerminkan margin dalam/luar bila `sisi` ('kanan'|'kiri') diketahui."""
    lebar_pt = max(200.0, min(1440.0, float(lebar_pt)))
    tinggi_pt = max(250.0, min(1584.0, float(tinggi_pt)))
    sec.page_width = Pt(lebar_pt)
    sec.page_height = Pt(tinggi_pt)
    if mode == 'replika':
        m_lr = max(28.0, min(56.0, lebar_pt * 0.085))
        m_tb = max(26.0, min(52.0, tinggi_pt * 0.075))
        if sisi == 'kanan':
            sec.left_margin = Pt(round(m_lr * 0.80, 2))
            sec.right_margin = Pt(round(m_lr * 1.20, 2))
        elif sisi == 'kiri':
            sec.left_margin = Pt(round(m_lr * 1.20, 2))
            sec.right_margin = Pt(round(m_lr * 0.80, 2))
        else:
            sec.left_margin = Pt(m_lr)
            sec.right_margin = Pt(m_lr)
        sec.top_margin = Pt(m_tb)
        sec.bottom_margin = Pt(m_tb)
    else:
        sec.left_margin = Cm(2.0)
        sec.right_margin = Cm(2.2)
        sec.top_margin = Cm(2.2)
        sec.bottom_margin = Cm(2.0)
    _set_section_rtl(sec)


def _set_rtl_paragraf(paragraph, rtl=True):
    pPr = paragraph._p.get_or_add_pPr()
    bidi = pPr.find(qn('w:bidi'))
    if bidi is None:
        bidi = OxmlElement('w:bidi')
        pPr.append(bidi)
    bidi.set(qn('w:val'), '1' if rtl else '0')


def _gaya_run(run, font, ukuran, tebal=False, warna=WARNA_TEKS, miring=False, rtl=True, sorot=None):
    run.font.name = font
    run.font.size = Pt(ukuran)
    run.font.bold = tebal
    run.font.italic = miring
    run.font.color.rgb = warna
    if sorot is not None:
        run.font.highlight_color = sorot

    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rPr.append(rFonts)
    for attr in ('w:ascii', 'w:hAnsi', 'w:cs', 'w:eastAsia'):
        rFonts.set(qn(attr), font)

    szCs = rPr.find(qn('w:szCs'))
    if szCs is None:
        szCs = OxmlElement('w:szCs')
        rPr.append(szCs)
    szCs.set(qn('w:val'), str(int(round(ukuran * 2))))

    if tebal:
        bCs = rPr.find(qn('w:bCs'))
        if bCs is None:
            bCs = OxmlElement('w:bCs')
            rPr.append(bCs)
        bCs.set(qn('w:val'), '1')

    lang = rPr.find(qn('w:lang'))
    if lang is None:
        lang = OxmlElement('w:lang')
        rPr.append(lang)
    lang.set(qn('w:bidi'), 'ar-SA')

    el_rtl = rPr.find(qn('w:rtl'))
    if el_rtl is None:
        el_rtl = OxmlElement('w:rtl')
        rPr.append(el_rtl)
    el_rtl.set(qn('w:val'), '1' if rtl else '0')


def _paragraf_rtl(p):
    """Arah paragraf menurut `w:bidi` (bawaan modul ini: RTL)."""
    pPr = p._p.pPr
    el = pPr.find(qn('w:bidi')) if pPr is not None else None
    return el is None or el.get(qn('w:val')) not in ('0', 'false', 'off')


def segmen_arah(teks, rtl_paragraf=True):
    """Pecah teks menjadi `[(potongan, rtl)]` menurut huruf berarah kuat (Latin = kiri-ke-kanan,
    Arab = kanan-ke-kiri). Karakter netral (spasi, tanda baca, angka) ikut huruf kuat di kedua
    sisinya bila arahnya sama, selain itu ikut arah paragraf (aturan N1/N2 UAX #9). Dulu tiap spasi
    dan koma di antara kata Latin diberi `w:rtl`, sehingga Word bisa membalik urutan kata Latin
    («Allah ,Tuhan»); harakat (NSM) tetap menempel pada hurufnya."""
    jenis = []
    for c in teks:
        b = unicodedata.bidirectional(c)
        if b == 'L':
            jenis.append('L')
        elif b in ('R', 'AL'):
            jenis.append('R')
        elif b == 'NSM' and jenis:
            jenis.append(jenis[-1])
        else:
            jenis.append(None)
    dasar = 'R' if rtl_paragraf else 'L'
    n = len(jenis)
    i = 0
    while i < n:
        if jenis[i] is not None:
            i += 1
            continue
        j = i
        while j < n and jenis[j] is None:
            j += 1
        kiri = jenis[i - 1] if i > 0 else dasar
        kanan = jenis[j] if j < n else dasar
        isi = kiri if kiri == kanan else dasar
        for k in range(i, j):
            jenis[k] = isi
        i = j
    hasil = []
    for c, j in zip(teks, jenis):
        rtl = j == 'R'
        if hasil and hasil[-1][1] == rtl:
            hasil[-1][0] += c
        else:
            hasil.append([c, rtl])
    return [(s, r) for s, r in hasil]


def _tambah_run_latin_atau_arab(p, teks, font, ukuran, tebal=False, warna=WARNA_TEKS,
                                miring=False, sorot=None):
    for sub, rtl in segmen_arah(teks, _paragraf_rtl(p)):
        r = p.add_run(sub)
        _gaya_run(r, font, ukuran, tebal=tebal, warna=warna, miring=miring, rtl=rtl, sorot=sorot)


def _render_segmen_teks(p, teks, font, ukuran, tebal=False, warna=WARNA_TEKS,
                        miring=False, warna_ayat=None, tandai_ragu=True, kata_salah_cetak=None):
    """Pecah teks menjadi run: sorot ⟦…⟧ (bila diminta), sorot kata dugaan salah cetak (bila ada),
    warnai ﴿…﴾ (bila diminta), dan jaga arah run Latin murni supaya tidak terbalik."""
    if not teks:
        return
    pola_sc = None
    if kata_salah_cetak:
        kandidat = [k for k in kata_salah_cetak if k and k in teks]
        if kandidat:
            kandidat.sort(key=len, reverse=True)
            pola_sc = re.compile('(' + '|'.join(re.escape(k) for k in kandidat) + ')')
    for seg in _TOKEN_SEGMEN.split(teks):
        if not seg:
            continue
        sorot = WD_COLOR_INDEX.YELLOW if (tandai_ragu and seg.startswith('⟦') and seg.endswith('⟧')) else None
        w = warna_ayat if (warna_ayat and seg.startswith('﴿') and seg.endswith('﴾')) else warna
        if pola_sc and not sorot and not (seg.startswith('﴿') and seg.endswith('﴾')):
            for sub_sc in pola_sc.split(seg):
                if not sub_sc:
                    continue
                sorot_sc = WD_COLOR_INDEX.TURQUOISE if sub_sc in kata_salah_cetak else None
                _tambah_run_latin_atau_arab(
                    p, sub_sc, font, ukuran, tebal=tebal, warna=w, miring=miring, sorot=sorot_sc,
                )
        else:
            _tambah_run_latin_atau_arab(
                p, seg, font, ukuran, tebal=tebal, warna=w, miring=miring, sorot=sorot,
            )


def _tambah_teks_berpola(p, teks, font, ukuran, tebal=False, warna=WARNA_TEKS,
                         miring=False, warna_ayat=None, tandai_ragu=True,
                         penanda_matan='otomatis', kategori='umum', lapisan=None,
                         kata_salah_cetak=None):
    """Render teks ke run paragraf; pada kategori/lapisan non-umum, tampilkan segmen matan inline
    dengan gaya berbeda (tebal + warna ayat/marun) tetap di dalam paragrafnya."""
    if not teks:
        return
    pakai_inline = (
        penanda_matan != 'tidak'
        and lapisan != 'matan'
        and (kategori != 'umum' or penanda_matan != 'otomatis' or lapisan is not None)
    )
    if not pakai_inline:
        _render_segmen_teks(
            p, teks, font, ukuran, tebal=tebal, warna=warna,
            miring=miring, warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
            kata_salah_cetak=kata_salah_cetak,
        )
        return
    warna_matan = warna_ayat or WARNA_PRESET['marun']
    for jenis, seg in sk.pisah_matan_inline(teks, penanda=penanda_matan, kategori=kategori, lapisan=lapisan):
        if not seg:
            continue
        if jenis == 'matan':
            _render_segmen_teks(
                p, seg, font, ukuran, tebal=True, warna=warna_matan,
                miring=miring, warna_ayat=warna_matan, tandai_ragu=tandai_ragu,
                kata_salah_cetak=kata_salah_cetak,
            )
        else:
            _render_segmen_teks(
                p, seg, font, ukuran, tebal=tebal, warna=warna,
                miring=miring, warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
                kata_salah_cetak=kata_salah_cetak,
            )


def _peta_rata(rata):
    """Di paragraf RTL (`w:bidi=1`), LEFT/RIGHT di python-docx kadang terbalik makna visual;
    JUSTIFY dan CENTER konsisten, sedangkan rata kanan RTL = LEFT (start) atau RIGHT tergantung viewer.
    Untuk konsistensi lintas Word macOS/Windows/iOS/Android/LibreOffice, kita pakai:
    tengah → CENTER, rata_kanan_kiri → JUSTIFY, kanan → RIGHT, kiri → LEFT."""
    return {
        'tengah': WD_ALIGN_PARAGRAPH.CENTER,
        'rata_kanan_kiri': WD_ALIGN_PARAGRAPH.JUSTIFY,
        'kanan': WD_ALIGN_PARAGRAPH.RIGHT,
        'kiri': WD_ALIGN_PARAGRAPH.LEFT,
    }.get(rata, WD_ALIGN_PARAGRAPH.JUSTIFY)


def _tambah_paragraf(doc, teks, font, ukuran, rata='rata_kanan_kiri', tebal=False,
                     warna=WARNA_TEKS, miring=False, spasi_sebelum=0, spasi_sesudah=4,
                     spasi_baris=1.15, warna_ayat=None, tandai_ragu=True, indent_cm=0,
                     penanda_matan='otomatis', kategori='umum', lapisan=None,
                     kata_salah_cetak=None):
    p = doc.add_paragraph()
    p.alignment = _peta_rata(rata)
    # Paragraf berhuruf Latin mayoritas (terjemahan di kitab dwibahasa) = LTR, agar tanda baca
    # akhir tidak melompat ke kiri («.semesta alam»); paragraf Arab tetap RTL seperti semula.
    _set_rtl_paragraf(p, arab.arah_teks(teks) != 'ltr')
    pf = p.paragraph_format
    pf.space_before = Pt(spasi_sebelum)
    pf.space_after = Pt(spasi_sesudah)
    pf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    pf.line_spacing = spasi_baris
    if indent_cm:
        pf.left_indent = Cm(indent_cm)
        pf.right_indent = Cm(indent_cm)
    _tambah_teks_berpola(
        p, teks, font, ukuran, tebal=tebal, warna=warna, miring=miring,
        warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
        penanda_matan=penanda_matan, kategori=kategori, lapisan=lapisan,
        kata_salah_cetak=kata_salah_cetak,
    )
    return p


def _set_tabel_rtl(tbl):
    tblPr = tbl._tbl.tblPr
    if tblPr is None:
        tblPr = OxmlElement('w:tblPr')
        tbl._tbl.insert(0, tblPr)
    bv = tblPr.find(qn('w:bidiVisual'))
    if bv is None:
        bv = OxmlElement('w:bidiVisual')
        tblPr.append(bv)


def _set_border_tabel(tbl, gaya='none', warna='AAAAAA', tebal='4'):
    tblPr = tbl._tbl.tblPr
    lama = tblPr.find(qn('w:tblBorders'))
    if lama is not None:
        tblPr.remove(lama)
    borders = OxmlElement('w:tblBorders')
    for sisi in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        el = OxmlElement(f'w:{sisi}')
        el.set(qn('w:val'), gaya)
        if gaya != 'none':
            el.set(qn('w:sz'), tebal)
            el.set(qn('w:space'), '0')
            el.set(qn('w:color'), warna)
        borders.append(el)
    tblPr.append(borders)


def _set_lebar_tabel_penuh(tbl):
    tblPr = tbl._tbl.tblPr
    tblW = tblPr.find(qn('w:tblW'))
    if tblW is None:
        tblW = OxmlElement('w:tblW')
        tblPr.append(tblW)
    tblW.set(qn('w:w'), '5000')
    tblW.set(qn('w:type'), 'pct')


def _tambah_syair(doc, bait_list, font, ukuran, warna_ayat=None, tandai_ragu=True, tebal=False):
    """Render bait-bait syair berurutan sebagai tabel 2 kolom RTL tanpa border:
    kolom 0 (kanan berkat `w:bidiVisual`) = shadr, kolom 1 (kiri) = ajuz."""
    tbl = doc.add_table(rows=len(bait_list), cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_tabel_rtl(tbl)
    _set_lebar_tabel_penuh(tbl)
    _set_border_tabel(tbl, 'none')
    for idx, b in enumerate(bait_list):
        for kol, isi in enumerate((b.get('shadr', ''), b.get('ajuz', ''))):
            sel = tbl.cell(idx, kol)
            p = sel.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _set_rtl_paragraf(p, True)
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.1
            _tambah_teks_berpola(
                p, isi, font, ukuran, tebal=tebal, warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
            )


def _tambah_tabel(doc, rows, font, ukuran, warna_ayat=None, tandai_ragu=True):
    if not rows:
        return
    kol = max(len(r) for r in rows)
    tbl = doc.add_table(rows=len(rows), cols=kol)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_tabel_rtl(tbl)
    _set_lebar_tabel_penuh(tbl)
    _set_border_tabel(tbl, 'single', warna='999999', tebal='4')
    for r_idx, row in enumerate(rows):
        for c_idx in range(kol):
            teks = row[c_idx] if c_idx < len(row) else ''
            # Sel berhuruf Latin mayoritas (terjemahan di kitab dwibahasa) = LTR, sama seperti paragraf.
            rtl = arab.arah_teks(teks) != 'ltr'
            p = tbl.cell(r_idx, c_idx).paragraphs[0]
            if r_idx == 0:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            else:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if rtl else WD_ALIGN_PARAGRAPH.LEFT
            _set_rtl_paragraf(p, rtl)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            _tambah_teks_berpola(
                p, teks, font, max(10, ukuran - 1), tebal=(r_idx == 0),
                warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
            )


def _garis_hamisy(doc):
    """Garis pemisah catatan kaki pendek di sisi kanan (khas kitab Arab)."""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _set_rtl_paragraf(p, True)
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.left_indent = Cm(8.0)
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), '6')
    bottom.set(qn('w:space'), '1')
    bottom.set(qn('w:color'), '444444')
    pBdr.append(bottom)
    pPr.append(pBdr)


def _gaya_lapisan(lapisan, ukuran):
    """Kembalikan (tebal, ukuran_pt, spasi_baris, warna, indent_cm) untuk lapisan tertentu."""
    if lapisan == 'matan':
        return True, float(ukuran), 1.20, WARNA_TEKS, 0.0
    if lapisan == 'hasyiah':
        return False, max(10.0, float(ukuran) - 2.0), 1.08, RGBColor(0x33, 0x33, 0x33), 0.4
    return False, float(ukuran), 1.15, WARNA_TEKS, 0.0


def _kotak_tepi(doc, daftar_tepi, font, ukuran, warna_ayat=None, tandai_ragu=True,
                penanda_matan='otomatis', kategori='umum', kata_salah_cetak=None):
    """Catatan pinggir/hasyiyah dalam kotak berbingkai tipis agar tidak bercampur dengan matan."""
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_tabel_rtl(tbl)
    _set_lebar_tabel_penuh(tbl)
    _set_border_tabel(tbl, 'single', warna='CCCCCC', tebal='4')
    sel = tbl.cell(0, 0)
    shd = OxmlElement('w:shd')
    shd.set(qn('w:fill'), 'F8F7F2')
    sel._tc.get_or_add_tcPr().append(shd)
    for idx, item in enumerate(daftar_tepi):
        teks = sk.teks_tepi(item)
        lap = sk.lapisan_tepi(item)
        tebal_t = lap == 'matan'
        if lap == 'matan':
            uk_t = max(10.0, ukuran - 1.5)
            warna_t = WARNA_TEKS
        elif lap == 'hasyiah':
            uk_t = max(9.5, ukuran - 3.0)
            warna_t = RGBColor(0x33, 0x33, 0x33)
        else:
            uk_t = max(10.0, ukuran - 2.0)
            warna_t = WARNA_TEKS
        p = sel.paragraphs[0] if idx == 0 else sel.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        _set_rtl_paragraf(p, True)
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.line_spacing = 1.05 if lap == 'hasyiah' else 1.1
        _tambah_teks_berpola(
            p, teks, font, uk_t, tebal=tebal_t, warna=warna_t,
            warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
            penanda_matan=penanda_matan, kategori=kategori, lapisan=lap,
            kata_salah_cetak=kata_salah_cetak,
        )


def _page_break(doc):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.add_run().add_break(WD_BREAK.PAGE)


def _taksir_ukuran_font(d, lebar_pt, ukuran_dasar):
    if ukuran_dasar is not None:
        return float(ukuran_dasar)
    if lebar_pt < 380:
        dasar = 12.5
    elif lebar_pt < 520:
        dasar = 14.5
    else:
        dasar = 16.0
    panjang = len(sk.teks_penuh_halaman(d))
    if panjang > 2400:
        dasar -= 2.0
    elif panjang > 1700:
        dasar -= 1.0
    return max(10.5, dasar)


def _dimensi_halaman(d, ukuran_kertas='B5'):
    sumber = d.get('sumber') or {}
    if sumber.get('lebar_pt') and sumber.get('tinggi_pt'):
        return float(sumber['lebar_pt']), float(sumber['tinggi_pt'])
    w_cm, h_cm = UKURAN_KERTAS_CM.get(str(ukuran_kertas or 'B5').upper(), UKURAN_KERTAS_CM['B5'])
    return w_cm * 72.0 / 2.54, h_cm * 72.0 / 2.54


def _render_kepala_atau_nomor(doc, kepala, nomor, posisi, bagian, font, ukuran):
    """Render kepala berjalan dan/atau nomor halaman di atas atau bawah sesuai posisi cetakan."""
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
        return

    uk_kecil = max(10.0, ukuran - 2.5)
    if teks_kiri or teks_kanan:
        # 3 kolom RTL tanpa border: kolom 0 = kanan, kolom 1 = tengah, kolom 2 = kiri
        tbl = doc.add_table(rows=1, cols=3)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_tabel_rtl(tbl)
        _set_lebar_tabel_penuh(tbl)
        _set_border_tabel(tbl, 'none')
        isi_kol = (
            (teks_kanan, WD_ALIGN_PARAGRAPH.RIGHT),
            (teks_tengah, WD_ALIGN_PARAGRAPH.CENTER),
            (teks_kiri, WD_ALIGN_PARAGRAPH.LEFT),
        )
        for idx, (teks, align) in enumerate(isi_kol):
            p = tbl.cell(0, idx).paragraphs[0]
            p.alignment = align
            _set_rtl_paragraf(p, True)
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(4 if bagian == 'atas' else 0)
            if teks:
                r = p.add_run(teks)
                _gaya_run(r, font, uk_kecil, warna=WARNA_ABU)
    else:
        _tambah_paragraf(
            doc,
            teks_tengah,
            font,
            uk_kecil,
            rata='tengah',
            warna=WARNA_ABU,
            spasi_sebelum=6 if bagian == 'bawah' else 0,
            spasi_sesudah=6 if bagian == 'atas' else 0,
            tandai_ragu=False,
        )


_PENANDA_LAPISAN = {
    'matan': ('— المتن —', WARNA_PRESET['marun']),
    'syarah': ('— الشرح —', WARNA_PRESET['biru']),
    'hasyiah': ('— الحاشية —', WARNA_ABU),
}


def _render_daftar_blok(doc, blok, jenis_hlm, font, ukuran, warna_ayat, tandai_ragu, indent_dasar=0.0,
                        penanda_matan='otomatis', kategori='umum', kata_salah_cetak=None):
    i = 0
    while i < len(blok):
        b = blok[i]
        jenis = b.get('jenis', 'paragraf')
        rata = b.get('rata', 'rata_kanan_kiri')
        if jenis_hlm == 'sampul' and rata == 'rata_kanan_kiri':
            rata = 'tengah'
        lapisan = b.get('lapisan')
        tebal_lap, uk_lap, spasi_lap, warna_lap, indent_lap = _gaya_lapisan(lapisan, ukuran)
        indent_efektif = indent_dasar or indent_lap
        if jenis == 'syair':
            kumpul = []
            while (
                i < len(blok)
                and blok[i].get('jenis') == 'syair'
                and blok[i].get('lapisan') == lapisan
            ):
                kumpul.append(blok[i])
                i += 1
            _tambah_syair(
                doc, kumpul, font, uk_lap,
                warna_ayat=warna_ayat, tandai_ragu=tandai_ragu, tebal=tebal_lap,
            )
            continue
        elif jenis == 'tabel':
            _tambah_tabel(doc, b.get('baris_tabel', []), font, uk_lap, warna_ayat=warna_ayat, tandai_ragu=tandai_ragu)
        elif jenis == 'judul':
            tambahan = 6.0 if jenis_hlm == 'sampul' else 3.5
            _tambah_paragraf(
                doc, b.get('teks', ''), font, uk_lap + tambahan, rata=rata or 'tengah',
                tebal=True, warna=warna_lap, spasi_sebelum=6, spasi_sesudah=6,
                warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
            )
        elif jenis == 'subjudul':
            _tambah_paragraf(
                doc, b.get('teks', ''), font, uk_lap + 1.5, rata=rata or 'kanan',
                tebal=True, warna=warna_lap, spasi_sebelum=5, spasi_sesudah=4,
                warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
            )
        elif jenis == 'kutipan':
            _tambah_paragraf(
                doc, b.get('teks', ''), font, uk_lap, rata=rata or 'tengah',
                tebal=tebal_lap, warna=warna_lap, spasi_sebelum=3, spasi_sesudah=4, spasi_baris=spasi_lap,
                indent_cm=max(0.8, indent_efektif), warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
                penanda_matan=penanda_matan, kategori=kategori, lapisan=lapisan,
                kata_salah_cetak=kata_salah_cetak,
            )
        elif jenis == 'pemisah':
            _tambah_paragraf(
                doc, '──────────', font, max(10.0, ukuran - 2), rata='tengah',
                warna=WARNA_ABU, spasi_sebelum=3, spasi_sesudah=3, tandai_ragu=False,
            )
        else:
            _tambah_paragraf(
                doc, b.get('teks', ''), font, uk_lap, rata=rata,
                tebal=tebal_lap, warna=warna_lap, spasi_sebelum=0, spasi_sesudah=4, spasi_baris=spasi_lap,
                indent_cm=indent_efektif, warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
                penanda_matan=penanda_matan, kategori=kategori, lapisan=lapisan,
                kata_salah_cetak=kata_salah_cetak,
            )
        i += 1


def _render_isi_halaman(doc, d, font, ukuran, warna_ayat, tandai_ragu, mode='replika', tampilkan_kosong=True,
                        kategori='umum', penanda_matan='otomatis', tandai_salah_cetak=False):
    tl = d.get('tata_letak') or {}
    jenis_hlm = tl.get('jenis', 'kitab')
    posisi = tl.get('posisi_nomor', 'atas_tengah' if d.get('halaman') else 'tidak_ada')
    blok = sk.blok_dari_halaman(d)
    hamisy = d.get('hamisy') or []
    tepi = d.get('tepi') or []
    kata_sc = (
        {x['tertulis'] for x in (d.get('dugaan_salah_cetak') or []) if isinstance(x, dict) and x.get('tertulis')}
        if tandai_salah_cetak else None
    )

    if mode == 'replika':
        _render_kepala_atau_nomor(doc, d.get('kepala', ''), d.get('halaman', ''), posisi, 'atas', font, ukuran)
    elif d.get('halaman'):
        _tambah_paragraf(
            doc, f'[ص {d["halaman"]}]', font, max(10.0, ukuran - 3),
            rata='tengah', warna=WARNA_ABU, spasi_sebelum=4, spasi_sesudah=2, tandai_ragu=False,
        )

    if not (blok or hamisy or tepi):
        if mode == 'replika' and tampilkan_kosong:
            _tambah_paragraf(
                doc, '— صفحة فارغة —', font, max(10.0, ukuran - 2),
                rata='tengah', warna=WARNA_ABU, miring=True, spasi_sebelum=24, tandai_ragu=False,
            )
    else:
        berlapis = (
            mode == 'mengalir'
            and (
                kategori in sk.KATEGORI_BERLAPIS
                or any(b.get('lapisan') in sk.LAPISAN_SAH for b in blok)
                or any(sk.lapisan_tepi(t) in sk.LAPISAN_SAH for t in tepi)
            )
        )
        if berlapis:
            kelompok = {lap: [] for lap in sk.LAPISAN_SAH}
            tanpa_lap = []
            tepi_tanpa_lap = []
            for b in blok:
                lap = b.get('lapisan')
                if lap in kelompok:
                    kelompok[lap].append(b)
                else:
                    tanpa_lap.append(b)
            for t in tepi:
                lap = sk.lapisan_tepi(t)
                if lap in kelompok:
                    kelompok[lap].append({
                        'jenis': 'paragraf',
                        'rata': 'rata_kanan_kiri',
                        'teks': sk.teks_tepi(t),
                        'lapisan': lap,
                    })
                else:
                    tepi_tanpa_lap.append(t)

            for lap in sk.LAPISAN_SAH:
                isi_lap = kelompok[lap]
                if not isi_lap:
                    continue
                label, warna_label = _PENANDA_LAPISAN[lap]
                _tambah_paragraf(
                    doc, label, font, max(10.5, ukuran - 2.0), rata='kanan',
                    tebal=True, warna=warna_label, spasi_sebelum=6, spasi_sesudah=2,
                    tandai_ragu=False,
                )
                _render_daftar_blok(
                    doc, isi_lap, jenis_hlm, font, ukuran, warna_ayat, tandai_ragu,
                    penanda_matan=penanda_matan, kategori=kategori, kata_salah_cetak=kata_sc,
                )

            if tanpa_lap:
                _render_daftar_blok(
                    doc, tanpa_lap, jenis_hlm, font, ukuran, warna_ayat, tandai_ragu,
                    penanda_matan=penanda_matan, kategori=kategori, kata_salah_cetak=kata_sc,
                )
            if tepi_tanpa_lap:
                _kotak_tepi(
                    doc, tepi_tanpa_lap, font, ukuran, warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
                    penanda_matan=penanda_matan, kategori=kategori, kata_salah_cetak=kata_sc,
                )
        else:
            _render_daftar_blok(
                doc, blok, jenis_hlm, font, ukuran, warna_ayat, tandai_ragu,
                penanda_matan=penanda_matan, kategori=kategori, kata_salah_cetak=kata_sc,
            )
            if tepi:
                _kotak_tepi(
                    doc, tepi, font, ukuran, warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
                    penanda_matan=penanda_matan, kategori=kategori, kata_salah_cetak=kata_sc,
                )

        if hamisy:
            _garis_hamisy(doc)
            uk_h = max(9.5, ukuran - 2.5)
            for c in hamisy:
                _tambah_paragraf(
                    doc, c, font, uk_h, rata='rata_kanan_kiri',
                    spasi_sebelum=0, spasi_sesudah=2, spasi_baris=1.08,
                    warna_ayat=warna_ayat, tandai_ragu=tandai_ragu,
                    kata_salah_cetak=kata_sc,
                )

    if mode == 'replika':
        _render_kepala_atau_nomor(doc, '', d.get('halaman', ''), posisi, 'bawah', font, ukuran)


def bangun_docx(
    halaman_list,
    jalur_keluar,
    mode='replika',
    font=FONT_BAWAAN,
    ukuran_dasar=None,
    warna_ayat=None,
    tandai_ragu=True,
    ukuran_kertas='B5',
    tampilkan_kosong=True,
    kategori='umum',
    penanda_matan='otomatis',
    tandai_salah_cetak=False,
):
    """Bangun berkas `.docx` Arab RTL dari daftar dict halaman JSON (v1 atau v2).
    `mode`: 'replika' (bawaan — 1 hal PDF = 1 hal Word, ukuran & tata letak sesuai PDF)
            atau 'mengalir' (teks mengalir rapi, kertas seragam)."""
    doc = Document()
    warna_ay = _urai_warna(warna_ayat)

    if not halaman_list:
        w_pt, h_pt = _dimensi_halaman({}, ukuran_kertas)
        _atur_ukuran_section(doc.sections[0], w_pt, h_pt, mode=mode)
        doc.save(jalur_keluar)
        return jalur_keluar

    if mode == 'mengalir':
        w_cm, h_cm = UKURAN_KERTAS_CM.get(str(ukuran_kertas or 'B5').upper(), UKURAN_KERTAS_CM['B5'])
        w_pt, h_pt = w_cm * 72.0 / 2.54, h_cm * 72.0 / 2.54
        _atur_ukuran_section(doc.sections[0], w_pt, h_pt, mode='mengalir')
        uk = float(ukuran_dasar) if ukuran_dasar is not None else 15.0
        for d in halaman_list:
            _render_isi_halaman(
                doc, d, font, uk, warna_ay, tandai_ragu, mode='mengalir', tampilkan_kosong=False,
                kategori=kategori, penanda_matan=penanda_matan, tandai_salah_cetak=tandai_salah_cetak,
            )
    else:
        w_awal, h_awal = _dimensi_halaman(halaman_list[0], ukuran_kertas)
        sisi_awal = (halaman_list[0].get('sumber') or {}).get('sisi')
        _atur_ukuran_section(doc.sections[0], w_awal, h_awal, mode='replika', sisi=sisi_awal)
        dim_aktif = (w_awal, h_awal)
        sisi_aktif = sisi_awal
        for idx, d in enumerate(halaman_list):
            w_pt, h_pt = _dimensi_halaman(d, ukuran_kertas)
            sisi_d = (d.get('sumber') or {}).get('sisi')
            if idx > 0:
                beda_ukuran = abs(w_pt - dim_aktif[0]) > 6.0 or abs(h_pt - dim_aktif[1]) > 6.0
                beda_sisi = sisi_d != sisi_aktif
                if beda_ukuran or beda_sisi:
                    sec_baru = doc.add_section(WD_SECTION.NEW_PAGE)
                    _atur_ukuran_section(sec_baru, w_pt, h_pt, mode='replika', sisi=sisi_d)
                    dim_aktif = (w_pt, h_pt)
                    sisi_aktif = sisi_d
                else:
                    _page_break(doc)
            uk = _taksir_ukuran_font(d, w_pt, ukuran_dasar)
            _render_isi_halaman(
                doc, d, font, uk, warna_ay, tandai_ragu, mode='replika', tampilkan_kosong=tampilkan_kosong,
                kategori=kategori, penanda_matan=penanda_matan, tandai_salah_cetak=tandai_salah_cetak,
            )

    induk = os.path.dirname(os.path.abspath(jalur_keluar))
    if induk:
        os.makedirs(induk, exist_ok=True)
    doc.save(jalur_keluar)
    return jalur_keluar


def muat_halaman_dari_jalur(jalur):
    """Muat daftar dict halaman dari folder hasil OCR atau satu berkas JSON."""
    if os.path.isfile(jalur):
        with open(jalur, encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        return [data]
    if os.path.isdir(jalur):
        nama_list = sorted(
            (n[:-5] for n in os.listdir(jalur)
             if n.endswith('.json') and n not in sk.BERKAS_META_JSON),
            key=sk.kunci_urut_halaman,
        )
        hasil = []
        for nama in nama_list:
            with open(os.path.join(jalur, f'{nama}.json'), encoding='utf-8') as f:
                hasil.append(json.load(f))
        return hasil
    raise SystemExit(f'ERROR: tidak ditemukan: {jalur}')


def ekstrak_teks_docx(jalur):
    """Baca seluruh teks paragraf dan tabel dari berkas `.docx` — untuk `ocr-arab periksa`."""
    doc = Document(jalur)
    baris = []
    for p in doc.paragraphs:
        if p.text.strip():
            baris.append(p.text)
    for tbl in doc.tables:
        for row in tbl.rows:
            sel = [c.text.strip() for c in row.cells if c.text.strip()]
            if sel:
                baris.append(' '.join(sel))
    return '\n'.join(baris)
