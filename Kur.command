#!/bin/bash
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
SOURCE_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$HOME/Library/Application Support/Sade Video"
LOG_DIR="$HOME/Library/Logs/Sade Video"
mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/Kurulum.log") 2>&1
finish_error() {
  code=$?
  if [ "$code" -ne 0 ]; then
    echo ""
    echo "Kurulum tamamlanamadı. Günlük: $LOG_DIR/Kurulum.log"
    echo "Bu günlüğü paylaşarak yardım alabilirsin."
    read -r -p "Kapatmak için Enter… " || true
  fi
}
trap finish_error EXIT
[ "$(uname -s)" = Darwin ] || { echo "Bu kurulum yalnızca macOS içindir."; exit 1; }
echo "Sade Video 1.8 — Mac / Brave kurulumu"
echo ""
echo "1/3 İndirme bileşenleri hazırlanıyor. İlk kurulum biraz sürebilir."
if ! command -v brew >/dev/null 2>&1; then
  echo "Homebrew kurulacak. Kurucu Mac parolanı ve Enter tuşunu isteyebilir."
  INSTALL_TMP="$(mktemp -t sadevideo-homebrew)"
  curl --fail --location --proto '=https' --tlsv1.2 https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh -o "$INSTALL_TMP"
  /bin/bash "$INSTALL_TMP"
  rm -f "$INSTALL_TMP"
fi
BREW_BIN="$(command -v brew)"
"$BREW_BIN" install python@3.13 ffmpeg deno
BREW_PREFIX="$("$BREW_BIN" --prefix)"
PYTHON_BIN="$BREW_PREFIX/opt/python@3.13/bin/python3.13"
[ -x "$PYTHON_BIN" ] || { echo "Python bulunamadı."; exit 1; }
echo ""
echo "2/3 Vimeo destekli indirme motoru ve Brave yardımcısı kuruluyor…"
"$PYTHON_BIN" -m venv "$APP_DIR/runtime"
"$APP_DIR/runtime/bin/python3" -m pip install --upgrade 'yt-dlp[default,curl-cffi]'
"$APP_DIR/runtime/bin/python3" -c 'import curl_cffi, yt_dlp; print("İndirme motoru ve TLS bileşeni hazır.")'
"$APP_DIR/runtime/bin/python3" - "$APP_DIR/runtime/bin/yt-dlp" <<'CHECK'
import subprocess, sys
r = subprocess.run([sys.argv[1], '--ignore-config', '--list-impersonate-targets'], capture_output=True, text=True, check=True)
if 'chrome' not in r.stdout.lower():
    raise SystemExit('Chrome bağlantı desteği yüklenemedi; kurulum durduruldu.')
print('Chrome bağlantı desteği doğrulandı.')
CHECK
mkdir -p "$APP_DIR/helper" "$APP_DIR/Brave-Uzantisi"
cp "$SOURCE_DIR/helper/host.py" "$SOURCE_DIR/helper/extension-id.txt" "$APP_DIR/helper/"
cp -R "$SOURCE_DIR/Brave-Uzantisi/." "$APP_DIR/Brave-Uzantisi/"
"$PYTHON_BIN" - "$APP_DIR" "$BREW_PREFIX" "$PYTHON_BIN" <<'PY'
import json, os, shlex, sys
from pathlib import Path
root, brew, python = map(Path, sys.argv[1:])
helper=root/'helper'
config={'yt_dlp':str(root/'runtime/bin/yt-dlp'), 'impersonate':True,'ffmpeg_dir':str(brew/'bin'),'deno':str(brew/'bin/deno')}
(helper/'config.json').write_text(json.dumps(config))
launcher=helper/'native-host'
launcher.write_text('#!/bin/bash\nexport PATH='+shlex.quote(str(brew/'bin')+':/usr/bin:/bin:/usr/sbin:/sbin')+'\nexec '+shlex.quote(str(python))+' '+shlex.quote(str(helper/'host.py'))+' "$@"\n')
launcher.chmod(0o755)
extid=(helper/'extension-id.txt').read_text().strip()
manifest={'name':'com.sadevideo.downloader','description':'Sade Video Mac helper','path':str(launcher),'type':'stdio','allowed_origins':['chrome-extension://'+extid+'/']}
for folder in ('BraveSoftware/Brave-Browser','Google/Chrome'):
    target=Path.home()/'Library/Application Support'/folder/'NativeMessagingHosts'
    target.mkdir(parents=True,exist_ok=True)
    (target/'com.sadevideo.downloader.json').write_text(json.dumps(manifest,indent=2))
PY
"$PYTHON_BIN" - "$APP_DIR/helper/native-host" <<'PY'
import json,struct,subprocess,sys
msg=json.dumps({'action':'ping'}).encode()
r=subprocess.run([sys.argv[1]],input=struct.pack('=I',len(msg))+msg,capture_output=True,check=True)
assert len(r.stdout)>=4, 'Yardımcı yanıt vermedi'
n=struct.unpack('=I',r.stdout[:4])[0]
data=json.loads(r.stdout[4:4+n])
if not data.get('ok'):raise SystemExit(data.get('error'))
print('Yardımcı bağlantısı ve bileşen yolları doğrulandı.')
PY
echo ""
echo "3/3 Uzantıyı Brave’de etkinleştir:"
echo "  Zaten kuruluysa brave://extensions sayfasında Sade Video kartındaki Yenile düğmesine bas."
echo "  Sürüm 1.8.0 görünmeli. Yeni izin istenirse inceleyip onayla; video sekmesini yenile."
echo "  İlk kurulum için:"
echo "  1. brave://extensions sayfasında Geliştirici modu / Developer mode aç."
echo "  2. Paketlenmemiş öğe yükle / Load unpacked seç."
echo "  3. Açılan Finder penceresindeki Brave-Uzantisi klasörünü seç."
echo "     Klasör seçicide Command+Shift+G ile şu yolu yapıştırabilirsin:"
echo "     $APP_DIR/Brave-Uzantisi"
echo "  4. Uzantıyı araç çubuğuna sabitle ve video sekmelerini yenile."
echo ""
echo "İndirmeler doğrudan Masaüstüne kaydedilir. Erişim sorulursa izin ver."
open "$SOURCE_DIR/BASLA.html"
open -R "$APP_DIR/Brave-Uzantisi"
open -a "Brave Browser" "brave://extensions/" || true
read -r -p "Kurulum hazır. Kapatmak için Enter… " || true
