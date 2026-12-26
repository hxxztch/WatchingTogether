"""A text exchange can mention a picture or a sound without carrying either."""
import re

from app.ai_sharing import DESCRIBING, NATURAL_SOUND, short_statement
from app.ai_turn import QUOTED_SPEECH


MOMENT = r'(?:(?:刚刚?好?|刚才|今天|顺手|闲着没事)[，, ]*)?'
_SOUND = rf'(?:录音|{NATURAL_SOUND}|声音)'
CAPTURE = re.compile(
    MOMENT + r'(?:我(?:刚刚?|刚才|也|还|自己|顺手){0,3}|还|又|顺手)'
    r'(?:(?P<photo>拍(?:下|好)?了一?张(?:照|照片|相片))|'
    r'(?P<verb>录|拍)(?:下|好)?了(?:一?小?段|几秒(?:钟)?的?)(?:(?P<audio>' + _SOUND + r')|(?P<video>小?视频|录像))?)')
CAPTURE_ACCESS = re.compile(r'(?:那|所以|你|刚才|现在|真的|能|可以|有|[，, ]){0,6}'
                            r'(?P<verb>[听看])得?[见到]了?[吗嘛么]?')

# Only a complete, first-person transfer or a direct question is relevant.
# “我发给她了”, “她发给我的”, plans, and the contents of quoted speech
# are deliberately outside this vocabulary.
_IMAGE = r'(?:照片|相片|图片|图像|截图|图|海报|贺卡)'
_AUDIO = r'(?:语音(?:消息)?|录音|音频|声音|琴声|歌声|音乐)'
_VIDEO = r'(?:小?视频|录像|录屏)'
_UNIT = r'(?:(?:这|那|一)?(?:小?段|张|个|条|幅|首))?'
_MEDIA = rf'{_UNIT}(?:(?P<picture>{_IMAGE})|(?P<sound>{_AUDIO})|(?P<video>{_VIDEO}))'
_WHEN = r'(?:刚才|刚刚?|已经|昨天|今天|方才|早就)?'
_SEND = r'(?:发|传|分享)'
_TRANSFER = re.compile(
    rf'我?{_WHEN}(?:给你{_SEND}了?|{_SEND}给你了?|上传了){_MEDIA}(?:了)?')
_TO_YOU = re.compile(rf'我?{_WHEN}{_SEND}了{_MEDIA}给你(?:了)?')
_AFTER = re.compile(
    rf'(?:我{_WHEN}(?:把|给你拍了|拍了|录了)?)?{_MEDIA}[，, ]*{_WHEN}(?:就|我)?'
    rf'(?:(?:已经)?{_SEND}(?:给你|过去|过来|给你看|给你听)|上传|给你发)(?:了)?')
_SENT = re.compile(rf'我?{_WHEN}(?:把它)?(?:给你{_SEND}了|{_SEND}(?:给你|过去|过来)了?|传好了)')
_NOT_SENT = re.compile(
    r'(?:可是|不过|但|[，, ]){0,2}我(?:明明|都|还|压根|根本|可|又){0,3}没(?:有)?'
    r'(?:给你(?:看|听|发|传)|发给你|传给你|发过来|发过去)(?:过)?')
WANT_MEDIA = re.compile(
    r'(?:那|所以|现在|[，, ]){0,3}你(?:要不要|想不想|想|要|愿不愿意|愿意)'
    r'(?P<verb>看|听)(?:一下|一?(?P=verb))?(?:吗|呀|呢|嘛)?')
DESCRIBE_MEDIA = re.compile(
    r'(?:那|好|好吧|不然|所以|[，, ]){0,3}我(?:可以|就|还是|先|来|试着){0,3}'
    r'(?:描述|形容|讲|说)(?:一下|一遍)?给你(?:听)?(?:吧|好了)?')
VISUAL_SOURCE = re.compile(
    r'(?:那|所以|这是|这|你是|你|这个时间|这个位置|[，, ]){0,5}(?:自己|亲眼)?看[见到]的[，, ]*还是(?:听我说的|我告诉你的|我说的)(?:呢|呀)?')

_REQUEST = r'(?:这回|这次|那|现在|刚才|刚刚|所以|[，, ]){0,4}(?:你(?:那边|那儿|那里|这边|这儿)?)?'
_CAN = r'(?:有|自己|已经|究竟|到底|有没有|真|真的|这回|这次|现在|刚刚|刚才|能不能|能|可以|还能|能否){0,4}'
_CHECK = re.compile(
    rf'{_REQUEST}{_CAN}(?P<verb>看|听)(?:得[清到见]|得清楚|到|见|清楚?|得出来|出来|过)(?:了)?'
    r'(?P<object>.*?)(?:了没|了吗|了么|了没有|没|吗|么|嘛|呀|呢|吧|不|了)?')
_PREFIX = rf'(?:我(?:这边|这里|这儿)?{_WHEN}(?:(?:上传|发给你|传给你|拍|录|发|传|录下)的|的)?)?'
_DISPLAY = re.compile(
    rf'{_PREFIX}{_UNIT}(?:(?:{_IMAGE}|{_VIDEO}|屏幕|桌面|画面|镜头|摄像头)'
    r'(?:(?:上|里|中)(?:写的|的)?(?:字|那个人|人|东西|内容|画面|文字))?|现在的样子|样子)')
_HEARD = re.compile(
    rf'{_PREFIX}{_UNIT}(?:{_AUDIO}|{NATURAL_SOUND}|弹琴|弹的(?:那|这)?首歌|唱的歌|说话的声音)')
_FRONT = re.compile(
    rf'我?{_WHEN}(?:(?:发给你|给你发|传给你|给你传|录|拍)的)?{_MEDIA}[，, ]*(?P<ask>(?:你|现在|声音|画面|看|听|能).*)')


def _text(raw):
    if len(raw) > 78 or '\n' in raw or QUOTED_SPEECH.search(raw) or '《' in raw:
        return ''
    return raw.strip().rstrip('。？！!?…~～啦 ')


def _medium(match):
    if match['picture']:
        return '看'
    if match['sound']:
        return '听'
    return '看听'


def _sent_kind(text):
    sent = _TRANSFER.fullmatch(text) or _AFTER.fullmatch(text) or _TO_YOU.fullmatch(text)
    return _medium(sent) if sent else ''


def _question(text):
    """Return a sense and whether the question identifies its own object."""
    kind = ''
    if front := _FRONT.fullmatch(text):
        kind, text = _medium(front), front['ask']
        text = re.sub(r'^(?:声音|画面)', '', text)
    elif split := re.fullmatch(r'(.{3,36}?)[，, ]*(你(?:那边|现在)?(?:能|听|看).+)', text):
        if kind := _sent_kind(split[1]):
            text = split[2]
    if not (match := _CHECK.fullmatch(text)):
        return '', False
    verb, subject = match['verb'], match['object']
    if kind and verb not in kind:
        return '', False
    if not subject:
        return verb, bool(kind)
    target = _DISPLAY if verb == '看' else _HEARD
    if target.fullmatch(subject):
        return verb, True
    return '', False


def screen_question(text):
    return _question(text) == ('看', True) and bool(re.search(r'画面|屏幕|视频', text))


def _recent(previous):
    """Do not use an assistant's claim of receipt as a source for a short follow-up."""
    kind = ''
    for raw in previous[-4:]:
        text = _text(raw)
        line = short_statement(raw)
        if capture := CAPTURE.fullmatch(line):
            kind = '看' if capture['photo'] else '听' if capture['audio'] else '看听'
        elif sent := _sent_kind(line):
            kind = sent
        elif line and (_SENT.fullmatch(line) or _NOT_SENT.fullmatch(line)):
            continue
        elif (want := WANT_MEDIA.fullmatch(text)) and want['verb'] in kind:
            continue
        elif text:
            verb, explicit = _question(text)
            if explicit or not (verb and verb in kind):
                kind = verb if explicit else ''
        else:
            kind = ''
    return kind


def media_followup(question):
    text = _text(question)
    return bool(text and (WANT_MEDIA.fullmatch(text) or _SENT.fullmatch(text) or _NOT_SENT.fullmatch(text)
                          or DESCRIBE_MEDIA.fullmatch(text) or _question(text)[0]))


def recording_offer(question, previous):
    """Distinguish an offer to share a recording from an invitation to hear a story."""
    offer = WANT_MEDIA.fullmatch(_text(question))
    return bool(offer and offer['verb'] == '听' and _recent(previous) == '听')


def access_cue(verb):
    if verb == '听':
        return '你和他隔着屏幕打字。只说你自己还没听到声音。别索要录音。'
    return '你和他隔着屏幕打字。只说你还没看到画面。用“我”开头，几个字。'


def _sent_cue(verb):
    if verb == '看听':
        return '对方说发了视频。你只读到这行字。只说自己还没看到视频。'
    if verb == '听':
        return '你还没听到声音。你只知道他刚才说自己发了。只答没听到，几个字就够。'
    return '对方说发了图片。你只读到他的话，还没看到画面。只说自己没看到。'


def media_turn(question, previous, *, can_ask):
    text = _text(question)
    if not text:
        return ''
    line = short_statement(question)
    if sent := _sent_kind(line):
        return _sent_cue(sent)
    verb, explicit = _question(text)
    if explicit:
        return access_cue(verb)
    if not previous or not media_followup(question):
        return ''
    last = short_statement(previous[-1])
    if verb and _NOT_SENT.fullmatch(last) and not (('看' in last and verb == '听') or ('听' in last and verb == '看')):
        return access_cue(verb)
    kind = _recent(previous)
    if not kind:
        return ''
    # Preserve the established outlook and references on an immediate
    # “我拍了张照片 / 看得见吗” exchange.
    if CAPTURE.fullmatch(last) and CAPTURE_ACCESS.fullmatch(text):
        return ''
    if verb and verb in kind:
        return access_cue(verb)
    if offered := WANT_MEDIA.fullmatch(text):
        if offered['verb'] not in kind:
            return ''
        if kind == '看':
            return '你很想看。只答想看，三四个字。'
        if kind == '听':
            return '你很想听。只答想听，三四个字。'
        return '你很想' + offered['verb'] + '。现在只能打字，你乐意听他讲讲。只说你的期待。'
    if DESCRIBE_MEDIA.fullmatch(line):
        if DESCRIBING.fullmatch(line) and (CAPTURE.fullmatch(last) or (
                CAPTURE_ACCESS.fullmatch(_text(previous[-1])) and len(previous) > 1
                and CAPTURE.fullmatch(short_statement(previous[-2])))):
            return ''
        return '他愿意用文字描述给你。你很想听他说。应一声，等他接着讲。'
    if _SENT.fullmatch(line):
        return _sent_cue(kind)
    if _NOT_SENT.fullmatch(line):
        return access_cue('听' if '听' in line and '听' in kind else kind[0])
    return ''
