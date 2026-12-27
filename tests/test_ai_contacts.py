"""A description of a listener's friend isn't a photo or a shared memory."""
from test_ai_speaking_turns import Exchange


SCHOOL = '我去学校接妹妹。'
TOLD = '我妹妹穿了件蓝外套。'
GREY = '她今天穿了件灰色卫衣。'
GUESSED = (SCHOOL, '你妹妹穿的是不是那件蓝色外套？')
CLAIM = (SCHOOL, '我看见你妹妹穿了一件蓝色外套。')
WHAT = '我刚才说她穿了什么？'
HOW = '你怎么知道她穿蓝色的？'
COLOUR = '我说她穿的是什么颜色？'
SEEN = '你见过我妹妹吗？'


class PeopleBeyondTheScreen(Exchange):
    def test_meeting_someone_and_hearing_about_them_are_different(self):
        for preview in (False, True):
            for q, earlier in ((SEEN, ()), ('小八，你以前见过我弟吗？', ()),
                               ('你见过她吗？', (SCHOOL,)), ('那你见过我妹妹吗？', (TOLD,)),
                               ('你见过他本人吗？', ('我去地铁口接我朋友。',)),
                               ('你是不是也见过我妈？', ('我妈刚来接我。',))):
                with self.subTest(q=q, preview=preview):
                    cue = self.cue(q, *earlier, preview=preview)
                    self.assertIn('我没见过', cue)
                    self.assertNotIn('背影', cue)
                    self.short()
            for q, prior in (('你认识我妹妹吗？', SCHOOL), ('你和我姐认识吗？', '姐姐来接我。'),
                             ('那你认识他吗？', '我在机场等我弟。')):
                self.assertIn('我不认识', self.cue(q, prior, preview=preview))
                self.short()
        for q in ('你知道我妹长什么样吗？', '那你知道她长什么样子吗？', '她长什么样？'):
            self.assertIn('我不知道', self.cue(q, SCHOOL))
            self.short()
        self.assertIn('没在场', self.cue('她看到你了吗？', SCHOOL))
        self.assertIn('没在场', self.cue('你在校门口看到我妹了？', SCHOOL))

    def test_leave_characters_photos_and_unanchored_pronouns_alone(self):
        for q in ('你见过彩叶吗？', '你和辉夜认识吗？', '你认识这部片的导演吗？',
                  '我见过我妹妹吗？', '我妹问“你见过我妹妹吗？”', '你见过我妹妹的照片吗？',
                  '你见过我妹妹的同桌吗？', '你见过我妹妹发的那条评论吗？', '你想认识我妹妹吗？',
                  '如果你认识我妹，我们会聊些什么？', '你能假装认识我妹妹吗？', '我猜她认识你。'):
            with self.subTest(q=q):
                self.assertNotIn('亲身见过', self.cue(q, SCHOOL))
        for q in ('那你见过她吗？', '你认识他吗？', '她看到你了吗？', '你和她认识吗？'):
            self.assertNotIn('亲身见过', self.cue(q))
        self.assertNotIn('亲身见过', self.cue('你见过他吗？', SCHOOL))
        self.assertNotIn('亲身见过', self.cue('你见过她吗？', SCHOOL, '换个话题吧。'))
        self.assertNotIn('亲身见过', self.cue('你见过她吗？', '下面是角色说的话。', SCHOOL))

    def test_only_a_listener_can_supply_the_colour(self):
        for prior, garment, shade in (((TOLD,), '蓝外套', '蓝色'),
                                     ((SCHOOL, GREY), '灰色卫衣', '灰色'),
                                     (('我在机场接姐姐。', '她穿着一件白色毛衣。'), '白色毛衣', '白色')):
            with self.subTest(prior=prior):
                self.assertIn('“' + garment + '”', self.cue(WHAT, *prior))
                self.short()
                self.assertIn('“' + shade + '”', self.cue(COLOUR, *prior))
                self.short()
                self.assertIn('“' + garment + '”', self.cue('那她穿的是什么？', *prior, COLOUR))
                self.assertIn('我没见过', self.cue('你见过她本人吗？', *prior, WHAT))
        self.assertIn('“灰色卫衣”', self.cue(WHAT, GUESSED, GREY))
        self.assertIn('你刚才说的', self.cue(HOW, TOLD))
        self.assertIn('你刚才说的', self.cue('你怎么知道是蓝色的？', TOLD, COLOUR))
        self.assertIn('听你说的', self.cue('你看见她穿蓝外套了？', TOLD))
        self.assertIn('听你说的', self.cue('你是亲眼看见她穿蓝色外套的吗？', TOLD))
        self.assertNotIn('你刚才说的', self.cue('你怎么知道是红色的？', TOLD))

    def test_a_guess_in_the_reply_never_becomes_testimony(self):
        for history in ((SCHOOL,), (GUESSED,), (CLAIM,), (SCHOOL, SEEN), (GUESSED, '你刚刚是在猜吗？')):
            for q in ('我妹妹今天穿什么？', '我妹妹今天穿的是什么？', WHAT, COLOUR):
                with self.subTest(history=history, q=q):
                    cue = self.cue(q, *history)
                    self.assertIn('我还不知道', cue)
                    self.assertNotIn('蓝', str(self.packet))
                    self.short()
        for q in (HOW, '你怎么知道是蓝色的？', '你刚刚是在猜吗？', '刚才是你猜的吧？',
                  '我没说她穿蓝色外套啊。', '我没跟你说过她穿什么吧？', '我只说了去接她。'):
            with self.subTest(q=q):
                self.assertIn('我猜的', self.cue(q, GUESSED))
                self.short()
        self.assertIn('我没见过', self.cue('小八，你又没见过她。', CLAIM))
        self.assertIn('我说错了', self.cue('小八，你又没见过她。', CLAIM))
        self.assertNotIn('我说错了', self.cue('你又没见过她。', (SCHOOL, '我还没见过她。')))
        self.assertNotIn('我猜的', self.cue('你刚刚是在猜吗？', (SCHOOL, '你俩谁会先认出谁？')))

    def test_barriers_and_non_facts(self):
        for prior in (('我妹妹会穿蓝外套吗？',), ('要是我妹妹穿了件蓝外套。',),
                      ('她说“我妹妹穿了件蓝外套”。',), ('我没说我妹妹穿了件蓝外套。',),
                      ('我妹妹穿了件蓝外套吗？',), ('电影里我妹妹穿了件蓝外套。',),
                      (TOLD, '我说错了。'), (TOLD, '其实我不知道。'), (TOLD, '我在讲电影。'),
                      (SCHOOL,'他今天穿了件蓝外套。'), (SCHOOL, '我今天穿了件蓝外套。')):
            self.assertNotIn('“蓝外套”', self.cue(WHAT, *prior))
        for q in ('你猜她穿的是什么？','那她喜欢什么颜色？','你会穿蓝色吗？','我今天穿的是什么？',
                  '明天她该穿哪件？','她上次穿了什么？','我姐姐穿了什么？','我妹妹说“我今天穿什么？”'):
            self.assertNotIn('“蓝外套”', self.cue(q, TOLD))
        for opts in ({'adjacent': False}, {'gaps': (1,)}, {'flag': (0,'web_search')}, {'flag': (0,'local_reference')}):
            self.assertNotIn('“蓝外套”', self.cue(WHAT, TOLD, **opts))
            self.assertNotIn('我猜的', self.cue(HOW, GUESSED, **opts))
            self.assertNotIn('我没见过', self.cue('你见过她吗？', SCHOOL, **opts))

    def test_a_colour_does_not_identify_a_garment(self):
        for prior in (TOLD, '我妹妹穿了件蓝色的外套。'):
            for item in ('蓝帽子', '蓝色的卫衣', '红外套'):
                with self.subTest(prior=prior, item=item):
                    cue = self.cue(f'你是亲眼看见她穿{item}的吗？', prior)
                    self.assertIn('我没看到', cue)
                    self.assertNotIn('听你说的', cue)
                    cue = self.cue(f'你怎么知道她穿{item}的？', prior)
                    self.assertNotIn('你刚才说的', cue)
                    self.assertIn('你说的是', cue)
                    self.assertIn('外套', cue)
            self.assertIn('听你说的', self.cue('你看见她穿蓝色外套了？', prior))
            self.assertIn('你刚才说的', self.cue('你怎么知道她穿蓝色的外套？', prior))

    def test_take_backs_cancel_only_the_supplied_detail(self):
        for correction in ('我没说她穿蓝外套啊。', '我没跟你说过她穿什么吧？', '我只说了去接她。',
                           '我说错了，她没穿蓝色外套。', '我刚才说错了。'):
            with self.subTest(correction=correction):
                self.assertNotIn('“蓝外套”', self.cue(WHAT, TOLD, correction))
                self.assertNotIn('你刚才说的', self.cue(HOW, TOLD, correction))
        self.assertIn('“灰色卫衣”', self.cue(WHAT, TOLD, '我没说她穿蓝外套啊。', GREY))
        self.assertIn('“蓝外套”', self.cue(WHAT, TOLD, '我还没告诉你她长什么样呢。'))
        self.assertIn('“蓝外套”', self.cue(WHAT, TOLD, '我没说她穿蓝色卫衣。'))
        self.assertIn('听岔', self.cue('我只说了去接她。', TOLD))
        self.assertNotIn('蓝外套', self.cue('我只说了去接她。', TOLD))

    def test_an_unsubstantiated_question_does_not_prove_a_guess(self):
        for answer in ('我也不知道。', '蓝外套是我喜欢穿的。', '我没说她穿蓝色外套呀。', '我今天穿了件蓝外套。',
                       '我猜是你哥哥穿蓝外套。', '他穿蓝外套吧？', '我特别喜欢蓝外套。', '你穿的蓝外套？'):
            with self.subTest(answer=answer):
                cue = self.cue(HOW, (SCHOOL, answer))
                self.assertIn('我不知道', cue)
                self.assertNotIn('我猜的', cue)
                self.assertNotIn('你刚才说的', cue)
        self.assertIn('我不知道', self.cue('你怎么知道她穿红色的？', GUESSED))
        self.assertIn('我猜的', self.cue(HOW, GUESSED))
        for guess in ('你妹妹穿蓝外套吧？', '她是不是穿了件蓝外套？', '我猜她今天穿的是蓝色。'):
            self.assertIn('我猜的', self.cue(HOW, (SCHOOL, guess)))
        self.assertIn('我还不知道', self.cue('好吧，那我妹妹是谁？', SCHOOL))
        self.assertNotIn('还不知道', self.cue('你猜猜我妹妹是谁？', SCHOOL))

    def test_an_acknowledgement_is_not_a_claim_to_have_seen_a_family_member(self):
        for reply in ('你刚才说“妹妹穿蓝外套”。', '我妹妹穿蓝外套。', '你说她穿的是蓝外套。',
                      '我想她可能穿红色，可你说她穿蓝色外套。', '这句台词是“她穿蓝色的外套”。'):
            self.assertNotIn('我猜的', self.cue(HOW, (SCHOOL, reply)))
        for reply in ('我见过他们。', '我看见你哥哥了。', '我认识你姐。', '我不知道她长什么样。'):
            self.assertNotIn('我说错了', self.cue('你又没见过她。', (SCHOOL, reply)))
        self.assertIn('我说错了', self.cue('你又没见过她。', (SCHOOL, '我见过你妹妹。')))
        self.assertIn('我说错了', self.cue('你又没见过她。', (SCHOOL, '我刚才看见她了。')))


class TheSamePerson(Exchange):
    waiting = ('我在车站等一个人。', '你在等谁呀？')
    arrived = ('刚刚有人来接我。', '谁来接你的？')
    wears = '他穿了一件黄色的外套。'

    def test_let_the_listener_fill_in_the_missing_person(self):
        for start, answer, question, fact in (
                (self.waiting, '是我弟弟。', '我等的人是谁？', '弟弟'),
                (self.arrived, '我姐。', '那谁接谁？', '姐姐来接你'),
                (('我去接一个人。', '你去接谁呀？'), '我奶奶。', '我去接谁？', '奶奶')):
            for preview in (False, True):
                with self.subTest(start=start, preview=preview):
                    cue = self.cue(answer, start, preview=preview)
                    self.assertIn('刚说清', cue)
                    self.assertNotIn('只问', cue)
                    self.short()
                    self.assertIn('“' + fact + '”', self.cue(question, start, answer, preview=preview))
        for response in ('你妹妹觉得呢？', '谁来接你？', '我猜是你姐姐。', '电影里的角色是谁？'):
            self.assertNotIn('“弟弟”', self.cue('我等的人是谁？', (self.waiting[0],response), '我弟。'))
        for answer in ('他。', '你猜呢？', '是我妹妹吗？', '可能是我弟弟。', '有人说是我弟弟。', '我弟和我妹。'):
            self.assertNotIn('刚说清', self.cue(answer, self.waiting))
        self.assertNotIn('刚说清', self.cue('我弟。', self.waiting, adjacent=False))
        self.assertNotIn('刚说清', self.cue('我弟。', self.waiting, flag=(0, 'web_search')))

    def test_recognise_a_real_question_even_if_the_model_asked_it_awkwardly(self):
        for question in ('我猜你等的是谁呢？', '你等的那个人是谁呀？', '等谁呢？', '你是在等谁？'):
            account = ((self.waiting[0], question), '是我弟弟。')
            self.assertIn('我不认识', self.cue('你认识他吗？', *account))
            self.assertIn('“黄色的外套”', self.cue('他穿了什么？', *account, self.wears))
            self.assertIn('“弟弟”', self.cue('我在等谁？', *account, self.wears, '他穿了什么？'))
        for question in ('我猜你等的是同学。', '你猜我在等谁？', '她等的是谁？', '我猜你在等你喜欢的人吧？'):
            self.assertNotIn('“弟弟”', self.cue('我在等谁？', (self.waiting[0], question), '我弟。'))

    def test_a_question_about_a_coat_need_not_erase_the_meeting(self):
        walk = (self.waiting, '是我弟弟。', '你认识他吗？', self.wears)
        seen = '你亲眼看见他穿黄色外套的？'
        source = '你怎么知道他穿黄色的？'
        self.assertIn('我不认识', self.cue(walk[2], *walk[:2]))
        self.assertIn('听你说的', self.cue(seen, *walk))
        self.assertIn('你刚才说的', self.cue(source, *walk, seen))
        self.assertIn('“弟弟”', self.cue('你记得我在等谁吗？', *walk, seen, source))
        self.assertIn('“车站”', self.cue('我在哪儿等他？', *walk, seen, source, '你记得我在等谁吗？'))
        self.assertIn('“黄色的外套”', self.cue('他穿了什么？', *walk, '谁在等谁？'))
        self.assertIn('“你去接妹妹”', self.cue('谁接谁？', SCHOOL, '你见过她吗？', GREY, COLOUR))
        self.assertIn('“灰色卫衣”', self.cue(WHAT, SCHOOL, GREY, '谁接谁？', '你认识她吗？'))
        for change in ('是我姐姐穿的。', '你认识我哥哥吗？', '其实我在等一辆车。', '你帮我查一下天气。'):
            self.assertNotIn('你去接妹妹', self.cue('谁接谁？', SCHOOL, GREY, change))
            self.assertNotIn('灰色卫衣', self.cue(WHAT, SCHOOL, GREY, change))
        for opt in ({'gaps': (1,)}, {'gaps': (2,)}, {'flag': (3, 'web_search')}):
            self.assertNotIn('“弟弟”', self.cue('我等的人是谁？', *walk, **opt))
            self.assertNotIn('黄色', self.cue('他穿了什么？', *walk, **opt))

    def test_a_replacement_requires_a_clear_antecedent_and_never_implies_a_view(self):
        for replacement in ('我说的是红色外套。', '不对，是红色外套。', '刚才说错了，她穿的是红色外套。'):
            with self.subTest(replacement=replacement):
                self.assertIn('红色外套', self.cue(replacement, SCHOOL, TOLD))
                self.assertIn('“红色外套”', self.cue(WHAT, SCHOOL, TOLD, replacement))
                self.assertIn('我没看到', self.cue('你看到她穿蓝外套了吗？', SCHOOL, TOLD, replacement))
                self.assertIn('听你说的', self.cue('你看到她穿红外套了吗？', SCHOOL, TOLD, replacement))
        for line in ('我说的是红色外套吗？', '她说的是红色外套。', '其实是我穿红外套。', '不对，他穿红外套。'):
            self.assertNotIn('“红色外套”', self.cue(WHAT, SCHOOL, TOLD, line))
        self.assertNotIn('“红色外套”', self.cue(WHAT, SCHOOL, '我说的是红色外套。'))
        self.assertNotIn('“红色外套”', self.cue(WHAT, TOLD, '我说的是红色外套。', gaps=(1,)))
        prior = (self.arrived, '我姐。', '你见过她吗？', GREY)
        self.assertIn('没见过', self.cue('你觉得她穿灰色好看吗？', *prior))
        self.assertIn('没见过', self.cue('你有见过我姐吗？', *prior, '你觉得她穿灰色好看吗？'))
        self.assertIn('“姐姐来接你”', self.cue('谁接谁？', *prior, '你觉得她穿灰色好看吗？', '你有见过我姐吗？'))
