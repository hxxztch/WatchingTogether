"""Private editorial suggestions are inert. The author controls every candidate."""
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_author import ConversationSample
from app.ai_edition import Preview
from app.ai_trial import compare_habit_example, shared_history
from app.ai_tuning import (HabitDraft, ReviewTurn, latest_pair, provider_reviews, retry_span, review_evidence,
                           review_turns, suggested_tuning)
from app.ai_voice import voice_hint


BASE = {'version': 7, 'habits': ['natural', 'own_opinion']}
SAMPLE = ConversationSample('我想听听她当时的想法', '一段不应该被当作规则的回答。',
                            'miss', '她又替我做决定了', focus='interaction')
PROFILE = dict(provider='custom', model='unused', endpoint='https://example.test', api_key='offline')


class ReviewTurnTests(unittest.TestCase):
    def test_short_tone_feedback_is_attached_only_to_an_adjacent_chat(self):
        clipped = '听起来还是很有 AI 味。'
        for topic, applies in (('讲讲《Remember》吧。', True), ('你觉得这段配音怎么样？', False)):
            history = shared_history([(topic, '上一条回答。'), (clipped, '下一条回答。')])
            self.assertEqual(retry_span(history, 1), (1, 2) if applies else None)
            self.assertEqual(retry_span(history, 2), (1, 2) if applies else None)
            self.assertEqual(review_turns(history)[-1].feedback, clipped if applies else '')
            self.assertEqual(review_turns(history, number=1)[0].feedback, clipped if applies else '')
            self.assertIsNone(retry_span(history, 2, gaps={1}))
            self.assertFalse(review_turns(history, number=1, gaps={1})[0].feedback)

    def test_review_from_a_retry_goes_back_to_the_first_question_not_the_previous_objection(self):
        turns = [('我很喜欢你的《Remember》，能讲讲这首歌吗？', '哪天再听你说。'),
                 ('为什么是听我说，我又不是彩叶', '中间那次回答。'),
                 ('你说的还是有很浓的 AI 味', '最后一次回答。'),
                 ('我们今天看什么？', '去看海吧。')]
        history = shared_history(turns)
        with patch('app.ai_growth.MemoryStore', side_effect=AssertionError('read a personal store')):
            self.assertEqual(retry_span(history, 1), (1, 3))
            self.assertEqual(retry_span(history, 2), (1, 2))
            self.assertEqual(retry_span(history, 3), (1, 3))
            for other in (4, 5, 0, -1, True, '1', None):
                self.assertIsNone(retry_span(history, other))
        self.assertEqual(history, shared_history(turns))
        self.assertIsNone(retry_span(history[2:], 2))
        self.assertIsNone(retry_span(history[:3], 1))
        self.assertEqual(retry_span(history[:5], 1), (1, 2))
        self.assertEqual(retry_span(history, 1, gaps={2}), (1, 2))
        self.assertIsNone(retry_span(history, 3, gaps={2}))
        self.assertIsNone(retry_span(history, 3, gaps={1}))
        self.assertFalse(review_turns(history, number=1, gaps={1})[0].feedback)
        self.assertFalse(review_turns(history, gaps={1})[-1].feedback)

    def test_explicit_corrections_allow_a_pair_without_assuming_a_rating(self):
        for text in ('你这句话听起来像在念台词', '你怎么又在背台词，换个说法', '你能换个说法吗',
                     '别每次都先谢谢我', '别又报词曲作者', '别再报作词作曲了', '你怎么又把我当成彩叶',
                     '我不是让你把问题抛回来', '你换个说法就行', '能不能说话自然点', '再答一遍，少一点 AI 味',
                     '现在很多时候会直接套用原文的原话，很生硬', '你挑，我放，这样说真的很别扭',
                     '不要这种动作描写，也不要“你挑，我放”这种不符合正常人和他人设语气的话，最好对话就是对话，保持日常感',
                     '不要再跟我讲“你挑，我放”这种话', '别写旁白。正常说话。',
                     '我不喜欢你把我当彩叶', '我不喜欢你说“你挑，我放”', '我问的是你，不是想让你再问我'):
            with self.subTest(text=text):
                rows = shared_history([('想听听你的想法。', '你先说。'), (text, '再答一次。')])
                self.assertEqual(retry_span(rows, 1), (1, 2))
                self.assertEqual(retry_span(rows, 2), (1, 2))
                comment = review_turns(rows, number=1)[0].feedback
                if '换个说法' in text and '台词' not in text:
                    self.assertFalse(comment)
                if text.startswith('我问的是'):
                    self.assertEqual(comment, text)
                if '你挑' in text:
                    self.assertNotIn('你挑', comment)

    def test_corrections_cannot_bridge_a_reference_an_unrelated_topic_or_missing_reply(self):
        first = ('想听听你的看法。', '你想听哪段？')
        retry = ('你怎么又在背台词', '重答。')
        for text in ('你上次说我不是彩叶', '我没说我不喜欢你说“你挑，我放”', '我朋友说，别反问我',
                     '你又在背台词，我可喜欢了', '以后记住我不喜欢你背台词', '你说得太长了，开玩笑的',
                     '你怎么又把我当彩叶，我问的是辉夜', '别再报作词作曲了，今天看什么',
                     '我想改聊松饼', '我喜欢《记忆》，不要反过来问我', '我讨厌吃香菜，也不喜欢你老反问我',
                     '聊电影时不要这种动作描写', '你挑，我放，这样说真的很别扭吗？', '我很喜欢“你挑，我放”这种说法',
                     '能不能说话自然点，先说说你爱吃什么', '不要动作描写，你能记住我喜欢吃红豆吗？',
                     '你说话别加动作描写，等会帮我创建房间', '我不喜欢“松饼”，能不能说话自然点',
                     '我不喜欢你说“你挑，我放”，再聊点别的', '你又在背台词，别存这句', '我很喜欢这样说',
                     '请帮我联网查查松饼', '想核对小说原文', '不要记住这些', '我不是彩叶，密码'):
            with self.subTest(text=text):
                rows = shared_history([first, (text, '好。')])
                self.assertIsNone(retry_span(rows, 1))
                self.assertIsNone(retry_span(rows, 2))
        for extra in ({'local_reference': True}, {'web_search': True}, {'role': 'user'}, {'content': ''},
                      {'content': '密码'}, {'metadata': 'unknown'}):
            with self.subTest(extra=extra):
                rows = shared_history([first, ('我又不是彩叶', '中间那句。'), ('你怎么又在背台词', '最后那句。')])
                rows[3].update(extra)
                for number in (1, 2, 3):
                    self.assertIsNone(retry_span(rows, number))
        for original in ('联网搜一下松饼', '想核对小说原文', '请记住我喜欢甜点', '不要记住这些', '创建房间', '暂停视频'):
            for number in (1, 2):
                self.assertIsNone(retry_span(shared_history([(original, '好。'), retry]), number))

    def test_only_the_author_comment_can_suggest_habits_in_a_retry_review(self):
        from app.ai_trial import Opening
        edited = replace(SAMPLE, comment='', retry='别总反问我。', retry_kind='like')
        self.assertFalse(review_evidence([edited]))
        self.assertFalse(suggested_tuning(edited, HabitDraft(BASE)))
        self.assertNotIn(edited.retry, str(Opening.from_sample(edited)))
        for kind in ('unsure', 'miss', 'like'):
            row = replace(edited, retry_kind=kind, comment='她说话太生硬')
            self.assertEqual(suggested_tuning(row, HabitDraft(BASE)), {'natural': 'refined'})
        for comment in ('她说话太像 AI 了！', '她说话很机械。'):
            self.assertEqual(review_evidence([replace(edited, comment=comment)]), {'natural': {edited.uid: True}})
        for comment in ('她说，话太生硬', '她说话太生硬？', '她说话太生硬了，别问我', '她说“我说话太生硬”'):
            self.assertFalse(review_evidence([replace(edited, comment=comment)]))

    def test_cross_profile_groups_match_saved_questions_and_keep_trials_separate(self):
        question = '你想听哪一首？'
        first = ConversationSample(question, '第一句', provider='qwen')
        again = ConversationSample(question, '第二句', provider='qwen')
        other = ConversationSample(' ' + question + '\n', '第三句', provider='deepseek')
        trial = replace(first, comparison='c' * 64, turn=1, alternative='第四句')
        custom = replace(trial, provider='custom')
        old = ConversationSample(question, '原来这句')
        similar = ConversationSample(question[:-1], '只差标点', provider='custom')
        subset = [trial, old, other, similar]
        self.assertEqual(provider_reviews(subset, 'cross'), [])
        rows = [first, trial, again, old, similar, other, custom]
        self.assertEqual(provider_reviews(rows, 'cross'), [first, again, other, trial, custom])
        self.assertEqual(provider_reviews(rows, 'qwen'), [first, trial, again])
        self.assertEqual(provider_reviews(rows, ''), [old])
        self.assertEqual(provider_reviews([first, again, old, similar], 'cross'), [])

    def test_cross_profile_single_trials_need_the_same_public_material(self):
        single = ConversationSample('今天想听什么？', '海边那首。', provider='qwen', base_version='b' * 64)
        daily = replace(single, provider='deepseek', base_version='')
        other = replace(single, provider='deepseek', base_version='a' * 64)
        same = replace(single, provider='deepseek', answer='新歌。')
        self.assertEqual(provider_reviews([single, daily, other], 'cross'), [])
        self.assertEqual(provider_reviews([single, daily, other, same], 'cross'), [single, same])

    def test_reviewing_one_turn_only_inspects_that_reply_and_its_neighbor(self):
        history = shared_history([('前面的内容', '上一条'), ('这里', '这一条'),
                                  ('以后不要反问我', '好。'), ('后面的内容', '最后一条')])
        expected = review_turns(history)
        for number in (0, -1, 5, True, '1'):
            self.assertFalse(review_turns(history, number=number))
        with patch('app.ai_tuning.latest_pair', wraps=latest_pair) as visit:
            self.assertEqual(review_turns(history, number=2), [expected[2]])
            self.assertEqual([c[0][0] for c in visit.call_args_list], [history[2:4], history[4:6]])
        history[5]['local_reference'] = True
        self.assertEqual(review_turns(history, number=2), [ReviewTurn(2, '这里', '这一条')])
        self.assertFalse(review_turns(history, number=3))
        self.assertEqual(review_turns(history[:5], number=2), [ReviewTurn(2, '这里', '这一条')])

    def test_review_reads_the_instruction_before_an_example_not_the_illustration(self):
        actual = '不要一连串输出很长的文本，像人一样一句一句说话。不要主动输出太多现实的信息，比如歌曲作者，作词作曲。'
        draft = HabitDraft(BASE)
        self.assertEqual(suggested_tuning(replace(SAMPLE, comment=actual), draft),
                         {'brief': 'on', 'no_credits': 'on'})
        for marker in ('比如', '例如', '譬如', '比方说'):
            lead = '她太啰嗦了，' + marker
            sample = replace(SAMPLE, comment=lead + '，她又反问了')
            self.assertEqual(review_evidence([sample]), {'brief': {sample.uid: True}})
            self.assertFalse(review_evidence([replace(sample, comment=marker + '，她又反问了')]))
            self.assertFalse(review_evidence([replace(sample, comment='我朋友说，' + lead + '上次聊天时。')]))

    def test_a_named_trait_in_an_author_review_does_not_change_third_person_chat(self):
        from app.ai_learning import proposals_for
        for comment, key, allowed in (
                ('我喜欢她有自己的想法', 'own_opinion', True),
                ('我挺喜欢八千代有自己的主见。', 'own_opinion', True),
                ('我喜欢她说话很自然', 'natural', True),
                ('我喜欢她用自己的话说', 'natural', True),
                ('我喜欢她聊歌的时候不报词曲作者', 'music/no_credits', True),
                ('我喜欢八千代不念作词作曲', 'no_credits', True),
                ('我喜欢她偶尔问我问题', 'no_questions', False),
                ('我喜欢她一句一句跟我说', 'brief', True)):
            with self.subTest(comment=comment):
                row = replace(SAMPLE, kind='like', comment=comment)
                self.assertEqual(review_evidence([row]), {key: {row.uid: allowed}})
                self.assertFalse(proposals_for(comment))
                self.assertFalse(review_evidence([replace(row, kind='miss')]))
        for comment in ('我喜欢她的朋友有自己的想法', '我喜欢她有自己的看法的那首歌',
                        '我喜欢她的这句台词', '我喜欢她问我问题吗？', '我喜欢她反问我才怪',
                        '我喜欢她说让我别总反问', '我喜欢她有自己的想法，她是我朋友。'):
            self.assertEqual(review_evidence([replace(SAMPLE, kind='like', comment=comment)]), {}, comment)

    def test_short_editorial_comments_cannot_be_confused_with_quoted_or_uncertain_text(self):
        for text, key in (('这段话太像AI了', 'natural'), ('有 AI 味', 'natural'), ('她太机械了', 'natural'),
                          ('她一口气讲了太多', 'brief'), ('她总爱用问句结尾', 'no_questions')):
            self.assertEqual(review_evidence([replace(SAMPLE, comment=text)]), {key: {SAMPLE.uid: True}}, text)
            for ambiguous in ('好像' + text, '朋友说，' + text, '“' + text + '”', text + '？'):
                self.assertFalse(review_evidence([replace(SAMPLE, comment=ambiguous)]), ambiguous)

    def test_both_directions_and_scopes_survive_even_when_the_base_already_agrees(self):
        agree = ConversationSample('去哪儿？', '我喜欢海。', 'like', '我喜欢你有自己的想法')
        allow = ConversationSample('你先说。', '好。', 'like', '可以反问了')
        dislike = ConversationSample(allow.question, '你呢？', 'miss', '她又问回来了')
        music = ConversationSample('你爱听什么？', '嗯。', 'neither', '聊音乐时别总反问我',
                                   comparison='b' * 64, turn=1, alternative='你先说吧。')
        draft = HabitDraft(BASE)
        for sample in (agree, allow):
            self.assertEqual(suggested_tuning(sample, draft), {})
        self.assertEqual(review_evidence([agree, allow, dislike, music, music]), {
            'own_opinion': {agree.uid: True},
            'no_questions': {allow.uid: False, dislike.uid: True},
            'music/no_questions': {music.uid: True},
        })
        self.assertEqual(draft.profile(), BASE)

    def test_evidence_does_not_read_private_prose_or_guess_which_side_was_better(self):
        note = replace(SAMPLE, question='以后别总反问我', answer='她又问回来了。',
                       rewrite='可以反问了', comment='')
        for row in (note, replace(note, comment='像她'), replace(SAMPLE, kind='unsure'),
                    replace(SAMPLE, focus='memory'), replace(SAMPLE, focus='knowledge'),
                    replace(SAMPLE, focus='persona'),
                    replace(note, comparison='a' * 64, turn=1, kind='candidate',
                            alternative='你不用每次只说一句了', comment='更喜欢候选版')):
            self.assertEqual(review_evidence([row]), {})
        result = review_evidence([replace(note, comment='聊音乐时，她又报了作词作曲。她又替我做决定了。')])
        self.assertEqual(result, {'music/no_credits': {note.uid: True}, 'natural': {note.uid: True}})
        for private in (note.question, note.answer, note.rewrite):
            self.assertNotIn(private, str(result))

    def test_contradictions_in_one_assessment_need_clarification_not_a_vote(self):
        for text in ('别总反问我，可以反问了', '可以反问了，别反问我', '她又问回来了，可以问我了',
                     '聊音乐时别反问我，可以反问了', '她太啰嗦了，不用只说一句了', '可能是她又反问了'):
            with self.subTest(comment=text):
                review = replace(SAMPLE, comment=text)
                self.assertEqual(review_evidence([review]), {})
                self.assertEqual(suggested_tuning(review, HabitDraft(BASE)), {})
        review = replace(SAMPLE, comment='平时别说这么长，聊起电影再多说点')
        self.assertEqual(review_evidence([review]), {'brief': {review.uid: True}, 'film/brief': {review.uid: False}})

    def test_private_rewrite_cannot_vote_for_a_habit_or_become_an_opening(self):
        from app.ai_trial import Opening
        edited = replace(SAMPLE, comment='', rewrite='以后别反问我。尽量每次只说一句。')
        draft = HabitDraft(BASE)
        self.assertEqual(suggested_tuning(edited, draft), {})
        self.assertEqual(suggested_tuning(replace(edited, comment='说话太生硬'), draft), {'natural': 'refined'})
        self.assertEqual(draft.profile(), BASE)
        opening = Opening.from_sample(edited)
        self.assertNotIn(edited.rewrite, str(opening))
        self.assertNotIn(edited.answer, str(opening))
        self.assertEqual(opening.question, SAMPLE.question)

    def test_only_the_next_clarification_can_be_offered_as_an_editable_comment(self):
        pairs = [('能给我讲讲《Remember》吗', '等你想说的时候，我再听你说。'),
                 ('为什么是听我说，我又不是彩叶', '是我讲到一半停下来了。'),
                 ('想看什么？', '你想看什么？'),
                 ('我讨厌吃香菜，也不喜欢你老反问我', '我想看悬疑片。'),
                 ('你刚才没反问我，这样挺好。', '那就看这部。')]
        history = shared_history(pairs)
        with patch('app.ai_growth.MemoryStore', side_effect=AssertionError('read a personal store')):
            self.assertEqual(review_turns(history), [
                ReviewTurn(5, *pairs[4]),
                ReviewTurn(4, *pairs[3], '你刚才没反问我，这样挺好'),
                ReviewTurn(3, *pairs[2], '也不喜欢你老反问我'),
                ReviewTurn(2, *pairs[1]),
                ReviewTurn(1, *pairs[0], pairs[1][0])])
        self.assertEqual(history, shared_history(pairs))

    def test_boundaries_do_not_reassign_a_reply_or_feedback(self):
        first = ('喜欢哪部？', '我喜欢这部。')
        last = ('别反问我', '好。')
        for extra in ({'web_search': True}, {'local_reference': True}, {'unknown': 1},
                      {'content': ''}, {'content': '密码'}, {'role': 'user'}, {'content': None}):
            with self.subTest(extra=extra):
                rows = shared_history([first, ('别反问我', '好。'), last])
                rows[3].update(extra)
                self.assertEqual(review_turns(rows), [ReviewTurn(3, *last), ReviewTurn(1, *first)])
                self.assertIsNone(latest_pair(rows[:4]))
        for bad in (None, {}, 14, {'role': 'user', 'content': '别存这句话'}):
            self.assertEqual(review_turns(shared_history([first]) + [bad, {'role': 'assistant', 'content': '好。'}]),
                             [ReviewTurn(1, *first)])
        self.assertEqual(review_turns(shared_history([first, last])[:-1]), [ReviewTurn(1, *first)])
        self.assertFalse(review_turns([]))

    def test_private_or_ambiguous_text_is_not_suggested_as_a_review(self):
        for text in ('我喜欢松饼', '我朋友说，别反问我', '这次聊得简短些', '你说太长了，开玩笑的',
                     '她说“我不是彩叶”', '你上次说我不是彩叶', '给我说说你怎么看待我不是彩叶这件事',
                     '恢复默认语气', '假如我说你太啰嗦', '我明天要去上课', '我没说我不喜欢你说“你挑，我放”',
                     '上次我们一起看了电影', '别总反问我，别记住', '别反问我，密码', '哈' * 241 + '别反问我'):
            with self.subTest(text=text):
                rows = shared_history([('最喜欢哪一部？', '你想看哪部？'), (text, '好。')])
                self.assertFalse(review_turns(rows)[-1].feedback)

    def test_redacted_wording_and_examples_still_offer_the_right_controls(self):
        draft = HabitDraft(BASE)
        for text, expected in (
                ('我不喜欢你说“你挑，我放”', {'natural': 'refined'}),
                ('不要主动输出太多现实的信息，比如歌曲作者，作词作曲', {'no_credits': 'on'}),
                ('我喜欢你不反问我，别总提作者', {'no_questions': 'on', 'no_credits': 'on'}),
                ('为什么是听我说，我又不是彩叶', {})):
            rows = shared_history([('听什么？', '你挑，我放。'), (text, '好。')])
            comment = review_turns(rows)[-1].feedback
            with self.subTest(text=text):
                self.assertTrue(comment)
                self.assertNotIn('你挑', comment)
                self.assertNotIn('比如', comment)
                if len(expected) > 1:
                    self.assertEqual(comment, text)
                self.assertEqual(suggested_tuning(replace(SAMPLE, comment=comment), draft), expected)
                self.assertEqual(draft.profile(), BASE)


class PersonalFeedbackTests(unittest.TestCase):
    def setUp(self):
        self.candidate = {'version': 8, 'habits': ['brief', 'natural', 'own_opinion'], 'refined': ['natural']}
        for target in ('app.ai_growth.MemoryStore', 'app.ai_assistant.trial_notes',
                       'app.ai_dialogue_examples.load_dialogue_examples', 'app.ai_assistant._open_chat'):
            guard = patch(target, side_effect=AssertionError('simulation touched ' + target))
            guard.start()
            self.addCleanup(guard.stop)

    def test_specific_feedback_is_applied_to_both_bases_without_mutating_either(self):
        before = json.dumps([BASE, self.candidate])
        text = '平时别说这么长，聊起电影再多说点'
        film = compare_habit_example(BASE, self.candidate, text, '你喜欢哪部电影？')
        self.assertEqual([r.one_sentence for r in film.before], [False, True])
        self.assertEqual([r.one_sentence for r in film.after], [False, False])
        self.assertFalse(any(r.more_room for r in film.before))
        self.assertTrue(all(r.more_room for r in film.after))
        self.assertEqual(film.applied, ('平常一次只说一句', '聊电影时 · 可以多说几句'))
        self.assertTrue(all('聊电影时 · 可以多说几句' in r.labels for r in film.after))
        self.assertTrue(all('愿意多听几句' in r.hint for r in film.after))
        self.assertFalse(film.after[0].same_reminder(film.after[1]))
        for question, previous, expected in (('你喜欢哪首歌？', '', True), ('这次详细讲讲你的过去', '', False),
                                             ('为什么？', '给我挑部电影', False), ('为什么？', '你喜欢哪首歌？', True)):
            with self.subTest(question=question, previous=previous):
                result = compare_habit_example(BASE, self.candidate, text, question, previous)
                self.assertTrue(all(view.one_sentence == expected for view in result.after))
                self.assertTrue(all(view.more_room == ('电影' in previous) for view in result.after))
        self.assertEqual(before, json.dumps([BASE, self.candidate]))

    def test_optional_qualification_compares_confirmation_without_using_a_notebook(self):
        original = json.dumps([BASE, self.candidate])
        extra = '我刚才说的只限聊歌的时候。'
        film = compare_habit_example(BASE, self.candidate, '别总反问我', '你喜欢哪部电影？', clarification=extra)
        self.assertEqual(film.moved, '聊音乐时 · 少用反问和连续追问')
        self.assertEqual(film.applied, ('少用反问和连续追问',))
        for before, after in zip(film.before, film.after):
            self.assertIn('少用反问和连续追问', before.labels)
            self.assertNotIn('少用反问和连续追问', after.labels)
            self.assertFalse(before.same_reminder(after))
        song = compare_habit_example(BASE, self.candidate, '别总反问我', '为什么？', '你喜欢哪首歌？', clarification=extra)
        self.assertTrue(all(x.same_reminder(y) for x, y in zip(song.before, song.after)))
        self.assertTrue(all(song.moved in view.labels for view in song.after))
        pending = compare_habit_example(BASE, self.candidate, '聊工作时别反问我', '你喜欢哪首歌？', clarification=extra)
        self.assertTrue(pending.pending and not pending.applied)
        self.assertTrue(all(pending.moved in view.labels for view in pending.after))
        for text, follow in (('别反问我，我喜欢喝咖啡', extra), ('聊电影和音乐时都别反问我', extra),
                             ('聊歌时别反问我', extra), ('别反问我', '刚才那条只限聊工作时'),
                             ('别反问我', '联网查今天的新闻'), ('别反问我', '你觉得聊歌的时候呢？')):
            with self.subTest(text=text, follow=follow), self.assertRaises(ValueError):
                compare_habit_example(BASE, self.candidate, text, '晚上好', clarification=follow)
        self.assertEqual(original, json.dumps([BASE, self.candidate]))

    def test_pending_disputed_and_personal_information_is_never_used_as_a_style(self):
        for text in ('上班的时候别反问我', '你刚才没反问我，这样挺好'):
            check = compare_habit_example(BASE, self.candidate, text, '今晚看电影吗？')
            self.assertFalse(check.applied)
            self.assertTrue(check.pending)
            self.assertEqual(check.before, check.after)
        mixed = compare_habit_example(BASE, self.candidate, '你刚才没反问我，这样挺好。平时别说这么长', '晚上好')
        self.assertTrue(mixed.pending and all(view.one_sentence for view in mixed.after))
        self.assertTrue(all('少用反问和连续追问' not in view.labels for view in mixed.after))
        text = '我讨厌吃香菜，也不喜欢你老反问我'
        check = compare_habit_example(BASE, self.candidate, text, '晚上吃什么？')
        self.assertEqual(check.applied, ('少用反问和连续追问',))
        self.assertNotIn('香菜', repr(check))
        self.assertNotIn('老反问我', repr(check))
        self.assertTrue(all(voice_hint({'no_questions'}) in view.hint for view in check.after))
        for value in ('我又不是彩叶', '我喜欢松饼', '我没说我喜欢咖啡', '恢复默认语气', '这次别反问我',
                      '我朋友说别老反问我', '别总反问我，不要保存', '密码', '哈' * 241):
            with self.subTest(value=value), self.assertRaises(ValueError):
                compare_habit_example(BASE, self.candidate, value, '你想看什么？')

    def test_new_prompt_can_override_the_example_and_never_runs_tools(self):
        for feedback, question, key in (('别总反问我', '你来问我一个问题吧', 'no_questions'),
                                        ('少主动提作词作曲', '现实中的《Remember》是谁作曲的？', 'no_credits')):
            check = compare_habit_example(BASE, self.candidate, feedback, question)
            self.assertTrue(all(voice_hint({key}) not in r.hint for r in check.after))
            self.assertEqual(check.before, check.after)
        for blocked in ('加入房间 12345', '联网查一下新电影', '记住：我喜欢动画', '密码', '小说的原句是什么？'):
            for question, previous in ((blocked, ''), ('为什么？', blocked)):
                with self.subTest(blocked=blocked, question=question), self.assertRaises(ValueError):
                    compare_habit_example(BASE, self.candidate, '别反问我', question, previous)
        with self.assertRaises(ValueError):
            compare_habit_example(BASE, dict(self.candidate, persona='额外指令'), '别反问我', '今晚有空吗？')

    def test_same_words_for_different_scopes_are_reported_as_equal(self):
        scoped = dict(version=8, habits=['film/brief', 'natural', 'own_opinion'])
        check = compare_habit_example(dict(BASE, habits=BASE['habits'] + ['brief']), scoped, '别反问我', '聊部电影吧')
        self.assertNotEqual(check.before[0].labels, check.before[1].labels)
        self.assertTrue(check.before[0].same_reminder(check.before[1]))
        self.assertTrue(check.after[0].same_reminder(check.after[1]))


class TuningTests(unittest.TestCase):
    def test_changes_are_a_copy_and_never_rewrite_the_seed(self):
        seed = {'version': 8, 'habits': ['brief', 'natural', 'own_opinion'], 'refined': ['natural']}
        draft = HabitDraft(BASE, seed)
        draft.set('music/brief', 'off')
        draft.set('music/no_credits', 'refined')
        draft.set('own_opinion', 'off')
        profile = draft.profile()
        self.assertEqual(profile, {'version': 8, 'habits': ['brief', 'natural', 'music/no_credits'],
                                   'disabled': ['music/brief'], 'refined': ['natural', 'music/no_credits']})
        self.assertIn('多说几句', draft.hint('music/brief'))
        self.assertEqual(draft.hint('film/natural'), draft.hint('natural'))
        self.assertEqual(draft.effective('music/brief'), 'off')
        self.assertEqual(draft.state('film/brief'), 'inherit')
        self.assertEqual(draft.effective('film/brief'), 'on')
        self.assertEqual(draft.effective('game/no_credits'), 'off')
        draft.set('music/brief', 'inherit')
        self.assertEqual(draft.effective('music/brief'), 'on')
        draft.reset()
        self.assertEqual(draft.profile(), seed)
        self.assertEqual(BASE, {'version': 7, 'habits': ['natural', 'own_opinion']})
        draft.set('natural', 'on')
        draft.set('brief', 'off')
        self.assertEqual(draft.profile(), BASE)
        self.assertFalse(draft.changes())
        with self.assertRaises(ValueError):
            HabitDraft(BASE, dict(seed, version=6))
        for key, mode in (('unknown', 'on'), ('natural', 'inherit'), ('brief', '未经审核的话'),
                          ('?/brief', 'on'), ('film/brief', 'raw')):
            with self.assertRaises(ValueError):
                draft.set(key, mode)
        self.assertFalse(draft.changes())

    def test_manual_approval_is_required_for_suggestions_and_for_every_change(self):
        draft = HabitDraft(BASE)
        cases = (
            ('她又替我做决定了', {'natural': 'refined'}),
            ('她太啰嗦了', {'brief': 'on'}),
            ('聊音乐时，她又报了作词作曲', {'music/no_credits': 'on'}),
            ('聊电影时别总反问我', {'film/no_questions': 'on'}),
            ('平时别说这么长，聊起电影再多说点', {'brief': 'on', 'film/brief': 'off'}),
            ('她又替我下结论了', {'no_assumptions': 'on'}),
            ('她总是急着给我建议', {'listen': 'on'}),
            ('她又卖关子了', {'direct': 'on'}),
            ('聊音乐时，她又用谢谢开头', {'music/direct': 'on'}),
            ('聊音乐时，她又念了制作名单。她又替我做决定了。',
             {'natural': 'refined', 'music/no_credits': 'on'}),
        )
        for feedback, expected in cases:
            with self.subTest(feedback=feedback):
                self.assertEqual(suggested_tuning(replace(SAMPLE, comment=feedback), draft), expected)
                self.assertEqual(draft.profile(), BASE)
        self.assertEqual(suggested_tuning(replace(SAMPLE, kind='like', comment='我喜欢你一句一句跟我说'), draft),
                         {'brief': 'on'})
        draft.set('brief', 'on')
        self.assertEqual(suggested_tuning(replace(SAMPLE, comment='不用只说一句了'), draft), {'brief': 'off'})
        draft.set('natural', 'refined')
        self.assertFalse(suggested_tuning(SAMPLE, draft))

    def test_only_review_text_can_suggest_controls(self):
        draft = HabitDraft(BASE)
        for focus in ('persona', 'knowledge', 'memory'):
            self.assertFalse(suggested_tuning(replace(SAMPLE, focus=focus), draft))
        for comment in ('', '不像她', '我朋友说，别总反问我', '这次别老反问我', '她又替我做决定了？',
                        '不确定，可能是她说得太长了', '改天再聊', '我喜欢奶茶', '刚才那样一句一句说我挺喜欢的',
                        '她老爱引用“别总反问我”', '恢复默认语气', '她说“别总反问我”', '别总反问我，开玩笑的',
                        '上班时别总反问我', '我喜欢你有自己的想法'):
            sample = replace(SAMPLE, question='别再背台词', answer='以后别反问我', comment=comment)
            with self.subTest(comment=comment):
                self.assertFalse(suggested_tuning(sample, draft))
        # A winning side is not a license to import its wording.
        compared = replace(SAMPLE, comparison='a' * 64, kind='candidate', turn=1,
                           alternative='以后别反问我', comment='候选版更顺耳')
        self.assertFalse(suggested_tuning(compared, draft))
        self.assertEqual(draft.profile(), BASE)

    def test_reference_question_gets_only_the_selected_control_when_relevant(self):
        sample = replace(SAMPLE, comment='聊音乐时，她又报了作词作曲。她又替我做决定了。')
        draft = HabitDraft(BASE)
        selection = suggested_tuning(sample, draft)
        draft.set('music/no_credits', selection['music/no_credits'])
        v = Preview(draft.profile(), ())
        self.assertNotIn('natural', v.habits.get('refined', []))
        self.assertNotIn(sample.uid, json.dumps(v.habits))
        hint = voice_hint({'no_credits'})
        with patch('app.ai_growth.MemoryStore', side_effect=AssertionError('read a personal store')):
            for q, expected in (('给我讲讲你的那首《Remember》', True), ('你喜欢看什么电影？', False),
                                ('现实中《Remember》是由谁作词作曲的？', False)):
                request = messages_for([{'role': 'user', 'content': q}], v.preferences(PROFILE))
                self.assertEqual(hint in request[-1]['content'], expected)
                for private in (sample.question, sample.answer, sample.comment, sample.uid):
                    self.assertNotIn(private, str(request))
