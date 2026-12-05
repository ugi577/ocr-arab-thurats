import { Preferences } from '@capacitor/preferences';
import type {
  Kategori,
  Keluaran,
  PenandaMatan,
  PenyediaModel,
  Profil,
  Sisi,
} from './kontrak';

export interface KonfigurasiAplikasi {
  penyedia: PenyediaModel;
  model: string;
  apiKeys: Record<PenyediaModel, string>;
  serverUrl: string;
  serverToken: string;
  serverModel: string;
  keluaran: Keluaran;
  kategori: Kategori;
  profil: Profil;
  sisi: Sisi;
  penandaMatan: PenandaMatan;
  tandaiSalahCetak: boolean;
  konteks: string;
}

const KUNCI_PENYIMPANAN = 'ocr_arab_konfigurasi_v1';

export const KONFIG_BAWAAN: KonfigurasiAplikasi = {
  penyedia: 'gemini',
  model: 'gemini-2.5-flash',
  apiKeys: {
    gemini: '',
    anthropic: '',
    openai: '',
  },
  serverUrl: '',
  serverToken: '',
  serverModel: '',
  keluaran: 'docx',
  kategori: 'umum',
  profil: 'arab',
  sisi: 'otomatis',
  penandaMatan: 'otomatis',
  tandaiSalahCetak: false,
  konteks: '',
};

export async function muatKonfigurasi(): Promise<KonfigurasiAplikasi> {
  try {
    const { value } = await Preferences.get({ key: KUNCI_PENYIMPANAN });
    const raw = value ?? localStorage.getItem(KUNCI_PENYIMPANAN);
    if (!raw) return KONFIG_BAWAAN;
    const parsed = JSON.parse(raw) as Partial<KonfigurasiAplikasi>;
    return {
      ...KONFIG_BAWAAN,
      ...parsed,
      apiKeys: {
        ...KONFIG_BAWAAN.apiKeys,
        ...(parsed.apiKeys ?? {}),
      },
    };
  } catch {
    return KONFIG_BAWAAN;
  }
}

export async function simpanKonfigurasi(konfig: KonfigurasiAplikasi): Promise<void> {
  const serialized = JSON.stringify(konfig);
  try {
    await Preferences.set({ key: KUNCI_PENYIMPANAN, value: serialized });
  } catch {
    localStorage.setItem(KUNCI_PENYIMPANAN, serialized);
  }
}
