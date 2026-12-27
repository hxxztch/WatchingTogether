"""A slow but deterministic origin, accessed through the real loopback reader."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import threading
import time
import unittest
from unittest.mock import patch

from app.sources.stream import CHUNK, Gateway, prepare
from app.sources.transport import Cancellation, SourceError
from source_samples import MemoryTransport, ROOT


class DelayedOrigin(MemoryTransport):
    def __init__(self, delay=.08):
        data = {"index.m3u8": ("#EXTM3U\n" + "".join(
            "#EXTINF:2,\n%d.ts\n" % n for n in range(6)) + "#EXT-X-ENDLIST\n").encode()}
        data.update({str(i) + ".ts": (b"G" + bytes([i]) * 187) * 800 for i in range(6)})
        super().__init__(data)
        self.delay = delay
        self.entered = []
        self.running = self.peak = 0
        self.lock = threading.Lock()
        self.bad = set()

    def get(self, url, timeout, cancel, limit):
        if url.endswith(".m3u8"):
            return super().get(url, timeout, cancel, limit)
        with self.lock:
            self.entered.append(url)
            self.running += 1
            self.peak = max(self.peak, self.running)
        try:
            cancel.event.wait(self.delay)
            cancel.check()
            if url in self.bad:
                raise SourceError("模拟中断")
            return super().get(url, timeout, cancel, limit)
        finally:
            with self.lock:
                self.running -= 1


def fetch(gateway, name, headers=None):
    client = http.client.HTTPConnection(gateway.authority, timeout=3)
    try:
        client.request("GET", gateway.prefix + name, headers=headers or {})
        response = client.getresponse()
        assert response.status in (200, 206)
        return response.read()
    finally:
        client.close()


def series(origin):
    gateway = Gateway(prepare(origin, ROOT + "index.m3u8", 5, Cancellation()))
    try:
        elapsed = []
        for i in (0, 1, 2, 3, 4, 5, 3, 4):
            start = time.monotonic()
            data = fetch(gateway, "part%d.ts" % i)
            elapsed.append(round((time.monotonic() - start) * 1000, 1))
            assert data == origin.samples["%d.ts" % i]
        return elapsed
    finally:
        gateway.close()
        gateway.thread.join(1)


class CacheTests(unittest.TestCase):
    def test_gateway_creation_on_gui_thread_never_looks_up_a_hostname(self):
        origin = DelayedOrigin(0)
        prepared = prepare(origin, ROOT + "index.m3u8", 5, Cancellation())
        with patch("socket.getfqdn", side_effect=AssertionError("reverse DNS in UI thread")):
            gateway = Gateway(prepared)
        try:
            self.assertTrue(gateway.authority.startswith("127.0.0.1:"))
        finally:
            gateway.close()
            gateway.thread.join(1)

    def test_unmeasured_source_can_start_before_a_full_block_arrives(self):
        raw = b"\0\0\0\0ftyp" + bytes(2 * CHUNK)
        source = MemoryTransport({"clip.mp4": raw})
        token = Cancellation()
        plan = prepare(source, ROOT + "clip.mp4", 5, token)
        self.assertLessEqual(len(plan.first), 256 * 1024)
        self.assertEqual(len(source.requests), 1)
        split = len(plan.first)
        for start, end in ((split - 1, split + 4), (split + CHUNK - 4, split + CHUNK + 16),
                           (0, len(raw) - 1), (len(raw) - 3, len(raw) - 1)):
            self.assertEqual(b"".join(plan.pieces(plan.first, start, end, token)), raw[start:end + 1])

    def test_weak_network_reduces_first_range_without_changing_unaligned_seek(self):
        raw = b"\0\0\0\0ftyp" + bytes(3 * CHUNK)
        source = MemoryTransport({"clip.mp4": raw})
        source.bitrate_limit = 650000
        plan = prepare(source, ROOT + "clip.mp4", 5, Cancellation())
        self.assertLessEqual(len(plan.first), 512 * 1024)
        start, end = len(plan.first) - 32, 2 * len(plan.first) + 45
        self.assertEqual(b"".join(plan.pieces(plan.first, start, end, Cancellation())), raw[start:end + 1])

    def test_transient_failure_retries_once_in_budget_without_reloading_movie(self):
        from app.sources.transport import RetryableError
        origin = DelayedOrigin(.01)
        prepared = prepare(origin, ROOT + "index.m3u8", 2, Cancellation())
        data = origin.samples["0.ts"]
        with patch.object(origin, "get", side_effect=[RetryableError("暂时中断"), (data, ROOT)]) as read:
            self.assertEqual(prepared.segment("part0.ts", Cancellation()), data)
            self.assertEqual(read.call_count, 2)
            self.assertLess(read.call_args[0][1], 2)
        with patch.object(origin, "get", side_effect=SourceError("格式无效")) as read:
            with self.assertRaises(SourceError):
                prepared.segment("part0.ts", Cancellation())
            self.assertEqual(read.call_count, 1)
        with patch.object(origin, "get", side_effect=RetryableError("仍在中断")) as read:
            with self.assertRaises(RetryableError):
                prepared.segment("part0.ts", Cancellation())
            self.assertEqual(read.call_count, 2)

    def test_short_interruption_during_manifest_request_keeps_the_selected_line(self):
        from app.sources.transport import RetryableError
        origin = DelayedOrigin(.01)
        listing = (origin.samples["index.m3u8"], ROOT + "index.m3u8")
        with patch.object(origin, "get", side_effect=[RetryableError("连接中断"), listing]) as read:
            prepared = prepare(origin, ROOT + "index.m3u8", 3, Cancellation())
            self.assertEqual(prepared.format, "hls")
            self.assertEqual(read.call_count, 2)
            self.assertLess(read.call_args[0][1], 3)

    def test_sequence_prefetch_and_revisit(self):
        origin = DelayedOrigin()
        series(origin)
        self.assertEqual(len(origin.requests), 7)  # playlist + six distinct segments
        self.assertTrue(2 <= origin.peak <= 3)

    def test_duplicate_readers_only_download_once(self):
        origin = DelayedOrigin()
        gateway = Gateway(prepare(origin, ROOT + "index.m3u8", 5, Cancellation()))
        try:
            with ThreadPoolExecutor(3) as clients:
                results = list(clients.map(lambda _: fetch(gateway, "part0.ts"), range(3)))
            self.assertEqual(results, [origin.samples["0.ts"]] * 3)
            self.assertEqual(origin.entered.count(ROOT + "0.ts"), 1)
            self.assertTrue(all(path.endswith(("0.ts", "1.ts", "2.ts")) for path in origin.entered))
        finally:
            gateway.close()
            gateway.thread.join(1)

    def test_failed_prefetch_does_not_poison_active_playback(self):
        origin = DelayedOrigin(.04)
        origin.bad.add(ROOT + "1.ts")
        gateway = Gateway(prepare(origin, ROOT + "index.m3u8", 5, Cancellation()))
        try:
            self.assertEqual(fetch(gateway, "part0.ts"), origin.samples["0.ts"])
            end = time.monotonic() + 1
            while origin.running and time.monotonic() < end:
                time.sleep(.005)
            self.assertIn(ROOT + "1.ts", origin.entered)
            self.assertFalse(gateway.failed.is_set())
            origin.bad.clear()
            self.assertEqual(fetch(gateway, "part1.ts"), origin.samples["1.ts"])
        finally:
            gateway.close()
            gateway.thread.join(1)

    def test_overlapping_mp4_ranges_use_one_aligned_block(self):
        raw = b"\0\0\0\0ftyp" + b"a" * CHUNK + b"b" * CHUNK + b"c" * 50
        source = MemoryTransport({"clip.mp4": raw})
        gateway = Gateway(prepare(source, ROOT + "clip.mp4", 4, Cancellation()))
        try:
            for offset in (CHUNK - 3, CHUNK + 21, CHUNK + 44):
                region = {"Range": "bytes=%d-%d" % (offset, offset + 100)}
                self.assertEqual(fetch(gateway, "video.mp4", region), raw[offset:offset + 101])
            self.assertEqual(len(source.requests), 2)
        finally:
            gateway.close()
            gateway.thread.join(1)
