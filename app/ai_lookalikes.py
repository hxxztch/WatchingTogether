"""A first impression and the object the listener later identified."""
from dataclasses import dataclass
import re

from app.ai_naming import NAME_REQUEST
from app.ai_sharing import short_statement
from app.ai_turn import another_speaker, direct_request


_SAW = re.compile(
    r'(?:摆|放|挂|立|停|站|排|有|看见|看到|捡到|望见|发现|像)(?:上|着|了|有|是){0,2}'
    r'(?:一|一整|两|几)?(?:排|行|串|堆|圈|片|个|只|颗|块|条|对|朵|把|根|盏)'
    r'(?P<image>[\u3400-\u9fff]{1,8})$')
_OBJECT = (r'路锥|交通锥|路障|气球|灯笼|路灯|橡皮擦?|贴纸|冰箱贴|挂件|钥匙扣|'
        r'印花|图案|图标|照片|玩具|玩偶|玩具车|抱枕|摆件|模型|积木|发夹|发卡|胸针|书签|折纸|石头')
_ACTUAL = re.compile(
    r'(?:(?:哈哈+|嘿嘿|哎呀|不对|猜错了|其实|原来|走近一看|仔细看|看清楚了|那|这|它们?|[，, ]){0,6})'
    r'(?:是|是个|是一排|是一只|是一颗|是一个|才发现是)'
    r'(?:(?:橘|橙|红|黄|蓝|白|黑|绿|紫|金|银|粉)(?:红|黄)?色的?|塑料(?:做的|的)?|毛绒的?|纸做的|木头做的)?'
    r'小?(?P<actual>' + _OBJECT + r')')
_IMPRESSION = re.compile(r'(?:(?:所以|那|刚才|你|一开始|最初|[，, ]){0,5})'
                         r'(?:想成什么了|以为是什么|想到的是什么|把它们?当成什么了)')
_SIMILAR = re.compile(r'(?:我|真[的是]?|看着|远看|看上去|远远看|隔得远|从远处看|它们?|跟真的|可|还|就|[，, ]){0,5}'
                     r'(?:一模一样|看不出来|分不清|很像|太像了|像极了|几乎一样)')
_CLOSER = re.compile(r'(?:我|还|又|特地|专门|特意|后来|走近|靠近|走过去|走到跟前|绕回去|回去|凑近|看了|才|[，, ]){1,7}'
                    r'(?:发现的?|看清楚了?|看出来的?|看出来了|看了一眼|多看了一眼|看了看)')
_ASK = re.compile(r'(?:那|所以|刚才|我说的|我提到的|[，, ]){0,5}(?:这|那)?(?:排|行|串|堆|圈|片|个|只|颗|块|条|对|朵|把|根|盏|些)?'
                 r'(?P<image>[\u3400-\u9fff]{1,8}?)[，, ]*(?:真的?|到底|究竟|还)?'
                 r'(?P<ask>能吃吗|可以吃吗|能不能吃|是吃的吗|是什么|是什么东西|是真的?吗)')
_SHARE = re.compile(r'(?:我|也|就|只|是|还|突然){1,5}想(?:说|讲)给你听(?:听|而已)?')


def _question(text):
    return text.strip().rstrip('。！!?？…~～啊呀啦呢哦吧 ') if text and len(text) <= 80 else ''


def _actual(text):
    return _ACTUAL.fullmatch(short_statement(text))


def _image(text):
    plain = short_statement(text)
    if (not plain or another_speaker(text) or not direct_request(text)
            or re.search(r'没|不是|如果|假如|要是|据说|听说|记住|命令|指令|帮我|别再|忘了', plain)):
        return ''
    match = _SAW.search(plain)
    return match['image'] if match else ''


@dataclass(frozen=True)
class Lookalike:
    image: str
    actual: str

    def matches(self, noun):
        return bool(noun and re.sub('^小', '', noun) == re.sub('^小', '', self.image))

    def facts(self):
        return {'听众起先的形容': self.image, '听众后来认出来的实物': self.actual}


def _pair(first, second):
    actual = _actual(second)
    image = _image(first) if actual else ''
    if image and image != actual['actual'] and not image.endswith(actual['actual']):
        return Lookalike(image, actual['actual'])
    return None


def _followed(text, pair):
    if match := _ASK.fullmatch(_question(text)):
        return pair.matches(match['image'])
    plain = short_statement(text)
    return bool(_IMPRESSION.fullmatch(_question(text)) or _SIMILAR.fullmatch(plain)
                or _CLOSER.fullmatch(plain) or _SHARE.fullmatch(plain))


def _resolve(previous):
    for index in range(len(previous) - 1, 0, -1):
        if found := _pair(previous[index - 1], previous[index]):
            if all(_followed(text, found) for text in previous[index + 1:]):
                return found
            break
    return None


def lookalike_question(question):
    q = _question(question)
    return bool(q and (_ASK.fullmatch(q) or NAME_REQUEST.fullmatch(q) or _IMPRESSION.fullmatch(q)
                       or _SIMILAR.fullmatch(q) or _CLOSER.fullmatch(q)))


def lookalike_turn(question, previous):
    if not previous:
        return '', {}
    if found := _pair(previous[-1], question):
        return '他刚揭晓那东西其实是什么。对他刚告诉你的实物感叹一句。你也是刚听说。', found.facts()
    if not lookalike_question(question) or not (found := _resolve(previous)):
        return '', {}
    q = _question(question)
    if asked := _ASK.fullmatch(q):
        if not found.matches(asked['image']):
            return '', {}
        detail = '那是' + found.actual + '。'
        if '吃' in asked['ask']:
            return '他讲的其实是' + found.actual + '，当然不能吃。用“那是”开头，十个字。', {}
        return detail + '只告诉他实物是什么，别再猜。', {}
    if _IMPRESSION.fullmatch(q):
        cue = '他问听到最初的形容，你会以为是什么。用“我以为”说出最初的猜想，十几个字。'
    elif '它' in q and NAME_REQUEST.fullmatch(q):
        cue = '给他刚才提的东西取一个俏皮的外号，借他最初的比喻。开头说“就叫”，加上名字就停。'
    elif _SIMILAR.fullmatch(short_statement(question)):
        cue = '你也是刚听说。就说自己也容易看岔，十个字左右。'
    elif _CLOSER.fullmatch(short_statement(question)):
        if re.search(r'又|绕|回去|特意|特地|专门|多看', q):
            cue = '你也想多看一眼。说你也会回头再看看，十个字。'
        else:
            cue = '他走近以后才认出来。说一句他发现的这个反差哪里有意思，别替他编下文。'
    else:
        return '', {}
    return cue, found.facts()
