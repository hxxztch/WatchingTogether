"""What the listener said over the phone, and what they choose to tell us now."""
from test_ai_speaking_turns import Exchange


MUM = '我妈刚给我打了个电话。'
DAD = '昨天我给爸爸打了个电话。'
SIS = '我刚和姐姐通完电话。'
ASK = '她就问我吃饭了没。'
SAID = '我说吃了。'
ACTUALLY = '其实我还没吃。'
WORRY = '我就是不想让她担心。'
SAID_WHAT = '你还记得我是怎么跟她说的吗？'
REAL = '那我到底吃没吃？'
BOTH = '你能陪我吃点东西吗？'
WHO = '谁打给谁？'


class TellingEachOther(Exchange):
    def test_care_is_addressed_to_the_caller_and_listener(self):
        for first, question, worry, person in (
                (MUM, ASK, WORRY, '妈妈'), (DAD, '他问我吃饭了没。', '我不想让他担心。', '爸爸'),
                (SIS, ASK, WORRY, '姐姐')):
            story = (first, question, SAID, ACTUALLY)
            self.assertIn(person + '担心', self.cue(worry, *story))
            self.short()
            self.assertIn('你慢慢吃', self.cue(BOTH, *story, worry))
            self.assertIn('我就放心', self.cue('后来我吃了。', *story, worry, BOTH))
            self.short()

    def test_reported_answer_is_separate_from_what_happened(self):
        for preview in (False, True):
            start = (MUM, ASK, SAID)
            self.assertIn('“你说吃了”', self.cue(SAID_WHAT, *start, preview=preview))
            self.short()
            self.assertIn('还不知道', self.cue(REAL, *start, preview=preview))
            self.assertIn('还没吃', self.cue(ACTUALLY, *start, preview=preview))
            self.assertNotIn('撒谎', str(self.packet))
            rest = start + (ACTUALLY, WORRY)
            self.assertIn('担心', self.cue(WORRY, *rest[:-1], preview=preview))
            self.assertIn('“你说吃了”', self.cue(SAID_WHAT, *rest, preview=preview))
            self.assertIn('“你还没吃”', self.cue(REAL, *rest, SAID_WHAT, preview=preview))
            self.assertIn('“妈妈打给你”', self.cue(WHO, *rest, SAID_WHAT, REAL, preview=preview))
            self.assertIn('陪你', self.cue(BOTH, *rest, SAID_WHAT, REAL, preview=preview))
            self.short()
        self.assertIn('“你说吃了”', self.cue(SAID_WHAT, MUM, ASK, SAID, ACTUALLY, REAL))
        self.assertIn('“你还没吃”', self.cue(REAL, MUM, ASK, SAID, ACTUALLY, BOTH))

    def test_a_later_meal_does_not_rewrite_that_phone_call(self):
        history = (DAD, '他问我吃饭了没有。', '我说我还没吃。', '其实当时还没吃。', '后来我吃了。')
        q = '我怎么跟我爸说的来着？'
        self.assertIn('“你当时还没吃”', self.cue('我是不是一开始就吃了？', *history))
        self.assertIn('“你说还没吃”', self.cue(q, *history))
        self.assertIn('“后来吃了”', self.cue('现在呢？', *history, q))
        self.assertIn('“后来吃了”', self.cue(REAL, *history))
        self.assertIn('“你打给爸爸”', self.cue(WHO, *history, q))
        self.assertIn('“你说还没吃”', self.cue(q, *history[:-2]))
        self.assertIn('还不知道', self.cue(REAL, *history[:-2]))
        self.assertIn('还不知道', self.cue('我是不是一开始就吃了？', *history[:-2], history[-1]))
        self.assertNotIn('后来吃了', self.cue('现在呢？', *history, WHO))

    def test_withdrawal_and_an_unheard_exchange_do_not_supply_an_answer(self):
        revoke = '我只说她问我了，没说我是怎么回答的。'
        history = (MUM, ASK, SAID, ACTUALLY, revoke)
        self.assertIn('还不知道', self.cue('那我是怎么回答的？', *history))
        self.assertIn('“你还没吃”', self.cue(REAL, *history))
        self.assertIn('“问你吃饭了没”', self.cue('她刚说了什么？', *history))
        self.assertIn('你说的', self.cue('你怎么知道我跟她说吃了？', MUM, ASK, SAID))
        self.assertIn('还不知道', self.cue('你知道我真的吃了没吗？', MUM, SAID, '她就挂了。'))
        self.assertIn('还不知道', self.cue('那我是怎么回答的？', MUM, SAID, '她就挂了。', revoke))
        self.assertIn('还不知道', self.cue(REAL, MUM, ASK, SAID))
        self.assertNotIn('“你说吃了”', self.cue(SAID_WHAT, MUM, (ASK, '你说吃了。')))
        for no in ('要是我说吃了。','她说她吃了。','我没跟她说吃了。','她讲的是“我说吃了”。','我说了吃了这句台词。'):
            self.assertNotIn('“你说吃了”', self.cue(SAID_WHAT, MUM, ASK, no))
        for no in ('要是我还没吃。','我还没吃吗？','我昨天没吃。','她还没吃。','妈妈把饭吃了。','我说错了。'):
            self.assertNotIn('“你还没吃”', self.cue(REAL, MUM, ASK, SAID, no))
        for opt in ({'adjacent':False}, {'gaps':(1,)}, {'flag':(1,'web_search')}, {'flag':(2,'local_reference')}):
            self.assertNotIn('“你说吃了”', self.cue(SAID_WHAT, MUM, ASK, SAID, ACTUALLY, **opt))
            self.assertNotIn('“你还没吃”', self.cue(REAL, MUM, ASK, SAID, ACTUALLY, **opt))

    def test_calls_can_end_with_something_left_unsaid(self):
        h = (SIS, '她没说几句话。', '倒是我先挂的。', '其实我还有好多话没说。', '我就是有点想她。')
        self.assertIn('没说几句', self.cue(h[1], *h[:1]))
        self.assertIn('没说完', self.cue(h[3], *h[:3]))
        self.assertIn('想她', self.cue(h[4], *h[:4]))
        self.assertNotIn('打回去', self.cue(h[4], *h[:4]))
        self.assertIn('“你先挂的”', self.cue('谁先挂的电话？', *h))
        self.assertIn('我听着', self.cue('你不用劝我再打过去。', *h))
        self.assertIn('“我还不知道谁先打的”', self.cue(WHO, *h, '你不用劝我再打过去。'))
        self.assertNotIn('想她', self.cue(h[4], DAD, '他没接。'))
        self.assertNotIn('“你先挂的”', self.cue('谁先挂的电话？', *h, '这是我想写的台词。'))
        self.assertIn('不追问', self.cue('是她先挂的。', MUM, ASK, ('我说吃了。','后来呢？')))
        self.assertIn('还有没有想说', self.cue('是她先挂的。', MUM, ASK))

    def test_two_updates_in_one_message_are_heard_in_order(self):
        for lead in ('我妈刚打电话问我吃饭了没。', '我妈刚给我打了个电话，她就问我吃饭了没。',
                     '我妈刚给我打了个电话. 她就问我吃饭了没.'):
            for phrase in ('我说吃了，其实我还没吃。', '我说吃了。其实我还没吃。', '我跟她说我吃过了，其实我还没吃。'):
                with self.subTest(lead=lead, phrase=phrase):
                    self.assertIn('问吃饭没有', self.cue(lead))
                    self.assertIn('还没吃', self.cue(phrase, lead))
                    self.assertIn('“你说吃了”', self.cue(SAID_WHAT, lead, phrase))
                    self.assertIn('“你还没吃”', self.cue(REAL, lead, phrase, SAID_WHAT))
                    self.assertIn('“妈妈打给你”', self.cue(WHO, lead, phrase, SAID_WHAT, REAL))
        line = '我刚给爸爸打了个电话，他没接。'
        self.assertIn('没接', self.cue(line))
        self.assertIn('“你打给爸爸”', self.cue('一开始是谁打给谁的？', line, '他打回来了。'))
        self.assertIn('“爸爸打给你”', self.cue(WHO, line, '他打回来了。'))
        for compact in ('我刚给爸爸打了个电话 他没接', '我刚给爸爸打了个电话他没接'):
            self.assertIn('没接', self.cue(compact))
            self.assertIn('“你打给爸爸”', self.cue(WHO, compact))
        self.assertIn('“你还没吃”', self.cue(REAL, MUM, ASK, '我说吃了其实我还没吃'))
        self.assertNotIn('“你还没吃”', self.cue(REAL, MUM, ASK, '我说吃了其实我还没吃 这句话翻译一下'))
        for bad in ('要是我妈打电话问我吃饭了没。','我妈刚打来电话，让我去学校接妹妹。','如果我说吃了，其实我还没吃。',
                    '我说吃了，晚点我就去吃。','我说吃了。其实她还没吃。','我说吃了，其实我还没吃吗？'):
            self.assertNotIn('“你还没吃”', self.cue(REAL, MUM, ASK, bad))
            self.assertNotIn('“你说吃了”', self.cue(SAID_WHAT, MUM, ASK, bad))
