"""Offline acceptance for the six-site catalog and transport boundary."""
import json
from pathlib import Path
import queue
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from app import config
from app.sources.catalog import parse_lines, parse_response
from app.sources.config import MAX_BYTES, Site, SourceStore, preview, read_file
from app.sources.provider import Provider
from app.sources.search import Search
from app.sources.transport import (Cancellation, SourceError, Transport, _addresses,
                                   https_url, public_ip)


def site(index=1, **kwargs):
    return dict({"key": "site" + str(index), "name": "片库" + str(index),
                 "type": 1, "api": "https://EXAMPLE.invalid:443/vod/%s/" % index}, **kwargs)


def encoded(sites):
    return json.dumps({"sites": sites}).encode()


def film(**changes):
    return dict({"vod_id": 10, "vod_name": "样片", "vod_year": "2026"}, **changes)


class ConfigTests(unittest.TestCase):
    def test_six_sites_duplicate_key_and_api_path_query_and_flags(self):
        sites = [site(i) for i in range(6)]
        sites[0].update(enabled=1, quickSearch=False, changeable=0, timeout=0)
        sites[1].update(enabled=0, timeout=120)
        sites[2].update(searchable=False)
        sites[3].update(api="https://example.invalid/vod/0")
        sites[4].update(api="https://example.invalid/vod/0/?x=1")
        sites += [site(6, key="SITE0"), site(7, api="https://example.invalid/vod/0/?pg=2"),
                  site(8, type=3), site(9, headers={"secret": "PRIVATE"}),
                  site(10, api="file:///local"), site(11, type=True), site(12, enabled="false")]
        result = preview(encoded(sites))
        self.assertEqual((len(result.sites), result.duplicates, result.skipped), (6, 2, 5))
        self.assertNotIn("PRIVATE", repr(result))
        a, b, c, *others = result.sites
        self.assertEqual(a.api, "https://example.invalid/vod/0/")
        self.assertEqual((a.timeout, b.timeout), (1, 60))
        self.assertTrue(a.allows())
        self.assertFalse(a.allows(quick=True))
        self.assertFalse(a.allows(automatic=True))
        self.assertFalse(b.allows())
        self.assertFalse(c.allows())
        self.assertTrue(all(s.allows(quick=True, automatic=True) for s in others))

    def test_limit_malformed_and_bom(self):
        result = preview(b"\xef\xbb\xbf" + encoded([site(n) for n in range(130)]))
        self.assertEqual((len(result.sites), result.skipped), (128, 2))
        for bad in (b"{}", b"null", b"{", b"[" * 3000, b"x" * (MAX_BYTES + 1)):
            with self.assertRaises(SourceError):
                preview(bad)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "large.json"
            path.write_bytes(b" " * (MAX_BYTES + 1))
            with self.assertRaises(SourceError):
                read_file(path)

    def test_same_parameters_in_another_order_do_not_rewrite_signed_api(self):
        base = "https://example.invalid/path/"
        result = preview(encoded([site(api=base + "?z=A%2Fb&a=4"),
                                  site(2, api=base + "?a=4&z=A%2Fb")]))
        self.assertEqual(result.duplicates, 1)
        self.assertEqual(result.sites[0].api, base + "?z=A%2Fb&a=4")

    def test_atomic_apply_cancel_and_management(self):
        with tempfile.TemporaryDirectory() as root, patch.object(
                config, "CONFIG_PATH", str(Path(root) / "settings.json")):
            self.assertTrue(config.save(nickname="viewer"))
            store = SourceStore()
            first = preview(encoded([site()]))
            self.assertTrue(store.apply(first))
            self.assertFalse(store.apply(None))
            self.assertFalse(store.apply(preview(encoded([])), append=False))
            self.assertFalse(store.apply(first))
            with patch("app.config.os.replace", side_effect=OSError):
                with self.assertRaises(SourceError):
                    store.enable("site1", False)
            self.assertTrue(store.sites[0].enabled)
            self.assertEqual(SourceStore().sites, first.sites)
            self.assertTrue(store.apply(preview(encoded([site(2)]))))
            store.enable("site1", False)
            self.assertFalse(SourceStore().sites[0].enabled)
            store.remove("site1")
            self.assertEqual([s.key for s in SourceStore().sites], ["site2"])
            self.assertEqual(config.load()["nickname"], "viewer")


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.site = Site.parse(site(api="https://example.invalid/vod/?a=A%2fb&ac=x&wd=x&PG=8&%69ds=x&b=$1&b=2"))
        self.transport = MagicMock()
        self.provider = Provider(self.transport)
        self.cancel = Cancellation()

    def reply(self, rows):
        self.transport.get.return_value = json.dumps({"data": {"list": rows}}).encode(), ""

    def test_query_with_escaped_business_parameters_and_nested_detail(self):
        self.reply([film(), film(), {}, film(vod_id=11)])
        rows = self.provider.search(self.site, "A B&", 2, self.cancel)
        self.assertEqual(len(rows), 2)
        self.assertEqual(self.transport.get.call_args.args[0],
                         "https://example.invalid/vod/?a=A%2fb&b=$1&b=2&ac=videolist&wd=A+B%26&pg=2")
        self.assertEqual(self.transport.get.call_args.args[1], 12)
        self.reply([film(vod_id=99), film(vod_play_url="正片$https://example.invalid/a.mp4?q=2$3")])
        detail = self.provider.detail(rows[0], self.cancel)
        self.assertEqual(detail.lines[0].episodes[0].url, "https://example.invalid/a.mp4?q=2$3")
        self.assertEqual(self.transport.get.call_args.args[0],
                         "https://example.invalid/vod/?a=A%2fb&b=$1&b=2&ac=detail&ids=10")
        self.assertIs(self.provider.detail(detail, self.cancel), detail)
        self.assertEqual(self.transport.get.call_count, 2)

    def test_no_line_wrong_identity_and_wrong_year(self):
        self.reply([film()])
        target, = self.provider.search(self.site, "样片", 1, self.cancel)
        for entry in (film(), film(vod_id=20), film(vod_name="预告"), film(vod_year=2020),
                      film(vod_year=None), film(vod_play_url="invalid")):
            if entry != film() and "vod_play_url" not in entry:
                entry["vod_play_url"] = "https://example.invalid/v.mp4"
            self.reply([entry])
            with self.subTest(row=entry), self.assertRaises(SourceError):
                self.provider.detail(target, self.cancel)
        for bad in (b'{}', b'{"list":[null]}', b'[1]', b'invalid'):
            with self.assertRaises(SourceError):
                parse_response(self.site, bad)
        self.assertEqual(parse_response(self.site, b'{"list":[]}'), ())

    def test_lines_keep_pairing_empty_slots_and_signed_urls(self):
        direct = "https://example.invalid/ok.MP4?sig=$one$two&x=%2F"
        lines, invalid = parse_lines("空$$$正片$$$备用", "$$$" + direct
                                     + "#第二集$https://example.invalid/t.m3u8?k=$9#坏$file:///x.mp4"
                                     "$$$#第三集$https://example.invalid/other.mp4##invalid")
        self.assertEqual([line.name for line in lines], ["正片", "备用"])
        self.assertEqual(invalid, 2)
        self.assertEqual(lines[0].episodes[0].url, direct)
        self.assertFalse(lines[0].episodes[0].explicit)
        self.assertTrue(lines[0].episodes[1].url.endswith("k=$9"))
        self.assertNotIn("$one", repr(lines))
        for unsupported in ("a", "a.mpd", "a.html?x=.mp4", "a.ts"):
            self.assertEqual(parse_lines("", "https://example.invalid/" + unsupported), ((), 1))

    def test_six_sites_bounded_partial_results_timeout_and_late_cancellation(self):
        lock, release = threading.Lock(), threading.Event()
        outputs = queue.Queue()
        sites = preview(encoded([site(n) for n in range(6)])).sites
        search = Search(self.provider)
        active = peak = 0

        def fetch(target, keyword, page, cancel):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            try:
                if keyword == "old":
                    release.wait(2)
                    return "stale"
                if target.key == "site1":
                    raise socket.timeout()
                if target.key == "site2":
                    return ()
                time.sleep(.02)
                return parse_response(target, json.dumps({"list": [film(), film()]}).encode())
            finally:
                with lock:
                    active -= 1

        try:
            with patch.object(self.provider, "search", side_effect=fetch):
                self.assertEqual(search.start(sites, "old", 1, outputs.put), 6)
                self.assertEqual(search.start(sites, "new", 1, outputs.put), 6)
                release.set()
                results = [outputs.get(timeout=2) for _ in sites]
                self.assertTrue(all(item.token is search.token for item in results))
                self.assertEqual(sum(r.error == "请求超时" for r in results), 1)
                self.assertEqual(sum(r.value == () for r in results), 1)
                self.assertEqual(sum(len(r.value or ()) for r in results), 4)
                self.assertLessEqual(peak, 4)
                self.assertTrue(outputs.empty())
        finally:
            release.set()
            search.close()


class TransportTests(unittest.TestCase):
    def test_literal_and_dns_restrictions(self):
        for host in ("127.0.0.1", "0.0.0.0", "10.1.2.3", "169.254.169.254", "224.0.0.1",
                     "[::1]", "[::ffff:7f00:1]", "localhost", "2130706433", "100.64.0.1",
                     "host.local", "user:pass@host.test", "host.test:0", "host.test\\@attacker.test"):
            with self.subTest(host=host), self.assertRaises(SourceError):
                https_url("https://" + host + "/")
        self.assertTrue(public_ip("8.8.8.8"))
        answers = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))
                   for ip in ("8.8.8.8", "192.168.0.1")]
        with patch("socket.getaddrinfo", return_value=answers), self.assertRaises(SourceError):
            _addresses("example.invalid", 443, time.monotonic() + 2, Cancellation())

    def test_unsafe_redirects_loops_and_response_limits(self):
        for target, count in (("https://127.0.0.1/", 1), ("file:///local", 1), ("/loop", 4)):
            with patch("app.sources.transport._PinnedConnection") as conn:
                reply = conn.return_value.getresponse.return_value.__enter__.return_value
                reply.status, reply.getheader.return_value = 302, target
                with self.assertRaises(SourceError):
                    Transport().get("https://example.invalid/", 3, Cancellation(), 16)
                self.assertEqual(conn.call_count, count)
        with patch("app.sources.transport._PinnedConnection") as conn:
            reply = conn.return_value.getresponse.return_value.__enter__.return_value
            reply.status, reply.length, reply.getheader.return_value = 200, None, "identity"
            reply.read.return_value = b"x" * 17
            with self.assertRaises(SourceError):
                Transport().get("https://example.invalid/", 3, Cancellation(), 16)
            reply.read.assert_called_once_with(17)
