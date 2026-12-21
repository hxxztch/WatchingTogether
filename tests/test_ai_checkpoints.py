"""Checkpoint immutability, source restrictions and explicit, local-only ratings."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.ai_author import ConversationSample
from tools.yachiyo_checkpoints import FIXED, included, put
from tools.yachiyo_feedback import Feedback, Review, verify, read_offline, offline_path, version_key, encode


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
