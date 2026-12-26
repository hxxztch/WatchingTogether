"""Interpret a short answer only against the last visible, direct offer."""
import re

from app.ai_turn import another_speaker


# Match a complete final question. A choice, a quote or a negative question
# cannot tell us which part of the previous reply an “嗯” was meant for.
_OFFER = re.compile(
    r'(?:那|所以)?(?:你)?(?:还)?'
    r'(?:(?P<story>(?:想不想|想|要不要|要)(?:再|继续|接着)?听(?:下去|这个故事(?:的下文)?|后面(?:的故事)?|我(?:接着|继续|往下)?[讲说](?:下去)?)?'
    r'|(?:要不要|要|想不想|想让)我(?:接着|继续|往下)[讲说](?:下去)?)'
    r'|(?P<company>(?:要不要|要|想不想|想让)我(?:在这儿?)?陪陪?你(?:安静地?)?(?:待|坐|呆)?(?:一?会儿?|一下)?)'
    r'|(?P<advice>(?:要不要|要|想不想|想让)我(?:帮你|替你|跟你一起)?(?:想(?:想|个|一个)?办法|出(?:个|一个)?主意|给你点建议)'
    r'|(?:想不想|想|要不要|要)听听?我的(?:建议|主意))'
    r'|(?P<share>(?:想不想|想|要不要|愿不愿意|愿意)(?:(?:跟我|和我|给我)(?:说说|讲讲|聊聊|说|讲)(?:看|这件事)?'
    r'|[说讲]给我听)))'
    r'(?:吗|么|嘛|呀|呢|啊)?')
_STORY_LEAD = re.compile(r'(?:那时候|那会儿|刚才|后来|当时|其实)?(?:我|小八|这故事|这个故事|故事)[^，,：:“「『"!?？！\n]{1,48}[呢啦了呀哦啊]')
_THANKS = r'(?:[，,。 ]*谢谢(?:你|小八)?[啦哦呀]*)?'
_YES = re.compile(r'(?:嗯{1,2}[，, ]*)?(?:嗯{1,3}|好[的哒]?|行|可以|当然(?:好|可以|想|要)?|想|要的?|愿意)[呀啊啦哇呢呐哦噢]*')
_LISTEN = re.compile(r'(?:(?:我)?(?:当然|还)?(?:想|要)听(?:下去)?|那?你?[说讲]吧)[呀啊啦哇呢呐哦噢]*')
_NOT_NOW = re.compile(r'(?:我)?(?:今天|现在)?(?:先|暂时)?不(?:想|用)?听[了啦吧呀哦啊]*' + _THANKS)
_NO = re.compile(r'(?:嗯[，, ]*)?(?:我)?(?:现在|今天)?(?:先|暂时)?(?:不|不要|不想|不用|不必|(?:还是)?算了)'
                 r'[了啦吧呀哦啊]*' + _THANKS)
_PUZZLED = re.compile(r'(?:嗯+|啊|诶|咦|欸)[？?]+')
_REPEATING = re.compile(r'^(?:我是说|我(?:刚才)?是想?问(?:你(?=[，,：: ]))?)[，,：: ]*')
_OFFER_MEANING = {
    'story': '还想不想听这个故事的下文',
    'company': '要不要你陪他待一会儿',
    'share': '愿不愿意把刚才的事说给你听',
    'advice': '想不想听你的建议',
}
_CUES = {
    'decline': '他婉拒了刚才的提议。让他知道不勉强，几个字就够了。不再劝他，也别追问。',
    'company': '他愿意让你陪一会儿。让他知道你在就够了，留点安静，不问原因、不给主意。',
    'share': '他愿意说给你听。你是听的人。用一句简短的陈述句告诉他你在听，等他开口。别把他的事说成自己的。',
    'advice': '他愿意听你出主意了。按他刚才说的难处，给一个现在能做的小建议。别猜原因、发号施令或再问他要不要听。',
}


def short_assent(message):
    """An acknowledgement alone does not establish a story or a choice."""
    return bool(_YES.fullmatch(message.strip().rstrip('。！!~～ ')))


def _direct_offer(reply):
    last = reply.rstrip()
    if not last.endswith(('？', '?', '吗', '么')):
        return ''
    tail = re.split(r'[。！!？?\n]', last.rstrip('？?'))[-1].strip()
    lead, comma, question = _REPEATING.sub('', tail).replace(',', '，').rpartition('，')
    offer = _OFFER.fullmatch(question.strip())
    if not offer:
        return 'reported' if another_speaker(tail) and '问你' in tail else ''
    kind = offer.lastgroup
    if comma and not (kind == 'story' and _STORY_LEAD.fullmatch(lead) and not another_speaker(lead)
                      and not re.search(r'说过|问|还是|或者|转述|台词|如果|假如', lead)):
        return ''
    return kind


def repeated_offer(question, previous, repeated):
    """One clarification can repeat an invitation, never introduce a new subject."""
    if not _PUZZLED.fullmatch(question.strip().rstrip('。！!~～ ')):
        return False
    simple = _REPEATING.sub('', repeated.strip()).rstrip('？? ')
    match = _OFFER.fullmatch(simple)
    return bool(match and match.lastgroup == _direct_offer(previous))


def answer_to_offer(message, reply, *, explain=False):
    """Return (response type, cue). No tool, memory or preference inference."""
    if not reply or len(message) > 32:
        return '', ''
    answer = message.strip().rstrip('。！!~～ ')
    if _PUZZLED.fullmatch(answer):
        intent = 'puzzled'
    elif _NO.fullmatch(answer):
        intent = 'decline'
    elif short_assent(answer):
        intent = 'accept'
    elif _LISTEN.fullmatch(answer):
        intent = 'listen'
    elif _NOT_NOW.fullmatch(answer):
        intent = 'pass'
    else:
        return '', ''
    kind = _direct_offer(reply)
    if kind in ('', 'reported'):
        if intent == 'accept' and kind == 'reported':
            return 'reported', '他只应了一声。刚才在聊别人问他的话。应一声听他往下说，别代那个人接着问或讲故事。'
        return '', ''
    if intent in ('listen', 'pass') and kind not in ('story', 'advice'):
        return '', ''
    if intent == 'puzzled':
        if explain:
            return 'puzzled', ('他这声带着疑问。用一句陈述句解释你刚才想知道他' + _OFFER_MEANING[kind]
                               + '。说清楚就停，留给他决定。')
        return 'puzzled', ('他这声带着疑问。刚才没听清你问什么。只用一句简短的问句问他' +
                           _OFFER_MEANING[kind] + '。等他回答，先别往下讲。')
    if intent in ('decline', 'pass'):
        if kind == 'story':
            return 'decline', '他婉拒了刚才的提议。用一句随和的口语告诉他今天就讲到这儿。不解释，不追问。'
        return 'decline', _CUES['decline']
    return kind, _CUES.get(kind, '')
