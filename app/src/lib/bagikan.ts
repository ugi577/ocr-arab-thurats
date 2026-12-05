import { Capacitor } from '@capacitor/core';
import { Directory, Filesystem } from '@capacitor/filesystem';
import { Share } from '@capacitor/share';

function uint8ToBase64(bytes: Uint8Array): string {
  let bin = '';
  for (let i = 0; i < bytes.length; i++) {
    bin += String.fromCharCode(bytes[i]);
  }
  return btoa(bin);
}

export async function eksporDanBagikanBerkas(
  namaBerkas: string,
  isi: string | Uint8Array,
  mimeType: string,
): Promise<void> {
  const bytes = typeof isi === 'string' ? new TextEncoder().encode(isi) : isi;

  if (Capacitor.isNativePlatform()) {
    const res = await Filesystem.writeFile({
      path: namaBerkas,
      data: uint8ToBase64(bytes),
      directory: Directory.Cache,
    });
    await Share.share({
      title: namaBerkas,
      url: res.uri,
      dialogTitle: `Bagikan ${namaBerkas}`,
    });
    return;
  }

  const blob = new Blob([bytes.buffer as ArrayBuffer], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = namaBerkas;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
