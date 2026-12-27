"""A per-playback loopback reader. Only opaque local resource names reach libmpv."""
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import re
import secrets
from socketserver import TCPServer
import threading
from urllib.parse import urlsplit

from app.sources.catalog import play_url
from app.sources.playlist import playlist
from app.sources.read_ahead import ReadAhead
from app.sources.transport import Cancellation, RetryableError, SourceError, read_media

CHUNK = 2 * 1024 * 1024
MIN_CHUNK = 256 * 1024
MAX_SEGMENT = 32 * 1024 * 1024
MAX_VIDEO = 128 * 1024 * 1024 * 1024


def _chunk_size(limit):
    chunk = CHUNK
    while limit and chunk > MIN_CHUNK and chunk * 8 > 2 * limit:
        chunk //= 2
    return chunk


def _mp4_chunk(transport, url, offset, timeout, cancel, chunk):
    end = offset + chunk - 1
    with transport.open(url, timeout, cancel, "bytes=%d-%d" % (offset, end)) as (response, _):
        if response.status == 206:
            match = re.fullmatch(r"bytes (\d{1,12})-(\d{1,12})/(\d{1,12})",
                                 response.getheader("Content-Range", ""))
            if not match or int(match[1]) != offset or int(match[2]) != min(end, int(match[3]) - 1):
                raise SourceError("站点返回的播放范围不正确")
            size = int(match[3])
        elif response.status == 200 and not offset and response.length and response.length <= CHUNK:
            size = response.length
        else:
            raise SourceError("本站 MP4 不支持分段定位")
        if not offset < size <= MAX_VIDEO:
            raise SourceError("视频大小无效")
        data = response.read((size if response.status == 200 else chunk) + 1)
        expected = size if response.status == 200 else min(size - offset, chunk)
        if len(data) != expected:
            raise RetryableError("视频片段不完整")
        if not offset and data[4:8] not in (b"ftyp", b"moov", b"free", b"mdat", b"wide"):
            raise SourceError("返回内容不是 MP4 视频")
        return data, size


@dataclass(frozen=True)
class Prepared:
    transport: object
    timeout: int
    url: str = field(repr=False)
    first: bytes = field(repr=False)
    size: int
    resources: dict = field(default_factory=dict, repr=False)
    chunk: int = CHUNK

    @property
    def format(self):
        return "hls" if self.resources else "mov"

    @property
    def name(self):
        return "index.m3u8" if self.resources else "video.mp4"

    def segment(self, name, cancel):
        data, _ = read_media(lambda budget: self.transport.get(
            self.resources[name], budget, cancel, MAX_SEGMENT), self.timeout, cancel)
        if name.endswith(".ts"):
            valid = len(data) >= 376 and data[0] == data[188] == 0x47
        else:
            valid = data[4:8] in (b"ftyp", b"styp", b"moov", b"moof", b"sidx", b"emsg")
        if not valid:
            raise SourceError("暂不支持该分片格式")
        return data

    def block(self, offset, cancel):
        if offset == 0:
            return self.first
        data, size = read_media(lambda budget: _mp4_chunk(
            self.transport, self.url, offset, budget, cancel, self.chunk), self.timeout, cancel)
        if size != self.size:
            raise SourceError("视频内容已变化")
        return data

    def pieces(self, data, start, end, cancel, reader=None):
        if self.resources:
            yield data[start:end + 1]
            return
        # The first range may be smaller to start playback on an unmeasured link.
        # Align all later ranges to its end, including requests after a seek.
        first_end = len(self.first)
        while start <= end:
            cancel.check()
            offset = 0 if start < first_end else start - (start - first_end) % self.chunk
            next_offset = offset + self.chunk if offset else first_end
            following = (next_offset,) if next_offset <= end else ()
            block = reader.read(offset, following) if reader else self.block(offset, cancel)
            chunk = block[start - offset:end - offset + 1]
            yield chunk
            start += len(chunk)


def prepare(transport, url, timeout, cancel):
    url = play_url(url)
    if urlsplit(url).path.lower().endswith(".m3u8"):
        parsed = playlist(transport, url, timeout, cancel)
        return Prepared(transport, timeout, url, parsed.manifest, len(parsed.manifest), parsed.resources)
    limit = getattr(transport, "bitrate_limit", 0)
    initial = _chunk_size(limit) if limit else MIN_CHUNK
    data, size = read_media(lambda budget: _mp4_chunk(transport, url, 0, budget, cancel, initial),
                            timeout, cancel)
    return Prepared(transport, timeout, url, data, size, chunk=_chunk_size(getattr(transport, "bitrate_limit", 0)))


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never log the capability, media URL or provider response.

    def do_GET(self):
        server = self.server
        if (self.headers.get("Host") != server.authority or self.headers.get("Origin") is not None
                or not self.path.startswith(server.prefix)):
            self.send_error(404)
            return
        name = self.path[len(server.prefix):]
        plan = server.plan
        if name != plan.name and name not in plan.resources:
            self.send_error(404)
            return
        try:
            if name == plan.name:
                data, size = plan.first, plan.size
            else:
                data = server.reader.read(name, server.next_parts[name])
                size = len(data)
            requested = self.headers.get("Range")
            start, end = 0, size - 1
            if requested:
                match = re.fullmatch(r"bytes=(\d{1,12})-(\d{0,12})", requested)
                if not match:
                    self.send_error(416)
                    return
                start = int(match[1])
                end = min(int(match[2]), end) if match[2] else end
                if start > end:
                    self.send_error(416)
                    return
            self.send_response(206 if requested else 200)
            self.send_header("Content-Type", "application/vnd.apple.mpegurl" if name.endswith(".m3u8")
                             else "video/mp2t" if name.endswith(".ts") else "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Cache-Control", "no-store")
            if requested:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            self.end_headers()
            for piece in plan.pieces(data, start, end, server.cancel, server.reader):
                self.wfile.write(piece)
        except SourceError:
            if not server.cancel.event.is_set():
                server.failed.set()
        except OSError:
            pass  # Seek, replacement or shutdown interrupted the local reader.


class Gateway(ThreadingHTTPServer):
    """The endpoint cannot proxy arbitrary paths. Closing revokes its one capability."""
    allow_reuse_address = False

    def server_bind(self):
        # HTTPServer's default reverse lookup can block Qt on a flaky DNS link.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def __init__(self, plan):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.timeout = .1
        self.cancel = Cancellation()
        self.failed = threading.Event()
        self.slots = threading.BoundedSemaphore(4)
        self.plan = plan
        parts = tuple(plan.resources)
        self.next_parts = {key: parts[i + 1:i + 3] for i, key in enumerate(parts)}
        self.reader = ReadAhead(plan.segment if parts else plan.block, self.cancel)
        self.authority = "127.0.0.1:%d" % self.server_port
        self.prefix = "/" + secrets.token_urlsafe(24) + "/"
        self.url = "http://" + self.authority + self.prefix + plan.name
        self.thread = threading.Thread(target=self._serve, daemon=True, name="catalog-media")
        self.thread.start()

    def process_request(self, request, client_address):
        if self.cancel.event.is_set() or not self.slots.acquire(False):
            self.shutdown_request(request)
            return
        request.settimeout(10)
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        self.failed.set()

    def _serve(self):
        with self:
            while not self.cancel.event.is_set():
                self.handle_request()

    def close(self):
        self.reader.close()
