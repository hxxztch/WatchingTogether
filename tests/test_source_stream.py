import http.client
import unittest

from app.sources.playlist import playlist
from app.sources.stream import Gateway, prepare
from app.sources.transport import Cancellation, SourceError
from source_samples import MemoryTransport, ROOT


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.cancel = Cancellation()

    def manifest(self, body):
        transport = MemoryTransport({"media.m3u8": ("#EXTM3U\n" + body).encode()})
        return playlist(transport, ROOT + "media.m3u8", 5, self.cancel)

    def test_vod_master_and_signed_segments_are_opaque(self):
        transport = MemoryTransport({
            "master.m3u8": b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nsmall.m3u8\n"
                           b"#EXT-X-STREAM-INF:BANDWIDTH=2\nmedia.m3u8\n",
            "media.m3u8": b'#EXTM3U\n#EXT-X-MAP:URI="start.mp4?private"\n'
                          b'#EXTINF:7.5,private\nfrag.m4s?sig=$private\n#EXT-X-ENDLIST\n',
        })
        plan = prepare(transport, ROOT + "master.m3u8", 10, self.cancel)
        self.assertEqual(transport.requests, [ROOT + "master.m3u8", ROOT + "media.m3u8"])
        self.assertIn(ROOT + "frag.m4s?sig=$private", plan.resources.values())
        self.assertIn(b"part1.m4s", plan.first)
        self.assertNotIn(b"private", plan.first)
        self.assertNotIn("private", repr(plan))
        self.assertNotIn(b"://", plan.first)

    def test_live_key_and_internal_references_are_refused(self):
        for body in ("#EXTINF:4,\npart.ts", "#EXTINF:4,\nhttp://example.invalid/x.ts\n#EXT-X-ENDLIST",
                     "#EXTINF:4,\nhttps://[::1]/x.ts\n#EXT-X-ENDLIST",
                     '#EXT-X-MAP:URI="file:///secret"\n#EXTINF:4,\na.m4s\n#EXT-X-ENDLIST',
                     '#EXT-X-KEY:METHOD=AES-128,URI="https://example.invalid/key"\n'
                     '#EXTINF:4,\na.ts\n#EXT-X-ENDLIST',
                     "#EXTINF:4,\nhttps://169.254.1.1/video\n#EXT-X-ENDLIST"):
            with self.subTest(body=body), self.assertRaises(SourceError):
                self.manifest(body)

    def test_only_capability_can_read_local_ranges_and_close_revokes_it(self):
        data = b"\0\0\0\x20ftyp" + b"A" * 4096
        transport = MemoryTransport({"sample.mp4": data})
        gateway = Gateway(prepare(transport, ROOT + "sample.mp4", 5, self.cancel))

        def request(path, **headers):
            client = http.client.HTTPConnection(gateway.authority, timeout=2)
            try:
                client.request("GET", path, headers=headers)
                response = client.getresponse()
                return response.status, response.read()
            finally:
                client.close()

        try:
            path = gateway.prefix + "video.mp4"
            self.assertEqual(request(path, Range="bytes=3-12"), (206, data[3:13]))
            self.assertEqual(request("/video.mp4")[0], 404)
            self.assertEqual(request(path + "?remote")[0], 404)
            self.assertEqual(request(path, Origin="https://example.invalid")[0], 404)
            self.assertEqual(request(path, Host="example.invalid")[0], 404)
            self.assertEqual(request(path, Range="bytes=10-1")[0], 416)
            self.assertEqual(len(transport.requests), 1)
        finally:
            gateway.close()
            gateway.thread.join(2)
        self.assertFalse(gateway.thread.is_alive())

    def test_not_all_suffixes_are_playable(self):
        transport = MemoryTransport({"bad.mp4": b"#EXTM3U\n#EXTINF:3,\nfile:///bad"})
        with self.assertRaises(SourceError):
            prepare(transport, ROOT + "bad.mp4", 5, self.cancel)
