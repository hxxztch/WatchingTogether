"""Author-only research archive and hand-edited character notes, separate from chat."""
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from app.ai_baseline import ROOT, author_workspace, local_root
from app.ai_memory import memory_subject
from app.ai_memory_store import StoreError
from app.ai_providers import PROVIDERS, _dpapi


_BLOCK = 1024 * 1024
NOVEL_INDEX = ('yachiyo_dialogue_examples.json', '小说原句')
NOVEL_INDEX_LIMIT = _BLOCK
CATALOG = ('yachiyo-source-map.json', '项目资料目录')
SOURCE_TYPES = {'.epub': '小说原件', '.pdf': '公式书与文档', '.png': '形象参考', '.jpg': '形象参考',
                 '.jpeg': '形象参考', '.gif': '形象参考', '.webp': '形象参考',
                 '.md': '调研手记', '.txt': '调研手记', '.mp4': '形象演示'}


NOTE_KINDS = {'persona': '人物理解', 'knowledge': '角色知识'}
SAMPLE_KINDS = {'unsure': '待观察', 'like': '像她', 'miss': '偏离'}
SAMPLE_FOCUS = {'general': '整体印象', **NOTE_KINDS, 'voice': '说话语气', 'interaction': '相处习惯', 'memory': '记忆使用'}
COMPARISON_KINDS = {'unsure': '待观察', 'current': '当前版更像她', 'candidate': '候选版更像她',
                    'both': '两边都像', 'neither': '两边都偏离'}
TRIAL_INPUTS = {
    'setting': '前文相同，发给模型的内容不同。可对照这次设定改动。',
    'equal': '发给模型的内容相同。回复有差异也无法归因于这次改动。',
    'history': '两边的前文和请求都不同。可从新用户试聊的“共同前文”选同一段对话再比较。',
}


def _now():
    return datetime.now().astimezone().isoformat(timespec='microseconds')


def _id():
    return uuid4().hex


def trial_order(first):
    return ('candidate', 'current') if first == 'candidate' else ('current', 'candidate')


@dataclass(frozen=True)
class Material:
    name: str
    category: str
    size: int
    sha256: str
    uid: str = field(default_factory=_id)
    created: str = field(default_factory=_now)


@dataclass(frozen=True)
class CharacterNote:
    kind: str
    title: str
    text: str
    topics: str = ''
    source: str = ''
    enabled: bool = False
    uid: str = field(default_factory=_id)
    changed: str = field(default_factory=_now)
    # One-based location in a specific archived version. Never sent to a provider.
    section: int = 0
    paragraph: int = 0

    def terms(self):
        return [w.strip() for w in re.split(r'[\n,，、;；]+', self.topics) if w.strip()]

    def keywords(self):
        return [word.casefold() for word in self.terms()]

    def revision(self):
        # A timestamp alone cannot tell two edits made in the same tick apart.
        return sha256(json.dumps(asdict(self), sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()

    def validate(self):
        if self.kind not in NOTE_KINDS or not self.title.strip() or not self.text.strip():
            raise ValueError('请填写标题和整理过的内容。')
        if len(self.title) > 48 or len(self.text) > 420 or len(self.topics) > 120:
            raise ValueError('标题最多 48 字，正文最多 420 字，关键词最多 120 字。')
        if self.kind == 'knowledge' and not self.keywords():
            raise ValueError('请给知识条目指定触发关键词。')
        if type(self.enabled) is not bool or not re.fullmatch(r'[a-f0-9]{32}', self.uid):
            raise ValueError('无法识别该条目。')
        if (any(type(n) is not int or not 0 <= n < 5000000 for n in (self.section, self.paragraph))
                or (self.section and not self.source) or (self.paragraph and not self.section)):
            raise ValueError('请重新选择原件和位置。')
        if self.enabled:
            # Never treat raw imports or model-generated prose as character rules.
            from app.ai_learning import safe_to_keep
            if not safe_to_keep(self.text, limit=420):
                raise ValueError('试用条目只能写人物理解或知识，不能包含密钥、个人联系方式、链接和指令。')


@dataclass(frozen=True)
class ConversationSample:
    """A deliberately saved review, inaccessible to the character and to public writing."""
    question: str
    answer: str
    kind: str = 'unsure'
    comment: str = ''
    uid: str = field(default_factory=_id)
    created: str = field(default_factory=_now)
    focus: str = 'general'
    # Optional side-by-side trial. Never keep the preceding transcript or transport credentials.
    alternative: str = ''
    comparison: str = ''
    turn: int = 0
    inputs: str = ''
    # The canonical answer is always the current version. This only records which side the author saw as A.
    blind_first: str = ''
    # Count only. The author-supplied setup and which side it came from stay in the trial window.
    common_turns: int = 0
    # An author's preferred reply, never a model output, a habit instruction or a trial input.
    rewrite: str = ''
    # Optional, coarse profile only. No URL, account name, user-defined model or configuration.
    provider: str = ''
    # Only a single, isolated first contact with a released character carries this stamp.
    base_version: str = ''
    # A second, observed reply in the same chat. Never a blind trial, controlled
    # comparison, human rewrite, or instruction to the next model.
    retry: str = ''
    retry_kind: str = ''
    # Optional pair of public settings digests, always in publication order, never A/B order.
    current_setting: str = ''
    candidate_setting: str = ''
    # Only an exact first follow-up in an explicitly selected, saved scenario.
    # No content or digest of other conversations is used to identify a setting.
    scenario_id: str = ''
    # A deliberately reviewed historical answer. Never used as a release trial.
    archive_ref: str = ''

    @property
    def source(self):
        if self.archive_ref:
            return 'archive'
        return 'base' if self.base_version else 'trial' if self.comparison else 'chat'

    @property
    def same_question_key(self):
        return self.question.strip(), self.source, self.base_version, self.scenario_id

    def revision(self):
        """A window-only check. Editing a comment or a rewrite can change filter membership."""
        return sha256(json.dumps(asdict(self), sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()

    def validate(self):
        from app.ai_learning import safe_to_keep
        if any(not isinstance(value, str) for value in (self.question, self.answer, self.kind, self.comment, self.uid,
                                                         self.created, self.focus, self.alternative, self.comparison,
                                                         self.inputs, self.rewrite, self.provider, self.base_version,
                                                         self.retry, self.retry_kind, self.current_setting,
                                                         self.candidate_setting, self.scenario_id, self.archive_ref)):
            raise ValueError('对话评价的内容应为文字。')
        if self.base_version and (self.comparison or not re.fullmatch(r'[a-f0-9]{64}', self.base_version)):
            raise ValueError('无法识别这次单条试聊使用的基础版。')
        if self.current_setting or self.candidate_setting:
            if (not self.comparison or self.current_setting == self.candidate_setting
                    or not all(re.fullmatch(r'[a-f0-9]{64}', value)
                               for value in (self.current_setting, self.candidate_setting))):
                raise ValueError('对照评价需要两份不同的公开设定标记。')
        if self.provider and self.provider not in PROVIDERS:
            raise ValueError('请选择已知的接口类别或不记录。')
        if self.retry or self.retry_kind:
            if self.source != 'chat' or not self.retry.strip() or self.retry_kind not in SAMPLE_KINDS:
                raise ValueError('纠正前后只保留同一次日常聊天的原回复、重答和各自的评价。')
        kinds = COMPARISON_KINDS if self.comparison else SAMPLE_KINDS
        if self.kind not in kinds or self.focus not in SAMPLE_FOCUS or not re.fullmatch(r'[a-f0-9]{32}', self.uid):
            raise ValueError('无法识别这条对话评价。')
        if type(self.turn) is not int:
            raise ValueError('试聊轮数应为整数。')
        if (type(self.common_turns) is not int or self.common_turns < 0
                or (self.common_turns and (not self.comparison or self.common_turns >= self.turn))):
            raise ValueError('共同前文之后至少要有一轮实际试聊。')
        if self.inputs and (not self.comparison or self.inputs not in TRIAL_INPUTS):
            raise ValueError('无法识别这轮试聊的对照条件。')
        if self.scenario_id and (not re.fullmatch(r'[a-f0-9]{32}', self.scenario_id)
                                 or not self.current_setting or not self.common_turns
                                 or self.turn != self.common_turns + 1 or self.inputs not in ('setting', 'equal')):
            raise ValueError('只有在两版公开设定中紧接着同一份已存情境的追问才能关联评价。')
        if self.blind_first not in ('', 'current', 'candidate') or (self.blind_first and not self.comparison):
            raise ValueError('无法识别这轮盲评的版本顺序。')
        if self.archive_ref:
            if (not re.fullmatch(r'[0-9a-f]{32}:[1-9]\d{0,2}[RAB]', self.archive_ref)
                    or not 0 <= self.turn <= 200 or self.base_version or self.comparison or self.provider
                    or self.alternative):
                raise ValueError('历史试读只保留原题、对应回复和作者的评价，不能标成当前版试聊。')
        elif self.comparison:
            if not re.fullmatch(r'[a-f0-9]{64}', self.comparison) or not self.alternative.strip() or self.turn < 1:
                raise ValueError('请保留同一轮试聊的两个回复。')
        elif self.turn or self.alternative:
            raise ValueError('请保留同一轮试聊的两个回复。')
        if not self.question.strip() or not self.answer.strip():
            raise ValueError('请保留一句提问和一句回复。')
        if len(self.question) > 600 or max(len(self.answer), len(self.alternative), len(self.retry)) > 1200 or len(self.comment) > 300:
            raise ValueError('请截取要点。提问最多 600 字，每条回复最多 1200 字，评价最多 300 字。')
        if len(self.rewrite) > 600:
            raise ValueError('个人改写最多 600 字，请留下最想对照的部分。')
        if not all(safe_to_keep(t, limit=1200) for t in (
                self.question, self.answer, self.alternative, self.retry, self.comment, self.rewrite) if t):
            raise ValueError('请移除敏感信息、链接、指令或明确要求不要记录的内容。')


def _blocks(reader):
    while True:
        block = reader.read(_BLOCK)
        if not block:
            break
        yield block


def material_digest(reader):
    """Hash in blocks so the archive and read-only inventory agree on large originals."""
    size, checksum = 0, sha256()
    for block in _blocks(reader):
        size += len(block)
        checksum.update(block)
    reader.seek(0)
    return size, checksum.hexdigest()


def archive(library, reader, name, group):
    """Encrypt each block before SQLite sees it. Verify the full item before committing."""
    size, checksum = material_digest(reader)
    if not size:
        raise StoreError('空文件没有归档。')
    item = Material(name, group, size, checksum)
    with library.connect(write=True) as db:
        for row in db.execute('SELECT id, meta FROM materials'):
            old = library._load(row, Material)
            if (old.sha256, old.name, old.category) == (checksum, name, group):
                library.stream(db, old)
                return False
        db.execute('INSERT INTO materials VALUES (?, ?)', (item.uid, library.seal(item)))
        for i, block in enumerate(_blocks(reader)):
            db.execute('INSERT INTO chunks VALUES (?, ?, ?)', (item.uid, i, _dpapi(block, encrypt=True)))
        library.stream(db, item)
    return True


def archive_file(library, path):
    """Import only one selected source. Do not follow directories or store its full path."""
    path = Path(path)
    group = SOURCE_TYPES.get(path.suffix.lower())
    if not group or not path.is_file() or path.is_symlink():
        raise StoreError('指定的原件缺失或类型不支持。')
    with path.open('rb') as reader:
        return archive(library, reader, path.name, group)


class AuthorLibrary:
    """Ordinary chat reads only notes. Explicit source checks have a separate novel index."""
    def __init__(self):
        if not author_workspace():
            raise StoreError('当前不是已登记的作者工作区。')
        self.path = local_root() / 'author' / 'library.db'

    @contextmanager
    def connect(self, *, write=False):
        if not author_workspace():
            raise StoreError('作者库未启用。')
        try:
            if not write and not self.path.is_file():
                yield None
                return
            with closing(sqlite3.connect(str(self.path), timeout=1)) as db, db:
                if write:
                    db.execute('PRAGMA secure_delete=ON')
                    db.execute('BEGIN IMMEDIATE')
                    db.execute('CREATE TABLE IF NOT EXISTS materials (id TEXT PRIMARY KEY, meta BLOB NOT NULL)')
                    db.execute('CREATE TABLE IF NOT EXISTS chunks '
                               '(id TEXT, part INTEGER, data BLOB NOT NULL, PRIMARY KEY(id, part))')
                    db.execute('CREATE TABLE IF NOT EXISTS notes (id TEXT PRIMARY KEY, value BLOB NOT NULL)')
                    db.execute('CREATE TABLE IF NOT EXISTS samples (id TEXT PRIMARY KEY, value BLOB NOT NULL)')
                yield db
        except (sqlite3.Error, OSError, TypeError, ValueError, KeyError, RecursionError, AttributeError) as exc:
            raise StoreError('作者资料暂时无法读写。请检查本地存储和 Windows 账户。') from exc

    @staticmethod
    def seal(record):
        return _dpapi(json.dumps(asdict(record), ensure_ascii=False).encode('utf-8'), encrypt=True)

    @staticmethod
    def _load(row, cls):
        uid, data = row
        obj = cls(**json.loads(_dpapi(data).decode('utf-8')))
        if obj.uid != uid:
            raise StoreError('作者库条目标识不匹配。')
        return obj

    def materials(self):
        with self.connect() as db:
            if db is None:
                return []
            return [self._load(row, Material) for row in db.execute('SELECT id, meta FROM materials ORDER BY rowid DESC')]

    def novel_index(self):
        """Read only the latest curated index. User imports, books and reviews cannot supply it."""
        with self.connect() as db:
            if db is not None:
                for row in db.execute('SELECT id, meta FROM materials ORDER BY rowid DESC'):
                    item = self._load(row, Material)
                    if (item.name, item.category) != NOVEL_INDEX:
                        continue
                    if not 0 < item.size <= NOVEL_INDEX_LIMIT:
                        raise StoreError('小说原句索引大小异常。')
                    with BytesIO() as output:
                        self.stream(db, item, output)
                        return output.getvalue()
        raise StoreError('作者资料库中没有小说原句索引。')

    @staticmethod
    def stream(db, material, out=None):
        size, checksum = 0, sha256()
        rows = db.execute('SELECT part, data FROM chunks WHERE id=? ORDER BY part', (material.uid,))
        for index, (part, sealed) in enumerate(rows):
            if part != index:
                raise StoreError('原件分块缺失。')
            plain = _dpapi(sealed)
            size += len(plain)
            checksum.update(plain)
            if out is not None:
                out.write(plain)
        if size != material.size or checksum.hexdigest() != material.sha256:
            raise StoreError('原件校验未通过。')

    def restore(self, uid, output):
        output = Path(output)
        if ROOT.resolve() in output.resolve().parents:
            raise StoreError('请把原件另存到仓库以外的位置。')
        if output.exists() or output.is_symlink():
            raise StoreError('文件已存在。请选择新的文件名，原文件会保留。')
        with self.connect() as db:
            row = db.execute('SELECT id, meta FROM materials WHERE id=?', (uid,)).fetchone() if db else None
            if not row:
                raise StoreError('资料不存在。')
            material = self._load(row, Material)
            # Check the whole source before writing a byte of plaintext.
            self.stream(db, material)
            with output.open('xb') as out:
                self.stream(db, material, out)

    def preview(self, item):
        """Decrypt one short text file only on a local reader's explicit selection."""
        if item.size > 1024 * 1024 or not item.name.lower().endswith(('.md', '.txt', '.json')):
            return ''
        with self.connect() as db:
            if db is None:
                raise StoreError('资料库不可用。')
            rows = db.execute('SELECT data FROM chunks WHERE id=? ORDER BY part', (item.uid,))
            raw = b''.join(_dpapi(row[0]) for row in rows)
            if len(raw) != item.size or sha256(raw).hexdigest() != item.sha256:
                raise StoreError('原件校验未通过。')
            text = raw.decode('utf-8-sig')
            if item.name.lower().endswith('.json'):
                return json.dumps(json.loads(text), ensure_ascii=False, indent=2)
            return text

    def samples(self):
        with self.connect() as db:
            if db is None or not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='samples'").fetchone():
                return []
            samples = [self._load(row, ConversationSample)
                       for row in db.execute('SELECT id, value FROM samples ORDER BY rowid DESC')]
            for sample in samples:
                sample.validate()
            return samples

    def review_questions(self):
        """Blind trials may reuse questions without showing outcomes or version labels."""
        return tuple(dict.fromkeys(row.question.strip() for row in self.samples()))

    def matching_rewrites(self, question, *, scenario_id=''):
        """Local side-by-side reading only. Do not substitute related questions or past answers."""
        return tuple((row.created[:16].replace('T', ' '), row.rewrite)
                     for row in self.samples() if row.question.strip() == question.strip()
                     and row.scenario_id == scenario_id and row.rewrite.strip())

    def save_sample(self, sample):
        if not isinstance(sample, ConversationSample):
            raise ValueError('请先选择对话。')
        sample.validate()
        with self.connect(write=True) as db:
            if sample.archive_ref:
                from app.ai_archive_replies import check_new_review
                check_new_review(self, db, sample)
            if sample.scenario_id:
                from app.ai_scenarios import ScenarioStore
                item = ScenarioStore(self).lookup(db, sample.scenario_id)
                if sample.question.strip() != item.question or sample.common_turns != len(item.pairs):
                    raise StoreError('本轮问题或前文与已存情境不一致，请重新试聊。')
            db.execute('INSERT INTO samples VALUES (?, ?)', (sample.uid, self.seal(sample)))

    def saved_samples(self, uids):
        """Read only the selected reviews in one snapshot, preserving their on-screen order."""
        selected = []
        with self.connect() as db:
            if db is None or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='samples'").fetchone():
                raise StoreError('这条评价已修改或删除，请重新打开后再试。')
            db.execute('BEGIN')
            for uid in uids:
                row = db.execute('SELECT id, value FROM samples WHERE id=?', (uid,)).fetchone()
                if not row:
                    raise StoreError('这条评价已修改或删除，请重新打开后再试。')
                saved = self._load(row, ConversationSample)
                saved.validate()
                selected.append(saved)
        return selected

    def saved_sample(self, uid):
        return self.saved_samples((uid,))[0]

    def check_sample(self, sample):
        """Reject a stale selection without reloading any other private conversation."""
        if not isinstance(sample, ConversationSample):
            raise StoreError('请先选择已保存的评价。')
        if self.saved_sample(sample.uid) != sample:
            raise StoreError('这条评价已修改或删除，请重新打开后再试。')

    def revise_sample(self, sample, revised):
        if revised is not None:
            if revised.provider and revised.provider != sample.provider:
                raise ValueError('可以移除接口类别，不能更换或补填来源。')
            if bool(sample.retry) != bool(revised.retry):
                raise ValueError('不能把普通单条评价和纠正前后对照互相转换。')
            fixed = ('uid', 'created', 'comparison', 'turn', 'inputs', 'blind_first', 'common_turns', 'base_version',
                     'current_setting', 'candidate_setting', 'archive_ref')
            if sample.archive_ref and (sample.question != revised.question or sample.answer != revised.answer):
                raise ValueError('历史试读保留原题与原回答。你的说法请填在改写栏。')
            if any(getattr(sample, field) != getattr(revised, field) for field in fixed):
                raise ValueError('不能更换对话评价所属的试聊或版本。')
            expected = sample.scenario_id if sample.question.strip() == revised.question.strip() else ''
            if revised.scenario_id != expected:
                raise ValueError('评价不能改挂到其他情境。改写原问题时请移除关联。')
            revised.validate()
        with self.connect(write=True) as db:
            row = db.execute('SELECT id, value FROM samples WHERE id=?', (sample.uid,)).fetchone()
            if not row or self._load(row, ConversationSample) != sample:
                raise StoreError('这条对话评价已改变，请重新打开后再试。')
            if revised is None:
                db.execute('DELETE FROM samples WHERE id=?', (sample.uid,))
            else:
                db.execute('UPDATE samples SET value=? WHERE id=?', (self.seal(revised), sample.uid))

    def delete_sample(self, sample):
        self.revise_sample(sample, None)

    def notes(self):
        with self.connect() as db:
            if db is None:
                return []
            # Multiple imports may share the same Windows timestamp. The last
            # insert (or replacement) wins ties without adding private metadata.
            result = [self._load(row, CharacterNote) for row in db.execute('SELECT id, value FROM notes ORDER BY rowid DESC')]
            for item in result:
                item.validate()
            return sorted(result, key=lambda item: item.changed, reverse=True)

    def saved_note(self, uid, revision):
        """Return the exact saved revision for local reading, including disabled drafts."""
        with self.connect() as db:
            row = db.execute('SELECT id, value FROM notes WHERE id=?', (uid,)).fetchone() if db else None
            note = self._load(row, CharacterNote) if row else None
        if not note or note.revision() != revision:
            raise StoreError('笔记已修改或删除，请重新打开作者资料库。')
        note.validate()
        return note

    def for_comparison(self, uid, revision):
        """Apply the stricter rules for sending this one note, without enabling it on disk."""
        trial = replace(self.saved_note(uid, revision), enabled=True)
        trial.validate()
        return trial

    def update(self, old, new):
        if new:
            new.validate()
        if old and new and old.uid != new.uid:
            raise ValueError('条目的标识不可更改。')
        if not old and not new:
            raise ValueError('请先选择条目。')
        uid = (old or new).uid
        with self.connect(write=True) as db:
            row = db.execute('SELECT id, value FROM notes WHERE id=?', (uid,)).fetchone()
            current = self._load(row, CharacterNote) if row else None
            if current != old:
                raise StoreError('条目已有更新，请重新打开作者资料。')
            if not new:
                db.execute('DELETE FROM notes WHERE id=?', (uid,))
                return
            if new.source and not db.execute('SELECT 1 FROM materials WHERE id=?', (new.source,)).fetchone():
                raise StoreError('找不到关联资料。')
            db.execute('INSERT OR REPLACE INTO notes VALUES (?, ?)', (uid, self.seal(new)))


NOTES_PER_KIND = 2
_TITLE_MARKS = str.maketrans('', '', '《》')
_TERM_UNITS = re.compile(r'[a-z0-9]+|[^\s]', re.ASCII)
_DECLINED_CUE = re.compile(
    r'(?:(?:(?<![分告离特区识辨惜送类])别|不要|不用|不想|不必)(?:再|总是|老是|一直|听你)?(?:说|聊|讲|提|猜|认定|以为|拿|谈)'
    r'|(?:^|先|暂时|今天|这次|现在|我们)不(?:再)?(?:聊|提|谈|讲)'
    r'|不是(?:在|让你|想)?(?:说|问|聊|讲|谈)|没(?:有)?(?:说过|说我|让你))[^，,。！？!?；;\n]+')


def _specificity(word):
    # A song title such as Remember should not outweigh the actual question
    # ("出道曲" or "第一次听") merely because its name has more Latin letters.
    return len(_TERM_UNITS.findall(word.translate(_TITLE_MARKS)))


def _mentions(subject, word):
    word = word.translate(_TITLE_MARKS)
    if not word or word not in subject:
        return False
    if word[0].isascii() or word[-1].isascii():
        # Keep Chinese suffixes but don't match "Remember" in "remembered".
        left = r'(?<![a-z0-9])' if word[0].isascii() and word[0].isalnum() else ''
        right = r'(?![a-z0-9])' if word[-1].isascii() and word[-1].isalnum() else ''
        return bool(re.search(left + re.escape(word) + right, subject))
    return True


def note_subject(question, previous=(), *, for_inference=False):
    # A user's objection can repeat the exact keyword. Keep the conversation verbatim,
    # but don't use the rejected explanation to bring either edition's note back.
    subject = memory_subject(question, previous)
    # A remaining fragment may still contain an exact topic. Do not infer a
    # feeling from it after removing a refusal or a correction.
    if for_inference and _DECLINED_CUE.search(subject):
        return ''
    return _DECLINED_CUE.sub('', subject).strip()


def matching_notes(notes, question, previous=(), *, persona_only=False):
    """Use the most specific phrase first, preserving the supplied order for ties."""
    subject = note_subject(question, previous).strip('，,。！？!?；; \n').translate(_TITLE_MARKS)
    if not subject:
        return {}
    hits = {}
    for note in notes:
        if persona_only and note.kind != 'persona':
            continue
        words = note.keywords()
        cue = max((word for word in words if _mentions(subject, word)), key=_specificity, default='')
        if cue or not words:
            hits.setdefault(note.kind, []).append((note, cue))
    for group in hits.values():
        group.sort(key=lambda pair: -_specificity(pair[1]))
    return hits


def trial_matches(notes, question, previous=(), *, persona_only=False):
    """A disabled draft can be inspected locally but never takes an active slot."""
    matches = matching_notes(notes, question, previous, persona_only=persona_only)
    for kind in NOTE_KINDS:
        remaining = NOTES_PER_KIND
        for note, cue in matches.get(kind, ()):
            if not note.enabled:
                state = 'draft'
            elif remaining:
                state = 'active'
                remaining -= 1
            else:
                state = 'overflow'
            yield note, cue, state


def trial_notes(question, previous=(), *, selected=None, persona_only=False, single=None):
    """Only deliberately enabled notes. Never include titles, evidence or archive paths."""
    if not author_workspace():
        if single is not None:
            raise StoreError('只有已登记的作者工作区能试用这条笔记。')
        return {}
    chosen = {}
    library = AuthorLibrary()
    source = [library.for_comparison(*single)] if single is not None else library.notes()
    for note, _, state in trial_matches(source, question, previous, persona_only=persona_only):
        if state != 'active':
            continue
        label = NOTE_KINDS[note.kind]
        chosen.setdefault(label, []).append(note.text)
        if selected is not None:
            selected.append((note.uid, note.changed))
    return chosen
