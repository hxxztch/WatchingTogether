"""Listening, waiting and teasing without pushing him to reveal his news."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import FIRST, INTEND, LATER, MOOD, NEWS, WHAT, WITH_FRIEND
from test_ai_news_details import QUIET, TICKET


WAIT = ('我有个好消息，先别问。', '嗯，我等你说。')
WANT = ('你想听吗？', '想呀，我等你说。')
TEASE = ('那我偏不告诉你。', '好呀，我等得起。')
BACK = ('好了，不逗你了。', '嗯，我听着。')
REMIND = '你刚才不是说想听吗？'
ANGRY = '你生气了吗？'
PROUD = '你还挺得意的？'


class StillListening(Exchange):
    def test_an_opening_has_not_yet_disclosed_an_achievement(self):
        for line in (NEWS[0], '我有个好消息。', '我又有一个好消息。'):
            for path in ((), (QUIET,), (NEWS, TICKET)):
                cue = self.cue(line, *path)
                self.assertIn('想听', cue)
                self.assertNotIn('只问', cue)
                self.assertNotIn('票', cue)
                self.short()
        for line in ('她有个好消息。', '我有个好消息吗？', '台词是“我有个好消息”。', '我有个好消息，先别问。'):
            self.assertNotIn('还没说具体', self.cue(line))
        self.assertNotIn('还没说具体', self.cue('我有个好消息。', '我们来对戏。'))
        self.assertNotIn('还没说具体', self.cue('我有个好消息。', '先让我讲完。'))

    def test_a_short_willing_reply_is_still_willing_during_the_wait(self):
        for reply in (WANT[1], '想呀，等你说。', '我想听，我等你说。'):
            h = (WAIT, (WANT[0], reply))
            self.assertIn('等你', self.cue(REMIND, *h))
            self.assertIn('等你', self.cue('那你为什么不问？', *h))
            self.assertIn('我听着', self.cue('我可以讲了。', *h, REMIND, '那你为什么不问？'))
            self.assertIn('还没说是什么', self.cue(WHAT, *h))
            self.short()
        for reply in ('我不想听，我等你说。', '她想听。', '想知道吗？', '“想呀，我等你说。”'):
            self.assertNotIn('等你', self.cue(REMIND, WAIT, (WANT[0], reply)))
        self.assertNotIn('等你', self.cue(REMIND, WAIT, WANT, gaps=(1,)))

    def test_teasing_does_not_invite_guessing_or_an_accusation(self):
        for h in ((NEWS,), (MOOD,), (NEWS, WANT), (QUIET, NEWS)):
            self.assertIn('等', self.cue(TEASE[0], *h))
            self.assertNotIn('只问', self.packet[-1]['content'])
            self.assertIn('没生气', self.cue(ANGRY, *h, TEASE))
            self.assertIn('我听着', self.cue(BACK[0], *h, TEASE, ANGRY))
            self.assertIn('票到手', self.cue(TICKET[0], *h, TEASE, ANGRY, BACK))
            self.short()
        self.assertNotIn('没生气', self.cue(ANGRY, NEWS, TEASE, '聊点别的吧。'))
        self.assertNotIn('我听着', self.cue(BACK[0], NEWS, TICKET))
        self.assertNotIn('没生气', self.cue(ANGRY, NEWS, '我朋友说偏不告诉你。'))
        self.assertNotIn('没生气', self.cue(ANGRY, NEWS, TEASE, gaps=(1,)))

    def test_a_little_pride_requires_being_first(self):
        for h in ((NEWS, FIRST), (MOOD, INTEND, FIRST)):
            self.assertIn('得意', self.cue(PROUD, *h))
            self.assertIn('还没说', self.cue('我刚才说了是什么事吗？', *h, PROUD))
            self.short()
        for h in ((NEWS,), (NEWS, INTEND), (NEWS, FIRST, WITH_FRIEND), (NEWS, FIRST, '换个话题。')):
            self.assertNotIn('得意', self.cue(PROUD, *h))
        self.assertNotIn('得意', self.cue('他说你挺得意的。', NEWS, FIRST))
        self.assertNotIn('得意', self.cue(PROUD, NEWS, FIRST, flag=(1, 'web_search')))
        self.assertNotIn('得意', self.cue(PROUD, NEWS, LATER))

    def test_naming_the_news_in_reply_to_her_question(self):
        h = (NEWS, FIRST, PROUD, '我刚才说了是什么事吗？', ('你问吧。', '什么好消息呀？'))
        line = '是我终于写完了那份报告。'
        self.assertIn('真心夸他', self.cue(line, *h))
        self.assertIn('还不知道', self.cue('那你知道我写了多久吗？', *h, line))
        self.cue(WHAT, *h, line)
        self.assertIn('终于写完了那份报告', self.data().values())
        for other in ('是我朋友写完了报告。', '是我写完了报告？', '是你写完了报告。', '是我没写完报告。'):
            self.assertNotIn('真心夸他', self.cue(other, *h))
            self.assertNotIn('他在问自己刚才分享', self.cue(WHAT, *h, other))

    def test_inviting_her_to_a_show_cannot_create_a_physical_plan(self):
        for ticket in (TICKET, '我买到电影票了。', '我抢到了两张话剧票。'):
            self.assertIn('想听', self.cue('你想去吗？', NEWS, ticket))
            self.assertNotIn('陪你去', self.packet[-1]['content'])
            self.short()
        self.assertNotIn('回来讲', self.cue('你想去吗？', NEWS, '我朋友买到电影票了。'))
        self.assertNotIn('回来讲', self.cue('你想去吗？', NEWS, TICKET, '明天去公园。'))
