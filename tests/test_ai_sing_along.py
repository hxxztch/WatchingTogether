"""What we know about the singer, the audience and this performance."""
import os
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_providers import PROVIDERS


SONG = '我喜欢你唱《Remember》时副歌前的那一拍留白。'
WHY = '你当初是特意空了一拍吗？'
TOGETHER = '我每次都忍不住在那儿接着哼两声。'
PREDICTION = '如果彩叶最喜欢《Remember》里你后来改过的旋律，你会怎么想？'
HISTORY = [(SONG, '我在这里插了一个只有我才知道的暗号。'), (WHY, '小八可说不准呀。')]
JOIN = '他在跟着你唱'
LIKED = '要是彩叶也喜欢这段变奏'


class SingingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for action in (patch.dict(os.environ, LOCALAPPDATA=temp.name, APPDATA=temp.name),
                       patch('app.ai_assistant._open_chat', side_effect=AssertionError('no network')),
                       patch('socket.socket.connect', side_effect=AssertionError('no network'))):
            action.start()
            self.addCleanup(action.stop)

    def hear(self, text, history=(), *, provider='deepseek', preview=True, adjacent=True, gaps=(), flags=None):
        _, url, model = PROVIDERS[provider]
        prefs = dict(provider=provider, endpoint=url, model=model, api_key='', author_notes=False,
                     learning_mode='off', _no_private_sources=True)
        if preview:
            prefs = Preview.current().preferences(prefs)
        growth = GrowthTurn(text, prefs, previous_adjacent=adjacent)
        h = [dict(role=role, content=s) for pair in history for role, s in zip(('user', 'assistant'), pair)]
        if flags:
            h[-1].update(flags)
        result = messages_for(h + [dict(role='user', content=text)], dict(prefs, _growth=growth, _turn_gaps=gaps))
        self.assertIn(text, result[-1]['content'])
        self.scene = growth.references.outlook
        self.recording = growth.recording_check
        self.cue = result[-1]['content'].partition('\n')[2]
        self.system = result[0]['content']
        self.packet = str(result)

    def test_change_from_unknown_performance_to_the_listeners_own_idea(self):
        for preview in (True, False):
            for provider in ('qwen', 'deepseek'):
                with self.subTest(provider=provider, preview=preview):
                    opts = dict(provider=provider, preview=preview)
                    self.hear(WHY, HISTORY[:1], **opts)
                    self.assertTrue(self.recording)
                    self.assertIn('录音细节未知', self.system)
                    self.assertIn('拿不准', self.cue)
                    self.assertNotIn('暗号', self.packet)
                    self.assertIn(SONG, self.packet)
                    self.hear(TOGETHER, HISTORY, **opts)
                    self.assertEqual(self.scene, JOIN)
                    self.assertFalse(self.recording)
                    self.assertIn('想听他怎么唱', self.cue)
                    self.assertIn('没听到', self.cue)
                    self.assertNotIn('录音细节未知', self.system)
                    self.assertNotIn('变奏那首歌', self.system)
                    self.hear(PREDICTION, **opts)
                    self.assertEqual(self.scene, LIKED)
                    self.assertIn('只是他的假设', self.cue)
                    self.assertIn('直接告诉他', self.cue)
                    self.assertNotIn('录音细节未知', self.system)

    def test_a_singer_can_be_curious_without_claiming_a_recording(self):
        for text in ('我每次听你的《Remember》都会跟着唱。', '你唱的歌，我总是忍不住跟着哼。', '你的歌里空了一拍，我就自己接着唱。',
                     '我听你唱《リメンバー》时会自己接下一句。'):
            with self.subTest(text=text):
                self.hear(text)
                self.assertEqual(self.scene, JOIN)
                self.assertIn('不是当初', self.cue)
                self.assertFalse(self.recording)
        for text in ('我总在那儿自己添一句。', '听到那里我会偷偷接上一句。', '我就跟你一起唱啦。'):
            self.hear(text, HISTORY[:1])
            self.assertEqual(self.scene, JOIN, text)

    def test_no_unearned_story_about_why_a_singer_paused(self):
        for text in ('你唱《Remember》时留的那半拍是想让观众接着唱吗？',
                     '《Remember》前面空了两拍，是你专门留给听众的吗？'):
            self.hear(text)
            self.assertTrue(self.recording, text)
            self.assertNotIn(self.scene, (JOIN, LIKED))
        for text in ('是为了等我接下一句吗？', '那一下是故意留给我唱的吗？', '那你是想让大家跟着唱吗？'):
            self.hear(text, HISTORY[:1])
            self.assertTrue(self.recording, text)
            self.assertNotIn('暗号', self.packet)
            self.assertIn(SONG, self.packet)
            self.assertNotIn(self.scene, (JOIN, LIKED))
        self.hear('所以这首歌是写给我的吗？', HISTORY[:1])
        self.assertFalse(self.recording)
        self.assertIn('当年彩叶把歌写给', self.cue)

    def test_no_identification_across_a_gap_or_a_new_take(self):
        for opts in (dict(adjacent=False), dict(preview=False, gaps=(1,)), dict(preview=False, gaps=(2,)),
                     dict(flags=dict(web_search=True)), dict(flags=dict(local_reference=True))):
            self.hear(TOGETHER, HISTORY, **opts)
            self.assertNotEqual(self.scene, JOIN, opts)
        for other in ('我翻唱了《Remember》，副歌前面停顿了一下。', '朋友改编的《Remember》里有一段留白。',
                      '我听了《Remember Me》里面的一段留白。', '他写的《Remember》副歌前空了一拍。',
                      '别提你唱的《Remember》了。', '我刚看完一部电影。'):
            self.hear(TOGETHER, [(other, '小八也喜欢唱《Remember》。')])
            self.assertNotEqual(self.scene, JOIN, other)
            self.hear('是为了等我接下一句吗？', [(other, '不清楚呀。')])
            self.assertFalse(self.recording, other)
        self.hear(TOGETHER, HISTORY[:1] + [('我去做晚饭了。', '好呀。')])
        self.assertNotEqual(self.scene, JOIN)

    def test_mentioning_a_song_does_not_make_every_pause_or_every_voice_hers(self):
        for q in ('你是在等我跟你去吃宵夜吗？', '我刚才故意停了一拍，你会怪我吗？', '我在跳舞的时候故意停了一下。',
                  '有一段旋律我跟着哼的时候总会慢半拍。', '我自己唱《Remember》都快唱腻了。',
                  '我刚听到你跟着唱。', '我在外面听见有人跟着唱。', '老师让我跟着唱。', '我给你唱一句新歌。',
                  '我唱的是自己写的那首。', '我最近跟着唱歌总是跑调。', '我试着接下一句，结果破音了。'):
            with self.subTest(q=q):
                self.hear(q, HISTORY[:1])
                self.assertFalse(self.recording)
                self.assertNotIn(self.scene, (JOIN, LIKED))

    def test_ordinary_requests_other_actors_and_real_information_stay_separate(self):
        for q in ('我从不跟着你唱。', '我朋友听到那里会跟着唱。', '我想听你唱。', '我给你唱一段别的吧。',
                  '你听见我唱了吗？', '你能告诉我怎么唱这首歌吗？', '我听《晚潮》时也爱跟着唱。', '如果我跟着唱呢？',
                  '我没有接着唱。', '“我跟着你唱”怎么翻译？', '搜一下《Remember》的作曲人。', '你要不要跟我一起唱？',
                  '如果彩叶喜欢我改的版本呢？', '彩叶最喜欢你后来改过的哪一句？', '如果彩叶喜欢你改的地图呢？'):
            with self.subTest(q=q):
                self.hear(q, HISTORY[:1])
                self.assertNotIn(self.scene, (JOIN, LIKED))
                self.assertFalse(self.recording)
        self.hear('要是彩叶刚好喜欢你后来改的那段呢？', HISTORY[:1])
        self.assertEqual(self.scene, LIKED)
        self.hear('要是彩叶刚好喜欢你后来改的那段呢？')
        self.assertNotEqual(self.scene, LIKED)
