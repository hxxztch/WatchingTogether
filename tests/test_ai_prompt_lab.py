"""The development loop must stay usable without an author workspace, credentials or a provider."""
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.ai_author import ConversationSample
from app.ai_prompt_suite import lesson_cases
from app.ai_trial import shared_history, shared_turns
from tools import yachiyo_prompt_lab as lab
from tools.yachiyo_prompt_scores import BLOCKERS, WEIGHTS, blank_review, evaluate, follow_up


class LabTests(unittest.TestCase):
    def test_only_different_meanings_in_the_same_setting_protect_a_question_mark(self):
        prior = [['我还在等彩蛋。', '嗯。']]
        def row(ask, cue, **kwargs):
            return dict(ask=ask, check={'cue': cue}, **dict({'prior': prior}, **kwargs))

        question = row('有彩蛋？', '还不知道')
        plain = row('有彩蛋！', '等到啦')
        rows = dict(q=question, p=plain)
        saved = deepcopy(rows)
        self.assertEqual(lab.paired_questions(rows), {'q'})
        variants = {v['ask'] for _, v in lab.typing_variants(question, paired=True)}
        self.assertTrue({'有彩蛋?', '有彩蛋？？'} <= variants)
        self.assertNotIn('有彩蛋', variants)
        self.assertIn('有彩蛋', {v['ask'] for _, v in lab.typing_variants(plain)})
        self.assertEqual(rows, saved)
        for other in (dict(plain, prior=[]), dict(plain, check=question['check']), dict(plain, rounds=2),
                      dict(plain, check={'cue': '等到啦', 'route': 'web'}), dict(plain, ask='没有彩蛋。'),
                      dict(plain, records=['different']), dict(plain, ask='有彩蛋吗？')):
            self.assertFalse(lab.paired_questions(dict(q=question, p=other)))
        self.assertIn('有彩蛋', {v['ask'] for _, v in lab.typing_variants(question)})

    def test_an_interjection_without_the_question_mark_is_a_different_answer(self):
        rows, _ = lab.read_suite()
        self.assertEqual(rows['X495']['prior'], rows['X496']['prior'])
        variants = {item['ask'] for _, item in lab.typing_variants(rows['X496'])}
        self.assertTrue({'嗯?', '嗯？？'} <= variants)
        self.assertNotIn(rows['X495']['ask'], variants)
        self.assertIn('好呀', {item['ask'] for _, item in lab.typing_variants(rows['X497'])})

    def test_replay_uses_real_assembly_but_no_provider_personal_profile_or_library(self):
        with ExitStack() as stack:
            for target in ('socket.socket.connect', 'app.ai_assistant._open_chat', 'app.ai_assistant.load',
                           'app.ai_assistant.trial_notes', 'app.ai_growth.MemoryStore', 'app.ai_author.AuthorLibrary.connect',
                           'app.ai_dialogue_examples.load_dialogue_examples'):
                stack.enter_context(patch(target, side_effect=AssertionError(target)))
            report = lab.replay()
            self.assertEqual(report, lab.replay())
        data = {r['id']: r for r in report['cases']}
        self.assertTrue({'TC%03d' % i for i in range(1, 16)} <= data.keys())
        self.assertEqual({k: r['errors'] for k, r in data.items() if r['errors']}, {})
        self.assertEqual(report['passed'], len(data))
        self.assertEqual(report['quality'], 'unrated')
        self.assertEqual(data['TC005']['requests'], 50)
        self.assertEqual(data['X130']['requests'], 50)
        self.assertEqual(data['TC006']['memory'], [0])
        self.assertEqual(data['X14']['memory'], [])
        self.assertEqual(data['TC007']['memory'], [])
        self.assertEqual([data[k]['requests'] for k in ('X15', 'X16')], [0, 0])
        self.assertEqual(len({row['fingerprint'] for row in data.values()}), len(data))
        public = json.dumps(report, ensure_ascii=False)
        for phrase in ('我在电影院工作', '我在剧团工作', '对方刚发来的消息', '你是月见八千代', 'api_key'):
            self.assertNotIn(phrase, public)

    def test_long_previous_exchanges_never_break_short_batch_previews(self):
        long = lesson_cases('L20')
        self.assertIn('固定体验版', long['X144'].skip)
        self.assertIn('完整脚本', long['X130'].skip)
        self.assertFalse(long['X144'].pairs or long['X130'].pairs)
        for code in lab.read_suite()[1]:
            for item in lesson_cases(code).values():
                if item.pairs:
                    self.assertEqual(shared_turns(shared_history(item.pairs), ''), item.pairs)

    def test_a_lesson_includes_all_variants_and_controls_even_if_reverted(self):
        _, lessons = lab.read_suite()
        for key in ('L01', 'L06'):
            rows = lab.replay(key)['cases']
            self.assertEqual({r['id'] for r in rows},
                             {i for role in lab.GROUPS for i in lessons[key][role]})
        with self.assertRaises(ValueError):
            lab.replay('unknown')

    def test_broken_link_and_unknown_check_cannot_silently_pass(self):
        cases, lessons = lab.read_suite()
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)

            def save():
                for name, rows in (('cases', cases), ('lessons', lessons)):
                    (folder / (name + '.json')).write_text(json.dumps(list(rows.values())), encoding='utf-8')

            for item, key, value in ((lessons['L01'], 'controls', ['MISSING']),
                                     (lessons['L01'], 'controls', ['Y07']),
                                     (cases['TC006'], 'check', {'memory': [1]}),
                                     (cases['X130'], 'prior', cases['X130']['prior'][:-1]),
                                     (cases['X130'], 'prior', [['场景', '回答', 'web']] * 49),
                                     (cases['Y01'], 'check', {'avoid_typo': []})):
                with patch.dict(item, {key: value}), self.assertRaises(ValueError):
                    save()
                    lab.read_suite(folder)

    def test_one_failure_reopens_every_linked_lesson_but_does_not_adopt_anything(self):
        cases, lessons = lab.read_suite()
        cases['Y02']['check']['cue'] = 'a deliberately missing reminder'
        with patch.object(lab, 'read_suite', return_value=(cases, lessons)), redirect_stdout(io.StringIO()) as log:
            self.assertEqual(lab.main([]), 1)
        text = log.getvalue()
        self.assertIn('L06 P1 重查 Y02', text)
        self.assertIn('L07 P2 重查 Y02', text)
        self.assertEqual(lessons['L06']['status'], 'reverted')

    def test_diff_separates_changed_tests_changed_inputs_and_real_failures(self):
        before = lab.replay('L01')
        after = deepcopy(before)
        self.assertFalse(any(lab.compare_reports(after, before).values()))
        old, new = before['cases'], after['cases']
        old[0]['errors'] = ['failed']
        new[0]['case'] = lab.digest('changed criterion')
        new[1]['errors'] = ['failed']
        old[2]['errors'] = ['failed']
        new[3]['assembled'] = lab.digest('different context')
        old[4]['errors'] = new[4]['errors'] = ['failed']
        new[5]['id'] = 'Z99'
        result = lab.compare_reports(after, before)
        self.assertEqual(result['题目或判据变化'], [new[0]['id']])
        self.assertEqual(result['新增失败'], [new[1]['id']])
        self.assertEqual(result['修到通过'], [new[2]['id']])
        self.assertEqual(result['通过但输入变化'], [new[3]['id']])
        self.assertEqual(result['仍未通过'], [new[4]['id']])
        self.assertEqual(result['新增题'], ['Z99'])
        self.assertEqual(result['本轮未包含'], [old[5]['id']])
        with self.assertRaises(ValueError):
            lab.compare_reports(after, blank_review(before))
        with self.assertRaises(ValueError):
            lab.compare_reports(after, dict(before, cases=old + old))

    def test_author_view_uses_only_intentional_daily_or_base_misses(self):
        rows = [ConversationSample('问候', '（挥手）私有回答。', 'miss', focus='voice', comment='私有评语'),
                ConversationSample('你好', '（点头）你好。', 'miss', focus='interaction', base_version='base'),
                ConversationSample('你好', '（点头）你好。', 'miss', archive_ref='archive'),
                ConversationSample('你好', '（点头）你好。', 'like'),
                ConversationSample('你好', '（点头）你好。', 'unsure'),
                ConversationSample('你好', '（点头）你好。', 'neither', comparison='trial', alternative='另一句。')]
        data = lab.author_signals(rows)
        self.assertEqual(data['count'], 2)
        self.assertEqual(data['focus'], {'voice': 1, 'interaction': 1})
        self.assertEqual(data['clues']['gesture'], 2)
        self.assertEqual(data['related'], {'L06': 2})
        self.assertNotIn('私有', str(data))
        self.assertNotIn(rows[0].uid, str(data))
        with patch.object(lab, 'author_workspace', return_value=False), patch.object(lab, 'AuthorLibrary') as library:
            with patch('sys.stderr', io.StringIO()), self.assertRaises(SystemExit):
                lab.main(['--lesson', 'L01', '--author'])
            library.assert_not_called()


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = lab.replay('L01')

    def setUp(self):
        self.sheet = blank_review(self.report)
        self.sheet.update(series='local-check', reviewer='模拟')
        for samples in self.sheet['cases'].values():
            samples[0].update(result='符合', scores=dict.fromkeys(WEIGHTS, 5))

    def test_average_repetitions_then_cases_then_areas(self):
        self.assertEqual(sum(WEIGHTS.values()), 100)
        self.assertEqual(evaluate(self.report, self.sheet)['score'], 100)
        cases = self.sheet['cases']
        # Five interaction cases, two knowledge cases. Extra samples in a
        # difficult conversation should not bias the whole distribution.
        cases['Y07'].append(dict(result='偏离', blockers=[], scores={'对话自然度': 1}))
        report = evaluate(self.report, self.sheet)
        self.assertEqual(report['metrics']['对话自然度'], 4.8)
        self.assertEqual(report['score'], 99.2)
        todo = follow_up(self.report, report)
        self.assertEqual(todo[0]['id'], 'L01')
        self.assertEqual(todo[0]['missed'], ['Y07'])
        self.assertEqual(self.report['quality'], 'unrated')

    def test_blockers_no_return_and_unscored_dimensions_are_not_successes(self):
        sample = self.sheet['cases']['X05'][0]
        for flag in BLOCKERS:
            sample.update(result='偏离', blockers=[flag])
            report = evaluate(self.report, self.sheet)
            self.assertIsNone(report['score'])
            self.assertEqual(follow_up(self.report, report)[0]['hard'], ['X05'])
        sample.update(result='无返回', scores={}, blockers=[])
        review = evaluate(self.report, self.sheet)
        self.assertEqual(review['incomplete'], ['X05'])
        self.assertIsNone(review['score'])
        sample.update(result='符合', scores=dict.fromkeys(WEIGHTS, 4))
        for samples in self.sheet['cases'].values():
            samples[0]['scores']['独立判断'] = None
        review = evaluate(self.report, self.sheet)
        self.assertEqual(review['missing'], ['独立判断'])
        self.assertIsNone(review['score'])

    def test_cannot_score_a_stale_missing_or_invalid_sheet(self):
        with self.assertRaises(ValueError):
            evaluate(self.report, blank_review(self.report))
        for field, value in (('run', 'another version'), ('cases', {}), ('series', 'user prose 123')):
            with self.subTest(field=field), self.assertRaises(ValueError):
                evaluate(self.report, dict(self.sheet, **{field: value}))
        sample = self.sheet['cases']['Y05'][0]
        for score in (True, 0, 6, 4.5, '1'):
            sample['scores']['人格一致性'] = score
            with self.assertRaises(ValueError):
                evaluate(self.report, self.sheet)

    def test_score_cli_returns_to_the_right_replay_without_writing_feedback(self):
        self.sheet['cases']['Y07'][0].update(result='偏离', blockers=['虚构记忆'])
        with TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()) as log:
            path = Path(tmp) / 'local.json'
            path.write_bytes(json.dumps(self.sheet).encode('utf-16'))
            contents = path.read_bytes()
            self.assertEqual(lab.main(['--lesson', 'L01', '--score', str(path)]), 1)
            self.assertEqual(contents, path.read_bytes())
        self.assertIn('阻止采用 Y07', log.getvalue())
        self.assertIn('--lesson L01', log.getvalue())


if __name__ == '__main__':
    unittest.main()
