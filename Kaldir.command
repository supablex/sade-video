#!/bin/bash
set -euo pipefail
APP_DIR="$HOME/Library/Application Support/Sade Video"
echo "Önce uzantıdan çalışan indirmeleri iptal et ve Brave’den Sade Video uzantısını kaldır."
read -r -p "Sade Video yardımcısı ve indirme geçmişi silinsin mi? (evet/hayir): " ANSWER
if [ "$ANSWER" != evet ]; then exit 0; fi
rm -f "$HOME/Library/Application Support/BraveSoftware/Brave-Browser/NativeMessagingHosts/com.sadevideo.downloader.json"
rm -f "$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts/com.sadevideo.downloader.json"
rm -rf "$APP_DIR"
echo "Sade Video kaldırıldı. Masaüstündeki videolar ve Homebrew bileşenleri duruyor."
read -r -p "Kapatmak için Enter… " || true
