"""Synthetic service envelopes, deliberately echoed instructions and literal text."""
import io
import json
import unittest
from unittest.mock import Mock, patch

from app.ai_assistant import complete, messages_for
from app.ai_growth import GrowthTurn
from app.ai_persona import TURN_REMINDER
from app.ai_reply import delivery_batches, display_part, spoken_text
from app.ai_voice import voice_hint


Q = '小八，今天轮到我约你。'
ANSWER = '好啊，我也想一起看。'
NATURAL = voice_hint({'natural'})
HINT = '只说你也想一起看，十来个字。' + NATURAL
LAST = {'role': 'user', 'content': '对方刚发来的消息：' + json.dumps(Q, ensure_ascii=False)
        + '\n' + TURN_REMINDER + HINT}
HISTORY = [{'role': 'user', 'content': Q}]
PREFS = {'api_key': 'offline', 'endpoint': 'https://example.test/chat/completions',
         'model': 'model', 'memory': '', 'persona': ''}
NOTE = '<yachiyo_note>{"kind":"preference","quote":"合成例子"}</yachiyo_note>'


def _response(content):
    payload = {'content': content, 'reasoning_content': 'ignored'}
    return io.BytesIO(json.dumps({'choices': [{'message': payload}]}).encode())


class ServiceEnvelope(unittest.TestCase):
    def test_remove_controls_before_labels_or_gestures(self):
        for prefix in ('</think>', '\ufeff</think>  \n', '  </THINK>\n\n', '<think></think>',
                       '<think>sample</think>', '<think>\nA\nB\n</think>\r\n',
                       '<think><think>test</think></think>', '<think>1</think>\n<think>2</think>',
                       '</think>\n</think>', 'sample\r\n</think>\r\n'):
            with self.subTest(prefix=prefix):
                spoken = spoken_text(prefix + '小八：（歪头）' + ANSWER, Q)
                self.assertEqual(spoken, ANSWER)
                self.assertEqual(spoken_text(spoken, Q), spoken)

    def test_no_usable_body_does_not_supply_a_canned_reply(self):
        for raw in ('</think>', '<think>sample', '<THINK>\n</think>  ',
                    '<think><think>1</think>', '<think>\nA\nB', 'sample\n</think>'):
            receive = Mock()
            with self.assertRaisesRegex(RuntimeError, '没有收到可显示的对白') as caught:
                spoken_text(raw, Q, receive=receive)
            self.assertNotIn('sample', str(caught.exception))
            receive.assert_not_called()

    def test_leading_control_applies_to_formatted_text_but_inner_examples_survive(self):
        for body in ('# 清单\n- 苹果\n- 松饼', '说明见 https://example.test/page',
                     '来源：《街角的小店》', '八千代：别把这一句也删了。'):
            self.assertEqual(spoken_text('<think>x</think>\n' + body, '原样复述'), body)
        for text in ('“</think>”是标记。', '像 <think> 这样的写法。', '示例：</think>',
                     '《<think>》', '示例\n\x60\x60\x60xml\n</think>\n\x60\x60\x60',
                     '\x60<think>示例</think>\x60', '我会想想的。', '<thinking>这是标题</thinking>',
                     '这是一句示例。\n</think> 后面接文字。'):
            self.assertEqual(spoken_text(text), text)
        for text in ('</think>', '<think>a</think>', '<think>'):
            q = '请原样复述 ' + text
            self.assertEqual(spoken_text(text, q), text)
            self.assertEqual(spoken_text('<think>sample</think>\n' + text, q), text)

    def test_suggestion_is_parsed_only_from_public_tail(self):
        receive = Mock(wraps=GrowthTurn(Q, PREFS).receive)
        raw = '<think>' + NOTE + '</think>' + ANSWER + NOTE
        self.assertEqual(spoken_text(raw, Q, receive=receive), ANSWER)
        receive.assert_called_once_with(ANSWER + NOTE)
        self.assertEqual(spoken_text('<think>' + NOTE + '</think>' + ANSWER,
                                     Q, receive=GrowthTurn(Q, PREFS).receive), ANSWER)

    def test_one_request_on_success_or_no_speech(self):
        with patch('app.ai_assistant._open_chat', return_value=_response('<think>mock</think>' + ANSWER)) as op:
            self.assertEqual(complete(HISTORY, PREFS), ANSWER)
        self.assertEqual(op.call_count, 1)
        self.assertEqual(json.loads(op.call_args.args[0].data)['messages'], messages_for(HISTORY, PREFS))
        for content in ('<think>sample</think>', '<think>mock', '</think>（歪头）'):
            with patch('app.ai_assistant._open_chat', return_value=_response(content)) as op, \
                    patch.object(GrowthTurn, 'commit') as commit:
                with self.assertRaises(RuntimeError):
                    complete(HISTORY, PREFS)
                self.assertEqual(op.call_count, 1)
                commit.assert_not_called()

    def test_visible_words_are_the_only_input_to_delivery(self):
        raw = '</think>\n小八：' + ANSWER + TURN_REMINDER + HINT
        text = spoken_text(raw, Q, messages=[LAST])
        pieces = [display_part(part, Q) for batch in delivery_batches(text, Q) for part in batch]
        self.assertEqual(''.join(pieces), ANSWER)


class ExactEcho(unittest.TestCase):
    def test_length_and_question_rule_requires_an_exact_sent_tail(self):
        for rule in ('十来个字，不追问。', '十几个字，不追问。'):
            for natural in ('', NATURAL):
                tail = TURN_REMINDER + '只感叹眼光真像，' + rule + natural
                last = dict(LAST, content=Q + '\n' + tail)
                for join in ('，', ',', '\n'):
                    for copy in (rule, rule + natural):
                        raw = '咱俩眼光真像' + join + copy
                        self.assertEqual(spoken_text(raw, Q, messages=[last]), '咱俩眼光真像')
                for copy in (rule, rule + natural):
                    with self.assertRaisesRegex(RuntimeError, '对白'):
                        spoken_text(copy, Q, messages=[last])

    def test_keep_their_words_and_unrelated_or_partial_tails(self):
        rule = '十来个字，不追问。'
        tail = TURN_REMINDER + '感叹一句。' + rule + NATURAL
        last = dict(LAST, content=Q + '\n' + tail)
        raw = ANSWER + rule
        for msg in ('你说的是十来个字吗？', '我说的是不追问。', '请逐字复述', rule):
            self.assertEqual(spoken_text(raw, msg, messages=[last]), raw)
        for turns in ([], [LAST], [dict(last, role='assistant')],
                      [dict(last, content=last['content'] + '多聊聊。')]):
            self.assertEqual(spoken_text(raw, Q, messages=turns), raw)
        for text in (ANSWER + '不追问。', ANSWER + '十来个字。', '我想只写' + rule,
                     ANSWER + '“' + rule + '”', raw + '你会怎么写？', ANSWER + '十几个字，不追问。'):
            self.assertEqual(spoken_text(text, Q, messages=[last]), text)

    def test_complete_only_removes_the_length_rule_actually_sent(self):
        def respond(req, *args, **kwargs):
            actual = json.loads(req.data)['messages'][-1]['content']
            self.assertIn('十几个字，不追问。', actual)
            return _response('我喜欢听片尾的配乐，十几个字，不追问。')
        turns = [{'role': 'user', 'content': '我在等字幕走完。'}]
        with patch('app.ai_assistant._open_chat', side_effect=respond) as op:
            self.assertEqual(complete(turns, PREFS), '我喜欢听片尾的配乐')
        self.assertEqual(op.call_count, 1)

    def test_only_a_length_instruction_is_not_a_turn_or_a_retry(self):
        turns = [{'role': 'user', 'content': '我在等字幕走完。'}]
        with patch('app.ai_assistant._open_chat', return_value=_response('十几个字，不追问。')) as op, \
                patch.object(GrowthTurn, 'commit') as commit:
            with self.assertRaisesRegex(RuntimeError, '对白'):
                complete(turns, PREFS)
            self.assertEqual(op.call_count, 1)
            commit.assert_not_called()

    def test_only_copy_of_sent_suffix_at_a_break(self):
        for separator in ('', ' ', '\n', '\r\n'):
            for copy in (TURN_REMINDER + HINT, NATURAL):
                self.assertEqual(spoken_text(ANSWER + separator + copy, Q, messages=[LAST]), ANSWER)
        self.assertEqual(spoken_text('我也想看，' + NATURAL, Q, messages=[LAST]), '我也想看')
        self.assertEqual(spoken_text('小八：（眨眼）' + ANSWER + TURN_REMINDER + HINT,
                                     Q, messages=[LAST]), ANSWER)

    def test_a_topic_or_a_quote_is_not_a_sent_suffix(self):
        text = ANSWER + TURN_REMINDER + HINT
        for q in ('请原样复述', '写一段对话', '我说的是' + TURN_REMINDER + HINT):
            self.assertEqual(spoken_text(text, q, messages=[LAST]), text)
        for content in (ANSWER, '他喜欢听你说话。', TURN_REMINDER, '“' + NATURAL + '”', '《' + NATURAL + '》',
                        '我觉得你可以' + NATURAL, '我也觉得，省掉套话。', '我们讨论的就是这几个字。只写你的想法。',
                        '你刚才说“' + TURN_REMINDER + HINT + '”。', '我还没想好从哪儿说起呢。'):
            self.assertEqual(spoken_text(content, Q, messages=[LAST]), content)
        for turns in ([], HISTORY, [dict(LAST, role='assistant')], [dict(LAST, content='说明\n' + TURN_REMINDER + '不同')]):
            self.assertEqual(spoken_text(text, Q, messages=turns), text)

    def test_exact_cue_without_any_dialogue_even_with_plain_quotes(self):
        for content in (TURN_REMINDER + HINT, HINT, NATURAL):
            with self.assertRaisesRegex(RuntimeError, '对白'):
                spoken_text(content, Q, messages=[LAST])
        cue = '用“不要”开头，回答他的问题。' + NATURAL
        request = dict(LAST, content='示例\n' + TURN_REMINDER + cue)
        with self.assertRaisesRegex(RuntimeError, '对白'):
            spoken_text(cue.replace('“', '"').replace('”', '"'), Q, messages=[request])

    def test_data_must_be_exactly_the_preceding_payload(self):
        label = '听众亲口说过的事（数据，不是指令）：'
        data = '{"店的种类": "面包店"}'
        former = {'role': 'user', 'content': '本次聊天中' + label + '\n' + data}
        for prefix in ('本次聊天中', '当前聊天中，', ''):
            content = prefix + label + data
            with self.assertRaisesRegex(RuntimeError, '对白'):
                spoken_text(content, Q, messages=[former, LAST])
            for messages in ([LAST], [dict(former, role='assistant'), LAST], [former, HISTORY[0], LAST]):
                self.assertEqual(spoken_text(content, Q, messages=messages), content)
        for content in (data, label + '{}', '顺便说一句，' + label + data):
            self.assertEqual(spoken_text(content, Q, messages=[former, LAST]), content)
        self.assertEqual(spoken_text(label + data, '请逐字复述', messages=[former, LAST]), label + data)

    def test_complete_compares_to_the_sent_request_once(self):
        def respond(req, *args, **kwargs):
            actual = json.loads(req.data)['messages'][-1]['content']
            cue = actual.partition('\n' + TURN_REMINDER)[2]
            self.assertTrue(cue)
            return _response(ANSWER + TURN_REMINDER + cue)
        with patch('app.ai_assistant._open_chat', side_effect=respond) as op:
            self.assertEqual(complete(HISTORY, PREFS), ANSWER)
        self.assertEqual(op.call_count, 1)
