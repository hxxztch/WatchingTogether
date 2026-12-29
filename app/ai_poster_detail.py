"""A listener can answer her curiosity without giving her visual access."""
from dataclasses import replace
import re

from app.ai_posters import Detail, _ARTICLE, _NOUN


_ANIMAL = r'黑猫|白猫|小猫|猫|小狗|狗|兔子|小鸟|鸟|鲸鱼|鲸|蝴蝶'
_ACTOR = rf'{_ANIMAL}|女孩|男孩'
_SUBJECT = rf'(?P<actor>它|(?:那只|这只)?(?:{_ACTOR}))'
_DOING = r'(?:正在|正|一直在|还在|在)?(?P<action>盯|望|看|追)(?:着)?(?:的是)?'
_TARGET = rf'(?:{_ARTICLE}|[那这][盏只条个朵])(?P<target>{_NOUN}|金鱼|鱼)'
_TELL = re.compile(
    rf'(?:我(?:刚才)?说错了[，,。 ]*)?(?P<guess>我猜|我(?:只是)?觉得|我估计)?'
    rf'(?:其实|原来)?{_SUBJECT}(?:其实|原来|居然|竟然)?'
    rf'(?P<maybe>好像|可能|大概|似乎|也许)?{_DOING}{_TARGET}')
_ASK = re.compile(
    rf'(?P<guess>那?你(?:来)?猜猜?)?(?:你还记得|还记得|刚才|那)?{_SUBJECT}(?:刚才|到底|真的)?'
    rf'(?:是不是|是)?{_DOING}(?:什么|谁|啥|{_TARGET})(?:来着|吗)?')
_SOURCE = re.compile(r'(?:那|刚才)?(?:你(?:是)?怎么知道的?|(?:是)?谁告诉你的?|是谁猜的|我猜的是什么)')
_RETRACT = re.compile(r'(?:等等|不对|等下|[，, ]){0,3}我(?:刚才)?看错了(?:[，, ]*是' + _TARGET + ')?')
_UNKNOWN = re.compile(r'我(?:也|还)?(?:不知道|没看清楚?|没说它在(?:看|追)(?:什么|谁))')
_REVEAL = re.compile(r'(?:不对|猜错了|其实|是的|没错)[，, ]*是' + _TARGET)
_TENTATIVE = re.compile(r'(?:刚才|刚刚|那|我|也|只是|是|在){1,5}瞎?猜的')
_CLARIFY = re.compile(rf'(?:我说的是|是)?(?:(?:那只|这只)?(?P<name>{_ANIMAL})|(?P<side>左边|右边)那只)')
_HINT = re.compile(r'看|盯|望|追|知道|告诉你|谁猜|我猜|猜的|^(?:不对|猜错了|其实|是的|没错)')


def detail_followup(line):
    return _HINT.search(line) or _CLARIFY.fullmatch(line.strip().rstrip('。！!~～啊呀啦呢哦… '))


def _actors(posters, ref, topic):
    if ref == '它':
        if not posters.detail and topic not in ('pick', 'detail', 'guess', 'recall', 'unknown'):
            return ()
        return tuple(x for x in posters.names if re.fullmatch(_ANIMAL, x))
    name = re.sub('^[那这]只', '', ref)
    return (name,) if name in posters.names else ()


def _answer(posters, actor, action):
    detail = posters.detail
    if not detail or not detail.target or (detail.actor, detail.action) != (actor, action):
        return posters, '他没说过这个细节。只说“我还不知道呀”。', 'unknown'
    if detail.guess:
        return posters, f'他只是猜。只说“你猜是{detail.target}，我也还不知道”。', 'detail'
    return posters, f'是他告诉你的。只说“{detail.words}”。', 'detail'


def _hear(posters, detail):
    updated = replace(posters, detail=detail)
    before = posters.detail
    if detail.guess:
        cue = f'他猜{detail.words}。这是猜想。说自己也好奇，先别下结论。'
    elif (before and before.target and before.target != detail.target
          and (before.actor, before.action) == (detail.actor, detail.action)):
        cue = f'听明白了。只确认改过的那一处。只说“原来{detail.words}呀”。'
    elif {detail.actor, detail.target} == {posters.mine, posters.theirs}:
        verb = '选了' if posters.chosen else '喜欢'
        cue = (f'他告诉你{detail.words}。两张海报居然能接起来。'
               f'你挑了{posters.mine}，他{verb}{posters.theirs}。只聊眼前这两张，不说往事。'
               '用自己的话感叹“两张拼起来正好”，一句就够。')
    else:
        cue = f'他告诉你{detail.words}。只说“原来是{detail.target}呀”，有点出乎意料的语气。'
    return updated, cue, 'detail'


def _source(detail, question, topic):
    if topic == 'guess':
        return '我猜的呀'
    if not detail or not detail.target or topic == 'unknown':
        return '我还不知道呀'
    if question.endswith('我猜的是什么'):
        return f'你猜的是{detail.target}' if detail.guess else '你是直接告诉我的'
    return '那是你猜的' if detail.guess else '你刚才告诉我的'


def detail_turn(posters, statement, question, topic, *, can_ask):
    """Only a complete user statement can supply a detail. Questions do not."""
    if not detail_followup(question):
        return None
    detail = posters.detail
    if topic == 'clarify' and detail and not detail.actor:
        if name := _CLARIFY.fullmatch(statement):
            actor = posters.name_at(name['name'] or name['side'])
            if actor:
                return _hear(posters, replace(detail, actor=actor))
    if topic == 'guess' and detail and (answer := _REVEAL.fullmatch(statement)):
        return _hear(posters, replace(detail, target=answer['target']))
    if topic == 'detail' and detail and _TENTATIVE.fullmatch(statement):
        return _hear(posters, replace(detail, guess=True))
    if topic == 'detail' and detail and (edit := _RETRACT.fullmatch(statement)):
        if edit['target']:
            return _hear(posters, replace(detail, target=edit['target'], guess=False))
        return replace(posters, detail=None), '他刚看错了。只说“那我先不猜了”。', 'detail'
    if topic in ('detail', 'pick', 'guess') and _UNKNOWN.fullmatch(statement):
        return replace(posters, detail=None), '这处细节还没弄清。只说“那就先留个悬念”。', 'detail'
    if topic in ('detail', 'guess', 'unknown') and _SOURCE.fullmatch(question):
        answer = _source(detail, question, topic)
        return posters, f'你没看到海报。只说“{answer}”。', topic
    tell = _TELL.fullmatch(statement)
    match = tell or _ASK.fullmatch(question)
    if not match or not (actors := _actors(posters, match['actor'], topic)):
        return None
    action = '追' if match['action'] == '追' else '看'
    if len(actors) > 1:
        # A name on the next turn can complete a statement, never a question.
        if tell:
            detail = Detail('', action, tell['target'], bool(tell['guess'] or tell['maybe']))
            posters = replace(posters, detail=detail)
        cue = '只问“你说的是哪一只呀？”' if can_ask else '只说“我还没分清你说的是哪一只”，不追问。'
        return posters, cue, 'clarify' if tell else ''
    actor = actors[0]
    if tell:
        tentative = bool(tell['guess'] or tell['maybe'])
        return _hear(posters, Detail(actor, action, tell['target'], tentative))
    if match['guess'] and (not detail or not detail.target):
        # Preserve the question, never the model's proposed answer.
        pending = replace(posters, detail=Detail(actor, action, ''))
        other = posters.other(actor)
        cue = (f'他请你猜{actor}在{action}什么。拿另一张的{other}来猜，答案还不知道。'
               f'用“我猜”开头，说到{other}就停。')
        return pending, cue, 'guess'
    return _answer(posters, actor, action)
