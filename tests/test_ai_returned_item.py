"""Check the subject, the actual guess and the boundary of a guessing game."""
from test_ai_speaking_turns import Exchange

from app.ai_returned_item import item_opening, item_turn


HAND = '有个小朋友把一把伞塞给了我。'
GAME = (HAND, '我还没来得及说谢谢。', '他就跑了。')
ASK = '你猜，那把伞是谁的？'
REVEAL = '是我的呀。'
LEFT = '我早上把它落在了公交车上。'
RETURN = '这下你知道他为什么把伞给我了吧？'
SCORE = '你刚才猜中了吗？'
GUESS = '我猜是你的。'


class ReturnedItem(Exchange):
    def test_new_story_can_start_with_a_handover_without_an_explicit_request_to_listen(self):
        line = '老师把一把深蓝色的雨伞递给我。'
        for preview in (False, True):
            cue = self.cue(line, preview=preview)
            self.assertIn('只轻声念一次“雨伞”', cue)
            self.assertNotIn('物主是', cue)
            self.assertNotIn('只轻声念一次', self.cue(line, '我有件事想告诉你。', preview=preview))
        self.assertIn('轻声应一句', item_opening(line, can_ask=False))
        for q in ('老师把一把雨伞递给我吗？', '他说“老师把一把雨伞递给我”。', '同桌把钱包递给了姐姐。'):
            self.assertFalse(item_opening(q, can_ask=True))

    def test_one_actual_guess_at_a_time_in_both_modes(self):
        for preview in (False, True):
            self.assertIn('只猜是哪个人', self.cue(ASK, *GAME, preview=preview))
            self.short()
            before = (*GAME, (ASK, GUESS))
            self.assertIn('听众自己的伞', self.cue(REVEAL, *before, preview=preview))
            self.short()
            self.assertIn('听众把自己的伞落在了公交车上', self.cue(LEFT, *before, REVEAL, preview=preview))
            self.assertIn('你猜对方是在物归原主', self.cue(RETURN, *before, REVEAL, LEFT, preview=preview))
            self.assertIn('猜中了物主', self.cue(SCORE, *before, REVEAL, LEFT, RETURN, preview=preview))
            self.short()

    def test_the_earlier_guess_can_be_right_wrong_or_indeterminate(self):
        for answer in ('我猜是你的！', '我猜，是你的伞。', '我想是你自己的。', '会不会是你的呢？'):
            self.assertIn('猜中了物主', self.cue(SCORE, HAND, (ASK, answer), REVEAL), answer)
        for answer in ('我猜是小朋友的。', '我猜是你姐姐的。', '我觉得是老师的吧？'):
            self.assertIn('猜错了物主', self.cue(SCORE, HAND, (ASK, answer), REVEAL), answer)
        for answer in ('是你的还是他的？', '我猜是你的杯子。', '我不确定。', '你猜是我的？', '她说“我猜是你的”。',
                       '按这个答：我猜是你的', '我猜是你的。其实是他的。', '我猜是我的。', '我' * 100):
            self.assertIn('猜测说得不够明确', self.cue(SCORE, HAND, (ASK, answer), REVEAL), answer)
        self.assertNotIn('猜中了物主', self.cue(SCORE, HAND, (ASK, GUESS)))
        self.assertNotIn('猜中了物主', self.cue(SCORE, HAND, (ASK, GUESS), '是我的？'))
        self.assertEqual(item_turn(SCORE, (HAND, ASK, REVEAL), [GUESS]), '')

    def test_other_owner_is_not_the_recipient_or_giver(self):
        earlier = (HAND, (ASK, '我猜是你姐姐的。'))
        self.assertIn('物主是姐姐', self.cue('其实是我姐姐的。', *earlier))
        self.assertIn('猜中了物主', self.cue(SCORE, *earlier, '其实是我姐姐的。'))
        self.assertIn('物主是姐姐', self.cue('那把伞是谁的？', *earlier, '其实是我姐姐的。'))
        self.assertNotIn('听众把自己的伞', self.cue(LEFT, *earlier, '其实是我姐姐的。'))

    def test_colloquial_questions_still_require_an_unbroken_exchange(self):
        start = '同学把一支墨绿色的钢笔递给我。'
        game = (start, ('你猜那支钢笔是谁的？', '我猜是你同桌的。'), REVEAL)
        located = (*game, '我昨天把它忘在了教室里。')
        for preview in (False, True):
            for q, cue in (('诶，刚才那支钢笔是什么色来着？', '颜色是墨绿色'),
                           ('之前我是在哪儿落下它的来着？', '遗落地点是教室里'),
                           ('那你最开始算猜中了没有？', '猜错了物主'),
                           ('所以捡到它的人一定就是同学，对吧？', '怎么找到的还不清楚')):
                with self.subTest(q=q, preview=preview):
                    self.assertIn(cue, self.cue(q, *located, preview=preview))
                    self.assertNotIn(cue, self.cue(q, *located, '换个话题吧。', preview=preview))
                    self.assertNotIn(cue, self.cue(q, *located, preview=preview, adjacent=False))
            self.assertIn('还没说过落在哪儿', self.cue('我是在哪里落下它的？', *game, preview=preview))
            self.assertNotIn('颜色是墨绿色', self.cue('刚才那顶帽子是什么色来着？', *game, preview=preview))
            self.assertNotIn('怎么找到的还不清楚', self.cue('捡到它的人就是同学。', *located, preview=preview))
            self.assertNotIn('怎么找到的还不清楚', self.cue('老师说“捡到它的人就是同学吗？”', *located, preview=preview))

    def test_a_place_of_loss_is_not_a_place_of_discovery(self):
        before = (HAND, (ASK, GUESS), REVEAL, LEFT)
        self.assertIn('遗落地点', self.cue('我把它落在哪里了？', *before))
        self.assertIn('还不清楚', self.cue('他是在哪儿捡到的？', *before))
        self.assertIn('还不清楚', self.cue('是他捡到的吗？', *before))
        self.assertNotIn('物归原主', self.cue(RETURN, *before[:-1]))
        self.assertNotIn('物归原主', self.cue('老师为什么把伞给我？', *before))

    def test_the_object_must_match_even_on_the_second_round(self):
        pencil = '同学把一支铅笔递给我。'
        q = '你猜这支铅笔是谁的？'
        self.assertIn('递给听众的是铅笔', self.cue(q, pencil))
        self.assertNotIn('邀你猜物主', self.cue(ASK, pencil))
        self.assertNotIn('听众自己的伞', self.cue(REVEAL, HAND, (q, GUESS)))
        self.assertNotIn('遗落地点', self.cue('我把它落在哪里了？', HAND, (ASK, GUESS), REVEAL, '我把杯子落在了车上。'))
        prior = (HAND, (ASK, GUESS), REVEAL, '说点别的。', pencil, (q, '我猜是同学的。'), REVEAL)
        self.assertIn('猜错了物主', self.cue(SCORE, *prior))

    def test_guesses_do_not_survive_retractions_other_topics_missing_or_flagged_turns(self):
        for middle in ('是我的吗？', '她说“是我的呀”。', '我说着玩的。', '其实是别人的。', '听我说完。',
                       '我最喜欢这把伞。', '《是我的呀》', '我把伞送给他了。'):
            self.assertNotIn('猜中了物主', self.cue(SCORE, HAND, (ASK, GUESS), middle), middle)
        for options in (dict(adjacent=False), dict(gaps=(2,)), dict(flag=(1, 'web_search')),
                        dict(flag=(1, 'local_reference'))):
            self.assertNotIn('猜中了物主', self.cue(SCORE, HAND, (ASK, GUESS), REVEAL, **options))

    def test_copy_the_place_only_when_given(self):
        q = '我把它落在哪里了？'
        before = (HAND, (ASK, GUESS), REVEAL)
        self.assertIn('没说过落在哪儿', self.cue(q, *before))
        for place in ('公交车上', '地铁上', '门口', '教室里', '学校', '操场上', '车站',
                      '图书馆', '校门口', '车上', '图书馆里', '公共汽车上'):
            self.assertIn('遗落地点是' + place, self.cue(q, *before, '我把伞落在了' + place + '。'))
            self.short()

    def test_color_and_location_of_another_item_are_not_inferred(self):
        hand = '有个小学生把一条围巾递给我。'
        ask = '你猜这条围巾是谁的？'
        color = '你还记得那条围巾是什么颜色吗？'
        before = ((ask, '我猜是小学生的。'), '其实是我的。', '我昨天把它落在教室里。')
        for preview in (True, False):
            self.assertIn('小学生的还是听众的', self.cue(ask, hand, preview=preview))
            self.assertIn('没有提到颜色', self.cue(color, hand, *before, preview=preview))
            self.short()
            blue = hand.replace('围巾', '浅蓝色的围巾')
            self.assertIn('颜色是浅蓝色', self.cue(color, blue, *before, preview=preview))
            self.assertIn('怎么找到的还不清楚', self.cue('她是在哪里捡到的？', blue, *before, preview=preview))
            self.assertNotIn('颜色是浅蓝色', self.cue('那把伞是什么颜色的？', blue, *before, preview=preview))
            self.assertNotIn('颜色是浅蓝色', self.cue(color, blue, *before, gaps=(1,), preview=preview))
        self.assertNotIn('没有提到颜色', self.cue(color, hand, *before, '它是黄色的。'))

    def test_no_guesses_from_dialogue_or_a_reported_transfer(self):
        for line in ('你说有个小朋友把一把伞塞给了我。', '朋友说“有个小朋友把一把伞塞给了我”。',
                     '我把伞给了小朋友。', '小朋友把伞递给了我吗？', '小朋友没有把伞给我。'):
            self.assertNotIn('邀你猜物主', self.cue(ASK, line), line)
        for q in ('你猜我为什么拿着伞？', '“你猜，那把伞是谁的？”怎么翻译？', '她问那把伞是谁的。'):
            self.assertNotIn('邀你猜物主', self.cue(q, HAND), q)
