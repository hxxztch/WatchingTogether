"""One ordinary chat turn. Read in the worker, commit only when the UI accepts its reply."""
from dataclasses import dataclass, field, replace
import json
import re

from app.ai_baseline import baseline, habit_settings, refined_habits, validated_baseline
from app.ai_plans import revised_plan
from app.ai_experiences import (disowned, event_correction, experience_question, negated_claim,
                                possible_shared_event, prose, reported_event)
from app.ai_habit_context import scoped_clauses, voice_scopes
from app.ai_learning import (adjacent_preference, answer_suggestion, character_praise, current_nickname,
                             eligible, explicit_habits, nickname_changes,
                             feedback_clause, habit_record, other_company, personal_record, praise_only, proposals_for,
                             recall, reported_or_temporary, safe_personal, scope_suggestion, sharing_tastes)
from app.ai_memory import local_memory_request
from app.ai_memory_requests import temporary_scope
from app.ai_memory_store import MemoryStore, Record, StoreConflict, StoreError
from app.ai_personal_context import private_field
from app.ai_social import intimate_name
from app.ai_taste import (PERSONAL_TASTE, asks_instead_of_tells, reconsidered, takes_back_taste, taste_reservation,
                          taste_statement, work_invitation)
from app.ai_turn import active_request, denied_inference, describes_omission, mistaken_listener
from app.ai_voice import (HABIT_LABELS, HABIT_NAMES, LISTEN_FIRST, consecutive_questions, current_habits, describe_turn,
                          for_this_turn, keep_style,
                          scoped_key, separate_turn_habit, session_changes, split_key, temporary_habit, vague_manner)


# The model can nominate a verbatim clause, never author the fact or activate it.
# Only request a suggestion on turns that might carry personal information.
# Keep the speaker next to the stance. A gap here could turn a friend's
# preference or “我记得你最喜欢松饼” into a fact about the listener.
_TASTE_SIGNAL = re.compile(
    r'(?:其实|说起来|平时|通常|对了|不过|还有|但是|另外)?' + PERSONAL_TASTE +
    r'(?:从小|一直以来|一般|通常|尤其|格外|比较|相当|还挺|倒是|反而|终于)?'
    r'(?:喜欢(?!的(?!是|就))|偏(?:好|爱|向于)|不吃|吃不(?:惯|了)|习惯|最(?:看重|怕|在意)|'
    r'经常|时常|常常|常(?!规|识|温)|每次|每回|总是|不能(?:吃|喝|听|看|接受)|更(?:愿意|倾向|在意)|'
    r'受不了|反感|讨厌|不想听|只看|只听|只喝|爱(?!人|心|好者|情))(?=.)')
_CANDIDATE = re.compile(_TASTE_SIGNAL.pattern + r'|希望你|我们|我俩|咱|一起|跟你|和你|你陪我|你刚才|你的回答|'
                        r'这种说法|这个语气|你能不能|以后|下回|太生硬|好官方|不自然')
_SKIP = ('这次', '这回', '暂时', '这一句', '这一次', '一下就好', '仅限', '今天先', '假如', '假装', '要是',
         '如果', '比如', '举例', '朋友说', '我说过', '她说', '他说', '扮演', '原话', '问你', '明天一起', '打算一起')
_HEADER = re.compile(r'<\s*/?\s*yachiyo[_-]?note\b', re.I)
_UNCLOSED = re.compile(r'(?im)^\s*(?:\x60{3}(?:json)?\s*)?(?:\{\s*"(?:kind|quote)"\s*:|yachiyo_note\s*[:{])')
_TAG = re.compile(r'<yachiyo_note>\s*(\{[^\r\n]{1,400}\})\s*</yachiyo_note>\s*$', re.I)
_CLAUSE = re.compile(r'[。！？?!，,；;\n]')
_MEMORY_GUIDE = (
    '只用和眼前这句话有关的记忆，能自然用上就好。“记录日期”是当时记下这句话的日期，原话里的“昨天”相对当时。'
    '对方这次明说的优先，手写称呼和资料优先于自动记录。共同经历来自对方的描述，不表示你看到了画面。'
    '记录里的“我”指对方，“你”指八千代。选过、约好要看、实际看过、看完要分清，别补出没发生的后续。'
    '话题相同也未必是同一件事，别拿你以前的故事补全你俩的回忆。'
)
_KINDS = {'preference': '长期偏好', 'event': '已发生的共同经历', 'habit': '相处反馈'}


def _suggestion_hint(kinds):
    """Only describe the format for books supported by this message."""
    labels = '、'.join(name + ' ' + k for k, name in _KINDS.items() if k in kinds)
    first = next(k for k in _KINDS if k in kinds)
    extra = ''
    if 'habit' in kinds:
        extra = 'habit 另加 key 字段，限' + '、'.join(k + '=' + v for k, v in HABIT_NAMES.items()) + '。'
    return ('\n正文只写对话。末尾另起一行给客户端，限本条对方亲口说的' + labels + '，'
            '只选一条，按对应类别填 <yachiyo_note>{"kind":"' + first + '","quote":"完整原分句"}</yachiyo_note>。'
            + extra + '原样保留否定，不推测，不记计划、问题或转述。没有就写 <yachiyo_note>{}</yachiyo_note>。')


def _nomination_kind(part, evidence):
    """Validate the speaker and the book before asking and again on the exact returned clause."""
    if (vague_manner(part) or describes_omission(part) or character_praise(evidence)
            or re.fullmatch(r'我(?:也|其实)?(?:不太|很|不)?喜欢', part)):
        return ''
    plain = prose(part)
    if possible_shared_event(part):
        return 'event'
    if feedback_clause(part):
        if re.search(r'(?:希望你|你能不能)(?:下次|现在|帮我|给我|和我|跟我|能){0,3}'
                     r'(?:带我去|一起|陪我(?:去|吃|看|听|玩)|查|搜|推荐|播放|放一|选一|点一)', plain):
            return ''
        return 'habit'
    return 'preference' if _TASTE_SIGNAL.match(plain) else ''


def _possible_kinds(text):
    if not (4 <= len(text) <= 160 and not work_invitation(text)
            and not reported_or_temporary(text) and not other_company(text) and not praise_only(text) and not revised_plan(text)
            and not disowned(text) and not taste_reservation(text) and not reported_event(text) and not denied_inference(text)
            and not event_correction(text) and not negated_claim(text)
            and not experience_question(text) and not keep_style(text) and not vague_manner(text)
            and bool(_CANDIDATE.search(text)) and not asks_instead_of_tells(text) and not reconsidered(text)
            and not mistaken_listener(text) and not re.search(r'不是不喜欢|不喜欢(?:你)?(?:这样|这[种个]|那种)?(?:说话方式|说法|语气)', text)
            and not any(s in text for s in _SKIP) and not any(c in text for c in '“「『"？?')
            and not text.rstrip('。！!').endswith(('吗', '么', '嘛', '呢', '吧'))):
        return frozenset()
    return frozenset(_nomination_kind(part, evidence) for _, part, evidence in scoped_clauses(text)) - {''}


def _suggestion(value, message, key, kinds):
    if not isinstance(value, dict):
        return None
    quote = value.get('quote')
    if not isinstance(quote, str) or not 3 <= len(quote) <= 96 or not safe_personal(quote, key):
        return None
    # A substring may strip "我不...", "朋友说...", or the beginning of a condition.
    if quote != message and quote not in [s.strip() for s in _CLAUSE.split(message)]:
        return None
    # A provider can quote the user correctly but put words in the wrong book.
    # Never accept a whole-message suggestion mixing independent clauses.
    clauses = [(scope, part, evidence) for scope, part, evidence in scoped_clauses(message)
               if quote == message or quote in (part, evidence)]
    if len(clauses) != 1:
        return None
    scope, part, evidence = clauses[0]
    kind = value.get('kind')
    if not isinstance(kind, str) or kind not in kinds or kind != _nomination_kind(part, evidence):
        return None
    if kind == 'habit' and set(value) == {'kind', 'quote', 'key'}:
        name = value['key']
        if LISTEN_FIRST.search(part) and name != 'listen':
            return None
        if isinstance(name, str) and name in HABIT_NAMES:
            return habit_record(scoped_key(scope, name), pending=True, origin='model',
                                evidence=message if quote == message else evidence)
    if kind in ('preference', 'event') and set(value) == {'kind', 'quote'}:
        return personal_record(kind, quote, pending=True, origin='model')
    return None


@dataclass
class References:
    """Window-only pointers. Do not keep a second copy of private text or the request."""
    memories: list = field(default_factory=list)
    author_notes: list = field(default_factory=list)
    knowledge: tuple = ()
    edition: tuple = ()
    similar_edition: list = field(default_factory=list)
    habits: tuple = ()
    habit_steps: tuple = ()
    # Local comparison only. This is the predefined style hint, never a user's feedback.
    manner: str = ''
    one_sentence: bool = False
    more_room: bool = False
    outlook: str = ''
    hand_lines: int = 0
    skipped_private: tuple = ()
    address_info: str = ''
    earlier: bool = False
    earlier_turns: list = field(default_factory=list)  # 1-based position and whether both voices are included.
    earlier_search: bool = False
    omit: str = ''
    feedback_version: str = ''
    taste_version: str = ''

    def omission_note(self):
        if self.omit == 'taste':
            return '本轮未参考旧对话、手写记忆和个人喜好。保留设定的称呼与交流习惯，未新增成长记录。'
        if self.omit == 'fresh':
            return '本轮跳过旧对话、私人设定和个人记录，未新增成长记录。'
        if self.omit == 'base':
            return '仅本条用基础版。本次问答不会带入后续对话，也不会写入成长记录。'
        return ''

    def habit_lines(self):
        return self.habit_steps or self.habits or ('无附加习惯',)

    def edition_labels(self):
        return tuple(name + ('（近义说法）' if name in self.similar_edition else '') for name in self.edition)


class GrowthTurn:
    def __init__(self, message, prefs, *, store=None, check_habits=None, base_once=False, previous_adjacent=True,
                 previous_feedback='', previous_taste=''):
        preview = prefs.get('_preview')
        self.preview = preview
        self.base_once = bool(preview and base_once)
        self.previous_adjacent = previous_adjacent
        self.previous_feedback = previous_feedback if previous_adjacent and not preview else ''
        self.previous_taste = previous_taste if previous_adjacent and not preview else ''
        self.base = preview.habits if preview else baseline()
        if check_habits is not None:
            if preview or store is None:
                raise ValueError('试查习惯只能使用独立的本机记录。')
            self.base = validated_baseline(check_habits)
        self.omit = 'local' if local_memory_request(message) else temporary_scope(message)
        self.mode = 'off' if preview or self.omit in ('local', 'fresh') else prefs.get('learning_mode', 'off')
        self.records, self.proposals = [], []
        self.applied = {}
        self.scopes = ()
        self.one_sentence = False
        self.more_room = False
        self.references = References()
        self.trial_input = b''
        self.recording_check = False
        self.store = None
        self.snapshot = None
        self.conflicted = False
        self.warning = ''
        self._kinds = frozenset()
        self.message = active_request(message).strip()
        self.key = prefs.get('api_key', '').strip()
        if self.mode not in ('auto', 'review'):
            return
        try:
            self.store = store or MemoryStore()
            self.snapshot = self.store.snapshot()
            self.records = list(self.snapshot.rows)
        except StoreError:
            self.warning = '成长记录暂时无法读取，本轮未使用或保存。'
            self.store = None
            return
        if self.omit or not eligible(message, self.key):
            return
        self.proposals = proposals_for(message, self.key, records=self.records)
        if any(p.key == 'name' for p in self.proposals):
            manual = private_field('user_name', prefs.get('user_name', '')[:80], key=self.key)
            self.proposals = nickname_changes(self.proposals, self.records, manual, prefs.get('_name_revision'), self.key)
        # A request to reset means the author's released defaults, not "everything off".
        reset = {p.key for p in self.proposals if p.origin == 'reset'}
        if reset:
            self.proposals = [p for p in self.proposals if p.origin != 'reset']
            other = {p.key for p in self.proposals}
            for row in self.records:
                if (row.kind == 'habit' and row.state == 'active' and row.origin != 'reset'
                        and row.key in HABIT_LABELS and row.key not in other
                        and (row.key in reset or split_key(row.key)[1] in reset)):
                    self.proposals.append(habit_record(row.key, row.key in self.base['habits'], origin='reset'))
        if self.mode == 'review':
            self.proposals = [replace(p, state='pending') for p in self.proposals]
        if not reset and not self.proposals:
            self._kinds = _possible_kinds(self.message)

    @property
    def ask(self):
        return bool(self._kinds)

    def skip_nomination(self):
        self._kinds = frozenset()

    def voice(self, history, question, previous=(), *, subject=None, story_context=None, scene=None, taste=None,
              session=None, editing_name=False, gaps=()):
        # Replaying old feedback after the owner has rejected it would undo a review.
        if editing_name:
            # Resolve a provisional “shorter” after seeing the preceding reply.
            self.proposals = [p for p in self.proposals if not (p.kind == 'habit' and p.key == 'brief')]
        if self.store is None:
            window = history if session is None else session
            if not self.previous_adjacent:
                gaps = {*gaps, len(window) // 2}
            changes = session_changes(window, gaps=gaps)
        else:
            changes = {} if editing_name else explicit_habits(question)
        _, current = separate_turn_habit(question)
        once = temporary_habit(current)
        if once:
            changes[once[0]] = once[1]
        # The user can ask for a rephrase in a different style. Resolve the
        # topic from the original question and the change from this turn only.
        self.scopes = (taste.scope,) if taste else voice_scopes(
            subject or question, previous, story_context=story_context, scene=scene)
        self.applied = habit_settings(self.records, base=self.base, scopes=self.scopes, changes=changes)
        # A named song can remain the subject over several follow-ups. Use
        # the same bounded user context as public knowledge, not the shorter
        # window used to match personal memories and ordinary speech habits.
        earlier = previous if story_context is None else story_context.splitlines()[-10:]
        active = for_this_turn(self.applied, current, subject=subject, previous=earlier)
        if 'no_questions' not in self.applied and consecutive_questions(history, current):
            active.add('no_questions')
        return active

    def explain_habits(self, subject, previous, *, expand, opinion):
        """Compare only preset labels on this topic. Never replay a turn or load a second profile."""
        def labels(rows):
            applied = habit_settings(rows, base=self.base, scopes=self.scopes)
            enabled = {name for name, (_, active) in applied.items() if active}
            active = current_habits(enabled, subject, previous, scopes=self.scopes)
            if not opinion:
                active.discard('own_opinion')
            return describe_turn(applied, active, refined_habits(rows, base=self.base), expand=expand)[1]

        defaults = labels(())
        personal = labels(self.records) if self.records else defaults
        actual = self.references.habits
        # A turn can temporarily suspend a saved preference without deleting it.
        # Keep the intermediate step even when the two ends happen to coincide.
        steps = []
        if personal != defaults or actual != personal:
            steps.append(('基础版', defaults))
        if actual != personal:
            if personal != defaults:
                steps.append(('个人调整后', personal))
            steps.append(('本轮按对话调整', actual))
        elif personal != defaults:
            steps.append(('本轮含个人调整', actual))
        else:
            steps.append(('本轮沿用基础版', actual))
        self.references.habit_steps = tuple(
            title + '　' + ('、'.join(items) or '无附加习惯') for title, items in steps)

    def _previous_user(self, history):
        if not self.previous_adjacent or self.omit or self.store is None or len(history) < 3:
            return
        previous, answer, current = history[-3:]
        if (previous.get('role') != 'user' or answer.get('role') != 'assistant' or not answer.get('content')
                or current.get('role') != 'user' or current.get('content', '').strip() != self.message
                or answer.get('web_search') or answer.get('local_reference')):
            return
        return previous.get('content')

    def clarify_habit(self, history):
        """Bind a follow-up to the sole saved feedback from the last delivered reply."""
        if not self.previous_feedback or self.proposals:
            return False
        previous = self._previous_user(history)
        if not previous:
            return False
        source = next((r for r in self.records if r.version == self.previous_feedback), None)
        item = scope_suggestion(source, self.message, self.key)
        if not item:
            return False
        prior = proposals_for(previous, self.key, records=self.records)
        if (len(prior) != 1 or prior[0].kind != 'habit' or prior[0].key != source.key
                or prior[0].enabled != source.enabled or prior[0].evidence != source.evidence):
            return False
        self.proposals.append(item)
        self.skip_nomination()
        return True

    def reconsider_taste(self, history):
        """Pause one new taste for review. An ambiguous follow-up never inverts a preference."""
        if not self.previous_taste or self.proposals or not eligible(self.message, self.key):
            return
        previous = self._previous_user(history)
        if not takes_back_taste(self.message, previous):
            return
        source = next((r for r in self.records if r.version == self.previous_taste), None)
        if (not self._fresh_taste(source, previous)
                or any(r != source and r.subject == source.subject for r in self.records)):
            return
        # Both user lines preserve the distinction between a title and a food
        # with the same name. No assistant words enter the review or the store.
        pair = source.text + '\n' + self.message
        if safe_personal(pair, self.key, limit=180):
            self.proposals.append(Record('preference', source.key, pair, enabled=False, state='pending',
                                         origin='dispute', targets=source.version))
            self.skip_nomination()

    @staticmethod
    def _fresh_taste(row, message):
        return (row and row.kind == 'preference' and row.key.startswith('taste/') and row.enabled
                and row.state == 'active' and row.origin == 'chat' and row.count == 1
                and not (row.evidence or row.targets or row.reference or row.family)
                and row.text == taste_statement(message))

    def link_previous_turn(self, history, *, taste=None):
        previous = self._previous_user(history)
        if not previous:
            return
        if not self.proposals and keep_style(self.message) and eligible(self.message, self.key):
            once = temporary_habit(previous)
            if once and eligible(previous, self.key):
                self.proposals.append(habit_record(*once, pending=True, origin='approval', evidence=self.message))
        elif not self.proposals and taste:
            suggestion = answer_suggestion(taste, self.message, previous, self.records, self.key)
            if suggestion:
                self.proposals.append(suggestion)
                self.skip_nomination()
        elif len(self.proposals) == 1:
            self.proposals[0] = adjacent_preference(self.proposals[0], self.message, previous,
                                                    history[-2]['content'], self.records, self.key)

    def address(self, manual, revision):
        if intimate_name(manual):
            return ''
        if not manual or self.store is None:
            return manual
        if any(p.key == 'name' for p in self.proposals):
            self.references.address_info = '本轮按当前消息里的称呼要求回应。'
            return ''
        value, row = current_nickname(self.records, manual, revision, self.key)
        if row:
            self.references.address_info = ('本轮使用成长记录里的新称呼。' if value else '已按要求停用手写称呼。')
        return value

    def memories(self, message, previous, topics, *, named=False, knowledge_terms=()):
        if self.omit or self.store is None:
            return []
        excluded = {p.subject for p in self.proposals}
        targets = {t for p in self.proposals for t in p.targets.split()}
        excluded.update(r.subject for r in self.records if r.version in targets)
        if named:
            excluded.add('name')
        rows = self.records
        # A new report of what happened shouldn't invite an older version of
        # the event into the same reply. Retain a separately saved nickname.
        event_statement = (any(p.kind == 'event' for p in self.proposals) and not asks_instead_of_tells(message)
                           and not re.search(r'[？?]', prose(message)))
        if event_statement or sharing_tastes(message, self.proposals):
            rows = [r for r in rows if r.key == 'name']
        return recall(rows, message, previous=previous, topics=topics, knowledge_terms=knowledge_terms,
                      exclude=excluded, key=self.key, selected=self.references.memories)

    def guide(self, remembered):
        if not remembered:
            return ''
        if any('约好活动的日期' in row for row in remembered):
            return ('\n' + _MEMORY_GUIDE + '说到约好的那天，用“约好活动的日期”里相对今天的说法。'
                    '记录里的“明天”可能已经是今天了。别报存档日期，也别把过了日子当成已经赴约。')
        return '\n' + _MEMORY_GUIDE

    def format_hint(self):
        return _suggestion_hint(self._kinds) if self.ask else ''

    def receive(self, content):
        """Strip the private protocol, including incomplete tags. Fail closed on invalid JSON."""
        marker = _HEADER.search(content)
        if self.ask and not marker:
            marker = _UNCLOSED.search(content)
        if not marker:
            return content
        spoken = content[:marker.start()].rstrip()
        if spoken.endswith(chr(96) * 3):
            spoken = spoken[:-3].rstrip()
        match = _TAG.fullmatch(content[marker.start():])
        if self.ask and spoken and match:
            try:
                proposal = _suggestion(json.loads(match.group(1)), self.message, self.key, self._kinds)
                if proposal:
                    self.proposals.append(proposal)
            except (ValueError, TypeError, RecursionError):
                pass
        if not spoken:
            raise ValueError('这次没有收到可显示的对话，请再试一次。')
        return spoken

    def commit(self, *, require_all=False):
        """Called once for a successful, uncancelled result on the active window."""
        store, self.store = self.store, None
        if store is not None and self.proposals:
            try:
                skipped = [] if not require_all else None
                saved = store.add(self.proposals, snapshot=self.snapshot, skipped=skipped)
                if (len(self.proposals) == len(saved) == 1 and saved[0].kind == 'habit'
                        and saved[0].origin in ('feedback', 'approval') and saved[0].evidence):
                    self.references.feedback_version = saved[0].version
                if (len(self.proposals) == len(saved) == 1 and self._fresh_taste(saved[0], self.message)
                        and self.proposals[0].uid == saved[0].uid
                        and not any(r.subject == saved[0].subject for r in self.records)):
                    self.references.taste_version = saved[0].version
                if skipped:
                    self.conflicted = True
                    self.warning = f'相关记录已变更，跳过 {len(skipped)} 条旧建议。'
                return saved
            except StoreConflict as exc:
                self.conflicted = True
                self.warning = str(exc)
            except StoreError:
                self.warning = '本次成长记录未能保存，原记录仍保留。'
        return []
