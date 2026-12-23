"""Recognize the user's own requests about local memories. No storage or model calls."""
from dataclasses import dataclass
import re

from app.ai_calls import LOCAL_ADDRESS, LOCAL_START
from app.ai_turn import QUOTED_SPEECH, active_request, another_speaker, without_titles


@dataclass(frozen=True)
class MemoryRequest:
    query: str
    book: str = ''
    withdraw: bool = False


_ADDRESS = re.compile(LOCAL_START + r'(?:(?:请你?|麻烦你?|能不能|可不可以|可以|你能不能|你能|'
                      r'你可以|我想让你|帮我|替我|给我|你)[，,\s]*){0,3}')
_END = re.compile(r'(?:了|一下|掉|好吗|好不好|可以吗|行吗|吧|吗|啦|啊|呀|哦|呢|[。？！!?，,、\s])+$')
_DELETE = r'(?:忘掉|忘记|删除|删掉|删去|清除|清空|移除|抹掉|擦掉|去掉|删了|删|忘了)'
_FORWARD = re.compile(r'^(' + _DELETE + r')(?P<sep>[：:，,\s]*)(?P<object>.*)$', re.S)
_REVERSE = re.compile(r'^(?:把|将)(.+?)(?:给我|给|都|全部|统统|彻底|先)*(' + _DELETE + r')$')
_WITHDRAW = re.compile(r'^(?:(?:以后|今后|往后|从现在起|下次)都?(?:别|不要|不用|不许)再?|'
                       r'(?:别|不要|不用|不许)再)(?:提起?|用到?|引用|拿出)(.+)$')
_BOOK = re.compile(r'手写(?:的)?(?:私人)?(?:记忆|笔记|资料)|私人记忆|成长记录|长期记忆|共同经历|交流习惯|'
                   r'聊天习惯|说话习惯|语气偏好|个人偏好|记忆|观影记录|保存的(?:内容|记录|偏好)|记录的偏好')
_SELF = re.compile(r'(?:关于|有关|有关的|之前|以前|刚才|我说过|我说的|我之前说过|我告诉你|我跟你说|你记得|你记下|你记住|'
                   r'你保存|记下|记住|保存|的|你对|对){0,5}'
                   r'(?:我(?:的(?:称呼|名字|昵称|口味|喜好|偏好|习惯)|(?:对你|跟你|和你)(?:说过|提过)的|(?:最|更|特别|很|不|以前|平时|一直|也|挺|比较)*'
                   r'(?:喜欢|讨厌|偏爱|爱吃|爱喝|爱听|爱看|常吃|常喝|想让你|叫))|'
                   r'叫我|喊我|咱俩|我俩|我们(?:俩|一起|上次|之前|听|看|昨天|那天|刚才|的约定|约好)|'
                   r'(?:上次|上回|昨天|那天)一起(?:看|听|约好)|你陪我|我和你|你和我)')
_HAND = re.compile(r'手写(?:的)?(?:私人)?(?:记忆|笔记|资料)|私人记忆')
_HABIT = re.compile(r'交流习惯|说话习惯|语气偏好|聊天习惯|别(?:再|老|总|每次都)?反问|不反问|少反问|少用语气词|'
                    r'一次只说一句|别写动作|别用套话|不写动作|不要反问')
_SHELL = re.compile(r'^(?:关于|对我|有关|我(?:的|自己|们)?|让你|之前|以前|刚才|那条|这条|那段|这段|所有|全部|'
                    r'记下|记住|记得|保存|的|在|里|把|说过|你|跟|和|一起|吃过|看过|听过|'
                    r'偏好|口味|喜好|叫我|喊我|最|更|很|不|平时|喜欢|爱吃|爱喝|爱听|爱看|讨厌|偏爱|吃|喝|听|看|'
                    r'成长记录|长期记忆|手写记忆|私人记忆|交流习惯|共同经历|记忆|记录|[：:，,\s])+')
_TAIL = re.compile(r'(?:相关|有关|的|这件事|这回事|那件事|这段|那段|这条|那条|事情|这点|这个|那个|'
                   r'交流习惯|习惯|私人记忆|成长记录|记忆|记录|偏好|口味|喜好|事|[。！？!?，,、\s])+$')
_SPOKEN = re.compile(r'^(?:请|麻烦)?(?:帮我)?(?:解释|翻译|复述|分析|改写|搜索|搜一下|上网|联网|查一下|怎么|如何)|'
                     r'(?:是什么意思|怎么说|怎么写|怎么操作|怎么删|谁说的|台词|原文|歌词|好听|是什么感觉|'
                     r'会怎样|会怎么样|会发生什么|有什么影响|有什么用|有什么后果)'
                     r'(?:吗|呢|啊|呀|么|[？?。！!])*$')


def _term(subject):
    title = re.search(r'《([^《》\r\n]{1,64})》', subject)
    if title:
        return title[1].strip()
    quoted = QUOTED_SPEECH.search(subject)
    if quoted:
        return quoted[0][1:-1].strip()[:100]
    cleaned = _SHELL.sub('', subject).strip()
    return _TAIL.sub('', cleaned).strip()[:100]


def memory_request(text):
    """Return search hints only. Even a direct request never authorizes deleting a selected row."""
    if not text or len(text) > 512:
        return None
    if (re.search(r'忘(?:记|掉|了).{0,160}(?:了吗|了么|了吧|了没|没有|了[？?])(?:[？?。！! ]*)$', text)
            or re.match(LOCAL_START + r'你忘(?:记|掉|了).*(?:吗|么|了|没)[？?。！! ]*$', text)):
        return None
    text = _ADDRESS.sub('', text.strip(), count=1).strip()
    if not text or _SPOKEN.search(text):
        return None
    # Strip polite endings without consuming the verb in “把…忘了” / “把…删掉”.
    text = re.sub(r'(?:一下|好吗|好不好|可以吗|行吗|吧|吗|啦|啊|呀|哦|呢|[。？！!?，,、\s])+$', '', text)
    reverse, forward, withdraw = _REVERSE.fullmatch(text), _FORWARD.fullmatch(text), _WITHDRAW.fullmatch(text)
    if reverse:
        subject = reverse[1]
    elif forward:
        subject = forward['object']
    elif withdraw:
        subject = withdraw[1]
    else:
        return None
    subject = _END.sub('', subject.strip())
    plain = without_titles(QUOTED_SPEECH.sub('…', subject))
    if re.search(r'你(?:自己)?(?:和|跟)彩叶|彩叶(?:和|跟)你|我的台词|你的台词|小说里|剧情里|电影里', plain):
        return None
    explicit = bool(forward and any(c in forward['sep'] for c in '：:'))
    named = _BOOK.search(plain)
    quoted = QUOTED_SPEECH.search(subject)
    quoted_note = (quoted and not withdraw and re.fullmatch(r'(?:你(?:记住|记下|保存)的)?…', plain)
                   and (_SELF.match(quoted[0][1:-1]) or _HABIT.search(quoted[0][1:-1])))
    if not (explicit or named or _SELF.match(plain) or _HABIT.search(plain) or quoted_note):
        return None
    if withdraw and not (named or _SELF.match(plain)):
        return None
    if forward and forward[1] == '忘了' and not (explicit or named or '这条记录' in plain):
        return None
    if _HAND.search(plain):
        book = 'hand'
    elif _HABIT.search(subject):
        book = 'habits'
    elif _SELF.match(plain) or '经历' in plain or '偏好' in plain or '观影记录' in plain:
        book = 'memories'
    else:
        book = ''
    query = _term(subject)
    if not explicit and query.startswith(('什么', '哪', '怎么', '为何', '为什么', '啥')):
        return None
    return MemoryRequest(query, book, bool(withdraw))


# “Don't use my notes for this reply” is neither a correction nor an erasure.
_TEMPORARY = re.compile(r'(?:^|[，,。.！？!?；;\s])(?:' + LOCAL_ADDRESS + r')?(?:这次|这回|这轮|这一次|这句话|这条|今天|现在)?'
                        r'(?:你|请|麻烦|先|暂时|就|也|能不能|可以){0,4}'
                        r'(?:别|不要|不用|无需|不必|不需要|不|先不)(?:再|去|拿)?'
                        r'(?P<verb>参考|考虑|按照?|根据|用|使用|带上?|读(?:取)?|调(?:用|取)|看|提起?|回忆|翻)'
                        r'(?P<context>(?:我(?:的|们的?)?|咱们的?|以往|以前|之前|平时|过去|过往|上次|上回|先前|原来|保存|已保存|记下|长期|私人|个人|'
                        r'手写|本机|的|任何|所有|旧|有关|相关|既有|成长){0,8})'
                        r'(?P<what>口味|喜好|偏好|记忆|资料|记录|聊天记录|聊天内容|聊天历史|对话(?:记录|内容|历史)|旧账|共同经历|'
                        r'聊天|对话|[说聊]过?的(?:话|事|内容)|喜欢的(?:东西|口味|食物|电影|歌)|我(?:最|平时|很)?(?:喜欢|偏爱|爱吃|爱喝|爱听|爱看))')
_FRESH = re.compile(r'(?:^|[，,。.！？!?；;\s])(?:' + LOCAL_ADDRESS + r')?(?:这次|这回|这轮|今天)?(?:请|就|先|暂时){0,2}'
                    r'(?:当作?|假装|就当)(?:我(?:们)?|咱们)?是?(?:新用户|第一次见面|第一次聊天|还不认识)'
                    r'(?:一样|那样)?')


# A one-turn limit still applies when the user immediately asks something
# else. Disambiguate the object (“对话框”, “聊天软件”) instead of trying
# to predict every possible next question after “别参考之前的聊天”.
_BREAKS = '了吧啦哦呀啊，,。.!！?？；;…~～ \t\r\n'
_CHAT_NOUN = re.compile(r'的?(?:软件|工具|程序|机器人|框|窗口|界面|背景|截图|表情|平台|风格|方式|语气|习惯|模式|模板)')
_EXAMPLE_INTRO = re.compile(r'(?:例如|举例|举个例子|比如|比方说|假如|假设|如果|要是)[，,\s]*$')
_THIS_PHRASE = re.compile(r'(?:这(?:句(?:话|台词)?|个词|个说法)|这样[说写做]?|这么[说写做]|的话|究竟|到底|请问){0,3}')


def _direct_instruction(match, about_words):
    text = match.string
    if _EXAMPLE_INTRO.search(text, max(0, match.start() - 32), match.start()):
        return False
    # “别参考之前的聊天，这个梗是什么意思” asks about the joke.
    # “别参考之前的聊天是什么意思” asks about the phrase itself.
    if about_words and _THIS_PHRASE.fullmatch(text[match.end():about_words.start()].strip(_BREAKS)):
        return False
    tail = text[match.end():]
    if match.re is _FRESH:
        return not tail.startswith(('的', '时', '那天', '那次', '这句话'))
    if match['what'].startswith(('聊天', '对话')) and _CHAT_NOUN.match(tail):
        return False
    if match['what'] in ('聊天', '对话') and not match['context'] and match['verb'] not in (
            '参考', '读取', '翻', '回忆', '调取', '调用'):
        # “不用对话我也看得懂” can simply describe a silent film.
        return not tail or tail[0] in _BREAKS
    return True


def _unquoted(text):
    return re.sub(LOCAL_START, '', without_titles(QUOTED_SPEECH.sub('…', text)).strip(), count=1)


def temporary_scope(text):
    """A privacy instruction applies to this whole message, including a change of topic."""
    if another_speaker(text):
        return ''
    direct = _unquoted(text)
    if _SPOKEN.match(direct):
        direct = _unquoted(active_request(text))
        if _SPOKEN.match(direct):
            return ''
    about_words = _SPOKEN.search(direct)
    if any(_direct_instruction(m, about_words) for m in _FRESH.finditer(direct)):
        return 'fresh'
    kinds = {m['what'] for m in _TEMPORARY.finditer(direct) if _direct_instruction(m, about_words)}
    if not kinds:
        return ''
    return 'taste' if kinds <= {'口味', '喜好', '偏好'} else 'fresh'
