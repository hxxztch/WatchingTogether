"""Only the writer can supply the duration of their piece."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import DONE, MOOD, MY_WHY, NEWS
from test_ai_finished_report import LENGTH, OWNER, REVIEW, SEEN, TIRED
from test_ai_news_without_preface import FINISHED


NOT_YET = (LENGTH, '我还不知道呢。')
THREE = ('我整整写了三天。', '原来写了三天。')
TWO = ('我写那份报告用了两个小时。', '原来是两个小时呀。')
CHANGED = ('我记错了，是两天。', '原来是两天呀。')
DURATION = '写完这份作品的用时'


class WritingTime(Exchange):
    def expect_duration(self, question, history, value, **kw):
        cue = self.cue(question, *history, **kw)
        self.assertNotIn('没说写了多久', cue)
        self.assertNotIn(value, cue)
        self.assertEqual(self.data(), {DURATION: value})

    def test_finally_gives_no_duration_but_a_later_turn_can_supply_one(self):
        for path in ((FINISHED,), (MOOD, DONE), (NEWS, FINISHED), ('我终于把那份报告写完了。',)):
            self.assertIn('没说写了多久', self.cue(LENGTH, *path))
            for told, value in ((THREE, '三天'), (TWO, '两个小时'), ('我写了整整半小时。', '半小时')):
                with self.subTest(opening=path[0], told=told):
                    self.assertIn('用时', self.cue(told[0] if isinstance(told, tuple) else told, *path, NOT_YET))
                    self.short()
                    h = (*path, NOT_YET, told)
                    self.expect_duration(LENGTH, h, value)
                    self.expect_duration('我写报告用了多长时间？', h, value, preview=False)
                    self.assertIn('是你呀', self.cue(OWNER, *h))
                    self.assertIn('没看到内容', self.cue(REVIEW, *h))
                    self.assertIn('没说', self.cue(TIRED, *h))
        self.cue(MY_WHY, MOOD, DONE, THREE, LENGTH)
        self.assertEqual(tuple(self.data().values()), ('终于写完了那份报告',))

    def test_corrections_replace_just_the_time_and_need_a_prior_value(self):
        for change in (CHANGED, '我写了两天。', '不对，是两天。', '不是三天，是两天。'):
            h = (FINISHED, THREE, LENGTH, change)
            self.expect_duration('那我用了多久？', h, '两天')
            self.assertNotIn('三天', str(self.packet))
            self.assertIn('只听', self.cue(SEEN, *h))
        for h in ((FINISHED, CHANGED), (FINISHED, THREE, '不是四天，是两天。'),
                  (FINISHED, THREE, '不对，没那么久。'), (FINISHED, THREE, '其实没写完。')):
            self.cue(LENGTH, *h)
            self.assertNotIn(DURATION, str(self.packet))

    def test_she_knows_the_time_because_he_told_her(self):
        h = (FINISHED, NOT_YET, THREE)
        cue = self.cue('你怎么知道我写了多久？', *h)
        self.assertIn('他自己告诉', cue)
        self.assertIn('你刚才', cue)
        self.assertNotIn('不知道', cue)
        self.short()
        self.assertIn('不知道', self.cue('你怎么知道我写了多久？', FINISHED))

    def test_short_source_question_follows_the_recognizable_duration_she_echoed(self):
        for before in ('你说三天。', '你说你写了三天。', '原来整整写了三天。', '你说的是三天呀。'):
            h = (FINISHED, THREE, (LENGTH, before))
            for q in ('你怎么知道的？', '你是怎么知道的？'):
                cue = self.cue(q, *h)
                self.assertIn('他自己告诉', cue)
                self.assertIn('你刚才', cue)
                self.short()
                self.expect_duration(LENGTH, (*h, q, CHANGED), '两天')
        for reply in ('我猜三天。', '你说三天？', '“你说三天。”', '你说两天。', '我用了三天。',
                      '你说三天，我觉得两天。'):
            self.assertNotIn('他自己告诉', self.cue('你怎么知道的？', FINISHED, THREE, (LENGTH, reply)))
        for h in ((FINISHED,), (FINISHED, (LENGTH, '你说三天。')),
                  (FINISHED, THREE, ('谁写的？', '是你呀。'))):
            self.assertNotIn('他自己告诉', self.cue('你怎么知道的？', *h))

    def test_source_is_an_answer_to_him_not_a_request_to_tell_her(self):
        h = (FINISHED, THREE, (LENGTH, '你说三天。'))
        for question in ('你怎么知道我写了多久？', '你怎么知道的？'):
            cue = self.cue(question, *h)
            self.assertIn('你刚才告诉我的', cue)
            self.assertNotIn('提到“告诉我”', cue)
            self.short()

    def test_amounts_are_retained_as_spoken(self):
        for amount in ('十分钟', '一个半小时', '两个小时', '半天', '两天半', '12天', '三周', '二十分钟'):
            self.expect_duration(LENGTH, (FINISHED, '我写了' + amount + '。'), amount)
        for bad in ('三三天', '0天', '3天以后', '三天吧', '三天就写完了'):
            self.cue(LENGTH, FINISHED, '我写了' + bad + '。')
            self.assertNotIn(DURATION, str(self.packet))

    def test_numbers_in_guesses_questions_quotes_and_other_work_do_not_count(self):
        for line in ('我写了三天？', '我写了三天吗？', '我还没写满三天。', '我想用两天。', '朋友写了三天。',
                     '我写论文用了三天。', '“我写了三天”', '我读了三天。', '她说我写了三天。', '用了三天就能写好吗？',
                     '我写了三天。你只说四天。', '我写了三天还是四天？', '下次只用三天。'):
            self.cue(LENGTH, FINISHED, line)
            self.assertNotIn(DURATION, str(self.packet), line)
        self.assertIn('没说写了多久', self.cue(LENGTH, (FINISHED[0], '我猜你写了三天。')))
        self.cue('我写论文用了多久？', FINISHED, THREE)
        self.assertNotIn(DURATION, str(self.packet))

    def test_duration_cannot_cross_a_gap_a_new_subject_or_a_script(self):
        for path in ((THREE,), ('我刚读完报告。', THREE), (FINISHED, THREE, '换个话题吧。'),
                     (FINISHED, THREE, '我写完了论文。'), ('我们来对戏。', FINISHED, THREE),
                     ('我刚买到票了。', THREE), (FINISHED, THREE, '这是我写的开头。')):
            self.cue(LENGTH, *path)
            self.assertNotIn(DURATION, str(self.packet))
        for kw in ({'gaps': (1,)}, {'flag': (1, 'local_reference')}, {'adjacent': False}):
            self.cue(LENGTH, FINISHED, THREE, **kw)
            self.assertNotIn(DURATION, str(self.packet))
