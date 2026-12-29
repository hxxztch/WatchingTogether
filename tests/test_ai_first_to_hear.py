"""The wish to tell her first is not a receipt or a promise of exclusivity."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import (DONE, FIRST, HER_WHY, INTEND, MOOD, MY_WHY, NEWS, ORDER, WHAT, WHO,
                                WITH_FRIEND)


class ThoughtOfYou(Exchange):
    def test_a_wish_can_make_her_smile_without_establishing_the_order(self):
        for line in (INTEND[0], '刚写完我就想告诉你。', '我一写完就想告诉你。', '我就想先告诉你。'):
            path = (MOOD, DONE)
            self.assertIn('想到你', self.cue(line, *path))
            self.short()
            self.assertIn('想到你', self.cue(HER_WHY, *path, line))
            self.assertNotIn('我是第一个', str(self.packet))
            self.short()
            self.assertIn('还不知道', self.cue(WHO, *path, line))
            self.assertIn('还不知道', self.cue(ORDER, *path, line))
            self.short()

    def test_first_only_after_he_says_who_was_told(self):
        for h in ((FIRST,), ('你是第一个知道的。',), ('这事我先告诉了你。',), (INTEND, '嗯，你是第一个。'),
                  (INTEND, '嗯。'), (('我想先告诉你。', '真的吗？'), '我是先跟你说的。')):
            path = (MOOD, DONE, *h)
            self.assertIn('第一个', self.cue(HER_WHY, *path))
            self.assertNotIn('报告', str(self.packet))
            self.short()
            self.assertIn('第一个', self.cue(ORDER, *path))
            self.assertIn('我', self.cue(WHO, *path))
            self.assertNotIn('还不知道', str(self.packet))
            self.short()
            self.assertIn('他', self.cue(MY_WHY, *path))
            self.assertIn('终于写完了那份报告', self.data().values())

    def test_an_unrelated_yes_cannot_set_a_rank(self):
        for prior in (('我想第一个告诉你。', '有空了吗？'), ('我想第一个告诉你。', '我也是第一个想吃饭的。'),
                      ('我想先告诉你。', '我是最后一个吧？'), ('我想先告诉你。', '我是第一个吗？真的吗？')):
            cue = self.cue(ORDER, MOOD, prior, '嗯。')
            self.assertNotIn('我是第一个', cue)
        self.assertNotIn('我是第一个', self.cue(ORDER, MOOD, INTEND, '嗯？'))
        self.assertNotIn('我是第一个', self.cue(ORDER, MOOD, INTEND, '我朋友是第一个。'))
        self.assertNotIn('我是第一个', self.cue(ORDER, MOOD, INTEND, '嗯。', gaps=(2,)))

    def test_being_first_is_not_being_the_only_one(self):
        for h in ((MOOD, FIRST), (NEWS, FIRST), (MOOD, DONE, FIRST)):
            self.assertIn('其他人', self.cue('那还有谁知道？', *h))
            self.assertNotIn('只有我', str(self.packet))
            self.short()
            self.assertIn('第一个', self.cue('你也开心吗？', *h))
        self.assertIn('还没说是什么', self.cue(WHAT, NEWS, FIRST))
        self.assertNotIn('报告', str(self.packet))

    def test_a_later_correction_beats_her_delight_at_being_first(self):
        for named, who in ((WITH_FRIEND, '朋友'), ('我先跟我妈说了。', '妈妈'), ('其实我最先告诉了姐姐。', '姐姐')):
            h = (MOOD, DONE, FIRST, named)
            self.assertIn(who, self.cue(WHO, *h))
            self.short()
            self.assertIn('还不知道', self.cue(ORDER, *h))
            self.assertNotIn('第二个', str(self.packet))
            self.assertNotIn('第一个', self.cue(HER_WHY, *h))
            self.assertIn('终于写完了那份报告', self.data().values())
        for line in ('我只是想第一个告诉你。', '不是，你不是第一个。'):
            h = (MOOD, FIRST, line)
            self.assertNotIn('我是第一个', self.cue(ORDER, *h))
            self.assertIn('还不知道', self.cue(WHO, *h))

    def test_no_stale_answer_after_a_gap_rehearsal_or_changed_subject(self):
        for x in ('换个话题。', '我想讲别的了。', '其实我没写完。', '我又有个好消息。'):
            self.assertNotIn('我是第一个', self.cue(ORDER, MOOD, DONE, FIRST, x))
        for flag in (dict(gaps=(2,)), dict(flag=(2, 'local_reference')), dict(flag=(1, 'web_search'))):
            self.assertNotIn('我是第一个', self.cue(ORDER, MOOD, DONE, FIRST, **flag))
        for h in ((FIRST,), ('我们来对戏。', MOOD, FIRST), ('他有个好消息。', FIRST), (NEWS, '你是第一个吗？')):
            self.assertNotIn('我是第一个', self.cue(ORDER, *h))
        for q in ('我第一个任务是什么？', '我第一个告诉了你吗，还是我朋友？', '我第一次听到的歌叫什么？'):
            self.assertNotIn('我是第一个', self.cue(q, MOOD, FIRST))
