"""Who came in first, and what happened next in a rehearsal the listener described."""
from dataclasses import dataclass
import re
from typing import Optional

from app.ai_sharing import ListenerFact
from app.ai_support import ACTION_QUERY


_SINGER = r'(?:我|后排|前排|旁边的人|同桌|朋友|领唱|大家)'
_OFFSET = r'(?:半|一|两|二|三|四|[1-4])拍'
_OPEN = re.compile(
    rf'(?:今天|昨天|刚才|这次|刚刚)?(?P<setting>合唱排练|合唱|排练|彩排|练歌|唱歌)?(?:的时候|时|那会儿)?[，, ]*'
    rf'(?P<who>{_SINGER})(?:自己|刚才|今天|这次|一不小心)?(?:比(?:大家|别人|其他人|我|同伴))?'
    rf'(?P<how>先唱|早唱|抢唱|唱早|进早|早进|抢|晚唱|唱晚|进晚|晚进|唱慢|慢|快)了?(?P<beat>{_OFFSET})?了?')
_FOLLOW = re.compile(rf'(?P<next>{_SINGER})(?:也|还|都|竟然|又|居然){{0,3}}跟着(?P<lead>{_SINGER})'
                     r'(?P<how>进早|唱早|进晚|唱晚|抢拍|唱|进)了')
_SUSPENSE = re.compile(r'(?:那|然后|结果)?你猜(?:猜)?(?:后来)?怎么着')
_NERVES = re.compile(r'我(?:当时|一下子|那时候|那会儿)?(?:有点|有点儿|有些|有一点|一下子|特别)?(?:慌|慌张|紧张)了?')
_POSSIBLE = re.compile(r'你(?:自己|也|有时候|偶尔){0,2}(?:会不会|会)(?:也)?(?:唱早|唱晚|进早|进晚|抢拍|抢半拍|慢半拍)(?:吗|呀|啊)?')
_WHAT_IF = re.compile(r'(?:真|要是|如果)?(?:碰上|遇到)(?:这种事|了|这样的情况)?[，, ]*你(?:自己)?会怎么(?:做|办)')
_KEPT = re.compile(r'(?:这次|这回|然后|后来|当时)?我(?:后来|最后|还是|竟然|忍住|忍住了|硬是|也){0,3}'
                   r'(?:没(?:有)?停(?:下来)?|接着唱(?:下去)?了|继续唱了|坚持唱完了)')
_STOPPED = re.compile(r'(?:这次|这回|后来|当时)?我(?:后来|最后|还是)?停(?:了下来|了|下来)(?:重唱了|一下|了)?')
_TOGETHER = re.compile(r'(?:后来|结果|最后|然后)?(?:大家|我们|大伙儿)(?:又|终于|也|都|一起){0,3}'
                       r'(?:合上|对上拍子?|跟上拍子?|唱齐|唱到一起|合到一起|回到同一拍)了')
_FIRST = re.compile(
    rf'(?:刚才|当时|那次)?(?:是?谁(?:最先|先)(?:唱早|唱晚|抢拍|进早|进晚|唱|进来)(?:了|的)?'
    rf'|(?:最先|先)(?:唱早|抢拍|唱晚|进早|进晚|唱|进来)的是(?:谁|(?P<a>{_SINGER})[，, ]*还是(?P<b>{_SINGER})))'
    r'(?:来着|啊|呢)?')
_HOW_MUCH = re.compile(r'我(?:刚才|当时)?(?:比(?:别人|大家))?(?:先唱|早唱|唱早|抢|晚唱|唱晚|进早|进晚|慢|快)了?(?:几|多少)拍(?:来着|呢)?')
_DID_STOP = re.compile(r'(?:刚才|当时)?我(?:当时|刚才|那次|后来|最后)?'
                       r'(?:有没有停(?:过|下来)?|有?停(?:了|下来|过)?(?:吗|了没|没有|没))')
_PROUD = re.compile(r'(?:其实|现在想想)?我(?:还|倒|也|自己|挺|有点|有些){0,4}得意的?')
_PRAISE = re.compile(r'(?:就|那|你)?夸我(?:一?句|一下)(?:就行|就好)?(?:[，, ]*别(?:夸大|说太多|太夸张|夸过头)了?)?')
_LINKS = (_FOLLOW, _SUSPENSE, _NERVES, _POSSIBLE, _WHAT_IF, _KEPT, _STOPPED, _TOGETHER,
          _FIRST, _HOW_MUCH, _DID_STOP, _PROUD, _PRAISE)


def _meaning(raw):
    if len(raw) > 66:
        return None
    text = raw.strip().rstrip('。！？?!～~…呀啊 ')
    asking = raw.rstrip().endswith(('？', '?'))
    if not asking and (first := _OPEN.fullmatch(text)):
        if (first['setting'] or '唱' in first['how']) and (first['beat'] or '早' in text or '晚' in text):
            return first
    for pattern in _LINKS:
        if asking and pattern in (_FOLLOW, _NERVES, _KEPT, _STOPPED, _TOGETHER, _PROUD):
            continue
        if match := pattern.fullmatch(text):
            return match
    return ACTION_QUERY.fullmatch(raw.strip())


def rehearsal_followup(question):
    return bool(_meaning(question))


def _late(word):
    return '晚' in word or '慢' in word


@dataclass
class _Rehearsal:
    first: str = ''
    beat: str = ''
    late: bool = False
    follower: str = ''
    continued: Optional[bool] = None
    together: bool = False
    mentioned_song: bool = False

    def follows(self, match):
        return (self.first == match['lead'] and match['next'] != self.first
                and (match['how'] in ('唱', '进') or self.late == _late(match['how'])))

    @property
    def event(self):
        return ('唱晚了' if self.late else '唱早了') + self.beat


def _recent(previous):
    state = _Rehearsal()
    for raw in previous:
        item = _meaning(raw)
        if not item:
            state = _Rehearsal()
        elif item.re is _OPEN:
            state = _Rehearsal(item['who'], item['beat'] or '', _late(item['how']), mentioned_song=True)
        elif item.re is _FOLLOW:
            if state.follows(item):
                state.follower = item['next']
            else:
                state = _Rehearsal()
        elif item.re in (_KEPT, _STOPPED):
            state.continued = item.re is _KEPT
            state.together = False
        elif item.re is _TOGETHER:
            state.together = True
        elif item.re is _FIRST and '唱' in item[0]:
            state.mentioned_song = True
    return state


def rehearsal_turn(question, previous, *, can_ask):
    item = _meaning(question)
    if not item:
        return ''
    kind = item.re
    if kind is _OPEN:
        who = '听众自己' if item['who'] == '我' else item['who']
        when = '唱晚了' if _late(item['how']) else '唱早了'
        if can_ask:
            return ListenerFact('他刚才说', question, who + when + (item['beat'] or '') + '。'
                                '你只想听下文，直接问他接下来呢。')
        return who + when + (item['beat'] or '') + '。短短感叹一下，等他接着说。'
    state = _recent(previous)
    if kind is _POSSIBLE:
        cue = '现在聊的是合唱里的抢拍。你太兴奋时也可能抢拍。只说这种可能，不讲故事。'
        late = _late(item[0])
        if late:
            cue = '他问的是唱歌时没跟上拍子。你也可能晚一点进。只说这种可能，不讲故事。'
        if state.first == '我' and state.late == late:
            return ListenerFact('听众在排练时', state.event, cue)
        return cue
    if kind is _PRAISE and state.continued and state.together and state.mentioned_song:
        return '他没停，后来又跟大家唱齐了。只夸他把节奏找回来了。轻轻一句，别夸唱功。'
    if not state.first:
        return ''
    if kind is _SUSPENSE:
        return '他正要讲排练的下文。你很想听。短短应一声，别抢先猜。'
    if kind is _FOLLOW and state.follows(item):
        if state.first == '我':
            return ListenerFact('跟着听众' + ('唱晚' if state.late else '唱早') + '的是', item['next'],
                                '他先唱，' + item['next'] + '跟着他唱。只感叹' + item['next'] + '居然跟上了。')
        if item['next'] == '我':
            return '听众跟上了' + state.first + '的节奏。只感叹他被带进去了。'
        return item['next'] + '跟着' + state.first + '开口了。只感叹他们俩的默契。'
    if kind is _NERVES:
        cue = '他当时有点慌，换了你你也会慌。只说你也会。'
        return ListenerFact('听众在排练时', state.event, cue) if state.first == '我' else cue
    if kind is _WHAT_IF or (kind is ACTION_QUERY and item['self']):
        return '他问假如你合唱时没对上拍子。你会先听大家的节奏，再跟上去。只说你会怎么做。'
    if kind is _KEPT:
        return '能稳住，继续唱，很厉害。只夸他没有停下来。'
    if kind is _STOPPED:
        return '他唱到这里先停了下来。短短接住这一停，别替他编后续。'
    if kind is _TOGETHER:
        return '听到他讲大家终于又唱齐了，你也松了口气。轻快感叹一句。'
    if kind in (_FIRST, _HOW_MUCH):
        if state.late != _late(item[0]) and (kind is _HOW_MUCH or state.late or '晚' in item[0]):
            return ''
        if kind is _HOW_MUCH:
            if state.first == '我' and state.beat:
                direction = '唱晚了' if state.late else '唱早了'
                return ListenerFact('听众' + direction, state.beat,
                                    '你记得他' + state.event + '。只说差了多少。')
            return ''
        if item['a'] and {item['a'], item['b']} != {state.first, state.follower}:
            return ''
        if state.first == '我':
            return '他问是谁先唱。是听众本人先唱的。直接对他说，用“你”起头，几个字。'
        return '他问是谁先唱。只回答先唱的是' + state.first + '。'
    if kind is _DID_STOP and state.continued is not None:
        what = '没停' if state.continued else '停了'
        return ListenerFact('听众当时', what, '他自己提过这件事。回答他' + what + '。短短三个字。')
    if kind is _PROUD and state.continued and state.together:
        return '他为自己刚才稳住了而得意。你也替他开心。十来个字。'
    return ''
