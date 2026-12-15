"""Compact review dock shown under the video while annotating.

Entering review hides the floating transport and moves the timeline into
this dock, so nothing covers the frame being marked up.
"""
from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import (
    QButtonGroup, QHBoxLayout, QPushButton, QSlider, QSpinBox, QToolButton,
    QVBoxLayout, QFrame, QSizePolicy, QWidget,
)

from transport import glyph

TOOLS = [('畫筆', 'pen'), ('箭頭', 'arrow'), ('圓圈', 'circle'),
         ('方框', 'rect'), ('文字', 'text'), ('橡皮擦', 'eraser')]
ICON = 18


class FolderTip:
    """Keeps the project path in the folder button's tooltip."""

    def __init__(self, button):
        self.button, self.value = button, ''

    def setText(self, text):
        self.value = str(text)
        self.button.setToolTip('專案資料夾：' + self.value)

    def text(self):
        return self.value


class ReviewDock:
    def setup_review_dock(self):
        self.review_mode = False
        panel = self.work_panel
        root = QVBoxLayout(panel)
        root.setContentsMargins(12, 6, 12, 8)
        root.setSpacing(6)
        self.review_timeline = QHBoxLayout()
        self.review_timeline.setSpacing(10)
        root.addLayout(self.review_timeline)
        row = QHBoxLayout()
        row.setSpacing(2)
        root.addLayout(row)

        def tool(label, name, callback=None, checkable=False):
            button = QToolButton(panel)
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.setText(label)
            button.setIcon(glyph(name, ICON, ICON))
            button.setIconSize(QSize(ICON, ICON))
            button.setFixedSize(32, 30)
            button.setCheckable(checkable)
            button.setFocusPolicy(Qt.NoFocus)
            if callback:
                button.clicked.connect(callback)
            row.addWidget(button)
            return button

        def divider():
            line = QFrame(panel)
            line.setFrameShape(QFrame.VLine)
            line.setFixedSize(9, 20)
            line.setStyleSheet('color: #3a3e48; background: transparent;')
            row.addWidget(line)

        tool('倒退 5 秒', 'back', lambda: self.seek_relative(-5000))
        play = tool('播放／暫停（播放不會結束審片）', 'play', self.toggle)
        self.player.playbackStateChanged.connect(lambda state: play.setIcon(glyph(
            'pause' if state == QMediaPlayer.PlayingState else 'play', ICON, ICON)))
        tool('快進 5 秒', 'forward', lambda: self.seek_relative(5000))
        divider()
        tool('上一格', 'frame_back', lambda: self.step(-1))
        tool('下一格', 'frame_forward', lambda: self.step(1))
        divider()
        self.tool_buttons = QButtonGroup(panel)
        self.tool_buttons.setExclusive(True)
        for label, name in TOOLS:
            button = tool(label, name, checkable=True)
            button.setChecked(self.canvas.tool == label)
            button.clicked.connect(lambda checked=False, value=label: setattr(self.canvas, 'tool', value))
            self.tool_buttons.addButton(button)
        divider()
        self.color_button = tool('標註顏色', 'swatch', self.pick_color)
        self.color_button.setIcon(glyph('swatch', ICON, ICON, self.canvas.color))
        size = QSpinBox(panel)
        size.setRange(1, 30)
        size.setValue(self.canvas.pen_width)
        size.setToolTip('線條粗細')
        size.setFixedWidth(54)
        size.valueChanged.connect(lambda n: setattr(self.canvas, 'pen_width', n))
        row.addWidget(size)
        divider()
        tool('復原', 'undo', self.undo)
        tool('重做', 'redo', self.redo)
        tool('清除標註', 'clear', self.clear)
        divider()
        mute = tool('靜音／取消靜音', 'volume', lambda: self.audio.setMuted(not self.audio.isMuted()))
        self.audio.mutedChanged.connect(lambda muted: mute.setIcon(
            glyph('mute' if muted else 'volume', ICON, ICON)))
        volume = QSlider(Qt.Horizontal, panel)
        volume.setRange(0, 100)
        volume.setValue(round(self.audio.volume() * 100))
        volume.setFixedWidth(72)
        volume.setToolTip('播放音量')
        volume.setFocusPolicy(Qt.NoFocus)
        volume.valueChanged.connect(lambda value: self.audio.setVolume(value / 100))

        def follow(value):
            volume.blockSignals(True)
            volume.setValue(round(value * 100))
            volume.blockSignals(False)
        self.audio.volumeChanged.connect(follow)
        row.addWidget(volume)
        # Action buttons live in a stretchy box: full labels when there is
        # room, icon-only when the window gets narrow.
        self.action_box = QWidget(panel)
        self.action_box.setObjectName('actionBox')
        self.action_box.setStyleSheet('QWidget#actionBox { background: transparent; }')
        actions_row = QHBoxLayout(self.action_box)
        actions_row.setContentsMargins(8, 0, 0, 0)
        actions_row.setSpacing(6)
        actions_row.addStretch(1)
        self.action_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        row.addWidget(self.action_box, 1)

        def action(label, icon, callback, name=None, color=None):
            button = QPushButton(label, panel)
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.setIcon(glyph(icon, 14, 14, color or QColor('#e8eaef')))
            button.setIconSize(QSize(14, 14))
            if name:
                button.setObjectName(name)
            button.clicked.connect(callback)
            button.label = label
            return button
        history = action('修改紀錄', 'history', self.history)
        folder = action('專案資料夾', 'folder', self.choose)
        save = action('儲存修改紀錄', 'save', self.save, 'primaryAction', QColor('#17191f'))
        finish = action('結束審片', 'done', self.exit_review_mode, 'finishReview')
        self.save_button = save
        self.dock_actions = (history, folder, save, finish)
        self.dock_compact = None
        self.update_save_tip()
        for button in self.dock_actions:
            actions_row.addWidget(button)
        self.note.setMaximumHeight(16777215)
        lines = QFontMetrics(self.note.font()).lineSpacing()
        self.note.setMinimumHeight(lines * 2 + 14)
        self.note.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        root.addWidget(self.note, 1)
        current = self.path.text()
        self.path = FolderTip(folder)
        self.dock_full_width = 8 + 4 * 108 + 3 * 6
        self.action_box.setMinimumWidth(8 + 4 * 32 + 3 * 6)
        self.set_dock_compact(False)
        self.action_box.installEventFilter(self)
        self.path.setText(current)
        panel.setStyleSheet("""
            QLabel#transportTime { background: transparent; color: #c3c8d2; font-size: 13px; }
            QSlider, QLabel { background: transparent; }
            QPushButton { padding: 0 8px; }
            QToolButton { border-radius: 6px; }
            QToolButton:checked { background: #d8342b; }
            QToolButton:checked:hover { background: #e4463d; }
            QPushButton#finishReview { background: #3a3e49; border-color: #4a4f5c; }
            QPushButton#finishReview:hover { background: #4a4f5c; }
        """)
        panel.hide()
        self.work_sizes = None

    def set_dock_compact(self, compact):
        if compact == self.dock_compact:
            return
        self.dock_compact = compact
        for button in self.dock_actions:
            button.setText('' if compact else button.label)
            button.setFixedSize(32 if compact else 108, 30)

    def eventFilter(self, watched, event):
        if watched is getattr(self, 'action_box', None) and event.type() == QEvent.Resize:
            self.set_dock_compact(watched.width() < self.dock_full_width)
        return super().eventFilter(watched, event)

    def update_save_tip(self):
        button = getattr(self, 'save_button', None)
        shortcut = getattr(self, 'shortcuts', {}).get('save_review')
        if button is None:
            return
        key = shortcut.key().toString(QKeySequence.NativeText) if shortcut else ''
        tip = '儲存修改紀錄' + (f'（{key}）' if key else '')
        button.setToolTip(tip)

    def pick_color(self):
        self.color()
        self.color_button.setIcon(glyph('swatch', ICON, ICON, self.canvas.color))

    def move_timeline(self, layout):
        for widget in (self.clock, self.slider, self.duration_clock):
            layout.addWidget(widget, 1 if widget is self.slider else 0)

    def enter_review_mode(self):
        self.review_panel_toggle.setChecked(True)
        if self.review_mode:
            return
        self.review_mode = True
        self.transport.suspend(True)
        self.move_timeline(self.review_timeline)
        font = QFont(self.clock.font())
        font.setPixelSize(13)
        for label in (self.clock, self.duration_clock):
            label.setFixedWidth(QFontMetrics(font).horizontalAdvance('00:00:00.000') + 8)
        self.slider.setFixedHeight(22)
        self.work_panel.show()
        total = sum(self.work_split.sizes())
        height = self.work_sizes or self.work_panel.minimumSizeHint().height()
        self.work_split.setSizes([max(1, total - height), height])

    def exit_review_mode(self):
        self.review_panel_toggle.setChecked(False)
        if not self.review_mode:
            return
        self.review_mode = False
        self.work_sizes = self.work_split.sizes()[1]
        self.work_panel.hide()
        self.move_timeline(self.transport.bottom)
        recording = hasattr(self, 'recording_active') and self.recording_active()
        self.transport.suspend(recording)
        self.canvas.setFocus()

    def toggle_review_mode(self):
        if self.review_mode:
            self.exit_review_mode()
        else:
            self.begin_review()
            self.enter_review_mode()
