"""Promises on a local calendar. All examples are fictional and use an isolated notebook."""
from dataclasses import replace
from datetime import date, timedelta
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_learning import personal_record, proposals_for, recall
from app.ai_memory_store import MemoryStore
from app.ai_plan_dates import recorded_day
from app.ai_plans import local_plan_turn, plan_question, same_plan
from app.ai_providers import profile


TODAY = date(2026, 12, 28)
OFFER = '我们约好明晚八点一起看《长椅》'
TONIGHT = '我们今晚看什么来着？'
TOMORROW = '我们说好明晚看什么来着？'
CANCEL = '我们约好今晚八点一起看《长椅》的事取消了。'


def note(statement=OFFER, *, delta=-1, pending=False, today=TODAY):
    day = (today + timedelta(days=delta)).isoformat()
    stamp = day + 'T23:51:00-07:00'
    return replace(personal_record('event', statement, pending=pending), recorded=stamp, changed=stamp)


def lookup(rows, q=TONIGHT, *, today=TODAY):
    with patch('app.ai_learning.local_today', return_value=today):
        return [r['内容'] for r in recall(rows, q)]


class CalendarTest(unittest.TestCase):
    def test_ask_about_the_promise_or_the_screening(self):
        first = note()
        later = note('咱们说好后天晚上一起看《小雨》')
        far = note('我们约好明晚一起看《书房》', delta=-8)
        morning = note('我们说好明早一起看《早市》')
        rows = [far, later, morning, first]
        for q in (TONIGHT, '今晚我们约好看什么？', '我们昨天说好今天晚上一起看什么？', '今晚约好看啥来着？',
                  '那今晚咱俩看什么来着？', '我们原定今晚一起看什么？', '我们约好今天20:00看什么？'):
            self.assertEqual(lookup(rows, q), [first.text], q)
        self.assertEqual(lookup(rows, TOMORROW), [later.text])
        self.assertEqual(lookup(rows, '今早约好看什么来着？'), [morning.text])
        self.assertCountEqual(lookup(rows, '昨天我们说好一起看什么？'), [first.text, later.text, morning.text])
        self.assertEqual(lookup(rows, '我们说好昨天看什么来着？'), [])
        self.assertEqual(lookup(rows, '我们说好上周看哪部电影？'), [far.text])
        self.assertCountEqual(lookup(rows, '我们上周约好一起看哪几部？'), [first.text, morning.text, later.text])

    def test_date_of_agreement_may_be_stated_in_the_note(self):
        one = note('我昨天跟你说好明晚看《星光》')
        two = note('我们今天约好明晚看《雪山》')
        self.assertEqual(lookup([one, two], '我们前天说好今晚看什么来着？'), [one.text])
        self.assertEqual(lookup([one, two], '我们昨天说好今晚看啥来着？'), [two.text])
        self.assertCountEqual(lookup([one, two]), [one.text, two.text])

    def test_relative_days_cross_weeks_months_years_and_leap_days(self):
        examples = [
            (date(2026, 12, 28), '下个礼拜一晚上', '今晚'),
            (date(2026, 12, 28), '下周二', '明天'),
            (date(2026, 12, 28), '下周二', '这周'),
            (date(2026, 12, 28), '下星期天', '本周日'),
            (date(2027, 1, 1), '明晚', '2027年1月1日晚上'),
            (date(2027, 1, 1), '明晚', '1月1号晚上'),
            (date(2027, 1, 1), '2027-01-01晚上', '今晚'),
            (date(2024, 2, 29), '明早', '今天上午'),
            (date(2025, 3, 1), '明晚', '今晚'),
            (date(2024, 3, 1), '今天早上', '昨天上午'),
            (date(2026, 12, 28), '星期六上午', '周六早上'),
        ]
        for today, words, ask in examples:
            entry = note(f'我们约好{words}一起看《明天》', today=today)
            with self.subTest(date=today, wording=words, question=ask):
                self.assertEqual(lookup([entry], f'咱们说好{ask}一起看什么？', today=today), [entry.text])
        self.assertFalse(lookup([note('我们说好下周二一起看《小火车》')], '我们说好下周一起看什么来着？'))
        self.assertFalse(lookup([note('我们约好这周末一起看《新年》')], TONIGHT))
        self.assertFalse(lookup([note('我们约好1月1日一起看《雪》')], '我们约好2027年1月1日看什么？'))

    def test_evening_morning_clock_and_activity_are_independent(self):
        choices = ['我们约好明晚八点一起看《木船》', '我们约好明晚八点半一起看《乌冬》',
                   '咱们说好明天21:00一起看《唱片》', '我们约好明天早上八点一起看《蘑菇》',
                   '我们约好明晚一起看《邮差》', '我们约好明晚九点一起听《山海》']
        rows = [note(q) for q in choices]
        for slot, index in (('今天晚上8点', 0), ('今晚八点半', 1), ('今天20:30', 1), ('今晚九点', 2),
                            ('早上八点', 3), ('今晚七点', None), ('明晚八点', None), ('今晚八点一刻', None)):
            with self.subTest(slot=slot):
                got = lookup(rows, f'我们说好{slot}要看哪部？')
                self.assertEqual(got, [choices[index]] if index is not None else [])
        self.assertEqual(lookup(rows, '我们约好今晚九点听什么？'), [choices[-1]])
        self.assertEqual(lookup(rows, '我们约好今晚看《木船》的预告片了吗？'), [])

    def test_ambiguity_titles_and_unknown_recording_date(self):
        broken = replace(note(), recorded='日期不详')
        for stamp in ('', 'broken', '2026-02-30', None):
            self.assertIsNone(recorded_day(stamp))
        self.assertFalse(lookup([broken]))
        for text in ('我们约好明晚或后天一起看《火车》', '我们约好明早看《今晚》', '我们约好周六看《今晚》',
                     '我们约好以后一起看《明天晚上》', '我们约好昨天看《明晚》',
                     '我们约好2026年2月30日晚上看《今晚》', '我们约好看一集，不然明天起不来'):
            self.assertFalse(lookup([note(text)]), text)
        self.assertFalse(same_plan(TONIGHT, OFFER))
        self.assertTrue(same_plan(TONIGHT, OFFER, recorded=note().first_recorded, today=TODAY))

    def test_a_new_invitation_or_a_title_is_not_a_request_for_prior_plans(self):
        for q in ('我们今晚看点什么？', '要不要陪我看《长椅》？', '我今天想看《长椅》。', '小林明天想看《长椅》。',
                  '《长椅》是谁的作品？', '你还记得《长椅》是谁的作品吗？', '昨晚我和同学说好一起看什么来着？',
                  '如果我们约好今晚看《长椅》呢？', '我们上次一起看完什么？', '我们说好昨天看电影的事取消了。'):
            self.assertFalse(plan_question(q), q)
            self.assertFalse(lookup([note()], q), q)
        finished = note('昨晚我们一起看完了《长椅》')
        self.assertEqual(lookup([note(), finished], '我们说好看《长椅》，最后看完了吗？'), [finished.text])
        self.assertFalse(lookup([note(), finished], '我们约好昨天看的那部电影看完了吗？'))

    def test_an_agreement_can_be_certain_while_playback_is_still_in_the_future(self):
        for q in ('我们约好明天晚上一起看《小木屋》。', '我们说好明晚一起看《长椅》。',
                  '咱们昨天约好明天一起看《明天》。', '咱们说好后天晚上一起听《小雨》。'):
            item, = proposals_for(q)
            self.assertEqual((item.kind, item.state, item.origin), ('event', 'active', 'chat'))
            self.assertEqual(lookup([item], '我们上次一起看完什么？'), [])
        for q in ('小林说' + OFFER, '如果' + OFFER, '我不确定' + OFFER, OFFER + '吗？', OFFER + '吧。',
                  OFFER + '。这只是个例子。', OFFER + '，但我不同意。', OFFER + '，后来取消了。',
                  OFFER + '，以后别提这件事。', '我们约好明晚或后天一起看《长椅》。', OFFER + '，不过我记不清了。',
                  '我们还没约好明天一起看《长椅》。', '那我们要不要明晚一起看《长椅》？'):
            self.assertFalse(any(r.kind == 'event' and r.state == 'active' for r in proposals_for(q)), q)


class OpenWindowDates(unittest.TestCase):
    def setUp(self):
        clock = patch('app.ai_plans.local_today', return_value=TODAY)
        self.today = clock.start()
        self.addCleanup(clock.stop)

    def pair(self, q, a):
        return [local_plan_turn(q), {'role': 'assistant', 'content': a}]

    def consult(self, h, q):
        prefs = Preview.current().preferences(profile({}))
        turn = GrowthTurn(q, prefs, previous_adjacent=True)
        inputs = messages_for(h + [dict(role='user', content=q)], dict(prefs, _growth=turn))
        self.assertTrue(all(set(row) == {'role', 'content'} for row in inputs))
        self.assertNotIn('_plan_on', str(inputs))
        return str(inputs[1:-1]), turn.references.earlier_turns

    def test_overnight_in_a_short_and_long_chat(self):
        self.today.return_value = TODAY - timedelta(days=1)
        first = self.pair('小八，明晚八点一起看《纸船邮局》，好不好？', '好呀，正想和你看这部呢。')
        self.today.return_value = TODAY
        self.assertIn('今天，周一', self.consult(first, TONIGHT)[0])
        self.assertNotIn('那句话提到的日子', self.consult(first, '你现在想聊什么？')[0])
        long = first + self.pair('刚才下雪啦。', '你那边下得大吗？') * 16
        recalled, positions = self.consult(long, TONIGHT)
        self.assertIn('纸船邮局', recalled)
        self.assertIn('今天，周一', recalled)
        self.assertEqual(positions, [(1, True)])
        self.assertNotIn('纸船邮局', self.consult(long, TOMORROW)[0])
        self.assertNotIn('纸船邮局', self.consult(long, '别参考之前的聊天，我们今晚看什么来着？')[0])

    def test_a_new_time_is_only_a_proposal(self):
        self.today.return_value = TODAY - timedelta(days=1)
        first = self.pair('小八，今晚陪我看《旧信》好不好？', '好呀。')
        refused = self.pair('今晚不行了，能改到明晚吗？', '明晚我没空呀。')
        self.today.return_value = TODAY
        history = first + refused + self.pair('我在听雨。', '小八也想听听。') * 15
        packet, positions = self.consult(history, TONIGHT)
        self.assertEqual(positions, [(1, True), (2, True)])
        self.assertIn('没空', packet)
        self.assertIn('今天，周一', packet)
        self.assertIn('昨天，周日', packet)

    def test_only_dated_invitations_carry_a_local_day(self):
        for q in ('今天在下雨。', '明天我想吃松饼。', '我们约好看《明晚》。',
                  '如果我们约好明天看《雨》呢？', '小方说“我们约好明晚看《山》”。'):
            self.assertEqual(local_plan_turn(q), {'role': 'user', 'content': q})


class PublicDateCases(unittest.TestCase):
    def test_fixture_dates_are_relative_and_bound_to_fictional_rows(self):
        from app.ai_prompt_suite import read_suite
        from tools.yachiyo_prompt_lab import _recall
        sample = dict(id='X1', area='memory', ask=TONIGHT, read='只核对约好哪一天。',
                      records=[['event', OFFER, 'active']], check={'memory': [0]})
        with tempfile.TemporaryDirectory() as work:
            data = Path(work)
            (data / 'lessons.json').write_text(json.dumps([dict(id='L1', area='memory')]), 'utf8')
            for wrong in (None, {}, [], [True], [2, 3], [-1], [1.4], [date.today().toordinal()]):
                (data / 'cases.json').write_text(json.dumps([dict(sample, record_days_ago=wrong)]), 'utf8')
                with self.assertRaisesRegex(ValueError, 'record_days_ago'):
                    read_suite(data)
        self.assertEqual(_recall(dict(sample, record_days_ago=[1])), [0])
        self.assertEqual(_recall(dict(sample, record_days_ago=[2])), [])


class StoredPromises(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        for context in (patch.dict(os.environ, LOCALAPPDATA=root.name, APPDATA=root.name),
                        patch('app.ai_learning.local_today', return_value=TODAY),
                        patch('socket.socket.connect', side_effect=AssertionError('Unexpected connection'))):
            context.start()
            self.addCleanup(context.stop)
        self.path = Path(root.name) / 'test.db'
        self.open()

    def open(self):
        self.db = MemoryStore(self.path, codec=lambda data, **kw: data)

    def request(self, q, provider='deepseek', *, mode='auto'):
        prefs = dict(profile({}, provider), learning_mode=mode)
        growth = GrowthTurn(q, prefs, store=self.db, previous_adjacent=True)
        packet = messages_for([dict(role='user', content=q)], dict(prefs, _growth=growth))
        info = json.loads(packet[1]['content'].split('\n', 1)[1])
        return info.get('与此刻有关的成长记录', []), growth, packet

    def test_share_between_providers_without_changing_the_record(self):
        first = note()
        self.db.add([first])
        self.open()
        for provider in ('qwen', 'deepseek'):
            rows, turn, messages = self.request(TONIGHT, provider)
            self.assertEqual(rows, [{'种类': '约定', '内容': OFFER, '记录日期': '2026-12-27',
                                     '约好活动的日期': '2026-12-28（今天，周一）'}])
            self.assertEqual(turn.references.memories, [(first.uid, first.changed)])
            self.assertIn('过了日子', messages[0]['content'])
            self.assertNotIn(first.uid, str(messages))
            self.assertFalse(turn.commit())
            self.assertEqual(self.request(TOMORROW, provider)[0], [])
        self.assertFalse(self.request(TONIGHT, mode='off')[0])
        self.assertEqual(self.db.records(), [first])

    def test_repeating_the_same_words_on_a_different_day_and_cancelling_one(self):
        self.db.add([note(delta=-9), note(), note(), note(delta=0)])
        self.open()
        current = self.db.records()
        self.assertEqual(len(current), 3)
        self.assertEqual(sorted(r.count for r in current), [1, 1, 2])
        tonight, = self.request(TONIGHT)[0]
        self.assertIn('今天', tonight['约好活动的日期'])
        _, turn, _ = self.request(CANCEL)
        check, = turn.commit()
        self.assertEqual((check.origin, check.state), ('dispute', 'pending'))
        self.open()
        self.assertEqual(self.request(TONIGHT)[0], [])
        self.assertEqual(self.request(TOMORROW, 'qwen')[0][0]['内容'], OFFER)
        self.db.change(check, 'delete')
        self.assertEqual(self.request(TONIGHT)[0][0]['内容'], OFFER)
        check, = self.request(CANCEL)[1].commit()
        self.db.change(check, 'retire')
        self.assertEqual(self.request(TONIGHT)[0], [])
        self.assertEqual(self.request(TOMORROW)[0][0]['内容'], OFFER)

    def test_pending_review_edit_and_restart_keep_the_original_day(self):
        original = note(pending=True)
        self.db.add([original])
        self.assertFalse(self.request(TONIGHT)[0])
        self.db.change(original, 'accept')
        self.open()
        stored, = self.db.records()
        self.assertEqual(stored.first_recorded, original.first_recorded)
        self.assertEqual(self.request(TONIGHT)[0][0]['内容'], OFFER)
        name = OFFER.replace('长椅', '长桥')
        self.db.change(stored, 'edit', edited=personal_record('event', name))
        self.open()
        self.assertEqual(self.request(TONIGHT)[0][0]['内容'], name)
        self.assertFalse(self.request(TOMORROW)[0])

    def test_ambiguous_cancellation_is_only_a_question(self):
        first = note()
        second = note('我们约好今晚八点一起看《木船》', delta=0)
        later = note(delta=0)
        self.db.add([first, second, later])
        verify, = self.request('我们约好今晚八点看电影的事取消了。')[1].commit()
        self.assertEqual(verify.origin, 'choose_event')
        self.assertEqual(set(verify.targets.split()), {first.version, second.version})
        self.assertNotIn(later.version, verify.targets)
        self.assertEqual(self.request(TOMORROW)[0][0]['内容'], OFFER)
