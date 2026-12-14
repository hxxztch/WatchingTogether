"""Offline 2D Yachiyo companion, rendered with Qt (no browser or GPU required)."""
import math
from pathlib import Path
import sys
import time

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton


class PetCanvas(QWidget):
    animation_finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[2]))
        sheet = QPixmap(str(root / 'assets/yachiyo_pet/yachiyo-2d-sprites.png'))
        self.frames = []
        if not sheet.isNull() and sheet.width() % 2 == 0 and sheet.height() % 2 == 0:
            w, h = sheet.width() // 2, sheet.height() // 2
            self.frames = [sheet.copy((i % 2) * w, (i // 2) * h, w, h) for i in range(4)]
        self.state = 'idle'
        self.paused = False
        self._started = time.monotonic()
        self._reaction_until = 0.0
        self.setMinimumSize(220, 260)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip('点击八千代，和她打个招呼')
        self.setAccessibleName('幼版八千代动态立绘')
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._tick)

    def set_state(self, state):
        self.state = state
        self._started = time.monotonic()
        self._reaction_until = 0.0
        self.update()

    def greet(self):
        # Reactions must not erase the underlying API waiting/error state.
        self._reaction_until = time.monotonic() + 1.8
        self.update()

    def set_paused(self, paused):
        self.paused = paused
        if paused:
            self.timer.stop()
        elif self.isVisible() and self.frames:
            self.timer.start()
        self.update()

    def _tick(self):
        elapsed = time.monotonic() - self._started
        if (self.state == 'speaking' and elapsed >= 4.0) or (self.state == 'happy' and elapsed >= 1.8):
            self.animation_finished.emit()
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self._tick()
        if not self.paused and self.frames:
            self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.greet()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        if not self.frames:
            painter.setPen(QColor('#64566c'))
            painter.drawText(self.rect(), Qt.AlignCenter, '暂时无法显示八千代\n请检查角色素材是否完整')
            return
        now = time.monotonic()
        elapsed = now - self._started
        frame = 0
        if not self.paused:
            if now < self._reaction_until or self.state == 'happy':
                frame = 3
            elif elapsed % 3.8 > 3.64:
                frame = 1
            elif self.state == 'speaking':
                frame = 2 if int(elapsed / .18) % 2 == 0 else 0
        sprite = self.frames[frame]
        # Let the sheet's generous side margins extend outside the viewport.
        side = max(1.0, min(self.height() - 26.0, (self.width() - 28.0) * 1.75))
        baseline = self.height() - 16.0
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(94, 66, 109, 22))
        painter.drawEllipse(QRectF(self.width() / 2 - side * .12, baseline - 2, side * .24, 7))
        painter.translate(self.width() / 2, baseline)
        if not self.paused:
            phase = elapsed * 2.0
            painter.translate(0, -1.5 * (1.0 + math.sin(phase)))
            painter.scale(1.0, 1.0 + .003 * math.sin(phase))
            if self.state == 'thinking':
                painter.rotate(.6 * math.sin(elapsed * 1.4))
            elif now < self._reaction_until or self.state == 'happy':
                painter.rotate(1.2 * math.sin(elapsed * 4.0))
        painter.drawPixmap(QRectF(-side / 2, -side, side, side), sprite, QRectF(sprite.rect()))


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
        self.pause_button = QPushButton('暂停动作')
        self.pause_button.setCheckable(True)
        self.pause_button.toggled.connect(self._pause)
        row.addWidget(self.pause_button)
        layout.addLayout(row)
        self.status = QLabel(self.STATE_LABELS['idle'])
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

    def _pause(self, paused):
        self.canvas.set_paused(paused)
        self.pause_button.setText('恢复动作' if paused else '暂停动作')

    def set_state(self, state):
        if state not in self.STATE_LABELS:
            state = 'idle'
        self._state = state
        self.status.setText(self.STATE_LABELS[state])
        self.canvas.set_state(state)
