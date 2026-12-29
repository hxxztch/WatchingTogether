"""React to a result without adding another story to it."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import NEWS
from test_ai_news_guess import GUESS, RIGHT, WRONG, SCORE
from test_ai_news_retries import SECOND


class ResultReactions(Exchange):
    def test_a_miss_belongs_to_her_even_when_revisiting_one_round(self):
        for q, history in (('你猜错了。', (NEWS, GUESS)),
                           (SCORE, (NEWS, GUESS, WRONG)),
                           ('第一次猜对了吗？', (NEWS, GUESS, SECOND, RIGHT))):
            cue = self.cue(q, *history)
            self.assertIn('自己没猜中', cue)
            self.assertNotIn('猜错”开头', cue)
            self.assertNotIn('再猜', cue)
            self.short()
        self.assertIn('猜中了', self.cue('第二次猜对了吗？', NEWS, GUESS, SECOND, RIGHT))
        self.assertIn('还没揭晓', self.cue(SCORE, NEWS, GUESS))
        self.assertNotIn('没猜中', self.cue('你猜错了吗？', NEWS, GUESS))

    def test_celebrate_finishing_the_piece_without_reading_or_grading_it(self):
        for q in ('我终于写完了那份报告。', '我总算写完论文了！', '我终于把那篇作文写完了。'):
            for preview in (True, False):
                cue = self.cue(q, preview=preview)
                self.assertIn('击掌', cue)
                self.assertNotRegex(cue, '坚持|不容易|扎实|一口气')
                self.short()
                h = (q, '写完啦，来击掌！')
                self.assertIn('没看到内容', self.cue('你看过吗？', h, preview=preview))
                self.assertIn('多久我还不知道', self.cue('我写了多久？', h, preview=preview))
                self.assertIn('是你呀', self.cue('谁写的？', h, preview=preview))

    def test_a_finished_piece_is_not_evidence_of_effort_or_a_good_mood(self):
        for line in ('我写完了报告。', '我写完文章了。', '我刚把那份报告写完了。'):
            cue = self.cue(line)
            self.assertIn('写完', cue)
            self.assertNotRegex(cue, '击掌|坚持|不容易|终于|辛苦|他很开心')
            self.assertIn('还没读到', self.cue('我写得怎么样？', (line, '写完啦。')))
            self.assertNotIn('替他', self.cue('那你呢？', (line, '写完啦。')))

    def test_waiting_or_acting_keeps_the_report_out_of_their_own_lives(self):
        line = '我终于把那份报告写完了。'
        for h in (('先听我说完。', '嗯。'), ('我们来对戏。', '来呀。')):
            self.assertNotIn('击掌', self.cue(line, h))
            self.assertNotIn('没看到内容', self.cue('你读过吗？', h, (line, '写完啦。')))
        self.assertIn('我在听', self.cue(line, ('先听我说完。', '嗯。')))

    def test_neither_a_question_nor_another_writer_finishes_his_work(self):
        for line in ('我终于写完报告了吗？', '我没把报告写完。', '我终于把报告写完了吗？',
                     '我朋友终于写完了报告。', '我说“我终于写完报告了！”', '我终于把报告写完了才怪。',
                     '我终于读完报告了。', '我终于写完报告了以后呢？', '我终于写完了作业。'):
            self.assertNotIn('击掌', self.cue(line))
            self.assertNotIn('没看到内容', self.cue('你读过吗？', line))
