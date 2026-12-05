import {
  AlignmentType,
  Document,
  Packer,
  Paragraph,
  Table,
  TableCell,
  TableRow,
  TextRun,
  WidthType,
} from 'docx';
import type { Kategori, PenandaMatan } from './kontrak';
import {
  lapisanTepi,
  pisahMatanInline,
  teksTepi,
  type HalamanV2,
} from './normalisasi';

export interface OpsiEkspor {
  kategori?: Kategori;
  penandaMatan?: PenandaMatan;
  font?: string;
}

const POLA_RAGU_SPLIT = /(⟦[^⟧]*⟧)/g;

export function halamanKeTeks(daftar: HalamanV2[]): string {
  return daftar
    .map((h, idx) => {
      const baris: string[] = [];
      const header = h.halaman ? `[صفحة ${h.halaman}]` : `[ص ${idx + 1}]`;
      baris.push(header);
      if (h.kepala) baris.push(h.kepala);
      for (const b of h.blok) {
        if (b.jenis === 'pemisah') {
          baris.push('---');
        } else if (b.jenis === 'syair') {
          baris.push(`${b.shadr}   ***   ${b.ajuz}`.trim());
        } else if (b.jenis === 'tabel') {
          for (const row of b.baris_tabel) baris.push(row.join(' | '));
        } else if (b.teks) {
          baris.push(b.teks);
        }
      }
      if (h.tepi.length > 0) {
        baris.push('— حاشية جانبية —');
        for (const t of h.tepi) baris.push(teksTepi(t));
      }
      if (h.hamisy.length > 0) {
        baris.push('— الهامش —');
        for (const hm of h.hamisy) baris.push(hm);
      }
      return baris.join('\n');
    })
    .join('\n\n');
}

function formatInlineMarkdown(
  teks: string,
  penanda: PenandaMatan,
  kategori: Kategori,
): string {
  return pisahMatanInline(teks, penanda, kategori)
    .map((s) => (s.jenis === 'matan' ? `**${s.teks}**` : s.teks))
    .join('');
}

export function halamanKeMarkdown(daftar: HalamanV2[], opsi: OpsiEkspor = {}): string {
  const penanda = opsi.penandaMatan ?? 'otomatis';
  const kategori = opsi.kategori ?? 'umum';

  return daftar
    .map((h, idx) => {
      const baris: string[] = [];
      baris.push(`## ${h.halaman ? `صفحة ${h.halaman}` : `صفحة ${idx + 1}`}`);
      if (h.kepala) baris.push(`> ${h.kepala}`);

      for (const b of h.blok) {
        if (b.lapisan) baris.push(`<!-- lapisan: ${b.lapisan} -->`);
        if (b.jenis === 'pemisah') {
          baris.push('---');
        } else if (b.jenis === 'judul') {
          baris.push(`### ${b.teks}`);
        } else if (b.jenis === 'subjudul') {
          baris.push(`#### ${b.teks}`);
        } else if (b.jenis === 'syair') {
          baris.push(`${b.shadr} *** ${b.ajuz}`);
        } else if (b.jenis === 'tabel') {
          for (const row of b.baris_tabel) {
            baris.push(`| ${row.join(' | ')} |`);
          }
        } else if (b.teks) {
          const isi =
            b.lapisan === 'matan'
              ? `**${b.teks}**`
              : b.lapisan === 'hasyiah'
                ? `<small>${formatInlineMarkdown(b.teks, penanda, kategori)}</small>`
                : formatInlineMarkdown(b.teks, penanda, kategori);
          baris.push(isi);
        }
      }

      if (h.tepi.length > 0) {
        baris.push('\n**حاشية جانبية:**');
        for (const t of h.tepi) {
          const lap = lapisanTepi(t);
          const prefix = lap ? `[${lap}] ` : '';
          baris.push(`- ${prefix}${formatInlineMarkdown(teksTepi(t), penanda, kategori)}`);
        }
      }

      if (h.hamisy.length > 0) {
        baris.push('\n**الهامش:**');
        for (const hm of h.hamisy) {
          baris.push(`- ${hm}`);
        }
      }

      return baris.join('\n\n');
    })
    .join('\n\n---\n\n');
}

function buatRunsArab(
  teks: string,
  font: string,
  ukuranHalfPt: number,
  bold = false,
  warna?: string,
  kataSalahCetak: Set<string> = new Set(),
): TextRun[] {
  const runs: TextRun[] = [];
  for (const bagian of teks.split(POLA_RAGU_SPLIT)) {
    if (!bagian) continue;
    const ragu = bagian.startsWith('⟦') && bagian.endsWith('⟧');
    const salah = !ragu && Array.from(kataSalahCetak).some((k) => k && bagian.includes(k));
    runs.push(
      new TextRun({
        text: bagian,
        font,
        size: ukuranHalfPt,
        bold,
        color: warna,
        highlight: ragu ? 'yellow' : salah ? 'cyan' : undefined,
        rightToLeft: true,
      }),
    );
  }
  return runs;
}

export async function halamanKeDocxBytes(
  daftar: HalamanV2[],
  opsi: OpsiEkspor = {},
): Promise<Uint8Array> {
  const font = opsi.font ?? 'Traditional Arabic';
  const penanda = opsi.penandaMatan ?? 'otomatis';
  const kategori = opsi.kategori ?? 'umum';
  const children: (Paragraph | Table)[] = [];

  daftar.forEach((h, idx) => {
    const kataSalah = new Set((h.dugaan_salah_cetak ?? []).map((d) => d.tertulis));
    if (idx > 0) {
      children.push(new Paragraph({ pageBreakBefore: true, bidirectional: true }));
    }

    if (h.kepala || h.halaman) {
      children.push(
        new Paragraph({
          bidirectional: true,
          alignment: AlignmentType.CENTER,
          children: buatRunsArab(
            [h.kepala, h.halaman ? `(${h.halaman})` : ''].filter(Boolean).join(' — '),
            font,
            22,
            false,
            '666666',
            kataSalah,
          ),
        }),
      );
    }

    for (const b of h.blok) {
      if (b.jenis === 'pemisah') {
        children.push(
          new Paragraph({
            bidirectional: true,
            alignment: AlignmentType.CENTER,
            children: [new TextRun({ text: '──────────', font, size: 22, rightToLeft: true })],
          }),
        );
        continue;
      }

      if (b.jenis === 'syair') {
        children.push(
          new Table({
            width: { size: 100, type: WidthType.PERCENTAGE },
            visuallyRightToLeft: true,
            rows: [
              new TableRow({
                children: [
                  new TableCell({
                    children: [
                      new Paragraph({
                        bidirectional: true,
                        alignment: AlignmentType.RIGHT,
                        children: buatRunsArab(b.shadr, font, 28, b.lapisan === 'matan'),
                      }),
                    ],
                  }),
                  new TableCell({
                    children: [
                      new Paragraph({
                        bidirectional: true,
                        alignment: AlignmentType.LEFT,
                        children: buatRunsArab(b.ajuz, font, 28, b.lapisan === 'matan'),
                      }),
                    ],
                  }),
                ],
              }),
            ],
          }),
        );
        continue;
      }

      if (b.jenis === 'tabel' && b.baris_tabel.length > 0) {
        children.push(
          new Table({
            width: { size: 100, type: WidthType.PERCENTAGE },
            visuallyRightToLeft: true,
            rows: b.baris_tabel.map(
              (row) =>
                new TableRow({
                  children: row.map(
                    (sel) =>
                      new TableCell({
                        children: [
                          new Paragraph({
                            bidirectional: true,
                            children: buatRunsArab(sel, font, 24),
                          }),
                        ],
                      }),
                  ),
                }),
            ),
          }),
        );
        continue;
      }

      const alignment =
        b.rata === 'tengah'
          ? AlignmentType.CENTER
          : b.rata === 'kiri'
            ? AlignmentType.LEFT
            : b.rata === 'kanan'
              ? AlignmentType.RIGHT
              : AlignmentType.BOTH;

      const ukuran = b.jenis === 'judul' ? 34 : b.jenis === 'subjudul' ? 30 : b.lapisan === 'hasyiah' ? 24 : 28;
      const segmen = pisahMatanInline(b.teks, penanda, kategori, b.lapisan);
      const runs = segmen.flatMap((s) =>
        buatRunsArab(
          s.teks,
          font,
          ukuran,
          b.jenis === 'judul' || b.jenis === 'subjudul' || b.lapisan === 'matan' || s.jenis === 'matan',
          s.jenis === 'matan' ? '7C1D1D' : undefined,
          kataSalah,
        ),
      );

      children.push(
        new Paragraph({
          bidirectional: true,
          alignment,
          children: runs,
        }),
      );
    }

    for (const t of h.tepi) {
      children.push(
        new Paragraph({
          bidirectional: true,
          alignment: AlignmentType.RIGHT,
          children: buatRunsArab(`[حاشية] ${teksTepi(t)}`, font, 22, false, '444444', kataSalah),
        }),
      );
    }

    for (const hm of h.hamisy) {
      children.push(
        new Paragraph({
          bidirectional: true,
          alignment: AlignmentType.RIGHT,
          children: buatRunsArab(hm, font, 22, false, '333333', kataSalah),
        }),
      );
    }
  });

  const doc = new Document({
    sections: [
      {
        properties: {},
        children,
      },
    ],
  });

  const blob = await Packer.toBlob(doc);
  return new Uint8Array(await blob.arrayBuffer());
}
