import subprocess
import tempfile
from pathlib import Path

import av
import imageio_ffmpeg
from PySide6.QtCore import QSize, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtMultimedia import (
    QAudioInput, QMediaCaptureSession, QMediaDevices, QMediaFormat, QMediaPlayer,
    QMediaRecorder, QWindowCapture,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox,
    QMenu, QProgressDialog, QPushButton, QSlider, QStyle, QToolButton, QVBoxLayout, QWidget,
)


def scaled_size(width, height, percent):
    return tuple(max(2, round(value * percent / 200) * 2) for value in (width, height))


def transport_icon(style, standard, color='#dce7f4'):
    pixmap = style.standardIcon(standard).pixmap(QSize(16, 16))
    with QPainter(pixmap) as painter:
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        painter.fillRect(pixmap.rect(), QColor(color))
    return QIcon(pixmap)


def resolution_choices():
    combo = QComboBox()
    for percent in (100, 80, 60, 50, 40):
        combo.addItem(f'{percent}%', percent)
    return combo


def merge_videos(paths, destination, percent, progress=None):
    executable = imageio_ffmpeg.get_ffmpeg_exe()
    destination = Path(destination).resolve()
    if destination in [Path(path).resolve() for path in paths]:
        raise ValueError('輸出檔不可覆蓋來源影片。')

    def ffmpeg(*args):
        result = subprocess.run(
            [executable, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', *args],
            capture_output=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        if result.returncode:
            raise RuntimeError(result.stderr.decode('utf-8', errors='replace').strip())

    with tempfile.TemporaryDirectory(prefix='review-merge-', dir=destination.parent) as folder:
        work = Path(folder)
        segments = []
        for index, path in enumerate(paths):
            with Path(path).open('rb') as source:
                with av.open(source, metadata_errors='replace') as media:
                    if not media.streams.video:
                        raise ValueError(f'檔案沒有影片軌：{Path(path).name}')
                    video = media.streams.video[0]
                    if index == 0:
                        width, height = scaled_size(video.width, video.height, percent)
                    audio = bool(media.streams.audio)
                    duration = float(video.duration * video.time_base) if video.duration else None
            segment = work / f'clip-{index}.mp4'
            segments.append(f"file '{segment.name}'")
            inputs = [] if audio else ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']
            audio_map = '0:a:0' if audio else '1:a:0'
            vf = (f'scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,'
                  f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30')
            if duration:
                vf += ',tpad=stop_mode=clone:stop_duration=0.1'
            limit = ['-t', f'{duration:.9f}'] if duration else ['-shortest']
            ffmpeg('-i', str(path), *inputs, '-map', '0:v:0', '-map', audio_map,
                   '-vf', vf, '-af', 'apad', *limit, '-c:v', 'libx264',
                   '-preset', 'fast', '-crf', '19', '-threads', '2', '-bf', '0', '-pix_fmt', 'yuv420p',
                   '-c:a', 'aac', '-ar', '48000', '-ac', '2', str(segment))
            if progress:
                progress(index + 1)
        manifest = work / 'clips.txt'
        manifest.write_text('\n'.join(segments) + '\n', encoding='ascii')
        merged = work / 'merged.mp4'
        ffmpeg('-f', 'concat', '-safe', '1', '-i', str(manifest),
               '-c', 'copy', '-movflags', '+faststart', str(merged))
        merged.replace(destination)
        if progress:
            progress(len(paths) + 1)


class MergeWorker(QThread):
    result = Signal(str)
    progress = Signal(int)

    def __init__(self, paths, output, percent, parent):
        super().__init__(parent)
        self.paths, self.output, self.percent = paths, output, percent

    def run(self):
        try:
            merge_videos(self.paths, self.output, self.percent, self.progress.emit)
        except Exception as error:
            self.result.emit(str(error))
        else:
            self.result.emit('')


class MergeList(QListWidget):
    def __init__(self, playlist, paths):
        super().__init__()
        self.playlist, self.paths = playlist, paths
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDragDropOverwriteMode(False)

    def add_paths(self, paths):
        for path in paths:
            item = QListWidgetItem(Path(path).name)
            item.setData(Qt.UserRole, path)
            item.setToolTip(path)
            self.addItem(item)

    def dragEnterEvent(self, event):
        if event.source() is self.playlist:
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.source() is self.playlist:
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.source() is self.playlist:
            self.add_paths(self.paths())
            event.setDropAction(Qt.CopyAction)
            event.accept()
        elif event.source() is self:
            event.setDropAction(Qt.MoveAction)
            super().dropEvent(event)
        else:
            event.ignore()


class ProductionTools:
    def setup_production_tools(self):
        self.merge_worker = None
        self.merge_dialog = None
        self.playlist_list.setDragEnabled(True)
        self.playlist_list.setDefaultDropAction(Qt.CopyAction)
        style = self.style()
        volume_row = QHBoxLayout()
        playback_row = QHBoxLayout()
        options_row = QHBoxLayout()
        self.transport_row.addLayout(volume_row,0,0,Qt.AlignLeft)
        self.transport_row.addLayout(playback_row,0,1,Qt.AlignCenter)
        self.transport_row.addLayout(options_row,0,2,Qt.AlignRight)
        playback_row.setSpacing(10)

        def control(label, callback, icon, group):
            button = QToolButton()
            button.setText(label)
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.setIcon(transport_icon(style, icon))
            button.clicked.connect(callback)
            group.addWidget(button)
            return button

        volume = QSlider(Qt.Horizontal)
        volume.setRange(0, 100)
        volume.setValue(round(self.audio.volume() * 100))
        volume.setFixedWidth(72)
        volume.setAccessibleName('播放音量')
        volume.setToolTip('播放音量')
        volume.valueChanged.connect(lambda value: self.audio.setVolume(value / 100))
        mute = control('靜音／取消靜音', lambda: self.audio.setMuted(not self.audio.isMuted()),
                       QStyle.SP_MediaVolume, volume_row)
        volume_icon = transport_icon(style, QStyle.SP_MediaVolume)
        muted_icon = transport_icon(style, QStyle.SP_MediaVolumeMuted)
        self.audio.mutedChanged.connect(lambda muted: mute.setIcon(muted_icon if muted else volume_icon))
        volume_row.addWidget(volume)
        control('倒退 5 秒', lambda: self.seek_relative(-5000), QStyle.SP_MediaSeekBackward, playback_row)
        play = control('播放／暫停', self.toggle, QStyle.SP_MediaPlay, playback_row)
        play.setObjectName('playControl')
        play.setMinimumSize(42, 34)
        play_icon = transport_icon(style, QStyle.SP_MediaPlay, '#131c2a')
        pause_icon = transport_icon(style, QStyle.SP_MediaPause, '#131c2a')
        play.setIcon(play_icon)
        self.player.playbackStateChanged.connect(lambda state: play.setIcon(
            pause_icon if state == QMediaPlayer.PlayingState else play_icon))
        control('快進 5 秒', lambda: self.seek_relative(5000), QStyle.SP_MediaSeekForward, playback_row)
        more = QToolButton()
        more.setText('更多')
        more.setToolTip('播放選項')
        more.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(more)
        menu.addAction('上一片', lambda: self.change_video(-1))
        menu.addAction('下一片', lambda: self.change_video(1))
        menu.addAction('上一格', lambda: self.step(-1))
        menu.addAction('下一格', lambda: self.step(1))
        menu.addSeparator()
        menu.addAction(self.playlist_dock.toggleViewAction())
        self.review_panel_toggle=menu.addAction('審片面板', self.toggle_work_panel)
        self.review_panel_toggle.setCheckable(True)
        more.setMenu(menu)
        options_row.addWidget(more)
        self.work_panel.hide()
        self.work_sizes = [560, 190]
        export_menu = self.menuBar().addMenu('輸出')
        export_menu.addAction('合併影片', self.show_merge_dialog)
        self.recorder = None
        self.countdown_remaining = 0
        self.countdown_timer = QTimer(self)
        self.countdown_timer.setInterval(1000)
        self.countdown_timer.timeout.connect(self.advance_record_countdown)
        self.countdown_cancel = QShortcut(QKeySequence('Esc'), self)
        self.countdown_cancel.setEnabled(False)
        self.countdown_cancel.activated.connect(self.cancel_record_countdown)
        recording_panel = QWidget()
        recording_panel.setObjectName('recordingPanel')
        recording_row = QHBoxLayout(recording_panel)
        recording_row.setContentsMargins(8,3,3,3)
        recording_row.setSpacing(5)
        options_row.addWidget(recording_panel)
        self.record_indicator = QLabel()
        self.record_indicator.setFixedSize(8,8)
        recording_row.addWidget(self.record_indicator)
        self.record_elapsed = QLabel('00:00')
        recording_row.addWidget(self.record_elapsed)
        self.record_action = control('開始錄影', self.toggle_recording,
                                     QStyle.SP_MediaStop, recording_row)
        self.record_action.setObjectName('recordControl')
        self.record_pause_action = control('暫停錄影', self.toggle_record_pause,
                                           QStyle.SP_MediaPause, recording_row)
        self.record_pause_action.setObjectName('recordPauseControl')
        self.record_action.setFixedSize(32,30)
        self.record_pause_action.setFixedSize(32,30)
        self.record_state_changed(QMediaRecorder.StoppedState)

    def setup_recording(self):
        recording = QMediaCaptureSession(self)
        self.window_capture = QWindowCapture(self)
        self.record_audio = QAudioInput(self)
        self.recorder = QMediaRecorder(self)
        self.capture_session = recording
        recording.setWindowCapture(self.window_capture)
        recording.setRecorder(self.recorder)
        self.recorder.recorderStateChanged.connect(self.record_state_changed)
        self.recorder.durationChanged.connect(self.record_duration_changed)
        self.recorder.errorOccurred.connect(lambda _, message: self.recording_error(message))
        self.window_capture.errorOccurred.connect(lambda _, message: self.recording_error(message))

    def toggle_work_panel(self):
        if self.work_panel.isHidden():
            self.show_work_panel()
            self.begin_review()
        else:
            self.work_sizes = self.work_split.sizes()
            self.work_panel.hide()
            self.review_panel_toggle.setChecked(False)

    def show_work_panel(self):
        if self.work_panel.isHidden():
            self.work_panel.show()
            self.work_split.setSizes(self.work_sizes)
        self.review_panel_toggle.setChecked(True)

    def selected_media(self):
        return [self.playlist_paths[row] for row in sorted(
            self.playlist_list.row(item) for item in self.playlist_list.selectedItems()
        )]

    def show_merge_dialog(self):
        if self.merge_dialog is not None:
            self.merge_dialog.raise_()
            return
        dialog = QDialog(self)
        self.merge_dialog = dialog
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.destroyed.connect(lambda: setattr(self, 'merge_dialog', None))
        dialog.setWindowTitle('合併影片')
        dialog.resize(480, 380)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel('從播放清單拖入影片，或加入已選取項目。上下拖曳調整順序。'))
        clips = MergeList(self.playlist_list, self.selected_media)
        clips.add_paths(self.selected_media())
        layout.addWidget(clips)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        add = QPushButton('加入選取項目')
        add.clicked.connect(lambda: clips.add_paths(self.selected_media()))
        controls.addWidget(add)
        remove = QPushButton('移除')
        remove.clicked.connect(lambda: clips.takeItem(clips.currentRow()) if clips.currentRow() >= 0 else None)
        controls.addWidget(remove)
        for label, delta in [('上移', -1), ('下移', 1)]:
            def move(checked=False, offset=delta):
                index = clips.currentRow()
                if index >= 0 and 0 <= index + offset < clips.count():
                    clips.insertItem(index + offset, clips.takeItem(index))
                    clips.setCurrentRow(index + offset)
            button = QPushButton(label)
            button.clicked.connect(move)
            controls.addWidget(button)
        form = QFormLayout()
        layout.addLayout(form)
        scale = resolution_choices()
        form.addRow('輸出解析度比例', scale)
        save = QPushButton('輸出 MP4')
        layout.addWidget(save)

        def start():
            if self.merge_worker is not None:
                return
            if clips.count() < 2:
                QMessageBox.warning(dialog, '合併影片', '請加入至少兩支影片。')
                return
            path, _ = QFileDialog.getSaveFileName(dialog, '合併影片', '合併影片.mp4', 'MP4 (*.mp4)')
            if not path:
                return
            if not path.lower().endswith('.mp4'):
                path += '.mp4'
            paths = [clips.item(i).data(Qt.UserRole) for i in range(clips.count())]
            worker = MergeWorker(paths, path, scale.currentData(), self)
            self.merge_worker = worker
            self.player.pause()
            dialog.close()
            progress = QProgressDialog('正在處理第 1 支影片…', '', 0, len(paths) + 1, self)
            progress.setWindowTitle('合併影片')
            progress.setWindowModality(Qt.WindowModal)
            progress.setWindowFlag(Qt.WindowCloseButtonHint, False)
            progress.setCancelButton(None)
            progress.setAutoClose(False)
            progress.setAutoReset(False)
            progress.setMinimumDuration(0)
            progress.setValue(0)
            progress.show()
            progress.raise_()

            def update_progress(done):
                progress.setValue(done)
                if done < len(paths):
                    progress.setLabelText(f'正在處理第 {done + 1} 支影片，共 {len(paths)} 支…')
                else:
                    progress.setLabelText('正在寫入合併影片…')

            def report(error):
                progress.close()
                progress.deleteLater()
                if error:
                    QMessageBox.warning(self, '合併失敗', error)
                else:
                    QMessageBox.information(self, '已輸出影片', path)

            worker.result.connect(report)
            worker.progress.connect(update_progress)
            worker.finished.connect(lambda: setattr(self, 'merge_worker', None))
            worker.finished.connect(worker.deleteLater)
            worker.start()

        save.clicked.connect(start)
        dialog.show()

    def toggle_recording(self):
        if self.countdown_remaining:
            self.cancel_record_countdown()
            return
        if self.recorder is not None and self.recorder.recorderState() != QMediaRecorder.StoppedState:
            self.recorder.stop()
            self.window_capture.stop()
            return
        dialog = QDialog(self)
        dialog.setWindowTitle('錄製操作視窗')
        layout = QFormLayout(dialog)
        inputs = QComboBox()
        inputs.addItem('不錄音', None)
        default = QMediaDevices.defaultAudioInput()
        for device in QMediaDevices.audioInputs():
            inputs.addItem(device.description(), device)
            if device.id() == default.id():
                inputs.setCurrentIndex(inputs.count() - 1)
        scale = resolution_choices()
        layout.addRow('音訊輸入（麥克風或本機混音裝置）', inputs)
        layout.addRow('輸出解析度比例', scale)
        start = QPushButton('選擇儲存位置並開始錄影')
        layout.addRow(start)
        start.clicked.connect(dialog.accept)
        if not dialog.exec():
            return
        output, _ = QFileDialog.getSaveFileName(self, '儲存錄影', 'ReviewStudioPro.mp4', 'MP4 (*.mp4)')
        if not output:
            return
        if not output.lower().endswith('.mp4'):
            output += '.mp4'
        if self.recorder is None:
            self.setup_recording()
        windows = [window for window in QWindowCapture.capturableWindows()
                   if window.description() == self.windowTitle()]
        if not windows:
            QMessageBox.warning(self, '無法錄影', '找不到操作視窗。Mac 請確認已允許螢幕錄製權限。')
            return
        device = inputs.currentData()
        if device is not None:
            self.record_audio.setDevice(device)
        self.capture_session.setAudioInput(self.record_audio if device is not None else None)
        media_format = QMediaFormat(QMediaFormat.MPEG4)
        media_format.setVideoCodec(QMediaFormat.VideoCodec.H264)
        if device is not None:
            media_format.setAudioCodec(QMediaFormat.AudioCodec.AAC)
        self.recorder.setMediaFormat(media_format)
        ratio = self.devicePixelRatioF()
        size = self.frameGeometry().size()
        self.recorder.setVideoResolution(QSize(*scaled_size(
            size.width() * ratio, size.height() * ratio, scale.currentData())))
        self.recorder.setOutputLocation(QUrl.fromLocalFile(output))
        self.window_capture.setWindow(windows[0])
        self.countdown_remaining = 3
        self.canvas.countdown = 3
        self.canvas.update()
        self.countdown_cancel.setEnabled(True)
        self.record_action.setToolTip('取消倒數（Esc）')
        self.record_action.setAccessibleName('取消倒數')
        self.countdown_timer.start()

    def advance_record_countdown(self):
        self.countdown_remaining -= 1
        self.canvas.countdown = self.countdown_remaining
        self.canvas.update()
        if self.countdown_remaining:
            return
        self.countdown_timer.stop()
        self.countdown_cancel.setEnabled(False)
        # Put the final clean canvas on screen before starting the capture.
        self.canvas.repaint()
        self.window_capture.start()
        if self.window_capture.isActive():
            self.recorder.record()
        else:
            self.record_state_changed(QMediaRecorder.StoppedState)

    def cancel_record_countdown(self):
        self.countdown_timer.stop()
        self.countdown_remaining = 0
        self.canvas.countdown = 0
        self.canvas.update()
        self.countdown_cancel.setEnabled(False)
        self.record_state_changed(QMediaRecorder.StoppedState)

    def toggle_record_pause(self):
        if self.recorder is None:
            return
        state = self.recorder.recorderState()
        if state == QMediaRecorder.RecordingState:
            self.recorder.pause()
        elif state == QMediaRecorder.PausedState:
            self.recorder.record()

    def record_state_changed(self, state):
        active = state != QMediaRecorder.StoppedState
        paused = state == QMediaRecorder.PausedState
        self.record_action.setText('停止錄影' if active else '開始錄影')
        label = self.record_action.text()
        self.record_action.setToolTip(label)
        self.record_action.setAccessibleName(label)
        if active:
            self.record_action.setIcon(transport_icon(self.style(), QStyle.SP_MediaStop, '#ff8c9b'))
        else:
            pixmap = QPixmap(16, 16)
            pixmap.fill(Qt.transparent)
            with QPainter(pixmap) as painter:
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor('#ff596d'))
                painter.drawEllipse(3, 3, 10, 10)
            self.record_action.setIcon(QIcon(pixmap))
        self.record_pause_action.setEnabled(active)
        action = '繼續錄影' if paused else '暫停錄影'
        self.record_pause_action.setToolTip(action)
        self.record_pause_action.setAccessibleName(action)
        self.record_pause_action.setIcon(transport_icon(
            self.style(), QStyle.SP_MediaPlay if paused else QStyle.SP_MediaPause))
        self.record_elapsed.setVisible(active)
        self.record_elapsed.setStyleSheet('background:transparent; font-family:monospace;')
        color = '#ffbe55' if paused else '#ff5454' if active else '#89919c'
        label = '錄影已暫停' if paused else '錄影中' if active else '未錄影'
        self.record_indicator.setStyleSheet(f'background: {color}; border-radius: 4px;')
        self.record_indicator.setToolTip(label)
        self.record_indicator.setAccessibleName(label)
        if not active:
            self.record_elapsed.setText('00:00')

    def record_duration_changed(self, milliseconds):
        seconds = milliseconds // 1000
        self.record_elapsed.setText(f'{seconds // 60:02}:{seconds % 60:02}')

    def recording_error(self, message):
        self.recorder.stop()
        self.window_capture.stop()
        self.statusBar().showMessage(f'錄影失敗：{message}', 12000)

    def production_can_close(self):
        if self.countdown_remaining:
            self.cancel_record_countdown()
        if self.merge_worker is not None or (
            self.recorder is not None and self.recorder.recorderState() != QMediaRecorder.StoppedState
        ):
            self.statusBar().showMessage('請等待合併完成或先停止錄影。', 5000)
            return False
        return True
