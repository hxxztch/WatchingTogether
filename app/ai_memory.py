"""Local, user-confirmed notes. No inference from the assistant's replies."""
import re

from app.ai_calls import LOCAL_START
from app.ai_experiences import prose
from app.ai_knowledge import plaza_shape
from app.ai_story import origin_memory
from app.ai_taste import (REMEMBER_NAMES, direct_question, her_food_question, her_food_turn, named_counterpart,
                          paired_tastes, reported_taste, taste_lookup)
from app.ai_memory_requests import memory_request, temporary_scope
from app.ai_personal_context import private_field
from app.ai_turn import active_request, another_speaker, titles, without_titles


MEMORY_LIMIT = 4000
# Tags are part of the editable text. Old, untagged lines keep their meaning.
MEMORY_SCOPES = {
    '聊电影时': ('电影', '影片', '看片', '看剧', '选片', '挑片', '看什么片', '看啥片', '哪部', '看一部', '挑一部', '选一部',
                  '推荐一部', '换一部', '推荐几部', '片单', '影评', '片尾', '片头', '镜头', '科幻片', '恐怖片', '喜剧片',
                  '纪录片', '这部片', '那部片', '看的片子', '看过的片子', '看完的片子'),
    '聊音乐时': ('音乐', '歌曲', '唱歌', '听歌', '首歌', '这首', '那首', '听哪首', '换一首', '推荐一首', '歌单', '编曲', '作曲',
                  '作词', '乐器', '乐队', '配乐', '旋律', '演唱会', 'remember', 'リメンバー',
                  '听《', '听了《', '听完《', '听过《', '什么歌', '啥歌'),
    '聊吃喝时': ('好吃', '做饭', '餐厅'),  # Specific food and drink cues use meal_kinds below.
    '聊游戏时': ('游戏', '联机', '开黑', '打几局', '来一局', '再来一局', '打排位', '玩什么', '玩啥', '打本', '玩《'),
    '倾诉时': ('想吐槽', '吐槽一下', '想诉苦', '想倾诉', '好累', '有点累', '心情不好', '心烦', '有点烦',
               '难过', '好气', '好烦', '委屈', '不甘心', '安慰我', '别劝我', '听我说说'),
}
_TAG = re.compile(r'^([ \t]*)【(' + '|'.join(MEMORY_SCOPES) + r')】')
_WATCH = re.compile(r'看(?:什么|啥)[呀啊嘛吗呢吧啦哦。！？，、,.!?~～\s]*$')
_SET_ASIDE = ('先别管我', '别管我的口味', '不用考虑我', '别考虑我', '不要考虑我', '别迁就我', '别顺着我', '别按我的',
              '按你的口味', '按你喜欢的', '不考虑我的喜好', '不考虑我的口味')
_FOLLOWUP = re.compile(
    r'^(?:那|所以|可是|不过|要不)?(?:你呢|你来|你选|你挑|你决定|你说|还有呢|还有别的|再来一个|'
    r'换一个|换个|别的呢|第二个|第一个|为什么|为啥|然后呢|后来呢|怎么说|继续|还有吗|还有没有别的)'
    r'[呀啊嘛吗呢吧啦了哦。！？，、,.!?~～\s]*$')
_DRINK = re.compile(r'饮料|饮品|咖啡|拿铁|奶茶|茶饮|红茶|绿茶|乌龙茶|白茶|花茶|可乐|汽水|'
                    r'柠檬水|气泡水|果汁|牛奶|豆浆|啤酒|红酒|热可可|白开水|(?:喜欢|爱|偏爱|讨厌)[茶酒水]了?$')
_FOOD = re.compile(r'食物|吃的|美食|早餐|午饭|晚饭|晚餐|夜宵|松饼|点心|甜品|甜点|蛋糕|饼干|冰淇淋|面包|布丁')
_MEAL_VERB = re.compile(r'(?:喜欢|偏爱|讨厌|不爱|想|不|爱|平时|习惯|只|常|每次|我)([吃喝])|([吃喝])(?=点|啥|什么|哪|的|一杯)')
_MEDIA_CUE = re.compile(r'(?:喜欢|偏爱|想|爱|讨厌)[听看玩]|这首歌|那首歌|这部电影|这款游戏')
_SONG_CUE = re.compile(r'(?:听|唱|点|写|选|推荐|分享|放|喜欢|讨厌|偏爱)(?:过|完|到|了)?的(?:那|这)?歌|'
                       r'(?:听|唱)(?:过|完|了)?(?:的?是)?哪一首|(?:听|唱)(?:个歌|一下《|的《)|里的歌')


def meal_kinds(text):
    """The explicit verb wins over an ingredient. A work title is never a food cue."""
    text = without_titles(text)
    verbs = {m[1] or m[2] for m in _MEAL_VERB.finditer(text)}
    if verbs:
        return verbs
    if _MEDIA_CUE.search(text):
        return set()
    if _FOOD.search(text):
        return {'吃'}
    return {'喝'} if _DRINK.search(text) else set()


def topic_scopes(topic):
    """Share topic recognition between hand-written notes and speaking habits."""
    # A title can contain a mood, a genre or an entirely different activity.
    # Keep the brackets for cues such as 听了《…》, plus the known song itself.
    context = prose(topic)
    if '模仿游戏' in context and origin_memory(topic):
        context = context.replace('模仿游戏', '')
    active = {name for name, cues in MEMORY_SCOPES.items()
              if name != '聊吃喝时' and any(cue in context for cue in cues)}
    if _SONG_CUE.search(context) or titles(topic).intersection(REMEMBER_NAMES):
        active.add('聊音乐时')
    plain = without_titles(topic)
    if meal_kinds(plain) or any(cue in plain for cue in MEMORY_SCOPES['聊吃喝时']):
        active.add('聊吃喝时')
    return active


def memory_scope(line):
    match = _TAG.match(line)
    return match[2] if match else ''


def scoped_line(line, scope):
    """Replace only the optional prefix; keep indentation and the note verbatim."""
    if scope and scope not in MEMORY_SCOPES:
        raise ValueError('未知的记忆范围')
    match = _TAG.match(line)
    indent = match[1] if match else line[:len(line) - len(line.lstrip(' \t'))]
    content = line[match.end():] if match else line[len(indent):]
    return indent + ('【' + scope + '】' if scope else '') + content


def taste_context_ignored(request):
    return any(cue in request for cue in _SET_ASIDE)


def memory_subject(question, previous=()):
    """Resolve short follow-ups against at most two previous user messages."""
    if another_speaker(question):
        return ''
    request = active_request(question)
    reported = reported_taste(request)
    topic = direct_question((request if reported is None else reported).strip().casefold())
    previous = () if request != question else previous[-2:]
    while previous:
        lookup = taste_lookup(topic, previous) or named_counterpart(topic, previous)
        if lookup:
            return lookup.casefold()
        if not _FOLLOWUP.fullmatch(topic):
            return topic
        if another_speaker(previous[-1]):
            return ''
        topic = active_request(previous[-1]).strip().casefold()
        previous = previous[:-1]
    return taste_lookup(topic) or topic


def memory_topics(question, previous=()):
    topic = memory_subject(question, previous)
    active = topic_scopes(topic)
    if _WATCH.search(topic):
        active.add('聊电影时')
    # "Pick without considering me" is local to this turn. Keep general
    # notes and listening preferences, but don't prime her with our tastes.
    if taste_context_ignored(active_request(question)):
        active.intersection_update({'倾诉时'})
    return active


def memory_for_chat(notes, question, previous=(), *, key='', skipped=None):
    """Use this user's topic only, with two short follow-ups at most."""
    if not notes or local_memory_request(question) or temporary_scope(question):
        return ''
    notes = private_field('memory', notes[:MEMORY_LIMIT], key=key, skipped=skipped)
    if '【' not in notes:
        return notes
    active = memory_topics(question, previous)
    if '聊吃喝时' in active:
        subject = memory_subject(question, previous)
        if (her_food_turn(question, previous) and not paired_tastes(question)) or her_food_question(subject) or plaza_shape(subject):
            active.discard('聊吃喝时')
    result = []
    for line in notes.split('\n'):
        scope = memory_scope(line)
        if not scope:
            result.append(line)
        elif scope in active:
            content = scoped_line(line, '')
            if content.strip():
                result.append(content)
    return '\n'.join(result)


# Only a standalone request at the start of the user's own input opens the
# editor. An ordinary question about remembering something stays in chat.
_NOTE_REQUEST = re.compile(
    LOCAL_START + r'(?:请你?|麻烦你?|你?(?:能不能|可不可以|能|可以)(?=(?:帮我|替我|给我)?记住\s*[:：]))?'
    r'(?P<help>帮我|替我|给我)?记住'
    r'(?P<delimiter>\s*[:：]|[，,、\s]+)?(?P<note>.*)$', re.DOTALL)


def requested_note(message):
    """None means regular chat. An explicit prefix always stays local."""
    match = _NOTE_REQUEST.match(message.strip())
    if not match:
        return None
    note = match['note'].strip()
    delimiter = match['delimiter'] or ''
    if delimiter.strip() in ('：', ':'):
        return note
    if not note or note.rstrip('。！!').endswith(('?', '？', '吗', '么', '嘛')):
        return None
    if not (match['help'] or delimiter or note.startswith(('我', '下次', '以后', '我们'))):
        return None
    return note


def local_memory_request(text):
    """A note, even an empty one, or a request to review removal is never a chat question."""
    return bool(text and (requested_note(text) is not None or memory_request(text)))


def with_note(current, note):
    """Preserve all existing text, including drafts. Never truncate on overflow."""
    note = note.strip()
    # Pasting several notes must not widen an existing tagged line's scope.
    existing = {line.strip() for line in current.splitlines()}
    existing.update(scoped_line(line, '').strip() for line in current.splitlines() if memory_scope(line))
    note = '\n'.join(line for line in note.split('\n') if line.strip() not in existing).strip()
    if not note:
        return current
    separator = '\n' if current and not current.endswith('\n') else ''
    return current + separator + note
