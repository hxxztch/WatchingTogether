"""A listener describing a goodbye, and a hypothetical line from Yachiyo."""
import re
from typing import NamedTuple


_MOMENT = re.compile(r'你(?:也|以前|自己)?(?:有没有过|有过|会不会也有|有没有)(?:这|那)种(?:时候|感觉|情况)(?:吗)?')
_OPEN = re.compile(r'(?:我|忽然|突然|还|有个|想){0,3}(?:有个问题想问你|问你个问题|想问你件事|问你一?件事)')
_WORDS = re.compile(r'(?:我|本来|明明|心里|有|想|想好|准备|提前|已经|了){1,6}'
                    r'(?:好多|很多|一大堆|一肚子|一堆|一大串)(?:话|想说的话)(?:想说|要说)?')
_STUCK = re.compile(r'(?:可|可是|但是|结果|可是等|等到|等|一|真|真到|两个人|[，, ]){0,5}'
                    r'(?:见了?面|见到面|面对面|见到本人)(?:的?时候)?[，, ]*'
                    r'(?:却|反而|就|我){0,3}(?:(?:一?句话?|一个字|什么)(?:都|也)?)?'
                    r'(?:说不出来|说不出口|开不了口|没有?说出来|没说出口)(?:了)?')
_PEER = r'(?:朋友|同桌|同学|室友|姐姐?|哥哥?|妹妹?|弟弟?)'
_STATION = r'(?:车站|火车站|高铁站|机场|码头)'
_VISIT = re.compile(
    rf'(?:我|昨天|前天|今天|刚刚?|早上|晚上|下午|昨晚){{1,4}}(?:去|(?:去|到){_STATION})?'
    rf'(?:(?:给|为)(?:我的?)?(?P<visitor>{_PEER})(?:送行|送别)'
    rf'|送了?(?:我的?)?(?P<rider>{_PEER})(?:(?:去了?|到){_STATION}|上了?车|去坐(?:火车|高铁|飞机))?)'
    r'(?:回来)?了?')
_EMPTY = re.compile(
    rf'我?刚?送走了?(?:我的?)?{_PEER}(?:以后|之后|后)?[，, ]*'
    rf'(?:站台|候车室|{_STATION})(?:一下子?|突然|忽然)?就?(?:空了|安静下来了?)')
_MEANT = re.compile(r'我?(?:(?:本来|原来|原本|一开始)(?:想|打算|是想|准备)|本想着)说(?:一?句)?[，,：: ]*'
                    r'(?P<words>路上小心|一路顺风|一路平安|再见|回头见|常联系|“[^“”\r\n]{1,36}”|「[^「」\r\n]{1,36}」|"[^"\r\n]{1,36}")')
_BRIDGE = re.compile(r'(?:结果呢?|到最后|最后呢?|话到嘴边|见了面|可是|后来呢?)')
_SAID = re.compile(r'(?:我|就|只|结果|后来|却|只好|最后|[，, ]){0,5}(?:只?说|讲|冒出)(?:了)?(?:一?句)?[，,：: ]*'
                   r'(?P<quote>“[^“”\r\n]{1,36}”|「[^「」\r\n]{1,36}」|"[^"\r\n]{1,36}")')
_REPLIED = re.compile(r'(?:他|她|朋友|对方|我朋友)(?:只|就|也)?(?:回|说)(?:了句?|了一句)?[，,：: ]*'
                      r'(?:“[嗯好行]+[的呀啊啦。!！]*”|「[嗯好行]+[的呀啊啦。!！]*」|"[嗯好行]+[的呀啊啦。!！]*")')
_OWN = re.compile(r'(?:要是你|如果你|你要是|你如果|换你|换成你|你)(?:也|自己)?(?:去|要去|来)?'
                  r'(?:送朋友|给朋友送行|去送同学|送同学|送朋友去车站)(?:的?时候)?[，, ]*'
                  r'你?(?:自己)?(?:想|会|打算|会想)(?:对[他她]|跟[他她])?(?:说|讲)(?:什么|哪一?句|点什么)')
_REPEAT = re.compile(r'(?:那|我|只|就|这次|想|还|最|[，, ]){0,7}听你(?:自己|亲口)?(?:会|想|要)?[说讲]的(?:那|这)?一?句(?:话)?')
_FEW = re.compile(r'(?:你觉得)?我(?:当时|刚才)?(?:是不是|会不会)?(?:当时|刚才)?[说讲]得(?:有点|太|有点儿|有些|是不是有点)少(?:了)?(?:吗)?')
_ASK = re.compile(r'(?:那|所以|当时|刚才|我|你还记得|[，, ]){0,6}(?:'
                  r'(?P<when>本来|原本|一开始|最后|后来|实际|到底)'
                  r'我?(?:(?P<intention>想|打算|准备)|就|只|真的)?说(?:的|了|的是)?(?:什么|哪一?句)话?(?:来着|吗)?'
                  r'|(?P<draft>在?(?:心|肚子|脑子)里打(?:好|过|了)?(?:草稿|腹稿)的那句话?[，, ]*你还?记得吗?)'
                  r'|哪一?句话?才?是我?(?:真的?|实际|最后)?说出口(?:了|的)?)')
_SMALL = re.compile(
    r'(?:(?:到家|到站|到地方|下了?车|到了)(?:了|以后|那天)?[，, ]*(?:记得|别忘了|一定要)?'
    r'(?:告诉我(?:一下|一声)?|给我(?:发|回)(?:一?[个条])?(?:消息|短信)|给我打一?个?电话|(?:跟我|和我)?说一?声|报(?:一?[个声])?平安)'
    r'|路上(?:小心|注意安全|慢点)|一路(?:平安|顺风)|保重|常联系|回头见)[呀啊哦吧呢。!！~～ ]*')
_MEALS = re.compile(r'(?:记得|别忘了|别忘记|一定要)(?:好好|按时)?吃饭[呀啊哦吧呢。!！~～ ]*')


def _beat(raw):
    if not raw or len(raw) > 80:
        return None
    text = raw.strip().rstrip('。！？!?呀啊呢啦吧嘛~～ ')
    for kind in (_MOMENT, _FEW, _OWN, _REPEAT, _ASK):
        if hit := kind.fullmatch(text):
            return hit
    if re.search(r'[?？\r\n]', raw):
        return None
    for kind in (_WORDS, _STUCK, _VISIT, _EMPTY, _MEANT, _BRIDGE, _SAID, _REPLIED):
        if hit := kind.fullmatch(text):
            return hit
    return None


def intended_farewell(plain):
    return bool(_MEANT.fullmatch(plain))


def _peer(visit):
    name = visit['visitor'] or visit['rider']
    return name * 2 if name in ('哥', '姐', '弟', '妹') else name


def leaving_person(plain):
    """Only the named relative or friend in a first-person account."""
    visit = _VISIT.fullmatch(plain)
    return _peer(visit) if visit else ''


def goodbye_followup(text):
    hit = _beat(text)
    return bool(hit and hit.re in (_MOMENT, _WORDS, _STUCK, _OWN, _REPEAT, _ASK, _FEW, _SAID, _REPLIED))


class _Goodbye(NamedTuple):
    peer: str = ''
    intended: str = ''
    spoken: str = ''


def _before(previous):
    intended = spoken = ''
    for raw in reversed(previous[-8:]):
        item = _beat(raw)
        if not item:
            break
        if item.re is _VISIT:
            return _Goodbye(_peer(item), intended, spoken)
        if item.re is _MEANT and not intended:
            words = item['words']
            intended = words[1:-1] if words[0] in '“「"' else words
        elif item.re is _SAID and not spoken and not intended:
            spoken = item['quote'][1:-1]
        elif item.re not in (_BRIDGE, _REPLIED, _ASK, _FEW):
            break
    return _Goodbye()


def farewell_reaction(parts):
    """React to what was said, never to a draft or a reply from the traveller."""
    story = _before(parts)
    if not (_SMALL.fullmatch(story.spoken) or _MEALS.fullmatch(story.spoken)):
        return '', {}
    cue = (f'他讲完了，轮到你了。他临别时叮嘱了{story.peer}。你很喜欢他这样惦记{story.peer}。'
           '只说喜欢的这点，用“我喜欢你”起头，十来个字。')
    return cue, {'听众告别时说的': story.spoken}


def goodbye_turn(question, previous, *, can_ask):
    item = _beat(question)
    if not item:
        return '', {}
    kind = item.re
    last = _beat(previous[-1]) if previous else None
    if kind is _EMPTY:
        return '人走之后，他一下子注意到了那里的变化。用“一个人”开头，感叹只走了一个人，周围就变了。十几个字。', {}
    if kind is _VISIT and not previous:
        if can_ask:
            if '上车' in question or '上了车' in question:
                return '听众刚说去送行。你在意临别那一刻。只问一句他们有没有说上话，用“你们”起头，七八个字。', {}
            return '听众刚说去送行。你在意临别那一刻。用“你们”开头，只问一句怎么道别的，七个字。', {}
        return '听众刚说去送行。走的是对方。只轻声告诉他你在听，四个字。', {}
    if kind is _MEANT and last and last.re is _VISIT:
        if can_ask:
            return '这是他送行前想好的话。还没讲到开口的那一刻。只问一句“最后怎么说的”。', {}
        return '这是他送行前想好的话。他还没说完。只用“我在听”起头，四个字。', {}
    if kind is _SAID:
        story = _before(previous)
        if story.intended and not story.spoken:
            line = item['quote'][1:-1]
            if _SMALL.fullmatch(line) or _MEALS.fullmatch(line):
                return ('他讲到了送别时实际说的那句话。那是他对别人说的。'
                        f'你听得出他对{story.peer}的关心。用“你”开头说他惦记着{story.peer}，八个字。'), {}
            return '他讲到了送别时实际说的那句话。那是他对别人说的。你在听，只回一个语气词。', {}
    if kind is _REPLIED and _before(previous).spoken:
        return '他送别的人回了话。你听见了。用“这样”开头，轻声应几个字，不猜对方的心情。', {}
    if kind is _MOMENT and (not previous or _OPEN.fullmatch(previous[-1].strip('。！？?!呀啊呢啦吧嘛~～ '))):
        if can_ask:
            return '他还没说是哪种时候。只问是哪种时候。就问这四个字。', {}
        return '他还没说是哪种时候。你好奇地听着，只说你在听。', {}
    if kind is _WORDS and last and last.re is _MOMENT:
        return '他的话留了一半。还在讲是哪种时候。短短应一声等下文。', {}
    if kind is _STUCK and last and last.re is _WORDS:
        return '你能懂。开口有时候很难。只说这点，用“嗯”开头，十来个字。', {}
    if kind is _REPEAT and last and last.re is _OWN:
        return '他想听你送别朋友会说的那句话。这次说一句更像你才会说的话。下次见面还得一起唱歌呢。直接对将要出发的朋友说，十几个字。', {}
    if kind is _OWN:
        return ('他想听你送别朋友会说的那句话。想象现在朋友就要出发了。直接对朋友说一句你最想说的话。'
                '是设想，没有上次送行的回忆。'), {}
    if kind not in (_ASK, _FEW):
        return '', {}
    story = _before(previous)
    if kind is _ASK:
        planned = bool(item['draft']) or item['when'] in ('本来', '原本', '一开始')
        if item['when'] and planned != bool(item['intention']):
            return '', {}
        line = story.intended if planned else story.spoken
        if line:
            label = '本来想说的' if planned else '实际说出口的'
            return '他问的是' + label + '那句。只说那句原话。', {label: line}
    elif _SMALL.fullmatch(story.spoken):
        return ('他担心说少了。送行时他只说了这一句。你听得出他很关心那位朋友。用“哪儿少了”起头，只说你的感受。',
                {'听众告别时说的': story.spoken})
    return '', {}
