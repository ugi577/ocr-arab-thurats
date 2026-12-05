import kontrakRaw from '../kontrak/kontrak.json';

export type Kategori =
  | 'umum'
  | 'mushaf'
  | 'hadits'
  | 'matan'
  | 'matan_syarah'
  | 'matan_syarah_hasyiah'
  | 'syarah'
  | 'hasyiah';

export type Profil = 'arab' | 'pegon' | 'dwibahasa' | 'manuskrip';
export type Sisi = 'otomatis' | 'kanan' | 'kiri' | 'ganda';
export type PenandaMatan = 'otomatis' | 'ayat' | 'kurung' | 'guillemet' | 'tidak';
export type Keluaran = 'docx' | 'md' | 'txt';
export type Lapisan = 'matan' | 'syarah' | 'hasyiah';
export type JenisBlok = 'judul' | 'subjudul' | 'paragraf' | 'syair' | 'tabel' | 'kutipan' | 'pemisah';
export type Rata = 'kanan' | 'tengah' | 'kiri' | 'rata_kanan_kiri';
export type PenyediaModel = 'gemini' | 'anthropic' | 'openai';

export interface Kontrak {
  versi_kontrak: number;
  versi_paket: string;
  versi_skema: number;
  kategori_sah: Kategori[];
  kategori_berlapis: Kategori[];
  profil_sah: Profil[];
  lapisan_sah: Lapisan[];
  penanda_matan_sah: PenandaMatan[];
  aturan_arab: string;
  aturan_profil: Record<Profil, string>;
  aturan_kategori: Record<Kategori, string>;
  aturan_tata_letak: string;
  aturan_salah_cetak: string;
  templat_prompt: {
    tata_letak: string;
    tata_letak_tanpa_konteks: string;
    sederhana: string;
    sederhana_tanpa_konteks: string;
  };
  skema_halaman: {
    bawaan: Record<Kategori, Record<string, unknown>>;
    dengan_salah_cetak: Record<Kategori, Record<string, unknown>>;
  };
}

export const KONTRAK: Kontrak = kontrakRaw as Kontrak;

export interface OpsiPrompt {
  konteks?: string;
  jumlahGambar?: number;
  profil?: Profil;
  tataLetak?: boolean;
  kategori?: Kategori;
  tandaiSalahCetak?: boolean;
}

/**
 * Bangun prompt persis seperti `ocr_arab.kitab.prompt()` dari `kontrak.json`
 * tanpa menyalin teks aturan secara manual.
 */
export function bangunPromptDariKontrak(
  opsi: OpsiPrompt = {},
  k: Kontrak = KONTRAK,
): string {
  const konteks = (opsi.konteks ?? '').trim();
  const jumlahGambar = opsi.jumlahGambar ?? 1;
  const profil: Profil = opsi.profil ?? 'arab';
  const tataLetak = opsi.tataLetak ?? true;
  const kategori: Kategori = opsi.kategori ?? 'umum';
  const tandaiSalahCetak = opsi.tandaiSalahCetak ?? false;

  const dasar = tataLetak
    ? konteks
      ? k.templat_prompt.tata_letak
      : k.templat_prompt.tata_letak_tanpa_konteks
    : konteks
      ? k.templat_prompt.sederhana
      : k.templat_prompt.sederhana_tanpa_konteks;

  const tambahan = [
    k.aturan_profil[profil] || '',
    k.aturan_kategori[kategori] || '',
    tandaiSalahCetak ? k.aturan_salah_cetak : '',
  ]
    .filter(Boolean)
    .join('\n\n');

  let hasil = dasar
    .replace('{{KONTEKS}}', konteks)
    .replace('{{JUMLAH_GAMBAR}}', String(jumlahGambar));

  if (tambahan) {
    hasil = hasil.replace(k.aturan_arab, `${k.aturan_arab}\n\n${tambahan}`);
  }
  return hasil;
}

export function ambilSkemaHalaman(
  kategori: Kategori = 'umum',
  tandaiSalahCetak = false,
  k: Kontrak = KONTRAK,
): Record<string, unknown> {
  const sumber = tandaiSalahCetak ? k.skema_halaman.dengan_salah_cetak : k.skema_halaman.bawaan;
  return sumber[kategori] ?? sumber.umum;
}
