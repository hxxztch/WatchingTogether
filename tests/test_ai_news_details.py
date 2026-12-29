"""A new invitation is for this reply only. Do not turn a ticket into a film."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import DONE, HEARD, HER_WHY, LATER, MOOD, MY_WHY, NEWS, SAVE, WHAT
from app.ai_voice import for_this_turn, invites_question


QUIET = '以后聊天别总反问我。'
TICKET = ('我买到票了！', '电影票吗？')
SHOW = ('我抢到了想看的演出票。', '一场电影？')
KIND = '我说了是什么票吗？'


class PermissionForOneReply(Exchange):
    def test_one_clear_invitation_releases_the_next_question_without_changing_the_habit(self):
        habit = {'no_questions': ('no_questions', True)}
        for opener in ('现在可以问了。', '现在你可以问我了。', '好啦，你问吧。', '你现在问吧。', '你问吧。'):
            with self.subTest(opener=opener):
                self.assertTrue(invites_question(opener))
                self.assertNotIn('no_questions', for_this_turn(habit, opener))
                self.assertIn('no_questions', for_this_turn(habit, '然后呢？', previous=[opener]))
                self.assertIn('只问', self.cue(opener, QUIET, NEWS, LATER))
                self.assertIn('好消息', self.packet[-1]['content'])
                self.assertNotIn('别接问题', self.packet[-1]['content'])
                self.short()
                h = (QUIET, MOOD, SAVE, opener, DONE)
                self.assertIn('替他', self.cue(HER_WHY, *h))
                self.assertIn('别接问题', self.packet[-1]['content'])
        self.assertEqual(habit, {'no_questions': ('no_questions', True)})

    def test_quotation_report_or_question_is_not_a_change_of_instruction(self):
        for q in ('我现在可以问了。', '现在可以问了吗？', '他说现在你可以问了。', '现在可以问了？', '“你现在问吧。”',
                  '现在不可以问了。', '以后你可以问了。', '好啦，你别问了。', '如果我说现在可以问了呢？',
                  '现在可以问密码了。', '你还想知道吗？', '你怎么没问我？', '想听吗？'):
            with self.subTest(q=q):
                self.assertFalse(invites_question(q))
                self.assertNotIn('什么好消息呀', self.cue(q, QUIET, NEWS, LATER))
        self.assertNotIn('什么好消息呀', self.cue('你现在问吧。', QUIET, NEWS, LATER, gaps=(2,)))

    def test_wait_for_the_explicit_invitation(self):
        h = (NEWS, ('想听吗？', '我想听呀。'), LATER)
        for q in ('你刚才不是说想听吗？', '你还想知道吗？', '你怎么还真不问了？'):
            self.assertIn('等你', self.cue(q, *h))
            self.assertNotIn('只问', self.packet[-1]['content'])
            self.short()
        self.assertIn('好消息', self.cue('现在你可以问我了。', *h))
        self.assertNotIn('等你', self.cue('你刚才不是说想听吗？', NEWS, ('想听吗？', '我不想听。'), LATER))
        self.assertNotIn('等你', self.cue('你刚才不是说想听吗？', NEWS, ('想听吗？', '想听！'), '换个话题。'))
        self.assertIn('只问', self.cue('好啦，你问吧。', *h, '你怎么还真不问了？'))


class MoreAboutTheNews(Exchange):
    def test_once_he_explained_switch_from_the_reason_to_a_detail(self):
        for h, detail in (((MOOD, SAVE, DONE), '庆祝'), ((NEWS, LATER, TICKET), '什么票')):
            for q in ('现在可以问了。', '你问吧。'):
                cue = self.cue(q, *h)
                self.assertIn(detail, cue)
                self.assertNotIn('什么好消息', cue)
                self.assertNotIn('什么好事', cue)
                self.short()
        self.assertNotIn('什么票', self.cue('你问吧。', NEWS, LATER, SHOW))

    def test_an_offer_to_listen_does_not_grant_permission_to_relay_the_news(self):
        for q in ('你会告诉别人吗？', '你能替我告诉别人吗？', '你可以告诉别人吗？', '你已经告诉别人了吗？'):
            self.assertIn('转告', self.cue(q, NEWS, SHOW, '你是第一个知道的。'))
            self.assertNotIn('票', str(self.packet))
            self.short()
        for q in ('我要怎么告诉别人？', '我告诉别人了吗？', '你可以告诉我原因吗？'):
            self.assertNotIn('转告', self.cue(q, NEWS, SHOW))
        self.assertNotIn('转告', self.cue('你可以告诉别人吗？', '我们怎么写一封邀请信？'))


class HearingAboutTickets(Exchange):
    def test_he_bought_a_ticket_the_name_is_still_open(self):
        h = (NEWS, TICKET)
        for q in ('什么票？', '是什么票？', KIND, '我买到的是什么票？', '我没说什么票吧？', '买到什么票？'):
            self.assertIn('没说是什么票', self.cue(q, *h))
            self.assertNotIn('电影票', str(self.packet))
            self.short()
        for q in ('你知道是什么事吗？', '我说过是什么事吗？', WHAT):
            self.assertIn('好消息', self.cue(q, *h))
            self.assertIn('买到票了', self.data().values())
        self.assertIn('是你', self.cue('谁买到票了？', *h))
        self.short()
        self.assertIn('替他', self.cue('你也开心吗？', *h, KIND))
        self.assertNotIn('电影票', str(self.packet))
        self.assertIn('买到票了', self.data().values())

    def test_a_ticket_only_narrows_if_he_says_what_kind(self):
        for line, kind in ((SHOW, '演出票'), ('我拿到了一张音乐会票。', '音乐会票'), ('我买到了电影票。', '电影票'),
                           ('我终于订到两张话剧票了。', '话剧票')):
            for q in ('什么票？', KIND):
                self.assertIn(kind, self.cue(q, NEWS, line))
                self.assertNotIn('没说是什么票', self.packet[-1]['content'])
                self.short()
        for line in ('我买到票了？', '你说我抢到票了。', '是朋友抢到票了。', '我没抢到演出票。', '他说我买到票了。'):
            self.assertNotIn('没说是什么票', self.cue(KIND, NEWS, line))
        self.assertNotIn('没说是什么票', self.cue(KIND, MOOD, DONE))
        self.assertNotIn('没说是什么票', self.cue(KIND, NEWS, TICKET, gaps=(1,)))

    def test_only_an_explicit_because_answers_the_reason(self):
        h = (MOOD, ('因为我买到票了！', '哪部电影？'))
        self.assertIn('他在问自己', self.cue(MY_WHY, *h))
        self.assertIn('买到票了', self.data().values())
        self.assertNotIn('电影', self.packet[-1]['content'])
        self.assertIn('没说是什么票', self.cue(KIND, *h))
        self.assertIn('替他', self.cue('那你呢？', *h))
        self.assertIn('买到票了', self.data().values())
        self.assertIn('还没说原因', self.cue(MY_WHY, MOOD, TICKET))
        self.assertIn('还没说原因', self.cue(MY_WHY, MOOD, '我写完了报告。'))
        self.assertNotIn('刚才开心的原因', self.cue(MY_WHY, MOOD, '因为我朋友买到票了。'))
        self.assertNotIn('他在问自己', self.cue(MY_WHY, MOOD, '因为我买到票了吗？'))

    def test_he_has_already_explained_but_she_does_not_take_credit(self):
        h = (MOOD, DONE, HEARD)
        self.assertIn('是你', self.cue('谁写完了报告？', *h))
        self.assertIn('是你', self.cue('是你写完的吗？', *h))
        self.assertNotIn('是你', self.cue('谁写完了作文？', *h))
        self.assertIn('替你', self.cue('你替谁高兴？', *h))
        self.assertNotIn('是你', self.cue('谁写完了报告？', MOOD, '我朋友写完了那份报告。'))
        self.assertNotIn('是你', self.cue('是你写完的吗？', NEWS, TICKET))
        self.assertNotIn('是你', self.cue('谁写完了报告？', *h, '这事先不说了。'))
