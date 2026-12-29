"""Only respond to facts actually available in the exchange."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import DONE, FIRST, HEARD, MOOD, NEWS, ORDER, WHO, WITH_FRIEND
from test_ai_news_details import TICKET
from test_ai_good_news_tickets import PLAY
from test_ai_joy_followups import MORE


LESSON = ('因为我终于背完了那篇很长的课文。', '真厉害。')
ACK = ('那你呢？', '我替你高兴，终于背完了那篇课文。')
RANK = '你是第一个知道的人吗？'
FRIEND = '我先告诉了朋友。'


class ListeningForTheExactThing(Exchange):
    def test_her_own_recent_reaction_must_match_the_finished_action_and_object(self):
        for item, reply in ((LESSON, ACK[1]), (LESSON, '我替你开心，终于背完了那篇很长的课文。'),
                            (DONE, '我替你高兴，终于写完了那份报告。'), (DONE, '我替你高兴，报告写完啦！')):
            self.assertIn('击掌', self.cue(MORE, MOOD, item, ('你呢？', reply)))
            self.short()
        for reply in ('我替你高兴，终于写完了那篇课文。', '我替你开心，终于背完了那篇课文。', '我替你高兴，终于写完了那份报告吗？',
                      '我替你高兴，终于写完了那份报告，能休息了。', '我替你高兴，终于写完了那份作文。'):
            self.assertNotIn('击掌', self.cue(MORE, MOOD, DONE, ('那你呢？', reply)))

    def test_only_a_declared_order_sets_a_number(self):
        for position in ('第二个', '第三个', '第四个'):
            for h in ((NEWS,), (NEWS, FIRST), (NEWS, WITH_FRIEND)):
                told = '你是' + position + '知道的人。'
                self.assertIn(position, self.cue(ORDER, *h, told))
                self.assertIn('不是第一个', self.cue(RANK, *h, told))
                self.assertIn(position, self.cue('那你是第二个吗？', *h, told))
                self.assertIn('第一个', self.cue(ORDER, *h, told, FIRST))
            self.assertIn('朋友', self.cue(WHO, NEWS, WITH_FRIEND, told))
            self.assertIn('还不知道', self.cue(WHO, NEWS, told))
        self.assertIn('第二个', self.cue(ORDER, NEWS, '你是第二个。'))
        self.assertIn('还不知道', self.cue(ORDER, NEWS, '你是第二个？'))
        self.assertIn('还不知道', self.cue(ORDER, NEWS, '你是第二个知道的人吗？'))
        self.assertIn('不是第一个', self.cue(RANK, NEWS, FIRST, FRIEND))
        self.assertIn('还不知道', self.cue(ORDER, NEWS, FIRST, FRIEND))
        self.assertIn('第一个', self.cue(ORDER, NEWS, '你是第一个知道的人。'))
        self.assertNotIn('第二个', self.cue(ORDER, NEWS, '我是第二个。'))
        self.assertNotIn('第二个', self.cue(ORDER, NEWS, '你是第二个。', '等等，不对。'))

    def test_a_mismatched_verb_cannot_establish_an_extra_ticket(self):
        self.assertIn('还没说', self.cue('谁抢到的？', NEWS, TICKET))
        self.assertIn('没说买', self.cue('我买了几张？', NEWS, PLAY))
        for q in ('你怎么知道是什么票的？', '你怎么知道我抢到什么票？'):
            self.assertIn('你刚才', self.cue(q, NEWS, PLAY))
            self.assertIn('还没说', self.cue(q, NEWS, TICKET))
        for q in ('你怎么不问我是什么票呢？', '你不想知道是什么票吗？'):
            self.assertIn('话剧票', self.cue(q, NEWS, PLAY))
            self.assertNotIn('话剧票', self.cue(q, NEWS, TICKET))
        self.assertNotIn('没说买', self.cue('我买了几张？', NEWS, '我买了两张画。'))
        self.assertIn('是你呀', self.cue('谁抢到的？', NEWS, PLAY))
        self.assertIn('你说的是两张', self.cue('几张？', NEWS, PLAY, '谁抢到的？'))

    def test_his_reason_is_not_silently_imported_from_an_unconnected_fact(self):
        self.assertIn('只提到', self.cue('我还没说为什么吧？', MOOD, '我写完了那份报告。'))
        self.assertIn('写完了那份报告', self.data().values())
        self.assertIn('还没说原因', self.cue('我告诉过你为什么吗？', MOOD, '我写完了那份报告。'))
        self.assertIn('他在问自己', self.cue('我告诉过你为什么吗？', MOOD, DONE, HEARD))
        self.assertIn('终于写完了那份报告', self.data().values())
        self.assertNotIn('还没说原因', self.cue('你知道我为什么开心吗？', MOOD, DONE))
