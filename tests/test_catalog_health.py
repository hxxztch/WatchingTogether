from dataclasses import replace
import json
import time
import unittest

from app.sources.provider import Provider
from app.sources.stream import prepare
from app.sources.transport import Cancellation, Cancelled, SourceError
from source_samples import MemoryTransport, ROOT
from test_catalog_discovery import ROW, SITE


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.video = b"\x00\x00\x00\x20ftyp" + bytes(700000)
        self.listing = json.dumps({"list": [ROW]}).encode()
        self.transport = MemoryTransport({"api": self.listing, "sample.mp4": self.video})
        self.provider = Provider(self.transport)
        self.cancel = Cancellation()

    def test_limited_sample_not_a_full_video_and_separate_playback_metrics(self):
        self.assertTrue(hasattr(self.provider, "probe"))
        measured = self.provider.probe(SITE, self.cancel)
        self.assertGreaterEqual(measured.latency_ms, 0)
        self.assertGreater(measured.download_bps, 0)
        self.assertEqual(measured.status, "样片可读")
        self.assertEqual(measured.probe_bytes, 256 * 1024)
        self.assertEqual(measured.payload_bytes, len(self.listing) + measured.probe_bytes)
        self.assertEqual(measured.playback_bytes, 0)
        self.assertNotIn("private", repr(measured))
        prepare(self.provider.for_site(SITE), ROOT + "sample.mp4", 5, self.cancel)
        updated = self.provider.health.snapshot(SITE)
        self.assertEqual(updated.playback_bytes, len(self.video))
        self.assertEqual(updated.payload_bytes, measured.payload_bytes + len(self.video))
        self.assertEqual(self.provider.health.snapshot(replace(SITE, key="other")).payload_bytes, 0)

    def test_unavailable_invalid_disabled_and_cancelled(self):
        self.assertTrue(hasattr(self.provider, "probe"))
        with self.assertRaises(SourceError):
            self.provider.probe(replace(SITE, enabled=False), self.cancel)
        self.assertFalse(self.transport.requests)
        self.transport.samples["sample.mp4"] = b"Not a video"
        measured = self.provider.probe(SITE, self.cancel)
        self.assertEqual(measured.status, "仅接口可达")
        self.assertFalse(measured.download_bps)
        self.transport.samples["api"] = b"broken"
        measured = self.provider.probe(SITE, self.cancel)
        self.assertEqual(measured.status, "接口异常")
        self.cancel.cancel()
        with self.assertRaises(Cancelled):
            self.provider.probe(SITE, self.cancel)
        self.assertEqual(self.provider.health.snapshot(SITE).status, "接口异常")

    def test_hls_samples_media_only_after_validated_vod_manifest(self):
        self.assertTrue(hasattr(self.provider, "probe"))
        self.transport.samples["api"] = json.dumps({"list": [dict(ROW, vod_play_url=ROOT + "v.m3u8")]}).encode()
        self.transport.samples["v.m3u8"] = b"#EXTM3U\n#EXTINF:3,\ns.ts\n#EXT-X-ENDLIST\n"
        self.transport.samples["s.ts"] = (b"G" + b"\0" * 187) * 2000
        result = self.provider.probe(SITE, self.cancel)
        self.assertEqual(result.status, "样片可读")
        self.assertEqual(result.probe_bytes, 262144)
        self.transport.samples["v.m3u8"] = b"#EXTM3U\n#EXTINF:3,\nhttps://127.0.0.1/s.ts\n#EXT-X-ENDLIST\n"
        result = self.provider.probe(SITE, self.cancel)
        self.assertEqual(result.status, "仅接口可达")
        self.assertEqual(self.transport.requests.count(ROOT + "s.ts"), 1)

    def test_recent_sample_selects_a_sustainable_muxed_variant(self):
        master = (b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=500000\nlow.m3u8\n"
                  b"#EXT-X-STREAM-INF:BANDWIDTH=1200000\nmid.m3u8\n"
                  b"#EXT-X-STREAM-INF:BANDWIDTH=3000000\nhi.m3u8\n")
        self.transport.samples["master.m3u8"] = master
        for name in ("low", "mid", "hi"):
            self.transport.samples[name + ".m3u8"] = b"#EXTM3U\n#EXTINF:3,\ns.ts\n#EXT-X-ENDLIST\n"
        for speed, age, expected in ((0, 0, "hi"), (65000, 0, "low"), (218000, 0, "mid"),
                                     (218000, 1900, "hi"), (900000, 0, "hi")):
            self.provider.health._set(SITE, download_bps=speed, probe_bytes=262144, checked=time.time() - age)
            prepare(self.provider.for_site(SITE), ROOT + "master.m3u8", 5, self.cancel)
            self.assertEqual(self.transport.requests[-1], ROOT + expected + ".m3u8")

    def test_actual_reader_speed_can_guide_next_load_without_a_manual_probe(self):
        self.provider.health.traffic(SITE, 1024 * 1024, "media", 5.0)
        self.assertLess(self.provider.for_site(SITE).bitrate_limit, 2_000_000)
        self.assertGreater(self.provider.for_site(SITE).bitrate_limit, 1_000_000)
        self.assertEqual(self.provider.health.snapshot(SITE).status, "未检测")
