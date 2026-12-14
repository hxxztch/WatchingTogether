"""One resolver at a time; only the latest selection may update Qt."""
import threading
from PySide6.QtCore import QObject, QTimer, Signal


class MediaTask(QObject):
    completed = Signal(str, object)
    failed = Signal(str)
    _returned = Signal(int, str, object, bool)

    def __init__(self, parent=None, timeout_ms=60000):
        super().__init__(parent)
        self.generation = 0
        self.busy = False
        self.pending = None
        self.deadline = QTimer(self, singleShot=True, interval=timeout_ms)
        self.deadline.timeout.connect(self._timeout)
        self._returned.connect(self._finish)

    def cancel(self):
        self.generation += 1
        self.pending = None
        self.deadline.stop()

    def start(self, url, resolve):
        self.cancel()
        self.pending = (self.generation, url, resolve)
        self.deadline.start()
        self._launch()

    def _launch(self):
        if self.busy or self.pending is None:
            return
        generation, url, resolve = self.pending
        self.pending = None
        self.busy = True
        def work():
            try:
                result, ok = resolve(url), True
            except Exception:
                result, ok = None, False
            try:
                self._returned.emit(generation, url, result, ok)
            except RuntimeError:
                pass  # Window destroyed while request was running.
        threading.Thread(target=work, daemon=True).start()

    def _finish(self, generation, url, result, ok):
        self.busy = False
        if generation == self.generation:
            self.deadline.stop()
            if ok:
                self.completed.emit(url, result)
            else:
                self.failed.emit('网页视频解析失败，请检查链接后重试。')
        self._launch()

    def _timeout(self):
        self.cancel()
        self.failed.emit('网页视频解析超时，请稍后重试或打开视频直链。')
