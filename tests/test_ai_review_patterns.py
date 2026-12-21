"""The reader can identify patterns without assigning ratings or feeding the answers back."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_author import ConversationSample
from app.ai_overlap import OVERLAP_LENGTH
from app.ai_review_patterns import dialogue_overlaps, review_features
from app.ai_tuning import review_evidence
from app.ai_turn import opening_key, repeated_opening

QUESTION = '好喜欢你的《Remember》，能给我讲讲这首歌吗？'


def packet(previous, current):
    history = []
    for q, answer in previous:
        history += [dict(role='user', content=q), dict(role='assistant', content=answer)]
    history.append(dict(role='user', content=current))
    return messages_for(history, {})


class ReviewFeatureTests(unittest.TestCase):
    def test_only_ordinary_responses_count(self):
        text = '试' * 121
        q = QUESTION
        cases = [
            (q, '试' * 120, set()),
            (q, text, {'long'}),
            ('完整讲讲这首歌的来历', text, set()),
            ('想听那句的原话', text, set()),
            ('按原样复述这段文字', text, set()),
            ('现实里作词作曲是谁', text + '作词：甲。', set()),
            ('不用详细，给我讲讲这首歌', text, {'long'}),
            (q, '你想听哪一段？', {'handoff'}),
            (q, '等哪天你想说的时候，八千代再听你说。', {'handoff'}),
            (q, '想听的话，我可以接着讲。', {'handoff'}),
            ('你刚说的话像背台词。', '我想去海边。这样总不像背台词了吧？', {'approval'}),
            ('听起来还是很有 AI 味。', '我想去海边。这样说自然点了吗？', {'approval'}),
            ('你喜欢哪一段？', '我想去海边。这样说自然点了吗？', set()),
            ('换个说法。', '她问我“这样说自然点了吗？”', set()),
            (q, '当时我问她“你想听哪一段？”', set()),
            ('问我一个问题。', '你想听哪段？', set()),
            ('你来问我吧。', '你喜欢什么电影？看过哪部？', {'question_run'}),
            ('帮我列出两个问题。', '你喜欢什么电影？看过哪部？', set()),
            ('我去看了电影。', '你想再看一次？还是换一部？', set()),
            ('我去看了电影。', '1. 你喜欢吗？\n2. 还想看吗？', set()),
            (q, '这首歌后来成了我的出道曲。', set()),
            (q, '当时彩叶写了词，还作了曲。', set()),
            (q, '故事里是彩叶作词的。', set()),
            (q, '现实中作词和作曲的是两个人。', {'credits'}),
            (q, '作词：甲。编曲：乙。', {'credits'}),
            ('《新歌》是谁写的？', '作词：甲。', set()),
            ('帮我查一下这首歌。', '作词：甲。', set()),
            ('今晚想看什么？', '你挑，我放。', {'pairing'}),
            ('帮我选部电影吧。', '我来放，你来选片子。', {'pairing'}),
            ('你挑的什么？', '你挑的那部我挺喜欢。', set()),
            ('你想怎么分工？', '你挑，我放。', set()),
            ('不要带动作描写，也别给我安排分工。', '（轻轻点头）你挑，我放。', {'gesture', 'pairing'}),
            ('括号里的动作能不能别再写了？', '（抱紧玩偶）行吧。', {'gesture'}),
            ('我喜欢《Remember》，别报作词作曲，能说说它吗？', '作词：甲。', {'credits'}),
            ('我是说你挑我放。', '你挑，我放。', set()),
            ('有点饿了。', '（八千代悄悄地伸出手）我也想吃。', {'gesture'}),
            ('晚安。', '晚安。（轻轻点了点头）', {'gesture'}),
            ('晚安。', '晚安。（明天记得带伞）', set()),
            ('晚安。', '晚安。（^_^）', set()),
            ('描述一下这个动作。', '（微笑）', set()),
            ('晚安。', '（微笑）是个表情。', set()),
            (q, '她说“你挑，我放。”，还写了“（歪头）”。', set()),
            (q, '我还没听过《你挑，我放》。', set()),
        ]
        for question, answer, names in cases:
            with self.subTest(question=question, answer=answer[:30]):
                sample = ConversationSample(question, answer)
                self.assertEqual(set(review_features([sample]).get(sample.uid, ())), names)

    def test_many_sentences_look_at_saved_words_instead_of_the_first_display_group(self):
        line = '我那天很想知道他们最后是怎么把落下的小猫接回家的。'
        short = '嗯。知道啦。明天见！'
        text = line * 3
        a = ConversationSample('后来呢？', text, alternative=short, retry=text)
        b = ConversationSample('那只猫怎么样？', short, alternative=text * 2)
        controls = [ConversationSample('你喜欢哪段？为什么呢？', text),
                    ConversationSample('详细说说。', text), ConversationSample('给我举三个例子。', text),
                    ConversationSample('说说你的想法。', '她当时说“' + text + '”我还记得。'),
                    ConversationSample('说说你的想法。', '1. ' + text),
                    ConversationSample('说说你的想法。', text + ' https://example.test'),
                    ConversationSample('你喜欢哪段？', '字' * 57 + '。嗯。')]
        result = review_features([a, b, *controls])
        self.assertEqual(result[a.uid]['several'], ['current', 'retry'])
        self.assertNotIn('long', result[a.uid])
        self.assertEqual(result[b.uid]['several'], ['candidate'])
        self.assertEqual(result[b.uid]['long'], ['candidate'])
        self.assertFalse(any('several' in result.get(c.uid, {}) for c in controls))

    def test_short_quote_needs_the_entire_utterance_with_sentence_boundaries(self):
        line = '那扇窗还开着'
        other = '喂！现在听得到吗？'
        scenes = [{'turns': [{'speaker': '八千代', 'quote': line}, {'speaker': '辉夜', 'quote': other},
                             {'speaker': '彩叶', 'quote': '我不太喜欢散步'}, {'speaker': '八千代', 'quote': '晚上好！'}]}]
        first = ConversationSample(QUESTION, line + '。', retry=other)
        second = ConversationSample(QUESTION, '好呀。', alternative='对了！' + other + '洗完碗了。')
        rows = [first, second, ConversationSample(QUESTION, '我知道' + line + '的原因呀。'),
                ConversationSample(QUESTION, '我不太喜欢散步。'), ConversationSample(QUESTION, '晚上好！'),
                ConversationSample(QUESTION, '《题目。' + line + '。结束》'), ConversationSample('你刚才说' + line, line),
                ConversationSample('这句小说原话怎么说？', other), ConversationSample(QUESTION, '那扇窗', retry='还开着'),
                ConversationSample(QUESTION, '喂！《一首歌》。现在听得到吗？')]
        self.assertEqual(dialogue_overlaps(rows, scenes), {first.uid: ['current', 'retry'], second.uid: ['candidate']})

    def test_overlap_reads_only_actual_answers_and_returns_no_lines(self):
        quote = '窗台旁边那只蓝色的风筝已经飞到云层上面了'
        earlier = '离开前我把自己的名字写在一张小纸片上'
        other = '我们下周可以去车站边的小铺买些吃的'
        prose = '我绕过几棵树后突然发现身后没有了脚印'
        scenes = [{'turns': [{'speaker': '八千代', 'quote': quote}, {'speaker': '辉夜', 'quote': earlier},
                            {'speaker': '彩叶', 'quote': other}]},
                  {'form': '回忆叙述', 'turns': [{'speaker': '八千代', 'quote': prose}]}]
        self.assertIsNone(dialogue_overlaps([], []))
        self.assertIsNone(dialogue_overlaps([], scenes[1:]))
        exact = quote[:OVERLAP_LENGTH]
        a = ConversationSample(QUESTION, '听，' + exact[:4] + '，' + exact[4:] + '！', retry=earlier)
        b = ConversationSample(QUESTION, exact[:-1], alternative=quote)
        samples = [a, b, ConversationSample(QUESTION, '我在听。', comment=quote, rewrite=earlier),
                   ConversationSample(QUESTION, other), ConversationSample(QUESTION, prose),
                   ConversationSample(QUESTION, '《' + quote + '》'), ConversationSample(QUESTION, exact[:-1]),
                   ConversationSample(QUESTION, quote[:9] + '《蓝风筝》' + quote[9:]),
                   ConversationSample('小说里的原话是什么？', quote), ConversationSample('说说' + quote, quote),
                   ConversationSample('帮我查一下这首歌。', quote), ConversationSample('按原样复述这段文字', quote)]
        before = deepcopy(samples)
        with patch('app.ai_assistant._open_chat') as transport:
            self.assertEqual(dialogue_overlaps(samples, scenes), {a.uid: ['current', 'retry'], b.uid: ['candidate']})
            transport.assert_not_called()
        self.assertEqual(before, samples)
        self.assertFalse(review_evidence(samples))

    def test_a_shared_prompt_or_rewrite_cannot_manufacture_a_pattern(self):
        rows = [ConversationSample(QUESTION, text, comment='你想听哪段？', rewrite='同一个开头 ' * 32)
                for text in ('嗯。', '嗯。', '《Remember》啊。', '《Remember》呀！', '这首歌，', '这首歌。')]
        copies = deepcopy(rows)
        with patch('app.ai_assistant._open_chat') as network:
            self.assertEqual(review_features(rows), {})
            network.assert_not_called()
        self.assertEqual(rows, copies)
        self.assertEqual(review_evidence(rows), {})

    def test_observed_retry_has_its_own_side_and_cannot_vote_for_a_habit(self):
        a = ConversationSample(QUESTION, '谢谢你喜欢它呀。', kind='miss', retry_kind='miss',
                               retry='谢谢你喜欢它。你想听哪一段？', rewrite='你想听哪一段？')
        self.assertEqual(review_features([a]), {a.uid: {'handoff': ['retry']}})
        b = ConversationSample(QUESTION, '还是那一段吧。', kind='miss', retry_kind='like',
                               retry='谢谢你喜欢它呀！')
        self.assertEqual(review_features([a, b]), {a.uid: {'handoff': ['retry'], 'opening': ['retry']},
                                                   b.uid: {'opening': ['retry']}})
        self.assertFalse(review_evidence([a, b]))

    def test_openings_are_compared_only_within_the_same_source_version_provider_and_side(self):
        def sample(**fields):
            return ConversationSample(QUESTION, '谢谢你喜欢它呀。', **fields)
        a = sample(provider='qwen')
        b = sample(provider='deepseek')
        c = sample(provider='qwen', base_version='a' * 64)
        d = sample(provider='qwen', base_version='b' * 64)
        e = sample(provider='qwen', comparison='d' * 64, turn=1, alternative='啊，谢谢你喜欢它呀。')
        rows = [a, b, c, d, e]
        self.assertEqual(review_features(rows), {})
        f = ConversationSample('讲讲你的出道曲。', '啊，谢谢你喜欢它！', provider='qwen')
        g = ConversationSample(QUESTION, '我第一次听见它的时候，', comparison='d' * 64, turn=1, provider='qwen',
                               alternative='谢谢你喜欢它。你想听哪一段？', blind_first='candidate')
        rows.extend([f, g])
        features = review_features(rows)
        self.assertEqual(features, {a.uid: {'opening': ['current']}, f.uid: {'opening': ['current']},
                                    e.uid: {'opening': ['candidate']},
                                    g.uid: {'handoff': ['candidate'], 'opening': ['candidate']}})
        self.assertEqual(review_evidence(rows), {})
        self.assertEqual(review_features([a, b]), {})

    def test_hint_is_a_one_turn_signal_without_the_repeated_words(self):
        first = '《Remember》是八千代的出道曲。'
        second = '《Remember》是我的出道曲。'
        self.assertEqual(opening_key(first), opening_key(second))
        self.assertTrue(repeated_opening([first, second]))
        self.assertFalse(repeated_opening([first, second, '啊。', '真的吗？', '欸？', '嗯嗯。']))
        history = [(QUESTION, first), ('那后来呢？', second)]
        reminder = '刚才几次起头有点像'
        turn = packet(history, '你是唱给谁的？')[-1]['content']
        self.assertIn(reminder, turn)
        self.assertNotIn(first, turn)
        for q in ('重新说一遍', '《Remember》现实中是谁作曲？', '详细说说《Remember》的来历',
                  '把这段话逐字复述', '小说里的原话呢？', '为什么是听我说，我又不是彩叶'):
            self.assertNotIn(reminder, packet(history, q)[-1]['content'], q)
        self.assertNotIn(reminder, packet([], QUESTION)[-1]['content'])
        self.assertNotIn(reminder, packet([(first, '再说一次？'), (first, '我在听。')], QUESTION)[-1]['content'])
