"""A short bet on who notices whom. Only score a visible, unambiguous pick."""
import re
from typing import NamedTuple


class Sighting(NamedTuple):
    observer: str
    other: str
    verb: str
    first: bool
    simultaneous: bool = False

    def same_action(self, verb):
        return _same(self.verb, verb)

    def tell(self, verb, first):
        if self.simultaneous:
            return '你俩同时' + verb + '了对方'
        return self.observer + ('先' if first else '') + verb + self.other


class Pick(NamedTuple):
    verb: str
    person: str

    def recall(self):
        subject = self.person if self.person in ('你', '他', '她') else '你' + self.person
        return '我押的是' + subject if self.person else '我刚才没说清楚'


_ASK = re.compile(
    r'(?:好啊|那|所以|小八|[，, ]){0,4}你(?:(?:赌|押|猜)(?:哪一个|哪个|谁)?|'
    r'(?:觉得|猜猜|猜)谁会?先(?P<verb>认出|看到|看见)谁)')
_OFFER = re.compile(r'(?:你猜猜?|要不要赌赌?|来猜猜?|咱们猜猜?)[，, ]?谁会?先(认出|看见|看到)谁')
_FOLLOW = (
    ('why', r'(?:凭什么|为什么)(?:押|赌|猜)(?P<who>我|她|他)|你怎么知道的'),
    ('agreed', r'我也(?:这么|这样)(?:觉得|想)'),
    ('claimed', r'你猜(?:错|对|中)了?'),
    ('waiting', r'我还没(?:有)?告诉你(?:答案|结果)'),
    ('recall', r'你(?:刚才|刚刚)?(?:押|赌|猜)的?是?了?谁(?:来着)?'),
    ('won', r'谁赢了?'),
    ('right', r'你(?:刚才|刚刚|一开始)?猜(?:对|中)了?(?:没有|没|吗)?'),
)
_REPLY = re.compile(
    r'(?:那|嗯|当然|好|[，, ]){0,4}我(?:押|赌|猜)(?:是)?(?P<actor>[\u4e00-\u9fff]{1,5}?)'
    r'(?:会?先(?P<verb>认出|看到|看见)(?P<other>[\u4e00-\u9fff]{1,5}))?')
_AFTER = tuple((kind, re.compile(r'(?:那|所以|这次|[，, ]){0,4}' + '(?:' + pattern + ')')) for kind, pattern in _FOLLOW)


def _bare(text):
    return text.strip().rstrip('？?。！!啊呀啦嘛呢~～ ') if len(text) <= 48 else ''


def spotting_question(text):
    plain = _bare(text)
    if ask := _ASK.fullmatch(plain):
        return 'ask', ask['verb']
    for kind, pattern in _AFTER:
        if kind == 'claimed' and ('?' in text or '？' in text):
            continue
        if match := pattern.fullmatch(plain):
            return kind, match.groupdict().get('who')
    return None


def _known(actor, event):
    if actor == '你':
        return '你'
    if not actor.startswith('我') and event.matches(re.sub('^你的?', '', actor)):
        return event.peer
    return ''


def _same(first, second):
    return (first == '认出') == (second == '认出')


def _pick(reply, event, verb):
    match = _REPLY.fullmatch(_bare(reply))
    if not match or '？' in reply or '?' in reply:
        return ''
    actor = _known(match['actor'], event)
    if match['verb']:
        other = _known(match['other'], event)
        if not other or actor == other or not _same(match['verb'], verb):
            return ''
    return actor


def _result(event, kind):
    pick = event.pick
    sight = event.sighting(pick.verb, first=True)
    if kind == 'recall':
        return pick.recall()
    if not sight:
        return '我还不知道'
    if sight.simultaneous:
        return '平手'
    if kind == 'won':
        return sight.observer + '赢了'
    if not pick.person:
        return '我刚才没说清楚'
    return '我猜对了' if pick.person == sight.observer else '我猜错了'


def spotting_turn(question, event, last_reply, reply=''):
    """When replaying, reply is paired with the invitation, never a later answer."""
    kind, detail = question
    pick = event.pick
    if kind == 'ask':
        if event.sights or event.met or event.peer in ('一个人', '有人'):
            return None, ''
        offer = _OFFER.fullmatch(_bare(last_reply))
        verb = detail or (offer and offer[1])
        if not verb:
            return None, ''
        name = event.peer
        cue = (f'他邀你猜谁先{verb}谁。你想跟他玩。只在“你”和“{name}”里押一个。'
               '用“我押”起头，只说你押谁。')
        return Pick(verb, _pick(reply, event, verb)), cue
    if not pick:
        return None, ''
    if kind == 'why':
        if detail and detail != '我' and not event.matches(detail):
            return None, ''
        if not pick.person:
            return pick, '你上一句没给出明确的猜测。只说“我没说清楚”。'
        if detail and pick.person != ('你' if detail == '我' else event.peer):
            return pick, f'他记错了你猜的人。只说“{pick.recall()}呀”。'
        return pick, '他问你怎么选的。你承认自己没把握，靠直觉猜的。只说“凭直觉”这点，六个字。'
    if kind == 'agreed':
        return pick, '他和你猜的一样。你很开心。只说“嘿，咱俩想到一块去了”。'
    if kind == 'claimed':
        return pick, '他先说你猜得怎样，没说谁先。只说“快，我等你揭晓呢”。'
    if kind == 'waiting':
        return pick, '他还没说结果。只说“那我等你揭晓”。'
    return pick, f'他在问刚才这次竞猜。直接回答听众的问题。只说“{_result(event, kind)}”。'
