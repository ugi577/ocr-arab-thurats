import {
  ambilSkemaHalaman,
  bangunPromptDariKontrak,
  type Kategori,
  type PenandaMatan,
  type PenyediaModel,
  type Profil,
  type Sisi,
} from './kontrak';
import { normalisasiHalaman, type HalamanV2 } from './normalisasi';

export interface CitraMasukan {
  dataUrl: string;
  mimeType: string;
  base64: string;
}

export interface OpsiBacaModel {
  penyedia: PenyediaModel;
  model?: string;
  apiKey: string;
  kategori?: Kategori;
  profil?: Profil;
  konteks?: string;
  tandaiSalahCetak?: boolean;
  fetchImpl?: typeof fetch;
}

export const MODEL_BAWAAN: Record<PenyediaModel, string> = {
  gemini: 'gemini-2.5-flash',
  anthropic: 'claude-sonnet-4-20250514',
  openai: 'gpt-4.1-mini',
};

export function pecahDataUrl(dataUrl: string): { mimeType: string; base64: string } {
  const m = dataUrl.match(/^data:([^;]+);base64,(.+)$/);
  if (!m) {
    return { mimeType: 'image/png', base64: dataUrl };
  }
  return { mimeType: m[1], base64: m[2] };
}

function bersihkanJsonTeks(teks: string): Record<string, unknown> {
  const bersih = teks
    .trim()
    .replace(/^```json\s*/i, '')
    .replace(/^```\s*/i, '')
    .replace(/\s*```$/, '')
    .trim();
  return JSON.parse(bersih) as Record<string, unknown>;
}

export async function bacaHalamanDenganModel(
  gambar: CitraMasukan[],
  opsi: OpsiBacaModel,
): Promise<HalamanV2> {
  if (!opsi.apiKey.trim()) {
    throw new Error(`Kunci API ${opsi.penyedia} belum diisi di Setelan.`);
  }
  if (gambar.length === 0) {
    throw new Error('Tidak ada gambar untuk dibaca.');
  }

  const fetchFn = opsi.fetchImpl ?? fetch;
  const kategori = opsi.kategori ?? 'umum';
  const profil = opsi.profil ?? 'arab';
  const tandaiSalahCetak = opsi.tandaiSalahCetak ?? false;
  const prompt = bangunPromptDariKontrak({
    konteks: opsi.konteks,
    jumlahGambar: gambar.length,
    profil,
    tataLetak: true,
    kategori,
    tandaiSalahCetak,
  });
  const skema = ambilSkemaHalaman(kategori, tandaiSalahCetak);
  const model = (opsi.model || MODEL_BAWAAN[opsi.penyedia]).trim();

  let rawJson: Record<string, unknown>;
  let tokenMasuk = 0;
  let tokenKeluar = 0;

  if (opsi.penyedia === 'gemini') {
    const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(
      model,
    )}:generateContent?key=${encodeURIComponent(opsi.apiKey.trim())}`;
    const parts = [
      ...gambar.map((g) => ({
        inline_data: { mime_type: g.mimeType, data: g.base64 },
      })),
      { text: prompt },
    ];
    const res = await fetchFn(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        contents: [{ role: 'user', parts }],
        generationConfig: {
          temperature: 0,
          responseMimeType: 'application/json',
          responseSchema: skema,
        },
      }),
    });
    if (!res.ok) {
      throw new Error(`Gemini HTTP ${res.status}: ${await res.text()}`);
    }
    const data = (await res.json()) as {
      candidates?: Array<{ content?: { parts?: Array<{ text?: string }> } }>;
      usageMetadata?: { promptTokenCount?: number; candidatesTokenCount?: number };
    };
    const teks = data.candidates?.[0]?.content?.parts?.[0]?.text ?? '';
    rawJson = bersihkanJsonTeks(teks);
    tokenMasuk = data.usageMetadata?.promptTokenCount ?? 0;
    tokenKeluar = data.usageMetadata?.candidatesTokenCount ?? 0;
  } else if (opsi.penyedia === 'anthropic') {
    const content = [
      ...gambar.map((g) => ({
        type: 'image',
        source: { type: 'base64', media_type: g.mimeType, data: g.base64 },
      })),
      { type: 'text', text: `${prompt}\n\nSkema JSON:\n${JSON.stringify(skema)}` },
    ];
    const res = await fetchFn('https://api.anthropic.com/v1/messages', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'x-api-key': opsi.apiKey.trim(),
        'anthropic-version': '2023-06-01',
      },
      body: JSON.stringify({
        model,
        max_tokens: 4096,
        temperature: 0,
        messages: [{ role: 'user', content }],
      }),
    });
    if (!res.ok) {
      throw new Error(`Anthropic HTTP ${res.status}: ${await res.text()}`);
    }
    const data = (await res.json()) as {
      content?: Array<{ type?: string; text?: string }>;
      usage?: { input_tokens?: number; output_tokens?: number };
    };
    const teks = data.content?.find((c) => c.type === 'text')?.text ?? '';
    rawJson = bersihkanJsonTeks(teks);
    tokenMasuk = data.usage?.input_tokens ?? 0;
    tokenKeluar = data.usage?.output_tokens ?? 0;
  } else {
    const content = [
      ...gambar.map((g) => ({
        type: 'image_url',
        image_url: { url: `data:${g.mimeType};base64,${g.base64}` },
      })),
      { type: 'text', text: prompt },
    ];
    const res = await fetchFn('https://api.openai.com/v1/chat/completions', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${opsi.apiKey.trim()}`,
      },
      body: JSON.stringify({
        model,
        temperature: 0,
        response_format: {
          type: 'json_schema',
          json_schema: { name: 'halaman_ocr', schema: skema, strict: false },
        },
        messages: [{ role: 'user', content }],
      }),
    });
    if (!res.ok) {
      throw new Error(`OpenAI HTTP ${res.status}: ${await res.text()}`);
    }
    const data = (await res.json()) as {
      choices?: Array<{ message?: { content?: string } }>;
      usage?: { prompt_tokens?: number; completion_tokens?: number };
    };
    const teks = data.choices?.[0]?.message?.content ?? '';
    rawJson = bersihkanJsonTeks(teks);
    tokenMasuk = data.usage?.prompt_tokens ?? 0;
    tokenKeluar = data.usage?.completion_tokens ?? 0;
  }

  const halaman = normalisasiHalaman(rawJson);
  halaman.meta = {
    model,
    penyedia: opsi.penyedia,
    token_masuk: tokenMasuk,
    token_keluar: tokenKeluar,
  };
  return halaman;
}

export interface OpsiBacaServer {
  serverUrl: string;
  token?: string;
  model?: string;
  namaBerkas?: string;
  kategori?: Kategori;
  profil?: Profil;
  sisi?: Sisi;
  penandaMatan?: PenandaMatan;
  konteks?: string;
  tandaiSalahCetak?: boolean;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
}

export interface StatusKesehatanServer {
  status: string;
  versi?: string;
  backend_pdf?: string;
  autentikasi?: boolean;
  model_bawaan?: string;
  penyedia_bawaan?: string;
}

export function normalisasiUrlServer(url: string): string {
  const bersih = url.trim().replace(/\/+$/, '');
  if (!bersih) return '';
  if (/^https?:\/\//i.test(bersih)) return bersih;
  return `http://${bersih}`;
}

function pesanGalatServer(baseUrl: string, err: unknown): Error {
  if (err instanceof Error && err.name === 'AbortError') {
    return new Error(
      `Waktu tunggu ke server (${baseUrl}) habis. Pastikan Mac masih menyala, Wi-Fi stabil, atau coba lagi.`,
    );
  }
  const msg = err instanceof Error ? err.message : String(err);
  if (
    err instanceof TypeError ||
    /failed to fetch|network|load failed|econnrefused|err_connection|fetch/i.test(msg)
  ) {
    return new Error(
      `Tidak dapat terhubung ke server ocr-arab (${baseUrl}). Pastikan Mac menyala dan menjalankan "ocr-arab layani --host 0.0.0.0", HP dan Mac berada di Wi-Fi yang sama, serta alamat IP/port sudah benar.`,
    );
  }
  return err instanceof Error ? err : new Error(msg);
}

async function ekstrakGalatHttpServer(res: Response, baseUrl: string): Promise<Error> {
  if (res.status === 401) {
    return new Error(
      `Token server ditolak oleh ${baseUrl} (401). Periksa Token Server di Setelan agar cocok dengan OCR_ARAB_TOKEN di Mac.`,
    );
  }
  const teks = await res.text();
  try {
    const parsed = JSON.parse(teks) as { error?: string };
    if (parsed.error) {
      return new Error(`Server (${res.status}): ${parsed.error}`);
    }
  } catch {
    // abaikan jika bukan JSON
  }
  return new Error(`Server ${baseUrl} mengembalikan HTTP ${res.status}: ${teks || 'tanpa pesan'}`);
}

export async function cekKesehatanServer(
  serverUrl: string,
  opsi?: { token?: string; fetchImpl?: typeof fetch; timeoutMs?: number },
): Promise<StatusKesehatanServer> {
  const baseUrl = normalisasiUrlServer(serverUrl);
  if (!baseUrl) {
    throw new Error('URL server belum diisi.');
  }
  const fetchFn = opsi?.fetchImpl ?? fetch;
  const headers: Record<string, string> = {};
  if (opsi?.token?.trim()) {
    headers.Authorization = `Bearer ${opsi.token.trim()}`;
  }
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), opsi?.timeoutMs ?? 8000);
  try {
    const res = await fetchFn(`${baseUrl}/kesehatan`, {
      method: 'GET',
      headers,
      signal: ctrl.signal,
    });
    if (!res.ok) {
      throw await ekstrakGalatHttpServer(res, baseUrl);
    }
    return (await res.json()) as StatusKesehatanServer;
  } catch (err) {
    throw pesanGalatServer(baseUrl, err);
  } finally {
    clearTimeout(timer);
  }
}

export async function bacaHalamanDenganServer(
  gambar: CitraMasukan,
  opsi: OpsiBacaServer,
): Promise<HalamanV2[]> {
  const baseUrl = normalisasiUrlServer(opsi.serverUrl);
  if (!baseUrl) {
    throw new Error('URL server belum diisi di Setelan.');
  }
  const fetchFn = opsi.fetchImpl ?? fetch;
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  };
  if (opsi.token?.trim()) {
    headers.Authorization = `Bearer ${opsi.token.trim()}`;
  }
  const payload: Record<string, unknown> = {
    nama_berkas: opsi.namaBerkas || 'halaman.png',
    berkas_base64: gambar.base64,
    kategori: opsi.kategori ?? 'umum',
    profil: opsi.profil ?? 'arab',
    sisi: opsi.sisi ?? 'otomatis',
    penanda_matan: opsi.penandaMatan ?? 'otomatis',
    kitab: opsi.konteks ?? '',
    tandai_salah_cetak: Boolean(opsi.tandaiSalahCetak),
  };
  if (opsi.model?.trim()) {
    payload.model = opsi.model.trim();
  }

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), opsi.timeoutMs ?? 300_000);
  try {
    const res = await fetchFn(`${baseUrl}/baca`, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload),
      signal: ctrl.signal,
    });
    if (!res.ok) {
      throw await ekstrakGalatHttpServer(res, baseUrl);
    }
    const data = (await res.json()) as { halaman?: Record<string, unknown>[] };
    const daftar = Array.isArray(data.halaman) ? data.halaman : [];
    return daftar.map((item) => normalisasiHalaman(item));
  } catch (err) {
    throw pesanGalatServer(baseUrl, err);
  } finally {
    clearTimeout(timer);
  }
}
