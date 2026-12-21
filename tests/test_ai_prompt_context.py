"""How the prompt changes across a topic break in a normal session and in a public trial."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_dialogue_examples import local_quote_reply
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_learning import personal_record
from app.ai_memory_store import NotebookSnapshot
from app.ai_trial import trial_route
from app.ai_turn import active_request, current_topic, topic_transition


def pair(question, reply, **metadata):
    return [{'role': 'user', 'content': question}, {'role': 'assistant', 'content': reply, **metadata}]


def send(history, text, *, prefs=None, store=None):
    if prefs is None:
        prefs = Preview.current().preferences(dict(provider='custom', model='', endpoint='', api_key=''))
    growth = GrowthTurn(text, prefs, store=store)
    session = history + [{'role': 'user', 'content': text}]
    packet = messages_for(session, dict(prefs, _growth=growth))
    return packet, growth


MOVIE = pair('你选《冬天》还是《春天》？', '《春天》，我最喜欢这部。')
BREAK = pair('换个话题吧。', '那我们来玩接龙吧。')
SEARCH = pair('搜一下《雨夜》上映时间', '只说了在冬季上映。', web_search=True)
OTHER = pair('搜一下《鲸落》的导演', '导演名还没公布。', web_search=True)


class ConversationBoundaryTests(unittest.TestCase):
    def test_only_an_explicit_transition_closes_previous_turns(self):
        for text in ('不聊这个了。', '我不想聊天了。', '这件事先不说了。', '先打住。', '当我没说。'):
            self.assertEqual(topic_transition(text), 'stop', text)
        for text in ('换个话题吧。', '咱们聊点别的。', '说点别的，刚才吃的什么？'):
            self.assertEqual(topic_transition(text), 'next', text)
        for text in ('他对我说“换个话题吧”', '《换个话题》好看吗？', '翻译这句话，换个话题吧。',
                     '我改主意了，还是春天。', '不对，你选的才是春天。', '我不想听建议。',
                     '朋友跟我说，换个话题吧。', '如果对方不想聊了，换个话题吧，应该怎么说？',
                     '不是不想聊了，我只是想歇歇。', '别说得这么官方了。'):
            self.assertFalse(topic_transition(text), text)
        self.assertEqual(active_request('这事先不聊了，今晚吃点什么？'), '今晚吃点什么？')
        self.assertEqual(active_request('我改主意了，还是春天。'), '还是春天。')

    def test_skip_the_old_turn_without_deleting_it_or_cancelling_the_conversation_preference(self):
        history = pair('以后别反问我。', '知道啦。') + MOVIE + BREAK
        before = deepcopy(history)
        packet, growth = send(history, '那你觉得呢？')
        self.assertNotIn('《春天》', str(packet))
        self.assertNotIn('以后别反问我', str(packet))
        self.assertIn('别接问题', packet[-1]['content'])
        self.assertIn('接龙', str(packet))
        self.assertFalse(growth.references.earlier)
        self.assertEqual(history, before)
        recall, again = send(history, '刚才你选了哪部电影来着？')
        self.assertTrue(again.references.earlier)
        self.assertIn('《春天》', recall[1]['content'])
        self.assertNotIn('以后别反问我', str(recall))
        self.assertEqual(history, before)

    def test_a_specific_work_must_match_before_it_resets_an_unrelated_turn(self):
        for name, keep in [('《未知》', True), ('《春》', True), ('《春天》', False)]:
            history = MOVIE + pair('别讲' + name + '了。', '好。')
            self.assertEqual('《冬天》' in str(current_topic(history)), keep)
        for metadata in ({'local_reference': True}, {'web_search': True}):
            history = MOVIE + pair('换个话题吧。', '引用', **metadata)
            self.assertEqual(current_topic(history), history)

    def test_do_not_promote_an_old_suggestion_to_a_new_fact_or_resurface_a_retracted_turn(self):
        for hold in ('别再提这件事了。', '当我没说。', '别翻旧账。'):
            packet, turn = send(MOVIE + pair(hold, '好。') + BREAK, '刚才你选了哪部电影来着？')
            self.assertFalse(turn.references.earlier)
            self.assertNotIn('《冬天》', str(packet))

    def test_web_summary_is_attributed_and_not_taught_as_an_example_of_her_voice(self):
        history = SEARCH + OTHER + BREAK
        packet, turn = send(history, '刚才查过的《雨夜》说了什么？')
        self.assertTrue(turn.references.earlier_search)
        self.assertFalse(turn.references.earlier)
        selected = [r for r in packet if '冬季上映' in r['content']]
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]['role'], 'user')
        self.assertIn('仅作参考', selected[0]['content'])
        self.assertNotIn('导演名', str(packet))
        self.assertIn('没有重新联网', packet[-1]['content'])
        _, current = send(SEARCH + OTHER, '之前的查询结果呢？')
        self.assertFalse(current.references.earlier_search)
        for text in ('接龙我先来。', '刚才查过的天气呢？', '刚才查的《睡莲》呢？', '刚才查到的《雨夜》别再提。'):
            packet, turn = send(history, text)
            self.assertFalse(turn.references.earlier_search, text)
            self.assertNotIn('冬季上映', str(packet))
            self.assertNotIn('导演名', str(packet))
        self.assertEqual(trial_route('联网搜一下《雨夜》上映日期', history, False, '').kind, 'search')

    def test_old_sensitive_local_retracted_and_out_of_window_results_stay_out(self):
        q = '刚才查过的《雨夜》说了什么？'
        for history in (pair(SEARCH[0]['content'], '仅有私人原句', local_reference=True) + BREAK,
                        SEARCH + pair('当我没说。', '好。') + BREAK,
                        SEARCH + pair('别再提这个。', '行。') + BREAK,
                        SEARCH + pair('我回来了。', '早呀。') * 10 + BREAK):
            packet, turn = send(history, q)
            self.assertFalse(turn.references.earlier_search)
            self.assertNotIn('仅有私人原句', str(packet))
            self.assertNotIn('冬季上映', str(packet))
        with patch('app.ai_conversation.sensitive_text', side_effect=lambda value, key: '冬季上映' in value):
            packet, turn = send(SEARCH + BREAK, q)
        self.assertFalse(turn.references.earlier_search)
        self.assertNotIn('冬季上映', str(packet))

    def test_local_quote_resolution_also_starts_after_the_topic_change(self):
        with patch('app.ai_dialogue_examples.original_dialogue_requested', return_value=False) as check:
            self.assertIsNone(local_quote_reply('原句呢？', MOVIE + BREAK, public_only=True))
            self.assertEqual(check.call_args.kwargs['previous'], ['换个话题吧。'])

    def test_real_prompt_matches_the_isolated_memory_probe(self):
        approved = personal_record('preference', '我在电影院工作，是放映员。')
        pending = personal_record('preference', '我在剧团工作，是灯光师。', pending=True)

        class FakeNotebook:
            def snapshot(self):
                return NotebookSnapshot((approved, pending))

        for mode, expected in [('auto', True), ('review', True), ('off', False)]:
            for provider in ('deepseek', 'qwen'):
                prefs = dict(learning_mode=mode, provider=provider, author_notes=False)
                packet, _ = send(MOVIE + BREAK, '我之前说过我做什么工作吗', prefs=prefs, store=FakeNotebook())
                self.assertEqual('放映员' in packet[1]['content'], expected)
                self.assertNotIn('灯光师', str(packet))
                self.assertNotIn('《冬天》', str(packet))
                unrelated, _ = send([], '你还记得我养的猫叫什么吗', prefs=prefs, store=FakeNotebook())
                self.assertNotIn('放映员', str(unrelated))

    def test_old_mistake_is_not_replayed_as_the_next_voice_example(self):
        history = pair('我画了只鸟。', '你是说树上的那只吗？')
        packet, _ = send(history, '你刚才说得生硬。')
        self.assertIn('我画了只鸟', str(packet))
        self.assertNotIn('树上的那只', str(packet))
        self.assertIn('用平常聊天', packet[-1]['content'])
        for text in ('我同事写的台词很生硬。', '你刚才说得挺自然。', '朋友说“你刚才说得生硬”。'):
            packet, _ = send(history, text)
            self.assertIn('树上的那只', str(packet), text)
        song = pair('讲讲《Remember》吧。', '分别之后，我又听到了她的歌。')
        packet, _ = send(song, '我又不是彩叶。')
        self.assertNotIn('承认自己接反了', packet[-1]['content'])
        self.assertNotIn('你刚才却说要听他的', packet[-1]['content'])


if __name__ == '__main__':
    unittest.main()
