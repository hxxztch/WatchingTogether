"""Listening to a live voice, hearing a story and naming a song are distinct requests."""
from copy import deepcopy
import os
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_song_request import song_request
from app.ai_trial import trial_route


class SongRequestTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        for cm in (patch.dict(os.environ, LOCALAPPDATA=work.name, APPDATA=work.name),
                   patch('socket.socket.connect', side_effect=AssertionError('offline')),
                   patch('app.ai_assistant._open_chat', side_effect=AssertionError('offline'))):
            cm.start()
            self.addCleanup(cm.stop)

    def packet(self, q, prior=(), *, preview=False, adjacent=True, gaps=()):
        p = dict(provider='custom', model='', endpoint='', api_key='', learning_mode='off',
                 author_notes=False, _no_private_sources=True, _turn_gaps=gaps)
        if preview:
            p = Preview.current().preferences(p)
        history = [entry for before, after in prior for entry in
                   (dict(role='user', content=before), dict(role='assistant', content=after))]
        history.append(dict(role='user', content=q))
        before = deepcopy(history)
        turn = GrowthTurn(q, p, previous_adjacent=adjacent)
        packet = messages_for(history, dict(p, _growth=turn))
        self.assertEqual(history, before)
        self.assertIn(q, packet[-1]['content'])
        self.scene = turn.references.outlook
        self.cue = packet[-1]['content'].partition('\n')[2]
        self.public = packet[0]['content']
        self.notes = packet[1]['content']
        return packet

    def test_singing_is_not_an_instruction_to_tell_the_story(self):
        for preview in (False, True):
            for q, title in (('小八，今晚想听你唱歌。', '听众想听你唱'),
                             ('月见八千代，我想听你唱《Remember》。', '点了一首歌'),
                             ('可以给我哼一小段吗？', '听众想听你唱'),
                             ('我好累，给我唱支歌吧。', '累的时候想听你唱'),
                             ('我想听你唱歌，又怕你累。', '还在替你操心'),
                             ('你会唱歌吗？', '小八会唱歌吗'),
                             ('我想听歌。', '这会儿想听歌'),
                             ('你能直接发语音吗？', '想听到你的声音')):
                with self.subTest(q=q, preview=preview):
                    self.assertEqual(trial_route(q, [], False, '').kind, 'chat')
                    self.packet(q, preview=preview)
                    self.assertEqual(self.scene, title)
                    self.assertIn('这会儿只能打字', self.public)
                    if title in ('听众想听你唱', '点了一首歌', '还在替你操心', '累的时候想听你唱'):
                        self.assertIn('没发出歌声', self.cue)
                    self.assertNotIn('对方想听你讲', self.cue)
                    self.assertNotIn('分别后彩叶通过手镯', self.notes)

    def test_do_not_offer_a_performance_for_a_compliment_or_story(self):
        self.packet('小八，我好喜欢听你唱歌。')
        self.assertIn('夸奖', self.cue)
        self.assertNotIn('没发出歌声', self.cue)
        self.packet('想听你讲讲你唱《Remember》那天的事。')
        self.assertIn('他来听你讲这首歌', self.cue)
        self.assertNotIn('没发出歌声', self.cue)
        self.assertEqual(trial_route('小八，帮我联网查一下《Remember》的制作名单', [], False, '').kind, 'search')

    def test_someone_elses_speech_an_objection_and_a_title_are_not_orders(self):
        for q in ('我想听你唱歌的故事。', '我好喜欢听你唱歌。', '我来给你唱首歌。', '你想听我唱一首吗？',
                  '我不想听你唱歌。', '我想听你唱歌，可是现在不想听了。', '我想听你唱首歌，不用现在。',
                  '哼，你都不来陪我。', '唱过《Remember》吗？', '你给谁唱过？', '你唱这首歌的时候在想谁？',
                  '朋友说“想听你唱歌”。', '《唱首歌给我听》好看吗？', '帮我翻译“给我唱首歌”。',
                  '我点了一首《纸船》。', '你听见我发的语音了吗？', '我想听《Remember》的作曲信息。',
                  '可以给我写首歌吗？', '帮我播放《纸船》', '我听过《Remember》', '《听你唱歌》'):
            with self.subTest(question=q):
                self.assertFalse(song_request(q))
                self.packet(q)
                self.assertNotIn('没发出歌声', self.cue)

    def test_only_a_shared_exchange_allows_a_short_answer(self):
        request = ('小八，我想听你唱一首歌。', '那你想听哪一首呀？')
        for answer, expected in (('那我想听《纸船》。', '他刚报了歌名'), ('那你来选吧。', '这一首交给你选')):
            self.packet(answer, [request])
            self.assertEqual(self.scene, expected)
            for change in ({'adjacent': False}, {'gaps': (1,)}):
                self.packet(answer, [request], **change)
                self.assertNotEqual(self.scene, expected)
        for prior in ([], [('我想去看电影。', '那你想听哪一首呢？')],
                      [('我想听歌。', '我刚问他“你想听哪一首？”')],
                      [('我想听歌。', '那你想听哪首？算了，下次吧。')],
                      [('我想听歌。', '我也好喜欢听歌。')], [request, ('吃晚饭了吗？', '吃过啦。')]):
            self.packet('《Remember》吧。', prior)
            self.assertNotIn('没发出歌声', self.cue)

    def test_an_offer_is_not_a_request_and_a_delay_creates_no_promise(self):
        for q in ('换我唱给你听好吗？', '小八，你想听我唱《Remember》吗？', '我要是给你唱歌呢？'):
            self.packet(q)
            if '要是' in q:
                self.assertNotEqual(self.scene, '这次他想唱给你听')
                continue
            self.assertEqual(self.scene, '这次他想唱给你听')
            self.assertIn('没听见他的歌声', self.cue)
            self.assertNotIn('对方想听你讲', self.cue)
        self.packet('我唱《喜欢你》。')
        self.assertNotEqual(self.scene, '这次他想唱给你听')
        self.packet('想听你唱歌，不用现在。')
        self.assertEqual(self.scene, '他想留到下次听')
        self.assertIn('别约定时间', self.cue)

    def test_no_comma_is_needed_for_an_invitation_or_a_change_of_timing(self):
        for gap in ('', ' ', '　', '，', '。'):
            for lead, tail, scene in (
                    ('我睡不着', '能给我哼几句吗？', '累的时候想听你唱'),
                    ('我有点累', '你可以给我唱一首吗？', '累的时候想听你唱'),
                    ('我好困', '想听你哼一小段。', '累的时候想听你唱'),
                    ('我想听你唱歌', '不用现在。', '他想留到下次听'),
                    ('我想听你唱《Remember》', '但不是现在。', '他想留到下次听'),
                    ('想听你唱歌', '你不用现在就唱。', '他想留到下次听')):
                q = lead + gap + tail
                with self.subTest(q=q):
                    self.packet(q)
                    self.assertEqual(self.scene, scene)
                    self.assertEqual(trial_route(q, [], False, '').kind, 'chat')
                    if '下次' in scene:
                        self.assertIn('别约定时间', self.cue)
        for q in ('我睡不着唱歌。', '我好累唱一首。', '他睡不着能给我哼几句吗？',
                  '“我想听你唱歌不用现在”这句话能改改吗？', '我好困只能唱几句给你听。', '我想听歌但不是现在。'):
            self.packet(q)
            self.assertNotIn(self.scene, ('累的时候想听你唱', '他想留到下次听'))
        self.packet('我想听你唱《不用现在》。')
        self.assertEqual(self.scene, '点了一首歌')

    def test_silence_refers_only_to_a_nearby_audio_request(self):
        prior = [('给我唱首歌吧。', '我唱给你听呀。')]
        self.packet('我怎么没听到？', prior)
        self.assertEqual(self.scene, '刚才没有发出声音')
        self.assertIn('没有发送音频', self.cue)
        for change in ({'adjacent': False}, {'gaps': (1,)}):
            self.packet('我怎么没听到？', prior, **change)
            self.assertNotEqual(self.scene, '刚才没有发出声音')
        self.packet('我怎么没听到？', [('刚才是谁按门铃？', '谁呀？')])
        self.assertNotEqual(self.scene, '刚才没有发出声音')

    def test_the_song_is_special_without_making_the_listener_iroha(self):
        self.packet('我想听小八唱《Remember》。')
        self.assertIn('当初是彩叶想把这首歌唱给你', self.public)
        self.assertNotIn('分别后彩叶通过手镯', self.notes)
        self.packet('你现在能唱给我听吗？', [('愿意跟我讲讲《Remember》吗？', '那时候，彩叶想送我一首歌。')])
        self.assertEqual(self.scene, '刚说到的那首歌')
        self.assertIn('别再问他想听哪首', self.cue)
        for prior in ('我朋友写了首歌，也叫《Remember》。', '我自己写了一首《Remember》。',
                      '我昨天看了部电影《Remember》。'):
            self.packet('唱给我听吗？', [(prior, '咦，也叫这个呀？')])
            self.assertNotIn('当初是彩叶想把这首歌唱给你', self.public)
            self.assertNotIn('分别后彩叶通过手镯', self.notes)
        for other in ('《Remember Me》', '《夜里的歌》', '《你想睡了吗》'):
            self.packet('能给我唱一首' + other + '吗？')
            self.assertEqual(self.scene, '点了一首歌')
            self.assertNotIn('当初是彩叶想把这首歌唱给你', self.public)
