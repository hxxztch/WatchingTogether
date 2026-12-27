"""Short, explicit exchanges between the listener and one other person.

Read adjacent user turns only. A guess in the assistant's reply is never
evidence for who passed something, let alone who owns it.
"""
import re
from typing import NamedTuple, Optional

from app.ai_turn import SELF_CORRECTION


_ITEMS = r'外套|围巾|大衣|帽子|手套|雨伞|伞|花|热茶|面包|书|水杯'
_PERSON = r'(?:我的?)?(?:姐姐?|妹妹?|哥哥?|弟弟?|同学|同桌|室友|朋友|老师)|[我他她]'
_GIVER = rf'(?P<giver>{_PERSON})'
_RECEIVER = rf'(?P<receiver>{_PERSON})'
_UNIT = r'(?:那|这|一)?[件条束把本杯袋顶双个]?'
_OBJECT = rf'{_UNIT}(?P<item>{_ITEMS})'
_POSSESSED = rf'(?:(?P<owner>自己|{_PERSON})(?:自己)?的)?' + _OBJECT
_DECLARED = re.compile(_OBJECT + rf'(?:原来|本来)?(?:就)?是(?P<owner>{_PERSON})(?:自己)?的')
_VERB = r'(?P<verb>[塞递交留送借])?给了?'
_FROM = _GIVER + r'(?:就|又|悄悄|赶紧)?'
_GIVE = r'又?(?P<all_items>全|都)?' + _VERB + _RECEIVER
_OBJECT_FIRST = re.compile(_FROM + '把' + _POSSESSED + _GIVE)
_OBJECT_LAST = re.compile(_FROM + _GIVE + _POSSESSED)
_IDENTIFY = re.compile(_OBJECT + '是' + _GIVER + _GIVE + '的')
_THEN = re.compile(r'(?:(?:然后|接着|后来)[，, ]*)?')
_JOIN = re.compile(r'[，,。. ]*(?:然后|接着|后来|而)?[，,。. ]*')
_REVISION = re.compile(
    r'(?:(?:不对|等等|等一下|等会儿|不是)[，,。. ]*)?' + SELF_CORRECTION +
    r'|不对(?=[，,。. ]*(?:其实)?是[我他她])')

_PREFIX = r'(?:那|所以|刚才|现在|你还记得|你记得|还记得|[，, ]){0,4}'
_WHO = r'是?谁(?:把东西)?' + _VERB + r'谁(?:的|来着|的来着)?吗?'
_WHAT = r'(?:什么|哪一?样|啥)(?:东西)?'
_PAIR = r'哪两[件样个](?:东西)?'
_QUESTIONS = (
    ('direction', re.compile(_PREFIX + rf'(?:{_OBJECT})?' + _WHO)),
    ('both', re.compile(_PREFIX + _OBJECT + rf'(?:和|跟|、){_UNIT}(?P<other>{_ITEMS})(?:分别|各自)?' + _WHO)),
    ('owner', re.compile(_PREFIX + _OBJECT + r'(?:原来|本来|到底)?是谁的(?:来着)?吗?')),
    ('owner', re.compile(_PREFIX + '谁(?:才|到底)?是' + _OBJECT + '的?(?:主人|物主)')),
    ('buyer', re.compile(_PREFIX + _OBJECT + '是谁买的(?:来着)?')),
    ('giver', re.compile(_PREFIX + _OBJECT + '是?谁' + _VERB + _RECEIVER + '的?吗?')),
    ('giver', re.compile(_PREFIX + '是?谁把' + _OBJECT + _VERB + _RECEIVER + '的?吗?')),
    ('receiver', re.compile(_PREFIX + _GIVER + '把' + _OBJECT + _VERB + '谁了?(?:来着)?吗?')),
    ('item', re.compile(_PREFIX + _GIVER + _VERB + _RECEIVER + r'(?:的是?)?' + _WHAT)),
    ('item', re.compile(_PREFIX + _RECEIVER + r'(?:收到|拿到|接到)(?:的是?|了)?' + _WHAT)),
    ('items', re.compile(_PREFIX + '是?' + _GIVER + _VERB + _RECEIVER + r'(?:的是?)?' + _PAIR)),
    ('items', re.compile(_PREFIX + _RECEIVER + r'(?:收到|拿到|接到)(?:的是?|了)?' + _PAIR)),
)
_OTHER = re.compile(_PREFIX + _OBJECT + '呢')
_REVERSE = re.compile(_PREFIX + _GIVER + _VERB + _RECEIVER + '的呢')
_POSSIBLE_OWNER = re.compile(rf'(?:{_OBJECT}|[那这它])(?:原来|本来)?是(?P<owner>{_PERSON})(?:自己)?的(?:东西)?吗?')
_POSSIBLE_BUYER = re.compile(rf'(?:{_OBJECT}|[那这它])是(?P<owner>{_PERSON})(?:自己)?买的吗?')
_SENSITIVE = re.compile(r'吵[了过一]{0,2}架|闹翻|闹.{0,4}矛盾|不欢而散|生气|发火|难过|伤心|难受|害怕|哭|失去|去世|分手|'
                        r'不开心|不高兴|不.{0,6}好笑|别逗|(?:别|不|不要).{0,8}开玩笑|开不了玩笑|不愿意|强迫|逼我')
_FICTION = re.compile(r'接龙|角色扮演|(?:写|编|演|排).{0,5}(?:对白|剧本|故事|小品)|'
                      r'(?:下面|以下|这只?是|下一句).{0,12}(?:台词|对白|剧本|角色说的话)')


def _name(item):
    return '伞' if item == '雨伞' else item


def _person(word):
    if not word or word in ('我', '他', '她'):
        return word
    name = re.sub('^我的?', '', word)
    return name * 2 if len(name) == 1 else name


def _address(person):
    return '你' if person == '我' else person


class Handoff(NamedTuple):
    giver: str
    item: str
    receiver: str
    verb: Optional[str]
    all_items: Optional[str]
    owner: Optional[str]
    uncertain_owner: bool = False

    @property
    def destination(self):
        verb = '借给' if self.verb == '借' else '给'
        return verb + _address(self.receiver)

    @property
    def direction(self):
        return _address(self.giver) + self.destination

    def describe(self):
        return f'{_address(self.giver)}把{self.item}{self.verb or ""}给了{_address(self.receiver)}。'


def _event(text, start):
    match = _OBJECT_FIRST.match(text, start) or _OBJECT_LAST.match(text, start) or _IDENTIFY.match(text, start)
    if not match:
        return None, start
    giver, receiver = _person(match['giver']), _person(match['receiver'])
    if (giver == '我') == (receiver == '我'):
        return None, start
    owner = match.groupdict().get('owner')
    # In “她递给我自己的书” the reflexive could refer to either person.
    ambiguous = owner == '自己' and match.re is _OBJECT_LAST
    owner = giver if owner == '自己' else _person(owner)
    event = Handoff(giver, match['item'], receiver, match['verb'], match['all_items'], owner, ambiguous)
    return event, match.end()


def handoffs(raw):
    """Consume the whole remark, including both clauses when joined."""
    if not raw or len(raw) > 86 or re.search(r'[?？\r\n]', raw):
        return ()
    text = raw.strip().rstrip('。.！!呀啊啦哦～~ ')
    event, end = _event(text, _THEN.match(text).end())
    if not event:
        return ()
    if end == len(text):
        return (event,)
    other, end = _event(text, _JOIN.match(text, end).end())
    return (event, other) if other and end == len(text) else ()


def single_handoff(raw):
    pair = handoffs(raw)
    return pair[0] if len(pair) == 1 else None


def _opposite(pair):
    if len(pair) != 2:
        return False
    a, b = pair
    return a.giver == b.receiver and a.receiver == b.giver


def exchanged(pair):
    return _opposite(pair) and _name(pair[0].item) != _name(pair[1].item)


def in_script(lines):
    return any(_FICTION.search(line) for line in lines)


def exchange_reaction(pair, earlier):
    if pair and any(_SENSITIVE.search(line) for line in earlier):
        return '他前面那句话让你收起了玩笑。你更在意他的感受。用“我更在意”开头，说到“你当时的心情”就停。'
    if not exchanged(pair):
        return ''
    first, second = pair
    items = {first.item, second.item}
    start = '你听他说起他俩给彼此递东西。'
    if first.verb == second.verb == '借':
        return start + '轮到还东西，他俩又要交换一次。用“那你俩还得”开头，说这个有意思的巧合，十来个字。'
    if items == {'热茶', '面包'}:
        return start + '他俩拿出来的东西正好能凑一顿下午茶。用“你俩这”开头，笑着说这个巧合，十来个字。'
    if items <= {'外套', '大衣', '围巾', '手套', '帽子'}:
        return start + '两件都是能保暖的东西。你听完觉得挺暖和。用“我光是听着”开头，“了”收尾。十来个字。'
    return start + f'听到{second.item}才发现他俩各自都惦记着对方。用“你俩倒是”开头，笑一笑这件事。十几个字。'


def exchange_now(question, previous):
    pair = handoffs(question)
    if not pair:
        return ()
    if len(pair) == 1:
        if not previous:
            return ()
        # The previous action may have been corrected in a separate turn.
        pair, _ = story_gestures([*previous, question])
    elif in_script(previous[-1:]):
        return ()
    return pair if exchanged(pair) else ()


def exchange_in_chat(question, previous):
    pair = exchange_now(question, previous)
    if cue := exchange_reaction(pair, previous):
        return cue, {'他刚讲的事': [event.describe() for event in pair]}
    return '', {}


class _Question(NamedTuple):
    kind: str
    item: Optional[str] = None
    other: Optional[str] = None
    giver: Optional[str] = None
    receiver: Optional[str] = None
    verb: Optional[str] = None
    owner: Optional[str] = None

    def matches(self, event):
        if self.verb in ('借', '送') and event.verb != self.verb:
            return False
        return (_person(self.giver) in (None, event.giver) and
                _person(self.receiver) in (None, event.receiver))


def _question(raw):
    if not raw or len(raw) > 72:
        return None
    text = raw.strip().rstrip('。.！!？?呀啊吧啦嘛哦～~ ')
    if match := _OTHER.fullmatch(text):
        return _Question('other', **match.groupdict())
    if match := _REVERSE.fullmatch(text):
        return _Question('reverse', **match.groupdict())
    text = text.rstrip('呢')
    if re.search(r'[?？]|吗[。！! ]*$', raw):
        if match := _POSSIBLE_OWNER.fullmatch(text):
            return _Question('owner', **match.groupdict())
        if match := _POSSIBLE_BUYER.fullmatch(text):
            return _Question('buyer', **match.groupdict())
    for kind, pattern in _QUESTIONS:
        if match := pattern.fullmatch(text):
            return _Question(kind, **match.groupdict())
    return None


def _revision(raw):
    if not raw or len(raw) > 86 or re.search(r'[?？\n\r]', raw):
        return None
    text = raw.strip().rstrip('。.！! ')
    if match := _REVISION.match(text):
        return text[match.end():].lstrip('，,。. ')
    return None


def _step(raw, past):
    if ask := _question(raw):
        return ask
    detail = _revision(raw)
    if detail == '':
        return _Question('wait')
    separate = detail is None
    if separate:
        if not past or _revision(past[-1]) != '':
            return None
        detail = raw.strip().rstrip('。.！! ')
    detail = re.sub(r'^(?:其实)?是?', '', detail)
    event = single_handoff(detail)
    if not event and detail.endswith('的'):
        event = single_handoff(detail[:-1])
    if event:
        if separate:
            past.pop()
        return event
    return None


def _replace(events, update):
    indices = [i for i, event in enumerate(events) if _name(event.item) == _name(update.item)]
    if len(indices) != 1:
        return '', ''
    old = events[indices[0]]
    if {update.giver, update.receiver} != {old.giver, old.receiver}:
        return '', ''
    # The speaker withdrew the earlier account. Do not silently retain
    # its possessive or treat its absence as evidence of a new owner.
    if (old.owner or old.uncertain_owner) and update.owner is None:
        update = update._replace(uncertain_owner=True)
    events[indices[0]] = update
    return 'replace', (f'他这次说清了，{update.item}是{update.direction}的。'
                       f'用“哦”起头，只确认“是{update.direction}的”这一点，句号收尾。')


def _fact(answer):
    """Short, closed questions only. All names come from the grammar above."""
    return f'直接回答听众的问题。只说“{answer}”。'


def _owner_answer(ask, event, earlier):
    if event.uncertain_owner:
        return ''
    owner = event.owner
    if earlier and (claim := _DECLARED.fullmatch(earlier[-1].strip().rstrip('。.！! '))):
        if _name(claim['item']) == _name(event.item):
            if owner is not None and owner != _person(claim['owner']):
                return ''
            owner = _person(claim['owner'])
    if owner:
        whose = '你自己的' if owner == '我' else owner + '的'
        return '他亲口说过原来的物主。' + _fact('原来是' + whose)
    if ask.owner and _person(ask.owner) not in (event.giver, event.receiver):
        return ''
    if any(_name(event.item) in line for line in earlier):
        return ''
    cue = f'他说的是{event.item}的物主。' if ask.kind == 'other' else '看不出物主。'
    return cue + _fact('我还不知道是谁的')


def _answer(ask, events, earlier, last_kind):
    if isinstance(ask, Handoff):
        return _replace(events, ask)
    kind = ask.kind
    if kind == 'wait':
        return kind, '先等他改口。只用“我在”开头安静地说你在听，四个字。'
    if kind == 'other':
        if last_kind not in ('', 'direction', 'owner'):
            return '', ''
        kind = last_kind or 'detail'
    if kind == 'reverse' and last_kind != 'item':
        return '', ''
    if kind == 'items':
        if len(events) != 2 or not all(ask.matches(e) for e in events):
            return '', ''
        a, b = events
        if _name(a.item) == _name(b.item):
            return '', ''
        return kind, f'他只问两样东西的名字。只说“{a.item}和{b.item}”。'
    if kind == 'buyer':
        if not ask.item and len(events) > 1 and last_kind != 'items':
            return '', ''
        if any('买' in line or '购' in line for line in earlier):
            return '', ''
        if not any((not ask.item or _name(e.item) == _name(ask.item))
                   and _person(ask.owner) in (None, e.giver, e.receiver) for e in events):
            return '', ''
        return kind, '他只讲了递东西的经过。' + _fact('我还不知道谁买的')
    selected = []
    for item in ((ask.item, ask.other) if ask.other else (ask.item,)):
        found = [e for e in events if ask.matches(e) and (not item or _name(e.item) == _name(item))]
        if item and kind == 'direction' and _opposite(found):
            first, second = found
            return kind, '两次动作方向相反。' + _fact(f'先是{first.direction}，后来{second.direction}')
        if len(found) != 1 or found[0] in selected:
            return '', ''
        selected.append(found[0])
    event = selected[0]
    if kind in ('item', 'reverse', 'giver'):
        # “我给了什么” and “谁给我的” are both in the speaker's voice.
        # In the answer the speaker becomes 你 and Yachiyo stays outside.
        answer = event.direction + '的' if kind == 'giver' else event.item
        return ('giver' if kind == 'giver' else 'item'), '你在听故事，没有拿东西。' + _fact(answer)
    if kind == 'receiver':
        return kind, _fact(event.destination + '了')
    if kind == 'owner':
        cue = _owner_answer(ask, event, earlier)
        return (kind, cue) if cue else ('', '')
    if kind == 'both':
        a, b = selected
        return kind, (f'你在听故事，没有拿东西。请用“{a.item}是{a.direction}的”开头，'
                      f'再说“{b.item}是{b.direction}的”。')
    if kind == 'detail':
        return kind, f'他又提到了这件东西。只接刚才那一个动作，用“{event.item}是{event.direction}的”开头，七八个字。'
    return kind, '他只问递给了谁。' + _fact(event.direction + '的')


class _Scene(NamedTuple):
    events: list
    earlier: list
    last_kind: str
    revised: bool


def _replay(past, is_ending=None):
    """Rebuild at most two gestures, including interleaved corrections.

    Only a resolvable question may bridge two turns. A second story or a
    still unrepaired withdrawal ends the chain. No stored transcript changes.
    """
    trail = []
    ending = ''
    any_event = False
    while past:
        line = past.pop()
        if step := _step(line, past):
            if step == _Question('wait'):
                break
            trail.append(step)
        elif pair := handoffs(line):
            trail.append(pair)
            any_event = True
        elif is_ending and not any_event and (marker := is_ending(line)):
            # “I've finished” and “your turn” may arrive separately.
            if marker == 'invite':
                if not past or is_ending(past[-1]) != 'end':
                    return None
                marker = 'back'
            if ending and (ending, marker) != ('back', 'end'):
                return None
            ending = marker
        else:
            past.append(line)
            break
    if in_script(past[-1:]):
        return None
    events = []
    revised = False
    last_kind = ''
    for entry in reversed(trail):
        if isinstance(entry, (Handoff, _Question)):
            if not events:
                continue
            last_kind, _ = _answer(entry, events, past, last_kind)
            if not last_kind:
                return None
            revised |= isinstance(entry, Handoff)
        else:
            events.extend(entry)
            if len(events) > 2:
                return None
            last_kind = ''
    return _Scene(events, past, last_kind, revised) if events else None


def story_gestures(parts):
    scene = _replay(list(parts))
    return (scene.events, scene.revised) if scene else ([], False)


def handoff_answer(question, previous, is_ending, starts_story):
    past = list(previous[-8:])
    if not past or not (ask := _step(question, past)):
        return ''
    if not (scene := _replay(past, is_ending)):
        return ''
    if scene.earlier and starts_story(scene.earlier[-1]) and in_script(scene.earlier[-2:-1]):
        return ''
    return _answer(ask, scene.events, scene.earlier, scene.last_kind)[1]
