"""Follow what the two people actually said, including what remains unknown."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import (DONE, FIRST, HEARD, INTEND, MOOD, MY_WHY, NEWS, ORDER, SAVE,
                                WITH_FRIEND)


class JoyFollowup(Exchange):
    def test_a_short_why_can_follow_the_words_she_actually_used(self):
        for said in ('我也跟着开心起来啦', '我也跟着开心起来了！', '我也跟着高兴起来了。', '听你这么说，我也开心起来啦。'):
            self.assertIn('跟着', self.cue('为什么？', MOOD, ('那你呢？', said)))
            self.short()
        for said in ('他也跟着开心起来啦。', '我没有跟着开心起来。', '我也跟着开心起来了吗？', '有人跟我说“我也跟着开心起来啦”。',
                     '你一开心，我也跟着开心，才怪。', '写着我也跟着开心起来啦。'):
            self.assertNotIn('你开心我也开心', self.cue('为什么？', MOOD, ('那你呢？', said)))
        self.assertIn('替他', self.cue('为什么？', MOOD, DONE, ('那你呢？', '我替你高兴，报告终于写完了。')))
        self.assertNotIn('替他', self.cue('为什么？', MOOD, DONE, ('那你呢？', '我替你高兴，报告写完了吧？')))
        self.assertNotIn('替他', self.cue('为什么？', MOOD, DONE, ('那你呢？', '我替你高兴，买到票了！')))
        for said in ('我好高兴你能想到我。', '我很高兴你能想到我呀。'):
            self.assertIn('想到你', self.cue('为什么？', MOOD, (INTEND[0], said)))
        self.assertIn('好奇', self.cue('为什么？', ('我今天有点开心。', '真的吗？啥事这么开心？分享一下呗！')))

    def test_not_first_can_be_known_without_knowing_which_number(self):
        for x in (WITH_FRIEND, '在你之前我跟我妈说过了。', '你不是第一个。', '我朋友比你先知道。'):
            for q in ('你是第一个吗？', '你是第一个知道的吗？', '你是不是第一个听到这个消息的？'):
                self.assertIn('不是第一个', self.cue(q, MOOD, FIRST, x))
                self.assertNotIn('第二个', str(self.packet))
                self.short()
            self.assertIn('还不知道', self.cue(ORDER, MOOD, FIRST, x))
            self.short()
        self.assertIn('还不知道', self.cue('你是第一个吗？', MOOD, INTEND))
        self.assertNotIn('不是第一个', self.cue('你是第一个吗？', MOOD, FIRST, '我只是想第一个告诉你。'))
        self.assertIn('我是第一个', self.cue('你是第一个知道的吗？', MOOD, FIRST))
        for q in ('第一个知道的是谁？', '谁先知道的？', '第一个听到的人是谁？'):
            self.assertIn('是我呀', self.cue(q, MOOD, FIRST))
            self.assertIn('朋友', self.cue(q, MOOD, WITH_FRIEND))

    def test_she_does_not_mind_hearing_the_news_later(self):
        for q in ('你会介意吗？', '你会生气吗？', '你会不会不开心？', '你会不高兴吗？', '你会失望吗？', '别不开心啊。'):
            self.assertIn('不介意', self.cue(q, MOOD, FIRST, WITH_FRIEND))
            self.short()
            self.assertNotIn('不介意', self.cue(q, MOOD, FIRST))
            self.assertNotIn('不介意', self.cue(q, MOOD, FIRST, WITH_FRIEND, '我们换个话题。'))
        self.assertIn('替他', self.cue('那你还开心吗？', MOOD, DONE, FIRST, WITH_FRIEND, '你会介意吗？'))
        self.assertNotIn('第一个', str(self.packet))
        self.assertIn('终于写完了那份报告', self.data().values())

    def test_being_the_first_to_know_does_not_tell_you_about_the_rest(self):
        for q in ('那你是唯一知道的人吗？', '我只告诉过你吗？', '我告诉别人了吗？', '还有别人知道吗？'):
            self.assertIn('其他人', self.cue(q, NEWS, FIRST))
            self.short()
        for q in ('还有谁知道？', '那还有谁知道？', '别人也知道了吗？'):
            self.assertIn('朋友', self.cue(q, NEWS, FIRST, WITH_FRIEND))
            self.assertNotIn('只有', self.packet[-1]['content'])
        self.assertNotIn('其他人我就不知道', self.cue('还有谁知道？', NEWS, FIRST, '我只告诉了你。'))

    def test_how_she_knows_his_mood_and_why_he_is_happy_are_different(self):
        for q in ('你怎么知道我开心？', '你怎么知道我今天开心？', '你怎么知道我很高兴？', '你怎么知道的？'):
            self.assertIn('亲口', self.cue(q, MOOD, HEARD))
            self.short()
        self.assertIn('还没说原因', self.cue(MY_WHY, MOOD, HEARD, '你怎么知道我开心？'))
        self.assertNotIn('亲口', self.cue('你怎么知道我今天开心？', '我很开心。'))
        self.assertNotIn('他亲口跟你说', self.cue('你怎么知道我开心？', NEWS))
        self.assertNotIn('他亲口跟你说', self.cue('你怎么知道我开心？', '她说我开心。'))
        self.assertNotIn('他亲口跟你说', self.cue('你怎么知道的？', MOOD, '我先告诉了朋友。'))
        self.assertNotIn('他亲口跟你说', self.cue('你怎么知道的？', MOOD, HEARD, flag=(0, 'local_reference')))

    def test_happiness_as_a_gift_gets_a_different_answer(self):
        previous = [MOOD, ('那你呢？', '我也跟着开心起来了。'), ('为什么？', '你开心我也开心呀。')]
        share = '我就是想让你也开心一下。'
        self.assertIn('传给你', self.cue(share, *previous))
        for q in ('那你开心了吗？', '那你现在开心了吗？', '我让你开心了吗？'):
            self.assertIn('如愿', self.cue(q, *previous, share))
            self.assertNotIn('我也跟着开心起来啦', self.packet[-1]['content'])
            self.short()
            self.assertNotIn('如愿', self.cue(q, *previous, '我就想和你说一声。'))
        self.assertIn('跟着', self.cue('就因为我开心吗？', MOOD, HEARD))
        self.assertNotIn('跟着', self.cue('就因为我开心吗？', MOOD, ('那你呢？', '我不知道。')))
        self.assertIn('跟着', self.cue('你还会替我高兴吗？', MOOD, SAVE))
