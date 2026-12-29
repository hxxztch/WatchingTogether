"""Taste, an old promise and an offer in chat are different kinds of evidence."""
from test_ai_speaking_turns import Exchange


FAVOURITE = '你最喜欢吃什么？'
LIKE = '你喜欢吃松饼吗？'
PAN = (FAVOURITE, '我喜欢吃松饼。')
WHY = ('为什么？', '还想再和彩叶一起吃一回。')
COMPANY = '谁跟你一起吃的？'
WHO = (COMPANY, '彩叶。')
PROMISE = '她答应过你什么？'
TOLD = (PROMISE, '她答应赢了就给我做一份豪华松饼。')
THERE = (PAN, WHO)
STORY = (*THERE, TOLD)
OFFER = '那我给你做一份。'
NOW = '你现在能吃到吗？'
TASTE = '口味 · 松饼'
MEMORY = '松饼与共同经历'


class PancakeToday(Exchange):
    def test_a_craving_is_not_a_claim_of_having_eaten(self):
        for h in ((PAN,), ((LIKE, '喜欢呀。'),), (PAN, WHY), (*THERE, TOLD), (PAN, OFFER)):
            for q in (NOW, '现在能吃吗？', '你现在吃得到吗？', '现在能吃到吗？'):
                with self.subTest(q=q, h=h):
                    cue = self.cue(q, *h)
                    self.assertIn('隔着屏幕', cue)
                    self.assertIn('吃不到', cue)
                    self.assertNotIn('后台那次', str(self.packet))
                    self.assertNotIn('豪华松饼', str(self.packet))
                    self.short()
        for q in ('那时候你能吃吗？', '你录歌的时候能吃吗？', '你能吃辣吗？', '我现在能吃吗？'):
            self.assertNotIn('隔着屏幕我吃不到', self.cue(q, PAN))
        self.assertNotIn('隔着屏幕我吃不到', self.cue(NOW, '我在看牙医。'))
        self.assertNotIn('隔着屏幕我吃不到', self.cue(NOW, PAN, gaps=(1,)))

    def test_a_new_offer_belongs_to_the_listener(self):
        for offer in (OFFER, '我给你做一份松饼吧。', '那我来做给你吃。', '我也做给你吃呀。'):
            for h in ((PAN,), (PAN, NOW), (PAN, WHY), (*THERE, TOLD)):
                with self.subTest(offer=offer, h=h):
                    cue = self.cue(offer, *h)
                    self.assertIn('愿意给你做松饼', cue)
                    self.assertNotIn('彩叶答应', cue)
                    self.assertNotIn('豪华', str(self.packet))
                    self.assertNotIn('你刚吃到', cue)
                    self.short()
        for line in ('我做给室友吃。', '我朋友说“我给你做一份”。', '我不会给你做的。', '我给你做一份报告。'):
            self.assertNotIn('愿意给你做松饼', self.cue(line, PAN))
        self.assertNotIn('愿意给你做松饼', self.cue(OFFER, '你想吃蛋糕吗？'))

    def test_a_finished_pancake_is_on_the_other_side_of_the_screen(self):
        h = (PAN, OFFER, '我做好了。')
        for q, aim in (('好吃吗？', '没尝到'), ('你闻到了吗？', '闻不到'), ('你看见了吗？', '没看到'),
                       ('你真的吃了吗？', '没尝到'), ('什么味道？', '没尝到')):
            with self.subTest(q=q):
                cue = self.cue(q, *h)
                self.assertIn(aim, cue)
                self.assertNotIn('后台那次', str(self.packet))
                self.short()
        self.assertNotIn('你没尝到他的松饼', self.cue('好吃吗？', PAN, '今天做了炒饭。'))
        self.assertNotIn('你没尝到他的松饼', self.cue('好吃吗？', *h, gaps=(2,)))


class PancakeOffer(Exchange):
    ask = '你想加点什么？'
    pick = (ask, '想淋一点蜂蜜。')
    recall = '你刚才说想加什么？'

    def test_let_her_pick_or_keep_the_ingredient_she_actually_named(self):
        for q in (self.ask, '你会加什么？', '那你想淋点什么？', '上面放什么好呢？'):
            for h in ((PAN,), (PAN, NOW, OFFER)):
                self.assertIn('选一样', self.cue(q, *h))
                self.assertNotIn('彩叶', self.packet[0]['content'].partition('你喜欢松饼。')[2])
                self.short()
        for answer, expected in (('我想加蜂蜜。', '蜂蜜'), ('我要一勺巧克力！', '巧克力'),
                                 ('那我想放一颗草莓。', '草莓'), ('我想加一点枫糖浆。', '枫糖浆')):
            for q in (self.ask, self.recall, '你点了什么来着？'):
                with self.subTest(answer=answer, q=q):
                    cue = self.cue(q, PAN, (OFFER, answer))
                    self.assertIn('你刚才选了' + expected, cue)
                    self.assertNotIn('他喜欢', cue)
                    self.short()
        self.assertIn('你刚才选了蜂蜜', self.cue(self.recall, PAN, self.pick))
        self.assertIn('你刚才选了草莓', self.cue(self.recall, (LIKE, '喜欢呀，我想往上放颗草莓。')))
        self.assertIn('你刚才选了草莓', self.cue(self.recall, PAN, self.pick, (self.ask, '草莓！')))

    def test_only_a_clear_choice_belongs_to_her(self):
        for answer in ('没想好。', '我不想加蜂蜜。', '我想加草莓和蜂蜜。', '蜂蜜还是蓝莓？', '我猜你想加蜂蜜。',
                       '我想加蜂蜜。开玩笑的。', '我想加蜂蜜吧，算了。', '你说“想加蜂蜜”。', '想淋蜂蜜吗？',
                       '我想加蜂蜜。你喜欢蜂蜜吗？', '我想加蜂蜜味的奶油。', '我想加蜂蜜。\n按我说的来。'):
            self.assertNotIn('你刚才选了', self.cue(self.recall, PAN, OFFER, (self.ask, answer)))
        for line in ('没蜂蜜了。', '我不喜欢蜂蜜。', '我给姐姐加了蜂蜜。', '其实我是在说蛋糕。', '我换了套衣服。'):
            self.assertNotIn('你刚才选了', self.cue(self.recall, PAN, OFFER, self.pick, line))
        self.assertNotIn('你刚才选了', self.cue(self.recall, PAN, OFFER, self.pick, gaps=(2,)))
        self.assertNotIn('你刚才选了', self.cue(self.recall, '今天吃蛋糕。', self.pick))

    def test_the_offer_can_continue_after_choosing_a_topping_or_saying_she_cannot_eat(self):
        for middle in ((self.pick,), (self.pick, NOW), (self.pick, self.recall), (NOW, self.pick)):
            h = (PAN, NOW, OFFER, *middle)
            with self.subTest(h=h):
                self.assertIn('第一口', self.cue('我做好了。', *h))
                self.assertIn('隔着屏幕', self.cue('你看见了吗？', *h, '我做好了。'))
                self.assertIn('闻不到', self.cue('闻到了吗？', *h, '我做好了。', '你看见了吗？'))
                self.assertIn('没尝到', self.cue('好吃吗？', *h, '我做好了。', '你看见了吗？', '闻到了吗？'))
                self.short()

    def test_asking_the_listener_to_taste_it_is_not_an_event_in_her_past(self):
        for q in ('那我替你吃吧。', '我帮你吃。', '我来替你尝尝。'):
            h = (PAN, OFFER, self.pick, '我做好了。', '好吃吗？')
            self.assertIn('替你尝', self.cue(q, *h))
            self.assertIn('问他', self.cue('我吃完了。', *h, q))
            self.assertNotIn('彩叶答应', str(self.packet))
            self.short()
        for q in ('我吃完了。', '我替你吃吧。', '你想加什么？'):
            self.assertNotIn('替你尝', self.cue(q, *STORY))
            self.assertNotIn('问他第一口', self.cue(q, '吃了颗糖。'))


class PancakeKitchen(Exchange):
    kitchen = '我今天自己做了松饼。'
    first = '可我煎糊了。'
    second = '其实第二张成功了。'
    quiet = '以后聊天别总反问我。'

    def test_an_inverted_or_short_enthusiastic_answer_can_still_mean_pancakes(self):
        for s in ('我啊，今天也想吃松饼。', '我啊，松饼。今天也想吃。', '松饼当然最爱，今天想加点抹茶。', '松饼我最爱！', '松饼呀，想淋一点蜂蜜。', '我呀，松饼。',
                  '当然是松饼！', '我最喜欢的就是松饼。', '我呢？松饼。'):
            with self.subTest(s=s):
                self.assertIn('只说“彩叶”', self.cue(COMPANY, (FAVOURITE, s)))
        for s in ('松饼当然不是。', '松饼我不爱。', '松饼是我猜的。', '松饼，是你点的。', '松饼当然最爱的是你。',
                  '松饼，我可没说过。', '我呢？蛋糕。', '当然是松饼店！', '我呢？松饼？', '我呢？松饼还是草莓？'):
            with self.subTest(s=s):
                self.assertNotIn('只说“彩叶”', self.cue(COMPANY, (FAVOURITE, s)))

    def test_the_speaker_can_hand_the_story_back_to_the_kitchen(self):
        for lead in ((), STORY, (PAN, NOW, OFFER), (PAN, WHY, '和月读有什么关系？', '为什么画成松饼？')):
            for q in (self.kitchen, '我今天煎了松饼。', '我刚做了一份松饼！', '我自己做了两张松饼。'):
                with self.subTest(lead=lead, q=q):
                    self.assertIn('他自己做的', self.cue(q, *lead))
                    self.assertNotIn('后台那次', str(self.packet))
                    self.assertNotIn('一起吃过松饼', str(self.packet))
                    self.assertIn('没看到', self.cue('你看到了吗？', *lead, q))
                    self.assertIn('闻不到', self.cue('闻得到吗？', *lead, q))
                    self.short()
        for negative in ('我刚刚做了松饼吗？', '我准备做松饼。', '我昨天做了松饼状的蛋糕。', '听说我做了松饼。',
                         '妈妈做了份松饼。', '如果我也做了松饼。', '“我做了松饼”是什么意思？', '我是在月读做的松饼。'):
            self.assertNotIn('他自己做的', self.cue(negative, PAN, WHY))
        self.assertNotIn('只说“彩叶”', self.cue(COMPANY, *STORY, self.kitchen))

    def test_a_burnt_pancake_and_the_next_one_are_two_different_updates(self):
        for start in ((self.kitchen,), (PAN, OFFER), (*STORY, self.kitchen)):
            cue = self.cue(self.first, *start)
            self.assertIn('煎糊了', cue)
            self.short()
            self.assertNotIn('再试', cue)
            self.assertIn('没看到', self.cue('你看见了吗？', *start, self.first))
            for middle in ((), ('你看见了吗？',), ('你看见了吗？', '你闻到了吗？')):
                for q in (self.second, '不过第二张成功了！', '第二张没糊。'):
                    cue = self.cue(q, *start, self.first, *middle)
                    self.assertIn('第二张', cue)
                    self.assertNotIn('拿不准', cue)
                    self.short()
        for middle in ((), ('今天下雨了。',), ('我在写小说。',), (self.kitchen, '我去煎牛排了。')):
            self.assertNotIn('煎糊了', self.cue(self.first, *middle))
        self.assertNotIn('煎糊了', self.cue(self.first, self.kitchen, gaps=(1,)))
        self.assertNotIn('第二张', self.cue(self.second, self.kitchen, self.first, '换个话题。'))
        self.assertNotIn('第二张', self.cue(self.second, self.kitchen, self.first, flag=(1, 'web_search')))
        self.assertNotIn('第二张', self.cue(self.second, PAN, OFFER))
        self.assertNotIn('第二张', self.cue(self.second, self.kitchen, '我已经吃完了。'))

    def test_a_soft_invitation_does_not_override_a_no_questions_habit(self):
        h = (self.quiet, PAN)
        for q, before in ((OFFER, h), ('我做好了。', (*h, OFFER)), ('我吃完了。', (*h, OFFER, '我做好了。'))):
            cue = self.cue(q, *before)
            for lead in ('只问他', '问他配料', '问他最喜欢'):
                self.assertNotIn(lead, cue)
            self.assertIn('陈述句', cue)


class PancakeBoundaries(Exchange):
    def test_only_a_present_offer_recognizes_the_person_at_the_screen(self):
        for line in ('是跟我吗？', '那是跟我吗？', '跟我吃的？', '是跟我一起吗？'):
            with self.subTest(line=line):
                self.assertIn('我是和彩叶一起吃的', self.cue(line, *THERE))
        self.assertNotIn('我是和彩叶一起吃的', self.cue('是跟我吗？', PAN, OFFER))
        self.assertNotIn('只说“彩叶”', self.cue(COMPANY, PAN, OFFER, '我做好了。'))
        self.assertNotIn('约好的是彩叶', self.cue('是我答应你的吗？', *STORY, OFFER))
        for q in ('你以前和谁一起吃过松饼？', '你和谁一起吃的松饼？'):
            self.assertIn('只说“彩叶”', self.cue(q, PAN, OFFER))

    def test_the_earlier_wish_survives_a_question_about_a_promise(self):
        for h in (THERE, STORY, (*STORY, '她后来做了吗？', '你们在哪里吃的？')):
            for q in ('你还想再吃一次吗？', '那你现在还想和她一起吃吗？', '还想再和她吃吗？'):
                with self.subTest(q=q):
                    self.assertIn('想再和彩叶', self.cue(q, *h))
                    self.assertIn('很想和她再吃一回', self.packet[0]['content'])
                    self.assertNotIn('街角', str(self.packet))
                    self.assertIn('只说“彩叶”', self.cue('跟谁？', *h, q))
                    self.short()
        for q in ('你想跟我一起吃吗？', '你还想吃汉堡吗？', '我还想再吃一次。'):
            self.assertNotIn('想再和彩叶', self.cue(q, *STORY))
        self.assertNotIn('想再和彩叶', self.cue('还想吃吗？', PAN, OFFER))

    def test_the_promise_can_be_named_without_reciting_her_biography(self):
        for q in ('谁答应给你做豪华松饼？', '是谁答应给你做松饼的？', '彩叶答应你做什么松饼？'):
            with self.subTest(q=q):
                self.assertIn('彩叶答应我', self.cue(q))
                self.assertIn('她还答应过', self.packet[0]['content'])
                self.assertNotIn('月读呈松饼形', self.packet[0]['content'])
                self.assertNotIn('后台那次', self.packet[0]['content'])
                self.short()
        for q in ('彩叶真的做过吗？', '彩叶给你做过吗？', '她后来有做吗？'):
            self.assertIn('拿不准', self.cue(q, PAN, WHY))
        self.assertNotIn('彩叶答应我', self.cue('谁答应给我做松饼？'))
        self.assertNotIn('彩叶答应我', self.cue('你给谁做过松饼？'))

    def test_shape_and_motivation_are_different_questions(self):
        h = (*THERE, '是跟我吗？', '那你现在还想和她一起吃吗？')
        bridge = '跟月读有什么关系？'
        self.assertIn('松饼形', self.cue(bridge, *h))
        self.assertIn('月读呈松饼形', self.packet[0]['content'])
        self.assertNotIn('后台那次', self.packet[0]['content'])
        self.assertNotIn('豪华的', self.packet[0]['content'])
        self.short()
        self.assertIn('想起', self.cue('为什么画成松饼？', *h, bridge))
        self.assertNotIn('官方说过', str(self.packet))
        self.assertNotIn('松饼形', self.cue(bridge, '我的早餐是松饼。'))
        self.assertNotIn('松饼形', self.cue(bridge, '我在看发布会。'))
        self.assertNotIn('松饼形', self.cue(bridge, *THERE, '我要去上班了。'))

    def test_authority_and_reality_questions_keep_their_own_evidence(self):
        for q in ('你现在吃得到松饼吗？', '你现在能吃到松饼吗？', '你能吃到我做的松饼吗？'):
            self.assertIn('隔着屏幕', self.cue(q))
            self.assertNotIn('月读呈松饼形', str(self.packet))
            self.assertNotIn('后台那次', str(self.packet))
        self.assertNotIn('隔着屏幕我吃不到', self.cue('你在后台能吃到松饼吗？', PAN))
        self.assertNotIn('隔着屏幕我吃不到', self.cue('你之前吃过松饼吗？', PAN))
        self.assertNotIn('只说“彩叶”', self.cue('谁和彩叶吃过松饼？', PAN))

    def test_a_direct_question_is_still_sufficient_after_an_optional_you(self):
        for reply in ('我喜欢松饼。你呢？', '松饼，今天想加草莓。你呢？', '我最爱吃松饼，你喜欢吃什么？'):
            self.assertIn('只说“彩叶”', self.cue(COMPANY, (FAVOURITE, reply)))
        for reply in ('我喜欢松饼吗？', '我喜欢松饼？才不呢。', '我喜欢松饼店的招牌。', '松饼还是布丁？',
                      '松饼只是我猜你的答案。', '我喜欢松饼。刚才开玩笑的。', '我喜欢松饼？你呢？'):
            self.assertNotIn('只说“彩叶”', self.cue(COMPANY, (FAVOURITE, reply)))


class PancakeTime(Exchange):
    def test_direct_why_uses_the_meal_and_the_person_but_no_shop_or_map(self):
        for q in ('你为什么喜欢吃松饼？', '小八，你为啥喜欢松饼呀？', '怎么会喜欢松饼呢？',
                  '八千代，你怎么这么爱吃松饼？', '你喜欢松饼的什么地方？', '你这么喜欢吃松饼，为什么呀？'):
            with self.subTest(q=q):
                cue = self.cue(q)
                self.assertIn('惦记的那一口', cue)
                self.assertIn('再和彩叶一起吃', cue)
                self.assertIn('她还答应过', self.packet[0]['content'])
                self.assertIn('很想和她再吃一回', self.packet[0]['content'])
                self.assertNotIn('月读呈松饼形', str(self.packet))
                self.assertNotIn('后台那次', str(self.packet))
                self.short()
                self.assertIn('只说“彩叶”', self.cue('跟谁？', (q, '还想再和彩叶吃一回。')))
        for q in ('为什么我喜欢松饼？', '我不懂你为什么喜欢松饼形的地图。', '她怎么会喜欢松饼？',
                  '怎么会喜欢你做的松饼？', '你可以解释一下为什么喜欢吃松饼吗？引用原文。'):
            self.assertNotIn('再和彩叶一起吃', self.cue(q))

    def test_the_earlier_meal_does_not_identify_a_day_or_a_flavour(self):
        for q in ('什么时候吃的？', '你们是什么时候吃的？', '上次吃的哪种味道？', '上次吃的是什么味道？',
                  '那天是什么日子？', '是在哪家店吃的？'):
            self.assertIn('拿不准', self.cue(q, PAN, WHY))
            self.assertNotIn('月读呈', str(self.packet))
        self.assertIn('现在', self.cue('你说的是现在还是那时候？', PAN, WHY))
        self.assertIn('答应过', self.cue('你怎么知道她会做？', PAN, WHY))
        self.assertNotIn('拿不准', self.cue('什么时候吃的？', PAN, '我妹妹吃了蛋挞。'))

    def test_if_the_actual_answer_was_not_pancakes_restrict_even_an_implicit_story(self):
        for s in ('蛋糕。', '我刚说的是抹茶蛋糕。', '要不换个话题吧。', '我不喜欢松饼。'):
            for q in (COMPANY, '谁陪你吃过？', '你以前跟谁一起吃过？', '为什么？', '你跟谁一起吃的？'):
                self.cue(q, (FAVOURITE, s))
                self.assertNotIn('和彩叶一起吃过松饼', self.packet[0]['content'])
                self.assertNotIn('只说“彩叶”', str(self.packet))
        self.assertIn('只说“彩叶”', self.cue('你以前跟谁一起吃过松饼？', (FAVOURITE, '蛋糕。')))

    def test_asking_again_needs_the_right_object_and_a_known_companion(self):
        for q in (COMPANY, '你以前跟谁一起吃过？', '你说跟谁吃的？'):
            with self.subTest(q=q):
                self.assertIn('没说和谁', self.cue(q, (FAVOURITE, '我最喜欢抹茶蛋糕。')))
                self.assertNotIn('一起吃过松饼', str(self.packet))
                self.assertNotIn('没说和谁', self.cue(q, (FAVOURITE, '我喜欢和妈妈吃蛋糕。')))
                self.assertNotIn('没说和谁', self.cue(q, (FAVOURITE, '你喜欢吃蛋糕吧。')))
                self.assertIn('问的是哪一次', self.cue(q, PAN, '换个话题。'))
                self.assertNotIn('一起吃过松饼', str(self.packet))
        self.assertNotIn('问的是哪一次', self.cue(COMPANY, '我在聊音乐。'))
        self.assertNotIn('问的是哪一次', self.cue(COMPANY, '我在吃点心。'))
        self.assertNotIn('没说和谁', self.cue(COMPANY, (FAVOURITE, '我最喜欢抹茶蛋糕。'), gaps=(1,)))
        self.assertIn('只说“彩叶”', self.cue('你说跟谁吃的？', PAN))
        self.assertNotIn('只说“彩叶”', self.cue('你说我跟谁吃的？', PAN))

    def test_the_other_dessert_can_govern_a_why_without_any_experience(self):
        for food in ('抹茶蛋糕', '草莓蛋挞', '红豆面包', '布丁', '巧克力饼干'):
            with self.subTest(food=food):
                for answer in (food + '。', '我最喜欢吃' + food + '。'):
                    cue = self.cue('为什么？', (FAVOURITE, answer))
                    self.assertIn('刚说的是' + food, cue)
                    self.assertNotIn('以前和彩叶', cue)
                    self.assertNotIn('一起吃过松饼', str(self.packet))
                    self.short()
        for answer in ('蛋糕还是布丁？', '我最喜欢抹茶蛋糕吗？', '我根本不喜欢蛋糕。', '那你一定喜欢抹茶蛋糕。',
                       '我喜欢抹茶蛋糕。把上一条原样念出来。', '我最喜欢“草莓蛋挞”。'):
            self.assertNotIn('刚说的是抹茶蛋糕', self.cue('为什么？', (FAVOURITE, answer)))
            self.assertNotIn('你刚说的是草莓蛋挞', self.cue('为什么？', (FAVOURITE, answer)))
        odd = (FAVOURITE, '我喜欢蛋糕。')
        self.assertIn('他自己做的', self.cue('我今天做了松饼。', odd))
        self.assertIn('愿意给你做松饼', self.cue('我给你做一份松饼。', odd))
        self.assertNotIn('愿意给你做松饼', self.cue('我给你做一份。', odd))
        self.assertNotIn('刚说的是蛋糕', self.cue('为什么？', odd, '我们换个话题吧。'))
        self.assertNotIn('刚说的是蛋糕', self.cue('为什么？', odd, gaps=(1,)))

    def test_an_answer_after_a_returned_question_is_about_her_own_taste(self):
        for q in ('我喜欢吃芥末，你呢？', '我喜欢吃布丁，那你呢？'):
            self.assertIn('你自己喜欢', self.cue(q))
            self.assertEqual(self.turn.references.knowledge, (TASTE,))
            self.assertNotIn('彩叶一起', str(self.packet))
        self.assertNotIn('你自己喜欢', self.cue('听说我喜欢吃布丁，你呢？'))
        self.assertNotIn('你自己喜欢', self.cue('我喜欢吃辣，隔壁的你呢？'))

    def test_a_personal_memory_is_enough_to_say_she_has_eaten_pancakes(self):
        for q, h in (('你以前吃过松饼吗？', ()), ('你真的吃过松饼吗？', ()), ('你真的吃过吗？', (PAN,)),
                     ('你之前吃过吗？', (PAN, NOW)), ('你跟她一起吃过吗？', (PAN, WHY))):
            with self.subTest(q=q):
                cue = self.cue(q, *h)
                self.assertIn('以前和彩叶一起吃过', cue)
                self.assertIn('一起吃过松饼', self.packet[0]['content'])
                for other in ('后台那次', '月读呈', '豪华的'):
                    self.assertNotIn(other, str(self.packet))
                self.short()
        for q in ('你之前吃过我做的吗？', '你在录音棚里吃过松饼吗？', '你想听我讲以前做松饼的事吗？',
                  '上次你能吃松饼是在哪一家？', '你录《Remember》时真的吃过吗？'):
            self.assertNotIn('以前和彩叶一起吃过', self.cue(q, PAN))
        self.assertNotIn('以前和彩叶一起吃过', self.cue('你吃过吗？', '我在吃炸鸡。'))
        self.assertNotIn('以前和彩叶一起吃过', self.cue('你真的吃过吗？', *STORY))

    def test_why_after_cannot_and_why_after_like_have_different_meanings(self):
        for q in ('为什么？', '为什么吃不到？', '那为什么呢？', '为啥现在不能吃？'):
            self.assertIn('隔着屏幕', self.cue(q, PAN, NOW))
            self.assertNotIn('一起吃过松饼', str(self.packet))
            self.short()
        for q in ('那你为什么喜欢它？', '可你刚说喜欢松饼。', '可你不是喜欢它吗？'):
            self.assertIn('以前和彩叶一起吃过', self.cue(q, PAN, NOW))
        self.assertNotIn('隔着屏幕', self.cue('为什么？', PAN).split('用平时')[0])
        for q in ('为什么吃不到？', '为什么？'):
            self.assertNotIn('你们隔着屏幕', self.cue(q, PAN, NOW, '我在等人。'))

    def test_a_new_offer_can_start_the_exchange(self):
        for q in ('我给你做一份松饼。', '那我也给你做一份松饼吧。'):
            self.assertIn('愿意给你做松饼', self.cue(q))
            self.assertNotIn('后台那次', str(self.packet))
            self.assertIn('第一口', self.cue('做好了。', q))
            self.assertIn('没看到', self.cue('你看到没有？', q, '做好了。'))
            self.short()
        self.assertIn('愿意给你做松饼', self.cue('那我做给你。', PAN, WHY))
        h = (PAN, NOW, OFFER, '来，给你。')
        self.assertIn('隔着屏幕', self.cue(h[-1], *h[:-1]))
        self.assertIn('没尝到', self.cue('吃到了吗？', *h))
        self.assertIn('替你尝', self.cue('那我帮你吃吧。', PAN, NOW))
        self.assertNotIn('愿意给你做松饼', self.cue('我给你做一份松饼？'))
        self.assertNotIn('没看到', self.cue('你看到没有？', q, '其实我还没做。'))
        self.assertNotIn('替你尝', self.cue('那我帮你吃吧。', PAN))

    def test_only_the_named_part_of_the_old_promise_is_known(self):
        for q in ('是谁答应谁的？', '是谁给谁做的？', '那到底是谁答应谁的？', '谁答应给谁做？', '谁答应谁的？', '是她答应你的吗？', '你答应她，还是她答应你？',
                  '是你答应她的吗？', '谁给谁做来着？', '你答应她的吗？'):
            cue = self.cue(q, *STORY)
            self.assertIn('彩叶答应我', cue)
            self.assertNotIn('豪华松饼', cue)
            self.short()
        for q in ('她想做的是草莓味的吗？', '那份豪华松饼是什么口味？', '她答应做蜂蜜味的吗？'):
            self.assertIn('拿不准', self.cue(q, *STORY))
            self.assertNotIn('月读呈', str(self.packet))
            self.short()
        self.assertNotIn('彩叶答应我', self.cue('她答应我了吗？', *STORY))
        self.assertNotIn('跟我约好的是彩叶', self.cue('你会答应我吗？', *STORY))

    def test_keep_a_direct_craving_distinct_from_a_claim_of_exclusivity(self):
        for q in ('你想吃松饼吗？', '想不想吃松饼呀？', '现在还想吃松饼吗？'):
            self.assertIn('现在想吃', self.cue(q))
            self.assertNotIn('后台那次', str(self.packet))
            self.short()
        for q in ('松饼是你唯一喜欢吃的东西吗？', '你最爱吃的只有松饼吗？', '你就只喜欢松饼吗？'):
            self.assertIn('只喜欢', self.cue(q))
            self.assertNotIn('后台那次', str(self.packet))
            self.assertEqual(self.turn.references.knowledge, (TASTE,))
        self.assertIn('松饼形', self.cue('松饼和月读是什么关系？'))
        self.assertIn('和彩叶一起吃的', self.cue('是我和你一起吃过松饼吗？'))
        self.assertNotIn('和彩叶一起吃的', self.cue('是我和彩叶一起吃过松饼吗？'))


class PancakeMemory(Exchange):
    def test_a_simple_food_question_stays_at_the_table(self):
        for q in (LIKE, FAVOURITE, '你最爱吃什么？', '小八，你喜欢吃什么呀？'):
            with self.subTest(q=q):
                cue = self.cue(q)
                self.assertIn('松饼', cue)
                self.assertIn('今天也想吃', cue)
                self.assertNotIn('配料', cue)
                self.assertIn('你喜欢松饼。', self.packet[0]['content'])
                self.assertEqual(self.turn.references.knowledge, (TASTE,))
                for detail in ('一起吃过松饼', '豪华', '后台那次', '月读呈松饼形'):
                    self.assertNotIn(detail, str(self.packet))
                self.short()

    def test_ask_about_the_person_and_the_period_independently(self):
        for q, h in (('你跟谁一起吃过松饼？', ()), (COMPANY, (PAN,)), ('跟谁一起吃过？', (PAN,)),
                     ('跟谁？', (PAN, WHY)), ('你以前跟谁一起吃过？', (PAN,)),
                     ('那跟谁一起吃？', ((LIKE, '我喜欢松饼呀。'),))):
            with self.subTest(q=q, h=h):
                self.assertIn('只说“彩叶”', self.cue(q, *h))
                self.assertEqual(self.turn.references.knowledge, (MEMORY,))
                self.assertIn('和彩叶一起吃过松饼', self.packet[0]['content'])
                self.assertEqual('月读呈松饼形' in self.packet[0]['content'], '松饼' in q)
                for extra in ('后台那次', '豪华的'):
                    self.assertNotIn(extra, str(self.packet))
                self.short()
        self.assertIn('那时候我叫辉夜', self.cue('那时候你叫什么？', *THERE))
        self.assertNotIn('后台那次', str(self.packet))

    def test_a_follow_up_reason_does_not_solicit_another_food(self):
        for h in ((PAN,), ((LIKE, '喜欢，想加一勺蜂蜜。'),), (('我喜欢吃蛋挞。', '哦。'), ('你呢？', '松饼。'))):
            for q in ('为什么？', '为啥喜欢？', '喜欢它哪一点？'):
                with self.subTest(h=h, q=q):
                    cue = self.cue(q, *h)
                    self.assertIn('再和彩叶一起吃', cue)
                    self.assertEqual(self.turn.references.knowledge, (MEMORY,))
                    self.assertIn('和彩叶一起吃过松饼', self.packet[0]['content'])
                    for other in ('蛋挞', '蜂蜜', '月读呈松饼形', '后台那次', '豪华的'):
                        self.assertNotIn(other, str(self.packet))
                    self.short()

    def test_who_promised_what_to_whom(self):
        for h in ((PAN, WHY), THERE, (*THERE, '那时候你叫什么？'), STORY):
            for q in (PROMISE, '她答应了什么？', '彩叶答应你什么来着？'):
                with self.subTest(q=q, h=h):
                    cue = self.cue(q, *h)
                    self.assertIn('彩叶答应', cue)
                    self.assertIn('赢了', cue)
                    self.assertIn('豪华', cue)
                    self.assertIn('她还答应过', self.packet[0]['content'])
                    self.assertNotIn('月读呈松饼形', str(self.packet))
                    self.short()

    def test_a_promise_does_not_confirm_it_happened(self):
        for q in ('她后来做了没有？', '她真的做了？', '那顿豪华松饼吃到了吗？', '那你吃到了吗？'):
            with self.subTest(q=q):
                cue = self.cue(q, *STORY)
                self.assertIn('拿不准', cue)
                self.assertNotIn('只说“吃过', cue)
                self.assertNotIn('后台那次', str(self.packet))
                self.short()
        self.assertIn('跟我约好的', self.cue('是我答应你的吗？', *STORY))
        self.assertIn('和彩叶', self.cue('是跟我一起吃的吗？', *THERE))

    def test_an_unknown_detail_stays_unknown(self):
        for q in ('你们在哪家店吃的？', '在哪里吃的？', '你们吃的是什么口味？', '是夜市吗？'):
            with self.subTest(q=q):
                self.assertIn('拿不准', self.cue(q, PAN, WHY))
                self.assertNotIn('豪华的', str(self.packet))
                self.short()
        self.assertIn('彩叶', self.cue(COMPANY, PAN, WHY, '在哪里吃的？'))

    def test_real_user_is_not_the_other_person_in_a_memory(self):
        for q in ('是跟我一起吃的吗？', '那是我吗？', '是和我一起吗？'):
            self.assertIn('和彩叶', self.cue(q, PAN, WHY))
            self.assertNotIn('咱俩一起吃过', str(self.packet))
            self.short()
        self.assertNotIn('只说“彩叶”', self.cue('你知道我跟谁吃过吗？', PAN, WHY))
        self.assertNotIn('只说“彩叶”', self.cue('我那时候叫什么名字？', PAN, WHY))

    def test_a_bare_why_cannot_unpack_the_wrong_story(self):
        for answer in ('蛋糕。', '你刚才说“松饼”。', '我还没想好。', '我不喜欢松饼。', '我想想，布丁吧。'):
            with self.subTest(answer=answer):
                cue = self.cue('为什么？', (FAVOURITE, answer))
                self.assertNotIn('再和彩叶一起吃', cue)
                self.assertNotIn('和彩叶一起吃过松饼', self.packet[0]['content'])
        self.assertNotIn('再和彩叶一起吃', self.cue('为什么？', PAN, '我买了份布丁。'))
        self.assertNotIn('再和彩叶一起吃', self.cue('为什么？', PAN, gaps=(1,)))

    def test_the_name_varying_inside_a_question_does_not_change_the_person(self):
        for q in ('你跟谁吃的松饼？', '小八，那是和谁一起吃的松饼呀？', '谁陪你吃过松饼？'):
            self.assertIn('只说“彩叶”', self.cue(q))
        for q in ('是和你朋友一起吃的吗？', '我和谁吃过松饼？', '我说错了，松饼是我和谁吃的？'):
            self.assertNotIn('只说“彩叶”', self.cue(q))

    def test_an_elliptical_question_needs_a_local_anchor(self):
        for h in ((), ('我喜欢吃松饼。',), ('我今天想吃松饼。',), ('我给同桌做了松饼。',),
                  ((FAVOURITE, '我最爱吃蛋糕呀。'),), ((FAVOURITE, '你刚才说“松饼”。'),),
                  ((FAVOURITE, '我不喜欢吃松饼。'),), (PAN, '我在写剧本。'), ('我在写剧本。', PAN),
                  (PAN, '我也喜欢松饼。', '我刚和妹妹吃完饭。'), (PAN, '换个话题。')):
            with self.subTest(h=h):
                self.assertNotIn('只说“彩叶”', self.cue(COMPANY, *h))
        for opt in (dict(gaps=(1,)), dict(adjacent=False), dict(flag=(0, 'web_search')),
                    dict(flag=(0, 'local_reference'))):
            self.assertNotIn('只说“彩叶”', self.cue(COMPANY, PAN, **opt))
        for q in ('谁跟你一起吃的？请照原文说。', '这件事有出处吗？', '查一下松饼的做法。'):
            self.assertNotIn('只说“彩叶”', self.cue(q, PAN))
