"""Public catalog_v1 metadata only. Shared by the desktop and the room service."""
import math
import re
import unicodedata

CAPABILITY = "catalog_v1"
QUEUE_CAPABILITY = "catalog_queue_v1"
CAPABILITIES = [CAPABILITY, QUEUE_CAPABILITY]
QUEUE_LIMIT = 50
QUEUE_COMMANDS = ("catalog_queue", "catalog_next")
STATUSES = ("loading", "ready", "manual", "failed", "declined")
COMMANDS = ("catalog_select", "catalog_status", "catalog_start", "catalog_clear") + QUEUE_COMMANDS
LIMITS = {"title": 120, "year": 4, "kind": 32, "season": 24, "episode": 64,
          "version": 48, "language": 32, "source_hint": 80, "public_id": 24}
_PRIVATE = re.compile(
    r"[/\\<>=@%#$]|\b(?:https?|file|rtsp|rtmp|data|ftp|smb|javascript):|(?:\w+\.)+[a-z]{2,}\b|"
    r"(?:\d{1,3}\.){3}\d{1,3}|(?:cookie|authorization|bearer|password|token)\b|"
    r"\b(?:user-agent|referer|host|origin|x-[\w-]+|accept(?:-[\w-]+)?|content-[\w-]+)\s*:|"
    r"\[[\da-f:]*:[\da-f:]+\]|\blocalhost\b",
    re.IGNORECASE | re.ASCII)


def _duration(value):
    if type(value) not in (int, float) or not 0 <= value <= 86400 or not math.isfinite(value):
        raise ValueError("无效的选片时长")
    return value


def selection(data):
    invalid = ValueError("选片信息含有不支持的字段、地址或私密内容")
    if not isinstance(data, dict) or set(data).difference(LIMITS, {"duration"}):
        raise invalid
    result = {}
    for key, limit in LIMITS.items():
        value = data.get(key, "")
        if (not isinstance(value, str) or len(value) > limit
                or any(unicodedata.category(char).startswith("C") for char in value)):
            raise invalid
        value = value.strip()
        if key == "public_id":
            if value and not re.fullmatch(r"(?:douban|tmdb|imdb):(?:tt)?[0-9]{1,12}", value):
                raise invalid
        elif _PRIVATE.search(unicodedata.normalize("NFKC", value)):
            raise invalid
        if key == "year" and value and not re.fullmatch("[12][0-9]{3}", value):
            raise invalid
        if key in ("title", "episode") and not value:
            raise invalid
        result[key] = value
    result["duration"] = _duration(data.get("duration", 0))
    return result


def revision(value):
    return type(value) is int and 0 <= value < 2**53


def queue_items(items):
    if not isinstance(items, list) or len(items) > QUEUE_LIMIT:
        raise ValueError("待播放列表最多可放 %d 项" % QUEUE_LIMIT)
    result = []
    for raw in items:
        item = selection(raw)
        if any(same_work(item, old) for old in result):
            raise ValueError("待播放列表中有重复剧集")
        result.append(item)
    return result


def command(message):
    """Reject extra fields even if a faulty caller attaches a playback URL."""
    kind = message.get("type")
    fields = {"type", "room", "selection_id", "id"}
    if kind == "catalog_select":
        fields.add("media")
    elif kind in QUEUE_COMMANDS:
        fields.add("queue_revision")
        if not revision(message.get("queue_revision")):
            raise ValueError("待播放列表版本无效")
        if kind == "catalog_queue":
            fields.add("items")
            message = dict(message, items=queue_items(message.get("items")))
        else:
            fields.update(("completed", "version"))
            if type(message.get("completed")) is not bool or not revision(message.get("version")):
                raise ValueError("无效的播放进度版本")
    elif kind == "catalog_status":
        fields.add("status")
        if message.get("status") == "ready" and "duration" in message:
            fields.add("duration")
            _duration(message["duration"])
    if (kind not in COMMANDS or not isinstance(message.get("room"), str)
            or not re.fullmatch("[0-9]{4}", message["room"]) or not set(message) <= fields
            or not revision(message.get("selection_id"))
            or (kind == "catalog_status" and message.get("status") not in STATUSES)):
        raise ValueError("共同选片消息无效")
    if kind == "catalog_select":
        return dict(message, media=selection(message.get("media")))
    return message


def episode_key(value):
    label = " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    number = re.fullmatch(r"(?:第\s*|ep\.?\s*|e)?([0-9]{1,5})\s*(?:集|话|期)?", label)
    return str(int(number[1])) if number else label


def same_work(left, right):
    return (episode_key(left["episode"]) == episode_key(right["episode"])
            and all(left[k] == right[k] for k in LIMITS if k not in ("source_hint", "episode")))
