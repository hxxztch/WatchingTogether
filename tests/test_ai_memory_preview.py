"""Single-question memory checks are local projections, never conversations."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock, patch

from app.ai_assistant import messages_for
from app.ai_edition import PublicNote
from app.ai_growth import GrowthTurn
from app.ai_learning import habit_record, personal_record
from app.ai_memory_store import NotebookSnapshot
from app.ai_trial import compare_memory_example, inspect_memory


def _pointer(row):
    return row.uid, row.changed


class MemoryPreviewTests(TestCase):
    def setUp(self):
        self.taste = personal_record('preference', '我喜欢吃草莓松饼')
        self.choice = personal_record('event', '上次你选了《雨夜》，我选了《鲸落》')
        self.show = personal_record('event', '我们上周一起看完了彩排')
        self.records = (self.taste, self.choice, self.show,
                        personal_record('preference', '我喜欢吃布丁', pending=True),
                        replace(personal_record('preference', '我喜欢吃橘子'), state='replaced'),
                        habit_record('brief', evidence='这句私人评价不能抄出去'))
        for name in ('app.ai_assistant._open_chat', 'app.ai_assistant.search', 'app.ai_assistant.load',
                     'app.ai_assistant.trial_notes', 'app.ai_dialogue_examples.load_dialogue_examples',
                     'app.ai_growth.MemoryStore', 'app.ai_growth.GrowthTurn.commit'):
            stop = patch(name, side_effect=AssertionError(name))
            stop.start()
            self.addCleanup(stop.stop)

    def test_returns_only_version_pointers_to_approved_records(self):
        report = inspect_memory(self.records, '还记得我喜欢吃什么吗？')
        self.assertTrue(report.checked)
        self.assertEqual(report.matches, (_pointer(self.taste),))
        self.assertIn('一次只说一句', report.summary)
        self.assertNotIn('这句私人评价', repr(report))
        for row in self.records[:-1]:
            self.assertNotIn(row.text, repr(report))
        self.assertFalse(inspect_memory(self.records, '你自己爱吃松饼吗？').matches)
        self.assertFalse(inspect_memory([], '还记得我喜欢吃什么吗？').matches)

    def test_voice_layers_are_local_and_do_not_promote_an_instruction_into_the_base(self):
        rows = [habit_record('brief', evidence='私人反馈甲'), habit_record('music/no_questions'),
                habit_record('plain', pending=True), replace(habit_record('listen'), state='replaced')]
        store = Mock(snapshot=lambda: NotebookSnapshot(tuple(rows)))
        q = '这次详细讲讲《Remember》的来历吧。'
        report = inspect_memory(rows, q)
        for provider in ('deepseek', 'qwen', 'custom'):
            prefs = {'learning_mode': 'auto', 'provider': provider}
            turn = GrowthTurn(q, prefs, store=store)
            history = [dict(role='user', content=q)]
            packet = messages_for(history, dict(prefs, _growth=turn))
            with patch.object(GrowthTurn, 'explain_habits'):
                self.assertEqual(packet, messages_for(history, dict(prefs, _growth=GrowthTurn(q, prefs, store=store))))
            refs = turn.references
            base, saved, actual = refs.habit_steps
            self.assertIn('基础版', base)
            self.assertNotIn('一次只说一句', base)
            self.assertIn('一次只说一句', saved)
            self.assertIn('聊音乐时', saved)
            self.assertNotIn('一次只说一句', actual)
            self.assertIn('本轮按对话调整', actual)
            self.assertTrue(actual.endswith('、'.join(refs.habits)))
            self.assertTrue(report.summary.endswith('\n'.join(refs.habit_steps)))
            for text in ('私人反馈甲', '少用撒娇', '倾诉时先听'):
                self.assertNotIn(text, str(refs))
            self.assertNotIn('私人反馈甲', str(packet))
            self.assertNotIn('本轮按对话调整', str(packet))
            self.assertFalse(turn.one_sentence)
        self.assertIn('本轮含个人调整', inspect_memory(rows, '你喜欢哪首歌？').summary)
        self.assertNotIn('聊音乐时', inspect_memory(rows, '你喜欢哪部电影？').summary)
        self.assertIn('本轮沿用基础版', inspect_memory(rows[1:], '你喜欢哪部电影？').summary)
        self.assertNotIn('本轮', inspect_memory(rows, '《Remember》的现实作曲是谁？').summary)

    def test_an_exception_can_restore_a_default_for_just_one_turn(self):
        profile = {'version': 5, 'habits': ['brief']}
        rows = [habit_record('brief', False)]
        with patch('app.ai_growth.baseline', return_value=profile):
            result = inspect_memory(rows, '这次只说一句')
            self.assertEqual(result.summary.splitlines()[-3:], [
                '基础版　平常一次只说一句', '个人调整后　无附加习惯', '本轮按对话调整　平常一次只说一句'])
            self.assertIn('本轮含个人调整　无附加习惯', inspect_memory(rows, '早呀').summary)
            repeated = inspect_memory([habit_record('brief', evidence='这段不展示')], '早呀')
            self.assertIn('本轮含个人调整　平常一次只说一句（加强）', repeated.summary)
            self.assertNotIn('这段不展示', repeated.summary)

    def test_paused_growth_only_attributes_session_feedback_to_this_conversation(self):
        q = '你喜欢哪部电影？'
        history = [dict(role='user', content='以后少反问我'), dict(role='assistant', content='嗯。'),
                   dict(role='user', content=q)]
        turn = GrowthTurn(q, {'learning_mode': 'off'})
        messages_for(history, dict(_growth=turn))
        self.assertEqual(len(turn.references.habit_steps), 2)
        self.assertNotIn('个人调整', str(turn.references.habit_steps))
        self.assertIn('少用反问', turn.references.habit_steps[-1])
        messages_for(history[-1:], dict(_growth=turn))
        self.assertIn('本轮沿用基础版', turn.references.habit_steps[0])
        self.assertNotIn('少用反问', str(turn.references.habit_steps))

    def test_public_knowledge_can_bridge_words_without_exposing_the_note(self):
        question = '还记得上次试音吗'
        note = PublicNote('knowledge', '演出准备', '这里是不会出现在结果里的正文。', '彩排、试音')
        with patch('app.ai_assistant.released_notes', return_value=(note,)):
            found = inspect_memory(self.records, question)
            self.assertEqual(found.matches, (_pointer(self.show),))
            self.assertIn(note.title, found.summary)
            self.assertNotIn(note.text, found.summary)
            self.assertNotIn(note.topics, found.summary)
        with patch('app.ai_assistant.released_notes', return_value=(replace(note, kind='persona'),)):
            self.assertFalse(inspect_memory(self.records, question).matches)
        self.assertFalse(inspect_memory(self.records, question).matches)

    def test_rephrasing_reuses_the_lookup_without_saving_or_restoring_the_reply(self):
        q = '你刚说的话像背台词，换成你现在自己想说的。'
        another = '你怎么又反过来问我？'
        before = '上次我说过喜欢吃什么？'
        store = Mock(snapshot=lambda: NotebookSnapshot(self.records))
        prefs = {'learning_mode': 'auto', 'memory': '【聊吃喝时】食物便签\n【聊音乐时】音乐便签'}
        old = '上一条被否定的回答。'
        dialog = [{'role': 'user', 'content': before}, {'role': 'assistant', 'content': old}]
        report = inspect_memory(self.records, q, before)
        self.assertEqual(report.matches, (_pointer(self.taste),))
        for line in (q, another):
            turn = GrowthTurn(line, prefs, store=store)
            dialog.append({'role': 'user', 'content': line})
            packet = messages_for(dialog, dict(prefs, _growth=turn))
            self.assertIn('食物便签', packet[1]['content'])
            self.assertNotIn('音乐便签', packet[1]['content'])
            self.assertIn(self.taste.text, packet[1]['content'])
            self.assertNotIn(old, str(packet))
            self.assertEqual(tuple(turn.references.memories), report.matches)
            self.assertTrue(all(r.kind == 'habit' for r in turn.proposals))
            self.assertIn('他在问自己的喜好', packet[-1]['content'])
            dialog.append({'role': 'assistant', 'content': old})
        for change in ('别说松饼了，我问的是电影。', '你说的话像背台词，别提以前了。',
                       '别考虑我的口味，你想吃什么？', '先不聊了。', '换个话题，我想听一首歌。'):
            turn = GrowthTurn(change, prefs, store=store)
            packet = messages_for(dialog + [dict(role='user', content=change)], dict(prefs, _growth=turn))
            self.assertNotIn('食物便签', packet[1]['content'], change)
            self.assertNotIn(self.taste.text, packet[1]['content'], change)
        for flag in ('web_search', 'local_reference'):
            history = [dialog[0], dict(dialog[1], **{flag: True}), dict(role='user', content=q)]
            turn = GrowthTurn(q, prefs, store=store)
            packet = messages_for(history, dict(prefs, _growth=turn))
            self.assertNotIn('食物便签', packet[1]['content'])
            self.assertFalse(turn.references.memories)

    def test_edition_links_follow_a_rephrase_but_not_a_change_of_topic(self):
        note = PublicNote('knowledge', '演出准备', '不应出现在预览摘要里的正文。', '彩排、试音')
        old = '还记得上次试音吗'
        with patch('app.ai_assistant.released_notes', return_value=(note,)):
            report = inspect_memory(self.records, '你刚说的话像背台词', old)
            self.assertIn(note.title, report.summary)
            self.assertNotIn(note.text, report.summary)
            self.assertEqual(report.matches, (_pointer(self.show),))
            self.assertFalse(inspect_memory(self.records, '换个话题，我不想聊了。', old).matches)

    def test_matches_ordinary_chat_on_new_question_and_elliptical_followup(self):
        store = Mock()
        store.snapshot.return_value = NotebookSnapshot(self.records)
        prefs = {'learning_mode': 'auto'}
        for question, previous in (('我上次选了哪部？', ''), ('那你呢？', '我上次选了哪部？'),
                                   ('我们一起看完了《鲸落》吗？', ''), ('我喜欢吃什么？', ''),
                                   ('你还记得我们一起做过什么吗？', ''), ('我不喜欢吃草莓松饼了', '')):
            with self.subTest(question=question):
                check = inspect_memory(self.records, question, previous)
                history = [{'role': 'user', 'content': s} for s in (previous, question) if s]
                turn = GrowthTurn(question, prefs, store=store)
                messages_for(history, dict(prefs, _growth=turn))
                self.assertEqual(check.matches, tuple(turn.references.memories))
        self.assertEqual(inspect_memory(self.records, '那你呢？', '我上次选了哪部？').matches,
                         (_pointer(self.choice),))
        self.assertFalse(inspect_memory(self.records, '我们一起看完了《鲸落》吗？').matches)
        self.assertFalse(inspect_memory(self.records, '我不喜欢吃草莓松饼了').matches)
        store.add.assert_not_called()

    def test_non_chat_is_skipped_even_in_context(self):
        with patch('app.ai_trial.recall_references', side_effect=AssertionError('should stop before retrieval')):
            for text in ('帮我创建房间', '联网搜索月读', '记住：我爱喝茶', '密钥=占位', '请给我小说原文'):
                with self.subTest(text=text):
                    for question, previous in ((text, ''), ('那我呢？', text)):
                        result = inspect_memory(self.records, question, previous)
                        self.assertFalse(result.checked)
                        self.assertNotIn(text, result.summary)
                        self.assertFalse(result.matches)
            self.assertFalse(inspect_memory(self.records, ' ').checked)

    def test_adding_and_removing_a_knowledge_group_only_affects_the_simulated_record(self):
        note = PublicNote('knowledge', '演出准备', '内文不应出现在试查窗口里。', '彩排、试音')
        persona = replace(note, kind='persona')
        examples = (('event', '我们上周一起看完了彩排', '还记得上次试音吗？'),
                    ('preference', '我喜欢在彩排前喝水', '还记得我的试音习惯吗？'))
        with patch('app.ai_assistant.released_notes', side_effect=AssertionError('unexpected fallback')):
            for example in examples:
                old, new = compare_memory_example((), (note,), *example)
                self.assertEqual((bool(old.matches), bool(new.matches)), (False, True))
                self.assertNotIn(note.title, old.summary)
                self.assertIn(note.title, new.summary)
                self.assertNotIn(note.text, new.summary)
                self.assertNotIn(example[1], repr(new))
                for replacement in ((), (persona,)):
                    old, new = compare_memory_example((note,), replacement, *example)
                    self.assertEqual((bool(old.matches), bool(new.matches)), (True, False))
            old, new = compare_memory_example((), (note,), 'event', examples[0][1], '联网搜索试音')
            self.assertFalse(old.checked or new.checked)
            with self.assertRaises(ValueError):
                compare_memory_example((), (note,), 'habit', '不要用动作描写', '还记得试音吗？')
            with self.assertRaises(ValueError):
                compare_memory_example((), (note,), 'event', '密码=占位', '还记得试音吗？')
