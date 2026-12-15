"""Recording mode: preparation bar, draggable camera picture-in-picture and
save notification.

The recorder captures the application window, so the camera preview is drawn
inside the window as a movable overlay and ends up in the recording.
"""
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QImage, QPainter, QPainterPath, QPen
from PySide6.QtMultimedia import QCamera, QCameraDevice, QMediaCaptureSession, QMediaDevices, QVideoSink
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QToolButton, QWidget,
)

from transport import RECORD_RED, PAUSED_AMBER, glyph

PIP_WIDTHS = {'小': 200, '中': 300, '大': 420}
PIP_MARGIN = 12
PIP_MIN_WIDTH = 160
PIP_HANDLE = 16


class CameraPip(QWidget):
    """Rounded camera preview the user can drag anywhere in the window."""

    def __init__(self, window):
        super().__init__(window)
        self.setObjectName('cameraPip')
        self.studio = window
        settings = window.settings
        self.frame = QImage()
        self.aspect = 16 / 9
        self.mirror = str(settings.value('record/mirror', 'true')).lower() == 'true'
        self.size_name = str(settings.value('record/pip_size', '中'))
        if self.size_name not in PIP_WIDTHS:
            self.size_name = '中'
        self.pip_width = float(settings.value('record/pip_width', PIP_WIDTHS[self.size_name]))
        self.resizing = None
        self.hovered = False
        self.size_changed = None
        self.setMouseTracking(True)
        self.rel = QPointF(float(settings.value('record/pip_x', 1.0)), float(settings.value('record/pip_y', 1.0)))
        self.camera = None
        self.drag_offset = None
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self.on_video_frame)
        self.session = QMediaCaptureSession(self)
        self.session.setVideoSink(self.sink)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip('拖曳移動鏡頭位置，拖曳四個角縮放大小')
        self.hide()
        window.installEventFilter(self)
        self.apply_size()

    # -- camera ---------------------------------------------------------
    def start(self, device):
        self.stop()
        self.camera = QCamera(device, self)
        self.camera.errorOccurred.connect(lambda _error, message: self.studio.statusBar().showMessage(
            f'攝影機無法啟動：{message}（Windows 請確認「設定 → 隱私權 → 相機」已允許桌面應用程式）', 12000))
        self.session.setCamera(self.camera)
        self.camera.start()
        self.show()
        self.raise_()

    def stop(self):
        if self.camera is not None:
            self.camera.stop()
            self.session.setCamera(None)
            self.camera.deleteLater()
            self.camera = None
        self.frame = QImage()
        self.hide()

    def on_video_frame(self, frame):
        image = frame.toImage()
        if not image.isNull():
            self.show_image(image)

    def show_image(self, image):
        self.frame = image
        aspect = image.width() / max(1, image.height())
        if abs(aspect - self.aspect) > 0.01:
            self.aspect = aspect
            self.apply_size()
        self.update()

    # -- geometry -------------------------------------------------------
    def set_size_name(self, name):
        self.size_name = name
        self.studio.settings.setValue('record/pip_size', name)
        self.set_width(PIP_WIDTHS[name])

    def max_width(self):
        area = self.studio.rect()
        return max(PIP_MIN_WIDTH, min(area.width() - 2 * PIP_MARGIN,
                                      (area.height() - 2 * PIP_MARGIN) * self.aspect))

    def set_width(self, width):
        self.pip_width = float(width)
        self.studio.settings.setValue('record/pip_width', self.pip_width)
        self.apply_size()
        if self.size_changed:
            self.size_changed(self.width())

    def set_mirror(self, mirror):
        self.mirror = mirror
        self.studio.settings.setValue('record/mirror', 'true' if mirror else 'false')
        self.update()

    def apply_size(self):
        width = round(min(max(PIP_MIN_WIDTH, self.pip_width), self.max_width()))
        self.resize(width, round(width / self.aspect))
        self.place_from_rel()

    def free_space(self):
        area = self.studio.rect()
        return (max(0, area.width() - self.width() - 2 * PIP_MARGIN),
                max(0, area.height() - self.height() - 2 * PIP_MARGIN))

    def place_from_rel(self):
        free_x, free_y = self.free_space()
        self.move(round(PIP_MARGIN + free_x * min(1, max(0, self.rel.x()))),
                  round(PIP_MARGIN + free_y * min(1, max(0, self.rel.y()))))

    def clamp(self, point):
        area = self.studio.rect()
        x = min(max(PIP_MARGIN, point.x()), area.width() - self.width() - PIP_MARGIN)
        y = min(max(PIP_MARGIN, point.y()), area.height() - self.height() - PIP_MARGIN)
        return QPoint(max(0, x), max(0, y))

    def remember_position(self):
        free_x, free_y = self.free_space()
        self.rel = QPointF((self.x() - PIP_MARGIN) / free_x if free_x else 0,
                           (self.y() - PIP_MARGIN) / free_y if free_y else 0)
        self.studio.settings.setValue('record/pip_x', self.rel.x())
        self.studio.settings.setValue('record/pip_y', self.rel.y())

    def eventFilter(self, watched, event):
        if watched is self.studio and event.type() == QEvent.Resize:
            self.apply_size()
        return False

    def corner_at(self, pos):
        """0 top-left, 1 top-right, 2 bottom-right, 3 bottom-left."""
        left = pos.x() <= PIP_HANDLE
        right = pos.x() >= self.width() - PIP_HANDLE
        top = pos.y() <= PIP_HANDLE
        bottom = pos.y() >= self.height() - PIP_HANDLE
        if top and left:
            return 0
        if top and right:
            return 1
        if bottom and right:
            return 2
        if bottom and left:
            return 3
        return None

    def corner_cursor(self, corner):
        if corner is None:
            return Qt.OpenHandCursor
        return Qt.SizeFDiagCursor if corner in (0, 2) else Qt.SizeBDiagCursor

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        self.raise_()
        corner = self.corner_at(event.position())
        if corner is not None:
            geometry = self.geometry()
            anchors = [geometry.bottomRight(), geometry.bottomLeft(), geometry.topLeft(), geometry.topRight()]
            self.resizing = (corner, QPointF(anchors[corner]) + QPointF(1 if corner in (0, 3) else 0,
                                                                        1 if corner in (0, 1) else 0))
            return
        self.drag_offset = event.position().toPoint()
        self.setCursor(Qt.ClosedHandCursor)

    def resize_to(self, global_point):
        corner, anchor = self.resizing
        point = QPointF(self.studio.mapFromGlobal(global_point.toPoint()))
        width = max(abs(point.x() - anchor.x()), abs(point.y() - anchor.y()) * self.aspect)
        area = self.studio.rect()
        # Keep the opposite corner fixed and the whole preview inside the window.
        room_x = anchor.x() - PIP_MARGIN if corner in (0, 3) else area.width() - PIP_MARGIN - anchor.x()
        room_y = anchor.y() - PIP_MARGIN if corner in (0, 1) else area.height() - PIP_MARGIN - anchor.y()
        width = min(width, room_x, room_y * self.aspect)
        width = round(max(PIP_MIN_WIDTH, width))
        height = round(width / self.aspect)
        x = anchor.x() - width if corner in (0, 3) else anchor.x()
        y = anchor.y() - height if corner in (0, 1) else anchor.y()
        self.setGeometry(round(x), round(y), width, height)

    def mouseMoveEvent(self, event):
        if self.resizing is not None:
            self.resize_to(event.globalPosition())
        elif self.drag_offset is not None:
            target = self.mapToParent(event.position().toPoint()) - self.drag_offset
            self.move(self.clamp(target))
        else:
            self.setCursor(self.corner_cursor(self.corner_at(event.position())))

    def mouseReleaseEvent(self, event):
        if self.resizing is not None:
            self.resizing = None
            self.pip_width = float(self.width())
            self.studio.settings.setValue('record/pip_width', self.pip_width)
            self.remember_position()
            if self.size_changed:
                self.size_changed(self.width())
        elif self.drag_offset is not None:
            self.drag_offset = None
            self.remember_position()
        self.setCursor(self.corner_cursor(self.corner_at(event.position())))

    def enterEvent(self, event):
        self.hovered = True
        self.update()

    def leaveEvent(self, event):
        self.hovered = False
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            path = QPainterPath()
            path.addRoundedRect(rect, 14, 14)
            p.setClipPath(path)
            p.fillRect(rect, QColor('#111216'))
            if self.frame.isNull():
                p.setPen(QColor('#a9adb6'))
                p.drawText(rect, Qt.AlignCenter, '啟動攝影機中…')
            else:
                image = self.frame.mirrored(True, False) if self.mirror else self.frame
                scale = max(rect.width() / image.width(), rect.height() / image.height())
                w, h = image.width() * scale, image.height() * scale
                p.drawImage(QRectF(rect.center().x() - w / 2, rect.center().y() - h / 2, w, h), image)
            p.setClipping(False)
            p.setPen(QPen(QColor(255, 255, 255, 210), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(rect, 14, 14)
            if self.hovered or self.resizing is not None:
                # Corner marks hint that the preview can be resized.
                p.setPen(QPen(QColor('#ffffff'), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                inset, arm = 7, 14
                r = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
                for cx, cy, dx, dy in ((r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1),
                                       (r.right(), r.bottom(), -1, -1), (r.left(), r.bottom(), 1, -1)):
                    p.drawPolyline([QPointF(cx, cy + dy * arm), QPointF(cx, cy), QPointF(cx + dx * arm, cy)])


class RecordBar(QWidget):
    """Floating recording bar at the top of the video canvas."""

    def __init__(self, canvas, studio):
        super().__init__(canvas)
        self.setObjectName('recordBar')
        self.canvas = canvas
        self.studio = studio
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 10, 8)
        row.setSpacing(8)

        self.prep = QWidget(self)
        prep = QHBoxLayout(self.prep)
        prep.setContentsMargins(0, 0, 0, 0)
        prep.setSpacing(8)
        title = QLabel('● 錄製模式', self.prep)
        title.setObjectName('recordTitle')
        prep.addWidget(title)

        def caption(text):
            label = QLabel(text, self.prep)
            label.setObjectName('caption')
            prep.addWidget(label)

        caption('麥克風')
        self.audio = QComboBox(self.prep)
        self.audio.setMinimumWidth(130)
        self.audio.setMaximumWidth(210)
        prep.addWidget(self.audio)
        caption('攝影機')
        self.camera = QComboBox(self.prep)
        self.camera.setMinimumWidth(130)
        self.camera.setMaximumWidth(210)
        prep.addWidget(self.camera)
        caption('小窗')
        self.sizes = QButtonGroup(self.prep)
        self.size_buttons = {}
        for name in PIP_WIDTHS:
            button = QToolButton(self.prep)
            button.setText(name)
            button.setCheckable(True)
            button.setObjectName('segment')
            button.setFixedSize(30, 28)
            self.sizes.addButton(button)
            self.size_buttons[name] = button
            prep.addWidget(button)
        self.mirror = QToolButton(self.prep)
        self.mirror.setText('鏡像')
        self.mirror.setCheckable(True)
        self.mirror.setObjectName('segment')
        self.mirror.setFixedHeight(28)
        self.mirror.setToolTip('左右鏡像鏡頭畫面（錄影也會是鏡像）')
        prep.addWidget(self.mirror)
        caption('解析度')
        self.scale = QComboBox(self.prep)
        for percent in (100, 80, 60, 50, 40):
            self.scale.addItem(f'{percent}%', percent)
        prep.addWidget(self.scale)
        self.folder = QToolButton(self.prep)
        self.folder.setIcon(glyph('folder', 16, 16))
        self.folder.setFixedSize(30, 28)
        prep.addWidget(self.folder)
        self.cancel = QPushButton('取消', self.prep)
        self.cancel.setFixedHeight(30)
        prep.addWidget(self.cancel)
        self.start = QPushButton('開始錄影', self.prep)
        self.start.setObjectName('startRecord')
        self.start.setIcon(glyph('record', 14, 14, RECORD_RED))
        self.start.setFixedHeight(30)
        prep.addWidget(self.start)
        row.addWidget(self.prep)

        self.rec = QWidget(self)
        rec = QHBoxLayout(self.rec)
        rec.setContentsMargins(0, 0, 0, 0)
        rec.setSpacing(8)
        self.rec_dot = QLabel('●', self.rec)
        self.rec_time = QLabel('00:00', self.rec)
        self.rec_time.setObjectName('recTime')
        rec.addWidget(self.rec_dot)
        rec.addWidget(self.rec_time)
        self.pause = QToolButton(self.rec)
        self.pause.setFixedSize(30, 28)
        rec.addWidget(self.pause)
        self.stop = QPushButton('停止', self.rec)
        self.stop.setObjectName('stopRecord')
        self.stop.setIcon(glyph('stop', 12, 12, RECORD_RED))
        self.stop.setFixedHeight(30)
        rec.addWidget(self.stop)
        row.addWidget(self.rec)

        self.setStyleSheet("""
            QWidget { background: transparent; color: #eceef2; }
            QLabel#recordTitle { color: #ff6b61; font-weight: 600; }
            QLabel#caption { color: #a9adb6; font-size: 12px; }
            QLabel#recTime { font-family: monospace; font-size: 14px; font-weight: 600; }
            QComboBox { background: #23252c; border: 1px solid #3d3f47; border-radius: 6px; padding: 4px 8px; }
            QToolButton { background: #23252c; border: 1px solid #3d3f47; border-radius: 6px; padding: 0 8px; }
            QToolButton:hover { background: #2e323c; }
            QToolButton:checked { background: #e4e7ed; color: #17191f; border-color: #e4e7ed; }
            QPushButton { background: #30323b; border: 1px solid #3d3f47; border-radius: 7px; padding: 0 12px; }
            QPushButton:hover { background: #3b3e49; }
            QPushButton#startRecord, QPushButton#stopRecord { background: #ffffff; color: #17191f; border-color: #ffffff; font-weight: 600; }
            QPushButton#startRecord:hover, QPushButton#stopRecord:hover { background: #f0f1f4; }
            QPushButton:disabled, QComboBox:disabled, QToolButton:disabled { color: #6c7280; }
        """)
        canvas.installEventFilter(self)
        self.set_state('prep')
        self.hide()

    def set_state(self, state, paused=False):
        recording = state == 'recording'
        self.prep.setVisible(not recording)
        self.rec.setVisible(recording)
        counting = state == 'countdown'
        for widget in (self.audio, self.camera, self.mirror, self.scale, self.folder, self.start,
                       *self.size_buttons.values()):
            widget.setEnabled(not counting)
        self.cancel.setText('取消倒數' if counting else '取消')
        if recording:
            color = PAUSED_AMBER if paused else RECORD_RED
            self.rec_dot.setStyleSheet(f'color: {color.name()};')
            self.pause.setIcon(glyph('play' if paused else 'pause', 14, 14))
            tip = '繼續錄影（F10）' if paused else '暫停錄影（F10）'
            self.pause.setToolTip(tip)
            self.pause.setAccessibleName(tip)
        self.adjustSize()
        self.reposition()

    def sync_size(self, width):
        """Light the preset button matching the preview width, if any."""
        self.sizes.setExclusive(False)
        for name, button in self.size_buttons.items():
            button.setChecked(abs(PIP_WIDTHS[name] - width) <= 1)
        self.sizes.setExclusive(True)

    def set_time(self, text):
        self.rec_time.setText(text)

    def eventFilter(self, watched, event):
        if watched is self.canvas and event.type() == QEvent.Resize:
            self.reposition()
        return False

    def reposition(self):
        width = min(self.sizeHint().width(), self.canvas.width() - 16)
        self.resize(width, self.sizeHint().height())
        self.move(round((self.canvas.width() - width) / 2), 14)
        self.raise_()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(255, 255, 255, 30), 1))
            p.setBrush(QColor(36, 34, 40, 225))
            radius = self.height() / 2
            p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), radius, radius)


class SavedToast(QWidget):
    """Small notice after a recording is saved, with a shortcut to the folder."""

    def __init__(self, window):
        super().__init__(window)
        self.studio = window
        self.path = None
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 10, 10, 10)
        row.setSpacing(10)
        self.label = QLabel(self)
        row.addWidget(self.label)
        self.open = QPushButton('開啟資料夾', self)
        self.open.clicked.connect(self.open_folder)
        row.addWidget(self.open)
        close = QToolButton(self)
        close.setIcon(glyph('close', 12, 12))
        close.setToolTip('關閉')
        close.clicked.connect(self.hide)
        row.addWidget(close)
        self.setStyleSheet("""
            QWidget { background: transparent; color: #eceef2; }
            QPushButton { background: #ffffff; color: #17191f; border: none; border-radius: 7px; padding: 6px 12px; font-weight: 600; }
            QToolButton { border: none; border-radius: 6px; padding: 4px; }
            QToolButton:hover { background: #3b3d45; }
        """)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(9000)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def show_saved(self, path):
        self.path = Path(path)
        self.label.setText(f'已儲存錄影：{self.path.name}')
        self.label.setToolTip(str(self.path))
        self.adjustSize()
        canvas = self.studio.canvas
        top_left = canvas.mapTo(self.studio, QPoint(0, 0))
        self.move(round(top_left.x() + (canvas.width() - self.width()) / 2), top_left.y() + 14)
        self.show()
        self.raise_()
        self.timer.start()

    def open_folder(self):
        if self.path is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.path.parent)))
        self.hide()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor('#3d3f47'), 1))
            p.setBrush(QColor('#2a2b30'))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 12, 12)


class RecordingMode:
    def setup_recording_mode(self):
        self.record_mode = False
        self.was_recording = False
        self.record_output = None
        self.pip = CameraPip(self)
        self.record_bar = RecordBar(self.canvas, self)
        self.saved_toast = SavedToast(self)
        bar = self.record_bar
        bar.start.clicked.connect(self.toggle_recording)
        bar.cancel.clicked.connect(self.escape_recording)
        bar.stop.clicked.connect(self.toggle_recording)
        bar.pause.clicked.connect(self.toggle_record_pause)
        bar.folder.clicked.connect(self.choose_record_folder)
        bar.camera.currentIndexChanged.connect(self.camera_choice_changed)
        bar.mirror.toggled.connect(self.pip.set_mirror)
        bar.sizes.buttonClicked.connect(lambda button: self.pip.set_size_name(button.text()))
        self.pip.size_changed = bar.sync_size
        bar.sync_size(self.pip.width())
        bar.mirror.setChecked(self.pip.mirror)
        self.update_folder_tip()
        self.settings_menu.addAction('錄影儲存資料夾…', self.choose_record_folder)
        self.update_record_button()

    # -- settings -------------------------------------------------------
    def record_folder(self):
        default = Path(QStandardPaths.writableLocation(QStandardPaths.MoviesLocation) or Path.home()) / 'ReviewStudioPro'
        return Path(str(self.settings.value('record/folder', str(default))))

    def update_folder_tip(self):
        self.record_bar.folder.setToolTip(f'錄影儲存資料夾：{self.record_folder()}')

    def choose_record_folder(self):
        folder = QFileDialog.getExistingDirectory(self, '選擇錄影儲存資料夾', str(self.record_folder()))
        if folder:
            self.settings.setValue('record/folder', folder)
            self.update_folder_tip()

    def record_output_path(self):
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        return self.record_folder() / f'ReviewStudioPro_{stamp}.mp4'

    def fill_record_devices(self):
        bar = self.record_bar
        bar.audio.blockSignals(True)
        bar.audio.clear()
        bar.audio.addItem('不錄音', None)
        saved = str(self.settings.value('record/audio', ''))
        default = QMediaDevices.defaultAudioInput()
        for device in QMediaDevices.audioInputs():
            bar.audio.addItem(device.description(), device)
            if (saved and device.id().data().hex() == saved) or (not saved and device.id() == default.id()):
                bar.audio.setCurrentIndex(bar.audio.count() - 1)
        bar.audio.blockSignals(False)
        bar.camera.blockSignals(True)
        bar.camera.clear()
        bar.camera.addItem('不使用攝影機', None)
        saved = self.settings.value('record/camera', None)
        chosen = 0
        for device in QMediaDevices.videoInputs():
            bar.camera.addItem(device.description(), device)
            key = device.id().data().hex()
            if saved is not None and key == str(saved):
                chosen = bar.camera.count() - 1
            elif saved is None and not chosen:
                chosen = bar.camera.count() - 1
            if saved is None and device.position() == QCameraDevice.FrontFace:
                chosen = bar.camera.count() - 1
        bar.camera.setCurrentIndex(chosen)
        bar.camera.blockSignals(False)

    def camera_choice_changed(self, *_args):
        device = self.record_bar.camera.currentData()
        self.settings.setValue('record/camera', device.id().data().hex() if device is not None else '')
        if device is None or not self.record_mode:
            self.pip.stop()
            return
        self.with_camera_permission(lambda: self.pip.start(device))

    def with_camera_permission(self, start):
        if sys.platform != 'darwin':
            start()
            return
        from PySide6.QtCore import QCameraPermission
        app = QApplication.instance()
        permission = QCameraPermission()
        status = app.checkPermission(permission)
        if status == Qt.PermissionStatus.Granted:
            start()
        elif status == Qt.PermissionStatus.Undetermined:
            app.requestPermission(permission, self, lambda result: start()
                                  if result.status() == Qt.PermissionStatus.Granted else self.camera_denied())
        else:
            self.camera_denied()

    def camera_denied(self):
        QMessageBox.information(self, '無法使用攝影機',
                                '請到「系統設定 → 隱私權與安全性 → 相機」允許 ReviewStudioPro，再重新進入錄製模式。')

    # -- mode -----------------------------------------------------------
    def enter_record_mode(self):
        self.record_mode = True
        self.fill_record_devices()
        self.record_bar.set_state('prep')
        self.record_bar.show()
        self.record_bar.reposition()
        self.countdown_cancel.setEnabled(True)
        self.update_record_button()
        self.camera_choice_changed()

    def exit_record_mode(self):
        self.record_mode = False
        self.pip.stop()
        self.record_bar.hide()
        self.countdown_cancel.setEnabled(False)
        self.update_record_button()

    def escape_recording(self):
        if self.countdown_remaining:
            self.cancel_record_countdown()
        elif self.record_mode and not self.recording_active():
            self.exit_record_mode()

    def recording_active(self):
        from PySide6.QtMultimedia import QMediaRecorder
        return self.recorder is not None and self.recorder.recorderState() != QMediaRecorder.StoppedState

    def toggle_recording(self):
        if self.countdown_remaining:
            self.cancel_record_countdown()
        elif self.recording_active():
            self.recorder.stop()
            self.window_capture.stop()
        elif self.record_mode:
            bar = self.record_bar
            device = bar.audio.currentData()
            self.settings.setValue('record/audio', device.id().data().hex() if device is not None else '')
            output = self.record_output_path()
            try:
                output.parent.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                QMessageBox.warning(self, '無法錄影', f'無法建立儲存資料夾：{error}')
                return
            self.record_output = output
            if self.start_recording(device, bar.scale.currentData(), str(output)):
                bar.set_state('countdown')
        else:
            self.enter_record_mode()

    def update_record_button(self):
        if self.recording_active():
            return
        label = '開始錄影' if self.record_mode else '錄製模式'
        self.record_action.setText(label)
        self.record_action.setToolTip(f'{label}（F9）')
        self.record_action.setAccessibleName(label)

    def recording_mode_state(self, state):
        from PySide6.QtMultimedia import QMediaRecorder
        if not hasattr(self, 'record_bar'):
            return
        if state != QMediaRecorder.StoppedState:
            self.was_recording = True
            self.record_bar.set_state('recording', state == QMediaRecorder.PausedState)
            return
        if self.was_recording:
            self.was_recording = False
            if self.record_output is not None:
                self.saved_toast.show_saved(self.record_output)
            self.exit_record_mode()
        elif self.record_mode:
            self.record_bar.set_state('prep')
            self.countdown_cancel.setEnabled(True)
        self.update_record_button()
