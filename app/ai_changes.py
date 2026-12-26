"""A preference at one time does not establish a preference at another.

Resolve only a listener's own dated remarks. A classmate's reaction may
explain a contrast, but never becomes evidence for either time period.
"""
from dataclasses import dataclass
import re

from app.ai_persona import listening_context
from app.ai_sharing import ListenerFact
from app.ai_turn import QUOTED_SPEECH


_BEFORE = ('小时候', '以前', '从前', '过去', '原先', '之前', '平时')
_LATER = ('现在', '今天', '最近', '长大后', '长大以后')
_WHEN = '(?:' + '|'.join(_BEFORE + _LATER) + ')'
_ITEM = (r'(?:下雨天?|下雪天?|下雨的声音|雨声|雪天|雨天|打雷|雷声|晴天|阴天|刮风|夏天|冬天|秋天|春天|'
         r'早起|爬山|跑步|游泳|坐过山车|过山车|看恐怖片|吃辣|吃香菜|香菜)')
_STANCE = r'(?:不喜欢|不怕|喜欢|害怕|讨厌|怕)'
_DEGREE = r'(?:有一?点|很|最|特别|非常|相当|挺|有些|超级)?'
_SHIFT = r'(?:可|但|但是|其实|不过|可是|结果|[，, ]){0,3}'
_OWN = re.compile(
    _SHIFT + r'(?P<me>我)?(?P<when>' + _WHEN + r')(?P<self>我)?'
    r'(?:倒是|倒|也|又|反倒|反而|还|却|已经|开始|一直|其实|就|变得){0,4}'
    r'(?P<intensity>' + _DEGREE + r')(?P<feeling>' + _STANCE + r')(?P<item>' + _ITEM + r')?了?')
_PEER = re.compile(
    r'我(?:的)?(?:同桌|朋友|同学|室友|妹妹|弟弟|姐姐|哥哥)(?:倒是|倒|反而|却|也|一直){0,3}'
    + _DEGREE + r'(?P<feeling>' + _STANCE + r')(?P<item>' + _ITEM + r')?的?')
_ASK = re.compile(
    r'(?:那|所以|你还记得|你记得|你记不记得|[，, ]){0,4}(?:我(?P<when>' + _WHEN + r')|(?P<first>' + _WHEN + r')我)'
    r'(?:也|是|是不是|真的|就|还|有点|很){0,3}' + _STANCE + r'(?P<item>' + _ITEM + r')(?:吗|么|嘛)')
_COMPARE = re.compile(
    r'(?P<then>' + _WHEN + r')(?:和|跟)(?P<now>' + _WHEN + r')[，, ]*我对(?P<item>'
    + _ITEM + r')的(?:感觉|看法|印象)(?:是|还|也|都){0,2}一样(?:吗|么)')
_SHORT = re.compile(r'(?:那|那么|[，, ]){0,3}我?(?P<when>' + _WHEN + r')呢')
_HER_VIEW = re.compile(
    r'(?:那|所以|不说我啦?|换|轮到|[，, ]){0,4}(?:你(?:自己)?呢|我(?:想|要)听听?你(?:自己)?的(?:想法|意见|看法))')
_RAIN_DAY = re.compile(
    r'(?:(?:平常|平时|要是|如果|碰上|遇到|在|到了){0,2}(?:下雨天?|雨天)(?:的时候|时)?[，, ]*你|'
    r'你(?:自己|平时|通常|平常|在|遇到){0,2}(?:下雨天?|雨天)(?:的时候|时)?)'
    r'(?:自己|一般|会|都|最|喜欢|想|要|通常){0,4}(?:做|干)(?:什么|点什么|些什么|嘛)')
_READ = r'(?:读书|看书)'
_LISTEN = r'(?:听歌|听音乐)'
_CHOICE = re.compile(
    rf'(?:那[，, ]*)?你(?:自己)?(?:会|想|更想|要)?(?:选|挑)(?:{_READ}还是{_LISTEN}|{_LISTEN}还是{_READ})')
_CHOOSE_AGAIN = re.compile(
    r'(?:(?:别|不要|不用)问我[，, ]*)?我?(?:想|就想)(?:知道|听听?)你自己(?:会)?怎么选')
_REASON = re.compile(r'(?:那|你|[，, ]){0,3}(?:(?:为什么|为啥)(?:会|想)?选(?:它|这个|那个)|理由)')
_SONG_WORDS = r'(?:听(?:一?首|一?点)?(?:歌|音乐)|(?:放|开)(?:个|一?首|点)?歌)'
_BOOK_WORDS = r'(?:看|读|翻)(?:一?本|一?点)?书'
_PICKED = re.compile(
    r'^(?:我|就|选|挑|会|想|要|更想|偏爱|喜欢|更喜欢|最想|最喜欢|先|边听雨边|一边听雨一边|'
    r'听雨的时候|下雨天|下雨的时候|顺便|那|[，, ]){0,8}'
    rf'(?:(?P<listen>{_SONG_WORDS})|{_BOOK_WORDS})')
_HER = re.compile(
    r'(?:不说我啦|别问我|别猜|我想听听?|我想|想知道|就说|只说|那|换|轮到|[，, ]){0,5}'
    r'(?:你(?:呢|自己|会|想|选|觉得|喜欢|最想|为什么|怎么|挑|更喜欢).{0,22}|'
    r'为什么选(?:它|这个|那个)|理由呢|书名也行|说书名也行)')
_CHANGE_TOPIC = re.compile(r'忘|记错|弄错|没有说|没说|错了|不对|算了|说反|骗|开玩笑|假的|其实|换个话题|我现在|我以前')


@dataclass(frozen=True)
class Attitude:
    when: str
    item: str
    feeling: str
    intensity: str

    def words(self, include_item=True):
        return self.when + self.intensity + self.feeling + (self.item if include_item else '')


def _plain(text, *, statement=False):
    if len(text) > 88 or (statement and re.search(r'[？?]', text)) or QUOTED_SPEECH.search(text):
        return ''
    return text.strip().rstrip('。！!？?~～啊呀啦 ')


def _topic(item):
    return {'下雨天': '下雨', '雨天': '下雨', '下雪天': '下雪', '雪天': '下雪'}.get(item, item)


def _different(first, second):
    feelings = {first, second}
    return first != second and feelings not in ({'害怕', '怕'}, {'不喜欢', '讨厌'})


def _mine(text, before=None, peer=False):
    match = _OWN.fullmatch(text)
    if not match or (match['me'] and match['self']):
        return None
    named = match['me'] or match['self']
    item = match['item']
    if not (named and item):
        if not before or before.when not in _BEFORE or match['when'] not in _LATER:
            return None
        if peer and not named:
            return None
        item = item or before.item
    return Attitude(match['when'], _topic(item), match['feeling'], match['intensity'])


def _both(text):
    """Accept the same two statements joined without a pause or punctuation."""
    head = _OWN.match(text)
    if not head or head.end() == len(text):
        return None
    before = _mine(head[0])
    if not before or before.when not in _BEFORE:
        return None
    after = _mine(text[head.end():].lstrip('，,。 '), before)
    if after and after.when in _LATER and before.item == after.item:
        return before, after
    return None


def _classmate(text, before):
    peer = _PEER.fullmatch(text)
    if before and peer and (not peer['item'] or _topic(peer['item']) == before.item):
        return peer['feeling']
    return ''


def _prior(previous):
    """An omitted subject needs the adjacent remark, with at most one comparison."""
    if not previous:
        return None, False
    last = _plain(previous[-1], statement=True)
    if mine := _mine(last):
        return mine, False
    if len(previous) > 1:
        before = _mine(_plain(previous[-2], statement=True))
        if _classmate(last, before):
            return before, True
    return None, False


def _digression(line, item):
    # The listener can ask for her own opinion and come back to theirs.
    # Unknown messages, corrections and newly introduced topics break the link.
    if _CHANGE_TOPIC.search(line):
        return False
    rest = re.sub(r'^(?:平常|平时|那)?' + _ITEM + r'[，, ]*', '', line)
    return bool(_HER.fullmatch(rest)) and all(_topic(t) == item for t in re.findall(_ITEM, line))


def _evidence(previous, item):
    result = {}
    for i, raw in enumerate(previous):
        text = _plain(raw, statement=True)
        pair = _both(text)
        if pair and pair[0].item == item:
            result = {fact.when: fact for fact in pair}
            continue
        before, peer = _prior(previous[max(0, i - 2):i])
        said = _mine(text, before, peer)
        if said and said.item == item:
            result[said.when] = said
        elif not (_classmate(text, before) or _digression(_plain(raw), item)):
            result.clear()
    return result


def change_question(question):
    text = _plain(question)
    return bool(_ASK.fullmatch(text) or _COMPARE.fullmatch(text) or _SHORT.fullmatch(text))


def asks_her_view(question):
    return bool(_HER_VIEW.fullmatch(_plain(question)))


def asks_choice_reason(question):
    return bool(_REASON.fullmatch(_plain(question).rstrip('呢')))


def rain_choice(question, previous, last_reply):
    """Her last explicit choice can inform the answer, never the visitor's taste."""
    text = _plain(question)
    offer = _CHOICE.fullmatch(text)
    reason = asks_choice_reason(question)
    if not previous or not (offer or reason or _CHOOSE_AGAIN.fullmatch(text)):
        return ''
    prior = list(previous)
    if reason and _CHOOSE_AGAIN.fullmatch(_plain(prior[-1])):
        prior.pop()
    if not offer and (not prior or not _CHOICE.fullmatch(_plain(prior.pop()))):
        return ''
    if not prior or not _RAIN_DAY.fullmatch(_plain(prior[-1])):
        return ''
    reply = _plain(last_reply, statement=True)
    picked = _PICKED.match(reply)
    if not picked or re.search(r'不(?:想|选|听|看|读|要|会|喜欢)|没(?:有|想|选)|你|他|她|换|改|算了|'
                               r'都行|都好|都想|还是|开玩笑|骗人|《|》', reply):
        return ''
    listens = bool(picked['listen'])
    if re.search(_BOOK_WORDS if listens else _SONG_WORDS, reply):
        return ''
    if reason:
        if listens:
            return '你选听歌，因为你想跟雨声合奏。直接讲这一点，用“因为”开头，短短一句。'
        return '你选看书，因为你想听听翻页声混着雨声。只说这个小心思。'
    if offer:
        if listens:
            return '你想选听歌，一边听一边留意雨声。直接说自己的选择。只有几个字。'
        return '你想选看书，一边看一边听雨。直接说自己的选择。只有几个字。'
    return '他想知道你自己怎么选。直接说你会选' + ('听歌' if listens else '看书') + '。用“我”开头，几个字就好。'


def rain_aside(lines):
    """Only a continuous remark about rain can interrupt a rainy-day visit."""
    if lines and asks_her_view(lines[-1]):
        lines = lines[:-1]
    if not 1 <= len(lines) <= 3:
        return False
    for i, raw in enumerate(lines):
        text = _plain(raw, statement=True)
        before, peer = _prior(lines[:i])
        if not peer and _classmate(text, before):
            continue
        pair = _both(text)
        said = pair[1] if pair else _mine(text, before, peer)
        if not said or said.item != '下雨':
            return False
    return True


def _recall(text, previous):
    if not previous:
        return ''
    short = _SHORT.fullmatch(text)
    ask = _ASK.fullmatch(_plain(previous[-1])) if short else _ASK.fullmatch(text)
    if ask:
        item = _topic(ask['item'])
        when = short['when'] if short else ask['when'] or ask['first']
        facts = _evidence(previous[:-1] if short else previous, item)
        if when in facts:
            return ListenerFact(when + '对' + item + '的感觉', facts[when].words())
    both = _COMPARE.fullmatch(text)
    if both and both['then'] in _BEFORE and both['now'] in _LATER:
        item = _topic(both['item'])
        facts = _evidence(previous, item)
        then = facts.get(both['then'])
        if not then and both['then'] == '平时':
            then = facts.get('以前')
        now = facts.get(both['now'])
        if then and now:
            return ListenerFact(then.when + '和' + now.when + '对' + item + '的感觉',
                                then.words() + '，' + now.words(include_item=False))
    return ''


def change_turn(question, previous, *, can_ask=True):
    if change_question(question):
        return _recall(_plain(question), previous)
    if _RAIN_DAY.fullmatch(_plain(question)):
        return '你想一边听雨一边听歌，看雨声能不能和曲子合上拍。直说你想做的这件小事。'
    if previous and asks_her_view(question):
        before, peer = _prior(previous[:-1])
        last = _plain(previous[-1], statement=True)
        both = _both(last)
        subject = both[1] if both else _mine(last, before, peer)
        if subject and subject.item == '下雨':
            return '他在问你自己对雨天的感觉。你喜欢听雨点落在不同地方发出的声音。挑一个具体的说。'
        return ''
    text = _plain(question, statement=True)
    if not (_OWN.match(text) or _PEER.fullmatch(text)):
        return ''
    before, peer = _prior(previous)
    other = _classmate(text, before)
    if other and not peer and _different(other, before.feeling):
        return '你听到他和同伴对' + before.item + '的感觉不一样。以“你们俩”开头，八个字左右。'
    if pair := _both(text):
        before, said = pair
    else:
        said = _mine(text, before, peer)
    if not said:
        return ''
    if said.when in _BEFORE:
        return '他开始说起' + said.when + '的事。那时候的感受，你也是刚听说。应一声，留给他继续说。'
    if before and before.item == said.item and before.when in _BEFORE and _different(said.feeling, before.feeling):
        if can_ask and not listening_context(previous):
            return '对' + said.item + '的感觉变了。你有点好奇。只问起是什么时候有了这个变化。'
        return '他对' + said.item + '的感觉变了。你刚知道，简单回应这点变化。'
    return ''
