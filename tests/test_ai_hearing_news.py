"""Specific replies without ratings of unseen work, invented listeners or venues."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import DONE, FIRST, HER_WHY, LATER, MOOD, NEWS, ORDER, WHO, WITH_FRIEND
from test_ai_news_details import TICKET


class HearingTheDetails(Exchange):
    def test_answer_the_completed_thing_once_without_grading_it(self):
        for line in (DONE[0], '我终于背完了那篇很长的课文。', '因为我把一道纠结了两天的题做出来了。'):
            for path in ((MOOD,), (NEWS, LATER), (MOOD, '现在可以问了。')):
                cue = self.cue(line, *path)
                self.assertIn('真心夸他', cue)
                self.assertIn('刚做到的事', cue)
                self.assertNotIn('比你', cue)
                self.short()
        for line in ('我把那道题……', '我朋友终于写完了那份报告。', '我终于写完了那份报告？', '我还没写完那份报告。'):
            self.assertNotIn('刚做到的事', self.cue(line, MOOD))
        self.assertNotIn('刚做到的事', self.cue(DONE[0], '你很开心。'))
        self.assertNotIn('刚做到的事', self.cue(DONE[0], MOOD, '算了，换个话题吧。'))

    def test_her_own_reaction_to_finally_is_tied_to_his_exact_word(self):
        for q in (HER_WHY, '你又为什么高兴？', '为什么？'):
            for reply in ('我替你高兴，报告终于写完了。', '我替你高兴，终于写完了。'):
                cue = self.cue(q, MOOD, DONE, ('那你呢？', reply))
                self.assertIn('替他', cue)
                self.assertIn('听你说', cue)
                self.assertIn('终于写完了那份报告', self.data().values())
        for line in ('因为我写完了那份报告。', '因为我刚写完了报告。', '因为我总算写完了报告。'):
            self.assertNotIn('听你说', self.cue(HER_WHY, MOOD, line, ('那你呢？', '我替你高兴，终于写完了。')))
        self.assertNotIn('听你说', self.cue(HER_WHY, MOOD, DONE, FIRST))
        self.assertNotIn('替他', self.cue('为什么？', MOOD, DONE, ('那你呢？', '我替你高兴，终于背完了。')))

    def test_what_kind_of_ticket_and_the_pleasure_of_getting_it(self):
        for q in ('你知道是什么票吗？', '你知道我买到的是什么票吗？', '我说过是什么票吗？'):
            self.assertIn('还没说', self.cue(q, NEWS, TICKET))
            self.assertNotIn('电影票', str(self.packet))
            self.short()
            self.assertIn('演出票', self.cue(q, NEWS, '我抢到了想看的演出票。'))
        for q in ('那你呢？', '你也开心吗？', HER_WHY):
            cue = self.cue(q, NEWS, TICKET)
            self.assertIn('票到手', cue)
            self.assertNotIn('终于', cue)
            self.assertIn('买到票了', self.data().values())
        self.assertIn('票到手', self.cue(TICKET[0], NEWS))
        self.assertNotIn('票到手', self.cue('是朋友抢到票了。', NEWS))
        self.assertNotIn('票到手', self.cue('我没买到票。', NEWS))

    def test_overwriting_her_rank_keeps_a_named_earlier_person(self):
        for earlier, who in ((WITH_FRIEND, '朋友'), ('我先跟室友说了。', '室友'), ('我先告诉我妈了。', '妈妈')):
            for later in ([], ['那你不是第一个了。'], ['你不是第一个。']):
                h = (NEWS, FIRST, earlier, *later)
                self.assertIn(who, self.cue(WHO, *h))
                self.assertIn('你' + who + '也知道', self.cue('还有谁知道？', *h))
                self.assertIn('还不知道', self.cue(ORDER, *h))
                self.assertIn('不是第一个', self.cue('你是第一个吗？', *h))
                self.assertIn('是我', self.cue(WHO, *h, FIRST))
        for earlier in ('你不是第一个。', '那你不是第一个了。'):
            self.assertIn('还不知道', self.cue(WHO, MOOD, FIRST, earlier))
            self.assertNotIn('你别人', self.cue('还有谁知道？', MOOD, FIRST, earlier))
            self.assertIn('还不知道', self.cue(ORDER, MOOD, FIRST, earlier))
        self.assertNotIn('不是第一个', self.cue('你是第一个吗？', MOOD, FIRST, '那你不是第一个了？'))
        self.assertNotIn('朋友', self.cue(WHO, MOOD, WITH_FRIEND, '我刚才说错了。'))

    def test_questions_about_keep_silent_do_not_grant_permission(self):
        for q in ('你还真不问了？', '你怎么还真不问了？', '你真不问了？'):
            self.assertIn('等你', self.cue(q, NEWS, LATER))
            self.assertNotIn('只问', self.packet[-1]['content'])
            self.short()
        self.assertNotIn('等你', self.cue('你真不问了？', NEWS, LATER, '现在可以问了。'))
        for reply in ('什么事这么开心？', '什么事让你这么开心？'):
            self.assertIn('好奇', self.cue('为什么？', (MOOD[0], reply)))
        self.assertIn('什么事', self.cue(MOOD[0]))
