"""Local checks for the same trial turn the editor can send. Never call a provider here."""
from dataclasses import dataclass
import re

from app.ai_actions import parse_action
from app.ai_assistant import messages_for, recall_references
from app.ai_conversation import RECENT_MESSAGES
from app.ai_dialogue_examples import local_quote_reply
from app.ai_edition import NoteTrial, Preview, validate_notes
from app.ai_growth import GrowthTurn
from app.ai_knowledge import missing_story_subject
from app.ai_learning import personal_record, proposals_for, retention_issue, safe_to_keep, scope_suggestion
from app.ai_memory import requested_note
from app.ai_memory_requests import memory_request
from app.ai_memory_store import NotebookSnapshot, StoreError, move_habit, usable_records
from app.ai_persona import rephrase_only, restatement_request
from app.ai_reply import continue_reply, finish_reply, reply_interruption
from app.ai_search import search_query, sensitive_text
from app.ai_tuning import review_evidence
from app.ai_voice import habit_label


@dataclass(frozen=True)
class TrialRoute:
    kind: str
    value: str = ''


def trial_route(question, history, pending, key):
    """Resolve local actions before any attempt to read a selected note or prepare a prompt."""
    if pending and continue_reply(question):
        return TrialRoute('continue')
    if pending and finish_reply(question):
        return TrialRoute('finish')
    if pending and reply_interruption(question) == 'stop':
        return TrialRoute('stop')
    if (memory_request(question) or parse_action(question) or requested_note(question) is not None
            or sensitive_text(question, key)):
        return TrialRoute('blocked')
    query = search_query(question)
    if query is not None:
        return TrialRoute('search', query)
    excerpt = local_quote_reply(question, history, public_only=True)
    if excerpt is not None:
        return TrialRoute('local', excerpt)
    return TrialRoute('chat')


_FIELDS = {'title': ('情境标题', 48), 'question': ('追问', 600),
           'user': ('我的话', 600), 'assistant': ('八千代的回复', 1200)}


class TrialInputError(ValueError):
    """Let the author go back to a particular field without quoting the offending text."""
    def __init__(self, field, reason, index=None):
        self.field, self.index = field, index
        where = '' if index is None else f'前文第 {index + 1} 轮的'
        super().__init__(f'{where}「{_FIELDS[field][0]}」{reason}')


def check_trial_text(text, key, field, index=None):
    limit = _FIELDS[field][1]
    issue = retention_issue(text, key, limit=limit)
    if issue:
        reason = {
            'empty': '还没填写。',
            'length': f'最多 {limit} 字，请缩短一点。',
            'private': '可能含有私人信息、链接或房间资料，请移除后再试。',
            'instruction': '可能含有改写身份、规则或执行指令的内容，请改用普通对话。',
            'opt_out': '含有可能表示保密、不想保存或要求遗忘的说法。这段话不会保存。',
        }[issue]
        raise TrialInputError(field, reason, index)


def shared_turns(history, key):
    """Freeze complete ordinary pairs, leaving space for the next user message."""
    if not history or len(history) % 2 or len(history) >= RECENT_MESSAGES:
        raise ValueError('请提供一到 %d 轮完整的普通对话。' % ((RECENT_MESSAGES - 1) // 2))
    pairs = []
    for i in range(0, len(history), 2):
        user, reply = history[i:i + 2]
        for item, role in ((user, 'user'), (reply, 'assistant')):
            if not isinstance(item, dict) or set(item) != {'role', 'content'} or item['role'] != role:
                raise ValueError('只能共用普通试聊的问答，不能带入联网查询或原句核对。')
            check_trial_text(item['content'], key, role, i // 2)
        if trial_route(user['content'], history[:i], False, key).kind != 'chat':
            raise TrialInputError('user', '只能用普通聊天，请去掉本机操作、记忆指令、联网查询或原句核对。', i // 2)
        pairs.append((user['content'], reply['content']))
    return tuple(pairs)


def shared_history(pairs):
    """Give each version its own writable history. No references, review or request metadata."""
    return [dict(role=role, content=text) for question, answer in pairs
            for role, text in (('user', question), ('assistant', answer))]


@dataclass(frozen=True)
class _Snapshot:
    """Read-only and truthy even when there are no records. Never open another store."""
    rows: tuple

    def snapshot(self):
        return NotebookSnapshot(self.rows)


@dataclass(frozen=True)
class MemoryCheck:
    summary: str
    matches: tuple = ()
    checked: bool = False


def inspect_memory(records, question, previous=''):
    """Inspect the present, approved notebook using at most two user questions."""
    return _memory_check(records, question, previous, notes=None)


def compare_memory_example(current, candidate, kind, example, question, previous=''):
    """Vary only the public writing. Both sides use one fictional, explicitly supplied row."""
    record = personal_record(kind, example)
    return tuple(_memory_check((record,), question, previous, notes=validate_notes(notes))
                 for notes in (current, candidate))


def _check_questions(question, previous):
    history = []
    if not question.strip():
        return [], '先填入想核对的问题。'
    for text in (previous.strip(), question.strip()):
        if not text:
            continue
        route = trial_route(text, history, False, '')
        if route.kind != 'chat':
            reason = {'blocked': '涉及本机操作、记忆指令或敏感内容', 'search': '属于联网查询',
                      'local': '属于原句核对'}[route.kind]
            return [], ('上一句' if not history and previous.strip() else '这句') + reason + '，已跳过试查。'
        history.append({'role': 'user', 'content': text})
    return history, ''


def _memory_check(records, question, previous, *, notes):
    history, reason = _check_questions(question, previous)
    if reason:
        return MemoryCheck(reason)
    snapshot = _Snapshot(tuple(usable_records(records)))
    refs = recall_references(history, snapshot, notes=notes)
    labels = ['公共资料　' + ('、'.join(refs.knowledge) or '基础设定')]
    if refs.omit:
        labels.insert(0, refs.omission_note())
    if refs.edition:
        labels.append('补充文稿　' + '、'.join(refs.edition_labels()))
    if refs.outlook:
        labels.append('日常反应　' + refs.outlook)
    if refs.habit_steps or refs.habits:
        labels.extend(refs.habit_lines())
    return MemoryCheck('\n'.join(labels), tuple(refs.memories), checked=True)


@dataclass(frozen=True)
class HabitUse:
    labels: tuple
    hint: str
    one_sentence: bool
    more_room: bool = False

    def same_reminder(self, other):
        # Two different scopes can result in the exact same speaking instructions.
        return ((self.hint, self.one_sentence, self.more_room) ==
                (other.hint, other.one_sentence, other.more_room))


@dataclass(frozen=True)
class FeedbackCheck:
    applied: tuple
    pending: tuple
    before: tuple
    after: tuple
    moved: str = ''


def compare_habit_example(current, candidate, feedback, question, previous='', *, clarification=''):
    """Apply one fictional adjustment to both editions. Never read or modify either notebook."""
    message = feedback.strip()
    if not safe_to_keep(message) or trial_route(message, [], False, '').kind != 'chat':
        raise ValueError('请填写 240 字以内的日常交流反馈，去掉私人信息、指令或查询。')
    history, reason = _check_questions(question, previous)
    if reason:
        raise ValueError(reason)
    if not all(safe_to_keep(row['content'], limit=600) for row in history):
        raise ValueError('上句和问题各限 600 字，请去掉私人信息、指令和链接。')
    original = proposals_for(message)
    items = [r for r in original if r.kind == 'habit' and r.origin != 'reset']
    active = tuple(r for r in items if r.state == 'active')
    waiting = tuple(habit_label(r.key, r.enabled) for r in items if r.state == 'pending')
    if not items:
        raise ValueError('没找到可以长期调整的交流习惯。请明确说出希望八千代平时怎样聊。')

    def inspect(profile, rows):
        refs = recall_references(history, _Snapshot(rows), habits=profile)
        return HabitUse(refs.habits, refs.manner, refs.one_sentence, refs.more_room)

    profiles = current, candidate
    applied = tuple(habit_label(r.key, r.enabled) for r in active)
    extra = clarification.strip()
    if extra:
        if len(original) != 1:
            raise ValueError('补充场合时，请在反馈中只写一条习惯。')
        suggestion = scope_suggestion(items[0], extra)
        if not suggestion or trial_route(extra, [], False, '').kind != 'chat' or proposals_for(extra):
            raise ValueError('请补充一个不同的场合，例如“刚才那条只限聊歌时”。')
        moved = move_habit(items, suggestion)
        return FeedbackCheck(applied, waiting, tuple(inspect(p, active) for p in profiles),
                             tuple(inspect(p, moved) for p in profiles), habit_label(suggestion.key, suggestion.enabled))
    before = tuple(inspect(p, ()) for p in profiles)
    after = tuple(inspect(p, active) for p in profiles) if active else before
    return FeedbackCheck(applied, waiting, before, after)


_LOCAL = {
    'continue': '继续显示现有回复，不请求模型。',
    'finish': '显示全部下文，不请求模型。',
    'stop': '停止显示下文，不请求模型。',
    'blocked': '涉及本机操作、私人记忆或敏感内容，试聊不会发送。',
    'search': '这条走联网查询。只会使用查询和公开的搜索提示，不带候选、笔记或聊天记录。',
    'local': '这条走本地原句核对，普通客户端不含开发版原句库。',
    'disabled': '尚未允许单条试用，未读取或匹配这条笔记。',
}


def _reference_fields(refs):
    return {'补充文稿': '、'.join(refs.edition_labels()) or '无',
            '交流习惯': '、'.join(refs.habits) or '无',
            '相关资料': '、'.join(refs.knowledge) or '沿用基础设定',
            '日常反应': refs.outlook}


def _summary(preview, refs):
    """Only titles and application labels may leave the local comparison."""
    lines = [refs.omission_note()] if refs.omit else []
    if isinstance(preview, NoteTrial):
        lines.append('单条笔记　' + ('会附上正文' if refs.author_notes else '本轮未匹配'))
    lines.extend(k + '　' + v for k, v in _reference_fields(refs).items() if v)
    if refs.earlier_turns:
        lines.append('另外回看的片段\n' + '\n'.join(f'第 {n} 轮　' + ('双方的对话' if both else '你说的话')
                                            for n, both in refs.earlier_turns))
    elif refs.earlier:
        lines.append('会回看本窗口中较早的问答。')
    if refs.earlier_search:
        lines.append('会回看本窗口中指定的查询简答，不会重新联网。')
    return '\n\n'.join(lines)


def _compose(preview, history, question, transport):
    prefs = preview.preferences(transport)
    turn = GrowthTurn(question, prefs)
    messages = messages_for(history + [{'role': 'user', 'content': question}], dict(prefs, _growth=turn))
    return messages, turn.references


def compare_contexts(left, right):
    """Same released version, same last line. Align labels and keep differences visible first."""
    if left.question != right.question:
        raise ValueError('请选择最后一句相同的两段对话。')
    preview = Preview.current()
    transport = dict(provider='custom', model='', api_key='', endpoint='')
    sides = []
    for case in (left, right):
        case.validate()
        _, refs = _compose(preview, shared_history(case.pairs), case.question, transport)
        sides.append(_reference_fields(refs))
    a, b = sides
    fields = [k for k in a if a[k] or b[k]]
    fields.sort(key=lambda k: a[k] == b[k])
    changed = [k for k in fields if a[k] != b[k]]
    reports = tuple('\n\n'.join(k + '　' + (side[k] or '无额外提示') for k in fields) for side in sides)
    return changed, reports


@dataclass(frozen=True)
class Opening:
    """The only part of a review needed here. No answer, comment or earlier dialogue."""
    question: str
    uid: str = ''
    focus: str = ''
    rating: str = ''
    turn: int = 0
    # For a selected saved scenario or an in-memory example. Never from a review.
    scenario_id: str = ''

    @classmethod
    def from_sample(cls, sample):
        return cls(sample.question.strip(), sample.uid, sample.focus, sample.kind, sample.turn)


@dataclass(frozen=True)
class HabitReviewGroup:
    """A volatile selection, with neither the review text nor the earlier answers."""
    key: str
    members: tuple

    @classmethod
    def from_samples(cls, key, rows):
        directions = review_evidence(rows).get(key, {})
        if not rows or any(row.uid not in directions for row in rows):
            raise StoreError('请在同一项交流习惯下选择评价。')
        return cls(key, tuple((row.uid, row.revision()) for row in rows))

    def openings(self, library):
        rows = library.saved_samples([uid for uid, _ in self.members])
        if tuple((row.uid, row.revision()) for row in rows) != self.members:
            raise StoreError('这组评价已有改动，请回到对话评价重新选择。')
        turns = {}
        for row in rows:
            question = row.question.strip()
            # If any occurrence needed earlier turns, ask the author to check that context.
            turns[question] = max(turns.get(question, 0), row.turn)
        return tuple(Opening(question, turn=turn) for question, turn in turns.items())


@dataclass(frozen=True)
class OpeningCheck:
    state: str
    detail: str
    reports: tuple = ()
    changes: tuple = ()
    # Case-folded public titles on either side, counted once per question.
    titles: tuple = ()


_ONLY_FOLLOWUP = re.compile(
    r'(?:那|所以|然后)?(?:后来|再后来|接下来|然后|为什么|为啥|怎么说|怎么会|结果|你呢|她呢|他呢|那首歌|'
    r'继续|接着说|再说一遍|这个|那个|还有|还有吗|哪一句|哪一首|展开说说)[呢吗啊呀哦嘛吧…！!。？? ]*')


def needs_trial_context(question):
    return bool(rephrase_only(question) or restatement_request(question)
                or _ONLY_FOLLOWUP.fullmatch(question) or missing_story_subject(question))


def inspect_opening(current, candidate, item, *, common=()):
    """Check one independent turn, optionally after manually supplied exchanges."""
    if type(current) is not Preview or type(candidate) is not Preview:
        raise ValueError('批量预览只能比较两份基础版，不能带入私有笔记。')
    question = item.question.strip()
    if not safe_to_keep(question, limit=600):
        return OpeningCheck('skipped', '请使用 600 字以内的普通问题，去掉敏感信息、指令和链接。')
    history = shared_history(common)
    if common:
        shared_turns(history, '')
    route = trial_route(question, history, False, '')
    if route.kind != 'chat':
        return OpeningCheck('skipped', _LOCAL[route.kind])
    if item.focus == 'memory':
        return OpeningCheck('context', '新用户没有这段记忆。可从“对话评价”选这条记录，点“核对记忆”。')
    if not common and (item.turn > 1 or needs_trial_context(question)):
        return OpeningCheck('context', '这句可能需要前文。可手填“共同前文”、另存情境，或改成完整的开场白。')

    # Use the exact trial message builder. A blank transport avoids even reading a saved key.
    transport = dict(provider='custom', model='', api_key='', endpoint='')
    left, before = _compose(current, history, question, transport)
    right, after = _compose(candidate, history, question, transport)
    reports = _summary(current, before), _summary(candidate, after)
    titles = tuple(dict.fromkeys(name.casefold() for name in before.edition + after.edition))
    if left == right:
        return OpeningCheck('equal', '两版发给模型的消息相同。', reports, titles=titles)
    # Isolate each edit, including a body change that preserves the visible title.
    writing = current.notes != candidate.notes
    habits = current.habits != candidate.habits
    if writing and habits:
        writing = _compose(Preview(current.habits, candidate.notes), history, question, transport)[0] != left
        habits = _compose(Preview(candidate.habits, current.notes), history, question, transport)[0] != left
    changes = tuple(name for name, used in (('文稿', writing), ('习惯', habits)) if used)
    detail = ('只改文稿或只调习惯，都会改变这句的输入。' if len(changes) == 2 else
              '单独调整%s会改变这句的输入。' % changes[0] if changes else '这两项合用时，输入有变化。')
    return OpeningCheck('changed', detail, reports, changes, titles)


def inspect_trial(sides, question, transport):
    """Compare outgoing messages in memory, also controlling for different chat histories.

    Each side is (preview or None if not permitted, visible history, has pending speech).
    Return only the result and readable reference labels. No raw prompts or history escape.
    """
    reports, messages = [], []
    for preview, history, pending in sides:
        route = (trial_route(question, history, pending, transport['api_key'])
                 if preview is not None else TrialRoute('disabled'))
        if route.kind != 'chat':
            reports.append(_LOCAL[route.kind])
            continue
        built, refs = _compose(preview, history, question, transport)
        messages.append(built)
        summary = _summary(preview, refs)
        if len(sides) == 1 and history and not refs.omit:
            # The two prefaces and this user message are not recent dialogue.
            count = len(built[2:-1])
            summary = f'最近对话　{count} 条消息\n\n' + summary
        reports.append(summary)
    if len(messages) != 2:
        return '以下是各自的处理方式。', reports
    if messages[0] == messages[1]:
        return '本轮发给模型的消息完全相同。即使回答不同，也不能归因于这次改动。', reports
    left, right = sides
    if left[1] == right[1]:
        return '两边前文相同，本轮选择的设定会改变发给模型的消息。', reports
    # Test both histories. A follow-up can refer to different topics on the two sides.
    for index, side in enumerate(sides):
        alternate, _ = _compose(sides[1 - index][0], side[1], question, transport)
        if alternate != messages[index]:
            return '前文和设定都有影响。可以重新试聊，用同一句开场单独看设定的差别。', reports
    return '两边前文不同。用相同前文核对后，切换版本不会改变这轮发给模型的消息。', reports
