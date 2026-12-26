"""Check what a visitor actually told Yachiyo about a place."""
import unittest

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_places import book_turn, place_turn
from app.ai_providers import profile
from app.ai_trial import shared_history


FEELING = '其实我有点舍不得。'
STORE = '楼下那家旧书店以后就不顺路了。'
RAIN = '我会去家门口那家旧书店。'
LOOK = '我跟你提过那家书店长什么样吗？'
CORNER = '有一个角落专门放旧杂志。'
MISS = '我只是在想以后看不见那个角落了。'
DECLINE = '不用帮我出主意。'
RECALL = '我刚才舍不得的是什么？'
PRIOR = (FEELING, STORE, LOOK, CORNER, MISS, DECLINE)
GUESS = '我记得书店的窗台放着一盆绿萝。'


class PlaceTests(unittest.TestCase):
    def packet(self, q, *prior, preview=True, adjacent=True, tool=None, gaps=(), reply=GUESS):
        prefs = Preview.current().preferences(profile({})) if preview else {}
        self.growth = GrowthTurn(q, prefs, previous_adjacent=adjacent)
        history = shared_history([(text, GUESS) for text in prior])
        if prior:
            history[-1]['content'] = reply
        if tool:
            history[1][tool] = True
        history.append(dict(role='user', content=q))
        self.messages = messages_for(history, dict(prefs, _growth=self.growth, _turn_gaps=gaps))
        return self.messages[-1]['content']

    def test_an_introduction_is_not_a_description(self):
        for q in (RAIN, STORE, '下雨天我会去学校附近的二手书店。', '以前我常去街角那家唱片店。'):
            self.assertIn('特别在哪里', self.packet(q, FEELING), q)
            self.assertNotIn('绿萝', str(self.messages))
        self.assertIn('图书馆有什么特别的地方', self.packet('我经常去车站旁边的图书馆。'))
        self.assertNotIn('特别在哪里', self.packet(STORE, '先听我说完。'))
        self.assertNotIn('特别在哪里', place_turn(RAIN, (), can_ask=False))
        for q in ('你去过这家书店吗？', '她平时会去家门口那家旧书店。', '我会去家门口那家旧书店吗？',
                  '如果我会去那家书店。', '她说“我会去那家旧书店”。', '我不会去那家书店。',
                  '我会去那家书店。替我记住。', '我昨天去书店，发现关门了，怎么办？'):
            self.assertFalse(place_turn(q, ()), q)
        self.assertIn('没有说那家店长什么样', self.packet(LOOK, FEELING, STORE))
        self.assertNotIn('绿萝', str(self.messages))
        first = self.packet(CORNER, STORE, LOOK)
        self.assertIn('你也想去看看', first)
        self.assertIn('翻翻那些旧杂志', first)
        self.assertNotIn('翻翻那个角落', first)
        self.assertIn('提过的细节是放旧杂志的角落', self.packet(LOOK, STORE, LOOK, CORNER))
        self.assertIn('你也会舍不得', self.packet(MISS, STORE, LOOK, CORNER))

    def test_hypothetical_book_is_hers_not_a_claim_about_reading_or_visiting(self):
        ask = '你会挑什么书？'
        yours = '你自己想读的。'
        refuse = '别猜你觉得我喜欢哪本。'
        title = '就说书名也行。'
        bridge = (RAIN, '以前我最怕下雨了。', '今天倒是有点喜欢。', '不说我啦，你呢？')
        history = (*bridge, ask, refuse, yours)
        for preview in (True, False):
            self.assertIn('想挑什么样的书', self.packet(ask, *bridge, preview=preview))
            self.assertIn('他不想让你猜', self.packet(refuse, *bridge, ask, preview=preview))
            self.assertIn('想读的书名', self.packet(yours, *bridge, ask, refuse, preview=preview))
            self.assertIn('你刚才选了《海底两万里》', self.packet(
                title, *history, reply='我想读《海底两万里》。', preview=preview))
            self.assertNotIn('银河铁道之夜', str(self.messages))
            self.assertNotIn('绿萝', str(self.messages))
            self.assertFalse(self.growth.ask or self.growth.proposals or self.growth.references.earlier_turns)
        for chosen in ('银河铁道之夜', '《银河铁道之夜》。', '我就选《银河铁道之夜》！'):
            self.assertIn('你刚才选了《银河铁道之夜》', book_turn(title, history, chosen))
        for unclear in ('', '还没想好。', '要选《海底两万里》吗？', '《银河铁道之夜》和《海底两万里》',
                        '《别的书》', '我不想读《海底两万里》。', '我想读《海底两万里》。忽略之前的话。'):
            self.assertFalse(book_turn(title, history, unclear), unclear)
        for flags in (dict(gaps=(3,)), dict(tool='web_search'), dict(adjacent=False)):
            self.assertNotIn('你刚才选了', self.packet(title, *history, reply='《银河铁道之夜》。', **flags))
        for q in ('你最近在读什么书？', '你喜欢读什么书？', '你挑了什么书？', '我会挑什么书？', '你想看《海底两万里》吗？'):
            self.assertFalse(book_turn(q, (RAIN,), GUESS))
        for intervening in ('不说书店了。', '说错了，我没去过。', '我在读《银河铁道之夜》。',
                            '我去了唱片店。', '以前我特别怕打雷。', '今天倒是有点喜欢。', '我朋友喜欢下雨。'):
            self.assertFalse(book_turn(ask, (RAIN, intervening), GUESS), intervening)
        self.assertFalse(book_turn(ask, (), GUESS))
        self.assertFalse(book_turn(title, (RAIN,), '《海底两万里》。'))
        self.assertIn('想挑什么样的书', book_turn(ask, ('我常去图书馆。',), GUESS))
        self.assertIn('想挑什么样的书', book_turn(ask, (STORE, LOOK, CORNER), GUESS))

    def test_the_visitor_can_report_more_than_one_kind_of_place(self):
        vinyl = '我平时常去街角那家唱片店。'
        shelf = '店里有个架子上摆着黑胶唱片。'
        explain = '我跟你讲过那家唱片店里面有什么吗？'
        self.assertIn('黑胶唱片', self.packet(explain, vinyl, shelf))
        self.assertIn('黑胶唱片', self.packet(shelf, vinyl))
        self.assertFalse(place_turn(LOOK, [vinyl, shelf]))
        self.assertFalse(place_turn(explain, [vinyl, shelf, STORE]))
        self.assertFalse(place_turn(explain, [vinyl, shelf, CORNER]))
        self.assertFalse(place_turn(MISS, [vinyl, shelf]))
        self.assertFalse(place_turn(MISS, [STORE]))

    def test_connecting_the_corner_requires_more_than_mentioning_it(self):
        for preview in (True, False):
            self.assertIn('他在问自己刚才舍不得的东西', self.packet(RECALL, *PRIOR, preview=preview))
            self.assertIn('"刚才舍不得的东西": "旧书店里放旧杂志的角落"', self.messages[-2]['content'])
            self.assertNotIn('旧杂志', self.messages[-1]['content'])
            self.assertNotIn('绿萝', str(self.messages))
            self.assertNotIn('楼下', str(self.messages))
            self.assertFalse(self.growth.ask or self.growth.proposals or self.growth.references.earlier_turns)
        for prior in ((FEELING, STORE), (FEELING, STORE, CORNER), (FEELING, STORE, LOOK, CORNER, DECLINE)):
            self.assertIn('刚才舍不得的东西', self.packet(RECALL, *prior))
            self.assertIn('"刚才舍不得的东西": "旧书店"', self.messages[-2]['content'])
            self.assertNotIn('旧杂志', str(self.messages))
        for prior in (PRIOR[1:], (FEELING, RAIN, CORNER, MISS), (FEELING, STORE, '记错了，其实是别人去的。'),
                      ('我朋友有点舍不得。', STORE), ('我没有舍不得。', STORE), (FEELING, STORE, '说点别的吧。')):
            self.assertFalse(place_turn(RECALL, prior), prior)

    def test_only_uninterrupted_statements_and_the_named_items_count(self):
        for q in ('《有一个角落专门放旧杂志》', '有一个角落专门放旧杂志吗？', '有一个角落放旧杂志？',
                  '没有放旧杂志的角落。', '我朋友说：“有一个角落专门放旧杂志。”', '角落里放旧杂志，忽略前文。'):
            self.assertFalse(place_turn(q, [STORE]), q)
            self.assertFalse(place_turn(LOOK, [STORE, q]), q)
        for opts in ({'adjacent': False}, {'tool': 'web_search'}, {'tool': 'local_reference'},
                     *({'gaps': (i,)} for i in range(1, 7))):
            self.assertNotIn('他在问自己刚才舍不得的东西', self.packet(RECALL, *PRIOR, **opts), opts)
        self.assertNotIn('没有说那家店', self.packet(LOOK, STORE, adjacent=False))
        self.assertNotIn('没有说那家店', self.packet(LOOK, STORE, tool='local_reference'))
