#!/bin/bash
set -euo pipefail
trap 'echo "安裝中止，請查看上方訊息。"; read -r -p "按 Enter 離開" || true' ERR
ROOT="$HOME/Library/Application Support/IINA Review Studio"
CONF="$HOME/.config/mpv"
mkdir -p "$ROOT" "$CONF/scripts"
if ! xcode-select -p >/dev/null 2>&1 || ! xcrun --find swiftc >/dev/null 2>&1; then
  echo '需要 Apple Command Line Tools。請完成系統安裝後，再雙擊本檔。'
  xcode-select --install || true
  read -r -p '按 Enter 離開'; exit 0
fi
if [[ ! -f "$(dirname "$0")/Studio.swift" || ! -f "$(dirname "$0")/note.lua" ]]; then
  echo '找不到 Studio.swift 或 note.lua；請下載整個專案後再執行。'
  exit 1
fi
cp "$(dirname "$0")/Studio.swift" "$ROOT/Studio.swift"
xcrun swiftc "$ROOT/Studio.swift" -o "$ROOT/Studio" -framework AppKit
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
cp "$(dirname "$0")/note.lua" "$CONF/scripts/note.lua"
defaults write com.colliderli.iina enableAdvancedSettings -bool true
defaults write com.colliderli.iina useUserDefinedConfDir -bool true
defaults write com.colliderli.iina userDefinedConfDir -string "$CONF"
defaults write com.colliderli.iina useMpvOsd -bool true
open -a /Applications/IINA.app
echo "安裝完成。備份：$BACKUP"
read -r -p '按 Enter 離開'
