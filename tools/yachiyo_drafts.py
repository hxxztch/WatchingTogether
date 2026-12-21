"""An offline editing desk for the author's dialogue. Never read by the chat prompt."""
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sqlite3

from app.ai_search import sensitive_text
from tools.yachiyo_feedback import decode, encode, folder


SOURCE = Path(__file__).resolve().parents[1] / 'evaluations' / 'yachiyo' / 'dialogue_01.md'


@dataclass(frozen=True)
class Turn:
    code: str
    question: str
    answer: str


@dataclass(frozen=True)
class Scene:
    title: str
    turns: tuple


def read_book(source=SOURCE):
    blocks = source.read_text('utf8').strip().split('\n## ')[1:]
    scenes = []
    for index, block in enumerate(blocks, 1):
        title, *paragraphs = block.strip().split('\n\n')
        if not title.startswith(f'{index:02d}　') or not paragraphs:
            raise ValueError('请检查对白场次。')
        turns = []
        for group in range(3):
            code = f'{len(scenes) * 3 + group + 1:02d}'
            lead = f'**{code}　你**　'
            if not paragraphs or not paragraphs[0].startswith(lead):
                raise ValueError('缺少对白 ' + code)
            question = paragraphs.pop(0)[len(lead):]
            parts = []
            for name in 'abc':
                prefix = f'**{code}{name}　八千代**　'
                if not paragraphs or not paragraphs[0].startswith(prefix):
                    break
                parts.append(paragraphs.pop(0)[len(prefix):])
            if not parts or any(not x.strip() or '\n' in x for x in (question, *parts)):
                raise ValueError('请检查对白分句 ' + code)
            turns.append(Turn(code, question, '\n'.join(parts)))
        if paragraphs:
            raise ValueError('请检查相邻两轮的对应关系。')
        scenes.append(Scene(title, tuple(turns)))
    if not scenes:
        raise ValueError('没有可读的试写对白。')
    return scenes


class RewriteBook:
    """Save explicit edits separately from ratings, chat memory and unedited examples."""
    def __init__(self, source=SOURCE):
        self.scenes = read_book(source)
        self.original = {t.code: t.answer for s in self.scenes for t in s.turns}
        self.key = sha256(source.read_text('utf8').encode('utf8')).hexdigest()
        self.path = folder() / 'dialogue-edits.db'
        self.saved = {}
        self.previous = None
        if self.path.is_file():
            with closing(sqlite3.connect(self.path, timeout=2)) as db:
                self.previous = self._current(db)
            if self.previous:
                payload = decode(self.previous)
                if not isinstance(payload, dict) or payload.get('edition') != self.key:
                    raise ValueError('这份改稿对应另一组对白。')
                self.saved = payload.get('lines')
                self.validate(self.saved)
        self.lines = dict(self.saved)

    def _current(self, db):
        row = db.execute('SELECT payload FROM editions WHERE edition=?', (self.key,)).fetchone()
        return row[0] if row else None

    def validate(self, lines):
        if not isinstance(lines, dict):
            raise ValueError('改稿格式不完整。')
        for code, value in lines.items():
            if code not in self.original or not isinstance(value, str) or len(value) > 2000:
                raise ValueError('每轮改稿最多可写 2000 个字。')
            if value and sensitive_text(value, ''):
                raise ValueError('请检查第 ' + code + ' 轮，去掉敏感信息后再保存。')

    @property
    def changed(self):
        return self.lines != self.saved

    def save(self):
        self.validate(self.lines)
        if not self.changed:
            return
        data = encode(dict(edition=self.key, lines=self.lines)) if self.lines else None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS editions (edition TEXT PRIMARY KEY, payload BLOB NOT NULL)')
            db.execute('BEGIN IMMEDIATE')
            if self._current(db) != self.previous:
                raise ValueError('另一个窗口保存过这份改稿。请先复制你的修改，重新打开后再合并。')
            if data is None:
                db.execute('DELETE FROM editions WHERE edition=?', (self.key,))
            else:
                db.execute('INSERT OR REPLACE INTO editions VALUES (?, ?)', (self.key, data))
        self.previous = data
        self.saved = dict(self.lines)

    def revised(self):
        return [code for code, value in self.lines.items() if value != self.original[code]]

    def excerpt(self, scene):
        """Caller chooses a scene and explicitly copies reviewed lines only."""
        lines = []
        for turn in scene.turns:
            if turn.code in self.lines:
                value = self.lines[turn.code]
                text = '原句保留' if value == turn.answer else value or '删掉这轮回答'
                lines.append(f'{turn.code}　{turn.question}\n{text}')
        return '\n\n'.join(lines)
