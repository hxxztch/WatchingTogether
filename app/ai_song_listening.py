"""Keep a listener's own contribution separate from a singer's past intentions."""
import re

from app.ai_story import names_remember
from app.ai_taste import REMEMBER_NAMES
from app.ai_turn import QUOTED_SPEECH, another_speaker, requests_verbatim, titles


_OTHER = re.compile(
    r'朋友|同学|室友|同事|哥哥|姐姐|妈妈|妹妹|弟弟|别人|他唱|她唱|他写|她写|[他她]改|翻唱|'
    r'另一首|换首|别[的首]歌|同名|我(?:自己)?(?:写|录|作曲|改编)的|我的歌|我这首|'
    r'别提|别再|别说|不聊|不想聊|不想听|换个话题|查一|搜索|联网|原著|资料|出处|翻译|'
    r'原唱|制作人|作词|作曲|歌词|谁写|官方|帮我|教我|假装|remember\s+me\b', re.I)
_HER = re.compile(r'你(?:的|那首|这首)歌|你唱的歌|你在歌里|你副歌|你歌里|你唱[的过了]?这首|你唱.{0,8}副歌')
_PAUSE = re.compile(r'停顿|空拍|留白|间奏|(?:没唱|没出声|没声音)的|[停空留](?:下来?|下来?的|出来的?|了|的|着|着的|的那|那么|这么)?'
                    r'(?:[那这]?一?[小半]?拍|[一两二三几\d]拍|一会儿?|久|[那这]一下|一小段|半秒|几秒)')
_MEANT = re.compile(r'故意|刻意|有意|特意|专门|想让|在等|为了等|留给|想等')
_ANSWER = re.compile(r'接着[唱哼]|接唱|接上?下?一?句|跟(?:着你?|你|大家)[唱哼]|跟唱|一起唱|合唱|唱下去|'
                     r'(?:让|留给|等)(?:我|大家|听众|观众|歌迷)(?:自己|先|继续)?唱')
_DIRECT = re.compile(r'你(?:也|能|会|想|要)?给我唱|你能|你来|你想听|听(?:到|见)我|你要不要|'
                     r'我想听你|想让你|怎么唱|想跟我|一起练|谁|你有没有|为什么|我给你唱|我唱给你|新歌|下次|明天|如果|假如|假设|要是|[？?]|吗|么[啊呀呢吧。！!]*$')
_NO = re.compile(r'从不|没有|我没|我不|不愿|不喜欢|不想|没敢|没法|没跟|没唱|不会|不跟|不敢|不唱|没能|不再|不打算|不能|没接')
_JOIN = re.compile(
    r'我[^。？！!?\n]{0,33}?(?:跟[着你]|和你一起|跟你一起|接着|继续|自己接着)(?:[你我一块起也小声轻悄偷地]+)?[唱哼]'
    r'|我[^。？！!?\n]{0,33}?(?:[接唱哼添补]上?下?一?句|接[唱哼]|跟唱|(?:偷偷|悄悄)[唱哼])')
_NOT_SHARING = re.compile(
    r'(?:听到|听见|看见|见到|发现)(?:有人|观众|大家)|(?:你|她|他|有人|大家|观众)(?:也|会|在|都|都会)?跟着|'
    r'让我跟|要我跟|逼我|跑调|破音|唱错|难听|忘词|走调|唱不好|讨厌|腻了|慢半拍|慢一拍|抢拍|跟不上|唱不准|走音')
_IF = re.compile(r'(?:假如|假设|如果|要是|万一|倘若).{0,9}彩[叶葉]|彩[叶葉](?:她)?(?:要是|如果|万一)')
_HER_CHANGE = re.compile(r'你(?:在八千年里|后来|之后|自己|这些年|这几年|给这首歌|慢慢|又|亲手|'
                         r'在(?:这首歌|歌|《(?i:remember|リメンバー)》)里){0,4}'
                         r'(?:变奏|改|添|加|新编)(?:过|动|写|编|了|进|的)')
_NON_MUSICAL = re.compile(r'地图|月读|衣服|衣裳|造型|发型|昵称|房间|视频|照片|故事|台词|剧本|结局|舞蹈')


def _ordinary(line):
    return (bool(line) and len(line) <= 155 and '\n' not in line and not _OTHER.search(line)
            and not (titles(line) - REMEMBER_NAMES or QUOTED_SPEECH.search(line)
                     or another_speaker(line) or requests_verbatim(line)))


def _song(line):
    return bool(_ordinary(line) and (_HER.search(line) or names_remember(line)))


def _intent(line):
    return (_MEANT.search(line) and (_PAUSE.search(line) or _ANSWER.search(line))
            and re.search(r'是不是|是想|是否|[？?吗么]|故意的', line)
            and not re.search(r'写给|送给|给彩叶|什么时候|在哪|如果|要是|假如|为什么|我(?:自己|刚才|当时|那会儿)?'
                              r'(?:故意|特意|刻意|有意|专门|想让|停了|空了)', line))


# Short follow-ups can borrow a subject, never a brand-new activity.
_PAUSE_WORDS = re.compile(
    r'小八|八千代|当初|当时|其实|原来|所以|那时|副歌|前面|那里|时候|那么|这么|那儿|到底|难道|'
    r'是不是|是否|想让|特意|故意|刻意|有意|专门|为了|听众|观众|台下的人|台下|歌迷|大家|我们|一起|跟着|'
    r'留白|停顿|空拍|留出来|下来|出来|一会儿?|一下|唱下去|[,，。！？!?…~～ 你我这那有还就是想在要让给等着跟'
    r'了的下前后这那半一两二几小拍久句接上唱哼停留空才也会都吗呢嘛么呀啊吧]')


def pause_account(text, adjacent):
    """Return the user's evidence, never an earlier model answer."""
    if not _ordinary(text) or not _intent(text):
        return ''
    if _song(text) and _PAUSE.search(text):
        return text
    if (adjacent and _song(adjacent[-1]) and _PAUSE.search(adjacent[-1])
            and len(text) <= 60 and not _PAUSE_WORDS.sub('', text)):
        return adjacent[-1]
    return ''


def listening_turn(text, adjacent):
    if not _ordinary(text):
        return ''
    last = adjacent[-1] if adjacent else ''
    if _IF.search(text):
        if (_HER_CHANGE.search(text) and '喜欢' in text and not _NON_MUSICAL.search(text)
                and not re.search(r'不喜欢|喜欢我|我改|哪一?|几句|确定|真的喜欢', text)
                and (names_remember(text) or (_song(last) and names_remember(last)))):
            return 'if_liked'
        return ''
    if _DIRECT.search(text) or _NO.search(text) or _NOT_SHARING.search(text) or not _JOIN.search(text):
        return ''
    if _song(text) or _song(last):
        return 'join'
    if len(adjacent) >= 2 and pause_account(last, adjacent[-2:-1]):
        return 'join'
    return ''
