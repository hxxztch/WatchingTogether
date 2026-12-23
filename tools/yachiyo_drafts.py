"""An offline editing desk for the author's dialogue. Never read by the chat prompt."""
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sqlite3

from app.ai_search import sensitive_text
from tools.yachiyo_feedback import decode, encode, folder


SOURCE = Path(__file__).resolve().parents[1] / 'evaluations' / 'yachiyo' / 'dialogue_01.md'
# Keep the first book addressable by old tools. The editor opens the latest reviewed set.
BOOKS = {'02': SOURCE.with_name('dialogue_02.md'), '01': SOURCE}


@dataclass(frozen=True)
class Turn:
    code: str
    question: str
    answer: str


@dataclass(frozen=True)
class Scene:
    title: str
    turns: tuple


@dataclass(frozen=True)
class Reading:
    code: str
    state: str
    question: str
    original: str
    current: str


@dataclass(frozen=True)
class ReviewRun:
    """Only consecutive kept or rewritten replies. No question or answer text."""
    codes: tuple
    preceding: tuple


def review_runs(rows):
    """A skipped question, missing decision or deliberately silent answer breaks a run."""
    runs = []
    before, codes = [], []
    for row in rows:
        if row.state in ('edited', 'kept'):
            codes.append(row.code)
            continue
        if codes:
            runs.append(ReviewRun(tuple(codes), tuple(before)))
            before, codes = [], []
        before.append((row.code, row.state))
    if codes:
        runs.append(ReviewRun(tuple(codes), tuple(before)))
    return tuple(runs)


def review_gap(run):
    if not run.preceding:
        return ''
    names = {'unsuitable': '换题', 'removed': '删答', 'pending': '待评，暂用原答'}
    why = '、'.join(f'{code} {names[state]}' for code, state in run.preceding)
    segment = '、'.join(run.codes)
    action = '单独看这句' if len(run.codes) == 1 else '只连读这几句'
    return f'{why}。第 {segment} 轮{action}。'


def message_changes(rows):
    """Compare timed messages, not raw line counts, and do not score the change."""
    from app.ai_reply import delivery_batches

    changes = []
    for row in rows:
        if row.state == 'edited':
            counts = [sum(len(batch) for batch in delivery_batches(text, row.question))
                      for text in (row.original, row.current)]
            changes.append((row.code, *counts))
    return tuple(changes)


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
            for name in 'abcd':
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
        self.source = source
        self.scenes = read_book(source)
        self.original = {t.code: t.answer for s in self.scenes for t in s.turns}
        self.key = sha256(source.read_text('utf8').encode('utf8')).hexdigest()
        self.path = folder() / 'dialogue-edits.db'
        self.saved = {}
        # Separate encrypted rows so older editors keep reading their own data.
        # Marking a question as unsuitable leaves the saved answers byte-for-byte intact.
        self.flags_key = 'case-v1:' + self.key
        self.saved_unsuitable = frozenset()
        self.previous = self.previous_flags = None
        if self.path.is_file():
            with closing(sqlite3.connect(self.path, timeout=2)) as db:
                self.previous = self._current(db, self.key)
                self.previous_flags = self._current(db, self.flags_key)
            if self.previous:
                payload = decode(self.previous)
                if not isinstance(payload, dict) or payload.get('edition') != self.key:
                    raise ValueError('这份改稿对应另一组对白。')
                self.saved = payload.get('lines')
                self.validate(self.saved)
            if self.previous_flags:
                flags = decode(self.previous_flags)
                marked = flags.get('unsuitable') if isinstance(flags, dict) else None
                if (not isinstance(marked, list) or flags.get('edition') != self.key
                        or not all(isinstance(k, str) and k in self.original for k in marked)):
                    raise ValueError('换题记录和这一组对白不匹配。')
                # A later edit in a legacy window takes precedence over a skipped question.
                self.saved_unsuitable = frozenset(k for k in marked if k not in self.saved)
        self.lines = dict(self.saved)
        self.unsuitable = set(self.saved_unsuitable)

    @staticmethod
    def _current(db, key):
        row = db.execute('SELECT payload FROM editions WHERE edition=?', (key,)).fetchone()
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
        return self.lines != self.saved or self.unsuitable != self.saved_unsuitable

    @property
    def reviewed(self):
        return self.lines.keys() | self.unsuitable

    def counts(self):
        return {
            'kept': sum(value == self.original[code] for code, value in self.lines.items()),
            'edited': sum(bool(value) and value != self.original[code] for code, value in self.lines.items()),
            'removed': sum(not value for value in self.lines.values()),
            'unsuitable': len(self.unsuitable),
            'pending': len(self.original) - len(self.reviewed),
        }

    def status(self, code):
        if code in self.unsuitable:
            return 'unsuitable'
        if code not in self.lines:
            return 'pending'
        if not self.lines[code]:
            return 'removed'
        return 'kept' if self.lines[code] == self.original[code] else 'edited'

    @property
    def available_to_replace(self):
        # An unsaved undo of a previous review is still a deliberate choice.
        # It can be revisited individually but never included in a bulk action.
        return self.original.keys() - self.reviewed - self.saved.keys() - self.saved_unsuitable

    def mark_pending(self, codes):
        """Stage one checked subset or nothing. Only save() may write the review."""
        chosen = frozenset(codes)
        if chosen - self.available_to_replace:
            raise ValueError('有轮次已经评过或不在本册，请重新核对。')
        self.unsuitable.update(chosen)
        return chosen

    def mark_unsuitable(self, code, checked=True):
        if code not in self.original or (checked and code in self.lines):
            raise ValueError('请先还原这一轮的回答，再标记换题。')
        if checked:
            self.unsuitable.add(code)
        else:
            self.unsuitable.discard(code)

    def save(self):
        self.validate(self.lines)
        if self.unsuitable - self.original.keys() or self.unsuitable.intersection(self.lines):
            raise ValueError('同一轮不能同时评价回答和换题。')
        if not self.changed:
            return
        data, flags = self.previous, self.previous_flags
        if self.lines != self.saved:
            data = encode(dict(edition=self.key, lines=self.lines)) if self.lines else None
        if self.unsuitable != self.saved_unsuitable:
            flags = encode(dict(edition=self.key, unsuitable=sorted(self.unsuitable))) if self.unsuitable else None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS editions (edition TEXT PRIMARY KEY, payload BLOB NOT NULL)')
            db.execute('BEGIN IMMEDIATE')
            for key, old, new in ((self.key, self.previous, data), (self.flags_key, self.previous_flags, flags)):
                if self._current(db, key) != old:
                    raise ValueError('另一个窗口保存过这份改稿。请先复制你的修改，重新打开后再合并。')
                if old == new:
                    continue
                if new is None:
                    db.execute('DELETE FROM editions WHERE edition=?', (key,))
                else:
                    db.execute('INSERT OR REPLACE INTO editions VALUES (?, ?)', (key, new))
        self.previous, self.previous_flags = data, flags
        self.saved = dict(self.lines)
        self.saved_unsuitable = frozenset(self.unsuitable)

    def revised(self):
        return [code for code, value in self.lines.items() if value != self.original[code]]

    def reading(self, scene):
        """Immutable local preview, keeping rejected questions out of both columns."""
        rows = []
        for turn in scene.turns:
            code = turn.code
            state = self.status(code)
            if state == 'unsuitable':
                rows.append(Reading(code, state, '', '', ''))
            else:
                rows.append(Reading(code, state, turn.question, turn.answer, self.lines.get(code, turn.answer)))
        return tuple(rows)

    def excerpt(self, scene):
        """Caller chooses a scene and explicitly copies reviewed lines only."""
        lines = []
        for turn in scene.turns:
            if turn.code in self.unsuitable:
                lines.append(f'{turn.code}　{turn.question}\n换题，不评价这轮回答')
            elif turn.code in self.lines:
                value = self.lines[turn.code]
                text = '原句保留' if value == turn.answer else value or '删掉这轮回答'
                lines.append(f'{turn.code}　{turn.question}\n{text}')
        return '\n\n'.join(lines)
