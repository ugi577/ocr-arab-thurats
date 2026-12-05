import { execFileSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { resolve } from 'node:path';

const target = resolve(process.cwd(), 'src/kontrak/kontrak.json');
const candidates = [
  process.env.OCR_ARAB_BIN,
  resolve(process.cwd(), '../.venv/bin/ocr-arab'), // CLI di repo induk (monorepo)
  'ocr-arab',
].filter(Boolean);

const bin = candidates.find((c) => c === 'ocr-arab' || existsSync(c));
if (!bin) {
  console.error('CLI ocr-arab tidak ditemukan. Set OCR_ARAB_BIN atau pasang ocr-arab.');
  process.exit(1);
}

execFileSync(bin, ['kontrak', '-o', target], { stdio: 'inherit' });
console.log(`Kontrak diperbarui: ${target}`);
