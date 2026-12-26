"""Shortening a proposed name is an edit, not a lasting speaking preference."""
import re

from app.ai_calls import NAME
from app.ai_turn import addressed_question


PHOTO_TITLE = re.compile(
    r'(?:那|你|能不能|要不|如果|要是|让你|请你|想请你|帮我|要|[，, ]){0,4}(?:给|替|帮)这张(?:照片|相片)'
    r'(?:取|起|想)(?:一?个)?(?:名字|标题)(?:好不好|好吗|吧|吗|[，, ]*你会(?:怎么(?:取|起)|(?:取|起|叫)(?:什么|啥)(?:名字)?)呢?)?')
NAME_REQUEST = re.compile(
    r'(?:那|你|能不能|能|要不|想请你|帮我|[，, ]){0,4}(?:给|帮|替)'
    r'(?:它们?|这(?:只猫|只狗|部短片|首歌|幅画|个故事|个小家伙|个玩偶|张照片))'
    r'(?:取|起|想)(?:一?个)?(?:名字|外号|昵称|标题)(?:好不好|好吗|吧|吗)?')
_SHORTER = re.compile(
    rf'(?:{NAME}\s*[，,、]\s*)?'
    r'(?:(?:名字|这个名字|这名字|外号|标题)[，, ]*)?(?:可以|能不能|能|请)?'
    r'(?:再|稍微|更)?短(?:一?点儿?|一些|些)(?:好吗|吗)?')
_ACCEPT = re.compile(r'(?:好|好呀|好啊|行|嗯|可以|就|那|[，, ]){0,5}(?:叫这个|叫它|用这个|定这个|这么叫)(?:了|吧)?')
_CHOICE = re.compile(
    r'(?:[\u3400-\u9fff]{1,5}[，, ]+(?=(?:那|就|不如|叫)))?'
    r'(?:那|我想|我选|我觉得|我会|我给它们?|就|干脆|不如|还是|[，, ]){0,4}'
    r'(?:(?:叫|取名叫|喊)它?们?)?'
    r'(?:「([\u3400-\u9fff]{1,12})」|“([\u3400-\u9fff]{1,12})”|《([\u3400-\u9fff]{1,12})》|'
    r'"([\u3400-\u9fff]{1,12})"|([\u3400-\u9fff]{1,8}?))(?:吧|啦|呀)?')


def _plain(text):
    return addressed_question(text).strip().rstrip('。！!？?~～啊呀吧啦 ') if text and len(text) <= 64 else ''


def _request(text):
    return NAME_REQUEST.fullmatch(_plain(text)) or PHOTO_TITLE.fullmatch(_plain(text))


def _suggestion(text):
    if (not text or len(text) > 48 or re.search(
            r'[?？]|不知道|也许|不确定|你|什么|哪个|不能|不要|别叫|两个|或者|还是叫|选一个|想不到|没想好|'
            r'不行|还在想|想不出|不取|不起名|不想|等一等|没主意|没灵感|再想想', text)):
        return ''
    match = _CHOICE.fullmatch(text.strip().rstrip('。！!～~ '))
    if not match or match[5] in ('好', '好啊', '可以', '行', '名字', '这个', '我想', '我看看', '没问题'):
        return ''
    return next(word for word in match.groups() if word)


def shorter_name_at(history, index, gaps=()):
    """Check the actual adjacent exchange, including during session replay."""
    text = history[index].get('content', '')
    if index < 2 or '短' not in text or not _SHORTER.fullmatch(_plain(text)):
        return False
    user, reply = history[index - 2:index]
    return bool(index // 2 not in gaps and user.get('role') == 'user' and reply.get('role') == 'assistant'
                and not (reply.get('local_reference') or reply.get('web_search'))
                and _request(user.get('content', '')) and _suggestion(reply.get('content', '')))


def naming_turn(question, previous, replies):
    """Inputs have already passed the adjacent-turn and tool boundaries."""
    if not previous or not replies:
        return '', {}
    text = _plain(question)
    edit = _SHORTER.fullmatch(text)
    if not (edit or _ACCEPT.fullmatch(text)):
        return '', {}
    requested = _request(previous[-1])
    revised = (not edit and len(previous) >= 2 and len(replies) >= 2
               and _request(previous[-2]) and _SHORTER.fullmatch(_plain(previous[-1]))
               and _suggestion(replies[-2]))
    if not (requested or revised) or not (name := _suggestion(replies[-1])):
        return '', {}
    data = {'你刚提议的名字': name}
    if edit:
        if len(name) == 1:
            return '你已经取了一个字的名字。告诉他只剩一个字啦。', data
        return '他想让你把刚想的名字缩短。保留其中一两个字，只说新的名字。', data
    return '他想用你提议的名字。简短回答你也喜欢这个名字，十个字以内。', data
