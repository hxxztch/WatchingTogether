"""When the listener changes pieces, keep the writer and the duration with the right work."""
from test_ai_speaking_turns import Exchange
from test_ai_finished_report import LENGTH, OWNER, REVIEW
from test_ai_shared_joy import DONE, FIRST, MOOD, MY_WHY, ORDER
from test_ai_news_without_preface import FINISHED
from test_ai_writing_time import DURATION, THREE


ESSAY = ('我总算把这篇作文写完了。', '写完啦，隔空击掌！')
REPORT = ('你看过那份报告吗？', '哪一份呀？')


class AnotherPiece(Exchange):
    def test_a_named_switch_cannot_borrow_facts_from_the_first_work(self):
        for line in (REPORT[0], '你觉得论文写得怎么样？', '那我的报告呢？', '我写论文用了多久？',
                     '那份报告是谁写的？'):
            cue = self.cue(line, ESSAY, THREE)
            self.assertIn('另一份', cue)
            self.assertNotRegex(cue, '是你呀|没看到内容|你只听他说写完|三天')
            self.short()
            for q in (OWNER, '我说过是谁写的？', REVIEW, LENGTH, '你看过吗？'):
                cue = self.cue(q, ESSAY, THREE, line)
                self.assertIn('另一份', cue)
                self.assertNotIn('是你呀', cue)
                self.short()

    def test_an_unknown_duration_has_no_number_or_encouragement_to_estimate(self):
        for path in ((ESSAY,), (ESSAY, THREE), (ESSAY, THREE, REPORT)):
            cue = self.cue('我写报告用了多久？', *path)
            self.assertIn('这份我还不知道', cue)
            self.assertNotRegex(cue, '三天|开头|猜')
            self.short()

    def test_return_by_name_and_keep_only_the_original_duration(self):
        h = (ESSAY, THREE, REPORT, OWNER)
        self.assertIn('是你呀', self.cue('那篇作文是谁写的？', *h))
        self.expect_time(h)
        self.expect_time((*h, '你读过这篇作文吗？'))
        self.assertIn('只听', self.cue('你读过作文吗？', *h))
        self.cue(LENGTH, *h, '写了两天。')
        self.assertNotIn(DURATION, str(self.packet))
        self.cue('我写作文用了多久？', *h, '换个话题吧。')
        self.assertNotIn(DURATION, str(self.packet))

    def expect_time(self, h):
        self.cue('我写作文用了多久？', *h)
        self.assertEqual(self.data(), {DURATION: '三天'})

    def test_naming_the_old_piece_also_restores_short_questions(self):
        h = (ESSAY, THREE, REPORT)
        for q in ('谁写完报告了？', '是你写完的吗？'):
            self.assertIn('另一份', self.cue(q, *h))
        self.assertIn('是你呀', self.cue('谁写完作文了？', *h))
        self.assertIn('是你呀', self.cue(OWNER, *h, '谁写完作文了？'))
        self.cue('你还记得我写了多久吗？', *h, '你读过这篇作文吗？')
        self.assertEqual(self.data(), {DURATION: '三天'})

    def test_switching_works_ends_the_earlier_mood_and_first_listener_questions(self):
        for turn in ('谁写完了论文？', '那篇作文是谁写的？'):
            h = (MOOD, DONE, FIRST, turn, '那份报告是谁写的？')
            self.assertIn('是你呀', self.cue(OWNER, *h))
            self.assertNotIn('我是第一个', self.cue(ORDER, *h))
            self.assertNotIn('开心的原因', self.cue(MY_WHY, *h))

    def test_changed_subject_cannot_take_the_time_for_a_previous_piece(self):
        for h in ((FINISHED, THREE, '我写文章用了五天。'), (ESSAY, THREE, '换个话题吧。', REPORT),
                  ('我们来对戏。', ESSAY, REPORT), ('我还没写完作文。', REPORT)):
            self.cue(LENGTH, *h)
            self.assertNotIn(DURATION, str(self.packet))
            self.assertNotIn('另一份', self.packet[-1]['content'])
        self.assertNotIn('另一份', self.cue('你读过那份报告吗？', ESSAY, gaps=(1,)))
        self.assertNotIn('另一份', self.cue('你看过电影吗？', ESSAY))
