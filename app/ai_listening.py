"""Respect a speaker's request to finish, using only a contiguous exchange."""
import re

from app.ai_comment_meaning import explained_mark, surprise_at_mark
from app.ai_goodbye import farewell_reaction, intended_farewell, leaving_person
from app.ai_handoffs import (
    exchange_now, exchange_reaction, handoff_answer, in_script, single_handoff, story_gestures,
)
from app.ai_returned_item import handed_to_listener
from app.ai_support import own_request, support_mode
from app.ai_turn import QUOTED_SPEECH, another_speaker, topic_transition, without_titles


_TELL = re.compile(r'(?:(?:我)?有一?[件个点句]?(?:小?事儿?|话|问题)(?:情)?(?:想|要)?(?:跟你[说讲]|[说讲]给你听|问你)'
                   r'|我(?:有点|有几句)话想(?:跟|和|对)你说|我(?:想|能不能)(?:跟|和)你[说讲]一?件事)')
_HESITATE = re.compile(r'(?:(?:等一?下|等等|等一等|等一会儿?|让我想想)[，, ]*)?'
                       r'我(?:还|一时|有点|也)?(?:没想好|不知道|不太知道|没想清楚)(?:该|要)?(?:怎么|怎样)(?:跟你)?'
                       r'(?:说|开口|讲|说起|说才好)(?:这件事)?')
_WAIT = re.compile(
    r'(?:(?:我今天想|我这回想|我这次想|我想从头|我想|先|从头|慢慢){0,4}[说讲][，, ]*)?'
    r'(?:你|先|可以|能不能|请|这次|这回|听着|就|暂时|[，, ]){0,6}'
    r'(?:别|不要|不用)(?:先|中途|再)?(?:打断我|插话|抢话|插嘴)(?:吗|好不好|好吗|行吗)?')
_FINISH_REQUEST = re.compile(
    r'(?:^|[，,。！!… ])(?:你|请|先|就|只要|可以|能不能|这次|这回|稍微|再| ){0,6}'
    r'(?:(?:听我|让我|等我)(?:先|慢慢|把话)?[说讲]完|我(?:还|都|又)?没(?:有)?[说讲]完|'
    r'(?:先|就|只要)听我[说讲](?:说|讲)?)'
    r'(?:[，, ]*(?:好不?好|好吗|吗|行吗|就好|就行|(?:再|先别|别|不用)(?:给我?|提)(?:一?点|些)?建议))?$')
# These phrases promise a response *after* the story, even if they
# mention asking for an opinion. A character's lines grant no such turn.
_LATER = re.compile(
    r'(?:(?:那|这回|这次|你|请|先|就|能不能|可以|[，, ]){0,6}'
    r'(?:(?:别|不要|不用)(?:急着|先)?(?:猜|接话|接着猜|替我接|替我说)[，, ]*)?'
    r'(?:让|听|等)我(?:从头|慢慢|先|把这件事|把话){0,3}[讲说]完'
    r'(?:[，, ]*你?先?(?:别|不要|不用)(?:急着)?(?:追问|问|猜|接话))?'
    r'(?:[，, ]*(?:再|然后再)(?:跟我|来|告诉我|听听|听|谈谈|说说?|讲)?(?:你(?:自己)?的)?'
    r'(?:看法|想法|感受|意见|反应|怎么想|怎么说|怎么想的))?'
    r'|我先[说讲][，, ]*你?(?:先)?(?:别|不要|不用)(?:急着)?(?:替我接|替我[讲说]完?|往下接|接话|猜)'
    r'|我(?:刚才|刚刚)?(?:其实)?还没(?:有)?[说讲]完)(?:好吗|行吗|可以吗|好不好|吗)?')
_MID_SENTENCE = re.compile(r'(?:等着等着|走着走着|写着写着|[说讲]着[说讲]着|结果呢|正要开口|然后呢)')
_COUNT = re.compile(r'我?(?:买了|拿了|写了|画了|只有|就有?|总共|一共|才|只有这){1,3}'
                    r'[一二两三四五六七八九十百\d]{1,4}[张个条本次句只把封份](?:电影票|门票|票|问号|感叹号|句号|省略号|字|留言|画|伞|信)?')
_BRIEF_QUOTE = re.compile(
    r'(?:最后|结果|后来)?(?:我|他|她|对方|我朋友|朋友|同学|同桌|室友|我同桌|我室友)?(?:就|只|最后|又|后来|跟我|也|还){0,3}'
    r'(?:说|回|写|留|发)(?:了|了句|了一句|道|了个|了一条)?[，,：: ]*'
    r'(?:“[^“”\n]{1,36}”|「[^「」\n]{1,36}」|"[^"\n]{1,36}")')
_SINGLE_REPLY = re.compile(r'(?:他|她|对方|我朋友)(?:就|只)?(?:说|回)(?:了句?|了一句)?[，,：: ]*'
                           r'(?:“[好行嗯]”|「[好行嗯]」|"[好行嗯]")')
_FAREWELL = re.compile(r'我?(?:还|都|刚)?没来得及说(?:谢谢|再见|话)|我?(?:本来|原本)想说谢谢')
# A character in the account can stop speaking while the narrator still
# has the floor. Keep this narrower than the narrator's own stop signal.
_FELL_QUIET = re.compile(
    r'(?:他|她|(?:我的?)?(?:同桌|同学|朋友|室友|老师|姐姐?|妹妹?|哥哥?|弟弟?))'
    r'(?:(?:说着说着|讲着讲着|话说到一半|后来|突然|忽然|一下子?)[，, ]*)?'
    r'(?:就|也|却)?(?:不[讲说]话?了|安静了|沉默了|没再[讲说]话)')
_ARRIVAL = re.compile(r'(?:(?:火车|列车|车|公交车|高铁)(?:来|到|进站)|车门开)了')
_HOLDING = re.compile(r'[我他她](?:手里|怀里)?(?:还|就|只)?(?:拿|捧|抱|带|拎|提)(?:了|着)'
                      r'一[大小]?[束捧袋把盒箱支件本杯罐瓶包串条][一-龥]{1,9}')
_NO_ADVICE = re.compile(r'我(?:并|也|又)?不是来问(?:你)?(?:该|要)?怎么办的')
_NO_JOKE = re.compile(r'你?先?(?:别|不要)(?:拿(?:我|这件事|这事儿?))?开玩笑了?')
_SERIOUS = '他想让你认真听。只用“好”开头，答应他你在听，几个字。'
_REPORTED_DETAIL = re.compile(r'(?:他|她)(?:又|还|后来|后来又)?说(?:是|想把|想留|那是|因为).{1,48}')
_ASK_LATER = re.compile(r'(?:好[啦了]|好|嗯|那|[，, ]){0,4}我[说讲]完了?[，,。 ]*'
                        r'(?:现在|接下来|这回|该|就|那|[，, ]){0,4}(?:换|轮到|该)你(?:来?[说讲]了?|了|啦)?')
_FIRST_IMPRESSION = re.compile(
    r'你(?:当时|刚才|一开始)?(?:听|看)到(?:那|这|一)?个?(?P<mark>问号|句号|感叹号|省略号)(?:的时候|时)'
    r'[，, ]*(?:也|是不是|会不会|一开始){0,3}(?:觉得|以为|认为)(?P<who>他|她)(?:不太|不)?喜欢(?:吗)?')
_FAVOURITE = re.compile(r'(?:这|那)(?:件事|个故事|段故事)(?:里|里面|中)[，, ]*你最喜欢哪一?小?段')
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
_HAND_BACK = re.compile(r'(?:(?:换|该|轮到)你(?:了|说|讲)[，, ]*)?'
                        r'(?:那|所以|这次|这回|现在|换我|想|我想|轮到|也|听听?|[，, ]){0,7}'
                        r'你(?:自己|会|来)?(?:怎么想的?|怎么看|觉得呢?|的(?:看法|想法)|有什么感觉)')
_YOUR_TURN = re.compile(r'(?:好|那|现在|这次|这回|[，, ]){0,4}'
                        r'(?:(?:换|该|轮到)你(?:来?[说讲]{1,2})?了?|你来?[讲说]{1,2})')
_PAUSE = re.compile(r'(?:…{1,8}|\.{2,9}|嗯{1,2}[.… ]*|呃[.… ]*|唔[.… ]*)[。~～ ]*')
_FRAGMENT = re.compile(r'.+(?:的?时候|那一刻|以后|之后|以前|之前|那会儿?|一半|刚要|结果|然后|后来|可是|但是|没想到)$')
_REVEAL = re.compile(r'(?:(?:其实|没错|对|然后|[，, ]){0,3}(?:那个人|那个家伙|那家伙|另一个人)(?:就|正|居然)?是我)')
_URGENT = re.compile(r'危险|急救|救命|求救|受伤|报警|医院|出事|威胁|不想活|自杀|自残|伤害|快死|痛苦')
_OTHER_TURN = re.compile(
    r'你|您|大家好|小八|八千代|月读|彩叶|辉夜|如果|假设|要是|不说了|不讲了|先不聊|不提了|算了|'
    r'这事先|换一?个|换话题|记住|忘掉|别问|别猜|先别|谢谢|晚安|再见|睡了|不聊了|不想[讲说聊]|想一?个人|想静静|安静一会|'
    r'(?:^|[，,！!。 ])(?:请(?!假)|能否|能不能|麻烦|给我)|帮我|给我(?:想|找|讲|出|说|唱)|建议|主意|安慰|提醒|教我|说说|讲讲|告诉我|试试|复述|改成|查一|翻译|搜索|'
    r'是不是|有没有|能不能|愿不愿意|要不要|好不好|对不对|行不行|该不该|可不可以|为啥|怎么办|为什么|哪[一里个儿]|怎么|什么|谁|多久|几时|[吗么呢吧]$|[?？\n]')
_EVENT = re.compile(r'我|[他她它]|有人|有个|发现|结果|第一|一开始|原来|刚好|接着|然后|后来|正好|突然|'
                    r'当时|就|下台|台上|门口|到了|见到|见了|真的|已经|最后|也|只有|了')


def _plain(raw):
    return raw.strip().rstrip('。！!？?呀啊吧啦嘛哦呢～~ ') if raw and len(raw) <= 86 else ''


def _waiting(text):
    # "我还没说完她就走了" describes an interruption. "谢谢你听我
    # 说完" closes it. Neither grants a new stretch of speaking time.
    if not text or '谢谢' in text or '感谢' in text or _END.fullmatch(text):
        return False
    if _WAIT.fullmatch(text) or _LATER.fullmatch(text):
        return True
    # A cue about the current speaker must end at the request itself.
    # “昨天你听我说完了” and “让我讲完这句话的人” are part of a story.
    return bool(_FINISH_REQUEST.search(text) and support_mode(own_request(text)) == 'wait'
                and not re.search(r'以后|下次|每次|刚才说|先前说|的时候|如果|假如|要是|他说|她说', text))


def requests_time_to_finish(raw):
    """A request in this exchange, never an instruction quoted from a story."""
    return _waiting(_plain(raw))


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
    if _NO_JOKE.fullmatch(text) and not re.search(r'[?？]', question):
        return _SERIOUS
    if _HESITATE.fullmatch(text) and not re.search('[?？]', question):
        return '他还在找词。轻声说你不着急，用“我”开头。'
    if _waiting(text):
        return '他还没说完。让他接着讲。用“好”开头，说你在听。'
    return ''


def _report(raw):
    text = _plain(raw)
    if not text or re.search(r'[?？\r\n]', raw) or _URGENT.search(raw):
        return False
    if intended_farewell(text) or leaving_person(text) or any(p.fullmatch(text) for p in (
            _BRIEF_QUOTE, _FAREWELL, _FELL_QUIET, _COUNT, _NO_ADVICE, _NO_JOKE, _ARRIVAL)):
        return True
    if _MID_SENTENCE.fullmatch(raw.strip().rstrip('。！!~～ ')):
        return True
    if _REPORTED_DETAIL.fullmatch(text):
        return not (_OTHER_TURN.search(text) or QUOTED_SPEECH.search(text) or without_titles(text) != text)
    return (not _OTHER_TURN.search(raw.rstrip('。!！~～ ')) and not QUOTED_SPEECH.search(raw)
            and without_titles(raw) == raw and not another_speaker(raw) and not topic_transition(raw)
            and (_EVENT.search(text) or _FRAGMENT.fullmatch(text)))


def _from_her_side(raw):
    # Rephrase unquoted, unambiguous first-person subjects only. The original
    # messages are never changed and the result stays in a separate data field.
    if QUOTED_SPEECH.search(raw):
        return ''
    text = _plain(raw)
    if _FELL_QUIET.fullmatch(text) or (_FAREWELL.fullmatch(text) and text.startswith('我') and '没来得及' in text):
        return raw.replace('我', '你', 1)
    if re.search(r'我们|咱|自我|忘我|无我|小我|大我|非我|故我|你|您|说(?!完)|告诉|写着|问|喊|叫我|台词', raw):
        return ''
    return raw.replace('我', '你')


def _account(previous):
    parts = []
    tone = []
    for offset, raw in enumerate(reversed(previous[-8:]), 1):
        text = _plain(raw)
        if _waiting(text):
            # The remark just before “let me finish” can set the tone.
            # It isn't part of the story or the data supplied to the model.
            tone.extend(previous[-offset - 1:-offset])
            return list(reversed(parts)), tone
        if _NO_JOKE.fullmatch(text) and not re.search(r'[?？]', raw):
            tone.append(raw)
            continue
        if _PAUSE.fullmatch(raw.strip()) or _HESITATE.fullmatch(text):
            continue
        if not _report(raw) or _END.fullmatch(text) or _REVEAL.fullmatch(text):
            break
        parts.append(raw)
    return None


def possible_account(question, previous):
    """Cheap prefilter. Raw history can only request a second, adjacency-checked pass."""
    if not _plain(question) or not previous:
        return False
    return any(re.search('完|听|打断|插|抢|接|猜', text) and requests_time_to_finish(text)
               for text in previous[-8:])


def _passing_turn(text):
    if _ASK_LATER.fullmatch(text):
        return True
    finished = _END.match(text)
    handoff = text[finished.end():].lstrip('，,。.!！ ') if finished else text
    return bool(_HAND_BACK.fullmatch(handoff))


def _story_end(raw):
    text = _plain(raw)
    if _passing_turn(text):
        return 'back'
    if not re.search(r'[?？]', raw):
        if _END.fullmatch(text):
            return 'end'
        if _YOUR_TURN.fullmatch(text):
            return 'invite'
    return ''


def _hand_back(account):
    if not account:
        return '', {}
    parts, tone = account
    if in_script(tone) or in_script(parts[:1]):
        return '', {}
    detail = _plain(parts[-1]) if parts else ''
    cue, words = farewell_reaction(parts)
    if cue:
        return cue, words
    if _REPORTED_DETAIL.fullmatch(detail) and '我' not in detail:
        cue = surprise_at_mark(parts) or '只说听到这个解释时你自己的反应。别替他再编下去。'
        return '他讲完了，轮到你了。你刚听到结尾。' + cue, {'听众转述的解释': detail}
    # An explicit invitation ends the pause. If the story is unclear the
    # ordinary conversation, with its full history, is more useful.
    gestures, revised = story_gestures(parts)
    reaction = exchange_reaction(gestures, [*tone, *parts])
    details = ([event.describe() for event in gestures] if reaction or revised or len(gestures) == 2
               else [_from_her_side(line) for line in parts[-2:]])
    if not details or not all(details):
        return '', {}
    cue = '你没有在场。说给他听，你最在意他说的哪件事。用“你说”开头，十五个字。'
    event = gestures[0] if len(gestures) == 1 else None
    if reaction:
        cue = reaction
    elif (revised and len(gestures) == 2 and gestures[0].giver == gestures[1].giver
          and gestures[0].receiver == gestures[1].receiver):
        cue = '他刚改口，你这才明白两样东西都是同一个人给的。用“原来两样”起头，只感叹这一点。'
    elif event and event.giver == '我':
        cue = '听众把东西递给了别人。你最喜欢他把东西递给对方的那一刻。只说你喜欢的这一幕，用“我喜欢你把”开头，十五个字。'
    elif event:
        cue = (f'听众从别人手里接到东西。只说你喜欢{event.giver}做的那件事，'
               f'用“我喜欢{event.giver}把”起头，说到“{event.verb or ""}给你”就停。')
    return '他刚讲的是他自己的事。' + cue, {'他刚讲的事': details}


def while_telling(question, previous, last_reply=''):
    """Keep the floor through a new detail, before a topic can invite a question."""
    text = _plain(question)
    if not text or not previous or _waiting(text):
        return '', {}
    pause = _PAUSE.fullmatch(question.strip())
    if _YOUR_TURN.fullmatch(text) and _story_end(previous[-1]) == 'end' and not re.search(r'[?？]', question):
        return _hand_back(_account(previous[:-1]))
    if _ASK_LATER.fullmatch(text) or (_END.match(text) and _passing_turn(text)):
        return _hand_back(_account(previous))
    if not (pause or _report(question)) or _END.fullmatch(text) or _REVEAL.fullmatch(text):
        return '', {}
    if re.search(r'(?:以为|觉得|认为)我|(?:给|提)建议|求助|教教|可不可以|是不是|好不好|对不对', text):
        return '', {}
    return listening_reply(question, previous, last_reply)


def _impression(text, previous):
    """Only the listener's explanation can resolve the mark, never a guess in a reply."""
    ask = _FIRST_IMPRESSION.fullmatch(text)
    liked = _FAVOURITE.fullmatch(text)
    if not (ask or liked):
        return ''
    if liked and previous:
        ask = _FIRST_IMPRESSION.fullmatch(_plain(previous[-1]))
        if ask:
            previous = previous[:-1]
    if not previous or not _passing_turn(_plain(previous[-1])):
        return ''
    if not (story := explained_mark(previous[:-1])):
        return ''
    sign, who, animal, action = story
    if ask and (ask['mark'] != sign or ask['who'] != who):
        return ''
    if liked:
        return f'你最喜欢{animal}{action}出了{sign}那一段。直接告诉他你最喜欢哪里，十来个字。'
    return f'刚才单凭一个{sign}，看不出那个人喜不喜欢。用“我当时”开头，只答看不出来。'


def listening_reply(question, previous, last_reply=''):
    """Used after specific questions, problems, choices and offers have had priority."""
    if not previous:
        return '', {}
    text = _plain(question)
    last = _plain(previous[-1])
    if answer := handoff_answer(question, previous, _story_end, requests_time_to_finish):
        return answer, {}
    if cue := _impression(text, previous):
        return cue, {}
    pause = bool(_PAUSE.fullmatch(question.strip()))
    if pause and (_HESITATE.fullmatch(last) or _TELL.fullmatch(last)):
        return '他安静了一会儿。只说你在，轻轻的几个字。', {}
    end = not re.search(r'[?？]', question) and _END.fullmatch(text)
    back = _passing_turn(text) or (_YOUR_TURN.fullmatch(text) and _story_end(previous[-1]) == 'end'
                                   and not re.search(r'[?？]', question))
    if not (end or back or pause or _report(question)):
        return '', {}
    prior = previous[:-1] if back and _END.fullmatch(last) else previous
    account = _account(prior)
    if account is None:
        return '', {}
    if back:
        return _hand_back(account)
    parts, _ = account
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
    if _NO_ADVICE.fullmatch(text):
        return '他不想听安慰或建议。你不急着想办法，用“好”开头，就说你听他讲。', {}
    if _NO_JOKE.fullmatch(text):
        return _SERIOUS, {}
    if _FELL_QUIET.fullmatch(text):
        return '故事里的人安静了。他还没讲完，你在听。说到突然停下，你也无声停了一下。只回一个带省略号的语气词。', {}
    if peer := leaving_person(text):
        return (f'他在讲送行。你在听，不想打岔。他去送的那个人是他的{peer}。'
                f'只轻声跟着念一遍“{peer}”，用“啊”收尾。'), {}
    if _ARRIVAL.fullmatch(text):
        return '他还没说完。你在听。轻声应下这句话。只用一个语气词，句号收尾。', {}
    if exchange_now(question, parts):
        return '他还没讲完。你听出了这点小小的意外。轻轻应下，只有一个语气词，句号收尾。', {}
    event = single_handoff(text)
    if event and event.all_items and event.receiver == '我':
        return '他还没说完。你在听。全给他了，你对这个数量有点意外。只念“全部”加一个语气词，三个字。', {}
    if _HOLDING.fullmatch(text) or (event and _FELL_QUIET.fullmatch(last)):
        return '他还没说完。你在听。只轻声念他刚刚说的一个名词，后面带一个“啊”。', {}
    if _FAREWELL.fullmatch(text) and '没来得及' in text:
        return '他还没说完。你在听。他还没来得及开口。只叹一声，用一个语气词带省略号。', {}
    if intended_farewell(text) or (_FAREWELL.fullmatch(text) and '想说' in text):
        return '他还在讲这件事。你在听，轻轻应一声就好。只回一个语气词。', {}
    if _COUNT.fullmatch(text):
        return '他还没讲完，刚说了个数量。轻轻重复这个数量和量词，几个字，不评价。', {}
    if _BRIEF_QUOTE.fullmatch(text):
        if _SINGLE_REPLY.fullmatch(text) and _BRIEF_QUOTE.fullmatch(last):
            return '他讲到有人说的一句话。现在是对方的回答。你在听。只轻轻重复对方说的那一个字。', {}
        return '他讲到有人说的一句话。轻轻应一下，等下文。只说听着呢，用“我在”开头，四个字。', {}
    if _FRAGMENT.fullmatch(text) or _MID_SENTENCE.fullmatch(question.strip().rstrip('。！!~～ ')):
        if _SHORT_NOD.fullmatch(last_reply.strip()):
            return '他还没讲完。你想听他说下去。轻声告诉他不急，四个字。', {}
        return '他还没讲完。你在听，轻轻应一声就好。只回一个语气词。', {}
    if handed_to_listener(text):
        return '他还没说完，有人突然递给他东西。你有点好奇。只重复那样东西，三四个字。', {}
    if not parts:
        if _REPORTED_DETAIL.fullmatch(text) and text.endswith(('留作纪念', '留个纪念')):
            return '他还在讲这件事，你不想打岔。只轻声重复他刚才说的最后几个字。', {}
        return '他还在讲这件事，你不想打岔。只用“我在听”起头，四个字。', {}
    if re.match('一开始|本来|起初|原先|开始的?时候', text):
        return '他还在讲这件事。你听到了，轻轻地用一个“嗯”字起头，只说三四个字。', {}
    if _LISTENING.fullmatch(last_reply.strip()):
        if '听' not in last_reply:
            return '他还没说完，你在听。他可以慢慢讲。用“慢慢”起头，不打岔。', {}
        return '他还在说。你在听。安静地用“我”开头，只说你愿意等。', {}
    return '他还没说完。只告诉他你在听，几个字，不反问。', {}
