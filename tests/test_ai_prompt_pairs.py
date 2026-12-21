"""A paired simulation is readable locally, separate from author ratings and release trials."""
from contextlib import redirect_stdout
from copy import deepcopy
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_archive_replies import STUDY_CATEGORY, check_pair, read_archive, revisit, study_content
from app.ai_author import AuthorLibrary, archive
from app.ai_memory_store import StoreError
from tools import yachiyo_prompt_lab as lab
from tools import yachiyo_prompt_pairs as pairs
from tools.yachiyo_studio import register


class PairedReadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.current = lab.replay('L09')
        cls.previous = deepcopy(cls.current)
        for row in cls.previous['cases']:
            if row['id'] in ('X31', 'X32'):
                row['assembled'] = lab.digest('old ' + row['id'])
        cls.expected = pairs.pair_sheet(cls.previous, cls.current, 'P1-trial', 2)

    def setUp(self):
        local = tempfile.TemporaryDirectory()
        self.addCleanup(local.cleanup)
        self.folder = Path(local.name)
        env = patch.dict(os.environ, LOCALAPPDATA=local.name)
        env.start()
        self.addCleanup(env.stop)
        register()
        self.library = AuthorLibrary()
        self.filled = deepcopy(self.expected)
        for item in self.filled['pairs']:
            item.update(A='你看哪部？', B='那我想看《云山》！')

    def record(self):
        data = pairs.prepare(self.expected, self.filled)
        self.assertTrue(pairs.save(self.library, 'P1-trial', data))
        self.assertFalse(pairs.save(self.library, 'P1-trial', data))
        return read_archive(self.library, studies=True)

    def test_assembly_versions_and_draws_are_locked_before_rating(self):
        self.assertEqual([(i['case'], i['repeat']) for i in self.expected['pairs']],
                         [('X31', 1), ('X32', 1), ('X31', 2), ('X32', 2)])
        self.assertEqual(len(pairs.pair_sheet(self.previous, self.current, 'single', 1, ['X31'])['pairs']), 1)
        for only in (['X31', 'X31'], ['X35'], ['unknown']):
            with self.assertRaises(ValueError):
                pairs.pair_sheet(self.previous, self.current, 'demo', 3, only)
        for key, change in [('case', lab.digest('different evaluation')), ('id', 'X999')]:
            old = deepcopy(self.previous)
            old['cases'][0][key] = change
            with self.assertRaises(ValueError):
                pairs.pair_sheet(old, self.current, 'demo', 3)
        for tag, n in (('../invalid', 2), ('', 2), ('demo', True), ('demo', 0), ('demo', 21)):
            with self.assertRaises(ValueError):
                pairs.pair_sheet(self.previous, self.current, tag, n)
        with self.assertRaises(ValueError):
            pairs.pair_sheet(self.current, self.current, 'demo', 1)
        for mutation in (lambda s: s['inputs']['X31'].update(A='b' * 64), lambda s: s['pairs'].reverse(),
                         lambda s: s['pairs'][0].update(B=''), lambda s: s['pairs'][0].update(repeat=True),
                         lambda s: s['pairs'][0].update(A='https://example.test/private'),
                         lambda s: s['pairs'][0].update(A='token=do-not-store'),
                         lambda s: s['pairs'][0].update(history=[]), lambda s: s['pairs'].pop(),
                         lambda s: s.update(score=5), lambda s: s.update(series='new')):
            filled = deepcopy(self.filled)
            mutation(filled)
            with self.assertRaises(ValueError):
                pairs.prepare(self.expected, filled)
        self.assertFalse(self.library.materials())

    def test_review_uses_exact_answer_and_input_not_its_display_position(self):
        reading = self.record()
        self.assertFalse(read_archive(self.library).replies)
        self.assertEqual(len(reading.replies), 8)
        a, b, c, d, e, f, *_ = reading.replies
        self.assertEqual(a.study.case, 'X31')
        self.assertEqual(a.context, b.context)
        self.assertIn('星海', a.context[0][0])
        self.assertNotEqual(a.context, d.context)
        self.assertEqual(a.study.repeat, 1)
        self.assertEqual(f.study.repeat, 2)
        check_pair(self.library, (b.sample, a.sample))
        with self.assertRaises(StoreError):
            check_pair(self.library, (a.sample, f.sample))
        self.assertFalse(self.library.samples())
        for entry, value in ((a, 'like'), (b, 'miss'), (d, 'unsure')):
            row = replace(entry.sample, kind=value, comment='本机感受不外传')
            self.library.save_sample(row)
            self.assertEqual(revisit(self.library, row).study, entry.study)
            with self.assertRaises(StoreError):
                self.library.save_sample(replace(entry.sample, kind=value))
        saved = self.library.samples()
        summary = pairs.study_progress(self.current, reading, saved)
        self.assertEqual(summary['revisit'], {'L09': ['X31']})
        self.assertEqual(summary['comparisons'], {'X31': {'只有另一版像她': 1, '尚无成对判断': 1},
                                                   'X32': {'尚无成对判断': 2}})
        self.assertEqual(summary['counts'], {'相同输入·偏离': 1, '其他输入·像她': 1, '相同输入·待观察': 1,
                                              '其他输入·未评': 3, '相同输入·未评': 2})
        self.assertFalse(lab.author_signals(saved)['count'])
        rolled_back = pairs.study_progress(self.previous, reading, saved)
        self.assertFalse(rolled_back['revisit'])
        self.assertEqual(rolled_back['comparisons']['X31']['只有当前版像她'], 1)
        untested = deepcopy(self.current)
        for row in untested['cases']:
            row['assembled'] = lab.digest('new request')
        self.assertFalse(pairs.study_progress(untested, reading, saved)['comparisons'])
        both = pairs.study_progress(self.current, reading, [replace(r, kind='miss') for r in saved])
        self.assertEqual(both['comparisons']['X31']['两边都偏离'], 1)
        self.assertEqual(both['comparisons']['X32'], {'尚无成对判断': 2})
        with redirect_stdout(io.StringIO()) as log:
            self.assertEqual(lab.main(['--lesson', 'L09', '--author']), 0)
        self.assertIn('试读偏离，复查 --lesson L09 X31', log.getvalue())
        for private in ('云山', '你看哪部', '本机感受', a.reference, 'P1-trial', b.study.assembled):
            self.assertNotIn(private, str(summary))
            if private != b.study.assembled:
                self.assertNotIn(private, log.getvalue())
        self.assertNotIn('本机感受'.encode(), self.library.path.read_bytes())
        self.assertFalse(self.library.notes())
        self.filled['pairs'][0]['A'] = '同名的另一句。'
        with self.assertRaises(ValueError):
            pairs.save(self.library, 'P1-trial', pairs.prepare(self.expected, self.filled))

    def test_disallow_logs_prompts_and_unrelated_sources(self):
        rows = json.loads(pairs.prepare(self.expected, self.filled))
        for broken in (dict(rows[0], instructions='任何提示词'), dict(rows[0], history=[dict(role='system', content='system')]),
                       dict(rows[0], history=[dict(role='user', content='普通话', extra=True)]),
                       dict(rows[0], inputs={'A': 'x'}), dict(rows[0], case='谁的名字'), dict(rows[0], B='')):
            with self.assertRaises(ValueError):
                study_content('manual', [broken])
        with self.assertRaises(ValueError):
            study_content('manual', [rows[0], rows[0]])
        for category, name, data in [('模拟试读', 'P1-trial.json', rows), (STUDY_CATEGORY, 'bad.name.json', rows),
                                     (STUDY_CATEGORY, 'log.json', [dict(rows[0], private_data='不要显示')])]:
            archive(self.library, io.BytesIO(json.dumps(data).encode()), name, category)
        empty = read_archive(self.library, studies=True)
        self.assertFalse(empty.replies)
        self.assertEqual(empty.skipped, 1)
        self.assertFalse(read_archive(self.library).replies)

    def test_read_across_draws_without_scoring_phrases_or_leaking_their_text(self):
        examples = [
            ('《星海》！', '啊，顺嘴问的。《星海》！'),
            ('我想看《星海》。', '选《星海》。我顺嘴一问。'),
            ('我选《星海》。', '刚才顺嘴问了句。就《星海》。'),
        ]
        history = [dict(role='user', content='想看《星海》还是《云山》？')]
        rows = [dict(case='X34', history=history, A=a, B=b) for a, b in examples]
        self.assertFalse(pairs.reread_cases(rows[:2]))
        self.assertEqual(pairs.reread_cases(rows), ['X34'])
        self.assertEqual(pairs.reread_cases([dict(r, A=r['B'], B=r['A']) for r in rows]), ['X34'])
        self.assertFalse(pairs.reread_cases([dict(r, B='想看《云山》') for r in rows]))
        self.assertFalse(pairs.reread_cases([dict(r, B=r['A']) for r in rows]))
        self.assertFalse(pairs.reread_cases([dict(r, case=str(n)) for n, r in enumerate(rows)]))

    def test_delivery_replay_points_back_to_current_inputs_without_exposing_or_rating_answers(self):
        reply = '怎么又让我选。现在就决定。还是《云山》。'
        for item in self.filled['pairs']:
            if item['case'] == 'X31':
                item['B'] = reply
            else:
                item['A'] = '一段特别长的回答里面还有很多内容，刚才的话说得有些远了。' * 5
        reading = self.record()
        with patch('socket.socket.connect', side_effect=AssertionError), \
                patch('app.ai_author.AuthorLibrary.samples', side_effect=AssertionError):
            stats = pairs.delivery_report(self.current, reading, 'P1-trial')
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(lab.main(['--lesson', 'L09', '--delivery', 'P1-trial']), 0)
        self.assertEqual(stats['cases']['X31']['current'], 'B')
        self.assertEqual(stats['cases']['X31']['B'], dict(n=2, raw=len(reply), first=len(reply),
                                                         several=2, paused=0, overlap=2))
        self.assertEqual(stats['totals']['A']['paused'], 2)
        self.assertEqual(stats['totals']['B']['n'], 4)
        self.assertEqual(stats['related'], {'L09': ['X31']})
        self.assertIn('可连读核对 --lesson L09 X31', output.getvalue())
        for phrase in ('怎么又让我选', '一段特别长', '云山', '你看哪部', reading.replies[0].reference):
            self.assertNotIn(phrase, str(stats) + output.getvalue())
        historical = deepcopy(self.current)
        for row in historical['cases']:
            row['assembled'] = lab.digest('a third version')
        again = pairs.delivery_report(historical, reading, 'P1-trial')
        self.assertFalse(again['related'] or again['cases']['X31']['current'])
        self.assertEqual(again['totals'], stats['totals'])
        self.assertEqual(pairs.delivery_report(self.previous, reading, 'P1-trial')['cases']['X31']['current'], 'A')
        with self.assertRaises(ValueError):
            pairs.delivery_report(self.current, reading, 'missing')
        for broken in (reading.replies[1:], reading.replies + reading.replies[:1],
                       (replace(reading.replies[0], context=()),) + reading.replies[1:]):
            with self.assertRaises(ValueError):
                pairs.delivery_report(self.current, replace(reading, replies=broken), 'P1-trial')
        self.assertFalse(self.library.samples() or self.library.notes())

    def test_offline_cli_preview_is_inert_and_save_is_idempotent(self):
        before, filled = self.folder / 'before.json', self.folder / 'filled.json'
        before.write_text(json.dumps(self.previous), 'utf8')
        filled.write_text(json.dumps(self.filled), 'utf8')
        args = ['--lesson', 'L09', '--against', str(before), '--repeats', '2', '--series', 'P1-trial']
        with patch('socket.socket.connect', side_effect=AssertionError), patch('app.ai_assistant.load', side_effect=AssertionError):
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(pairs.main(args), 0)
            self.assertEqual(json.loads(output.getvalue()), self.expected)
            args += ['--answers', str(filled)]
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(pairs.main(args), 0)
                self.assertFalse(self.library.materials())
                with patch.object(pairs, 'author_workspace', return_value=False), patch('sys.stderr', io.StringIO()):
                    with self.assertRaises(SystemExit):
                        pairs.main(args + ['--save'])
                self.assertFalse(self.library.materials())
                self.assertEqual(pairs.main(args + ['--save']), 0)
                self.assertEqual(pairs.main(args + ['--save']), 0)
            self.assertEqual(len(self.library.materials()), 1)
            self.assertNotIn('云山', output.getvalue())
            self.assertFalse(self.library.samples())


if __name__ == '__main__':
    unittest.main()
