"""A public exercise link must not be an implicit review, export or training example."""
from copy import deepcopy
import os
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.ai_prompt_suite import read_suite
from tools.yachiyo_checkpoints import TOPICS, practice_notes
from tools.yachiyo_draft_practice import PAIRS, practice_pair
from tools.yachiyo_drafts import BOOKS, RewriteBook


class DraftPracticeTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.lessons = read_suite()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        place = patch.dict(os.environ, LOCALAPPDATA=temp.name, APPDATA=temp.name)
        place.start()
        self.addCleanup(place.stop)

    def test_each_published_link_matches_its_book_episode_and_public_lesson(self):
        matched = set()
        for source in BOOKS.values():
            book = RewriteBook(source)
            self.assertIn(book.key, PAIRS)
            self.assertFalse(book.path.exists())
            for scene in book.scenes:
                first = scene.turns[0].code
                row = practice_pair(book.key, first, self.cases)
                if not row:
                    self.assertNotIn(first, PAIRS[book.key])
                    continue
                key, a, b = row
                lesson = self.lessons[key]
                self.assertNotEqual(a, b)
                for code in (a, b):
                    self.assertIn(code, TOPICS)
                    self.assertIn(code, lesson['replay'] + lesson['variants'] + lesson['controls'])
                    self.assertFalse({'records', 'record_days_ago', 'rounds'}.intersection(self.cases[code]))
                matched.add((book.key, first))
        self.assertEqual(matched, {(k, first) for k, index in PAIRS.items() for first in index})

    def test_prompt_or_previous_line_changes_disable_the_old_pair(self):
        b = RewriteBook(BOOKS['01'])
        args = b.key, '22'
        self.assertEqual(practice_pair(*args, self.cases), ('L21', 'X151', 'X153'))
        self.assertFalse(practice_pair('0' * 64, '22', self.cases))
        self.assertFalse(practice_pair(b.key, '23', self.cases))
        deck = {k: deepcopy(self.cases[k]) for k in ('X151', 'X153')}
        deck['X153']['prior'][0][1] = '我没答应呀。'
        self.assertFalse(practice_pair(*args, deck))
        deck['X153'] = self.cases['X153']
        deck['X151']['ask'] += '不等我了吗？'
        self.assertFalse(practice_pair(*args, deck))
        del deck['X151']
        self.assertFalse(practice_pair(*args, deck))

    def test_report_requires_an_explicit_edit_with_contiguous_evidence(self):
        book = RewriteBook(BOOKS['01'])
        notes = lambda: list(practice_notes(book, self.cases, self.lessons))
        self.assertFalse(notes())
        for key in ('22', '23', '24'):
            book.lines[key] = book.original[key]
        self.assertFalse(notes())
        book.lines['24'] = '这段临时改稿不进报告。'
        self.assertEqual(notes(), ['复查 22 至 24 轮  L21  X151 / X153'])
        self.assertFalse(list(practice_notes(book, self.cases, {})))
        del book.lines['22']
        self.assertFalse(notes())
        book.mark_unsuitable('22')
        self.assertFalse(notes())
        book.mark_unsuitable('22', False)
        book.lines['22'] = ''
        self.assertFalse(notes())
        self.assertFalse(book.path.exists())
