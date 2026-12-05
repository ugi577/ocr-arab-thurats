import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Camera,
  Download,
  FileText,
  ImagePlus,
  Play,
  Settings,
  Trash2,
} from 'lucide-react';
import { eksporDanBagikanBerkas } from './lib/bagikan';
import {
  belahGambarGanda,
  fileKeDataUrl,
  renderPdfKeGambar,
  type HalamanGambar,
} from './lib/citra';
import {
  halamanKeDocxBytes,
  halamanKeMarkdown,
  halamanKeTeks,
} from './lib/ekspor';
import {
  KONTRAK,
  type Kategori,
  type Keluaran,
  type PenandaMatan,
  type PenyediaModel,
  type Profil,
  type Sisi,
} from './lib/kontrak';
import {
  bacaHalamanDenganModel,
  bacaHalamanDenganServer,
  cekKesehatanServer,
  MODEL_BAWAAN,
  normalisasiUrlServer,
  pecahDataUrl,
} from './lib/model';
import {
  ekstrakRagu,
  pisahMatanInline,
  teksTepi,
  type HalamanV2,
} from './lib/normalisasi';
import {
  KONFIG_BAWAAN,
  muatKonfigurasi,
  simpanKonfigurasi,
  type KonfigurasiAplikasi,
} from './lib/penyimpanan';

type Tab = 'pindai' | 'hasil' | 'setelan';

function RenderTeksRagu({ teks }: { teks: string }) {
  const bagian = teks.split(/(⟦[^⟧]*⟧)/g);
  return (
    <>
      {bagian.map((b, i) =>
        b.startsWith('⟦') && b.endsWith('⟧') ? (
          <mark key={i} className="ragu-mark">
            {b}
          </mark>
        ) : (
          <span key={i}>{b}</span>
        ),
      )}
    </>
  );
}

function RenderInline({
  teks,
  penanda,
  kategori,
  lapisan,
}: {
  teks: string;
  penanda: PenandaMatan;
  kategori: Kategori;
  lapisan?: 'matan' | 'syarah' | 'hasyiah';
}) {
  const segmen = pisahMatanInline(teks, penanda, kategori, lapisan);
  return (
    <>
      {segmen.map((s, i) =>
        s.jenis === 'matan' ? (
          <span key={i} className="matan-inline">
            <RenderTeksRagu teks={s.teks} />
          </span>
        ) : (
          <RenderTeksRagu key={i} teks={s.teks} />
        ),
      )}
    </>
  );
}

export default function App() {
  const [tab, setTab] = useState<Tab>('pindai');
  const [konfig, setKonfig] = useState<KonfigurasiAplikasi>(KONFIG_BAWAAN);
  const [halamanGambar, setHalamanGambar] = useState<HalamanGambar[]>([]);
  const [rentangPdf, setRentangPdf] = useState('');
  const [hasil, setHasil] = useState<HalamanV2[]>([]);
  const [sedangProses, setSedangProses] = useState(false);
  const [status, setStatus] = useState('');
  const [galat, setGalat] = useState('');
  const [sedangUjiServer, setSedangUjiServer] = useState(false);
  const [statusServer, setStatusServer] = useState<{ ok: boolean; pesan: string } | null>(null);

  const modeServer = Boolean(konfig.serverUrl.trim());
  const urlServerRapi = normalisasiUrlServer(konfig.serverUrl);

  useEffect(() => {
    void muatKonfigurasi().then(setKonfig);
  }, []);

  const perbaruiKonfig = (patch: Partial<KonfigurasiAplikasi>) => {
    setKonfig((prev) => {
      const next = { ...prev, ...patch };
      void simpanKonfigurasi(next);
      return next;
    });
  };

  const tambahGambarFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setGalat('');
    const baru: HalamanGambar[] = [];
    for (const file of Array.from(files)) {
      if (file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')) {
        setStatus(`Merender PDF ${file.name}…`);
        const buf = await file.arrayBuffer();
        const halPdf = await renderPdfKeGambar(buf, rentangPdf);
        baru.push(...halPdf);
      } else {
        const dataUrl = await fileKeDataUrl(file);
        baru.push({
          id: `${file.name}-${Date.now()}-${Math.random()}`,
          label: file.name,
          dataUrl,
        });
      }
    }
    setHalamanGambar((prev) => [...prev, ...baru]);
    setStatus('');
  };

  const ujiKoneksiServer = async () => {
    setSedangUjiServer(true);
    setStatusServer(null);
    try {
      const info = await cekKesehatanServer(konfig.serverUrl, { token: konfig.serverToken });
      const infoModel = info.model_bawaan ? ` · model bawaan: ${info.model_bawaan}` : '';
      setStatusServer({
        ok: true,
        pesan: `Terhubung ke ocr-arab v${info.versi ?? '?'}${infoModel}`,
      });
    } catch (err) {
      setStatusServer({
        ok: false,
        pesan: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setSedangUjiServer(false);
    }
  };

  const jalankanOcr = async () => {
    if (halamanGambar.length === 0) return;
    const apiKey = konfig.apiKeys[konfig.penyedia];
    if (!modeServer && !apiKey.trim()) {
      setGalat(
        `Isi URL server (Mode server) atau kunci API ${konfig.penyedia} terlebih dahulu di tab Setelan.`,
      );
      setTab('setelan');
      return;
    }
    setGalat('');
    setSedangProses(true);
    const daftarHasil: HalamanV2[] = [];

    try {
      const antrean: HalamanGambar[] = [];
      for (const item of halamanGambar) {
        if (konfig.sisi === 'ganda') {
          setStatus(`Membelah halaman ganda ${item.label} (kanan → kiri)…`);
          const [kanan, kiri] = await belahGambarGanda(item.dataUrl);
          antrean.push({ id: `${item.id}-R`, label: `${item.label} (kanan)`, dataUrl: kanan });
          antrean.push({ id: `${item.id}-L`, label: `${item.label} (kiri)`, dataUrl: kiri });
        } else {
          antrean.push(item);
        }
      }

      for (let i = 0; i < antrean.length; i++) {
        const item = antrean[i];
        setStatus(
          modeServer
            ? `Mengirim ke server (${i + 1}/${antrean.length}): ${item.label}…`
            : `Membaca ${i + 1}/${antrean.length}: ${item.label}…`,
        );
        const { mimeType, base64 } = pecahDataUrl(item.dataUrl);
        if (modeServer) {
          const halamanDariServer = await bacaHalamanDenganServer(
            { dataUrl: item.dataUrl, mimeType, base64 },
            {
              serverUrl: konfig.serverUrl,
              token: konfig.serverToken,
              model: konfig.serverModel,
              namaBerkas: item.label || `halaman-${i + 1}.png`,
              kategori: konfig.kategori,
              profil: konfig.profil,
              sisi: konfig.sisi === 'ganda' ? 'otomatis' : konfig.sisi,
              penandaMatan: konfig.penandaMatan,
              konteks: konfig.konteks,
              tandaiSalahCetak: konfig.tandaiSalahCetak,
            },
          );
          daftarHasil.push(...halamanDariServer);
        } else {
          const h = await bacaHalamanDenganModel(
            [{ dataUrl: item.dataUrl, mimeType, base64 }],
            {
              penyedia: konfig.penyedia,
              model: konfig.model,
              apiKey,
              kategori: konfig.kategori,
              profil: konfig.profil,
              konteks: konfig.konteks,
              tandaiSalahCetak: konfig.tandaiSalahCetak,
            },
          );
          daftarHasil.push(h);
        }
      }

      setHasil(daftarHasil);
      setStatus(`Selesai membaca ${daftarHasil.length} halaman.`);
      setTab('hasil');
    } catch (err) {
      setGalat(err instanceof Error ? err.message : String(err));
    } finally {
      setSedangProses(false);
    }
  };

  const ekspor = async (format: Keluaran) => {
    if (hasil.length === 0) return;
    if (format === 'txt') {
      await eksporDanBagikanBerkas('hasil-ocr.txt', halamanKeTeks(hasil), 'text/plain;charset=utf-8');
    } else if (format === 'md') {
      await eksporDanBagikanBerkas(
        'hasil-ocr.md',
        halamanKeMarkdown(hasil, {
          kategori: konfig.kategori,
          penandaMatan: konfig.penandaMatan,
        }),
        'text/markdown;charset=utf-8',
      );
    } else {
      const bytes = await halamanKeDocxBytes(hasil, {
        kategori: konfig.kategori,
        penandaMatan: konfig.penandaMatan,
      });
      await eksporDanBagikanBerkas(
        'hasil-ocr.docx',
        bytes,
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      );
    }
  };

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1>OCR Arab</h1>
          <small>
            Kontrak v{KONTRAK.versi_kontrak} · Skema v{KONTRAK.versi_skema}
          </small>
        </div>
        <small>{modeServer ? 'MODE SERVER' : `${konfig.penyedia.toUpperCase()} (API)`}</small>
      </header>

      <main className="main-content">
        {tab === 'pindai' && (
          <>
            <div className="privacy-banner" role="note">
              <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>Peringatan Privasi:</strong>{' '}
                {modeServer ? (
                  <>
                    Gambar halaman dikirim lewat Wi-Fi ke server <code>ocr-arab layani</code> di{' '}
                    <code>{urlServerRapi}</code> yang meneruskannya ke model pilihan server. Jangan
                    gunakan untuk dokumen yang memuat data pribadi/sensitif.
                  </>
                ) : (
                  <>
                    Gambar halaman dikirim langsung ke layanan model AI pilihan Anda menggunakan
                    kunci API Anda sendiri. Jangan gunakan untuk dokumen yang memuat data
                    pribadi/sensitif.
                  </>
                )}
              </div>
            </div>

            <section className="card">
              <div className="field" style={{ marginBottom: 10 }}>
                <label htmlFor="rentang-pdf">Rentang halaman PDF (opsional, mis. 1-3,5)</label>
                <input
                  id="rentang-pdf"
                  value={rentangPdf}
                  onChange={(e) => setRentangPdf(e.target.value)}
                  placeholder="Kosong = semua halaman"
                />
              </div>

              <div className="btn-row">
                <label className="btn">
                  <Camera size={16} /> Kamera
                  <input
                    type="file"
                    accept="image/*"
                    capture="environment"
                    hidden
                    onChange={(e) => void tambahGambarFiles(e.target.files)}
                  />
                </label>
                <label className="btn">
                  <ImagePlus size={16} /> Galeri / PDF
                  <input
                    type="file"
                    accept="image/*,application/pdf"
                    multiple
                    hidden
                    onChange={(e) => void tambahGambarFiles(e.target.files)}
                  />
                </label>
                {halamanGambar.length > 0 && (
                  <button
                    type="button"
                    className="btn"
                    onClick={() => setHalamanGambar([])}
                    disabled={sedangProses}
                  >
                    <Trash2 size={16} /> Bersihkan
                  </button>
                )}
              </div>

              {halamanGambar.length > 0 && (
                <div className="thumb-grid">
                  {halamanGambar.map((g, idx) => (
                    <div key={g.id} className="thumb-item">
                      <img src={g.dataUrl} alt={g.label} />
                      <div className="thumb-label">
                        <span>
                          #{idx + 1} {g.label}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="card">
              <div className="btn-row" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ fontSize: 13, color: 'var(--muted)' }}>
                  <div>
                    Mode:{' '}
                    <strong>
                      {modeServer
                        ? `Server Mac (${urlServerRapi})`
                        : `Kunci API (${konfig.penyedia})`}
                    </strong>
                  </div>
                  <div>
                    Kategori: <strong>{konfig.kategori}</strong> · Profil:{' '}
                    <strong>{konfig.profil}</strong> · Sisi: <strong>{konfig.sisi}</strong>
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={sedangProses || halamanGambar.length === 0}
                  onClick={() => void jalankanOcr()}
                >
                  <Play size={16} /> {sedangProses ? 'Memproses…' : 'Mulai OCR'}
                </button>
              </div>
              {status && <p style={{ margin: '8px 0 0', fontSize: 13 }}>{status}</p>}
              {galat && (
                <p style={{ margin: '8px 0 0', fontSize: 13, color: '#b91c1c' }}>{galat}</p>
              )}
            </section>
          </>
        )}

        {tab === 'hasil' && (
          <>
            <section className="card">
              <div className="btn-row">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={hasil.length === 0}
                  onClick={() => void ekspor(konfig.keluaran)}
                >
                  <Download size={16} /> Ekspor .{konfig.keluaran}
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={hasil.length === 0}
                  onClick={() => void ekspor('txt')}
                >
                  .txt
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={hasil.length === 0}
                  onClick={() => void ekspor('md')}
                >
                  .md
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={hasil.length === 0}
                  onClick={() => void ekspor('docx')}
                >
                  .docx
                </button>
              </div>
            </section>

            {hasil.length === 0 ? (
              <section className="card" style={{ color: 'var(--muted)', fontSize: 14 }}>
                Belum ada hasil OCR. Tambahkan gambar di tab Pindai lalu jalankan OCR.
              </section>
            ) : (
              hasil.map((h, idx) => {
                const ragu = ekstrakRagu(h);
                const salahCetak = h.dugaan_salah_cetak ?? [];
                return (
                  <section key={idx} className="card">
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        marginBottom: 8,
                        fontSize: 12,
                        color: 'var(--muted)',
                      }}
                    >
                      <span>Halaman {h.halaman || idx + 1}</span>
                      <span>{h.kepala}</span>
                    </div>

                    <div className="rtl-page" dir="rtl">
                      {h.blok.map((b, bIdx) => {
                        const cls =
                          b.lapisan === 'matan'
                            ? 'blok-matan'
                            : b.lapisan === 'hasyiah'
                              ? 'blok-hasyiah'
                              : 'blok-syarah';
                        if (b.jenis === 'pemisah') return <hr key={bIdx} />;
                        if (b.jenis === 'syair') {
                          return (
                            <p key={bIdx} className={cls}>
                              {b.shadr} *** {b.ajuz}
                            </p>
                          );
                        }
                        if (b.jenis === 'tabel') {
                          return (
                            <div key={bIdx}>
                              {b.baris_tabel.map((row, rIdx) => (
                                <div key={rIdx}>{row.join(' | ')}</div>
                              ))}
                            </div>
                          );
                        }
                        return (
                          <p key={bIdx} className={cls}>
                            {b.lapisan && <span className="lapisan-badge">{b.lapisan}</span>}
                            <RenderInline
                              teks={b.teks}
                              penanda={konfig.penandaMatan}
                              kategori={konfig.kategori}
                              lapisan={b.lapisan}
                            />
                          </p>
                        );
                      })}

                      {h.tepi.length > 0 && (
                        <div className="blok-hasyiah">
                          <strong>حاشية جانبية:</strong>
                          {h.tepi.map((t, tIdx) => (
                            <div key={tIdx}>
                              <RenderInline
                                teks={teksTepi(t)}
                                penanda={konfig.penandaMatan}
                                kategori={konfig.kategori}
                              />
                            </div>
                          ))}
                        </div>
                      )}

                      {h.hamisy.length > 0 && (
                        <div className="blok-hasyiah">
                          <strong>الهامش:</strong>
                          {h.hamisy.map((hm, hmIdx) => (
                            <div key={hmIdx}>
                              <RenderTeksRagu teks={hm} />
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {(ragu.length > 0 || salahCetak.length > 0) && (
                      <div
                        style={{
                          marginTop: 12,
                          paddingTop: 10,
                          borderTop: '1px solid var(--border)',
                          fontSize: 13,
                        }}
                      >
                        {ragu.length > 0 && (
                          <div>
                            <strong>Kata ragu (⟦…⟧):</strong> {ragu.join(' · ')}
                          </div>
                        )}
                        {salahCetak.length > 0 && (
                          <div style={{ marginTop: 6 }}>
                            <strong>Dugaan salah cetak (hanya laporan):</strong>
                            <ul style={{ margin: '4px 0 0 18px', padding: 0 }}>
                              {salahCetak.map((sc, sIdx) => (
                                <li key={sIdx}>
                                  tertulis «{sc.tertulis}» → mungkin «{sc.usulan}» ({sc.alasan})
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>
                    )}
                  </section>
                );
              })
            )}
          </>
        )}

        {tab === 'setelan' && (
          <>
            <section className="card">
              <h2 style={{ marginTop: 0, fontSize: 16 }}>Setelan OCR</h2>
              <div className="field-grid">
                <div className="field">
                  <label htmlFor="keluaran">Jenis Keluaran Bawaan</label>
                  <select
                    id="keluaran"
                    value={konfig.keluaran}
                    onChange={(e) => perbaruiKonfig({ keluaran: e.target.value as Keluaran })}
                  >
                    <option value="docx">Word (.docx)</option>
                    <option value="md">Markdown (.md)</option>
                    <option value="txt">Teks (.txt)</option>
                  </select>
                </div>

                <div className="field">
                  <label htmlFor="kategori">Kategori Kitab</label>
                  <select
                    id="kategori"
                    value={konfig.kategori}
                    onChange={(e) => perbaruiKonfig({ kategori: e.target.value as Kategori })}
                  >
                    {KONTRAK.kategori_sah.map((k) => (
                      <option key={k} value={k}>
                        {k}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="field">
                  <label htmlFor="profil">Profil Bahasa/Tulisan</label>
                  <select
                    id="profil"
                    value={konfig.profil}
                    onChange={(e) => perbaruiKonfig({ profil: e.target.value as Profil })}
                  >
                    {KONTRAK.profil_sah.map((p) => (
                      <option key={p} value={p}>
                        {p}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="field">
                  <label htmlFor="sisi">Sisi Halaman</label>
                  <select
                    id="sisi"
                    value={konfig.sisi}
                    onChange={(e) => perbaruiKonfig({ sisi: e.target.value as Sisi })}
                  >
                    <option value="otomatis">otomatis</option>
                    <option value="kanan">kanan</option>
                    <option value="kiri">kiri</option>
                    <option value="ganda">ganda (belah kanan→kiri)</option>
                  </select>
                </div>

                <div className="field">
                  <label htmlFor="penanda-matan">Penanda Matan Inline</label>
                  <select
                    id="penanda-matan"
                    value={konfig.penandaMatan}
                    onChange={(e) =>
                      perbaruiKonfig({ penandaMatan: e.target.value as PenandaMatan })
                    }
                  >
                    {KONTRAK.penanda_matan_sah.map((pm) => (
                      <option key={pm} value={pm}>
                        {pm}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="field">
                  <label htmlFor="konteks">Konteks / Nama Kitab (opsional)</label>
                  <input
                    id="konteks"
                    value={konfig.konteks}
                    onChange={(e) => perbaruiKonfig({ konteks: e.target.value })}
                    placeholder="mis. Shahih al-Bukhari"
                  />
                </div>
              </div>

              <label
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                  marginTop: 12,
                  fontSize: 14,
                }}
              >
                <input
                  type="checkbox"
                  checked={konfig.tandaiSalahCetak}
                  onChange={(e) => perbaruiKonfig({ tandaiSalahCetak: e.target.checked })}
                />
                Tandai dugaan salah cetak (hanya melapor, tidak mengubah teks)
              </label>
            </section>

            <section className="card">
              <h2 style={{ marginTop: 0, fontSize: 16 }}>
                Mode Server ke Mac (Wi-Fi — Tanpa Kunci API di HP)
              </h2>
              <p style={{ margin: '0 0 10px', fontSize: 13, color: 'var(--muted)' }}>
                {modeServer
                  ? `Aktif: aplikasi mengirim gambar ke ${urlServerRapi}. Kunci API di bawah bersifat opsional.`
                  : 'Kosongkan URL server jika ingin memakai mode kunci API sendiri di HP.'}
              </p>

              <div className="field">
                <label htmlFor="server-url">URL server</label>
                <input
                  id="server-url"
                  value={konfig.serverUrl}
                  onChange={(e) => {
                    setStatusServer(null);
                    perbaruiKonfig({ serverUrl: e.target.value });
                  }}
                  placeholder="http://192.168.1.10:8765 (kosong = mode kunci API)"
                />
              </div>

              <div className="field-grid" style={{ marginTop: 10 }}>
                <div className="field">
                  <label htmlFor="server-model">Model server (opsional)</label>
                  <select
                    id="server-model"
                    value={konfig.serverModel}
                    onChange={(e) => perbaruiKonfig({ serverModel: e.target.value })}
                  >
                    <option value="">Bawaan server (--model di Mac)</option>
                    <option value="langganan:claude">langganan:claude (Claude Code)</option>
                    <option value="langganan:agy">langganan:agy (Antigravity)</option>
                  </select>
                </div>

                <div className="field">
                  <label htmlFor="server-token">Token server</label>
                  <input
                    id="server-token"
                    type="password"
                    value={konfig.serverToken}
                    onChange={(e) => perbaruiKonfig({ serverToken: e.target.value })}
                    placeholder="Token dari server Mac (wajib untuk LAN)"
                  />
                </div>
              </div>

              <div className="btn-row" style={{ marginTop: 10, alignItems: 'center' }}>
                <button
                  type="button"
                  className="btn"
                  disabled={!modeServer || sedangUjiServer}
                  onClick={() => void ujiKoneksiServer()}
                >
                  {sedangUjiServer ? 'Menguji…' : 'Uji sambungan'}
                </button>
              </div>
              {statusServer && (
                <p
                  style={{
                    margin: '8px 0 0',
                    fontSize: 13,
                    color: statusServer.ok ? '#15803d' : '#b91c1c',
                  }}
                >
                  {statusServer.pesan}
                </p>
              )}

              <details style={{ marginTop: 12, fontSize: 13, color: 'var(--muted)' }}>
                <summary style={{ cursor: 'pointer', fontWeight: 600, color: 'var(--text)' }}>
                  Petunjuk Sambung Lewat Wi-Fi (Mac → HP)
                </summary>
                <ol style={{ margin: '8px 0 0 18px', padding: 0, lineHeight: 1.55 }}>
                  <li>
                    Di Mac, jalankan server dengan token dan backend langganan:{' '}
                    <code>
                      ocr-arab layani --host 0.0.0.0 --token &lt;rahasia&gt; --model langganan:claude
                    </code>{' '}
                    (atau <code>langganan:agy</code>).
                  </li>
                  <li>
                    Server otomatis mencetak URL LAN (mis. <code>http://192.168.1.10:8765</code>).
                    Saat pertama kali dijalankan, setujui dialog <strong>firewall macOS</strong>{' '}
                    (pilih <em>Allow</em>) bila muncul.
                  </li>
                  <li>
                    Pastikan HP &amp; Mac di Wi-Fi rumah/pondok tepercaya yang sama, isi{' '}
                    <strong>URL server</strong> dan <strong>Token server</strong> di atas, lalu
                    tekan <strong>Uji sambungan</strong>. Kunci API di HP tidak perlu diisi.
                  </li>
                  <li>
                    <strong>Luar Wi-Fi (opsional):</strong> gunakan tunnel aman seperti Tailscale
                    atau Cloudflare Tunnel ke port <code>8765</code>.
                  </li>
                </ol>
              </details>
            </section>

            <section className="card">
              <h2 style={{ marginTop: 0, fontSize: 16 }}>
                Mode Kunci API Sendiri (Pilihan Lanjutan)
              </h2>
              {modeServer && (
                <p style={{ margin: '0 0 10px', fontSize: 13, color: 'var(--muted)' }}>
                  URL server sedang terisi — aplikasi memakai Mode Server. Bagian ini opsional dan
                  hanya dipakai jika URL server dikosongkan.
                </p>
              )}
              <div className="field-grid">
                <div className="field">
                  <label htmlFor="penyedia">Penyedia</label>
                  <select
                    id="penyedia"
                    value={konfig.penyedia}
                    onChange={(e) => {
                      const p = e.target.value as PenyediaModel;
                      perbaruiKonfig({ penyedia: p, model: MODEL_BAWAAN[p] });
                    }}
                  >
                    <option value="gemini">Google Gemini (bawaan)</option>
                    <option value="anthropic">Anthropic Claude (opsional)</option>
                    <option value="openai">OpenAI (opsional)</option>
                  </select>
                </div>

                <div className="field">
                  <label htmlFor="model">Nama Model</label>
                  <input
                    id="model"
                    value={konfig.model}
                    onChange={(e) => perbaruiKonfig({ model: e.target.value })}
                  />
                </div>
              </div>

              <div className="field" style={{ marginTop: 10 }}>
                <label htmlFor="api-key">
                  Kunci API {konfig.penyedia} (disimpan hanya di perangkat)
                </label>
                <input
                  id="api-key"
                  type="password"
                  value={konfig.apiKeys[konfig.penyedia]}
                  onChange={(e) =>
                    perbaruiKonfig({
                      apiKeys: { ...konfig.apiKeys, [konfig.penyedia]: e.target.value },
                    })
                  }
                  placeholder={`Tempel API key ${konfig.penyedia} Anda`}
                />
              </div>
            </section>
          </>
        )}
      </main>

      <nav className="bottom-nav" aria-label="Navigasi utama">
        <button
          type="button"
          className={`nav-btn ${tab === 'pindai' ? 'active' : ''}`}
          onClick={() => setTab('pindai')}
        >
          <Camera size={20} />
          <span>Pindai</span>
        </button>
        <button
          type="button"
          className={`nav-btn ${tab === 'hasil' ? 'active' : ''}`}
          onClick={() => setTab('hasil')}
        >
          <FileText size={20} />
          <span>Hasil ({hasil.length})</span>
        </button>
        <button
          type="button"
          className={`nav-btn ${tab === 'setelan' ? 'active' : ''}`}
          onClick={() => setTab('setelan')}
        >
          <Settings size={20} />
          <span>Setelan</span>
        </button>
      </nav>
    </div>
  );
}
