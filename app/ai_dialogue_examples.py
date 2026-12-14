"""Attributed novel dialogue samples, filtered before entering the prompt."""
from functools import lru_cache
import json
from pathlib import Path
import sys


@lru_cache(maxsize=1)
def load_dialogue_examples():
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
    try:
        data = json.loads((root / 'assets/ai/yachiyo_dialogue_examples.json').read_text(encoding='utf-8'))
        if not isinstance(data, dict) or not isinstance(data.get('source'), str):
            raise ValueError('Invalid source')
        if not isinstance(data.get('scenes'), list):
            raise ValueError('Invalid scenes')
        ids = set()
        for scene in data['scenes']:
            if not isinstance(scene, dict) or not all(isinstance(scene.get(k), str) and scene[k]
                    for k in ('id', 'title', 'chapter', 'member', 'context')):
                raise ValueError('Invalid scene')
            if scene['id'] in ids:
                raise ValueError('Duplicate scene')
            ids.add(scene['id'])
            turns = scene.get('turns')
            if not isinstance(turns, list) or not turns:
                raise ValueError('Missing dialogue')
            for turn in turns:
                if not isinstance(turn, dict) or turn.get('speaker') not in ('八千代', '彩叶', '辉夜'):
                    raise ValueError('Invalid speaker')
                if not isinstance(turn.get('quote'), str) or not turn['quote'].strip():
                    raise ValueError('Invalid quote')
                if type(turn.get('paragraph')) is not int or turn['paragraph'] < 1:
                    raise ValueError('Invalid paragraph')
            if not any(t['speaker'] == '八千代' for t in turns):
                raise ValueError('Missing Yachiyo dialogue')
        return data
    except (OSError, ValueError, TypeError):
        return {'source': '', 'scenes': []}


def original_dialogue_requested(question):
    """A complaint about reciting lines is not a request for more quotations."""
    if any(word in question for word in ('背台词', '背原文', '套台词', '套原文', '套用原话', '套用原文', '照搬', '复读', '生硬', '不要引用', '别引用')):
        return False
    return any(word in question for word in ('原话', '原句', '原文', '引用', '摘录', '哪句台词'))


def select_dialogue_examples(prefs, question=None):
    """Keep the archive available; only inject dialogue when quotes are requested."""
    data = load_dialogue_examples()
    scenes = data['scenes']
    if question is None:
        return scenes
    if not original_dialogue_requested(question):
        return []
    selected = set()
    query = question.casefold()
    if any(word in query for word in ('remember', '彩叶', '彩葉', '辉夜', '輝夜', '感情', '等待', '重逢', '过去', '過去')):
        selected.update(('reciprocal_affection', 'future_gratitude'))
    if any(word in query for word in ('后悔', '遗憾', '搞砸', '变了', '悲伤', '难过', '孤独')):
        selected.update(('reunion_regret', 'reunion_surprise'))
    if any(word in query for word in ('松饼', '鬆餅', 'pancake', '温度', '体温', '触碰')):
        selected.update(('pancakes', 'wish_for_warmth'))
    if any(word in query for word in ('心疼', '病倒', '累坏', '累壞', '听完', '聽完', '过度', '坏掉')):
        selected.add('reunion_care')
    if any(word in query for word in ('紧张', '舞台', '演出')):
        selected.add('stage_nerves')
    if any(word in query for word in ('游戏', '不甘心', '合战')):
        selected.add('shared_wordplay')
    return [s for s in scenes if s['id'] in selected] if selected else scenes


def dialogue_examples_text(prefs, *, question=None):
    if question is not None and not original_dialogue_requested(question):
        return ''
    data = load_dialogue_examples()
    scenes = select_dialogue_examples(prefs, question)
    if not scenes:
        return '小说对话示例暂不可用，不要把自行编写的句子称为原文。'
    lines = ['【小说实际对话示例】', data['source'],
             '以下是译本原文节选；场景说明是编辑概括。角色标签区分说话人。它们是可核对的史料，不是日常回答模板。',
             '只在用户询问原句、引用或出处时按需摘录，注明场景与定位；随后仍用自己的话回应。',
             '这是书中场景，不是你与当前用户的聊天记录。不要套用彩叶的名字、经历或关系；台词里的玩笑与虚构能力不赋予应用实际权限。',
             '随当前语境自然说话，不把整段原文无关地复读出来。用户询问原句时可引用并给出下面的定位。']
    for scene in scenes:
        lines.extend(['', scene['title'] + '｜' + scene['chapter'] + '｜' + scene['member'],
                      '场景：' + scene['context']])
        lines.extend(t['speaker'] + '（第 ' + str(t['paragraph']) + ' 段）：' + t['quote'] for t in scene['turns'])
    return '\n'.join(lines)
