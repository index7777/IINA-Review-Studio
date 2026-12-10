# Review Studio Pro（獨立版）

使用 PySide6 視窗與多媒體播放、PyAV／FFmpeg 精準逐幀解碼，不需要安裝 IINA、Python 或額外 FFmpeg。舊版 IINA 安裝腳本不適用於此獨立版。

## Mac Apple Silicon 安裝

在 GitHub Actions 的 **Review Studio Pro** 成功執行頁下載 `ReviewStudioPro-macos-15` artifact，解壓外層 artifact 與內層 `ReviewStudioPro-mac-arm64.zip`，將 `ReviewStudioPro.app` 拖進「應用程式」。目前為本機 ad-hoc 簽署，尚未取得 Apple Developer ID 簽章或公證；若 macOS 阻擋首次開啟，請在「系統設定 → 隱私權與安全性」允許開啟已確認來源的程式。

## Windows x64 安裝

在 GitHub Actions 的 **Review Studio Pro** 成功執行頁下載 ReviewStudioPro-windows-latest artifact，解壓外層與內層 ReviewStudioPro-windows-x64.zip。保留完整 ReviewStudioPro 資料夾，執行其中的 ReviewStudioPro.exe，不需要安裝 Python、IINA 或 FFmpeg；請勿只複製 EXE，旁邊的 _internal 資料夾也必須保留。目前沒有 Windows 程式碼簽章。

## 使用

1. 開啟 MOV 或其他支援影片。
2. 點一下影片畫面使其取得鍵盤焦點；空白鍵播放／暫停，`,` 前一幀、`.` 後一幀，`N` 暫停並進入審片。輸入意見時快捷鍵不會觸發。
3. 選擇畫筆、箭頭、圓圈、方框或文字，在畫面標註並輸入修改意見。
4. 選擇專案資料夾，按「儲存修改紀錄」。輸出原始畫面尺寸的標註 PNG 與帶毫秒時間碼的中文文字紀錄，選擇的資料夾會依影片記住。
5. 「歷史紀錄」可查看已儲存意見，雙擊時間項目跳回影片。歷史紀錄提供時間與意見查閱，現有 PNG 標註不會還原為可編輯物件。

## 開發與驗證

### 圖片上的文字

選擇「文字」工具，在影片畫面空白處點一下可新增文字，對話框可輸入多行。同一幀可在不同位置新增多段文字，確認輸入後即可直接儲存，全部文字都會寫進 PNG，不必再填下方修改意見。儲存前，在「文字」工具下拖曳已寫好的文字可移動位置，雙擊可重新編輯；取消編輯會保留原文。新增、移動、編輯都支援復原／重做。選取外框不會寫進 PNG。下方修改意見仍用於文字紀錄。

使用 Python 3.12：

```sh
python -m pip install --only-binary=:all: -r pro/requirements.txt
QT_QPA_PLATFORM=offscreen python -m unittest discover -s pro/tests -v
python pro/main.py
```

CI 使用 Apple Silicon runner，驗證 MOV 前後逐幀、跨關鍵影格、邊界、審片時間碼凍結、PNG 標註輸出、中文多行意見與歷史解析，再打包 arm64 `.app`、驗證簽署並執行啟動測試，成功後才上傳 ZIP。測試使用合成 MOV，真實素材編碼、音畫同步、硬體加速和 macOS 實際滑鼠操作仍須實機驗收。Windows runner 也會執行同一組功能測試，打包後驗證 EXE 啟動與影格轉換成功才上傳 Windows x64 ZIP。

PyAV 固定於具有預編譯 wheel 的 14.2.0；14.4.0 在原先 runner 上回退至原始碼建置，因缺少 FFmpeg 開發函式庫而失敗。`--only-binary=:all:` 可讓不支援的環境立即報錯。
