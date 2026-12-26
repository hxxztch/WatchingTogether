"""Recognise the speaker's request without inferring a lasting mood or preference."""
import re

from app.ai_sharing import refers_to_contact
from app.ai_turn import QUOTED_SPEECH, another_speaker, without_titles


# Match a whole follow-up before consulting any earlier event. In particular,
# “你觉得我该怎么办” and “如果是你会怎么办” ask about different people.
_IN_YOUR_PLACE = r'(?:(?:要是|如果是|假如是|换作是?|换成?|要换成?|轮到)你(?:自己)?|你(?:要是|如果是)我)(?:的话)?'
_DO = r'(?:做|办|回复?[他她]?|跟[他她]说|说)'
ACTION_QUERY = re.compile(
    r'(?:那|所以|那你说)?[，, ]*(?:我想?问(?:的是)?)?(?:'
    r'(?P<self>(?:'
    rf'{_IN_YOUR_PLACE}(?:呢?[，,？? ]*你?(?:自己)?(?:会|打算)?怎么{_DO}|(?=呢|[？?]))'
    rf'|你(?:自己)?(?:会|打算|要)怎么{_DO})'
    r'(?:[，, ]*(?:没让你安排我|别替我决定|不用给我建议))?)'
    rf'|(?P<ask>(?:你觉得|你说)?我(?:该|应该|要|可以)?怎么{_DO})'
    rf'|(?P<other>(?:你觉得|你说)?[他她]们?会怎么{_DO}))[呢啊呀吗。？? ]*')
_FRIEND = r'(?:室友|朋友|同桌|同学|同事|姐姐|妹妹|哥哥|弟弟|队友|他|她)'
_ASKED_ME = re.compile(
    rf'(?:刚才|今天)?(?:(?:我?有|我的?)一?[个位]?)?{_FRIEND}(?:刚才?|刚刚|突然|又)?问我[，,:： ]*'
    r'[“「"]?(?:那|如果是你[，, ]*)?你(?:自己)?会怎么(?:做|办|选)[呀呢啊？? 。！!]*[”」"]?[。！! ]*')


def own_request(text):
    """Quoted words and titles cannot ask us to listen on the speaker's behalf."""
    if len(text) < 91 and _ASKED_ME.fullmatch(text.strip()):
        return ''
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
    r'(?P<wait>(?:听我|让我|等我)(?:先|慢慢|把话)?[讲说]完(?:再(?:' + _SUGGEST + '|' + _HELP_ME + r'))?'
    r'|我(?:都|还|又)?没(?:有)?[讲说]完|(?:只要|就|先)听我[说讲](?!完)(?:说|讲)?(?:就好|就行)?)'
    r'|(?P<listen>(?<!要)(?:别|不用|不必|不要|不需要|不想听|谁(?:要|让)你|'
    r'(?:不是|没有|没)(?:想|要)?(?:来)?(?:(?:让|叫|找|要)你|问你?|听))'
    r'(?:再|急着|你|你的|给我|告诉我|问我){0,3}(?:' + _SUGGEST + '|' + _HELP_ME +
    r'|帮我想想|教我怎么做|出主意|想办法|建议|讲道理|我?(?:应该|该)?怎么办|(?:自己)?会怎么(?:办|做))'
    r'|(?:没|没有|别)(?:问你|叫你说)(?:自己)?会怎么(?:办|做)'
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
_NOT_A_PAUSE = re.compile(r'(?:(?:没(?:有)?|不是|不想|不需要|不要)(?:想|要|让|叫)?你|(?:谢谢|感谢)你?)(?:先)?$')
_INTERRUPTION = re.compile(r'(?:[，, ]*(?:被|[我你他她]们?就|对方就)|就(?!好|行)|的|了没|了吗)')


def support_mode(own):
    if len(own) <= 70 and (action := ACTION_QUERY.fullmatch(own.strip())):
        return action.lastgroup
    mode = ''
    for match in _SUPPORT.finditer(own):
        kind = match.lastgroup
        before = own[max(0, match.start() - 16):match.start()].rstrip()
        after = own[match.end():match.end() + 12].lstrip()
        if (_DESCRIBING.search(before) or after.startswith(('的时候', '这句话', '这几个字', '的意思'))
                or (kind == 'wait' and (_NOT_A_PAUSE.search(before) or _INTERRUPTION.match(after)))):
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


_CLARIFY = re.compile(r'(?:这|那)(?:句|个)(?:话|问题)?是(?:[他她]|我朋友)问我(?:的)?')
_DISAGREE = re.compile(
    rf'(?:是|其实是|这次是)?我?(?P<who>{_FRIEND})[和跟]我?[他她]?的?(?:{_FRIEND}|家里人)'
    r'(?:之间|这两天|最近|今天|又|刚才|在)?(?:闹别扭|闹矛盾|吵架|吵了一架|拌嘴|闹翻)了?')
_UNKNOWN = re.compile(
    r'我(?:也|还)?(?:没(?:有)?(?:听明白|弄清楚|问清楚|搞清楚)|不知道|不清楚)'
    r'(?:[他她]们)?(?:为了什么|为什么|怎么了|怎么回事|发生了什么|原因)(?:吵架|闹别扭|闹矛盾)?')
_WISH = re.compile(
    rf'(?:刚才|后来|其实|结果)?我?(?P<who>{_FRIEND})(?:后来|自己|刚刚?|又)?(?P<direct>跟我|和我|亲口)?'
    r'(?:说|告诉我)[，,:： ]*(?P<quote>[“「"]?)(?P<subject>[他她我]?)(?:现在|今天|暂时|这会儿)?(?:只|就)?(?:想|要)?(?:先)?'
    r'(?:(?P<alone>(?:一个人|自己)(?:静一?静|待一?会儿?|安静一?会儿?)|静一静|不想被打扰|不想聊天)'
    r'|(?P<company>找个人?聊(?:聊|天|两句|一会儿?)|找个人?说说话|有人陪(?:陪|一会儿?)?|(?P<with_me>跟我聊(?:聊|两句|天)))'
    r'|(?P<write>让我给(?P<recipient>[他她])发(?:个|条)?消息))'
    r'(?:吧|呢|了)?[。！! ]*(?P<end>[”」"]?)')
_CONTACT = re.compile(
    rf'(?:那|所以)?[，, ]*(?:你觉得|你说)?我(?:现在|这时候)?(?:要不要|该不该|要|该|应该|能不能|还要不要)'
    rf'(?:现在|主动|先)?(?:给|跟|去找)(?P<who>{_FRIEND})(?:发(?:个|条)?(?:消息|信息|微信)|说说话|聊聊)(?:吗|呢|呀)?')
_ANSWER_LATER = re.compile(
    r'(?:(?:这(?:个问题|题|一句))?(?:先)?(?:留着|放着|放一放|等等)(?:吧|啦)?[，, ]*)?'
    r'(?:这个问题|这题)?我(?:想|还是|等)?(?:明天|下次|改天|晚点|等会儿|一会儿)再(?:告诉你|回答你?|答你?|回你)(?:吧|好不好)?')


def _wish(raw):
    """Respect a third person's stated wish without inventing a reason for it."""
    if not raw or len(raw) > 86 or raw.rstrip().endswith(('?', '？')):
        return None
    match = _WISH.fullmatch(raw.strip().rstrip('。！! '))
    if not match or {'“': '”', '「': '」', '"': '"', '': ''}[match['quote']] != match['end']:
        return None
    # 我 inside direct speech refers to the friend. In an indirect report
    # it can refer to the listener. Do not guess who a second pronoun means.
    if match['quote']:
        if match['subject'] not in ('', '我') or match['write'] or match['with_me']:
            return None
    elif match['recipient'] not in (None, match['who']):
        return None
    elif match['subject'] not in ('', match['who']):
        if (not match['direct'] or match['who'] in ('她', '他') or match['subject'] not in ('她', '他')
                or not refers_to_contact(match['subject'], match['who'])):
            return None
    return match


def request_for_space(previous):
    """Return the speaker and the offset of the request before any contact question."""
    if not previous:
        return '', 0
    contact = _CONTACT.fullmatch(previous[-1].strip().rstrip('。？！!?…~～ '))
    if contact:
        previous = previous[:-1]
    wish = _wish(previous[-1]) if previous else None
    if wish and wish['alone'] and (not contact or contact['who'] == wish['who']):
        speaker = wish['subject'] if wish['subject'] in ('他', '她') else wish['who']
        return speaker, len(previous) - 1
    return '', 0


def other_person_turn(question, previous, *, can_ask):
    if len(question) > 96:
        return ''
    raw = question.strip()
    text = raw.rstrip('。？！!?…~～ ')
    if _ASKED_ME.fullmatch(raw):
        return '他在转述别人问他的问题。他刚开始讲这件事。让他接着讲，只应一声。' + ('' if can_ask else '先别追问。')
    if _CLARIFY.fullmatch(text):
        return '你刚明白是谁问谁。原来他在转述别人的问题。只说你明白了。'
    if _ANSWER_LATER.fullmatch(text) and previous:
        return '他想晚点再回答。答应他。用几个字告诉他不着急。'
    if _DISAGREE.fullmatch(text) and not raw.endswith(('？', '?')):
        return '他在讲另外两个人有点不愉快。只应一声，先别猜原因。'
    if wish := _wish(raw):
        if wish['alone']:
            return '他在转述对方想独处一会儿。只用中文应他一声。'
        if wish['write']:
            return '他在转述对方想收到他发的消息。是对方的意愿。只表示听明白了。'
        if '陪' in wish['company']:
            return '他转述的是对方想有人陪一会儿。只说你明白对方想有人陪。'
        return '他转述的是对方想找个人聊聊。只说你明白是对方想聊天。'
    if not previous:
        return ''
    if contact := _CONTACT.fullmatch(text):
        wish = _wish(previous[-1])
        if not wish or wish['who'] != contact['who']:
            return ''
        if wish['alone']:
            return '对方刚说想一个人静静。他问你怎么办。建议他先别发消息，让对方独处一会儿。一句话。'
        if wish['write']:
            return '对方明确请他发消息。建议他自己发一句简短的问候。不代发。'
        return '你同意发消息。他可以问对方现在愿不愿意聊。只建议他发一条。'
    last = previous[-1].strip().rstrip('。？！!?…~～ ')
    if _UNKNOWN.fullmatch(text) and _DISAGREE.fullmatch(last):
        return '他也没听明白那两个人为什么闹别扭。你也还不知道原因。简单应一声，别猜原因。'
    if not (action := ACTION_QUERY.fullmatch(raw)):
        return ''
    for line in reversed(previous[-3:]):
        context = line.strip().rstrip('。？！!?…~～ ')
        if talk := _DISAGREE.fullmatch(context):
            if action['other'] and talk['who'] in ('他', '她') and talk['who'] in action['other']:
                return '对方还没说自己的打算。你也猜不准。只说你不知道，别替对方揣测。'
            if action['self']:
                return '假如你和朋友闹别扭，你自己会怎么做？用“我会先听听朋友”起头说一句。'
            break
        if not (_UNKNOWN.fullmatch(context) or ACTION_QUERY.fullmatch(line.strip())):
            break
    return ''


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
