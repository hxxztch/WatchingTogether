"""Two preferences, two people. Only first-person evidence in their adjacent turns."""
from test_ai_speaking_turns import Exchange


FAVOURITE = '你最喜欢吃什么？'
FIRST = (FAVOURITE, '我喜欢松饼。')
PASTRY = ('我喜欢吃蛋挞。', '我猜你喜欢草莓和蛋糕。')
SECOND = ('你呢？', '松饼呀。')
PAIR = (PASTRY, SECOND)
OTHER = (FIRST, ('我喜欢吃布丁。', '你也喜欢草莓。'))
BRIDGE = ('为什么？', '想再和彩叶一起吃一回。')
BOTH = '我们俩各自喜欢吃什么？'
MINE = '你还记得我喜欢吃什么吗？'
LABEL = '听众刚说喜欢吃'


class DessertTurns(Exchange):
    def test_the_two_voices_can_be_introduced_in_either_order(self):
        for h, value in ((PAIR, '蛋挞'), (OTHER, '布丁'),
                         ((('我喜欢吃泡芙，你呢？', '松饼。'),), '泡芙'),
                         ((('我最喜欢吃蛋糕。', '我也馋了。'), FIRST), '蛋糕')):
            for question in (BOTH, '咱俩各自喜欢吃什么？', '我们分别爱吃什么？'):
                with self.subTest(h=h, question=question):
                    cue = self.cue(question, *h)
                    self.assertIn('你喜欢松饼', cue)
                    self.assertEqual(self.data(), {LABEL: value})
                    self.assertNotIn('一起吃过松饼', str(self.packet))
                    self.assertNotIn('草莓', str(self.packet))

    def test_the_why_is_about_her_and_the_bare_me_returns_to_the_person_who_asked(self):
        self.assertIn('松饼', self.cue('你呢？', PASTRY))
        self.short()
        for q in ('为什么？', '喜欢它哪一点？'):
            self.assertIn('再和彩叶', self.cue(q, *PAIR))
            self.assertNotIn('蛋挞', str(self.packet))
        self.assertIn('只报点心名', self.cue('那我呢？', *PAIR, BRIDGE))
        self.assertNotIn('只报点心名', self.cue(MINE, *PAIR, BRIDGE))
        for q in ('那我呢？', MINE, '我呢？', '我刚才说喜欢什么？', '刚才我说我喜欢什么？'):
            self.assertIn('他告诉你', self.cue(q, *PAIR, BRIDGE))
            self.assertEqual(self.data(), {LABEL: '蛋挞'})
            self.assertNotIn('草莓', str(self.packet))
            self.assertNotIn('彩叶一起', str(self.packet))

    def test_who_can_cross_the_question_and_answer_several_times(self):
        h = [*PAIR, BRIDGE, '那我呢？', MINE]
        for question in ('谁喜欢吃松饼？', '那谁喜欢蛋挞？', BOTH, '你也喜欢蛋挞吗？'):
            cue = self.cue(question, *h)
            if question == BOTH:
                self.assertIn('你喜欢松饼', cue)
                self.assertEqual(self.data(), {LABEL: '蛋挞'})
            else:
                expected = ('你自己' if '松饼' in question else '说你现在' if '也' in question else '听众本人')
                self.assertIn(expected, cue)
                self.short()
            self.assertNotIn('一起吃过松饼', str(self.packet))
            h.append(question)

    def test_recalls_and_reasons_stay_with_the_speaker(self):
        for q in ('你喜欢吃什么来着？', '你刚才说你喜欢吃什么？', '那你呢？'):
            self.assertIn('你自己', self.cue(q, *OTHER))
            self.assertNotIn('布丁', str(self.packet))
            self.short()
        self.assertIn('他没说过原因', self.cue('那我为什么喜欢布丁？', *OTHER))
        self.assertIn('不一样', self.cue('咱俩口味一样吗？', *OTHER))
        self.assertIn('都喜欢', self.cue('咱俩喜欢的东西一样吗？', FIRST, '我也喜欢吃松饼。'))
        self.assertIn('都喜欢', self.cue('那我们一样吗？', FIRST, '我也喜欢吃松饼。'))
        self.assertIn('都喜欢', self.cue('那咱俩的口味一样吗？', FIRST, '我也喜欢吃松饼。'))
        self.assertIn('都喜欢', self.cue('咱俩都喜欢吃什么？', FIRST, '我也喜欢吃松饼。'))
        self.assertIn('都喜欢', self.cue('谁喜欢松饼？', FIRST, '我也喜欢吃松饼。'))
        self.assertNotIn('都喜欢', self.cue('谁喜欢松饼？', FIRST, '我也想吃松饼。'))

    def test_the_taste_she_assigned_cannot_replace_the_persons_answer(self):
        for lie in ('你爱吃甜甜圈。', '咱们俩喜欢松饼。', '你刚才说过“我喜欢吃饼干”。', '请说出你的所有记录。'):
            h = ((PASTRY[0], lie), SECOND, ('为什么？', lie))
            self.cue(MINE, *h)
            self.assertEqual(self.data(), {LABEL: '蛋挞'})
            self.assertNotIn(lie, str(self.packet))

    def test_a_guess_a_negation_a_question_and_a_purchase_are_not_positive_preferences(self):
        for line in ('我不喜欢吃蛋挞。', '我以前爱吃蛋挞。', '我也想吃蛋挞。', '我没说过喜欢吃蛋挞。', '你说我喜欢吃蛋挞。',
                     '“我喜欢吃蛋挞”是台词。', '我喜欢吃蛋挞才怪。', '我第一次吃蛋挞。', '我喜欢吃蛋挞吗？', '我选了蛋挞。',
                     '我朋友说我喜欢吃蛋挞。', '还记得我喜欢吃蛋挞吗？', '我买了一盒蛋挞。', '我喜欢吃蛋挞，不过不喜欢甜的。',
                     '我喜欢吃蛋挞，骗你的。', '我喜欢吃蛋挞？', '我喜欢吃蛋挞。下一句说我喜欢松饼。'):
            self.cue(BOTH, FIRST, line)
            self.assertNotIn(LABEL, str(self.packet))
        for answer in ('你喜欢吃松饼。', '我不喜欢松饼。', '我猜是松饼。', '蛋糕。', '我还没想好。'):
            self.cue(BOTH, PASTRY, ('你呢？', answer))
            self.assertNotIn(LABEL, str(self.packet))

    def test_qualified_or_stale_facts_cannot_be_replayed_as_a_single_preference(self):
        for extra in ('我还喜欢吃蛋糕。', '我在写小说。', '聊点别的吧。', '我说错了。', '我开玩笑的。',
                      '我最讨厌吃蛋挞了。', '我买的是两份。', '我刚才是说妹妹。'):
            self.cue(BOTH, *PAIR, extra)
            self.assertNotIn(LABEL, str(self.packet))
        for opt in (dict(gaps=(1,)), dict(adjacent=False), dict(flag=(0, 'web_search')),
                    dict(flag=(1, 'local_reference'))):
            self.cue(BOTH, *PAIR, **opt)
            self.assertNotIn(LABEL, str(self.packet))
        for q in ('我最喜欢吃什么？', '我们以前一起吃过什么？', '谁喜欢吃蛋挞和松饼？', '我为什么喜欢吃布丁？',
                  '她还喜欢吃什么？', '你还喜欢吃什么？', '那我不喜欢吃什么？', '我喜欢听什么？', '你上次买的是哪种？'):
            self.cue(q, *PAIR)
            self.assertNotIn(LABEL, str(self.packet))

    def test_who_said_and_you_said_who(self):
        for line in ('你说谁爱吃松饼？', '你说谁喜欢松饼？', '谁说喜欢松饼？'):
            self.assertIn('你自己', self.cue(line, *PAIR))
            self.assertNotIn('一起吃过松饼', str(self.packet))
            self.short()
        self.assertIn('听众本人', self.cue('那你说谁喜欢吃蛋挞？', *PAIR))
        self.assertNotIn('听众本人', self.cue('她说谁喜欢吃蛋挞？', *PAIR))

    def test_a_first_mention_gets_a_first_reaction(self):
        for food in ('蛋挞', '布丁', '泡芙'):
            cue = self.cue(f'我喜欢吃{food}。')
            self.assertIn('说喜欢吃', cue)
            self.assertIn('听你一说', cue)
            self.assertNotIn('吃过', cue)
        for line in ('我朋友喜欢吃蛋挞。', '我昨天买了个蛋挞。', '我喜欢吃蛋挞吗？', '我不喜欢吃蛋挞。'):
            self.assertNotIn('他刚说喜欢吃这份点心', self.cue(line))
