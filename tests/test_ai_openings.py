"""The author can compare a set of real questions without replaying the private reviews."""
from dataclasses import replace
import unittest
from unittest.mock import Mock, patch

from app.ai_assistant import messages_for
from app.ai_author import ConversationSample
from app.ai_edition import NoteTrial, Preview, PublicNote
from app.ai_providers import PROVIDERS
from app.ai_memory_store import StoreError
from app.ai_trial import HabitReviewGroup, Opening, inspect_opening, inspect_trial, shared_history


RAIN = PublicNote('persona', '听见雨声', '她对雨落在屋檐上的节奏特别敏感。', '下雨')
CURRENT = Preview({'version': 1, 'habits': ['natural', 'own_opinion']}, ())
HABITS = {'version': 2, 'habits': ['natural', 'own_opinion', 'music/no_credits']}
CANDIDATE = Preview(HABITS, (RAIN,))


class OpeningTests(unittest.TestCase):
    def test_habit_group_rechecks_only_selected_reviews_and_keeps_no_private_text(self):
        one = ConversationSample('哪首歌呢？', '私存的回答。', 'miss', '她又反问了', rewrite='私存的改写。')
        second = ConversationSample('明天想去哪儿？', '这里。', 'like', '可以反问了')
        later = ConversationSample(' 哪首歌呢？ ', '试聊回复', 'neither', '她又问回来了', comparison='a' * 64,
                                   turn=3, alternative='另一条试聊回复')
        library = Mock()
        library.saved_samples.return_value = [one, second, later]
        group = HabitReviewGroup.from_samples('no_questions', [one, second, later])
        questions = group.openings(library)
        self.assertEqual(questions, (Opening(one.question, turn=3), Opening(second.question)))
        library.saved_samples.assert_called_once_with([one.uid, second.uid, later.uid])
        library.samples.assert_not_called()
        for text in (one.answer, one.comment, one.rewrite, later.alternative, second.comment, later.comparison):
            self.assertNotIn(text, str((questions, group)))
        self.assertNotIn(one.question, str(group))
        for changes in ({'question': '改过提问'}, {'comment': '可以反问了'}, {'rewrite': ''}, {'kind': 'unsure'}):
            library.saved_samples.return_value = [replace(one, **changes), second, later]
            with self.assertRaises(StoreError):
                group.openings(library)
        with self.assertRaises(StoreError):
            HabitReviewGroup.from_samples('brief', [one])
        with self.assertRaises(StoreError):
            HabitReviewGroup.from_samples('no_questions', [one, replace(second, focus='knowledge')])

    def test_one_manual_exchange_can_ground_several_followups_but_never_enters_report(self):
        common = (('下雨天你想听哪首歌？', '那我想听听你怎么说。'),)
        transport = dict(provider='custom', model='local', endpoint='', api_key='')
        for question in ('那后来呢？', '你为什么是听我说，我又不是彩叶。'):
            item = Opening(question, turn=3)
            self.assertEqual(inspect_opening(CURRENT, CANDIDATE, item).state, 'context')
            check = inspect_opening(CURRENT, CANDIDATE, item, common=common)
            self.assertEqual(check.changes, ('文稿', '习惯'))
            result, reports = inspect_trial([(v, shared_history(common), False) for v in (CURRENT, CANDIDATE)],
                                            question, transport)
            self.assertIn('前文相同', result)
            self.assertEqual(check.reports, tuple(reports))
            for value in (*common[0], question):
                self.assertNotIn(value, str(check))
        self.assertEqual(inspect_opening(CURRENT, CANDIDATE, Opening('那后来呢？')).state, 'context')
        with patch('app.ai_trial.messages_for', side_effect=AssertionError('unexpected prompt')):
            for pair in (('帮我创建房间', '好的。'), ('联网查一下片长', '两个小时。'), ('你好', '包含密钥')):
                with self.assertRaises(ValueError):
                    inspect_opening(CURRENT, CANDIDATE, Opening('你说呢？'), common=(pair,))

    def test_effect_of_each_change_agrees_with_actual_fresh_trial_on_all_providers(self):
        examples = (
            ('你那首歌唱了几千年，还愿意再唱吗？', ('习惯',)),
            ('晚上又下雨了。', ('文稿',)),
            ('下雨天你最想听哪首歌？', ('文稿', '习惯')),
            ('今天吃什么？', ()), ('你来找个话题吧。', ()),
        )
        with patch('app.ai_growth.MemoryStore', side_effect=AssertionError('memory')), \
                patch('app.ai_assistant.trial_notes', side_effect=AssertionError('private notes')), \
                patch('app.ai_assistant._open_chat', side_effect=AssertionError('network')), \
                patch('app.config.load', side_effect=AssertionError('account')):
            for question, expected in examples:
                outcome = inspect_opening(CURRENT, CANDIDATE, Opening(question))
                self.assertEqual(outcome.changes, expected, question)
                self.assertEqual(outcome.state, 'changed' if expected else 'equal')
                for provider, (_, endpoint, model) in PROVIDERS.items():
                    with self.subTest(provider=provider, question=question):
                        settings = dict(provider=provider, model=model, endpoint=endpoint, api_key='unit')
                        _, info = inspect_trial([(CURRENT, [], False), (CANDIDATE, [], False)], question, settings)
                        self.assertEqual(outcome.reports, tuple(info))
                        prompts = [messages_for([dict(role='user', content=question)], v.preferences(settings))
                                   for v in (CURRENT, CANDIDATE)]
                        self.assertEqual(prompts[0] != prompts[1], bool(expected))

    def test_body_matters_even_under_same_title_while_a_renamed_label_is_not_spoken(self):
        left = Preview(CURRENT.habits, (RAIN,))
        for field, value, status in (('text', '她更留意傍晚屋檐上的脚步声。', 'changed'),
                                     ('title', '夜雨', 'equal'), ('topics', '下雨、雨天', 'equal')):
            right = Preview(CURRENT.habits, (replace(RAIN, **{field: value}),))
            report = inspect_opening(left, right, Opening('下雨了'))
            self.assertEqual(report.state, status)
            self.assertEqual(report.reports[0] == report.reports[1], field != 'title')
            self.assertEqual(report.titles, (RAIN.title, value) if field == 'title' else (RAIN.title,))
            self.assertNotIn(RAIN.text, str(report))
        self.assertEqual(inspect_opening(left, CURRENT, Opening('下雨了')).titles, (RAIN.title,))
        self.assertEqual(inspect_opening(left, CURRENT, Opening('我想聊别的。')).titles, ())
        self.assertEqual(inspect_opening(CURRENT, Preview(dict(CURRENT.habits, version=2), ()),
                                         Opening('你来找个话题吧。')).state, 'equal')

    def test_saved_evaluation_is_neither_a_prompt_nor_a_prediction(self):
        sample = ConversationSample('又下雨了呢。', '原来的回答。', 'candidate', '作者私人评价',
                                    alternative='另一次旧回复。', comparison='f' * 64, turn=1, focus='voice')
        sample.validate()
        original = inspect_opening(CURRENT, CANDIDATE, Opening(sample.question))
        with patch('app.ai_trial.messages_for', wraps=messages_for) as build:
            for kind in ('candidate', 'current', 'neither', 'both', 'unsure'):
                item = Opening.from_sample(replace(sample, kind=kind))
                actual = inspect_opening(CURRENT, CANDIDATE, item)
                self.assertEqual(actual, original)
                for text in (sample.answer, sample.alternative, sample.comment, sample.comparison):
                    self.assertNotIn(text, str((item, actual)))
                for args, _ in build.call_args_list:
                    self.assertEqual(args[0], [dict(role='user', content=sample.question)])
                    self.assertFalse(args[1]['api_key'] or args[1]['endpoint'] or args[1]['author_notes'])
                    self.assertEqual(args[1]['learning_mode'], 'off')
                self.assertNotIn(sample.question, str(actual))

    def test_incomplete_context_private_notes_actions_and_search_never_get_a_trial_prompt(self):
        with patch('app.ai_trial.messages_for', side_effect=AssertionError('should not compose')):
            for item in (Opening('那后来呢？'), Opening('为什么是听我说，我又不是彩叶'), Opening('你为什么是听我说，我又不是彩叶。'),
                         Opening('我平常喜欢什么？', focus='memory'), Opening('我选另一部。', turn=2)):
                report = inspect_opening(CURRENT, CANDIDATE, item)
                self.assertEqual(report.state, 'context')
                self.assertFalse(report.reports)
            for text in ('', '长' * 601, '帮我创建房间', '记住：这是我的秘密', '/search 明天的天气',
                         '现在联网帮我查一下《Remember》的制作信息。', '小说里彩叶的原话是什么？',
                         '见 https://example.test', '不要记录这句话'):
                report = inspect_opening(CURRENT, CANDIDATE, Opening(text))
                self.assertEqual(report.state, 'skipped', text)
                self.assertFalse(report.reports)
            single = NoteTrial(CURRENT, ('id', 'revision'))
            for pair in ((single, CURRENT), (CURRENT, single), (CURRENT, None)):
                with self.assertRaises(ValueError):
                    inspect_opening(*pair, Opening('下雨了。'))
