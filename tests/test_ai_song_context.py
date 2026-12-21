"""Trace who used the song, which song it was, and what is being asked now."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from app.ai_assistant import messages_for
from app.ai_growth import GrowthTurn
from app.ai_memory_store import MemoryStore
from app.ai_perspective import song_user
from app.ai_story import names_remember, song_followup
from app.ai_trial import shared_history, trial_route


HEARD = '我刚在听《Remember》呢。'
ALARM = '我把《Remember》设成闹钟了。'
OWN = '他把你的歌用在了自己的生活里'
OTHER = '他在讲别人怎么用这首歌'
SONG = 'Remember与彩叶的歌'


class SongContextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = MemoryStore(Path(tmp.name) / 'learning.db')

    def turn(self, question, prior='', reply='那早起成功了没？', *, boundary='', adjacent=True, **prefs):
        prefs.update(learning_mode='auto', author_notes=False)
        growth = GrowthTurn(question, prefs, store=self.store, previous_adjacent=adjacent)
        history = shared_history([(prior, reply)]) if prior else []
        if boundary:
            history[-1][boundary] = True
        history.append(dict(role='user', content=question))
        before = deepcopy(history)
        packet = messages_for(history, dict(prefs, _growth=growth))
        self.assertEqual(before, history)
        self.assertIn(question, packet[-1]['content'])
        return packet, growth

    def test_daily_subject_is_not_a_new_preference_or_shared_event(self):
        for q, prior, who in [
                ('我室友把《Remember》当成来电铃声，我现在都不敢给他打电话。', '', OTHER),
                ('同事把它设成起床铃，后来就没早到过。', HEARD, OTHER),
                ('室友把你的歌做成了起床铃，结果天天睡过头。', '', OTHER),
                ('我妹妹把《Remember》拿来当闹钟，结果我一次也没听到。', '', OTHER),
                ('这首歌我拿来刷牙计时。', HEARD, OWN),
                ('我刚把《Remember》当彩铃，每次都想等它响完。', '', OWN),
                ('后来我把它剪成上课铃了。', HEARD, OWN),
                ('朋友把这首歌当闹钟，他说一听就想睡回去。', HEARD, OTHER)]:
            with self.subTest(q=q):
                packet, growth = self.turn(q, prior)
                cue = packet[-1]['content']
                self.assertIn(who, cue)
                self.assertNotIn(OTHER if who == OWN else OWN, cue)
                self.assertEqual(bool(growth.references.outlook), who == OWN)
                self.assertFalse(growth.references.knowledge)
                self.assertNotIn('变奏', str(packet))
                self.assertFalse(growth.proposals or growth.ask)
                growth.commit()
        self.assertFalse(self.store.records())

    def test_only_an_adjacent_listener_can_establish_the_song(self):
        q = '我把它改成来电铃声了。'
        for prior in ('你猜我在听什么。', '不是《Remember》，是另一首。', '你唱歌的时候紧张吗？',
                      '我在听《Remember Me》。', '我昨天听了朋友翻唱的《Remember》。',
                      '我在听《Remember》和《雨声》。', '他说“我喜欢《Remember》”。', ''):
            with self.subTest(prior=prior):
                packet, growth = self.turn(q, prior, '你听的是《Remember》吧。')
                self.assertNotIn(OWN, packet[-1]['content'])
                self.assertFalse(growth.references.outlook)
        for meta in (dict(_turn_gaps={1}), dict(adjacent=False), dict(boundary='local_reference'),
                     dict(boundary='web_search')):
            for text in (q, '朋友把它设成了闹钟。'):
                with self.subTest(meta=meta, q=text):
                    packet, growth = self.turn(text, HEARD, **meta)
                    self.assertFalse(growth.references.outlook)
                    self.assertNotIn(OWN, packet[-1]['content'])
                    self.assertNotIn(OTHER, packet[-1]['content'])
        self.assertEqual(song_user(q, [HEARD]), 'listener')

    def test_mixed_requests_select_the_asked_piece_of_history(self):
        for provider in ('qwen', 'deepseek'):
            for q, prior in [('我没拿《Remember》当闹钟，我想问彩叶什么时候写的？', ''),
                             ('《リメンバー》是彩葉什么时候写的？', ''),
                             ('我把这首歌设成手机铃声了。我是想问她什么时候写的？', HEARD)]:
                with self.subTest(q=q, provider=provider):
                    packet, growth = self.turn(q, prior, provider=provider)
                    self.assertEqual(list(growth.references.knowledge), [SONG])
                    self.assertIn('一起写歌的那段时间', packet[-1]['content'])
                    self.assertIn('一句话说清是哪会儿', packet[-1]['content'])
                    self.assertNotIn('分清一起写歌', packet[-1]['content'])
                    self.assertIn('帮她填过词', packet[0]['content'])
                    self.assertIn('分别后彩叶通过手镯', packet[0]['content'])
                    self.assertNotIn('变奏无数次', str(packet))
                    self.assertNotIn('yuigot', str(packet))
                    self.assertFalse(growth.references.outlook or growth.proposals)
        for q in ('不是说我的闹钟，我只是想知道这歌是谁写的。', '那你知道这首歌是谁写的吗？',
                  '没拿它当闹钟，我就想知道这首歌最初是谁写的。'):
            packet, growth = self.turn(q, ALARM)
            self.assertIn('父亲写到一半', packet[-1]['content'])
            self.assertNotIn('听完他的回答', str(packet))
            self.assertNotIn('yuigot', str(packet))
            for prior in ('', '我才听完《雨声》。', '我把《Remember Me》设成闹钟了。'):
                _, growth = self.turn(q, prior, '我在唱《Remember》呢。')
                self.assertNotIn(SONG, growth.references.knowledge)

    def test_specific_date_and_general_timing_are_different_questions(self):
        for text in ('那是彩叶哪天写的？', '彩叶是哪一年写好的？', '彩叶是哪天写好的？'):
            with self.subTest(text=text):
                packet, _ = self.turn(text, HEARD)
                self.assertIn('具体日期没把握', packet[-1]['content'])
                self.assertIn('分别后彩叶通过手镯', packet[0]['content'])
                self.assertNotIn('一句话说清是哪会儿', packet[-1]['content'])
        for text in ('请完整解释《Remember》的创作时间线。', '《Remember》现实中谁作词作曲？'):
            packet, _ = self.turn(text)
            self.assertNotIn('一句话说清是哪会儿', packet[-1]['content'])
            self.assertNotIn('具体日期没把握', packet[-1]['content'])

    def test_recording_cue_may_point_to_the_listener_only_when_they_supplied_a_detail(self):
        packet, _ = self.turn('你录《Remember》的时候在想什么？')
        self.assertIn('已知结论是无法确认', packet[-1]['content'])
        self.assertNotIn('用他提过的那一处', packet[-1]['content'])
        for q, prior in (('最后那次录了几遍？', '昨天我又听了《Remember》，那个尾音我反复听了好多次。'),
                         ('那一声是你故意留的吗？', '《Remember》副歌里好像藏了一声笑，我一直在听。')):
            packet, growth = self.turn(q, prior, '我录了三遍。')
            self.assertIn('已知结论是无法确认', packet[-1]['content'])
            self.assertIn('用他提过的那一处', packet[-1]['content'])
            self.assertIn('别把问句再念一遍', packet[-1]['content'])
            self.assertIn(prior, str(packet))
            self.assertNotIn('我录了三遍', str(packet))
            self.assertFalse(growth.references.knowledge or growth.proposals)

    def test_fact_check_never_uses_an_imagined_recording_or_a_cover(self):
        for sound in ('喘气', '吸气', '换气', '呼吸声'):
            q = f'最后那次{sound}是你故意留的吗？'
            prior = '把《Remember》最后那声换气截成来电铃声了。'
            packet, growth = self.turn(q, prior, '那声是我故意留的。')
            self.assertIn('录音细节未知', packet[0]['content'])
            self.assertIn('听众此前的说法', str(packet))
            self.assertNotIn('那声是我故意留的。', str(packet))
            self.assertFalse(growth.references.outlook or growth.proposals)
            for other in ('我在听室友翻唱《Remember》，里面那声换气好明显。',
                          '听《Remember Me》时，我很喜欢最后的换气。'):
                packet, _ = self.turn(q, other)
                self.assertNotIn('听众此前的说法', str(packet))

    def test_titles_rejected_uses_and_tools_are_not_song_sharing(self):
        self.assertTrue(names_remember('我喜欢《リメンバー》。'))
        for other in ('Remember Me的歌词', '听Remembering', '《Remember Again》', '《Remember》和《雨声》'):
            self.assertFalse(names_remember(other))
        for q in ('假如我把它剪成上课铃，你会笑吗？', '我把《Remember Me》当闹钟了。',
                  '把“我把它当闹钟了”翻成日语。', '朋友把它当闹钟，到底是谁写的？',
                  '我把它设成了闹钟，帮我改一下。', '朋友把自己翻唱的《Remember》当闹钟了。'):
            self.assertFalse(song_user(q, [HEARD]))
        for q in ('我知道《Remember》是谁写的。', '她问我这歌是谁写的？', '我把别的歌当闹钟，彩叶什么时候写的？',
                  '请翻译“我只是想知道这首歌是谁写的。”', '别说这首歌是谁写的。'):
            self.assertFalse(song_followup(q))
        q = '室友把《Remember》当了闹钟。现实中谁作曲？'
        packet, _ = self.turn(q)
        self.assertIn('yuigot', packet[0]['content'])
        self.assertNotIn(OTHER, packet[-1]['content'])
        self.assertEqual(trial_route('搜一下《Remember》的制作团队', [], False, '').kind, 'search')
