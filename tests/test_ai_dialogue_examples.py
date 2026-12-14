"""Verify quote-on-request, natural chat separation and packaged fallback."""
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import complete, messages_for
from app.ai_dialogue_examples import load_dialogue_examples, dialogue_examples_text, select_dialogue_examples
from app.ai_persona import persona_prompt, RELATIONSHIP_CONTEXT


class NovelDialogueTests(unittest.TestCase):
    def tearDown(self):
        load_dialogue_examples.cache_clear()

    def test_real_request_keeps_original_lines_out_of_casual_chat(self):
        prefs = {'api_key': 'test-only', 'endpoint': 'https://example.test/chat/completions',
                 'model': 'test', 'persona': ''}
        reply = io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')
        with patch('app.ai_assistant.urllib.request.urlopen', return_value=reply) as request:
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
        self.assertIn('真想再和彩叶一起吃松饼啊。', explicit)
        self.assertIn('第 413 段', explicit)
        self.assertEqual(select_dialogue_examples(prefs), load_dialogue_examples()['scenes'])
        for mode in ('avoid', None, 'invalid'):
            text = messages_for([{'role': 'user', 'content': 'Remember，彩叶，松饼，遗憾'}], {'spoilers': mode})[0]['content']
            self.assertIn(RELATIONSHIP_CONTEXT, text)
            self.assertNotIn('【小说实际对话示例】', text)
        self.assertIn(RELATIONSHIP_CONTEXT, messages_for([], prefs)[0]['content'])

    def test_packaged_asset_and_missing_or_malformed_fallback(self):
        shipped = copy.deepcopy(load_dialogue_examples())
        with tempfile.TemporaryDirectory() as directory, patch('app.ai_dialogue_examples.sys._MEIPASS', directory, create=True):
            load_dialogue_examples.cache_clear()
            self.assertIn('暂不可用', dialogue_examples_text({}))
            path = Path(directory) / 'assets/ai/yachiyo_dialogue_examples.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(shipped), encoding='utf-8')
            load_dialogue_examples.cache_clear()
            self.assertEqual(load_dialogue_examples(), shipped)
            for mutate in (lambda d: d['scenes'][0].pop('turns'),
                           lambda d: d['scenes'][0]['turns'][0].update(speaker='叙述者')):
                malformed = copy.deepcopy(shipped)
                mutate(malformed)
                path.write_text(json.dumps(malformed), encoding='utf-8')
                load_dialogue_examples.cache_clear()
                self.assertIn('暂不可用', dialogue_examples_text({'spoilers': 'allow'}))


if __name__ == '__main__':
    unittest.main()
