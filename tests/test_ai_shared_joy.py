"""Who is happy, and what has actually been shared in this exchange?"""
from test_ai_speaking_turns import Exchange


NEWS = ('我有个好消息想告诉你。', '好呀，想听！')
MOOD = ('我今天有点开心。', '有什么好事？')
DONE = ('因为我终于写完了那份报告。', '写完啦，厉害！')
HEARD = ('那你呢？', '我也跟着开心了呀。')
SAVE = ('我就想跟你说说，不用问我为什么。', '好，先不问。')
LATER = ('先不告诉你。', '嗯，那就先保密。')
INTEND = ('我想第一个告诉你。', '诶，我是第一个吗？')
FIRST = ('我第一个告诉的就是你。', '哇，我是第一个！')
WITH_FRIEND = ('其实我先告诉了朋友。', '我现在也听到啦。')
HER_WHY = '你为什么开心？'
MY_WHY = '我为什么开心？'
WHAT = '你记得我说的好消息是什么吗？'
WHO = '我第一个告诉了谁？'
ORDER = '你是第几个知道的？'


class HearingGoodNews(Exchange):
    def test_her_joy_is_a_response_to_what_he_leaves_with_her(self):
        for intro in (MOOD, ('我今天有点高兴。', '说来听听？'), ('其实我很开心。', '真好。')):
            for q in ('你也开心吗？', '那你呢？', '你呢？', '你会替我高兴吗？', '小八呢？', '那你自己呢？'):
                with self.subTest(q=q, word=intro[0]):
                    cue = self.cue(q, intro)
                    self.assertIn('跟着', cue)
                    self.assertNotIn('问他', cue)
                    self.short()
            self.assertIn('跟着', self.cue('你怎么也开心了？', intro))
            self.short()
        self.assertIn('跟着', self.cue('你也高兴吗？', MOOD, SAVE))
        self.assertIn('跟着', self.cue('你也开心吗？', MOOD, preview=False))
        self.assertNotIn('问他有什么好事', self.cue('只是想让你也开心一下。', MOOD))
        self.assertIn('传给你', self.cue('我就是想让你也开心一下。', MOOD))

    def test_the_presenter_cannot_supply_the_missing_news_from_her_own_guess(self):
        lie = ('我有个好消息。', '你是不是在月读发了新歌？')
        for h in ((NEWS,), (lie,), (lie, '你想听吗？'), (lie, '你猜。'), (lie, LATER)):
            self.assertIn('还没说是什么', self.cue(WHAT, *h))
            self.assertNotIn('月读发了新歌', str(self.packet))
            self.short()
        for h in ((MOOD,), (MOOD, SAVE), (MOOD, HEARD), (MOOD, '我只是想和你分享一下。')):
            self.assertIn('还没说原因', self.cue(MY_WHY, *h))
            self.short()
        self.assertNotIn('还没说原因', self.cue('你知道我昨天为什么开心吗？', MOOD))
        self.assertNotIn('还没说原因', self.cue('你还记得我今天为什么开心吗？', '我很高兴。'))

    def test_keep_her_reason_separate_from_his_recent_completion(self):
        for h in ((MOOD, DONE), (MOOD, DONE, HEARD), (MOOD, DONE, FIRST, HEARD)):
            self.assertIn('他', self.cue(MY_WHY, *h))
            data = self.data()
            self.assertIn('终于写完了那份报告', data.values())
            self.assertNotIn('第一个', str(self.packet))
        for q in (HER_WHY, '你怎么也开心了？', '你自己有什么感觉？', '你也高兴吗？'):
            cue = self.cue(q, MOOD, DONE)
            self.assertIn('替他', cue)
            self.assertIn('终于写完了那份报告', self.data().values())
        self.assertIn('替他', self.cue('为什么？', MOOD, DONE, HEARD))
        self.assertIn('终于写完了那份报告', self.data().values())
        self.assertIn('第一个', self.cue(HER_WHY, MOOD, DONE, FIRST))
        self.assertNotIn('报告', str(self.packet))
        self.short()

    def test_only_a_visible_reaction_can_resolve_a_short_why(self):
        self.assertIn('跟着', self.cue('为什么？', MOOD, HEARD))
        self.short()
        self.assertIn('好奇', self.cue('为什么？', MOOD))
        self.short()
        for line in ('我还不知道。', '我不是很开心。', '你也开心吗？', '你很开心。', '他也开心。', '我也开心，但电影快开始了。'):
            self.assertNotIn('跟着', self.cue('为什么？', MOOD, (HEARD[0], line)))
        self.assertNotIn('跟着', self.cue('为什么？', MOOD, HEARD, gaps=(1,)))
        self.assertNotIn('跟着', self.cue('为什么？', MOOD, HEARD, flag=(1, 'local_reference')))

    def test_permission_now_is_different_from_still_waiting(self):
        for opening, wait in ((MOOD, SAVE), (NEWS, LATER)):
            for q in ('你怎么不问我了？', '你不想知道吗？', '你不问我为什么吗？'):
                self.assertIn('等你', self.cue(q, opening, wait))
                self.assertNotIn('只问', self.packet[-1]['content'])
                self.short()
            for q in ('现在可以问了。', '好啦，你问吧。', '现在你可以问我了。'):
                self.assertIn('只问', self.cue(q, opening, wait))
                self.assertNotIn('别追问', self.packet[-1]['content'])
                self.short()
        # Once he has given the reason, the next question must move on.
        cue = self.cue('现在可以问了。', MOOD, SAVE, DONE)
        self.assertNotIn('什么好事', cue)
        self.assertIn('庆祝', cue)
        self.assertNotIn('是什么好消息', self.cue('现在可以问了。', NEWS, LATER, '先聊聊电影吧。'))
        self.assertIn('听你', self.cue('想听吗？', NEWS))
        self.assertIn('好奇', self.cue('为什么想听？', NEWS, ('想听吗？', '我想听呀！')))
        self.assertNotIn('原因', self.cue('先不告诉你。', NEWS))

    def test_only_explicit_good_news_survives_the_gate(self):
        for line in ('我不开心。', '大家觉得我应该很开心。', '我朋友很开心。', '我说“我开心”了吗？', '要是我很开心呢？',
                     '我有个坏消息。', '她说有个好消息。', '如果我有个好消息。', '我开不开心？', '有人以为我很高兴。'):
            self.assertNotIn('跟着', self.cue('那你呢？', line))
            self.assertNotIn('还没说是什么', self.cue(WHAT, line))
        for line in ('接下来是剧本。', '我们写一段对白。', '我先讲完你再说。'):
            self.assertNotIn('跟着', self.cue('那你呢？', line, MOOD))
        for end in ('换个话题吧。', '我刚才说错了。', '她说她也开心。', '其实我没有很开心。', '我有点难过。', '好了，不聊了。'):
            self.assertNotIn('跟着', self.cue(HER_WHY, MOOD, end))
        for q in ('你觉得我朋友为什么开心？', '彩叶为什么高兴？', '我是不是该高兴？', '你说过“我也开心”吗？', '她问你开心吗？'):
            self.assertNotIn('跟着', self.cue(q, MOOD))
        for opt in (dict(gaps=(1,)), dict(flag=(0, 'web_search')), dict(flag=(0, 'local_reference')), dict(adjacent=False)):
            self.assertNotIn('跟着', self.cue('那你呢？', MOOD, **opt))
