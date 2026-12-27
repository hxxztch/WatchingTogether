"""A playful guess about a meeting stays distinct from who actually arrived first."""
from test_ai_speaking_turns import Exchange


GATE = ('我去学校接妹妹。', '你猜谁会先认出谁？')
TRAIN = ('我在车站等我姐。', '要不要赌赌谁先看见谁？')
SO = '那你赌谁？'
RIGHT = '你刚刚猜对了吗？'
PICK = '你押了谁来着？'
WHY = '凭什么押我呀？'
MINE = (SO, '我押你！')
YOURS = (SO, '我押你妹妹。')
HER = '她先认出我了。'
ME = '我先看到她了。'


class AVisibleGuess(Exchange):
    def test_she_plays_when_invited_without_assuming_a_result(self):
        for place in (GATE, TRAIN):
            for invite in (SO, '你猜呢？', '那你押谁？', '你觉得谁会先认出谁？', '你赌哪一个？'):
                with self.subTest(start=place[0], invite=invite):
                    cue = self.cue(invite, place)
                    self.assertIn('我押', cue)
                    self.assertNotIn('猜对', cue)
                    self.short()
        self.assertIn('猜', self.cue(WHY, GATE, MINE))
        self.assertIn('猜', self.cue('你怎么知道的？', TRAIN, MINE))
        self.assertNotIn('我押', self.cue('你猜呢？', (GATE[0], '路上累不累？')))
        self.assertNotIn('我押', self.cue(SO, ('我刚在校门口接到妹妹。', '你俩怎么打招呼的？'), HER))
        self.assertNotIn('我押', self.cue(SO, '我在写剧本。', GATE))
        self.assertNotIn('我押', self.cue('你猜你会不会输？', GATE))

    def test_compare_the_announced_pick_with_the_listeners_own_account(self):
        for answer, actual, result in (
                ('我押你！', HER, '我猜错了'), ('我猜你先认出妹妹。', HER, '我猜错了'),
                ('我押妹妹。', HER, '我猜对了'), ('我押你妹妹！', '我先认出她了。', '我猜错了'),
                ('我押你。', '结果是我先认出了她。', '我猜对了'), ('我猜她先认出你。', HER, '我猜对了')):
            for preview in (False, True):
                with self.subTest(answer=answer, actual=actual, preview=preview):
                    cue = self.cue(RIGHT, GATE, (SO, answer), actual, preview=preview)
                    self.assertIn('“' + result + '”', cue)
                    self.short()
        self.assertIn('“我押的是你”', self.cue(PICK, TRAIN, MINE, WHY, '结果是她先看到我的。', RIGHT))
        self.assertIn('“我押的是你妹妹”', self.cue(PICK, GATE, YOURS, HER, '她认出谁了？'))
        self.assertIn('“妹妹先认出你”', self.cue('谁先认出谁？', GATE, MINE, WHY, HER, RIGHT))
        self.assertIn('“你先看到姐姐”', self.cue('谁先看到谁？', TRAIN, MINE, '你怎么知道的？', ME, PICK))
        self.assertIn('“学校”', self.cue('我去哪里来着？', GATE, MINE, '我也这么觉得。', HER, RIGHT))

    def test_questions_agreement_and_an_early_guess_are_not_results(self):
        for history in ((GATE, MINE), (GATE, MINE, '我也这么觉得。'), (GATE, MINE, '她一下子就认出我了。'),
                        (GATE, MINE, '你猜错啦。', '我还没告诉你答案呢。')):
            with self.subTest(history=history):
                self.assertIn('还不知道', self.cue(RIGHT, *history))
                self.assertIn('还不知道', self.cue('谁先认出谁？', *history))
        self.assertIn('还不知道', self.cue(RIGHT, GATE, MINE, '她先看到我了。'))
        self.assertIn('还不知道', self.cue(RIGHT, TRAIN, MINE, HER))
        self.assertIn('“平手”', self.cue('谁赢了？', GATE, MINE, '其实我俩同时认出了对方。'))
        self.assertIn('“平手”', self.cue(RIGHT, TRAIN, MINE, '我们同时看见了对方。'))
        self.assertIn('同时', self.cue('谁先认出谁？', GATE, MINE, '我俩同时认出了对方。'))
        self.assertIn('还不知道', self.cue(RIGHT, GATE, MINE, '我俩同时挥了手。'))

    def test_a_leading_question_does_not_change_her_visible_pick(self):
        self.assertIn('我押的是你妹妹', self.cue(WHY, GATE, YOURS))
        self.assertIn('我押的是你', self.cue('为什么押她？', GATE, MINE))
        self.assertIn('猜', self.cue('为什么押她？', GATE, YOURS))
        self.assertIn('“我猜对了”', self.cue(RIGHT, GATE, YOURS, WHY, HER))
        self.assertIn('我没说清楚', self.cue(WHY, GATE, (SO, '我不知道。')))
        self.assertIn('想到一块', self.cue('我也这么觉得。', GATE, MINE))
        self.assertIn('你揭晓', self.cue('你猜错啦。', GATE, MINE))
        self.assertIn('“你说的是在等姐姐”', self.cue('我去接谁来着？', TRAIN, MINE, WHY, ME, RIGHT))
        self.assertNotIn('我押的是你', self.cue('为什么押他？', GATE, MINE))
        self.assertNotIn('我押的是你', self.cue('为什么押她？', GATE, MINE, gaps=(1,)))

    def test_let_her_react_to_winning_only_when_both_sides_are_clear(self):
        for start, bet, outcome, cue in (
                (GATE, YOURS, HER, '押对了'), (GATE, MINE, HER, '猜错了'),
                (TRAIN, MINE, ME, '押对了'), (TRAIN, (SO, '我押你姐姐。'), ME, '猜错了')):
            self.assertIn(cue, self.cue(outcome, start, bet))
            self.assertIn('刚见面时', self.data())
        for bad in ((GATE, MINE, ME), (GATE, (SO, '我不知道。'), HER), (TRAIN, MINE, '她看到我了。')):
            self.assertNotRegex(self.cue(bad[2], *bad[:2]), '押对了|猜错了')
        self.assertNotRegex(self.cue(HER, GATE, MINE, gaps=(1,)), '押对了|猜错了')

    def test_winning_is_a_lucky_guess_not_a_first_person_sighting(self):
        station = ('我去地铁口等朋友。', TRAIN[1])
        for scene in ((station, MINE, '你怎么知道的？', '你猜错啦。', '我还没告诉你答案呢。', '结果是我先看到他。'),
                      (TRAIN, MINE, ME), (GATE, YOURS, HER)):
            cue = self.cue(scene[-1], *scene[:-1])
            self.assertIn('我猜中', cue)
            self.assertNotIn('眼光', cue)
            self.assertIn('刚见面时', self.data())
        self.assertIn('给你俩满分', self.cue('我俩同时挥了手。', GATE, HER))

    def test_guess_a_greeting_only_after_the_listener_asks(self):
        q = '你猜我们说了什么？'
        h = (GATE, '她还没出来。', '她出来了。', HER, '我接到她了吗？', '接到了。')
        self.assertIn('打招呼', self.cue(q, *h))
        self.assertIn('我猜', self.cue(q, *h))
        self.short()
        self.assertIn('“你去接妹妹”', self.cue('谁接谁？', *h, q))
        for a in ((GATE,), (GATE, '我还没出门。'), (GATE, '隔天了。'), (GATE, '没见到。')):
            self.assertNotIn('打招呼', self.cue(q, *a))
        self.assertNotIn('打招呼', self.cue(q, *h, adjacent=False))
        self.assertNotIn('打招呼', self.cue('我先听你猜一个别的。', *h))

    def test_noticing_recognising_and_waving_can_have_different_winners(self):
        for order in ((ME, HER), (HER, ME)):
            with self.subTest(order=order):
                gate = (GATE, MINE) + order + ('我俩同时挥手了。',)
                self.assertIn('“妹妹先认出你”', self.cue('谁先认出谁？', *gate))
                self.assertIn('“你先看到妹妹”', self.cue('谁先看到谁？', *gate))
                self.assertIn('“你俩同时挥的手”', self.cue('谁先挥手？', *gate))
                self.assertIn('“我猜错了”', self.cue(RIGHT, *gate))
        self.assertIn('“我猜对了”', self.cue(RIGHT, TRAIN, MINE, ME, HER))
        self.assertIn('“你先看到姐姐”', self.cue('谁先看到谁？', TRAIN, ME, '她也看见我了。'))
        self.assertIn('“姐姐看见你”', self.cue('她看见谁了？', TRAIN, ME, '她也看见我了。'))
        self.assertIn('“你看到姐姐”', self.cue('我看到谁了？', TRAIN, ME, '她也看见我了。'))
        self.assertIn('“妹妹先认出你”', self.cue('谁先认出谁？', GATE, '我先认出她了。', '不对，是她先认出我。'))
        self.assertIn('还不知道谁先', self.cue('谁先认出谁？', GATE, HER, '其实我也不知道谁先认出谁。'))
        self.assertNotIn('妹妹先', self.cue('谁先认出谁？', GATE, HER, '他也看见我了。'))

    def test_which_friends_guess_belongs_to_whom(self):
        start = ('我在高铁站等朋友。', '要不要赌赌谁先看见谁？')
        bet = ('那你押谁？', '我押你朋友。')
        self.assertIn('“我押的是你朋友”', self.cue(PICK, start, bet, '我先看到她了。'))
        self.assertIn('我押的是你朋友', self.cue(WHY, start, bet))
        self.assertIn('“我押的是你”', self.cue(PICK, start, MINE, '她先看到我了。'))
        self.assertIn('“我猜错了”', self.cue(RIGHT, start, bet, '我先看到她了。'))

    def test_do_not_grade_an_ambiguous_guess_or_one_from_another_game(self):
        for response in ('你觉得谁先？', '我押你和妹妹。', '我猜是姐姐。', '我押你，或者她。', '你说“我押妹妹”。',
                         '我没说我押妹妹。', '我押你哥哥。', '我押他。', '我猜你先看到她。', '我赌妹妹先看见你。'):
            cue = self.cue(RIGHT, GATE, (SO, response), HER)
            self.assertNotRegex(cue, '我猜对了|我猜错了')
            self.assertNotIn(response, cue)
        for opt in ({'adjacent': False}, {'gaps': (1,)}, {'gaps': (2,)}, {'flag': (1, 'local_reference')},
                    {'flag': (1, 'web_search')}):
            self.assertNotIn('我猜对了', self.cue(RIGHT, GATE, YOURS, HER, **opt))
        for line in ('我哥先认出我了。', '我先认出她了吗？', '如果她先认出了我。', '我猜你猜对了。',
                     '她说“我先认出你”。', '换个话题。', TRAIN[0]):
            self.assertNotRegex(self.cue(RIGHT, GATE, MINE, line, HER), '我猜对了|我猜错了')
        self.assertNotIn('我猜对了', self.cue(RIGHT, GATE, ('你吃了吗？','我押妹妹。'), HER))
        self.assertNotRegex(self.cue(RIGHT, (GATE[0], '我押妹妹。'), HER), '我猜对了|我猜错了')
        self.assertNotIn('你猜对了', self.cue('我猜对了吗？', GATE, YOURS, HER))
