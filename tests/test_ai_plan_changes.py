"""Only an explicit shared date change can open a review. No real calls or profile access."""
from dataclasses import replace
from datetime import date, timedelta
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_growth import GrowthTurn
from app.ai_learning import personal_record, plan_date, proposals_for
from app.ai_memory_store import MemoryStore, StoreError, disputed_versions
from app.ai_plans import changed_booking, plan_interaction, plan_question
from app.ai_providers import profile

A = '我们约好明天晚上一起看《纸船邮局》'
ASK = '你还记得我们看《纸船邮局》改到哪天了吗？'
MOVE = '我们原定今晚一起看《纸船邮局》，现在已经改到明晚八点了。'
NEW = '我们约好明晚八点一起看《纸船邮局》'
ANY_DAY = '我们看《纸船邮局》的约定已经改到明晚八点了。'
TODAY = date(2026, 12, 31)


def note(text=A, delta=-1, **kw):
    stamp = (TODAY + timedelta(days=delta)).isoformat() + 'T17:30:42.000000+08:00'
    return replace(personal_record('event', text, **kw), changed=stamp)


class MovingPlans(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.today = TODAY
        for context in (patch.dict(os.environ, LOCALAPPDATA=tmp.name, APPDATA=tmp.name),
                        patch('app.ai_learning.local_today', side_effect=lambda: self.today),
                        patch('socket.socket.connect', side_effect=AssertionError('Unexpected connection'))):
            context.start()
            self.addCleanup(context.stop)
        self.path = Path(tmp.name) / 'test.db'
        self.reopen()

    def reopen(self):
        self.db = MemoryStore(self.path, codec=lambda data, **kw: data)

    def ask(self, text, provider='deepseek', mode='auto'):
        prefs = dict(profile({}, provider), learning_mode=mode)
        turn = GrowthTurn(text, prefs, previous_adjacent=True, store=self.db)
        messages = messages_for([dict(role='user', content=text)], dict(prefs, _growth=turn))
        self.cue = messages[-1]['content'].partition('\n')[2]
        info = json.loads(messages[1]['content'].split('\n', 1)[1])
        return info.get('与此刻有关的成长记录', []), turn

    def propose(self, statement=MOVE):
        selected, turn = self.ask(statement)
        self.assertFalse(selected)
        self.assertFalse(turn.ask)
        suggestion, = turn.proposals
        self.assertEqual((suggestion.origin, suggestion.state), ('reschedule', 'pending'))
        # Make the date the user reported explicit, independent of the test runner clock.
        pending, = self.db.add([replace(suggestion, changed=note(delta=0).changed)])
        return pending

    def test_move_is_a_proposal_not_a_calendar_action(self):
        row = note()
        self.db.add([row])
        self.assertNotIn('这次约定', self.ask(ASK)[0][0])
        self.assertIn('别把它说成改后的日子', self.cue)
        self.assertNotIn('已核对改期后的时间', self.cue)
        self.assertFalse(self.ask(MOVE, mode='off')[1].proposals)
        pending = self.propose()
        self.assertEqual(pending.targets, row.version)
        self.assertEqual(disputed_versions(self.db.records()), {row.version})
        self.assertFalse(self.ask(ASK)[0])
        self.assertFalse(self.ask('今晚我们约好一起看什么来着？')[0])
        self.assertFalse(self.ask(MOVE)[1].proposals)
        self.db.change(pending, 'delete')
        self.assertEqual(self.db.records(), [row])
        self.assertEqual(self.ask('今晚我们约好一起看什么来着？')[0][0]['内容'], A)
        self.assertEqual(plan_interaction(MOVE), 'moved')

    def test_review_on_a_later_day_does_not_move_it_again(self):
        self.db.add([note()])
        pending = self.propose()
        self.today += timedelta(days=1)
        self.reopen()
        self.assertIn('2027-01-01', plan_date(pending))
        self.db.change(pending, 'accept')
        self.reopen()
        rows = self.db.records()
        active, = [r for r in rows if r.state == 'active']
        old, = [r for r in rows if r.state == 'replaced']
        self.assertEqual((active.text, active.origin, active.evidence, active.targets), (NEW, 'rescheduled', '', ''))
        self.assertEqual(active.first_recorded, pending.first_recorded)
        for provider in ('qwen', 'deepseek'):
            facts, _ = self.ask(ASK, provider)
            self.assertEqual(facts[0]['内容'], NEW)
            self.assertEqual(facts[0]['这次约定'], '已核对改期后的时间')
            self.assertIn('他在问改后的时间', self.cue)
            self.assertNotIn('别把它说成改后的日子', self.cue)
            self.assertNotIn(MOVE, str(facts))
            self.assertIn('2027-01-01（今天', facts[0]['约好活动的日期'])
            self.assertFalse(self.ask('明晚我们约好看什么来着？', provider)[0])
        self.db.change(old, 'restore')
        self.reopen()
        restored, = [r for r in self.db.records() if r.state == 'active']
        self.assertEqual(restored.text, A)
        self.assertIn('2026-12-31', plan_date(restored))

    def test_only_a_specific_day_or_an_explicit_choice_can_select_the_occurrence(self):
        early = note(A.replace('晚上', '早上'))
        night = note()
        song = note(A.replace('看', '听'))
        seen = note('昨晚我们一起看完了《纸船邮局》')
        self.db.add([early, night, song, seen])
        pending = self.propose(ANY_DAY)
        self.assertEqual(set(pending.targets.split()), {night.version, early.version})
        self.assertFalse(disputed_versions(self.db.records()))
        for wrong in ('', song.version, seen.version):
            with self.assertRaises(StoreError):
                self.db.change(pending, 'accept', target=wrong)
        self.db.change(pending, 'delete')
        selected = self.propose()
        self.assertEqual(selected.targets, night.version)
        self.db.change(selected, 'delete')
        self.db.change(self.propose(ANY_DAY), 'accept', target=night.version)
        rows = self.db.records()
        for original in (early, song, seen):
            self.assertIn(original, rows)
        self.assertEqual({row.text for row in rows if row.state == 'replaced'}, {A})

    def test_stale_suggestion_never_picks_a_surviving_candidate(self):
        early, night = note(A.replace('晚上', '早上')), note()
        self.db.add([early, night])
        pending = self.propose(ANY_DAY)
        self.db.change(early, 'delete')
        with self.assertRaises(StoreError):
            self.db.change(pending, 'accept', target=night.version)
        self.assertEqual(self.db.records(), [night])
        pending = self.propose()
        self.db.change(night, 'edit', edited=personal_record('event', A.replace('邮局', '海岸')))
        with self.assertRaises(StoreError):
            self.db.change(pending, 'accept')
        self.assertFalse(disputed_versions(self.db.records()))
        self.assertNotIn(MOVE, str(self.db.records()))

    def test_no_substitution_or_manual_redirect(self):
        row = note()
        self.db.add([row])
        pending, = self.ask(MOVE)[1].proposals
        pending = replace(pending, changed=note(delta=0).changed)
        for corrupt in (replace(pending, text='我们约好今晚一起看《海星》'),
                        replace(pending, evidence=MOVE.replace('已经', '能不能')),
                        replace(pending, targets=''), replace(pending, targets='missing')):
            if corrupt.valid():
                self.assertFalse(self.db.add([corrupt]))
        self.assertEqual(self.db.records(), [row])
        pending = self.propose()
        with self.assertRaises(ValueError):
            self.db.change(pending, 'accept', edited=personal_record('event', A))
        self.assertFalse(self.db.add([pending]))

    def test_keep_specific_limits_and_skip_ambiguous_ones(self):
        for suffix in ('，只看一集', '，最多看一集', '，不看第二集'):
            self.db.clear('memories')
            self.assertEqual([r.text for r in proposals_for(A + suffix)], [A + suffix])
            self.db.add([note(A + suffix)])
            pending = self.propose()
            self.assertEqual(pending.text, NEW + suffix)
            self.db.change(pending, 'accept')
            self.assertEqual(self.ask(ASK)[0][0]['内容'], NEW + suffix)
        self.db.clear('memories')
        self.db.add([note(A.replace('看', '只看一集'))])
        self.assertIn('只看一集', self.propose().text)
        self.db.clear('memories')
        self.db.add([note(A + '，看到彩蛋就停')])
        self.assertFalse(self.ask(MOVE)[1].proposals)
        self.db.clear('memories')
        self.db.add([note(A + '，只看一集'), note(A.replace('晚上', '早上'))])
        self.assertFalse(self.ask(ANY_DAY)[1].proposals)

    def test_questions_friends_quotes_and_rejections_cannot_create_a_change(self):
        self.db.add([note()])
        for text in (ASK, '我们看《纸船邮局》该改到哪天呢？', '今晚改明晚好不好？', '我们看《纸船邮局》改到明晚吧。',
                     '我们约好今晚一起看《纸船邮局》，能不能改到明晚？', '我没答应把我们看《纸船邮局》的时间改到明晚。',
                     '如果我们看《纸船邮局》的约定已经改到明晚八点了。', '我们看《纸船邮局》或许改到后天了。',
                     '我跟同学看《纸船邮局》的时间已经改到明晚了。', '例句：' + MOVE, '朋友说：“' + MOVE + '”',
                     '电影台词是“' + MOVE + '”', MOVE + '才怪。', '我们约好今晚看《纸船邮局》，改到后天还没说定。',
                     '我们本来今晚一起看《纸船邮局》，我想挪到明晚了。', '我们约好今晚看《纸船邮局》，这次换到周日吧。',
                     '我们一起看《纸船邮局》和《灰色火车》的时间已经改到明晚。', '我们把活动改到明晚了。'):
            with self.subTest(text=text):
                self.assertFalse(changed_booking(text))
                self.assertFalse(self.ask(text)[1].proposals)
        self.assertEqual(plan_question(ASK), ASK)
        self.assertFalse(plan_question('我们看《纸船邮局》该改到哪天呢？'))
        self.assertFalse(self.ask('我们看《纸船邮局》该改到哪天呢？')[0])

    def test_named_date_already_exists_even_when_the_original_day_was_clear(self):
        original = note()
        self.db.add([original])
        pending = self.propose()
        self.db.add([note(NEW, delta=0)])
        with self.assertRaises(StoreError):
            self.db.change(pending, 'accept')
        self.db.change(pending, 'delete')
        self.assertFalse(self.ask(MOVE)[1].proposals)

    def test_distinguish_asking_about_the_past_and_proposing_a_new_day(self):
        begin = '我们约好今晚一起看《纸船邮局》，'
        for ending in ('能改到明晚吗？', '改到哪天合适？', '改到周末可以吗？', '我想改到下周一。', '要不要改到明天呢？'):
            text = begin + ending
            with self.subTest(text=text):
                self.assertFalse(plan_question(text))
                self.assertEqual(plan_interaction(text), 'move')
                self.assertFalse(self.ask(text)[1].proposals)
        for ending in ('改到明晚了吧？', '后来一起改到哪天来着？', '后来改到周日了吗？'):
            text = begin + ending
            self.assertTrue(plan_question(text))
            self.assertFalse(plan_interaction(text))

    def test_only_the_immediate_personal_confirmation_can_prompt_a_reaction(self):
        for question, intent in [('你怎么听起来还松了口气呀？', 'relief'), ('小八是不是以为我要爽约啦？', 'relief'),
                                 ('我是不是很麻烦呀？', 'inconvenience'), ('抱歉，我老是改时间。', 'inconvenience')]:
            with self.subTest(question=question):
                self.assertEqual(plan_interaction(question, [MOVE]), intent)
                for previous in ([], ['我刚刚把作业写完。'], [MOVE, '我刚换了头像。'],
                                 ['我跟同学看《纸船邮局》的约定已经改到明天了。'], ['我们看《纸船邮局》改到周日可以吗？']):
                    self.assertNotEqual(plan_interaction(question, previous), intent)
        for q in ('她是不是以为我要爽约了？', '对不起我又得改了。', '帮我安排个提醒。', '这句台词是「你还挺期待的嘛」'):
            self.assertNotIn(plan_interaction(q, [MOVE]), ('relief', 'inconvenience'))

    def test_no_original_no_target_or_repeat(self):
        self.assertFalse(self.ask(MOVE)[1].proposals)
        for text in (A.replace('看', '听'), A.replace('晚上', '早上'), A.replace('纸船邮局', '回声'),
                     A.replace('看', '玩'), '昨晚我们一起看完了《纸船邮局》'):
            self.db.add([note(text)])
        self.assertFalse(self.ask(MOVE)[1].proposals)
        self.db.add([note(NEW, delta=0)])
        self.assertFalse(self.ask(ANY_DAY)[1].proposals)
