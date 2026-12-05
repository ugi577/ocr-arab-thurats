# -*- coding: utf-8 -*-
"""Panggilan model vision → JSON terstruktur, lintas penyedia.

Satu-satunya berkas di paket ini yang menyentuh jaringan. Dirancang sebagai
adaptor provider yang tipis agar mudah dipakai CLI, agen AI mana pun, maupun
backend aplikasi lintas platform (iOS, Android, Desktop).

Penyedia dipilih dari nama model:
  gemini-…              Gemini Interactions API   (GEMINI_API_KEY)
  claude-…              Anthropic Messages API    (ANTHROPIC_API_KEY atau profil `ant auth login`)
  gpt-… / o3… / o4…     OpenAI Responses API      (OPENAI_API_KEY)
  langganan:claude[:M]  CLI Claude Code, memakai login langganan (tanpa API key). Dijaga hanya
                        memakai kuota langganan: env kunci API dibuang dari subproses, dan panggilan
                        ditolak bila `apiKeySource` ≠ none atau extra usage berbayar terpakai.
  langganan:agy[:M]     CLI Antigravity, memakai login langganan (tanpa API key)
  langganan:codex[:M]   CLI Codex, memakai login ChatGPT (paket gratis/langganan; OPENAI_API_KEY dibuang)
  langganan:opencode[:P/M]  CLI OpenCode, model gratis (bawaan `_OPENCODE_BAWAAN`); ditolak bila cost > 0
  tokenku[:M]           Gateway tokenku.ai.id (format Anthropic Messages lewat HTTP; `TOKENKU_BASE_URL` +
                        `TOKENKU_API_KEY`; bawaan `claude-sonnet-5-5` atau `TOKENKU_MODEL`). Panggilan
                        vision langsung, tanpa overhead agen — hemat untuk OCR lewat pool token tokenku.

Model cadangan `OCR_ARAB_MODEL_CADANGAN` (satu model atau daftar dipisah koma, dicoba berurutan) membaca
halaman yang gagal dibaca model utama, mis. saat batas langganan habis. Model yang batas/kuotanya habis
dilewati selama `LAMA_TUMBANG` detik. Halaman hasil cadangan tercatat di meta (`cadangan_dari`,
`alasan_cadangan`).

Kunci dibaca berurutan dari: lingkungan (env var) → `.env` (folder kerja ke atas
sampai akar git) → `~/.config/ocr-arab/env`.

PRIVASI: gambar dikirim ke layanan model. Jangan dipakai untuk berkas berisi
data pribadi/santri nyata (nama, NIK, wali, nomor HP, foto).
"""
import base64
import copy
import io
import json
import os
import random
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

KUNCI_GLOBAL = os.path.expanduser('~/.config/ocr-arab/env')
_NAMA_DIBACA = (
    'GEMINI_API_KEY', 'ANTHROPIC_API_KEY', 'OPENAI_API_KEY', 'OCR_ARAB_MODEL', 'OCR_ARAB_MODEL_CADANGAN',
    'OCR_ARAB_MUSHAF', 'TOKENKU_BASE_URL', 'TOKENKU_API_KEY', 'TOKENKU_MODEL',
)
RESOLUSI_SAH = ('low', 'medium', 'high', 'ultra_high')
THINKING_SAH = ('minimal', 'low', 'medium', 'high')
PENYEDIA_SAH = ('gemini', 'claude', 'openai', 'langganan', 'tokenku')
BATAS_KELUARAN_TOKENKU = 32000   # ceiling max_tokens; hanya token yang benar-benar dihasilkan yang ditagih

# Model Claude yang menerima fallback sisi server bila sebuah permintaan ditolak pengaman.
_CLAUDE_FALLBACK = ('claude-fable-5-1', 'claude-opus-5-5', 'claude-opus-5', 'claude-sonnet-5-5')
_EFFORT_CLAUDE = {'minimal': 'low', 'low': 'low', 'medium': 'medium', 'high': 'high'}
_EFFORT_OPENAI = {'minimal': 'minimal', 'low': 'low', 'medium': 'medium', 'high': 'high'}

# Bendera per CLI langganan. Claude Code tanpa bendera ini memuat semua MCP/plugin/skill
# pengguna: ±400 ribu token konteks per halaman (terukur 20 Nov 2026), dengannya ±5 ribu.
_CLI_LANGGANAN = {
    'claude': [
        '--tools', 'Read', '--allowedTools', 'Read',
        '--strict-mcp-config', '--disable-slash-commands', '--setting-sources', '',
        '--no-session-persistence',
        '--system-prompt', 'Anda penyalin naskah Arab yang teliti. Jawab hanya dengan JSON sesuai skema.',
    ],
    'agy': ['--disable-slash-commands'],
    'codex': [],        # argumen disusun `_kirim_codex`
    'opencode': [],     # argumen disusun `_kirim_opencode`
}
# Model OpenCode gratis yang lolos uji singkat baca gambar Arab (28 Nov 2026, 1 halaman gundul; belum
# diukur penuh). Model gratis lain menolak gambar atau mengarang teks (nemotron-3.5-super-vl-free).
_OPENCODE_BAWAAN = 'opencode/hy4-flash-free'
# OpenCode tanpa alat sama sekali: gambar dikirim sebagai lampiran, jadi model tak butuh shell, sunting,
# atau automation. Terlihat 28 Nov: tanpa ini model gratis menjalankan perintah shell yang diminta teks
# prompt, dan mencoba lewat automation saat shell ditolak. Berlaku hanya dengan `--standalone` (layanan
# latar OpenCode memakai konfigurasinya sendiri).
_ENV_TAMBAH = {
    'opencode': {
        'OPENCODE_CONFIG_CONTENT': json.dumps({'permission': {
            '*': 'deny', 'edit': 'deny', 'shell': 'deny', 'bash': 'deny', 'webfetch': 'deny', 'execute': 'deny'}}),
        'OPENCODE_DISABLE_PROJECT_CONFIG': '1',
        'OPENCODE_DISABLE_CLAUDE_CODE': '1',
        'OPENCODE_DISABLE_AUTOUPDATE': '1',
    },
}
_BATAS_WAKTU_PER_CLI = {'opencode': 300}     # model gratis kadang menggantung >10 menit (28 Nov)
# Izin baca sesempit mungkin: hanya berkas citra halaman ini. Antigravity tanpa izin eksplisit
# kadang menolak ReadFile di mode -p lalu menjawab kosong (terlihat 20 Nov 2026).
_IZIN_BACA = {
    'agy': lambda jalur: ['--settings', json.dumps({'permissions': {'allow': [f'read_file({p})' for p in jalur]}})],
}
# Env yang membuat CLI langganan menagih di luar kuota langganan (kunci API / akun cloud): dibuang dari subproses.
_ENV_BUKAN_LANGGANAN = {
    'claude': ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_VERTEX'),
    'codex': ('OPENAI_API_KEY', 'CODEX_API_KEY'),
    'opencode': ('ANTHROPIC_API_KEY', 'OPENAI_API_KEY', 'GEMINI_API_KEY', 'GOOGLE_GENERATIVE_AI_API_KEY',
                 'OPENROUTER_API_KEY'),
}
# Galat yang tak sembuh dengan mengulang: model itu dilewati selama `LAMA_TUMBANG` detik (server yang
# berjalan lama mencobanya lagi sesudahnya) dan halaman-halaman berikutnya langsung ke cadangan.
_KODE_TUMBANG = ('bukan_langganan', 'kredit', 'batas_langganan', 'tanpa_gambar')
LAMA_TUMBANG = 900
_TUMBANG = {}       # nama_model → (waktu monotonic, alasan)
BATAS_WAKTU_CLI = 900
BATAS_WAKTU_MODEL = 300     # detik per permintaan API Gemini (halaman padat + thinking butuh waktu)


class GalatModel(RuntimeError):
    """Galat penyedia dengan `code` (ala HTTP) agar logika ulang bisa membedakan yang fatal."""
    def __init__(self, pesan, code=None):
        super().__init__(pesan)
        self.code = code


def _calon_env():
    d = os.getcwd()
    while True:
        yield os.path.join(d, '.env')
        if os.path.exists(os.path.join(d, '.git')) or os.path.dirname(d) == d:
            break
        d = os.path.dirname(d)
    yield KUNCI_GLOBAL


def muat_kunci():
    """Isi os.environ dari berkas env (tanpa menimpa yang sudah ada). True bila kunci Gemini ada."""
    for jalur in _calon_env():
        if not os.path.isfile(jalur):
            continue
        with open(jalur, encoding='utf-8') as f:
            for baris in f:
                baris = baris.strip()
                if not baris or baris.startswith('#') or '=' not in baris:
                    continue
                k, v = baris.split('=', 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k in _NAMA_DIBACA and v and k not in os.environ:
                    os.environ[k] = v
    return bool(os.environ.get('GEMINI_API_KEY'))


def model_bawaan():
    return os.environ.get('OCR_ARAB_MODEL', 'gemini-4-hydrogen')


def model_cadangan():
    """`OCR_ARAB_MODEL_CADANGAN`, atau None bila tidak diatur (tanpa cadangan)."""
    return (os.environ.get('OCR_ARAB_MODEL_CADANGAN') or '').strip() or None


def penyedia(nama_model):
    """Nama model → 'gemini'|'claude'|'openai'|'langganan'|'tokenku'. Nama tak dikenal = gemini (kompatibel lama)."""
    m = (nama_model or '').lower()
    if m.startswith('langganan:'):
        return 'langganan'
    if m == 'tokenku' or m.startswith('tokenku:'):
        return 'tokenku'
    if m.startswith('claude-'):
        return 'claude'
    if m.startswith(('gpt-', 'chatgpt-', 'o1', 'o3', 'o4')):
        return 'openai'
    return 'gemini'


def _model_tokenku(nama_model):
    """'tokenku:claude-opus-5-5' → 'claude-opus-5-5'; 'tokenku' → $TOKENKU_MODEL atau 'claude-sonnet-5-5'."""
    _, _, m = (nama_model or '').partition(':')
    return m.strip() or os.environ.get('TOKENKU_MODEL') or 'claude-sonnet-5-5'


def _urai_langganan(nama_model):
    """'langganan:claude:opus' → ('claude', 'opus'); 'langganan:agy' → ('agy', None)."""
    _, _, sisa = nama_model.partition(':')
    perintah, _, model = sisa.partition(':')
    if perintah not in _CLI_LANGGANAN:
        raise SystemExit(
            f'ERROR: CLI langganan tidak dikenal: {perintah!r}. Pilihan: '
            + ', '.join(f'langganan:{k}' for k in _CLI_LANGGANAN))
    return perintah, (model or None)


def _jalankan_cli(args, cwd):
    buang, tambah = _ENV_BUKAN_LANGGANAN.get(args[0]), _ENV_TAMBAH.get(args[0])
    env = None
    if buang or tambah:
        env = {k: v for k, v in os.environ.items() if k not in (buang or ())}
        env.update(tambah or {})
    # stdin ditutup: `codex exec` membaca stdin bila bukan terminal (macet di server MCP/HTTP)
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL,
                       timeout=_BATAS_WAKTU_PER_CLI.get(args[0], BATAS_WAKTU_CLI))
    if r.returncode != 0 and not r.stdout.strip():
        raise GalatModel(f'{args[0]} keluar kode {r.returncode}: {r.stderr.strip()[-500:]}')
    return r.stdout


def klien(nama_model=None):
    """Klien untuk penyedia model ini (bawaan: Gemini, kompatibel pemakai lama)."""
    nama_model = nama_model or model_bawaan()
    pv = penyedia(nama_model)
    muat_kunci()
    if pv == 'langganan':
        perintah, _ = _urai_langganan(nama_model)
        if not shutil.which(perintah):
            raise SystemExit(f'ERROR: perintah `{perintah}` tidak ditemukan di PATH (perlu login langganan).')
        return _jalankan_cli
    if pv == 'tokenku':
        return _poster_tokenku()
    if pv == 'claude':
        try:
            import anthropic
        except ImportError:
            raise SystemExit('ERROR: paket anthropic belum terpasang (pip install -e ".[claude]").')
        try:
            return anthropic.Anthropic()
        except Exception as e:      # noqa: BLE001 — SDK menolak bila tak ada kredensial sama sekali
            raise SystemExit(
                f'ERROR: kredensial Anthropic tidak ada ({e}). Taruh `ANTHROPIC_API_KEY=...` di '
                f'{KUNCI_GLOBAL}, jalankan `ant auth login`, atau pakai `langganan:claude`.')
    if pv == 'openai':
        if not os.environ.get('OPENAI_API_KEY'):
            raise SystemExit(f'ERROR: OPENAI_API_KEY belum ada. Taruh `OPENAI_API_KEY=...` di {KUNCI_GLOBAL}.')
        try:
            import openai
        except ImportError:
            raise SystemExit('ERROR: paket openai belum terpasang (pip install -e ".[openai]").')
        return openai.OpenAI()
    if not os.environ.get('GEMINI_API_KEY'):
        raise SystemExit(
            'ERROR: GEMINI_API_KEY belum ada. Taruh `GEMINI_API_KEY=...` di '
            f'{KUNCI_GLOBAL} (berlaku semua repo) atau di .env folder kerja.')
    try:
        from google import genai
    except ImportError:
        raise SystemExit('ERROR: paket google-genai belum terpasang (pip install -U "google-genai>=3.2.0").')
    return genai.Client(http_options=opsi_http_gemini())


def opsi_http_gemini():
    """Batas waktu per permintaan + pengulangan internal SDK dimatikan (`attempts=1`).
    Tanpa ini SDK mematuhi `Retry-After` secara diam-diam — saat kuota harian habis itu berarti tidur
    berjam-jam tanpa pesan. Pengulangan tetap ada, tetapi di `baca_json_rinci` (berbatas dan terlapor)."""
    return {'timeout': batas_waktu_model() * 1000, 'retry_options': {'attempts': 1}}


def batas_waktu_model():
    """Detik per permintaan ke model; `OCR_ARAB_BATAS_WAKTU` menimpa bawaan."""
    try:
        return max(10, int(os.environ.get('OCR_ARAB_BATAS_WAKTU') or BATAS_WAKTU_MODEL))
    except ValueError:
        return BATAS_WAKTU_MODEL


def _data_gambar(g):
    """Jalur berkas | PIL.Image | (bytes, mime) → (bytes, mime)."""
    if isinstance(g, (str, os.PathLike)):
        with open(g, 'rb') as f:
            data = f.read()
        return data, 'image/jpeg' if str(g).lower().endswith(('.jpg', '.jpeg')) else 'image/png'
    if isinstance(g, tuple):
        return g
    buf = io.BytesIO()
    g.save(buf, 'PNG', optimize=True)
    return buf.getvalue(), 'image/png'


def _b64(data):
    return base64.b64encode(data).decode('ascii')


def _bagian_gambar(g, resolusi='high'):
    """Butir input 'image' untuk Gemini Interactions API."""
    data, mime = _data_gambar(g)
    butir = {'type': 'image', 'data': _b64(data), 'mime_type': mime}
    if resolusi in RESOLUSI_SAH:
        butir['resolution'] = resolusi
    return butir


def skema_ketat(skema):
    """Salinan skema dengan `additionalProperties: false` di setiap objek (syarat output terstruktur
    Anthropic dan mode strict OpenAI). Skema asli tidak diubah."""
    s = copy.deepcopy(skema)

    def jalan(x):
        if isinstance(x, dict):
            if x.get('type') == 'object':
                x.setdefault('additionalProperties', False)
            for v in x.values():
                jalan(v)
        elif isinstance(x, list):
            for v in x:
                jalan(v)
    jalan(s)
    return s


def _kode_galat(e):
    return getattr(e, 'code', None) or getattr(e, 'status_code', None)


def _fatal(e):
    """Galat yang tidak akan sembuh dengan mengulang (kunci salah, model tak ada, permintaan cacat)."""
    kode = _kode_galat(e)
    if _tumbang(e):
        return True     # kuota HARIAN / batas langganan habis, atau bukan kuota langganan: mengulang tak menolong
    return kode in (400, 401, 403, 404)


def _tumbang(e):
    """Galat yang membuat model ini tak bisa dipakai untuk sementara (dilewati `LAMA_TUMBANG` detik)."""
    kode = _kode_galat(e)
    return kode in _KODE_TUMBANG or (kode == 429 and 'per day' in str(e).lower())


def _ambil_usage(r):
    u = getattr(r, 'usage', None)
    if not u:
        return 0, 0
    if isinstance(u, dict):
        masuk = u.get('total_input_tokens') or u.get('input_tokens') or u.get('prompt_token_count') or 0
        keluar = u.get('total_output_tokens') or u.get('output_tokens') or u.get('candidates_token_count') or 0
        return int(masuk), int(keluar)
    masuk = (getattr(u, 'total_input_tokens', None)
             or getattr(u, 'input_tokens', None)
             or getattr(u, 'prompt_token_count', None) or 0)
    keluar = (getattr(u, 'total_output_tokens', None)
              or getattr(u, 'output_tokens', None)
              or getattr(u, 'candidates_token_count', None) or 0)
    return int(masuk), int(keluar)


# ── Adaptor per penyedia: (klien, model, prompt, gambar, skema, resolusi, thinking) → (teks|dict, usage)

def _kirim_gemini(k, nama_model, prompt, gambar, skema, resolusi, thinking_level):
    kwargs = {
        'model': nama_model,
        'input': [{'type': 'text', 'text': prompt}] + [_bagian_gambar(g, resolusi=resolusi) for g in gambar],
        'response_format': {'type': 'text', 'mime_type': 'application/json', 'schema': skema},
        'store': False,
    }
    if thinking_level in THINKING_SAH:
        kwargs['generation_config'] = {'thinking_level': thinking_level}
    r = k.interactions.create(**kwargs)
    status = getattr(r, 'status', None)
    if status in ('failed', 'cancelled'):
        raise RuntimeError(f'interaksi berhenti dengan status {status}: {getattr(r, "error", "")}')
    return getattr(r, 'output_text', None), _ambil_usage(r)


def _kirim_claude(k, nama_model, prompt, gambar, skema, resolusi, thinking_level):
    isi = []
    for g in gambar:
        data, mime = _data_gambar(g)
        isi.append({'type': 'image', 'source': {'type': 'base64', 'media_type': mime, 'data': _b64(data)}})
    isi.append({'type': 'text', 'text': prompt})
    output_config = {'format': {'type': 'json_schema', 'schema': skema_ketat(skema)}}
    if thinking_level in _EFFORT_CLAUDE:
        output_config['effort'] = _EFFORT_CLAUDE[thinking_level]
    kwargs = {
        'model': nama_model,
        'max_tokens': 64000,
        'messages': [{'role': 'user', 'content': isi}],
        'output_config': output_config,
    }
    if nama_model in _CLAUDE_FALLBACK:
        kwargs['betas'] = ['server-side-fallback-2026-07-01']
        kwargs['fallbacks'] = 'default'
    with k.beta.messages.stream(**kwargs) as s:
        r = s.get_final_message()
    if r.stop_reason == 'refusal':
        raise GalatModel(f'model menolak halaman ini: {getattr(r, "stop_details", None)}', code=400)
    if r.stop_reason == 'max_tokens':
        raise RuntimeError('keluaran terpotong (max_tokens)')
    teks = next((b.text for b in r.content if b.type == 'text'), None)
    u = r.usage
    masuk = (u.input_tokens or 0) + (getattr(u, 'cache_creation_input_tokens', 0) or 0) \
        + (getattr(u, 'cache_read_input_tokens', 0) or 0)
    return teks, (masuk, u.output_tokens or 0)


def _kirim_openai(k, nama_model, prompt, gambar, skema, resolusi, thinking_level):
    isi = [{'type': 'input_text', 'text': prompt}]
    detail = 'low' if resolusi == 'low' else 'high'
    for g in gambar:
        data, mime = _data_gambar(g)
        isi.append({'type': 'input_image', 'image_url': f'data:{mime};base64,{_b64(data)}', 'detail': detail})
    kwargs = {
        'model': nama_model,
        'input': [{'role': 'user', 'content': isi}],
        'text': {'format': {'type': 'json_schema', 'name': 'halaman', 'schema': skema_ketat(skema), 'strict': True}},
        'store': False,
    }
    if thinking_level in _EFFORT_OPENAI:
        kwargs['reasoning'] = {'effort': _EFFORT_OPENAI[thinking_level]}
    r = k.responses.create(**kwargs)
    return getattr(r, 'output_text', None), _ambil_usage(r)


# Pesan galat tokenku yang berarti pool token habis (dilewati `LAMA_TUMBANG`, halaman berikut ke cadangan).
_TOKENKU_HABIS = ('insufficient', 'saldo', 'balance', 'quota', 'out of tokens', 'habis', 'exhaust')


def _poster_tokenku():
    """Kembalikan `kirim(body) -> dict`: POST ke `$TOKENKU_BASE_URL/v1/messages` (format Anthropic).
    Dipisah dari `_kirim_tokenku` agar bisa ditiru dalam uji tanpa jaringan."""
    base = (os.environ.get('TOKENKU_BASE_URL') or '').strip().rstrip('/')
    key = (os.environ.get('TOKENKU_API_KEY') or '').strip()
    if not base or not key:
        raise SystemExit(
            f'ERROR: TOKENKU_BASE_URL / TOKENKU_API_KEY belum ada. Base URL paket (mis. '
            f'https://api.tokenku.ai.id/<kode>/v1/pkg_<id>) dan kunci tku_… ditaruh di {KUNCI_GLOBAL}.')

    def kirim(body):
        req = urllib.request.Request(
            base + '/v1/messages', data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
            headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json',
                     'anthropic-version': '2023-06-01'})
        try:
            with urllib.request.urlopen(req, timeout=batas_waktu_model()) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            detail = e.read().decode('utf-8', 'replace')
            kode = 'batas_langganan' if any(k in detail.lower() for k in _TOKENKU_HABIS) else e.code
            raise GalatModel(f'tokenku {e.code}: {detail[:300]}', code=kode) from e
        except urllib.error.URLError as e:
            raise GalatModel(f'tokenku tak terjangkau: {e}', code=503) from e
    return kirim


def _kirim_tokenku(kirim, nama_model, prompt, gambar, skema, resolusi, thinking_level):
    """Panggilan vision langsung ke gateway tokenku (Anthropic Messages). Skema ditegakkan lewat forced
    tool (GA, kompatibel lintas gateway), bukan `output_config` beta."""
    model = _model_tokenku(nama_model)
    isi = []
    for g in gambar:
        data, mime = _data_gambar(g)
        isi.append({'type': 'image', 'source': {'type': 'base64', 'media_type': mime, 'data': _b64(data)}})
    isi.append({'type': 'text', 'text': prompt})
    body = {
        'model': model,
        'max_tokens': BATAS_KELUARAN_TOKENKU,
        'messages': [{'role': 'user', 'content': isi}],
        'tools': [{'name': 'halaman', 'description': 'Kembalikan transkripsi halaman sesuai skema.',
                   'input_schema': skema_ketat(skema)}],
        'tool_choice': {'type': 'tool', 'name': 'halaman'},
    }
    r = kirim(body)
    if not isinstance(r, dict):
        raise RuntimeError(f'tokenku tidak mengembalikan objek JSON: {str(r)[:200]}')
    if r.get('type') == 'error':
        pesan = str((r.get('error') or {}).get('message') or r.get('error') or r)
        kode = 'batas_langganan' if any(k in pesan.lower() for k in _TOKENKU_HABIS) else 400
        raise GalatModel(f'tokenku gagal: {pesan[:300]}', code=kode)
    if r.get('stop_reason') == 'max_tokens':
        raise RuntimeError('keluaran tokenku terpotong (max_tokens)')
    isi_r = r.get('content') or []
    tu = next((b for b in isi_r if isinstance(b, dict) and b.get('type') == 'tool_use'), None)
    if tu is not None:
        data = tu.get('input')
    else:
        teks = ''.join(b.get('text', '') for b in isi_r if isinstance(b, dict) and b.get('type') == 'text')
        if not teks.strip():
            raise RuntimeError(f'tokenku mengembalikan isi kosong (stop={r.get("stop_reason")})')
        data = _json_dari_teks(teks)
    u = r.get('usage') or {}
    masuk = sum(int(u.get(x) or 0) for x in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'))
    return data, (masuk, int(u.get('output_tokens') or 0))


def _hasil_stream_claude(keluaran):
    """stream-json Claude Code → objek `result`. Menolak bila tidak terbukti memakai kuota langganan:
    `init.apiKeySource` harus 'none' (login langganan, bukan kunci API), `isUsingOverage` (extra usage
    berbayar) tak boleh benar, dan status batas 'rejected' (batas langganan habis) dilaporkan sebagai galat."""
    init, batas, hasil = None, [], None
    for baris in str(keluaran or '').splitlines():
        try:
            d = json.loads(baris)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        if d.get('type') == 'system' and d.get('subtype') == 'init':
            init = d
        elif d.get('type') == 'rate_limit_event':
            batas.append(d.get('rate_limit_info') or {})
        elif d.get('type') == 'result':
            hasil = d
    sumber = (init or {}).get('apiKeySource', 'tidak terbaca')
    if sumber != 'none':
        raise GalatModel(f'claude tidak terbukti lewat langganan (apiKeySource={sumber!r}); dihentikan',
                         code='bukan_langganan')
    if any(b.get('isUsingOverage') for b in batas):
        raise GalatModel('claude memakai extra usage berbayar (kredit), bukan kuota langganan; dihentikan',
                         code='kredit')
    if any(b.get('status') == 'rejected' for b in batas):
        reset = next((b.get('resetsAt') for b in batas if b.get('resetsAt')), None)
        raise GalatModel(f'batas langganan Claude habis (pulih: {reset or "?"})', code='batas_langganan')
    if hasil is None:
        raise RuntimeError(f'claude tidak mengembalikan hasil: {str(keluaran)[-300:]}')
    return hasil


def _baris_json(keluaran):
    """Keluaran JSONL → daftar dict (baris yang bukan objek JSON dilewati)."""
    hasil = []
    for baris in str(keluaran or '').splitlines():
        try:
            d = json.loads(baris)
        except ValueError:
            continue
        if isinstance(d, dict):
            hasil.append(d)
    return hasil


def _json_dari_teks(teks):
    """Jawaban teks model → dict. Toleran pada pagar ``` dan kalimat pengantar di luar objek JSON."""
    t = str(teks or '').strip()
    if t.startswith('```'):
        t = t.split('\n', 1)[1] if '\n' in t else ''
        t = t.rsplit('```', 1)[0]
    for calon in (t, t[t.find('{'):t.rfind('}') + 1] if '{' in t else ''):
        try:
            d = json.loads(calon)
        except ValueError:
            continue
        if isinstance(d, dict):
            return d
    raise ValueError(f'jawaban bukan objek JSON: {str(teks)[:200]}')


def _kirim_codex(jalankan, d, jalur, model, prompt, skema):
    """`codex exec`: gambar dilampirkan (-i), skema ditegakkan (--output-schema), jawaban akhir dari -o."""
    jalur_skema, jalur_jawab = os.path.join(d, 'skema.json'), os.path.join(d, 'jawaban.json')
    with open(jalur_skema, 'w', encoding='utf-8') as f:
        json.dump(skema_ketat(skema), f, ensure_ascii=False)
    # Tanpa shell & pencarian web: gambar dilampirkan, jadi model tak perlu menjalankan apa pun. `read-only`
    # saja masih membolehkan perintah baca (teks di halaman scan bisa menyuruh membaca berkas lain).
    args = ['codex', 'exec', '--skip-git-repo-check', '--ephemeral', '--sandbox', 'read-only', '--color', 'never',
            '-c', 'features.shell_tool=false', '-c', 'features.unified_exec=false', '-c', 'web_search="disabled"',
            '--json', '-C', d, '--output-schema', jalur_skema, '-o', jalur_jawab]
    if model:
        args += ['-m', model]
    for p in jalur:
        args += ['-i', p]
    args += ['--', prompt + '\n\nGambar halaman ini terlampir, urut atas→bawah. Jawab hanya dengan JSON sesuai skema.']
    peristiwa = _baris_json(jalankan(args, d))
    gagal = next((e for e in peristiwa if e.get('type') == 'turn.failed'), None)
    if gagal is not None:
        pesan = str((gagal.get('error') or {}).get('message') or gagal)
        if 'usage limit' in pesan.lower():
            raise GalatModel(f'batas Codex habis: {pesan[:200]}', code='batas_langganan')
        raise RuntimeError(f'codex gagal: {pesan[:300]}')
    teks = None
    if os.path.isfile(jalur_jawab):
        with open(jalur_jawab, encoding='utf-8') as f:
            teks = f.read()
    if not (teks or '').strip():
        pesan = [e['item'].get('text') for e in peristiwa
                 if e.get('type') == 'item.completed' and (e.get('item') or {}).get('type') == 'agent_message']
        teks = pesan[-1] if pesan else ''
    u = next((e.get('usage') or {} for e in reversed(peristiwa) if e.get('type') == 'turn.completed'), {})
    masuk = int(u.get('input_tokens') or 0) + int(u.get('cached_input_tokens') or 0)
    return _json_dari_teks(teks), (masuk, int(u.get('output_tokens') or 0))


def _kirim_opencode(jalankan, d, jalur, model, prompt, skema):
    """`opencode run`: gambar dilampirkan (-f); skema lewat prompt (tak ada opsi skema); cost > 0 ditolak."""
    tugas = (prompt + '\n\nGambar halaman ini terlampir, urut atas→bawah.\nKembalikan HANYA satu objek JSON valid '
             '(tanpa ``` dan tanpa penjelasan) yang sesuai skema JSON berikut:\n'
             + json.dumps(skema_ketat(skema), ensure_ascii=False))
    args = ['opencode', 'run', '--standalone', '--format', 'json', '-m', model or _OPENCODE_BAWAAN]
    for p in jalur:
        args += ['-f', p]
    args += ['--', tugas]
    peristiwa = _baris_json(jalankan(args, d))
    galat = next((e for e in peristiwa if e.get('type') == 'error'), None)
    if galat is not None:
        info = json.dumps(galat.get('error') or galat, ensure_ascii=False)
        if 'free-limit' in info or 'usage limit' in info.lower():
            raise GalatModel(f'batas gratis OpenCode habis: {info[:200]}', code='batas_langganan')
        raise RuntimeError(f'opencode gagal: {info[:300]}')
    selesai = [e.get('part') or {} for e in peristiwa if e.get('type') == 'step_finish']
    if any(float(s.get('cost') or 0) > 0 for s in selesai):
        raise GalatModel('opencode memakai model berbayar (cost > 0), bukan model gratis; dihentikan', code='kredit')
    teks = ''.join((e.get('part') or {}).get('text', '') for e in peristiwa if e.get('type') == 'text')
    if '{' not in teks and any(k in teks.lower() for k in ('tidak mendukung input gambar', 'does not support image')):
        raise GalatModel(f'model OpenCode tak bisa membaca gambar: {teks[:160]}', code='tanpa_gambar')
    tok = [s.get('tokens') or {} for s in selesai]
    masuk = sum(int(t.get('input') or 0) + int((t.get('cache') or {}).get('read') or 0) for t in tok)
    return _json_dari_teks(teks), (masuk, sum(int(t.get('output') or 0) for t in tok))


def _kirim_langganan(jalankan, nama_model, prompt, gambar, skema, resolusi, thinking_level):
    """Citra ditulis ke folder sementara: claude/agy membacanya dengan alat Read-nya sendiri,
    codex/opencode melampirkannya ke pesan."""
    perintah, model = _urai_langganan(nama_model)
    with tempfile.TemporaryDirectory(prefix='ocr-arab-') as d:
        d = os.path.realpath(d)     # macOS: /var/folders → /private/var/folders; izin CLI dicocokkan ke jalur asli
        jalur = []
        for i, g in enumerate(gambar, 1):
            data, mime = _data_gambar(g)
            p = os.path.join(d, f'{i}.' + ('jpg' if mime == 'image/jpeg' else 'png'))
            with open(p, 'wb') as f:
                f.write(data)
            jalur.append(p)
        if perintah == 'codex':
            return _kirim_codex(jalankan, d, jalur, model, prompt, skema)
        if perintah == 'opencode':
            return _kirim_opencode(jalankan, d, jalur, model, prompt, skema)
        tugas = (prompt + '\n\nBerkas gambar halaman ini, urut atas→bawah (buka semuanya dengan alat Read '
                 'sebelum menjawab):\n' + '\n'.join(jalur))
        # Claude: stream-json memuat `init` (sumber kredensial) dan `rate_limit_event` (pemakaian extra usage).
        format_keluaran = ['stream-json', '--verbose'] if perintah == 'claude' else ['json']
        args = [perintah, '-p', tugas, '--output-format', *format_keluaran,
                '--json-schema', json.dumps(skema_ketat(skema), ensure_ascii=False), '--add-dir', d]
        if model:
            args += ['--model', model]
        args += _CLI_LANGGANAN[perintah]
        if perintah in _IZIN_BACA:
            args += _IZIN_BACA[perintah](jalur)
        keluaran = jalankan(args, d)
    if perintah == 'claude':
        r = _hasil_stream_claude(keluaran)
    else:
        try:
            r = json.loads(keluaran)
        except (TypeError, ValueError):
            raise RuntimeError(f'{perintah} tidak mengembalikan JSON: {str(keluaran)[:300]}')
    if r.get('is_error') or (r.get('status') and r.get('status') != 'SUCCESS'):
        raise RuntimeError(f'{perintah} gagal: {r.get("result") or r.get("response") or r.get("status")}')
    if r.get('denied_actions') or r.get('permission_denials'):
        raise RuntimeError(f'{perintah} ditolak izinnya: {r.get("denied_actions") or r.get("permission_denials")}')
    u = r.get('usage') or {}
    masuk = sum(int(u.get(x) or 0) for x in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'))
    data = r.get('structured_output')
    if data is None:
        data = r.get('result') or r.get('response')
    return data, (masuk, int(u.get('output_tokens') or 0))


_ADAPTOR = {
    'gemini': _kirim_gemini,
    'claude': _kirim_claude,
    'openai': _kirim_openai,
    'langganan': _kirim_langganan,
    'tokenku': _kirim_tokenku,
}


def baca_json_rinci(
    gambar,
    prompt,
    skema,
    model=None,
    klien_=None,
    coba=4,
    jeda=4.0,
    resolusi='high',
    thinking_level=None,
    cadangan=None,
    klien_cadangan=None,
):
    """Kirim prompt + gambar berurutan → (data_dict, meta_dict).
    `model`: nama model; penyedianya dipilih dari nama (lihat docstring modul).
    `resolusi`: 'high' (bawaan untuk teks Arab detail), 'ultra_high', 'medium', 'low', atau None.
    `thinking_level`: None | 'minimal' | 'low' | 'medium' | 'high'.
    `cadangan`: model atau daftar dipisah koma bila model utama gagal, dicoba berurutan
    (None = `OCR_ARAB_MODEL_CADANGAN`; '' = tanpa cadangan). `klien_cadangan`: klien untuk cadangan
    pertama, atau dict {nama_model: klien}.
    Model yang tumbang (batas/kuota habis, bukan kuota langganan) dilewati selama `LAMA_TUMBANG` detik."""
    nama_model = model or model_bawaan()
    teks_cadangan = (model_cadangan() or '') if cadangan is None else (cadangan or '')
    daftar = [m.strip() for m in teks_cadangan.split(',') if m.strip() and m.strip() != nama_model]
    args = (gambar, prompt, skema, coba, jeda, resolusi, thinking_level)
    alasan, galat = [], None
    tumbang = _masih_tumbang(nama_model)
    if daftar and tumbang:
        alasan.append(f'{nama_model} dilewati: {tumbang}')
    else:
        try:
            return _baca_satu_model(nama_model, klien_, *args)
        except RuntimeError as e:
            if not daftar:
                raise
            alasan.append(f'{nama_model}: {e}')
    for i, m in enumerate(daftar):
        if _masih_tumbang(m):
            alasan.append(f'{m} dilewati: {_masih_tumbang(m)}')
            continue
        k = klien_cadangan.get(m) if isinstance(klien_cadangan, dict) else (klien_cadangan if i == 0 else None)
        try:
            # SystemExit (kunci/CLI cadangan tak ada) jadi galat halaman ini saja, bukan menghentikan seluruh proses
            hasil, meta = _baca_satu_model(m, k or klien(m), *args)
        except (RuntimeError, SystemExit) as e2:
            alasan.append(f'{m}: {e2}')
            galat = e2
            continue
        meta.update(cadangan_dari=nama_model, alasan_cadangan=' | '.join(alasan)[:300])
        return hasil, meta
    raise RuntimeError('semua model gagal — ' + ' | '.join(a[:160] for a in alasan)) from galat


def _masih_tumbang(nama_model):
    """Alasan model ini tumbang bila belum lewat `LAMA_TUMBANG` detik; selain itu None."""
    waktu, alasan = _TUMBANG.get(nama_model, (None, None))
    if waktu is None or time.monotonic() - waktu >= LAMA_TUMBANG:
        return None
    return alasan


def _baca_satu_model(nama_model, klien_, gambar, prompt, skema, coba, jeda, resolusi, thinking_level):
    pv = penyedia(nama_model)
    klien_ = klien_ or klien(nama_model)
    kirim = _ADAPTOR[pv]

    galat = None
    t0 = time.monotonic()
    for k in range(coba):
        try:
            hasil, (masuk, keluar) = kirim(klien_, nama_model, prompt, gambar, skema, resolusi, thinking_level)
            if isinstance(hasil, str):
                if not hasil:
                    raise ValueError('model mengembalikan teks kosong')
                hasil = json.loads(hasil)
            if not isinstance(hasil, dict):
                raise ValueError('keluaran JSON bukan objek')
            meta = {
                'model': nama_model,
                'penyedia': pv,
                'resolusi': resolusi,
                'thinking_level': thinking_level,
                'token_masuk': masuk,
                'token_keluar': keluar,
                'waktu_detik': round(time.monotonic() - t0, 2),
                'percobaan': k + 1,
            }
            return hasil, meta
        except Exception as e:      # noqa: BLE001 — SDK melempar banyak jenis galat
            galat = e
            if _tumbang(e):
                _TUMBANG[nama_model] = (time.monotonic(), str(e)[:200])
            if _fatal(e) or k == coba - 1:
                break
            if jeda > 0:
                pengali = 2.0 if _kode_galat(e) == 429 else 1.0
                time.sleep(jeda * pengali * (2 ** k) + random.uniform(0, 0.5))
    raise RuntimeError(f'model gagal setelah {k + 1}× percobaan: {galat}') from galat


def baca_json(
    gambar,
    prompt,
    skema,
    model=None,
    klien_=None,
    coba=4,
    jeda=4.0,
    resolusi='high',
    thinking_level=None,
):
    """Kirim prompt + gambar berurutan, kembalikan dict sesuai `skema` (kompatibel v1)."""
    data, _ = baca_json_rinci(
        gambar,
        prompt,
        skema,
        model=model,
        klien_=klien_,
        coba=coba,
        jeda=jeda,
        resolusi=resolusi,
        thinking_level=thinking_level,
    )
    return data
