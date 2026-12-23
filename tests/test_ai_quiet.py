"""The same break can mean a little time, quiet company or the end of a subject."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_memory_store import MemoryStore
from app.ai_persona import quiet_guidance
from app.ai_providers import PROVIDERS
from app.ai_reply import reply_interruption
from app.ai_turn import active_request, current_topic, topic_transition


def pair(q, a, **flags):
    return [dict(role='user', content=q), dict(role='assistant', content=a, **flags)]


BEFORE = pair('给我讲讲《纸风车》里的小猫。', '那只猫还戴着护目镜呢。你猜它想去哪儿？')
MOMENTS = {
    '他想安静一会儿': ('小八，让我静一静吧。', '我不想再说话了。', '我想先一个人待会儿。', '我先不想聊。',
                 '我今天有点累，能先让我安静一会儿吗？', '我想静静，别问我为什么。'),
    '他想先停一下': ('等我一下。', '小八，能给我一点时间吗？', '我想先静一静，等我一会儿。'),
    '他想让你陪一会儿': ('陪着我就好。', '小八，你愿意陪我待会儿吗？', '你陪我一会儿，什么都不用说。',
                  '我现在不想说话，你能安安静静陪我坐会儿吗？', '你不用说话，陪着我就好。'),
    '他想安静听你说': ('我不太想说话，你说，我听。', '你说话我听着。', '我想听你说说话。', '我有点累，想听你说。'),
}
DONE = ('不用继续了。', '小八，先别继续了。', '你不用再继续讲了。', '今天就讲到这儿吧。',
        '我们先说到这里吧。', '能不能先不说了？', '我不想再听了。')


class QuietConversation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for cm in (patch.dict(os.environ, LOCALAPPDATA=tmp.name, APPDATA=tmp.name),
                   patch('socket.socket.connect', side_effect=AssertionError('offline')),
                   patch('app.ai_assistant._open_chat', side_effect=AssertionError('offline'))):
            cm.start()
            self.addCleanup(cm.stop)
        self.db = MemoryStore(Path(tmp.name) / 'chat.db', codec=lambda raw, **kw: raw)

    def packet(self, q, history=BEFORE, *, preview=False, provider='deepseek', adjacent=True, gaps=()):
        _, endpoint, model = PROVIDERS[provider]
        prefs = dict(provider=provider, endpoint=endpoint, model=model, api_key='', author_notes=False,
                     learning_mode='auto', _no_private_sources=True)
        if preview:
            prefs = Preview.current().preferences(prefs)
        growth = GrowthTurn(q, prefs, store=self.db, previous_adjacent=adjacent)
        original = list(map(dict, history))
        packet = messages_for(history + [dict(role='user', content=q)], dict(prefs, _growth=growth, _turn_gaps=gaps))
        self.assertEqual(original, history)
        self.assertIn(q, packet[-1]['content'])
        self.growth = growth
        self.text = '\n'.join(line['content'] for line in packet)
        return packet[-1]['content'].partition('\n')[2]

    def test_a_question_from_her_does_not_assign_the_next_turn(self):
        for preview in (False, True):
            for provider in ('deepseek', 'qwen'):
                for cue, requests in MOMENTS.items():
                    for q in requests:
                        with self.subTest(q=q, provider=provider, preview=preview):
                            answer = self.packet(q, preview=preview, provider=provider)
                            self.assertIn(cue, answer)
                            self.assertNotIn('你刚问过他了', answer)
                            self.assertIn('护目镜', self.text)
                            self.assertFalse(self.growth.ask or self.growth.proposals)
                            self.assertFalse(self.growth.references.knowledge)
                            self.assertFalse(topic_transition(q))

    def test_requests_for_company_or_a_voice_can_follow_without_a_comma(self):
        for join in ('', ' ', '　', '，'):
            for opening, next_part, cue in (
                    ('我不想说话', '你能陪我一会儿吗？', '他想让你陪一会儿'),
                    ('我现在不太想开口', '你说' + join + '我听。', '他想安静听你说'),
                    ('我不想说话', '你说，我听。', '他想安静听你说'),
                    ('我有点累', '想听你说说话。', '他想安静听你说'),
                    ('我想先静一静', '等我一下。', '他想先停一下'),
                    ('我不太想说话', '别问我为什么。', '他想安静一会儿')):
                q = opening + join + next_part
                with self.subTest(q=q):
                    self.assertIn(cue, self.packet(q))
                    self.assertIn('护目镜', self.text)
                    self.assertFalse(topic_transition(q))
                    self.assertFalse(self.growth.proposals)

    def test_new_request_right_after_a_stop_keeps_only_the_new_subject(self):
        for join in ('', ' ', '　', '，'):
            for stop, tail, cue in (
                    ('你不用继续了', '讲讲月读为什么像松饼。', ''),
                    ('先别继续了', '明天见。', '他准备走了'),
                    ('不用再讲了', '陪我一会儿。', '他想让你陪一会儿'),
                    ('这事先不聊了', '今晚吃点什么？', '只接最后')):
                q = stop + join + tail
                with self.subTest(q=q):
                    self.assertEqual(topic_transition(q), 'stop')
                    self.assertEqual(active_request(q), tail)
                    self.assertEqual(reply_interruption(q), 'change')
                    answer = self.packet(q)
                    self.assertNotIn('护目镜', self.text)
                    if cue:
                        self.assertIn(cue, answer)
                    else:
                        self.assertIn('松饼与共同经历', self.growth.references.knowledge)
        for q in ('算了换个话题吧。', '我没说完。算了 换个话题吧。'):
            self.assertEqual(topic_transition(q), 'next')
            self.packet(q)
            self.assertNotIn('护目镜', self.text)

    def test_the_listener_can_still_have_something_to_say(self):
        for join in ('', ' ', '　', '，'):
            with self.subTest(join=join):
                q = '算了' + join + '反正也没人听我说话'
                self.assertIn('这句你听到了', self.packet(q))
                self.assertIn('护目镜', self.text)
                self.assertFalse(topic_transition(q))
                for start, end in (('唉' + join + '好累', '不过还没下班呢。'),
                                   ('还在加班', '我真的累了。')):
                    self.assertIn('他累了还在工作', self.packet(start + join + end))
        for q in ('我好累但是他还没下班', '我好累刚下班。', '她说我好累不过还在工作。'):
            self.assertNotIn('他累了还在工作', self.packet(q))

    def test_joined_words_in_a_line_or_a_title_do_not_change_topic(self):
        for q in ('他跟我说不用继续了明天见。', '她说，先别继续了明天见。', '你不用继续了明天见这句台词怎么翻译？',
                  '如果不用说了陪我一会儿就好', '你觉得《这事不聊了今晚吃什么》好听吗？',
                  '“我不想说话你陪我一会儿”这句该怎么接？', '我不想说话剧里的台词。',
                  '我想静静等我一下的这段歌是她唱的。', '我在想一个人待着会不会更好。',
                  '我不想说话你接着忙吧。', '不用继续了这句话听起来很生硬吗？'):
            with self.subTest(q=q):
                self.assertFalse(topic_transition(q))
                self.assertFalse(quiet_guidance(q))
                self.assertNotEqual(reply_interruption(q), 'stop')

    def test_closing_a_topic_drops_it_and_does_not_reveal_a_pending_answer(self):
        for q in DONE:
            with self.subTest(q=q):
                self.assertEqual(topic_transition(q), 'stop')
                self.assertEqual(reply_interruption(q), 'stop')
                self.assertIn('把他刚叫停的话题放下', self.packet(q))
                self.assertNotIn('护目镜', self.text)
                self.assertNotIn('《纸风车》', self.text)
                self.assertFalse(self.growth.ask or self.growth.proposals)
        for q in ('你不用说话，陪我一会儿。', '我想静一静。', '我不想说话，你说我听。'):
            self.assertEqual(reply_interruption(q), 'change')
        self.assertEqual(reply_interruption('停一下。'), 'stop')

    def test_the_new_request_in_the_same_message_still_matters(self):
        q = '你不用继续了，讲讲月读为什么像松饼。'
        self.assertEqual(reply_interruption(q), 'change')
        self.assertEqual(active_request(q), '讲讲月读为什么像松饼。')
        self.assertNotIn('刚叫停', self.packet(q))
        self.assertNotIn('护目镜', self.text)
        self.assertIn('松饼与共同经历', self.growth.references.knowledge)
        self.assertIn('他准备走了', self.packet('先别继续了，明天见。'))
        self.assertIn('他想让你陪一会儿', self.packet('你不用讲了，陪我一会儿。'))
        self.assertIn('他来听你讲这首歌', self.packet('我想静静，还是给我讲讲《Remember》吧。'))

    def test_asking_to_hear_her_after_a_pause_is_local_to_two_adjacent_turns(self):
        h = BEFORE + pair('我想静一静。', '好呀。')
        q = '你说点什么吧。'
        self.assertIn('他想安静听你说', self.packet(q, h))
        self.assertNotIn('他想安静听你说', self.packet(q, h, adjacent=False))
        self.assertNotIn('他想安静听你说', self.packet(q, h, gaps=(2,)))
        self.assertNotIn('他想安静听你说', self.packet(q, h + pair('今天吃了蛋糕。', '草莓味的吗？')))
        for kind in ('web_search', 'local_reference'):
            self.assertNotIn('他想安静听你说', self.packet(q, pair('我想静一静。', '示例', **{kind: True})))

    def test_reports_examples_song_names_and_media_controls_are_not_requests_for_a_break(self):
        for q in ('“不用继续了”这句日语怎么讲？', '我问她，能陪我一会儿吗？', '我跟他说，不用继续了。',
                  '如果我说，不用讲了。', '她对我说，陪我一会儿。', '他想静一静。', '我刚才说，不用讲了。',
                  '我想静静，静静是我朋友。', '你说，静静是谁？', '我在练一句台词，不用继续了。',
                  '我喜欢的歌叫《我想静一静》。', '我只是举个例子，别继续了。', '我问他们，能不能陪我一会儿。',
                  '说到这里，我想起来了。', '你不想说话了吗？', '别继续播放这个视频。', '停一下视频。', '暂停一下。'):
            with self.subTest(q=q):
                self.assertFalse(quiet_guidance(q))
                self.assertFalse(topic_transition(q))
                h = BEFORE + [dict(role='user', content=q)]
                self.assertEqual(current_topic(h), h)
                self.assertNotEqual(reply_interruption(q), 'stop')
