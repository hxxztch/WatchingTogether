"""Later details belong to this ticket only when the speaker supplies them."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import MOOD, NEWS, WHAT, MY_WHY
from test_ai_news_details import TICKET
from test_ai_news_guess import GUESS, RIGHT, RECALL


KIND = '什么票？'
NUMBER = '几张？'
IDENTIFIED = ('是话剧票。', '原来是话剧票！')
TWO = ('两张。', '两张呀。')
MISSING = ('几张？', '几张你还没说呢。')


class AddingDetails(Exchange):
    def test_two_parts_can_arrive_in_either_order(self):
        for after in ((IDENTIFIED, TWO), (TWO, IDENTIFIED), ('是两张话剧票。',),
                      (MISSING, '一共两张。', KIND, IDENTIFIED), ('两张票。', '话剧票。')):
            h = (NEWS, TICKET, *after)
            self.assertIn('两张', self.cue(NUMBER, *h))
            self.assertIn('你说的是话剧票', self.cue(KIND, *h))
            self.assertIn('是你呀', self.cue('谁买到的？', *h))
            self.cue(WHAT, *h)
            self.assertIn('买到两张话剧票了', self.data().values())
        self.assertIn('还没说', self.cue(KIND, NEWS, TICKET, TWO))
        self.assertIn('没说几张', self.cue(NUMBER, NEWS, TICKET, IDENTIFIED))
        self.assertIn('票', self.cue(IDENTIFIED[0], NEWS, TICKET))
        self.assertNotIn('几张', self.packet[-1]['content'])
        self.short()

    def test_a_question_or_another_speaker_does_not_supply_the_missing_piece(self):
        for line in ('两张？', '是两张吗？', '两张照片。', '话剧票？', '可能是话剧票。', '她说是话剧票。', '我朋友买到两张话剧票。'):
            for q in (NUMBER, KIND):
                cue = self.cue(q, NEWS, TICKET, line)
                self.assertNotIn('你说的是话剧票', cue)
                self.assertNotIn('你说的是两张', cue)
        for h in ((NEWS, TICKET, '换个话题吧。'), (MOOD,), (NEWS, '我没买到票。'), (NEWS, GUESS)):
            self.assertNotIn('你说的是话剧票', self.cue(KIND, *h, IDENTIFIED))
        self.assertNotIn('你说的是话剧票', self.cue(KIND, NEWS, TICKET, IDENTIFIED, gaps=(2,)))
        self.assertNotIn('你说的是两张', self.cue(NUMBER, NEWS, TICKET, TWO, flag=(1, 'web_search')))
        self.assertNotIn('你说的是两张', self.cue(NUMBER, NEWS, '我买到三张票了。', TWO))
        self.assertNotIn('你说的是话剧票', self.cue(KIND, NEWS, '我买到电影票了。', IDENTIFIED))

    def test_only_the_confirmed_fact_is_enriched_never_the_earlier_guess(self):
        h = (NEWS, GUESS, RIGHT, IDENTIFIED, TWO)
        self.assertIn('两张', self.cue(NUMBER, *h))
        self.assertIn('话剧票', self.cue(KIND, *h))
        self.assertIn('我猜你抢到票', self.cue(RECALL, *h))
        self.assertNotIn('两张', str(self.packet))
        self.assertNotIn('话剧', str(self.packet))
        self.cue(WHAT, *h)
        self.assertIn('抢到两张话剧票了', self.data().values())
        self.cue(MY_WHY, MOOD, '因为我抢到票了。', TWO, IDENTIFIED)
        self.assertIn('抢到两张话剧票了', self.data().values())
        self.assertIn('还没说原因', self.cue(MY_WHY, MOOD, TICKET, IDENTIFIED, TWO))

    def test_count_and_kind_do_not_imply_a_companion(self):
        for h in ((NEWS, TICKET, TWO), (NEWS, TICKET, IDENTIFIED, TWO),
                  (NEWS, '我买到两张电影票了。')):
            for q in ('我和谁一起去？', '你知道我跟谁去吗？', '我说过要和谁去吗？'):
                cue = self.cue(q, *h)
                self.assertIn('没说和谁去', cue)
                self.assertNotIn('朋友', cue)
                self.short()
        self.assertNotIn('没说和谁去', self.cue('我和谁一起去？', NEWS))
        self.assertNotIn('没说和谁去', self.cue('我和谁一起去？', NEWS, TICKET, '我和朋友去。'))
        self.assertNotIn('没说和谁去', self.cue('你想和我一起去吗？', NEWS, TICKET))
