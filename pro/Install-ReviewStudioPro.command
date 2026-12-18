#!/bin/bash
# Review Studio Pro - install / update on Mac
# Copies ReviewStudioPro.app into /Applications (replacing the old one),
# removes the download quarantine flag, then opens the app.
cd "$(dirname "$0")" || exit 1
APP="ReviewStudioPro.app"
DEST="/Applications/$APP"

if [ ! -d "$APP" ]; then
  echo "找不到 $APP。請把這個檔案和 $APP 放在同一個資料夾再執行。"
  read -n 1 -s -r -p "按任意鍵關閉…"; echo; exit 1
fi

echo "正在關閉舊版 Review Studio Pro…"
osascript -e 'tell application "ReviewStudioPro" to quit' >/dev/null 2>&1
sleep 1

echo "正在安裝到「應用程式」資料夾…"
if ! { rm -rf "$DEST" && ditto "$APP" "$DEST"; } 2>/dev/null; then
  echo "需要管理員權限，請輸入這台 Mac 的登入密碼（輸入時不會顯示）："
  sudo rm -rf "$DEST" && sudo ditto "$APP" "$DEST" || { echo "安裝失敗。"; read -n 1 -s -r -p "按任意鍵關閉…"; echo; exit 1; }
fi

echo "正在解除下載隔離標記…"
xattr -dr com.apple.quarantine "$DEST" 2>/dev/null || sudo xattr -dr com.apple.quarantine "$DEST"

echo "正在向系統登記可開啟的影片格式…"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$DEST" >/dev/null 2>&1

echo "完成，正在開啟 Review Studio Pro。"
open "$DEST"
sleep 2
