import json
from dataclasses import replace
import unittest

from app.sources.catalog import parse_response
from app.sources.config import Site
from app.sources.provider import Provider
from app.sources.transport import Cancellation, SourceError
from source_samples import MemoryTransport, ROOT

SITE = Site("demo", "测试站", ROOT + "api?key=123")
ROW = dict(vod_id=13, vod_name="浮光", vod_year=2026, type_name="电影", vod_douban_score="8.6",
           vod_duration="95分钟", vod_area="中国", vod_director="甲", vod_actor="乙,丙",
           vod_pic="/poster.jpg?s=private", vod_pic_slide=ROOT + "hero.jpg",
           vod_content="<p>一起去看星星。&nbsp;从这里出发</p><script>untrusted()</script>",
           vod_play_url="正片$" + ROOT + "sample.mp4")


def parse(**changes):
    return parse_response(SITE, json.dumps({"list": [dict(ROW, **changes)]}).encode())[0]


class DiscoveryTests(unittest.TestCase):
    def test_real_douban_score_and_plain_metadata(self):
        film = parse()
        self.assertEqual(getattr(film, "rating", None), 8.6)
        self.assertEqual(film.overview, "一起去看星星。 从这里出发")
        self.assertEqual(film.duration, 5700)
        self.assertEqual((film.director, film.cast, film.area), ("甲", "乙,丙", "中国"))
        self.assertEqual(film.poster, ROOT + "poster.jpg?s=private")
        self.assertTrue(film.backdrop.endswith("hero.jpg"))
        self.assertNotIn("private", repr(film))

    def test_missing_score_is_not_the_station_score(self):
        for score in ("", 0, None, "10.1", "nan", True, -1):
            with self.subTest(score=score):
                film = parse(vod_score=9.9, vod_douban_id=123, vod_douban_score=score,
                             vod_pic="https://127.0.0.1/local", vod_pic_slide="file:///C:/image")
                self.assertEqual(getattr(film, "rating", None), 0)
                self.assertFalse(film.poster or film.backdrop)

    def test_discover_public_listing_and_detail_merge(self):
        self.assertTrue(hasattr(Provider, "discover"))
        transport = MemoryTransport({"api": json.dumps({"list": [dict(ROW, vod_play_url="")]}).encode()})
        p = Provider(transport)
        film, = p.discover(SITE, 2, Cancellation())
        self.assertEqual(transport.requests, [ROOT + "api?key=123&ac=videolist&pg=2"])
        transport.samples["api"] = json.dumps({"list": [dict(vod_id=13, vod_name="浮光", vod_year=2026,
                                                             vod_play_url=ROW["vod_play_url"])]}).encode()
        detail = p.detail(film, Cancellation())
        self.assertEqual((detail.rating, detail.cast, detail.overview), (8.6, "乙,丙", film.overview))
        for site in (replace(SITE, enabled=False), replace(SITE, searchable=False)):
            with self.assertRaises(SourceError):
                p.discover(site, 1, Cancellation())
        self.assertEqual(len(transport.requests), 2)

    def test_ranking_keeps_versions_and_avoids_repeating_identical_editions(self):
        from app.sources import catalog
        self.assertTrue(hasattr(catalog, "recommendations"))
        original = parse()
        films = [original, replace(original, site=replace(SITE, key="mirror")),
                 replace(original, version="导演剪辑版"), parse(vod_name="无评分", vod_douban_score=None),
                 parse(vod_name="高分", vod_douban_score=9.2)]
        daily, high = catalog.recommendations(films, "2026-12-26")
        self.assertEqual(len(daily), 4)
        self.assertEqual([x.rating for x in high], [9.2, 8.6, 8.6])
        self.assertEqual(daily, catalog.recommendations(films, "2026-12-26")[0])
