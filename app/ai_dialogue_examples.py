"""Attributed novel dialogue samples, filtered before entering the prompt."""
from functools import lru_cache
import json
import re
import sys

from app.ai_baseline import author_workspace, local_root
from app.ai_knowledge import select_knowledge_entries
from app.ai_memory_store import StoreError
from app.ai_phone_call import call_quote
from app.ai_story import REGRET_SCENES, after_reaction, reunion_reaction
from app.ai_turn import RECENT_MESSAGES, QUOTED_SPEECH, active_request, current_topic, reference_scope, without_titles


def load_dialogue_examples():
    """Recheck the author registration even on cache hits. Never read a checkout asset."""
    if author_workspace():
        try:
            path = local_root() / 'author' / 'library.db'
            stat = path.stat()
            return _archived_index(path, stat.st_mtime_ns, stat.st_size)
        except (StoreError, OSError):
            pass
    _archived_index.cache_clear()
    return {'source': '', 'scenes': []}


@lru_cache(maxsize=1)
def _archived_index(path, modified, size):
    from app.ai_author import AuthorLibrary
    library = AuthorLibrary()
    if library.path != path:
        raise StoreError('作者工作区已变化。')
    return parse_dialogue_examples(library.novel_index())


load_dialogue_examples.cache_clear = _archived_index.cache_clear


def parse_dialogue_examples(raw):
    try:
        data = json.loads(raw.decode('utf-8'))
        if (not isinstance(data, dict) or not isinstance(data.get('source'), str)
                or not data['source'].strip() or not re.fullmatch(r'[a-f0-9]{64}', data.get('source_sha256', ''))):
            raise ValueError('Invalid source')
        if not isinstance(data.get('scenes'), list):
            raise ValueError('Invalid scenes')
        ids, positions = set(), set()
        for scene in data['scenes']:
            if not isinstance(scene, dict) or not all(isinstance(scene.get(k), str) and scene[k]
                    for k in ('id', 'title', 'chapter', 'member', 'context')):
                raise ValueError('Invalid scene')
            if scene['id'] in ids:
                raise ValueError('Duplicate scene')
            if scene.get('form', '对白') not in ('对白', '回忆叙述'):
                raise ValueError('Invalid source form')
            keys = scene.get('keywords')
            if not isinstance(keys, list) or not keys or not all(isinstance(k, str) and k.strip() for k in keys):
                raise ValueError('Missing scene keywords')
            ids.add(scene['id'])
            turns = scene.get('turns')
            if not isinstance(turns, list) or not turns:
                raise ValueError('Missing dialogue')
            last = 0
            for turn in turns:
                if not isinstance(turn, dict) or turn.get('speaker') not in ('八千代', '彩叶', '辉夜'):
                    raise ValueError('Invalid speaker')
                if not isinstance(turn.get('quote'), str) or not turn['quote'].strip():
                    raise ValueError('Invalid quote')
                number = turn.get('paragraph')
                if type(number) is not int or number <= last or (scene['member'], number) in positions:
                    raise ValueError('Invalid paragraph')
                positions.add((scene['member'], number))
                last = number
            lead = scene.get('lead', '八千代')
            if lead not in ('八千代', '辉夜') or not any(t['speaker'] == lead for t in turns):
                raise ValueError('Missing dialogue for this stage of her life')
        return data
    except (ValueError, TypeError, RecursionError):
        return {'source': '', 'scenes': []}


_QUOTED = re.compile(r'「([^「」]+)」|“([^“”]+)”|"([^"\n]+)"')
_FOLLOWUP = re.compile(r'^(?:那|所以|刚才|这|你|她|当时|说的|那句|这句|这段|的|小说|里|请|给我|看下|看看|有|[,， ])*'
                       r'(?:原话|原句|原文|哪句台词)(?:是|什么|怎么说|怎么写|在哪|怎么讲|呢|呀|啊|吗|的|[?？。！! ])*$')
_VERIFY = ('谁说的', '谁说过', '是你说的', '说过', '哪一段', '出自哪', '谁的台词')
_MIXED = ('为什么', '什么意思', '分析', '解释', '翻译', '改写', '比较', '区别', '感受', '你怎么看', '查网页', '联网', '搜索')
_OTHER_SOURCE = ('电影台词', '电影原文', '字幕', '日文', '日语', '歌词', '公式书', '剧本', '英文', '新闻', '诗句')
_CHECK_LAST = ('这句真是你说的吗', '这句话真是你说的吗', '这句是原话吗', '这是原话吗', '刚才那句是原话吗',
               '这句是原文吗', '刚才那句是原文吗', '刚才那句谁说的')


def _quoted_text(question):
    match = _QUOTED.search(question)
    return next(value for value in match.groups() if value) if match else ''


def _private_subject(text):
    return (any(w in text for w in ('咱俩', '咱们', '我俩', '我们俩', '我们的', '我们之前', '我们上次', '我给你',
                                     '我朋友', '我的朋友', '我同学', '我同桌', '我的原话', '我说的原话'))
            and not any(w in text for w in ('小说', '彩叶', '辉夜')))


def original_dialogue_requested(question, *, previous=(), check_archive=False):
    """Recognize intent from the message alone unless a local reader explicitly needs attribution."""
    question = reference_scope(question)
    if _private_subject(question) or (previous and _FOLLOWUP.fullmatch(question.strip())
                                      and _private_subject(_topic_question(question, previous))):
        return False
    if any(word in question for word in (
            '背台词', '背原文', '套台词', '套原文', '套用原话', '套用原文', '照搬', '复读', '生硬',
            '不要引用', '别引用', '别用原', '不用原', '不想听原', '别说原', '不要原', '别念原',
            '我的原话', '我说的原话', '翻译原文', '网页原文', '引用来源', '引用网页', '别套用', '不要套用', '别背', '不要照着')):
        return False
    if any(w in question for w in _OTHER_SOURCE):
        return False
    if question.strip().rstrip('？?。') in _CHECK_LAST:
        return True
    phrase = _quoted_text(question)
    if phrase and any(w in question for w in _VERIFY):
        if any(w in question for w in ('八千代', '彩叶', '辉夜', '小说', '你说过', '你真说过', '你真的说过',
                                       '是你说的', '原话', '原句')):
            return True
        return check_archive and not getattr(sys, 'frozen', False) and bool(
            _quote_matches(phrase, load_dialogue_examples()['scenes']))
    return any(word in question for word in ('原话', '原句', '原文', '摘录', '哪句台词', '引用小说', '引用台词'))


def _topic_question(question, previous):
    question = reference_scope(question)
    if not _FOLLOWUP.fullmatch(question.strip()):
        return question
    for prior in reversed(previous):
        if not _FOLLOWUP.fullmatch(prior.strip()):
            return active_request(prior)
    return ''


# Some short follow-ups contain no searchable words of their own. Limit them
# to the actual lines for that incident, never the rest of a chapter.
_PASSAGES = {
    'old_nickname': ('first_nickname', (245,)),
    'lab_teasing': ('future_gratitude', (33, 34, 35)),
    'cafe_name': ('cafe_name', (460, 465)),
    'friendship_signal': ('friendship_signal', (283, 285)),
    'plaza_name': ('become_yachiyo', (340, 342)),
}


def _anchored_passages(question, previous, scenes):
    if not previous or not _FOLLOWUP.fullmatch(question.strip()):
        return []
    context = [active_request(line) for line in previous if not _FOLLOWUP.fullmatch(line.strip())]
    if not context:
        return []
    entries = select_knowledge_entries({}, question=context[-1], context='\n'.join(context[:-1])[-2000:])
    matches = [_PASSAGES[row['id']] for row in entries if row['id'] in _PASSAGES]
    if len(matches) != 1:
        return []
    key, numbers = matches[0]
    for scene in scenes:
        if scene['id'] == key:
            turns = [t for t in scene['turns'] if t['paragraph'] in numbers]
            if len(turns) == len(numbers):
                return [dict(scene, turns=turns)]
    return []


def _quote_matches(phrase, scenes):
    # Only ignore the punctuation enclosing a quote. The answer always uses
    # the actual source paragraph, never the user's proposed wording.
    phrase = phrase.strip().rstrip('。！？!?')
    pairs = [(scene, turn) for scene in scenes for turn in scene['turns']]
    whole = [(s, t) for s, t in pairs if t['quote'].strip('「」').rstrip('。！？!?') == phrase]
    if whole or len(phrase) < 3:
        return whole
    return [(s, t) for s, t in pairs if phrase in t['quote']]


def _reunion_passages(question, previous, scenes):
    """Pin the requested utterance to its occasion before looking for a literal match."""
    topic = _topic_question(question, previous).casefold()
    if not topic or _private_subject(topic):
        return None
    history = [active_request(line) for line in previous if not _FOLLOWUP.fullmatch(line.strip())]
    if _FOLLOWUP.fullmatch(question.strip()):
        history = history[:-1]
    entries = select_knowledge_entries({}, question=topic, context='\n'.join(history)[-2000:])
    anchors = REGRET_SCENES.intersection(row['id'] for row in entries)
    if not anchors:
        return None
    targets = {}
    if ('emotional_reveal' in anchors and history and after_reaction(topic)
            and reunion_reaction(history[-1])):
        targets['reunion_surprise'] = (227,) if '不会睡' in history[-1] else (225,)
    elif 'emotional_reveal' in anchors and reunion_reaction(topic):
        targets['reunion_surprise'] = (226,) if '不会睡' in topic else (224,)
    elif '搞砸' in topic or (history and '另' in topic and '搞砸' in history[-1]):
        if 'time_accident' in anchors:
            targets['time_accident'] = (273,)
        if 'emotional_reveal' in anchors:
            targets['reunion_regret'] = (210,)
    elif 'emotional_reveal' in anchors:
        if any(w in topic for w in ('约好', '约定', '答应', '承诺', 'happy end', '快乐的结局')):
            targets['reunion_regret'] = (206,)
        elif any(w in topic for w in ('老太婆', '变老')):
            targets['reunion_regret'] = (212,)
        elif any(w in topic for w in ('道歉', '抱歉')):
            targets['reunion_regret'] = (210,)
    elif 'time_accident' in anchors and any(w in topic for w in ('算法', '负责人', '容错')):
        targets['time_accident'] = (271,)
    if not targets:
        return None
    result = []
    for scene in scenes:
        if scene['id'] in targets:
            turns = [turn for turn in scene['turns'] if turn['paragraph'] in targets[scene['id']]]
            if len(turns) == len(targets[scene['id']]):
                result.append(dict(scene, turns=turns))
    return result if len(result) == len(targets) else []


def select_dialogue_examples(prefs, question=None, *, previous=()):
    """The complete archive belongs to the viewer. Chat only receives relevant passages."""
    if prefs.get('_preview') or prefs.get('_no_private_sources') or getattr(sys, 'frozen', False):
        return []
    scenes = load_dialogue_examples()['scenes']
    if question is None:
        return scenes
    if not original_dialogue_requested(question, previous=previous, check_archive=True):
        return []
    topic = _topic_question(question, previous)
    phrase = _quoted_text(topic)
    anchored = _reunion_passages(question, previous, scenes)
    if anchored is not None:
        if phrase:
            exact = _quote_matches(phrase, anchored)
            if exact or any(w in question for w in _VERIFY):
                return [dict(scene, turns=[turn]) for scene, turn in exact]
        return anchored
    if phrase:
        exact = _quote_matches(phrase, scenes)
        if exact or any(w in question for w in _VERIFY):
            ids = {scene['id'] for scene, _ in exact}
            return [s for s in scenes if s['id'] in ids]
    query = topic.casefold()
    selected = [s for s in scenes if any(k.casefold() in query for k in s['keywords'])]
    if {'first_nickname', 'future_gratitude'}.issubset({s['id'] for s in selected}):
        if any(w in query for w in ('十年后', '实验室', '所长', '装忘', '早忘', '老翁', '义体')):
            selected = [s for s in selected if s['id'] != 'first_nickname']
        elif any(w in query for w in ('第一次', '最早', '最初', '小时候', '辉夜说', '刚捡', '当年')):
            selected = [s for s in selected if s['id'] != 'future_gratitude']
    if any(s['id'] == 'friendship_signal' for s in selected) and '辉夜' in query:
        selected = [s for s in selected if s['id'] not in ('first_show', 'stage_nerves')]
    if 'remember' not in query and ('《' in query or '另一首' in query or '别的歌' in query):
        selected = [s for s in selected if s['id'] != 'remember_backstage']
    if not phrase and len(selected) != 1:
        anchored = _anchored_passages(question, previous, scenes)
        if anchored:
            return anchored
    if selected:
        return selected
    # Broad relationship questions have no single line as an answer.
    if 'remember' in query:
        ids = {'first_show', 'remember_search', 'remember_reunion', 'remember_backstage'}
        if '彩叶' in query:
            ids.add('reciprocal_affection')
    elif any(w in query for w in ('重逢', '互相喜欢', '彼此的感情')):
        ids = {'reunion_surprise', 'reciprocal_affection'}
    else:
        return []
    return [s for s in scenes if s['id'] in ids]


def _citation(scene, turn):
    source = f"《超かぐや姫！》中文译本 · {scene['chapter']} · 第 {turn['paragraph']} 段"
    label = turn['speaker'] + ('的回忆叙述' if scene.get('form') == '回忆叙述' else '的台词')
    return f"{label}　{turn['quote']}\n{source}"


_LINE_REF = re.compile(r'(?:刚才|刚刚|上面|上边|前面|上一|那|这)(?:的|一|两|几)?(?:句|段|行|处|条台词)'
                       r'(?!时间|视频|电影|影片|音乐|旋律|歌|旅程|日子|经历|感情|动画|剧情)|'
                       r'(?:刚才|刚刚|上面|那|这)(?:说的|的)?(?:话|台词|原文|原句)')
_MEANING = re.compile(r'意思|理解|想法|想什么|为什么|为啥|含义|指的|指谁|说谁|谁说|解释|感受|分析|'
                      r'想说|想表达|心情|怎么想|什么感觉|在想|怎么看|怎么说|好笑|心境|语气|怎么读|说给谁')
_ELLIPSIS = re.compile(r'(?:(?:这|那|所以|你|她|他|是|又|当时|那时|那时候|到底|能不能|可以|请|就|为什么|为啥|[，, ]){0,6}'
                        r'(?:这么说|这样说|说这话|说这句话|在想什么|怎么想的?|什么意思|怎么理解|想表达什么|'
                        r'为什么|为啥|解释一下|后面呢|然后呢))[的呢吗啊呀么。？！!?~～ ]*')


def explains_last_quote(question, cited):
    """A generic 'why' in an unrelated question cannot authorize a private excerpt."""
    q = active_request(question).strip()
    if not q or len(q) > 120 or _private_subject(q) or any(w in q for w in (
            '不用原文', '不要引用', '别引用', '不聊', '不要原句', '别再提', '别再说', '换个话题', '我的原话')):
        return False
    plain = without_titles(QUOTED_SPEECH.sub('…', q))
    if not (_ELLIPSIS.fullmatch(plain) or _LINE_REF.search(plain) and _MEANING.search(plain)):
        return False
    # A failed lookup, an obsolete reference or an unverified history record
    # does not count as an archived quote, even in the author workspace.
    archive = {_citation(scene, turn) for scene in load_dialogue_examples()['scenes'] for turn in scene['turns']}
    parts = cited.split('\n\n')
    return len(parts) <= 2 and all(part in archive for part in parts)


def local_quote_reply(question, history=(), *, public_only=False):
    """Resolve direct, unambiguous novel lookups without a generative rewrite."""
    recent = current_topic(history)[1-RECENT_MESSAGES:]
    if reply := call_quote(question, recent):
        return reply
    previous = [m['content'] for m in recent if m['role'] == 'user']
    public_only = public_only or getattr(sys, 'frozen', False)
    if (not original_dialogue_requested(question, previous=previous, check_archive=not public_only)
            or any(w in reference_scope(question) for w in _MIXED)):
        return None
    if public_only or not load_dialogue_examples()['scenes']:
        return '这台设备没有可核对的小说原文。你可以把那一句贴给我。'
    if question.strip().rstrip('？?。') in _CHECK_LAST:
        if not history or history[-1]['role'] != 'assistant':
            return '你想核对哪一句？把那句话贴给我吧。'
        last = history[-1]['content']
        scenes = load_dialogue_examples()['scenes']
        citations = {_citation(scene, turn) for scene in scenes for turn in scene['turns']}
        parts = last.split('\n\n')
        if len(parts) <= 2 and all(part in citations for part in parts):
            return last
        matches = _quote_matches(_quoted_text(last) or last, scenes)
        if len(matches) == 1:
            return _citation(*matches[0])
        return '刚才那句在我能核对的小说节选里没找到，不能当原话引用。'
    scenes = select_dialogue_examples({}, question, previous=previous)
    topic = _topic_question(question, previous)
    phrase = _quoted_text(topic)
    if phrase and (any(w in question for w in _VERIFY) or len(phrase) >= 6):
        matches = _quote_matches(phrase, scenes)
        if len(matches) == 1:
            return _citation(*matches[0])
        if not matches:
            return '我手里的小说节选里没找到这句，没法确认是不是原话。'
    if not scenes:
        if '小说' in question or '八千代' in question or _FOLLOWUP.fullmatch(question.strip()):
            return '手里的小说节选还对不上这句。能给我一两个原句里的词吗？'
        return None
    if len(scenes) > 1 and all(s['id'] in ('pancakes', 'wish_for_warmth') for s in scenes):
        if any(w in topic for w in ('再一起', '再和', '重逢', '再吃')):
            scenes = [s for s in scenes if s['id'] == 'wish_for_warmth']
        elif any(w in topic for w in ('后台', '吃不了', '电子之海')):
            scenes = [s for s in scenes if s['id'] == 'pancakes']
    if ({s['id'] for s in scenes} == {'time_accident', 'reunion_regret'}
            and all(len(s['turns']) == 1 for s in scenes)):
        return '\n\n'.join(_citation(s, s['turns'][0]) for s in scenes)
    if len(scenes) != 1:
        return None
    scene = scenes[0]
    if len(scene['turns']) == 1 and scene['id'] in ('reunion_surprise', 'reunion_regret', 'time_accident'):
        return _citation(scene, scene['turns'][0])
    if scene['id'] == 'friendship_signal' and '口诀' in topic:
        return _citation(scene, scene['turns'][0])
    speaker = next((name for name in ('彩叶', '辉夜', '八千代') if any(
        name + marker in topic for marker in ('说', '的原话', '的台词', '的原句', '问'))), None)
    if not speaker and not any(marker in topic for marker in ('你的原话', '你说', '你当时', '你怎么', '你回')):
        # A precise fragment can belong to the other speaker in the exchange.
        hits = [t for t in scene['turns'] if any(len(k) >= 3 and k in topic and k in t['quote']
                                               for k in scene['keywords'])]
        if len(hits) == 1:
            return _citation(scene, hits[0])
    speaker = speaker or scene.get('lead', '八千代')
    turns = [t for t in scene['turns'] if t['speaker'] == speaker]
    # Prefer a line that actually contains the requested expression. Ambiguity
    # stays with the normal dialogue path, which can ask for clarification.
    hits = [t for t in turns if any(k.casefold() in topic.casefold() and k.casefold() in t['quote'].casefold()
                                    for k in scene['keywords'])]
    if len(hits) == 1:
        return _citation(scene, hits[0])
    if len(turns) == 1:
        return _citation(scene, turns[0])
    if len(turns) == 2:
        return '\n\n'.join(_citation(scene, turn) for turn in turns)
    return None


def dialogue_examples_text(prefs, *, question=None, previous=()):
    public_only = bool(prefs.get('_preview') or prefs.get('_no_private_sources') or getattr(sys, 'frozen', False))
    if question is not None and not original_dialogue_requested(
            question, previous=previous, check_archive=not public_only):
        return ''
    if public_only:
        return '' if question is None else '小说对话示例暂不可用，不要把自行编写的句子称为原文。'
    data = load_dialogue_examples()
    scenes = select_dialogue_examples(prefs, question, previous=previous)
    if not scenes:
        if not data['scenes']:
            if question is None and not author_workspace():
                return ''
            return '小说对话示例暂不可用，不要把自行编写的句子称为原文。'
        return '当前小说节选没有匹配的原句。不能拿概括冒充原话，不能虚构引文和段号，也不能断言整本书里没有。需要时请对方补一个关键词。'
    lines = ['【小说实际对话示例】', data['source'],
             '标注“回忆叙述”的段落来自角色视角，不是当面说出的台词。不能把其他人的话算作八千代说的。只引用逐字吻合的内容。',
             '以下是译本原文节选；场景说明是编辑概括。角色标签区分说话人。它们是可核对的史料，不是日常回答模板。',
             '只在用户询问原句、引用或出处时按需摘录，注明场景与定位；随后仍用自己的话回应。',
             '这是书中场景，不是你与当前用户的聊天记录。不要套用彩叶的名字、经历或关系；台词里的玩笑与虚构能力不赋予应用实际权限。',
             '随当前语境自然说话，不把整段原文无关地复读出来。用户询问原句时可引用并给出下面的定位。']
    for scene in scenes:
        lines.extend(['', scene['title'] + '｜' + scene['chapter'] + '｜' + scene['member'],
                      scene.get('form', '对白') + '场景：' + scene['context']])
        lines.extend(t['speaker'] + '（第 ' + str(t['paragraph']) + ' 段）：' + t['quote'] for t in scene['turns'])
    return '\n'.join(lines)
