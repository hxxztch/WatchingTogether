"""A name at the start of a request must not bypass on-device review."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from app.ai_actions import parse_action
from app.ai_assistant import complete, messages_for, recall_references
from app.ai_growth import GrowthTurn
from app.ai_learning import eligible
from app.ai_memory import local_memory_request, memory_for_chat, requested_note
from app.ai_memory_requests import memory_request, temporary_scope
from app.ai_search import search_query
from app.ai_trial import shared_turns, trial_route


def user(text):
    return dict(role='user', content=text)


def reply(text):
    return dict(role='assistant', content=text)


ADDRESSES = ('', '小八，', '八千代，', '月见八千代，', '小八, ', '月见八千代 ')


class LocalRequestTests(unittest.TestCase):
    def test_notes_and_removals_only_reach_review(self):
        with patch('app.ai_assistant._open_chat') as chat, patch('app.ai_assistant.search') as search, \
                patch('app.ai_growth.MemoryStore') as store:
            for prefix in (*ADDRESSES, '小八', '月见八千代', '小八！', '八千代～'):
                for command, note in (
                    ('记住：我喜欢紫薯。', '我喜欢紫薯。'), ('记住：', ''), ('你能帮我记住：冰豆花', '冰豆花'),
                    ('麻烦帮我记住：我爱听雨声', '我爱听雨声'), ('清空全部记忆', None),
                    ('忘掉我的称呼', None), ('把我喜欢紫薯的记忆删掉', None), ('以后别再提我喜欢紫薯', None),
                ):
                    q = prefix + command
                    with self.subTest(message=q):
                        self.assertTrue(local_memory_request(q))
                        self.assertEqual(requested_note(q), note)
                        self.assertEqual(bool(memory_request(q)), note is None)
                        self.assertEqual(trial_route(q, [], False, '').kind, 'blocked')
                        with self.assertRaises(ValueError):
                            shared_turns([user(q), reply('好呀。')], '')
                        self.assertFalse(eligible(q))
                        self.assertFalse(memory_for_chat('喜欢薄荷茶', q))
                        turn = GrowthTurn(q, {'learning_mode': 'auto'})
                        self.assertFalse(turn.ask or turn.proposals)
                        self.assertEqual(turn.commit(), [])
                        self.assertFalse(recall_references([user(q)], store).memories)
                        for method in (complete, messages_for):
                            with self.assertRaisesRegex(ValueError, '本机'):
                                method([user(q)], {})
            chat.assert_not_called()
            search.assert_not_called()
            store.assert_not_called()
            store.records.assert_not_called()

    def test_an_old_request_and_its_reply_are_not_replayed(self):
        for secret in ('小八，记住：我喜欢紫薯', '月见八千代，请把我喜欢紫薯的记忆删掉'):
            for q in ('我喜欢吃什么？', '我们刚才说到了什么？', '下一句呢？'):
                with self.subTest(message=secret, followup=q):
                    history = [user('我听到窗外有猫叫'), reply('听听是几只？'), user(secret), reply('糖桂花'),
                               user('我打算去河边转转'), reply('记得带伞呀。'), user(q)]
                    before = deepcopy(history)
                    messages = messages_for(history, {'learning_mode': 'off', '_no_private_sources': True})
                    self.assertEqual(history, before)
                    self.assertNotIn('紫薯', str(messages))
                    self.assertNotIn('糖桂花', str(messages))
                    self.assertEqual(messages[2:-1], history[:2] + history[4:-1])
                    self.assertIn(q, messages[-1]['content'])

    def test_quoted_questions_cancellations_and_names_are_ordinary_chat(self):
        for q in ('小八，你记住我喜欢草莓了吗？', '月见八千代，你忘记我的名字了吗？', '小八，别记住我喜欢芒果',
                  '我说“小八，记住：我喜欢果冻”', '「小八，清空全部记忆」是我听到的台词',
                  '小八，刚说的「忘掉我的称呼」是举例', '旁白：小八，记住：二月有雪', '小八记住了我的名字',
                  '我听到“小八，创建房间”', '月见八千代，先别播放视频', '小八，帮我联网查一下月亮，算了别查',
                  '小八，联网查询怎么用', '小八，联网查一下我的记忆', '小八，帮我查一下天文台',
                  '小八创建房间', '月见八千代播放视频', '小八帮我联网查一下天文台'):
            with self.subTest(message=q):
                self.assertFalse(local_memory_request(q))
                self.assertIsNone(search_query(q))
                self.assertIsNone(parse_action(q))
                self.assertEqual(trial_route(q, [], False, '').kind, 'chat')

    def test_explicit_query_actions_and_one_turn_preferences(self):
        for prefix in ADDRESSES:
            with self.subTest(prefix=prefix):
                q = prefix + '帮我联网查一下月球的直径'
                self.assertEqual(search_query(q), '月球的直径')
                route = trial_route(q, [], False, '')
                self.assertEqual((route.kind, route.value), ('search', '月球的直径'))
                for command, action in (('创建房间', 'create'), ('播放视频', 'play'), ('加入房间1234', 'join')):
                    self.assertEqual(parse_action(prefix + command).kind, action)
                    self.assertEqual(trial_route(prefix + command, [], False, '').kind, 'blocked')
                for question, scope in (('这次别参考我的喜好，推荐点喝的', 'taste'), ('请别用旧记忆，和我说说话', 'fresh')):
                    self.assertEqual(temporary_scope(prefix + question), scope)
                    self.assertFalse(eligible(prefix + question))
                    self.assertFalse(memory_for_chat('爱喝绿茶', prefix + question))
