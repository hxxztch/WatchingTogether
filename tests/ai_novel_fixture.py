"""Keep source-lookup tests independent of the developer's real library and account."""
from contextlib import contextmanager, ExitStack
import io
import json
import os
import tempfile
from unittest.mock import patch

from app.ai_author import AuthorLibrary, NOVEL_INDEX, archive
from app.ai_dialogue_examples import load_dialogue_examples
from tools import yachiyo_studio


def synthetic_index():
    """Exercise real routing, paragraph and speaker boundaries without distributing any book text."""
    scenes = []

    def scene(key, chapter, keywords, rows, *, lead='八千代', form='对白'):
        turns = []
        for n, speaker, cue in rows:
            text = f'测试段落 {chapter} {n} [{cue}]'
            turns.append(dict(speaker=speaker, paragraph=n, quote='「' + text + '」' if form == '对白' else text))
        scenes.append(dict(id=key, chapter=chapter, title='测试 ' + key, member=chapter + '.xhtml',
                           context='场景标记 ' + key, form=form, lead=lead, keywords=keywords.split(), turns=turns))

    scene('first_nickname', '第二章', '老爷爷', [(245, '辉夜', '老爷爷')], lead='辉夜')
    scene('cafe_name', '第二章', '辉夜这个名字', [(460, '彩叶', '起名'), (465, '辉夜', '名字')], lead='辉夜')
    scene('friendship_signal', '第三章', '手势 暗号', [(283, '辉夜', '口诀'), (285, '辉夜', '暗号')], lead='辉夜')
    scene('friend', '第二章', '忘年交', [(203, '八千代', '忘年交')])
    scene('loach', '第四章', '泥鳅', [(114, '八千代', '泥鳅')])
    scene('remember_backstage', '第四章', '很久没唱',
          [(155, '彩叶', '提问'), (158, '八千代', '答复甲'), (160, '八千代', '答复乙')])
    scene('reciprocal_affection', '続・終章', '互相喜欢', [(385, '八千代', '提问'), (387, '八千代', '回应')])
    scene('reunion_regret', '続・終章', '搞砸了 约好了 老太婆',
          [(206, '八千代', '约好'), (208, '八千代', '歌声'), (210, '八千代', '搞砸了'), (212, '八千代', '变老')])
    scene('reunion_surprise', '続・終章', '不会睡 八千年的故事',
          [(222, '彩叶', '请讲'), (223, '八千代', '惊讶'), (224, '彩叶', '回应'), (225, '八千代', '意外'),
           (226, '彩叶', '不会睡'), (227, '八千代', '感想')])
    scene('time_accident', '続・終章', '时间回溯 陨石 算法 负责人',
          [(270, '八千代', '回程'), (271, '八千代', '算法'), (273, '八千代', '搞砸了')], form='回忆叙述')
    scene('wish_for_warmth', '続・終章', '松饼', [(413, '八千代', '松饼')])
    for key, keywords, number in (('fishing', '捕鱼', 231),
                                  ('reply', '第一次收到', 334), ('sing', '唱完', 361)):
        scene(key, '続・終章', keywords, [(number, '八千代', key)], form='回忆叙述')
    scene('future_gratitude', '新・終章', '老爷爷',
          [(31, '八千代', '道谢'), (33, '彩叶', '称呼'), (34, '彩叶', '老爷爷'), (35, '八千代', '答复')])
    scene('years', '新・終章', '等了十年 一眨眼', [(23, '彩叶', '等了十年'), (25, '八千代', '一眨眼')])
    scene('bell', '新・終章', '门铃 出资人', [(62, '八千代', '门铃'), (63, '彩叶', '出资人')])
    return json.dumps(dict(source='测试用合成索引', source_sha256='0' * 64, scenes=scenes)).encode()


def passage(chapter, number):
    return next(turn['quote'].strip('「」') for scene in load_dialogue_examples()['scenes']
                if scene['chapter'] == chapter for turn in scene['turns'] if turn['paragraph'] == number)


@contextmanager
def archived_novel():
    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=folder))
        if os.name != 'nt':
            # Pure text selection tests also run without Windows. Real DPAPI is tested on Windows.
            for module in ('app.ai_baseline', 'app.ai_author', 'tools.yachiyo_studio'):
                stack.enter_context(patch(module + '._dpapi', lambda data, **opts: data))
        yachiyo_studio.register()
        library = AuthorLibrary()
        archive(library, io.BytesIO(synthetic_index()), *NOVEL_INDEX)
        try:
            yield library
        finally:
            load_dialogue_examples.cache_clear()
