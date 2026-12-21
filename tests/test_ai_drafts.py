"""Review copies do not become live prompts, ratings or personal memories."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_reply import delivery_batches, display_part
from app.ai_voice import voice_hint
from tools.yachiyo_drafts import RewriteBook, read_book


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
