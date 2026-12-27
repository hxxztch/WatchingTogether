"""Preview user-selected sources; only explicit confirmation changes local settings."""
import json
import re
from dataclasses import dataclass, field, replace
from typing import Tuple
from urllib.parse import unquote_plus, urlsplit, urlunsplit

from app import config
from app.sources.transport import SourceError, https_url

MAX_BYTES = 2 * 1024 * 1024
MAX_SITES = 128
QUERY_KEYS = {"ac", "wd", "pg", "ids"}


def api_base(url):
    parts = urlsplit(https_url(url))
    # Avoid parse_qsl/urlencode round-trips through opaque business parameters.
    query = "&".join(token for token in parts.query.split("&")
                     if unquote_plus(token.partition("=")[0]).lower() not in QUERY_KEYS)
    return urlunsplit(parts._replace(query=query))


def _api_identity(api):
    # Compare equivalent query sets without rewriting the URL used on the wire.
    parts = urlsplit(api)
    return parts.netloc, parts.path, tuple(sorted(parts.query.split("&")))


def _text(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 80
            or re.search(r"[\x00-\x1f\x7f\ud800-\udfff<>]|://", value)):
        raise SourceError("站点标识或名称无效")
    return value.strip()


def _flag(value):
    if type(value) not in (int, bool, float) or value not in (0, 1):
        raise SourceError("开关应为布尔值或 0、1")
    return bool(value)


@dataclass(frozen=True)
class Site:
    key: str
    name: str
    api: str = field(repr=False)
    enabled: bool = True
    searchable: bool = True
    quick_search: bool = True
    changeable: bool = True
    timeout: int = 12

    @classmethod
    def parse(cls, item):
        if not isinstance(item, dict) or type(item.get("type")) is not int or item["type"] != 1:
            raise SourceError("仅支持 type=1 点播接口")
        if any(value and key.lower() in ("header", "headers", "http_headers", "cookie",
                                         "user-agent", "ua", "referer", "authorization")
               for key, value in item.items()):
            raise SourceError("暂不支持需要特殊请求头的站点")
        timeout = item.get("timeout", 12)
        if type(timeout) is not int:
            raise SourceError("超时须为整数秒")
        flags = [_flag(item.get(key, True))
                 for key in ("enabled", "searchable", "quickSearch", "changeable")]
        return cls(_text(item.get("key")), _text(item.get("name")),
                   api_base(item.get("api")), *flags, max(1, min(60, timeout)))

    def as_config(self):
        return {"key": self.key, "name": self.name, "api": self.api, "type": 1,
                "enabled": self.enabled, "searchable": self.searchable,
                "quickSearch": self.quick_search, "changeable": self.changeable,
                "timeout": self.timeout}

    def allows(self, *, quick=False, automatic=False):
        return (self.enabled and self.searchable and (not quick or self.quick_search)
                and (not automatic or self.changeable))


@dataclass(frozen=True)
class Preview:
    sites: Tuple[Site, ...]
    issues: Tuple[str, ...]
    duplicates: int
    skipped: int


def _preview(items, existing=()):
    if not isinstance(items, list):
        raise SourceError("配置中缺少 sites 数组")
    keys = {site.key.casefold() for site in existing}
    apis = {_api_identity(site.api) for site in existing}
    sites, issues = [], []
    duplicates = skipped = 0
    for number, item in enumerate(items, 1):
        try:
            site = Site.parse(item)
            key = site.key.casefold()
            identity = _api_identity(site.api)
            if key in keys or identity in apis:
                duplicates += 1
                reason = "标识重复" if key in keys else "接口重复"
            elif len(keys) >= MAX_SITES:
                skipped += 1
                reason = "超过 128 个站点"
            else:
                keys.add(key)
                apis.add(identity)
                sites.append(site)
                continue
        except SourceError as exc:
            skipped += 1
            reason = str(exc)
        if len(issues) < 100:
            issues.append("第 %d 项 · %s" % (number, reason))
    return Preview(tuple(sites), tuple(issues), duplicates, skipped)


def preview(data, existing=()):
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        raise SourceError("配置须为不超过 2 MiB 的 JSON 文件")
    try:
        obj = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise SourceError("无法读取配置，请检查 UTF-8 编码和 JSON 格式") from None
    return _preview(obj.get("sites") if isinstance(obj, dict) else None, existing)


def read_file(path):
    try:
        with open(path, "rb") as stream:
            data = stream.read(MAX_BYTES + 1)
    except OSError:
        raise SourceError("无法读取片源文件") from None
    if len(data) > MAX_BYTES:
        raise SourceError("片源文件不能超过 2 MiB")
    return data


class SourceStore:
    """The existing atomic config writer also protects credentials during updates."""
    def __init__(self):
        saved = config.load()
        entries = saved.get("catalog_sites", [])
        self.sites = _preview(entries).sites if isinstance(entries, list) else ()
        self.subscription = saved.get("catalog_subscription") or ""
        if self.subscription:
            try:
                self.subscription = https_url(self.subscription)
            except SourceError:
                self.subscription = ""

    def _save(self, sites, subscription):
        if not config.save(catalog_sites=[item.as_config() for item in sites],
                           catalog_subscription=subscription):
            raise SourceError("片源未保存，请检查配置目录的写入权限")
        self.sites, self.subscription = tuple(sites), subscription

    def apply(self, result, *, append=True, subscription=None):
        if not result or not result.sites:
            return False
        base = self.sites if append else ()
        additions = _preview([site.as_config() for site in result.sites], base).sites
        if not additions:
            return False
        url = self.subscription if subscription is None else https_url(subscription)
        self._save(base + additions, url)
        return True

    def enable(self, key, enabled):
        self._save([replace(site, enabled=enabled) if site.key == key else site
                    for site in self.sites], self.subscription)

    def remove(self, key):
        self._save([site for site in self.sites if site.key != key], self.subscription)

    def forget_subscription(self):
        self._save(self.sites, "")
