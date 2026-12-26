"""A mark, its explanation and an explicit opinion answer different questions."""
import re

from app.ai_comments import inbox_notice
from app.ai_turn import QUOTED_SPEECH


_SIGN = r'(?:问号|句号|感叹号|省略号)'
_PREFIX = r'(?:就|只有|只留了|只写了|是)?一?个'
_MARK = re.compile(rf'{_PREFIX}(?P<sign>{_SIGN})')
_SYMBOL = re.compile(rf'{_PREFIX}(?P<quote>.[?？。.!！…].)')
_NAMES = {'?': '问号', '？': '问号', '.': '句号', '。': '句号', '!': '感叹号', '！': '感叹号', '…': '省略号'}
_WORRY = re.compile(r'(?:那|所以)?(?P<who>[他她])(?:是不是|难道|会不会)(?:很|其实|根本)?(?:不太|不)?喜欢'
                    r'我(?:的|画的|做的|发的)(?:这[张首部幅])?(?P<work>画|歌|短片|动画|视频|照片)')
_POSSIBLE = re.compile(r'(?:也|那|还)?(?:也许|可能|有可能)(?:是)?(?:没|没有)(?:看|听)(?:明白|懂)(?:吧)?')
_UNCLEAR = re.compile(r'(?:那|所以)?(?P<who>[他她])(?:是不是|会不会)(?:没|没有)(?:看|听)(?:明白|懂)')
_ASKED = re.compile(r'我(?:刚刚?|后来)?(?:又)?(?:去)?问了(?P<who>[他她])')
_REASON = re.compile(rf'(?:我?问过了[，, ]*是(?P<owner>[他她])|(?P<who>[他她])说[，, ]*(?:(?:那|这)个(?P<sign>{_SIGN}))?是(?P=who))'
                     r'家(?:的)?(?P<animal>小?猫咪?|小?狗)(?P<action>踩|按)(?:出来)?的')
_LAUGH = re.compile(r'哈{2,12}')
_RECALL = re.compile(r'(?:那|所以)?(?:(?:刚才)?我(?:刚才)?收到的(?:那条)?(?:评论|留言)?|刚才的(?:评论|留言))'
                     r'(?:到底)?(?:是|写了)什么(?:来着)?')
_SURPRISE = re.compile(r'(?:那)?你(?:刚才|刚刚|一开始)?(?:就)?猜到(?:了|的)?')
_CERTAIN = re.compile(r'(?:这下|现在|那|所以)?(?:你?(?:总算|总|终于)?(?:能)?(?:知道|看得出|能看出))?'
                      r'(?P<who>[他她])(?:到底)?喜不喜欢(?:了)?(?:吧)?')
_QUOTE = re.compile(r'(?:后来|刚才|然后)?(?P<who>[他她])(?:又|刚|后来|亲口){0,2}(?:发了|写了|说了?)'
                    r'(?:一?句|一?条)?[，,：: ]*(?P<words>.+)')
_UNIT = {'画': '幅', '歌': '首', '照片': '张', '视频': '段', '短片': '部', '动画': '部'}
_LIKING = re.compile(r'我(?P<degree>很|特别|真的?|挺|好|非常|不太|不)?喜欢(?:你(?:的|画的|做的)|这[张幅首部个段])'
                     r'(?P<work>画|歌|短片|动画|照片|视频)[。!！]?')
_QUESTIONS = (_WORRY, _RECALL, _SURPRISE, _CERTAIN, _UNCLEAR)
_REPORTS = (_MARK, _POSSIBLE, _ASKED, _REASON, _LAUGH, _QUOTE)


def _event(raw):
    if len(raw) > 78 or '\n' in raw or '\r' in raw:
        return None
    text = raw.strip().rstrip('。.！!~～… ')
    question = text.endswith(('?', '？', '吗', '呢'))
    line = text.rstrip('啊呀吗呢？? ')
    if not question and (mark := _SYMBOL.fullmatch(line)) and QUOTED_SPEECH.fullmatch(mark['quote']):
        return _MARK.fullmatch('一个' + _NAMES[mark['quote'][1]])
    for pattern in _QUESTIONS if question else _QUESTIONS + _REPORTS:
        if match := pattern.fullmatch(line):
            return match
    return None


_RECEIVED = re.compile(rf'(?:有人|有个人|有个同学|有个朋友|一位同学)(?:给我|在下面)?(?:发|留|写)了?一?个(?P<sign>{_SIGN})')
_LOOKED = re.compile(r'我(?:看|盯)着它(?:看)?了?(?:半天|好一会儿?|好久|很久)')
_CHECKED = re.compile(r'(?:后来|然后)?我(?:又|就)?(?:去)?问(?P<who>他|她)了')


def explained_mark(parts):
    """A single uninterrupted account, ending with an attributed explanation."""
    if len(parts) < 2 or not (cause := _event(parts[-1])) or cause.re is not _REASON:
        return None
    owner = _person(cause)
    sign = cause['sign']
    for row in reversed(parts[:-1]):
        line = row.strip().rstrip('。！!~～ ')
        if notice := _RECEIVED.fullmatch(line):
            if sign in (None, notice['sign']):
                return notice['sign'], owner, cause['animal'].lstrip('小'), cause['action']
            return None
        if _LOOKED.fullmatch(line) or re.fullmatch(r'[.…]{1,9}', line):
            continue
        if asked := _CHECKED.fullmatch(line):
            if asked['who'] != owner:
                return None
            continue
        mark = _event(row)
        if not mark or mark.re is not _MARK or sign not in (None, mark['sign']):
            return None
        sign = mark['sign']
    return None


def surprise_at_mark(parts):
    if not (story := explained_mark(parts)):
        return ''
    sign, _, animal, action = story
    return f'原来{sign}是对方家的{animal}{action}出来的。只说没想到是{animal}，用“我还真没想到”开头。'


def meaning_followup(question):
    return bool(_event(question))


def _quoted_view(event):
    if event and event.re is _QUOTE and QUOTED_SPEECH.fullmatch(event['words']):
        return _LIKING.fullmatch(event['words'][1:-1])


def _after_words(view):
    if view['degree'] == '不':
        cue = '对方亲口说不喜欢。直说对方的看法，不要加理由。'
    elif view['degree'] == '不太':
        cue = '对方说没那么喜欢。只说对方说的程度，不加猜测。'
    else:
        cue = '对方亲口说喜欢。肯定地答他喜欢就好，几个字。'
    return cue, {'对方说的话': view[0]}


def _person(part):
    fields = part.groupdict()
    return fields.get('who') or fields.get('owner')


def _discussion(previous):
    """Every claim about the mark must trace to this one visible comment."""
    for i in range(len(previous) - 2, -1, -1):
        if inbox_notice(previous[i]):
            start = _event(previous[i + 1])
            if start and start.re is _MARK:
                break
            return None
    else:
        return None
    sign, who, work, pet = start['sign'], '', '', ''
    for raw in previous[i + 2:]:
        part = _event(raw)
        if not part or part.re in (_MARK, _QUOTE):
            return None
        if person := _person(part):
            if who and who != person:
                return None
            who = person
        if part.re is _WORRY:
            if work and work != part['work']:
                return None
            work = part['work']
        if part.re is _REASON:
            if part['sign'] not in (None, sign) or pet:
                return None
            pet = part['animal']
        if (part.re is _SURPRISE and not pet) or (part.re is _POSSIBLE and not work):
            return None
    return sign, who, work, pet


def meaning_turn(question, previous, *, can_ask):
    current = _event(question)
    if not current or not previous:
        return '', {}
    kind = current.re
    if kind is _MARK and inbox_notice(previous[-1]):
        sign = current['sign']
        return f'他收到的留言是一个{sign}。你也没看懂这个{sign}。只说你也好奇，用“我”开头。', {}
    if kind is _CERTAIN:
        # A complete, attributed quote is enough by itself. A bare marker or
        # an assistant's earlier guess is never evidence of liking something.
        last = _event(previous[-1])
        if (view := _quoted_view(last)) and last['who'] == current['who']:
            return _after_words(view)
    if not (thread := _discussion(previous)):
        return '', {}
    sign, who, work, pet = thread
    if who and _person(current) not in (None, who):
        return '', {}
    if kind is _UNCLEAR and not pet:
        return f'一个{sign}看不出对方是不是没看懂。用“我也”开头，答你也说不准。', {}
    if kind in (_WORRY, _CERTAIN):
        if kind is _WORRY and work and work != current['work']:
            return '', {}
        return f'一个{sign}看不出喜不喜欢。用“光凭一个{sign}”开头，只答还看不出来。', {}
    if kind is _POSSIBLE and work and not pet:
        return '他说的也只是一种猜想。你觉得有这个可能。用“有”起头，简短答一声。', {}
    if kind is _ASKED:
        if can_ask:
            return '他已经去问了对方。问他对方怎么说的。用“那”开头，简短。', {}
        return '他去问了对方，还没讲完。只说你在听，轻轻应一声。', {}
    if kind is _REASON and current['sign'] in (None, sign) and not pet:
        return f'对方解释了那个{sign}，竟然是只{current["animal"]}来留言。用“原来”开头说竟然有只{current["animal"]}来捧场。只说一句。', {}
    if kind is _LAUGH and pet:
        return f'你刚听说一只{pet}给他留了个{sign}。你也觉得好笑。用“哈哈”起头，只夸那只{pet}。', {}
    if kind is _RECALL:
        return '只答他问的那条评论写了什么。直接说内容，四个字。', {'收到的评论': '一个' + sign}
    if kind is _SURPRISE and pet:
        return f'你也猜不出给他留言的是只{pet}。用“谁能”开头，说你完全没想到是只{pet}。', {}
    if view := _quoted_view(current):
        if work and view['work'] != work:
            return '', {}
        who = current['who']
        degree = view['degree'] if view['degree'] in ('不太', '不') else ''
        if not degree:
            cue = f'对方亲口说喜欢。用“原来{who}”开头，只说你现在知道那个人喜欢了。'
        else:
            subject = _UNIT[view['work']] + view['work']
            cue = f'对方亲口说了{degree}喜欢。只答{who}{degree}喜欢这{subject}。用“{who}”开头，简短。'
        return cue, {'对方说的话': view[0]}
    return '', {}
