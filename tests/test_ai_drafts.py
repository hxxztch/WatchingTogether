"""Review copies do not become live prompts, ratings or personal memories."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_reply import delivery_batches, display_part
from app.ai_voice import voice_hint
from tools.yachiyo_drafts import BOOKS, RewriteBook, read_book


class DraftTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.place = Path(temp.name)
        local = patch.dict(os.environ, LOCALAPPDATA=temp.name, APPDATA=temp.name)
        local.start()
        self.addCleanup(local.stop)

    def test_three_turn_scenes(self):
        scenes = read_book()
        self.assertEqual(len(scenes), 24)
        self.assertEqual(len({t.code for s in scenes for t in s.turns}), 72)
        book = RewriteBook()
        self.assertEqual(sum(len(t.splitlines()) for t in book.original.values()), 104)
        self.assertFalse(book.path.exists())
        for s in scenes:
            self.assertEqual(len(s.turns), 3)
            for t in s.turns:
                with self.subTest(code=t.code):
                    groups = delivery_batches(t.answer, t.question)
                    self.assertEqual(len(groups), 1, t.code)
                    self.assertEqual([x.strip() for x in groups[0]], t.answer.splitlines())
                    self.assertEqual(''.join(groups[0]), t.answer)
                    self.assertNotIn('（', t.answer)

    def test_second_collection_separate_from_the_first(self):
        b = RewriteBook(BOOKS['02'])
        self.assertNotEqual(b.key, RewriteBook().key)
        self.assertEqual(len(b.scenes), 16)
        self.assertEqual(len(b.original), 48)
        for scene in b.scenes:
            for turn in scene.turns:
                with self.subTest(code=turn.code):
                    batches = delivery_batches(turn.answer, turn.question)
                    self.assertEqual(len(batches), 1)
                    self.assertEqual([display_part(p) for p in batches[0]], turn.answer.splitlines())
        self.assertEqual(len(b.original['02'].splitlines()), 4)
        if os.name == 'nt':
            b.mark_unsuitable('01')
            b.lines['03'] = '我想到一个好主意。'
            b.save()
            self.assertFalse(RewriteBook().reviewed)
            self.assertEqual(RewriteBook(BOOKS['02']).reviewed, {'01', '03'})

    def test_real_prompts_respect_full_clauses(self):
        for provider in ('qwen', 'deepseek'):
            for ask in ('怎么你也来玩了？', '你是谁呀？', '以后只用一句话回答。', '我想听你讲讲自己的故事。'):
                msgs = messages_for([dict(role='user', content=ask)], dict(provider=provider, learning_mode='off'))
                system = msgs[0]['content']
                self.assertIn('一句完整的口语', system)
                self.assertIn('顺着上一句的意思', system)
                self.assertNotIn('几个字也行', system)
                self.assertNotIn('另一个小八肯定也想在家里睡懒觉', str(msgs))
        for setting in ('brief', 'first_person'):
            text = voice_hint({setting}, refined={setting})
            self.assertNotIn('半句话也行', text)
            self.assertNotIn('省掉主语', text)

    def test_simple_greeting_is_distinct_from_introduction(self):
        def current(line):
            return messages_for([dict(role='user', content=line)], {'learning_mode': 'off'})
        for line in ('小八在吗？', '小八，早上好呀', '你好啊，小八', '你好'):
            cue = current(line)[-1]['content']
            self.assertIn('别问他为什么来', cue)
            self.assertNotIn('自我介绍', cue)
        for line in ('可以做个自我介绍吗', '我是新来的，请问你是谁呀？', '初次见面，小八你叫什么名字'):
            msgs = current(line)
            self.assertIn('用“我是”', msgs[-1]['content'])
            self.assertNotIn('月见八千代，八千岁，在月读当', str(msgs))
        self.assertNotIn('别问他为什么来', current('你好呀，小八能给我讲个故事吗？')[-1]['content'])

    def test_preserve_connected_speech_and_freestanding_punchlines(self):
        for head in ('可是', '小八', '因为', '我', '后来'):
            line = head + '\n我也想试一次呀。'
            self.assertEqual(delivery_batches(line), [[line]])
            self.assertEqual(display_part(line), head + '我也想试一次呀。')
        self.assertEqual(delivery_batches('我还是会害羞的呀。\n所以，达咩。'),
                         [['我还是会害羞的呀。\n', '所以，达咩。']])
        self.assertEqual(delivery_batches('我来。\n她呢？', '原样复述'), [['我来。\n她呢？']])

    def test_line_breaks_do_not_bypass_explicit_pauses(self):
        answer = '我很喜欢他们一起追赶最后一班列车的那一段，明明两个人都快跑不动了。\n毕竟这里的他们都还不知道，要是错过了这趟车，还要过多久才能见面。'
        self.assertEqual(len(delivery_batches(answer)), 1)
        self.assertEqual(len(delivery_batches(answer, one_sentence=True)), 2)
        self.assertEqual(len(delivery_batches(answer.replace('\n', '\n\n'))), 2)
        self.assertEqual(len(delivery_batches('你' + '真的' * 15 + '喜欢吗？\n你' + '真的' * 15 + '会去吗？')), 2)
        self.assertEqual(delivery_batches('Yaoyaro～！我是小八。'), [['Yaoyaro～！我是小八。']])
        self.assertEqual(delivery_batches('好呀！我想去。'), [['好呀！', '我想去。']])

    def test_encrypted_review_explicit_changes_only(self):
        if os.name != 'nt':
            self.skipTest('Uses Windows user encryption')
        first, other = RewriteBook(), RewriteBook()
        scene = first.scenes[0]
        first.lines.update({'01': '我是试写的新句子呀。\n这是后来补上的一句。', '02': first.original['02'], '03': ''})
        self.assertFalse(first.path.exists())
        first.save()
        self.assertFalse(first.changed)
        self.assertNotIn('试写的新句子'.encode(), first.path.read_bytes())
        book = RewriteBook()
        self.assertEqual(book.lines, first.lines)
        self.assertEqual(book.revised(), ['01', '03'])
        self.assertIn('原句保留', book.excerpt(scene))
        self.assertIn('删掉这轮回答', book.excerpt(scene))
        self.assertEqual(book.excerpt(first.scenes[1]), '')
        self.assertNotIn('试写的新句子', str(messages_for([dict(role='user', content=scene.turns[0].question)], {})))
        other.lines['04'] = '另一个窗口'
        with self.assertRaisesRegex(ValueError, '另一个窗口'):
            other.save()
        self.assertEqual(RewriteBook().lines, first.lines)
        book.lines.clear()
        book.save()
        self.assertFalse(RewriteBook().lines)

    def test_validation(self):
        b = RewriteBook()
        for value in (['invalid'], {'99': ''}, {'03': '字'*2001}, {'01': 1}):
            with self.assertRaises(ValueError):
                b.validate(value)
        file = self.place / 'bad.md'
        file.write_text('# 试写\n\n## 01　测试\n\n**03　你**　测试\n', 'utf8')
        with self.assertRaises(ValueError):
            read_book(file)

    def test_asking_for_a_new_case_does_not_vote_on_the_line(self):
        if os.name != 'nt':
            self.skipTest('Uses Windows user encryption')
        b = RewriteBook()
        b.lines.update({'01': b.original['01'], '02': '新改的一行。', '03': ''})
        b.save()
        before = b.previous
        self.assertEqual(b.counts(), dict(kept=1, edited=1, removed=1, unsuitable=0, pending=69))
        with self.assertRaises(ValueError):
            b.mark_unsuitable('01')
        with self.assertRaises(ValueError):
            b.mark_unsuitable('92')
        other = RewriteBook()
        b.mark_unsuitable('04')
        b.save()
        again = RewriteBook()
        self.assertEqual(again.previous, before)
        self.assertEqual(again.lines, b.lines)
        self.assertEqual(again.unsuitable, {'04'})
        self.assertEqual(again.revised(), ['02', '03'])
        self.assertEqual(again.counts(), dict(kept=1, edited=1, removed=1, unsuitable=1, pending=68))
        self.assertIn('换题', again.excerpt(again.scenes[1]))
        self.assertNotIn(again.original['04'], again.excerpt(again.scenes[1]))
        other.lines['05'] = '过期窗口的改动。'
        with self.assertRaises(ValueError):
            other.save()
        self.assertEqual(RewriteBook().previous, before)
        again.lines['04'] = '不能同时换题和改答。'
        with self.assertRaises(ValueError):
            again.save()
        again.mark_unsuitable('04', False)
        again.save()
        self.assertEqual(RewriteBook().unsuitable, set())
        self.assertNotIn('过期窗口'.encode(), b.path.read_bytes())

    def test_script_reading_is_a_local_snapshot_with_explicit_gaps(self):
        b = RewriteBook()
        scene = b.scenes[0]
        pending = b.reading(scene)
        self.assertTrue(all(row.state == 'pending' and row.current == row.original for row in pending))
        self.assertFalse(b.changed)
        b.lines.update({'01': '我把这句改了。\n下一句也改了。', '02': ''})
        b.mark_unsuitable('03')
        edited, deleted, skipped = b.reading(scene)
        self.assertEqual((edited.original, edited.current), (b.original['01'], b.lines['01']))
        self.assertEqual((deleted.question, deleted.current), (scene.turns[1].question, ''))
        self.assertEqual(deleted.original, b.original['02'])
        self.assertEqual((skipped.state, skipped.question, skipped.original, skipped.current),
                         ('unsuitable', '', '', ''))
        b.lines['01'] = b.original['01']
        self.assertEqual(b.reading(scene)[0].state, 'kept')
        self.assertNotEqual(edited.current, b.lines['01'])
        self.assertEqual(pending[2].question, scene.turns[2].question)
        self.assertFalse(b.path.exists())

    def test_readable_runs_are_bounded_by_reviews_within_one_scene(self):
        from itertools import product
        from tools.yachiyo_drafts import Reading, review_gap, review_runs

        valid = ('kept', 'edited')
        for labels in product((*valid, 'pending', 'removed', 'unsuitable'), repeat=3):
            rows = [Reading(str(i), state, '问题不进报告', '原答不进报告', '改稿不进报告')
                    for i, state in enumerate(labels)]
            runs = review_runs(rows)
            with self.subTest(labels=labels):
                self.assertEqual([int(c) for run in runs for c in run.codes],
                                 [i for i, state in enumerate(labels) if state in valid])
                for run in runs:
                    start, end = int(run.codes[0]), int(run.codes[-1])
                    self.assertEqual(list(map(int, run.codes)), list(range(start, end + 1)))
                    self.assertTrue(end == 2 or labels[end + 1] not in valid)
                    self.assertTrue(start == 0 or labels[start - 1] not in valid)
                    self.assertEqual(bool(review_gap(run)), start > 0)
                    gaps = []
                    while start > 0 and labels[start - 1] not in valid:
                        start -= 1
                        gaps.insert(0, (str(start), labels[start]))
                    self.assertEqual(list(run.preceding), gaps)
                    self.assertNotIn('不进报告', repr(run) + review_gap(run))

    def test_feedback_reports_counts_and_missing_context_without_draft_text(self):
        from tools.yachiyo_checkpoints import draft_notes
        from tools.yachiyo_drafts import Reading, message_changes

        b = RewriteBook()
        self.assertEqual(list(draft_notes(b)), [])
        b.mark_unsuitable('01')
        b.lines['02'] = '这段临时改稿只留在本机。'
        b.lines['03'] = b.original['03']
        b.lines['04'] = ''
        b.lines['05'] = b.original['05']
        b.lines['08'] = '这是另一份临时改稿。'
        notes = '\n'.join(draft_notes(b))
        self.assertIn('改写轮次 02、08', notes)
        self.assertIn('删答轮次 04', notes)
        self.assertIn('问题不合适 01', notes)
        self.assertIn('01 换题。第 02、03 轮', notes)
        self.assertIn('04 删答。第 05 轮', notes)
        self.assertIn('07 待评', notes)
        self.assertIn('含改写的连续对白 02、03', notes)
        self.assertNotIn('03、04', notes)
        self.assertNotIn('临时改稿', notes)
        self.assertNotIn(b.original['03'], notes)
        self.assertFalse(b.path.exists())
        rows = (Reading('01', 'edited', '猜猜看。', '小八\n想听听。', '猜到了！是扇子吧？'),
                Reading('02', 'edited', '然后呢？', '我听到了。接着呢？', '后来呢？'),
                Reading('03', 'removed', '不给评分', '原答。', ''))
        self.assertEqual(message_changes(rows), (('01', 1, 2), ('02', 2, 1)))

    def test_book_review_status_and_atomic_subset(self):
        for source in BOOKS.values():
            b = RewriteBook(source)
            b.lines.update({'01': b.original['01'], '02': '第二轮的新答。', '03': ''})
            b.mark_unsuitable('04')
            self.assertEqual([b.status(f'{i:02d}') for i in range(1, 6)],
                             ['kept', 'edited', 'removed', 'unsuitable', 'pending'])
            self.assertEqual(b.available_to_replace, set(b.original) - {'01', '02', '03', '04'})
            for protected in ('01', '02', '03', '04', '99'):
                with self.assertRaises(ValueError):
                    b.mark_pending(['05', protected])
                self.assertEqual(b.unsuitable, {'04'})
            self.assertFalse(b.mark_pending([]))
            self.assertEqual(b.mark_pending(['05', '06', '05']), {'05', '06'})
            self.assertEqual(b.unsuitable, {'04', '05', '06'})
            self.assertEqual(b.revised(), ['02', '03'])
            self.assertFalse(b.path.exists())

    def test_unsaved_resets_saved_answers_and_stale_window_are_protected(self):
        if os.name != 'nt':
            self.skipTest('Uses Windows user encryption')
        b = RewriteBook(BOOKS['02'])
        b.lines.update({'01': b.original['01'], '02': '另一版回答。', '03': ''})
        b.mark_unsuitable('04')
        b.save()
        payload = b.previous
        stale = RewriteBook(BOOKS['02'])
        stale.lines.clear()
        stale.mark_unsuitable('04', False)
        self.assertEqual(stale.counts()['pending'], 48)
        self.assertEqual(len(stale.available_to_replace), 44)
        for code in ('01', '02', '03', '04'):
            with self.assertRaises(ValueError):
                stale.mark_pending(['05', code])
        stale.mark_pending(['06'])
        b.mark_pending(['05'])
        b.save()
        with self.assertRaisesRegex(ValueError, '另一个窗口'):
            stale.save()
        after = RewriteBook(BOOKS['02'])
        self.assertEqual(after.previous, payload)
        self.assertEqual(after.unsuitable, {'04', '05'})
        self.assertEqual(after.lines, b.lines)
        self.assertTrue(stale.changed)
        self.assertEqual(stale.unsuitable, {'06'})
        self.assertFalse(RewriteBook(BOOKS['01']).reviewed)

    def test_case_only_review_is_reversible(self):
        if os.name != 'nt':
            self.skipTest('Uses Windows user encryption')
        b = RewriteBook()
        b.mark_unsuitable('01')
        b.save()
        self.assertFalse(b.saved)
        reader = RewriteBook()
        self.assertEqual(reader.unsuitable, {'01'})
        self.assertEqual(reader.reviewed, {'01'})
        reader.mark_unsuitable('01', False)
        reader.save()
        self.assertEqual(RewriteBook().reviewed, set())
