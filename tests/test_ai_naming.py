"""A request for a shorter nickname must not change future reply length."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_growth import GrowthTurn
from app.ai_memory_store import MemoryStore
from app.ai_naming import naming_turn, shorter_name_at
from app.ai_providers import profile
from app.ai_trial import shared_history
from app.ai_voice import session_changes


ASK = '你给它们起个名字吧。'
NAME = '那就叫它们「橘子小分队」吧。'
SHORT = '再短一点。'
TAKE = '行，就叫这个。'
SUGGESTION = [(ASK, NAME)]
INCIDENT = SUGGESTION + [(SHORT, '就叫“橘队”吧。')]


class NamingTests(unittest.TestCase):
    def packet(self, question, prior, *, adjacent=True, gaps=(), mode='off', store=None):
        prefs = dict(profile({}), learning_mode=mode)
        self.turn = GrowthTurn(question, prefs, store=store, previous_adjacent=adjacent)
        history = shared_history(prior) + [dict(role='user', content=question)]
        self.messages = messages_for(history, dict(prefs, _growth=self.turn, _turn_gaps=gaps))
        return self.messages[-1]['content']

    def data(self):
        self.assertEqual(len(self.messages), 4)
        self.assertIn('仅作数据', self.messages[2]['content'])
        return json.loads(self.messages[2]['content'].split('\n', 1)[1])

    def test_changing_the_name_carries_only_the_last_proposal(self):
        for answer in (NAME, '橘子小分队。', '小路锥，就叫它“橘子小分队”吧。'):
            cue = self.packet(SHORT, [(ASK, answer)])
            self.assertIn('名字缩短', cue)
            self.assertEqual(self.data(), {'你刚提议的名字': '橘子小分队'})
            self.assertNotIn('橘子小分队', self.messages[0]['content'] + cue)
            self.assertNotIn('喜欢一次只听一句', cue)
        self.assertIn('他想用你提议的名字', self.packet(TAKE, INCIDENT))
        self.assertEqual(self.data(), {'你刚提议的名字': '橘队'})
        self.assertNotIn('橘子小分队', str(self.messages))
        self.assertIn('一个字的名字', self.packet('这个名字再短点。', [('给这只猫取个外号。', '橘。')]))
        self.assertIn('名字缩短', self.packet('小八，这个名字再短点。', SUGGESTION))
        self.assertNotIn('名字缩短', self.packet('小八这个名字再短点。', SUGGESTION))

    def test_no_new_habit_in_this_chat_or_later_turns(self):
        self.assertNotIn('brief', session_changes(shared_history(INCIDENT)))
        self.assertNotIn('喜欢一次只听一句', self.packet('你平时喜欢什么？', INCIDENT))
        for opts in (dict(gaps=(1,)), dict(adjacent=False)):
            self.assertNotIn('名字缩短', self.packet(SHORT, SUGGESTION, **opts))
            self.assertIn('喜欢一次只听一句', self.messages[-1]['content'])
        self.assertTrue(session_changes(shared_history([('以后简短一点。', '嗯。'), *INCIDENT]))['brief'])
        self.assertTrue(session_changes(shared_history([('说个故事吧。', NAME), (SHORT, '好。')]))['brief'])
        self.assertTrue(session_changes(shared_history([('以后简短一点.', '嗯。')]))['brief'])
        self.assertNotIn('brief', session_changes(shared_history([*SUGGESTION, ('再短一点.', '橘。')])))

    def test_an_explicit_preference_still_works_in_auto_and_review(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, LOCALAPPDATA=folder, APPDATA=folder):
            for mode in ('auto', 'review'):
                db = MemoryStore(Path(folder) / (mode + '.db'), codec=lambda b, **kwargs: b)
                self.assertIn('名字缩短', self.packet(SHORT, SUGGESTION, store=db, mode=mode))
                self.assertFalse(self.turn.ask)
                self.assertFalse(self.turn.proposals)
                self.turn.commit()
                self.assertFalse(db.snapshot().rows)
                self.assertNotIn('名字缩短', self.packet('以后简短一点。', SUGGESTION, store=db, mode=mode))
                self.assertEqual([p.key for p in self.turn.proposals], ['brief'])
                self.turn.commit()
                self.assertEqual([r.key for r in db.snapshot().rows], ['brief'])

    def test_uncertain_multiple_quoted_and_non_chat_turns_do_not_trigger_it(self):
        for answer in ('好。', '你喜欢什么？', '“小白”或者“小黑”。', '我还没想好。', '那就叫“橘队」吧。',
                       '不行。', '我还在想。', '让我再想想。', '我想不出来。'):
            self.assertFalse(naming_turn(SHORT, [ASK], [answer])[0], answer)
        for question in ('以后短一点。', '你说话再短一点。', '再短一点这句话怎么翻译？', '“再短一点。”'):
            self.assertFalse(naming_turn(question, [ASK], [NAME])[0])
        for flag in ('local_reference', 'web_search'):
            history = shared_history(INCIDENT)
            history[1][flag] = True
            self.assertFalse(shorter_name_at(history, 2))
            self.assertTrue(session_changes(history)['brief'])
        self.assertNotIn('他想用你提议的名字', self.packet(TAKE, INCIDENT, gaps=(1,)))
        self.assertNotIn('名字缩短', self.packet(SHORT, [('给我取个名字吧。', NAME)]))
