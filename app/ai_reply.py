"""Separate spoken chat from unrequested stage directions, then time the speech."""
import re

from app.ai_calls import LOCAL_ADDRESS
from app.ai_dialogue_examples import original_dialogue_requested
from app.ai_knowledge import wants_sources
from app.ai_persona import TURN_REMINDER, quiet_guidance, reply_correction, rephrase_only, restatement_request, split_voice_feedback
from app.ai_social import hurt_by_name
from app.ai_turn import (PAIRS as _PAIRS, QUOTED_SPEECH, active_request, ends_talk, length_request,
                         requests_verbatim, without_titles)
from app.ai_voice import requests_question_list, separate_turn_habit, story_handoff, voice_hint


AUTO_DELIVERY_LIMIT = 120
# Soft limits for an ordinary exchange. Never truncate the model's answer.
CHAT_LENGTH = 60
_UNFINISHED = ('，', ',', '、', '：', ':', '—')
# A line wrap after a bare subject or connector is not a new sentence.
_LEAD = r'(?:其实|可是|但是|不过|所以|因为|要是|然后|后来|倒是|而且|只是)'
_OPEN_PHRASE = re.compile(
    r'(?:(?:' + _LEAD + r'|那么?|这次|这回|下次|今天|明天|刚才|现在|原来)?(?:我(?:们)?|小八|八千代|人家)|'
    + _LEAD + r'|我觉得|我想说|我倒是觉得|小八觉得)[呢呀啊嘛]?')
# Only the period between two runs of Chinese prose. Dot runs, decimals,
# file extensions and Latin abbreviations are not Chinese stops.
_TYPED_PERIOD = re.compile(r'(?<=[\u3400-\u9fff》」』”）])\.(?=[\u3400-\u9fff《「『“])')
_LITERAL_DOT = re.compile(
    r'\.(?:中国|中國|公司|网络|網絡|香港|台湾|台灣|网址)(?=$|[\s/:，。？！、])|'
    r'\.[\w.-]{1,96}\.[a-zA-Z][a-zA-Z0-9]{0,9}(?![a-zA-Z0-9])')
_DEPENDS = ('但是', '但我', '可我', '可是', '不过', '只是', '因为', '所以', '其实', '尤其', '比如', '也就是说')
_MULTIPLE = re.compile(r'[？?]+[^？?]+[？?]|分别(?:是|说|讲|介绍|写|选|在|做|喜欢|怎么|什么)|'
                       r'各自(?:是|说|讲|介绍|写|选|在|做|喜欢|怎么|什么)|'
                       r'(?:比较|对比)一下|先.{1,30}(?:再|然后)(?:说|讲|问|聊|告诉|解释|介绍)|'
                       r'(?:推荐|举|列|说|讲|给我)[个出上来]{0,2}[两二三四五\d]+[个条首件部种点句]')
# Match a whole speaker label, never an alias inside a longer name or a work title.
_ALIAS = r'(?:(?:月[见見])?(?:八千代|ヤチヨ)|小八|Yachiyo)'
_LABEL = r'(?:\*\*)?(?:【' + _ALIAS + r'】|' + _ALIAS + r')(?:\*\*)?[ \t]*'
# A citation, command, list or quotation must stay easy to copy as one block.
_FORMATTED = re.compile(r'[\x60]|https?://|www\.|^[ \t]*(?:[-#>•|]|[*+] |[0-9]+[.、)）]|'
                        r'第[一二三四五六七八九十\d]+步|[一二三四五六七八九十]+、|'
                        r'来源[：:]|参考资料|出自《|(?!' + _LABEL + r'[：:])'
                        r'(?:\*\*)?(?:【\w{1,12}】|\w{1,12})(?:\*\*)?[ \t]*[：:])', re.I | re.M)
_END = '。！？!?'
_NAME = re.compile(r'[ \t]*' + _LABEL, re.I)
_LABEL_END = re.compile(r'[ \t]*[：:]')
_DIRECTION = re.compile(
    _ALIAS + r'?(?:轻轻地?|微微地?|悄悄地?|开心地?|笑着|小声地?|有些不好意思地?){0,2}'
    r'(?:歪(?:了歪|歪|着|了)?(?:小?脑袋|头)|眨(?:了眨|眨|巴|巴了两下|巴眨巴)?(?:双眼|眼睛|眼)|'
    r'点(?:了点|点|着)?头|摇(?:了摇|摇)?头|挥(?:了挥|挥)?手|摆(?:了摆|摆)?手|托(?:着|起)?(?:下巴|腮)|'
    r'抱紧(?:了)?(?:怀里的)?(?:吉祥物|玩偶)|凑(?:近(?:屏幕|了?一点点?)?|过来)(?:小声说)?|点亮放映机|'
    r'轻笑(?:了?一声)?|微笑|一笑|笑(?:了笑|眯眯|着说|出声)?|叹(?:了)?口气|深吸一口气|'
    r'(?:沉默|停顿|愣)(?:了)?(?:一下|片刻|一会儿?)|眼睛(?:一亮|亮了起来|亮晶晶的?)|'
    r'脸红(?:了)?|摊(?:了摊)?手|清了清嗓子|压低声音|小声(?:说|嘀咕)?|低声(?:说|嘀咕)?|压低嗓音)'
    r'[。！!…~～]*')
_WRAPPED = re.compile(r'（([^（）\n]{1,48})）|\(([^()\n]{1,48})\)|【([^【】\n]{1,48})】|'
                      r'\*\*（([^（）\n]{1,48})）\*\*|\*([^*\n]{1,48})\*')
_ABOUT_MARK = re.compile(r'(?:指的是|可以指|表示的是|代表的是|是(?:歌名|片名|书名|曲名|标题|个?表情|个?动作|什么意思|什么梗))')
_SIGNOFF = re.compile(
    r'[ \t]*(?:如果|若)(?:你|您)?还有(?:其他|别的|任何)(?:问题|疑问|需要|想了解的(?:内容)?)[，, ]*'
    r'(?:请|欢迎|可以)?随时(?:来)?(?:问我|告诉我|向我提问|联系我|找我)(?:哦|呀|吧)?[！!。~～]*$')
_WAIT = re.compile(r'^(?:八千代[，,、 ]*)?(?:等一下|等等|先等等|等一等|等下)[吧呀啊啦]?(?:[。！!，,、…\s]+|$)')
_STOP = re.compile(r'^(?:八千代[，,、 ]*)?(?:请|麻烦你)?(?:先)?'
                   r'(?:别说了|别讲了|不用说了|不用讲了|不用再说了|别继续了|说到这|讲到这|打住|停一下)'
                   r'(?:里|就好|就行|吧|啦|了)*[。！!，,、\s]*')
_RESUME_LEAD = (r'(?:好了|好啦|我回来了|我好了|我(?:今天|现在)?(?:不太?想说话|先不说|没心情说话)|还是刚才那件事)'
                r'[，,。！!…\s]*')
# The name may come before or after the greeting. Still require an entire
# invitation, never “接着播放”, a new question or a line of quoted dialogue.
_CONTINUE = re.compile(
    rf'(?:(?:{_RESUME_LEAD})?(?:{LOCAL_ADDRESS})?|{LOCAL_ADDRESS}{_RESUME_LEAD})'
    r'(?:(?:你|请你|请)?(?:接着(?:刚才的?)?[说讲]|往下[说讲]|继续[说讲]?)'
    r'(?:下去)?|我(?:还)?想(?:接着|继续)听)[吧呀啊啦。！!…~～\s]*')
_NEXT_QUESTION = re.compile(
    r'(?:八千代[，,、 ]*)?(?:请你|请|你)?(?:继续问|接着问|再问(?:我)?一?个(?:问题)?|下一个问题|下一问)'
    r'[吧啊呀啦。！!~～\s]*')
_REMAINDER = r'(?:剩下的|余下的|后面的?|下文|后半段)(?:话|内容|回复)?'
_FINISH = re.compile(
    r'(?:八千代[，,、 ]*)?(?:麻烦你?|请你?|你)?(?:直接|先)?(?:'
    r'(?:把)?' + _REMAINDER + r'[，, ]*(?:就|都|直接|给我){0,2}(?:全部|一次性?|一口气|一起)?'
    r'(?:[说讲发]完|发给我|发出来|显示出来)|'
    r'(?:一次性?|一口气|全部)(?:[说讲发]完|显示出来)|立即看完|显示全部|全部显示|接着[说讲]完)'
    r'[吧呀啊啦哦。！!…~～\s]*')
_ASK_APPROVAL = re.compile(
    r'(?:那|唔|嗯)?(?:你觉得我?)?(?:这样|这么|这次|这回|这句|现在)(?:说话?|讲|聊|回|回答|听起来|听着)?[，, ]*'
    r'(?:总算|总|应该|就|是不是|有没有|会不会|能不能|算是?|更|还|比刚才|比之前){0,3}'
    r'(?:(?:不|没|不像|不算|不那么像|没那么像|不是)(?:在)?(?:背台词|念稿子?|像(?:个)?客服|机械|生硬)|'
    r'(?:自然|日常|像我|像八千代|像(?:在)?聊天|顺耳|像个?人)(?:一点|一些|些|点|多了)?|'
    r'你(?:觉得)?(?:满意|听得惯)|符合你的要求)[了吧吗嘛呀呢啊哦~～]*[?？]+')


def continue_reply(message):
    """A standalone invitation can reveal an existing remainder or resume ordinary speech."""
    return bool(_CONTINUE.fullmatch(message.strip()))


def finish_reply(message):
    """Reveal an existing remainder only. New questions and playback have separate routes."""
    return bool(_FINISH.fullmatch(message.strip()))


def reply_interruption(message, *, previous=()):
    """Only used while revealing a reply. Playback commands remain independent."""
    text = message.strip()
    waiting = _WAIT.match(text)
    if waiting:
        text = text[waiting.end():]
        if not text:
            return 'stop'
    if ends_talk(text):
        return 'stop'
    match = _STOP.match(text)
    if match:
        if not text[match.end():]:
            return 'stop'
        if text[match.end()-1] in '。！!，,、 \n':
            return 'change'
    if quiet_guidance(text):
        return 'change'
    if text.startswith(('换个话题', '再换个话题', '先不聊这个', '不聊这个了', '聊点别的', '说点别的')):
        return 'change'
    preface, _ = split_voice_feedback(text)
    if preface or restatement_request(text) or (rephrase_only(text) and reply_correction(text, previous=previous)):
        return 'change'
    if (active_request(text) != text or text.startswith((
            '我说的是', '我的意思是', '我想听的是', '我问的是', '你听错了', '你理解错了', '我不是彩叶',
            '我又不是彩叶', '别把我当彩叶', '不是，我', '别背台词', '别背原文', '别给我安排'))):
        return 'change'
    return ''


def _literal(answer, question):
    return (original_dialogue_requested(question) or wants_sources(active_request(question))
            or requests_verbatim(question) or _FORMATTED.search(answer))


def _stage_end(text, i):
    """Only remove a whole, recognized gesture. Keep notes, credits and emoticons."""
    match = _WRAPPED.match(text, i)
    if match and not _ABOUT_MARK.match(text, match.end()):
        body = next(x for x in match.groups() if x)
        if text[i] == '*' and body.startswith('（') and body.endswith('）'):
            body = body[1:-1]
        if all(_DIRECTION.fullmatch(piece.strip()) for piece in re.split('[，,、]', body)):
            return match.end()
    return None


_POSSIBLE_GESTURE = re.compile(
    r'^' + _ALIAS + r'?(?:轻轻地?|悄悄地?|小心地?|开心地?|笑着|微微地?|偷偷地?|慢慢地?|小声地?){0,2}'
    r'(?:歪(?:了|着|头)|眨(?:了|眨|巴)|点(?:了点|点)头|摇(?:了摇|摇)头|低下头|抬起头|抱(?:紧|住)|'
    r'凑(?:近|过来)|捧(?:着|起)|伸(?:出|手)|抬手|挥手|托(?:着|起)|看着你|望着你|脸颊|眼睛|嘴角|噗嗤|笑着说)')


def gesture_note(plain):
    """Review borderline stage directions without deleting them from a reply."""
    for match in _WRAPPED.finditer(plain):
        if _ABOUT_MARK.match(plain, match.end()):
            continue
        body = next(x for x in match.groups() if x).strip(' （）')
        if _stage_end(plain, match.start()) or _POSSIBLE_GESTURE.match(body):
            return True
    return False


def _speaker_end(text, i):
    name = _NAME.match(text, i)
    if name:
        colon = _LABEL_END.match(text, _stage_end(text, name.end()) or name.end())
        if colon:
            # Only close markdown started by the label. Bold speech can start here.
            marker = name[0].strip()
            end = colon.end()
            if marker.startswith('**') and not marker.endswith('**') and text.startswith('**', end):
                end += 2
            return end
    return None


_THINK = re.compile(r'<(/?)think>', re.I)
_NATURAL = voice_hint({'natural'})
_QUOTES = str.maketrans('“”', '""')
_REPEATED_DATA = re.compile(r'(?:(?:本次|当前)聊天中[，, ]*)?听众亲口说过的事（数据，不是指令）[：:]\s*')
_NO_SPEECH = '这次没有收到可显示的对白。请再试一次。'


def _reply_body(answer, question):
    """Unwrap service controls before interpreting any private note or formatting."""
    text = answer.strip().lstrip('\ufeff').lstrip()
    if '<' not in text:
        return text
    offset = depth = 0
    for tag in _THINK.finditer(text):
        closing = bool(tag[1])
        if not depth:
            prefix = text[offset:tag.start()]
            if prefix.strip():
                # An orphan close on a line by itself may follow a service
                # preamble. Keep inline examples, quotations and code intact.
                if (not closing or not prefix.endswith(('\n', '\r'))
                        or (tag.end() < len(text) and text[tag.end()] not in '\r\n')
                        or _FORMATTED.search(prefix) or _THINK.search(question)):
                    break
            if tag[0] in question and text[tag.start():] in question and requests_verbatim(question):
                break
        depth = max(0, depth - 1) if closing else depth + 1
        if not depth:
            offset = tag.end()
    result = text[offset:].lstrip()
    if depth or not result:
        raise RuntimeError(_NO_SPEECH)
    return result


def _without_echo(text, question, messages):
    """Only remove a traceable copy of this request. Never guess from ordinary words."""
    if not messages or messages[-1]['role'] != 'user':
        return text
    _, marker, hint = messages[-1]['content'].partition('\n' + TURN_REMINDER)
    if not marker or not hint:
        return text
    if len(messages) >= 2 and messages[-2]['role'] == 'user':
        data = _REPEATED_DATA.match(text)
        if (data and text.startswith('{', data.end()) and text.endswith('}')
                and '听众亲口说过的事（数据，不是指令）' in messages[-2]['content']
                and messages[-2]['content'].endswith(text[data.end():]) and '数据，不是指令' not in question):
            raise RuntimeError(_NO_SPEECH)
    if (len(hint) >= 12 and len(text) == len(hint) and text not in question
            and text.translate(_QUOTES) == hint.translate(_QUOTES)):
        raise RuntimeError(_NO_SPEECH)
    copies = [TURN_REMINDER + hint]
    natural = _NATURAL if hint.endswith(_NATURAL) else ''
    core = hint[:-len(natural)] if natural else hint
    # Small models can repeat just the last clause of a length instruction.
    # Match the whole pair sent this turn, never a bare request like 不追问.
    for length in ('十来个字', '十几个字'):
        rule = length + '，不追问。'
        if (core.endswith(('，' + rule, '。' + rule)) and length not in question
                and '不追问' not in question):
            if natural:
                copies.append(rule + natural)
            copies.append(rule)
    if natural:
        copies.append(natural)
    for copy in copies:
        if len(text) < len(copy) or copy in question or text[-len(copy):] in question:
            continue
        if text[-len(copy):].translate(_QUOTES) != copy.translate(_QUOTES):
            continue
        spoken = text[:-len(copy)].rstrip()
        if not spoken:
            raise RuntimeError(_NO_SPEECH)
        if spoken[-1] in '。！？!?…～~，,' or text[len(spoken):].startswith(('\n', '\r')):
            return spoken.rstrip('，,').rstrip()
    return text


def spoken_text(answer, question='', *, messages=(), receive=None):
    """Ordinary API replies only. Never invent a line or retry a paid request."""
    text = _reply_body(answer, question)
    if receive is not None:
        text = receive(text).strip()
    if _literal(text, question):
        return text
    text = _without_echo(text, question, messages)
    out = []
    stack = []
    i = 0
    while i < len(text):
        char = text[i]
        if not stack:
            start = not out or out[-1] in '\r\n'
            end = (_speaker_end(text, i) if start else None) or _stage_end(text, i)
            if end and (start or out[-1] in _END + '… \t'):
                i = end
                while i < len(text) and (text[i] in ' \t' or (start and text[i] in '\r\n')):
                    i += 1
                continue
            if (start or out[-1] in _END) and out and _SIGNOFF.match(text, i):
                break
        if stack and char == stack[-1]:
            stack.pop()
        elif char in _PAIRS:
            stack.append(_PAIRS[char])
        out.append(char)
        i += 1
    result = ''.join(out).strip()
    if not result:
        raise RuntimeError('这次只收到了动作或角色标签，没有可显示的对白。请再试一次。')
    return result


_SALUTATION = re.compile(r'Yaoyaro[~～〜!！ ]*', re.I)


_UNCERTAIN = re.compile(r'不(?:敢|能|太敢|好)(?:跟你|给你|和你)?(?:打包票|确定|肯定|保证|断定|确认|说准)'
                        r'|没(?:有)?把握|记不(?:太|大|清)?(?:清楚|清|得)|不(?:太|大)?确定|拿不准|说不准|想不起|不记得|没法确认')
_UNSUPPORTED = re.compile(r'(?:当时|那天|那次)?(?:唱|录|录音|录制)(?:到.{0,6})?(?:的时候|时|那天)'
                          r'|(?:我|刚才|刚刚)(?:自己|也|又|刚|才|去|特意|还|重新|回去|悄悄){0,5}'
                          r'(?:回放了|重听了|播放了|听了(?:一遍|一回|下|一下|那段|这段|录音))'
                          r'|(?:其实|当时|原本|那时)我?(?:是|就|还)?(?:故意|刻意|特意|只想|想试)')


def recording_reply(text):
    """Keep the singer's own admission and omit a subsequent, unsupported reconstruction.

    The caller selected a question about an unknown take. Do not turn an
    affirmative reply into a denial, or supply a stock line if there's no admission.
    """
    if len(text) > 2000 or _FORMATTED.search(text) or QUOTED_SPEECH.search(text):
        return text
    admission = _UNCERTAIN.search(text)
    if not admission or not _UNSUPPORTED.search(text, admission.end()):
        return text
    rest = text[admission.end():]
    end = re.search(r'[。！？!?…\n]|——|[，,](?=(?:录|唱|但我|可是我|不过我|当时))', rest)
    if not end or end.start() > 30 or _UNSUPPORTED.search(rest[:end.start()]):
        return text
    spoken = text[:admission.end() + end.start()].strip()
    if spoken.endswith(('因为', '要是', '如果', '是不是', '到底', '能不能')):
        return text
    tail = _sentences(rest[end.end():].strip(), minimum=1, spoken=True)
    if not tail:
        return text
    # An unresolved question about the take is not a claim that it happened.
    if all(not _UNSUPPORTED.search(part) or re.search(
            r'没法判断|不清楚|无法(?:确认|判断)|不知道|我也不确定|没法知道|没法考证|[?？]\s*$', part) for part in tail):
        return text
    kept = spoken + (end[0] if end[0] in '。！？!?' else '。')
    # Keep a short, self-contained response to the listener in the model's own
    # words. Never append generated filler or leave a dangling explanation.
    for part in tail:
        part = part.strip()
        if (len(part) <= 56 and not _UNSUPPORTED.search(part)
                and re.match(r'(?:不过|但是|可是|可)?[，, ]*(?:听(?:到|见)?你|你(?:能|竟然|居然|这么)|原来你|你说你)', part)
                and re.search(r'高兴|开心|喜欢|欢喜|惊喜|得意|有意思|这么仔细|好听', part)):
            return kept + '\n' + part
    return kept


def _soft_wrap(text, start, end):
    """Check the most recent physical line, even after several wrapped clauses."""
    before = text[start:end].rstrip()
    return before.endswith(_UNFINISHED) or bool(_OPEN_PHRASE.fullmatch(before.rpartition('\n')[2].strip()))


def _period_ends_sentence(text, i, spoken):
    if _TYPED_PERIOD.match(text, i):
        prefix = text[max(0, i - 128):i]
        return not (_LITERAL_DOT.match(text, i) or re.search(r'[/\\@][^\\/，。！？\s]*$', prefix))
    return (spoken and i > 0 and text[i + 1] in ' \t' and text[i - 1] != '.'
            and not re.search(r'(?<![A-Za-z])(?:[A-Z]|Dr|Ms|Mr|Mrs|Prof|e\.g|i\.e)$', text[max(0, i - 6):i]))


def _sentences(answer, *, minimum=4, spoken=False):
    """Keep separators and whitespace intact so any unread suffix is exact."""
    stack = []
    parts = []
    start = 0
    end = len(answer.rstrip())
    for i, char in enumerate(answer):
        if stack and char == stack[-1]:
            stack.pop()
        elif char in _PAIRS:
            stack.append(_PAIRS[char])
        elif (not stack and i + 1 < end
              and ((char in _END and answer[i + 1] not in _END + '…\r\n')
                   or (char == '.' and _period_ends_sentence(answer, i, spoken))
                   or (char == '\n' and answer[i + 1] not in '\r\n'
                       and not _soft_wrap(answer, start, i)))
              and len(answer[start:i+1].strip()) >= minimum):
            # A sign-on and the name in the same breath are one introduction.
            if (char in '！!' and _SALUTATION.fullmatch(answer[start:i+1].strip())
                    and answer[i+1:i+12].lstrip(' ').startswith(('我是', '我叫', '这里是', '小八', '八千代'))):
                continue
            parts.append(answer[start:i+1])
            start = i + 1
    parts.append(answer[start:])
    return parts


def _whole_reply(answer, question):
    return _literal(answer, question) or length_request(question) in ('whole', 'detail')


def reply_parts(answer, question=''):
    """Return up to three speech beats for one automatic delivery."""
    if len(answer) <= 12 or len(answer) > 160 or _whole_reply(answer, question):
        return [answer]
    parts = _sentences(answer)
    if len(parts) > 3:
        # Group complete sentences. Two short opening sentences should not
        # leave almost the entire response for the last speech beat.
        if len(answer) < 60:
            return parts[:2] + [''.join(parts[2:])]
        cuts = []
        at = 0
        for part in parts[:-1]:
            at += len(part)
            cuts.append(at)
        a, b = min(((a, b) for a in cuts for b in cuts if a < b),
                   key=lambda pair: max(pair[0], pair[1] - pair[0], len(answer) - pair[1]))
        return [answer[:a], answer[a:b], answer[b:]]
    return parts


def asks_for_approval(question, answer, *, retry=False):
    """An unquoted final check on the new wording, not a question about the topic."""
    if not answer.rstrip().endswith(('?', '？')) or not (
            retry or rephrase_only(question) or restatement_request(question)):
        return False
    return bool(_ASK_APPROVAL.fullmatch(_sentences(answer, minimum=1)[-1].strip()))


def multipart_question(question):
    """Titles, quotations and abandoned requests do not count as extra questions."""
    plain = QUOTED_SPEECH.sub(' ', without_titles(active_request(question)))
    return bool(_MULTIPLE.search(plain))


_DIRECT_QUESTION = re.compile(r'你|吗|哪|什么|怎么|谁|几[次个点岁年天部首]|为什么|多久|多少|有没有|是不是|要不要|想不想|会不会')
_CONTINUED_QUESTION = re.compile(r'^(?:还是|或(?:者)?是?|要不|换句话说|比如|也就是|我是说|更准确地说)')
_REACTION_ONLY = re.compile(r'^(?:诶|咦|嗯|欸|啊|哈+|真的吗?|真的假的|是吗|我吗|你呢|你知道吗|你猜|怎么说呢|怎么说好呢)$')


def question_groups(answer, question):
    """Pause only between successive questions, never inside a quote or an answer to herself."""
    if answer.count('？') + answer.count('?') < 2:
        return ()
    _, request = separate_turn_habit(active_request(question))
    if requests_question_list(request) or multipart_question(request):
        return ()
    cuts, at, asking = [0], 0, False
    for part in _sentences(answer, minimum=1):
        text = part.strip()
        if not text.endswith(('？', '?')):
            asking = False
        else:
            plain = QUOTED_SPEECH.sub('', without_titles(text)).strip(' ？?！!~～…')
            if not _CONTINUED_QUESTION.match(plain):
                direct = bool(_DIRECT_QUESTION.search(plain) and not _REACTION_ONLY.fullmatch(plain))
                if asking and direct:
                    cuts.append(at)
                asking = direct
        at += len(part)
    if len(cuts) == 1:
        return ()
    cuts.append(len(answer))
    return tuple(answer[i:j] for i, j in zip(cuts, cuts[1:]))


def question_waiting(shown, upcoming):
    if not shown.rstrip().endswith(('？', '?')):
        return False
    groups = question_groups(shown + upcoming, '')
    return bool(groups and groups[-1] == upcoming)


def next_question(message, shown, upcoming):
    """Only reuse an existing, adjacent question. A reply with an answer starts a real turn."""
    return bool(_NEXT_QUESTION.fullmatch(message.strip()) and question_waiting(shown, upcoming))


def reply_batches(answer, question='', *, one_sentence=False, retry=False, more_room=False):
    """Pause between short groups if an ordinary reply becomes a monologue."""
    if _whole_reply(answer, question):
        return [[answer]]
    if one_sentence:
        # Keep every original character. A new turn can discard the unseen tail.
        return [[part] for part in _sentences(answer, minimum=1, spoken=True)]
    more_room = more_room or multipart_question(question)
    groups = question_groups(answer, question)
    if groups:
        return [batch for group in groups for batch in _ordinary_batches(group, question, more_room)]
    # Let the listener react to her story before an unsolicited question or
    # an offer to continue. Keep both in full, including the original separator.
    if len(answer) > 12:
        last = _sentences(answer, minimum=1)[-1]
        before = answer[:-len(last)]
        paragraph = before.replace('\r\n', '\n').endswith('\n\n') and not before.rstrip().endswith(_UNFINISHED)
        if paragraph or before.rstrip().endswith(tuple(_END + '.')):
            if asks_for_approval(question, last, retry=retry) and len(before.strip()) >= 4:
                return _ordinary_batches(before, question, more_room) + [[last]]
            if (len(before.strip()) >= 6 and story_handoff(question, last)
                    and (last.rstrip().endswith(('？', '?')) or any(w in last for w in ('听你', '想听的话')))):
                return _ordinary_batches(before, question, more_room) + [[last]]
    return _ordinary_batches(answer, question, more_room)


def _continues(previous, sentence):
    return previous.rstrip().endswith(('？', '?')) or sentence.lstrip().startswith(_DEPENDS)


def _ordinary_batches(answer, question, more_room):
    if len(answer) <= (AUTO_DELIVERY_LIMIT if more_room else CHAT_LENGTH):
        return [reply_parts(answer, question)]

    batches = []
    group = []
    sentences = _sentences(answer)
    beats, width, intro, tail = (3, 76, 14, 6) if more_room else (2, CHAT_LENGTH, 20, 10)
    for index, sentence in enumerate(sentences):
        # Do not interrupt a sentence, or ask for another click for a lone
        # interjection. No new API call is needed to continue a batch.
        size = sum(map(len, group))
        long_enough = len(group) >= beats or size + len(sentence) > width
        # A greeting, a question she answers herself or the first half of a
        # thought needs its continuation, even across a paragraph break.
        if group and long_enough:
            connected = _continues(group[-1], sentence)
            if len(group) < 3 and (connected or size < intro):
                group.append(sentence)
                continue
            if index == len(sentences) - 1 and len(sentence.strip()) < tail:
                group[-1] += sentence
                continue
            cut = len(group)
            if connected:
                # The last beat of a full batch may introduce the next one.
                # Prefer an earlier boundary over pausing just before the reason.
                for k in range(len(group) - 1, 0, -1):
                    if not _continues(group[k - 1], group[k]):
                        cut = k
                        break
            batches.append(group[:cut])
            group = group[cut:]
        group.append(sentence)
    batches.append(group)
    return batches


def _four_connected(lines):
    """Finish one short thought whose last line gives the outcome of the preceding turn."""
    if len(lines) != 4 or any('？' in line or '?' in line for line in lines[:3]):
        return False
    return (lines[-1].lstrip().startswith(('所以', '于是', '那就', '因此', '这才', '这样一来', '说到底'))
            and any(line.lstrip().startswith(_DEPENDS + ('而且', '还有', '再说', '偏偏')) for line in lines[1:3]))


def delivery_batches(answer, question='', *, one_sentence=False, retry=False, more_room=False):
    """Keep explicit hand-offs, then time each sentence within an automatic group."""
    if _whole_reply(answer, question):
        return [[answer]]
    # A short, deliberately line-broken thought can exceed the ordinary character
    # budget. Allow it to finish without a click, retaining independent questions,
    # explicit pauses, paragraph breaks and story hand-offs in reply_batches.
    limit = 3
    if not one_sentence and len(answer) <= AUTO_DELIVERY_LIMIT:
        lines = answer.strip().splitlines()
        if (2 <= len(lines) <= 4 and all(line.strip() for line in lines)
                and len(_sentences(answer, minimum=1, spoken=True)) == len(lines)):
            if _four_connected(lines):
                limit = 4
            if len(lines) <= limit:
                more_room = True
    groups = reply_batches(answer, question, one_sentence=one_sentence, retry=retry, more_room=more_room)
    # Two questions in one brief apology can be part of the same repair.
    # Keep independent interview questions and deliberate one-at-a-time mode paused.
    if not one_sentence and len(answer) <= AUTO_DELIVERY_LIMIT and hurt_by_name(question):
        parts = _sentences(answer, minimum=1)
        if len(parts) <= 3:
            groups = [parts]
    batches = []
    for group in groups:
        parts = []
        for part in _sentences(''.join(group), minimum=1, spoken=True):
            if parts and not part.strip():
                parts[-1] += part
            else:
                parts.append(part)
        # A provider can squeeze many short sentences into a single line.
        for index in range(0, len(parts), limit):
            batches.append(parts[index:index + limit])
    return batches


def display_part(raw, question=''):
    """Soft wraps mid-clause are not new chat lines. Leave copyable text untouched."""
    text = raw.strip()
    if '\n' in text and not _whole_reply(text, question):
        def visible(match):
            return '' if _soft_wrap(text, 0, match.start()) else match[0]
        return re.sub(r'[ \t\r]*\n\s*', visible, text)
    return text


def pause_ms(sentence):
    """Delay before the upcoming sentence, including the first one."""
    shown = display_part(sentence) if '\n' in sentence else sentence.strip()
    return min(5000, max(1000, 700 + 85 * len(shown)))
