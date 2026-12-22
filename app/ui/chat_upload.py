"""Prepare a single chat attachment off the UI thread and scope it to its room."""
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QFileDialog

from app.chat_media import MAX_ORIGINAL_BYTES, image_bytes
from app.ui.chat_images import IMAGE_FILTER, prepare_image


def prepare_variants(image):
    """Build a legacy preview once, regardless of the current room's capabilities."""
    raw = image_bytes(image)
    try:
        image_bytes(image, legacy=True)
    except ValueError:
        field = "image_large"
    else:
        if not raw.startswith((b"GIF87a", b"GIF89a")):
            return image, ""
        field = "animation"
    return prepare_image(raw, animate=False, legacy=True), field


def chat_payload(image, variants, large, gifs):
    preview, field = variants if variants is not None else prepare_variants(image)
    payload = {"type": "chat", "message": "[图片]", "image": preview}
    notice = ""
    if field == "image_large" and not large:
        notice = "当前房主版本较旧，已发送静态预览。更新房主后可发送较大表情。"
    elif field == "animation" and not gifs:
        notice = "此服务器暂不支持 GIF 动画，已按静态首帧发送。"
    elif field:
        payload[field] = image
    return payload, preview if notice else image, notice


class ChatUpload(QThread):
    prepared = Signal(str, object)
    feedback = Signal(str)

    def __init__(self, owner):
        super().__init__(owner)
        self.busy = False
        self._cancelled = False
        self._result = self._path = None
        self.finished.connect(self._finish)

    def choose(self):
        if self.busy:
            self.feedback.emit("正在处理上一张图片，请稍候。")
            return
        self.busy = True
        self._cancelled = False
        # The dialog runs a nested event loop. Leaving during selection also cancels it.
        try:
            path, _ = QFileDialog.getOpenFileName(self.parent(), "发送图片", "", IMAGE_FILTER)
            if not path or self._cancelled:
                self.busy = False
                return
            self._path = Path(path)
            self.feedback.emit("正在处理图片…")
            self.start()
        except (RuntimeError, OSError):
            self.busy = False
            self.feedback.emit("图片处理未能启动，请重试。")

    def cancel(self):
        self._cancelled = True
        if self.isRunning():
            self.requestInterruption()

    def run(self):
        try:
            with self._path.open("rb") as stream:
                raw = stream.read(MAX_ORIGINAL_BYTES + 1)
            if self.isInterruptionRequested():
                return
            image = prepare_image(raw)
            self._result = (image, prepare_variants(image), "")
        except ValueError as exc:
            self._result = ("", None, str(exc))
        except Exception:
            self._result = ("", None, "无法读取或处理图片，请检查文件后重试。")

    def _finish(self):
        result = self._result
        self._result = self._path = None
        self.busy = False
        if self._cancelled or result is None:
            return
        image, variants, error = result
        if error:
            self.feedback.emit(error)
        else:
            self.feedback.emit("图片已处理")
            self.prepared.emit(image, variants)
