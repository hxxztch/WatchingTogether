"""Being pleased to hear from someone does not establish past activities or promises."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import DONE, FIRST, HEARD, INTEND, LATER, MOOD, NEWS, ORDER, WHAT, WHO, WITH_FRIEND
from test_ai_news_details import TICKET
from test_ai_joy_followups import CAUGHT, FINISHED


class BeyondTheFirstReaction(Exchange):
    def test_the_present_exchange_can_supply_her_own_high_point(self):
        for q in ('你自己今天有什么开心的事？', '你也有好消息吗？', '你有什么好消息？', '你最近有什么开心的事吗？'):
            for h in ((MOOD, CAUGHT), (MOOD, DONE, FINISHED), (NEWS, TICKET, FIRST)):
                cue = self.cue(q, *h)
                self.assertIn('刚才', cue)
                self.assertIn('愿意', cue)
                self.short()
            self.assertNotIn('刚才', self.cue(q, MOOD, CAUGHT, '换个话题吧。'))
        for q in ('除了替我高兴呢？', '你就没有自己的感受吗？', '我是问你自己。', '你就只会替我高兴呀？'):
            self.assertIn('愿意', self.cue(q, MOOD, CAUGHT))
            self.assertNotIn('击掌', self.packet[-1]['content'])
        self.assertNotIn('愿意跟你说', self.cue('她有什么好消息？', MOOD, HEARD))
        self.assertNotIn('愿意跟你说', self.cue('昨天你有什么好消息？', MOOD, HEARD))
        self.assertNotIn('愿意跟你说', self.cue('你也有好消息吗？', MOOD, CAUGHT, gaps=(1,)))
        self.assertNotIn('愿意跟你说', self.cue('你也有好消息吗？', '她说她很开心。'))

    def test_surprise_is_not_a_license_to_make_up_sights_or_sounds(self):
        for q in ('你是说我吗？', '真的吗？', '哪里开心了？', '你跟着开心什么呀？'):
            self.assertIn('跟着', self.cue(q, MOOD, CAUGHT))
            self.short()
            self.assertNotIn('跟着', self.cue(q, MOOD, ('那你呢？', '她很开心。')))
            self.assertNotIn('跟着', self.cue(q, MOOD, CAUGHT, '这样啊。'))
        self.assertNotIn('跟着', self.cue('真的吗？', MOOD, DONE))
        self.assertNotIn('跟着', self.cue('真的吗？', MOOD, WITH_FRIEND))

    def test_unsaid_is_not_a_denial_and_a_wish_does_not_cancel_a_named_friend(self):
        for q in ('我是说想。', '我说的是想。', '只是想，没说已经告诉你了。'):
            for h in ((NEWS, FIRST), (MOOD, INTEND), (MOOD, INTEND, FIRST)):
                self.assertIn('想', self.cue(q, *h))
                self.assertIn('还不知道', self.cue(WHO, *h, q))
                self.assertIn('还不知道', self.cue('你是第一个吗？', *h, q))
                self.assertIn('想到你', self.cue('你为什么开心？', *h, q))
        for q in ('我没说你是第一个。', '我可没说你是第一个。'):
            self.assertIn('没说', self.cue(q, NEWS, FIRST))
            self.assertIn('还不知道', self.cue(ORDER, NEWS, FIRST, q))
            self.assertNotIn('不是第一个', self.cue('你是第一个吗？', NEWS, FIRST, q))
            self.assertNotIn('想到你', self.cue('你为什么开心？', NEWS, FIRST, q))
        for q in ('我只是想第一个告诉你。', '我本来想先告诉你的。'):
            self.assertIn('朋友', self.cue(WHO, NEWS, FIRST, WITH_FRIEND, q))
            self.assertIn('不是第一个', self.cue('你是第一个吗？', NEWS, WITH_FRIEND, q))
        self.assertIn('还不知道', self.cue('那你是第二个吗？', NEWS, WITH_FRIEND))
        self.assertNotIn('想到你', self.cue('你为什么开心？', NEWS, '我说的是想。'))

    def test_her_own_answer_cannot_create_a_delivery_or_secrecy_guarantee(self):
        for q in ('你会说出去吗？', '你要跟彩叶说吗？', '你可以告诉别人吗？', '你会告诉别人吗？'):
            cue = self.cue(q, NEWS, LATER)
            self.assertIn('没法替你传话', cue)
            self.assertNotIn('已经告诉', cue)
            self.short()
        for q in ('你别告诉彩叶。', '不能告诉别人哦。', '能不能别告诉别人？', '这是我们俩的秘密。', '别告诉别人。'):
            cue = self.cue(q, NEWS, LATER)
            self.assertIn('不转告', cue)
            self.assertNotIn('记住', cue)
            self.assertNotIn('只有我', cue)
            self.short()
            self.assertIn('还没说是什么', self.cue(WHAT, NEWS, LATER, q))
            self.assertNotIn('不转告', self.cue(q, NEWS, LATER, '不聊这个了。'))
        for q in ('我该告诉朋友吗？', '你觉得要告诉别人吗？', '我会说出去吗？', '我有没有告诉别人？'):
            self.assertNotIn('没法替你传话', self.cue(q, NEWS, LATER))
