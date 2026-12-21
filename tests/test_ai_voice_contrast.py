"""A reader can notice a difference without silently learning it."""
from collections import Counter
import unittest
from unittest.mock import patch

from app.ai_edition import Preview
from app.ai_habit_context import SCOPES, voice_scopes
from app.ai_reply import spoken_text
from app.ai_trial import Opening, inspect_opening
from app.ai_tuning import HabitDraft
from app.ai_voice import HABIT_NAMES, scoped_key
from app.ai_voice_contrast import contrast_habits, describe_voice, playback, playback_groups, practice_questions


SONG = '能给我讲讲《Remember》吗？'
BASE = {'version': 4, 'habits': ['natural', 'own_opinion']}


class ReadingTests(unittest.TestCase):
    def test_only_unrequested_extra_questions_point_to_the_pacing_control(self):
        question = '换你问我吧。'
        once = describe_voice(question, '最爱听哪首歌？')
        twice = describe_voice(question, '最爱听哪首歌？你会唱吗？')
        self.assertIn('应邀提问', once.description())
        self.assertNotIn('question', once.features)
        self.assertNotIn('no_questions', contrast_habits(once, describe_voice(question, '好呀。')))
        self.assertIn('接连问了几件事', twice.description())
        self.assertIn('one_question', contrast_habits(once, twice))
        self.assertNotIn('no_questions', contrast_habits(once, twice))
        several = describe_voice('平时只说一句，但这次问我两个问题。', '最爱听哪首歌？你会唱吗？')
        self.assertEqual(several.features, ('invited',))

    def test_swap_sides_gives_the_same_controls_neither_scores_nor_directions(self):
        left = describe_voice(SONG, '谢谢你喜欢呀。你想听哪一段？')
        right = describe_voice(SONG, '我倒是记得那时候的声音。')
        self.assertEqual(left.sentences, 2)
        self.assertIn('开头道谢', left.description())
        self.assertIn('handoff', left.features)
        self.assertIn('question', left.features)
        keys = contrast_habits(left, right)
        self.assertEqual(keys, contrast_habits(right, left))
        self.assertEqual(set(keys), {'direct', 'brief', 'no_questions'})
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(set(keys) <= set(HABIT_NAMES))
        self.assertEqual(contrast_habits(left, left), ())
        self.assertNotIn('那时候的声音', str(right))
        self.assertIn('debut', describe_voice(SONG, '《Remember》是八千代的出道曲。').features)

    def test_ignore_quoted_speech_and_invited_credits(self):
        for text in ('她说“（歪头）你挑，我放。”', '电影《你挑，我放》我也看过。'):
            self.assertEqual(describe_voice('今天吃什么？', text).features, ())
        request = '这首歌现实的作词和作曲是谁？'
        self.assertNotIn('credits', describe_voice(request, '现实里的作曲是某某。').features)
        self.assertIn('credits', describe_voice(SONG, '现实里的作曲是某某。').features)
        shape = describe_voice('放一部电影吧。', '八千代：（歪头）你挑，我放。')
        self.assertEqual(set(shape.features), {'gesture', 'pairing'})
        self.assertEqual(contrast_habits(shape, describe_voice('放一部电影吧。', '想看喜剧。')), ('natural',))

    def test_playback_uses_existing_words_and_real_batching(self):
        original = '八千代：（微笑）那时候我还叫辉夜。你想听哪一段？'
        with patch('app.ai_assistant._open_chat', side_effect=AssertionError('provider')):
            self.assertEqual(playback(SONG, original, 'original'), (original,))
            ordinary = playback(SONG, original, 'ordinary')
            self.assertEqual(ordinary, ('那时候我还叫辉夜。', '你想听哪一段？'))
            self.assertEqual(''.join(ordinary), spoken_text(original, SONG))
            for mode in ('ordinary', 'sentence'):
                text = '我听见她说“先别急。再听一次。”然后呢？\n我又听了一遍。' * 8
                batches = playback(SONG, text, mode)
                self.assertGreater(len(batches), 1)
                self.assertIn('先别急。再听一次。', batches[0])
                self.assertEqual(''.join(batches), text)
            with self.assertRaises(RuntimeError):
                playback(SONG, '（歪头）', 'ordinary')
            self.assertEqual(playback(SONG, '（歪头）', 'original'), ('（歪头）',))
            with self.assertRaises(ValueError):
                playback(SONG, original, 'unknown')

    def test_retry_is_not_mistaken_for_a_new_answer(self):
        text = '那时候我还叫辉夜。这样说自然点了吗？'
        self.assertNotIn('approval', describe_voice(SONG, text).features)
        self.assertIn('approval', describe_voice(SONG, text, retry=True).features)
        self.assertEqual(playback(SONG, text, 'ordinary'), (text,))
        self.assertEqual(playback(SONG, text, 'ordinary', retry=True), ('那时候我还叫辉夜。', '这样说自然点了吗？'))

    def test_preview_preserves_each_automatic_beat_and_each_awaited_group(self):
        parts = ('场灯亮起来的时候，大家都急着拿起东西往门口跑。', '谁知道散场前台上那个人又跑回来，说自己漏唱了一小段。',
                 '刚跑到门口的人一下子全挤回去了。')
        question = '后来怎么样了？'
        text = ''.join(parts)
        expected = {'original': ((text,),), 'sentence': tuple((x,) for x in parts),
                    'ordinary': (parts[:2], parts[2:]), 'expanded': (parts,)}
        with patch('app.ai_assistant._open_chat', side_effect=AssertionError('provider')):
            for mode, groups in expected.items():
                self.assertEqual(playback_groups(question, text, mode), groups)
                self.assertEqual(playback(question, text, mode), tuple(''.join(g) for g in groups))
                self.assertEqual(playback_groups('一次发完', text, mode), ((text,),))
                if mode != 'original':
                    self.assertEqual(playback_groups('这次只说一句。', text, mode), expected['sentence'])

    def test_keep_whole_when_the_listener_wants_detail_or_a_source(self):
        for question, text in (('详细讲讲吧。', '我记得她。那时候的事我还记得。'),
                               ('请查一下出处。', '第一段。第二段。'), (SONG, '作词：甲\n作曲：乙')):
            shape = describe_voice(question, text)
            self.assertTrue(shape.whole, question)
            self.assertFalse(shape.features)
            self.assertEqual(contrast_habits(shape, describe_voice(SONG, '谢谢你。你想听哪一段？')), ())
            for mode in ('original', 'ordinary', 'sentence'):
                self.assertEqual(playback(question, text, mode), (text,))


class PracticeTests(unittest.TestCase):
    def draft(self, scope, name='brief', state='on'):
        draft = HabitDraft(BASE)
        draft.set(scoped_key(scope, name), state)
        return draft.profile()

    def test_fresh_questions_are_independent_and_cover_exactly_the_right_situations(self):
        with patch('app.ai_assistant._open_chat', side_effect=AssertionError('provider')):
            for scope in ('', *SCOPES):
                changed = self.draft(scope)
                prompts = practice_questions(BASE, changed)
                self.assertEqual(len(set(prompts)), 8 if scope else 14)
                counts = Counter()
                for q in prompts:
                    seen = voice_scopes(q)
                    self.assertLessEqual(len(seen), 1, q)
                    counts[seen[0] if seen else ''] += 1
                    outcome = inspect_opening(Preview(BASE, ()), Preview(changed, ()), Opening(q))
                    self.assertEqual(outcome.state, 'changed' if not scope or scope in seen else 'equal', q)
                self.assertEqual(counts, {k: 2 if not scope or k == scope else 1 for k in ('', *SCOPES)})

    def test_exclude_the_source_even_if_spacing_and_punctuation_have_changed(self):
        changed = self.draft('story')
        original = practice_questions(BASE, changed)
        old = original[0]
        source = next(q for q in original if '地球' in q)
        punctuation = '　'.join(source.strip('？')) + '！'
        reduced = practice_questions(BASE, changed, exclude=(old, punctuation, '不会成为练习题的私有评语。'))
        self.assertNotIn(source, reduced)
        self.assertNotIn(old, reduced)
        self.assertEqual(len(reduced), 7)
        self.assertTrue(any(not voice_scopes(q) for q in reduced))
        self.assertNotIn('私有评语', str(reduced))
        self.assertEqual(practice_questions(BASE, changed, exclude=practice_questions(BASE, self.draft(''))), ())

    def test_multiple_changes_and_setting_strength(self):
        self.assertEqual(practice_questions(BASE, dict(BASE, version=5)), ())
        for changed in (self.draft('music', 'brief', 'off'), self.draft('music', 'natural', 'refined')):
            self.assertEqual(len(practice_questions(BASE, changed)), 8)
            self.assertEqual(practice_questions(BASE, changed), practice_questions(changed, BASE))
        self.assertEqual(len(practice_questions(self.draft('food'), self.draft('film'))), 9)
        self.assertEqual(len(practice_questions(BASE, self.draft('', 'natural', 'refined'))), 14)

    def test_every_scoped_reminder_has_a_relevant_question_and_unrelated_controls(self):
        with patch('app.ai_assistant._open_chat', side_effect=AssertionError('provider')):
            current = Preview(BASE, ())
            for scope in SCOPES:
                for name in HABIT_NAMES:
                    key = scoped_key(scope, name)
                    candidate = Preview(self.draft(scope, name, 'refined' if name in BASE['habits'] else 'on'), ())
                    prompts = practice_questions(BASE, candidate.habits)
                    self.assertEqual(len(prompts), len(set(prompts)))
                    affected = []
                    for q in prompts:
                        report = inspect_opening(current, candidate, Opening(q))
                        self.assertIn(report.state, ('changed', 'equal'), (key, q))
                        if report.state == 'changed':
                            affected.append(q)
                            self.assertEqual(voice_scopes(q), (scope,), (key, q))
                    self.assertTrue(affected, key)
                    self.assertLess(len(affected), len(prompts), key)
                    self.assertTrue(set(affected).isdisjoint(
                        practice_questions(BASE, candidate.habits, exclude=affected)))
