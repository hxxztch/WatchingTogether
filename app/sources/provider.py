"""Catalog operations never call the webpage extractor or forward login headers."""
from dataclasses import replace
import threading
from urllib.parse import urlencode

from app.sources.catalog import parse_response
from app.sources.config import MAX_BYTES, api_base
from app.sources.health import Health, MeteredTransport
from app.sources.transport import SourceError, Transport

MAX_RESPONSE = 4 * 1024 * 1024


def request_url(site, **query):
    base = api_base(site.api)
    return base + ("&" if "?" in base else "?") + urlencode(query)


class Provider:
    def __init__(self, transport=None):
        self.transport = transport or Transport()
        self.health = Health()
        self._slots = threading.BoundedSemaphore(4)

    def for_site(self, site, kind="media"):
        return MeteredTransport(self.transport, self.health, site, kind)

    def probe(self, site, cancel):
        return self.health.probe(self, site, cancel)

    def subscription(self, url, cancel):
        data, _ = self.transport.get(url, 15, cancel, MAX_BYTES)
        return data

    def _request(self, site, cancel, **query):
        if not site.enabled:
            raise SourceError("站点已停用")
        while not self._slots.acquire(timeout=.1):
            cancel.check()
        try:
            cancel.check()
            data, _ = self.for_site(site, "api").get(
                request_url(site, **query), site.timeout, cancel, MAX_RESPONSE)
        finally:
            self._slots.release()
        cancel.check()
        return parse_response(site, data)

    def search(self, site, keyword, page, cancel):
        if not site.searchable:
            raise SourceError("站点未开启搜索")
        if not keyword.strip() or len(keyword) > 120 or not 1 <= page <= 9999:
            raise SourceError("请检查片名或页码")
        return self._request(site, cancel, ac="videolist", wd=keyword.strip(), pg=page)

    def discover(self, site, page, cancel):
        if not site.allows() or not 1 <= page <= 9999:
            raise SourceError("站点未启用搜索或页码无效")
        return self._request(site, cancel, ac="videolist", pg=page)

    def detail(self, film, cancel, *, refresh=False, information=False):
        if film.lines and not refresh:
            return film
        rows = self._request(film.site, cancel, ac="detail", ids=film.vod_id)
        for row in rows:
            if row.vod_id != film.vod_id:
                continue
            if (row.title != film.title or (film.year and row.year != film.year)
                    or any(getattr(row, key) and getattr(film, key)
                           and getattr(row, key) != getattr(film, key)
                           for key in ("season", "kind", "version", "language", "public_id"))):
                raise SourceError("详情与所选影片或版本不一致，请重新选择")
            if not row.lines and not information:
                if row.invalid:
                    raise SourceError("线路地址无效，仅支持 HTTPS MP4 和点播 HLS")
                raise SourceError("本站未提供可用线路")
            return replace(row, **{key: getattr(row, key) or getattr(film, key)
                                   for key in ("season", "kind", "version", "language",
                                               "public_id", "duration", "remarks", "rating",
                                               "overview", "director", "cast", "area", "poster",
                                               "backdrop", "popularity")})
        raise SourceError("未找到对应编号的详情")
