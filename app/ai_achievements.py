"""Keep a retracted joke separate from the listener's actual good news."""
from dataclasses import dataclass
import re

from app.ai_feelings import disclosed_feeling
from app.ai_handoffs import in_script
from app.ai_persona import listening_context
from app.ai_sharing import ListenerFact, short_statement
from app.ai_snacks import snack_followup
from app.ai_turn import QUOTED_SPEECH


_WRITTEN = r'(?:报告|作文|论文|文章)'
_WRITING_ITEM = rf'(?:那|这|一)?(?:篇|份)?{_WRITTEN}'
_FINISHED = re.compile(
    r'(?P<link>其实是?|实际上是?|原来是|真的是|是因为|因为|真正的原因是)?[，, ]*我(?:今天|这次|刚刚?)?'
    r'(?P<fact>(?:终于|总算|刚刚?)?(?:'
    rf'(?:写完{_WRITING_ITEM}了|把{_WRITING_ITEM}写完了)|'
    r'(?:背|读|写|看|抄|做)完了(?:那|这|一)?(?:篇|份|本|章|项|道)?(?:很长的|特别长的|很难的)?'
    r'(?:课文|古诗|文章|作文|书|小说|作业|练习|报告|论文|作业题|数学题|题目|题)|'
    r'(?:把|解开了|解出了|做出了)(?:那|这|一)?道?'
    r'(?:(?:纠结|琢磨|苦思|想|卡|算)了?(?:好几|一|两|三|四|五|六|七|八|九|十|半|好半)(?:天|周|个?小时|个?月)的|很难的)?'
    r'(?:难题|数学题|题目|题)(?:做出来了|解出来了|做完了|解开了|算出来了|攻克了)?))')
_CELEBRATE = re.compile(
    r'(?:那|换成?|要是|如果是?|是|[，, ]){0,4}你(?:自己|要是我|是我|来|[，, ]){0,4}(?:打算|想|会|要|准备)?'
    r'(?:怎么|怎样)(?:给自己)?(?:庆祝|奖励自己)(?:一下|这件事)?')
_JUST_OUT = re.compile(r'(?:今天|我|刚刚?|终于|总算|学校|现在){0,4}(?P<event>放学|下课)了')
_WHY = re.compile(
    r'(?:那|所以|你|还|记得|记不记得|知道|刚才|[，, ]){0,6}我(?P<when>刚刚?|刚才|今天)?'
    r'(?:是)?(?:为什么|为啥|是因为哪件事|因为什么事)(?:这么|那么|有点|很)?(?P<feeling>开心|高兴)(?:的|吗|么){0,2}')
_JOKE = re.compile(
    r'(?:哈哈|嘿嘿|刚才|刚刚|我|是|[，, ]){0,4}(?:骗你的|逗你的|逗你玩(?:的)?|跟你开玩笑的|开玩笑的)'
    r'[呀啊啦呢了哦，,。 ]*(?:(?:[\u4e00-\u9fff]{1,6}(?:里|里头|上))?哪(?:里|儿)?有(?:什么)?'
    r'(?P<item>[\u4e00-\u9fff]{2,9}))?')
_BACK_TO_ITEM = re.compile(
    r'(?:那|所以|刚才|你说|[，, ]){0,4}那[张个盆只件本份]?(?P<item>[\u4e00-\u9fff]{2,9})呢')
_DUBIOUS = re.compile(r'他|她|朋友|同学|室友|你|如果|假如|要是|听说|说过|可能|没|不|假的|开玩笑|骗|否认|想象')


def _plain(raw):
    if len(raw) > 90 or QUOTED_SPEECH.search(raw):
        return ''
    return raw.strip().rstrip('。！!？?~～啊呀啦 ')


def completed_task(raw):
    """Match only a first-person report, with an optional causal link."""
    claim = _FINISHED.fullmatch(short_statement(raw))
    if not claim:
        return None
    # A named problem alone ("我把那道题...") is not an accomplishment.
    words = claim['fact']
    if '把' in words and not words.endswith('了'):
        return None
    return claim


_PIECE = rf'(?:我?(?:写的|的)?(?:那|这)?(?:篇|份)?(?P<item>{_WRITTEN}))'
_AUTHOR = re.compile(rf'(?:(?:我说过)?是?谁写的|{_PIECE}?是(?:你写的吗|谁写的))')
_SEEN = re.compile(rf'你(?:看|见|读)过{_PIECE}?吗')
_REVIEW = re.compile(rf'(?:你觉得)?(?:我|{_PIECE})写[的得](?:怎么样|好不好)')
_TIME = re.compile(rf'那?(?:你(?:(?:怎么)?知道|还?记得))?我(?:写{_PIECE}用|写|用)了?(?:多久|几天|多长时间)吗?')
_COST = re.compile(r'我有?说过?我(?:很?累了?|熬夜了?)吗')
_OFFER = re.compile(r'(?:那)?你(?:要|想)看(?:看)?吗')

_NUMBER = r'(?:[1-9][0-9]{0,2}|两|[一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九])'
_SPAN = rf'(?:{_NUMBER}(?:天半?|周|分钟|个?半?小时)|半(?:天|个?小时))'
_SPENT = re.compile(
    rf'(?:其实[，, ]*)?我?(?:一共|整整|只|足足)?(?:写{_PIECE}(?:用|花)|写|用|花)了(?:整整)?(?P<span>{_SPAN})')
_REVISED = re.compile(
    rf'(?:我记错了|我说错了|不对|不是(?P<old>{_SPAN}))[，, ]*是(?P<span>{_SPAN})')


def finished_writing(fact):
    return '写完' in fact and bool(re.search(_WRITTEN, fact))


def _writing_time(raw, fact, elapsed):
    """Only a direct assertion about this work, or a correction of its known duration."""
    text = short_statement(raw)
    amount = _SPENT.fullmatch(text)
    if amount and (not amount['item'] or amount['item'] in fact):
        return amount['span']
    if elapsed and (change := _REVISED.fullmatch(text)):
        if not change['old'] or change['old'] == elapsed:
            return change['span']
    return ''


_TIME_SOURCE = '用时是他自己告诉你的。用“你刚才”开头，提到“告诉我”就停。'
_SWITCH = re.compile(rf'那{_PIECE}呢')
_UNKNOWN_AUTHOR = '他问的是另一份作品。还不知道是谁写的。用“这份”开头，坦白不知道，几个字。'
_WRITING_QUESTIONS = (
    (_AUTHOR, '刚才讲的是他写完的东西。只说“是你呀”。', _UNKNOWN_AUTHOR),
    (_SEEN, '你只听他说写完了。只说“我还没看到内容呢”。',
     '他在问另一份作品。你还不清楚他指哪一份。用“哪一份”开头，问清楚就停。'),
    (_REVIEW, '你没看到内容。只答“我还没读到呢”。',
     '这是另一份作品。只说你还得先读读，几个字。'),
    (_TIME, '他说写完了，没说写了多久。只答“写了多久我还不知道呢”。',
     '他在问另一份作品的用时。这份用时还不清楚。用“这份”开头，几个字。'),
)


@dataclass
class WritingDetails:
    """Remember only the time reported for the original piece of writing."""

    elapsed: str = ''
    other: bool = False

    def select(self, item, fact):
        if item:
            self.other = item not in fact
        return not self.other

    def author(self, item, fact):
        if not self.select(item, fact):
            return _UNKNOWN_AUTHOR
        return '他亲口说自己写完的。只答“是你呀”。'

    def time_source(self, last, reply):
        """A bare 'how do you know?' needs her actual echo of his time."""
        if self.other or not self.elapsed:
            return ''
        claim = short_statement(last)
        if not (_TIME.fullmatch(_plain(last)) or _SPENT.fullmatch(claim) or _REVISED.fullmatch(claim)):
            return ''
        echo = r'(?:你说(?:的是|是|你)?|原来是?)(?:整整)?(?:写了|用了)?'
        if re.fullmatch(echo + re.escape(self.elapsed), short_statement(reply)):
            return _TIME_SOURCE
        return ''

    def followup(self, raw, fact):
        if not finished_writing(fact):
            return ''
        q = _plain(raw)
        if change := _SWITCH.fullmatch(q):
            if not self.select(change['item'], fact):
                return '他换了另一份作品。用“哪一份”开头，只问是哪一份。'
            return '他回头问刚才的作品。你只听他说写完了，还没读到。只说你还没读到。'
        for pattern, cue, other in _WRITING_QUESTIONS:
            if match := pattern.fullmatch(q):
                if not self.select(match['item'], fact):
                    return other
                if pattern is _TIME and self.elapsed:
                    if '怎么知道' in q:
                        return _TIME_SOURCE
                    return ListenerFact('写完这份作品的用时', self.elapsed, '他问自己写了多久。用“你说”开头，只复述用时。')
                return cue
        if self.other:
            return ''
        if duration := _writing_time(raw, fact, self.elapsed):
            self.elapsed = duration
            return '他刚补充了写作用时。用“原来”开头，只重复他刚才说的用时就停。'
        if _COST.fullmatch(q):
            return '只听到他说写完了。他没说这些。只答“你没说呀”。'
        if _OFFER.fullmatch(q) or short_statement(raw) == '我可以给你看看':
            return '他愿意让你看看写完的东西。你有点期待，只说愿意看的一声回应。五个字。'
        return ''


def _untrue(remark, correction):
    """The name is for matching only. It never becomes a prompt instruction."""
    prior = short_statement(remark)
    joke = _JOKE.fullmatch(short_statement(correction))
    if not prior or not joke or _DUBIOUS.search(prior):
        return ''
    item = joke['item']
    return item if item and item in prior else ''


def _episode(prior):
    """Recognize the sequence of the disclosure, optional joke, and correction.

    A request for a celebration, a treat, or a reason can be interleaved before
    the follow-up. A new event, withdrawal or unrecognized subject ends it.
    """
    i = len(prior) - 1
    while i >= 0 and (_CELEBRATE.fullmatch(_plain(prior[i])) or snack_followup(prior[i])
                      or _WHY.fullmatch(_plain(prior[i]))):
        i -= 1
    if i < 1 or not (done := completed_task(prior[i])) or not done['link']:
        return None
    item = _untrue(prior[i - 2], prior[i - 1]) if i >= 3 else ''
    start = prior[i - (3 if item else 1)]
    if disclosed_feeling(start) not in ('开心', '高兴'):
        return None
    return start, done['fact'], item


def mood_reason(question):
    """A question about the listener's own joy. Keep any explicit day."""
    text = _plain(question)
    return _WHY.fullmatch(text[1:] if text.startswith('那') else text)


def good_news_question(question):
    text = _plain(question)
    return bool(_WHY.fullmatch(text) or _BACK_TO_ITEM.fullmatch(text))


def achievement_turn(question, previous, *, can_ask=True):
    text = short_statement(question)
    if out := _JUST_OUT.fullmatch(text):
        if listening_context(previous):
            return '他还没讲完。你静静听着。说一声你在听就好。'
        if can_ask:
            return out['event'] + '了，你想问他今天过得怎么样。只问这一句。'
        return '他来和你打声招呼。你看到他来挺高兴，跟他说声嗨。好朋友之间，几个字。'
    if previous and _untrue(previous[-1], question):
        return '他逗了你一下。你心里有点好笑。只说差点就信了，几字就好。'
    if done := completed_task(question):
        fact = done['fact']
        if finished_writing(fact) and not done['link']:
            if in_script(previous[-2:]) or any('对戏' in line for line in previous[-2:]):
                return ''
            if fact.startswith(('终于', '总算')):
                return '他写完了。你想跟他隔空击个掌庆祝。用“写完啦”开头，提到击掌就停。'
            return '他刚说自己写完了。只为写完这件事替他高兴，用“写完啦”开头，几个字。'
        return '他终于把一件不容易的事做完了。你真觉得他能坚持下来挺厉害。真心夸他一句就好。'
    q = _plain(question)
    if _CELEBRATE.fullmatch(q) and previous and completed_task(previous[-1]):
        return '他说要庆祝，问的是你自己会怎么办。你会给自己来份最喜欢的甜点，只说一种。'
    if not good_news_question(question):
        return ''
    event = _episode(previous)
    if not event:
        return ''
    start, fact, joke = event
    if why := _WHY.fullmatch(q):
        if why['when'] == '今天' and '今天' not in start:
            return ''
        return ListenerFact((why['when'] or '刚才') + why['feeling'] + '的原因', fact)
    if joke and _BACK_TO_ITEM.fullmatch(q)['item'] == joke:
        return '他刚才告诉你那是他开的玩笑。你还记得，告诉他你记得是个玩笑。简短一点。'
    return ''
