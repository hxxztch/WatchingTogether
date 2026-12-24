"""Read a viewer's message without claiming access to an old live chat."""
import re

from app.ai_turn import (CALLING_SOMEONE_ELSE, NAME_LIMIT, QUOTED_SPEECH, SPOKEN_NAME, another_speaker,
                         reported_comment, without_titles)


_CALLER = re.compile(r'^(?:(?:月见)?八千代|小八)[,， ]*')
_TARGET = re.compile(r'给(?:你|小八|(?:月见)?八千代)|(?:你|小八|八千代)(?:的|开)?直播')
_POST = re.compile(r'[发留写刷](?:过|了|的|过的)(?:好?几[条次]|好多[条次]|那?一?条|一次)?(?:弹幕|留言)|留[过了]言')
_EXCLUDE = re.compile(
    r'别人|同事|同学|朋友|室友|队友|[他她]|给我|有人|网友|我哥|我妹|我弟|我姐|假如|要是|如果|比如|'
    r'没|不曾|打算|想要给|假装|想象|查一下|帮我|翻译|台词|举例|怎么回|别问|别再|别提|不用|不要')
_RECALL = re.compile(r'还?记得|记不记得|记不清|不记得|忘了|忘记|有印象')
_CHECK = re.compile(
    r'(?:那|你|不会|这就|是不是|难道|已经|还|真的?|早就|连这[个条句]都|全|都|果然|[,， ]){0,7}'
    r'(?:记得|记不记得|记不清|不记得|忘了|忘记了?|有印象|没印象)'
    r'(?:我?(?:当时|那时)?(?:发|说|留|写)的)?(?:是?哪一?条|是?什么|那一?句)?'
    r'[了吗呀啊啦吧呢么嘛,， ]*(?:对不对|是吗|对吧|是不是)?')
_WRITTEN = re.compile(
    r'^(?:(?:其实|我|当时|当年|那会儿?|那时候|那时|那天|那年|原来|就是|只|[,， ]){0,6})'
    r'(?:(?:发|写|说|问|留)(?:过|了|的)?(?:那一?[句条])?(?:的)?(?:弹幕|留言|话)?(?:就是|是|说)|'
    r'那一?条(?:弹幕|留言)(?:写的|发的|说的|的内容)?(?:就是|是))')
_ONE = r'[一1][声次回遍下]'
_HANDLE = r'[\w·\-]{1,12}'
_END = r'(?:就可以了|就好|就行|就够了?|好不好|行吗|可以吗|好吗|吗|嘛|吧|呀|呢|啦|啊|哦|呗|[,， ]){0,4}'
_NAME_GAP = r'[,，。.!！;；\s]*'
_REQUEST = re.compile(
    r'(?:请|小八|八千代|你|可不可以|可以|能不能|能|只要|只想|要不|希望|让|就|再|直接|我|[,， ]){0,7}'
    r'(?:(?:喊|叫|念|读)我?' + _ONE + _HANDLE +
    r'|(?:喊|叫|念|读)我' + _HANDLE + _NAME_GAP + NAME_LIMIT +
    r'|' + NAME_LIMIT + r'就?' + _NAME_GAP + r'(?:喊|叫|念|读)我' + _HANDLE + r')' + _END)
_WISH = re.compile(
    r'(?:叫|喊|念|读)(?:我)?(?:[一1]?[声次回遍下]|我的?(?:名字|昵称|网名))|'
    r'(?:希望|想让|想听|能不能)(?:你|小八|八千代)(?:喊|叫|念|读)我')
_NOT_NAME = re.compile(
    r'起床|起来|吃饭|开会|去看|接电话|叫醒|叫我去|叫我来|怎么叫|不要|别叫|别喊|别念|别读|别再|不想|'
    r'(?:叫|喊)我(?:去|来|帮|给|写作业|写作文|看电影|做饭|买菜)|'
    r'这个字|这句话|台词|歌词|绕口令|课文|名字的由来|发音|日语|英文|英语|以后|今后|从现在|平时|还是|或者')
_READING = re.compile(r'名字|网名|昵称|称呼|绰号|叫我|喊我|你叫一声|你喊一声|你念一声|小八喊一声')


def _line(text):
    return _CALLER.sub('', text.strip(' \t,，。！!？?~～…'), count=1)


def _posted(text):
    if not 4 <= len(text) <= 112 or '\n' in text or without_titles(text) != text or another_speaker(text):
        return False
    main = QUOTED_SPEECH.sub('', text)
    post = _POST.search(main)
    return bool(post and '我' in main[:post.start()] and _TARGET.search(main) and not _EXCLUDE.search(main)
                and (not main.endswith(('吗', '么', '嘛')) or _RECALL.search(main)))


_ASK_NAME = re.compile(
    r'^(?:我|当时|以前|从前|那会儿?|那时(?:候)?|那年|当年|就|只|[,， ]){0,7}'
    r'(?:想听|想让|希望)(?:你|小八|八千代)(?:叫|喊|念|读)')


_KNOWN_NAME = re.compile(
    r'(?:请|小八|八千代|你|可不可以|可以|能不能|能|希望|想听|就|再|直接|我|[,， ]){0,6}'
    r'(?:喊|叫|念|读)(?:我?' + _ONE + r'我的?(?:名字|昵称|称呼|绰号|网名)|'
    r'我的?(?:名字|昵称|称呼|绰号|网名)|我' + _ONE + r')' + _END)


def _checking(text):
    return _CHECK.fullmatch(_line(text)) and re.search(r'你|吗|么|嘛|是不是|记不记得|[？?]', text)


def _named_wish(text):
    return _WISH.search(text) and _READING.search(text) and not _NOT_NAME.search(text)


def viewer_turn(text, previous):
    """A one-time name can be spoken now. It doesn't identify an earlier account."""
    line = _line(text)
    if not line or len(line) > 135:
        return ''
    once = (not _NOT_NAME.search(line) and not CALLING_SOMEONE_ELSE.search(line)
            and (_REQUEST.fullmatch(line) or SPOKEN_NAME.fullmatch(line))
            and re.search(r'喊我|叫我|(?:念|读)我|我的?(?:昵称|名字|称呼|绰号|网名)', line))
    if '\n' in line:
        return 'once' if once else ''
    familiar = _KNOWN_NAME.fullmatch(line)
    if _posted(line):
        if _RECALL.search(line) and not line.startswith('我记得') and not QUOTED_SPEECH.search(line):
            return 'recall'
        if reported_comment(line) or QUOTED_SPEECH.search(line):
            return 'call' if _named_wish(line) else 'words'
        return 'arrival'
    last = previous[-1] if previous else ''
    origin = _line(previous[-2] if len(previous) >= 2 and _checking(last) else last)
    if (_posted(origin) and not reported_comment(origin) and not QUOTED_SPEECH.search(origin)
            and not re.search(r'别人|同事|同学|朋友|他想|她想|别问|不提|如果|要是|假如|以后|今后|[改换]名', line)):
        if _checking(text):
            return 'recall'
        said = _WRITTEN.match(line) or reported_comment(line) or re.match(r'我(?:当时)?[说写发][,，:：]', line)
        if once or familiar or (_named_wish(line) and (said or _ASK_NAME.match(line))):
            return 'call'
        if said:
            return 'words'
    if familiar:
        return 'current'
    return 'once' if once else ''
