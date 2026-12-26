"""Checkpoint immutability, source restrictions and explicit, local-only ratings."""
from contextlib import ExitStack, closing
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.ai_author import ConversationSample
from app.ai_archive_replies import ArchivedReply, StudySide
from app.ai_prompt_suite import read_suite
from tools import yachiyo_checkpoints as checkpoints
from tools.yachiyo_checkpoints import FIXED, included, matching_samples, put, review_report, summary
from tools.yachiyo_feedback import Feedback, Review, verify, read_offline, read_study, offline_path, version_key, encode


class Checkpoints(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        local = patch.dict(os.environ, LOCALAPPDATA=temp.name)
        local.start()
        self.addCleanup(local.stop)
        self.meta = dict(slot='20261221-1302', commit='5'*40)
        self.sample = ConversationSample('在听什么？', '我先听一小段。', provider='qwen')
        self.review = Review(**self.meta, case='X47', origin='live', sample=self.sample)

    def test_only_reviewed_inputs(self):
        self.assertTrue(all(included(name) for name in FIXED))
        self.assertTrue(included('app/ui/yachiyo_motion.py'))
        for path in ('config.json', 'app/ai_profile.json', 'app/ai_../x.py', 'app/ai_.pdf', 'docs/notes.md',
                     'assets/ai/yachiyo_dialogue_examples.json', 'app/../assets/ai/yachiyo_knowledge.json',
                     '.env', 'private/key.txt', 'app/ui/ai_Test.cmd', 'app/ui/ai_test.py/secret'):
            self.assertFalse(included(path), path)

    def test_slot_format_and_dates(self):
        for slot in ('20261301-1301', '20261221-2571', '../20261221-1301', 'a'*18):
            with self.assertRaises(ValueError):
                version_key(slot, '5'*40)

    def test_never_replace_an_edition(self):
        files = {'tools/yachiyo_experience.py': b'original'}
        target = put(self.root, files, self.meta)
        with self.assertRaises(FileExistsError):
            put(self.root, files, self.meta)
        self.assertEqual(verify(target)['commit'], self.meta['commit'])
        (target / next(iter(files))).write_bytes(b'different')
        with self.assertRaises(ValueError):
            verify(target)

    def test_staging_keeps_the_current_shortcut_until_activation(self):
        files = {'tools/yachiyo_experience.py': b'original', 'evaluations/yachiyo/cases.json': b'[]'}
        python = self.root / 'python.exe'
        python.touch()
        python.with_name('pythonw.exe').touch()
        before = '20261221-1102'
        later = '20261221-1502'
        slot = self.meta['slot']
        pointer = self.root / '打开最新版.cmd'
        with ExitStack() as stack:
            stack.enter_context(patch.object(checkpoints, 'HOME', self.root))
            stack.enter_context(patch.object(checkpoints, 'PYTHON', python))
            stack.enter_context(patch.object(checkpoints, 'git', return_value=self.meta['commit'].encode()))
            stack.enter_context(patch.object(checkpoints, 'files_from', return_value=files))
            stack.enter_context(patch('app.ai_release.validate_release_data'))
            stack.enter_context(patch('tools.yachiyo_prompt_lab.replay', return_value={'cases': []}))
            stack.enter_context(patch('builtins.print'))
            run = stack.enter_context(patch.object(checkpoints, 'check', return_value='OK'))
            checkpoints.create(before, '已发出的版本', {}, False)
            old = pointer.read_bytes()
            self.assertEqual(old, checkpoints.POINTER.format(before).encode())
            stamp = checkpoints.create(slot, '下一版', {}, False, stage_only=True)
            checkpoints.create(later, '还在检查', {}, False, stage_only=True)
            self.assertEqual(old, pointer.read_bytes())
            self.assertEqual(run.call_count, 6)
            self.assertEqual(stamp, sha256((self.root / slot / 'version.json').read_bytes()).hexdigest())
            checkpoints.activate(slot, stamp)
            self.assertEqual(pointer.read_bytes(), checkpoints.POINTER.format(slot).encode())
            self.assertEqual(run.call_count, 6)
            self.assertNotIn(later, pointer.read_text('utf8'))

    def test_staged_launchers_before_the_shared_runtime_still_activate(self):
        with patch.object(checkpoints, 'HOME', self.root):
            with patch.object(checkpoints, 'LAUNCH', checkpoints._ORIGINAL_LAUNCH):
                target = put(self.root, {'tools/yachiyo_experience.py': b'original'}, self.meta)
            stamp = sha256((target / 'version.json').read_bytes()).hexdigest()
            self.assertNotEqual(checkpoints.LAUNCH, checkpoints._ORIGINAL_LAUNCH)
            checkpoints.activate(self.meta['slot'], stamp)
            self.assertEqual(checkpoints.current_slot(), self.meta['slot'])

    def test_activation_requires_the_reviewed_files_and_manifest(self):
        script = 'tools/yachiyo_experience.py'
        target = put(self.root, {script: b'original'}, self.meta)
        stamp = sha256((target / 'version.json').read_bytes()).hexdigest()
        pointer = self.root / '打开最新版.cmd'
        with patch.object(checkpoints, 'HOME', self.root):
            with self.assertRaises(ValueError):
                checkpoints.activate(self.meta['slot'], '0'*64)
            self.assertFalse(pointer.exists())
            (target / script).write_bytes(b'different')
            with self.assertRaises(ValueError):
                checkpoints.activate(self.meta['slot'], stamp)
            self.assertFalse(pointer.exists())
            with self.assertRaises(ValueError):
                checkpoints.activate('../20261221-1302', stamp)

    def test_activation_preserves_a_custom_or_newer_shortcut(self):
        target = put(self.root, {'tools/yachiyo_experience.py': b'original'}, self.meta)
        stamp = sha256((target / 'version.json').read_bytes()).hexdigest()
        pointer = self.root / '打开最新版.cmd'
        with patch.object(checkpoints, 'HOME', self.root):
            for value in ('我的入口', checkpoints.POINTER.format('20261221-1502')):
                pointer.write_bytes(value.encode())
                with self.assertRaises(ValueError):
                    checkpoints.activate(self.meta['slot'], stamp)
                self.assertEqual(pointer.read_bytes(), value.encode())
            pointer.unlink()
            checkpoints.activate(self.meta['slot'], stamp)
            checkpoints.activate(self.meta['slot'], stamp)
            self.assertEqual(pointer.read_bytes(), checkpoints.POINTER.format(self.meta['slot']).encode())

    def test_review_types_and_validation(self):
        self.assertFalse(Feedback().path.exists())
        self.review.validate()
        self.assertEqual(Feedback().read(), ([], 0))
        self.assertFalse(Feedback().path.exists())
        for wrong in (replace(self.review, origin='offline'), replace(self.review, case='../'),
                      replace(self.review, sample=replace(self.sample, provider='')),
                      replace(self.review, sample=replace(self.sample, question='')),
                      replace(self.review, sample=replace(self.sample, comment='a'*301))):
            with self.assertRaises(ValueError):
                Feedback().save(wrong)
        self.assertFalse(Feedback().path.exists())

    def test_encryption_failure_has_no_plaintext_fallback(self):
        with patch('tools.yachiyo_feedback._dpapi', side_effect=OSError()):
            with self.assertRaises(OSError):
                Feedback().save(self.review)
        self.assertFalse(Feedback().path.exists())

    def test_mismatched_or_missing_deck(self):
        self.assertEqual(read_offline(self.meta), {})
        path = offline_path(**self.meta)
        path.parent.mkdir(parents=True)
        path.write_bytes(b'wrong')
        with self.assertRaises(ValueError):
            read_offline(self.meta)
        if os.name == 'nt':
            data = encode({'X47': ['听到啦。']})
            path.write_bytes(data)
            self.assertEqual(read_offline(dict(self.meta, offline_hash=sha256(data).hexdigest())),
                             {'X47': ['听到啦。']})

    def test_comparison_deck_must_have_exact_pairs(self):
        path = offline_path(**self.meta)
        path.parent.mkdir(parents=True)
        path.write_bytes(b'opaque')
        meta = dict(self.meta, offline_hash=sha256(path.read_bytes()).hexdigest())
        answers = {'X47': ['本版']}
        others = {'X47': ['对照']}
        with patch('tools.yachiyo_feedback.decode', return_value=dict(format=2, answers=answers, others=others)):
            self.assertEqual(read_study(meta), (answers, others))
            self.assertEqual(read_offline(meta), answers)
        for bad in (['wrong'], {'X47': ['']}, {'X47': ['第一句', '第二句']}, {'X46': ['别的题']}):
            with patch('tools.yachiyo_feedback.decode', return_value=dict(format=2, answers=answers, others=bad)):
                with self.assertRaises(ValueError):
                    read_study(meta)

    def test_draw_uses_only_two_sides_of_the_same_archived_pair(self):
        cases, _ = read_suite()
        case = cases['X61']
        def reply(side, text, digest):
            study = StudySide('X61', 1, 'P2-004', side, digest)
            sample = ConversationSample(case['ask'], text, archive_ref='f'*32 + ':1' + side)
            return ArchivedReply(sample, 'study', tuple(map(tuple, case['prior'])), study=study)
        def pair(*rows):
            return matching_samples(rows, {'X61': 'current'}, cases, ('X61',))
        left, right = reply('A', '老提示。', 'old'), reply('B', '新提示。', 'current')
        self.assertEqual(pair(right, left), dict(format=2, answers={'X61': ['新提示。']}, others={'X61': ['老提示。']}))
        self.assertFalse(pair(left, replace(right, context=())))
        self.assertFalse(pair(replace(left, study=replace(left.study, repeat=2)), right))
        self.assertFalse(pair(replace(left, study=replace(left.study, series='P1-003')), right))
        self.assertFalse(pair(left, replace(right, sample=replace(right.sample, archive_ref='a'*32 + ':1B'))))
        self.assertFalse(pair(left, reply('B', '来自更早的设定。', 'stale')))
        self.assertFalse(pair(reply('A', '相同提示。', 'current'), right))
        with self.assertRaises(ValueError):
            pair(left, right, left)

    def test_cannot_delete_other_records_or_silently_overwrite(self):
        if os.name != 'nt':
            self.skipTest('Windows profile encryption')
        f = Feedback()
        f.save(self.review)
        with self.assertRaises(sqlite3.IntegrityError):
            f.save(self.review)
        with closing(sqlite3.connect(f.path)) as db, db:
            db.execute('INSERT INTO reviews VALUES (?, ?)', ('bad', b'broken'))
        self.assertEqual(f.read(), ([self.review], 1))
        with self.assertRaises(ValueError):
            f.delete(replace(self.review, commit='0'*40))
        self.assertEqual(f.read(), ([self.review], 1))
        f.delete(self.review)
        self.assertEqual(f.read(), ([], 1))


class FeedbackReport(TestCase):
    def setUp(self):
        self.cases, self.lessons = read_suite()
        self.code = 'X61'
        self.report = dict(cases=[dict(id=self.code, assembled='current')])
        self.meta = dict(inputs={self.code: 'current'})
        self.stamp = ('20261221-1502', 'c'*40)

    def item(self, *, key='X61', kind='miss', provider='deepseek', question=None):
        sample = ConversationSample(question or self.cases[key]['ask'], '（挥手）私有回答。', kind,
                                    comment='私有评语', provider=provider, focus='voice', rewrite='私有改写')
        return Review(*self.stamp, key, 'live' if provider else 'offline', sample)

    def test_replay_only_deliberate_misses_for_a_verified_public_scenario(self):
        with patch('tools.yachiyo_checkpoints._edition', return_value=(self.meta, self.cases)):
            info = review_report(self.report, [self.item(kind='like'), self.item(kind='unsure')])
            self.assertFalse(info['batches'][0]['revisit'])
            info = review_report(self.report, [self.item(), self.item(), self.item(kind='like')], 2)
            row = info['batches'][0]
            self.assertEqual(info['skipped'], 2)
            self.assertEqual(row['revisit'], {('L11', '与当前输入相同'): [self.code]})
            self.assertEqual(row['counts']['与当前输入相同', 'miss'], 2)
            for hidden in ('私有', '挥手', self.cases[self.code]['ask']):
                self.assertNotIn(hidden, repr(info))

    def test_same_question_changed_context_and_old_fingerprint_are_distinct(self):
        for stamp, label in ((dict(inputs={self.code: 'older'}), '历史输入'), ({}, '未记录输入')):
            with patch('tools.yachiyo_checkpoints._edition', return_value=(stamp, self.cases)):
                row = review_report(self.report, [self.item()])['batches'][0]
                self.assertEqual(row['revisit'], {('L11', label): [self.code]})
        other = {self.code: dict(self.cases[self.code], prior=[])}
        with patch('tools.yachiyo_checkpoints._edition', return_value=(self.meta, other)):
            row = review_report(self.report, [self.item(), self.item(question='改过的问题')])['batches'][0]
            self.assertEqual(row['counts'], {('旧题面', 'miss'): 1, ('题面或来源待核对', 'miss'): 1})
            self.assertFalse(row['revisit'])

    def test_no_pooling_across_providers_or_simulated_and_live_conversations(self):
        offline = self.item(provider='')
        items = [self.item(), self.item(provider='qwen', kind='unsure'), offline]
        with patch('tools.yachiyo_checkpoints._edition', return_value=(self.meta, self.cases)), \
                patch('tools.yachiyo_checkpoints.read_offline', return_value={self.code: [offline.sample.answer]}):
            batches = review_report(self.report, items)['batches']
            self.assertEqual(len(batches), 3)
            self.assertEqual([(b['origin'], b['provider'], bool(b['revisit'])) for b in batches], [
                ('live', 'deepseek', True), ('live', 'qwen', False), ('offline', '', True)])
        with patch('tools.yachiyo_checkpoints._edition', return_value=(self.meta, self.cases)), \
                patch('tools.yachiyo_checkpoints.read_offline', return_value={}):
            self.assertFalse(review_report(self.report, [offline])['batches'][0]['revisit'])

    def test_an_unrelated_question_can_only_raise_a_clue(self):
        report = dict(cases=[dict(id=code, assembled='now') for code in self.cases])
        items = [self.item(key='', question='你好'), self.item(key='', question='再见', kind='like')]
        with patch('tools.yachiyo_checkpoints._edition', side_effect=FileNotFoundError()):
            row = review_report(report, items)['batches'][0]
        self.assertFalse(row['revisit'])
        self.assertEqual(row['manual'], {'voice': 1})
        self.assertIn('gesture', row['related']['L06'])
        self.assertNotIn('私有', repr(row))

    def test_no_cross_version_read_outside_the_registered_workspace(self):
        with patch('app.ai_baseline.author_workspace', return_value=False), \
                patch.object(Feedback, 'read') as read, self.assertRaises(ValueError):
            summary(self.report)
        read.assert_not_called()
