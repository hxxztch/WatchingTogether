"""Conservative matching of public work metadata, independent of per-site IDs."""
import re
import unicodedata

from app.catalog_protocol import episode_key, selection
from app.sources.catalog import Choice

_NON_FEATURE = re.compile(r"预告|花絮|解说|片段|剪辑集|幕后|删减片段|trailer|teaser|preview|extras?", re.I)


def _normal(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def metadata(choice, duration=0):
    film = choice.film
    if not safe_line(choice.line, film):
        raise ValueError("线路标注与影片版本不一致，请核对或改用手动同步。")
    data = {"title": film.title, "episode": choice.episode.label, "year": film.year,
            "season": film.season, "kind": film.kind, "version": film.version,
            "language": film.language, "public_id": film.public_id,
            "duration": duration or film.duration}
    # A station name is only a hint. Omit it if it looks like an address.
    try:
        return selection(dict(data, source_hint=film.site.name))
    except ValueError:
        return selection(data)


def different_duration(expected, actual):
    return bool(expected and actual and abs(expected - actual) > min(30, max(2, expected * .02)))


def title_matches(media, film):
    return (_normal(film.title) == _normal(media["title"])
            and (not film.year or not media["year"] or film.year == media["year"]))


def rank(media, film):
    score = sum(bool(media[key]) and _normal(getattr(film, key)) == _normal(media[key])
                for key in ("year", "kind", "season", "language", "version"))
    return (title_matches(media, film), bool(film.public_id and film.public_id == media["public_id"]),
            score, film.site.name == media["source_hint"])


def episode_on(line, label):
    key = episode_key(label)
    matches = [item for item in line.episodes if item.explicit and episode_key(item.label) == key]
    return matches[0] if len(matches) == 1 else None


def safe_line(line, film):
    if _NON_FEATURE.search(line.name):
        return False
    for marker in ("国语", "粤语", "日语", "英语", "原声", "配音", "导演剪辑", "加长版", "删减版"):
        if marker in line.name and marker not in film.language and marker not in film.version:
            return False
    return True


def matching_choice(media, film):
    if not title_matches(media, film) or not film.lines:
        return None
    if any(not media[key] or _normal(getattr(film, key)) != _normal(media[key])
           for key in ("year", "kind", "version", "language")):
        return None
    if _normal(film.season) != _normal(media["season"]):
        return None
    if not film.season and re.search(r"剧|连续|番剧|series", film.kind, re.I):
        return None
    if media["public_id"] and film.public_id and media["public_id"] != film.public_id:
        return None
    if different_duration(media["duration"], film.duration):
        return None
    if _NON_FEATURE.search(" ".join((film.title, film.kind, film.version, film.remarks, media["episode"]))):
        return None
    for line in film.lines:
        episode = episode_on(line, media["episode"])
        if episode and safe_line(line, film):
            return Choice(film, line, episode)
    return None


def unique_match(media, films):
    # A matching listing with unresolved details can still be another edition.
    if any(not film.lines and title_matches(media, film) for film in films):
        return None
    choices = [matching_choice(media, film) for film in films]
    exact = [choice for choice in choices if choice]
    return exact[0] if len(exact) == 1 else None
