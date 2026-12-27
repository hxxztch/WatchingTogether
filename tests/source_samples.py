"""Generate a silent test pattern locally, and stand in for an HTTPS origin."""
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import urlsplit

from app.sources.transport import SourceError

ROOT = "https://media.example.invalid/"


def make_samples(root):
    encoder = shutil.which("ffmpeg")
    if not encoder:
        import imageio_ffmpeg
        encoder = imageio_ffmpeg.get_ffmpeg_exe()
    common = [encoder, "-loglevel", "error", "-nostdin", "-y"]
    subprocess.run(common + ["-f", "lavfi", "-i", "testsrc2=size=480x270:rate=24",
                             "-t", "14", "-an", "-pix_fmt", "yuv420p", "-vcodec", "libx264",
                             "-preset", "ultrafast", "-g", "48", "-crf", "15", "sample.mp4"],
                   cwd=root, check=True, timeout=40)
    subprocess.run(common + ["-i", "sample.mp4", "-c", "copy", "-hls_time", "2",
                              "-hls_playlist_type", "vod", "sample.m3u8"],
                   cwd=root, check=True, timeout=30)
    subprocess.run(common + ["-i", "sample.mp4", "-c", "copy", "-hls_time", "2",
                              "-hls_segment_type", "fmp4", "-hls_playlist_type", "vod", "fragmented.m3u8"],
                   cwd=root, check=True, timeout=30)
    return {p.name: p.read_bytes() for p in Path(root).iterdir() if p.is_file()}


class MemoryTransport:
    def __init__(self, samples):
        self.samples = samples
        self.requests = []

    def _read(self, url, cancel):
        cancel.check()
        self.requests.append(url)
        assert url.startswith(ROOT)
        path = urlsplit(url).path[1:]
        if path not in self.samples:
            raise SourceError("请求失败（HTTP 403）")
        return self.samples[path]

    def get(self, url, timeout, cancel, limit):
        data = self._read(url, cancel)
        assert len(data) <= limit
        return data, url

    @contextmanager
    def open(self, url, timeout, cancel, byte_range=None):
        data = self._read(url, cancel)
        match = re.fullmatch(r"bytes=(\d+)-(\d+)", byte_range)
        start, end = int(match[1]), min(int(match[2]), len(data) - 1)
        response = BytesIO(data[start:end + 1])
        response.status = 206
        response.getheader = lambda *args: "bytes %d-%d/%d" % (start, end, len(data))
        yield response, url
