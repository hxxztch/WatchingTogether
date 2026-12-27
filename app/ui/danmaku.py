"""Danmaku (bullet comment) overlay - transparent floating window."""
import random
from PySide6.QtWidgets import QApplication, QWidget, QLabel
from PySide6.QtCore import Qt, QTimer, QRect, QRectF
from PySide6.QtGui import QColor, QFont, QPainter, QPen


class BufferIndicator(QWidget):
    """An input-transparent indicator on the native video overlay, including PiP."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(156, 80)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.angle = 0
        self.text = ""
        self.hide()

    def set_message(self, text):
        self.text = text
        self.setAccessibleName(text)
        self.setVisible(bool(text))
        self.update()

    def rotate(self):
        self.angle = (self.angle + 12) % 360
        self.update()

    def paintEvent(self, event):
        paint = QPainter(self)
        paint.setRenderHint(QPainter.Antialiasing)
        paint.setPen(Qt.NoPen)
        paint.setBrush(QColor(15, 18, 25, 206))
        paint.drawRoundedRect(QRectF(self.rect()), 16, 16)
        circle = QRectF(self.width() / 2 - 14, 13, 28, 28)
        paint.setBrush(Qt.NoBrush)
        paint.setPen(QPen(QColor(255, 255, 255, 54), 3))
        paint.drawEllipse(circle)
        paint.setPen(QPen(QColor("#ffd397"), 3, Qt.SolidLine, Qt.RoundCap))
        paint.drawArc(circle, -self.angle * 16, 108 * 16)
        paint.setPen(Qt.white)
        paint.drawText(0, 47, self.width(), 24, Qt.AlignCenter, self.text)
        paint.end()


class DanmakuOverlay(QWidget):
    """Transparent floating window for danmaku, stays on top of the player."""

    def __init__(self, parent=None):
        # The native owner follows the video between the theatre and PiP.
        # A permanent main-window owner would hide PiP overlays on minimize.
        super().__init__(None)
        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setStyleSheet("background: transparent;")
        self._labels = []
        self._cover = False
        self.indicator = BufferIndicator(self)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.setInterval(33)
        self._colors = [
            "#ffffff", "#ffcc00", "#00ccff", "#ff6699",
            "#66ff66", "#ff9900", "#cc66ff", "#66ccff",
        ]
        self._lane = 0
        self._target = None  # QWidget whose position we track
        self.enabled = True

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        if not self.enabled:
            self.clear()
        self._sync_position()

    def show_buffer(self, message, cover=False):
        self._cover = bool(message and cover)
        self.indicator.set_message(message)
        self._sync_position()
        self.update()

    def paintEvent(self, event):
        # A translucent native tool window can retain alpha in its backing store.
        # Erase the previous dirty region before Qt composites the children.
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(event.rect(), QColor("#0b0e14") if self._cover else Qt.transparent)
        painter.end()

    def clear(self):
        for item in self._labels:
            item['label'].hide()
            item['label'].deleteLater()
        self._labels.clear()
        self._lane = 0
        self._sync_position()

    def track(self, widget):
        """Track this widget's position and size on screen."""
        if widget is not self._target:
            self.hide()
        self._target = widget
        self._sync_position()

    def _sync_position(self):
        content = (self.enabled and self._labels) or self.indicator.text
        if not content or not self._target:
            self._timer.stop()
            self.hide()
            return
        if not self._timer.isActive():
            self._timer.start()
        if (not self._target.isVisible() or self._target.window().isMinimized()
                or QApplication.activeModalWidget() or QApplication.activePopupWidget()):
            self.hide()
            return
        area = QRect(self._target.mapToGlobal(self._target.rect().topLeft()), self._target.size())
        if self.geometry() != area:
            self.setGeometry(area)
            self.update()
        if not self.isVisible():
            # raise_ cannot move a normal tool window above the topmost PiP.
            # Rebind while hidden to avoid orphaned frames on the old host.
            host = self._target.window()
            if self.parentWidget() is not host:
                # Qt can retain the original Win32 owner when reparenting
                # an existing tool HWND. Recreate just the hidden overlay.
                if self.windowHandle():
                    self.destroy()
                flags = self.windowFlags() & ~Qt.WindowStaysOnTopHint
                self.setParent(host, flags | (host.windowFlags() & Qt.WindowStaysOnTopHint))
            self.show()
            self.raise_()
        if self.indicator.text:
            self.indicator.move((self.width() - self.indicator.width()) // 2,
                                (self.height() - self.indicator.height()) // 2)
            self.indicator.raise_()

    def show_danmaku(self, sender: str, text: str, image=None):
        if not self.enabled or not self._target or len(self._labels) >= 40:
            return
        label = QLabel(f"{sender}: {text}", self)
        label.setTextFormat(Qt.PlainText)
        color = random.choice(self._colors)
        label.setStyleSheet(
            f"color: {color}; font-size: 16px; font-weight: bold; "
            f"background: transparent; padding: 2px 0;"
        )
        font = QFont("Microsoft YaHei", 14, QFont.Bold)
        label.setFont(font)
        if image:
            from app.ui.gif_images import set_label_image
            try:
                set_label_image(label, image, 64)
            except ValueError:
                label.deleteLater()
                return
        label.adjustSize()

        w = self._target.width()
        h = self._target.height()
        if w < 100:
            w = 800
        if h < 100:
            h = 600

        y = 10 + self._lane * 72
        self._lane = (self._lane + 1) % 4
        if y + label.height() > h - 60:
            y = max(10, h - label.height() - 60)

        label.move(w, y)
        label.show()

        self._labels.append({
            "label": label,
            "x": float(w),
            "y": y,
            "speed": random.uniform(1.5, 3.5),
        })
        self._sync_position()

    def _tick(self):
        self._sync_position()
        if self.indicator.isVisible():
            self.indicator.rotate()
        to_remove = []
        for item in self._labels:
            item["x"] -= item["speed"]
            lbl = item["label"]
            lbl.move(int(item["x"]), item["y"])
            if item["x"] < -lbl.width():
                to_remove.append(item)
        for item in to_remove:
            item["label"].hide()
            item["label"].deleteLater()
            self._labels.remove(item)
        if to_remove and not self._labels:
            self._sync_position()
