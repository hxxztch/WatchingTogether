"""Offline layered 2D Yachiyo companion. No browser, network or GPU required."""
import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QRadialGradient
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton

from app.ui.yachiyo_body import draw_body
from app.ui.yachiyo_head import draw_head
from app.ui.yachiyo_motion import Motion


def _head(p, pose, back):
    p.save()
    p.translate(278, 702)
    p.rotate(pose.lean)
    p.translate(-278, -702)
    p.translate(278 + 6 * pose.gaze_x + 12 * pose.cry, 389 + pose.nod - 3 * pose.breath)
    p.rotate(pose.tilt)
    p.translate(-278, -389)
    draw_head(p, pose, back=back)
    p.restore()


def draw_character(p, pose):
    """Both head passes pivot at the neck. Keep the feet planted at y=1190."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    _head(p, pose, True)
    draw_body(p, pose)
    _head(p, pose, False)
    draw_body(p, pose, foreground=True)
    p.restore()


def _glints(p, pose):
    p.setPen(Qt.NoPen)
    for i, (x, y, radius) in enumerate(((-8, 223, 14), (557, 319, 18), (540, 345, 8),
                                        (54, 48, 10), (-7, 443, 12))):
        size = radius * (.63 + .25 * math.sin(pose.time * 2.3 + i * 4) + .65 * pose.joy)
        p.save()
        p.translate(x, y + 5 * math.sin(pose.time * 1.3 + i))
        p.scale(size * .72, size)
        path = QPainterPath()
        path.moveTo(0, -1)
        for end, ctrl in [((1, 0), (.12, -.12)), ((0, 1), (.12, .12)),
                          ((-1, 0), (-.12, .12)), ((0, -1), (-.12, -.12))]:
            path.quadTo(*ctrl, *end)
        p.fillPath(path, QColor('#eab158' if i % 2 else '#69c6d5'))
        p.restore()


def draw_scene(p, width, height, pose, close_up=False):
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setClipRect(QRectF(0, 0, width, height))
    # The two cameras share a canvas and a time line, including while paused.
    size = min((width - 8) / 660, (height - 12) / 1260)
    if close_up:
        size = min((width - 6) / 636, (height - 10) / 740)
    size = max(size, .001)
    top = (height - (740 if close_up else 1260) * size) * (.32 if close_up else .5)
    p.translate(width * .5, top)
    p.scale(size, size)
    p.translate(-278 - (6 * pose.lean if close_up else 0), 46)
    sky = QRadialGradient(QPointF(278, 355), 353)
    sky.setColorAt(0, QColor(156, 219, 244, 138))
    sky.setColorAt(.78, QColor(169, 226, 232, 76))
    sky.setColorAt(1, QColor(199, 233, 240, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(sky)
    p.drawEllipse(QPointF(278, 355), 353, 353)
    if not close_up:
        p.setBrush(QColor(67, 61, 111, 31))
        p.drawEllipse(QPointF(278, 1187), 154, 17)
    _glints(p, pose)
    draw_character(p, pose)
    p.restore()


class PetCanvas(QWidget):
    animation_finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.motion = Motion()
        self.close_up = False
        self._origin = time.monotonic()
        self._paused_at = None
        self.setMinimumSize(220, 260)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self.setToolTip('移动鼠标和八千代对视，点击和她打招呼')
        self.setAccessibleName('幼版八千代动态立绘')
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._tick)

    def _now(self):
        return (time.monotonic() if self._paused_at is None else self._paused_at) - self._origin

    def set_state(self, state, text=''):
        self.motion.begin(state, self._now(), text)
        self.update()

    def greet(self):
        self.motion.greet(self._now())
        self.update()

    def cry(self):
        self.motion.cry(self._now())
        self.update()

    def set_paused(self, paused):
        if paused and self._paused_at is None:
            self._paused_at = time.monotonic()
            self.timer.stop()
        elif not paused and self._paused_at is not None:
            self._origin += time.monotonic() - self._paused_at
            self._paused_at = None
            if self.isVisible():
                self.timer.start()
        self.update()

    def _tick(self):
        if self.motion.duration and self._now() - self.motion.started >= self.motion.duration:
            self.motion.duration = 0.
            self.animation_finished.emit()
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self._tick()
        if self._paused_at is None:
            self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        self.motion.look(self._now())
        super().hideEvent(event)

    def mouseMoveEvent(self, event):
        if self._paused_at is None:
            x = 2 * event.position().x() / self.width() - 1
            y = event.position().y() / self.height()
            y = max(-1., min(1., (y - (.43 if self.close_up else .26)) * 3))
            self.motion.look(self._now(), (x, y))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.motion.look(self._now())
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.greet()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            draw_scene(painter, self.width(), self.height(),
                       self.motion.sample(self._now()), self.close_up)


class AIPetWidget(QWidget):
    STATE_LABELS = {'idle': '八千代在这里，陪你一起看。',
                    'thinking': '正在想怎么回复你…',
                    'speaking': '八千代有话想对你说。',
                    'happy': '见到你很开心。',
                    'error': '这次没能收到回复，再试一次吧。'}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(250, 320)
        self._state = 'idle'
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = PetCanvas(self)
        self.canvas.animation_finished.connect(lambda: self.set_state('idle'))
        layout.addWidget(self.canvas, 1)
        row = QHBoxLayout()
        self.greet_button = QPushButton('打招呼')
        self.greet_button.clicked.connect(self.canvas.greet)
        row.addWidget(self.greet_button)
        self.cry_button = QPushButton('哭哭')
        self.cry_button.setToolTip('看看八千代抱着玩偶掉眼泪的样子')
        self.cry_button.clicked.connect(self.canvas.cry)
        row.addWidget(self.cry_button)
        self.pause_button = QPushButton('暂停动作')
        self.pause_button.setCheckable(True)
        self.pause_button.toggled.connect(self._pause)
        row.addWidget(self.pause_button)
        self.zoom_button = QPushButton('近景')
        self.zoom_button.setCheckable(True)
        self.zoom_button.toggled.connect(self._zoom)
        row.addWidget(self.zoom_button)
        layout.addLayout(row)
        self.status = QLabel(self.STATE_LABELS['idle'])
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

    def _zoom(self, close):
        self.canvas.close_up = close
        self.canvas.update()
        self.zoom_button.setText('全身' if close else '近景')

    def _pause(self, paused):
        self.canvas.set_paused(paused)
        self.pause_button.setText('恢复动作' if paused else '暂停动作')

    def set_state(self, state, text=''):
        if state not in self.STATE_LABELS:
            state = 'idle'
        self._state = state
        self.status.setText(self.STATE_LABELS[state])
        self.canvas.set_state(state, text)
