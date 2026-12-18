"""Recording mode: preparation bar, draggable camera picture-in-picture and
save notification.

The recorder captures the application window, so the camera preview is drawn
inside the window as a movable overlay and ends up in the recording.
"""
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtMultimedia import QCamera, QCameraDevice, QMediaCaptureSession, QMediaDevices, QVideoSink
from PySide6.QtWidgets import (
    QApplication, QBoxLayout, QButtonGroup, QComboBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget,
)

from transport import RECORD_RED, PAUSED_AMBER, glyph

PIP_WIDTHS = {'小': 200, '中': 300, '大': 420}
MAC_PERMISSION_HELP = (
    '請到「系統設定 → 隱私權與安全性 → {name}」允許 ReviewStudioPro。\n\n'
    '如果清單裡已經是開啟狀態仍然無效（更新版本後常見）：\n'
    '1. 選取 ReviewStudioPro，按下方的「−」移除。\n'
    '2. 完全結束 Review Studio Pro（⌘Q），再重新開啟並錄影，依提示重新允許。\n'
    '3. 允許「螢幕與系統錄音」後，macOS 會要求重新開啟程式才生效。')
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
        self.close_requested = None
        self.setMouseTracking(True)
        self.rel = QPointF(float(settings.value('record/pip_x', 1.0)), float(settings.value('record/pip_y', 1.0)))
        self.camera = None
        self.drag_offset = None
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self.on_video_frame)
        self.session = QMediaCaptureSession(self)
        self.session.setVideoSink(self.sink)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip('拖曳移動鏡頭位置，拖曳四個角縮放大小，按 × 關閉鏡頭')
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

    def close_center(self):
        return QPointF(self.width() - 34, 32)

    def on_close_button(self, pos):
        c = self.close_center()
        return (pos.x() - c.x()) ** 2 + (pos.y() - c.y()) ** 2 <= 13 ** 2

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
        if self.on_close_button(event.position()):
            if self.close_requested:
                self.close_requested()
            return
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
        elif self.on_close_button(event.position()):
            self.setCursor(Qt.PointingHandCursor)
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
                c = self.close_center()
                p.setPen(QPen(QColor(255, 255, 255, 230), 1.5))
                p.setBrush(QColor(20, 20, 24, 200))
                p.drawEllipse(c, 12, 12)
                p.setPen(QPen(QColor('#ffffff'), 2.2, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(c + QPointF(-4.5, -4.5), c + QPointF(4.5, 4.5))
                p.drawLine(c + QPointF(4.5, -4.5), c + QPointF(-4.5, 4.5))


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
        self.prep_layout = QBoxLayout(QBoxLayout.LeftToRight, self.prep)
        self.prep_layout.setContentsMargins(0, 0, 0, 0)
        self.prep_layout.setSpacing(8)
        self.group_a = QWidget(self.prep)
        self.group_b = QWidget(self.prep)
        group_a = QHBoxLayout(self.group_a)
        group_b = QHBoxLayout(self.group_b)
        for group in (group_a, group_b):
            group.setContentsMargins(0, 0, 0, 0)
            group.setSpacing(8)
        self.prep_layout.addWidget(self.group_a, 0, Qt.AlignLeft)
        self.prep_layout.addWidget(self.group_b, 0, Qt.AlignLeft)
        self.captions = []
        self.compact_level = None
        prep = group_a
        title = QLabel('● 錄製模式', self.prep)
        title.setObjectName('recordTitle')
        prep.addWidget(title)

        def caption(text, layout):
            label = QLabel(text, self.prep)
            label.setObjectName('caption')
            layout.addWidget(label)
            self.captions.append(label)

        caption('麥克風', group_a)
        self.audio = QComboBox(self.prep)
        self.audio.setMinimumWidth(130)
        self.audio.setMaximumWidth(210)
        self.audio.setToolTip('麥克風')
        prep.addWidget(self.audio)
        caption('攝影機', group_a)
        self.camera_on = QToolButton(self.prep)
        self.camera_on.setText('開')
        self.camera_on.setCheckable(True)
        self.camera_on.setObjectName('segment')
        self.camera_on.setFixedSize(34, 28)
        self.camera_on.toggled.connect(lambda on: self.camera_on.setText('開' if on else '關'))
        self.camera_on.setToolTip('開啟／關閉鏡頭子母畫面（關閉就不會錄到自己）')
        prep.addWidget(self.camera_on)
        self.camera = QComboBox(self.prep)
        self.camera.setMinimumWidth(130)
        self.camera.setMaximumWidth(210)
        self.camera.setToolTip('攝影機')
        prep.addWidget(self.camera)
        prep = group_b
        caption('小窗', group_b)
        self.sizes = QButtonGroup(self.prep)
        self.size_buttons = {}
        for name in PIP_WIDTHS:
            button = QToolButton(self.prep)
            button.setText(name)
            button.setCheckable(True)
            button.setObjectName('segment')
            button.setFixedSize(30, 28)
            button.setToolTip(f'鏡頭小窗：{name}')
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
        caption('解析度', group_b)
        self.scale = QComboBox(self.prep)
        for percent in (100, 80, 60, 50, 40):
            self.scale.addItem(f'{percent}%', percent)
        self.scale.setToolTip('輸出解析度')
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
            QComboBox QAbstractItemView { background: #2a2b30; color: #eceef2; border: 1px solid #3d3f47;
                selection-background-color: #3b3d45; selection-color: #ffffff; outline: 0; padding: 4px 6px; }
            QComboBox QAbstractItemView::item { min-height: 26px; color: #eceef2; }
            QComboBox QAbstractItemView::item:selected { background: #3b3d45; color: #ffffff; }
            QComboBoxPrivateContainer { background: #2a2b30; border: 1px solid #3d3f47; }
            QToolButton { background: #23252c; border: 1px solid #3d3f47; border-radius: 6px; padding: 0 8px; }
            QToolButton:hover { background: #2e323c; }
            QToolButton:checked { background: #e4e7ed; color: #17191f; border-color: #e4e7ed; }
            QPushButton { background: #30323b; border: 1px solid #3d3f47; border-radius: 7px; padding: 0 12px; }
            QPushButton:hover { background: #3b3e49; }
            QPushButton#startRecord, QPushButton#stopRecord { background: #ffffff; color: #17191f; border-color: #ffffff; font-weight: 600; }
            QPushButton#startRecord:hover, QPushButton#stopRecord:hover { background: #f0f1f4; }
            QPushButton:disabled, QComboBox:disabled, QToolButton:disabled { color: #6c7280; }
        """)
        for combo in (self.audio, self.camera, self.scale):
            # Same delegate for every row, so selected and unselected items align.
            combo.setItemDelegate(QStyledItemDelegate(combo))
            # The popup frame ignores the bar's stylesheet unless it paints a styled background.
            container = combo.view().parentWidget()
            container.setAttribute(Qt.WA_StyledBackground, True)
            container.setStyleSheet('background: #2a2b30; border: 1px solid #3d3f47;')
        canvas.installEventFilter(self)
        self.set_state('prep')
        self.hide()

    def set_state(self, state, paused=False):
        recording = state == 'recording'
        live = state == 'live'
        self.prep.setVisible(not recording)
        self.rec.setVisible(recording)
        counting = state == 'countdown'
        for widget in (self.audio, self.camera_on, self.camera, self.mirror, self.scale, self.folder, self.start,
                       *self.size_buttons.values()):
            widget.setEnabled(not counting)
        self.cancel.setText('取消倒數' if counting else '取消')
        self.cancel.setVisible(not live)
        self.start.setVisible(not live)
        if not counting:
            has_camera = self.camera.currentData() is not None
            self.camera_on.setEnabled(has_camera)
            self.camera.setEnabled(has_camera and self.camera_on.isChecked())
        for widget in (self.audio, self.scale, self.folder):
            widget.setEnabled(not counting and not live)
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

    def set_compact(self, level):
        """0 = one row, 1 = two rows, 2 = two rows without captions."""
        if level == self.compact_level:
            return
        self.compact_level = level
        self.prep_layout.setDirection(QBoxLayout.LeftToRight if level == 0 else QBoxLayout.TopToBottom)
        for label in self.captions:
            label.setVisible(level < 2)
        self.prep_layout.activate()
        self.layout().activate()

    def fit_width(self):
        if self.parentWidget() is not self.canvas:
            return
        available = self.canvas.width() - 16
        if not self.prep.isVisible() and self.compact_level is not None:
            return
        for level in (0, 1, 2):
            self.set_compact(level)
            if self.sizeHint().width() <= available:
                return

    def reposition(self):
        if self.parentWidget() is not self.canvas:
            self.adjustSize()
            return
        self.fit_width()
        width = min(self.sizeHint().width(), self.canvas.width() - 16)
        self.resize(width, self.sizeHint().height())
        self.move(round((self.canvas.width() - width) / 2), 14)
        self.raise_()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(255, 255, 255, 30), 1))
            p.setBrush(QColor(36, 34, 40, 225))
            radius = min(self.height() / 2, 20)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), radius, radius)


class RecordBall(QWidget):
    """Floating recording ball (separate window, so it is not recorded).

    Shows the elapsed time; hovering reveals pause / stop, clicking the time
    opens the recording settings.
    """
    D = 58          # ball diameter
    PAD = 4
    BUTTON = 34

    def __init__(self, studio):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.studio = studio
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle('Review Studio Pro 錄影控制')
        self.paused = False
        self.expanded = False
        self.time_text = '00:00'
        self.press_global = None
        self.drag_offset = None
        self.dragging = False
        self.on_time_clicked = None
        self.on_moved = None
        self.pause = QToolButton(self)
        self.stop = QToolButton(self)
        self.review = QToolButton(self)
        self.review.setCheckable(True)
        self.review.setIcon(glyph('review', 15, 15))
        self.review.setToolTip('審片工具（標註會一起錄進影片）')
        for button in (self.pause, self.stop, self.review):
            button.setFixedSize(self.BUTTON, self.BUTTON)
            button.setIconSize(QSize(16, 16))
            button.setCursor(Qt.PointingHandCursor)
            button.setFocusPolicy(Qt.NoFocus)
        self.stop.setIcon(glyph('stop', 15, 15, RECORD_RED))
        self.stop.setToolTip('停止錄影（F9）')
        self.setStyleSheet("""
            QToolButton { background: transparent; border: none; border-radius: 17px; }
            QToolButton:hover { background: rgba(255,255,255,0.14); }
            QToolButton:pressed { background: rgba(255,255,255,0.24); }
            QToolButton:checked { background: rgba(255,255,255,0.22); }
        """)
        self.collapse_timer = QTimer(self)
        self.collapse_timer.setSingleShot(True)
        self.collapse_timer.setInterval(450)
        self.collapse_timer.timeout.connect(self.collapse_if_idle)
        self.setToolTip('點擊時長開啟錄製設定，拖曳可移動')
        self.set_paused(False)
        self.set_expanded(False)

    # -- state ----------------------------------------------------------
    def ball_rect(self):
        return QRectF(self.PAD, self.PAD, self.D, self.D)

    def set_expanded(self, expanded):
        self.expanded = expanded
        side = self.D + 2 * self.PAD
        width = side + (3 * self.BUTTON + 34 if expanded else 0)
        self.setFixedSize(width, side)
        top = round((side - self.BUTTON) / 2)
        self.pause.move(side + 4, top)
        self.stop.move(side + 8 + self.BUTTON, top)
        self.review.move(side + 16 + 2 * self.BUTTON, top)
        for button in (self.pause, self.stop, self.review):
            button.setVisible(expanded)
        self.update()

    def collapse_if_idle(self):
        if not self.underMouse():
            self.set_expanded(False)

    def set_paused(self, paused):
        self.paused = paused
        self.pause.setIcon(glyph('play' if paused else 'pause', 15, 15))
        tip = '繼續錄影（F10）' if paused else '暫停錄影（F10）'
        self.pause.setToolTip(tip)
        self.pause.setAccessibleName(tip)
        self.update()

    def set_time(self, text):
        self.time_text = text
        self.update()

    def show_near_window(self):
        saved = self.studio.settings.value('record/ball_pos', None)
        screen = self.studio.screen().availableGeometry()
        x = y = None
        if saved:
            try:
                x, y = (int(v) for v in str(saved).split(','))
            except ValueError:
                x = y = None
        if x is None:
            frame = self.studio.frameGeometry()
            x, y = frame.right() - 200, frame.top() + 56
        x = min(max(screen.left(), x), screen.right() - self.width())
        y = min(max(screen.top(), y), screen.bottom() - self.height())
        self.set_expanded(False)
        self.move(x, y)
        self.show()
        self.raise_()

    # -- mouse ----------------------------------------------------------
    def enterEvent(self, event):
        self.collapse_timer.stop()
        if not self.expanded:
            self.set_expanded(True)

    def leaveEvent(self, event):
        self.collapse_timer.start()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.press_global = event.globalPosition().toPoint()
            self.drag_offset = self.press_global - self.pos()
            self.dragging = False

    def mouseMoveEvent(self, event):
        if self.press_global is None:
            return
        point = event.globalPosition().toPoint()
        if not self.dragging and (point - self.press_global).manhattanLength() > 4:
            self.dragging = True
        if self.dragging:
            self.move(point - self.drag_offset)
            if self.on_moved:
                self.on_moved()

    def mouseReleaseEvent(self, event):
        if self.press_global is None:
            return
        if self.dragging:
            self.studio.settings.setValue('record/ball_pos', f'{self.x()},{self.y()}')
        elif self.ball_rect().contains(event.position()) and self.on_time_clicked:
            self.on_time_clicked()
        self.press_global = None
        self.dragging = False

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            if self.expanded:
                pill = QRectF(self.rect()).adjusted(self.PAD + self.D / 2, self.PAD + 3, -2, -self.PAD - 3)
                p.setPen(QPen(QColor(255, 255, 255, 40), 1))
                p.setBrush(QColor(28, 29, 34, 240))
                p.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
            ball = self.ball_rect()
            gradient = QLinearGradient(ball.topLeft(), ball.bottomRight())
            if self.paused:
                gradient.setColorAt(0, QColor('#ffc66b'))
                gradient.setColorAt(1, QColor('#e8901c'))
            else:
                gradient.setColorAt(0, QColor('#ff6a5c'))
                gradient.setColorAt(1, QColor('#d0261e'))
            p.setPen(QPen(QColor(255, 255, 255, 235), 2.5))
            p.setBrush(gradient)
            p.drawEllipse(ball.adjusted(1.5, 1.5, -1.5, -1.5))
            font = p.font()
            font.setBold(True)
            font.setPixelSize(16 if len(self.time_text) <= 5 else 13)
            p.setFont(font)
            p.setPen(QColor('#ffffff'))
            p.drawText(ball, Qt.AlignCenter, self.time_text)


class RecordSettingsPopup(QWidget):
    """Holds the recording bar in its own window while recording."""

    def __init__(self, studio):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.studio = studio
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle('Review Studio Pro 錄製設定')
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.hide()

    def open_with(self, bar, anchor):
        if bar.parentWidget() is not self:
            bar.setParent(self)
            self.box.addWidget(bar)
        bar.set_state('live')
        bar.set_compact(1)
        bar.show()
        self.adjustSize()
        self.follow(anchor)
        self.show()
        self.raise_()

    def follow(self, anchor):
        screen = self.studio.screen().availableGeometry()
        x = min(max(screen.left(), anchor.left()), screen.right() - self.width())
        y = anchor.bottom() + 8
        if y + self.height() > screen.bottom():
            y = anchor.top() - self.height() - 8
        self.move(x, max(screen.top(), y))

    def return_bar(self, bar, canvas):
        if bar.parentWidget() is self:
            self.box.removeWidget(bar)
            bar.setParent(canvas)
            bar.compact_level = None
        bar.hide()
        self.hide()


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
        self.record_ball = RecordBall(self)
        self.record_ball.pause.clicked.connect(self.toggle_record_pause)
        self.record_ball.stop.clicked.connect(self.toggle_recording)
        self.record_ball.review.clicked.connect(self.toggle_review_from_ball)
        self.record_popup = RecordSettingsPopup(self)
        self.record_ball.on_time_clicked = self.toggle_record_popup
        self.record_ball.on_moved = lambda: self.record_popup.isVisible() and self.record_popup.follow(
            self.record_ball.frameGeometry())
        bar = self.record_bar
        bar.start.clicked.connect(self.toggle_recording)
        bar.cancel.clicked.connect(self.escape_recording)
        bar.stop.clicked.connect(self.toggle_recording)
        bar.pause.clicked.connect(self.toggle_record_pause)
        bar.folder.clicked.connect(self.choose_record_folder)
        bar.camera.currentIndexChanged.connect(self.camera_choice_changed)
        bar.camera_on.setChecked(str(self.settings.value('record/camera_on', 'true')).lower() == 'true')
        bar.camera_on.toggled.connect(self.camera_switch_changed)
        self.pip.close_requested = lambda: bar.camera_on.setChecked(False)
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
        saved = self.settings.value('record/camera', None) or None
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
        if bar.camera.count() == 0:
            bar.camera.addItem('未偵測到攝影機', None)
        bar.camera.setCurrentIndex(chosen)
        bar.camera.blockSignals(False)
        has_camera = bar.camera.currentData() is not None
        bar.camera_on.setEnabled(has_camera)
        bar.camera.setEnabled(has_camera and bar.camera_on.isChecked())

    def camera_switch_changed(self, on):
        self.settings.setValue('record/camera_on', 'true' if on else 'false')
        self.camera_choice_changed()

    def camera_choice_changed(self, *_args):
        bar = self.record_bar
        device = bar.camera.currentData()
        if device is not None:
            self.settings.setValue('record/camera', device.id().data().hex())
        on = bar.camera_on.isChecked()
        bar.camera.setEnabled(device is not None and on)
        if device is None or not on or not self.record_mode:
            self.pip.stop()
            return
        self.with_camera_permission(lambda: self.pip.start(device))

    def with_permission(self, kind, start):
        """macOS: ask for camera / microphone access before Qt opens the device."""
        if sys.platform != 'darwin':
            start()
            return
        from PySide6.QtCore import QCameraPermission, QMicrophonePermission
        permission = QCameraPermission() if kind == 'camera' else QMicrophonePermission()
        app = QApplication.instance()
        status = app.checkPermission(permission)
        if status == Qt.PermissionStatus.Granted:
            start()
        elif status == Qt.PermissionStatus.Undetermined:
            app.requestPermission(permission, self, lambda result: start()
                                  if result.status() == Qt.PermissionStatus.Granted else self.permission_denied(kind))
        else:
            self.permission_denied(kind)

    def with_camera_permission(self, start):
        self.with_permission('camera', start)

    def permission_denied(self, kind):
        name = {'camera': '相機', 'microphone': '麥克風', 'screen': '螢幕與系統錄音'}[kind]
        QMessageBox.information(self, f'沒有{name}權限', MAC_PERMISSION_HELP.format(name=name))

    def mac_screen_permission(self):
        """True when macOS allows screen capture; otherwise prompt and explain."""
        if sys.platform != 'darwin':
            return True
        try:
            import ctypes
            graphics = ctypes.cdll.LoadLibrary('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
            graphics.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
            graphics.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
            if graphics.CGPreflightScreenCaptureAccess():
                return True
            graphics.CGRequestScreenCaptureAccess()
        except Exception:
            return True
        self.permission_denied('screen')
        return False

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
            device = self.record_bar.audio.currentData()
            self.settings.setValue('record/audio', device.id().data().hex() if device is not None else '')
            if not self.mac_screen_permission():
                return
            if device is not None:
                self.with_permission('microphone', lambda: self.begin_recording(device))
            else:
                self.begin_recording(None)
        else:
            self.enter_record_mode()

    def begin_recording(self, device):
            bar = self.record_bar
            output = self.record_output_path()
            try:
                output.parent.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                QMessageBox.warning(self, '無法錄影', f'無法建立儲存資料夾：{error}')
                return
            self.record_output = output
            if self.start_recording(device, bar.scale.currentData(), str(output)):
                bar.set_state('countdown')

    def toggle_review_from_ball(self):
        self.toggle_review_mode()
        self.record_ball.review.setChecked(bool(getattr(self, 'review_mode', False)))

    def toggle_record_popup(self):
        if self.record_popup.isVisible():
            self.record_popup.return_bar(self.record_bar, self.canvas)
        else:
            self.record_popup.open_with(self.record_bar, self.record_ball.frameGeometry())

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
            paused = state == QMediaRecorder.PausedState
            self.record_bar.set_state('live')
            if self.record_bar.parentWidget() is self.canvas:
                self.record_bar.hide()
            self.record_ball.set_paused(paused)
            if not self.was_recording:
                self.record_ball.review.setChecked(bool(getattr(self, 'review_mode', False)))
                self.record_ball.set_time('00:00')
                self.record_ball.show_near_window()
                # Only the floating ball controls recording; keep the player bar out of the video.
                self.transport.suspend(True)
            self.was_recording = True
            return
        self.record_ball.hide()
        self.record_popup.return_bar(self.record_bar, self.canvas)
        if self.was_recording and not getattr(self, 'review_mode', False):
            self.transport.suspend(False)
        if self.was_recording:
            self.was_recording = False
            if self.record_output is not None:
                self.saved_toast.show_saved(self.record_output)
            self.exit_record_mode()
        elif self.record_mode:
            self.record_bar.set_state('prep')
            self.countdown_cancel.setEnabled(True)
        self.update_record_button()
