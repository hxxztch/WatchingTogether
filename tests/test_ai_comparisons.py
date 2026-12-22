"""A historical voice trial cannot be mistaken for a checkpoint review or a chat."""
from contextlib import redirect_stdout
from dataclasses import replace
import io
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from app.ai_prompt_suite import read_suite
from tools.yachiyo_checkpoints import comparison_summary
from tools.yachiyo_comparisons import Comparison, Comparisons
from tools.yachiyo_feedback import Feedback


def samples():
    deck, _ = read_suite()
    for i, case in enumerate(('X112', 'X113', 'X126')):
        row = deck[case]
        yield Comparison(case, 'local-fake', row['ask'], row.get('prior', []), '旧稿样本', '实验样本',
                         str(i*2) * 64, str(i*2+1) * 64, 'A' if i == 1 else 'B')


@skipUnless(os.name == 'nt', 'Windows protected storage')
class BlindComparisons(TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=root.name, APPDATA=root.name)
        env.start()
        self.addCleanup(env.stop)
        self.root = Path(root.name)
        self.items = list(samples())
        self.series = '20261222-MOCK'
        self.assertTrue(Comparisons.path().is_relative_to(self.root))
        self.assertFalse(Comparisons.path().exists())
        with self.assertRaises(ValueError):
            Comparisons()
        self.assertFalse(Comparisons.path().exists())

    def test_only_distinct_real_inputs_with_encrypted_history(self):
        for bad in [self.items[0], replace(self.items[0], before_digest='bad'),
                    replace(self.items[0], question=''), replace(self.items[0], history=[['one']]),
                    replace(self.items[0], new_side='X'), replace(self.items[0], before='')]:
            with self.assertRaises(ValueError):
                Comparisons.install(self.series, [self.items[0], bad])
        self.assertFalse(Comparisons.path().exists())
        Comparisons.install(self.series, self.items)
        with self.assertRaises(sqlite3.IntegrityError):
            Comparisons.install(self.series, self.items[::-1])
        a = Comparisons()
        self.assertEqual(a.items, self.items)
        self.assertEqual(a.items[0].answers(), ('旧稿样本', '实验样本'))
        self.assertEqual(a.items[1].answers(), ('实验样本', '旧稿样本'))
        self.assertFalse(Feedback().path.exists())
        a.save(1, 'A', '这句我喜欢')
        self.assertFalse(Feedback().path.exists())
        for word in ['旧稿样本', '实验样本', '这句我喜欢', 'local-fake', self.items[0].question, self.items[1].history[0][1]]:
            self.assertNotIn(word.encode(), a.path().read_bytes())
        self.assertEqual(Comparisons().votes[1].note, '这句我喜欢')
        with self.assertRaises(ValueError):
            a.save(1, 'bad')
        with self.assertRaises(ValueError):
            a.save(1, 'neither', 'x'*1201)
        self.assertTrue(Comparisons().votes[1].blind)

    def test_reveal_is_persistent_rewriting_and_withdrawal_cannot_restore_blindness(self):
        Comparisons.install(self.series, self.items)
        a = Comparisons()
        with self.assertRaises(ValueError):
            a.reveal(0)
        a.save(0, 'B')
        a.reveal(0)
        self.assertTrue(Comparisons().votes[0].blind)
        self.assertEqual(a.counts()['local-fake', '盲选', 'candidate'], 1)
        a.save(0, 'A')
        self.assertFalse(a.votes[0].blind)
        self.assertEqual(a.counts()['local-fake', '看过来源', 'before'], 1)
        a.withdraw(0)
        b = Comparisons()
        self.assertTrue(b.votes[0].revealed)
        self.assertFalse(b.votes[0].choice or b.votes[0].note)
        b.save(0, 'neither')
        b.save(1, 'skip')
        b.save(2, 'both')
        self.assertEqual(b.counts()['local-fake', '看过来源', 'neither'], 1)
        self.assertEqual(b.counts()['local-fake', '盲选', 'skip'], 1)
        self.assertEqual(b.counts()['local-fake', '盲选', 'both'], 1)
        b.withdraw(2)
        self.assertTrue(b.votes[2].blind)

    def test_simultaneous_windows_and_separate_experiments(self):
        Comparisons.install(self.series, self.items)
        a, b = Comparisons(), Comparisons()
        a.save(0, 'A', '本机备注')
        b.save(1, 'skip')
        with self.assertRaises(ValueError):
            b.save(0, 'B')
        self.assertFalse(b.votes[0].choice)
        c = Comparisons()
        self.assertEqual(c.votes[0].note, '本机备注')
        self.assertEqual(c.votes[1].choice, 'skip')
        extra = '20261222-SECOND'
        Comparisons.install(extra, self.items)
        self.assertEqual(Comparisons().series, extra)
        self.assertFalse(any(v.choice for v in Comparisons().votes))
        self.assertEqual(Comparisons(self.series).votes, c.votes)

    def test_report_includes_no_free_text_or_wrong_links(self):
        self.items[2] = replace(self.items[2], question='后改的旧题面')
        Comparisons.install(self.series, self.items)
        a = Comparisons()
        a.save(0, 'A', '只有作者自己能看到这句')
        a.save(1, 'skip')
        a.save(2, 'B')
        out = io.StringIO()
        with redirect_stdout(out):
            comparison_summary()
        text = out.getvalue()
        for expected in ('历史实验', 'L17', '单独换题', '旧题面', '原提示', '首轮调整', '有评语'):
            self.assertIn(expected, text)
        for secret in (a.votes[0].note, a.items[0].question, a.items[2].question, 'L19', '实验样本'):
            self.assertNotIn(secret, text)
