"""Offline judgments of earlier experiments. Never associate these with the open checkpoint."""
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass, replace
import re
import sqlite3

from app.ai_search import sensitive_text
from tools.yachiyo_feedback import decode, encode, folder


CHOICES = {'A': 'A 更像她', 'B': 'B 更像她', 'both': '两边都像', 'neither': '都不像', 'skip': '换题'}
RESULTS = {'before': '原提示', 'candidate': '首轮调整', 'both': '两边都像', 'neither': '都不像',
           'skip': '换题', '': '待评'}


def _text(value, limit=1200):
    return isinstance(value, str) and 0 < len(value.strip()) <= len(value) <= limit and not sensitive_text(value)


@dataclass(frozen=True)
class Comparison:
    """Both sides must be from the same question, history and model."""
    case: str
    model: str
    question: str
    history: list
    before: str
    candidate: str
    before_digest: str
    candidate_digest: str
    new_side: str

    def validate(self):
        if not (re.fullmatch(r'[A-Z]{1,3}\d{1,4}', self.case) and re.fullmatch(r'[\w.-]{1,48}', self.model)
                and self.new_side in ('A', 'B') and _text(self.question) and _text(self.before, 4000)
                and _text(self.candidate, 4000) and isinstance(self.history, list) and len(self.history) <= 6
                and all(isinstance(turn, list) and len(turn) == 2 and all(_text(x) for x in turn)
                        for turn in self.history)
                and self.before_digest != self.candidate_digest
                and all(re.fullmatch('[0-9a-f]{64}', x) for x in (self.before_digest, self.candidate_digest))):
            raise ValueError('实验题、回答或版本标记有误。')

    def answers(self):
        return (self.before, self.candidate) if self.new_side == 'B' else (self.candidate, self.before)

    def source(self, side):
        return ('candidate' if self.new_side == side else 'before') if side in ('A', 'B') else side


@dataclass(frozen=True)
class Vote:
    choice: str = ''
    note: str = ''
    revealed: bool = False
    blind: bool = True

    def validate(self):
        if (self.choice and self.choice not in CHOICES) or not isinstance(self.choice, str):
            raise ValueError('请选择更像八千代的回答。')
        if self.note and (not self.choice or not _text(self.note)):
            raise ValueError('评语最多 1200 字，不要写入密钥或私人资料。')
        if not isinstance(self.blind, bool) or not isinstance(self.revealed, bool) or not (self.revealed or self.blind):
            raise ValueError('来源状态有误。')


class Comparisons:
    """One immutable, shuffled question set and a separate encrypted ballot per row."""
    @staticmethod
    def path():
        return folder() / 'comparisons.db'

    @classmethod
    def install(cls, series, items):
        """Local author tool. Validate all rows before creating the experiment."""
        if not re.fullmatch(r'\d{8}-[A-Z0-9]{1,12}', series) or not 1 <= len(items) <= 60:
            raise ValueError('请检查实验批次和题目数量。')
        for item in items:
            item.validate()
        if len({key for item in items for key in (item.before_digest, item.candidate_digest)}) != 2 * len(items):
            raise ValueError('同一版输入重复出现。')
        data = encode(dict(series=series, items=[asdict(p) for p in items]))
        cls.path().parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(cls.path())) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS studies(series TEXT PRIMARY KEY, data BLOB NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS votes(series TEXT, idx INTEGER, data BLOB NOT NULL, '
                       'PRIMARY KEY(series,idx))')
            db.execute('INSERT INTO studies VALUES(?,?)', (series, data))

    def __init__(self, series=None):
        if not self.path().is_file():
            raise ValueError('本机没有可用的实验。')
        with closing(sqlite3.connect(self.path().as_uri() + '?mode=ro', uri=True)) as db:
            row = db.execute('SELECT series,data FROM studies WHERE ? IS NULL OR series=? ORDER BY rowid DESC LIMIT 1',
                             (series, series)).fetchone()
            if not row:
                raise ValueError('找不到这个实验。')
            self.series, self.data = row
            group = decode(self.data)
            if group['series'] != self.series or not 1 <= len(group['items']) <= 60:
                raise ValueError('批次不符。')
            self.items = [Comparison(**p) for p in group['items']]
            for pair in self.items:
                pair.validate()
            self.votes = [Vote() for _ in self.items]
            self._original = dict(db.execute('SELECT idx,data FROM votes WHERE series=?', (self.series,)))
            for index, raw in self._original.items():
                msg = decode(raw)
                if not (0 <= index < len(self.items) and msg['series'] == self.series and msg['index'] == index):
                    raise ValueError('评价和题目不符。')
                v = self.votes[index] = Vote(**msg['vote'])
                v.validate()

    def _put(self, index, vote):
        vote.validate()
        raw = encode(dict(series=self.series, index=index, vote=asdict(vote)))
        with closing(sqlite3.connect(self.path().as_uri() + '?mode=rw', uri=True)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            record = db.execute('SELECT data FROM studies WHERE series=?', (self.series,)).fetchone()
            existing = db.execute('SELECT data FROM votes WHERE series=? AND idx=?', (self.series, index)).fetchone()
            if record != (self.data,) or (existing and existing[0]) != self._original.get(index):
                raise ValueError('另一个窗口已修改本组，请重新打开。')
            db.execute('INSERT OR REPLACE INTO votes VALUES(?,?,?)', (self.series, index, raw))
        self._original[index] = raw
        self.votes[index] = vote

    def save(self, index, choice, note=''):
        old = self.votes[index]
        if choice not in CHOICES:
            raise ValueError('请先选一项。')
        if (choice, note.strip()) != (old.choice, old.note):
            self._put(index, Vote(choice, note.strip(), old.revealed, not old.revealed))

    def reveal(self, index):
        old = self.votes[index]
        if not old.choice:
            raise ValueError('请先保存本组评价。')
        if not old.revealed:
            self._put(index, replace(old, revealed=True))

    def withdraw(self, index):
        # Do not turn a post-reveal re-vote back into a blind vote.
        seen = self.votes[index].revealed
        self._put(index, Vote(revealed=seen, blind=not seen))

    def counts(self):
        return Counter((pair.model, ('盲选' if vote.blind else '看过来源') if vote.choice else '',
                        pair.source(vote.choice)) for pair, vote in zip(self.items, self.votes))
