"""Rebuild clear, finite HLS playlists. No provider text or URI reaches mpv."""
import math
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

from app.sources.transport import SourceError, https_url, read_media

MAX_PLAYLIST = 1024 * 1024
MAX_SEGMENTS = 10000


@dataclass(frozen=True)
class Playlist:
    manifest: bytes
    resources: dict = field(repr=False)


def _resolve(base, uri):
    if not uri or re.search(r'[\s"\\\x00-\x1f]', uri):
        raise SourceError("分片地址无效")
    return https_url(urljoin(base, uri))


def _read(transport, url, timeout, cancel):
    data, final = read_media(lambda budget: transport.get(url, budget, cancel, MAX_PLAYLIST), timeout, cancel)
    try:
        lines = [line.strip() for line in data.decode("utf-8-sig").splitlines() if line.strip()]
    except UnicodeError:
        raise SourceError("播放列表编码无效") from None
    if not lines or lines[0] != "#EXTM3U":
        raise SourceError("点播播放列表无效")
    for line in lines:
        if line.startswith(("#EXT-X-KEY", "#EXT-X-SESSION-KEY")) and line != "#EXT-X-KEY:METHOD=NONE":
            raise SourceError("暂不支持加密或需鉴权的分片")
        if line.startswith(("#EXT-X-BYTERANGE", "#EXT-X-I-FRAMES-ONLY", "#EXT-X-PART:",
                            "#EXT-X-DEFINE", "#EXT-X-GAP")):
            raise SourceError("暂不支持此播放列表格式")
    return lines, final


def playlist(transport, url, timeout, cancel):
    lines, base = _read(transport, url, timeout, cancel)
    variants = []
    for index, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF:"):
            if "AUDIO=" in line or "VIDEO=" in line or index + 1 >= len(lines):
                continue
            bandwidth = re.search(r"[:,]\s*BANDWIDTH=(\d{1,10})\b", line)
            variants.append((int(bandwidth[1]) if bandwidth else 0, _resolve(base, lines[index + 1])))
    if variants:
        limit = getattr(transport, "bitrate_limit", 0)
        fitting = [item for item in variants if 0 < item[0] <= limit] if limit else variants
        choice = max(fitting) if fitting else min((i for i in variants if i[0]), default=variants[0])
        lines, base = _read(transport, choice[1], timeout, cancel)
    if "#EXT-X-ENDLIST" not in lines:
        raise SourceError("仅支持已完结的点播 HLS，不支持直播或独立音轨")

    out, resources = [], {}
    pending = None
    total = longest = 0
    fragmented = False
    for line in lines[1:]:
        if line == "#EXT-X-ENDLIST":
            break
        if line.startswith("#EXT-X-MAP:"):
            match = re.fullmatch(r'#EXT-X-MAP:URI="([^"]+)"', line)
            if not match or len(resources) >= MAX_SEGMENTS:
                raise SourceError("分片初始化信息无效")
            key = "init%d.mp4" % len(resources)
            resources[key] = _resolve(base, match[1])
            out.append('#EXT-X-MAP:URI="%s"' % key)
            fragmented = True
        elif line.startswith("#EXTINF:"):
            match = re.fullmatch(r"#EXTINF:(\d{1,5}(?:\.\d{1,12})?)(?:,.*)?", line)
            if pending or not match or not 0 < float(match[1]) <= 3600:
                raise SourceError("分片时长无效")
            pending = match[1]
        elif line == "#EXT-X-DISCONTINUITY":
            out.append(line)
        elif not line.startswith("#"):
            if pending is None or len(resources) >= MAX_SEGMENTS:
                raise SourceError("分片数量或顺序无效")
            total += float(pending)
            longest = max(longest, float(pending))
            key = "part%d.%s" % (len(resources), "m4s" if fragmented else "ts")
            resources[key] = _resolve(base, line)
            out.extend(["#EXTINF:" + pending + ",", key])
            pending = None
    if not 0 < total <= 86400 or pending:
        raise SourceError("播放列表不完整或时长超限")
    manifest = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-PLAYLIST-TYPE:VOD", "#EXT-X-MEDIA-SEQUENCE:0",
                "#EXT-X-TARGETDURATION:%d" % math.ceil(longest)]
    return Playlist(("\n".join(manifest + out + ["#EXT-X-ENDLIST"]) + "\n").encode("ascii"), resources)
