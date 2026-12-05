import * as pdfjsLib from 'pdfjs-dist';

pdfjsLib.GlobalWorkerOptions.workerSrc = './pdf.worker.min.mjs';

export interface HalamanGambar {
  id: string;
  label: string;
  dataUrl: string;
}

export function uraiRentangHalaman(teks: string, totalHalaman: number): number[] {
  const bersih = teks.trim();
  if (!bersih) {
    return Array.from({ length: totalHalaman }, (_, i) => i + 1);
  }
  const pilih = new Set<number>();
  for (const bagian of bersih.split(',')) {
    const part = bagian.trim();
    if (!part) continue;
    if (part.includes('-')) {
      const [aStr, bStr] = part.split('-', 2);
      const a = Math.max(1, parseInt(aStr, 10) || 1);
      const b = Math.min(totalHalaman, parseInt(bStr, 10) || a);
      for (let i = a; i <= b; i++) pilih.add(i);
    } else {
      const n = parseInt(part, 10);
      if (n >= 1 && n <= totalHalaman) pilih.add(n);
    }
  }
  return Array.from(pilih).sort((x, y) => x - y);
}

export async function fileKeDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error ?? new Error('Gagal membaca berkas.'));
    reader.readAsDataURL(file);
  });
}

async function muatImage(dataUrl: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('Gagal memuat gambar.'));
    img.src = dataUrl;
  });
}

/**
 * Membelah gambar 2-up spread menjadi dua halaman RTL: kanan dulu, lalu kiri.
 */
export async function belahGambarGanda(dataUrl: string): Promise<[string, string]> {
  const img = await muatImage(dataUrl);
  const w = img.naturalWidth;
  const h = img.naturalHeight;
  const tengah = Math.floor(w / 2);

  const buatPotongan = (sx: number, sw: number): string => {
    const canvas = document.createElement('canvas');
    canvas.width = sw;
    canvas.height = h;
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Canvas 2D tidak tersedia.');
    ctx.drawImage(img, sx, 0, sw, h, 0, 0, sw, h);
    return canvas.toDataURL('image/jpeg', 0.92);
  };

  const kanan = buatPotongan(tengah, w - tengah);
  const kiri = buatPotongan(0, tengah);
  return [kanan, kiri];
}

export async function renderPdfKeGambar(
  buffer: ArrayBuffer,
  rentang: string,
  skala = 2.0,
): Promise<HalamanGambar[]> {
  const doc = await pdfjsLib.getDocument({ data: buffer }).promise;
  const daftarHalaman = uraiRentangHalaman(rentang, doc.numPages);
  const hasil: HalamanGambar[] = [];

  for (const num of daftarHalaman) {
    const page = await doc.getPage(num);
    const viewport = page.getViewport({ scale: skala });
    const canvas = document.createElement('canvas');
    canvas.width = Math.ceil(viewport.width);
    canvas.height = Math.ceil(viewport.height);
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Canvas 2D tidak tersedia untuk PDF.');
    await page.render({ canvasContext: ctx, viewport, canvas }).promise;
    hasil.push({
      id: `pdf-${num}-${Date.now()}`,
      label: `PDF hal. ${num}`,
      dataUrl: canvas.toDataURL('image/jpeg', 0.9),
    });
  }
  return hasil;
}
