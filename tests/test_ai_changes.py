"""Dated first-person statements must not drift across speakers or periods."""
import json
import unittest

from app.ai_assistant import messages_for
from app.ai_changes import change_turn, rain_choice
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_providers import profile
from app.ai_sharing import ListenerFact
from app.ai_trial import shared_history


CHILD = '我小时候特别讨厌下雨。'
PEER = '我同桌倒很喜欢。'
CURRENT = '现在我也有点喜欢了。'
ASK = '我小时候也喜欢下雨吗？'
SHORT = '现在呢？'
BEFORE = '以前我最怕下雨了。'
TODAY = '今天倒是有点喜欢。'
COMPARE = '平时和今天，我对下雨的感觉一样吗？'
INTERLUDE = ('我想听听你自己的看法。', '下雨天你最想做什么？', '你会选听歌还是看书？',
             '别问我，想知道你自己怎么选。', '为什么选这个？')
DRIFT = '我看你小时候就很爱淋雨，喜欢撑绿伞。'


class DifferentTimes(unittest.TestCase):
    def packet(self, question, *prior, gaps=(), adjacent=True, tool=None, preview=True, reply=DRIFT):
        prefs = Preview.current().preferences(profile({})) if preview else {}
        self.growth = GrowthTurn(question, prefs, previous_adjacent=adjacent)
        history = shared_history([(q, DRIFT) for q in prior])
        if prior:
            history[-1]['content'] = reply
        if tool:
            history[1][tool] = True
        history.append(dict(role='user', content=question))
        self.messages = messages_for(history, dict(prefs, _growth=self.growth, _turn_gaps=gaps))
        return self.messages[-1]['content']

    def test_a_direct_exchange_about_rain_leaves_the_other_persons_story_with_them(self):
        for ask in ('不说我啦，你呢？', '我想听听你自己的看法。'):
            for prior in ((CHILD, PEER, CURRENT), (BEFORE, TODAY), ('我以前怕下雨现在很喜欢。',)):
                self.assertIn('问你自己对雨天的感觉', self.packet(ask, *prior))
                self.assertNotIn('绿伞', str(self.messages))
            for history in ((), (CHILD, PEER), (BEFORE, TODAY, '换个话题。'), ('我现在很喜欢早起。',)):
                self.assertFalse(change_turn(ask, history), history)
            self.assertNotIn('问你自己对雨天的感觉', self.packet(ask, BEFORE, TODAY, gaps=(1,)))
        for q in ('平常下雨你会干什么？', '下雨天你最想做什么？', '你在雨天一般做点什么？'):
            self.assertIn('一边听雨一边听歌', self.packet(q))
            self.assertNotIn('已经', self.messages[-1]['content'])
        for q in ('下雨天我想做什么？', '下雨天你做了什么？', '她问我“下雨天你最想做什么？”', '如果下雨你会去书店吗？'):
            self.assertFalse(change_turn(q, (BEFORE, TODAY)), q)

    def test_an_immediate_reason_is_for_the_choice_she_actually_made(self):
        _, day, options, repeat, reason = INTERLUDE
        for pick, chosen, cue, other in (
                ('听雨的时候顺便开个歌，看雨声能不能和旋律对上拍。', '听歌', '跟雨声合奏', '翻页声'),
                ('我想一边听雨一边读书。', '看书', '翻页声', '跟雨声合奏')):
            for preview in (True, False):
                self.assertIn('你想选' + chosen, self.packet(options, day, reply=pick, preview=preview))
                self.assertIn('你会选' + chosen, self.packet(repeat, day, options, reply=pick, preview=preview))
                for prior in ((day, options), (day, options, repeat)):
                    hint = self.packet(reason, *prior, reply='我选' + chosen + '。', preview=preview)
                    self.assertIn(cue, hint)
                    self.assertNotIn(other, hint)
                    self.assertNotIn('绿伞', str(self.messages))
                    self.assertFalse(self.growth.references.earlier_turns or self.growth.proposals)
        for choice in ('我选听歌。算了，我还是看书。', '我没选听歌。', '我选听歌还是看书？', '我猜你听歌。',
                       '你听歌。', '我选听歌，都行。', '我选听歌，不想听了。', '他喜欢读书。', '', '电影。'):
            self.assertFalse(rain_choice(reason, [day, options], choice), choice)
        for prior in ((), (options,), (day, '你想吃什么？'), (day, options, '不说这个了。')):
            self.assertFalse(rain_choice(reason, prior, '我选看书。'))
        for flags in (dict(adjacent=False), dict(gaps=(1,)), dict(gaps=(2,)), dict(tool='web_search')):
            self.assertNotIn('跟雨声合奏', self.packet(reason, day, options, reply='我选听歌。', **flags))

    def fact(self, *args, **kwargs):
        self.assertIn('他在问自己', self.packet(*args, **kwargs))
        self.assertNotIn('绿伞', str(self.messages))
        self.assertNotIn('同桌', str(self.messages))
        self.assertFalse(self.growth.ask or self.growth.proposals or self.growth.references.earlier_turns)
        self.assertEqual(self.messages[-2]['role'], 'user')
        return json.loads(self.messages[-2]['content'].split('\n', 1)[1])

    def test_rephrasing_a_compatible_feeling_does_not_imply_a_reversal(self):
        for first, peer, now in (('我小时候讨厌下雨。', '我同学也不喜欢。', '现在我不喜欢下雨。'),
                               ('我以前怕打雷。', '我朋友也害怕。', '现在我害怕打雷。')):
            self.assertFalse(change_turn(peer, [first]))
            self.assertFalse(change_turn(now, [first]))

    def test_mid_conversation_opinions_do_not_change_the_reported_feeling(self):
        prior = (CHILD, PEER, CURRENT) + INTERLUDE
        self.assertIn('那时候的感受', self.packet(CHILD, '今天下雨了。'))
        self.assertIn('你们俩', self.packet(PEER, CHILD))
        self.assertIn('什么时候有了这个变化', self.packet(CURRENT, CHILD, PEER))
        for preview in (False, True):
            self.assertEqual(self.fact(ASK, *prior, preview=preview), {'小时候对下雨的感觉': '小时候特别讨厌下雨'})
            self.assertNotIn('现在有点喜欢', str(self.messages))
            self.assertEqual(self.fact(SHORT, *prior, ASK, preview=preview), {'现在对下雨的感觉': '现在有点喜欢下雨'})
            self.assertNotIn('特别讨厌', str(self.messages))
        self.assertNotIn('什么时候有了这个变化', change_turn(CURRENT, [CHILD], can_ask=False))

    def test_a_comparison_keeps_the_actual_times_in_the_data(self):
        for prior in [(BEFORE, TODAY), (BEFORE + TODAY,), ('以前我最怕下雨了今天倒是有点喜欢',)]:
            self.assertEqual(self.fact(COMPARE, *prior), {'以前和今天对下雨的感觉': '以前最怕下雨，今天有点喜欢'})
        self.assertEqual(self.fact('我以前也喜欢跑步吗？', '我以前很怕跑步，现在有点喜欢了。'),
                         {'以前对跑步的感觉': '以前很怕跑步'})
        self.assertEqual(self.fact('那现在呢？', '我以前很怕跑步，现在有点喜欢了。', '我以前也喜欢跑步吗？'),
                         {'现在对跑步的感觉': '现在有点喜欢跑步'})
        prior = ('我小时候最害怕打雷。', '我同桌倒是喜欢。', '现在我不怕了。')
        self.assertEqual(self.fact('我现在还怕打雷吗？', *prior), {'现在对打雷的感觉': '现在不怕打雷'})
        self.assertEqual(self.fact(ASK, CHILD, '其实我小时候很喜欢下雨。'),
                         {'小时候对下雨的感觉': '小时候很喜欢下雨'})

    def test_a_classmate_or_an_unrelated_ellipsis_is_not_a_new_preference(self):
        for q, prior in (
            (ASK, (PEER,)), (ASK, ('我小时候很喜欢下雪。',)), (ASK, (BEFORE,)),
            (ASK, ('小时候她很喜欢下雨。',)), (ASK, ('她说“我小时候很讨厌下雨”。',)),
            (ASK, ('我小时候很喜欢下雨吗？',)), (ASK, ('我小时候很喜欢下雨？',)),
            (ASK, (CHILD, '刚才说反了。')), (ASK, (CHILD, '忘掉这件事。')),
            (SHORT, (CHILD, CURRENT)), (SHORT, (CHILD, PEER, '现在也喜欢了。', ASK)),
            (SHORT, (CHILD, CURRENT, ASK, '我想问别的了。')), (SHORT, (BEFORE, TODAY, ASK)),
            (COMPARE, (CHILD, PEER, CURRENT)), (COMPARE, (BEFORE, '今天我喜欢下雪。')),
            (COMPARE, (BEFORE, '她今天倒是有点喜欢。')), (COMPARE, (BEFORE, '我今天不确定。', TODAY)),
            (COMPARE, (BEFORE, TODAY, '你猜错了。')), (COMPARE, (BEFORE, TODAY, '问问我朋友。')),
        ):
            self.assertNotIsInstance(change_turn(q, prior), ListenerFact, (q, prior))
        for q in ('我同桌倒很喜欢下雪。', '如果我小时候很喜欢下雨。', '我小时候其实没说喜欢下雨。',
                  '她问我“小时候我也喜欢下雨吗？”', '我小时候最怕打雷，帮我想个办法。', '我同桌小时候喜欢下雨。'):
            self.assertFalse(change_turn(q, [CHILD]), q)

    def test_tools_missing_turns_and_new_subjects_end_a_chain(self):
        prior = (CHILD, PEER, CURRENT) + INTERLUDE
        for opts in ({'adjacent': False}, {'tool': 'web_search'}, {'tool': 'local_reference'},
                     *({'gaps': (i,)} for i in range(1, len(prior) + 1))):
            self.assertNotIn('他在问自己小时候对下雨的感觉', self.packet(ASK, *prior, **opts), opts)
            self.assertNotIn('他在问自己现在对下雨的感觉', self.packet(SHORT, *prior, ASK, **opts), opts)
        for stop in ('换个话题。', '刚才逗你的。', '先不聊这个了。', '我其实不喜欢这个。', '我还想说另一件事。'):
            self.assertNotIn('他在问自己小时候对下雨的感觉', self.packet(ASK, *prior, stop))
