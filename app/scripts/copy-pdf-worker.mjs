import { copyFileSync, existsSync, mkdirSync } from 'node:fs';
import { resolve } from 'node:path';

const src = resolve(process.cwd(), 'node_modules/pdfjs-dist/build/pdf.worker.min.mjs');
const destDir = resolve(process.cwd(), 'public');
const dest = resolve(destDir, 'pdf.worker.min.mjs');

if (existsSync(src)) {
  mkdirSync(destDir, { recursive: true });
  copyFileSync(src, dest);
  console.log(`PDF worker disalin: ${dest}`);
}
