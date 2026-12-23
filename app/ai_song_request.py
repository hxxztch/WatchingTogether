"""Distinguish a request to sing here from a conversation about a performance."""
import re
import unicodedata

from app.ai_calls import NAME
from app.ai_story import names_remember
from app.ai_turn import QUOTED_SPEECH, another_speaker


_END = ' ，,。？?！!…~～呀啊哦哇嘛吧呢啦吗么'
_TITLE = r'(?:《[^《》\r\n]{1,48}》|(?i:remember|リメンバー))'
_WHEN = r'(?:今晚|今晚上|今天|现在|这会儿|睡前|这次|这回)?'
_WISH = r'(?:我)?' + _WHEN + r'(?:真的|有点|特别|好|很|就|突然|还|也|再){0,2}想(?:再)?听(?:听|一听|一下)?'
_ASK = (r'(?:那|那么|要不|不如)?(?:(?:你)?' + _WHEN + r'|' + _WHEN + r'你)'
        r'(?:能不能|能|可以|可不可以|愿不愿意|要不要|请你?|麻烦你?)?')
_TO_ME = r'(?:给我|为我|替我|给我们|给大家)'
_ENDING = r'(?:好不好|行不行|好|可以|行|成)?'

# Match a complete utterance. A request for the story of a song, a compliment
# or someone else singing still belongs to the ordinary conversation.
_TIRED_START = (r'(?:(?:我)?' + _WHEN + r'(?:好累|有点累|好困|睡不着了?|快睡了|想睡了)'
                r'(?:[,。 ]+|(?=你|给我|为我|可以|能|请|我?想听|' + NAME + r'))'
                r'(?:' + NAME + r'[, ]*)?)?')
_WANT_TO_HEAR = (r'(?:那|那么|要不)?(?:' + _WISH + r'|' + _WHEN + r'(?:可以|能不能|能)听)'
                 r'(?:你|你来|' + NAME + r')')
_INVITE = r'(?:' + _TITLE + r'[, ]*)?' + _ASK + r'(?:现在)?(?:再)?(?:' + _TO_ME + r')?'
_SING = re.compile(
    _TIRED_START + r'(?:' + _WANT_TO_HEAR + r'|' + _INVITE + r')(?:清唱|唱|哼)'
    r'(?:一?首歌?|一?支歌|两句歌?|几句|一句|一小段歌?|一段|个歌|歌|一遍|一回|一次|一个|[这那]首歌?|一下)?'
    r'(?:' + _TITLE + r')?(?:' + _TO_ME + r'(?:听听|听)?|来听听|哄哄我|哄我(?:睡觉|入睡|睡))?[, ]*' + _ENDING)
_TITLE_IN = re.compile(_TITLE)
_TIRED = re.compile(r'好累|有点累|好困|睡不着|快睡了|想睡了|哄我睡|哄我入睡|睡前')
_ABILITY = re.compile(r'(?:你|' + NAME + r')(?:会不会|真的会|会|擅长)(?:唱歌|唱' + _TITLE + r')')
_VOICE = re.compile(_ASK + r'(?:在这里|在这儿)?(?:给我)?(?:直接|会)?(?:发|用)(?:一条|一段|段|条|个|一下)?语音'
                    r'(?:给我|让我听听|和我聊天|聊天|说话)?' + _ENDING)
_MUSIC = re.compile(_WISH + r'(?:一首歌|首歌|歌|音乐)')
_ORDER = re.compile(r'(?:我)?(?:那|就)?(?:想|要|可以)?点(?:一首|首)?' + _TITLE + _ENDING)
_CHOICE = re.compile(r'(?:那|那就|就)?(?:我选|我想听|我点|来一首|点一首)?' + _TITLE)
_PICK = re.compile(r'(?:那|那就)?(?:你|小八)(?:自己|来|自己来)?(?:选|挑|决定)(?:一首|首歌|一首歌)?')
_INVITED = re.compile(r'(?:想听|听|唱|哼|点|选|挑)(?:我唱|我哼)?(?:什么|哪首|哪一首|哪一支)'
                      r'|(?:点|选|挑)(?:一首|首)(?:歌)?(?:吧|呀|吗|呢|怎么样|好不好)')
_WORRY = re.compile(r'[,。 ]*(?:但|但是|不过|可是|又)?(?:我)?(?:又)?(?:怕|担心|不想)你(?:太)?累(?:了|着)?$')
_REFER = re.compile(r'这首|那首|唱给我听|哼给我听|唱一遍|再唱一次')
_STOP = re.compile(r'算了|不唱了|不听了|换个话题|先不聊|改天|下次')
_OTHER_WORK = re.compile(r'电影|电视剧|游戏|小说|漫画|舞台剧|画集|绘本|书名')
_OTHER = re.compile(r'同名|也叫|也取名|也叫做|别人的歌|翻唱|改编|另一首|不是你的|自己的歌|我的歌|'
                    r'(?:我|朋友|同学|姐姐|妈妈|同事|室友|别人|他|她).{0,10}(?:写|创作|作曲|作词|做了首)')
_MUSIC_TOPIC = re.compile(r'歌|唱|音乐|曲子|听听|听了|想听')
_OFFER = re.compile(
    r'(?:(?:你|小八)(?:愿不愿意|要不要|想不想|想|愿意|要)听(?:听)?我'
    r'|(?:那|要不|这次|换)?我(?:先|也|来|先来|想)?(?:给你|为你)?)'
    r'(?:唱|哼)(?:一?首歌?|歌|两句|几句|一小段|这首|那首)?(?:' + _TITLE + r')?'
    r'(?:给你(?:听听|听)?)?[, ]*' + _ENDING)
_LATER = re.compile(r'[,。 ]*(?:不过|但是?|只是)?(?:你?不用现在(?:就唱)?|不是现在|不着?急|下次吧?|改天吧?|今天先不唱了?)$')
_NO_SOUND = re.compile(r'(?:(?:你|小八)(?:刚才|刚刚)?(?:唱了|发语音了)(?:吗|么|没)?[?。 ,]+)?'
                       r'(?:可是|但是)?(?:我)?(?:怎么|好像|刚才|还是)?(?:没(?:有)?听(?:见|到)|听不到|没收到语音)'
                       r'(?:歌声|你的声音|声音|你唱|你唱歌|你发的语音)?')


def _mentioned(text):
    if (not text or len(text) > 180 or another_speaker(text) or QUOTED_SPEECH.search(text)
            or not _TITLE_IN.search(text)):
        return False
    if _OTHER_WORK.search(text):
        return False
    return names_remember(text) or bool(_MUSIC_TOPIC.search(_TITLE_IN.sub('', text)))


def her_song(intent, question, previous):
    """A listener's work with the same name never inherits the singer's memories."""
    source = previous[-1] if intent == 'mentioned' and previous else question
    return (intent in ('named', 'chosen', 'mentioned', 'bedtime', 'concern') and names_remember(source)
            and not any(_OTHER.search(line) or _OTHER_WORK.search(line) for line in (question, *previous[-2:])))


def _direct(line):
    if _ABILITY.fullmatch(line):
        return 'ability'
    if _VOICE.fullmatch(line):
        return 'voice'
    if _MUSIC.fullmatch(line):
        return 'music'
    if _ORDER.fullmatch(line):
        return 'named'
    worry = _WORRY.search(line)
    request = line[:worry.start()] if worry else line
    if not _SING.fullmatch(request) or request in ('唱', '哼', '你唱', '你哼', '哼一下'):
        return ''
    if worry:
        return 'concern'
    if _TIRED.search(_TITLE_IN.sub('', line)):
        return 'bedtime'
    return 'named' if _TITLE_IN.search(line) else 'sing'


def singing_context(question, previous):
    """A counter-offer, a delay or an audio question is not a request to perform."""
    line = unicodedata.normalize('NFKC', question).strip(_END)
    if not line or len(line) > 100:
        return ''
    people = _TITLE_IN.sub('', line)
    if _OFFER.fullmatch(line) and ('你' in people or '小八' in people):
        return 'offer'
    delay = _LATER.search(line)
    if delay and _direct(line[:delay.start()]) in ('sing', 'named', 'bedtime'):
        return 'later'
    if _NO_SOUND.fullmatch(line) and previous and len(previous[-1]) <= 100:
        prior = unicodedata.normalize('NFKC', previous[-1]).strip(_END)
        if _direct(prior) in ('sing', 'named', 'bedtime', 'voice', 'concern'):
            return 'silent'
    return ''


def song_request(question, previous=(), reply=''):
    """Only the immediately preceding exchange can turn a bare title into an order."""
    line = unicodedata.normalize('NFKC', question).strip(_END)
    if not line or len(line) > 100:
        return ''
    direct = _direct(line)
    if direct == 'sing' and previous and _REFER.search(line) and _mentioned(previous[-1]):
        return 'mentioned'
    if direct:
        return direct
    if not previous or not reply or _STOP.search(reply) or not _INVITED.search(QUOTED_SPEECH.sub('', reply)):
        return ''
    if not (_CHOICE.fullmatch(line) or _PICK.fullmatch(line)):
        return ''
    prior = unicodedata.normalize('NFKC', previous[-1]).strip(_END)
    if len(prior) > 100 or _direct(prior) not in ('sing', 'music', 'bedtime'):
        return ''
    return 'pick' if _PICK.fullmatch(line) else 'chosen'
