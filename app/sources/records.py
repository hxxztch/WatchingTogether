"""Local-only recent episodes and favorites. Resolve fresh URLs on each visit."""
from dataclasses import dataclass

from app import config
from app.catalog_protocol import QUEUE_LIMIT, episode_key
from app.sources.catalog import Film, text
from app.sources.transport import SourceError


@dataclass(frozen=True)
class Record:
    key: str
    vod_id: str
    title: str
    year: str
    episode: str
    line: str
    position: int
    duration: int = 0
    completed: bool = False
    season: str = ""
    version: str = ""
    language: str = ""
    kind: str = ""
    public_id: str = ""

    @classmethod
    def from_choice(cls, choice, position=0, duration=0, completed=False):
        film = choice.film
        return cls(film.site.key, film.vod_id, film.title, film.year, choice.episode.label,
                   choice.line.name, 0 if completed else max(0, min(86400, int(position))),
                   max(0, min(86400, round(duration or film.duration))), completed, film.season,
                   film.version, film.language, film.kind, film.public_id)

    @property
    def identity(self):
        return self.key, self.vod_id

    def film(self, site):
        return Film(site, self.vod_id, self.title, self.year, self.kind, self.season,
                    self.version, self.language, self.duration, self.public_id)

    @property
    def episode_id(self):
        return self.identity + (episode_key(self.episode),)


def _read(items):
    if not isinstance(items, list):
        return []
    result = []
    for raw in items[:100]:
        if not isinstance(raw, dict):
            continue
        fields = [text(raw.get(key)) for key in ("key", "vod_id", "title", "year", "episode", "line")]
        position = raw.get("position", 0)
        if all(fields[:3]) and type(position) is int and 0 <= position <= 86400:
            duration = raw.get("duration", 0)
            details = [text(raw.get(key)) for key in ("season", "version", "language", "kind", "public_id")]
            result.append(Record(*fields, position,
                                 duration if type(duration) is int and 0 <= duration <= 86400 else 0,
                                 raw.get("completed") is True, *details))
    return result


class Records:
    def __init__(self):
        settings = config.load()
        self.recent = _read(settings.get("catalog_recent"))
        self.favorites = _read(settings.get("catalog_favorites"))
        self.pending = []
        for item in _read(settings.get("catalog_pending"))[:QUEUE_LIMIT]:
            if item.episode and item.line and all(x.episode_id != item.episode_id for x in self.pending):
                self.pending.append(item)

    def replace_pending(self, items):
        if len(items) > QUEUE_LIMIT:
            raise SourceError("待播放列表已满")
        self._save("pending", items)

    def _save(self, field, items):
        items = items[:100]
        if not config.save(**{"catalog_" + field: [vars(item) for item in items]}):
            raise SourceError("记录未保存，请检查配置目录的写入权限")
        setattr(self, field, items)

    def clear(self):
        self._save("recent", [])

    def starred(self, film):
        return any(record.identity == (film.site.key, film.vod_id) for record in self.favorites)

    def toggle(self, film):
        key = film.site.key, film.vod_id
        items = [record for record in self.favorites if record.identity != key]
        if len(items) == len(self.favorites):
            items.insert(0, Record(*key, film.title, film.year, "", "", 0))
        self._save("favorites", items)

    def remember(self, choice, position, duration=0, completed=False):
        record = Record.from_choice(choice, position, duration, completed)
        self._save("recent", [record] + [old for old in self.recent if old.identity != record.identity])
