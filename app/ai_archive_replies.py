"""Local reading of archived research answers, never a provider request or a release trial."""
from dataclasses import dataclass
from io import BytesIO
import json
from typing import Optional, Tuple

from app.ai_author import ConversationSample, Material
from app.ai_learning import safe_to_keep
from app.ai_memory_store import StoreError


# Index only historical answer sets. In particular app-blind-input is a second
# copy of application-comparison, and prompt snapshots / answer keys / user
# imports must not become reading material.
_SOURCES = {
    '历史试聊': {
        'before.json': 'prompt', 'after.json': 'prompt', 'final.json': 'prompt',
        'question-ownership.json': 'prompt', 'question-ownership-final.json': 'prompt',
    },
    '人格盲评': {
        'application-comparison.json': 'question', 'skill-blind-input.json': 'pair',
        'correction-check.json': 'sequence', 'final-conversation.json': 'sequence',
    },
    '人物关系评测': {
        'source-boundary-check.json': 'history', 'comparison.json': 'history', 'final.json': 'history',
        'always-full-check.json': 'history', 'chronology-check.json': 'question',
        'boundary-followup.json': 'question', 'final-story-check.json': 'question',
        'memory-cards-check.json': 'question', 'recognition-routing-check.json': 'question',
    },
}


# Identify short reading suggestions by their source, never the answer, a
# matching keyword or a previous score. Do not ship any of the original lines.
_STARTERS = (
    ('历史试聊', 'after.json', 'greeting', '日常闲聊'),
    ('人物关系评测', 'source-boundary-check.json', 'care', '关心对方'),
    ('人物关系评测', 'source-boundary-check.json', 'pancake', '松饼'),
    ('历史试聊', 'question-ownership-final.json', 'exact_allow', '《Remember》'),
    ('历史试聊', 'question-ownership-final.json', 'correction', '听到纠正'),
)


@dataclass(frozen=True)
class ArchivedReply:
    sample: ConversationSample
    origin: str
    # None means no transcript in this source. An empty tuple is an explicit first turn.
    context: Optional[Tuple[Tuple[str, str], ...]] = None
    starter: str = ''

    @property
    def reference(self):
        return self.sample.archive_ref

    @property
    def context_label(self):
        if self.context is None:
            return '追问，原件未附前文' if self.sample.turn > 1 else '原件未附前文'
        return f'有 {len(self.context)} 轮前文' if self.context else '原件为单轮'


@dataclass(frozen=True)
class Reading:
    replies: tuple
    skipped: int
    unreadable: int

    def starters(self):
        """At most one question per theme, and only when there are different replies."""
        choices, marked = {}, {}
        for entry in self.replies:
            question = entry.sample.question
            choices.setdefault(question, set()).add(entry.sample.answer)
            if entry.starter:
                marked.setdefault(entry.starter, question)
        result = {}
        for *_, name in _STARTERS:
            question = marked.get(name)
            if question and len(choices[question]) >= 2:
                result.setdefault(question, name)
        return result


def _text(value, limit):
    if not isinstance(value, str):
        raise ValueError()
    text = value.strip().replace('\r\n', '\n').replace('\r', '\n')
    if '\0' in text or not safe_to_keep(text, limit=limit):
        raise ValueError()
    return text


def _source_rows(library, db, item):
    layout = _SOURCES.get(item.category, {}).get(item.name)
    if not layout or not 0 < item.size <= 128 * 1024:
        raise ValueError()
    with BytesIO() as output:
        library.stream(db, item, output)
        rows = json.loads(output.getvalue().decode('utf-8-sig'))
    if layout == 'prompt':
        if not isinstance(rows, dict):
            raise ValueError()
        rows = rows.get('cases')
    if not isinstance(rows, list) or not 0 < len(rows) <= 200:
        raise ValueError()
    return layout, rows


def _read_row(item, layout, position, row):
    if not isinstance(row, dict):
        raise ValueError()
    context = None
    turn = 0
    if layout == 'history':
        history = row.get('history')
        if not isinstance(history, list) or len(history) > 19 or len(history) % 2 != 1:
            raise ValueError()
        text = []
        for i, line in enumerate(history):
            if not isinstance(line, dict) or line.get('role') != ('assistant' if i % 2 else 'user'):
                raise ValueError()
            text.append(_text(line.get('content'), 1200 if i % 2 else 600))
        question = text.pop()
        context = tuple(zip(text[::2], text[1::2]))
        turn = len(context) + 1
    else:
        question = _text(row.get('prompt' if layout == 'prompt' else 'question'), 600)
        if layout == 'sequence':
            turn = position
        elif layout == 'prompt' and row.get('id') in ('old_long_history', 'correction'):
            # Same conservative hint as the research question picker. Do not
            # infer a missing transcript from other rows in the file.
            turn = 2
    starter = next((title for category, filename, ident, title in _STARTERS
                    if (item.category, item.name, row.get('id')) == (category, filename, ident)), '')
    origin = f'{item.category} · 第 {position} 条'
    stage = row.get('arm')
    if stage in ('before', 'after', 'boundary'):
        origin += ' · ' + {'before': '调整前', 'after': '调整后', 'boundary': '边界检查'}[stage]
    replies = []
    for field in (('A', 'B') if layout == 'pair' else ('answer',)):
        suffix = field if layout == 'pair' else 'R'
        answer = _text(row.get(field), 1200)
        sample = ConversationSample(question, answer, turn=turn,
                                    archive_ref=f'{item.uid}:{position}{suffix}')
        sample.validate()
        label = origin + (' · 原题 ' + field if layout == 'pair' else '')
        replies.append(ArchivedReply(sample, label + '\n' + item.name, context, starter))
    return replies


def read_archive(library):
    """Read each newest source once. A corrupt item never falls back to an older edition."""
    seen, replies = set(), []
    skipped = unreadable = 0
    with library.connect() as db:
        if db is None:
            return Reading((), 0, 0)
        db.execute('BEGIN')
        for row in db.execute('SELECT id, meta FROM materials ORDER BY rowid DESC'):
            item = library._load(row, Material)
            source = item.category, item.name
            if source in seen or item.name not in _SOURCES.get(item.category, {}):
                continue
            seen.add(source)
            try:
                layout, rows = _source_rows(library, db, item)
            except (ValueError, RecursionError, StoreError, OSError):
                unreadable += 1
                continue
            for pos, obj in enumerate(rows, 1):
                try:
                    replies.extend(_read_row(item, layout, pos, obj))
                except (TypeError, ValueError, RecursionError):
                    skipped += 1
    return Reading(tuple(replies), skipped, unreadable)


def original_reply(library, db, sample):
    """Resolve the exact version again, not the newest document with the same filename."""
    if not sample.archive_ref:
        raise StoreError('这条评价没有关联旧回答。')
    uid, at = sample.archive_ref.split(':')
    pos = int(at[:-1])
    row = db.execute('SELECT id, meta FROM materials WHERE id=?', (uid,)).fetchone() if db else None
    if row:
        item = library._load(row, Material)
        try:
            layout, rows = _source_rows(library, db, item)
            if 1 <= pos <= len(rows):
                for reply in _read_row(item, layout, pos, rows[pos - 1]):
                    value = reply.sample
                    if (reply.reference == sample.archive_ref and value.question == sample.question
                            and value.answer == sample.answer and value.turn == sample.turn):
                        return reply
        except (ValueError, TypeError, RecursionError, OSError):
            pass
    raise StoreError('未能核对当时的原回答和出处。请重新打开旧回答试读。')


def check_new_review(library, db, sample):
    original_reply(library, db, sample)
    # Multiple windows can be open. The identity of the original is only in
    # the encrypted sample. Keep it out of plaintext SQLite keys and indexes.
    for row in db.execute('SELECT id, value FROM samples'):
        if library._load(row, ConversationSample).archive_ref == sample.archive_ref:
            raise StoreError('这条回答已经有评价了。请返回试读页修改已有评价。')


def check_pair(library, pair):
    """Two anonymous readings can point to a control without becoming saved votes."""
    if (len(pair) != 2 or pair[0].question != pair[1].question or pair[0].answer == pair[1].answer
            or pair[0].archive_ref == pair[1].archive_ref):
        raise StoreError('请选择同一问题下的两种不同说法。')
    with library.connect() as db:
        if db is not None:
            db.execute('BEGIN')
        for sample in pair:
            sample.validate()
            original_reply(library, db, sample)


def revisit(library, sample):
    library.check_sample(sample)
    with library.connect() as db:
        return original_reply(library, db, sample)
