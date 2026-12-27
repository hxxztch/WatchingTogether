"""Follow a short account of meeting someone without claiming to be there."""
from dataclasses import dataclass, replace
import re
from typing import Optional, Tuple

from app.ai_contacts import (CONTACT, Contact, contact_followup, contact_name, contact_step,
                             contact_turn, described_contact, person_answer)
from app.ai_handoffs import in_script
from app.ai_sharing import short_statement
from app.ai_spotting import Pick, Sighting, spotting_question, spotting_turn


_PLACE = r'学校门口|校门口|学校|机场|火车站|高铁站|车站|地铁站|地铁口|出站口|电影院门口|影院门口|公司楼下|楼下|家门口|家里?'
_TIME = r'(?:刚才|刚刚?|现在|今天|昨天|昨晚|早上|下午|晚上|下班|放学|明天|明早|今晚|一会儿?|马上|等会儿?)'
_BEFORE = rf'(?:{_TIME}[，, ]*)?'
_PREP = rf'(?:(?P<prep>从|在|去|到|来)?(?P<place>{_PLACE})(?:去|来)?|去|来|(?P<ongoing>在))?'
_VERB = r'(?P<verb>接到?|等到|等着?)了?'
_PEER = rf'(?P<peer>{CONTACT}|[他她]|一个人|有人)'
_AFTER = r'(?:放学|下班)?(?P<back>回来了?|回家了?)?了?'
_LEAVING = re.compile(_BEFORE + rf'我(?:{_TIME})?(?:正要|准备|正在|要|又|已经|还)?' + _PREP + _VERB + _PEER + _AFTER)
_INCOMING = re.compile(_BEFORE + r'(?:换|轮到)?' + _PEER + rf'(?:{_TIME})?(?:要|已经|还)?' +
                       _PREP + _VERB + '我' + _AFTER)
_FUTURE = re.compile(r'明天|明早|今晚|等会|一会|马上|正要|准备|要去')
_ANON = ('一个人', '有人')


@dataclass(frozen=True)
class Meeting:
    person: Contact
    place: str
    incoming: bool
    pickup: bool
    state: str
    sights: Tuple[Sighting, ...] = ()
    waved_together: bool = False
    pick: Optional[Pick] = None

    @property
    def peer(self):
        return self.person.name

    @property
    def met(self):
        return self.state == 'met'

    @property
    def direction(self):
        if self.pickup:
            return self.peer + '来接你' if self.incoming else '你去接' + self.peer
        return self.peer + '在等你' if self.incoming else '你在等' + self.peer

    def matches(self, who):
        return self.person.matches(who)

    def sighting(self, verb, *, first=False, observer=''):
        for sight in reversed(self.sights):
            if not sight.same_action(verb):
                continue
            if sight.simultaneous or (first and sight.first) or (not first and sight.observer == observer):
                return sight
        return None


def _meeting(event):
    text = event[0]
    incoming = event.re is _INCOMING
    if event['peer'] == ('一个人' if incoming else '有人'):
        return None
    pickup = event['verb'].startswith('接')
    met = bool((event['verb'].endswith('到') or event['back']) and not _FUTURE.search(text))
    waiting = event['prep'] == '在' or event['ongoing'] or event['verb'] == '等着' or '正在' in text
    if met:
        state = 'met'
    elif re.search(r'昨天|昨晚|刚(?:才|刚)?(?:我)?去', text):
        state = 'past'
    else:
        state = 'waiting' if waiting else 'planned'
    return Meeting(Contact(contact_name(event['peer'])), event['place'] or '', incoming, pickup, state)


def _opening(event, can_ask):
    if can_ask and event.peer in _ANON:
        if event.pickup:
            return '他刚说有人来接他。你有点好奇。只问一句谁来接他。' if event.incoming else '他要去接人。只问去接谁。'
        return '有人在等他。只问一句谁在等他。' if event.incoming else '他还在等人。你有点好奇等的是谁。只问“你在等谁呀？”'
    if event.incoming:
        intro = '有人来接他。' if event.pickup else '有人在等他。'
        if not event.pickup and event.place in ('家', '家里'):
            return intro + '你有一点羡慕。说出“我也想有人等我回家”这个愿望，十二个字以内，不追问。'
        return intro + '有人惦记着自己，感觉会很好吧。直接说出你听着有点羡慕，十来个字。'
    if event.met:
        intro = '他说接到了人。' if event.pickup else '他等到人了。'
        if can_ask:
            return intro + '你会好奇他们是先挥了挥手还是直接喊了名字。只问他俩怎么打招呼的，用“你俩”起头，十来个字。'
        return intro + '你也跟着高兴。只说这一点，不追问。'
    if event.state == 'past':
        intro = '他刚提起去接人的事。' if event.pickup else '他刚提起去等人的事。'
        if can_ask:
            return intro + '结果还不知道。只问一句后来见到人了没，用“后来”开头。'
        return intro + '说说自己见到熟人时会怎么招手，不追问。'
    intro = '他说要去接人。' if event.pickup else ('他还在等人。' if event.state == 'waiting' else '他说要去等人。')
    if event.place in ('电影院门口', '影院门口'):
        return intro + '顺口说起自己的小习惯。只说“我等人时能把海报看个遍”，不追问。'
    if can_ask and event.place in ('机场', '车站', '火车站', '高铁站', '地铁站', '地铁口', '出站口'):
        return intro + '他还没说见到人。只问他要不要赌赌谁先看见谁。用“要不要”开头，十来个字。'
    if can_ask and not event.place:
        return intro + '你想知道见面时他会招手还是会喊名字。只问这一句“你会”，十来个字。'
    if can_ask:
        return intro + '你想起一个好玩的比赛。你想问他猜猜谁会先认出谁？用“你猜”开头，只说这一个问题。'
    return intro + '换成你，你会把手举得高高的。只说想象中自己怎么招手。用“我要是你”起头，不追问。'


_PREFIX = r'(?:那|所以|刚才|现在|你还记得|你记得|还记得|[，, ]){0,5}(?:我(?:刚才|刚刚?)?说的?)?'
_TARGET = rf'(?P<who>{CONTACT}|[他她])'
_OBJECT = rf'(?P<object>{CONTACT}|[他她])'
_WHERE = r'哪(?:里|儿)?'
_NOTICE = r'(?P<notice>看到|看见|认出)'
_DONE = re.compile(_PREFIX + r'我(?P<act>接|等)到' + rf'(?:{_TARGET}|谁)?了?')
_LOOKUPS = (
    ('together', rf'我(?P<prep>去|在|从){_WHERE}(?P<act>等|接|接到)了?谁'),
    ('bring', rf'谁来{_WHERE}接我的?'),
    ('first_wave', r'是?谁先挥的?手'),
    ('first_seen', '是?谁先' + _NOTICE + '的?谁'),
    ('seen', rf'(?:{_TARGET}|我)' + _NOTICE + '的?谁了?'),
    ('pickup', r'是?谁接的?谁'),
    ('waiting', r'是?谁在?等的?谁'),
    ('outgoing', r'(?:我(?:刚才)?(?:去|要去|来)?|去)接的?是?谁'),
    ('incoming', r'是?谁(?:来|去)?接我的?'),
    ('recipient', _TARGET + r'是?(?:来|去)?接的?谁'),
    ('wait', r'我?(?:在|去)?等的?(?:人)?是?谁'),
    ('place', rf'我(?:刚才)?(?:是)?(?:去|在|从){_WHERE}(?:(?P<act>等|接到?){_TARGET}的?)?了?'),
)
_QUESTIONS = [(kind, re.compile(_PREFIX + pattern + r'(?:来着|的来着|的)?吗?')) for kind, pattern in _LOOKUPS]
_ACTOR = rf'{CONTACT}|[我他她]'
_SEEN = re.compile(
    rf'(?:后来|其实|结果|不对[，, ]*)?是?(?P<observer>{_ACTOR})(?:(?P<quick>一眼就?|一下子就?)|刚才|就|也)?(?P<first>最?先)?'
    + _NOTICE + rf'了?(?P<other>{_ACTOR})(?:的|了)?')
_BOTH = re.compile(r'(?:其实|结果)?(?:我俩|我们俩?)同时' + _NOTICE + r'了?对方了?')
_UNSURE = re.compile(r'(?:其实)?我也?不知道谁先' + _NOTICE + '谁')
_WAVE = re.compile(r'(?:结果|然后)?(?:我俩|我们俩?|我俩人)(?:居然|竟然|还)?同时挥了?挥?手了?')
_STILL = re.compile(rf'(?:我?还没有?(?:等|接)到{_OBJECT}?|我还在等|{_TARGET}还没有?(?:到|出来|来))')
_ARRIVED = re.compile(r'(?:终于|我|刚刚?){0,2}(?P<act>接|等)到' + _TARGET + '?了')
_NO_SIGN = re.compile(r'我?还?没(?:有)?见到' + _TARGET + '?')
_CAME = re.compile(rf'(?:{_TARGET}(?:刚刚?|终于)?(?:到|出来|来)|我?(?:终于)?见到{_OBJECT}?)了')
_FIX = r'(?:(?:我?说反了|不对)[，,。. ]*)?'
_INSTEAD = re.compile(_FIX + rf'(?:是{_TARGET}来接我的?|来接我的是(?P<arrival>{CONTACT}|[他她]))')
_OUT_INSTEAD = re.compile(_FIX + '是我去接' + _TARGET + '的?')
_INVITE = re.compile(r'(?:那|小八|[，, ]){0,4}你也?(?:要不要|要)?(?:跟我|和我)?(?:一起)?(?:来接我|来|去)吗?')
_ALONE = re.compile(r'(?:那|还是)?我(?:自己|一个人)去')
_HOME = re.compile(r'(?:等一下[，,。 ]*)?我还没(?:有)?出门')
_IDENTIFY = re.compile(rf'(?:是)?(?P<who>{CONTACT})')
_ASKED = {
    (True, True): re.compile(r'(?:是)?谁来接你(?:的)?'),
    (True, False): re.compile(r'(?:是)?谁在等你'),
    (False, True): re.compile(r'你?(?:去|要去)?接的?是?谁'),
    (False, False): re.compile(r'(?:我猜)?(?:你是?)?在?等(?:的(?:那个人|人)?)?是?谁'),
}
_GREETING = re.compile(r'(?:那)?你猜猜?(?:我们俩?|我俩)(?:见面时)?说了什么')


def greeting_guess(line):
    return bool(len(line) <= 38 and _GREETING.fullmatch(line.strip().rstrip('？?！!。.呢呀啊嘛吧~～ ')))


def _identify(event, line, last_reply):
    if event.peer in _ANON and (answer := _IDENTIFY.fullmatch(short_statement(line))):
        asked = _ASKED[event.incoming, event.pickup]
        if asked.fullmatch(last_reply.strip().rstrip('？?。呀啊呢~～ ')):
            return replace(event, person=Contact(contact_name(answer['who'])))
    return None


def _query(line):
    if len(line) > 65:
        return None
    text = line.strip().rstrip('？?！!。.呢呀啊嘛吧~～ ')
    if re.search(r'[?？]|吗[。!！ ]*$', line):
        if done := _DONE.fullmatch(text.rstrip('吗')):
            return 'done', done.groupdict()
    for kind, pattern in _QUESTIONS:
        if match := pattern.fullmatch(text):
            return kind, match.groupdict()
    return None


def _answer(event, query):
    kind, fields = query
    if kind in ('bring', 'together'):
        if not event.place or event.peer in _ANON:
            return ''
        if kind == 'bring':
            return event.peer + '来' + event.place + '接你' if event.incoming and event.pickup else ''
        act, prep = fields['act'], fields['prep']
        if event.incoming or act.startswith('接') != event.pickup:
            return ''
        if act == '接到':
            return '你从' + event.place + '接到了' + event.peer if event.met and prep == '从' else ''
        return '你' + prep + event.place + act + event.peer if prep in ('去', '在') else ''
    if kind == 'done':
        if event.incoming or (fields['act'] == '接') != event.pickup or not event.matches(fields['who']):
            return ''
        if event.met:
            return fields['act'] + '到了'
        if event.state == 'home':
            return '还没出门'
        if event.state == 'missed':
            return '你说没见到'
        return '你还在等' if event.state == 'still' else '我还不知道'
    if kind == 'recipient':
        if event.pickup and event.incoming and event.matches(fields['who']):
            return event.direction
        return ''
    if kind == 'first_wave':
        return '你俩同时挥的手' if event.waved_together else '我还不知道谁先挥手'
    if kind in ('first_seen', 'seen'):
        verb = fields['notice']
        if kind == 'first_seen':
            sight = event.sighting(verb, first=True)
            return sight.tell(verb, True) if sight else '我还不知道谁先' + verb
        if not event.matches(fields['who']):
            return ''
        sight = event.sighting(verb, observer=event.peer if fields['who'] else '你')
        return sight.tell(verb, False) if sight else ''
    if kind == 'place':
        act = fields.get('act')
        if event.incoming and event.pickup and event.place and act == '等' and event.matches(fields['who']):
            return '你提过' + event.place
        if act and (act.startswith('接') != event.pickup or event.incoming or not event.matches(fields['who'])):
            return ''
        return event.place if not event.incoming else ''
    if event.peer in _ANON:
        return ''
    if kind == ('pickup' if event.pickup else 'waiting'):
        return event.direction
    if kind == 'wait' and not event.incoming and (not event.pickup or event.state == 'still'):
        return event.peer
    if kind == 'outgoing' and not event.incoming and not event.pickup and event.state in ('waiting', 'still', 'nearby'):
        return '你说的是在等' + event.peer
    if kind == 'incoming' and event.incoming and event.pickup:
        return event.direction
    if kind == 'outgoing' and not event.incoming and event.pickup:
        return event.peer
    return ''


def _detail(line):
    if len(line) <= 40 and (invite := _INVITE.fullmatch(line.strip().rstrip('？?！!。.呢啊呀~～ '))):
        return invite
    text = short_statement(line).rstrip('.')
    if text:
        return (_SEEN.fullmatch(text) or _BOTH.fullmatch(text) or _WAVE.fullmatch(text) or _UNSURE.fullmatch(text)
                or _STILL.fullmatch(text) or _ARRIVED.fullmatch(text)
                or _NO_SIGN.fullmatch(text) or _CAME.fullmatch(text)
                or _INSTEAD.fullmatch(text) or _OUT_INSTEAD.fullmatch(text)
                or _ALONE.fullmatch(text) or _HOME.fullmatch(text))


def _advance(event, detail):
    if detail.re is _UNSURE:
        valid = tuple(s for s in event.sights if not s.same_action(detail['notice']))
        return replace(event, sights=valid)
    if detail.re in (_BOTH, _SEEN, _WAVE, _CAME) and not event.met:
        # Seeing someone can end a wait without confirming the pickup.
        event = replace(event, state='nearby')
    if detail.re is _BOTH:
        seen = Sighting('你', event.peer, detail['notice'], False, True)
        return replace(event, sights=event.sights + (seen,))
    if detail.re is _SEEN:
        observer, other = detail['observer'], detail['other']
        if (observer == '我') == (other == '我'):
            return None
        if not event.matches(other if observer == '我' else observer):
            return None
        a, b = ('你', event.peer) if observer == '我' else (event.peer, '你')
        seen = Sighting(a, b, detail['notice'], bool(detail['first']))
        return replace(event, sights=event.sights + (seen,))
    if detail.re is _WAVE:
        return replace(event, waved_together=True)
    if detail.re is _CAME:
        return event if event.matches(detail['who'] or detail['object']) else None
    if detail.re in (_INSTEAD, _OUT_INSTEAD):
        incoming = detail.re is _INSTEAD
        if event.pickup and incoming != event.incoming and event.matches(detail['who'] or detail['arrival']):
            return replace(event, incoming=incoming)
        return None
    if not event.met and detail.re is _INVITE:
        return event
    if event.met or event.incoming:
        return None
    if detail.re is _ALONE:
        return event
    if detail.re is _NO_SIGN:
        return replace(event, state='missed') if event.matches(detail['who']) else None
    if detail.re is _HOME:
        return replace(event, state='home', sights=(), waved_together=False)
    if detail.re is _STILL:
        if not event.matches(detail['who'] or detail['object']):
            return None
        return replace(event, state='still')
    if (detail['act'] == '接') == event.pickup and event.matches(detail['who']):
        return replace(event, state='met')
    return None


def _start(line):
    if '等' not in line and '接' not in line:
        return None, None
    text = short_statement(line).rstrip('.')
    event = _LEAVING.match(text) or _INCOMING.match(text)
    if not event or not (start := _meeting(event)):
        return None, None
    if event.end() == len(text):
        return start, None
    # Keep a single message atomic. Neither half alone establishes a new meeting.
    detail = _detail(text[event.end():].lstrip('，,。. '))
    if detail and detail.re in (_STILL, _NO_SIGN, _CAME, _ARRIVED, _SEEN, _WAVE, _BOTH):
        return _advance(start, detail), detail
    return None, None


def _next(event, line, last_reply, reply):
    if event and (detail := _detail(line)) and (now := _advance(event, detail)):
        return now
    start, _ = _start(line)
    if start:
        return start
    if not event:
        return None
    if query := _query(line):
        return event if _answer(event, query) else None
    if named := _identify(event, line, last_reply):
        return named
    if event.met and greeting_guess(line):
        return event
    if game := spotting_question(line):
        pick, _ = spotting_turn(game, event, last_reply, reply)
        return replace(event, pick=pick) if pick else None
    if (person := contact_step(line, event.person)) and person.name == event.peer:
        return replace(event, person=person)
    return None


def recent_meeting(previous, replies):
    """Replies can resolve the assistant's own question or guess, never supply the outcome."""
    event = None
    for i, line in enumerate(previous):
        if in_script(previous[max(0, i-1):i]):
            event = None
        else:
            event = _next(event, line, replies[i-1] if i else '', replies[i])
    return event


def waiting_at_cinema(line):
    """A short detour about posters can happen while waiting for somebody."""
    if '院门口' in line:
        start, _ = _start(line)
        if start and not (start.incoming or start.pickup or start.met) and start.state == 'waiting':
            return start.person
    return None


def meeting_followup(question):
    return bool(_query(question) or _detail(question) or spotting_question(question) or greeting_guess(question)
                or _IDENTIFY.fullmatch(short_statement(question)) or contact_followup(question))


def meeting_turn(question, previous, replies, *, can_ask, last_reply):
    if in_script(previous[-1:]):
        return '', {}
    start, update = _start(question)
    if start and update:
        return _detail_reply(start, update)
    if not meeting_followup(question):
        return (_opening(start, can_ask), {}) if start else ('', {})
    before = recent_meeting(previous, replies)
    if before and (query := _query(question)):
        if answer := _answer(before, query):
            if query[0] == 'place' and answer == before.place:
                return f'只回答他刚才说过的地点。只说“{answer}”。', {}
            if answer == before.peer:
                return person_answer(answer), {}
            return f'你在听他讲这次见面。直接回答听众的问题。只说“{answer}”。', {}
    if before and (now := _identify(before, question, last_reply)):
        return f'他刚说清那个人是谁了。轻声应一句“原来是{now.peer}呀”，不追问。', {}
    if before and before.met and greeting_guess(question):
        return '他请你猜他们俩见面打招呼的第一句话。只猜“我猜是等很久了吧”，不讲经过。', {}
    if before and (game := spotting_question(question)):
        return spotting_turn(game, before, last_reply)[1], {}
    if before and (detail := _detail(question)) and (now := _advance(before, detail)):
        return _detail_reply(now, detail)
    if start:
        return _opening(start, can_ask), {}
    if contact_followup(question):
        prior = before.person if before else described_contact(previous)
        return contact_turn(question, prior, last_reply)
    return '', {}


def _detail_reply(now, detail):
    if detail.re in (_INSTEAD, _OUT_INSTEAD):
        return f'他刚把接人的方向说正了。只说“哦，是{now.direction}呀”。', {}
    if detail.re is _INVITE:
        return '他问你能不能到现场。你只能在屏幕这边陪他聊。只说“我去不了，可以在这儿陪你聊”。', {}
    if detail.re is _ALONE:
        return '他打算一个人去。只说“好呀，你自己去，回头聊”。', {}
    if detail.re is _HOME:
        return '他还没出门。只说“原来还没出门呀”。', {}
    if detail.re is _NO_SIGN:
        return '他刚刚说没见到人。只答“嗯，你接着说”。', {}
    if detail.re is _UNSURE:
        return '他收回了先后顺序。只说“好，先后就不算了”。', {}
    if detail.re is _CAME:
        return '他刚跟你说等的人出现了。你也替他高兴。只说“啊，来了就好”。', {}
    if detail.re is _STILL:
        return '他还在等人。你想陪他打发这几分钟。用“那我”开头，直接告诉他你陪他等，十来个字，不追问。', {}
    if detail.re is _ARRIVED:
        result = '接到了' if now.pickup else '等到了'
        return f'他{result}人。你也替他们高兴。用“你俩”起头，说见着面真好，十来个字，不追问。', {}
    if detail.re is _WAVE:
        cue = '这次挥手也太有默契了。只说“这默契，给你俩满分”，不追问。'
        return cue, {'刚见面时': '你俩同时挥手'}
    sight = now.sights[-1]
    fact = sight.tell(sight.verb, sight.first)
    pick = now.pick
    if sight.simultaneous:
        cue = '他俩同时发现了对方。你觉得这么默契，得算平手了。只说这个意思，不追问。'
    elif sight.first and pick and pick.person and sight.same_action(pick.verb):
        if pick.person == sight.observer:
            cue = '他刚揭晓结果。你押对了，有点小得意。只说“嘿，我猜中啦”，不追问。'
        else:
            cue = '他刚揭晓找人比赛的结果。你猜错了，有点不甘心。用“这回”开头，笑着认输，不追问。'
    elif sight.first or detail['quick']:
        who = sight.observer if sight.observer in ('你', '他', '她') else '你' + sight.observer
        cue = f'直接对他说话。用“{who}眼睛”开头，只夸眼力。十个字以内，不追问。'
    elif sight.verb == '认出' and sight.other == '你':
        cue = '他说对方认出了他。换成你，被人认出来会很开心。只说自己的感受，用“换成我”开头，不追问。'
    else:
        cue = '他说到两个人见面时。换成你会先笑还是先招手？只说你自己，十来个字，不追问。'
    return cue, {'刚见面时': fact}
