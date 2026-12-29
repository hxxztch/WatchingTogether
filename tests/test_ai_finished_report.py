"""Finishing a piece of writing is not evidence of its content, duration or quality."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import DONE, HEARD, MOOD, MY_WHY, NEWS, WHO
from test_ai_news_details import TICKET
from test_ai_joy_followups import FINISHED, RELIEF


REVIEW = '我写的怎么样？'
SEEN = '你看过我的报告吗？'
LENGTH = '我写了多久？'
TIRED = '我有说过我累吗？'
OWNER = '谁写的？'
FACT = '终于写完了那份报告'


class TheWorkItself(Exchange):
    def test_only_knowing_its_finished_is_not_a_review(self):
        for h in ((MOOD, DONE), (NEWS, DONE), (MOOD, DONE, FINISHED, RELIEF)):
            for q in (REVIEW, '我写得怎么样？', '你觉得我的报告写得好不好？', '我那份报告写得怎么样？'):
                cue = self.cue(q, *h)
                self.assertIn('没看到内容', cue)
                self.assertNotIn('很棒', cue)
                self.short()
            for q in (SEEN, '你读过我写的报告吗？', '你见过那份报告吗？', '你看过吗？'):
                self.assertIn('只听', self.cue(q, *h))
                self.assertNotIn('好看', self.packet[-1]['content'])
                self.short()
            self.assertIn('愿意', self.cue('那你要看吗？', *h, REVIEW))
            self.assertIn('愿意', self.cue('我可以给你看看。', *h))
        self.assertNotIn('没看到内容', self.cue('你觉得我的论文写得怎么样？', MOOD, DONE))
        self.assertNotIn('只听说', self.cue('你看过这部电影吗？', MOOD, DONE))
        for line in ('我想写完那份报告。', '我朋友写完了报告。', '我没写完报告。', '我终于读完了一本书。', TICKET):
            self.assertNotIn('没看到内容', self.cue(REVIEW, NEWS, line))
        for line in ('你等一下，我发给你。', '换个话题吧。', '这里是开头，今天我看见一只猫。', '其实没写完。'):
            self.assertNotIn('没看到内容', self.cue(REVIEW, MOOD, DONE, line))

    def test_explicit_words_still_matter_when_an_author_is_known(self):
        for item in ('报告', '作文', '文章', '论文'):
            h = (MOOD, '因为我终于写完了那篇' + item + '。', HEARD)
            for q in (OWNER, '是你写的吗？', '那篇' + item + '是谁写的？'):
                self.assertIn('是你呀', self.cue(q, *h))
                self.short()
            self.assertIn('没看到内容', self.cue('我那篇' + item + '写得怎么样？', *h))
            self.assertIn('只听', self.cue('你读过我那篇' + item + '吗？', *h))
            self.assertIn('没说', self.cue(LENGTH, *h))
            self.assertNotIn('是你呀', self.cue('那篇小说是谁写的？', *h))
        for q in (OWNER, REVIEW, LENGTH):
            self.assertNotIn('没看到内容', self.cue(q, MOOD, DONE, gaps=(1,)))
            self.assertNotIn('是你呀', self.cue(q, MOOD, DONE, flag=(1, 'local_reference')))
        self.assertNotIn('是你呀', self.cue(OWNER, MOOD, '因为我终于背完了那篇课文。', HEARD))
        self.assertNotIn('是你呀', self.cue(OWNER, MOOD, '我最后没能写完那份报告。'))

    def test_finally_does_not_tell_her_the_cost_in_hours_or_sleep(self):
        h = (MOOD, DONE, FINISHED, RELIEF)
        for q in (LENGTH, '你怎么知道我写了多久？', '你知道我用了几天吗？', '我写报告用了多长时间？'):
            self.assertIn('没说写了多久', self.cue(q, *h))
            self.short()
        for q in (TIRED, '我说过我累吗？', '我有说过我很累吗？', '我说过我熬夜了吗？'):
            self.assertIn('没说', self.cue(q, *h))
            self.assertNotIn('辛苦', self.packet[-1]['content'])
            self.short()
        self.assertNotIn('没说写了多久', self.cue(LENGTH, MOOD, DONE, '我整整写了三天。'))
        self.assertNotIn('没说写了多久', self.cue('你怎么知道我写了两天？', MOOD, DONE))
        self.assertNotIn('没说', self.cue(TIRED, MOOD, DONE, '我真的累坏了。'))
        self.assertIn('是你呀', self.cue(OWNER, *h, TIRED, LENGTH, REVIEW))
        self.cue(MY_WHY, *h, TIRED, LENGTH, REVIEW, OWNER)
        self.assertIn(FACT, self.data().values())

    def test_what_she_heard_and_what_caused_the_mood_are_distinct(self):
        for q in ('我告诉过你为什么吗？', '我说过是什么事吗？', '那你知道是什么事吗？'):
            self.assertIn('他在问自己', self.cue(q, MOOD, DONE, HEARD))
            self.assertIn(FACT, self.data().values())
        self.assertIn('还没说原因', self.cue('我告诉过你为什么吗？', MOOD, DONE[0][2:]))
        self.assertIn('还没说原因', self.cue(MY_WHY, NEWS, TICKET))
        self.assertIn('还没说原因', self.cue(MY_WHY, NEWS, DONE[0][2:]))
        self.assertNotIn('还没说原因', self.cue('我昨天为什么开心？', NEWS, TICKET))
        self.assertIn('还不知道', self.cue(WHO, MOOD, DONE, REVIEW))

    def test_short_and_explicit_authorship_questions_keep_the_same_subject(self):
        h = (('我今天很开心。', '什么事这么开心？'), '先别问为什么。', '现在可以问了。', '因为我终于写完了报告。',
             REVIEW, '你看过吗？', LENGTH, '那你要看吗？')
        for q in ('是谁写的？', '是你写的吗？', '谁写的呀？', '那份报告是谁写的？', '报告是你写的吗？'):
            cue = self.cue(q, *h)
            self.assertIn('是你呀', cue)
            self.short()
            self.assertIn('他在问自己', self.cue('我今天为什么开心？', *h, q))
            self.assertIn('终于写完了报告', self.data().values())
        for q in ('那篇小说是你写的吗？', '他问是谁写的。', '是不是我朋友写的？', '是她写的吗？'):
            self.assertNotIn('是你呀', self.cue(q, *h))
