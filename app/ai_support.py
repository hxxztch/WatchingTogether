"""Recognise the speaker's request without inferring a lasting mood or preference."""
import re

from app.ai_turn import QUOTED_SPEECH, another_speaker, without_titles


def own_request(text):
    """Quoted words and titles cannot ask us to listen on the speaker's behalf."""
    outer = QUOTED_SPEECH.sub('…', without_titles(text))
    if another_speaker(outer) or re.match(r'^(?:如果|要是|假如|假设)(?:我|他|她|有人)说', outer):
        # A comma right after “说” introduces the quotation. The next clause
        # can still be a real request, e.g. “同事说我做得不好，怎么办？”.
        lead = re.sub(r'(?:说|问我?|写道|告诉我|提到|发来)[，,：: ]+', '', outer, count=1)
        clauses = re.split(r'[，,。！？!?；;…]', lead, maxsplit=1)
        return clauses[1] if len(clauses) > 1 else ''
    return outer


# Listen for a whole request before looking for a word such as 怎么办 inside
# it. Only the speaker's own words reach this point. An explicit change of
# mind can supersede an earlier request, even without a comma in between.
_HELP_ME = r'(?:帮我|替我|给我)(?:想(?:想|个|一个)?办法|出(?:个|一个)?主意)'
_SUGGEST = r'(?:给我?|提)(?:一?点|些|几个)?建议'
_SUPPORT = re.compile(
    r'(?P<wait>(?:听我|让我|等我)(?:先|把话)?[讲说]完(?:再(?:' + _SUGGEST + '|' + _HELP_ME + r'))?'
    r'|我(?:都|还|又)?没(?:有)?[讲说]完|(?:只要|就|先)听我[说讲](?!完)(?:说|讲)?(?:就好|就行)?)'
    r'|(?P<listen>(?<!要)(?:别|不用|不必|不要|不需要|不想听|谁(?:要|让)你|'
    r'(?:不是|没有|没)(?:想|要)?(?:来)?(?:(?:让|叫|找|要)你|问你?|听))'
    r'(?:再|急着|你|你的|给我|告诉我|问我){0,3}(?:' + _SUGGEST + '|' + _HELP_ME +
    r'|帮我想想|教我怎么做|出主意|想办法|建议|讲道理|我?(?:应该|该)?怎么办)'
    r'|(?:我就|只(?:是)?想|就想)(?:吐槽|抱怨)|(?:别|不用|不要)安慰|别劝|不想听道理)'
    r'|(?P<unsure>(?:不知道|不清楚|没想好)(?:自己|我)?(?:应该|该|能|要)?怎么办)'
    r'|(?P<self>你(?:自己)?会怎么(?:办|做)|(?:(?:换成|如果是|要是|换作)你|你(?:要是|如果是)我)(?:的话)?'
    r'[，, ]*你?会?怎么(?:办|做|选))'
    r'|(?P<other>[他她]们?(?:会|该|能|要)怎么办)'
    r'|(?P<ask>' + _HELP_ME + '|' + _SUGGEST + r'|'
    r'你有(?:没有)?(?:什么|啥|别的)?(?:好)?(?:主意|办法|建议)|想听听?你的?建议|'
    r'怎么办|帮我想想|你觉得(?:我)?该|怎么改|能教我)')
_DESCRIBING = re.compile(
    r'(?:(?:朋友|同事|同学|同桌|老师|室友|对方|[哥姐弟妹爸妈]{2}|[他她]们?)(?:刚刚?|又|都|也|还|自己)?|'
    r'(?<!想)问过?[你我他她](?:应该|该)?|不是|不喜欢你|喜欢听你|你是不是觉得|没人|没有人|不)$')


def support_mode(own):
    mode = ''
    for match in _SUPPORT.finditer(own):
        kind = match.lastgroup
        before = own[max(0, match.start() - 16):match.start()].rstrip()
        after = own[match.end():match.end() + 12].lstrip()
        if (_DESCRIBING.search(before) or after.startswith(('的时候', '这句话', '这几个字', '的意思'))
                or (kind == 'wait' and re.match(r'(?:[，, ]*(?:他|她|对方|你)就|就(?!好|行)|的|了没)', after))):
            continue
        # A disclosure by itself doesn't rescind “只想吐槽”. When he asks to
        # finish speaking, “别给建议” reinforces the pause.
        if (mode and kind == 'unsure') or (mode == 'wait' and kind == 'listen'):
            continue
        mode = kind
    return mode


_ONLY_REQUEST = re.compile(
    r'(?:那|我|你|先|就|不用|现在|还是|这回|这次|想|请|能不能|麻烦|可以|能|好|的|了|吧|嘛|吗|呀|啊|呢|[，,。！？?!…\s])*')
_LATE = re.compile(r'赶不上(?:电影|开场|约|见面|放映|首映|饭局|演出|车|了)|来不及(?:赶到|到了)|'
                   r'要迟到|要晚到|得迟到|不能准时|没法准时')
_SHARED = re.compile(r'约好|说好.{0,5}一起|[跟和].{1,6}约了|有人等我|在等我|等着我')
_CANCELLED = re.compile(r'(?:节目|演出|表演|活动|比赛|排练).{0,10}被(?:临时|突然)?(?:删|撤|取消|拿下|砍)')
_CLOSED = re.compile(r'(?:图书馆|体育馆|自习室|商店|店里|书店|商场|场馆|展馆).{0,12}(?:关门|打烊|闭馆)了')
_UNCERTAIN = re.compile(
    r'如果|假如|假设|要是|的话|万一|还记得|记不记得|后来|上次|昨天|去年|写个|设定|编个|演一|'
    r'不(?:是|会|用|再|一定)|没有|没(?:有)?(?:约|被|关)|差点|以为|赶得上|来得及|已经解决|'
    r'他们|她们|[跟和](?:你|小八|八千代)|你(?:和|跟)我|'
    r'(?:你|[他她]们?|朋友|同学|同事|室友)(?:快|就|也|可|说|又|才|都|自己|还|马上)?(?:要迟到|赶不上|来不及|要晚到)')
_NOTIFIED = re.compile(r'联系|说过|说了|告诉|通知|打[过了]?电话|发.{0,6}(?:消息|信息|微信|短信)|知道了|报备|报过')


def request_only(own):
    """Exclude messages containing an additional event or a new subject."""
    return bool(_ONLY_REQUEST.fullmatch(_SUPPORT.sub('', own)))


def practical_advice(question, adjacent, *, accepted=False):
    """Only use the last difficulty when a short message asks about that same difficulty."""
    own = own_request(question)
    if not accepted and support_mode(own) != 'ask':
        return ''
    problem = own_request(adjacent[-1]) if adjacent and (accepted or request_only(own)) else own
    if not problem or another_speaker(problem) or _UNCERTAIN.search(problem):
        return ''
    lead = '他愿意听你出主意了。' if accepted else '他现在主动来商量了。'
    if _LATE.search(problem) and _SHARED.search(problem) and '我' in problem and not _NOTIFIED.search(problem):
        step = '建议他自己跟约好的人说会迟到，免得对方干等。别代发，别猜时间、原因或安排。'
    elif _CLOSED.search(problem) and not re.search(r'查过|查了|知道|问过|确认|几点|时间|明[天早]', problem):
        step = '建议他现在查查开放时间，确认下次几点开门再去。别猜时间。'
    elif _CANCELLED.search(problem) and not re.search(r'因为|原因|问[过了]|知道|解释|说是', problem):
        step = '建议他先找负责安排的人问清变动的原因。'
    else:
        return ''
    return lead + '你在屏幕另一端，没在现场。用第二人称给他一句建议。' + step
