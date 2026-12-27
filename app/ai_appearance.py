"""Respond to a change the listener describes without assuming visual access."""
import re

from app.ai_sharing import short_statement


_WHEN = r'(?:刚刚?|刚才|今天|昨天|前两天|最近|终于|又|也|已经|这两天|新){0,3}'
COLOUR = r'(?:黑|白|红|蓝|粉|黄|金|绿|橙|紫|灰|棕|银|茶|浅蓝|深蓝|栗|米白)色?'
GARMENT = r'(?:围巾|帽子|卫衣|衬衫|毛衣|外套|连衣裙|裙子|背心|风衣)'
_FRAME = r'(?:圆框|方框|无框|半框|细框|粗框|大框|黑框|金丝|圆形|方形|圆|方)'
_PAIR = rf'(?:{COLOUR}的?)?(?:{_FRAME}的?)?眼镜'
_GLASSES = re.compile(
    '我' + _WHEN + r'(?:换|配|买|戴)(?:了|上了?|成了?)?(?:一?副)?(?:新的?)?'
    rf'(?P<what>{_PAIR})了?')
_HAIR = re.compile(
    '我' + _WHEN + r'(?:(?:换|剪|做|烫)了?(?:一?个)?(?:新)?(?:发型|短发|齐刘海|刘海|卷发|造型)|'
    r'(?:把)?(?:头发|刘海)(?:剪(?:短|掉|得好短|短了点)|染(?:成)?' + COLOUR + r')|剪短了?(?:头发|刘海))了?')
_CLOTHES = re.compile(
    '我' + _WHEN + r'(?:买|穿|戴|换)(?:上)?了?(?:一?[条件顶])?(?:新)?'
    rf'(?:{COLOUR}的?|有?(?:小猫|小狗|星星|月亮|花朵|条纹|格子|兔子)(?:图案)?的)'
    + GARMENT + '了?')
_JUDGE = re.compile(
    r'(?:那|你觉得|你看|你说|我|这样|戴着|现在|新发型|这副眼镜|[，, ]){0,6}'
    r'(?:适合我吗|合适吗|适不适合我|好看吗|好不好看|漂亮吗|帅吗)')
_SEEN = re.compile(
    r'(?:那|可是|所以|[，, ]){0,3}你(?:真|真的|以前|有){0,3}(?:看|见)过我'
    rf'(?P<look>戴(?:这副)?{_PAIR}|剪短发|留?[长短]发|染发|现在|穿上它)?(?:的样子)?吗')
_CHANGE = rf'(?:(?:换|配|戴)(?:一?副)?(?:新的?)?{_PAIR}|换(?:一?个)?新?发型|剪(?:个|成)?短发|剪短头发|染头发)'
_CONSIDER = re.compile(r'(?:那|你觉得|你说|[，, ]){0,3}我(?:应该|该不该|要不要|该)' + _CHANGE + r'吗?')
_IMAGINE = re.compile(r'(?:那|你觉得|你说|[，, ]){0,3}我?' + _CHANGE + r'(?:好看吗|适合我吗|好不好看)')
_NO_PHOTO = re.compile(r'(?:可是|但是|可|不对|[，, ]){0,3}我(?:又|根本|明明|还|都){0,3}'
                       r'没(?:有)?(?:给你)?发(?:给你)?过?照片')
_CLAIM = re.compile(r'适合你|很合适|好看|漂亮|很帅|般配|跟你很配|(?:看见|看到|见过)你')
_LIKE = re.compile(r'(?:其实|我|自己|还|倒|挺|很|特别|蛮|真的|[，, ]){1,6}喜欢的?')
_NEW = re.compile(r'(?:其实|我|自己|也|现在|还|有点|[，, ]){1,6}(?:不太|没|没有|不)习惯')
_RECALL = re.compile(r'(?:那|刚才|[，, ]){0,3}我(?:刚才|之前|说|过|我|[，, ]){0,5}(?:换|配|买|戴)了?(?:一?副)?'
                     r'(?:什么样|哪种|什么|怎样|哪样)的?眼镜')


def _description(text):
    plain = short_statement(text)
    if '了' not in plain and not re.search('今天|昨天|刚|前两天|这两天|最近|已经', plain):
        return ''
    if _GLASSES.fullmatch(plain):
        return 'glasses'
    if _HAIR.fullmatch(plain):
        return 'hair'
    if _CLOTHES.fullmatch(plain):
        return 'clothes'
    return ''


def _question(text):
    return text.strip().rstrip('。！!？?~～呀啊啦呢 ') if len(text) <= 60 else ''


def _recent_change(previous):
    if not previous:
        return '', ''
    last = previous[-1]
    statement = short_statement(last)
    if _JUDGE.fullmatch(_question(last)) or _LIKE.fullmatch(statement) or _NEW.fullmatch(statement):
        if len(previous) < 2:
            return '', ''
        last = previous[-2]
    return _description(last), last


def appearance_turn(question, previous, *, can_ask, last_reply):
    """Stay with one change and at most one direct reaction to it."""
    kind = _description(question)
    if kind == 'clothes':
        return '他刚提起自己的一件新衣物。只说你也挺喜欢他选的那种，十几个字。', {}
    if kind:
        if can_ask:
            if kind == 'glasses':
                return '你还没见过。你最好奇他自己的感觉，直接问他‘还习惯吗’，八个字。', {}
            return '你还没见过他的新样子，先听听他自己觉得怎么样。一句短问句，只问“自己喜欢吗”。', {}
        return '你还没见过这新样子。说你也喜欢试试新花样，一句感叹就好。', {}
    query = _question(question)
    if _CONSIDER.fullmatch(query):
        return '他还没决定换不换。只说你更在意他自己喜欢哪一种，十几个字。', {}
    statement = short_statement(question)
    seen, judge, recall = _SEEN.fullmatch(query), _JUDGE.fullmatch(query), _RECALL.fullmatch(query)
    if seen and not seen['look']:
        return '你只读到他发来的文字，还没见过他本人。只说你没见过。', {}
    unseen = '你没见过他那个样子，不知道。只说你还没见过，十个字。'
    if _IMAGINE.fullmatch(query):
        return unseen, {}
    if not (seen or judge or recall or _NO_PHOTO.fullmatch(statement) or _LIKE.fullmatch(statement)
            or _NEW.fullmatch(statement)):
        return '', {}
    kind, detail = _recent_change(previous)
    # An explicit question stands on its own. Never attach an unrelated change.
    if seen and seen['look'] not in ('现在', '穿上它'):
        target = 'glasses' if '眼镜' in seen['look'] else 'hair'
        if target != kind:
            return unseen, {}
    if not kind or (seen and seen['look'] == '穿上它' and kind != 'clothes'):
        return '', {}
    if _NO_PHOTO.fullmatch(statement):
        if _CLAIM.search(last_reply) and not re.search(r'没|不|猜|问|[?？]', last_reply):
            return '你没看过他的照片。只说你刚才说错了，十个字。', {}
        return '他没发过照片，你明白。只说你知道了，几个字。', {}
    if judge or seen:
        return '你是听他说的，没有见过。只说你还没见过他现在的样子，十几个字。', {'听众的描述': detail}
    if recall and kind == 'glasses':
        glasses = _GLASSES.fullmatch(short_statement(detail))['what']
        if glasses != '眼镜':
            return '他问你还记不记得。只说他提过的那几个字，用“你说是”开头。', {'他提到的眼镜': glasses}
        return '他提过换了眼镜，没有说哪种。用“你没说”开头，十个字。', {}
    if _LIKE.fullmatch(statement):
        return '他自己挺喜欢的。你也替他开心。只用一句感叹句。', {}
    if _NEW.fullmatch(statement):
        return '刚换了新样子，他还不太习惯。你能理解，说一句可以慢慢来。', {}
    return '', {}
