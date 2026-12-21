"""Author-reviewed public writing. Never derive release text from a private notebook."""
from dataclasses import asdict, dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Optional

from app.ai_author import AuthorLibrary, ConversationSample, NOTES_PER_KIND, archive, matching_notes, note_subject
from app.ai_baseline import ROOT, author_workspace, baseline, local_root, validated_baseline
from app.ai_knowledge import IROHA_SONG_READING, load_knowledge
from app.ai_memory_store import StoreError
from app.ai_phrasing import related_situations, similar_perspective
from app.ai_providers import _dpapi


KNOWLEDGE = ROOT / 'assets/ai/yachiyo_knowledge.json'
PUBLIC_KINDS = {'persona': '人物理解', 'knowledge': '角色知识'}
PUBLIC_HEADING = '【作者定稿】'
_CHECKPOINT = '基础版留档'


@dataclass(frozen=True)
class PublicNote:
    # This deliberately has no private note id, source, feedback or other metadata.
    kind: str
    title: str
    text: str
    topics: str = ''

    def keywords(self):
        return tuple(dict.fromkeys(w.strip().casefold() for w in re.split(r'[\n,，、;；]+', self.topics)
                                   if w.strip()))

    def situations(self):
        return related_situations(self.keywords()) if self.kind == 'persona' else ()

    def validate(self):
        from app.ai_learning import safe_to_keep
        if not all(isinstance(v, str) for v in (self.title, self.kind, self.text, self.topics)):
            raise ValueError('文稿应为文字。')
        if self.kind not in PUBLIC_KINDS or not self.title.strip() or not self.text.strip():
            raise ValueError('请选择文稿类别，填写标题和正文。')
        if self.kind == 'knowledge' and not self.keywords():
            raise ValueError('请为角色知识填写触发关键词。')
        for value, limit in ((self.title, 48), (self.text, 420), (self.topics, 120)):
            if value != value.strip() or len(value) > limit:
                raise ValueError('标题最多 48 字，正文最多 420 字，关键词最多 120 字。')
            if value and (not safe_to_keep(value, limit=limit)
                          or any(ord(ch) < 32 and ch != '\n' for ch in value)):
                raise ValueError('请移除敏感信息、网址、文件位置或操作指令。')


def validate_notes(items):
    if not isinstance(items, (list, tuple)):
        raise ValueError('无法读取人物文稿。')
    notes, titles = [], set()
    for item in items:
        if isinstance(item, dict) and set(item) == {'kind', 'title', 'text', 'topics'}:
            item = PublicNote(**item)
        if not isinstance(item, PublicNote):
            raise ValueError('文稿只能包含类别、标题、正文和关键词。')
        item.validate()
        if item.title.casefold() in titles:
            raise ValueError('每条文稿的标题应当不同。')
        titles.add(item.title.casefold())
        notes.append(item)
    return tuple(notes)


@dataclass(frozen=True)
class WritingChange:
    key: str
    before: Optional[PublicNote]
    after: Optional[PublicNote]

    @property
    def label(self):
        action = '新增' if self.before is None else '移除' if self.after is None else '修改'
        return action + '　' + (self.after or self.before).title


def writing_changes(current, draft):
    """Titles are unique in each edition. Renaming explicitly removes one title and adds another."""
    before = {n.title.casefold(): n for n in validate_notes(current)}
    after = {n.title.casefold(): n for n in validate_notes(draft)}
    return tuple(WritingChange(key, before.get(key), after.get(key))
                 for key in dict.fromkeys((*before, *after)) if before.get(key) != after.get(key))


def select_writing(current, draft, selected=None):
    """Use identical content in the comparison, final review and local adoption."""
    current, draft = validate_notes(current), validate_notes(draft)
    if selected is None:
        return draft
    selected = frozenset(selected)
    if not selected:
        return current
    changes = {change.key: change for change in writing_changes(current, draft)}
    if selected - changes.keys():
        raise StoreError('文稿已有变化，请重新选择要采用的条目。')
    if selected == changes.keys():
        return draft
    # Keep published entries in place. Append only selected additions, in draft order.
    result = []
    for note in current:
        key = note.title.casefold()
        replacement = changes[key].after if key in selected else note
        if replacement is not None:
            result.append(replacement)
    result.extend(change.after for key, change in changes.items()
                  if key in selected and change.before is None)
    return tuple(result)


def released_notes():
    try:
        return validate_notes(load_knowledge().get('public_notes', []))
    except ValueError:
        return ()


def select_notes(notes, question, previous=(), *, persona_only=False, related=None):
    """Exact topics take priority. Never infer a knowledge entry or a private note."""
    notes = tuple(notes)
    hits = matching_notes(notes, question, previous, persona_only=persona_only)
    specific = any(cue for _, cue in hits.get('persona', ()))
    if notes and not specific:
        possible = [n for n in notes if isinstance(n, PublicNote) and n.kind == 'persona' and n.topics]
        if possible:
            extra = similar_perspective(possible, note_subject(question, previous, for_inference=True))
            if extra:
                hits.setdefault('persona', []).insert(0, (extra, ''))
                if related is not None:
                    related.append(extra.title)
    return [note for values in hits.values() for note, _ in values[:NOTES_PER_KIND]]


def public_text(notes, *, reader=False):
    if not notes:
        return ''
    lines = [PUBLIC_HEADING]
    if reader:
        lines.append('人物理解和角色知识由作者整理，属于应用演绎。')
        for note in notes:
            lines.extend(('', PUBLIC_KINDS[note.kind] + ' · ' + note.title, note.text,
                          '相关话题　' + (note.topics or '普通聊天')))
            if note.situations():
                lines.append('也可识别近义说法　' + '、'.join(note.situations()))
    else:
        lines.append('这些是作者对角色的理解，只用来把握眼前的反应。原作事实以核实的资料为准，不要照念。')
        lines.extend(PUBLIC_KINDS[note.kind] + '　' + note.text for note in notes)
    return '\n' + '\n'.join(lines)


@dataclass(frozen=True)
class Preview:
    """A new user's parameters for an explicit trial, isolated from the author's life."""
    habits: dict
    notes: tuple

    def __post_init__(self):
        object.__setattr__(self, 'habits', validated_baseline(self.habits))
        object.__setattr__(self, 'notes', validate_notes(self.notes))

    @classmethod
    def current(cls):
        return cls(baseline(), released_notes())

    def preferences(self, provider):
        # Positive allow-list. No private keys other than the selected transport credential.
        result = {k: provider[k] for k in ('provider', 'model', 'api_key', 'endpoint')}
        return dict(result, style='balanced', learning_mode='off', author_notes=False, _preview=self)


def _author_only():
    if not author_workspace():
        raise StoreError('只有登记的作者工作区能编辑基础版。')


@dataclass(frozen=True)
class NoteTrial:
    """A temporary author comparison. Never a public candidate or a publishable note."""
    base: Preview
    selection: tuple

    @classmethod
    def for_note(cls, base, note):
        _author_only()
        selection = (note.uid, note.revision())
        AuthorLibrary().for_comparison(*selection)
        return cls(base, selection)

    @property
    def habits(self):
        return self.base.habits

    @property
    def notes(self):
        return self.base.notes

    def preferences(self, provider):
        _author_only()
        return dict(self.base.preferences(provider), _preview=self)


def archive_base_sources(library, habits):
    """Keep readable role material apart from the release's delivery settings.

    Never render a real chat, profile or a feedback sample for this archive.
    """
    from app.ai_persona import CHAT_REPLY_RULES, RELATIONSHIP_CONTEXT, STYLE_OPTIONS, TURN_REMINDER, YACHIYO_PERSONA, _SONG_CONTEXT
    from app.ai_voice import HABIT_NAMES, setting_lines, voice_hint
    profile = validated_baseline(habits)
    identity = '\n\n'.join((YACHIYO_PERSONA, RELATIONSHIP_CONTEXT, _SONG_CONTEXT,
                            '【应用中的人物理解】\n' + IROHA_SONG_READING))
    lines = [f"八千代 · 基础交流习惯 v{profile['version']}", '',
             '【已采用的习惯】', *([f'· {line}' for line in setting_lines(profile)] or ['暂无']),
             '', '【可选的聊天风格】']
    lines.extend(title + '　' + text for title, text in STYLE_OPTIONS.values())
    lines.extend(('', CHAT_REPLY_RULES, '', '【普通聊天的提醒】', TURN_REMINDER, '',
                  '【各项习惯的含义】', '以下列出可用选项。实际使用哪些，取决于上方已采用的习惯、个人调整和眼前的话题。'))
    for key, name in HABIT_NAMES.items():
        lines.extend(('', name + '　' + key, '一般提醒　' + voice_hint({key}),
                      '加强提醒　' + voice_hint({key}, refined={key})))
    count = archive(library, io.BytesIO(identity.encode('utf-8')), '八千代基础人格.txt', '基础人格')
    name = f"八千代交流习惯 v{profile['version']}.txt"
    return count + archive(library, io.BytesIO('\n'.join(lines).encode('utf-8')), name, '交流习惯说明')


def save_checkpoint():
    """Archive only adopted public additions and controlled defaults, never the draft under review."""
    _author_only()
    document = json.loads(KNOWLEDGE.read_bytes())
    version = document.get('version') if isinstance(document, dict) else None
    if type(version) is not int or version < 1:
        raise StoreError('无法核对当前知识版本。')
    current = Preview(baseline(), document.get('public_notes', []))
    payload = {'format': 1, 'knowledge_version': version, **asdict(current)}
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2).encode('utf-8')
    name = '公开文稿 v%d · 基础习惯 v%d.json' % (version, current.habits['version'])
    library = AuthorLibrary()
    archive_base_sources(library, current.habits)
    return archive(library, io.BytesIO(raw), name, _CHECKPOINT)


def checkpoints():
    return [item for item in AuthorLibrary().materials() if item.category == _CHECKPOINT]


def historical_preview(item):
    """An old selection becomes a fresh candidate. The current core and other knowledge stay in place."""
    if item not in checkpoints():
        raise StoreError('请选择作者库中已有的基础版留档。')
    library = AuthorLibrary()
    with library.connect() as db:
        if db is None:
            raise StoreError('找不到基础版留档。')
        with io.BytesIO() as restored:
            library.stream(db, item, restored)
            data = json.loads(restored.getvalue())
    if (not isinstance(data, dict) or set(data) != {'format', 'knowledge_version', 'notes', 'habits'}
            or type(data['format']) is not int or data['format'] != 1
            or type(data['knowledge_version']) is not int or data['knowledge_version'] < 1):
        raise StoreError('这份留档格式不符，当前版本未改动。')
    live = baseline()
    habits = dict(validated_baseline(data['habits']), version=live['version'])
    if habits != live:
        habits['version'] += 1
    return Preview(habits, data['notes'])


def _stamp(data):
    return hashlib.sha256(data).hexdigest()


def _public_context():
    from app.ai_persona import CHAT_REPLY_RULES, RELATIONSHIP_CONTEXT, STYLE_OPTIONS, TURN_REMINDER, YACHIYO_PERSONA, _SONG_CONTEXT
    from app.ai_voice import HABIT_NAMES, voice_hint
    return [load_knowledge(), YACHIYO_PERSONA, RELATIONSHIP_CONTEXT, _SONG_CONTEXT, IROHA_SONG_READING,
            CHAT_REPLY_RULES, TURN_REMINDER, STYLE_OPTIONS['balanced'],
            voice_hint(HABIT_NAMES), voice_hint(HABIT_NAMES, refined=HABIT_NAMES)]


def _setting_fields(preview):
    fields = asdict(preview)
    if isinstance(preview, Preview) and any(note.situations() for note in preview.notes):
        fields['public_phrasing'] = 1
    return fields


def base_signature(preview):
    """Identify public material only. Never hash the question, reply, model or personal settings."""
    if not isinstance(preview, Preview):
        raise ValueError('请使用正式基础版。')
    return _stamp(json.dumps([_setting_fields(preview), *_public_context()], sort_keys=True, ensure_ascii=False).encode('utf-8'))


def setting_signature(preview):
    """Identify the public content of one side before or after local adoption."""
    if not isinstance(preview, Preview):
        raise ValueError('只有公开文稿和基础习惯可以核对定稿。')
    knowledge, *common = _public_context()
    # Preview already contains the exact selected notes, including order and removals.
    # Do not count the old release's public_notes or either publication counter.
    shared = {k: v for k, v in knowledge.items() if k not in ('public_notes', 'version')}
    selected = _setting_fields(preview)
    selected['habits'].pop('version')
    fields = ['public-setting-v1', shared, *common, selected]
    return _stamp(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode('utf-8'))


def trial_settings(current, candidate):
    """A single edition and a trial with a private note are never public comparisons."""
    if not isinstance(current, Preview) or not isinstance(candidate, Preview):
        return '', ''
    before, after = setting_signature(current), setting_signature(candidate)
    return (before, after) if before != after else ('', '')


def review_options(current, candidate):
    """Show exactly what each separate adoption would do, plus the selected combination."""
    if not isinstance(current, Preview) or not isinstance(candidate, Preview):
        raise ValueError('只能核对公开版本。')
    options = []
    writing = current.notes != candidate.notes
    habits = dict(candidate.habits, version=current.habits['version']) != current.habits
    if writing and habits:
        options.append(('所选文稿和习惯', candidate))
    if writing:
        options.append(('只采用文稿', Preview(current.habits, candidate.notes)))
    if habits:
        options.append(('只采用习惯', Preview(candidate.habits, current.notes)))
    options.append(('当前定稿', current))
    return tuple(options)


@dataclass(frozen=True)
class SettingReview:
    """The selected side may have been the challenger, the control, A, or B."""
    sample: ConversationSample
    side: str

    @property
    def outcome(self):
        verdict = self.sample.kind
        if verdict in ('current', 'candidate'):
            return 'selected' if verdict == self.side else 'other'
        return verdict

    @property
    def replies(self):
        pair = self.sample.answer, self.sample.alternative
        return pair if self.side == 'current' else pair[::-1]

    @property
    def other(self):
        return self.sample.candidate_setting if self.side == 'current' else self.sample.current_setting


def setting_reviews(samples, selected, *, opponent=''):
    """Group by the complete public setting, independent of provider or the side's position."""
    if not selected:
        return
    for sample in samples:
        if not sample.comparison or not sample.current_setting or not sample.candidate_setting:
            continue
        if selected == sample.current_setting:
            review = SettingReview(sample, 'current')
        elif selected == sample.candidate_setting:
            review = SettingReview(sample, 'candidate')
        else:
            continue
        if not opponent or review.other == opponent:
            yield review


def comparison_id(current, candidate, provider, model):
    """Group reviews by the actual drafts. Don't include prompts from the user or API settings."""
    if not candidate or current == candidate:
        return ''
    source = [_setting_fields(current), _setting_fields(candidate), provider, model, *_public_context()]
    return _stamp(json.dumps(source, sort_keys=True, ensure_ascii=False).encode('utf-8'))


def comparable_turn(left, right):
    """Only comparable user turns from ordinary chat. The answers may of course differ."""
    if not left or len(left) != len(right) or len(left) % 2:
        return False
    for index, (a, b) in enumerate(zip(left, right)):
        role = 'assistant' if index % 2 else 'user'
        for row in (a, b):
            if (row.get('role') != role or row.get('web_search') or row.get('local_reference')
                    or not row.get('content', '').strip()):
                return False
        if role == 'user' and a['content'] != b['content']:
            return False
    return True


def _atomic(path, data):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.yachiyo-', suffix='.tmp', delete=False) as f:
            temporary = f.name
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary:
            Path(temporary).unlink(missing_ok=True)


def _draft_path():
    return local_root() / 'author' / 'public-writing.dat'


def current_writing():
    """Read from disk at review time. The in-memory library may predate an external edit."""
    _author_only()
    raw = KNOWLEDGE.read_bytes()
    current = _stamp(raw)
    released = validate_notes(json.loads(raw.decode('utf-8')).get('public_notes', []))
    return released, current


def checked_base():
    """Compare the live public files with the values that a new trial will really use."""
    from app.ai_baseline import BASELINE
    _author_only()
    raw = KNOWLEDGE.read_bytes()
    source = json.loads(raw)
    live = validated_baseline(json.loads(BASELINE.read_bytes()))
    current = Preview.current()
    if (current.habits != live or source != load_knowledge()
            or current.notes != validate_notes(source.get('public_notes', []))):
        raise StoreError('基础版文件已有变化，请重新打开后核对。')
    return current, _stamp(raw)


def writing_session():
    """Restore explicit checkmarks only for the edition where the editor chose them."""
    released, current = current_writing()
    file = _draft_path()
    if not file.is_file():
        return released, current, None
    try:
        data = json.loads(_dpapi(file.read_bytes()).decode('utf-8'))
        if (not isinstance(data, dict) or set(data) - {'accepted_revision', 'selected'} != {'revision', 'notes'}
                or not isinstance(data['revision'], str)):
            raise ValueError()
        notes = validate_notes(data['notes'])
        if notes == released:
            return notes, current, None
        if data.get('accepted_revision') == current:
            return notes, current, frozenset()
        selected = None
        if data['revision'] != current:
            selected = frozenset()
        elif 'selected' in data:
            if not isinstance(data['selected'], list) or not all(isinstance(k, str) for k in data['selected']):
                raise ValueError()
            selected = frozenset(data['selected'])
        return notes, data['revision'], selected
    except (OSError, ValueError, TypeError) as exc:
        raise StoreError('无法读取本机文稿，已保留原文件。') from exc


def load_writing():
    """Return the full draft and its knowledge revision, independent of the local selection."""
    return writing_session()[:2]


def save_writing(notes, revision, *, expected=None, selected=None, expected_selection=..., reviewed_revision=None):
    _author_only()
    if expected is not None:
        session = writing_session()
        if (session[:2] != (tuple(expected), revision)
                or expected_selection is not ... and session[2] != expected_selection):
            raise StoreError('另一处已修改草稿或选择。请先保留当前编辑内容，再重新打开。')
    notes = validate_notes(notes)
    if reviewed_revision is not None:
        current, live = current_writing()
        if reviewed_revision != live:
            raise StoreError('挑选期间公共资料又有变化，请重新核对。')
        select_writing(current, notes, selected)
        revision = live
    _write_draft(notes, revision, selected=selected)


def _write_draft(notes, revision, accepted_revision=None, selected=None):
    data = {'revision': revision, 'notes': [asdict(n) for n in notes]}
    if accepted_revision:
        data['accepted_revision'] = accepted_revision
    if selected is not None:
        data['selected'] = sorted(selected)
    _atomic(_draft_path(), _dpapi(json.dumps(data, ensure_ascii=False).encode('utf-8'), encrypt=True))


def _edition_bytes(raw, document):
    """Change only the reviewed root values. Keep the source's inline arrays and line endings."""
    text = raw.decode('utf-8')
    newline = '\r\n' if '\r\n' in text else '\n'
    decoder = json.JSONDecoder()
    values = {}
    end = text.index('{') + 1
    while True:
        start = re.compile(r'[\s,]*').match(text, end).end()
        if text[start] == '}':
            break
        name, pos = decoder.raw_decode(text, start)
        pos = re.compile(r'\s*:\s*').match(text, pos).end()
        _, end = decoder.raw_decode(text, pos)
        if name in values:
            raise StoreError('公共资料有重名字段，请先核对原文件。')
        values[name] = (pos, end)
    writing = json.dumps(document['public_notes'], ensure_ascii=False, indent=2).replace('\n', newline + '  ')
    edits = [(*values['version'], str(document['version']))]
    if 'public_notes' in values:
        edits.append((*values['public_notes'], writing))
    else:
        edits.append((end, end, ',' + newline + '  "public_notes": ' + writing))
    for left, right, value in sorted(edits, reverse=True):
        text = text[:left] + value + text[right:]
    if json.loads(text) != document:
        raise StoreError('采用后的文稿与审阅内容不一致，原文件保持不变。')
    return text.encode('utf-8')


def adopt_writing(notes, revision, *, reviewed_revision=None, selected=None):
    """Adopt an exact reviewed draft locally, retaining every other library field."""
    _author_only()
    notes = validate_notes(notes)
    session = writing_session()
    if session[:2] != (notes, revision):
        raise StoreError('保存的候选已变化，请重新审阅后再采用。')
    raw = KNOWLEDGE.read_bytes()
    if _stamp(raw) != (reviewed_revision or revision):
        raise StoreError('公共知识已有变化，未覆盖。请先检查更新后的资料。')
    document = json.loads(raw.decode('utf-8'))
    if (not document.get('entries') or not document.get('sources') or type(document.get('version')) is not int):
        raise StoreError('未能核对现有公共知识，原文件保持不变。')
    current = validate_notes(document.get('public_notes', []))
    if selected is None and _stamp(raw) == revision:
        # An omitted selection may never silently opt a previously unchecked draft back in.
        selected = session[2]
    applied = select_writing(current, notes, selected)
    if applied == current:
        raise StoreError('文稿与当前基础版相同。')
    document['public_notes'] = [asdict(n) for n in applied]
    document['version'] += 1
    updated = _edition_bytes(raw, document)
    # Keep an encrypted recovery copy outside the repository, including the old version.
    checkpoint = local_root() / 'author' / ('knowledge-' + _stamp(raw) + '.dat')
    _atomic(checkpoint, _dpapi(raw, encrypt=True))
    save_checkpoint()
    if writing_session() != session:
        raise StoreError('保存的候选已变化，请重新审阅后再采用。')
    if applied != notes:
        # Prepare the rebase before committing. If publication fails, the old revision still applies.
        _write_draft(notes, revision, _stamp(updated), selected=session[2])
    if KNOWLEDGE.read_bytes() != raw:
        raise StoreError('原文件已变化，请重新核对。')
    _atomic(KNOWLEDGE, updated)
    load_knowledge.cache_clear()
    return document['version']


def read_candidate(candidate):
    _author_only()
    candidate = Path(candidate)
    if candidate.resolve().parent != (local_root() / 'author').resolve() or candidate.is_symlink():
        raise StoreError('请选择当前作者目录里的候选文件。')
    if candidate.stat().st_size > 8192:
        raise StoreError('交流习惯候选内容过长。')
    try:
        proposed = validated_baseline(json.loads(candidate.read_text(encoding='utf-8')))
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError('这份文件不符合交流习惯候选格式。') from exc
    if not baseline()['version'] or proposed['version'] != baseline()['version'] + 1:
        raise StoreError('候选版本已过期或当前版本损坏。')
    return proposed


def adopt_habits(candidate, approved, *, target):
    """Apply only the exact set of ids shown at review time, once."""
    data = read_candidate(candidate)
    if data != approved:
        raise StoreError('审阅期间候选已变化，请重新打开。')
    original = target.read_bytes() if target.exists() else None
    if original is not None and validated_baseline(json.loads(original)) != baseline():
        raise StoreError('基础习惯已有更新，请重新打开客户端。')
    save_checkpoint()
    if (target.read_bytes() if target.exists() else None) != original:
        raise StoreError('基础习惯已有更新，请重新核对。')
    _atomic(target, (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    baseline.cache_clear()
    return data['version']
