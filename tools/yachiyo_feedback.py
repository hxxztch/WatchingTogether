"""Local, explicitly saved checkpoint reviews. Never used to build a model request."""
from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

from app.ai_author import ConversationSample
from app.ai_baseline import local_root
from app.ai_providers import _dpapi


def version_key(slot, commit):
    if not re.fullmatch(r'[0-9]{8}-[0-9]{4}', slot) or not re.fullmatch('[0-9a-f]{40}', commit):
        raise ValueError('体验版编号无效。')
    datetime.strptime(slot, '%Y%m%d-%H%M')
    return slot + '-' + commit


def encode(data):
    return _dpapi(json.dumps(data, ensure_ascii=False).encode('utf-8'), encrypt=True)


def decode(data):
    return json.loads(_dpapi(data).decode('utf-8'))


def folder():
    return local_root() / 'experience'


@dataclass(frozen=True)
class Review:
    slot: str
    commit: str
    case: str
    origin: str
    sample: ConversationSample

    def validate(self):
        version_key(self.slot, self.commit)
        if self.case and not re.fullmatch(r'[A-Z]\d{2,4}', self.case):
            raise ValueError('试聊题号无效。')
        if self.origin not in ('live', 'offline') or (self.origin == 'offline') == bool(self.sample.provider):
            raise ValueError('请区分试聊和离线模拟。')
        if self.origin == 'offline' and not self.case:
            raise ValueError('离线试读需要题号。')
        self.sample.validate()
        if self.sample.source != 'chat' or self.sample.retry:
            raise ValueError('仅保存刚才的一问一答。')

    def stored(self):
        self.validate()
        return encode(asdict(self))

    @classmethod
    def load(cls, data):
        item = decode(data)
        item['sample'] = ConversationSample(**item['sample'])
        result = cls(**item)
        result.validate()
        return result


class Feedback:
    """SQL sees a random review identifier and encrypted bytes only."""
    def __init__(self):
        self.path = folder() / 'reviews.db'

    def _open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=2)
        db.execute('CREATE TABLE IF NOT EXISTS reviews (uid TEXT PRIMARY KEY, payload BLOB NOT NULL)')
        return db

    def save(self, review):
        data = review.stored()
        db = self._open()
        try:
            with db:
                db.execute('INSERT INTO reviews VALUES (?, ?)', (review.sample.uid, data))
        finally:
            db.close()

    def read(self):
        rows, skipped = [], 0
        if not self.path.is_file():
            return rows, skipped
        db = self._open()
        try:
            for uid, data in db.execute('SELECT uid, payload FROM reviews ORDER BY rowid DESC'):
                try:
                    review = Review.load(data)
                    if uid != review.sample.uid:
                        raise ValueError()
                    rows.append(review)
                except (KeyError, TypeError, OSError, ValueError, AttributeError):
                    skipped += 1
        finally:
            db.close()
        return rows, skipped

    def delete(self, review):
        db = self._open()
        try:
            with db:
                row = db.execute('SELECT payload FROM reviews WHERE uid=?', (review.sample.uid,)).fetchone()
                if not row or Review.load(row[0]) != review:
                    raise ValueError('记录已改变，请重新打开。')
                db.execute('DELETE FROM reviews WHERE uid=?', (review.sample.uid,))
        finally:
            db.close()


def offline_path(slot, commit):
    return folder() / (version_key(slot, commit) + '.read')


def read_study(meta):
    """A private, optional set of synthetic replies. A missing deck never starts a request."""
    path = offline_path(meta['slot'], meta['commit'])
    if not path.is_file():
        return {}, {}
    data = path.read_bytes()
    if not meta.get('offline_hash') or meta['offline_hash'] != sha256(data).hexdigest():
        raise ValueError('离线试读与此版不符。')
    payload = decode(data)
    if not isinstance(payload, dict):
        raise ValueError('离线试读格式无效。')
    if payload.get('format') == 2:
        answers, others = payload.get('answers'), payload.get('others')
    else:
        answers, others = payload, {}
    for group in (answers, others):
        if not isinstance(group, dict):
            raise ValueError('试读内容缺失。')
        for key, rows in group.items():
            if (not re.fullmatch(r'[A-Z]+\d+', key) or not isinstance(rows, list) or not 1 <= len(rows) <= 20
                    or any(not isinstance(s, str) or not s.strip() or len(s) > 1200 for s in rows)):
                raise ValueError('试读回答不完整。')
    if any(len(answers.get(key, ())) != len(rows) for key, rows in others.items()):
        raise ValueError('同题的两个版本没有完整配对。')
    return answers, others


def read_offline(meta):
    return read_study(meta)[0]


def verify(root: Path):
    meta = json.loads((root / 'version.json').read_text(encoding='utf-8'))
    version_key(meta['slot'], meta['commit'])
    if not meta['files'] or 'tools/yachiyo_experience.py' not in meta['files']:
        raise ValueError('体验版清单不完整。')
    base = root.resolve()
    for relative, digest in meta['files'].items():
        path = (root / relative).resolve()
        if base not in path.parents or sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError('体验版文件已变动。')
    return meta
