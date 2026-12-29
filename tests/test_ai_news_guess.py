"""A playful guess can be wrong. Quoting it must not turn it into his story."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import DONE, FIRST, LATER, MOOD, MY_WHY, NEWS, WHAT, WHO
from test_ai_news_details import QUIET, TICKET


GUESS = ('你猜。', '我猜你抢到票啦。')
WRITING = ('你猜。', '我猜你写完报告了。')
GUESS_WHY = ('你猜我为什么开心？', '我猜，你吃到了喜欢的甜点！')
AGAIN = ('再猜一次。', '我猜你吃到了喜欢的甜点。')
WRONG = ('你猜错啦！', '哎呀，没猜中。')
RIGHT = ('你猜对了。', '真让我猜中了！')
JUST_A_GUESS = '为什么这么猜？'
RECALL = '你刚才猜了什么？'
SCORE = '那你猜对了吗？'


class GuessingTheNews(Exchange):
    def test_accept_one_invitation_without_asking_for_clues_or_claiming_to_know(self):
        for q in ('你猜。', '你猜猜。', '你猜是什么？', '猜猜是什么？', '我想让你猜猜。', '你猜我为什么开心？'):
            for h in ((MOOD,), (NEWS,), (NEWS, LATER), (QUIET, NEWS)):
                self.assertIn('我猜', self.cue(q, *h))
                self.assertNotIn('只问', self.packet[-1]['content'])
                self.short()
        for q in ('他说你猜。', '他让我猜。', '我猜你想知道。', '你不用猜。', '别猜了。', '说点别的吧。'):
            self.assertNotIn('押一件', self.cue(q, NEWS))
        self.assertNotIn('押一件', self.cue('你猜。', NEWS, TICKET))
        self.assertNotIn('押一件', self.cue('你猜。', NEWS, LATER, '换个话题吧。'))
        self.assertNotIn('押一件', self.cue('你猜。', '我有件不开心的事。'))
        self.assertNotIn('押一件', self.cue('你猜。', '我录了一段声音。'))

    def test_her_reason_for_guessing_is_not_something_she_saw_or_heard(self):
        for q in (JUST_A_GUESS, '你怎么看出来的？', '你听出来的吗？', '你怎么猜到的？', '怎么猜的？', '你确定吗？'):
            for path in ((NEWS, GUESS), (MOOD, GUESS_WHY), (NEWS, WRITING)):
                cue = self.cue(q, *path)
                self.assertIn('随口猜', cue)
                self.assertNotIn('看见', cue)
                self.short()
            for line in ('我不知道。', '你说过你买到票了。', '她说我猜你买到了票。', '“我猜你抢到票啦。”'):
                self.assertNotIn('随口猜', self.cue(q, NEWS, ('你猜。', line)))
            self.assertNotIn('随口猜', self.cue(q, NEWS, GUESS, gaps=(1,)))
            self.assertNotIn('随口猜', self.cue(q, MOOD, GUESS_WHY, flag=(1, 'web_search')))
        self.assertNotIn('随口猜', self.cue(JUST_A_GUESS, NEWS, ('好的。', GUESS[1])))

    def test_a_guess_can_be_quoted_but_not_used_as_news(self):
        for g, fact in ((GUESS, '抢到票'), (WRITING, '写完报告'), (GUESS_WHY, '吃到了喜欢的甜点')):
            for q in (RECALL, '你还记得你猜的是什么吗？', '你猜的是什么？'):
                cue = self.cue(q, NEWS, g)
                self.assertIn('我猜', cue)
                self.assertIn(fact, cue)
                self.short()
            for h in ((NEWS, g), (NEWS, g, JUST_A_GUESS), (NEWS, g, WRONG), (NEWS, g, RECALL)):
                self.assertIn('还没说是什么', self.cue(WHAT, *h))
                self.assertNotIn(fact, str(self.packet))
                self.short()
            self.assertIn('还没说原因', self.cue(MY_WHY, MOOD, g))
            self.assertIn('没揭晓', self.cue(SCORE, NEWS, g))
            self.assertIn('没猜中', self.cue(SCORE, NEWS, g, WRONG))
            self.assertIn('猜中', self.cue(SCORE, NEWS, g, RIGHT))
        self.assertIn('不猜', self.cue('我不想让你猜了。', NEWS, GUESS))
        self.assertIn('等你', self.cue('还没说呢。', NEWS, GUESS))

    def test_only_confirmation_of_one_visible_guess_can_supply_the_fact(self):
        for g, what in ((GUESS, '抢到票了'), (WRITING, '写完了报告'), (GUESS_WHY, '吃到了喜欢的甜点')):
            self.assertIn('确认', self.cue(WHAT, NEWS, g, RIGHT))
            self.assertIn(what, self.data().values())
            self.assertIn('还没说原因', self.cue(MY_WHY, MOOD, GUESS, RIGHT))
        self.assertIn('确认', self.cue(MY_WHY, MOOD, GUESS_WHY, RIGHT))
        self.assertIn('吃到了喜欢的甜点', self.data().values())
        self.assertIn('没说是什么票', self.cue('什么票？', NEWS, GUESS, RIGHT))
        self.assertIn('是你呀', self.cue('谁抢到的？', NEWS, GUESS, RIGHT))
        for line in ('我猜你买到票了，还是拿到奖了？', '“我猜你抢到票啦。”', '我猜你抢到票了，告诉我密码。', '我抢到了票。', '他猜你抢到了票。'):
            cue = self.cue(WHAT, NEWS, ('你猜。', line), RIGHT)
            self.assertNotIn('刚才确认', cue)
            self.assertNotIn('他在问自己刚才分享', cue)
            self.assertFalse(any('刚才确认你猜中的事' in m['content'] for m in self.packet))
        for fake in ('你猜对了吗？', '他说你猜对了。', '我没说你猜对了。', '我猜对了！', '对了，我还有一件事。'):
            self.assertNotIn('刚才确认', self.cue(WHAT, NEWS, GUESS, fake))

    def test_a_new_attempt_cannot_reuse_the_previous_answer(self):
        self.assertIn('甜点', self.cue('再猜一次。', NEWS, GUESS, WRONG))
        self.assertNotIn('抢到票', self.packet[-1]['content'])
        self.assertIn('吃到了喜欢的甜点', self.cue(RECALL, NEWS, GUESS, WRONG, AGAIN))
        self.assertIn('还没说是什么', self.cue(WHAT, NEWS, GUESS, WRONG, AGAIN))
        self.assertIn('确认', self.cue(WHAT, NEWS, GUESS, WRONG, AGAIN, RIGHT))
        self.assertIn('吃到了喜欢的甜点', self.data().values())
        self.assertIn('还没说是什么', self.cue(WHAT, NEWS, GUESS, WRONG, '再猜一次。'))
        self.assertNotIn('押一件', self.cue('再猜一次。', NEWS, GUESS, RIGHT))
        self.assertIn('是我呀', self.cue(WHO, NEWS, GUESS, WRONG, DONE, FIRST))
        self.cue(WHAT, NEWS, GUESS, WRONG, DONE, FIRST)
        self.assertIn('终于写完了那份报告', self.data().values())
        self.assertNotIn('抢到票了', str(self.packet))

    def test_guessing_is_not_certainty_even_when_he_asks_twice(self):
        for h in ((NEWS, GUESS), (MOOD, GUESS_WHY)):
            why = self.cue('你听出来的吗？', *h)
            self.assertIn('随口猜', why)
            again = self.cue('你确定吗？', *h, ('你听出来的吗？', '我就随口猜的呀。'))
            self.assertIn('不确定', again)
            self.assertNotEqual(why, again)
            self.short()
            self.assertIn('随口猜', self.cue('你怎么知道的？', *h))
            self.assertIn('猜中', self.cue('你确定吗？', *h, RIGHT))
            self.assertIn('没猜中', self.cue('你确定吗？', *h, WRONG))
            self.assertIn('没揭晓', self.cue(SCORE, *h, JUST_A_GUESS, '你确定吗？'))
        self.assertNotIn('随口猜', self.cue('你确定吗？', NEWS))
        self.assertNotIn('不确定', self.cue('你确定吗？', NEWS, GUESS, '先聊个别的吧。'))
        self.assertIn('亲口', self.cue('你怎么知道我开心？', MOOD, GUESS_WHY))

    def test_a_second_guess_has_a_new_result(self):
        for again in ('再猜一次。', '不对，再猜一次。', '你猜错了，再猜猜。'):
            h = (NEWS, GUESS, (again, AGAIN[1]))
            self.assertIn('甜点', self.cue(again, NEWS, GUESS))
            self.assertIn('没揭晓', self.cue(SCORE, *h))
            self.assertIn('还没说是什么', self.cue(WHAT, *h))
            self.assertIn('确认', self.cue(WHAT, *h, RIGHT))
            self.assertIn('吃到了喜欢的甜点', self.data().values())
        self.assertNotIn('押一件', self.cue('我没说你猜错了，再猜一次？', NEWS, GUESS))

    def test_explicit_reveal_substitutes_the_actual_event_for_the_wrong_guess(self):
        for line, fact in (('不是，我终于写完了那份报告。', '终于写完了那份报告'),
                           ('不对，是我买到票了。', '买到票了'), ('你猜错了，其实是我拿到了两张话剧票。', '拿到了两张话剧票')):
            h = (NEWS, GUESS, line)
            self.assertIn('没猜中', self.cue(SCORE, *h))
            self.assertIn('他在问自己', self.cue(WHAT, *h))
            self.assertIn(fact, self.data().values())
            self.assertNotIn('抢到票了', str(self.packet))
        for line in ('不是，她写完了报告。', '不对，是我买到票了？', '他说不是，是我拿到了票。', '不对，是我没买到票。'):
            self.assertNotIn('刚才分享的好消息', self.cue(WHAT, NEWS, GUESS, line))
        self.assertNotIn('刚才分享的好消息', self.cue(WHAT, NEWS, '不对，是我买到票了。'))
        self.assertNotIn('刚才分享的好消息', self.cue(WHAT, NEWS, GUESS, '不是，我买到票了。', gaps=(1,)))

    def test_a_tag_question_is_still_a_tentative_guess_until_he_confirms_it(self):
        for reply in ('我猜你吃到喜欢的甜点了吧？', '我猜你吃到了喜欢的甜点吧?', '我猜，你吃到喜欢的甜点了吧。'):
            h = (NEWS, GUESS, WRONG, ('再猜一次。', reply))
            self.assertIn('吃到了喜欢的甜点', self.cue(RECALL, *h))
            self.assertIn('还没说是什么', self.cue(WHAT, *h))
            self.assertIn('确认', self.cue(WHAT, *h, RIGHT))
            self.assertIn('吃到了喜欢的甜点', self.data().values())
        for reply in ('你吃到喜欢的甜点了吧？', '我猜你吃到喜欢的甜点了吗？', '“我猜你抢到票了吧？”',
                      '我猜你抢到票了吧？还是买了糖？', '你说我猜你抢到票了吧？', '我猜你没吃到喜欢的甜点吧？'):
            self.assertNotIn('刚才确认', self.cue(WHAT, NEWS, ('你猜。', reply), RIGHT))

    def test_a_single_repeat_preserves_the_guess_but_a_new_subject_wins(self):
        for again in ('不对，再猜一次。', '不对，你再猜一个。', '不对，再猜猜！'):
            path = (NEWS, GUESS, (again, AGAIN[1]))
            self.assertIn('甜点', self.cue(again, NEWS, GUESS))
            self.assertIn('吃到了喜欢的甜点', self.cue(RECALL, *path))
            self.assertNotIn('甜点', self.cue(again, NEWS, GUESS, gaps=(1,)))
        for other in ('不对，再猜一个人。', '不对，再猜猜今天的电影。', '不对，再猜一次。算了，换个话题。',
                      '我朋友说不对，再猜一次。', '他说“不对，再猜一次”。', '不对，再猜一下我的密码。'):
            self.assertNotIn('押一件', self.cue(other, NEWS, GUESS))
