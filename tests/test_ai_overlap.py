"""Never move author-only wording into the feedback about a public manuscript."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from app.ai_author import CharacterNote, ConversationSample
from app.ai_edition import PublicNote
from app.ai_overlap import OVERLAP_LENGTH, spans, writing_overlaps
from app.ai_scenarios import Scenario


class ManuscriptTests(unittest.TestCase):
    def test_public_review_adds_complete_short_source_lines_and_opted_in_scenarios(self):
        line = '「哎！窗台的花又开了？」'
        title = '空教室里最后一次听完这张唱片'
        start = '从山下走了两个小时才走到半山腰'
        reply = '那时候天边连最小的一颗星星都能看见'
        question = '如果下一次要换个地方你会想去哪儿'
        case = Scenario(title, ((start, reply),), question)
        draft = PublicNote('persona', title, '🌙 她说，哎，窗台的花又开了！' + start + '。' + reply, question)
        scenes = [dict(turns=[dict(quote=line), dict(quote='早上好。')])]
        self.assertFalse(writing_overlaps([draft], [], [], scenes))
        hits = writing_overlaps([draft], [], [], scenes, scenarios=(case,), whole_lines=True)
        self.assertEqual([(getattr(draft, h.field)[h.start:h.end], h.sources) for h in hits],
                         [(title, ('试聊情境标题',)), ('哎，窗台的花又开了', ('小说索引',)),
                          (start, ('试聊情境提问',)), (reply, ('试聊情境回复',)), (question, ('试聊情境提问',))])
        self.assertTrue(all(value not in str(hits) for value in (title, start, reply, question, line, case.uid)))
        self.assertFalse(writing_overlaps([PublicNote('persona', '早上好', '窗台的花又开了')],
                                          [], [], scenes, whole_lines=True))

    def test_shorter_duplicate_cannot_shorten_the_highlight_or_merge_two_keywords(self):
        whole = '新年放假那天我们打算去海边放风筝'
        source = [dict(turns=[dict(quote=whole), dict(quote='放假那天我们'), dict(quote='船票和旧车票')])]
        note = PublicNote('knowledge', '海边', '🌙 ' + whole, '船票、和旧车票')
        hit, = writing_overlaps([note], [], [], source, whole_lines=True)
        self.assertEqual(note.text[hit.start:hit.end], whole)
        self.assertEqual(list(spans('🌙 ＡＢＣＤＥＦ', 6)), [('abcdef', 2, 8)])

    def test_ranges_stay_in_the_proposed_fields_and_carry_no_originals(self):
        title = '我在楼下那间面包房点了最后一个奶油卷'
        text = '放学路上她多绕了两条街，就为了再听一遍那个旋律'
        phrase = '以前我总在夜里听见窗外的火车声'
        distinct = '晚上八点的旧车站只有我们两个人'
        proposal = PublicNote('persona', title, '🎵 那时，' + text + '。' + distinct, '音乐、' + phrase)
        note = CharacterNote('persona', '只供参考', '未公开的前文。' + text.replace('，', '') + '。私人后记。')
        sample = ConversationSample('自己记的提问' + title, '手动留存的回复' + distinct, comment=text, rewrite=phrase)
        scenes = [{'turns': [{'speaker': '八千代', 'quote': text}, {'speaker': '彩叶', 'quote': distinct}]}]
        args = ([PublicNote('persona', '旧稿', '她喜欢钢琴。'), proposal], [note], [sample], scenes)
        original = deepcopy(args)
        with patch('app.ai_assistant._open_chat') as api, patch('app.ai_growth.MemoryStore') as personal:
            hits = writing_overlaps(*args)
            api.assert_not_called()
            personal.assert_not_called()
        self.assertEqual(args, original)
        self.assertEqual([(h.note, h.field, getattr(proposal, h.field)[h.start:h.end], set(h.sources))
                          for h in hits], [(1, 'title', title, {'已存提问'}),
                                           (1, 'text', text, {'作者评语', '私有笔记', '小说索引'}),
                                           (1, 'text', distinct, {'已存回复', '小说索引'}),
                                           (1, 'topics', phrase, {'作者改写'})])
        for secret in (note.title, '私人后记', phrase, text, distinct, title, sample.uid, note.uid):
            self.assertNotIn(secret, str(hits))

    def test_no_combining_different_answers_lines_or_keywords_into_a_match(self):
        words = '一二三四五六七八九十甲乙'
        self.assertEqual(len(words), OVERLAP_LENGTH)
        half, other = words[:6], words[6:]
        sample = ConversationSample(half, other, alternative=half, retry=other)
        note = CharacterNote('persona', half, other, half + '、' + other)
        scenes = [{'turns': [{'speaker': '八千代', 'quote': half}, {'speaker': '八千代', 'quote': other}]}]
        writing = [PublicNote('persona', '标题', words)]
        self.assertFalse(writing_overlaps(writing, [note], [sample], scenes))
        self.assertFalse(writing_overlaps([PublicNote('persona', half, other, half + '、' + other)],
                                          [], [ConversationSample(words, words)], []))
        self.assertFalse(list(spans(words[:-1])))
        self.assertEqual(list(spans('🌙 ' + half + '，' + other)), [(words, 2, 15)])
        self.assertEqual(list(spans('Old SONG, Today.')), [('oldsongtoday', 0, 15)])

    def test_different_sides_and_retries_are_in_scope_without_disclosing_the_provider(self):
        first, second = '我还是会在下课铃响前想起它', '我当时一直想和你一起去看日出'
        sample = ConversationSample('问题', '回复', alternative=first, retry=second, provider='qwen')
        hits = writing_overlaps([PublicNote('persona', '日出', first + '。还有，' + second)], [], [sample], [])
        self.assertEqual(len(hits), 2)
        self.assertTrue(all(hit.sources == ('已存回复',) for hit in hits))
        self.assertNotIn(sample.provider, str(hits))
