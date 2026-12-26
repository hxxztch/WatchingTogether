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
from app.ai_persona import personal_idea, quiet_guidance
from app.ai_providers import PROVIDERS
from app.ai_reply import continue_reply, reply_interruption
from app.ai_trial import trial_route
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

    def test_who_could_speak_uses_only_the_adjacent_story(self):
        first = '我想听你讲讲海边那个孩子的事。'
        second = '你们那时候能聊天吗？'
        third = '所以，是谁说不出话？'
        wrong = '那个孩子不会说话，我递给他一支笔。'
        start = pair(first, wrong)
        prior = start + pair(second, '我俩在写信。')
        for preview in (False, True):
            for q, history in [(first, []), (second, start), (third, prior)]:
                with self.subTest(q=q, preview=preview):
                    hint = self.packet(q, history, preview=preview)
                    self.assertEqual(('每天来海边的孩子',), self.growth.references.knowledge)
                    self.assertIn('你当时听得懂那孩子的话', hint)
                    self.assertNotIn(wrong, self.text)
                    self.assertFalse(self.growth.proposals)
        for history, flags in [(prior, dict(adjacent=False)), (prior, dict(gaps=(1,))),
                               (start + pair('我同桌也遇到了一个孩子。', '嗯。'), {}),
                               (pair(first, '结果', web_search=True), {})]:
            self.assertNotIn('你当时听得懂那孩子的话', self.packet(third, history, **flags))
        for q in ('我想听你讲讲我写的海边那个孩子。', '说说我朋友认识的海边那个孩子吧。'):
            self.packet(q, [])
            self.assertNotIn('每天来海边的孩子', self.growth.references.knowledge)

    def test_ending_a_subject_returning_and_saying_goodnight_are_not_invites(self):
        history = pair('明天我跟同桌去看展。', '我也跟你去海边好不好？')
        for cue, messages in (
                ('道个别', ('今天先聊到这儿，晚安。', '那就到这里，晚安小八。', '我先睡了。')),
                ('欢迎他回来', ('小八，我回来啦。', '我终于回来了！', '我回来咯。')),
                ('不需要重头再听', ('我没想让你再从头讲一遍啦。', '你先别从头讲了。')),
                ('他要先忙自己的事', ('我准备去收拾书包了。先别问我要带什么。', '我得去忙了，先别问我。')),
                ('把他刚叫停的话题放下', ('先到这里吧。', '今天就到这儿。')),
                ('这次由你开头', ('先说点轻松的吧。', '想换一件开心点的事。'))):
            for q in messages:
                with self.subTest(q=q):
                    self.assertIn(cue, self.packet(q, history))
                    self.assertNotIn('我也跟你去海边', self.text)
                    self.assertFalse(self.growth.references.knowledge)
                    self.assertFalse(self.growth.proposals)
        for q in ('我回来了，接着讲。', '我回来了，谁还没到？', '这首歌叫《我回来了》。',
                  '同学发来“我回来啦”。', '如果我说“先到这里吧”，你会怎样？', '你和谁说过晚安？',
                  '我先到这里等你。', '我刚打完一局，差一分就赢了，今天就到这儿吧。'):
            hint = self.packet(q, history)
            self.assertNotIn('他准备走了', hint)
            self.assertNotIn('欢迎他回来', hint)
            self.assertNotIn('把他刚叫停的话题放下', hint)

    def test_an_end_drops_the_story_but_a_pause_with_a_request_can_continue(self):
        first = pair('我想听你讲讲海边那个孩子。', '我当时还说不出话。')
        self.assertEqual('stop', topic_transition('先到这里吧。'))
        self.assertEqual('', topic_transition('我先到这里等人，你们一会儿再来。'))
        self.assertIn('别猜故事', self.packet('接着说。', first + pair('先到这里吧。', '好。')))
        self.assertIn('他还想听你讲', self.packet('我回来了，接着讲。', first + pair('等我一下。', '好。')))
        self.assertEqual(self.growth.references.knowledge, ('每天来海边的孩子',))

    def test_only_both_name_questions_together_identify_the_pair(self):
        nickname = pair('你小时候给彩叶起过什么外号？', '外婆。')
        name = pair('辉夜这个名字是谁给你取的？', '我取的。')
        for history in (nickname + name, name + nickname):
            self.assertIn('我小时候叫辉夜，彩叶的外号叫老爷爷', self.packet('这两个我总是搞混。', history))
            self.assertNotIn('外婆。', self.text)
        for history in (name, nickname, nickname + pair('我新写了一首歌。', '嗯。'), nickname + nickname):
            self.assertNotIn('两个称呼弄混', self.packet('我又记反了。', history))

    def test_a_new_song_needs_clarification_before_continuing_the_flight(self):
        ask = '说起来，彩叶把那首歌唱给你以后呢？'
        self.assertIn('航行事故', self.packet(ask, []))
        back = pair(ask, '出事了，我落在了八千年前的地球。')
        self.assertIn('变奏了无数次', self.packet('后来呢？', back))
        then = pair('后来呢？', '我把歌变奏了好多回。')
        self.assertIn('笑着唱完了歌', self.packet('再后来呢？', back + then))
        for other in ('我也写了首歌，也叫《Remember》。', '我朋友刚刚唱了《远岸》。'):
            source = pair(other, '要我听听吗？')
            for q, prev in ((ask, []), ('后来呢？', back), ('再后来呢？', back + then)):
                self.assertIn('先问他指的是哪一首', self.packet(q, source + prev))
                self.assertFalse(self.growth.references.knowledge)
        for q in ('如果彩叶把那首歌唱给你以后呢？', '同桌问“彩叶把那首歌唱给你以后呢？”',
                  '别讲彩叶把那首歌唱给你以后的事了。', '彩叶把《远岸》唱给你以后呢？'):
            self.assertNotIn('分清谁做了什么', self.packet(q, []))

    def test_accepting_an_offer_uses_only_the_last_visible_question(self):
        source = '讲讲《Remember》的故事吧。'
        history = pair(source, '那时候我还是辉夜。你还想听吗？')
        for provider in ('qwen', 'deepseek'):
            for preview in (True, False):
                for q in ('嗯', '好呀！', '小八，嗯嗯，好啊', '想！', '可以呀。', '想听！', '当然想听啦', '你说吧。'):
                    with self.subTest(provider=provider, preview=preview, q=q):
                        self.assertIn('接着上次停下的地方', self.packet(q, history, preview=preview, provider=provider))
                        self.assertEqual(self.growth.references.knowledge, ('Remember与彩叶的歌',))
                        self.assertFalse(self.growth.ask or self.growth.proposals)
        for answer in ('你还想听吗？', '要我接着说吗？', '那你还想继续听吗', '想听我讲下去吗?',
                       '这个故事还没讲完呢，还想听吗？', '那会儿我还在海边呢,要我接着讲吗？'):
            for q, cue in (('嗯？', '带着疑问'), ('小八，啊?', '带着疑问'), ('先不了，谢谢。', '婉拒'),
                            ('不用啦', '婉拒'), ('不想。', '婉拒'), ('不听了，谢谢你。', '婉拒')):
                with self.subTest(answer=answer, q=q):
                    self.assertIn(cue, self.packet(q, pair(source, answer)))
                    self.assertFalse(self.growth.references.knowledge)
                    self.assertFalse(self.growth.proposals or self.growth.ask)

    def test_after_an_offer_advance_only_within_the_named_story(self):
        first = pair('能讲讲《Remember》的故事吗？', '那时候彩叶把歌唱给了我。你还想听吗？')
        pause = pair('等我一下。', '嗯。')
        for preview in (False, True):
            cue = self.packet('好呀！', first, preview=preview)
            self.assertIn('你意外到了八千年前的地球', cue)
            self.assertNotIn('变奏了无数次', cue)
            for wait in ([], pause):
                second = pair('好呀！', '飞船出了点事，我就这么回到了八千年前。还多了个虚构的同伴。')
                cue = self.packet('再后来呢？', first + second + wait, preview=preview)
                self.assertIn('你的出道曲', cue)
                self.assertNotIn('你意外到了八千年前的地球', cue)
                self.assertNotIn('虚构的同伴', cue)
                self.assertFalse(self.growth.proposals or self.growth.ask)
                self.assertNotIn('你的出道曲', self.packet('再后来呢？', first + second + wait, gaps=(1,)))
                third = pair('后来呢？', '这首歌后来成了我的出道曲。')
                self.assertIn('笑着唱完', self.packet('再后来呢？', first + second + wait + third, preview=preview))
                self.assertNotIn('笑着唱完', self.packet('接着讲吧。', first + second + wait + third, gaps=(2,)))
                interrupted = pair('我去给猫送饭了。', '那首歌是我的出道曲。')
                self.assertNotIn('笑着唱完', self.packet('再后来呢？', first + second + interrupted, preview=preview))
            self.assertIn('笑着唱完', self.packet('嗯', pair('讲讲《Remember》的故事吧。',
                                                         '后来那首歌就成了我的出道曲。你还想听吗？')))
            shore = pair('讲讲你的八千年吧。', '我跟绳文人一起捕鱼。还想听吗？')
            self.assertIn('没煮就通红', self.packet('想听！', shore))
            self.assertIn('大鲶鱼', self.packet('后来呢？', shore + pair('好呀！', '我想把那只大虾做成寿司。')))
            self.assertNotIn('大鲶鱼', self.packet('后来呢？', shore + pair('好呀！', '我学会了捕鱼。')))

    def test_explicit_subjects_survive_a_short_story_prompt(self):
        for question, reply, detail in (
                ('讲讲你在海边碰见的那个孩子吧。', '他天天来海边。', '你自己没法顺畅地发出声音'),
                ('给我讲讲小时候你给彩叶起外号的事。', '那会儿我刚到她家。', '你给彩叶起了个外号'),
                ('讲讲第一次启动实验的事吧。', '彩叶觉得十年很久。', '先等不及的却是你自己'),
                ('你能讲讲你是怎么回到八千年前的吗？', '我想赶紧见到彩叶。', '负责这个算法的就是你自己')):
            with self.subTest(question=question):
                cue = self.packet('想听呀。', pair(question, reply + '还想听吗？'))
                self.assertIn(detail, cue)
                self.assertEqual(self.text.count(detail), 2)
                self.assertFalse(self.growth.proposals or self.growth.ask)

    def test_clarifying_the_same_question_preserves_the_story(self):
        source = '能讲讲《Remember》的故事吗？'
        invitation = '我听到彩叶的歌了。你还想听吗？'
        for again in ('想听吗？', '我是问你还想听吗？', '我是说，你还想听我讲下去吗？',
                      '我刚才是想问你，你还想听这个故事吗？'):
            turns = pair(source, invitation) + pair('嗯？', again)
            for q in ('嗯！', '小八，好呀。', '当然想听啦'):
                with self.subTest(q=q, again=again):
                    self.assertIn('返程发生了航行事故', self.packet(q, turns))
                    self.assertFalse(self.growth.ask or self.growth.proposals)
            self.assertIn('婉拒', self.packet('先不了，谢谢。', turns))
            self.assertFalse(self.growth.references.knowledge)
            cue = self.packet('嗯？', turns)
            self.assertIn('用一句陈述句解释', cue)
            self.assertNotIn('只用一句简短的问句', cue)
            third = pair('想听！', '飞船出事，我到了八千年前的地球。')
            self.assertIn('变奏了无数次', self.packet('后来呢？', turns + third))
            for gap in (1, 2, 3):
                self.assertNotIn('变奏了无数次', self.packet('后来呢？', turns + third, gaps=(gap,)))

    def test_a_repeat_does_not_recover_an_unrelated_offer(self):
        source = '讲讲你的八千年吧。'
        invitation = '我会捕鱼了。还想听吗？'
        direct = pair(source, invitation)
        repeated = pair('嗯？', '还想听吗？')
        for prior, opts in ((direct + repeated, dict(adjacent=False)),
                            (direct + repeated, dict(gaps=(1,))),
                            (direct + repeated, dict(gaps=(2,))),
                            (pair(source, invitation, web_search=True) + repeated, {}),
                            (pair(source, invitation, local_reference=True) + repeated, {}),
                            (pair(source, '要我陪你坐会儿吗？') + repeated, {}),
                            (direct + pair('我没吃饭。', '还想听吗？'), {}),
                            (direct + pair('嗯？', '改讲另一件事。还想听吗？'), {}),
                            (direct + pair('嗯？', '她问你还想听吗？'), {}),
                            (direct + pair('嗯？', '要不要听听我的建议？'), {})):
            with self.subTest(prior=prior, opts=opts):
                self.assertNotIn('没煮就通红', self.packet('好呀！', prior, **opts))
                self.assertFalse(self.growth.references.knowledge)
        difficulty = pair('约好一起看电影，可我赶不上开场了。', '要不要我帮你想个办法？')
        offer = pair('啊？', '你想听我的建议吗？')
        self.assertIn('跟约好的人说会迟到', self.packet('你说吧。', difficulty + offer))
        self.assertNotIn('跟约好的人说会迟到', self.packet('你说吧。', difficulty + offer, gaps=(1,)))

    def test_an_assent_can_bridge_the_next_followup_only_for_a_story(self):
        source = '你能给我讲讲你的八千年吗？'
        story = pair(source, '那时我总待在海边。你还想听吗？')
        pause = pair('等我一下。', '好呀。')
        for reply in ('嗯', '想听呀。', '小八，好啊！'):
            middle = pair(reply, '我学会了捕鱼。')
            for turns in (story + middle, story + middle + pause, story + pair(reply, '学会捕鱼了。还想听吗？')):
                for next_q in ('接着说吧。', '后来呢？', '小八，然后呢？'):
                    with self.subTest(next_q=next_q, reply=reply, turns=len(turns)):
                        self.assertIn('他还想听你讲', self.packet(next_q, turns))
                        self.assertEqual(self.growth.references.knowledge, ('一讲就停不下来的捕鱼故事',))
                        self.assertFalse(self.growth.proposals or self.growth.ask)
            for turns, opts in ((story + middle, dict(gaps=(1,))), (story + middle + pause, dict(gaps=(2,))),
                                (story + middle, dict(adjacent=False)), (story + pair('嗯？', '我是说，后面还有。'), {}),
                                (pair(source, '我陪你坐会儿吗？') + middle, {}),
                                (pair(source, '她问你还想听吗？') + middle, {}),
                                (pair(source, '你还想听吗？', web_search=True) + middle, {}),
                                (story + pair('不了。', '好。'), {}), (story + pair('我先说件事。', '嗯。'), {})):
                self.packet('接着讲吧。', turns, **opts)
                self.assertNotIn('一讲就停不下来的捕鱼故事', self.growth.references.knowledge)
        for q in ('想听。', '你讲吧。', '不听了。'):
            self.assertNotIn('愿意让你陪', self.packet(q, pair('有点累。', '要我陪你待会儿吗？')))

    def test_one_syllable_different_offers(self):
        for offer, expected in (('要我陪你坐会儿吗？', '愿意让你陪'),
                                  ('想跟我说说吗？', '你是听的人'), ('你愿意讲给我听吗？', '你是听的人'),
                                ('要不要我帮你想个办法？', '愿意听你出主意')):
            h = pair('我刚忙完。', offer)
            for q in ('嗯', '好呀'):
                self.assertIn(expected, self.packet(q, h))
                self.assertFalse(self.growth.proposals or self.growth.ask)
            self.assertIn('婉拒', self.packet('先不用。', h))
            self.assertNotIn(expected, self.packet('嗯？', h))
            self.assertNotIn(expected, self.packet('好呀，不过我先去睡了。', h))

    def test_assent_cannot_cross_a_gap_or_come_from_a_quoted_question(self):
        source, offer = '讲讲你的八千年吧。', '你还想听吗？'
        h = pair(source, offer)
        self.assertIn('别人问他的话', self.packet('嗯', pair(source, '她问你还想听吗？')))
        self.assertNotIn('别人问他的话', self.packet('嗯', pair(source, '她问你还想听吗？'), gaps=(1,)))
        company = pair(source, '要我陪你坐会儿吗？') + pair('好呀。', '嗯，我在。')
        self.assertIn('别猜故事', self.packet('接着讲吧。', company))
        self.assertFalse(self.growth.references.knowledge)
        for turns, opts in ((h, dict(adjacent=False)), (h, dict(gaps=(1,))),
                            (pair(source, offer, web_search=True), {}),
                            (pair(source, offer, local_reference=True), {}),
                            (h + pair('我到家啦。', '好。'), {})):
            self.assertNotIn('接着上次停下的地方', self.packet('嗯', turns, **opts))
            self.assertFalse(self.growth.references.knowledge)
        for line in ('你不想听了吗？', '你想听故事还是想让我陪你？', '她问你还想听吗？',
                     '她问我，你还想听吗？', '我的同桌刚才问过了，还想听吗？', '我说的是台词呀，还想听吗？',
                     '「还想听吗？」', '要不要继续播放？', '我还想听。', '还想听吗？还是歇一下？'):
            self.assertNotIn('接着上次停下的地方', self.packet('嗯', pair(source, line)), line)
        self.packet('好呀', pair('我在写自己的故事。', '《Remember》很好听。你还想听吗？'))
        self.assertFalse(self.growth.references.knowledge)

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

    def test_invitation_needs_an_entire_request_not_a_pause_after_hello(self):
        history = pair('讲讲《Remember》的故事。', '那时候我还没听到这首歌。') + pair('等我一会儿。', '好呀。')
        for sep in ('', ' ', '　', '，'):
            for parts in (('好了', '小八', '接着讲吧。'), ('我回来了', '你接着说。'),
                          ('我不想说话', '你接着讲吧。'), ('八千代', '我回来了', '接着说吧。'),
                          ('月见八千代', '好啦', '你继续讲吧。')):
                q = sep.join(parts)
                with self.subTest(q=q):
                    self.assertTrue(continue_reply(q))
                    self.assertEqual(trial_route(q, history, True, '').kind, 'continue')
                    self.assertEqual(trial_route(q, history, False, '').kind, 'chat')
                    self.assertIn('他还想听你讲', self.packet(q, history))
                    self.assertEqual(self.growth.references.knowledge, ('Remember与彩叶的歌',))
        for q in ('我回来了接着播放', '你接着讲台上的人走了。', '好啦你继续忙吧。', '我不想说话你先听我唱。',
                  '「我回来了接着说」这句该怎么翻译？', '小八我好了我想继续听那首歌。', '我回来了别继续说了。',
                  '好了小八接着讲讲月读。', '先别用记忆你接着说吧。', '听到她问“好了你接着讲？”我笑了'):
            with self.subTest(q=q):
                self.assertFalse(continue_reply(q))
                self.assertNotEqual(trial_route(q, history, True, '').kind, 'continue')

    def test_a_second_clause_can_identify_the_artist_or_change_the_feeling(self):
        origin = pair('给我讲讲《Remember》的故事。', '一开始我还没听过。')
        for join in ('', ' ', '　', '，', '。'):
            for first, second, cue in (
                    ('我刚剪完一部短片', '越看越不满意。', '别急着替他下结论'),
                    ('我自己做了一部动画', '只用了两种颜色。', '做成了什么'),
                    ('我写了一首歌', '也叫《Remember》。', '自己的同名歌'),
                    ('我录《Remember》的时候有点紧张', '你当时也这样吗？', '确认演唱或录音的细节')):
                q = first + join + second
                with self.subTest(q=q):
                    self.assertIn(cue, self.packet(q, []))
                    self.assertFalse(self.growth.references.knowledge)
                    if '同名歌' in cue:
                        self.packet('接着说吧。', origin + pair(q, '原来你也写了一首。'))
                        self.assertNotIn('Remember与彩叶的歌', self.growth.references.knowledge)
        for q in ('我刚剪完一部短片的片头。', '她剪完一部短片越看越不满意。', '我打算做一部动画只用两种颜色。',
                  '如果我写了一首歌也叫《Remember》呢？', '「我写了一首歌也叫《Remember》」是谁说的？'):
            with self.subTest(q=q):
                answer = self.packet(q, [])
                self.assertFalse(any(cue in answer for cue in ('自己的同名歌', '做成了什么', '别急着替他下结论')))

    def test_resuming_a_public_anecdote_after_an_optional_pause(self):
        prompts = (('你能给我讲讲《Remember》吗？', 'Remember与彩叶的歌'),
                   ('你为什么会把月读做成一张松饼？', '松饼与共同经历'),
                   ('讲讲你小时候的事吧。', '刚被捡回去就给彩叶起了个外号'),
                   ('给我讲讲你的八千年吧。', '一讲就停不下来的捕鱼故事'))
        after = pair('我想静一静。', '好呀。')
        for source, title in prompts:
            for pause in ([], after, after + pair('接着讲。', '你知道那时候我在想什么吗？')):
                for provider in ('deepseek', 'qwen'):
                    for preview in (False, True):
                        with self.subTest(title=title, gap=len(pause), provider=provider, preview=preview):
                            h = pair(source, '后来又有件事。你还想听吗？') + pause
                            cue = self.packet('好了，小八，接着说吧。', h, provider=provider, preview=preview)
                            self.assertIn('他还想听你讲', cue)
                            self.assertNotIn('你刚问过他了', cue)
                            self.assertEqual(self.growth.references.knowledge, (title,))
                            self.assertFalse(self.growth.proposals or self.growth.ask)
                            self.assertFalse(self.growth.references.earlier or self.growth.references.earlier_search)
                            self.assertNotIn('作词作曲', self.text)
                            if 'Remember' in source:
                                self.assertIn('分别后彩叶通过手镯', self.text)

    def test_a_shared_title_does_not_make_every_work_her_song(self):
        for sep in ('', ' ', '，', '。'):
            for naming in ('叫', '也叫', '就叫', '取名叫', '名字也叫', '名叫'):
                for who in ('我写了一首歌', '我自己写的歌', '我刚做完一部动画', '我剪了一部短片'):
                    q = who + sep + naming + '《Remember》。'
                    with self.subTest(q=q):
                        answer = self.packet(q, [])
                        self.assertFalse(self.growth.references.knowledge)
                        if '歌' in who:
                            self.assertIn('自己的同名歌', answer)
                        else:
                            self.assertIn('分享亲手做的东西', answer)
                            self.assertNotIn('自己的同名歌', answer)
        for q in ('我录了一首《Remember》的翻唱。', '朋友写了一首歌叫《Remember》。',
                  '我听过一首歌叫《Remember》。', '我写的歌叫《Remember Me》。',
                  '我刚剪完一部动画的预告片，名字叫《Remember》。'):
            with self.subTest(q=q):
                self.assertNotIn('自己的同名歌', self.packet(q, []))

    def test_pick_up_only_the_nearby_subject_and_never_a_previous_guess(self):
        origin = pair('讲讲《Remember》的故事吧。', '先从那次分别说起吧。')
        pause = pair('你先陪我坐会儿吧。', '我在呢。')
        for q in ('后来呢？', '然后呢？', '我想接着听。', '我回来了，接着说吧。', '我不想说话，你接着讲吧。'):
            self.assertIn('他还想听你讲', self.packet(q, origin + pause), q)
            self.assertEqual(self.growth.references.knowledge, ('Remember与彩叶的歌',))
        for subject in ('我家猫又跑上床了。', '我想讲讲自己听《Remember》的故事。', '我写了一首同名歌叫《Remember》。',
                        '给我讲讲《另一个月读》的故事。', '你想听我给你讲讲小时候的故事吗？', '我昨天做了松饼。',
                        '我姐姐给我讲讲《Remember》的故事。', '你和我之前一起去过月读，能说说那次吗？',
                        '我写了一首歌。', '我想听你说说话。', '记住，我想听《Remember》的故事。'):
            with self.subTest(q=subject):
                self.packet('你接着讲。', origin + pair(subject, '《Remember》是小八的出道曲哦。') + pause)
                self.assertFalse(self.growth.references.knowledge)
                self.assertNotIn('分别后彩叶通过手镯', self.text)

    def test_two_breaks_or_a_missing_link_cannot_reopen_the_story(self):
        origin = pair('给我讲讲《Remember》的故事。', '那天是彩叶先开口的。')
        pause = pair('能等我一会儿吗？', '好呀。')
        for h, opts in (([], {}), (origin + pause + pause, {}), (origin + pause, dict(gaps=(1,))),
                        (origin + pause, dict(gaps=(2,))), (origin + pause, dict(adjacent=False)),
                        (origin + pair('换个话题吧。', '小八在想今天吃什么。'), {}),
                        (origin + pair('不用继续了。', '好呀。'), {}),
                        (origin + pair('查一下天气。', '示例天气', web_search=True) + pause, {}),
                        (origin + pair('看看原话。', '示例原话', local_reference=True) + pause, {})):
            with self.subTest(turns=len(h), opts=opts):
                self.assertIn('别猜故事', self.packet('继续讲吧。', h, **opts))
                self.assertFalse(self.growth.references.knowledge)
                self.assertFalse(self.growth.references.earlier)
        cue = self.packet('你接着讲。', origin + pair('请翻译“我想听《Remember》”。', '示例译文'))
        self.assertIn('别续写成原文', cue)
        self.assertFalse(self.growth.references.knowledge)

    def test_a_fresh_idea_is_hers_to_try_without_a_fictional_backstory(self):
        light = '聊件好玩的吧。'
        mine = '我想听你自己的事。'
        open_ask = '换你讲件最近感兴趣的小事。'
        why = '你刚才为什么突然问我这个？'
        history = pair(light, '我想听听装了水的杯子会发出什么声音。')
        callback = history + pair(mine, '昨天我在花园碰到一只红狐狸。')
        for preview in (True, False):
            self.assertIn('换个没聊过的方向', self.packet(light, BEFORE, preview=preview))
            self.assertNotIn('护目镜', self.text)
            hint = self.packet(mine, history, preview=preview)
            self.assertIn('眼下很想试的这一件小事', hint)
            self.assertNotIn('杯子', self.text)
            self.assertIn('眼下很想试的这一件小事', self.packet(open_ask, [], preview=preview))
            self.assertIn('你想让他一起出点子', self.packet(why, callback, preview=preview))
            self.assertNotIn('红狐狸', self.text)
            self.assertFalse(self.growth.references.knowledge or self.growth.proposals)
            self.assertIn('他准备走了。跟他道个别', self.packet('晚安小八。', callback, preview=preview))
            self.assertNotIn('红狐狸', self.text)
        self.assertEqual(self.packet(open_ask, history, preview=True), self.packet(open_ask, history, preview=True))
        for query in ('你最近做过什么？', '我想听听她的事。', '我朋友说“换你讲件最近感兴趣的小事”。',
                      '讲讲你以前的事。', '想听你讲讲最近感兴趣的书。', '先别讲你的事了。', mine):
            self.assertFalse(personal_idea(query, [], ''), query)
        for flags in (dict(gaps=(1,)), dict(gaps=(2,)), dict(adjacent=False)):
            self.assertNotIn('你想让他一起出点子', self.packet(why, callback, **flags))
        for prev in ([], BEFORE, pair(light, '检索结果', web_search=True)):
            self.assertNotIn('眼下很想试的这一件小事', self.packet(mine, prev))
            self.assertNotIn('你想让他一起出点子', self.packet(why, prev))

    def test_resume_does_not_take_over_media_quotes_or_specific_followups(self):
        for q in ('小八，你接着讲吧。', '我想接着听。', '好了，接着说。', '我回来了，接着刚才的讲。'):
            self.assertTrue(continue_reply(q), q)
        for q in ('继续播放', '你接着问。', '我想继续听《Remember》。', '接着说这三个字怎么翻译？',
                  '我回来了，接着播放吧。', '她问我，“你接着讲”。', '请查一下“继续讲”。', '不用继续说了。',
                  '接着讲完吧。', '你接着讲，我想听更多跟彩叶有关的事。'):
            self.assertFalse(continue_reply(q), q)
