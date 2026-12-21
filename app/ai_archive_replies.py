"""Local reading of archived research answers, never a provider request or a release trial."""
from dataclasses import dataclass
from io import BytesIO
import json
import re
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

STUDY_CATEGORY = '提示词试读'


def _layout(item):
    # Only the reduced pair files in a dedicated category are readable. Never
    # index the experiment log with full requests, scores or a judge's notes.
    if item.category == STUDY_CATEGORY and re.fullmatch(r'[A-Za-z0-9_-]{1,32}\.json', item.name):
        return 'study'
    return _SOURCES.get(item.category, {}).get(item.name)


@dataclass(frozen=True)
class StudySide:
    case: str
    repeat: int
    series: str
    side: str
    assembled: str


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
    study: Optional[StudySide] = None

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
    layout = _layout(item)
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
    if layout == 'study':
        if (set(row) != {'case', 'repeat', 'history', 'A', 'B', 'inputs'}
                or not isinstance(row['case'], str) or not re.fullmatch('[A-Z]{1,6}[0-9]{1,5}', row['case'])
                or type(row['repeat']) is not int or not 1 <= row['repeat'] <= 200
                or not isinstance(row['inputs'], dict) or set(row['inputs']) != {'A', 'B'}
                or any(not isinstance(s, str) or not re.fullmatch('[a-f0-9]{64}', s) for s in row['inputs'].values())):
            raise ValueError()
    if layout in ('history', 'study'):
        history = row.get('history')
        if not isinstance(history, list) or len(history) > 19 or len(history) % 2 != 1:
            raise ValueError()
        text = []
        for i, line in enumerate(history):
            if not isinstance(line, dict) or line.get('role') != ('assistant' if i % 2 else 'user'):
                raise ValueError()
            if layout == 'study' and set(line) != {'role', 'content'}:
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
    for field in (('A', 'B') if layout in ('pair', 'study') else ('answer',)):
        suffix = field if layout in ('pair', 'study') else 'R'
        answer = _text(row.get(field), 1200)
        sample = ConversationSample(question, answer, turn=turn,
                                    archive_ref=f'{item.uid}:{position}{suffix}')
        sample.validate()
        label = origin + (' · 原题 ' + field if layout == 'pair' else '')
        study = None
        if layout == 'study':
            study = StudySide(row['case'], row['repeat'], item.name[:-5], field, row['inputs'][field])
            version = '相同输入' if row['inputs']['A'] == row['inputs']['B'] else ('原版' if field == 'A' else '候选')
            label = f'内部模拟 · {study.case} · 第 {study.repeat} 次 · {version}'
        detail = study.series if study else item.name
        replies.append(ArchivedReply(sample, label + '\n' + detail, context, starter, study))
    return replies


def study_content(series, rows):
    """Check the whole blind reading with the same parser used for later reviews."""
    if not isinstance(series, str) or not re.fullmatch('[A-Za-z0-9_-]{1,32}', series):
        raise ValueError('请使用简短的匿名批次编号。')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
        raise ValueError('每份试读需要 1 到 200 对回答。')
    data = json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(data) > 128 * 1024:
        raise ValueError('试读文件太大，请分题组准备。')
    item = Material(series + '.json', STUDY_CATEGORY, len(data), '')
    seen = set()
    for index, row in enumerate(rows, 1):
        try:
            entry, _ = _read_row(item, 'study', index, row)
        except (ValueError, TypeError) as exc:
            raise ValueError(f'请核对第 {index} 对回答的格式、长度和隐私内容。') from exc
        key = entry.study.case, entry.study.repeat
        if key in seen:
            raise ValueError('同一题的采样序号不能重复。')
        seen.add(key)
    return data


def read_archive(library, *, studies=False):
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
            layout = _layout(item)
            if source in seen or not layout or (layout == 'study') != studies:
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
        confirmed = []
        for sample in pair:
            sample.validate()
            confirmed.append(original_reply(library, db, sample))
        if (any(entry.study for entry in confirmed)
                and confirmed[0].reference[:-1] != confirmed[1].reference[:-1]):
            raise StoreError('提示词试读只能比较同一批次、同一情境、同一次采样的两句回答。')


def revisit(library, sample):
    library.check_sample(sample)
    with library.connect() as db:
        return original_reply(library, db, sample)
