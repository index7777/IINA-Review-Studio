"""QuickTime-style floating transport bar.

All sizes are expressed in reference units measured from the QuickTime
controller (995 x 217 units) and scaled to the current canvas.
"""
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QSlider, QToolButton, QVBoxLayout, QWidget

REF_WIDTH = 995
REF_HEIGHT = 217
WHITE = QColor(255, 255, 255, 235)
RECORD_RED = QColor('#ff3b30')
PAUSED_AMBER = QColor('#ffb340')


def _triangle(path, left, top, right, bottom):
    mid = (top + bottom) / 2
    path.moveTo(left, top)
    path.lineTo(right, mid)
    path.lineTo(left, bottom)
    path.closeSubpath()


def glyph(name, width, height, color=WHITE):
    """Draw a vector glyph on a transparent, 2x oversampled pixmap."""
    ratio = 2
    pixmap = QPixmap(max(1, round(width * ratio)), max(1, round(height * ratio)))
    pixmap.fill(Qt.transparent)
    with QPainter(pixmap) as p:
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(width * ratio / 100, height * ratio / 100)
        fill = QColor(color)
        rounded = QPen(fill, 7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        path = QPainterPath()
        if name == 'play':
            _triangle(path, 10, 6, 94, 94)
        elif name == 'back':
            for left, right in ((96, 52), (50, 6)):
                path.moveTo(left, 8); path.lineTo(right, 50); path.lineTo(left, 92); path.closeSubpath()
        elif name == 'forward':
            for left, right in ((4, 48), (50, 94)):
                path.moveTo(left, 8); path.lineTo(right, 50); path.lineTo(left, 92); path.closeSubpath()
        elif name == 'pause':
            path.addRoundedRect(QRectF(14, 6, 26, 88), 6, 6)
            path.addRoundedRect(QRectF(60, 6, 26, 88), 6, 6)
        elif name == 'stop':
            path.addRoundedRect(QRectF(14, 14, 72, 72), 14, 14)
        elif name == 'record':
            path.addEllipse(QRectF(14, 14, 72, 72))
        if not path.isEmpty():
            p.setPen(rounded)
            p.setBrush(fill)
            p.drawPath(path)
        line = QPen(fill, 8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        if name in ('volume', 'mute'):
            speaker = QPainterPath()
            speaker.moveTo(6, 36); speaker.lineTo(24, 36); speaker.lineTo(48, 12)
            speaker.lineTo(48, 88); speaker.lineTo(24, 64); speaker.lineTo(6, 64); speaker.closeSubpath()
            p.setPen(QPen(fill, 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.setBrush(fill); p.drawPath(speaker)
            p.setPen(line); p.setBrush(Qt.NoBrush)
            if name == 'volume':
                p.drawArc(QRectF(38, 30, 28, 40), -55 * 16, 110 * 16)
                p.drawArc(QRectF(36, 14, 50, 72), -55 * 16, 110 * 16)
            else:
                p.drawLine(QPointF(64, 34), QPointF(92, 66))
                p.drawLine(QPointF(92, 34), QPointF(64, 66))
        elif name == 'more':
            p.setPen(line); p.setBrush(Qt.NoBrush)
            for x in (18, 52):
                p.drawPolyline([QPointF(x, 20), QPointF(x + 28, 50), QPointF(x, 80)])
        elif name == 'review':
            p.setPen(QPen(fill, 7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.setBrush(Qt.NoBrush)
            pencil = QPainterPath()
            pencil.moveTo(66, 12); pencil.lineTo(88, 34); pencil.lineTo(36, 86)
            pencil.lineTo(10, 90); pencil.lineTo(14, 64); pencil.closeSubpath()
            p.drawPath(pencil)
            p.drawLine(QPointF(56, 22), QPointF(78, 44))
    pixmap.setDevicePixelRatio(ratio)
    return QIcon(pixmap)


class TransportOverlay(QWidget):
    """Translucent rounded controller floating over the video canvas."""

    def __init__(self, canvas, player):
        super().__init__(canvas)
        self.setObjectName('transport')
        self.canvas = canvas
        self.player = player
        self.scale = 0
        self.sized = []      # (widget, w, h, glyph name or None, glyph w, glyph h)
        self.texts = []      # (label, font px)
        root = QVBoxLayout(self)
        self.top = QGridLayout()
        self.top.setColumnStretch(0, 1)
        self.top.setColumnStretch(2, 1)
        self.bottom = QHBoxLayout()
        root.addLayout(self.top)
        root.addLayout(self.bottom)
        self.root = root
        # Equal-width side boxes keep the play group centred whatever is shown.
        self.left_box = QWidget(self); self.right_box = QWidget(self)
        self.left = QHBoxLayout(self.left_box); self.right = QHBoxLayout(self.right_box)
        self.center = QHBoxLayout()
        for box in (self.left, self.right):
            box.setContentsMargins(0, 0, 0, 0)
        self.left.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.right.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.top.addWidget(self.left_box, 0, 0, Qt.AlignLeft | Qt.AlignVCenter)
        self.top.addLayout(self.center, 0, 1, Qt.AlignCenter)
        self.top.addWidget(self.right_box, 0, 2, Qt.AlignRight | Qt.AlignVCenter)
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.setInterval(2500)
        self.hide_timer.timeout.connect(self.auto_hide)
        canvas.setMouseTracking(True)
        canvas.installEventFilter(self)
        player.playbackStateChanged.connect(lambda _state: self.wake())

    # -- building -------------------------------------------------------
    def button(self, label, callback, name, size, glyph_size, group):
        button = QToolButton(self)
        button.setText(label)
        button.setToolTip(label)
        button.setAccessibleName(label)
        button.setAutoRaise(True)
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.NoFocus)
        if callback is not None:
            button.clicked.connect(callback)
        self.sized.append([button, size[0], size[1], name, glyph_size[0], glyph_size[1]])
        group.addWidget(button)
        return button

    def set_glyph(self, button, name, color=WHITE):
        for entry in self.sized:
            if entry[0] is button:
                entry[3] = (name, QColor(color))
                if self.scale:
                    button.setIcon(glyph(name, entry[4] * self.scale, entry[5] * self.scale, color))
                return

    def fixed(self, widget, width, height):
        self.sized.append([widget, width, height, None, 0, 0])

    def text(self, label, px):
        self.texts.append((label, px))

    # -- geometry -------------------------------------------------------
    def eventFilter(self, watched, event):
        if watched is self.canvas:
            kind = event.type()
            if kind == QEvent.Resize:
                self.reposition()
            elif kind in (QEvent.MouseMove, QEvent.Enter):
                self.wake()
            elif kind == QEvent.Leave:
                self.hide_timer.start(800)
        return False

    def enterEvent(self, event):
        self.hide_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.wake()
        super().leaveEvent(event)

    def wake(self):
        if self.isHidden():
            self.show()
            self.raise_()
        self.hide_timer.start(2500)

    def auto_hide(self):
        playing = self.player.playbackState() == QMediaPlayer.PlayingState
        if playing and not self.underMouse():
            self.hide()

    def reposition(self):
        cw, ch = self.canvas.width(), self.canvas.height()
        width = min(cw * 0.74, ch * 0.34 * REF_WIDTH / REF_HEIGHT, 860)
        width = max(420, min(width, cw - 16))
        scale = width / REF_WIDTH
        if abs(scale - self.scale) > 0.005:
            self.apply_scale(scale)
        height = REF_HEIGHT * self.scale
        width = REF_WIDTH * self.scale
        self.setGeometry(round((cw - width) / 2), round(ch - height - 26 * self.scale),
                         round(width), round(height))
        self.raise_()

    def apply_scale(self, s):
        self.scale = s
        u = lambda value: max(1, round(value * s))
        self.root.setContentsMargins(u(46), u(36), u(46), u(30))
        self.root.setSpacing(u(28))
        self.center.setSpacing(u(34))
        self.left.setSpacing(u(12))
        self.right.setSpacing(u(14))
        self.bottom.setSpacing(u(28))
        for widget, w, h, name, gw, gh in self.sized:
            widget.setFixedSize(u(w), u(h))
            if name:
                glyph_name, color = name if isinstance(name, tuple) else (name, WHITE)
                widget.setIconSize(QSize(u(gw), u(gh)))
                widget.setIcon(glyph(glyph_name, gw * s, gh * s, color))
        for side in (self.left_box, self.right_box):
            side.setFixedSize(u(330), u(64))
        for label, px in self.texts:
            font = label.font()
            font.setPixelSize(u(px))
            label.setFont(font)
            if label.objectName() == 'transportTime':
                label.setFixedWidth(QFontMetrics(font).horizontalAdvance('00:00:00.000') + u(8))
        self.setStyleSheet(f"""
            QWidget {{ background: transparent; color: rgba(255,255,255,0.82); }}
            QToolButton {{ border: none; border-radius: {u(12)}px; padding: 0; }}
            QToolButton:hover {{ background: rgba(255,255,255,0.10); }}
            QToolButton:pressed {{ background: rgba(255,255,255,0.18); }}
            QToolButton:disabled {{ background: transparent; }}
            QToolButton::menu-indicator {{ image: none; width: 0; }}
            QSlider {{ background: transparent; }}
            QSlider::groove:horizontal {{ height: {u(11)}px; background: rgba(255,255,255,0.24);
                border: none; border-radius: {u(11) // 2}px; }}
            QSlider::sub-page:horizontal {{ background: rgba(255,255,255,0.92); border-radius: {u(11) // 2}px; }}
            QSlider::handle:horizontal {{ background: #ffffff; border: none; width: {u(46)}px;
                margin: {-u(12)}px 0; border-radius: {(u(11) + 2 * u(12)) // 2}px; }}
            QSlider#volumeSlider::groove:horizontal {{ height: {u(9)}px; border-radius: {u(9) // 2}px; }}
            QSlider#volumeSlider::handle:horizontal {{ width: {u(42)}px; margin: {-u(10)}px 0; border-radius: {(u(9) + 2 * u(10)) // 2}px; }}
            QLabel#transportTime {{ color: rgba(255,255,255,0.80); font-size: {u(27)}px; }}
            QLabel#recordTime {{ font-size: {u(21)}px; font-weight: 600; }}
        """)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            radius = 40 * self.scale
            rect = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
            p.setPen(QPen(QColor(255, 255, 255, 30), 1))
            p.setBrush(QColor(44, 40, 48, 205))
            p.drawRoundedRect(rect, radius, radius)
