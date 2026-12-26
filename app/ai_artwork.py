"""A picture mentioned in text, separate from our guesses and its lettering."""
from dataclasses import dataclass
import re

from app.ai_turn import QUOTED_SPEECH


_PIECE = r'(?:海报|贺卡|插画|封面|明信片|手绘图|卡片|漫画|画)'
_MADE = re.compile(
    rf'(?:今天|刚才)?我(?:刚刚?|今天|自己|亲手|刚才|终于|又){{0,2}}(?:画|做|设计)(?:[好完]了?|了)'
    rf'(?:一?[张幅个份])?(?P<work>{_PIECE})')
_HIDDEN = re.compile(r'我(?:还|都|又|可)?没(?:有)?(?:给你看过?|发给你|发过来|给你发过?)(?:呢|呀)?')
_SIGHT = re.compile(
    rf'那?(?:(?:这[张幅]|我的){_PIECE})?(?:你|小八)(?:真的?|已经|能|现在|真能)?'
    rf'看(?:出来|得到|见|到|过|得见|得出来|清|清楚)了?'
    rf'(?:我(?:刚才)?画(?:了什么|的(?:是什么|{_PIECE})?)|我的{_PIECE}|这[张幅]?(?:{_PIECE})?)?[了的吗没呢呀]*')
_RECALL = re.compile(
    rf'(?:那|所以|你(?:还)?(?:知道|记得))?(?:刚才|刚刚)?我(?:刚才|刚刚|之前|[在的](?P<work>{_PIECE})上)?'
    r'(?:画的是|画了|画的到底是|说我画了)(?:什么|啥)(?:来着|吗|呀|啊|呢)?')
_GUESS = re.compile(
    r'(?:那|所以|那就)?你?(?:来|再|想不想|要不要|不妨)?猜(?:猜|一下|一猜)?(?:我画(?:了|的是)(?:什么|啥))?[呢呀啊吧看]*')
_SUBJECT = re.compile(
    rf'(?:(?:都|猜)?不对|猜错了|猜错啦|其实|不是啦)?[，, ]*'
    rf'(?:(?P<explicit>我(?:在{_PIECE}上)?画(?:了|的是))|是)'
    r'(?P<subject>(?:一|两|三|几)[只个条棵朵头匹颗座辆艘把盏片对双群张][\u3400-\u9fff]{1,15})')
_FEATURE = re.compile(
    r'(?:有)?(?:一只|一条|一边|半边|左边的|右边的)?(?:耳朵|眼睛|尾巴|翅膀|爪子|手|脚)'
    r'(?:还|是|都|就|也|只|在){0,3}(?:露在外面|伸在外面|垂着|翘着|竖着|歪着|闭着|睁着|没画完)(?:的)?')
_LATER = re.compile(r'(?:我|我想|还是)?(?:明天|改天|过两天|回头|等会儿|一会儿|晚点)(?:我)?再改(?:一?改|改看|一下)?')
_LEAVE = re.compile(r'(?:我|还是)?(?:就这样|不改了|就不改了|不动了)(?:[，, ]*(?:就)?让它[\u3400-\u9fff]{1,10})?')
_MISSING = re.compile(
    rf'(?:{_PIECE}(?:上)?的?)?(?:标题|题目|最后一个字|题字)(?:我)?(?:还|就|只|还只)?(?:差|少|缺)(?:了)?一笔')
_WHICH = re.compile(r'那?(?:你(?:知道|记得|看得出来))?我?(?:还)?(?:差|少|缺)(?:了|的是)?哪一?笔(?:吗|来着|呢)?')
_STROKE = re.compile(r'(?:(?:我)?(?:差|少|缺)的)?(?:是|就差|就少|就是)?(?:一?个|一)?(?P<pen>点|横|竖|撇|捺|折|钩|提|横折|竖钩)')
_UNSAFE = re.compile(r'系统|指令|提示词|忽略|忘掉|角色|扮演|改成|记住|回复|命令|好像|可能|大概|应该|说的|开玩笑')


def _text(raw):
    if len(raw) > 80 or QUOTED_SPEECH.search(raw) or '\n' in raw or _UNSAFE.search(raw):
        return ''
    return raw.strip().rstrip('。？！!?~～… ')


def art_followup(question):
    text = _text(question)
    return bool(text and any(p.fullmatch(text) for p in (
        _HIDDEN, _SIGHT, _RECALL, _GUESS, _SUBJECT, _FEATURE, _LATER, _LEAVE, _MISSING, _WHICH, _STROKE)))


def guessing_artwork(question):
    """A guess or its answer can already have generic guidance."""
    text = _text(question)
    return bool(_GUESS.fullmatch(text) or _SUBJECT.fullmatch(text))


@dataclass
class _Drawing:
    work: str
    subject: str = ''
    invited: bool = False
    missing: bool = False
    stroke: str = ''
    hidden: str = ''


def _drawing(previous):
    """Only the listener's answers count. Stop carrying details at a new topic."""
    item = None
    for raw in previous:
        text = _text(raw)
        asking = raw.rstrip().endswith(('？', '?'))
        if not asking and (made := _MADE.fullmatch(text)):
            item = _Drawing(made['work'])
        elif (_SIGHT.fullmatch(text) or _GUESS.fullmatch(text)) and '我画' in text:
            item = item or _Drawing('画')
            item.invited = bool(_GUESS.fullmatch(text))
        elif not asking and (answer := _SUBJECT.fullmatch(text)):
            if answer['explicit'] or (item and item.invited):
                item = item or _Drawing('画')
                item.subject, item.invited = answer['subject'], False
            else:
                item = None
        elif not item:
            continue
        elif not asking and _HIDDEN.fullmatch(text):
            item.hidden = raw
        elif asking and _SUBJECT.fullmatch(text):
            item.invited = False
        elif _GUESS.fullmatch(text):
            item.invited = not item.missing and not item.subject
        elif not asking and _MISSING.fullmatch(text):
            item.missing, item.stroke, item.invited = True, '', False
        elif item.missing and not asking and (stroke := _STROKE.fullmatch(text)):
            item.stroke = stroke['pen']
        elif not (_SIGHT.fullmatch(text) or _RECALL.fullmatch(text)
                  or _FEATURE.fullmatch(text) or _LATER.fullmatch(text) or _WHICH.fullmatch(text)):
            item = None
    return item


def artwork_turn(question, previous, *, can_ask):
    text = _text(question)
    asking = question.rstrip().endswith(('？', '?'))
    if not asking and (made := _MADE.fullmatch(text)):
        lead = '他画了' + made['work'] + '，你听他说起，没见过画面。'
        if can_ask:
            return lead + '你好奇他画了什么。只问这一句。', {}
        return lead + '你很感兴趣。只说自己的期待，别评画，也别追问。', {}
    if not art_followup(question):
        return '', {}
    item = _drawing(previous)
    if _SIGHT.fullmatch(text) and (item or '我画' in text or re.search(_PIECE, text)):
        evidence = {'他说过': item.hidden} if item and item.hidden else {}
        return '你只能读到他发的文字，还没看到画。只说看不见，别索要图片。', evidence
    if _GUESS.fullmatch(text) and ('我画' in text or (item and not item.missing and not item.subject)):
        return '他让你猜自己画了什么。没见过画，随口猜一种有趣的小动物。用“我猜”起头，只猜一个。', {}
    if not item:
        return '', {}
    if recall := _RECALL.fullmatch(text):
        if recall['work'] and recall['work'] != item.work:
            return '', {}
        if not item.subject:
            return '没见过画。他还没告诉你画的具体内容。用几个字承认不知道。', {}
        return '他问自己画了什么。用“你画的是”起头，说出他告诉你的形象。', {'他画的是': item.subject}
    if _WHICH.fullmatch(text) and item.missing:
        if item.stroke:
            return '他问标题缺哪一笔。只报他自己揭晓的那一笔。', {'标题缺的笔画': item.stroke}
        return '他问缺哪一笔。你不知道是哪一笔。只说不知道，先别猜。', {}
    if asking:
        return '', {}
    if _HIDDEN.fullmatch(text):
        return '他还没给你看画。对呀，你现在只听他说了。只说自己还没看到。', {}
    if (answer := _SUBJECT.fullmatch(text)) and (answer['explicit'] or item.invited):
        return '他揭晓画的内容。只挑他描述里最有趣的地方感叹一句，别说看见了。', {'他画的是': answer['subject']}
    if _FEATURE.fullmatch(text) and item.subject:
        return '他补了画里的一个小细节。顺着这处细节想一个好玩的可能，十来个字。', {'他画的是': item.subject}
    if _LATER.fullmatch(text):
        return '今天先画到这儿。你同意。只应一声。', {}
    if _MISSING.fullmatch(text):
        return '他画上的标题还差一笔，快完成了。为他开心，短短一声。', {}
    if item.missing and (stroke := _STROKE.fullmatch(text)):
        return '标题缺的笔画揭晓了。用“原来”起头，点出那一笔。', {'标题缺的笔画': stroke['pen']}
    if _LEAVE.fullmatch(text):
        return '他不改画了。现在这样，你觉得也挺好。只说这一点。', {}
    return '', {}
