"""Run at most one disposable resolver process, retaining only the latest request."""
import multiprocessing

from PySide6.QtCore import QObject, QTimer, Signal

from app.media_resolver import resolve_in_child


class MediaTask(QObject):
    completed = Signal(object)
    failed = Signal(str, object)

    def __init__(self, parent=None, timeout_ms=60000):
        super().__init__(parent)
        self._context = multiprocessing.get_context("spawn")
        self._process = self._reader = self._pending = None
        self._poll = QTimer(self, interval=25)
        self._poll.timeout.connect(self._check)
        self.timeout_ms = timeout_ms
        self.deadline = QTimer(self, singleShot=True)
        self.deadline.timeout.connect(self._timeout)

    @property
    def busy(self):
        return self._reader is not None or self._pending is not None

    def cancel(self):
        self._pending = None
        self._discard()

    def _discard(self, terminate=True):
        self.deadline.stop()
        if self._reader is not None:
            self._reader.close()
            self._reader = None
        if self._process is not None:
            if terminate and self._process.is_alive():
                self._process.terminate()
            self._reap()

    def _reap(self):
        if self._process is not None and not self._process.is_alive():
            self._process.join()
            self._process.close()
            self._process = None
            self._poll.stop()

    def start(self, selection, resolve):
        self.cancel()
        self._pending = (selection, resolve)
        self._launch()

    def _launch(self):
        if self._process is not None or self._pending is None:
            return
        selection, resolve = self._pending
        self._pending = None
        reader = writer = None
        try:
            reader, writer = self._context.Pipe(duplex=False)
            process = self._context.Process(target=resolve_in_child,
                                            args=(writer, resolve, selection), daemon=True)
            process.start()
        except Exception:
            if reader is not None:
                reader.close()
            self.failed.emit("无法启动网页解析，请重试。", None)
            return
        finally:
            if writer is not None:
                writer.close()
        self._reader, self._process = reader, process
        self._poll.start()
        self.deadline.start(self.timeout_ms)  # A replacement never spends its deadline waiting for teardown.

    def _check(self):
        if self._reader is None:
            self._reap()
            self._launch()
            return
        try:
            if not self._reader.poll() and self._process.is_alive():
                return
            # A worker may have written its reply and exited between poll() and
            # is_alive(). With no writers left, recv() returns the data or EOF.
            result, error, available = self._reader.recv()
        except (EOFError, OSError, ValueError):
            result, error, available = None, "网页解析意外中断，请重试。", None
        self._discard(terminate=False)
        if error:
            self.failed.emit(error, available)
        else:
            self.completed.emit(result)

    def _timeout(self):
        self.cancel()
        self.failed.emit("网页视频解析超时，请稍后重试或打开视频直链。", None)

    def shutdown(self):
        self.cancel()
        if self._process is not None:
            self._process.join(timeout=0.2)
            self._reap()
        return self._process is None
