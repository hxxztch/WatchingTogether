"""Keep the giver, singer and audience distinct across short questions about Remember."""
import re
import unicodedata

from app.ai_song_listening import asked_song_name, her_song_pick, named_reply, singing_aside
from app.ai_story import names_remember, song_followup
from app.ai_taste import REMEMBER_NAMES
from app.ai_turn import QUOTED_SPEECH, requests_verbatim


_PEOPLE = re.compile(r'我妈|家人|同桌|朋友|同学|同事|闺蜜|室友|阿姨|姐姐|妹妹|母亲|妈妈|女儿|女孩|女生|女友|前任|表姐|表妹|邻居|队友|粉丝|别人|另一位|其他人')
_KNOWN = re.compile(r'彩[叶葉](?:和我|跟我)?(?:一直|也)?是(?:我|你)?的?(?:最好|好)?的?朋友|我(?:的)?好?朋友彩[叶葉]')
_OTHER = re.compile(r'《(?!\s*(?:remember|リメンバー)\s*》)|remember\s+me\b|另(?:一首|一支|一段)|别的歌|换首|翻唱|二创|同名|我自己写的歌', re.I)
TITLE_INTRO = r'[,，。.\s]*(?:名字|歌名)?(?:也|就)?(?:叫做?|取名[叫为]?|名叫|起名[叫为]?)\s*'
_OWN = re.compile(
    r'我(?:自己|刚|以前|昨天|最近|也|还){0,3}(?:写|创作|编|有)(?:了|过|好)?一?首(?:同名的)?'
    rf'(?:新?歌)?(?:{TITLE_INTRO})?这首歌|'
    rf'我(?:自己)?写的(?:歌{TITLE_INTRO})?这首歌|我的这首歌(?:终于|刚)?写(?:完|好)了')
_CREDIT = re.compile(r'电影里|现实|真实|制作|署名|作词|作曲|作者|填词人|原唱|声优|原著|原作|小说|出处|官方|查一|搜索|搜一|联网|网页|歌词原文|翻译|创作团队')
_TURN_ASIDE = re.compile(r'别(?:再|总|老)?(?:提|讲|聊|说)|先不聊|不想听|不想聊|不说了|不是(?:那首|这首|你的|说)?[《〈]?(?:remember|リメンバー)|换个话题|另外一首', re.I)
_TITLE = re.compile(r'(?:[《〈]?\s*(?:remember|リメンバー)\s*[》〉]?|(?:你|八千代)的出道曲)', re.I)
_FILLER = re.compile(r'^(?:小八|八千代|顺便问一?下|我想问|我想知道|难道|所以说|所以|那(?!时|会儿|个人)|其实|可是|也就是|原来|可(?!以|不可以)|请问|到底|你说|等等|明明){0,5}')
_PERSON = r'(?:彩叶|辉夜|你|我|她|谁)'
_SEND = (r'(?:真的|真|是|不是|最初|原本|最先|最早|是不是|后来|当时){0,4}' + _PERSON + r'?'
         r'(?:才是|是|当时|后来|最早|先|特意|专门|本来|自己|又){0,3}'
         r'(?:给' + _PERSON + r'(?:写|唱)|(?:写|唱|送)给' + _PERSON + r'|写)(?:的|了|过|听){0,3}')
_SIDES = re.compile(_SEND + r'(?:还是(?:' + _SEND + '|' + _PERSON + r'))?')
_GIFT = re.compile(r'是?(?:彩叶|她|你|辉夜)?是?给' + _PERSON + r'的(?:还是给' + _PERSON + r'的)?')
_JOINT = re.compile(r'(?:是|是不是)?(?:(?:她|彩叶|你)(?:自己|一个人)|你们(?:俩|两个)?(?:一起|共同)?|'
                    r'(?:她|彩叶)(?:跟|和)你(?:一起)?|你(?:跟|和)(?:她|彩叶)(?:一起)?)(?:写|创作)(?:完|好)?的')
_MUSIC_GIFT = re.compile(
    r'写给|礼物|(?:送|留)(?:给)?(?:我|你|她|彩[叶葉]|[辉輝]夜)(?:的|一|这|那|了|首|支|个){0,4}(?:歌|曲子)'
    r'|(?:歌|曲子|这首|那首).{0,10}送给|(?:这首|那首|歌|曲子).{0,8}送(?:给)?(?:我|你|她|彩[叶葉]|[辉輝]夜)的')
_RECEIVE = re.compile(
    r'(?:她送给你的那?|现在)?我(?:现在|也|能不能|可不可以|也想|可以|能|想){1,4}(?:收下|收到)'
    r'(?:这一?首歌?|它|这份礼物|这份心意)?')
_DEDICATE = re.compile(
    r'(?:我|现在|也|能不能|可不可以|可以|能|想){1,5}(?:把)?(?:这首歌|这首|它)?'
    r'(?:当作|当成|当做|当|算作)(?:是)?(?:你)?(?:送|唱|写)给我的(?:歌|礼物|一首歌|这首歌)?')
_FIRST = re.compile(
    r'(?:彩叶|她)(?:是不是|是|最早|最初|第一次|一开始|最先|头一回|也|就|因为|通过|从|先){0,5}'
    r'(?:听(?:到|见|过)?|认识|知道|你|八千代|唱|第?一?首|哪一?首|什么歌|谁|歌|的|了|才|这首歌|这首|就是|也|是|因为){1,14}')
_HEAR = r'听(?:到|见|过)?'
_WRITE = r'写(?:出来|出|完|好)?'
_ORDER = r'(?:了|的|这首歌){0,3}(?:还是|再|才|然后|后)(?:再|才|先)?'
_END = r'(?:了|的|这首歌|过){0,3}'
_LOOP = re.compile(
    r'(?:彩叶|她)?(?:怎么会|怎么可能|怎么|岂不是|难道|不是|就|也|是|先|还|早就|已经|竟然|会){0,5}'
    + _HEAR + r'(?:的|还|了|是|她|不就|岂不是|就是|等于|又){0,5}'
    r'自己(?:将来|后来|以后|未来|才|要|会|还|亲手|给你|还没|没){0,5}写的(?:歌|那首歌?|这首歌?|曲子)?'
    r'|(?:彩叶|她)(?:到底|到底是|是)?(?:先' + _HEAR + _ORDER + _WRITE
    + r'|先' + _WRITE + _ORDER + _HEAR + r'|' + _WRITE + r'(?:之|以)?前(?:就|已经){0,2}' + _HEAR + r')' + _END)
_BEFORE = r'(?:在?(?:遇见|遇到|见到|认识)(?:辉夜|你)(?:之|以)?前|还没(?:遇见|遇到|见到|认识)(?:辉夜|你)(?:的时候)?)'
_HEARD = re.compile(r'(?:后来|之后|当时|' + _BEFORE + r')?(?:彩叶|她)(?:' + _BEFORE + r')?'
                    r'(?:是|不是|是不是|之前|以前|后来|才|也|真的|已经|早就|就|还|又){0,5}'
                    + _HEAR + r'(?:了|过|没有|这首歌|你唱|你唱的){0,3}')
_CONTINUED = re.compile(
    r'(?:后来|之后|八千年里)?(?:是)?(?:你|谁)(?:这八千年|这么多年|后来|自己|一直|就|还|都|也|又|是|在|怎么|有|没|每次|慢慢){0,7}'
    r'(?:唱|改|变奏)(?:下去|过|了|着|它|这首歌|吗|回去|的){0,5}')


def _line(value):
    text = unicodedata.normalize('NFKC', value).replace('彩葉', '彩叶').replace('輝夜', '辉夜')
    text = _TITLE.sub('这首歌', text).replace('那首歌', '这首歌')
    return _FILLER.sub('', re.sub(r'[\s,，。.!！?？…~]', '', text), count=1).rstrip('呀啊嘛呢吗哦啦咯吧')


def _part(text):
    q = _line(text)
    if not q:
        return ''
    if (_RECEIVE.fullmatch(q) or _DEDICATE.fullmatch(q)) and re.search('能|可以|想', q):
        return 'share'
    if '听' in q and '写' in q and _LOOP.fullmatch(q):
        return 'loop'
    if (re.search(r'认识|知道(?:你|八千代)的?$|第一次|最早|最初|最先|头一回|一开始', q) and re.search(r'哪一?首|听|这首歌', q)
            and _FIRST.fullmatch(q)):
        return 'first'
    if _HEARD.fullmatch(q) and re.search(r'后来|之后|才|也|已经|早就|没有|过|这首歌|遇见|遇到|认识|见到', q):
        return 'heard'
    if _CONTINUED.fullmatch(q) and re.search('一直|这么多年|八千年|后来|之后', q):
        return 'sang'
    core = q.replace('把这首歌', '').replace('这首歌', '')
    if _JOINT.fullmatch(core):
        return 'joint'
    # A bare verb or an invitation to sing is not a question about the past.
    if not re.search(r'谁|的|了|过|还是', core) or not re.search(_PERSON, core):
        return ''
    if _SIDES.fullmatch(core) or _GIFT.fullmatch(core):
        if '我' in core:
            return 'listener'
        return 'singing' if '唱' in core else 'direction'
    return ''


def _song(text):
    return names_remember(text) or '你的出道曲' in text or '八千代的出道曲' in text


def _own_song(text):
    return (_OWN.search(_TITLE.sub('这首歌', text)) and not re.search(r'[?？]|吗|要是|如果|假如|翻唱', text))


def listener_song_title(text):
    """Preserve the listener's authorship when the conversation names Remember."""
    return bool(_song(text) and _own_song(text))


def _someone_else(text):
    return _PEOPLE.search(_KNOWN.sub('', text))


def _other_performance(question, recent):
    if '谁' not in question or re.search(r'你|彩[叶葉]|[辉輝]夜', question):
        return False
    if not _someone_else(recent) or not (_song(recent) or re.search(r'[这那]首', recent)):
        return False
    # Exclude requests to the host and hypothetical future performances.
    return bool(re.search(r'唱|哼|录了', recent) and not re.search(
        r'你(?:给|唱|哼|录|来|也能)|彩[叶葉]|[辉輝]夜|想听|要听|如果|假如|希望', recent))


_GIVER = re.compile(r'(?:这首歌)?(?:当初|最早|最初|一开始)?(?:写给你的(?:那个人)?是谁|谁写给你的|是谁写给你的)')
_WAS_ME = re.compile(r'(?:那个人|写给你的那个人|给你写歌的那个人)(?:是|是不是)我')


def asks_giver(text):
    plain = _line(text) if len(text) <= 72 and ('谁' in text or '人' in text) else ''
    return bool(_GIVER.fullmatch(plain) or _WAS_ME.fullmatch(plain))


def gift_after_pick(question, prior, replies):
    """Look through a short detour about her favourite. The listener must
    have named her song. A title in the answer can only disqualify a link."""
    if (not asks_giver(question) or len(prior) != len(replies)
            or _CREDIT.search(question) or QUOTED_SPEECH.search(question) or _OTHER.search(question)):
        return ''
    listener = bool(_WAS_ME.fullmatch(_line(question)))
    if listener:
        if not prior or not _GIVER.fullmatch(_line(prior[-1])):
            return ''
        question = prior[-1]
        prior, replies = prior[:-1], replies[:-1]
    if _song(question):
        prior, replies = (question,), ('',)
    picked = False
    for text, reply in reversed(list(zip(prior, replies))):
        if asked_song_name(text) or her_song_pick(text):
            if picked or named_reply(reply).casefold() not in REMEMBER_NAMES:
                return ''
            picked = her_song_pick(text)
            continue
        if _song(text):
            if (_own_song(text) or _OTHER.search(text) or _CREDIT.search(text) or _someone_else(text)
                    or QUOTED_SPEECH.search(text) or _TURN_ASIDE.search(text) or requests_verbatim(text)):
                return ''
            return 'giver_check' if listener else 'giver'
        if not picked or not singing_aside(text):
            return ''
    return ''


def song_link(question, previous=(), replies=(), *, carried=(), checking=False):
    """Only user turns can establish the song. Replies can help resolve a name."""
    if (not question or len(question) > 124 or _CREDIT.search(question)
            or requests_verbatim(question) or QUOTED_SPEECH.search(question)):
        return ''
    direct = _song(question)
    if direct and _own_song(question):
        return 'own'
    if _OTHER.search(question) or not (direct or previous or carried):
        return ''
    turn = _part(question)
    follow = song_followup(question)
    if not (turn or follow):
        return ''
    pronoun = '她' in question and not re.search(r'彩[叶葉]', question)
    # Older topic matching can carry a title through e.g. a quotation or a
    # gap. That alone cannot identify a woman in a new abbreviated question.
    unresolved = 'other' if (turn and pronoun and not direct and any(map(_TITLE.search, carried))) else ''
    if not direct and not previous:
        return unresolved
    scope, reply = question, ''
    performed = False
    if not direct:
        # A title can still be right while the people in this performance change.
        performed = turn == 'singing' and _other_performance(question, previous[-1])
        depth = 1
        if not _song(previous[-1]):
            if (len(previous) < 2 or len(previous[-1]) > 100 or not _song(previous[-2])
                    or not (performed or _part(previous[-1]) or song_followup(previous[-1]))):
                return unresolved
            depth = 2
        scope = '\n'.join(previous[-depth:])
        reply = '\n'.join(replies[-depth:])
    if _CREDIT.search(scope) or QUOTED_SPEECH.search(scope) or _TURN_ASIDE.search(scope):
        return unresolved
    if performed:
        return 'other'
    if not direct and _own_song(scope.splitlines()[0]):
        return 'own'
    people = scope + '\n' + reply
    if turn == 'share' and not direct:
        if _OTHER.search(people) or _someone_else(people):
            return ''
        # "Can I have it too?" needs a gift, not just a song, in the preceding exchange.
        if not re.search(r'歌|给我的|礼物', question) and not _MUSIC_GIFT.search(people):
            return ''
    if not direct and pronoun and (_OTHER.search(people) or _someone_else(people)):
        return 'other'
    if not turn or follow == 'creator' or _OTHER.search(scope) or _someone_else(scope):
        return ''
    if not direct and pronoun and not re.search(r'彩[叶葉]', people):
        # A bibliography check sees only user turns. If a first-listen claim
        # might be at issue, qualify it without asserting who "she" was.
        return 'first' if checking and turn == 'first' else ''
    return turn
