"""Verify quote-on-request, natural chat separation and packaged fallback."""
import copy
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import complete, messages_for
from app.ai_author import NOVEL_INDEX, archive
from app.ai_edition import Preview
from ai_novel_fixture import archived_novel, passage
from app.ai_dialogue_examples import (load_dialogue_examples, dialogue_examples_text,
                                      local_quote_reply, select_dialogue_examples)
from app.ai_persona import persona_prompt, RELATIONSHIP_CONTEXT


class NovelDialogueTests(unittest.TestCase):
    def setUp(self):
        source = archived_novel()
        self.library = source.__enter__()
        self.addCleanup(source.__exit__, None, None, None)

    def test_real_request_keeps_original_lines_out_of_casual_chat(self):
        prefs = {'api_key': 'test-only', 'endpoint': 'https://example.test/chat/completions',
                 'model': 'test', 'persona': ''}
        reply = io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')
        with patch('app.ai_assistant._open_chat', return_value=reply) as request:
            complete([{'role': 'user', 'content': '回来啦'}], prefs)
        messages = json.loads(request.call_args.args[0].data)['messages']
        self.assertEqual([m['role'] for m in messages], ['system', 'user', 'user'])
        self.assertNotIn('【小说实际对话示例】', messages[0]['content'])
        self.assertTrue(load_dialogue_examples()['scenes'])
        for scene in load_dialogue_examples()['scenes']:
            for turn in scene['turns']:
                self.assertNotIn(turn['quote'], messages[0]['content'])
        self.assertEqual(select_dialogue_examples(prefs, '回来啦'), [])

    def test_full_reference_always_includes_late_story_despite_legacy_preferences(self):
        data = load_dialogue_examples()
        allowed = persona_prompt({})
        for scene in data['scenes']:
            self.assertIn(scene['context'], allowed)
            for turn in scene['turns']:
                self.assertIn(turn['quote'], allowed)
        for mode in ('avoid', None, 'unknown'):
            content = dialogue_examples_text({'spoilers': mode})
            for scene in data['scenes']:
                self.assertIn(scene['context'], content)
                self.assertIn(scene['title'], content)

    def test_quotes_are_available_when_requested_but_not_when_criticized(self):
        prefs = {}
        for question in ('晚上好', 'Remember对你有什么意义？', '我喜欢你',
                         '为什么说自己搞砸了？', '你又在背台词了，别套原文',
                         '现在很多时候会直接套用原文的原话，很生硬',
                         '不要引用原话，说你自己的想法'):
            self.assertEqual(select_dialogue_examples(prefs, question), [])
            self.assertEqual(dialogue_examples_text(prefs, question=question), '')
        song = select_dialogue_examples(prefs, '关于Remember和彩叶的原话是什么？')
        regret = select_dialogue_examples(prefs, '说自己搞砸了的原句是什么？')
        self.assertIn('reciprocal_affection', {s['id'] for s in song})
        self.assertIn('reunion_regret', {s['id'] for s in regret})
        explicit = messages_for([{'role': 'user', 'content': '想再和彩叶吃松饼的原句是什么？'}], prefs)[0]['content']
        self.assertIn(passage('続・終章', 413), explicit)
        self.assertIn('第 413 段', explicit)
        self.assertEqual(select_dialogue_examples(prefs), load_dialogue_examples()['scenes'])
        for mode in ('avoid', None, 'invalid'):
            text = messages_for([{'role': 'user', 'content': 'Remember，彩叶，松饼，遗憾'}], {'spoilers': mode})[0]['content']
            self.assertIn(RELATIONSHIP_CONTEXT, text)
            self.assertNotIn('【小说实际对话示例】', text)
        self.assertIn(RELATIONSHIP_CONTEXT, messages_for([], prefs)[0]['content'])

    def test_backstage_exchange_is_only_quoted_at_user_request(self):
        question = '你怎么很久没唱Remember了？'
        self.assertIsNone(local_quote_reply(question))
        reply = local_quote_reply(question + '你当时的原话呢？')
        self.assertIn('第 158 段', reply)
        self.assertIn('第 160 段', reply)
        self.assertNotIn('第 155 段', reply)

    def test_short_followup_uses_the_confirmed_scene_and_not_the_users_own_story(self):
        for questions, label, number in [
                (['你为什么叫彩叶老爷爷？', '十年后她还记得吗？', '那你真的忘了吗？'], '八千代的台词', 35),
                (['你和彩叶的暗号是什么？', '具体怎么比啊？'], '辉夜的台词', 283),
                (['小时候辉夜的名字是谁起的？', '是在什么地方呀？'], '辉夜的台词', 465)]:
            history = [m for q in questions for m in [dict(role='user', content=q), dict(role='assistant', content='无依据的说法。')]]
            with patch('app.ai_assistant._open_chat') as request:
                answer = complete(history + [dict(role='user', content='有原文吗？')], {})
                self.assertIn(label, answer)
                self.assertIn(f'第 {number} 段', answer)
                self.assertNotIn('无依据', answer)
                request.assert_not_called()
        for personal in ('咱俩的暗号是什么？', '我和我朋友也有个暗号。', '我们的暗号叫松露。'):
            history = [dict(role='user', content=personal), dict(role='assistant', content='嗯。')]
            self.assertIsNone(local_quote_reply('那原话呢？', history))
            prompt = messages_for(history + [dict(role='user', content='那原话呢？')], {})
            self.assertNotIn('【小说实际对话示例】', prompt[0]['content'])
            self.assertNotIn('小说节选没有匹配', prompt[0]['content'])

    def test_no_dump_of_unrelated_dialogue_on_miss_or_context_switch(self):
        source = load_dialogue_examples()['scenes']
        for question in ('八千代坐飞船去火星的原话呢？', '我记得原话好像不是这样的',
                         '别套用原句，我想听你自己的看法', '请引用网页原文', '这首歌的歌词原文呢？'):
            text = dialogue_examples_text({}, question=question)
            self.assertFalse(any(s['context'] in text for s in source), question)
        previous = ['你讲讲捕鱼吧', '我今天在车站等了一个小时']
        self.assertEqual(select_dialogue_examples({}, '那原话呢？', previous=previous), [])
        self.assertEqual(select_dialogue_examples({}, '那原话呢？'), [])
        self.assertIsNone(local_quote_reply('“天生我材必有用”是谁说的？'))

    def test_local_originals_cite_the_right_speaker_without_a_model(self):
        examples = [
            ('当时说忘年交的原句是什么？', '八千代的台词', '第二章', 203),
            ('抓泥鳅登场的原话？', '八千代的台词', '第四章', 114),
            ('“' + passage('続・終章', 224) + '”是谁说的？', '彩叶的台词', '続・終章', 224),
            ('“' + passage('新・終章', 31).rstrip('。') + '”是谁说的？', '八千代的台词', '新・終章', 31),
            ('想再和彩叶吃松饼的原句是什么？', '八千代的台词', '続・終章', 413),
            ('“' + passage('続・終章', 361) + '”是你说的吗？', '八千代的回忆叙述', '続・終章', 361),
            ('第一次收到回复的原句是什么？', '八千代的回忆叙述', '続・終章', 334),
            ('你第一次收到网上回复的原文呢？', '八千代的回忆叙述', '続・終章', 334),
            ('第一次叫彩叶老爷爷的原话呢？', '辉夜的台词', '第二章', 245),
            ('十年后彩叶说老爷爷的原话呢？', '彩叶的台词', '新・終章', 34),
            ('第一次听到辉夜这个名字的原话？', '辉夜的台词', '第二章', 465),
            ('辉夜第一次演唱会上台前的手势口诀原文呢？', '辉夜的台词', '第三章', 283),
            ('你和彩叶的暗号的原文？', '辉夜的台词', '第三章', 285),
            ('时间回溯算法那句的原文？', '八千代的回忆叙述', '続・終章', 271),
            ('等了十年那句原话呢？', '彩叶的台词', '新・終章', 23),
            ('你当时说一眨眼那句的原话呢？', '八千代的台词', '新・終章', 25),
            ('门铃响的时候你说的原话？', '八千代的台词', '新・終章', 62),
            ('彩叶说大家是出资人的原话？', '彩叶的台词', '新・終章', 63),
        ]
        with patch('app.ai_assistant._open_chat') as network:
            for question, label, chapter, number in examples:
                with self.subTest(question=question):
                    answer = complete([{'role': 'user', 'content': question}], {})
                    self.assertIn(label, answer)
                    self.assertIn(f'{chapter} · 第 {number} 段', answer)
                    original = next(t['quote'] for s in load_dialogue_examples()['scenes'] if s['chapter'] == chapter
                                    for t in s['turns'] if t['paragraph'] == number)
                    self.assertIn(original, answer)
            network.assert_not_called()

    def test_reunion_uses_the_correct_paragraph_and_form_even_on_an_elliptical_question(self):
        apology = '再见到彩叶的时候，你为什么要说自己搞砸了？'
        crash = '飞船撞上陨石后，你觉得自己搞砸了？'
        with patch('app.ai_assistant._open_chat') as network:
            for prompts, label, number in [
                    ([apology, '那原话呢？'], '八千代的台词', 210),
                    ([apology, '彩叶听完怎么说？', '原句呢？'], '彩叶的台词', 224),
                    ([apology, '她说不会睡吗？', '原话呢？'], '彩叶的台词', 226),
                    ([apology, '她说不会睡吗？', '你后来怎么回答她？', '原话呢？'], '八千代的台词', 227),
                    ([apology, '她听完有什么反应？', '那你怎么回她的？', '原话呢？'], '八千代的台词', 225),
                    ([apology, '什么约定？', '原句呢？'], '八千代的台词', 206),
                    ([apology, '那另一次呢？', '原话呢？'], '八千代的回忆叙述', 273),
                    ([crash, '那原话呢？'], '八千代的回忆叙述', 273),
                    ([crash, '另一处的原文呢？'], '八千代的台词', 210),
                    (['向彩叶道歉时说“搞砸了”的原句？'], '八千代的台词', 210),
                    (['飞船上你觉得“搞砸了”的原句？'], '八千代的回忆叙述', 273)]:
                with self.subTest(prompts=prompts):
                    history = []
                    for prompt in prompts[:-1]:
                        history.extend([dict(role='user', content=prompt), dict(role='assistant', content='虚构回答')])
                    answer = complete(history + [dict(role='user', content=prompts[-1])], {})
                    self.assertIn(label, answer)
                    self.assertIn(f'第 {number} 段', answer)
                    self.assertEqual(answer.count('第 '), 1)
            network.assert_not_called()
        pair = local_quote_reply('“搞砸了”这两处原话呢？')
        self.assertIn('第 273 段', pair)
        self.assertIn('第 210 段', pair)
        self.assertEqual(pair.count('第 '), 2)
        self.assertEqual(local_quote_reply('这句是原话吗？', [dict(role='assistant', content=pair)]), pair)
        self.assertIn('没找到', local_quote_reply('重逢那次你说过“这是我搞砸了的工作”吗？'))
        self.assertEqual(select_dialogue_examples({'_no_private_sources': True}, '搞砸了的原话呢？'), [])
        self.assertNotIn('第 210 段', local_quote_reply('搞砸了的原话呢？', public_only=True))

    def test_verification_never_promotes_a_generated_answer_to_a_quote(self):
        self.assertIn('没找到', local_quote_reply('你说过“我们一块坐飞船去火星”吗？'))
        self.assertIn('没找到', local_quote_reply('你真说过“我想跟你见面”吗？'))
        history = [{'role': 'user', 'content': '你讲讲捕鱼吧。'},
                   {'role': 'assistant', 'content': '我和绳文人一起去捕鱼了。'}]
        self.assertIn('不能当原话', local_quote_reply('这句话真是你说的吗？', history))
        reply = local_quote_reply('那原话呢？', history)
        self.assertIn('第 231 段', reply)
        prompt = messages_for(history + [{'role': 'user', 'content': '那原话呢？'}], {})[0]['content']
        self.assertIn('第 231 段', prompt)
        self.assertNotIn('第 413 段', prompt)
        self.assertIsNone(local_quote_reply('解释一下这段捕鱼的原话为什么好笑', history))
        self.assertIsNone(local_quote_reply('联网搜索一下小说里捕鱼的原文。', history))
        self.assertIsNone(local_quote_reply('讲讲你是怎么捕鱼的。', history))

    def test_local_lookup_does_not_become_the_assistants_speaking_style(self):
        question = '讲到绳文人捕鱼的原话是什么？'
        reference = local_quote_reply(question)
        history = [{'role': 'user', 'content': question},
                   {'role': 'assistant', 'content': reference, 'local_reference': True}]
        before = copy.deepcopy(history)
        switch = messages_for(history + [{'role': 'user', 'content': '明天周几？'}], {})
        self.assertNotIn(reference, [t['content'] for t in switch])
        self.assertNotIn(passage('続・終章', 231), str(switch))
        followup = messages_for(history + [{'role': 'user', 'content': '这句话是什么意思？'}], {})
        self.assertIn(reference, followup[-2]['content'])
        self.assertEqual(followup[-2]['role'], 'user')
        self.assertTrue(all(set(m) == {'role', 'content'} for m in followup))
        self.assertEqual(history, before)

    def test_unrelated_why_and_obsolete_citations_do_not_replay_the_private_quote(self):
        q = '讲到绳文人捕鱼的原话是什么？'
        reference = local_quote_reply(q)
        history = [dict(role='user', content=q), dict(role='assistant', content=reference, local_reference=True)]
        for question in ('为什么你喜欢松饼？', '刚才的电影为什么好笑？', '这段视频为什么好笑？',
                         '这段时间你在想什么？', '你怎么想《Remember》这首歌？', '你怎么理解我们的约定？',
                         '别引用这句话，讲讲你自己的感受。', '我朋友问“这句话是什么意思？”',
                         '这轮别用我的记忆，解释一下这句话。'):
            with self.subTest(q=question):
                sent = messages_for(history + [dict(role='user', content=question)], {})
                self.assertNotIn(passage('続・終章', 231), str(sent))
        for question in ('你为什么这么说？', '这是什么意思？', '你当时是怎么想的？', '解释一下这句话。'):
            with self.subTest(q=question):
                sent = messages_for(history + [dict(role='user', content=question)], {})
                self.assertIn(reference, sent[-2]['content'])
        history[1]['content'] = reference + ' 未核对的附注'
        sent = messages_for(history + [dict(role='user', content='解释一下这句话。')], {})
        self.assertNotIn(reference, str(sent))
        with patch('app.ai_dialogue_examples.load_dialogue_examples', side_effect=AssertionError('private archive')):
            sent = messages_for([dict(role='user', content='这轮别用私人记忆，解释一下绳文人捕鱼的原话。')], {})
        self.assertNotIn('【小说实际对话示例】', str(sent))

    def test_switching_owner_and_public_trial_never_reuse_cached_quotes_or_followups(self):
        shipped = copy.deepcopy(load_dialogue_examples())
        q = '讲到绳文人捕鱼的原话是什么？'
        reply = local_quote_reply(q)
        history = [dict(role='user', content=q), dict(role='assistant', content=reply, local_reference=True),
                   dict(role='user', content='这句话是什么意思？')]
        def includes_reference(prefs):
            return any(reply in turn['content'] for turn in messages_for(history, prefs))

        self.assertIn('第 231 段', reply)
        self.assertTrue(includes_reference({}))
        connection = dict(provider='custom', model='offline', api_key='', endpoint='https://example.test/chat')
        self.assertFalse(includes_reference(Preview.current().preferences(connection)))
        with patch('sys.frozen', True, create=True):
            self.assertEqual(load_dialogue_examples()['scenes'], [])
            self.assertFalse(includes_reference({}))
        self.assertEqual(load_dialogue_examples(), shipped)
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, LOCALAPPDATA=directory), \
                patch('sys._MEIPASS', directory, create=True):
            path = Path(directory) / 'assets/ai' / NOVEL_INDEX[0]
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(shipped), encoding='utf-8')
            with patch('app.ai_author.AuthorLibrary.novel_index', side_effect=AssertionError('author access')):
                self.assertEqual(load_dialogue_examples()['scenes'], [])
                self.assertEqual(dialogue_examples_text({}), '')
                self.assertIn('没有可核对', local_quote_reply(q))
                self.assertFalse(includes_reference({}))
            self.assertFalse((Path(directory) / 'WatchingTogether').exists())
        self.assertEqual(load_dialogue_examples(), shipped)

    def test_only_curated_archive_records_can_provide_source_text(self):
        shipped = copy.deepcopy(load_dialogue_examples())
        archive(self.library, io.BytesIO(b'{}'), NOVEL_INDEX[0], '调研手记')
        archive(self.library, io.BytesIO(b'{}'), 'other.json', NOVEL_INDEX[1])
        self.assertEqual(load_dialogue_examples(), shipped)
        for mutate in (lambda d: d['scenes'][0].pop('turns'),
                       lambda d: d['scenes'][0].update(lead='八千代'),
                       lambda d: d['scenes'][0].update(lead='彩叶'),
                       lambda d: d['scenes'][0].update(form='待核对'),
                       lambda d: d['scenes'][0].update(keywords=['']),
                       lambda d: d['scenes'][0]['turns'][0].update(speaker='叙述者')):
            malformed = copy.deepcopy(shipped)
            mutate(malformed)
            archive(self.library, io.BytesIO(json.dumps(malformed).encode()), *NOVEL_INDEX)
            self.assertIn('暂不可用', dialogue_examples_text({'spoilers': 'allow'}))


if __name__ == '__main__':
    unittest.main()
