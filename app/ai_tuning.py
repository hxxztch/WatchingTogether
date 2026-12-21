"""Author-only trial edits. A comment can suggest a control but never supply the prompt."""
from dataclasses import dataclass
import re

from app.ai_actions import parse_action
from app.ai_baseline import validated_baseline
from app.ai_experiences import clauses, disowned
from app.ai_habit_context import scoped_clauses
from app.ai_learning import addressed_praise, eligible, positive_habits, proposals_for, safe_to_keep
from app.ai_memory import requested_note
from app.ai_persona import rephrase_only, reply_correction, restatement_request
from app.ai_turn import (active_request, before_example, correction_subject, indirect_or_temporary, masked_wording,
                         mistaken_listener, without_titles)
from app.ai_voice import (HABIT_LABELS, HABIT_NAMES, QUESTION_BURST, review_style_only, scoped_key, setting_changes,
                          split_key, voice_hint)


MODES = {'inherit': '沿用通用设置', 'off': '不提醒', 'on': '提醒', 'refined': '加强提醒'}
TUNABLE_FOCUS = frozenset({'general', 'voice', 'interaction'})


@dataclass(frozen=True)
class ReviewTurn:
    """Window-only index. Neither the position nor the next message goes into a sample."""
    number: int
    question: str
    answer: str
    feedback: str = ''


def latest_pair(history):
    if len(history) < 2:
        return None
    question, answer = history[-2:]
    for row, role in ((question, 'user'), (answer, 'assistant')):
        if (not isinstance(row, dict) or set(row) != {'role', 'content'} or row['role'] != role
                or not isinstance(row['content'], str) or not row['content'].strip()):
            return None
    pair = question['content'], answer['content']
    if not all(safe_to_keep(text, limit=len(text)) for text in pair):
        return None
    return pair


def reviewable_pairs(history):
    """Only completed, ordinary turns in this chat, with the original turn numbers."""
    end = len(history) - len(history) % 2
    for index in range(end, 0, -2):
        pair = latest_pair(history[index - 2:index])
        if pair:
            yield index // 2, pair


def retry_span(history, number, *, gaps=()):
    """Return only visible turn numbers, never capture chat text in a menu callback."""
    if type(number) is not int or not 1 <= number <= len(history) // 2:
        return None

    def turn(n):
        pair = latest_pair(history[n * 2 - 2:n * 2])
        if not pair:
            return None
        question = pair[0]
        if (not eligible(question) or active_request(question) != question
                or requested_note(question) is not None or parse_action(question) is not None):
            return None
        return question

    def retry(text, n):
        if not text or len(text) > 240 or disowned(text) or indirect_or_temporary(text):
            return False
        if restatement_request(text):
            return True
        previous = latest_pair(history[n * 2 - 4:n * 2 - 2]) if n > 1 and n - 1 not in gaps else None
        if not reply_correction(text, previous=previous):
            return False
        if rephrase_only(text) or (mistaken_listener(text) and not correction_subject(text)):
            return True
        # Review-only matching. Keep personal recall and topic selection unchanged.
        return review_style_only(text)

    first = last = number
    question = turn(first)
    if not question:
        return None
    if retry(question, first):
        # From a corrected answer, walk back to the actual question. A gap
        # or a correction with a new subject must never stand in for it.
        while first > 1 and first - 1 not in gaps and retry(question, first):
            first -= 1
            question = turn(first)
    else:
        # From the original, offer the last of the immediately adjacent retries.
        while last < len(history) // 2 and last not in gaps and retry(turn(last + 1), last + 1):
            last += 1
    if first == last or not question or reply_correction(question) or restatement_request(question):
        return None
    return first, last


def provider_reviews(rows, selection):
    """Compare only explicit provider labels within the same kind of interaction."""
    if selection == 'all':
        return rows
    if selection != 'cross':
        return [s for s in rows if s.provider == selection]
    groups = {}
    for sample in rows:
        if sample.provider:
            groups.setdefault(sample.same_question_key, []).append(sample)
    return [s for group in groups.values() if len({r.provider for r in group}) > 1 for s in group]


def _subsequent_feedback(text, previous=()):
    """Only offer the user's correction or approval, never their unrelated tastes or events."""
    if (len(text) > 240 or not eligible(text) or active_request(text) != text
            or disowned(text) or indirect_or_temporary(before_example(text))):
        return ''
    items = proposals_for(text)
    evidence = [r.evidence for r in items if r.kind == 'habit' and r.evidence and r.origin != 'reset']
    if not evidence and not items and reply_correction(text, previous=previous):
        # A correction can be personal without being a lasting style request.
        plain = masked_wording(text)
        if any(c in plain for c in '“”「」『』"‘’'):
            return ''
        if plain == text and rephrase_only(text):
            return text
        parts = [s for s, _ in clauses(plain) if s]
        evidence = [s for s in parts if '…' not in s and reply_correction(s)]
        if evidence and plain == text and len(evidence) == len(parts):
            return text
    comment = '，'.join(sorted(dict.fromkeys(evidence),
                            key=lambda phrase: text.index(phrase) if phrase in text else len(text)))
    return comment if safe_to_keep(comment) else ''


def review_turns(history, *, number=None, gaps=()):
    """Newest first. Local references, searches and gaps break feedback adjacency."""
    if number is not None:
        if type(number) is not int or not 1 <= number <= len(history) // 2:
            return []
        # A right-click only needs the selected pair and the immediately following pair.
        end = number * 2
        pair = latest_pair(history[end - 2:end])
        if not pair:
            return []
        following = None if number in gaps else latest_pair(history[end:end + 2])
        return [ReviewTurn(number, *pair, _subsequent_feedback(following[0], pair) if following else '')]
    result = []
    for number, (question, answer) in reviewable_pairs(history):
        feedback = ''
        if result and number not in gaps and result[-1].number == number + 1:
            feedback = _subsequent_feedback(result[-1].question, (question, answer))
        result.append(ReviewTurn(number, question, answer, feedback))
    return result


def habit_states(profile):
    stronger = set(profile.get('refined', []))
    choices = {key: 'refined' if key in stronger else 'on' for key in profile['habits']}
    choices.update({key: 'off' for key in profile.get('disabled', [])})
    return choices


class HabitDraft:
    """An editable copy of a public profile, with no path back to the author's personal records."""
    def __init__(self, current, seed=None):
        self.current = validated_baseline(current)
        self.seed = self.current if seed is None else validated_baseline(seed)
        if (self.seed != self.current and self.seed['version'] != self.current['version'] + 1):
            raise ValueError('候选习惯的基础版本已变化，请重新打开。')
        self.reset()

    def reset(self):
        self._choices = habit_states(self.seed)

    def state(self, key):
        if key not in HABIT_LABELS:
            raise ValueError('未知的交流习惯。')
        return self._choices.get(key, 'off' if key in HABIT_NAMES else 'inherit')

    def effective(self, key):
        state = self.state(key)
        return self.state(split_key(key)[1]) if state == 'inherit' else state

    def set(self, key, state):
        if key not in HABIT_LABELS or state not in MODES or (key in HABIT_NAMES and state == 'inherit'):
            raise ValueError('请选择已支持的习惯、场合和提醒方式。')
        if state == 'inherit' or (key in HABIT_NAMES and state == 'off'):
            self._choices.pop(key, None)
        else:
            self._choices[key] = state

    def hint(self, key):
        name = split_key(key)[1]
        state = self.effective(key)
        if state == 'off':
            if name == 'brief' and key not in HABIT_NAMES and self.state(key) == 'off':
                return '这个场合可以多说几句。临时要求一句话时仍然简短回答。'
            return '不额外提醒这一项。原有角色设定仍然生效。'
        return voice_hint({name}, refined={name} if state == 'refined' else set()).strip()

    def profile(self):
        if self._choices == habit_states(self.current):
            return validated_baseline(self.current)
        return validated_baseline({
            'version': self.current['version'] + 1,
            'habits': [k for k, m in self._choices.items() if m in ('on', 'refined')],
            'refined': [k for k, m in self._choices.items() if m == 'refined'],
            'disabled': [k for k, m in self._choices.items() if m == 'off'],
        })

    def changes(self):
        return setting_changes(self.current, self.profile())


# Short descriptions in a private evaluation often refer to her in the third person.
# These patterns only offer a button. They never participate in automatic learning.
_MISSES = {
    'natural': r'(?:替我做(?:了)?决定|替我做主|给我安排(?:了)?(?:任务|分工)|(?:说话|听着|听起来|读起来)?(?:就|太|很|有点)?'
               r'像(?:个)?(?:客服|ai|机器人)|像在背书|像在背台词|客服腔太重|(?:说话)?(?:太|很|有点)(?:生硬|机械)|'
               r'有(?:点|一股)?ai味儿?|(?:ai味|人机感|机器人感)(?:太|很|有点)?重|写了?动作描写|动作描写太多)',
    'brief': r'(?:一口气(?:说|讲|写|发)了?太多|(?:回复|说得|回答|这段)?太长|一大段|说太多|话太多|太啰嗦)',
    'no_questions': r'(?:问回来|反问我?|用问句结尾|追问(?:个不停)?|把问题(?:丢|抛|推)(?:回?给我|回来))',
    'one_question': QUESTION_BURST,
    'no_assumptions': r'(?:替我下结论|猜我的心思|猜别人的心思|揣测别人的心思|替我脑补)',
    'own_opinion': r'(?:太顺着我|一味附和我?|没有自己的看法|没有主见)',
    'no_credits': r'(?:报(?:了)?(?:作词作曲|词曲作者|署名)|念(?:了)?(?:演职员表|制作名单))',
    'listen': r'(?:急着(?:给我?|提)建议|急着分析|急着讲道理)',
    'direct': r'(?:卖关子|绕弯子|先道谢|先谢谢我|用(?:同一句话|谢谢|感谢)开头|让我讲她的故事|用固定开场白)',
}
_SHORT_COMPLAINT = re.compile(
    r'^(?:她|八千代)?(?:刚才|上句|这句|这段话|这句话|回答|回复)?(?:又|总是?|老是?|还是|一直|在|就|太爱|总爱){0,3}'
    r'(?:' + '|'.join('(?P<%s>%s)' % row for row in _MISSES.items()) + r')[了啊呀呢嘛哦～~]*$', re.I)


def _review_requests(sample):
    """Read the written comment independently of the current settings."""
    sample.validate()
    comment = sample.comment.strip()
    intent = before_example(comment)
    # In a positive editorial review, "她" can name the reviewed speaker. Ordinary chat
    # must never infer that a third person's traits are instructions to Yachiyo.
    praise = addressed_praise(intent) if sample.kind in ('like', 'both') else intent
    # “她说话太生硬” evaluates her delivery. Do not accept “她说…” as a
    # report, a quoted instruction, or one part of a longer narrative.
    tone = (sample.kind in ('miss', 'neither') and intent.startswith('她说话')
            and _SHORT_COMPLAINT.fullmatch(''.join(intent.rstrip('。！!').split())))
    checked = addressed_praise(comment) if praise != intent else comment
    if (sample.focus not in TUNABLE_FOCUS or not intent or not eligible(checked)
            or (indirect_or_temporary(praise) and not tone) or disowned(comment)
            or any(w in intent for w in ('也许', '或许', '可能', '不确定', '拿不准', '好像', '假设'))):
        return {}
    if praise != intent:
        return {key: 'approval' if enabled else 'off'
                for key, (_, pending, enabled) in positive_habits(praise, exact=True).items()
                if not pending and key in HABIT_LABELS}
    requests = {}
    for item in proposals_for(comment):
        if item.book != 'habits' or item.key not in HABIT_LABELS or item.state != 'active' or item.origin == 'reset':
            continue
        requests[item.key] = ('approval' if item.origin == 'approval' else 'on') if item.enabled else 'off'
    if not any(c in intent for c in '“「『"‘?？'):
        parts = list(scoped_clauses(without_titles(intent)))
        unclear = set()
        for scope, clause, evidence in parts:
            # A correction inside a single assessment is not two independent judgements.
            if len(parts) > 1 and requests:
                for item in proposals_for(evidence):
                    if (item.key in requests and item.book == 'habits' and item.state == 'active'
                            and item.enabled != (requests[item.key] != 'off')):
                        unclear.add(item.key)
            if sample.kind not in ('miss', 'neither'):
                continue
            match = _SHORT_COMPLAINT.fullmatch(''.join(clause.split()))
            if not match:
                continue
            key = scoped_key(scope, match.lastgroup)
            if key not in HABIT_LABELS:
                continue
            if requests.get(key) == 'off':
                unclear.add(key)
            requests.setdefault(key, 'on')
        for key in unclear:
            requests.pop(key, None)
    return requests


def review_evidence(samples):
    """Index by scoped control and review ID. Never infer a preference from reply wording or scores."""
    groups = {}
    for sample in samples:
        if sample.kind == 'unsure' or sample.focus not in TUNABLE_FOCUS or not sample.comment.strip():
            continue
        for key, request in _review_requests(sample).items():
            groups.setdefault(key, {})[sample.uid] = request != 'off'
    return groups


def suggested_tuning(sample, draft):
    """The quoted question, responses and private rewrite have no vote."""
    proposed = {}
    for key, request in _review_requests(sample).items():
        current = draft.effective(key)
        if request == 'approval' and current in ('on', 'refined'):
            continue
        mode = 'off' if request == 'off' else 'refined' if current in ('on', 'refined') else 'on'
        # A scoped exception can matter even when the inherited default happens
        # to be off now (e.g. "平时短一点，聊起电影再多说点").
        if mode != current or (mode == 'off' and draft.state(key) == 'inherit'):
            proposed[key] = mode
    return proposed
