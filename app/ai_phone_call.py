"""Follow a phone call reported by the listener, without access to its audio."""
from dataclasses import dataclass, replace
import re

from app.ai_call_meal import Meal, meal_part, meal_turn
from app.ai_contacts import CONTACT, Contact, contact_name
from app.ai_handoffs import in_script
from app.ai_sharing import short_statement


_TIME = r'(?:今天|昨晚|昨天|早上|下午|刚才|刚刚?)?'
_PEER = rf'(?P<peer>{CONTACT})'
_DIAL = r'打了?(?:一个|个|一通)?电话'
_RING = r'(?:给我)?(?:打来|来)了?(?:一个|个|一通)?电话'
_IN = re.compile(_TIME + _PEER + _TIME + rf'(?:给我{_DIAL}|{_RING})了?')
_ANSWER = re.compile(_TIME + '我' + _TIME + r'接到(?:了)?' + _PEER + '的电话了?')
_OUT = re.compile(_TIME + '我' + _TIME + '给' + _PEER + _DIAL + '了?')
_TO_ME = re.compile(_TIME + _PEER + _TIME + _DIAL + '给我了?')
_TO_THEM = re.compile(_TIME + '我' + _TIME + _DIAL + '给' + _PEER + '了?')
_CALLBACK = re.compile(_TIME + _PEER + _TIME + '回了我一?个电话')
_MEAL_QUESTION = r'问了?我(?:吃饭了没有?|吃过饭没|吃没吃饭|有没有吃饭)'
_CALL_FOR_MEAL = re.compile(_TIME + _PEER + _TIME + rf'(?:(?:给我)?打电话|{_RING})' + _MEAL_QUESTION)
_TALK = re.compile(_TIME + '我?' + _TIME + '(?:和|跟)' + _PEER + _TIME +
                   r'(?:通|打)(?:完|了)(?:个|一个)?电话了?')
_WHO = rf'(?P<who>{CONTACT}|[她他])'
_ACTOR = rf'(?P<actor>{CONTACT}|[我她他])'
_BEFORE = r'(?:我?说反了[，, 。]*)?是'
_UPDATES = (
    ('received', _BEFORE + _WHO + r'打给我的?'),
    ('dialled', _BEFORE + '我打给' + _WHO + '的?'),
    ('ended', '(?:是|倒是)?' + _ACTOR + r'先挂(?:了|的)(?:电话)?'),
    ('hang', _ACTOR + r'(?:就|然后)挂了(?:电话)?'),
    ('miss', _ACTOR + r'没(?:有)?接(?:电话)?'),
    ('back', '(?:后来|然后)?' + _ACTOR + r'(?:又|才)?打回来了?'),
    ('meal', _WHO + r'(?:就|只)?' + _MEAL_QUESTION),
    ('joke', _WHO + r'(?:就|还)?(?:给我|跟我)?讲了(?:一?个)笑话'),
    ('credit', '不是你的笑话[，, ]*是' + _WHO + '讲的'),
    ('few', _WHO + r'没(?:有)?说几句话?'),
    ('left', r'(?:其实)?我还?有(?:好多|许多|很多)话没说(?:完)?'),
    ('missed', r'我(?:就是|还是)?(?:有点|很)?想' + _WHO + '了?'),
    ('quiet', r'你不用劝我再?打(?:过去|回去)'),
)
_DETAILS = tuple((kind, re.compile(pattern)) for kind, pattern in _UPDATES)
_PREFIX = r'(?:那|刚才|你还记得|你记得|还记得|你知道|[，, ]){0,4}'
_QUESTIONS = (
    ('direction', r'(?:这次|最后)?是?谁打给谁的?'),
    ('direction', r'是?我打给' + _WHO + '的'),
    ('first', r'(?:一开始|最早|最初)是?谁打给谁的?'),
    ('caller', r'(?P<when>一开始|这次|最早|最初|最后)?是?谁先?打的'),
    ('incoming', r'是?谁给我打(?:了)?电话的?'),
    ('outgoing', r'我打给谁了?'),
    ('peer', r'我(?:刚才|刚刚)?(?:和|跟)谁通(?:了|完)?电话'),
    ('end', r'(?:是)?谁先挂(?:的|了)(?:电话)?'),
    ('guess', r'你猜是?谁先?打的'),
    ('heard', r'你(?:刚才|能|也){0,3}听(?:到|见|得见|得到)(?:[她他]说话|电话里的声音)?了?'),
    ('why', _WHO + '为什么没接(?:电话)?'),
    ('return', r'(?:后来)?是?谁打回来的?'),
    ('connected', r'(?:后来)?电话接通了?'),
    ('said', _WHO + r'(?:刚|刚才)?(?:说|问)了什么'),
    ('verbatim', _WHO + '的原话是什么'),
    ('source', r'你怎么知道(?:' + _WHO + '问了什么|是笑话)'),
    ('funny', r'你觉得好笑'),
    ('comedian', r'是?谁在?讲的?笑话'),
    ('feeling', _WHO + r'是不是想我了'),
)
_LOOKUPS = tuple((kind, re.compile(_PREFIX + pattern + '(?:来着|吗)?')) for kind, pattern in _QUESTIONS)


@dataclass(frozen=True)
class Call:
    person: Contact
    caller: str = ''
    returned: str = ''
    ended: str = ''
    connected: str = ''
    topic: str = ''
    meal: Meal = Meal()

    @property
    def current(self):
        return self.returned or self.caller

    def direction(self, caller):
        if not caller:
            return '我还不知道谁先打的'
        if caller == '你':
            return '你打给' + self.person.name
        return self.person.name + '打给你'


def _start(line):
    if '电话' not in line:
        return None
    text = short_statement(line).rstrip('.')
    if match := _IN.fullmatch(text) or _ANSWER.fullmatch(text) or _TO_ME.fullmatch(text):
        name = contact_name(match['peer'])
        return Call(Contact(name), name)
    if match := _OUT.fullmatch(text) or _TO_THEM.fullmatch(text):
        return Call(Contact(contact_name(match['peer'])), '你')
    if match := _CALLBACK.fullmatch(text):
        name = contact_name(match['peer'])
        return Call(Contact(name), returned=name)
    if match := _TALK.fullmatch(text):
        return Call(Contact(contact_name(match['peer'])), connected='接通了')
    return None


def _part(line):
    if len(line) > 68:
        return None
    statement = short_statement(line).rstrip('.')
    if statement:
        for kind, pattern in _DETAILS:
            if match := pattern.fullmatch(statement):
                return kind, match.groupdict()
    question = line.strip().rstrip('？?！!。.呀啊~～ ')
    for kind, pattern in _LOOKUPS:
        if match := pattern.fullmatch(question.rstrip('呢')):
            return kind, match.groupdict()
    return meal_part(statement, question)


def call_followup(question):
    return bool(_part(question) or _paired_meal(question))


def call_guess(question):
    # Without a final question mark a follow-up can sound like the reveal.
    step = _part(question) if '打' in question else None
    return bool(step and step[0] in ('guess', 'caller', 'first', 'direction', 'dialled', 'received'))


def _answer(call, kind, fields):
    name = call.person.name
    if kind == 'direction':
        return call.direction(call.current)
    if kind == 'first':
        return call.direction(call.caller)
    if kind == 'caller':
        who = call.current if fields['when'] in ('这次', '最后') else call.caller
        return who + '先打的' if who else '我还不知道谁先打的'
    if kind == 'end':
        return call.ended + '先挂的' if call.ended else '我还不知道谁先挂的'
    if kind == 'peer':
        return name
    if (kind == 'incoming' and call.current == name) or (kind == 'outgoing' and call.current == '你'):
        return name
    if kind == 'return':
        return call.direction(call.returned) if call.returned else '我还不知道'
    if kind == 'connected':
        return call.connected or '我还不知道'
    if kind == 'said':
        return {'meal': '问你吃饭了没', 'joke': '给你讲了个笑话'}.get(call.topic, '我还不知道')
    if kind == 'verbatim':
        return '我还不知道'
    if kind == 'heard':
        return '我没听到'
    if kind == 'source':
        known = 'meal' if fields.get('who') else 'joke'
        return '是你刚才说的' if call.topic == known else '我不知道'
    if kind == 'funny' and call.topic == 'joke':
        return '我没听到笑话呀'
    if kind == 'comedian' and call.topic == 'joke':
        return name
    return ''


def _follow(call, step, *, can_ask=False, asked_about_food=False):
    kind, fields = step
    actor = fields.get('actor')
    if not call.person.matches(fields.get('who')) or (actor and actor != '我' and not call.person.matches(actor)):
        return None, ''
    name = call.person.name
    subject = '你' if actor == '我' else name
    if kind == 'dinner':
        return meal_turn(call, fields, asked_about_food=asked_about_food)
    if kind in ('dialled', 'received') and not call.returned:
        now = replace(call, caller='你' if kind == 'dialled' else name)
        return now, f'他刚说清是谁打的电话。只说“哦，是{now.direction(now.caller)}”。'
    if kind in ('ended', 'hang'):
        now = replace(call, ended=subject if kind == 'ended' else '')
        if can_ask and call.topic == 'meal' and actor != '我':
            return now, '他说电话挂了。你也想听听他的心情。用“那你呢”开头，问他还有没有想说的话，只问这一句。'
        return now, '他说电话挂了。只轻声应一句“嗯，我在听”，不追问。'
    if kind == 'miss' and call.current != subject:
        return replace(call, connected='没接', topic='', ended='', meal=Meal()), '他说电话没接通。你在听，轻轻重复“没接啊”，不追问。'
    if kind == 'why' and call.connected == '没接':
        return call, '他问亲友没接电话的缘由。你不知道。只说“这个我也不知道”。'
    if kind == 'back' and call.caller and call.current != subject:
        now = replace(call, returned=subject, ended='', topic='', connected='', meal=Meal())
        return now, '他刚说有了回电。只说“哦，后来又打回来了”。'
    if kind == 'meal':
        now = replace(call, topic=kind, connected='接通了')
        return now, '他转述电话里那句问吃饭没有。你听着觉得这句话挺暖。只说这点感受，不追问。'
    if kind == 'joke':
        now = replace(call, topic=kind, connected='接通了')
        return now, '他只说亲友给他讲了笑话。你还没听到内容。用“我也想听”起头，说你也好奇，不追问。'
    if kind == 'credit' and call.topic == 'joke':
        return call, f'只说“是{name}讲给你听的”。'
    if kind == 'few':
        return replace(call, connected='接通了'), '他刚说对方没说几句话。先听听他的感受，轻声应一句，别猜缘由，不追问。'
    if kind == 'left':
        return call, '他没说完就挂了电话。你愿意听没说完的部分。用“我”开头，轻声告诉他，不追问。'
    if kind == 'missed':
        return call, f'他说想{fields["who"]}。安静陪他一会儿。只说“嗯，想一个人是会这样的”。'
    if kind == 'quiet':
        return call, '他有自己的主意。只答“好，我听着”。'
    if kind == 'feeling':
        return call, '他问是不是有人想他。没有把握，只说“可能就想听听你的声音呀”。'
    if kind == 'guess' and not call.current:
        return call, f'他和{name}通了电话。用“我猜”开头，猜谁先打的，只选一个人，十个字以内。'
    if answer := _answer(call, kind, fields):
        return call, f'他在说刚才那通电话。直接回答听众的问题。只说“{answer}”。'
    return None, ''


def _about_food(part):
    return bool(part and part[0] == 'dinner' and part[1]['action'] in ('reported', 'real', 'earlier'))


def _pair(line):
    text = short_statement(line).rstrip('.')
    if text:
        parts = re.split(r'[，,。.]\s*', text)
        if len(parts) == 1:
            parts = re.split(r'(?<=电话)\s*|\s*(?=其实)', text, maxsplit=1)
        if len(parts) == 2 and all(parts):
            return parts
    return ()


def _paired_meal(line):
    # Commit both clauses only when they form a single unambiguous disclosure.
    if '吃' in line and (parts := _pair(line)):
        first, second = map(_part, parts)
        if (first and second and first[0] == second[0] == 'dinner'
                and first[1]['action'] == 'report' and second[1]['action'] == 'actual'):
            return first, second
    return ()


def _opening(line):
    if '电话' not in line:
        return None, ''
    if call := _start(line):
        return call, ''
    if ask := _CALL_FOR_MEAL.fullmatch(short_statement(line).rstrip('.')):
        name = contact_name(ask['peer'])
        return _follow(Call(Contact(name), name), ('meal', {}))
    if (parts := _pair(line)) and (call := _start(parts[0])) and (part := _part(parts[1])):
        if part[0] in ('meal', 'joke', 'miss', 'few', 'ended'):
            return _follow(call, part)
    return None, ''


def _advance(call, line, last, *, can_ask=False):
    parts = _paired_meal(line) or (_part(line),)
    for part in parts:
        if not part:
            return None, '', None
        call, cue = _follow(call, part, can_ask=can_ask, asked_about_food=_about_food(last))
        if not call:
            return None, '', None
        last = part
    return call, cue, last


def _recent(previous):
    for i in range(len(previous) - 1, -1, -1):
        call, _ = _opening(previous[i])
        if not call:
            continue
        if in_script(previous[max(0, i-1):i]):
            return None
        last = None
        for line in previous[i+1:]:
            call, _, last = _advance(call, line, last)
            if not call:
                return None
        return call
    return None


def call_quote(question, history):
    """Keep a request for the exact words of a private call local."""
    if '原话' not in question or not (step := _part(question)) or step[0] != 'verbatim':
        return ''
    previous = []
    for end in range(len(history), max(1, len(history)-16), -2):
        user, reply = history[end-2:end]
        if (user.get('role') != 'user' or reply.get('role') != 'assistant' or not reply.get('content')
                or reply.get('local_reference') or reply.get('web_search')):
            break
        previous.append(user['content'])
    call = _recent(previous[::-1])
    if call and call.person.matches(step[1]['who']):
        return '我没听到那通电话里的原话。'
    return ''


def call_turn(question, previous, *, can_ask):
    if in_script(previous[-1:]):
        return ''
    start, cue = _opening(question)
    if cue:
        return cue
    if start:
        if not can_ask:
            return '他刚说起电话。让他讲下去。只说你在听，不追问。'
        if start.connected:
            return '他刚说起电话。只问一句聊了什么，用“你俩”开头。'
        return '他刚说起电话。你想听他往下讲。只问一句电话后来怎样了，用“后来呢”开头。'
    if call_followup(question) and (call := _recent(previous)):
        return _advance(call, question, _part(previous[-1]), can_ask=can_ask)[1]
    return ''
