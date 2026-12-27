"""Session-only traffic counters and explicit, capped checks of an approved site."""
from contextlib import contextmanager
from dataclasses import dataclass, replace
import threading
import time
from urllib.parse import urlsplit

from app.sources.playlist import playlist
from app.sources.transport import Cancelled, SourceError

SAMPLE_BYTES = 256 * 1024


def byte_label(value):
    if value >= 1024 ** 3:
        return "%.2f GiB" % (value / 1024 ** 3)
    if value >= 1024 ** 2:
        return "%.1f MiB" % (value / 1024 ** 2)
    if value >= 1024:
        return "%.1f KiB" % (value / 1024)
    return "%d B" % value


@dataclass(frozen=True)
class Measurement:
    status: str = "未检测"
    reason: str = ""
    checked: float = 0
    latency_ms: int = 0
    download_bps: float = 0
    probe_bytes: int = 0
    payload_bytes: int = 0
    playback_bytes: int = 0
    playback_bps: float = 0
    playback_time: float = 0
    stalls: int = 0

    @property
    def speed(self):
        return byte_label(self.download_bps) + "/s" if self.download_bps else "—"

    @property
    def latency(self):
        return "%d ms" % self.latency_ms if self.latency_ms else "—"


class Health:
    def __init__(self):
        self.lock = threading.Lock()
        self.rows = {}

    def snapshot(self, site):
        with self.lock:
            return self.rows.get(site, Measurement())

    def _set(self, site, **values):
        with self.lock:
            result = replace(self.rows.get(site, Measurement()), **values)
            self.rows[site] = result
            return result

    def traffic(self, site, size, kind, elapsed):
        with self.lock:
            old = self.rows.get(site, Measurement())
            values = dict(payload_bytes=old.payload_bytes + size)
            if kind == "media":
                values["playback_bytes"] = old.playback_bytes + size
                if size >= 64 * 1024 and elapsed > 0:
                    speed = size / elapsed
                    if old.playback_bps and time.time() - old.playback_time < 1800:
                        speed = old.playback_bps * .65 + speed * .35
                    values.update(playback_bps=speed, playback_time=time.time())
            if kind == "api":
                values["latency_ms"] = max(1, round(elapsed * 1000))
            self.rows[site] = replace(old, **values)

    def stalled(self, site):
        with self.lock:
            old = self.rows.get(site, Measurement())
            self.rows[site] = replace(old, stalls=old.stalls + 1)

    def forget(self, sites):
        with self.lock:
            self.rows = {s: row for s, row in self.rows.items() if s in sites}

    def probe(self, provider, site, cancel):
        if not site.allows():
            raise SourceError("请先启用站点和检索开关")
        cancel.check()
        start = time.monotonic()
        status, reason, speed, size, latency = "接口异常", "", 0, 0, 0
        try:
            films = provider.discover(site, 1, cancel)
            latency = max(1, round((time.monotonic() - start) * 1000))
            status = "仅接口可达"
            if not films:
                raise SourceError("目录为空，没有可抽样的视频")
            film = next((entry for entry in films if entry.lines), films[0])
            if not film.lines:
                film = provider.detail(film, cancel)
            url = film.lines[0].episodes[0].url
            measured = provider.for_site(site, "probe")
            hls = urlsplit(url).path.lower().endswith(".m3u8")
            if hls:
                listing = playlist(measured, url, site.timeout, cancel)
                url = next(address for name, address in listing.resources.items() if name.startswith("part"))
            began = time.monotonic()
            with measured.open(url, site.timeout, cancel, "bytes=0-%d" % (SAMPLE_BYTES - 1)) as (response, _):
                if (not hls and response.status != 206 and
                        (not response.length or response.length > 2 * 1024 * 1024)):
                    raise SourceError("大文件不支持按范围定位")
                data = response.read(SAMPLE_BYTES)
                size = len(data)
            elapsed = max(.001, time.monotonic() - began)
            valid = data[4:8] in (b"ftyp", b"moov", b"wide", b"free", b"mdat")
            if hls:
                valid = (valid or data[4:8] in (b"styp", b"sidx", b"moof", b"emsg")
                         or (size >= 376 and data[0] == data[188] == 0x47))
            if not valid:
                raise SourceError("样本不是受支持的媒体格式")
            speed = size / elapsed
            status = "样片可读"
        except Cancelled:
            raise
        except SourceError as exc:
            reason = str(exc)
        cancel.check()
        return self._set(site, status=status, reason=reason, checked=time.time(),
                         latency_ms=latency, download_bps=speed, probe_bytes=size)


class _Response:
    def __init__(self, response, record):
        self.response, self.record = response, record

    def __getattr__(self, name):
        return getattr(self.response, name)

    def read(self, *args):
        data = self.response.read(*args)
        self.record(len(data))
        return data


class MeteredTransport:
    """Measure upstream payloads at the network boundary, never loopback or cache reads."""
    def __init__(self, transport, health, site, kind):
        self.transport, self.health, self.site, self.kind = transport, health, site, kind

    @property
    def bitrate_limit(self):
        row = self.health.snapshot(self.site)
        now = time.time()
        if row.playback_bps and now - row.playback_time < 1800 and row.playback_time > row.checked:
            return max(1, int(row.playback_bps * 8 * .75))
        if row.download_bps and row.probe_bytes >= 64 * 1024 and now - row.checked < 1800:
            return max(1, int(row.download_bps * 8 * .75))
        return 0

    def get(self, *args):
        start = time.monotonic()
        result = self.transport.get(*args)
        self.health.traffic(self.site, len(result[0]), self.kind, time.monotonic() - start)
        return result

    @contextmanager
    def open(self, *args):
        start = time.monotonic()

        def record(size):
            self.health.traffic(self.site, size, self.kind, time.monotonic() - start)

        with self.transport.open(*args) as (response, final):
            yield _Response(response, record), final
