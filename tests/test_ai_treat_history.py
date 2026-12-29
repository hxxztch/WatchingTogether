"""Guesses, recommendations and purchases must be checked against the actual speaker."""
from test_ai_speaking_turns import Exchange
from test_ai_treat_exchange import BOTH, HERS, LIKED, MINE, THEIRS


ASK = '你猜我会选哪个？'
PICK = '你刚才猜的是什么？'
RESULT = '你猜对了吗？'
GUESSED = (HERS, (ASK, '我猜你会选甜甜圈。'))
ACCEPT = '那我就听你的。'
BUY = '我买了什么？'


class GuessOrChoice(Exchange):
    def test_one_guess_is_distinct_from_both_picks(self):
        self.assertIn('我猜', self.cue(ASK, HERS))
        self.assertIn('甜甜圈', str(self.packet))
        self.assertIn('布丁', str(self.packet))
        self.short()
        for q in (PICK, '你刚才猜了什么？', '你刚才猜我会选哪个？', '你猜的那个是什么？'):
            self.assertIn('猜的是甜甜圈', self.cue(q, *GUESSED))
            self.assertNotIn('布丁', str(self.packet))
            self.short()
        self.assertIn('我选布丁', self.cue('那你呢？', *GUESSED))
        self.assertIn('没说选了哪个', self.cue(MINE, *GUESSED))
        self.assertIn('你还没说', self.cue(RESULT, *GUESSED))
        self.assertIn('你还没说', self.cue(RESULT, *GUESSED, '我喜欢甜甜圈。'))
        self.assertIn('猜对', self.cue(RESULT, *GUESSED, '我选甜甜圈。'))
        self.assertIn('猜错', self.cue(RESULT, *GUESSED, '我选布丁。'))
        self.assertIn('都选了布丁', self.cue(BOTH, *GUESSED, '我选布丁。', (RESULT, '哎呀，猜错了。')))
        self.assertIn('你选了甜甜圈', self.cue(ASK, *THEIRS))
        self.assertNotIn('我猜', self.cue(ASK, *THEIRS))

    def test_the_only_evidence_is_the_guess_itself(self):
        for answer in ('我猜甜甜圈。', '我猜你会选甜甜圈。', '我猜是甜甜圈！', '我猜你选的是甜甜圈。', '甜甜圈吧。'):
            with self.subTest(answer=answer):
                self.assertIn('猜的是甜甜圈', self.cue(PICK, HERS, (ASK, answer)))
        for answer in ('你猜呢？', '我选甜甜圈。', '她猜甜甜圈。', '我猜你不会选甜甜圈。', '我猜你选甜甜圈还是布丁？',
                       '我猜甜甜圈。算了。', '我猜甜甜圈，还是布丁吧。', '“我猜甜甜圈”', '我猜你选泡芙。', '我不知道。'):
            with self.subTest(answer=answer):
                self.assertNotIn('猜的是甜甜圈', self.cue(PICK, HERS, (ASK, answer)))
                self.assertNotIn('我猜对', self.cue(RESULT, HERS, (ASK, answer), '我选甜甜圈。'))
        self.assertNotIn('猜的是甜甜圈', self.cue(PICK, *GUESSED, gaps=(1,)))
        self.assertNotIn('猜的是甜甜圈', self.cue(PICK, *GUESSED, flag=(1, 'local_reference')))
        self.assertNotIn('猜的是甜甜圈', self.cue(PICK, *GUESSED, '行了，换个话题吧。'))
        self.assertNotIn('猜的是甜甜圈', self.cue(PICK, *GUESSED, (ASK, '那我没主意啦。')))

    def test_only_the_person_revealing_the_answer_can_mark_a_guess(self):
        for yes in ('猜对啦。', '你猜对了。', '对呀！', '是的。', '对，我选甜甜圈。'):
            self.assertIn('猜对', self.cue(RESULT, *GUESSED, yes), yes)
            self.assertIn('你选了甜甜圈', self.cue(MINE, *GUESSED, yes), yes)
            self.assertIn('猜的是甜甜圈', self.cue(PICK, *GUESSED, yes), yes)
            self.assertIn('我选布丁，你选甜甜圈', self.cue(BOTH, *GUESSED, yes), yes)
        for no in ('不对。', '不对哦。', '猜错啦。', '你没猜中。'):
            self.assertIn('猜错', self.cue(RESULT, *GUESSED, no), no)
            self.assertIn('没说选了哪个', self.cue(MINE, *GUESSED, no), no)
            self.assertNotIn('布丁', str(self.packet))
        for reveal in ('不对，是布丁。', '你猜错了，我选布丁。', '不对，我选布丁。', '我选的是布丁。'):
            self.assertIn('都选了布丁', self.cue(BOTH, *GUESSED, reveal), reveal)
            self.assertIn('猜错', self.cue(RESULT, *GUESSED, reveal), reveal)
        for cautious in ('你猜对了吗？', '你猜对了？', '我猜对了。', '她说你猜对了。', '你说过“我猜对了”。',
                         '猜对了，我选布丁。', '猜错了，我选甜甜圈。', '你真的猜对了吗？', '我说的是“对”。'):
            self.assertNotIn('你选了甜甜圈', self.cue(MINE, *GUESSED, cautious))
            self.assertNotIn('都选了布丁', self.cue(BOTH, *GUESSED, cautious))
        self.assertNotIn('你选了甜甜圈', self.cue(MINE, *GUESSED, '我喜欢甜甜圈。', '对呀。'))
        self.assertNotIn('你选了布丁', self.cue(MINE, HERS, '对呀。'))

    def test_a_later_switch_cannot_rewrite_the_first_guess(self):
        first = (*GUESSED, '我选布丁。')
        changed = (*first, '我改主意了，换成甜甜圈。')
        self.assertIn('猜错', self.cue(RESULT, *changed))
        self.assertIn('猜错', self.cue('你当时猜对了吗？', *changed))
        self.assertIn('你选了甜甜圈', self.cue(MINE, *changed))
        self.assertIn('你一开始选了布丁', self.cue('我一开始选了哪个？', *changed))
        self.assertIn('你改了', self.cue('谁改主意了？', *changed, '我换回布丁。'))
        self.assertIn('你选了布丁', self.cue(MINE, *changed, '我换回布丁。'))
        self.assertIn('猜错', self.cue(RESULT, *changed, '我换回布丁。'))
        good = (*GUESSED, '猜对啦。', '我改主意了，换成布丁。')
        self.assertIn('猜对', self.cue(RESULT, *good))
        self.assertIn('都选了布丁', self.cue(BOTH, *good))

    def test_ambiguous_it_cannot_turn_a_guess_or_a_purchase_into_a_pick(self):
        for h in (GUESSED, LIKED, (HERS, '我买了甜甜圈。')):
            for line in ('我也选它。', '我选另一个。', '我选那个。'):
                self.assertIn('问清', self.cue(line, *h), (line, h))
                self.assertNotIn('你选了布丁', self.cue(MINE, *h, line))
                self.assertNotIn('你选了甜甜圈', self.cue(MINE, *h, line))
        self.assertIn('你选了布丁', self.cue(MINE, HERS, '我也选它。'))
        self.assertIn('你选了甜甜圈', self.cue(MINE, HERS, '那我选另一个。'))
        self.assertIn('你选了甜甜圈', self.cue(MINE, HERS, '我喜欢布丁，但这次选另一个。'))
        self.assertIn('你选了布丁', self.cue(MINE, HERS, '我喜欢甜甜圈，但这次选另一个。'))
        self.assertIn('你选了甜甜圈', self.cue(MINE, HERS, '我喜欢甜甜圈，但这次选它。'))
        self.assertIn('我还分不清', self.cue('我选另一个。', '以后聊天别总反问我。', *GUESSED))
        self.assertNotIn('问清', str(self.packet[-1]))

    def test_guess_and_reveal_require_compatible_actors(self):
        for q in ('你为什么这样猜？', '那你为什么这么猜？', '为什么这样猜？'):
            self.assertIn('随口猜的', self.cue(q, *GUESSED))
        self.assertIn('我选布丁', self.cue('你自己呢？', *GUESSED, '你刚才猜的是甜甜圈吗？'))
        self.assertIn('猜的是甜甜圈', self.cue('你刚才猜的是布丁吗？', *GUESSED))
        self.assertIn('你还没说', self.cue('你猜对了吗？', *GUESSED, '你刚才猜的是甜甜圈吗？'))
        self.assertIn('猜错', self.cue(RESULT, *GUESSED, '我选布丁。', '你刚才猜的是甜甜圈吗？'))
        self.assertNotIn('猜的是', self.cue('你猜的是咖啡吗？', *GUESSED))
        self.assertNotIn('猜的是', self.cue(PICK, *GUESSED, '不聊这个。'))

    def test_agreeing_does_not_name_an_actual_purchase(self):
        for path in ((HERS,), LIKED, THEIRS):
            self.assertIn('他接受了你刚才的选择', self.cue(ACCEPT, *path))
            self.assertIn('没说买', self.cue(BUY, *path))
            self.assertIn('没说买', self.cue(BUY, *path, ACCEPT))
            self.assertIn('还没说', self.cue('我说我买了吗？', *path, ACCEPT))
            self.assertIn('没说买了什么', self.cue('我买了哪样？', *path, ACCEPT, '我买了。'))
            self.assertIn('没说买了什么', self.cue('是布丁吗？', *path, ACCEPT, '我买了。'))
            self.assertIn('你说买了', self.cue('我说我买了吗？', *path, ACCEPT, '我买了。'))
            self.short()
        self.assertNotIn('他接受了你刚才的选择', self.cue('那就听你的？', HERS))
        self.assertIn('你选了布丁', self.cue(MINE, *THEIRS, ACCEPT))
        self.assertIn('你说还没买', self.cue(BUY, *THEIRS, '我还没买。'))

    def test_named_purchase_neither_overwrites_nor_requires_a_choice(self):
        same = (*THEIRS, '我刚买了个甜甜圈。')
        different = (*THEIRS, '刚才我买了份布丁。')
        self.assertIn('你买了布丁', self.cue(BUY, HERS, '我买了布丁。'))
        self.assertIn('没说选了哪个', self.cue(MINE, HERS, '我买了布丁。'))
        for q in ('我最后买了哪个？', BUY, '我刚买了什么？', '我买的哪一个？'):
            self.assertIn('你买了甜甜圈', self.cue(q, *same))
            self.assertIn('你买了布丁', self.cue(q, *different))
            self.assertNotIn('甜甜圈', str(self.packet))
            self.short()
        self.assertIn('都选了布丁', self.cue(BOTH, HERS, '我选布丁。', '我买了甜甜圈。'))
        self.assertIn('你选了甜甜圈', self.cue(MINE, *different))
        self.assertIn('都是甜甜圈', self.cue('我选的和买的一样吗？', *same))
        self.assertIn('选了甜甜圈，买了布丁', self.cue('我选的和买的一样吗？', *different))
        self.assertIn('还没说', self.cue('我选的和买的一样吗？', *THEIRS))
        self.assertIn('你买了咖啡', self.cue(BUY, ('奶茶和咖啡，你想喝哪一个？', '咖啡。'), '刚才我买了杯咖啡。'))

    def test_purchases_cannot_be_inferred_from_other_verbs(self):
        for line in ('我买了布丁吗？', '别说我买了布丁。', '我没买布丁。', '我想买布丁。', '我准备买布丁。',
                     '我哥哥买了布丁。', '说得像我买了布丁。', '昨天我买了布丁。', '我说过我买了布丁吗？',
                     '听你的我就得买布丁吗？', '我点了布丁。', '我买了布丁和甜甜圈。', '我买了布丁，骗你的。'):
            self.assertNotIn('只说“你买了布丁', self.cue(BUY, HERS, line))
        for path in (THEIRS, GUESSED):
            for interlude in ('不聊了。', '我们换个话题吧。', '我改主意了。', '我改主意了，换成看电影。', '我明天想喝茶。'):
                self.assertNotIn('我选布丁', self.cue('你选了什么？', *path, interlude))
