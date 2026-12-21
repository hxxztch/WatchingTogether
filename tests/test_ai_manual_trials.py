"""Offline only. The historical research files and provider accounts are not used."""
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for

with patch.object(sys, 'path', [str(Path(__file__).parent), *sys.path]):
    from manual import evaluate_yachiyo_persona as persona, evaluate_yachiyo_relationships as relations
    from manual import yachiyo_public_trial as trial


class PublicComparisons(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        transport = dict(provider='custom', api_key='unit-only', model='unit', endpoint='https://example.test/mock',
                         persona='私人设定标记', user_name='私人昵称标记', memory='记忆标记',
                         author_notes=True, learning_mode='auto')
        stack.enter_context(patch.object(trial.config, 'load', return_value={}))
        stack.enter_context(patch.object(trial, 'profile', return_value=transport))
        stack.enter_context(patch('app.ai_growth.MemoryStore', side_effect=AssertionError('private book')))
        stack.enter_context(patch('app.ai_assistant.trial_notes', side_effect=AssertionError('private notes')))
        stack.enter_context(patch('app.ai_assistant.search', return_value=SimpleNamespace(text='公开信息', sources=[])))
        stack.enter_context(patch('socket.socket.connect', side_effect=AssertionError('network')))
        stack.enter_context(patch.object(persona, 'load_dialogue_examples', return_value={'scenes': []}))
        self.sent = []
        stack.enter_context(patch('app.ai_assistant._open_chat', side_effect=self.intercept))
        stack.enter_context(redirect_stdout(io.StringIO()))
        self.prefs = trial.public_preferences()

    def intercept(self, request, **kwargs):
        self.sent.append(json.loads(request.data)['messages'])
        return io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')

    def old(self, question, heading):
        system = '原有设定\n【小说实际对话示例】\n引文标记\n' + heading + '\n以前的节奏'
        return [{'role': 'system', 'content': system},
                {'role': 'user', 'content': trial._BLANK + json.dumps(trial._FIELDS)},
                {'role': 'user', 'content': question}]

    def test_clean_copy_or_refuse_unknown_shape(self):
        question = '你想吃什么？'
        fresh = messages_for([dict(role='user', content=question)], self.prefs)
        self.assertEqual(trial.public_snapshot(question, fresh), (fresh, False))
        for heading in ('【本轮回复节奏】', '【这一句怎么接】'):
            archived = self.old(question, heading)
            before = deepcopy(archived)
            cleaned, removed = trial.public_snapshot(question, archived)
            self.assertTrue(removed)
            self.assertEqual(archived, before)
            self.assertNotIn('引文标记', str(cleaned))
            self.assertIn('以前的节奏', str(cleaned))
            wrong = deepcopy(archived)
            wrong[1]['content'] = trial._BLANK + json.dumps({**trial._FIELDS, '用户希望的称呼': '私人昵称标记'})
            for row in (wrong, archived + fresh, archived[1:], self.old(question, '未知分隔'),
                        self.old(question, heading + heading), self.old('另一个问题', heading)):
                with self.assertRaises(ValueError):
                    trial.public_snapshot(question, row)
        self.assertFalse(self.sent)

    def test_manual_entry_points_send_only_public_turns_and_flag_edited_comparisons(self):
        q = '我喜欢你唱的《Remember》'
        for module, heading, destination in ((persona, '【这一句怎么接】', 'application-comparison.json'),
                                              (relations, '【本轮回复节奏】', 'comparison.json')):
            before = self.old(q, heading)
            invalid = deepcopy(before)
            invalid[1]['content'] = trial._BLANK + json.dumps({**trial._FIELDS, '用户主动保存的记忆': '记忆标记'})
            cases = [dict(id=str(i), question=q, spoilers='allow', messages=m)
                     for i, m in enumerate((before, invalid))]
            source = self.root / 'before-prompts.json'
            raw = json.dumps(cases).encode()
            source.write_bytes(raw)
            self.sent.clear()
            with patch.object(module, 'OUT', self.root), patch.object(sys, 'argv', ['unit', '--stage', 'compare']):
                module.main()
            records = json.loads((self.root / destination).read_text(encoding='utf-8'))
            old = [r for r in records if r['arm'] == 'before']
            self.assertTrue(old[0]['excluded_novel_examples'])
            self.assertEqual(old[1]['error'], 'ValueError')
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(sum('以前的节奏' in str(packet) for packet in self.sent), 1)
            self.assertGreater(len(self.sent), 1)
            for word in ('引文标记', '私人设定标记', '私人昵称标记', '记忆标记', '<yachiyo_note>'):
                self.assertNotIn(word, str(self.sent))
                self.assertNotIn(word, str(records))

    def test_relationship_snapshot_is_a_public_dry_run(self):
        with patch.object(relations, 'OUT', self.root), patch.object(sys, 'argv', ['unit', '--stage', 'snapshot']):
            relations.main()
        rows = json.loads((self.root / 'before-prompts.json').read_text(encoding='utf-8'))
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(trial.public_snapshot(row['question'], row['messages']), (row['messages'], False))
        self.assertFalse(self.sent)
