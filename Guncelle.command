#!/bin/bash
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
trap 'echo "İşlem bitti. Hata varsa yukarıdaki çıktıyı paylaşabilirsin."; read -r -p "Kapatmak için Enter… " || true' EXIT
RUNTIME_PY="$HOME/Library/Application Support/Sade Video/runtime/bin/python3"
if [ ! -x "$RUNTIME_PY" ]; then
  echo "Önce Kur.command dosyasını çalıştır."
  exit 1
fi
"$RUNTIME_PY" -m pip install --upgrade 'yt-dlp[default,curl-cffi]'
"$RUNTIME_PY" -c 'import curl_cffi, yt_dlp; print("İndirme motoru ve Vimeo bağlantı desteği güncel.")'
