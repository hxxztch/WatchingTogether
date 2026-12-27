"""Bounded type-1 VOD responses. Metadata never determines playability."""
from dataclasses import dataclass, field
from datetime import date
from html import unescape
import json
import math
import random
import re
from typing import Tuple
from urllib.parse import urljoin, urlsplit

from app.catalog_protocol import episode_key
from app.sources.config import Site
from app.sources.transport import SourceError, https_url

MAX_RESULTS = 200
MAX_EPISODES = 2000


def text(value, limit=120):
    if type(value) is int and value.bit_length() < 64:
        value = str(value)
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if (len(value) > limit or re.search(r"[\x00-\x1f\x7f\ud800-\udfff<>]|://", value)):
        return ""
    return value


def _duration(record):
    raw = text(record.get("vod_duration"), 24)
    if re.fullmatch(r"\d{1,3}(?::[0-5]\d){1,2}", raw):
        seconds = 0
        for part in raw.split(":"):
            seconds = seconds * 60 + int(part)
    elif re.fullmatch(r"\d{1,4}(?:分钟|min)", raw):
        seconds = int(re.match(r"\d+", raw).group()) * 60
    elif re.fullmatch(r"[0-9]{1,3}", raw) and int(raw) <= 360 and not record.get("duration_seconds"):
        seconds = int(raw) * 60
    else:
        seconds = record.get("duration_seconds")
    if type(seconds) in (int, float) and 0 < seconds <= 86400 and math.isfinite(seconds):
        return seconds
    return 0


def _rating(record):
    # A local site's vod_score is not a Douban score.
    value = record.get("vod_douban_score") or record.get("douban_score")
    if type(value) is str and re.fullmatch(r"[0-9]{1,2}(?:\.\d{1,3})?", value.strip()):
        value = float(value)
    return float(value) if type(value) in (int, float) and 0 < value <= 10 else 0.0


def _overview(record):
    value = record.get("vod_content") or record.get("vod_blurb")
    if not isinstance(value, str):
        return ""
    clean = re.sub(r"<(script|style)\b[^>]*>.*?</\1\s*>", " ", unescape(value[:12000]), flags=re.I | re.S)
    clean = re.sub(r"<[^>]*>|https?://\S+|[\ud800-\udfff]", " ", clean, flags=re.I)
    return " ".join(clean.split())[:2400]


def _image(site, value):
    if not isinstance(value, str) or not value.strip() or len(value) > 8192:
        return ""
    try:
        return https_url(urljoin(site.api, value.strip()))
    except ValueError:
        return ""


@dataclass(frozen=True)
class Episode:
    label: str
    url: str = field(repr=False)
    explicit: bool = True


@dataclass(frozen=True)
class Line:
    name: str
    episodes: Tuple[Episode, ...]


@dataclass(frozen=True)
class Film:
    site: Site
    vod_id: str
    title: str
    year: str = ""
    kind: str = ""
    season: str = ""
    version: str = ""
    language: str = ""
    duration: float = 0
    public_id: str = ""
    remarks: str = ""
    lines: Tuple[Line, ...] = ()
    invalid: int = 0
    rating: float = 0
    overview: str = field(default="", repr=False)
    director: str = ""
    cast: str = ""
    area: str = ""
    poster: str = field(default="", repr=False)
    backdrop: str = field(default="", repr=False)
    popularity: int = 0

    @property
    def description(self):
        return " · ".join(item for item in (
            self.site.name, self.year or "年份未知", self.kind, self.season, self.version,
            self.language, self.remarks) if item)


@dataclass(frozen=True)
class Choice:
    film: Film
    line: Line
    episode: Episode

    @property
    def title(self):
        return self.film.title + " · " + self.episode.label

    @property
    def identity(self):
        return self.film.site.key, self.film.vod_id, episode_key(self.episode.label)


def play_url(value):
    url = https_url(value)
    if not urlsplit(url).path.lower().endswith((".mp4", ".m3u8")):
        raise SourceError("仅支持 HTTPS MP4 和点播 HLS")
    return url


def parse_lines(names, urls):
    if not isinstance(urls, str) or not urls.strip():
        return (), 0
    labels = names.split("$$$", 64) if isinstance(names, str) else []
    lines, invalid, count = [], 0, 0
    # Keep empty slots while pairing so an empty first line never shifts the names.
    for index, group in enumerate(urls.split("$$$", 64)):
        if index >= 64:
            invalid += 1
            break
        episodes = []
        for number, raw in enumerate(group.split("#", MAX_EPISODES), 1):
            raw = raw.strip()
            if not raw:
                continue
            count += 1
            if count > MAX_EPISODES:
                invalid += 1
                break
            label, address = "", raw
            if not raw.lower().startswith("https://") and "$" in raw:
                label, address = raw.split("$", 1)
            try:
                address = play_url(address.strip())
            except SourceError:
                invalid += 1
                continue
            label = text(label, 64)
            episodes.append(Episode(label or "第 %d 项" % number, address, bool(label)))
        if episodes:
            name = text(labels[index], 64) if index < len(labels) else ""
            lines.append(Line(name or "线路 %d" % (index + 1), tuple(episodes)))
    return tuple(lines), invalid


def _film(site, row):
    if not isinstance(row, dict):
        return None
    ident, title = text(row.get("vod_id"), 80), text(row.get("vod_name"))
    if not title or not ident:
        return None
    lines, invalid = parse_lines(row.get("vod_play_from"), row.get("vod_play_url"))
    year = text(row.get("vod_year"), 4)
    public = text(row.get("vod_douban_id"), 16)
    hits = text(row.get("vod_hits_day"), 12)
    return Film(site, ident, title, year if re.fullmatch(r"[12][0-9]{3}", year) else "",
                text(row.get("type_name"), 32), text(row.get("vod_season"), 24),
                text(row.get("vod_version"), 48), text(row.get("vod_lang"), 32),
                _duration(row), ("douban:" + public) if re.fullmatch(r"[1-9]\d{0,11}", public) else "",
                text(row.get("vod_remarks"), 64), lines, invalid,
                _rating(row), _overview(row), text(row.get("vod_director"), 130),
                text(row.get("vod_actor"), 512), text(row.get("vod_area"), 64),
                _image(site, row.get("vod_pic")),
                _image(site, row.get("vod_pic_slide") or row.get("vod_pic_thumb")),
                int(hits) if re.fullmatch("[0-9]+", hits) else 0)


def parse_response(site, data):
    try:
        obj = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise SourceError("站点返回的 JSON 无效") from None
    if isinstance(obj, dict) and "list" not in obj:
        obj = obj.get("data")
    if not isinstance(obj, dict) or not isinstance(obj.get("list"), list):
        raise SourceError("站点返回的列表格式不受支持")
    found = {}
    for row in obj["list"][:MAX_RESULTS]:
        film = _film(site, row)
        if film:
            previous = found.get(film.vod_id)
            if previous is None or (not previous.lines and film.lines):
                found[film.vod_id] = film
    if obj["list"] and not found:
        raise SourceError("没有包含有效编号和片名的记录")
    return tuple(found.values())


def recommendations(films, day=None):
    """Daily picks rotate within the sources' listings. Keep distinct editions."""
    editions = {}
    for film in films:
        key = (film.title.casefold(), film.year, film.season, film.version, film.language, film.kind)
        previous = editions.get(key)
        if previous is None or (bool(film.lines), film.rating, bool(film.poster)) > (
                bool(previous.lines), previous.rating, bool(previous.poster)):
            editions[key] = film
    candidates = sorted(editions.values(), key=lambda film: (
        -film.popularity, -film.rating, film.title, film.year, film.version))
    high = sorted((film for film in candidates if film.rating >= 8),
                  key=lambda film: -film.rating)[:24]
    picks = candidates[:40]
    random.Random(day or date.today().isoformat()).shuffle(picks)
    return picks[:20], high
