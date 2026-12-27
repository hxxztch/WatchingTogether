"""Coordinate media selection, stream replacement and the associated controls."""
import os
import re
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QTimer, Signal

from app.config import load as load_config
from app.diagnostics import record_action
from app.media_resolver import MediaResolver, MediaSource, is_direct, url_title
from app.media_task import MediaTask


class MediaSession(QObject):
    stopped = Signal()
    opened = Signal()
    manual_requested = Signal()

    def __init__(self, player, controls, status, parent):
        super().__init__(parent)
        self.player = player
        self.controls = controls
        self.status = status
        self.bili = None
        self.gateway = None
        self._request = None
        self._loading_web = False
        self.task = MediaTask(self)
        self.task.completed.connect(self._resolved)
        self.task.failed.connect(self._failed)
        self.info_timer = QTimer(self, interval=2000)
        self.info_timer.timeout.connect(self._refresh_info)
        self.info_timer.start()
        player.media_ready.connect(self._ready)
        player.media_load_failed.connect(self._load_failed)
        controls.audio_selected.connect(player.set_audio_track)
        controls.quality_selected.connect(self.change_quality)
        controls.page_changed.connect(self.change_page)

    def _ready(self):
        if self.player.is_loading or not self.player.has_media:
            return
        if not self.bili:
            self.controls.set_audio_tracks(self.player.get_audio_tracks())
        if self._loading_web and not self._request:
            self.status("视频已加载", "#4CAF50")
        self._loading_web = False

    def _load_failed(self):
        self._loading_web = False
        self.status("视频加载失败，请检查文件、切换清晰度或重新打开链接。", "#b36b4a")

    def _refresh_info(self):
        if self.player.is_loading or not self.player.has_media:
            return
        label = self.player.get_quality_label()
        if label:
            self.controls.set_resolution(label)

    def _show_selection(self):
        info = self.bili
        if info:
            qualities = info["quality_map"]
            pages = info["pages"]
            self.controls.set_video_quality(qualities.get(str(info["current_qn"]), ""), qualities)
            self.controls.set_pages(pages if len(pages) > 1 else [], info["page"])
        else:
            self.controls.set_video_quality("", None)
            self.controls.set_pages([], 0)
        self.controls.set_quality_busy(False)

    def cancel(self):
        self.task.cancel()
        if self._request:
            self._request = None
            self._show_selection()

    def stop(self):
        self.cancel()
        self._close_gateway()
        self._loading_web = False
        self.player.stop()
        self.bili = None
        self._show_selection()
        self.controls.set_audio_tracks([])
        self.controls.set_position(0, 0)
        self.controls.set_playing(False)
        self.controls.set_media_title("尚未打开视频")
        self.stopped.emit()

    def shutdown(self):
        self.info_timer.stop()
        self._close_gateway()
        self._request = None
        return self.task.shutdown()

    def open_file(self, path):
        record_action("media.open", source="local")
        self.manual_requested.emit()
        self.cancel()
        name = os.path.basename(path.replace("\\", "/"))
        self._load(MediaSource(path, name), "本地视频")

    def open_url(self, url, quality=120):
        url = url.strip() if isinstance(url, str) else ""
        if re.fullmatch(r"BV[a-zA-Z0-9]{10}(?:\?.*)?", url):
            url = "https://www.bilibili.com/video/" + url
        try:
            parts = urlsplit(url)
            if not parts.hostname or parts.scheme not in ("http", "https", "rtsp", "rtmp"):
                raise ValueError
        except (ValueError, TypeError):
            self.status("请输入有效的视频网址。", "#b36b4a")
            return
        record_action("media.open", source="url")
        self.manual_requested.emit()
        if is_direct(url) or parts.scheme in ("rtsp", "rtmp"):
            self.cancel()
            self._load(MediaSource(url, url_title(url)), "网页视频")
            return
        self._request = "open"
        self.controls.set_quality_busy(True)
        self.status("正在解析网页视频…")
        resolver = MediaResolver(load_config().get("bili_cookie", ""), quality)
        self.task.start(url, resolver.resolve)

    def change_page(self, page):
        info = self.bili
        if not info or not any(number == page for number, _ in info["pages"]):
            return
        # Preserve the active selection until a new stream is accepted by mpv.
        self.open_url(f"https://www.bilibili.com/video/{info['bvid']}?p={page}", info["current_qn"])

    def change_quality(self, selection):
        info = self.bili
        if not info or not selection:
            return
        if self._request or self.player.is_loading:
            self.status("视频正在加载，请稍后切换", "#95724f")
            return
        qualities = info["quality_map"]
        key = str(selection)
        if key not in qualities:
            key = next((number for number, title in qualities.items() if title == selection), "")
        if not key.isdigit():
            return
        if int(key) == info["current_qn"] and self.player.duration > 0:
            self.status("当前已是所选清晰度", "#95724f")
            return
        self._request = "quality"
        self.controls.set_quality_busy(True)
        self.status("正在获取清晰度：" + qualities[key], "#95724f")
        resolver = MediaResolver(load_config().get("bili_cookie", ""), int(key))
        self.task.start(info, resolver.resolve_quality)

    def _failed(self, message, available=None):
        if self._request == "quality" and available and self.bili:
            self.bili["quality_map"] = available
        self._request = None
        self._show_selection()
        self.status(message, "#b36b4a")

    def _resolved(self, source):
        if self._request is None:
            return
        self._load(source, "bilibili" if source.bili else "网页视频")

    def _close_gateway(self):
        if self.gateway:
            self.gateway.close()
            self.gateway = None

    def open_catalog(self, prepared, title, position=0, playing=True):
        from app.sources.stream import Gateway
        self.cancel()
        gateway = Gateway(prepared)
        try:
            source = MediaSource.from_catalog(gateway, title)
            self._load(source, "影视库", gateway=gateway, position=position, playing=playing)
        finally:
            if self.gateway is not gateway:
                gateway.close()
        return self.gateway is gateway

    def _load(self, source, kind, *, gateway=None, position=0, playing=True):
        switching = self._request == "quality"
        try:
            # Capture position and pause state after resolution, including room corrections.
            position = self.player.position if switching else position
            playing = self.player.is_playing if switching else playing
            if gateway:
                self.player.load_catalog(gateway, position, playing)
            elif source.audio:
                self.player.load_dash(source.url, source.audio, playing, position)
            elif source.bili:
                self.player.replace_flv(source.url, position, playing)
            else:
                self.player.load(source.url, resume_play=playing)
        except Exception as exc:
            self._failed("视频加载失败：" + type(exc).__name__)
            return
        self._close_gateway()
        self.gateway = gateway
        self._request = None
        self.bili = source.bili
        self.controls.set_audio_tracks([])
        self._show_selection()
        self.controls.set_media_title(source.title, kind)
        self._loading_web = kind != "本地视频"
        if self._loading_web:
            self.status("正在加载视频…", "#95724f")
        if not switching:
            self.opened.emit()
