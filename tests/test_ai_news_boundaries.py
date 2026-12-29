"""A matching word alone is not permission to carry an episode across topics."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import DONE, FIRST, INTEND, LATER, MOOD, MY_WHY, NEWS, ORDER, WHAT, WHO, WITH_FRIEND
from test_ai_news_details import TICKET
from test_ai_good_news_tickets import PLAY


ONLY_TOLD = '这件事我只告诉了你。'
ALONE = '你是唯一知道的人吗？'
ELSE = '还有谁知道？'


class LocalNewsOnly(Exchange):
    def test_mismatched_objects_end_an_episode_instead_of_reviving_a_number(self):
        for line in ('几张？', '你是什么票？', '我说过是电影票吗？', '谁买到票了？', '谁抢到的？', '你也买到了？',
                     '什么票？', '我买了几张？', '谁写完了论文？', '那篇作文是谁写的？'):
            with self.subTest(line=line):
                self.assertNotIn('我是第一个', self.cue(ORDER, MOOD, DONE, FIRST, line))
                self.assertNotIn('他在问自己刚才开心的原因', self.cue(MY_WHY, MOOD, DONE, FIRST, line))
        for line in ('谁写完了论文？', '谁写完了报告？', '谁写的？', '我完成了报告。', '什么海报？', '你想看什么电影？'):
            self.assertNotIn('是我呀', self.cue(WHO, NEWS, TICKET, FIRST, line))
        for line in ('什么票？', '谁抢到的？', '你也买到了？', '几张？'):
            self.assertIn('是我呀', self.cue(WHO, NEWS, PLAY, FIRST, line))

    def test_only_telling_her_differs_from_knowing_whether_others_have_heard(self):
        for line in (ONLY_TOLD, '我只告诉了你。', '我只跟你说过。'):
            h = (NEWS, TICKET, line)
            self.assertIn('只跟你说', self.cue(line, NEWS, TICKET))
            for q in ('我告诉别人了吗？', '我只告诉过你吗？'):
                self.assertIn('只告诉了我', self.cue(q, *h))
                self.short()
            for q in (ELSE, ALONE, '还有别人知道吗？'):
                self.assertIn('只告诉了我', self.cue(q, *h))
                self.assertNotIn('只有我知道', self.packet[-1]['content'])
            self.assertIn('是我呀', self.cue(WHO, *h))
            self.assertIn('你先告诉了朋友', self.cue(WHO, *h, WITH_FRIEND))
        for line in ('你只告诉了我。', '她只告诉了你。', '我只告诉了你？', '我是说你只告诉了我。'):
            self.assertNotIn('只告诉了我', self.cue(ELSE, NEWS, line))
        self.assertNotIn('只告诉了我', self.cue(ELSE, NEWS, FIRST))
        self.assertNotIn('只告诉了我', self.cue(ELSE, NEWS, ONLY_TOLD, WITH_FRIEND))
        self.assertNotIn('只告诉了我', self.cue(ELSE, NEWS, ONLY_TOLD, '换一件事。'))

    def test_an_ambiguous_yes_cannot_overrule_an_explicit_correction(self):
        for before in ('我是第一个吗？', '诶，我是第一个吗？'):
            h = (MOOD, (INTEND[0], before), '是。')
            self.assertIn('我是第一个', self.cue(ORDER, *h))
        for before in ('我好高兴你能想到我。', '我不是第一个吗？', '我猜她是第一个。', '我是第一个，真的吗？'):
            self.assertNotIn('我是第一个', self.cue(ORDER, MOOD, (INTEND[0], before), '是。'))
        self.assertNotIn('我是第一个', self.cue(ORDER, MOOD, INTEND, ('你不是第一个。', '我是第一个吗？'), '是。'))

    def test_the_previous_news_must_not_fill_a_new_opening(self):
        for intro in ('我又有个好消息。', '我刚有个好消息想跟你说。'):
            h = (NEWS, PLAY, FIRST, intro)
            self.assertIn('还没说是什么', self.cue(WHAT, *h))
            self.assertNotIn('话剧票', str(self.packet))
            self.assertIn('还不知道', self.cue(WHO, *h))
        self.assertIn('还没说原因', self.cue(MY_WHY, MOOD, DONE, FIRST, MOOD))
        self.assertNotIn('是我呀', self.cue(WHO, MOOD, DONE, FIRST, '不聊了。'))
        # Being invited to ask is sufficient, even when there was no earlier pause.
        self.assertIn('什么好消息', self.cue('好啦，你问吧。', NEWS))
        self.assertIn('有什么好事', self.cue('你现在问吧。', MOOD))
        self.assertNotIn('什么好消息', self.cue('我可以讲了。', NEWS, LATER))
        self.assertNotIn('什么好消息', self.cue('现在可以问了。', NEWS, LATER, '我想讲另一件事。'))
