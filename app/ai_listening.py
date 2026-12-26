"""Respect a speaker's request to finish, using only a contiguous exchange."""
import re

from app.ai_support import own_request, support_mode
from app.ai_turn import QUOTED_SPEECH, another_speaker, topic_transition, without_titles


_TELL = re.compile(r'(?:(?:我)?有一?[件个点句]?(?:小?事儿?|话|问题)(?:情)?(?:想|要)?(?:跟你[说讲]|[说讲]给你听|问你)'
                   r'|我(?:有点|有几句)话想(?:跟|和|对)你说|我(?:想|能不能)(?:跟|和)你[说讲]一?件事)')
_HESITATE = re.compile(r'(?:(?:等一?下|等等|等一等|等一会儿?|让我想想)[，, ]*)?'
                       r'我(?:还|一时|有点|也)?(?:没想好|不知道|不太知道|没想清楚)(?:该|要)?(?:怎么|怎样)(?:跟你)?'
                       r'(?:说|开口|讲|说起|说才好)(?:这件事)?')
_WAIT = re.compile(
    r'(?:(?:我想从头|我想|先|从头|慢慢){0,4}[说讲][，, ]*)?'
    r'(?:你|先|可以|能不能|请|这次|这回|听着|就|暂时|[，, ]){0,6}'
    r'(?:别|不要|不用)(?:先|中途|再)?(?:打断我|插话|抢话|插嘴)(?:吗|好不好|好吗|行吗)?')
_FINISH_REQUEST = re.compile(
    r'(?:^|[，,。！!… ])(?:你|请|先|就|只要|可以|能不能|这次|这回|稍微|再| ){0,6}'
    r'(?:(?:听我|让我|等我)(?:先|慢慢|把话)?[说讲]完|我(?:还|都|又)?没(?:有)?[说讲]完|'
    r'(?:先|就|只要)听我[说讲](?:说|讲)?)'
    r'(?:[，, ]*(?:好不?好|好吗|吗|行吗|就好|就行|(?:再|先别|别|不用)(?:给我?|提)(?:一?点|些)?建议))?$')
_FUNNY = re.compile(
    r'(?:我|今天|刚才|刚刚?|刚才我|[，, ]){0,4}(?:在(?:楼下|学校|家里?|路上|车上|门口))?'
    r'(?:碰到|遇到|碰见|看见|听到|有)了?一?件(?:特别|很|挺|超|可)?(?:好笑|有趣|好玩|搞笑|有意思)的事(?:情|儿)?'
    r'(?:想(?:跟你[讲说]|[讲说]给你听))?')
_CONTEST = re.compile(r'(?:那|所以)?(?:你(?:说|觉得))?(?:咱俩|咱们俩|我们俩|你和我|我和你)'
                      r'谁(?:学|模仿)得(?:更|比较)?像')
_CRACK_UP = re.compile(r'(?:悄悄告诉你|偷偷告诉你|其实|说实话|[，, ]){0,3}我(?:自己|也)?'
                       r'(?:学|模仿|演|唱|讲|说|笑|跳|念)到一半(?:就|也|已经)?笑场了')
_SECRET = re.compile(r'(?:这件?事|这个秘密)(?:就|只有|只要)?(?:咱俩|咱们俩|我们俩|你和我|我和你)'
                     r'知道(?:就好|就行|[，, ]*好吗|[，, ]*好不好)')
_SHORT_NOD = re.compile(r'[嗯唔哦]+[。…~～!！ ]*')
_LISTENING = re.compile(r'(?:嗯|好|[，, ]){0,3}我?(?:在?听着?|在这儿?|在)(?:的|呢|呀|啊)?[。…~～!！ ]*')
_END = re.compile(r'(?:好啦?|好了|好吧|嗯|行啦?|这下|现在|就|那|这回|[，, ]){0,5}'
                  r'(?:我(?:已经|终于|都|算是)?[说讲]完了?|我想[说讲]的就是这些|我要[说讲]的就这么多)')
_HAND_BACK = re.compile(r'(?:那|所以|这次|这回|现在|换我|想|我想|轮到|也|听听?|[，, ]){0,7}'
                        r'你(?:自己|会|来)?(?:怎么想的?|怎么看|觉得呢?|的(?:看法|想法)|有什么感觉)')
_PAUSE = re.compile(r'(?:…{1,8}|\.{2,9}|嗯{1,2}[.… ]*|呃[.… ]*|唔[.… ]*)[。~～ ]*')
_FRAGMENT = re.compile(r'.+(?:的?时候|那一刻|以后|之后|以前|之前|那会儿?|一半|刚要|结果|然后|后来|可是|但是|没想到)$')
_REVEAL = re.compile(r'(?:(?:其实|没错|对|然后|[，, ]){0,3}(?:那个人|那个家伙|那家伙|另一个人)(?:就|正|居然)?是我)')
_OTHER_TURN = re.compile(
    r'你|您|大家好|小八|八千代|月读|彩叶|辉夜|如果|假设|要是|不说了|不讲了|先不聊|不提了|算了|'
    r'这事先|换一?个|换话题|记住|忘掉|别问|别猜|先别|谢谢|晚安|再见|睡了|不聊了|'
    r'(?:^|[，,！!。 ])(?:请(?!假)|能否|能不能|麻烦|给我)|帮我|给我(?:想|找|讲|出|说|唱)|建议|主意|安慰|提醒|教我|说说|讲讲|告诉我|试试|复述|改成|查一|翻译|搜索|'
    r'危险|急救|救命|求救|受伤|报警|医院|出事|威胁|不想活|自杀|自残|伤害|快死|痛苦|'
    r'为啥|怎么办|为什么|哪[一里个儿]|怎么|什么|谁|多久|几时|[吗么呢吧]$|[?？\n]')
_EVENT = re.compile(r'我|[他她它]|有人|有个|发现|结果|第一|一开始|原来|刚好|接着|然后|后来|正好|突然|'
                    r'当时|就|下台|台上|门口|到了|见到|见了|真的|已经|最后|也|只有|了')


def _plain(raw):
    return raw.strip().rstrip('。！!？?呀啊吧啦嘛哦呢～~ ') if raw and len(raw) <= 86 else ''


def _waiting(text):
    # "我还没说完她就走了" describes an interruption. "谢谢你听我
    # 说完" closes it. Neither grants a new stretch of speaking time.
    if not text or '谢谢' in text or '感谢' in text or _END.fullmatch(text):
        return False
    if _WAIT.fullmatch(text):
        return True
    # A cue about the current speaker must end at the request itself.
    # “昨天你听我说完了” and “让我讲完这句话的人” are part of a story.
    return bool(_FINISH_REQUEST.search(text) and support_mode(own_request(text)) == 'wait'
                and not re.search(r'以后|下次|每次|刚才说|先前说|的时候|如果|假如|要是|他说|她说', text))


def hearing_request(question):
    """A pause, a request for the floor, or a simple opening. No saved mode."""
    text = _plain(question)
    if not text:
        return ''
    if _TELL.fullmatch(text):
        return '他有话想跟你说。你在听，让他尽管说。只说几个字。'
    if _FUNNY.fullmatch(text) and not re.search('[?？]', question):
        return '好笑的事他还没讲呢。你正好想听。用“快”开头，让他说说这件事。'
    if _CONTEST.fullmatch(text):
        return '你还没见过他学，但你有点好胜。顽皮地说比过才知道。'
    if _CRACK_UP.fullmatch(text) and not re.search('[?？]', question):
        return '原来他半途笑场了。你觉得自己说不定更早就会笑场。用“我可能”开头，十个字。'
    if _SECRET.fullmatch(text):
        return '他请你保密。用“我”开头，悄悄答应他。'
    if _HESITATE.fullmatch(text) and not re.search('[?？]', question):
        return '他还在找词。轻声说你不着急，用“我”开头。'
    if _waiting(text):
        return '他还没说完。让他接着讲。用“好”开头，说你在听。'
    return ''


def _report(raw):
    text = _plain(raw)
    return (text and not _OTHER_TURN.search(raw.rstrip('。!！~～ ')) and not QUOTED_SPEECH.search(raw)
            and without_titles(raw) == raw and not another_speaker(raw) and not topic_transition(raw)
            and (_EVENT.search(text) or _FRAGMENT.fullmatch(text)))


def _from_her_side(raw):
    # Rephrase unquoted, unambiguous first-person subjects only. The original
    # messages are never changed and the result stays in a separate data field.
    if re.search(r'我们|咱|自我|忘我|无我|小我|大我|非我|故我|你|您|说(?!完)|告诉|写着|问|喊|叫我|台词', raw):
        return ''
    return raw.replace('我', '你')


def _account(previous):
    parts = []
    for raw in reversed(previous[-8:]):
        text = _plain(raw)
        if _waiting(text):
            return list(reversed(parts))
        if _PAUSE.fullmatch(raw.strip()) or _HESITATE.fullmatch(text):
            continue
        if not _report(raw) or _END.fullmatch(text) or _REVEAL.fullmatch(text):
            break
        parts.append(raw)
    return None


def listening_reply(question, previous, last_reply=''):
    """Used after specific questions, problems, choices and offers have had priority."""
    if not previous:
        return '', {}
    text = _plain(question)
    last = _plain(previous[-1])
    pause = bool(_PAUSE.fullmatch(question.strip()))
    if pause and (_HESITATE.fullmatch(last) or _TELL.fullmatch(last)):
        return '他安静了一会儿。只说你在，轻轻的几个字。', {}
    end = not re.search(r'[?？]', question) and _END.fullmatch(text)
    finished = _END.match(text)
    handoff = text[finished.end():].lstrip('，,。!！ ') if finished else text
    back = _HAND_BACK.fullmatch(handoff)
    if not (end or back or pause or _report(question)):
        return '', {}
    prior = previous[:-1] if back and _END.fullmatch(last) else previous
    parts = _account(prior)
    if parts is None:
        return '', {}
    if back:
        # An explicit invitation ends the pause. If the story is unclear the
        # ordinary conversation, with its full history, is more useful.
        details = [_from_her_side(line) for line in parts[-2:]]
        if not details or not all(details):
            return '', {}
        return ('他刚讲的是他自己的事。你没有在场。说给他听，你最在意他说的哪件事。用“你说”开头，十五个字。',
                {'他刚讲的事': details})
    if end:
        return '他讲完了。你很珍惜他跟你说这些。用“谢谢你”开头，只谢他愿意说。', {}
    if pause:
        if _SHORT_NOD.fullmatch(last_reply.strip()):
            return '他正在停顿。你会等一会儿。用“我”开头安静地说你在。', {}
        return '他正在停顿。你不着急。只回一个轻轻的语气词。', {}
    if _REVEAL.fullmatch(text):
        if parts and re.search('一?个(?:人|家伙)|有人', parts[-1]):
            return '他揭晓了，你刚知道竟然是他，惊叹一句，用“居然是你”开头。', {}
        return '', {}
    if _FRAGMENT.fullmatch(text):
        return '他还没讲完。你在听，轻轻应一声就好。只回一个语气词。', {}
    if not parts:
        return '他还在讲这件事，你不想打岔。只说你在听。用“我”起头，四五个字。', {}
    if re.match('一开始|本来|起初|原先|开始的?时候', text):
        return '他还在讲这件事。你听到了，轻轻地用一个“嗯”字起头，只说三四个字。', {}
    if _LISTENING.fullmatch(last_reply.strip()):
        if '听' not in last_reply:
            return '他还没说完，你在听。他可以慢慢讲。用“慢慢”起头，不打岔。', {}
        return '他还在说。你在听。安静地用“我”开头，只说你愿意等。', {}
    return '他还没说完。只告诉他你在听，几个字，不反问。', {}
