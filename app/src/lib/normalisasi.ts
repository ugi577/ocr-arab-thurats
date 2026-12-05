import type { JenisBlok, Kategori, Lapisan, PenandaMatan, Rata } from './kontrak';

export interface TataLetak {
  jenis: string;
  kolom: number;
  posisi_nomor: string;
  ada_garis_hamisy: boolean;
}

export interface BlokHalaman {
  jenis: JenisBlok;
  rata: Rata;
  teks: string;
  shadr: string;
  ajuz: string;
  baris_tabel: string[][];
  lapisan?: Lapisan;
}

export type TepiItem = string | { teks: string; lapisan: Lapisan };

export interface DugaanSalahCetak {
  tertulis: string;
  usulan: string;
  alasan: string;
  lokasi: string;
}

export interface HalamanV2 {
  halaman: string;
  kepala: string;
  tata_letak: TataLetak;
  blok: BlokHalaman[];
  hamisy: string[];
  tepi: TepiItem[];
  dugaan_salah_cetak?: DugaanSalahCetak[];
  meta?: {
    model?: string;
    penyedia?: string;
    token_masuk?: number;
    token_keluar?: number;
  };
}

export interface SegmenInline {
  jenis: 'matan' | 'syarah';
  teks: string;
}

const LAPISAN_SAH = new Set<string>(['matan', 'syarah', 'hasyiah']);
const JENIS_BLOK_SAH = new Set<string>([
  'judul',
  'subjudul',
  'paragraf',
  'syair',
  'tabel',
  'kutipan',
  'pemisah',
]);
const RATA_SAH = new Set<string>(['kanan', 'tengah', 'kiri', 'rata_kanan_kiri']);

const POLA_AYAT = '﴿[^﴾]+﴾';
const POLA_KURUNG = '\\([^()\\n]{1,300}\\)';
const POLA_GUILLEMET = '«[^»\\n]{1,300}»';
const NOMOR_CATATAN_KURUNG = /^\(\s*[٠-٩0-9]{1,4}\s*\)$/;
const LEMMA_QAULUHU = /^\(\s*قوله(?:\s|$|[)\u064b-\u065f])/;
const ADA_HURUF = /[\u0621-\u064a\u066e-\u06d5A-Za-z]/;
const POLA_RAGU = /⟦[^⟧]*⟧/g;

function adalahMatanInline(tok: string, penanda: PenandaMatan, lapisan?: Lapisan): boolean {
  if (tok.startsWith('﴿') && tok.endsWith('﴾')) return true;
  if (tok.startsWith('«') && tok.endsWith('»')) return penanda === 'guillemet';
  if (tok.startsWith('(') && tok.endsWith(')')) {
    if (penanda !== 'kurung') return false;
    if (NOMOR_CATATAN_KURUNG.test(tok)) return false;
    if (!ADA_HURUF.test(tok)) return false;
    if (lapisan === 'hasyiah' && LEMMA_QAULUHU.test(tok)) return false;
    return true;
  }
  return false;
}

export function pisahMatanInline(
  teks: string,
  penanda: PenandaMatan = 'otomatis',
  _kategori: Kategori = 'umum',
  lapisan?: Lapisan,
): SegmenInline[] {
  if (!teks) return [];
  if (penanda === 'tidak') return [{ jenis: 'syarah', teks }];

  const bagian = [POLA_AYAT];
  if (penanda === 'kurung') bagian.push(POLA_KURUNG);
  else if (penanda === 'guillemet') bagian.push(POLA_GUILLEMET);

  const re = new RegExp(`(${bagian.join('|')})`, 'g');
  const hasil: SegmenInline[] = [];
  let lastIndex = 0;

  for (const match of teks.matchAll(re)) {
    const idx = match.index ?? 0;
    if (idx > lastIndex) {
      const sebelum = teks.slice(lastIndex, idx);
      if (hasil.length > 0 && hasil[hasil.length - 1].jenis === 'syarah') {
        hasil[hasil.length - 1].teks += sebelum;
      } else {
        hasil.push({ jenis: 'syarah', teks: sebelum });
      }
    }
    const tok = match[0];
    const jenis: 'matan' | 'syarah' = adalahMatanInline(tok, penanda, lapisan) ? 'matan' : 'syarah';
    if (jenis === 'syarah' && hasil.length > 0 && hasil[hasil.length - 1].jenis === 'syarah') {
      hasil[hasil.length - 1].teks += tok;
    } else {
      hasil.push({ jenis, teks: tok });
    }
    lastIndex = idx + tok.length;
  }

  if (lastIndex < teks.length) {
    const sisa = teks.slice(lastIndex);
    if (hasil.length > 0 && hasil[hasil.length - 1].jenis === 'syarah') {
      hasil[hasil.length - 1].teks += sisa;
    } else {
      hasil.push({ jenis: 'syarah', teks: sisa });
    }
  }
  return hasil;
}

export function teksTepi(item: TepiItem): string {
  return typeof item === 'string' ? item : item.teks;
}

export function lapisanTepi(item: TepiItem): Lapisan | undefined {
  return typeof item === 'string' ? undefined : item.lapisan;
}

export function normalisasiHalaman(raw: Record<string, unknown>): HalamanV2 {
  const tataRaw = (raw.tata_letak && typeof raw.tata_letak === 'object' ? raw.tata_letak : {}) as Record<
    string,
    unknown
  >;
  const tata_letak: TataLetak = {
    jenis: typeof tataRaw.jenis === 'string' && tataRaw.jenis ? tataRaw.jenis : 'kitab',
    kolom: typeof tataRaw.kolom === 'number' && tataRaw.kolom > 0 ? tataRaw.kolom : 1,
    posisi_nomor:
      typeof tataRaw.posisi_nomor === 'string' && tataRaw.posisi_nomor
        ? tataRaw.posisi_nomor
        : 'atas_tengah',
    ada_garis_hamisy: Boolean(tataRaw.ada_garis_hamisy),
  };

  let blok: BlokHalaman[] = [];
  if (Array.isArray(raw.blok) && raw.blok.length > 0) {
    blok = raw.blok
      .filter((b): b is Record<string, unknown> => Boolean(b && typeof b === 'object'))
      .map((b) => {
        const jenis = (
          typeof b.jenis === 'string' && JENIS_BLOK_SAH.has(b.jenis) ? b.jenis : 'paragraf'
        ) as JenisBlok;
        const rata = (
          typeof b.rata === 'string' && RATA_SAH.has(b.rata) ? b.rata : 'rata_kanan_kiri'
        ) as Rata;
        const item: BlokHalaman = {
          jenis,
          rata,
          teks: typeof b.teks === 'string' ? b.teks : '',
          shadr: typeof b.shadr === 'string' ? b.shadr : '',
          ajuz: typeof b.ajuz === 'string' ? b.ajuz : '',
          baris_tabel: Array.isArray(b.baris_tabel)
            ? b.baris_tabel
                .filter((r): r is unknown[] => Array.isArray(r))
                .map((r) => r.map((c) => String(c ?? '')))
            : [],
        };
        if (typeof b.lapisan === 'string' && LAPISAN_SAH.has(b.lapisan)) {
          item.lapisan = b.lapisan as Lapisan;
        }
        return item;
      });
  } else if (Array.isArray(raw.matan)) {
    blok = raw.matan.map((m) => ({
      jenis: 'paragraf' as const,
      rata: 'rata_kanan_kiri' as const,
      teks: String(m ?? ''),
      shadr: '',
      ajuz: '',
      baris_tabel: [],
    }));
  }

  const hamisy = Array.isArray(raw.hamisy)
    ? raw.hamisy.map((h) => String(h ?? '').trim()).filter(Boolean)
    : [];

  const tepi: TepiItem[] = Array.isArray(raw.tepi)
    ? raw.tepi
        .map((t): TepiItem | null => {
          if (typeof t === 'string') return t.trim() ? t : null;
          if (t && typeof t === 'object') {
            const obj = t as Record<string, unknown>;
            const teks = String(obj.teks ?? '').trim();
            if (!teks) return null;
            if (typeof obj.lapisan === 'string' && LAPISAN_SAH.has(obj.lapisan)) {
              return { teks, lapisan: obj.lapisan as Lapisan };
            }
            return teks;
          }
          return null;
        })
        .filter((x): x is TepiItem => x !== null)
    : [];

  const out: HalamanV2 = {
    halaman: typeof raw.halaman === 'string' ? raw.halaman : String(raw.halaman ?? ''),
    kepala: typeof raw.kepala === 'string' ? raw.kepala : String(raw.kepala ?? ''),
    tata_letak,
    blok,
    hamisy,
    tepi,
  };

  if (Array.isArray(raw.dugaan_salah_cetak)) {
    out.dugaan_salah_cetak = raw.dugaan_salah_cetak
      .filter((x): x is Record<string, unknown> => Boolean(x && typeof x === 'object'))
      .filter((x) => typeof x.tertulis === 'string' && x.tertulis.trim().length > 0)
      .map((x) => ({
        tertulis: String(x.tertulis),
        usulan: String(x.usulan ?? ''),
        alasan: String(x.alasan ?? ''),
        lokasi: String(x.lokasi ?? ''),
      }));
  }

  return out;
}

export function ekstrakRagu(h: HalamanV2): string[] {
  const hasil: string[] = [];
  const kumpul = (s: string) => {
    const cocok = s.match(POLA_RAGU);
    if (cocok) hasil.push(...cocok);
  };
  kumpul(h.halaman);
  kumpul(h.kepala);
  for (const b of h.blok) {
    kumpul(b.teks);
    kumpul(b.shadr);
    kumpul(b.ajuz);
    for (const row of b.baris_tabel) {
      for (const sel of row) kumpul(sel);
    }
  }
  for (const hm of h.hamisy) kumpul(hm);
  for (const tp of h.tepi) kumpul(teksTepi(tp));
  return hasil;
}
