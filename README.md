# IINA Review Studio

macOS (Apple Silicon) IINA / mpv 影片截圖與標註工具。按 N 暫停並擷取影片影格，使用 Swift AppKit 視窗畫箭頭、圈選、文字與畫筆，選擇專案資料夾並儲存 PNG、文字及 JSON 紀錄。

## 安裝

從本儲存庫下載 `IINA_Review_Studio.command`，確認原始碼後依 macOS 安全提示執行。首次執行可能需要安裝 Apple Command Line Tools；執行安裝程式會變更 IINA 偏好設定與 `~/.config/mpv/scripts/note.lua`，且會備份現有設定。

## 測試

GitHub Actions 的 `macOS Build Check` 會在 macOS runner 上執行 Swift 編譯檢查與 Bash 語法檢查。此 CI **不是** IINA 播放、滑鼠繪圖及系統權限互動測試；仍需在 Mac 實機測試。

## 安全性

請不要直接執行未經檢查的安裝腳本。安裝腳本會嘗試搬移桌面上的 IINA.app、寫入本機偏好設定，以及產生可執行程式。
