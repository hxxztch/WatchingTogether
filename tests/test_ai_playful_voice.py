"""A challenge to Yachiyo and someone else's result need different reactions."""
import os
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_knowledge import load_knowledge
from app.ai_learning import proposals_for
from app.ai_perspective import match_perspective
from app.ai_providers import PROVIDERS


CHALLENGE = '向小八下战书'
REMATCH = '要不要再比一局'
LISTENER = '好玩和不甘心可以同时有'


class PlayfulVoiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for guard in (patch.dict(os.environ, LOCALAPPDATA=tmp.name, APPDATA=tmp.name),
                      patch('socket.socket.connect', side_effect=AssertionError('offline test')),
                      patch('app.ai_assistant._open_chat', side_effect=AssertionError('offline test'))):
            guard.start()
            self.addCleanup(guard.stop)

    def hear(self, text, *, previous=(), preview=True, provider='qwen'):
        _, url, model = PROVIDERS[provider]
        prefs = dict(provider=provider, api_key='', model=model, endpoint=url, author_notes=False,
                     _no_private_sources=True, learning_mode='off')
        if preview:
            prefs = Preview.current().preferences(prefs)
        growth = GrowthTurn(text, prefs)
        history = [dict(role=role, content=s) for pair in previous for role, s in zip(('user', 'assistant'), pair)]
        msg = messages_for(history + [dict(role='user', content=text)], dict(prefs, _growth=growth))
        self.assertIn(text, msg[-1]['content'])
        self.cue = msg[-1]['content'].partition('\n')[2]
        self.system = msg[0]['content']
        self.scene = growth.references.outlook
        if self.scene in (CHALLENGE, REMATCH):
            self.assertNotIn('他讲自己的事', self.cue)

    def test_challenge_and_result_are_different_in_both_modes(self):
        for provider in ('qwen', 'deepseek'):
            for preview in (True, False):
                with self.subTest(provider=provider, preview=preview):
                    options = dict(provider=provider, preview=preview)
                    self.hear('小八，这次你可赢不了我啦！', **options)
                    self.assertEqual(self.scene, CHALLENGE)
                    self.assertIn('还没分出输赢', self.cue)
                    self.assertIn('好胜', self.system)
                    self.hear('你这局赢了，还想再比一次吗？', **options)
                    self.assertEqual(self.scene, REMATCH)
                    self.assertIn('先答你还想不想比', self.cue)
                    self.assertNotIn('还没分出输赢', self.cue)
                    self.hear('刚打了一局，差一分就赢了。', **options)
                    self.assertEqual(self.scene, LISTENER)

    def test_a_boast_never_confirms_a_result_or_makes_a_plan(self):
        for text in ('你输定了！', '小八肯定比不过我。', '我敢说你赢不了她。', '跟我比，你可赢不了。', '八千代，这局我一定能赢你！'):
            with self.subTest(text=text):
                self.hear(text)
                self.assertEqual(self.scene, CHALLENGE)
                self.assertIn('别编比分', self.cue)
                self.assertFalse(proposals_for(text))

    def test_she_is_the_one_being_asked(self):
        for text in ('小八，刚才那局你输了，要不要再来一局？', '你这把输了，想再来吗？', '这局你赢了，还比不比？', '小八，刚刚是你输了，还玩吗？'):
            with self.subTest(text=text):
                self.hear(text)
                self.assertEqual(self.scene, REMATCH)
                self.assertIn('只按他说的结果', self.cue)
                self.assertIsNone(match_perspective(load_knowledge(), text))

    def test_limits_quotations_and_owners(self):
        for text in ('《你输定了》有几集？', '把“你输定了”翻译成日语。', '你输定了是什么意思？',
                     '他对我说你输定了。', '写一句你赢不了我的台词。', '我在玩游戏，你觉得能不能赢？',
                     '这局你赢了，我不玩了。', '小八，你比不过我妹妹吗？', '小八，你赢不了我？', '我这局赢了，我还想再来。', '如果你输定了怎么办？',
                     '比赛的奖品我肯定赢不了。', '你这局赢了吗？', '我玩游戏输了，想再来一局。', '我真的很怕输。'):
            with self.subTest(text=text):
                self.hear(text)
                self.assertNotIn(self.scene, (CHALLENGE, REMATCH))
                self.assertNotIn('先答你还想不想比', self.cue)
        self.hear('我这把赢了，你还敢跟我比吗？')
        self.assertEqual(self.scene, REMATCH)
        self.assertIn('没说谁输', self.cue)
        self.hear('我玩游戏差一分就赢了，可我不玩了。')
        self.assertIn('不拉他再来一局', self.cue)
        self.hear('你这局赢了，我不玩了。')
        self.assertNotEqual(self.scene, LISTENER)
        self.hear('我刚跟你讲过，今天这局我赢了！')
        self.assertNotIn(self.scene, (CHALLENGE, REMATCH))

    def test_surprise_has_a_voice_without_demanding_an_explanation(self):
        self.hear('我为了一个音效改了一晚。')
        self.assertIn('反复打磨', self.cue)
        self.assertIn('直接说你佩服', self.cue)
        self.assertIn('真想听答案', self.system)
        self.assertIn('认错', self.system)
        self.hear('它只有翻过来才会响。', previous=[('我做了个书签。', '有什么特别的地方呀？')])
        self.assertIn('别接着采访', self.cue)
        self.assertIn('刚明白', self.cue)
        self.hear('你来问我一个问题吧。')
        self.assertNotIn('别接着采访', self.cue)
