import { describe, expect, it } from 'vitest';
import { halamanKeDocxBytes, halamanKeMarkdown, halamanKeTeks } from '../ekspor';
import {
  ambilSkemaHalaman,
  bangunPromptDariKontrak,
  KONTRAK,
} from '../kontrak';
import {
  bacaHalamanDenganModel,
  bacaHalamanDenganServer,
  cekKesehatanServer,
  normalisasiUrlServer,
} from '../model';
import {
  ekstrakRagu,
  normalisasiHalaman,
  pisahMatanInline,
} from '../normalisasi';

describe('kontrak & prompt', () => {
  it('membangun prompt persis dari kontrak.json', () => {
    const prompt = bangunPromptDariKontrak({
      konteks: 'حاشية الصاوي',
      jumlahGambar: 2,
      profil: 'arab',
      kategori: 'matan_syarah_hasyiah',
      tandaiSalahCetak: true,
    });
    expect(prompt).toContain('Kitab: حاشية الصاوي.');
    expect(prompt).toContain('(2 gambar, urut atas→bawah)');
    expect(prompt).toContain(KONTRAK.aturan_arab);
    expect(prompt).toContain(KONTRAK.aturan_kategori.matan_syarah_hasyiah);
    expect(prompt).toContain(KONTRAK.aturan_salah_cetak);
  });

  it('mengambil skema sesuai kategori dan opsi salah cetak', () => {
    const umum = ambilSkemaHalaman('umum', false) as { properties: Record<string, unknown> };
    expect(umum.properties).not.toHaveProperty('dugaan_salah_cetak');
    const denganSalah = ambilSkemaHalaman('matan_syarah', true) as {
      properties: Record<string, unknown>;
    };
    expect(denganSalah.properties).toHaveProperty('dugaan_salah_cetak');
  });
});

describe('normalisasi & pemecah matan inline', () => {
  it('menormalisasi JSON v1 dan v2 berlapis serta mengekstrak kata ragu', () => {
    const h = normalisasiHalaman({
      halaman: '⟦١٢⟧',
      kepala: 'التفسير',
      blok: [
        { jenis: 'paragraf', rata: 'rata_kanan_kiri', teks: '﴿قُلْ هُوَ اللَّهُ أَحَدٌ﴾', lapisan: 'matan' },
        { jenis: 'paragraf', rata: 'rata_kanan_kiri', teks: 'قوله ⟦كذا⟧ في الأصل', lapisan: 'hasyiah' },
      ],
      hamisy: ['(١) انظر الهامش'],
      tepi: [{ teks: 'شرح جانبي', lapisan: 'syarah' }],
      dugaan_salah_cetak: [
        { tertulis: 'الأصل', usulan: 'الأصل', alasan: 'uji', lokasi: 'blok' },
      ],
    });
    expect(h.blok[0].lapisan).toBe('matan');
    expect(h.tepi[0]).toEqual({ teks: 'شرح جانبي', lapisan: 'syarah' });
    expect(ekstrakRagu(h)).toEqual(['⟦١٢⟧', '⟦كذا⟧']);
  });

  it('memecah matan inline tanpa mengubah karakter teks', () => {
    const teks = 'قال المصنف (قوله الحمد لله) في (١) ﴿بِسْمِ اللَّهِ﴾ (الصلاة واجبة)';
    const seg = pisahMatanInline(teks, 'kurung', 'matan_syarah_hasyiah', 'hasyiah');
    expect(seg.map((s) => s.teks).join('')).toBe(teks);
    const matan = seg.filter((s) => s.jenis === 'matan').map((s) => s.teks);
    expect(matan).toEqual(['﴿بِسْمِ اللَّهِ﴾', '(الصلاة واجبة)']);
  });
});

describe('ekspor & pembaca model tiruan', () => {
  it('membuat .txt, .md, dan .docx RTL valid', async () => {
    const halaman = normalisasiHalaman({
      halaman: '١',
      kepala: 'باب الطهارة',
      blok: [
        { jenis: 'judul', rata: 'tengah', teks: 'فصل في الوضوء', lapisan: 'matan' },
        { jenis: 'paragraf', rata: 'rata_kanan_kiri', teks: 'قال الله ﴿فَاغْسِلُوا وُجُوهَكُمْ﴾ ⟦كلمة⟧', lapisan: 'syarah' },
      ],
      hamisy: ['(١) فتح الباري'],
      tepi: [],
    });

    expect(halamanKeTeks([halaman])).toContain('[صفحة ١]');
    expect(halamanKeMarkdown([halaman])).toContain('**﴿فَاغْسِلُوا وُجُوهَكُمْ﴾**');
    const docxBytes = await halamanKeDocxBytes([halaman], { kategori: 'matan_syarah' });
    expect(docxBytes.byteLength).toBeGreaterThan(1000);
    expect(docxBytes[0]).toBe(0x50); // 'P'
    expect(docxBytes[1]).toBe(0x4b); // 'K'
  });

  it('memanggil penyedia model tiruan tanpa jaringan', async () => {
    let urlDipanggil = '';
    const mockFetch: typeof fetch = async (input) => {
      urlDipanggil = String(input);
      return new Response(
        JSON.stringify({
          candidates: [
            {
              content: {
                parts: [
                  {
                    text: JSON.stringify({
                      halaman: '٥',
                      kepala: '',
                      tata_letak: {
                        jenis: 'kitab',
                        kolom: 1,
                        posisi_nomor: 'atas_tengah',
                        ada_garis_hamisy: false,
                      },
                      blok: [
                        {
                          jenis: 'paragraf',
                          rata: 'rata_kanan_kiri',
                          teks: 'بسم الله الرحمن الرحيم',
                          shadr: '',
                          ajuz: '',
                          baris_tabel: [],
                        },
                      ],
                      hamisy: [],
                      tepi: [],
                    }),
                  },
                ],
              },
            },
          ],
          usageMetadata: { promptTokenCount: 10, candidatesTokenCount: 20 },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    };

    const hasil = await bacaHalamanDenganModel(
      [{ dataUrl: 'data:image/png;base64,AAAA', mimeType: 'image/png', base64: 'AAAA' }],
      { penyedia: 'gemini', apiKey: 'kunci-tiruan', fetchImpl: mockFetch },
    );

    expect(urlDipanggil).toContain('generativelanguage.googleapis.com');
    expect(hasil.halaman).toBe('٥');
    expect(hasil.blok[0].teks).toBe('بسم الله الرحمن الرحيم');
    expect(hasil.meta?.token_keluar).toBe(20);
  });

  it('memanggil mode server ocr-arab layani tanpa kunci API', async () => {
    expect(normalisasiUrlServer(' 192.168.1.10:8765/ ')).toBe('http://192.168.1.10:8765');

    let headerAuth = '';
    let bodyKirim = '';
    const mockFetch: typeof fetch = async (input, init) => {
      const url = String(input);
      headerAuth = ((init?.headers as Record<string, string>)?.Authorization) ?? '';
      if (url.endsWith('/kesehatan')) {
        return new Response(
          JSON.stringify({
            status: 'ok',
            versi: '0.1.0',
            model_bawaan: 'langganan:claude',
            penyedia_bawaan: 'langganan',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      bodyKirim = String(init?.body ?? '');
      return new Response(
        JSON.stringify({
          manifest: { jumlah_halaman: 1 },
          halaman: [
            {
              halaman: '٧',
              kepala: 'باب',
              tata_letak: {
                jenis: 'kitab',
                kolom: 1,
                posisi_nomor: 'atas_tengah',
                ada_garis_hamisy: false,
              },
              blok: [
                {
                  jenis: 'paragraf',
                  rata: 'rata_kanan_kiri',
                  teks: 'الحمد لله رب العالمين',
                  shadr: '',
                  ajuz: '',
                  baris_tabel: [],
                },
              ],
              hamisy: [],
              tepi: [],
              meta: { model: 'langganan:claude', penyedia: 'langganan' },
            },
          ],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    };

    const sehat = await cekKesehatanServer('192.168.1.10:8765', {
      token: 'tok-uji',
      fetchImpl: mockFetch,
    });
    expect(sehat.model_bawaan).toBe('langganan:claude');
    expect(headerAuth).toBe('Bearer tok-uji');

    const hasil = await bacaHalamanDenganServer(
      { dataUrl: 'data:image/png;base64,AAAA', mimeType: 'image/png', base64: 'AAAA' },
      {
        serverUrl: 'http://192.168.1.10:8765/',
        kategori: 'matan_syarah',
        profil: 'arab',
        fetchImpl: mockFetch,
      },
    );
    expect(hasil).toHaveLength(1);
    expect(hasil[0].halaman).toBe('٧');
    expect(hasil[0].blok[0].teks).toBe('الحمد لله رب العالمين');
    expect(JSON.parse(bodyKirim)).toMatchObject({
      nama_berkas: 'halaman.png',
      kategori: 'matan_syarah',
      profil: 'arab',
    });
  });

  it('menampilkan pesan galat bahasa Indonesia saat server tidak terjangkau', async () => {
    const mockGagal: typeof fetch = async () => {
      throw new TypeError('Failed to fetch');
    };
    await expect(
      cekKesehatanServer('http://192.168.1.99:8765', { fetchImpl: mockGagal }),
    ).rejects.toThrow(/Wi-Fi yang sama/);
  });
});
