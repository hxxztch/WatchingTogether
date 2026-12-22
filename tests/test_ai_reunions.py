"""Local cues for mutual affection. No saved notes, API calls or relationship inference."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_memory_store import MemoryStore
from app.ai_providers import profile
from app.ai_reunions import reunion


ASK = '小八，这几天有没有想我呀？'
OFFER = '好吧，是我先想你了。'
GOODBYE = '我要先去睡觉啦，晚安。'
RETURN = '诶'  # A fresh interjection alone must not imply a continuing scene.
UP = '小八，睡着没有？'
BACK = '我突然发现，忘了跟你道一声晚安了。'


def pair(question, answer, **flags):
    return [dict(role='user', content=question), dict(role='assistant', content=answer, **flags)]


class Reunions(unittest.TestCase):
    def test_a_user_can_choose_when_to_get_serious(self):
        for text in (ASK, '想我了没？', '你有没有想起过我呀？', '嘿，你是不是偷偷想我了？', '你会想我吗？'):
            with self.subTest(text=text):
                self.assertEqual(reunion(text), 'tease')
                self.assertEqual(reunion(text, [text]), 'honest')
                self.assertEqual(reunion(text, [OFFER]), 'honest')
        for text in ('你真的会想我吗？', '认真跟我说，你想不想我？', '说真的，小八你会想我吗？'):
            self.assertEqual(reunion(text), 'serious')
        for text in ('别逗我了。', '你别逗我了。', '认真点！', '不许反问。'):
            self.assertEqual(reunion(text, [ASK]), 'serious')
            self.assertFalse(reunion(text))

    def test_the_first_disclosure_and_the_unanswered_question(self):
        for text in (OFFER, '我先想你的呀。', '我也很想你。', '因为我有一点点想你呀。', '其实我也惦记你。'):
            self.assertEqual(reunion(text), 'disclosed')
            self.assertEqual(reunion(text, [ASK]), 'unexpected')
            for again in ('所以呢？', '小八，你呢？', '那你呢？', '我都说了，轮到你啦。'):
                self.assertEqual(reunion(again, [ASK, text]), 'honest')
                self.assertFalse(reunion(again, [ASK, '我刚去倒水了。']))
        self.assertEqual(reunion('我先想的啦。', [ASK]), 'unexpected')
        self.assertEqual(reunion('那你呢？', [ASK, '我先想的啦。']), 'honest')
        self.assertFalse(reunion('那你呢？', ['我先想的啦。']))

    def test_question_not_assent_and_other_speakers(self):
        for text in ('我想你了？', '我想你了吗', '我想你是误会了。', '我想你应该看看这个。', '你想我做什么？',
                     '我想你先说。', '其实我想你帮我搜一下。', '我才没有想你。', '小八还想念彩叶吗？',
                     '想念一个人该怎么说？', '我一听到这首歌就会想起你。', '《有点想你》是谁唱的？',
                     '我在写歌词，“我也想你了”这句怎么样？', '她问我想不想你。', '你想我在这里等多久？',
                     '他跟我说“想你了”。', '你想我了才怪。', '我想你了才怪。', '“我想你”用日语怎么说？',
                     '我想你现在就播放这首歌。', '我想你以后叫我老板。', '你觉得我会想你吗？', '我想你了能告诉你吗？'):
            with self.subTest(text=text):
                self.assertFalse(reunion(text))
                self.assertFalse(reunion('所以呢？', [text]))

    def test_use_her_actual_reply_only_to_interpret_a_follow_up(self):
        admitted = '嗯，小八也有一点点想你噢。'
        self.assertEqual(reunion('所以呢？', [OFFER], admitted), 'already')
        self.assertEqual(reunion('只有一点点吗？', [ASK], admitted), 'degree')
        for other in ('小八有点困。', '我想你误会了。', '你希望我说“我也想你”？', '你也有点想我吗？',
                      '我没有想你。', '我有点想你帮我挑一部。'):
            self.assertFalse(reunion('只有一点点吗？', [ASK], other))
        self.assertFalse(reunion('所以呢？', ['我刚下车。'], admitted))
        for switch in ('今天晚上吃什么？', '对了，你今天有作业吗？', '你喜欢《猫头鹰》吗？', '我们来聊电影吧。'):
            self.assertFalse(reunion('那你呢？', [OFFER], admitted + '\n' + switch))
            self.assertFalse(reunion('就一点点吗？', [ASK], admitted + switch))

    def test_wordplay_is_local_to_a_personal_exchange(self):
        for text in ('你有没有亿点点想我？', '我有亿点点想你哦。', '小八是不是想我亿点点呀？'):
            self.assertEqual(reunion(text), 'pun')
        for text in ('这一场有一亿点播放量。', '亿点点是什么意思？', '我有亿点点喜欢这首歌。', '是有亿点点累。'):
            self.assertFalse(reunion(text))

    def test_returning_after_goodnight(self):
        for end in (GOODBYE, '晚安，小八。', '我要睡觉了。', '小八，我先睡啦。'):
            with self.subTest(end=end):
                self.assertEqual(reunion(UP, [end]), 'back')
                for words in (BACK, '刚才忘记跟你说明天见了。', '我还没说晚安呢。'):
                    self.assertEqual(reunion(words, [end]), 'forgot')
                    self.assertEqual(reunion(words, [end, UP]), 'forgot')
                    self.assertFalse(reunion(words, [end, RETURN]))
                self.assertFalse(reunion('我忘了交作业了。', [end, UP]))
                self.assertFalse(reunion('我想问问你为什么不睡觉？', [end]))
        for line in ('我朋友要睡觉了。', '我让你早点睡。', '角色最后说晚安。', '我刚才本来想说晚安。', '晚安？'):
            self.assertFalse(reunion(UP, [line]))


class LocalContext(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for context in (patch.dict(os.environ, LOCALAPPDATA=temp.name, APPDATA=temp.name),
                        patch('socket.socket.connect', side_effect=AssertionError('Offline test')),
                        patch('app.ai_assistant._open_chat', side_effect=AssertionError('Offline test'))):
            context.start()
            self.addCleanup(context.stop)
        self.store = MemoryStore(Path(temp.name) / 'profile.db', codec=lambda data, **kw: data)

    def packet(self, q, h, gap=False, gaps=(), preview=True):
        prefs = dict(profile({}), author_notes=False, learning_mode='auto', _no_private_sources=True)
        if preview:
            prefs = Preview.current().preferences(prefs)
        turn = GrowthTurn(q, prefs, store=self.store, previous_adjacent=not gap)
        ms = messages_for(h + [dict(role='user', content=q)], dict(prefs, _growth=turn, _turn_gaps=gaps))
        self.turn = turn
        self.cue = ms[-1]['content'].partition('\n')[2]
        return turn.references.outlook

    def test_no_affection_stored_as_a_fact_or_habit(self):
        h = []
        for q, a, target in ((ASK, '怎么突然来问我呀？', '偷偷来问你想不想他'),
                            (OFFER, '你今天倒挺坦率的。', '这次倒是他先承认了'),
                            ('小八，你呢？', '我也有一点点想你呀。', '轮到小八说真心话')):
            self.assertEqual(self.packet(q, h, preview=False), target)
            self.assertFalse(self.turn.ask)
            self.assertFalse(self.turn.proposals)
            self.assertFalse(self.turn.commit())
            h += pair(q, a)
        self.assertFalse(self.store.records())

    def test_a_gap_search_or_local_reference_breaks_the_chain(self):
        direct = pair(OFFER, '怎么这么干脆就说出来了？')
        reply = '那你呢？'
        for preview in (True, False):
            self.assertEqual(self.packet(reply, direct, preview=preview), '轮到小八说真心话')
            self.assertFalse(self.packet(reply, direct, gap=True, preview=preview))
            self.assertFalse(self.packet(reply, [], preview=preview))
            self.assertFalse(self.packet(reply, direct + pair('晚饭我吃了鸡蛋。', '味道怎么样？'), preview=preview))
            for source in ('web_search', 'local_reference'):
                self.assertFalse(self.packet(reply, pair(OFFER, '知道啦。', **{source: True}), preview=preview))
        self.assertFalse(self.packet(reply, direct, gaps=(1,), preview=False))

    def test_delivery_does_not_invent_a_follow_up_or_recipe(self):
        actual = self.packet('就一点点吗？', pair(ASK, '小八也有一点点想你啦。'))
        self.assertEqual(actual, '就这么一点点吗')
        self.assertIn('你自己刚用过的说法', self.cue)
        self.assertEqual(self.packet(BACK, pair(GOODBYE, '晚安。') + pair(UP, '嗯，我还在。')), '专门回来补的一句')
        self.assertIn('不趁机另开话题', self.cue)
        self.assertFalse(self.packet('那你呢？', pair(OFFER, '嗯，今天晚饭你吃了什么呀？')))
