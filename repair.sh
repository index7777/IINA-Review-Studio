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
# IINA 1.5 uses its own active keybinding configuration.
KEYDIR="$HOME/Library/Application Support/com.colliderli.iina/input_conf"
mkdir -p "$KEYDIR"
ACTIVE="$(defaults read "$DOMAIN" currentInputConfigName 2>/dev/null || echo 'IINA Default')"
case "$ACTIVE" in
 'IINA Default') BASE="$APP/Contents/Resources/config/iina-default-input.conf";;
 'mpv Default'|'MPV Default') BASE="$APP/Contents/Resources/config/input.conf";;
 'VLC Default') BASE="$APP/Contents/Resources/config/vlc-default-input.conf";;
 'Movist Default') BASE="$APP/Contents/Resources/config/movist-default-input.conf";;
 'Movist v2 Default') BASE="$APP/Contents/Resources/config/movist-v2-default-input.conf";;
 *) BASE="$KEYDIR/$ACTIVE.conf";;
esac
[[ -f "$BASE" ]] || { echo "找不到目前的快捷鍵配置，未切換快捷鍵。" >&2; exit 1; }
NAME="Review Studio"
DEST="$KEYDIR/$NAME.conf"
[[ ! -f "$DEST" ]] || cp "$DEST" "$BACKUP/Review Studio.conf"
TMP="$(mktemp "$KEYDIR/.review-XXXXXXXX")"
awk '$1 != "n" && $1 != "N" && $1 != "Shift+n" && !($1 == "#@iina" && ($2 == "n" || $2 == "N" || $2 == "Shift+n"))' "$BASE" > "$TMP"
printf '\n# Review Studio\nn script-message-to note review-note\nN script-message-to note review-note\n' >> "$TMP"
mv "$TMP" "$DEST"
defaults write "$DOMAIN" currentInputConfigName -string "$NAME"
[[ "$(defaults read "$DOMAIN" currentInputConfigName)" == "$NAME" ]]
grep -Fxq 'n script-message-to note review-note' "$DEST"
defaults write "$DOMAIN" enableAdvancedSettings -bool true
defaults write "$DOMAIN" useUserDefinedConfDir -bool true
defaults write "$DOMAIN" userDefinedConfDir -string "$CONF"
defaults write "$DOMAIN" useMpvOsd -bool true
open -a "$APP"
printf '檔案安裝與驗證完成。請開啟影片按 N。\n舊設定備份：%s\n實際快捷鍵是否生效仍需測試。' "$BACKUP"
