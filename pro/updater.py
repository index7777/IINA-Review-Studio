"""Online update from GitHub Releases.

Checks the latest release, downloads the archive for this platform and hands
over to a small helper script that replaces the installed files after the
application has exited, then starts the new version.
"""
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QMessageBox, QProgressDialog

REPOSITORY = 'index7777/IINA-Review-Studio'
# A small manifest published with every release. Plain release downloads are
# not subject to the GitHub API's per-IP rate limit (shared office IPs).
LATEST_URL = f'https://github.com/{REPOSITORY}/releases/latest/download/latest.json'


def release_from_manifest(manifest):
    version = str(manifest.get('version', '')).lstrip('v')
    tag = f'v{version}'
    return {
        'tag_name': tag,
        'body': manifest.get('notes', ''),
        'assets': [{'name': name, 'size': size,
                    'browser_download_url': f'https://github.com/{REPOSITORY}/releases/download/{tag}/{name}'}
                   for name, size in manifest.get('assets', {}).items()],
    }


def parse_version(text):
    numbers = re.findall(r'\d+', str(text))
    return tuple(int(n) for n in numbers[:4]) if numbers else ()


def is_newer(remote, local):
    return parse_version(remote) > parse_version(local)


def platform_key():
    return 'mac-arm64' if sys.platform == 'darwin' else 'windows-x64'


def pick_asset(release, key=None):
    key = key or platform_key()
    for asset in release.get('assets', []):
        name = asset.get('name', '')
        if key in name and name.lower().endswith('.zip'):
            return asset
    return None


WINDOWS_SCRIPT = r'''param([int]$ProcessId, [string]$Source, [string]$Target, [string]$Exe, [string]$Cleanup)
try { Wait-Process -Id $ProcessId -Timeout 90 -ErrorAction SilentlyContinue } catch {}
Start-Sleep -Milliseconds 800
$log = Join-Path $env:TEMP 'ReviewStudioPro-update.log'
robocopy "$Source" "$Target" /E /IS /IT /R:10 /W:1 /NP /NFL /NDL /LOG:"$log" | Out-Null
if ($LASTEXITCODE -ge 8) {
  Add-Type -AssemblyName PresentationFramework
  [System.Windows.MessageBox]::Show("更新失敗（robocopy $LASTEXITCODE）。紀錄檔：$log", "Review Studio Pro") | Out-Null
}
Start-Process -FilePath $Exe
Remove-Item -LiteralPath $Cleanup -Recurse -Force -ErrorAction SilentlyContinue
'''

MAC_SCRIPT = '''#!/bin/bash
PID="$1"; NEW="$2"; DEST="$3"; CLEANUP="$4"
while kill -0 "$PID" 2>/dev/null; do sleep 0.5; done
sleep 0.5
if ! { rm -rf "$DEST" && ditto "$NEW" "$DEST"; } 2>/dev/null; then
  osascript -e "do shell script \\"rm -rf '$DEST' && ditto '$NEW' '$DEST'\\" with administrator privileges"
fi
xattr -dr com.apple.quarantine "$DEST" 2>/dev/null
open "$DEST"
rm -rf "$CLEANUP"
'''


class ExtractWorker(QThread):
    done = Signal(str, str)   # extracted folder, error

    def __init__(self, archive, target, parent=None):
        super().__init__(parent)
        self.archive, self.target = archive, target

    def run(self):
        try:
            if sys.platform == 'darwin':
                # ditto keeps symlinks and permissions inside the .app bundle.
                subprocess.run(['ditto', '-x', '-k', self.archive, self.target], check=True)
            else:
                with zipfile.ZipFile(self.archive) as archive:
                    archive.extractall(self.target)
        except Exception as error:
            self.done.emit('', str(error))
        else:
            self.done.emit(self.target, '')


class Updater:
    def setup_updater(self):
        self.update_net = QNetworkAccessManager(self)
        self.update_reply = None
        self.update_busy = False
        self.settings_menu.addAction('檢查更新…', lambda: self.check_for_updates(silent=False))
        if getattr(sys, 'frozen', False) and '--smoke-test' not in sys.argv:
            QTimer.singleShot(4000, lambda: self.check_for_updates(silent=True))

    def update_request(self, url):
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b'User-Agent', f'ReviewStudioPro/{self.app_version}'.encode())
        # Qt 6 follows redirects by default (GitHub sends two). Setting the
        # policy attribute explicitly from PySide disables following them.
        return request

    # -- check ----------------------------------------------------------
    def check_for_updates(self, silent=True):
        if self.update_busy:
            return
        self.update_busy = True
        reply = self.update_net.get(self.update_request(LATEST_URL))
        reply.finished.connect(lambda: self.update_checked(reply, silent))

    def update_checked(self, reply, silent):
        import json
        self.update_busy = False
        reply.deleteLater()
        status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        if status == 404:
            if not silent:
                QMessageBox.information(self, '檢查更新', f'目前還沒有發布任何版本（目前 v{self.app_version}）。')
            return
        if reply.error() != QNetworkReply.NoError:
            if not silent:
                QMessageBox.warning(self, '檢查更新', f'無法連線到更新伺服器：{reply.errorString()}')
            return
        try:
            release = release_from_manifest(json.loads(bytes(reply.readAll()).decode('utf-8-sig')))
        except (ValueError, AttributeError):
            if not silent:
                QMessageBox.warning(self, '檢查更新', '更新資訊格式錯誤。')
            return
        remote = release.get('tag_name', '')
        if not is_newer(remote, self.app_version):
            if not silent:
                QMessageBox.information(self, '檢查更新', f'目前已是最新版本 v{self.app_version}。')
            return
        asset = pick_asset(release)
        if asset is None:
            if not silent:
                QMessageBox.warning(self, '檢查更新', f'新版本 {remote} 沒有這個平台的安裝檔。')
            return
        notes = (release.get('body') or '').strip()
        box = QMessageBox(self)
        box.setWindowTitle('有新版本')
        box.setText(f'Review Studio Pro {remote} 已發布（目前 v{self.app_version}）。\n要現在更新嗎？')
        if notes:
            box.setInformativeText(notes[:600])
        update = box.addButton('立即更新', QMessageBox.AcceptRole)
        box.addButton('稍後', QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is update:
            self.download_update(asset, remote)

    # -- download -------------------------------------------------------
    def download_update(self, asset, version):
        if not getattr(sys, 'frozen', False):
            QMessageBox.information(self, '更新', '目前是開發版，無法自動更新。')
            return
        folder = Path(tempfile.mkdtemp(prefix='ReviewStudioPro-update-'))
        archive = folder / asset['name']
        handle = archive.open('wb')
        progress = QProgressDialog(f'正在下載 {version}…', '取消', 0, 100, self)
        progress.setWindowTitle('更新')
        progress.setMinimumDuration(0)
        progress.setValue(0)
        reply = self.update_net.get(self.update_request(asset['browser_download_url']))
        self.update_reply = reply
        reply.readyRead.connect(lambda: handle.write(bytes(reply.readAll())))

        def advance(received, total):
            total = total if total > 0 else asset.get('size', 0)
            if total:
                progress.setValue(min(99, int(received * 100 / total)))
        reply.downloadProgress.connect(advance)
        progress.canceled.connect(reply.abort)

        def finished():
            handle.write(bytes(reply.readAll()))
            handle.close()
            progress.close()
            reply.deleteLater()
            self.update_reply = None
            if reply.error() != QNetworkReply.NoError:
                if reply.error() != QNetworkReply.OperationCanceledError:
                    QMessageBox.warning(self, '更新', f'下載失敗：{reply.errorString()}')
                return
            if asset.get('size') and archive.stat().st_size != asset['size']:
                QMessageBox.warning(self, '更新', '下載的檔案不完整，請再試一次。')
                return
            self.extract_update(archive, folder)
        reply.finished.connect(finished)

    def extract_update(self, archive, folder):
        progress = QProgressDialog('正在解壓縮…', None, 0, 0, self)
        progress.setWindowTitle('更新')
        progress.setMinimumDuration(0)
        progress.show()
        worker = ExtractWorker(str(archive), str(folder / 'extract'), self)

        def done(target, error):
            progress.close()
            worker.deleteLater()
            if error:
                QMessageBox.warning(self, '更新', f'解壓縮失敗：{error}')
                return
            self.install_update(Path(target), folder)
        worker.done.connect(done)
        worker.start()

    # -- install --------------------------------------------------------
    def install_update(self, extracted, folder):
        if not self.production_can_close():
            QMessageBox.information(self, '更新', '請先停止錄影或等待合併完成，再重新檢查更新。')
            return
        try:
            if sys.platform == 'darwin':
                new_app = next(extracted.rglob('ReviewStudioPro.app'))
                bundle = Path(sys.executable).resolve().parents[2]
                script = folder / 'apply-update.sh'
                script.write_text(MAC_SCRIPT, encoding='utf-8', newline='\n')
                subprocess.Popen(['/bin/bash', str(script), str(os.getpid()), str(new_app),
                                  str(bundle), str(folder)], start_new_session=True)
            else:
                exe = next(extracted.rglob('ReviewStudioPro.exe'))
                target = Path(sys.executable).resolve().parent
                script = folder / 'apply-update.ps1'
                script.write_text(WINDOWS_SCRIPT, encoding='utf-8-sig')
                flags = 0x00000008 | 0x00000200 | 0x08000000  # detached, new group, no window
                subprocess.Popen(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                                  '-WindowStyle', 'Hidden', '-File', str(script),
                                  '-ProcessId', str(os.getpid()), '-Source', str(exe.parent),
                                  '-Target', str(target), '-Exe', str(target / exe.name),
                                  '-Cleanup', str(folder)], creationflags=flags, close_fds=True)
        except Exception as error:
            QMessageBox.warning(self, '更新', f'無法啟動更新程序：{error}')
            return
        QMessageBox.information(self, '更新', '程式將關閉並完成更新，稍後會自動重新開啟。')
        self.close()
