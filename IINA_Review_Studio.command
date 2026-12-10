#!/bin/bash
set -euo pipefail
trap 'echo "安裝中止，請查看上方訊息。"; read -r -p "按 Enter 離開" || true' ERR
ROOT="$HOME/Library/Application Support/IINA Review Studio"
CONF="$HOME/.config/mpv"
mkdir -p "$ROOT" "$CONF/scripts"
HERE="$(cd "$(dirname "$0")" && pwd)"
if [[ ! -f "$HERE/Studio" || ! -f "$HERE/note.lua" ]]; then
  echo '請從 GitHub Actions 下載已編譯的安裝包，不要使用 Code → Download ZIP。'
  read -r -p '按 Enter 離開'; exit 1
fi
if [[ "$(uname -m)" != arm64 ]]; then echo '此安裝包需要 Apple Silicon Mac'; read -r -p '按 Enter 離開'; exit 1; fi
if pgrep -x IINA >/dev/null; then
  osascript -e 'tell application id "com.colliderli.iina" to quit'
  sleep 3
fi
if pgrep -x IINA >/dev/null; then echo '請關閉 IINA 後重試'; exit 1; fi
if [[ -d "$HOME/Desktop/IINA.app" && ! -e /Applications/IINA.app ]]; then
 mv "$HOME/Desktop/IINA.app" /Applications/ || sudo mv "$HOME/Desktop/IINA.app" /Applications/
fi
if [[ ! -d /Applications/IINA.app ]]; then echo '請先安裝 IINA 至應用程式資料夾'; exit 1; fi
BACKUP="$ROOT/backup-$(date +%Y%m%d-%H%M%S)";mkdir -p "$BACKUP"
defaults export com.colliderli.iina "$BACKUP/iina.plist" || true
if [[ -f "$CONF/scripts/note.lua" ]]; then cp "$CONF/scripts/note.lua" "$BACKUP/"; fi
install -m 755 "$HERE/Studio" "$ROOT/Studio"
mkdir -p "$CONF/scripts"
cp "$HERE/note.lua" "$CONF/scripts/note.lua"
cmp "$HERE/note.lua" "$CONF/scripts/note.lua"
test -x "$ROOT/Studio"
echo "已驗證腳本：$CONF/scripts/note.lua"
defaults write com.colliderli.iina enableAdvancedSettings -bool true
defaults write com.colliderli.iina useUserDefinedConfDir -bool true
defaults write com.colliderli.iina userDefinedConfDir -string "$CONF"
defaults write com.colliderli.iina useMpvOsd -bool true
open -a /Applications/IINA.app
echo "安裝完成。備份：$BACKUP"
read -r -p '按 Enter 離開'
