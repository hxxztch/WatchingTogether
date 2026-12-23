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

    def test_comparisons_follow_the_tension_in_the_scene(self):
        expected = {
            '01': {'46': ('L44', 'X402', 'X403'), '61': ('L34', 'X327', 'X333')},
            '02': {'04': ('L44', 'X401', 'X399'), '13': ('L45', 'X405', 'X408'),
                   '19': ('L48', 'X424', 'X425'), '22': ('L49', 'X430', 'X432'),
                   '43': ('L46', 'X412', 'X413')},
        }
        for number, rows in expected.items():
            book = RewriteBook(BOOKS[number])
            for code, pair in rows.items():
                with self.subTest(book=number, first=code):
                    self.assertEqual(practice_pair(book.key, code, self.cases), pair)
                    _, left, right = pair
                    self.assertFalse(practice_pair(book.key, code, {left: self.cases[left]}))
                    self.assertFalse(practice_pair(book.key, code, {right: self.cases[right]}))

    def test_public_practice_history_is_independent_of_the_authors_choices(self):
        book = RewriteBook(BOOKS['02'])
        ask = lambda: practice_pair(book.key, '43', self.cases)
        before = ask()
        self.assertEqual([len(self.cases[c]['prior']) for c in before[1:]], [1, 2])
        for key in ('43', '44', '45'):
            book.lines[key] = '写给本机试读的替代句子。'
        self.assertEqual(ask(), before)
        self.assertEqual(list(practice_notes(book, self.cases, self.lessons)),
                         ['复查 43 至 45 轮  L46  X412 / X413'])
        del book.lines['44']
        book.mark_unsuitable('44')
        self.assertEqual(ask(), before)
        self.assertFalse(list(practice_notes(book, self.cases, self.lessons)))
        self.assertFalse(book.path.exists())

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
