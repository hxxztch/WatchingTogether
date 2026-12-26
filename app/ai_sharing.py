"""What the listener actually said, including descriptions of pictures and sounds."""
from dataclasses import dataclass
import re

from app.ai_turn import QUOTED_SPEECH, another_speaker, direct_request


def short_statement(raw):
    """A positive match still requires the entire remaining clause."""
    text = raw.strip()
    if len(text) > 100 or re.search(r'[？?《》\n]', text) or QUOTED_SPEECH.search(text):
        return ''
    return text.rstrip('。！!~～啊呀啦呢哦… ')


@dataclass(frozen=True)
class ListenerFact:
    """A requested detail from this conversation. Neither field is a stored memory.

    The field name identifies what the question asks for. Keep the answer out of
    the instruction so a model can distinguish the two speakers more easily.
    """
    field: str
    value: str
    cue: str = ''

    def prompt(self):
        cue = '他在问自己' + self.field + '。用“你”开头，直接说他告诉过你的那一点。只说一句陈述句。'
        return self.cue or cue, {self.field: self.value}


_DAY = r'(?:刚刚?|刚才|今天|昨天|昨天晚上|昨晚|前天|上周末|周末|(?:上周|周|星期)[一二三四五六日天])'
_COMPANION = r'(?:室友|朋友|同桌|同学|同事|家人|妹妹|弟弟|姐姐|哥哥)'
_TRIP = re.compile(
    rf'(?:{_DAY}[，, ]*)?我(?:{_DAY})?(?:自己|一个人|独自|跟{_COMPANION}|和{_COMPANION})?(?:一起)?'
    r'(?:去(?:看(?:海|雪|日出|日落|晚霞|花|星星)|散步|爬山|踏青|骑车|赶海|逛公园|野餐)了|'
    r'(?:去|逛)了(?:一趟|趟)?(?:海边|公园|植物园|动物园|湖边|山顶|沙滩|美术馆|书店))')
NATURAL_SOUND = r'(?:海浪(?:的?声音|声)|雨声|下雨的声音|风声|鸟叫声|流水声|雷声|蝉鸣声|虫鸣声)'
_RELAXING = re.compile(
    r'(?:我|刚才|在这里|在那儿|坐着|安静地|就|只|[，, ]){0,4}听(?:着|到)?' + NATURAL_SOUND
    + r'[，, ]*(?:我|感觉|觉得|让人|听着){0,3}(?:挺|很|真|特别|好|还挺|有点)?(?:舒服|放松|惬意|安心)的?')
_WATCHED = re.compile(
    rf'(?:{_DAY}[，, ]*)?我(?:{_DAY})?(?:自己|一个人|(?:跟|和){_COMPANION}(?:一起)?)?'
    r'(?:刚刚?|才)?看(?:完)?了(?:一?部)?(?:电影|片子|短片|动画片|纪录片)(?:[，, ]*(?:叫|叫做|片名是)?(?P<title>《[^《》\r\n]{1,48}》))?')
_TITLE = re.compile(r'(?:(?:名字|片名|这部片子|这部电影)?(?:是|叫|叫做))?(?P<title>《[^《》\r\n]{1,48}》)')
_SEEN = re.compile(r'(?:那|所以|你|也|以前|自己|[，, ]){0,4}(?:看过|有看过|有没有看过)(?:这部(?:电影|短片|片子)?)?[了吗嘛么]*')
_CLASS_PROJECT = re.compile(
    rf'(?:那?可?不是院线片[，,。 ]*)?(?:那|其实|这|这个|这部电影|这部短片)?是我?{_COMPANION}'
    r'(?:自己拍的|(?:这学期|上学期)?的(?:期末)?作业)')
_NO_PERSON = re.compile(r'我们?(?:从头到尾|全程|这次)?都?没(?:有)?拍(?:到|进)(?:一?个)?人')
_HIGHLIGHT = re.compile(
    r'(?:有一?[个段帧处](?P<kind>镜头|画面|细节|声音)[，, ]*我(?:特别|很|最|挺|真的|特别的)?喜欢|'
    r'我(?:特别|很|最|挺)?喜欢(?:里面|其中)?的?一[个段帧处](?P<liked>镜头|画面|细节|声音))')
DESCRIBING = re.compile(r'(?:那|好|好吧|[，, ]){0,3}我(?:来|先|就)?(?:形容|描述)(?:一下)?给你听')
_LINGER = re.compile(r'(?:我|就是?|只是?|说不上来|说不清|也不知道为什么|[，, ]){0,6}(?:很|特别|还|有点)?想多[看听]一?会儿?')
_IMPRESSION = re.compile(
    r'(?:那|所以|听完|你|觉得|[，, ]){0,5}(?:对)?(?:刚才|我说的)?(?:[这那]一?[个段处帧])?(?:镜头|画面|声音|细节)'
    r'(?:你)?(?:有什么感[觉受]|给你什么感觉|怎么样)')
_IMAGINE = re.compile(r'(?:那|所以|[，, ]){0,3}你(?:会|能)?(?:想到|想起|联想到)(?:什么|啥)')
_SOUND_DETAIL = re.compile(r'声|响|静音|哗|沙沙|滴答|啪|听')
_DIRECTION = re.compile(
    r'(?:那|如果|假如|要是|换成|换作|是|让|由|你|来|[，, ]){0,8}(?:会)?(?:怎么)?'
    r'(?:(?:拍|剪|来拍|设计)(?:这个|个|一个)?|拿来做|用来做|用它做|做)(?P<part>片头|片尾|结尾|开头)')
_OWN_IDEA = re.compile(
    r'(?:这次|这回|那|我|就|只|[，, ]){0,5}想听听?你(?:自己)?的(?:点子|主意|想法)'
    r'(?:[，, ]*(?:别|不用|不要)(?:再)?(?:追问|反问|问)我)?')
_JUST_SHARE = re.compile(
    r'(?:(?:先|你|现在){0,3}(?:别|不用|不要)(?:急着|再)?(?:帮我|替我)?(?:编|编了|接着编|编下去|想办法|出主意|给建议)[，,。 ]*)?'
    r'(?:我|其实|这次|今天){0,3}(?:就|只)(?:是)?想(?:跟你|和你|给你|向你)?分享(?:一下|给你|这件事)?(?:而已|就好)?')
_NOT_DETAIL = re.compile(
    r'[?？“”「」《》\n]|你|帮我|给我|让[他她]|我(?:想|要|不|先|去|把话)|想知道|要不|该不该|'
    r'不聊|不说|算了|说错|记错|换个|话题|记住|别再|先别|别问|忽略|指令|系统|假设|如果|假如|要是|其实是|'
    r'的话|怎么|能不能|有没有|为什么|吗[。！]?$|对了[，,]|另外[，,]|我(?:下班|下课|到家|饿了|困了|回来了)|'
    r'手机号码?|住址|密码|验证码|身份证|银行卡|https?://', re.I)


def _clean(text):
    return text.strip().rstrip('。！？?!~～呀啊吧啦呢 ')


def _statement(text):
    return '' if re.search(r'[?？][！!。.~～ ]*$', text.strip()) else _clean(text)


def _origin(text):
    match = _HIGHLIGHT.fullmatch(text)
    if match:
        return match['kind'] or match['liked']
    return '描述' if DESCRIBING.fullmatch(text) else ''


def _detail(text):
    return (3 <= len(text) <= 96 and direct_request(text) and not _NOT_DETAIL.search(text)
            and not another_speaker(text) and not QUOTED_SPEECH.search(text))


def _followup(text):
    return _LINGER.fullmatch(text) or _IMPRESSION.fullmatch(text) or _IMAGINE.fullmatch(text) or _DIRECTION.fullmatch(text)


def _described(previous):
    """Allow only the actual introduction and immediately related follow-ups."""
    for i in range(len(previous) - 1, 0, -1):
        kind = _origin(_statement(previous[i - 1]))
        if kind and _detail(previous[i]):
            return kind, previous[i]
        if not _followup(_clean(previous[i])):
            break
    return '', ''


def _is_sound(kind, detail):
    return kind == '声音' or kind == '描述' and bool(_SOUND_DETAIL.search(detail))


def detail_request(question):
    """Longer lookback is reserved for questions about a specific description."""
    text = _clean(question)
    return bool(_followup(text) or _OWN_IDEA.fullmatch(text))


def sharing_turn(question, previous, *, can_ask=True):
    """Only return fixed guidance and separate, attributed user text, never an assistant's guesses."""
    if not question or len(question) > 125:
        return '', {}
    text = _clean(question)
    statement = _statement(question)
    last = _statement(previous[-1]) if previous else ''
    before = _statement(previous[-2]) if len(previous) > 1 else ''
    if _JUST_SHARE.fullmatch(statement):
        return '他在分享自己的事。让他慢慢说，先不接着想点子了。用一句短短的回应停下来。', {}
    if _TRIP.fullmatch(statement):
        cue = ('想听听他这次出去的感受。直接问一句过得怎么样。' if can_ask else
               '他在说自己出去玩了。只说那地方什么最吸引你。')
        return cue, {}
    if _RELAXING.fullmatch(statement):
        return '他说的是他听见的声音。你喜欢那种可以停下来听一会儿的感觉。只说你也会想听。', {}
    film = _WATCHED.fullmatch(statement)
    if film and not film['title']:
        cue = '你等着他报片名，就问片名。' if can_ask else '你有点好奇他挑的是什么，先说这点好奇就停。'
        return '你只知道他去看了电影。' + cue, {}
    named = _TITLE.fullmatch(statement) and _WATCHED.fullmatch(last)
    if film or named:
        cue = ('只问一个开放的问题，让他讲讲印象最深的是哪里。' if can_ask
               else '你还不知道内容，只说听到片名的第一反应。')
        return '这是片名。' + cue, {}
    if _SEEN.fullmatch(text):
        named = _WATCHED.fullmatch(last) or (_WATCHED.fullmatch(before) and _TITLE.fullmatch(last))
        if named and named['title']:
            return ('他刚告诉你片名。你没有看过这部电影的印象，也不知道剧情。只用半句话说自己没印象。',
                    {'听众提到的片名': named['title']})
    if _CLASS_PROJECT.fullmatch(statement) and (_WATCHED.fullmatch(last) or (
            before and _SEEN.fullmatch(_clean(previous[-1])) and (_TITLE.fullmatch(before) or _WATCHED.fullmatch(before)))):
        return '你刚听说这件事。说你自己没想到这电影是这么来的。只对他明说的那件事感到惊讶。', {}
    if _NO_PERSON.fullmatch(statement) and _CLASS_PROJECT.fullmatch(last):
        return '他在说拍法。整部片没拍到人，这样的拍法让你也想试试。只说你也想试试。', {}
    if highlight := _HIGHLIGHT.fullmatch(statement):
        if can_ask:
            kind = highlight['kind'] or highlight['liked']
            focus = {'镜头': '哪个镜头', '画面': '哪个画面', '声音': '哪段声音', '细节': '哪处细节'}[kind]
            return '你正等着听下文。只问问是' + focus + '。', {}
        return '你现在是听众。你正在听。只对他说几个字，告诉他你在听。', {}
    if previous and (kind := _origin(last)) and _detail(question):
        if kind in ('画面', '镜头'):
            return '他在告诉你自己喜欢的镜头。你只听了他的描述。说你最喜欢哪个动作。只用他提到的地点和动作。', {}
        if _is_sound(kind, text):
            return '你刚知道这段声音的特点。抓住他说的那一点变化，直接说你喜欢哪几秒，不要比喻。', {}
        return '刚刚是他在形容一个细节。只在他写出来的字里，挑你觉得有意思的那一点回应。', {}
    if not previous or not detail_request(question):
        return '', {}
    kind, detail = _described(previous)
    if not detail:
        return '', {}
    evidence = {'听众的描述': detail}
    if _LINGER.fullmatch(statement):
        sense = '听' if '想多听' in text else '看'
        return '听完他的描述，你理解那份舍不得。只说这样的时刻值得多' + sense + '一会儿。', {}
    if _IMPRESSION.fullmatch(text):
        if _is_sound(kind, detail):
            return '说自己的感受。刚才形容的声音里，你最在意哪一小段？只说那一小段。', evidence
        return '听完他的描述，你有什么感受？说出你最喜欢的一秒。只用他提到的地点和动作。', evidence
    if _IMAGINE.fullmatch(text):
        if _is_sound(kind, detail):
            return '他说的那几秒声音让你想象出什么小画面？只说一件你想到的东西。', evidence
        return '他问你想到了什么。沿着他的描述说一个你想到的小画面，记得是想象。', evidence
    direction = _DIRECTION.fullmatch(_clean(previous[-1]) if _OWN_IDEA.fullmatch(text) else text)
    if direction:
        part = direction['part']
        if _is_sound(kind, detail):
            return ('他在请你一起想点子。就着他形容的声音，说你的' + part + '要怎样拍。只说一个镜头，十来个字。'), evidence
        return ('他想听你会怎么拍' + part + '。你想自己试试。只描述摄影机怎么动，'
                '只用画面里原来的东西。十来个字说完。'), evidence
    return '', {}
