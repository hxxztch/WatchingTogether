"""A picture mentioned in text, separate from our guesses and its lettering."""
from dataclasses import dataclass
import re

from app.ai_perception import DESCRIBE_MEDIA, WANT_MEDIA
from app.ai_turn import QUOTED_SPEECH


_PIECE = r'(?:海报|贺卡|插画|封面|明信片|手绘图|卡片|漫画|画)'
_MADE = re.compile(
    rf'(?:(?:说起来|对了|对啦|说到这个|今天|刚才)[，, ]*)?我(?:刚刚?|今天|自己|亲手|刚才|终于|又){{0,2}}'
    rf'(?:画|做|设计)(?:[好完]了?|了)'
    rf'(?:一?[张幅个份])?(?P<work>{_PIECE})')
_ARTIST = re.compile(rf'(?:其实)?画(?:这[幅张]|那[幅张])?(?P<work>{_PIECE})的人是我')
_HIDDEN = re.compile(r'我(?:还|都|又|可|明明|根本){0,3}没(?:有)?(?:给你看过?|发给你|发过来|给你发过?)(?:呢|呀|啊)?')
_SIGHT = re.compile(
    rf'那?(?:(?:这[张幅]|我的){_PIECE})?(?:你|小八)(?:真的?|已经|能不能|能|现在|真能){{0,3}}'
    rf'看(?:出来|得到|见|到|过|得见|得出来|清|清楚)了?'
    rf'(?:我(?:刚才)?画(?:了什么|的(?:是什么|这[张幅]?{_PIECE}|{_PIECE})?)|我的{_PIECE}|这[张幅]?(?:{_PIECE})?)?[了的吗没呢呀]*')
_RECALL = re.compile(
    rf'(?:那|所以|你(?:还)?(?:知道|记得))?(?:刚才|刚刚)?我(?:刚才|刚刚|之前|[在的](?P<work>{_PIECE})上)?'
    r'(?:画的是|画了|画的到底是|说我画了)(?:什么|啥)(?:来着|吗|呀|啊|呢)?')
_GUESS = re.compile(
    r'(?:那|所以|那就)?你?(?:来|再|想不想|要不要|不妨)?猜(?:猜|一下|一猜)?(?:我画(?:了|的是)(?:什么|啥))?[呢呀啊吧看]*')
_SUBJECT = re.compile(
    rf'(?:(?:都|猜)?不对|猜错了|猜错啦|其实|不是啦)?[，, ]*'
    rf'(?:(?P<explicit>我(?:在{_PIECE}上)?画(?:了|的是))|是)'
    r'(?P<subject>(?:一|两|三|几)[只个条棵朵头匹颗座辆艘把盏片对双群张][\u3400-\u9fff]{1,15})(?<![吧呢])')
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
_SOURCE = re.compile(
    rf'(?:(?:这|那)[张幅]?{_PIECE}[，, ]*)?(?:那|所以|这|这件事|这个|[，, ]){{0,3}}你(?:自己|是)?'
    r'(?:亲眼|自己)?看(?:到|见)的[，, ]*还是(?:听我(?:说|讲)的|我(?:告诉|讲给)你的)(?:呀|啊|呢)?')
_FAVORITE = re.compile(
    rf'(?:这[幅张]?{_PIECE}(?:里|上)?[，, ]*)?你(?:觉得|最喜欢|喜欢)(?:哪儿|哪里|哪一?点|哪一?处|哪个细节|什么地方)'
    r'(?:最好玩|最有趣|最有意思|最可爱|最喜欢)?(?:呢|呀|啊)?')
_PART = r'(?:尾巴|爪子|耳朵|翅膀|脚|手|帽子|围巾|树枝|叶子)'
_CLOCK = r'(?:时针|分针|秒针)'
_COVER = re.compile(
    rf'(?:它的?|那根|一只|一条)?(?P<part>{_PART})(?:刚好|正好|恰好|还|刚巧)?(?:挡|遮)(?:住|着|住了|住的(?:是)?)'
    rf'(?P<target>{_CLOCK}|表盘|钟面|太阳|月亮|眼睛|一只眼睛|名字|最后一个字|门牌号|窗户|路牌|车牌|耳朵)')
_WHAT = re.compile(
    rf'(?:(?:它的?)?(?P<part>{_PART})?(?:刚才|刚好|正好)?(?:挡|遮)(?:住了?|着|住的(?:是)?)'
    rf'(?:什么|哪根(?:针|指针)?|哪一根)|(?:那(?:一根|根|个)?(?:指针|针)|(?:它|{_PART})?(?:挡|遮)住的)是'
    rf'(?P<a>{_CLOCK})[，, ]*还是(?P<b>{_CLOCK}))(?:来着|啊|呢|呀)?')
_COLOR = r'(?:橙色|天蓝色|粉红色|银色|金色|[红橙黄绿青蓝紫黑白灰粉棕]色?)'
_IS_COLOR = re.compile(rf'(?:其实|对了|告诉你|[，, ]){{0,3}}它(?:的颜色)?(?:其实)?是(?P<shade>{_COLOR})的?')
_PLAIN_COLOR = re.compile(rf'.{{2}}(?P<shade>{_COLOR})的?(?:小?[猫狗鸟鱼马羊兔熊象鹿]|鲸鱼|狐狸|河马|小兔子|蝴蝶|海豚|松鼠|小船|雨伞)')
_ASK_COLOR = re.compile(
    r'(?:我(?:刚才|是不是|之前|还|都)?(?:没说过?|说过?)(?:它|是)?|你(?:还)?(?:记得|知道)|那)?'
    r'它?是?(?:什么|啥|哪种)颜色(?:的|来着|吗|吧|呢|呀){0,3}')
_DEFER = re.compile(r'(?:先)?留个悬念[，, ]*(?:我)?(?:明天|下次|回头|改天)再(?:告诉你|揭晓|说)')


def _text(raw):
    if len(raw) > 80 or QUOTED_SPEECH.search(raw) or '\n' in raw:
        return ''
    text = raw.strip().rstrip('。？！!?~～… ')
    if _UNSAFE.search(text) and not _SOURCE.fullmatch(text):
        return ''
    return text


def _asking(raw):
    return bool(re.search(r'[？?]|[吗嘛么][。！!~～… ]*$', raw.rstrip()))


def _made(text):
    return _MADE.fullmatch(text) or _ARTIST.fullmatch(text)


def art_followup(question):
    text = _text(question)
    return bool(text and any(p.fullmatch(text) for p in (
        _HIDDEN, _SIGHT, _RECALL, _GUESS, _SUBJECT, _FEATURE, _LATER, _LEAVE, _MISSING, _WHICH, _STROKE,
        WANT_MEDIA, DESCRIBE_MEDIA, _SOURCE, _FAVORITE, _COVER, _WHAT, _IS_COLOR, _ASK_COLOR, _DEFER)))


def guessing_artwork(question):
    """A guess or its answer can already have generic guidance."""
    text = _text(question)
    return bool(_GUESS.fullmatch(text) or _SUBJECT.fullmatch(text))


def drawing_update(raw):
    """Sharing progress can use her ordinary speaking voice."""
    text = _text(raw)
    return bool(_made(text) or _LATER.fullmatch(text) or _MISSING.fullmatch(text))


@dataclass
class _Drawing:
    work: str
    subject: str = ''
    invited: bool = False
    missing: bool = False
    stroke: str = ''
    hidden: str = ''
    detail: str = ''
    color: str = ''


def _drawing(previous):
    """Only the listener's answers count. Stop carrying details at a new topic."""
    item = None
    for raw in previous:
        text = _text(raw)
        asking = _asking(raw)
        if not asking and (made := _made(text)):
            item = _Drawing(made['work'])
        elif (_SIGHT.fullmatch(text) or _GUESS.fullmatch(text)) and '我画' in text:
            item = item or _Drawing('画')
            item.invited = bool(_GUESS.fullmatch(text))
        elif not asking and (answer := _SUBJECT.fullmatch(text)):
            if answer['explicit'] or (item and item.invited):
                item = item or _Drawing('画')
                item.subject, item.invited = answer['subject'], False
                item.detail = ''
                shade = _PLAIN_COLOR.fullmatch(item.subject)
                item.color = shade['shade'] if shade else ''
            else:
                item = None
        elif not item:
            continue
        elif not asking and _HIDDEN.fullmatch(text):
            item.hidden = raw
        elif not asking and item.subject and _COVER.fullmatch(text):
            item.detail = text
        elif not asking and item.subject and (shade := _IS_COLOR.fullmatch(text)):
            item.color = shade['shade']
        elif asking and _SUBJECT.fullmatch(text):
            item.invited = False
        elif _GUESS.fullmatch(text):
            item.invited = not item.missing and not item.subject
        elif not asking and _MISSING.fullmatch(text):
            item.missing, item.stroke, item.invited = True, '', False
        elif item.missing and not asking and (stroke := _STROKE.fullmatch(text)):
            item.stroke = stroke['pen']
        elif not (_SIGHT.fullmatch(text) or _RECALL.fullmatch(text) or DESCRIBE_MEDIA.fullmatch(text)
                  or _SOURCE.fullmatch(text) or _FAVORITE.fullmatch(text)
                  or _WHAT.fullmatch(text) or _ASK_COLOR.fullmatch(text)
                  or ((offer := WANT_MEDIA.fullmatch(text)) and offer['verb'] == '看')
                  or _FEATURE.fullmatch(text) or _LATER.fullmatch(text) or _WHICH.fullmatch(text)):
            item = None
    return item


def artwork_turn(question, previous, *, can_ask):
    text = _text(question)
    asking = _asking(question)
    if not asking and (made := _made(text)):
        lead = '他画了' + made['work'] + '，你听他说起，没见过画面。'
        if can_ask:
            return lead + '你好奇他画了什么。只用一个问号。', {}
        return lead + '你很感兴趣。只说自己的期待，别评画，也别追问。', {}
    if not art_followup(question):
        return '', {}
    item = _drawing(previous)
    if _SIGHT.fullmatch(text) and (item or '我画' in text or re.search(_PIECE, text)):
        evidence = {'他说过': item.hidden} if item and item.hidden else {}
        if evidence and not item.subject:
            return '他画的内容你只能猜。他明确说没给你看。只答自己还没看到画。', evidence
        return '他问你现在能不能看见画。你还没看到画。只说看不见，用“我”起头。', evidence
    if _GUESS.fullmatch(text) and ('我画' in text or (item and not item.missing and not item.subject)):
        return '他让你猜自己画了什么。没见过画，随口猜一种有趣的小动物。用“我猜”起头，只猜一个。', {}
    if not item:
        return '', {}
    if (offer := WANT_MEDIA.fullmatch(text)) and offer['verb'] == '看':
        return '他想把自己的画给你看。你很想看，也愿意听他讲画里的事。只答你想。', {}
    if not asking and DESCRIBE_MEDIA.fullmatch(text):
        return '他愿意给你讲画里的事。高兴地应一声，等他说。', {}
    if item.subject:
        if _SOURCE.fullmatch(text):
            return '你是听他描述才知道的。只答听他说的，用“听你”起头。', {}
        if _ASK_COLOR.fullmatch(text):
            if item.color:
                return '他亲口说过画中主体的颜色。只报颜色。', {'他说的颜色': item.color}
            if not re.search(_COLOR, item.subject):
                return '他还没提过颜色。用“你还没”开头，轻声说他没提过。', {}
            return '你不确定画中主体的颜色。只说不确定，别把旁边的颜色安给它。', {}
        if not asking and (shade := _IS_COLOR.fullmatch(text)):
            return '他刚补充了颜色。简短回应这一处变化。', {'他画的是': item.subject, '他说的颜色': shade['shade']}
        if not asking and _COVER.fullmatch(text):
            return '说出你喜欢的这个小细节，再说一句它哪里好玩。十几个字。', {'他画的是': item.subject}
        if item.detail and _FAVORITE.fullmatch(text):
            return ('只点出这个细节哪里可爱。十来个字，用“我喜欢”开头。',
                    {'他画的是': item.subject, '他说的细节': item.detail})
        if item.detail and (ask := _WHAT.fullmatch(text)):
            cover = _COVER.fullmatch(item.detail)
            if ask['part'] and ask['part'] != cover['part']:
                return '', {}
            if ask['a'] and cover['target'] not in (ask['a'], ask['b']):
                return '两个都没对上。只说他原来提到的那样东西。', {'画里被遮住的是': cover['target']}
            return '问的是画里被挡住的东西。只说它的名字。', {'画里被遮住的是': cover['target']}
        if not asking and _DEFER.fullmatch(text):
            return '他打算下次再告诉你。你能等。只回应你愿意等他揭晓，几个字。', {}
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
        return '他还没给你看画。是啊，你刚才也只听说了。只说自己还没看到，别催。', {}
    if (answer := _SUBJECT.fullmatch(text)) and (answer['explicit'] or item.invited):
        return '他揭晓画的内容。只挑他描述里最有趣的地方感叹一句，别说看见了。', {'他画的是': answer['subject']}
    if _FEATURE.fullmatch(text) and item.subject:
        return '他补了画里的一个小细节。顺着这处细节想一个好玩的可能，十来个字。', {'他画的是': item.subject}
    if _LATER.fullmatch(text):
        return '今天先画到这儿。你同意。只应一声。', {}
    if _MISSING.fullmatch(text):
        return '他告诉你标题还差一笔。只感叹快完成了。别问问题。', {}
    if item.missing and (stroke := _STROKE.fullmatch(text)):
        return '标题缺的笔画揭晓了。用“原来”起头，点出那一笔。', {'标题缺的笔画': stroke['pen']}
    if _LEAVE.fullmatch(text):
        return '他不改画了。现在这样，你觉得也挺好。只说这一点。', {}
    return '', {}
