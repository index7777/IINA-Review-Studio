#!/bin/bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$HOME/Library/Application Support/IINA Review Studio"
CONF="$HOME/.config/mpv"
DOMAIN=com.colliderli.iina
APP=/Applications/IINA.app
[[ -d "$APP" ]] || APP="$HOME/Applications/IINA.app"
[[ -d "$APP" ]] || { echo "請先將 IINA 拖入應用程式資料夾。" >&2; exit 1; }
[[ -x "$HERE/Studio" && -f "$HERE/note.lua" ]] || { echo "安裝包不完整。" >&2; exit 1; }
if pgrep -x IINA >/dev/null; then
 osascript -e 'tell application id "com.colliderli.iina" to quit'
 for i in {1..15}; do pgrep -x IINA >/dev/null || break; sleep 1; done
fi
if pgrep -x IINA >/dev/null; then echo "請關閉 IINA 後再試。" >&2; exit 1; fi
mkdir -p "$ROOT" "$CONF/scripts"
BACKUP="$(mktemp -d "$ROOT/backup-XXXXXXXX")"
defaults export "$DOMAIN" "$BACKUP/iina.plist" || true
for f in "$CONF/scripts/note.lua" "$CONF/input.conf" "$ROOT/Studio"; do
 if [[ -f "$f" ]]; then cp "$f" "$BACKUP/"; fi
done
install -m 755 "$HERE/Studio" "$ROOT/Studio"
install -m 644 "$HERE/note.lua" "$CONF/scripts/note.lua"
cmp "$HERE/note.lua" "$CONF/scripts/note.lua"
test -x "$ROOT/Studio"
# Preserve existing input.conf and add an explicit mpv binding.
touch "$CONF/input.conf"
if ! grep -Fxq 'n script-message-to note review-note' "$CONF/input.conf"; then
 printf '\n# Review Studio\nn script-message-to note review-note\nN script-message-to note review-note\n' >> "$CONF/input.conf"
fi
defaults write "$DOMAIN" enableAdvancedSettings -bool true
defaults write "$DOMAIN" useUserDefinedConfDir -bool true
defaults write "$DOMAIN" userDefinedConfDir -string "$CONF"
defaults write "$DOMAIN" useMpvOsd -bool true
open -a "$APP"
printf '檔案安裝與驗證完成。請開啟影片按 N。\n舊設定備份：%s\n實際快捷鍵是否生效仍需測試。' "$BACKUP"
