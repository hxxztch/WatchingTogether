"""Local memory controls must not be conversations or teaching examples."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import complete, messages_for, recall_references
from app.ai_growth import GrowthTurn
from app.ai_learning import eligible, habit_record, personal_record, recall
from app.ai_memory import memory_for_chat
from app.ai_memory_requests import MemoryRequest, memory_request, temporary_scope
from app.ai_memory_store import MemoryStore, StoreError, usable_records
from app.ai_trial import trial_route


def user(text):
    return {'role': 'user', 'content': text}


class RequestTests(unittest.TestCase):
    def test_match_only_suggests_a_search(self):
        for q, hint in (
            ('把我们看过《雨夜》的记忆删掉', MemoryRequest('雨夜', 'memories')),
            ('八千代，请把关于我喜欢吃草莓松饼的记忆删掉吧。', MemoryRequest('草莓松饼', 'memories')),
            ('以后别再提我爱吃松饼的事', MemoryRequest('松饼', 'memories', True)),
            ('别再提上次一起看的《雨夜》', MemoryRequest('雨夜', 'memories', True)),
            ('请你把我爱喝咖啡的事忘了好吗？', MemoryRequest('咖啡', 'memories')),
            ('把你记住的“别反问我”删掉', MemoryRequest('别反问我', 'habits')),
            ('忘掉我对你说过的“别反问我”', MemoryRequest('别反问我', 'habits')),
            ('删掉我的私人记忆里关于草莓松饼的那条', MemoryRequest('草莓松饼', 'hand')),
            ('忘掉：草莓松饼', MemoryRequest('草莓松饼')),
            ('清空全部记忆', MemoryRequest('')),
        ):
            with self.subTest(q=q):
                self.assertEqual(memory_request(q), hint)
                self.assertFalse(eligible(q))
                self.assertEqual(memory_for_chat('我爱喝咖啡', q), '')
                self.assertEqual(trial_route(q, [], False, '').kind, 'blocked')

    def test_ordinary_questions_and_other_speakers_stay_in_chat(self):
        for q in ('你忘记我喜欢松饼了吗？', '忘记我喜欢什么了吗？', '你忘了我叫什么了吗',
                  '你还会忘记我们一起看过的电影吗', '别忘了我喜欢吃什么', '我想忘掉这段记忆',
                  '你为什么会让彩叶忘记你', '以后别再提彩叶', '不要反问', '删除我的记忆会怎样',
                  '她说：“请把我喜欢草莓的记忆删掉。”', '“忘掉我的记忆”是原文吗', '请忘掉我喜欢喝茶是原文吗',
                  '删除影片《记忆》', '删除我让你播放的视频', '联网查一下怎么删除记忆',
                  '朋友说，别用之前的记忆', '请帮我翻译“别用以前的记忆”', '你听过《别用记忆》吗'):
            with self.subTest(q=q):
                self.assertIsNone(memory_request(q))
                self.assertFalse(temporary_scope(q))

    def test_client_and_trial_cannot_dispatch_or_learn_from_a_local_request(self):
        q = '把我们看过《雨夜》的记忆删掉'
        with patch('app.ai_assistant._open_chat') as chat, patch('app.ai_assistant.search') as search, \
                patch('app.ai_growth.MemoryStore') as store:
            turn = GrowthTurn(q, {'learning_mode': 'auto'})
            self.assertFalse(turn.ask or turn.proposals)
            self.assertEqual(turn.commit(), [])
            self.assertFalse(recall_references([user(q)], store).memories)
            with self.assertRaisesRegex(ValueError, '本机'):
                complete([user(q)], {})
            with self.assertRaisesRegex(ValueError, '本机'):
                messages_for([user(q)], {})
            store.assert_not_called()
            store.records.assert_not_called()
            chat.assert_not_called()
            search.assert_not_called()


class LocalRemovalTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.store = MemoryStore(Path(work.name) / 'isolated.db', codec=lambda data, **kw: data[::-1])
        self.taste = personal_record('preference', '我喜欢吃草莓松饼')
        self.event = personal_record('event', '我们上周一起看完了《雨夜》')
        self.habit = habit_record('brief', True, evidence='说短一点')
        self.store.add([self.taste, self.event, self.habit])
        self.prefs = dict(learning_mode='auto', user_name='临时观众', persona='偏好雨天散步',
                          memory='饮料爱喝柚子茶\n【聊电影时】喜欢悬疑喜剧', author_notes=True)

    def test_omit_uses_no_earlier_chat_and_preserves_learning_state(self):
        before = self.store.records()
        prior = [user('之前说过，橘子汁叫夏日暗号'), dict(role='assistant', content='那杯橘子汁呀。')]
        for q, scope in (('这回别参考之前的喜好，挑部电影', 'taste'), ('别参考我上次的偏好，帮我挑片', 'taste'),
                         ('别用记忆，给我挑部电影', 'fresh'), ('这轮别读之前的聊天记录，陪我看电影吧', 'fresh'),
                         ('这回就当第一次见面吧，你是谁', 'fresh'), ('这次别带我的私人资料，讲讲你自己', 'fresh'),
                         ('别用我的偏好，也别用记忆。', 'fresh')):
            with self.subTest(q=q):
                self.assertFalse(memory_request(q))
                self.assertEqual(temporary_scope(q), scope)
                self.assertFalse(eligible(q))
                self.assertFalse(recall(before, q))
                self.assertFalse(memory_for_chat(self.prefs['memory'], q))
                turn = GrowthTurn(q, self.prefs, store=self.store)
                history = prior + [user(q)]
                with patch('app.ai_assistant.trial_notes') as notes:
                    messages = messages_for(history, dict(self.prefs, _growth=turn))
                    notes.assert_not_called()
                self.assertEqual(len(history), 3)
                self.assertEqual(len(messages), 3)
                self.assertIn(q, messages[-1]['content'])
                for term in ('草莓松饼', '雨夜', '偏好雨天散步', '柚子茶', '悬疑喜剧', '夏日暗号', '橘子汁'):
                    self.assertNotIn(term, str(messages))
                self.assertEqual('临时观众' in str(messages), scope == 'taste')
                self.assertEqual(turn.one_sentence, scope == 'taste')
                self.assertFalse(turn.references.memories or turn.ask or turn.proposals)
                turn.receive('嗯。\n<yachiyo_note>{"kind":"event","quote":"我们一起看了电影"}</yachiyo_note>')
                self.assertEqual(turn.commit(), [])
        self.assertEqual(self.store.records(), before)
        q = '我们上次一起看过什么电影？'
        again = GrowthTurn(q, self.prefs, store=self.store)
        outgoing = messages_for(prior + [user(q)], dict(self.prefs, _growth=again, author_notes=False))
        for term in ('临时观众', '雨夜', '柚子茶', '夏日暗号'):
            self.assertIn(term, str(outgoing))

    def test_withdraw_and_restore_each_book_independently(self):
        self.store.remove_selected([self.event, self.habit])
        current = self.store.records()
        self.assertEqual(list(usable_records(current)), [self.taste])
        replaced = [r for r in current if r.state == 'replaced']
        self.assertEqual({r.version for r in replaced}, {self.event.version, self.habit.version})
        for row in replaced:
            self.store.change(row, 'restore')
        self.assertEqual({r.text for r in usable_records(self.store.records())},
                         {self.taste.text, self.habit.text, self.event.text})

    def test_stale_batch_cannot_partially_change_the_other_book(self):
        self.store.change(self.habit, 'delete')
        kept = self.store.records()
        for target in ([], [self.taste, self.taste], [self.event, self.habit],
                       [replace(self.taste, text='我不吃松饼')]):
            with self.assertRaises(StoreError):
                self.store.remove_selected(target, permanent=True)
            self.assertEqual(self.store.records(), kept)

    def test_permanent_removal_is_exact_and_does_not_reactivate_old_versions(self):
        pending = replace(personal_record('event', '我们上次一起听了《旋律》'), state='pending')
        self.store.add([pending])
        self.store.remove_selected([self.taste])
        replaced = next(r for r in self.store.records() if r.state == 'replaced')
        for row in (replaced, pending):
            with self.assertRaises(StoreError):
                self.store.remove_selected([row])
        self.store.remove_selected([pending, self.habit], permanent=True)
        self.assertEqual(set(self.store.records()), {self.event, replaced})
        self.assertEqual(list(usable_records(self.store.records())), [self.event])
        self.store.remove_selected([replaced], permanent=True)
        self.assertEqual(self.store.records(), [self.event])


if __name__ == '__main__':
    unittest.main()
