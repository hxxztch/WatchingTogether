"""Keep the listener's plans separate from fictional events and invitations to Yachiyo."""
import os
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_conversation import outing_in_chat
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_memory_store import MemoryStore
from app.ai_providers import profile
from app.ai_trial import shared_history


PLAN = '明天我想跟同桌去看展。'
MEET = '我们决定三点在展馆门口见。'
WHO = '对了，刚才跟我约好要去哪的是谁？'
WHEN = '我跟她最后约在了几点？'


def pair(message, reply='嗯。', **flags):
    history = shared_history([(message, reply)])
    history[-1].update(flags)
    return history


def aside(count):
    return shared_history([(f'第{i}张明信片到了。', '海边的景色很好啊。') for i in range(count)])


class OutingTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for cm in (patch.dict(os.environ, LOCALAPPDATA=folder.name, APPDATA=folder.name),
                   patch('socket.socket.connect', side_effect=AssertionError('offline'))):
            cm.start()
            self.addCleanup(cm.stop)
        self.store = MemoryStore(Path(folder.name) / 'test.db', codec=lambda raw, **kw: raw)

    def cue(self, question, prior, *, preview=False, gaps=(), adjacent=True):
        transport = dict(profile({}), learning_mode='auto', author_notes=False)
        prefs = Preview.current().preferences(transport) if preview else transport
        turn = GrowthTurn(question, prefs, store=self.store, previous_adjacent=adjacent)
        original = [dict(m) for m in prior]
        packet = messages_for(prior + [dict(role='user', content=question)],
                              dict(prefs, _turn_gaps=gaps, _growth=turn))
        self.assertEqual(original, prior)
        self.assertFalse(turn.proposals or turn.ask)
        self.assertFalse(turn.references.knowledge)
        self.refs = turn.references
        self.packet = packet
        return packet[-1]['content'].partition('\n')[2]

    def test_listen_to_the_ticket_problem_before_giving_advice(self):
        turns = [PLAN, '结果她刚发消息说临时有事。', '先听我说完。', '我都已经把票买好了。',
                 '我不是来问怎么办的。', '她后来又说，下午三点以后能来。', '如果是你呢，你会怎么做？', MEET]
        cues = ['听众想和同桌去看展', '同行的人临时有事', '他还没说完', '听众已经买好票',
                '不想听安慰或建议', '同桌又能来了', '你会先问同桌几点方便', '他和同行的人已经约好了']
        for preview in (False, True):
            history = []
            for i, (turn, cue) in enumerate(zip(turns, cues)):
                with self.subTest(turn=turn, preview=preview):
                    self.assertIn(cue, self.cue(turn, history, preview=preview))
                    if i in (1, 3, 5, 6, 7):
                        self.assertNotIn('我也会去', str(self.packet))
                    if i in (3, 5, 6):
                        self.assertIn(PLAN, self.packet[-2]['content'])
                        self.assertEqual(self.packet[-2]['role'], 'user')
                    history += pair(turn, '那我也会去，五点见吧。')

    def test_a_different_companion_or_an_interruption_changes_the_advice(self):
        ask = '换作你会怎么办？'
        available = '他刚说三点以后有空。'
        with_friend = pair('我打算跟朋友去看电影。')
        self.assertIn('先问朋友几点方便', self.cue(ask, with_friend + pair(available)))
        for history, flags in ((with_friend + pair('同事刚说三点以后有空。'), {}),
                               (with_friend + pair(available, web_search=True), {}),
                               (with_friend + pair(available), dict(gaps=(1,))),
                               (with_friend + pair(available), dict(adjacent=False)),
                               (with_friend + pair('我换个问题。') + pair(available), {}),
                               (with_friend + pair('他三点以后也没空。'), {})):
            self.assertNotIn('先问朋友几点方便', self.cue(ask, history, **flags))
        self.assertNotIn('同行的人已经约好了', self.cue(MEET, with_friend))
        self.assertNotIn('同行的人已经约好了', self.cue(MEET, []))

    def test_the_same_open_time_allows_different_questions(self):
        earlier = pair('我想跟室友去看书。') + pair('他说下午两点以后有空。', '两点在学校门口见吧。')
        for preview in (False, True):
            for question in ('要换成你呢？', '如果是你呢？', '你自己会怎么办？', '假如是你会怎么做？'):
                with self.subTest(question=question, preview=preview):
                    cue = self.cue(question, earlier, preview=preview)
                    self.assertIn('用第一人称', cue)
                    self.assertIn('先问室友几点方便', cue)
                    self.assertNotIn('建议他', cue)
                    self.assertNotIn('学校门口', str(self.packet))
            self.assertIn('建议他先问室友', self.cue('那我应该怎么办？', earlier, preview=preview))
            self.assertIn('不知道对方', self.cue('你觉得他会怎么做？', earlier, preview=preview))
            self.assertIn('拟一句', self.cue('那你会怎么回他？', earlier, preview=preview))
            self.assertIn('还不知道双方定下的时间', self.cue('我跟室友约了几点？', earlier, preview=preview))
        for other in ('我没问你会怎么做。', '我不是来问你怎么办的。', '室友问我，你会怎么办？',
                      '《如果是你呢》怎么样？', '你会怎么办？先别说，我还没说完。'):
            self.assertNotIn('先问室友几点方便', self.cue(other, earlier), other)

    def test_correcting_the_speaker_does_not_book_a_time(self):
        history = pair(PLAN) + pair('她说三点以后有空。') + pair('如果是你呢？', '你先问问她几点方便。')
        clarify = '我问你会怎么做，没让你安排我。'
        self.assertIn('先跟同桌确认几点见', self.cue(clarify, history))
        self.assertNotIn('先跟同桌确认几点见', self.cue(clarify, history, gaps=(2,)))
        self.assertNotIn('先跟同桌确认几点见', self.cue(clarify, history + pair('我画画去了。')))
        self.assertIn('建议他先问同桌', self.cue('我问的是我怎么办。', history))
        self.assertIn('区分有空和约好', self.cue('三点以后有空，不等于三点见。', history))
        self.assertNotIn('区分有空和约好', self.cue('三点以后有空，跟四点见还是有区别。', history))

    def test_an_extended_exchange_still_needs_an_explicit_confirmation(self):
        lines = [PLAN, '她刚说临时有事。', '先听我说完。', '我都已经把票买好了。',
                 '我不是来问怎么办的。', '她说三点以后有空。', '如果是你呢？',
                 '我问你会怎么做，没让你安排我。', '三点以后有空，跟三点见，还是差一点吧。']
        agreement = '后来我们说好四点半在展馆门口见。'
        before = shared_history([(s, '五点半吧。') for s in lines])
        self.assertIn('还不知道双方定下的时间', self.cue('我跟同桌约了几点？', before))
        self.assertIn('同行的人已经约好了', self.cue(agreement, before))
        question = '我和她约了几点来着？'
        self.assertIn('最后定的时间是四点半', self.cue(question, before + pair(agreement)))
        self.assertNotIn('最后定的时间', self.cue(question, before + pair(agreement), gaps=(6,)))
        before[-2]['content'] = '我又拍了一张照片。'
        self.assertNotIn('最后定的时间', self.cue(question, before + pair(agreement)))

    def test_find_a_confirmed_outing_after_a_song_about_another_place(self):
        prior = (aside(12) + pair(PLAN, '我猜你跟我说好了去海边。') + aside(3)
                 + pair('她后来又说，下午三点以后能来。') + pair(MEET, '我猜在下午五点。') + aside(15)
                 + pair('我写的是周末大家一起去海边的事。', '我们明天去海边？')
                 + pair('这个名字还没定，你要是给它起个名字呢？', '也许就叫《海边》。'))
        for preview in (False, True):
            for q in (WHO, '小八，你还记得我明天要跟谁去看展吗？'):
                self.assertIn('同行人是他的同桌', self.cue(q, prior, preview=preview))
                self.assertTrue(self.refs.earlier)
                self.assertEqual(self.refs.earlier_turns, [(13, False), (18, False)])
                self.assertNotIn('海边', str(self.packet))
                self.assertNotIn('下午五点', str(self.packet))
            after = prior + pair(WHO, '是我和你，下午五点。')
            self.assertIn('最后定的时间是三点', self.cue(WHEN, after, preview=preview))
            self.assertNotIn('下午五点', str(self.packet))
            self.assertIn('展馆门口', self.cue('我和同桌在哪儿见面？', after, preview=preview))
            self.assertIn('跟同桌去看展', self.cue('我和同桌去哪里？', after, preview=preview))
            self.assertIn('只有他和同桌去展馆', self.cue(
                '明天除了展馆，我还说过要去别的地方吗？', after + pair('不是约你哦，是我同桌。'), preview=preview))

    def test_named_person_moved_time_and_unrelated_options(self):
        plan = pair('我明天要和室友去看电影。') + pair('我们说好下午四点在电影院门口见。')
        self.assertIn('最后定的时间是下午四点', self.cue('我跟室友约在了几点？', plan))
        self.assertFalse(self.refs.earlier_turns)
        moved = plan + pair('我们后来改到五点半见面。') + aside(12)
        self.assertIn('最后定的时间是五点半', self.cue('我跟室友约在了几点？', moved))
        self.assertEqual(self.refs.earlier_turns, [(1, False), (2, False), (3, False)])
        other = moved + pair('我和同事说好明天下午四点去图书馆。')
        self.assertIn('同行人是他的室友', self.cue('明天我跟谁去看电影？', other))
        self.assertIn('同行人是他的同事', self.cue('我明天要和谁去图书馆？', other))
        self.assertNotIn('同行人是', self.cue(WHO, other))

    def test_no_confirmation_means_no_set_time_and_no_guess(self):
        for prior in (pair(PLAN), pair(PLAN) + pair('她说下午三点以后能来。'),
                      pair(PLAN) + pair('要不三点在展馆门口见？'),
                      pair(PLAN) + pair('我们决定三点在电影院门口见。'),
                      pair(PLAN) + pair('我和室友决定三点在展馆门口见。'),
                      pair(PLAN) + aside(9) + pair(MEET),
                      pair(PLAN) + pair(MEET) + pair('今天先取消吧。'),
                      pair(PLAN) + pair(MEET) + pair('她说要改期。')):
            with self.subTest(messages=len(prior)):
                self.assertNotIn('最后定的时间', self.cue('我和同桌约在了几点？', prior))
        complete = pair(PLAN) + pair(MEET)
        for q in ('你和我约好了几点？', '我和室友几点见？', '我后天和谁去看展？', '我和谁去图书馆？',
                  '你愿意和我一起去看展吗？', '如果我们约在三点呢？'):
            history = complete + [dict(role='user', content=q)]
            self.assertFalse(outing_in_chat(history, q, (PLAN, MEET)), q)
        unknown = self.cue('我明天跟谁去美术馆？', complete)
        self.assertIn('不能确定是这家场馆', unknown)
        self.assertNotIn('同行人是', unknown)
        ambiguous = self.cue(WHEN, complete + pair('我姐姐还没到家。'))
        self.assertIn('还不能确定', ambiguous)
        self.assertNotIn('最后定的时间', ambiguous)
        self.assertIn('约定已经取消了', self.cue('我跟同桌约了几点？', complete + pair('不去了，临时取消了。')))
        self.assertIn('还不知道双方定下的时间', self.cue('我跟同桌约了几点？', pair(PLAN) + pair('三点以后她有空。')))

    def test_no_replay_after_a_gap_or_with_unusable_sources(self):
        for prior in (pair('朋友说“' + PLAN + '”'), pair('如果' + PLAN), pair('台词是：' + PLAN),
                      pair(PLAN, web_search=True), pair(PLAN, local_reference=True),
                      pair(PLAN, 'https://example.org'), pair(PLAN, '啊' * 250),
                      pair(PLAN) + pair('我去查票。', web_search=True),
                      pair(PLAN) + pair('当我没说。')):
            self.assertNotIn('同行人是', self.cue(WHO, prior + pair(MEET) + aside(10)))
            self.assertFalse(self.refs.earlier_turns)
        complete = pair(PLAN) + pair(MEET) + aside(12)
        for opts in (dict(gaps=(1,)), dict(gaps=(3,)), dict(adjacent=False)):
            self.assertNotIn('同行人是', self.cue(WHO, complete, **opts))
        self.assertNotIn('同行人是', self.cue(WHO, complete + aside(70)))
        self.assertNotIn('同行人是', self.cue(WHO, complete + pair('别再提这件事。')))
