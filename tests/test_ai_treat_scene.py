"""Topic boundaries, listeners changing their mind, and the latest spoken choice."""
from test_ai_speaking_turns import Exchange
from test_ai_treat_exchange import BOTH, CHANGE, DRINKS, HERS, LIKED, MINE, THEIRS


class OneTable(Exchange):
    def test_changing_your_mind_is_not_revoking_an_earlier_topic_break(self):
        for line in ('我改主意了，换成热可可。', '我改主意了，我选热可可。', '我改主意了，改选热可可。', '我改主意了，我要热可可。'):
            self.assertIn('他改选了热可可', self.cue(line, *DRINKS))
            self.short()
            self.assertIn('都选了热可可', self.cue(BOTH, *DRINKS, (line, '你改主意啦。')))
            self.assertIn('你一开始选了柠檬茶', self.cue('我之前选了什么？', *DRINKS, (line, '你改主意了呀。')))
            self.short()
            for sep in ('换个话题吧。', '不要提刚才的事。', '星空真好看。', '忘掉刚才的话吧。', '我改主意了。'):
                self.assertNotIn('都选了热可可', self.cue(BOTH, *DRINKS, sep, line))
                self.assertNotIn('他改选了热可可', self.cue(line, *DRINKS, sep))
        for line in ('我改主意了，换成热可可？', '我改主意了，我没选热可可。', '她改主意了，换成热可可。',
                     '换个话题，换成热可可。', '我改主意了，换成咖啡。', '我改主意了，换成热可可吧？'):
            self.assertNotIn('他改选了热可可', self.cue(line, *DRINKS))
            self.assertNotIn('都选了热可可', self.cue(BOTH, *DRINKS, line))
        for opt in (dict(flag=(0, 'local_reference')), dict(flag=(1, 'web_search')), dict(gaps=(1,)),
                    dict(gaps=(2,)), dict(gaps=(3,)), dict(adjacent=False)):
            self.assertNotIn('都选了热可可', self.cue(BOTH, *CHANGE, **opt))
        self.assertNotIn('你选了热可可', self.cue(MINE, *CHANGE, '我们先不说这个了。'))
        self.assertNotIn('都选了热可可', self.cue(BOTH, ('先来演一场戏。', '行。'), *CHANGE))

    def test_unoffered_items_do_not_rewrite_her_earlier_choice(self):
        initial = ('你会选蛋糕还是布丁？', '我选布丁。')
        for answer in ('我最喜欢吃松饼。', '松饼。', '我最喜欢吃松饼，今天也想吃。'):
            h = (initial, ('你平时最喜欢吃什么？', answer))
            self.assertIn('我选布丁', self.cue('可你刚才选了什么？', *h))
            self.assertIn('没有松饼', self.cue('你怎么没选松饼？', *h))
            self.assertIn('没有松饼', self.cue('你为什么不选松饼？', *h, ('可你刚才选了什么？', '我选布丁。')))
            self.assertNotIn('彩叶', self.packet[-1]['content'])
            self.short()
            self.assertIn('这次可以选松饼', self.cue('要是再加上松饼呢？', *h, ('你怎么没选松饼？', '刚才没有呀。')))
            self.short()
            self.assertNotIn('没有松饼', self.cue('你怎么没选松饼？', *h, '换个话题。'))
        self.assertNotIn('没有松饼', self.cue('你怎么没选松饼？', ('松饼和布丁你选哪个？', '我选布丁。')))
        self.assertNotIn('没有松饼', self.cue('你怎么没选松饼？', ('蛋糕和布丁？', '布丁。')))
        self.assertNotIn('没有松饼', self.cue('你怎么没选松饼？', initial, '你喜欢哪部电影？'))

    def test_preference_and_different_selections_have_different_reactions(self):
        self.assertIn('一样', self.cue('我喜欢布丁。', HERS))
        self.assertIn('没说选了哪个', self.cue(MINE, HERS, '我喜欢布丁。'))
        self.assertIn('留给你', self.cue('我喜欢甜甜圈。', HERS))
        self.assertIn('那我就选布丁', self.cue('我选甜甜圈，你呢？', HERS))
        self.assertIn('一个', self.cue('我也选布丁。', HERS))
        self.assertIn('一人一样', self.cue('我选甜甜圈。', HERS))
        self.assertIn('你平时喜欢', self.cue('我平时喜欢吃什么？', *LIKED))
        self.assertIn('你选了', self.cue('我选了什么？', *THEIRS))
        self.assertIn('没说选了哪个', self.cue(MINE, HERS, '我还没选好。'))
        self.assertIn('没说选了哪个', self.cue(MINE, *THEIRS, '我还没决定。'))
        self.assertNotIn('你选了甜甜圈', self.cue(MINE, HERS, '我喜欢甜甜圈，你呢？'))
        self.assertNotIn('那我就选布丁', self.cue('我选甜甜圈？', HERS))

    def test_short_turns_after_the_original_question_has_left_the_window(self):
        bought = (('我买了。', '你买了什么呀？'),)
        self.assertIn('没说买了什么', self.cue('我买了哪样？', *bought))
        self.assertNotIn('没说买了什么', self.cue('我买了哪样？', *bought, gaps=(1,)))
        self.assertNotIn('没说买了什么', self.cue('我买了哪样？', ('我买了。', '你说你买了奶茶。')))
        self.assertNotIn('没说买了什么', self.cue('我买了哪样？', ('你说我买了。', '你买了什么呀？')))
        later = (('你刚才选了什么？', '我选热可可。'), CHANGE[-1], ('谁改主意了？', '你改了呀。'))
        self.assertIn('我没换', self.cue('你也换了吗？', *later))
        for line in ('我改选柠檬茶。', '我换成柠檬茶。', '我记不清了。', '我选热可可和柠檬茶。'):
            self.assertNotIn('我没换', self.cue('你也换了吗？', (later[0][0], line), *later[1:]))
        self.assertNotIn('我没换', self.cue('你也换了吗？', *later, '换个话题。'))
        self.assertNotIn('我没换', self.cue('你也换了吗？', *later, gaps=(1,)))
        self.assertNotIn('我没换', self.cue('你也换了吗？', *later, flag=(1, 'local_reference')))

    def test_quick_reactions_depend_on_what_just_changed(self):
        self.assertIn('一人一样', self.cue('我选甜甜圈。', HERS))
        self.assertIn('今天换', self.cue('我平时喜欢喝咖啡，不过今天选奶茶。', ('奶茶和咖啡，你想喝哪一个？', '我选咖啡。')))
        self.assertNotIn('一人一样', str(self.packet))
        self.assertIn('留给你', self.cue('我喜欢甜甜圈。', HERS))
        self.assertIn('他喜欢甜甜圈', self.cue('我选布丁，可我其实更喜欢甜甜圈。', HERS))
        self.assertIn('都选了布丁', self.cue(BOTH, HERS, '我选布丁，可我其实更喜欢甜甜圈。'))
        self.assertIn('他改选了布丁', self.cue('我改主意了，换成布丁。', *THEIRS))
        self.assertIn('给你', self.cue('我选甜甜圈。', *LIKED))
        self.assertNotIn('今天换', self.cue('我也选布丁。', *LIKED))
        self.assertIn('你选了甜甜圈', self.cue(MINE, HERS, '我选甜甜圈，你呢？'))

    def test_a_guess_can_be_wrong_without_becoming_her_choice(self):
        guess = (HERS, ('你猜我选哪个？', '我猜甜甜圈。'))
        self.assertIn('猜中了', self.cue('我选甜甜圈。', *guess))
        self.assertIn('猜错', self.cue('我选布丁。', *guess))
        self.assertIn('猜的', self.cue('你为什么这样猜？', *guess))
        self.assertNotIn('你刚才选了', str(self.packet))
        self.assertIn('你还没说', self.cue('你猜对了吗？', *guess, '你为什么这样猜？'))
        self.assertIn('我选布丁', self.cue('你呢？', *guess, '你为什么这样猜？'))
        for line in ('我猜你选泡芙。', '我选甜甜圈。', '我猜甜甜圈还是布丁？'):
            self.assertNotIn('猜错', self.cue('我选布丁。', HERS, (guess[1][0], line)))

    def test_each_question_needs_a_real_subject(self):
        self.assertNotIn('喜欢的口感', self.cue('为什么？', *LIKED))
        self.assertNotIn('喜欢的口感', self.cue('为什么？', *THEIRS))
        self.assertNotIn('喜欢的口感', self.cue('为什么？', HERS, '我买了。'))
        self.assertIn('喜欢的口感', self.cue('那你为什么挑它？', HERS))
        self.assertIn('喜欢的口感', self.cue('你为什么这么选？', *THEIRS))
        self.assertIn('喜欢的口感', self.cue('为什么？', *THEIRS, '你呢？'))
        self.assertIn('对方', self.cue('那我为什么选甜甜圈？', *THEIRS))
        self.assertNotIn('你刚才选了布丁', self.cue('为什么？', HERS, '你平时最喜欢吃什么？'))
        self.assertNotIn('对方只说过自己的答案', self.cue('我为什么喜欢布丁？', *THEIRS))

    def test_unspecified_purchase_with_a_followup_question(self):
        for reply in ('你买的是啥？', '你买了啥？', '哎，买了什么呀？', '你买的哪样呢？', '买了哪一个？'):
            with self.subTest(reply=reply):
                self.assertIn('没说买了什么', self.cue('我买了哪样？', ('我买了。', reply)))
                self.short()
        for reply in ('你买的是布丁吗？', '朋友买的是啥？', '你说你买了啥？我说蛋挞。'):
            self.assertNotIn('没说买了什么', self.cue('我买了哪样？', ('我买了。', reply)))

    def test_she_keeps_the_reason_specific_to_the_treat_she_named(self):
        for (line, reply), feature, missing in (
                (HERS, '晃', '脆圈'),
                ((HERS[0], '我选甜甜圈。'), '面包', '勺子'),
                (('蛋挞和泡芙，你选一个。', '我选蛋挞。'), '酥皮', '咖啡'),
                (('奶茶和咖啡，你会选哪个？', '咖啡。'), '回甘', '挞皮'),
                (('你会选柠檬茶还是热可可？', '我想喝热可可。'), '暖', '酸甜')):
            with self.subTest(name=reply):
                cue = self.cue('你为什么选它？', (line, reply))
                self.assertIn('口感', cue)
                self.assertIn(feature, cue)
                self.assertNotIn(missing, cue)
                self.short()
        guessed = (HERS, ('你猜我选哪个？', '我猜甜甜圈。'))
        self.assertIn('只说“蒙对啦', self.cue('我选甜甜圈。', *guessed))
        self.assertNotIn('最爱', str(self.packet[-1]))
        self.assertIn('猜错', self.cue('我选布丁。', *guessed))
        self.assertIn('留给你', self.cue('我喜欢甜甜圈。', HERS))

    def test_a_quiet_purchase_has_no_question_or_assumed_order(self):
        quiet = '以后聊天别总反问我。'
        for q in ('我买了。', '我买了布丁。'):
            cue = self.cue(q, quiet, HERS)
            self.assertIn('陈述句', cue)
            self.assertNotIn('直接问他', cue)
            self.assertNotIn('好吃吗', cue)
            self.assertNotIn('你快尝', cue)
            self.assertIn('别接问题', cue)
            self.short()
        self.assertIn('买了哪样', self.cue('我买了。', HERS))
        self.assertIn('没说买了什么', self.cue('我买了什么？', quiet, HERS, '我买了。'))

    def test_an_empty_new_subject_does_not_claim_a_choice(self):
        for change in ('我们换个话题吧。', '换个话题。', '那我们换个话题吧。'):
            h = (*THEIRS, (change, '那要不要猜猜我接下来想唱哪首歌？'))
            for q in ('我选了哪个？', '那我选了什么？', '我选的是什么？'):
                with self.subTest(q=q, change=change):
                    self.assertIn('刚换了话题', self.cue(q, *h))
                    self.assertNotIn('甜甜圈', str(self.packet))
                    self.assertNotIn('猜猜', str(self.packet))
                    self.short()
        for line in ('你觉得我选得怎么样？', '我刚才说想换个话题。', '换个话题吧，我选布丁。', '我想过了，我选甜甜圈。'):
            self.assertNotIn('刚换了话题', self.cue(MINE, *THEIRS, line))
        self.assertNotIn('刚换了话题', self.cue('我选了哪个？', '换个话题。', HERS, '我选甜甜圈。'))
        self.assertNotIn('刚换了话题', self.cue('你选了哪个？', *THEIRS, '换个话题。'))
        self.assertNotIn('刚换了话题', self.cue('我选了哪个？', *THEIRS, '换个话题。', adjacent=False))
        self.assertNotIn('刚换了话题', self.cue('我选了哪个？', *THEIRS, '换个话题。', gaps=(3,)))
        self.assertNotIn('刚换了话题', self.cue('我选了哪个？', *THEIRS, '换个话题。', flag=(2, 'web_search')))
        self.assertNotIn('刚换了话题', self.cue('我之前选的哪部电影？', *THEIRS, '换个话题。'))

    def test_only_a_new_offer_can_replace_both_candidates(self):
        q = '你刚才选了哪个？'
        for answer in ('我改选咖啡。', '不对。', '等等，我换成甜甜圈。', '我不选了。', '布丁？我开玩笑的。'):
            self.assertNotIn('你自己选了布丁', self.cue(q, HERS, ('为什么？', answer)))
        for answer in ('你选的是甜甜圈。', '原来你改主意了。', '你换成甜甜圈啦。'):
            self.assertIn('你自己选了布丁', self.cue(q, HERS, ('我选甜甜圈。', answer)))
        self.assertIn('你自己选了布丁', self.cue(q, HERS, ('我选甜甜圈。', '你改选甜甜圈了？')))
        self.assertNotIn('你自己选了布丁', self.cue(q, HERS, ('我选甜甜圈。', '我其实选甜甜圈。')))

    def test_same_pick_second_reason_has_a_different_detail(self):
        for option, reply, signal, next_detail in (
                (HERS, '勺子一碰它就晃。', '晃', '焦糖'),
                ((HERS[0], '甜甜圈。'), '外面脆，里头松软。', '松软', '糖霜'),
                (('你会选咖啡还是奶茶？', '咖啡。'), '微苦后面慢慢回甘。', '回甘', '香气'),
                (('蛋挞和泡芙，你选一个。', '我选蛋挞。'), '外面那圈酥皮！', '酥皮', '中间'),
                (('可可和柠檬茶你选哪杯？', '我选柠檬茶。'), '酸甜开胃。', '酸甜', '柠檬皮')):
            with self.subTest(case=option):
                self.assertIn(signal, self.cue('你为什么这么选？', option))
                self.assertIn('八个字', self.cue('你为什么这么选？', option))
                h = (option, ('你为什么这么选？', reply))
                for q in ('换个理由呢？', '还有呢？', '那你还喜欢它哪里？'):
                    cue = self.cue(q, *h)
                    self.assertIn(next_detail, cue)
                    self.assertNotIn(signal, cue)
                    self.short()
                self.assertIn(next_detail, self.cue('为什么？', *h, '你呢？'))
                self.assertNotIn(next_detail, self.cue('还有呢？', option))
                self.assertNotIn(next_detail, self.cue('还有呢？', option, ('为什么？', '我还没想好。')))
                self.assertNotIn(next_detail, self.cue('还有呢？', *h, '聊别的吧。'))
                self.assertNotIn(next_detail, self.cue('还有呢？', *h, '我喜欢布丁。'))
                self.assertNotIn(next_detail, self.cue('还有呢？', *h, flag=(1, 'local_reference')))
        heard = (HERS, ('为什么？', '最底下那点焦糖，我最舍不得一下吃完。'))
        self.assertIn('晃', self.cue('换个理由呢？', *heard))
        self.assertNotIn('焦糖', self.cue('换个理由呢？', *heard))
        self.assertNotIn('焦糖', self.cue('换个理由呢？', HERS, ('为什么？', '我得去接个电话。')))

    def test_a_correction_can_reveal_the_answer_without_marking_a_new_topic(self):
        h = (HERS, ('你猜我会选哪个？', '我猜甜甜圈。'))
        for reply in ('不对，是布丁。', '不对，我选布丁。', '你猜错了，我选布丁。'):
            self.assertIn('猜错', self.cue(reply, *h), reply)
            self.short()
        self.assertNotIn('猜错', self.cue('不对，我选布丁。', HERS))
        self.assertNotIn('猜错', self.cue('不对，我选布丁。', *h, '换个话题吧。'))
        self.assertNotIn('猜错', self.cue('不对，我选布丁。', *h, gaps=(2,)))
        self.assertNotIn('猜错', self.cue('不对，我选布丁。', *h, flag=(1, 'web_search')))
        self.assertNotIn('猜错', self.cue('不对，我选布丁？', *h))
        self.assertNotIn('猜错', self.cue('不对，我选甜甜圈。', *h))

    def test_her_new_reply_cannot_keep_a_stale_or_unsafe_choice(self):
        for answer in ('我改主意啦。', '我换成甜甜圈。', '我刚说错了。', '我改选甜甜圈。', '我不选了。'):
            self.assertNotIn('你自己选了布丁', self.cue('你选了什么？', HERS, ('我选布丁。', answer)))
        self.assertNotIn('我选布丁，你选甜甜圈', self.cue(BOTH, ('来演一段戏吧。', '好。'), *THEIRS))
        self.assertNotIn('我选布丁，你选甜甜圈', self.cue(BOTH, *THEIRS, ('你呢？', '我觉得还是改选吧。')))
        self.assertNotIn('你自己选了布丁', self.cue('你选了什么？', HERS, ('我们玩个游戏。', '好。')))
        self.assertNotIn('只说“你选了甜甜圈', self.cue(MINE, *THEIRS, ('那我刚才说了什么？', '你选甜甜圈。')))
