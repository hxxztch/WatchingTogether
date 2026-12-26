"""A one-turn correction may reject the handoff without rejecting a choice already made."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_author import ConversationSample
from app.ai_conversation import rejected_reply
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_learning import proposals_for
from app.ai_persona import correction_at, reply_correction
from app.ai_review_patterns import reply_clues, review_features
from app.ai_trial import shared_history
from app.ai_tuning import retry_span, review_turns
from app.ai_turn import opening_key, quoted_translation, repeated_opening
from app.ai_voice import floor_reply
from tools.yachiyo_prompt_lab import author_signals


PICK = '你更想看《星海》还是《云山》？'
ASK = '那你呢？'
AGAIN = '我是问你呀。'
PICKED = '我选《星海》。你呢？'
HANDOFFS = ('刚才你让他拿主意', '刚才你只顾着问他', '他等你开口，你刚才却说要听他的')


def exchange(original, reply, question, **meta):
    return [*shared_history([(original, reply)]), dict(role='user', content=question, **meta)]


def assemble(original, reply, question, provider='custom'):
    prefs = Preview.current().preferences(dict(provider=provider, endpoint='', model='', api_key=''))
    history = exchange(original, reply, question)
    original_history = deepcopy(history)
    growth = GrowthTurn(question, prefs)
    packet = messages_for(history, dict(prefs, _growth=growth))
    assert history == original_history
    return packet, growth


class HandoffTests(unittest.TestCase):
    def test_let_her_pick_or_offer_an_opinion_without_making_it_a_habit(self):
        items = [
            (PICK, '你想看哪部？', '我让你选，怎么又让我选？', 0),
            (PICK, '你挑，我放。', AGAIN, 0),
            (PICK, '你来挑吧。', '为什么又是我挑？', 0),
            (PICK, ASK, '问你呢，干嘛踢回给我？', 0),
            (PICK, ASK, '小八，问你呢。', 0),
            (PICK, ASK, '月见八千代问你呢？', 0),
            (PICK, ASK, '明明是我来问你呀。', 0),
            ('你喜欢喝什么？', ASK, '我在问你呢。', 1),
            ('你觉得这部结尾怎么样？', ASK, '我本来想听你的看法呀。', 1),
            ('我想听你讲讲为什么爱吃松饼。', '你先说说，你喜欢什么口味？', '我来听你讲的呀。', 1),
            ('讲讲《Remember》吧。', '等你想说的时候我再听你说。', '我想听你讲，不是要你问我。', 2),
        ]
        for source, answer, correction, kind in items:
            with self.subTest(source=source, correction=correction):
                self.assertEqual(proposals_for(correction), [])
                history = exchange(source, answer, correction)
                self.assertTrue(rejected_reply(history, 1))
                packet, growth = assemble(source, answer, correction)
                self.assertIn(history[0], packet)
                self.assertNotIn(history[1], packet)
                self.assertIn(correction, packet[-1]['content'])
                self.assertIn(HANDOFFS[kind], packet[-1]['content'])
                self.assertEqual('自己选一个' in packet[-1]['content'], kind == 0)
                self.assertNotIn('听完他的回答', packet[-1]['content'])
                self.assertNotIn('承认自己接反了', packet[-1]['content'])
                self.assertFalse(growth.proposals)

    def test_a_short_reminder_needs_an_actual_adjacent_handoff(self):
        prefs = dict(learning_mode='off', author_notes=False)
        for q in ('小八，问你呢。', '明明是我来问你呀。', '我在问你呢。'):
            for a in ('我选《云山》。', '我有点饿了。', '她问“你呢？”'):
                self.assertFalse(correction_at(exchange(PICK, a, q), 2))
            for key in ('web_search', 'local_reference'):
                h = exchange(PICK, ASK, q)
                h[1][key] = True
                self.assertFalse(correction_at(h, 2))
            for adjacent, gaps in ((False, ()), (True, (1,))):
                g = GrowthTurn(q, prefs, previous_adjacent=adjacent)
                request = messages_for(exchange(PICK, ASK, q), dict(prefs, _growth=g, _turn_gaps=gaps))
                self.assertNotIn('《云山》', str(request))
                self.assertFalse(any(cue in str(request) for cue in HANDOFFS))
                self.assertFalse(g.proposals)
        for q in ('听到同学问你呢？', '她说「问你呢」', '我在问你呢，算了，换个话题吧。'):
            self.assertFalse(correction_at(exchange(PICK, ASK, q), 2))

    def test_listener_introductions_are_symmetric_and_do_not_invent_a_mistake(self):
        for intro in ('我只是个普通听众，我不是彩叶。', '我不是彩叶，我只是个普通听众。',
                      '我只是个歌迷，我又不是彩叶。'):
            packet = messages_for([dict(role='user', content=intro)], {})
            cue = packet[-1]['content']
            self.assertIn('他以听众的身份和你说话', cue)
            self.assertNotIn('别把话题递还给他', cue)
            self.assertNotIn('道歉', cue)
        question = '我不是彩叶，想听你讲讲《Remember》。'
        self.assertNotIn('他以听众的身份和你说话', reply_correction(question))

    def test_author_review_can_show_the_original_and_pure_correction_together(self):
        first = ('给我讲讲《Remember》。', '等你想说的时候，再听你说。')
        for message in ('我问的是你，怎么又问我？', '别背台词，重说一次。'):
            rows = shared_history([first, (message, '分别的时候，她把歌唱给我听。')])
            self.assertEqual(retry_span(rows, 2), (1, 2))
            rows[2]['content'] += '我今天买了新的雨伞。'
            self.assertFalse(retry_span(rows, 2))

    def test_do_not_erase_the_pick_when_the_user_only_objects_to_a_followup(self):
        for provider in ('qwen', 'deepseek'):
            for answer in (PICKED, '《云山》！那你呢？', '我更想看《云山》，你想看哪部？'):
                with self.subTest(provider=provider, answer=answer):
                    history = exchange(PICK, answer, '我问的是你，怎么又问我？')
                    self.assertFalse(rejected_reply(history, 1))
                    packet, _ = assemble(PICK, answer, history[-1]['content'], provider)
                    self.assertIn(history[1], packet)
                    self.assertNotIn('自己选一个', packet[-1]['content'])
                    self.assertIn('沿用刚才的选择', packet[-1]['content'])
                    self.assertNotIn('handoff', reply_clues(PICK, answer))
        # Do not invent an unwanted followup when the answer stopped at a choice.
        self.assertNotEqual(floor_reply(PICK, '我选《星海》。'), 'chosen')

    def test_only_the_adjacent_exchange_can_confirm_the_mistake(self):
        self.assertFalse(reply_correction(AGAIN))
        self.assertFalse(reply_correction(AGAIN, previous=(PICK,)))
        ordinary = exchange(PICK, ASK, AGAIN)
        for meta in ('web_search', 'local_reference', '_after_gap'):
            history = deepcopy(ordinary)
            history[2 if meta == '_after_gap' else 1][meta] = True
            self.assertFalse(correction_at(history, 2))
            self.assertFalse(rejected_reply(history, 1))
        cases = [
            ('你帮我挑一部适合我的电影。', '你想看哪一类？'),
            ('你觉得我适合什么颜色？', '你喜欢哪种？'),
            ('我说你挑我放。', '你挑，我放。'),
            ('我喜欢你选的那部。', ASK),
            ('同事问我你更想看哪部？', ASK),
            ('我们轮流来。你问问我想看哪部。', '你想看哪部？'),
            (PICK, '她说“那你呢？”'),
            (PICK, '你挑的那部我挺喜欢。'),
            (PICK, '你选过什么我不知道。'),
            (PICK, '我选《星海》。'),
            (PICK, '《你想看哪部》'),
        ]
        for source, answer in cases:
            with self.subTest(source=source, answer=answer):
                self.assertFalse(floor_reply(source, answer))
                self.assertFalse(reply_correction(AGAIN, previous=(source, answer)))
                self.assertFalse(rejected_reply(exchange(source, answer, AGAIN), 1))
                self.assertNotIn('handoff', reply_clues(source, answer))

    def test_quotes_and_topic_changes_have_their_own_task(self):
        for text in ('把“我让你选，怎么又让我选”翻成日语。', '帮我翻译“我又不是彩叶”。',
                     '请把「你想看哪部」翻译成英文。', '“我问的是你”用日语怎么说？'):
            self.assertTrue(quoted_translation(text))
            packet, _ = assemble(PICK, ASK, text)
            self.assertIn(dict(role='assistant', content=ASK), packet)
            self.assertIn('翻译引号里的话', packet[-1]['content'])
            self.assertNotIn('自己选一', packet[-1]['content'])
            self.assertFalse(any(c in packet[-1]['content'] for c in HANDOFFS))
        for text in ('别翻译“我想看什么”。', '她说“我想看什么”，你怎么理解？',
                     '我觉得这句“我想看什么”的翻译不准。', '“这是翻译吗？”'):
            self.assertFalse(quoted_translation(text))
        packet, _ = assemble(PICK, ASK, '我让你选，怎么又让我选？算了，换个话题吧。')
        self.assertNotIn('《星海》', str(packet))
        self.assertFalse(any(c in packet[-1]['content'] for c in HANDOFFS))

    def test_declared_feedback_joins_the_replay_without_opening_the_author_store(self):
        history = shared_history([(PICK, ASK), (AGAIN, '《云山》！')])
        self.assertEqual(retry_span(history, 1), (1, 2))
        self.assertEqual(retry_span(history, 2), (1, 2))
        self.assertEqual(review_turns(history, number=1)[0].feedback, AGAIN)
        self.assertFalse(retry_span(history, 1, gaps={1}))
        self.assertFalse(review_turns(history, number=1, gaps={1})[0].feedback)
        confirmed = ConversationSample(PICK, ASK, 'miss', focus='interaction')
        ignored = ConversationSample(PICK, ASK, 'like', focus='interaction')
        with patch('app.ai_author.AuthorLibrary.connect', side_effect=AssertionError):
            signals = author_signals([confirmed, ignored])
            self.assertEqual(signals['related']['L09'], 1)
            self.assertNotIn(PICK, str(signals))
            self.assertFalse(author_signals([ignored])['related'])

    def test_repeated_short_repairs_are_clues_only(self):
        a, b = '啊，我问反了。想看《云山》。', '哎，是我给问反啦。想去听雨。'
        self.assertTrue(opening_key(a))
        self.assertTrue(repeated_opening([a, b]))
        self.assertFalse(repeated_opening(['嗯。', '嗯。']))
        self.assertFalse(repeated_opening([a, '我听错了。']))
        m = ConversationSample('是我问你。', a, 'unsure', provider='qwen')
        n = ConversationSample(AGAIN, b, 'unsure', provider='qwen')
        other = ConversationSample(AGAIN, b, 'unsure', provider='deepseek')
        self.assertNotIn('opening', review_features([m, other]).get(m.uid, {}))
        self.assertIn('opening', review_features([m, n])[m.uid])
        self.assertFalse(author_signals([m, n, other])['related'])
