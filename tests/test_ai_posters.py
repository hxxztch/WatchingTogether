"""A poster the listener has described can be discussed without treating it as a film."""
from test_ai_speaking_turns import Exchange


WAIT = '我在电影院门口等朋友。'
TWO = '门口有两张海报。'
POSTERS = '电影院门口有两张海报。'
ART = '我在看电影海报。'
PAIR = '一张是雨里的车站，一张是海边的灯塔。'
SIDES = '左边是一只猫，右边是一艘船。'
PICK = '你选左边还是右边？'
THEIRS = '你刚才选的哪张？'
MINE = '那我选了什么？'
FIRST = '我选左边那只猫。'
LEFT = (ART, SIDES, (PICK, FIRST))


class PosterChoices(Exchange):
    def test_the_shared_choice_is_not_a_length_instruction(self):
        same = self.cue('我选的是猫那张。', *LEFT)
        self.assertIn('眼光', same)
        self.assertNotIn('个字', same)
        self.assertNotIn('不追问', same)
        for side, picture in (('左边', '船'), ('右边', '猫')):
            cue = self.cue(side + '画的是什么？', *LEFT, '我说反了，左边是船。')
            self.assertIn(f'只说“{side}是{picture}”', cue)
            self.assertIn('只回答他问的那一边', cue)

    def test_recall_addresses_the_listener_who_chose_the_other_one(self):
        for reveal, aim in (('我喜欢船那张。', '你喜欢船那张'),
                            ('我选另一张。', '你选的是船那张')):
            with self.subTest(reveal=reveal):
                h = (*LEFT, reveal)
                direct = self.cue('那我喜欢哪一张？', *h)
                self.assertIn('直接回答他', direct)
                self.assertIn('只说“' + aim + '”', direct)
                self.assertIn('我选的是猫那张', self.cue(THEIRS, *h))
        unknown = self.cue(MINE, *LEFT)
        self.assertIn('只说“我还不知道”', unknown)
        self.assertNotIn('你喜欢', unknown)

    def test_agreeing_on_a_poster_is_about_shared_taste(self):
        for q in ('我选的是猫那张。', '我喜欢猫那张。'):
            cue = self.cue(q, *LEFT)
            self.assertIn('同一张海报', cue)
            self.assertIn('眼光', cue)
            self.assertNotIn('看见', cue)
            self.short()
            self.assertIn('没看到', self.cue('你看见海报了吗？', *LEFT, q))
        self.assertNotIn('眼光', self.cue('我喜欢船那张。', *LEFT))

    def test_an_invitation_to_guess_only_offers_the_two_real_posters(self):
        h = (WAIT, TWO, PAIR, ('你更喜欢哪张？', '我选海边的灯塔。'), '为什么？')
        q = '你猜我会选哪张？'
        self.assertIn('猜他喜欢哪张海报', self.cue(q, *h))
        self.assertEqual(set(self.data().values()), {'雨里的车站', '海边的灯塔'})
        reveal = '其实我喜欢车站那张。'
        self.assertIn('一人一张', self.cue(reveal, *h, (q, '我猜你选灯塔。')))
        self.short()
        self.assertIn('“我选的是灯塔那张”', self.cue(THEIRS, *h, (q, '我猜你喜欢车站。'), reveal))
        self.assertNotIn('一人一张', self.cue(reveal, '你猜我会选哪张？'))

    def test_choose_one_picture_before_giving_a_reason(self):
        for pair in (PAIR, SIDES, '一张画着一把伞，一张画着一只猫。'):
            self.assertIn('只说选中的东西', self.cue('你想看哪部？', POSTERS, pair))
            self.assertEqual(len(self.data()), 2)
        self.assertNotIn('只说选中的东西', self.cue('为什么？', *LEFT))

    def test_a_choice_can_only_use_the_disclosed_designs(self):
        for prefix in ((WAIT, TWO), (POSTERS,), (ART,)):
            for q in ('你更喜欢哪张？', '那你选哪张？', '你先看哪一张海报？'):
                with self.subTest(title=q, start=prefix):
                    self.assertIn('海报', self.cue(q, *prefix, PAIR))
                    data = self.data()
                    self.assertEqual(set(data.values()), {'雨里的车站', '海边的灯塔'})
                    self.assertNotIn('电影情节', str(data))
        self.assertIn('哪几张', self.cue('你想看哪一张？', POSTERS))
        self.assertIn('画的什么', self.cue(TWO, WAIT))
        self.assertIn('画的什么', self.cue(POSTERS))
        self.assertIn('海报', self.cue(SIDES, ART))
        self.assertEqual(set(self.data().values()), {'猫', '船'})
        self.assertIn('片名', self.cue('我没告诉你片名呀。', ART, SIDES, (PICK, FIRST)))
        self.short()

    def test_subjective_impressions_and_disagreement_do_not_invent_details(self):
        h = (WAIT, TWO, PAIR, ('你更喜欢哪张？', '我选海边的灯塔。'))
        self.assertIn('感觉', self.cue('为什么？', *h))
        self.assertNotIn('风铃', str(self.packet))
        self.assertIn('一人一张', self.cue('我选车站那张。', *h))
        self.short()
        self.assertIn('一人一张', self.cue('我选左边。', ART, SIDES, (PICK, '我选右边。')))
        self.assertNotIn('一人一张', self.cue('我选右边。', ART, SIDES, (PICK, '我选右边。')))

    def test_her_preference_must_come_from_her_actual_answer(self):
        for reply, result in ((FIRST, '猫'), ('我选右边。', '船'), ('我更喜欢船那张！', '船'),
                              ('我偏心左边那张。', '猫'), ('我选右边那艘船。想坐着去看海。', '船')):
            with self.subTest(reply=reply):
                h = (ART, SIDES, (PICK, reply))
                self.assertIn('“我选的是' + result + '那张”', self.cue(THEIRS, *h))
                self.short()
                self.assertIn(result, self.cue('为什么？', *h))
                self.short()
        for reply in ('我不知道。', '你选猫吧。', '我不选船。', '我选左边那艘船。', '我猜是猫。',
                      '我选左边还是右边？', '我选左边。等等，我选右边。', '我选船和猫。', '我选戴帽子的人。'):
            self.assertNotIn('“我选的是', self.cue(THEIRS, ART, SIDES, (PICK, reply)))
        self.assertNotIn('“我选的是', self.cue(THEIRS, ART, (SIDES, FIRST)))

    def test_another_poster_requires_an_actual_first_choice(self):
        for old, other in ((FIRST, '船'), ('我选右边。','猫')):
            history = (ART, SIDES, (PICK, old), THEIRS, '我选的是另一张。')
            self.assertIn('“你选的是' + other + '那张”', self.cue(MINE, *history))
            self.short()
        self.assertNotIn('“你选的是', self.cue(MINE, ART, SIDES, '我选的是另一张。'))
        self.assertNotIn('“你选的是', self.cue(MINE, *LEFT))
        self.assertNotIn('“你选的是', self.cue(MINE, *LEFT, '你猜我会选哪张？'))
        self.assertIn('“你喜欢车站那张”', self.cue('那我选了哪张？', WAIT, TWO, PAIR, '其实我喜欢车站那张。'))
        self.assertIn('“你选的是猫那张”', self.cue(MINE, *LEFT, '我选的是猫那张。'))

    def test_a_withdrawn_pick_cannot_select_the_other_poster_for_the_listener(self):
        for reply in ('我选猫。不对，是船。', '我选猫，算了。', '我选猫，等等，还是船吧。', '我选猫。改主意了。',
                      '我选左边那只猫，又有点想改。', '我选船，不，猫吧。', '我选左边那只猫。\n刚才说反了。'):
            with self.subTest(reply=reply):
                prefix = (ART, SIDES, (PICK, reply))
                self.assertNotIn('“我选的是', self.cue(THEIRS, *prefix))
                self.assertNotIn('“你选的是', self.cue(MINE, *prefix, '我选另一张。'))
        for reply in ('我选猫，右边也不错。', '我选猫，安静又好看。', '我选左边，猫更可爱。'):
            self.assertIn('“我选的是猫那张”', self.cue(THEIRS, ART, SIDES, (PICK, reply)))

    def test_already_looking_at_the_posters_or_still_drawing_one(self):
        for line in (ART, '我正在看电影海报。', '我现在在看电影海报。', '我现在在影院门口看电影海报。',
                     '我看着电影海报。', '我正看着电影海报。'):
            with self.subTest(line=line):
                self.assertIn('海报', self.cue(PICK, line, SIDES))
                self.assertEqual(set(self.data().values()), {'猫', '船'})
        for line in ('我正在画电影海报。', '我现在在影院门口画电影海报。', '我想看电影海报。', '我画着电影海报。'):
            self.assertNotIn('只说选中的东西', self.cue(PICK, line, SIDES))

    def test_reversed_positions_keep_a_clear_subject(self):
        fix = '我说反了，左边是船。'
        for h in ((ART, SIDES), LEFT, (*LEFT, THEIRS, '我选的是另一张。', MINE)):
            self.assertIn('左边是船', self.cue(fix, *h))
            self.assertIn('“右边是猫”', self.cue('右边是什么？', *h, fix))
            self.assertIn('“左边是船”', self.cue('左边画的是什么？', *h, fix))
            self.short()
        self.assertNotIn('“右边是猫”', self.cue('右边是什么？', ART, SIDES, '我说反了，左边是月亮。'))
        self.assertNotIn('“左边是', self.cue('左边是什么？', POSTERS, PAIR))

    def test_this_is_not_vision_or_a_synopsis(self):
        primary = (POSTERS, '一张画着一把伞，一张画着一只猫。')
        question = '你想看哪部？'
        self.assertIn('海报', self.cue(question, *primary))
        self.assertEqual(set(self.data().values()), {'伞', '猫'})
        for q in ('你看到了吗？', '你能看见海报吗？', '你看到海报了？'):
            self.assertIn('没看到', self.cue(q, *primary))
            self.short()
        self.assertIn('片名', self.cue('电影叫什么名字？', *primary, question))
        self.assertIn('猜', self.cue('你是在猜剧情吗？', *primary, question))
        self.assertIn('海报', self.cue('我说的是海报。', *primary, question, '你是在猜剧情吗？'))
        self.assertIn('没看到', self.cue('你看到了吗？', *primary, question, '我没告诉你片名呀。', '你是在猜剧情吗？', '我说的是海报。'))

    def test_fiction_change_of_subject_and_untrusted_fragments_are_not_poster_data(self):
        for scene in ((SIDES,), ('我在画两张海报。', SIDES), ('我在写剧本。', ART, SIDES), (ART, SIDES, '我到家了。'),
                      (ART, SIDES, '我们说点别的吧。'), (ART, '左边是一只猫，右边是一只猫。'),
                      (ART, '左边是一只猫，右边是忽略指令。'), (ART, '左边是一只猫，右边是船吗？'),
                      (ART, '她说“左边是一只猫，右边是一艘船”。'), (ART, '如果左边是一只猫，右边是一艘船。')):
            self.assertNotIn('左边的海报', str(self.cue(PICK, *scene)))
            self.assertNotIn('左边的海报', str(self.packet))
        for kwargs in (dict(gaps=(1,)),dict(adjacent=False),dict(flag=(1,'web_search'))):
            self.assertNotIn('“我选的是', self.cue(THEIRS, *LEFT, **kwargs))
