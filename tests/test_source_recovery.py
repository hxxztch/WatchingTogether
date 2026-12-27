"""Selection equivalence, bounded recovery, subscription rollback and private records."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import config
from app.catalog_protocol import same_work
from app.sources.catalog import Choice, Episode, Film, Line
from app.sources.config import SourceStore, Site, preview
from app.sources.matching import metadata, unique_match
from app.sources.provider import Provider
from app.sources.records import Records
from app.sources.recovery import Attempts, MAX_ATTEMPTS
from app.sources.transport import Cancellation, SourceError
from source_samples import MemoryTransport, ROOT

VIDEO = b"\0\0\0\x20ftyp" + b"v" * 128


def film(index=1, address="stale.mp4"):
    site = Site(str(index), "演示片库", ROOT + "api" + str(index))
    ep = Episode("第2集", ROOT + address)
    return Film(site, str(index), "正片", "2026", "电视剧", "1", "完整版", "中文", 90,
                lines=(Line("主线", (ep,)),))


def first(target):
    return Choice(target, target.lines[0], target.lines[0].episodes[0])


def response(index, lines, **updates):
    row = dict(vod_id=index, vod_name="正片", vod_year=2026, type_name="电视剧", vod_season=1,
               vod_lang="中文", vod_version="完整版", duration_seconds=90,
               vod_play_from="$$$".join(name for name, _ in lines),
               vod_play_url="$$$".join("第2集$" + ROOT + url for _, url in lines))
    row.update(updates)
    return json.dumps({"list": [row]}).encode()


class MatchingTests(unittest.TestCase):
    def test_same_episode_labels_and_unresolved_candidates(self):
        target = film()
        desired = metadata(first(target))
        other = replace(target, lines=(Line("备用", (Episode("EP02", ROOT + "v.mp4"),)),))
        self.assertEqual(first(target).identity, first(other).identity)
        self.assertTrue(same_work(desired, metadata(first(other))))
        self.assertEqual(unique_match(desired, [other]), first(other))
        incomplete = replace(film(3), lines=())
        self.assertIsNone(unique_match(desired, [other, incomplete]))
        self.assertEqual(unique_match(desired, [other, replace(incomplete, year="2020")]), first(other))
        self.assertFalse(same_work(desired, dict(desired, episode="第2集 预告")))

    def test_different_identifiers_same_episode_versus_ambiguous_alternatives(self):
        desired = metadata(first(film()))
        self.assertNotIn("vod_id", desired)
        target = film(2, "new.mp4")
        self.assertEqual(unique_match(desired, [target]), first(target))
        self.assertIsNone(unique_match(desired, [target, film(3)]))
        self.assertNotIn("new.mp4", repr(desired))
        for changes in ({"version": "导演剪辑版"}, {"duration": 104}, {"kind": "花絮"},
                        {"remarks": "预告"}, {"language": "粤语"}, {"season": "2"},
                        {"year": ""}, {"year": "2020"}, {"title": "正片 2"}, {"version": ""},
                        {"lines": (Line("主线", (Episode("第3集", ROOT + "new.mp4"),)),)}):
            with self.subTest(changes=changes):
                self.assertIsNone(unique_match(desired, [replace(target, **changes)]))
        special = replace(target, public_id="douban:321")
        self.assertIsNone(unique_match(dict(desired, public_id="douban:123"), [special]))
        no_label = replace(target, lines=(Line("1", (Episode("第2集", ROOT + "v.mp4", False),)),))
        self.assertIsNone(unique_match(desired, [no_label]))
        for label in ("预告", "粤语", "导演剪辑版"):
            conflict = replace(target, lines=(replace(target.lines[0], name=label),))
            with self.subTest(label=label), self.assertRaises(ValueError):
                metadata(first(conflict))

    def test_expired_address_refreshes_only_once_and_preserves_signed_query(self):
        transport = MemoryTransport({"api1": response(1, [("主线", "new.mp4?k=$fresh")]),
                                     "new.mp4": VIDEO})
        attempts = Attempts(Provider(transport), [film().site], first(film()))
        choice, _ = attempts.prepare_next(Cancellation())
        self.assertTrue(choice.episode.url.endswith("k=$fresh"))
        self.assertEqual(transport.requests, [ROOT + "stale.mp4", ROOT + "api1?ac=detail&ids=1",
                                              ROOT + "new.mp4?k=$fresh"])
        with self.assertRaises(SourceError):
            attempts.prepare_next(Cancellation())
        self.assertEqual(len(transport.requests), 3)

    def test_current_then_same_site_then_uniquely_matching_other_station(self):
        sites = [film(i).site for i in range(1, 4)]
        sites[2] = replace(sites[2], changeable=False)
        transport = MemoryTransport({"api1": response(1, [("主线", "stale.mp4"), ("备用", "other.mp4")]),
                                     "api2": response(2, [("外站", "good.mp4")]), "good.mp4": VIDEO})
        attempts = Attempts(Provider(transport), sites, first(film()))
        choice, _ = attempts.prepare_next(Cancellation())
        self.assertEqual(choice.film.site, sites[1])
        self.assertEqual(attempts.count, 4)
        self.assertLessEqual(attempts.count, MAX_ATTEMPTS)
        self.assertEqual(transport.requests[2:4], [ROOT + "stale.mp4", ROOT + "other.mp4"])
        self.assertFalse(any("api3" in url for url in transport.requests))
        self.assertEqual(transport.requests[-1], ROOT + "good.mp4")

    def test_mismatch_and_ambiguous_sources_stop_before_playback(self):
        for variant in ("导演剪辑", "完整版"):
            data = {"api1": response(1, [("主线", "bad.mp4")], vod_year=2018),
                    "api2": response(2, [("1", "bad.mp4")], vod_version=variant),
                    "api3": response(3, [("1", "bad.mp4")], vod_version=variant), "bad.mp4": VIDEO}
            transport = MemoryTransport(data)
            attempts = Attempts(Provider(transport), [film(i).site for i in range(1, 4)], first(film()))
            with self.assertRaises(SourceError):
                attempts.prepare_next(Cancellation())
            self.assertNotIn(ROOT + "bad.mp4", transport.requests)
            self.assertEqual(attempts.count, 2)

    def test_subscription_failure_keeps_saved_config_and_history_has_no_streams(self):
        with tempfile.TemporaryDirectory() as root, patch.object(
                config, "CONFIG_PATH", str(Path(root) / "settings.json")):
            store = SourceStore()
            url = ROOT + "feed?x=token"
            payload = json.dumps({"sites": [film().site.as_config()]}).encode()
            transport = MemoryTransport({"feed": payload})
            provider = Provider(transport)
            catalog = preview(provider.subscription(url, Cancellation()))
            self.assertTrue(store.apply(catalog, subscription=url))
            previous = Path(config.CONFIG_PATH).read_bytes()
            transport.samples["feed"] = b"broken"
            with self.assertRaises(SourceError):
                preview(provider.subscription(url, Cancellation()))
            self.assertFalse(store.apply(preview(b'{"sites":[]}'), append=False))
            self.assertEqual(previous, Path(config.CONFIG_PATH).read_bytes())
            self.assertEqual(SourceStore().subscription, url)
            store.forget_subscription()
            self.assertFalse(SourceStore().subscription)
            records = Records()
            choice = first(film(address="watch.mp4?sig=private"))
            records.remember(choice, 4.4)
            records.remember(choice, 8)
            records.toggle(choice.film)
            self.assertEqual(len(Records().recent), 1)
            self.assertEqual(Records().recent[0].position, 8)
            self.assertTrue(Records().starred(choice.film))
            self.assertNotIn(b"private", Path(config.CONFIG_PATH).read_bytes())
            records.clear()
            self.assertFalse(Records().recent)
            self.assertTrue(Records().favorites)
