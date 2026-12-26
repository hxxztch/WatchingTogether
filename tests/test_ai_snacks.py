"""One real purchase, two flavours, no new long-term record."""
import unittest

from app.ai_assistant import messages_for
from app.ai_conversation import snack_in_chat
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_providers import profile
from app.ai_snacks import flavour_reveal, snack_turn
from app.ai_taste import drink_exchange, topping_guess
from app.ai_trial import shared_history


BUY = '我路上买了两块松饼，想留一块明早吃。'
GUESS = '你猜我挑了哪两种口味？'
SHOW = '是红豆和苹果。我更喜欢酸一点的苹果。'
ATE = '我刚才买的苹果松饼，被我提前吃了。'
LEFT = '那明早还剩哪个口味？'


def pair(q, a='嗯。', **flags):
    result = shared_history([(q, a)])
    result[-1].update(flags)
    return result


class FlavourTests(unittest.TestCase):
    def prompt(self, history, question=LEFT, *, adjacent=True, gaps=()):
        prefs = Preview.current().preferences(profile({}))
        turn = GrowthTurn(question, prefs, previous_adjacent=adjacent)
        messages = messages_for(history + [dict(role='user', content=question)],
                                dict(prefs, _growth=turn, _turn_gaps=gaps))
        self.refs = turn.references
        self.assertFalse(turn.ask or turn.proposals)
        return messages

    def test_distinguish_a_guess_a_reveal_and_her_choice(self):
        history = [BUY, GUESS, SHOW]
        self.assertIn('他给明早的自己留了一份', snack_turn(BUY, []))
        self.assertIn('他买了红豆和苹果', flavour_reveal(SHOW, [BUY, GUESS]))
        for text in ('那你呢？', '你会挑哪种？', '换小八呢？'):
            self.assertIn('只从红豆和苹果里选一种', snack_turn(text, history))
        after = history + ['那你呢？']
        self.assertIn('你上一句挑了苹果', snack_turn('我说的是松饼，你会挑哪种？', after, '我选苹果。'))
        self.assertNotIn('你上一句挑了', snack_turn('我说的是松饼，你会挑哪种？', after, '我选抹茶。'))
        self.assertNotIn('你上一句挑了', snack_turn('我说的是松饼，你会挑哪种？', after, '我选红豆？'))
        self.assertFalse(snack_turn('我说的是蛋糕，你会挑哪种？', after, '我选苹果。'))
        for earlier in (history[:2], [BUY, '你猜我喜欢谁？', SHOW], [BUY, '我朋友说“是红豆和苹果”。'],
                        [BUY, '是红豆和红豆。'], [BUY, '是红豆和苹果，我更喜欢蓝莓。']):
            self.assertFalse(snack_turn('那你呢？', earlier))

    def test_no_answer_is_not_a_forgotten_answer(self):
        history = pair(BUY, '我猜抹茶和苹果。') + pair(ATE)
        packet = history + [dict(role='user', content=LEFT)]
        for gaps in ((), (2,)):
            cue = snack_in_chat(packet, LEFT, [ATE], gaps=gaps)
            self.assertIn('拿不准', cue)
            self.assertNotIn('不记得', cue)
            self.assertNotIn('抹茶', cue)
            self.assertIn('陈述句', cue)
            self.assertEqual('松饼' in cue, not gaps)
        search = pair(ATE, web_search=True) + [dict(role='user', content=LEFT)]
        self.assertNotIn('松饼', snack_in_chat(search, LEFT, [ATE]))

    def test_toppings_belong_only_to_a_cup_the_listener_has_actually_bought(self):
        question = '你猜我加了什么？'
        cup = '回家的路上我买了杯热可可。'
        for event, name in ((cup, '热可可'), ('我在放学路上点了一杯奶茶。', '奶茶'), ('我买了杯柠檬茶。', '柠檬茶')):
            packet = self.prompt(pair(event, '我喜欢加草莓。'), question)
            self.assertIn('你刚才在聊' + name + '。他请你猜加了什么', packet[-1]['content'])
            self.assertNotIn('草莓', str(packet))
            self.assertNotIn('用问句', topping_guess(question, [event]))
        self.assertIn('你自己的口味', self.prompt([], cup)[-1]['content'])
        for other in ('我想买杯热可可。', '室友买了一杯奶茶。', '我买了两杯咖啡。', '我买了杯热可可？',
                      '我没有买热可可。', '我说“我点了一杯奶茶”。', '我今天喝了热可可。'):
            self.assertFalse(topping_guess(question, [other]))
        for other in ('我加了肉桂。', '她问“你猜我加了什么？”', '你猜我喝了什么？', '猜猜我在汤里加了什么？'):
            self.assertFalse(topping_guess(other, [cup]))
        for history in ([], pair(cup, web_search=True), pair(cup, local_reference=True), pair(cup) + pair('我还买了饼干。')):
            self.assertNotIn('他请你猜加了什么', self.prompt(history, question)[-1]['content'])
        self.assertNotIn('他请你猜加了什么', self.prompt(pair(cup), question, adjacent=False)[-1]['content'])

    def test_a_change_of_drink_does_not_mean_tiring_of_the_old_one(self):
        text = '其实我平时更喜欢喝红茶，今天换换口味。'
        for previous, name in [('我选绿茶。', '绿茶'), ('我挑柠檬茶。', '柠檬茶')]:
            cue = drink_exchange(text, [previous], '')
            self.assertIn('选了' + name, cue)
            self.assertIn('平时爱喝红茶', cue)
            self.assertIn('赞成他换着喝', cue)
            self.assertNotIn('喝腻', cue)
        for previous in ('我还是选红茶。', '我选过绿茶吗？', '室友说我选绿茶。'):
            self.assertFalse(drink_exchange(text, [previous], ''))

    def test_a_later_question_can_use_only_the_listeners_original_two_flavours(self):
        start = pair(BUY, '巧克力吧。') + pair(GUESS, '是抹茶和焦糖吗？') + pair(SHOW)
        interval = shared_history([('第%d张明信片寄到了。' % i, '嗯。') for i in range(13)])
        history = start + interval + pair(ATE, '剩下的是牛奶味。')
        messages = self.prompt(history)
        self.assertIn('只剩下红豆味的松饼', messages[-1]['content'])
        self.assertNotIn('抹茶', str(messages))
        self.assertNotIn('剩下的是牛奶味', str(messages))
        self.assertEqual(self.refs.earlier_turns, [(1, False), (3, False)])
        self.assertTrue(self.refs.earlier)
        other = pair('我买了两个蛋糕，准备留一个晚上吃。') + pair('是草莓和巧克力。')
        other += pair('那个巧克力蛋糕被我吃掉了。')
        self.assertIn('只剩下草莓味的蛋糕', self.prompt(other, '那今晚还剩什么味道？')[-1]['content'])
        self.assertNotIn('只剩下草莓味', self.prompt(other, LEFT)[-1]['content'])

    def test_retractions_gaps_and_extra_purchases_cancel_the_inference(self):
        start = pair(BUY) + pair(SHOW)
        for earlier in (pair(BUY, '我猜是苹果和红豆。'), pair('我朋友说“' + BUY + '”') + pair(SHOW),
                        pair(BUY, web_search=True) + pair(SHOW), pair(BUY, local_reference=True) + pair(SHOW),
                        pair(BUY, 'https://example.org') + pair(SHOW), pair(BUY) + pair('是抹茶和红豆。'),
                        start + pair('别再提这件事。'), start + pair('我买错了。'),
                        start + pair('我又买了一份。'), start + pair('我把红豆的送给朋友了。'),
                        start + pair('我问一下', web_search=True)):
            question = self.prompt(earlier + pair(ATE))[-1]['content']
            self.assertNotIn('只剩下红豆味', question)
            self.assertFalse(self.refs.earlier_turns)
        for flags in (dict(adjacent=False), dict(gaps=(1,)), dict(gaps=(2,)), dict(gaps=(3,))):
            self.assertNotIn('只剩下红豆味', self.prompt(start + pair(ATE), **flags)[-1]['content'])
        for text in ('如果' + ATE, '他说“' + ATE + '”'):
            packet = start + pair(text) + [dict(role='user', content=LEFT)]
            self.assertFalse(snack_in_chat(packet, LEFT, (text,)))
        kept = self.prompt(start + pair('我刚才买的苹果松饼，我没有吃。'))[-1]['content']
        self.assertIn('听众没吃掉苹果味', kept)
        self.assertNotIn('只剩下红豆味', kept)

    def test_her_previous_drink_is_only_evidence_of_her_own_choice(self):
        which = '如果让你现在挑一杯饮料，你想喝什么？'
        again = '这次我想听你自己的意见。'
        mine = '我的话会挑乌龙茶。'
        self.assertIn('自己点饮料', drink_exchange(which, (), ''))
        self.assertIn('刚才选了黑糖珍珠奶茶', drink_exchange(again, (which,), '我点黑糖珍珠奶茶，挺甜。'))
        self.assertIn('他也挑好了', drink_exchange(mine, (which, again), '我想喝红茶。'))
        self.assertIn('选了乌龙茶', drink_exchange('但我平时更爱喝红茶，今天是想换个口味。', (mine,), '我想喝绿茶。'))
        for reply in ('他想喝红茶。', '我想喝绿茶？', '我点乌龙茶，还是改成牛奶吧。', '我选《奶茶》。'):
            self.assertNotIn('刚才选了', drink_exchange(again, (which,), reply))
        for q in ('他问“你想喝什么？”', '我想喝什么？', '你想喝什么歌里提到的饮料？'):
            self.assertFalse(drink_exchange(q, (), ''))
        self.assertFalse(drink_exchange(again, ('我还没选好。',), '我想喝绿茶。'))
