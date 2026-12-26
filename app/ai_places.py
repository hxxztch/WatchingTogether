"""Place descriptions belong to the visitor, not the assistant.

Keep the location itself private. Only a small set of category words and
things the visitor explicitly named can enter a cue. Never mix two visits.
"""
import re
from dataclasses import dataclass, replace

from app.ai_changes import rain_aside
from app.ai_feelings import disclosed_feeling
from app.ai_persona import listening_context
from app.ai_sharing import ListenerFact
from app.ai_turn import QUOTED_SPEECH


_KIND = r'(?P<kind>旧书店|二手书店|书店|图书馆|唱片店|咖啡店|咖啡馆|面包店|花店|小书店)'
_WHERE = r'(?:我?家(?:门口|楼下|附近|旁边)|楼下|街角|街口|学校(?:附近|旁边|对面|门口)|附近|车站旁边)'
_THERE = r'(?:那|这|有|的)?(?:一?[家间座个])?'
_VISIT = re.compile(
    r'(?:(?:我|以前我|平时我|下雨天我|每次下雨我)(?:平时|以前|就|经常|常常|总是|都|会|喜欢|常|最){0,4}'
    r'(?:去|逛|到)(?:逛|去|一下|一?逛)?' + _WHERE + r'?|' + _WHERE + r'有)'
    + _THERE + _KIND + r'(?:坐坐|看书|逛逛)?')
_CHANGE = re.compile(
    r'(?:(?:以后|搬家以后|搬家后|以后就|[，, ]){0,2}' + _WHERE + r'?' + _THERE + _KIND
    + r'(?:以后|今后|从此|就|也|都|再|可能){0,4}(?:不顺路|去不成|没法常去|去不了了|去得少)了?)')
_DESCRIBED = re.compile(
    r'(?:(?:之前|刚才|以前)[，, ]*我|我(?:之前|刚才|以前)?)(?:有|有没有)?(?:跟你|和你|向你|给你)?'
    r'(?:提过|提起过|说过|讲过|描述过|告诉过你|告诉你)'
    + _THERE + r'(?:' + _KIND + r'|店)(?:的样子|长什么样子?|什么样子?|里(?:面)?(?:的样子|有什么|是什么样子?))'
    r'(?:了|的)?[吗么嘛]')
_FEATURE = re.compile(
    r'(?:那家店|店里|那里|那儿|里面|书店里|有|有个|一|个|有一[块处]|[，, ]){0,6}'
    r'(?P<spot>角落|书架|架子|柜子|小桌子|长桌|桌子)(?:上面?|里|那里|那儿|[，, ])?'
    r'(?:专门|全都|总是|一直|常常|只|用来){0,3}(?:放|摆|堆)(?:着|满了|了)?(?:一些|很多|一排|一摞|好多)?'
    r'(?P<thing>旧杂志|旧报纸|旧书|二手书|杂志|漫画书|连环画|画册|旧唱片|黑胶唱片|唱片|旧照片|明信片|地图|干花|盆栽)')
_MISS = re.compile(
    r'(?:我|只是|就是|在想|一想到|想到|有点|以后|怕|就|可能|再也|要|也|[，, ]){1,9}'
    r'(?:看不见|看不到|见不到|去不了|没法去)(?:那|这)(?:个|张|排)?'
    r'(?P<spot>角落|书架|架子|柜子|小桌子|长桌|桌子)了?')
_NO_HELP = re.compile(r'(?:先|暂时|现在|你|就){0,3}(?:不用|不必|别|不要)(?:再|给我|帮我){0,2}(?:出主意|想办法|给建议)了?')
_WHAT = re.compile(
    r'(?:那|所以|你|还|记不记得|记得|知道|刚才|[，, ]){0,5}我(?:刚才|刚刚|说|其实|最|有点){0,4}'
    r'舍不得的(?:到底)?是(?:什么|哪(?:里|儿|个地方))(?:吗|么)?')
_HER_BOOK = re.compile(
    r'(?:那|换|要是|如果是|[，, ]){0,3}你(?:自己)?(?:会|会想|想|更想|最想)(?:选|挑|看|读)'
    r'(?:一?本|一?点|一?些)?什么(?:样|类型)?的?书')
_DONT_GUESS = re.compile(
    r'(?:先|你|就|这次){0,2}(?:不用|别|不要)(?:再)?猜(?:猜)?(?:你觉得)?我(?:自己|会|想|要|喜欢|读|选|挑|看){0,4}哪一?本(?:书)?')
_YOURS = re.compile(
    r'(?:我说的是|我问的是|想听|就说|那|[，, ]){0,3}你(?:自己)?(?:真正|最|更|会)?想(?:读|看|挑|选)的(?:那一?本|那一?本书|书)?')
_TITLE = re.compile(r'(?:那|就|只|告诉我|说|报|一个|[，, ]){0,4}书名(?:就好|也行|就行|就可以|就够了)?')
# Possibilities for a hypothetical choice, not books she has read.
_BOOKS = ('银河铁道之夜', '海底两万里')
_NAMED = re.compile(r'(?:那[，, ]*)?我?(?:自己)?(?:就|最|更)?(?:会|想)?(?:读|看|选|挑)?'
                    r'(?P<title>《[^《》\n]{1,30}》|' + '|'.join(_BOOKS) + r')')


@dataclass(frozen=True)
class Place:
    kind: str
    reluctant: bool
    spot: str = ''
    thing: str = ''
    misses_spot: bool = False


def _plain(raw, *, statement=False):
    if len(raw) > 90 or (statement and re.search(r'[？?]', raw)) or QUOTED_SPEECH.search(raw):
        return ''
    return raw.strip().rstrip('。！!？?~～呀啊呢啦 ')


def _place(text):
    return _VISIT.fullmatch(text) or _CHANGE.fullmatch(text)


def _matches(request, place):
    asked = request['kind']
    return not asked or asked == place.kind or (asked == '书店' and place.kind.endswith('书店'))


def _recent(previous):
    """A short, unbroken exchange with at most one unambiguous description."""
    here = None
    for i, raw in enumerate(previous):
        text = _plain(raw, statement=True)
        if name := _place(text):
            reluctant = name.re is _CHANGE and i > 0 and disclosed_feeling(previous[i - 1]) == '舍不得'
            here = Place(name['kind'], reluctant)
        elif here:
            request = _DESCRIBED.fullmatch(_plain(raw))
            feature = _FEATURE.fullmatch(text)
            miss = _MISS.fullmatch(text)
            if (request and _matches(request, here)) or _NO_HELP.fullmatch(text):
                continue
            if feature and not here.spot:
                here = replace(here, spot=feature['spot'], thing=feature['thing'])
            elif miss and miss['spot'] == here.spot:
                here = replace(here, misses_spot=True)
            else:
                here = None
    return here


def place_followup(question):
    plain = _plain(question)
    return bool(_WHAT.fullmatch(plain) or _DESCRIBED.fullmatch(plain) or _MISS.fullmatch(plain))


def book_followup(question):
    q = _plain(question)
    return any(rule.fullmatch(q) for rule in (_HER_BOOK, _DONT_GUESS, _YOURS, _TITLE))


def _book_visit(previous):
    here = _recent(previous)
    if not here:
        for i in range(len(previous) - 2, -1, -1):
            if here := _recent(previous[i:i + 1]):
                if not rain_aside(previous[i + 1:]):
                    return False
                break
    return bool(here and here.kind.endswith(('书店', '图书馆')))


def book_turn(question, previous, last_reply):
    """Do not turn interest in the listener's bookshop into a shared visit."""
    q = _plain(question)
    if not book_followup(question):
        return ''
    before = list(previous)
    named = None
    if _TITLE.fullmatch(q):
        named = _NAMED.fullmatch(_plain(last_reply, statement=True))
        if not named or named['title'].strip('《》') not in _BOOKS:
            return ''
        if before and _YOURS.fullmatch(_plain(before[-1])):
            before.pop()
    if not _HER_BOOK.fullmatch(q):
        if before and _DONT_GUESS.fullmatch(_plain(before[-1])):
            before.pop()
        if not before or not _HER_BOOK.fullmatch(_plain(before.pop())):
            return ''
    # A book selected from supplied titles, an assigned reading or a question
    # about a different work must not be replaced by our own hypothetical pair.
    if not _book_visit(before) or any('《' in raw for raw in before):
        return ''
    if _HER_BOOK.fullmatch(q):
        return '你会挑一本带你去没去过的地方的冒险小说。直说你想挑什么样的书。一句短话。'
    if _DONT_GUESS.fullmatch(q):
        return '他不想让你猜，你答应他。只说好。'
    if named:
        return '你刚才选了《' + named['title'].strip('《》') + '》。只说书名。'
    return '他问你会挑哪一本。你很想读读《' + _BOOKS[0] + '》或《' + _BOOKS[1] + '》。自己挑一本。只回答想读的书名。'


def place_turn(question, previous, *, can_ask=True):
    text = _plain(question, statement=True)
    if name := _place(text):
        kind = name['kind']
        if can_ask and not listening_context(previous):
            if kind == '图书馆':
                return '他说起一座图书馆。只问问他那座图书馆有什么特别的地方。'
            return '他说起一家' + kind + '。你想听他讲这家店特别在哪里。直接问这一点。'
        return '他提到自己去的' + kind + '。你在听他讲。轻轻应一声就好。'
    feature = _FEATURE.fullmatch(text)
    miss = _MISS.fullmatch(text)
    plain = _plain(question)
    request = _DESCRIBED.fullmatch(plain)
    recall = _WHAT.fullmatch(plain)
    if not (feature or miss or request or recall):
        return ''
    here = _recent(previous)
    if not here:
        return ''
    if feature:
        thing, spot = feature['thing'], feature['spot']
        if thing.endswith(('杂志', '报纸', '书', '画册')):
            return '你也想去看看。你心里在想，真想翻翻那些' + thing + '呀。就说这个小念头。'
        return '那里有个放' + thing + '的' + spot + '。你也想去看看。直接和他说你想去，一小句。'
    if miss and miss['spot'] == here.spot:
        return '你听到他以后去不成那一处了，觉得怪舍不得的。只说你也会舍不得。'
    if request and _matches(request, here):
        if not here.spot:
            if here.kind == '图书馆':
                return '他只提过那座图书馆，没有说过那里的样子。只说你没听他说过。'
            return '他只提过那家' + here.kind + '，没有说那家店长什么样。只说你没听他说过。'
        return '他提过的细节是放' + here.thing + '的' + here.spot + '。只复述这一处。'
    if recall and here.reluctant:
        if here.misses_spot:
            return ListenerFact('刚才舍不得的东西', here.kind + '里放' + here.thing + '的' + here.spot)
        return ListenerFact('刚才舍不得的东西', here.kind)
    return ''
