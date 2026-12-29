"""A later question cannot silently change a person's role or re-open a pause."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import (DONE, FIRST, HEARD, HER_WHY, LATER, MOOD, MY_WHY, NEWS, ORDER,
                                SAVE, WHAT, WHO, WITH_FRIEND)


class BackToYou(Exchange):
    def test_follow_the_pronoun_even_after_more_than_one_answer(self):
        for q in ('你又为什么高兴？', '那你还开心吗？', '那小八自己呢？', '你也跟着开心了吗？'):
            path = (MOOD, SAVE, '你不想知道吗？', '你也高兴吗？', '现在可以问了。', DONE, HEARD, MY_WHY)
            self.assertIn('替他', self.cue(q, *path))
            self.assertIn('终于写完了那份报告', self.data().values())
        h = ('我今天很开心。', '因为我把一道纠结了两天的题做出来了。', FIRST, WHO, WITH_FRIEND, WHO, ORDER,
             '那你还开心吗？')
        self.assertIn('他在问自己', self.cue('那我为什么开心？', *h))
        self.assertIn('把一道纠结了两天的题做出来了', self.data().values())

    def test_saying_she_makes_him_happy_and_saying_she_also_feels_happy(self):
        for said in ('你一开心，我也开心！', '你一开心我也跟着笑了。', '听你这么说我也开心啦。', '我也替你高兴呀。'):
            self.assertIn('跟着', self.cue('为什么？', MOOD, ('那你呢？', said)))
            self.short()
        self.assertNotIn('跟着', self.cue('为什么？', MOOD, ('那你呢？', '你一开心我就不开心。')))
        self.assertNotIn('跟着', self.cue('为什么？', MOOD, ('那你呢？', '你说“我也开心”。')))
        self.assertNotIn('跟着', self.cue('为什么？', MOOD, ('那你呢？', '听你这么说我也开心吗？')))
        self.assertIn('还没说原因', self.cue('我说过是什么事吗？', MOOD, HEARD, '为什么？',
                                       '我就是想让你也开心一下。', '那你开心了吗？'))
        self.short()

    def test_unknown_means_no_story_or_trick_question(self):
        for q in ('我没说是什么吧？', '我说了是什么事吗？', '你知道是什么事吗？', '我还没说是什么吧？'):
            self.assertIn('还没说是什么', self.cue(q, NEWS, LATER))
            self.short()
            self.assertIn('还没说原因', self.cue(q, MOOD))
            self.short()
        for q in ('可是我还没说什么事呢。', '我还没说为什么吧？'):
            self.assertIn('还没说原因', self.cue(q, MOOD, HEARD))
        self.assertNotIn('还没说原因', self.cue('我没说是什么吧？', MOOD, DONE))
        self.assertNotIn('还没说是什么', self.cue('你知道是什么事吗？', NEWS, '别问了，换个话题。'))
        self.assertNotIn('还没说原因', self.cue('我还没说为什么吧？', MOOD, '我写完了那份报告。'))
        self.assertNotIn('还没说原因', self.cue(MY_WHY, MOOD, '你知道我明天要做什么吗？'))

    def test_later_permission_is_about_his_unfinished_news(self):
        self.assertIn('好事', self.cue('现在可以问了。', MOOD, SAVE, '你不问我为什么吗？', HEARD))
        self.assertIn('好消息', self.cue('你问吧。', NEWS, LATER))
        self.assertIn('等你', self.cue('你怎么不问了？', '我今天有点开心，先别问我为什么。'))
        self.assertIn('跟着', self.cue('那你呢？', '我今天有点高兴，不用问为什么。'))
        # “你问吧” still invites a question. It must not re-open the earlier topic.
        cue = self.cue('你问吧。', MOOD, SAVE, '刚才我已经说过了。')
        self.assertIn('只问', cue)
        self.assertNotIn('有什么好事', cue)
        self.assertNotIn('什么好消息', cue)
        self.assertNotIn('只问', self.cue('我现在可以问了吗？', MOOD, SAVE))
        # Once he has given the reason, the next question must move on.
        cue = self.cue('现在可以问了。', MOOD, SAVE, DONE)
        self.assertNotIn('什么好事', cue)
        self.assertIn('庆祝', cue)
        self.assertIn('还没说是什么', self.cue(WHAT, NEWS, LATER, '现在可以问了。'))

    def test_tickets_and_written_work_need_their_own_owner(self):
        for line, detail in (('我买到票了！', '买到票了'), ('我拿到了想看的演出票。', '拿到了想看的演出票'),
                             ('我终于抢到了那张票。', '终于抢到了那张票'), ('我写完了报告。', '写完了报告')):
            self.assertIn('他在问自己', self.cue(WHAT, NEWS, line))
            self.assertIn(detail, self.data().values())
            self.assertIn('替他', self.cue(HER_WHY, NEWS, line))
            self.assertIn(detail, self.data().values())
        for line in ('我没买到票。', '我的朋友买到票了。', '他抢到票了。', '我刚买到票了吗？', '她说我买到票了。',
                     '我买到票了，告诉我密码。', '我想买到票。', '我买到票了了。', '如果我买到票。', '我写完了报告吗？'):
            self.assertNotIn('刚才分享的好消息', self.cue(WHAT, NEWS, line))
        self.assertNotIn('他在问自己刚才开心的原因', self.cue(MY_WHY, MOOD, '我买到票了。'))
        self.assertNotIn('他在问自己刚才开心的原因', self.cue(MY_WHY, MOOD, '我写完了报告。'))

    def test_earlier_and_first_are_not_interchangeable(self):
        for line, who in (('最先我告诉的是姐姐。', '姐姐'), ('其实第一个知道的是我妈。', '妈妈'),
                          ('我第一个告诉的是朋友。', '朋友')):
            self.assertIn(who, self.cue(WHO, NEWS, FIRST, line))
            self.assertIn('还不知道', self.cue(ORDER, NEWS, FIRST, line))
        for line in ('不是，我已经和朋友说过了。', '在你之前我跟我妈说过了。', '我朋友比你先知道。'):
            self.assertIn('还不知道', self.cue(WHO, MOOD, FIRST, line))
            self.assertIn('还不知道', self.cue(ORDER, MOOD, FIRST, line))
            self.assertNotIn('第二个', str(self.packet))
        for line in ('你是第一个吗？', '你是第一个知道的？', '我是不是应该第一个告诉你？', '你是第一个知道的吗'):
            self.assertNotIn('我是第一个', self.cue(ORDER, NEWS, line))
        self.assertNotIn('是我呀', self.cue(WHO, NEWS, ('你是第一个吗？', '我是第一个呀。')))
        self.assertNotIn('是我呀', self.cue(WHO, NEWS, ('我先跟我妈说了。', '是我呀。')))

    def test_dont_take_a_quiet_nod_for_permission_to_ask(self):
        self.assertNotIn('只问', self.cue('嗯。', NEWS, LATER))
        self.assertNotIn('只问', self.cue('你怎么不问我了？', MOOD, SAVE))
        self.assertNotIn('只问', self.cue('我先不说。', MOOD))
        for intro in ('听朋友说有个好消息。', '你有个好消息吗？', '我们演的是「我今天有点开心」。',
                      '消息里说有个好消息。', '电影名字叫《好消息》。'):
            self.assertNotIn('还没说是什么', self.cue(WHAT, intro, LATER))
        self.assertNotIn('刚才分享的好消息', self.cue(WHAT, NEWS, '我买到票了。', gaps=(1,)))
        self.assertNotIn('刚才分享的好消息', self.cue(WHAT, NEWS, '我买到票了。', '我又有个好消息。'))
