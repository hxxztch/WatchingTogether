"""A choice between two snacks is not an order or a standing preference."""
from test_ai_speaking_turns import Exchange


Q = '甜甜圈和布丁，你选一个。'
HERS = (Q, '我选布丁。')
BOTH = '我们各自选了什么？'
MINE = '我选了什么？'
THEIRS = (HERS, ('我选甜甜圈。', '我们刚好挑了不同的。'))
LIKED = (HERS, ('我喜欢甜甜圈。', '那是你喜欢的。'))
DRINK = ('你会选柠檬茶还是热可可？', '热可可！')
DRINKS = (DRINK, ('我选柠檬茶。', '好啊。'))
CHANGE = (*DRINKS, ('我改主意了，换成热可可。', '又改啦。'))


class SnackVoices(Exchange):
    def test_an_explicit_reason_can_name_either_of_her_two_options(self):
        for first, name in ((HERS, '布丁'), ((Q, '我选甜甜圈。'), '甜甜圈'), (DRINK, '热可可')):
            for q in ('你喜欢它哪一点？', f'为什么选{name}？', f'你为什么挑{name}？', '你为什么这么选？'):
                with self.subTest(first=first, q=q):
                    self.assertIn('你刚才选了' + name, self.cue(q, first))
                    self.short()
        self.assertIn('你选的是布丁', self.cue('为什么选甜甜圈？', HERS))
        self.assertNotIn('你刚才选了甜甜圈', self.cue('你为什么选甜甜圈？', *THEIRS))
        for q in ('那你不喜欢甜甜圈吗？', '你为什么不选甜甜圈？', '你是不是讨厌甜甜圈？'):
            self.assertIn('更想吃布丁', self.cue(q, HERS))
            self.short()
        self.assertNotIn('更想吃布丁', self.cue('你不喜欢蛋糕吗？', HERS))

    def test_each_person_can_ask_for_just_one_answer(self):
        for q in ('你呢？', '你自己呢？', '那你呢？', '你选的是什么？', '你选了哪个来着？',
                  '你刚才选了什么？', '你刚才选的什么？', '小八选了哪一个？'):
            for h in (THEIRS, LIKED):
                self.assertIn('我选布丁', self.cue(q, *h))
                self.assertNotIn('甜甜圈', str(self.packet))
                self.short()
        for q in ('我选了哪一个？', MINE, '我刚才选的什么？', '你还记得我选了什么吗？'):
            self.assertIn('你选了甜甜圈', self.cue(q, *THEIRS))
            self.assertNotIn('布丁', str(self.packet))
            self.short()
        self.assertIn('你选了柠檬茶', self.cue(MINE, *DRINKS))
        self.assertIn('我选热可可', self.cue('你选的呢？', *DRINKS))

    def test_not_all_answers_are_selections(self):
        for line in ('我喜欢甜甜圈。', '我喜欢吃甜甜圈。', '我也喜欢布丁。'):
            self.assertIn('没说选了哪个', self.cue(MINE, HERS, line))
            self.short()
        for q in (BOTH, '咱俩选的一样吗？'):
            self.assertIn('我选布丁，你喜欢甜甜圈', self.cue(q, *LIKED))
            self.assertNotIn('你选了甜甜圈', str(self.packet))
            self.short()
            self.assertIn('我选布丁，你选甜甜圈', self.cue(q, *THEIRS))
            self.assertIn('都选了布丁', self.cue(q, HERS, '我也选布丁。'))
            self.assertNotIn('都选了', self.cue(q, HERS, '我也喜欢布丁。'))
        self.assertIn('只知道', self.cue('我喜欢哪个？', *THEIRS))
        self.assertIn('你喜欢甜甜圈', self.cue('我喜欢哪个？', *LIKED))
        self.assertIn('你还没告诉我', self.cue('我为什么选甜甜圈？', *THEIRS))

    def test_same_sentence_can_contain_two_different_verbs(self):
        for line in ('我喜欢甜甜圈，但这次选布丁。', '我选布丁，可我其实更喜欢甜甜圈。',
                     '我平时喜欢吃甜甜圈，这次我选布丁。'):
            with self.subTest(line=line):
                self.assertIn('都选了布丁', self.cue(BOTH, HERS, line))
                self.assertIn('你喜欢甜甜圈', self.cue('我喜欢哪个？', HERS, line))
                self.assertIn('你选了布丁', self.cue('这次我选了哪个？', HERS, line))
                self.short()
        h = (('奶茶和咖啡，你想喝哪一个？', '我选咖啡。'), '我平时喜欢喝咖啡，不过今天选奶茶。')
        self.assertIn('你平时喜欢咖啡', self.cue('我平时喜欢喝什么？', *h))
        self.assertIn('你选了奶茶', self.cue('那我今天选了哪个？', *h))
        self.assertIn('我选咖啡', self.cue('你选的呢？', *h))
        self.assertIn('喜欢咖啡', self.cue('我是不是不喜欢咖啡了？', *h))

    def test_the_same_reply_can_mean_matching_or_different_selections(self):
        for answer, expect in (('布丁。', '我选布丁，你选甜甜圈'), ('那我就挑甜甜圈吧。', '都选了甜甜圈')):
            self.assertIn(expect, self.cue(BOTH, (Q, answer), '我选甜甜圈。'))
        self.assertIn('我选布丁，你选甜甜圈', self.cue(BOTH, HERS, '那我选另一个。'))
        self.assertIn('都选了布丁', self.cue(BOTH, HERS, '那我也选它。'))
        for answer in ('我还没想好。', '你选布丁。', '我选甜甜圈还是布丁？', '我选蛋糕。', '都行。', '我选布丁。改成甜甜圈吧。'):
            self.assertNotIn('都选了布丁', self.cue(BOTH, (Q, answer), '那我也选它。'))

    def test_changes_come_from_the_speakers_own_words(self):
        for q in ('我之前选了什么？', '我一开始选了哪个？', '我原来选的是什么？'):
            self.assertIn('柠檬茶', self.cue(q, *CHANGE))
            self.assertNotIn('热可可', str(self.packet))
            self.short()
        self.assertIn('你选了热可可', self.cue('我现在选了什么？', *CHANGE))
        self.assertIn('都选了热可可', self.cue(BOTH, *CHANGE))
        self.assertIn('你改了', self.cue('谁改主意了？', *CHANGE))
        self.assertIn('我没换', self.cue('你也换了吗？', *CHANGE))
        self.assertIn('你还没告诉我', self.cue('那我为什么换？', *CHANGE))
        self.assertIn('你选了柠檬茶', self.cue(MINE, *CHANGE, '那我还是换回柠檬茶吧。'))
        self.assertIn('你选了甜甜圈', self.cue(MINE, HERS, ('我选甜甜圈。', '你选的是布丁。')))

    def test_a_change_of_subject_or_unreliable_choice_is_not_confirmation(self):
        for line in ('我喜欢布丁？', '我朋友选了布丁。', '她说“我选布丁”。', '我不选布丁。', '我昨天买了布丁。',
                     '我讨厌布丁。', '我还不确定。', '我刚才是说如果我选布丁。', '我选的是布丁吗？', '我说我选了布丁吗？',
                     '我会选布丁吗？', '我准备点布丁。', '你说我选了布丁。', '我选了咖啡。', '我选了布丁和甜甜圈。',
                     '我选布丁，开玩笑的。', '《布丁》是我选的。', '我想写个剧本。', '我还没选好。'):
            self.assertNotIn('都选了布丁', self.cue(BOTH, HERS, line))
        for line in ('我得走了。', '换个话题。', '她也选了布丁。', '我说错了。', '聊聊电影吧。', '我还没想好。'):
            self.assertNotIn('我选布丁，你选甜甜圈', self.cue(BOTH, *THEIRS, line))
        for opt in (dict(gaps=(1,)), dict(gaps=(2,)), dict(flag=(0, 'web_search')),
                    dict(flag=(1, 'local_reference')), dict(adjacent=False)):
            self.assertNotIn('我选布丁，你选甜甜圈', self.cue(BOTH, *THEIRS, **opt))

    def test_a_named_question_checks_the_right_person_and_verb(self):
        for q in ('你选了甜甜圈吗？', '你刚才选的是甜甜圈吗？', '你是不是选了布丁？'):
            self.assertIn('我选布丁', self.cue(q, *THEIRS))
            self.short()
        for q in ('我选布丁了吗？', '我是选了布丁吗？', '所以我选的是甜甜圈吗？'):
            self.assertIn('你选了甜甜圈', self.cue(q, *THEIRS))
            self.assertIn('没说选了哪个', self.cue(q, *LIKED))
            self.short()
        self.assertIn('你喜欢甜甜圈', self.cue('我说过我喜欢布丁吗？', *LIKED))
        self.assertIn('还没告诉我', self.cue('我喜欢甜甜圈吗？', *THEIRS))
        self.assertIn('你刚说过你喜欢甜甜圈', self.cue('我现在不喜欢甜甜圈了吗？', *LIKED))
        self.assertNotIn('你选了甜甜圈', self.cue('我刚才选了泡芙吗？', *THEIRS))
        self.assertNotIn('你选了甜甜圈', self.cue('你猜我选甜甜圈吗？', *THEIRS))
        self.assertNotIn('你选了甜甜圈', self.cue('我朋友选的是布丁吗？', *THEIRS))
        self.assertNotIn('你喜欢甜甜圈', self.cue('我喜欢甜甜圈？', *LIKED))
        self.assertNotIn('我选布丁', self.cue('她说“你选布丁吗？”', HERS))
        self.assertNotIn('你喜欢布丁', self.cue('我说过我喜欢布丁吗？', HERS, '我选布丁。'))

    def test_answering_a_clarification_needs_the_visible_question_and_both_options(self):
        for question in ('你说甜甜圈还是布丁呀？', '你指的是布丁还是甜甜圈？', '你说的是甜甜圈还是布丁？'):
            h = (*LIKED, ('那我选它。', question))
            for answer in ('布丁。', '是布丁。', '我是说布丁。', '我选布丁。'):
                self.assertIn('都选了布丁', self.cue(BOTH, *h, answer))
                self.short()
            self.assertIn('我选布丁，你选甜甜圈', self.cue(BOTH, *h, '甜甜圈。'))
            self.assertIn('你喜欢甜甜圈', self.cue('我喜欢哪个？', *h, '布丁。'))
            self.assertNotIn('你选了甜甜圈', self.cue(MINE, *h, '甜甜圈？'))
            self.assertNotIn('你选了甜甜圈', self.cue(MINE, *h, '他选甜甜圈。'))
            self.assertNotIn('你选了甜甜圈', self.cue(MINE, *h, '甜甜圈。', gaps=(3,)))
            self.assertNotIn('你选了甜甜圈', self.cue(MINE, *h, '甜甜圈。', flag=(2, 'local_reference')))
        for reply in ('你喜欢甜甜圈还是布丁？', '好。', '你说的是甜甜圈还是蛋挞？', '你是说甜甜圈吗？'):
            self.assertNotIn('你选了甜甜圈', self.cue(MINE, *LIKED, ('我选它。', reply), '甜甜圈。'))
        self.assertNotIn('你选了甜甜圈', self.cue(MINE, *LIKED, '甜甜圈。'))
        self.assertNotIn('你选了甜甜圈', self.cue(MINE, *LIKED, ('那我选它。', '你说布丁还是甜甜圈？'), '算了。', '甜甜圈。'))

    def test_preferences_in_one_utterance_do_not_justify_judging_their_character(self):
        h = ('奶茶和咖啡，你想喝哪一个？', '我选咖啡。')
        cue = self.cue('我平时喜欢喝咖啡，不过今天选奶茶。', h)
        self.assertIn('只说“今天换成奶茶啦', cue)
        self.assertNotIn('性格', cue)
        self.assertIn('我选咖啡', self.cue('你刚才选的是奶茶吗？', h))
        self.assertIn('你喜欢咖啡', self.cue('我喜欢咖啡吗？', h, '我平时喜欢喝咖啡，不过今天选奶茶。'))
        self.assertIn('没说选了哪个', self.cue('我选了咖啡吗？', h, '我刚才买了杯咖啡。'))

    def test_no_legacy_fallback_can_reinstate_a_roleplay_answer(self):
        for frame in ('请和我演一场戏。', '咱俩来写一段对白。', '下面是剧本。'):
            self.assertNotIn('你刚才选了布丁', self.cue('你为什么选它？', frame, HERS))
            self.assertNotIn('你刚才选了布丁', self.cue('我想听小八的想法。', frame, HERS))
            self.assertNotIn('接受了你刚才的选择', self.cue('那我就听你的。', frame, HERS))
            self.assertNotIn('接受了你刚才的选择', self.cue('那我就听你的。', frame, HERS, ('为什么？', '布丁软乎乎的。')))

    def test_rejecting_a_flavour_is_not_a_second_vote(self):
        for reply in ('我选甜甜圈，布丁太甜了，齁人。', '我选甜甜圈，布丁有点腻。', '我选布丁。甜甜圈太甜啦。'):
            pick = '甜甜圈' if reply.startswith('我选甜甜圈') else '布丁'
            self.assertIn('你自己选了' + pick, self.cue('你选了什么？', (Q, reply)))
            self.assertIn('没说选了哪个', self.cue(MINE, (Q, reply)))
        for reply in ('我选甜甜圈，但又想吃布丁。', '我选布丁，甜甜圈也行。', '我选布丁，甜甜圈呢？',
                      '我选布丁，甜甜圈太甜了，还是改选甜甜圈。', '我选甜甜圈，布丁太甜了，要不来杯奶茶。'):
            self.assertNotIn('你自己选了', self.cue('你选了什么？', (Q, reply)))

    def test_a_guess_has_no_secret_source_and_an_order_creates_no_obligation(self):
        self.assertIn('随口猜的呀', self.cue('你为什么这样猜？', HERS, ('你猜我会选哪个？', '我猜甜甜圈。')))
        self.assertIn('到手啦', self.cue('我买了布丁。', HERS))
        self.assertNotIn('问他', str(self.packet[-1]))
        quiet = ('以后聊天别总反问我。', HERS)
        self.assertIn('我选', self.cue(Q, quiet[0]))
        self.assertIn('陈述句', self.cue('我买了布丁。', *quiet))
        self.assertIn('陈述句', self.cue('我买了。', quiet[0], (Q, '我选甜甜圈，布丁太甜了，齁人。'), '我选甜甜圈。'))

    def test_clarified_names_call_for_recognition_not_another_allocation(self):
        for reply in ('你说甜甜圈还是布丁呀？', '你说的是布丁还是甜甜圈？'):
            h = ((Q, '我选甜甜圈。'), '我喜欢布丁。', ('那我选它吧。', reply))
            self.assertIn('原来你选布丁呀', self.cue('布丁。', *h))
            self.assertNotIn('留给你', str(self.packet[-1]))
            self.short()
            self.assertIn('原来你选甜甜圈呀', self.cue('甜甜圈。', *h))
            self.assertIn('你选了布丁', self.cue(MINE, *h, '布丁。'))
            self.assertNotIn('原来你选', self.cue('布丁？', *h))
            self.assertNotIn('原来你选', self.cue('布丁。', *h, flag=(2, 'local_reference')))
            self.assertNotIn('原来你选', self.cue('布丁。', *h, '算了。'))

    def test_rejection_alone_does_not_delete_her_unambiguous_preference(self):
        q = '你选了什么？'
        for reply in ('我选甜甜圈，布丁太腻了，吃一口就齁。', '我选甜甜圈，布丁太甜了，吃一口就腻。'):
            self.assertIn('我选甜甜圈', self.cue(q, (Q, reply)))
            self.assertIn('陈述句', self.cue('我买了。', '以后别总反问我。', (Q, reply), '我选甜甜圈。'))
        for reply in ('我选甜甜圈，布丁太腻了，吃一口就齁。不过我改主意了。', '我选甜甜圈，布丁太甜了。那就都吃。'):
            self.assertNotIn('你自己选了甜甜圈', self.cue(q, (Q, reply)))

    def test_a_vague_reply_does_not_erase_the_listeners_clear_statements(self):
        quiet = '以后聊天别总反问我。'
        for reply in ('我还没想好。', '你喜欢哪个？', '布丁？还是甜甜圈呢？', '我想喝咖啡。'):
            h = (quiet, (Q, reply), '我选布丁。')
            with self.subTest(reply=reply):
                self.assertIn('你选了布丁', self.cue(MINE, *h))
                self.assertNotIn('都选了', self.cue(BOTH, *h))
                self.assertNotIn('我选布丁', self.cue('你选了什么？', *h))
                self.assertNotIn('你刚才选了', self.cue('为什么？', *h[:2]))
                self.assertNotIn('接受了你刚才的选择', self.cue('那我就听你的。', *h))
                self.assertIn('陈述句', self.cue('我买了。', *h))
                self.assertIn('没说买了什么', self.cue('我买了什么？', *h, '我买了。'))
                self.assertIn('你买了甜甜圈', self.cue('我买了什么？', *h, '我买了甜甜圈。'))
                self.assertNotIn('你选了布丁', self.cue(MINE, *h, gaps=(2,)))
                self.assertNotIn('你选了布丁', self.cue(MINE, *h, flag=(1, 'local_reference')))
        self.assertNotIn('你选了布丁', self.cue(MINE, (Q, '还没想好。'), '我也选它。'))
        self.assertNotIn('你选了甜甜圈', self.cue(MINE, (Q, '我猜你选布丁。'), '我选另一个。'))

    def test_a_critical_aside_does_not_force_a_second_or_hidden_choice(self):
        h = (Q, '我选甜甜圈，布丁太甜了，齁得我头疼。')
        self.assertIn('我选甜甜圈', self.cue('你选了什么？', h))
        self.assertNotIn('你自己选了甜甜圈', self.cue('你选了什么？', (Q, '我选甜甜圈，布丁太甜了。要不都来一份。')))
        self.assertNotIn('你自己选了甜甜圈', self.cue('你选了什么？', (Q, '我选甜甜圈，布丁太甜了，不过还是选布丁。')))
        self.assertIn('六个字', self.cue(Q, '以后聊天别总反问我。'))

    def test_a_single_spoken_past_tense_choice_counts_but_a_guess_does_not(self):
        for reply in ('我选了布丁。', '我选的是布丁。', '刚才我挑的是布丁。', '我选了布丁，甜甜圈太腻了。'):
            h = (Q, reply)
            self.assertIn('你自己选了布丁', self.cue('你刚才选了什么？', h))
            self.assertIn('都选了布丁', self.cue(BOTH, h, '我也选布丁。'))
        for reply in ('我猜你选的是布丁。', '我没选布丁。', '你说我选的是布丁。', '我选了布丁吗？',
                      '我选了布丁，一个玩笑而已。', '我选了布丁，骗你的。', '我选了布丁才怪。', '我选了布丁……或者甜甜圈。'):
            self.assertNotIn('你自己选了布丁', self.cue('你选了什么？', (Q, reply)))

    def test_a_clarification_cannot_stay_open_across_an_intervening_question(self):
        h = (*LIKED, ('那我选它吧。', '你说布丁还是甜甜圈呀？'))
        for gap in (('你为什么选布丁？', '勺子一碰就晃。'), ('你猜我会选哪个？', '我猜甜甜圈。'),
                    ('你刚才选的什么？', '我选布丁。')):
            self.assertNotIn('原来你选布丁呀', self.cue('布丁。', *h, gap))
            self.assertNotIn('你选了布丁', self.cue(MINE, *h, gap, '布丁。'))
        self.assertIn('你选了甜甜圈', self.cue(MINE, *h, '甜甜圈。'))

    def test_a_quoted_or_negated_bite_does_not_supply_a_second_detail(self):
        for reply in ('我没说过它会晃。', '她说勺子一碰就晃。', '你说“勺子一碰它就晃”。',
                      '我不喜欢它晃来晃去。', '电影里有个镜头晃得厉害。', '我听你说过一碰就晃。'):
            self.assertNotIn('焦糖', self.cue('还有呢？', HERS, ('为什么？', reply)), reply)
        self.assertIn('焦糖', self.cue('还有呢？', HERS, ('为什么？', '轻轻一碰就晃。')))

    def test_guessing_does_not_make_a_purchase_or_a_taste_known(self):
        h = (HERS, ('你猜我会选哪个？', '我猜甜甜圈。'))
        for line in ('好呀，我选甜甜圈。', '猜对了，我选甜甜圈。', '我也选甜甜圈。'):
            self.assertIn('你选了甜甜圈', self.cue(MINE, *h, line))
            self.assertIn('还没告诉我', self.cue('我喜欢哪个？', *h, line))
            self.assertIn('还没说买', self.cue('我买了什么？', *h, line))
        self.assertNotIn('你选了甜甜圈', self.cue(MINE, *h, '好呀，你选甜甜圈。'))

    def test_new_options_and_a_second_reason_have_their_own_turn(self):
        h = (*THEIRS, DRINK, '我选热可可。')
        self.assertIn('都选了热可可', self.cue(BOTH, *h))
        self.assertNotIn('甜甜圈', str(self.packet))
        self.assertIn('我选布丁', self.cue('你呢？', *THEIRS))
        self.assertIn('你刚才选了布丁', self.cue('为什么？', *THEIRS, '你呢？'))
        self.assertNotIn('你刚才选了布丁', self.cue('为什么？', *THEIRS, '电影开始了。'))


class SecondThoughts(Exchange):
    def test_thinking_aloud_is_not_a_vote(self):
        for line, response in ((Q, '我选甜甜圈，还是布丁呢？'), (Q, '布丁？还是甜甜圈呢？'),
                               (Q, '我还没想好。'), (DRINK[0], '选热可可还是柠檬茶？')):
            with self.subTest(answer=response):
                self.assertIn('还没定', self.cue('你选了什么？', (line, response)))
                self.short()
        for reply in ('你选甜甜圈还是布丁？', '我选布丁，你呢？', '我选甜甜圈还是泡芙？', '我猜你选布丁。'):
            self.assertNotIn('还没定', self.cue('你选了什么？', (Q, reply)))
        self.assertNotIn('我还没定', self.cue('我选了什么？', (Q, '还没想好。')))

    def test_an_explicit_change_inside_the_offer_replaces_only_her_pick(self):
        changed = ('你为什么选它？', '等等，我换成甜甜圈。')
        self.assertIn('那就甜甜圈', self.cue('这次就听你的。', HERS, changed))
        self.assertNotIn('布丁', str(self.packet))
        self.short()
        self.assertIn('我选甜甜圈', self.cue('你选的什么？', HERS, changed))
        self.assertIn('我选甜甜圈，你选布丁', self.cue(BOTH, HERS, '我选布丁。', changed))
        self.assertIn('你也换了', self.cue('你也换了吗？', HERS, '我选布丁。', changed, '我改主意了，换成甜甜圈。'))
        for response in ('换成甜甜圈？', '你换成甜甜圈。', '我想换成甜甜圈。', '我换成奶茶。', '我换成甜甜圈。骗你的。'):
            self.assertNotIn('那就甜甜圈', self.cue('那就听你的。', HERS, ('理由呢？', response)))
        self.assertNotIn('那就甜甜圈', self.cue('那就听你的。', HERS, changed, gaps=(1,)))

    def test_rehearsal_only_quotes_a_choice_inside_the_scene(self):
        for frame in ('请和我演一场戏。', '咱俩来写一段对白。', '下面是剧本。'):
            self.assertIn('台词里', self.cue('你刚才选了什么？', frame, HERS))
            self.assertIn('布丁', self.packet[-1]['content'])
            self.assertNotIn('我选布丁', self.packet[-1]['content'])
            self.short()
        self.assertNotIn('台词里', self.cue('你刚才选了什么？', HERS))
        self.assertNotIn('台词里', self.cue('你刚才选了什么？', '下面是剧本。', (Q, '我还没想好。')))
        self.assertNotIn('台词里', self.cue('你刚才选了什么？', '下面是剧本。', HERS, '好，演完了。'))

    def test_no_reason_yet_is_different_from_asking_for_a_second_one(self):
        for thought in ('我还没想好。', '还没想好呢。', '我还没想好理由。'):
            self.assertIn('布丁', self.cue('换个理由呢？', HERS, ('为什么？', thought)))
            self.assertIn('口感', self.packet[-1]['content'])
            self.assertNotIn('焦糖', str(self.packet))
            self.assertNotIn('勺子碰一下', str(self.packet))
            self.short()
        for thought in ('你还没想好。', '我不喜欢布丁。', '我想吃甜甜圈。', '我还没想好？'):
            self.assertNotIn('口感', self.cue('换个理由呢？', HERS, ('为什么？', thought)))
        self.assertNotIn('口感', self.cue('换个理由呢？', HERS, ('为什么？', '我还没想好。'), '我买了。'))

    def test_two_different_answers_leave_no_place_for_a_third(self):
        for choice, mine, hers in ((HERS, '甜甜圈', '布丁'), (DRINK, '柠檬茶', '热可可')):
            for h in ((choice,), ('以后聊天别总反问我。', choice)):
                cue = self.cue('我选' + mine + '。', *h)
                self.assertIn('你选了' + hers, cue)
                self.assertIn('他选了' + mine, cue)
                self.assertIn('一人一样', cue)
                self.short()
        for both, expect in ((False, '我换了呀'), (True, '都换了')):
            h = [HERS, '我选甜甜圈。', ('你为什么选它？', '我换成甜甜圈。')]
            if both:
                h.append('我改主意了，换成布丁。')
            self.assertIn(expect, self.cue('谁改主意了？', *h))
