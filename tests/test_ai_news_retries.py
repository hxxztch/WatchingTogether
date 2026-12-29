"""What she guessed, what he confirmed and why he asked, over several tries."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import MOOD, MY_WHY, NEWS, WHAT
from test_ai_news_guess import AGAIN, GUESS, GUESS_WHY, RECALL, RIGHT, SCORE, WRONG


ANOTHER = ('再猜一次。', '我猜你抢到票了。')
SECOND = ('不对，再猜一次。', '我猜你吃了喜欢的甜点。')
THIRD = ('再猜。', '我猜你写完报告了。')
FIRST_TRY = '你第一次猜的是什么？'
SECOND_TRY = '你第二次猜了什么？'
COUNT = '你猜了几次？'


class TryingAgain(Exchange):
    def test_one_more_try_keeps_only_the_question_he_asked(self):
        for q in ('再猜一次。', '不对，再猜。', '猜错了，再猜。', '那再猜猜！'):
            second = (q, ANOTHER[1])
            self.assertIn('抢到票', self.cue(q, MOOD, GUESS_WHY))
            self.assertIn('还没说原因', self.cue(MY_WHY, MOOD, GUESS_WHY, second))
            self.assertIn('确认', self.cue(MY_WHY, MOOD, GUESS_WHY, second, RIGHT))
            self.assertIn('抢到票了', self.data().values())
            self.assertIn('还没说原因', self.cue(MY_WHY, MOOD, GUESS, SECOND, RIGHT))
        for q in ('再猜一件别的事。', '你再猜我是谁？', '她说再猜。', '还要再猜吗？'):
            self.assertNotIn('押一件', self.cue(q, NEWS, GUESS))
        self.assertNotIn('押一件', self.cue('再猜。', NEWS))

    def test_one_visible_dessert_guess_even_when_she_omits_dao(self):
        for reply in (SECOND[1], '我猜你吃了自己喜欢的甜点吧？'):
            h = (NEWS, GUESS, (SECOND[0], reply))
            self.assertIn('甜点', self.cue(RECALL, *h))
            self.assertIn('还没说是什么', self.cue(WHAT, *h))
            self.assertIn('确认', self.cue(WHAT, *h, RIGHT))
            self.assertIn('吃到了喜欢的甜点', self.data().values())
        for reply in ('我猜你没吃喜欢的甜点。', '我猜你吃了喜欢的甜点，还是写完了报告？', '我猜你吃了别人的甜点。'):
            self.assertNotIn('确认你猜中', self.cue(WHAT, NEWS, GUESS, (SECOND[0], reply), RIGHT))

    def test_do_not_cycle_back_to_the_rejected_answer(self):
        for h in ((NEWS, GUESS, SECOND), (NEWS, GUESS, WRONG, AGAIN), (MOOD, GUESS_WHY, ANOTHER)):
            for miss in ('又猜错了。', '还是不对。'):
                self.assertIn('没猜中', self.cue(SCORE, *h, miss))
                cue = self.cue('再猜一次。', *h, miss)
                self.assertIn('报告', cue)
                self.assertNotIn('票', cue)
                self.assertNotIn('甜点', cue)
                self.short()
                self.assertIn('还没说是什么', self.cue(WHAT, NEWS, GUESS, SECOND, miss, THIRD))
                self.assertIn('写完报告', self.cue(RECALL, *h, miss, THIRD))
                self.assertIn('揭晓', self.cue('再猜一次。', *h, miss, THIRD, WRONG))
        self.assertIn('不猜', self.cue('那不猜了。', NEWS, GUESS, SECOND))
        self.assertNotIn('没猜中', self.cue(SCORE, NEWS, GUESS, '还是不对？'))

    def test_recalling_older_attempts_does_not_turn_them_into_news(self):
        h = (NEWS, GUESS, SECOND, THIRD)
        self.assertIn('三次', self.cue(COUNT, *h))
        self.assertIn('两次', self.cue(COUNT, NEWS, GUESS, WRONG, AGAIN))
        self.assertIn('抢到票', self.cue(FIRST_TRY, *h))
        self.assertIn('甜点', self.cue(SECOND_TRY, *h, FIRST_TRY))
        self.assertIn('写完报告', self.cue(RECALL, *h, FIRST_TRY, SECOND_TRY))
        self.assertIn('还没说是什么', self.cue(WHAT, *h, FIRST_TRY, SECOND_TRY))
        self.cue(WHAT, *h, FIRST_TRY, SECOND_TRY, RECALL, RIGHT)
        self.assertIn('写完了报告', self.data().values())
        self.assertNotIn('确认你猜中', self.cue(WHAT, *h, FIRST_TRY, RIGHT))
        self.assertNotIn('抢到票', self.cue(FIRST_TRY, *h, gaps=(1,)))
        self.assertNotIn('我猜', self.cue(SECOND_TRY, NEWS, GUESS))
        self.assertNotIn('我猜', self.cue(FIRST_TRY, NEWS, ('你猜。', '我猜你抢到票了，也可能是写完了。'), AGAIN))
        self.assertNotIn('两次', self.cue(COUNT, NEWS, GUESS, '换个话题。', AGAIN))

    def test_a_retry_does_not_automatically_make_the_first_guess_wrong(self):
        q = '第一次猜对了吗？'
        for h in ((NEWS, GUESS, WRONG, AGAIN), (NEWS, GUESS, SECOND)):
            self.assertIn('没猜中', self.cue(q, *h))
            self.assertIn('猜中啦', self.cue('你第二次猜中了吗？', *h, RIGHT))
        self.assertIn('没揭晓', self.cue(q, NEWS, GUESS, AGAIN))
        self.assertIn('没揭晓', self.cue(SCORE, NEWS, GUESS, SECOND))
        self.assertNotIn('猜中啦', self.cue('你第二次猜中了吗？', NEWS, GUESS, RIGHT))

    def test_a_short_second_time_question_needs_the_immediately_previous_axis(self):
        h = (MOOD, GUESS_WHY, WRONG, ANOTHER, RIGHT)
        q = '那第二次呢？'
        self.assertIn('猜中啦', self.cue(q, *h, '第一次猜对了吗？'))
        self.assertIn('抢到票', self.cue(q, *h, FIRST_TRY))
        self.assertNotIn('甜点', str(self.packet))
        self.assertIn('没猜中', self.cue('那第一次呢？', *h, '你第二次猜中了吗？'))
        self.assertIn('抢到票了', self.cue(RECALL, *h, FIRST_TRY, q))
        self.assertNotIn('猜中啦', self.cue(q, *h, '第一次猜对了吗？', MY_WHY))
        self.assertNotIn('猜中啦', self.cue(q, *h, '第一次猜对了吗？', gaps=(5,)))
        self.assertNotIn('猜中啦', self.cue(q, *h, '她问第一次猜对了吗？'))
        self.assertNotIn('猜中啦', self.cue(q, *h, '第一次猜对了吗？', '换个话题吧。'))
