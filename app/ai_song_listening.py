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
    r'让我跟|要我跟|逼我|跑调|破音|唱错|难听|忘词|走调|唱不好|讨厌|腻了|慢了?[半一]拍|抢拍|跟不上|唱不准|走音')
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


# Asking to hear a *name* is not an invitation to tell an origin story.
# A title in the displayed reply can identify what to repeat. It cannot
# establish authorship, the user's preferences or a shared experience.
_LIKE = r'(?:最|很|特别|格外|比较)?(?:偏心|偏爱|喜欢)'
_PICK = re.compile(
    rf'(?:那|所以|话说)?你(?:自己|平时|现在|今天)?(?:有(?:没有)?一?首?{_LIKE}的歌|'
    rf'{_LIKE}(?:听|唱)?哪一?首歌|{_LIKE}的歌(?:是哪个|是哪一?首|叫什么(?:名字)?))'
    rf'|哪一?首歌你{_LIKE}')
_TITLE_ONLY = re.compile(
    r'(?:那|所以|我|就|只|光|再|还是|偏偏|想听|还想听|听听|请|你|能不能|可以|能){0,7}'
    r'(?:说说?|报|告诉我|念)(?:一?下|一?遍)?(?:歌名|(?:它|[这那]一?首歌?)的名字)(?:给我听|就行|就好|就够了)?'
    r'|(?:那|所以)?(?:歌名|[那这]首歌?|它)(?:呢|是(?:什么|啥)|叫什么(?:名字)?)')
_NAME = re.compile(r'《([\w \-·・]{1,52})》')
_UNCLEAR = re.compile(
    r'[?？]|还是|也许|可能|猜你|你(?:是|也|更|最)?(?:喜欢|爱听|选)|听过吗|没(?:说|选|想好|决定)|'
    r'不(?:太|怎么)?(?:喜欢|是|选|想|确定|知道)|朋友|同桌|室友|同学|家人|[他她你](?:们)?(?:会|也|最|更|想)?'
    r'(?:偏爱|偏心|要听|选|挑|点|喜欢|说)|是[他她你](?:们)?(?:选|挑|点)')
_SLOW = re.compile(r'(?:有一?段(?:旋律)?|有时候|有时|其实|我|[，, ]){0,5}(?:跟着你?|跟你一起)[哼唱]'
                   r'(?:的?时候|时|着|到那里|到这儿)?(?:我|总是?|就|会|偶尔|有时|老是){0,4}慢(?:了)?半拍')
_TAG_ALONG = re.compile(r'(?:所以|那|我|也|能不能|可以|能|可不可以){1,6}(?:跟着你?|跟你一起|和你一起|一起)'
                           r'(?:轻轻|小声)?[哼唱](?:一?句|一?段|一?下|哼|唱)?(?:可以|行|行不行|好不好)?')
_LISTENER = re.compile(r'我(?:也|就|只|现在|只是|不过){0,3}是(?:现在|今天)?(?:听你唱歌?的)?一?个?普通(?:的)?(?:听众|歌迷)')
_NEXT = re.compile(r'下次我(?:也|会|想|再|要|试着|争取){0,3}跟上你(?:的节奏)?')
_ORIGINAL = re.compile(r'我(?:自己|刚|以前|昨天|最近|也|还){0,3}(?:写|创作|编|有)(?:了|过|好)?一?首')
_EXCEPTION = re.compile(r'(?:换成|换作|唱|要是)?(?:别的|其他|另外的)歌[，, ]*我(?:可|还|就)?不(?:会|敢|想)(?:这样|这么|那样)[哼唱]')
_APPRECIATION = re.compile(r'(?:对|是啊|嗯|哦|[，, ]|没想到|竟然|还|听着|听起来|也|居然|挺|很|蛮){0,8}'
                           r'(?:不错|有趣|好听|好玩|有意思)的?')


def _plain(text):
    return text.strip().rstrip('。！!？?…~～哦啦吧呀嘛啊呢吗 ') if text and len(text) < 84 else ''


def asked_song_name(text):
    return bool(_TITLE_ONLY.fullmatch(_plain(text)))


def her_song_pick(text):
    return bool(_PICK.fullmatch(_plain(text)))


def singing_aside(text):
    """A comment on singing along, without introducing a second song."""
    return any(pattern.fullmatch(_plain(text)) for pattern in (_SLOW, _APPRECIATION, _EXCEPTION))


def _about_her_song(text):
    return _song(text) and not _ORIGINAL.search(text)


def _sing_along(question, last):
    plain = _plain(question)
    return (_TAG_ALONG.fullmatch(plain) and '我' in plain and re.search(r'能|可以|行|好不好|吗|[?？]', question)
            and ('你' in plain or _about_her_song(last) or (_LISTENER.fullmatch(_plain(last)) and '听你唱' in last)))


def named_reply(reply):
    """A single, unambiguous title. No prose or instructions from a model."""
    if not reply or len(reply) > 165 or QUOTED_SPEECH.search(reply) or _UNCLEAR.search(_NAME.sub('', reply)):
        return ''
    names = _NAME.findall(reply)
    if len(names) == reply.count('《') == reply.count('》') == 1:
        return names[0].strip()
    if reply.strip('。!！~～ ').casefold() in REMEMBER_NAMES:
        return 'Remember'
    return ''


def song_chat(question, previous, reply):
    plain = _plain(question)
    last = previous[-1] if previous else ''
    if _PICK.fullmatch(plain):
        return '他问哪首歌会让你有私心。你想到《Remember》，就说这首。只说你偏心它，提歌名。', {}
    if _TITLE_ONLY.fullmatch(plain) and last and (her_song_pick(last) or (
            len(previous) > 1 and asked_song_name(last) and her_song_pick(previous[-2]))):
        title = named_reply(reply)
        if title:
            return '他只想听歌名。只读回你刚才提到的那个歌名，用书名号。', {'上句歌名': title}
        if '我的出道曲' in reply and '《' not in reply and not _UNCLEAR.search(reply):
            return '他只想听歌名。你的出道曲叫《Remember》。说出歌名就停。', {}
        if reply:
            return '你没明确选定。只想说还没想好。用“我还没”起头，六个字。', {}
    # A bare "听起来不错" may be about anything. Keep both the listener's
    # description of singing along and the original song in the same window.
    recent = previous[:-1] if _APPRECIATION.fullmatch(_plain(last)) and _EXCEPTION.fullmatch(plain) else previous
    aside = (len(recent) >= 2 and '我' in recent[-1] and _SLOW.fullmatch(_plain(recent[-1]))
             and _about_her_song(recent[-2]))
    if aside and _EXCEPTION.fullmatch(plain):
        return ('你还挺喜欢这种跟唱的方式。用“我还挺”开头，说自己喜欢他这样哼，称呼他用“你”。',
                {'听众刚说的唱法': '跟着哼时慢半拍'})
    if not plain or not _ordinary(question):
        return '', {}
    if aside and _APPRECIATION.fullmatch(plain):
        return '你也觉得这个节奏很有意思。用“我也”开头，讲自己的感觉。', {}
    if re.fullmatch(r'我(?:每次|一)?听(?:《(?i:remember|リメンバー)》|你的歌)(?:时|的时候|就)?'
                    r'(?:经常|常常|总是?|会|就){0,3}忘(?:了|记)(?:接着|继续)?做手[里上]的事(?:情)?', plain):
        return '他在讲自己听歌的那一刻。原来他的手会停下来。你有点受宠若惊，用几个字说出自己的心情。', {}
    if '我' in plain and _SLOW.fullmatch(plain) and _about_her_song(last):
        return '他跟着哼时总会慢半拍。你自己也很想试试这样的唱法。用“我也”开头，十个字。', {}
    if _LISTENER.fullmatch(plain) and ('听你唱' in plain or _about_her_song(last)):
        return '他在听你唱歌。光他愿意听，你就很高兴。用“你听我唱”起头，十个字。', {}
    if _sing_along(question, last):
        return '他来问能不能一起哼歌。你巴不得和他一起哼呢。用“当然”开头，只答应。', {}
    if _NEXT.fullmatch(plain) and _sing_along(last, previous[-2] if len(previous) > 1 else ''):
        return '他下次还想跟你一起哼。你很想陪他一起慢慢唱，开开心心地答应他。只说下次一起唱。', {}
    return '', {}
