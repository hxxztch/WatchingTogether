"""Bounded situations for speaking habits. Only user words can set a scope."""
import re

from app.ai_experiences import prose
from app.ai_knowledge import declined_story, load_knowledge, story_scopes
from app.ai_memory import memory_subject, topic_scopes
from app.ai_perspective import conversation_perspective
from app.ai_story import song_followup
from app.ai_taste import separate_requests
from app.ai_turn import active_request, delivery_complaint

SCOPES = {
    'film': '聊电影时',
    'music': '聊音乐时',
    'food': '聊吃喝时',
    'game': '聊游戏时',
    'story': '聊她的往事时',
    'vent': '倾诉时',
}
UNASSIGNED = '?'

# An ordinary mention ("今天看了电影") does not narrow an unrelated instruction.
_TALK = r'(?:(?:我和你|你和我|我们俩?|我俩|咱们|你|和我|跟我)?在?(?:聊到?|聊起|说起|说到?|讲起|讲到?|谈到?|谈起|讨论))'
_SUBJECTS = {
    'film': r'(?:' + _TALK + r'(?:电影|影片|片子|影视|看电影)|(?:给我|帮我)?(?:挑|选|看|推荐)(?:电影|影片|片子)|选片|挑片|看片)',
    'music': r'(?:' + _TALK + r'(?:音乐|歌曲|唱歌|歌)|(?:给我|帮我)?(?:听歌|听音乐|选歌|点歌|推荐歌曲|推荐音乐))',
    'food': r'(?:' + _TALK + r'(?:美食|吃的|吃喝|做饭|吃饭|甜点)|选餐厅|挑吃的)',
    'game': r'(?:' + _TALK + r'(?:游戏|打游戏)|打游戏|玩游戏|开黑|打排位)',
    'story': _TALK + r'(?:你的?|你以前的|你过去的|你自己的)?(?:往事|经历|过去|以前的事|以前的故事|过去的事|那八千年)',
    'vent': r'(?:听我|我(?:说我|告诉你我|在|跟你|和你|向你|找你|想|在跟你|很|特别|有点)?)(?:诉苦|倾诉|吐槽|发牢骚|抱怨|难过|心情不好|不开心|心烦|委屈)',
}
_LIMIT = r'(?:只有在?|只在|只限于?|仅在|仅限于?|只(?:适用于|针对)|只是(?=聊|谈|讲|我))'
_LEAD = (r'^(?:不过|但是|但|而|至于|还有|尤其是)?(?:(?:我希望|我想让|希望|麻烦|请)你?)?(?:以后每次|以后|每次|当|平时|平常|今后)?'
         + _LIMIT + r'?(?:(?:我|我们|我俩|咱俩|我们俩)在?)?')
_ENDING = r'(?:的时候|的時候|时|期间|的话|(?=$|你|别|不要|不用|少|就|请|可以|再?多|尽量|还是|给我|都别|都不要))'
_SUBJECT = '(?:' + '|'.join('(?P<' + key + '>' + pattern + ')' for key, pattern in _SUBJECTS.items()) + ')'
_CONDITION = re.compile(_LEAD + _SUBJECT + _ENDING)
_SINGLE = re.compile(_SUBJECT)
_JOIN = re.compile(r'以及|还有|和|跟|、')
_MULTIPLE = re.compile(_LEAD + _TALK + r'(?P<items>[^，,。！？?!；;]{1,32}?)' + _ENDING)
_LIMITED = re.compile(r'^' + _LIMIT + r'(?P<items>[^，,。！？?!；;]{1,24}?)(?:的时候|期间|时|$)')
_GENERAL = re.compile(r'^(?:但是|但|不过|那|而)?(?:以后|今后|每次)?(?:其他时候|别的时候|其余时候|一般情况下|'
                      r'(?:你|平时|平常|日常|和我|跟我)?(?:聊天|说话|回答|回复)(?:的时候|时)|平时|平常|'
                      r'日常(?:聊天|说话|回答|回复)?(?=(?:就|都|尽量)?(?:一句一句|一句句|一次一|一次只|简短|短一)))')
_UNKNOWN = re.compile(r'^.{1,24}?(?:的时候|时候|时|期间|(?<![我你他她])(?<!我说)(?<!我刚才说)的话)'
                      r'(?=$|你|别|不|少|就|请|可以|多|尽量|还是|先听|没|有自己|有你自己|一句|用|说话|回话|回答|自称|像|太像|很像)')
# A topic can be named without “时”. Never make an unsupported topic global.
_NAMED_TOPIC = re.compile(r'^(?:以后|每次|当)?' + _LIMIT + r'?(?:聊到?|聊起|谈起|谈到|提到|说到|说起|关于)(?!天)'
                          r'.{1,18}?(?=$|你别|别总|别老|不要|别再|你可以)')
_FRAMING = re.compile(r'^我(?:很|非常|挺|比较|更|最|就|还挺)?(?:不太|不)?喜欢(?:听)?你在?')
_BOUNDARIES = re.compile(r'[。？！!?；;\n]')
_STORY = ('彩叶', '彩葉', '辉夜', '輝夜', '八千年', '月读', '你以前', '你的过去', '你的往事', '你那时', '你的经历', '身世')
_COMPLAINTS = ('我难过', '我好烦', '我很烦', '想抱怨', '想吐槽', '想发牢骚', '听我吐槽', '听我诉苦', '听我抱怨',
               '我不开心', '我好委屈', '我很委屈', '我想哭', '我想倾诉')
_MORE = re.compile(r'^(?:那|所以)?(?:后来呢|然后呢|再讲一点|再说一点|展开讲讲|还有呢|你呢|再来一部|换一部|再来一首|换一首|为什么|接着说)[呢呀啊哦?!？！。~～ ]*$')


def _scope_for(topic):
    match = _SINGLE.fullmatch(topic) or _SINGLE.fullmatch('聊' + topic)
    return match.lastgroup if match else UNASSIGNED


_CLARIFY = re.compile(
    r'(?:(?P<prior>(?:我)?(?:刚刚|刚才|前面|上面)?(?:说的(?:那[条句]话?)?|那[条句]话?|的意思)|'
    r'(?:刚才|刚刚|上面|前面)那[条句]话?)(?:是|指的是|说的是|改成|改为)?[，, ]*)?'
    r'(?P<limit>只(?:是|针对|适用于|限于?|有在?|在)|仅(?:在|限于?|针对|适用于))?'
    r'(?P<subject>[^，,。！？?!；;、\s]{1,22}?)(?:的时候|时|期间)?'
    r'(?:(?:才|就)?(?:这样|算|适用|生效))?(?:就好|就行|才行)?[了啊哦呀啦吧。！!～~]*')


def scope_clarification(message):
    """A narrowly phrased follow-up can suggest moving one just-saved habit."""
    text = message.strip()
    match = _CLARIFY.fullmatch(text) if len(text) <= 70 else None
    if not match or not (match['prior'] or match['limit']):
        return ''
    scope = _scope_for(match['subject'])
    return '' if scope == UNASSIGNED else scope


def _condition(text):
    single = _CONDITION.match(text)
    if single:
        scopes, end = [single.lastgroup], single.end()
        join = _JOIN.match(text, end)
        while join:
            following = _CONDITION.match(text[join.end():])
            if not following:
                return (UNASSIGNED,), text[:end]
            scopes.append(following.lastgroup)
            end = join.end() + following.end()
            join = _JOIN.match(text, end)
        return tuple(dict.fromkeys(scopes)), text[:end]
    # A shared instruction belongs to all explicitly listed subjects. Do not
    # apply half a list if one topic is outside the supported scopes.
    multiple = _MULTIPLE.match(text) or _LIMITED.match(text)
    if multiple and (multiple.re is _LIMITED or _JOIN.search(multiple['items'])):
        topics = _JOIN.split(multiple['items'])
        scopes = tuple(dict.fromkeys(_scope_for(t.strip()) for t in topics))
        if UNASSIGNED not in scopes:
            return scopes, multiple.group()
        if multiple.group().endswith(('时', '时候', '期间', '的话')) or (
                multiple.re is _LIMITED and len(multiple['items']) < 10 and not re.search(r'别|不要|不用|反问|少说', multiple['items'])):
            return (UNASSIGNED,), multiple.group()
    return (), ''


def _trailing_scopes(text):
    """Recognize only a stand-alone qualifier, never a second instruction."""
    if not re.match(r'^(?:这条?|这个要求)?' + _LIMIT, text):
        return ()
    limit = re.sub(r'^(?:这条?|这个要求)', '', text)
    scopes, matched = _condition(limit)
    if not scopes:
        known = scope_clarification(limit)
        if known:
            return (known,)
        unknown = _UNKNOWN.match(limit) or _NAMED_TOPIC.match(limit)
        if not unknown:
            return ()
        scopes, matched = (UNASSIGNED,), unknown.group()
    rest = limit[len(matched):].rstrip('呀啊啦吧哦')
    if rest in ('可以', '才可以', '才行'):
        return (UNASSIGNED,)
    return scopes if rest in ('', '就好', '就行', '才这样', '才算', '才适用', '才生效') else ()


def feedback_sentences(text):
    sentences = [part.strip() for part in _BOUNDARIES.split(text) if part.strip()]
    if len(sentences) > 1 and _trailing_scopes(sentences[-1]):
        tail = sentences.pop()
        sentences[-1] += '，' + tail
    return sentences


def scoped_clauses(message):
    """Yield scope, request and evidence. An unknown restriction must be reviewed."""
    for sentence in feedback_sentences(separate_requests(active_request(message))):
        scopes, prefix = ('',), ''
        clauses = re.split(r'[，,]', sentence)
        suffix = _trailing_scopes(clauses[-1].strip()) if len(clauses) > 1 else ()
        tail = clauses.pop().strip() if suffix else ''
        for clause in clauses:
            part = clause.strip()
            if not part:
                continue
            framed = _FRAMING.match(part)
            body = part[framed.end():] if framed else part
            condition, matched = _condition(body)
            general = _GENERAL.match(body)
            unknown = _UNKNOWN.match(body) or _NAMED_TOPIC.match(body)
            # “别说这种生硬的话” describes wording, not a condition ending in 的话.
            if (unknown and unknown.group().endswith('的话')
                    and (delivery_complaint(unknown.group())
                         or re.search(r'(?:不要|别|不用|不喜欢|讨厌).{0,10}[这那][种样些]', unknown.group())
                         or re.fullmatch(r'(?:你|我)(?:刚才|刚刚|刚)?(?:说|讲|写|回|发)的话', unknown.group()))):
                unknown = None
            if condition:
                scopes, prefix = condition, matched
            elif general:
                scopes, prefix = ('',), general.group()
            elif unknown:
                scopes, prefix = (UNASSIGNED,), unknown.group()
            if condition or general or unknown:
                part = (framed.group().rstrip('在') if framed else '') + body[len(prefix):].strip()
            if part:
                evidence = clause.strip() if condition or general or unknown or not prefix else prefix + '，' + part
                targets = scopes
                if suffix:
                    targets = suffix if not prefix or scopes == suffix else (UNASSIGNED,)
                    evidence += '，' + tail
                for scope in targets:
                    yield scope, part, evidence


def _scene_scope(scene):
    """A joined anecdote may select a way of speaking. It never unlocks a personal note."""
    row, subject, _ = scene
    if not row:
        return ''
    if row['id'] in ('rough_take', 'heard_detail'):
        return 'music'
    if row['id'] in ('maker', 'kitchen_mishap'):
        return 'food'
    if row['id'] in ('own_ending', 'picked_first') and '聊电影时' in topic_scopes(subject):
        return 'film'
    if row['id'] == 'close_game' and any(w in subject for w in ('游戏', '这把', '排位', '开黑', '联机', '打了一局')):
        return 'game'
    return ''


def voice_scopes(question, previous=(), *, story_context=None, scene=None):
    """Prioritize the immediate conversation. Only brief continuations inherit a topic."""
    current = active_request(question).strip()
    topic = memory_subject(question, previous)
    if previous and current == question.strip() and _MORE.fullmatch(current):
        topic = memory_subject(previous[-1], previous[:-1])
    # Setting personal tastes aside for a recommendation does not disable speech preferences.
    active = topic_scopes(topic)
    topic = prose(topic)
    matched = {key for key, label in SCOPES.items() if label in active}
    scope = _scene_scope(scene or conversation_perspective(load_knowledge(), current, previous))
    if scope:
        matched.add(scope)
    if any(term in topic for term in _STORY) and not declined_story(current):
        matched.add('story')
    if any(term in topic for term in _COMPLAINTS):
        matched.add('vent')
    if any(term in topic for term in ('这部片', '那部片', '挑部片', '看了部', '想看片', '选一部片', '看完《')):
        matched.add('film')
    if any(term in topic for term in ('新歌', '选歌', '想听一首', '听完《', '想听歌', '唱首歌', '什么歌', '哪首歌', '啥歌',
                                      '歌词', '曲子', '写歌')):
        matched.add('music')
    context = '\n'.join(previous[-10:]) if story_context is None else story_context
    matched.update(story_scopes(current, context))
    # Other songs can still use music habits, without reviving a character memory.
    if (topic and 'music' not in matched and previous and current == question.strip()
            and song_followup(current) in ('writing', 'lyrics', 'melody', 'heard', 'sender', 'recipient')):
        last = memory_subject(previous[-1], previous[:-1])
        if SCOPES['music'] in topic_scopes(last) or any(w in prose(last) for w in ('写歌', '歌词', '曲子')):
            matched.add('music')
    # Explicit speech requests also preview the adjustment on that turn.
    matched.update(scope for scope, _, _ in scoped_clauses(prose(current)) if scope)
    return tuple(k for k in SCOPES if k in matched)
