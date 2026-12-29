"""Ticket details come from the speaker, never from a guess or the question."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import FIRST, MOOD, NEWS, WHAT
from test_ai_news_details import TICKET


PLAY = ('我抢到了两张话剧票。', '演唱会？')
COUNT = '我说我抢到了几张票？'


class GettingATicket(Exchange):
    def test_count_does_not_come_from_a_couple_of_people_or_an_old_guess(self):
        for line in (TICKET, ('我买到了想看的演出票。', '两张？'), '我抢到了那张话剧票。'):
            for q in ('几张？', '我买了几张？', '我说过几张吗？', COUNT):
                cue = self.cue(q, NEWS, line)
                self.assertIn('没说几张', cue)
                self.assertNotIn('两张', str(self.packet))
                self.short()
        for line, number in ((PLAY, '两张'), ('我买到一张票了！', '一张'), ('我抢到了三张电影票。', '三张')):
            for q in ('几张？', '多少张？', '我说过是几张吗？'):
                self.assertIn(number, self.cue(q, NEWS, line, FIRST))
                self.short()
        self.assertIn('两张', self.cue(COUNT, NEWS, PLAY))
        self.assertNotIn('三张', self.cue('我买了几张？', NEWS, '我抢到了三张电影票。'))
        for line in ('我没抢到两张票。', '我抢到了两张票？', '我朋友买到两张票了。', '我买到了一张两张票。', '他说我买到了两张电影票。'):
            self.assertNotIn('只说“你说的是两张', self.cue('几张？', NEWS, line))
        self.assertNotIn('两张', self.cue('几张？', NEWS, PLAY, '接着聊电影吧。'))
        self.assertNotIn('两张', self.cue('几张？', NEWS, PLAY, gaps=(1,)))

    def test_a_number_says_nothing_about_who_else_was_there(self):
        h = (NEWS, PLAY, COUNT)
        for q in ('谁抢到的？', '谁抢到票了？', '是你抢到的吗？'):
            self.assertIn('是你呀', self.cue(q, *h))
            self.assertNotIn('演唱会', str(self.packet))
            self.short()
        self.assertIn('我没有', self.cue('你也买到了？', *h))
        self.assertIn('你说的是话剧票', self.cue('我说过是电影票吗？', *h))
        self.assertIn('你说的是话剧票', self.cue('我抢到什么票了？', *h))
        self.assertIn('还没说', self.cue('我说过是电影票吗？', NEWS, TICKET))
        self.assertIn('还没说', self.cue('什么票？', NEWS, '我买到了两张票。', '几张？'))
        self.assertNotIn('是你呀', self.cue('谁抢到的？', NEWS, TICKET))
        self.assertNotIn('我没有', self.cue('你也买到了？', NEWS))
        self.cue(WHAT, *h)
        self.assertIn('抢到了两张话剧票', self.data().values())

    def test_explicit_no_guessing_is_not_a_riddle(self):
        for q in ('先别猜。', '别猜啦。', '你能不能别猜？', '别猜了。'):
            self.assertIn('不猜', self.cue(q, NEWS))
            self.short()
            self.assertIn('还没说是什么', self.cue(WHAT, NEWS, q))
            self.assertNotIn('不猜', self.cue(q, NEWS, '换个话题。'))
        for q in ('猜猜是什么？', '你猜。', '要猜吗？', '你别猜错了。'):
            self.assertNotIn('我不猜', self.cue(q, MOOD))

    def test_an_invitation_to_listen_does_not_ask_her_to_press_for_details(self):
        h = (NEWS, '先不告诉你。')
        for q in ('我可以讲了。', '想说了。', '我现在想说了。', '我可以告诉你了。'):
            cue = self.cue(q, *h)
            self.assertIn('我听着', cue)
            self.assertNotIn('只问', cue)
            self.short()
            self.assertNotIn('我听着', self.cue(q, NEWS, TICKET))
        self.assertNotIn('我听着', self.cue('我可以讲了？', *h))
        self.assertIn('等你', self.cue('你就不想知道吗？', *h))
        self.assertIn('等你', self.cue('你真的不问了？', *h))
