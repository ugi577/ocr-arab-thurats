# OCR Arab (Aplikasi Android & Web)

Aplikasi pendamping untuk [ocr-arab](../README.md) (folder `app/` di repo ini) berbasis Vite + React + TypeScript + Capacitor 8.
Menggunakan kontrak aturan, prompt, dan skema JSON yang diekspor langsung dari CLI `ocr-arab kontrak` tanpa menyalin teks aturan secara manual.

## Prasyarat Toolchain (macOS)

- Node.js (`node` v26+) di `/usr/local/bin/node`
- JDK 21 (Temurin) di `/Library/Java/JavaVirtualMachines/temurin-21.jdk/Contents/Home` (atau `brew install openjdk@21`)
- Android Command Line Tools (`brew install --cask android-commandlinetools`) di `/usr/local/share/android-commandlinetools`

Variabel lingkungan yang diperlukan (tambahkan ke `~/.zshrc` atau ekspor di sesi build):

```sh
export JAVA_HOME="/Library/Java/JavaVirtualMachines/temurin-21.jdk/Contents/Home"
export ANDROID_HOME="/usr/local/share/android-commandlinetools"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
export PATH="$JAVA_HOME/bin:/usr/local/bin:$ANDROID_HOME/platform-tools:$PATH"
```

Pasang komponen Android SDK:

```sh
yes | sdkmanager --licenses
sdkmanager "platform-tools" "platforms;android-36" "build-tools;36.0.0"
```

## Pengembangan & Pembaruan Kontrak

```sh
npm install
npm run kontrak      # menyinkronkan src/kontrak/kontrak.json dari CLI ocr-arab
npm test             # unit test tanpa jaringan
npm run build        # build web (dist/)
```

## Mode Server Wi-Fi (Mac → HP tanpa Kunci API di HP)

1. **Jalankan `ocr-arab layani` di Mac** dengan `--host 0.0.0.0`, `--token <rahasia>` (wajib untuk LAN), dan backend langganan:
   ```sh
   ocr-arab layani --host 0.0.0.0 --token <rahasia> --model langganan:claude
   # atau memakai Antigravity:
   ocr-arab layani --host 0.0.0.0 --token <rahasia> --model langganan:agy
   ```
   Server akan mencetak URL LAN (`http://<IP-Mac>:8765`). Setujui dialog firewall macOS (*Allow*) bila muncul saat pertama kali dijalankan.
2. **Isi URL server dan Token server di tab Setelan aplikasi** (mis. `http://192.168.1.10:8765`), lalu tekan **Uji sambungan**. Kunci API di HP otomatis menjadi opsional dan tidak diperlukan.
3. **Catatan keamanan:** gunakan mode LAN hanya di jaringan Wi-Fi rumah atau pondok tepercaya. Untuk akses luar Wi-Fi, gunakan tunnel terenkripsi seperti Tailscale atau Cloudflare Tunnel (`cloudflared tunnel --url http://127.0.0.1:8765`).

## Build APK Debug

```sh
npx cap sync android
cd android && ./gradlew assembleDebug
```

APK debug dihasilkan di `android/app/build/outputs/apk/debug/app-debug.apk`.
