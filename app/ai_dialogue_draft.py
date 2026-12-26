"""Two lines in a fictional exchange are not requests from the listener."""
import re


_OPEN = re.compile(r'我(?:刚刚?|最近|今天|正在?|在|想|打算|试着){1,3}写(?:了)?(?:一?小?段|两句|一?点)?(?:剧本里的?|原创)?(?:对白|对话|台词)')
_LINE = re.compile(r'(?:我的|我写的)?第(?P<index>一|二|1|2)句(?:是|写的是|我写的是)?[：:,， ]*'
                   r'(?P<quote>“[^“”\r\n]{1,45}”|「[^「」\r\n]{1,45}」|"[^"\r\n]{1,45}")')
_ASK = re.compile(r'(?:(?:现在|这下)你?知道了吧[，, ]*)?(?:那|所以|你|读起来|觉得|听起来|看起来|猜|[，, ]){0,5}'
                  r'(?:这两个人|他们俩|他俩)?(?:谁(?:更|比较|好像更|显得更|听起来更|看起来更)(?:着急|急|心急)'
                  r'|(?:更|比较)?(?:着急|心急|急)的是(?:谁|哪一?(?:位|个人)))')
_REVEAL = re.compile(r'(?:其实|原来|实际上|是|[，, ]){0,3}第(?P<index>一|二|1|2)(?:个|个人|位|个说话的人)'
                     r'(?:才是|才|很|特别|比较|更|最|反而|倒是|真的){0,3}(?:着急|急|心急)(?:的|的人)?')
_REASON = re.compile(r'(?:那|所以|可是|不过|[，, ]){0,2}你(?:知不知道|知道|能看出来|看得出来)'
                     r'(?:他|她|那个人)(?:到底|是在|在|是){0,2}(?:急什么|着急什么|为什么(?:这么|那么)?着?急)(?:吗)?')
_DRAFT = re.compile(r'(?:这句|下一句|这里|这点|这个原因)我(?:还在想|还没想好|想自己写)(?:呢)?')
_BEAT = re.compile(r'(?:我要是|要是我|如果我|那我|要不我|我)(?:就|先)?让(?:他们俩|他俩|两个人|两个角色|他们两个)'
                   r'(?:都|先|一起){0,2}(?:停一会儿?|停一下|安静一会儿?|沉默一会儿?|不说话)(?:会怎么样|好不好|怎么样)?')
_CLOSE = re.compile(r'(?:今天|那|咱们|我们|先|就|[，, ]){0,5}(?:不说|不聊|不提|放下)(?:这|那)(?:段|两句)(?:对白|对话|台词)了?')
_HAND = re.compile(r'(?:这次|这回|现在|接下来)是我自己想(?:跟你|和你|对你)[说讲](?:点事|句话)?')
_THANK = re.compile(r'谢谢你(?:愿意|一直|一直愿意|还愿意)?等我(?:开口|讲完|说完)?')
_NOT_READY = re.compile(r'我(?:还|现在还)?(?:没想好|不知道)(?:该|该从哪儿|要)?怎么(?:说|讲|开口)')
_BEATS = (_OPEN, _LINE, _ASK, _REVEAL, _REASON, _DRAFT, _BEAT, _CLOSE, _HAND, _THANK, _NOT_READY)


def _step(raw):
    if not raw or len(raw) > 76:
        return None
    plain = raw.strip().rstrip('。！!？?呀啊哦呢吧啦嘛~～ ')
    for kind in _BEATS:
        if kind not in (_ASK, _REASON, _BEAT) and re.search('[?？]$', raw.strip()):
            continue
        if event := kind.fullmatch(plain):
            return event
    return None


def dialogue_followup(text):
    return _step(text) is not None


def first_person_pause(question, previous):
    """A hesitation immediately after the author put the script aside."""
    if not previous or not (current := _step(question)) or current.re is not _NOT_READY:
        return False
    last = _step(previous[-1])
    return bool(last and last.re is _HAND)


def _character(event):
    return '第一个人' if event['index'] in ('一', '1') else '第二个人'


def _prior(previous):
    lines, who = [], ''
    started = False
    for raw in previous[-8:]:
        event = _step(raw)
        if event and event.re is _OPEN:
            lines, who, started = [], '', True
        elif not started or not event:
            started = False
        elif event.re is _LINE and event['index'] in ('一', '1') and not lines:
            lines.append(event['quote'][1:-1])
        elif event.re is _LINE and event['index'] in ('二', '2') and len(lines) == 1:
            lines.append(event['quote'][1:-1])
        elif len(lines) == 2 and event.re is _REVEAL:
            who = _character(event)
        elif len(lines) != 2 or event.re not in (_ASK, _DRAFT, _REASON, _BEAT):
            started = False
    return (lines, who) if started else (None, '')


def dialogue_turn(question, previous, *, can_ask):
    step = _step(question)
    if not step:
        return '', {}
    kind = step.re
    if kind is _HAND:
        return '现在是听众自己有话想说。只说你在听，四个字。', {}
    if kind is _THANK:
        last = _step(previous[-1]) if previous else None
        if last and last.re in (_HAND, _NOT_READY):
            return '他在谢谢你肯等他。轻快地答他你很乐意，几个字。', {}
        return '', {}
    if kind is _OPEN:
        return '他正在写对白。只用“让我”开头，说你想看，五个字。', {}
    if kind is _CLOSE:
        return '听众想把写的对白放一放。你答应他，简短应一声，不再接里面的故事。', {}
    if kind is _NOT_READY:
        if first_person_pause(question, previous):
            return '他自己还在找词。安静地让他知道你愿意等，短短一句。', {}
        return '', {}
    lines, who = _prior(previous)
    if lines is None:
        return '', {}
    if kind is _LINE:
        if not lines and step['index'] in ('一', '1'):
            return '这是他写的第一句台词。在等第二句。只问下一句是什么，用“下一句”开头。', {}
        if len(lines) == 1 and step['index'] in ('二', '2'):
            return '这是第二句台词。你很想知道这个小故事会怎么发展。只用“我已经”开头，表达你想往下看。', {'剧中第一句': lines[0]}
        return '', {}
    if len(lines) != 2:
        return '', {}
    if kind is _ASK:
        if who:
            # A bare “第一” can continue as “第一反应”, losing the character.
            return f'他告诉过你了。更着急的是剧里的{who}。用“{who}”开头，只说谁更急。', {}
        if lines[0].strip() == lines[1].strip():
            return '台词一模一样。只读字面还听不出哪个角色更急。这回只说你不知道谁更急。', {}
        return ('他请你读两个角色的台词。凭语气猜哪个人更急，直接说第几个。用“我猜第”起头，只是你的读感。',
                {'第一个人说': lines[0], '第二个人说': lines[1]})
    if kind is _REVEAL:
        return f'作者揭晓了。着急的是剧里的{_character(step)}。用“原来是第”开头，几个字。', {}
    if kind is _REASON and who:
        if any(re.search(r'因为|急着|急得|迟到|来不及|赶不?上|快走|要走了|要开了', line) for line in lines):
            return '', {}
        return '他为什么急还没有写出来。只说还不知道，四个字。', {}
    if kind is _DRAFT:
        return '他还在想要怎么写。只说不着急，三个字。', {}
    if kind is _BEAT:
        return '是他写的两个人物在停顿。你觉得这样更有意思了。只说你喜欢这个停顿。', {}
    return '', {}
