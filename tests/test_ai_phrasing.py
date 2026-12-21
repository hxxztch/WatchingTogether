"""Situation-based recall for the author's public character writing."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_author import CharacterNote, trial_matches
from app.ai_edition import Preview, PublicNote, public_text, select_notes, setting_signature
from app.ai_growth import GrowthTurn
from app.ai_trial import Opening, inspect_opening


_GROUPS = (
    ('我不知道从哪说起、我不太会讲',
     ('我不知道这件事从哪儿说起。', '这件事我实在没想好该怎么开口。',
      '我怕自己讲不清楚。', '刚想找你，突然不知道这事该从何说起了。')),
    ('我差点哭了、我装作没哭',
     ('我刚把眼泪又憋了回去。', '眼泪都快掉下来了，赶紧躲到一边。',
      '我当时差一点点就哭了。', '我硬是把眼泪忍了回去。')),
    ('每天都一样、生活一成不变',
     ('我每天都像在重复同一天。', '最近的日子好像在复制粘贴。',
      '生活最近好像没什么变化。', '我好像在重复同一天。')),
    ('你会唱腻、你唱烦',
     ('你唱《Remember》唱了这么多年，有时也会唱烦吧？', '《风》你都唱了几十遍，不会腻吗？',
      '你天天唱同一首歌，真的不会腻吗？', '你每次都唱这首歌，没唱厌吗？')),
    ('你以前有什么好玩、你自己的故事',
     ('你在那八千年里，有没有特别难忘的一天？', '八千年里你有没有特别难忘的一天？',
      '想听你自己从前的事。', '你过去遇到过什么特别有趣的人吗？')),
    ('我造了个词、我自己编的词',
     ('我给这种困起了个名字，叫月曜病。', '我又想出一个新词。',
      '我刚刚生造了个新词，听听？', '我今天编了个新词。')),
)
_NEGATIVE = (
    '我并没有想说我不知道这事从哪儿讲。',
    '如果我不知道这事从哪儿讲，你能帮我润色不？',
    '朋友跟我说我不知道这事从哪儿讲。',
    '把“我不知道这事从哪儿讲”翻译成日语。',
    '介绍一下《我不知道这事从哪儿讲》',
    '我不知道从哪里讲课开始。',
    '我不知道从哪儿说起这个词是什么意思？',
    '我怕自己讲不清楚这道题，你替我解一下。',
    '我怕自己讲不清楚，你替我写一段开场白。',
    '笑得我差一点点就哭了。',
    '切洋葱的时候眼泪都要出来了，赶紧躲开。',
    '今天眼泪都要出来了。',
    '帮我把眼泪憋了回去这几个字标一下拼音。',
    '游戏中的主角好像在重复同一天。',
    '电影里我好像在重复同一天。',
    '我每天都在重复同一天的训练。',
    '程序好像在重复同一天的数据。',
    '上班时间每天固定。',
    '最近生活没变化吗？',
    '日子每天好像没变化？',
    '我唱《Remember》唱了这么多年，也会唱烦。',
    '我听你唱了这么多年，偶尔也听烦了。',
    '你唱《Remember》唱了这么多年，作词人是谁？',
    '你反复唱这首会不会唱累？',
    '你在八千年里遇见过几个人？',
    '你以前最难忘的一天是哪一天，有原文吗？',
    '你觉得彩叶过去有什么难忘的事？',
    '你好像在重复同一天。',
    '我给小猫取了个名字叫困困。',
    '你刚造了个新词吗？',
    '今天有人说我又想出了个新词。',
    '我又想出一个新词，帮我写个介绍。',
    '比如我刚刚生造了一个新词。',
    '我刚想出个新词，查查有没有人用过。',
    '今天讲讲你的旧事？',
    '我很喜欢你的《Remember》，能给我讲讲吗？',
    '我才不是彩叶。',
)
_NOTES = tuple(PublicNote('persona', '场景稿%d' % i, '她有一个只在这里用得上的想法%d。' % i, terms)
               for i, (terms, _) in enumerate(_GROUPS))


class PublicPhrasingTests(unittest.TestCase):
    def test_natural_variants_retrieve_only_the_expected_situation(self):
        for i, (_, questions) in enumerate(_GROUPS):
            self.assertEqual(len(_NOTES[i].situations()), 1)
            for question in questions:
                with self.subTest(question=question):
                    related = []
                    self.assertEqual(select_notes(_NOTES, question, related=related), [_NOTES[i]])
                    self.assertEqual(related, [_NOTES[i].title])

    def test_others_quotes_concrete_tasks_and_different_meanings_are_skipped(self):
        for question in _NEGATIVE:
            with self.subTest(question=question):
                self.assertEqual(select_notes(_NOTES, question), [])

    def test_an_invitation_is_different_from_a_refusal(self):
        for ending in ('想不想听？', '你要不要听？', '你是不是想听？'):
            self.assertEqual(select_notes(_NOTES, '我刚想出一个新词，' + ending), [_NOTES[-1]])
        for ending in ('我不想聊了。', '先不要继续说了。', '我不是在问这个。'):
            self.assertEqual(select_notes(_NOTES, '我刚想出一个新词，' + ending), [])

    def test_exact_topics_win_over_similar_or_unscoped_personality(self):
        question = _GROUPS[0][1][0]
        general = PublicNote('persona', '平常', '她在意生活里有趣的部分。')
        precise = PublicNote('persona', '从头讲起', '她愿意多花点时间。', '从哪儿说起')
        related = []
        self.assertEqual(select_notes((general, _NOTES[0], precise), question, related=related), [precise, general])
        self.assertFalse(related)
        self.assertEqual(select_notes((general, *_NOTES), question), [_NOTES[0], general])
        same = replace(_NOTES[0], title='另一条理解')
        self.assertEqual(select_notes((same, *_NOTES), question), [])
        self.assertEqual(select_notes(_NOTES, question + _GROUPS[1][1][0]), [])
        self.assertFalse(select_notes(_NOTES, '我的朋友说，' + question))
        self.assertFalse(select_notes(_NOTES, '别再说' + question))
        self.assertEqual(select_notes(_NOTES, '为什么呢？', [question]), [_NOTES[0]])
        self.assertFalse(select_notes(_NOTES, '算了，讲讲天气。', [question]))

    def test_different_complete_cues_required_and_private_notes_stay_literal(self):
        question = _GROUPS[0][1][0]
        note = _NOTES[0]
        for terms in ('我不太会讲', '我不太会讲、我不太会讲', '我不太会讲、我装作没哭', '讲、哪儿讲'):
            edited = replace(note, topics=terms)
            self.assertFalse(edited.situations())
            self.assertEqual(select_notes((edited,), question), [])
        fact = replace(note, kind='knowledge')
        self.assertFalse(fact.situations())
        self.assertFalse(select_notes((fact,), question))
        self.assertEqual(select_notes((fact,), '我不太会讲'), [fact])
        private = CharacterNote('persona', '仅作者使用', '私人观察。', note.topics, enabled=True)
        self.assertFalse(list(trial_matches((private,), question)))
        self.assertFalse(select_notes((private,), question))
        self.assertEqual(list(trial_matches((private,), '我不太会讲')), [(private, '我不太会讲', 'active')])

    def test_previews_explain_the_match_but_requests_only_include_the_approved_body(self):
        base = Preview({'version': 1, 'habits': []}, ())
        candidate = Preview(base.habits, _NOTES)
        question = _GROUPS[0][1][0]
        note = _NOTES[0]
        self.assertIn('近义说法', public_text((note,), reader=True))
        self.assertNotIn('近义说法', public_text((note,)))
        with patch('app.ai_assistant._open_chat') as network, patch('app.ai_assistant.trial_notes') as private:
            report = inspect_opening(base, candidate, Opening(question))
            self.assertEqual(report.state, 'changed')
            self.assertEqual(report.titles, (note.title.casefold(),))
            self.assertIn(note.title + '（近义说法）', report.reports[1])
            exact = inspect_opening(base, candidate, Opening('我不太会讲'))
            self.assertIn(note.title, exact.reports[1])
            self.assertNotIn('近义说法', exact.reports[1])
            prefs = candidate.preferences(dict(provider='custom', model='', endpoint='', api_key=''))
            turn = GrowthTurn(question, prefs)
            history = [{'role': 'user', 'content': question}]
            sent = messages_for(history, dict(prefs, _growth=turn))
            self.assertIn(note.text, sent[0]['content'])
            self.assertIn(question, sent[-1]['content'])
            self.assertEqual(turn.references.edition_labels(), (note.title + '（近义说法）',))
            self.assertFalse(turn.proposals or turn.records or turn.references.memories)
            for hidden in (note.title, note.topics, '近义说法', _NOTES[1].text):
                self.assertNotIn(hidden, str(sent))
            self.assertEqual(inspect_opening(base, candidate, Opening('联网搜一下' + question)).state, 'skipped')
            network.assert_not_called()
            private.assert_not_called()
        self.assertEqual(setting_signature(candidate), setting_signature(Preview(dict(base.habits, version=2), _NOTES)))


if __name__ == '__main__':
    unittest.main()
