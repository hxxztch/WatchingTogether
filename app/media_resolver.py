"""Resolve a single media selection without depending on Qt or mpv."""
import json
import re
import urllib.request
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import parse_qs, unquote, urlsplit

from app.bilibili import BilibiliClient, BilibiliError, DEFAULT_HEADERS


@dataclass
class MediaSource:
    url: str = field(repr=False)
    title: str
    audio: str = field(default="", repr=False)
    bili: Optional[dict] = field(default=None, repr=False)

    @classmethod
    def from_catalog(cls, gateway, title):
        # Catalog addresses cannot be submitted to yt-dlp or the direct URL path.
        from app.sources.stream import Gateway
        if not isinstance(gateway, Gateway) or gateway.cancel.event.is_set():
            raise ValueError("影视库播放任务已失效")
        return cls(gateway.url, title)


def url_title(url):
    parts = urlsplit(url)
    return unquote(parts.path.rstrip("/").split("/")[-1]) or parts.hostname or "网页视频"


def is_direct(url):
    return urlsplit(url).path.lower().endswith(
        (".mp4", ".mkv", ".avi", ".m3u8", ".flv", ".webm", ".mov"))


class MediaResolver:
    def __init__(self, cookie="", quality=120):
        self.cookie = cookie
        self.quality = quality
        self._bili_api = BilibiliClient()

    def resolve(self, url):
        if is_direct(url):
            return MediaSource(url, url_title(url))
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        bvid = re.search(r"BV[a-zA-Z0-9]{10}", parts.path)
        if bvid and (host == "bilibili.com" or host.endswith(".bilibili.com")):
            return self._resolve_bilibili(bvid.group(), parts.query)
        return self._resolve_ytdlp(url)

    def _resolve_bilibili(self, bvid, query):
        req = urllib.request.Request(
            "https://api.bilibili.com/x/web-interface/view?bvid=" + bvid,
            headers=DEFAULT_HEADERS)
        with urllib.request.urlopen(req, timeout=15) as response:
            resp = json.loads(response.read().decode("utf-8"))
        if resp.get("code") != 0:
            raise BilibiliError("未能获取视频信息，请检查链接后重试。")
        data = resp["data"]
        pages = data.get("pages") or []
        try:
            requested = int(parse_qs(query).get("p", ["1"])[0])
        except ValueError:
            requested = 1
        # Combo item data and Bilibili's p parameter are both one-based page numbers.
        entries = [(int(item.get("page", i)), item) for i, item in enumerate(pages, 1)]
        number, selected = next((entry for entry in entries if entry[0] == requested),
                                entries[0] if entries else (1, {}))
        title = data.get("title") or bvid
        if len(entries) > 1:
            title += " · " + (selected.get("part") or "P" + str(number))
        info = {
            "title": title, "bvid": bvid, "avid": data["aid"],
            "cid": selected.get("cid") or data["cid"],
            "pages": [(n, p.get("part") or "P" + str(n)) for n, p in entries],
            "page": number,
        }
        return self._streams(info, strict=False)

    def resolve_quality(self, info):
        return self._streams(info, strict=True)

    def _streams(self, info, strict):
        video, audio, actual, qualities = self._bili_api.fetch_streams(
            info["avid"], info["cid"], self.quality, cookie=self.cookie, strict=strict)
        if not video:
            raise BilibiliError("未能获取视频流，请稍后重试。")
        return MediaSource(video, info["title"], audio,
                           dict(info, current_qn=actual, quality_map=qualities))

    @staticmethod
    def _resolve_ytdlp(url):
        # The packaged Python extractor runs in the cancellable resolver process.
        # Do not leave an external executable running after replacing a request.
        try:
            from yt_dlp import YoutubeDL
            options = {"quiet": True, "no_warnings": True, "format": "best[ext=mp4]/best",
                       "socket_timeout": 15, "retries": 1, "extractor_retries": 1,
                       "noplaylist": True}
            with YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=False) or {}
                video = info.get("url") or (info.get("requested_formats") or [{}])[0].get("url")
                if video:
                    return MediaSource(video, info.get("title") or url_title(url))
        except Exception:
            # mpv also understands direct sources without a recognized extension.
            pass
        return MediaSource(url, url_title(url))


def resolve_in_child(output, resolve, selection):
    """Keep work and credentials inside a spawned process and its private pipe."""
    with output:
        try:
            result = resolve(selection)
        except BilibiliError as exc:
            output.send((None, str(exc), getattr(exc, "available", None)))
        except Exception:
            output.send((None, "网页视频解析失败，请检查链接后重试。", None))
        else:
            output.send((result, "", None))
