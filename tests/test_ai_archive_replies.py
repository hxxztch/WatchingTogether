"""Archived statements are material for human reading, never ordinary chat or release results."""
from dataclasses import asdict, replace
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from app.ai_archive_replies import check_pair, read_archive, revisit
from app.ai_assistant import messages_for
from app.ai_author import AuthorLibrary, ConversationSample, archive
from app.ai_edition import Preview, setting_reviews
from app.ai_memory_store import MemoryStore, StoreError
from app.ai_review_patterns import review_features
from app.ai_trial import HabitReviewGroup, Opening, inspect_opening
from app.ai_tuning import review_evidence
from tools.yachiyo_studio import register


QUESTION = '能给我讲讲这首歌吗？'
ANSWER = '最初我还只会哼前面那一段。'
FOLLOW = [{'role': 'user', 'content': '这是虚构的手写前文。'},
          {'role': 'assistant', 'content': '这是旧版原来的上一句。'},
          {'role': 'user', 'content': QUESTION}]


class ReadArchivedReplies(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        local = patch.dict(os.environ, LOCALAPPDATA=tmp.name)
        local.start()
        self.addCleanup(local.stop)
        register()
        self.library = AuthorLibrary()

    def put(self, name, data, category='人格盲评'):
        content = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.assertTrue(archive(self.library, io.BytesIO(content), name, category))

    def follow(self):
        self.put('comparison.json', [{'history': FOLLOW, 'answer': ANSWER, 'arm': 'before'}], '人物关系评测')
        return read_archive(self.library).replies[0]

    def test_only_known_answer_sets_and_explicit_context_are_read(self):
        self.put('before-prompts.json', [{'question': QUESTION, 'answer': '从不显示的系统词'}])
        self.put('application-comparison.json', [{'question': QUESTION, 'answer': '手动导入的文件'}], '调研手记')
        self.put('app-blind-input.json', [{'question': QUESTION, 'A': '不重复读甲', 'B': '不重复读乙'}])
        self.put('skill-blind-key.json', [{'question': QUESTION, 'A': '不读取答案表', 'B': '不读取答案表'}])
        self.put('skill-blind-input.json', [{'question': QUESTION, 'A': '旧题甲回答', 'B': '旧题乙回答'}])
        self.put('after.json', {'cases': [{'prompt': QUESTION, 'answer': '  只留回答  ', 'id': 'old_long_history',
                                           'instructions': '系统原件不带入'}], 'model': '私有模型参数'}, '历史试聊')
        self.put('comparison.json', [{'history': FOLLOW, 'answer': ANSWER, 'arm': 'before',
                                      'requested_model': '不带入的模型名'}], '人物关系评测')
        self.put('final-conversation.json', [{'question': QUESTION, 'answer': '连续题第一条'},
                                             {'question': '那你呢？', 'answer': '连续题第二条'}])
        before = self.library.path.read_bytes()
        with patch('app.ai_assistant._open_chat', side_effect=AssertionError('network')):
            result = read_archive(self.library)
        self.assertEqual((result.skipped, result.unreadable), (0, 0))
        rows = {r.sample.answer: r for r in result.replies}
        self.assertEqual(set(rows), {ANSWER, '旧题甲回答', '旧题乙回答', '只留回答', '连续题第一条', '连续题第二条'})
        self.assertEqual(len({r.reference for r in result.replies}), 6)
        self.assertEqual(rows[ANSWER].context, ((FOLLOW[0]['content'], FOLLOW[1]['content']),))
        self.assertEqual(rows[ANSWER].sample.turn, 2)
        for key in ('连续题第二条', '只留回答'):
            self.assertIsNone(rows[key].context)
            self.assertIn('未附前文', rows[key].context_label)
            self.assertGreater(rows[key].sample.turn, 1)
        for marker in ('私有模型参数', '系统原件不带入', '不带入的模型名', '不读取答案表'):
            self.assertNotIn(marker, str(result))
        self.assertEqual(self.library.samples(), [])
        self.assertEqual(before, self.library.path.read_bytes())

    def test_reading_suggestions_use_known_ids_and_need_two_distinct_answers(self):
        self.put('after.json', {'cases': [
            {'id': 'greeting', 'prompt': '聊聊今天？', 'answer': '今天呀。'},
            {'id': 'exact_allow', 'prompt': '这首歌呢？', 'answer': '同名题号，出处不同。'},
        ]}, '历史试聊')
        self.put('question-ownership-final.json', {'cases': [
            {'id': 'correction', 'prompt': '你听错了。', 'answer': '我听岔了。'},
            {'id': 'exact_allow', 'prompt': QUESTION, 'answer': ANSWER},
        ]}, '历史试聊')
        self.put('application-comparison.json', [
            {'question': '聊聊今天？', 'answer': '今天又熬夜了。'},
            {'question': '这首歌呢？', 'answer': '另一个回答。'},
            {'question': '你听错了。', 'answer': '我听岔了。'},
            {'question': QUESTION, 'answer': '可以呀。'},
        ])
        result = read_archive(self.library)
        self.assertEqual(list(result.starters().items()), [('聊聊今天？', '日常闲聊'), (QUESTION, '《Remember》')])
        self.library.save_sample(replace(result.replies[0].sample, kind='miss'))
        self.assertEqual(read_archive(self.library).starters(), result.starters())
        self.put('after.json', {'cases': [{'id': 'other', 'prompt': '聊聊今天？', 'answer': '不同版本。'}]}, '历史试聊')
        self.assertEqual(read_archive(self.library).starters(), {QUESTION: '《Remember》'})

    def test_reading_pair_verifies_both_sources_without_saving_either(self):
        self.put('skill-blind-input.json', [{'question': QUESTION, 'A': ANSWER, 'B': '你想听哪一段？'}])
        first, second = (e.sample for e in read_archive(self.library).replies)
        before = self.library.path.read_bytes()
        check_pair(self.library, (second, first))
        for pair in ((), (first,), (first, first), (first, replace(second, question='别的问题？')),
                     (second, replace(first, answer='替换了第一条。')), (first, replace(second, answer='替换了第二条。')),
                     (first, replace(second, turn=3)), (first, replace(second, archive_ref='a' * 32 + ':1A'))):
            with self.assertRaises(StoreError):
                check_pair(self.library, pair)
        self.assertFalse(self.library.samples())
        self.assertEqual(before, self.library.path.read_bytes())

    def test_skip_unsupported_history_sensitive_fragments_and_broken_pairs(self):
        bad = [dict(history=['bad data'], answer=ANSWER), dict(history=FOLLOW[:-1], answer=ANSWER),
               dict(history=[dict(role='system', content=QUESTION)], answer=ANSWER),
               dict(history=[dict(role='user', content='密码：不该出现的文字')] + FOLLOW[1:], answer=ANSWER),
               dict(history=FOLLOW, answer=''), dict(history=FOLLOW, answer=None),
               dict(history=FOLLOW, answer='字' * 1201), dict(history=FOLLOW, answer='token=do-not-store'),
               dict(history=FOLLOW, answer='房间地址 wss://example.test/abc'),
               dict(history=FOLLOW * 7, answer=ANSWER)]
        self.put('comparison.json', bad + [dict(history=FOLLOW, answer=ANSWER)], '人物关系评测')
        self.put('skill-blind-input.json', [{'question': QUESTION, 'A': '不展示残缺对照', 'B': ''}])
        self.put('after.json', {'cases': 4}, '历史试聊')
        self.put('before.json', b' ' * (128 * 1024 + 1), '历史试聊')
        result = read_archive(self.library)
        self.assertEqual([r.sample.answer for r in result.replies], [ANSWER])
        self.assertEqual((result.skipped, result.unreadable), (len(bad) + 1, 2))

    def test_newest_only_but_a_saved_review_still_refers_to_the_exact_previous_source(self):
        entry = self.follow()
        self.library.save_sample(entry.sample)
        self.put('comparison.json', [dict(history=FOLLOW, answer='新版回答')], '人物关系评测')
        latest, = read_archive(self.library).replies
        self.assertEqual(latest.sample.answer, '新版回答')
        self.assertNotEqual(latest.reference, entry.reference)
        self.assertEqual(revisit(self.library, entry.sample).sample.answer, ANSWER)
        self.put('comparison.json', b'{', '人物关系评测')
        result = read_archive(self.library)
        self.assertFalse(result.replies)
        self.assertEqual(result.unreadable, 1)
        self.assertEqual(revisit(self.library, entry.sample).reference, entry.reference)
        with self.library.connect(write=True) as db:
            db.execute('DELETE FROM chunks WHERE id=?', (entry.reference.split(':')[0],))
        with self.assertRaises(StoreError):
            revisit(self.library, entry.sample)
        self.assertEqual(self.library.samples(), [entry.sample])
        self.library.delete_sample(entry.sample)

    def test_archive_identity_cannot_be_reused_as_a_trial_or_attached_to_different_words(self):
        row = self.follow().sample
        self.assertEqual(row.source, 'archive')
        for change in (dict(archive_ref='abc'), dict(base_version='a' * 64), dict(provider='deepseek'),
                       dict(turn=201), dict(turn=-1), dict(archive_ref=23), dict(retry='重新说', retry_kind='like'),
                       dict(comparison='b' * 64, alternative='另一句'), dict(blind_first='candidate')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.library.save_sample(replace(row, **change))
        for change in (dict(question='我换了个问题。'), dict(answer='调换原回答。'), dict(turn=1),
                       dict(archive_ref='b' * 32 + ':1R'), dict(archive_ref=row.archive_ref[:-1] + 'A')):
            with self.subTest(change=change), self.assertRaises(StoreError):
                self.library.save_sample(replace(row, **change))
        self.assertFalse(self.library.samples())
        self.library.save_sample(row)
        with self.assertRaisesRegex(StoreError, '已经有评价'):
            self.library.save_sample(replace(row, uid='c' * 32, kind='miss'))
        for change in (dict(archive_ref=''), dict(question='偷偷换问题'), dict(answer='偷偷换回答')):
            with self.assertRaises(ValueError):
                self.library.revise_sample(row, replace(row, **change))
        revised = replace(row, kind='like', focus='persona', comment='喜欢这个说法', rewrite='自己的改法')
        self.library.revise_sample(row, revised)
        with self.assertRaises(StoreError):
            revisit(self.library, row)
        self.assertEqual(revisit(self.library, revised).reference, row.archive_ref)
        with self.assertRaises(StoreError):
            self.library.delete_sample(row)
        self.library.delete_sample(revised)
        self.assertEqual(read_archive(self.library).replies[0].reference, row.archive_ref)
        self.assertFalse(self.library.samples())

    def test_only_an_explicit_comment_guides_a_manual_trial_and_only_the_question_is_reusable(self):
        sample = self.follow().sample
        words = replace(sample, kind='miss', focus='voice', rewrite='别用旁白。私人的改写。')
        self.assertFalse(review_evidence([words]))
        reviewed = replace(words, comment='她又反问了')
        self.library.save_sample(reviewed)
        self.assertEqual(review_evidence([reviewed]), {'no_questions': {reviewed.uid: True}})
        group = HabitReviewGroup.from_samples('no_questions', [reviewed])
        item, = group.openings(self.library)
        self.assertEqual((item.question, item.turn), (QUESTION, 2))
        self.assertEqual(self.library.review_questions(), (QUESTION,))
        self.assertNotIn(ANSWER, str(Opening.from_sample(reviewed)))
        before = Preview.current()
        after = replace(before, habits=dict(before.habits, habits=['no_questions']))
        self.assertEqual(inspect_opening(before, after, item).state, 'context')
        self.assertEqual(list(setting_reviews([reviewed], 'b' * 64)), [])
        prompts = messages_for([dict(role='user', content=QUESTION)], {'learning_mode': 'auto'})
        for marker in (ANSWER, reviewed.archive_ref, reviewed.comment, reviewed.rewrite, FOLLOW[0]['content'],
                       FOLLOW[1]['content']):
            self.assertNotIn(marker, str(prompts))
            self.assertNotIn(marker.encode(), self.library.path.read_bytes())
        self.assertFalse(self.library.notes())
        self.assertFalse(MemoryStore().records())
        self.assertEqual(Preview.current(), before)
        self.library.delete_sample(reviewed)
        with self.assertRaises(StoreError):
            group.openings(self.library)

    def test_grades_from_independent_old_runs_do_not_count_as_a_repeated_opening(self):
        self.put('application-comparison.json',
                 [{'question': QUESTION, 'answer': '我记得那天很热。你想听哪一段？'},
                  {'question': '今天想去哪里？', 'answer': '我记得那天很热。'}])
        rows = [r.sample for r in read_archive(self.library).replies]
        found = review_features(rows)
        self.assertIn('handoff', found[rows[0].uid])
        self.assertFalse(any('opening' in x for x in found.values()))

    def test_legacy_reviews_and_author_registration(self):
        old = ConversationSample('这是一句旧提问', '这是一句旧回答')
        from app.ai_author import _dpapi
        payload = asdict(old)
        payload.pop('archive_ref')
        with self.library.connect(write=True) as db:
            db.execute('INSERT INTO samples VALUES (?, ?)', (old.uid, _dpapi(json.dumps(payload).encode(), encrypt=True)))
        self.assertEqual(self.library.samples(), [old])
        self.assertFalse(read_archive(self.library).replies)
        with patch.object(sys, 'frozen', True, create=True):
            with self.assertRaises(StoreError):
                read_archive(self.library)
            with self.assertRaises(StoreError):
                AuthorLibrary()
        self.assertTrue(Path(self.library.path).is_file())
