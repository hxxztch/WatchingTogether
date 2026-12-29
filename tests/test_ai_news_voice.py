"""Let the model phrase a reaction, without handing it an entire line."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import FIRST, HEARD, INTEND, LATER, MOOD, NEWS, WITH_FRIEND
from test_ai_news_details import QUIET, TICKET
from test_ai_news_guess import GUESS, WRONG


class RoomToReact(Exchange):
    def test_he_has_only_announced_the_news(self):
        for h in ((), (QUIET,), (MOOD,), (NEWS, TICKET)):
            cue = self.cue('我有个好消息。', *h)
            self.assertIn('还没说具体', cue)
            self.assertIn('想听', cue)
            self.assertIn('字', cue)
            for word in ('猜他', '夸他', '快说', '问他', '票', '成绩'):
                self.assertNotIn(word, cue)
            self.short()

    def test_no_supplied_line_when_she_is_just_reacting(self):
        for question, history, meaning in (
                ('那你呢？', (MOOD,), '跟着'), ('为什么？', (MOOD, HEARD), '跟着'),
                ('我就是想让你也开心一下。', (MOOD,), '传给你'),
                ('你怎么不问我了？', (NEWS, LATER), '等你'),
                ('我可以讲了。', (NEWS, LATER), '我听着'),
                ('先别猜。', (NEWS,), '不猜'),
                (INTEND[0], (MOOD,), '想到你'), (FIRST[0], (MOOD,), '我是第一个'),
                ('你会失望吗？', (NEWS, WITH_FRIEND), '不介意'),
                (TICKET[0], (NEWS,), '票到手'),
                ('为什么这么猜？', (NEWS, GUESS), '随口猜'),
                ('那你猜对了吗？', (NEWS, GUESS, WRONG), '没猜中')):
            with self.subTest(question=question):
                cue = self.cue(question, *history)
                self.assertIn(meaning, cue)
                self.assertNotRegex(cue, r'(?:只说|只答|只感叹|直接说)[“「]')
                self.short()

    def test_the_source_of_a_ticket_is_what_he_just_told_her(self):
        source = '你怎么知道的？'
        for path in ((TICKET,), ('我买到电影票了。',), (TICKET, '什么票？', '是话剧票。'),
                     (TICKET, '两张话剧票。')):
            self.assertIn('刚才告诉', self.cue(source, NEWS, *path))
            self.short()
            self.assertNotIn('刚才告诉', self.cue(source, NEWS, *path, '换个话题吧。'))
        self.assertNotIn('刚才告诉', self.cue(source, NEWS, TICKET, gaps=(1,)))
        self.assertNotIn('刚才告诉', self.cue(source, NEWS, '我买到电影票了吗？'))
        self.assertNotIn('刚才告诉', self.cue(source, NEWS, '我没买到票。'))
        self.assertNotIn('刚才告诉', self.cue(source, NEWS, TICKET, ('什么票？', '我还不知道。')))
        self.assertIn('随口猜', self.cue(source, NEWS, GUESS))

    def test_she_can_explain_being_thought_of_without_claiming_to_be_first(self):
        for line in ('被你想起，真开心呀！', '被你想起，真的超开心的！', '我好高兴你能想到我。', '被你想起，真甜啊。'):
            h = (MOOD, (INTEND[0], line))
            for q in ('为什么？', '那你为什么开心？'):
                cue = self.cue(q, *h)
                self.assertIn('分享', cue)
                self.assertNotIn('我是第一个', cue)
                self.assertNotEqual(cue, self.cue(INTEND[0], MOOD))
                self.short()
            self.assertIn('还不知道', self.cue('你是第几个知道的？', *h, '为什么？'))
            self.assertNotIn('想到你', self.cue('为什么？', *h, gaps=(1,)))
        for reply in ('被你想起，真开心吗？', '我朋友说被你想起真开心。', '“被你想起，真开心！”'):
            self.assertNotIn('想到你', self.cue('为什么？', MOOD, (INTEND[0], reply)))
        self.assertNotIn('想到你', self.cue('为什么？', MOOD, ('那你呢？', '被你想起，真开心。')))

    def test_an_opening_can_include_a_request_to_wait(self):
        for q in ('我有个好消息，先别问。', '我有个好消息，先不告诉你。', '我有个好消息，不用问我。'):
            for h in ((), (QUIET,), (MOOD,)):
                cue = self.cue(q, *h)
                self.assertIn('愿意等', cue)
                self.assertNotIn('只问', cue)
                self.assertNotIn('等他开心', cue)
                self.short()
        self.assertNotIn('愿意等', self.cue('我有个好消息，先别问。', '我们来对戏。'))
        self.assertNotIn('愿意等', self.cue('我有个好消息，先别问。', '先让我讲完。'))
        self.assertNotIn('愿意等', self.cue('她有个好消息，先别问。'))

    def test_ending_a_tease_hands_the_floor_back_to_him(self):
        cue = self.cue('好了，不逗你了。', NEWS, ('那我偏不告诉你。', '我等你说。'))
        self.assertIn('我听着', cue)
        self.assertIn('开头', cue)
        self.assertNotIn('只问', cue)
        self.short()
        self.assertNotIn('我听着', self.cue('不逗你了。', NEWS, TICKET))
        for q in ('我现在可以说了。', '我可以讲了。'):
            cue = self.cue(q, NEWS, '先别猜。')
            self.assertIn('我听着', cue)
            self.assertIn('开头', cue)
            self.short()

    def test_a_miss_does_not_invite_a_judgement(self):
        for q in ('猜错了。', '又猜错了。', '还是不对。'):
            cue = self.cue(q, NEWS, GUESS)
            self.assertIn('没猜中', cue)
            self.assertIn('就停', cue)
            self.short()

    def test_questions_about_evidence_cannot_prompt_another_guess(self):
        direct = self.cue('为什么这么猜？', NEWS, GUESS)
        for q in ('你听出来的吗？', '你怎么看出来的？', '你怎么知道的？', '你怎么猜到的？'):
            cue = self.cue(q, NEWS, GUESS)
            self.assertNotEqual(direct, cue)
            self.assertIn('随口猜', cue)
            self.assertNotIn('开头', cue)
            self.assertNotIn('我随口猜你', cue)
            self.short()
        self.assertIn('哎呀”开头', self.cue('猜错啦！', NEWS, GUESS))

    def test_the_speaker_is_the_one_sharing_the_news_with_her(self):
        for reply in ('被你想起，真舒服啊。', '被你想起，我开心得想跳起来！', '被你想起，真的超开心的！'):
            for q in ('为什么？', '你为什么开心？'):
                cue = self.cue(q, MOOD, (INTEND[0], reply))
                self.assertIn('想到我', cue)
                self.assertIn('分享', cue)
                self.assertNotIn('你愿意听我', cue)
                self.short()
        self.assertNotIn('想到我', self.cue('为什么？', MOOD, (INTEND[0], '被你想起，真舒服吗？')))

    def test_getting_tickets_is_not_the_day_of_the_show(self):
        for q in ('我买到票了。', '我抢到了两张话剧票。', '我买到电影票了。'):
            cue = self.cue(q, NEWS)
            self.assertIn('票到手', cue)
            self.assertIn('欢呼', cue)
            self.assertNotIn('去看', cue)
            self.short()
        self.assertNotIn('欢呼', self.cue('我没买到票。', NEWS))

    def test_a_ticket_supplement_only_echoes_the_provided_detail(self):
        for line in ('是话剧票。', '两张话剧票。', '两张。'):
            cue = self.cue(line, NEWS, TICKET)
            self.assertIn('票', cue)
            self.assertIn('重复', cue)
            for word in ('一起', '邀请', '空闲', '电影票'):
                self.assertNotIn(word, str(self.packet))
            self.short()
