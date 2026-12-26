"""A paper draft is not a performance. The listener can leave a line open."""
from test_ai_episode_pacts import Exchange


BOAT = '我把刚才那张废纸折成船了。'
HALF = '这张纸背面其实是我写了一半的歌词。'
WORRY = '我写的又不好。'
RHYME = '最后那个韵一直押不上。'
OK = '唱起来好像还行。'
NOT_SENT = '我还没唱给你听呢。'
WHO = '刚才说唱起来还行的是谁？'
WHOLE = '我写的是整首吗？'
PAPER = '我把那半张纸又摊开了。'
BLANK = '不如就把没押上的那句先空着。'
BLOCK = '你写东西卡住了也会这样吗？'
PAUSE = '今晚先不填了。'
VERSE = (BOAT, HALF, WORRY, RHYME)
DRAFT = (*VERSE, OK, NOT_SENT)
LATER = (*DRAFT, WHO, WHOLE, PAPER, BLANK)
OWNER = '谁写了纸上的歌词？'
HEARD = '你刚才听过吗？'


class HalfASong(Exchange):
    def test_what_is_on_the_paper(self):
        for q, previous, clue in ((HALF, (BOAT,), '他写了一半'), (WORRY, (HALF,), '对自己没信心'),
                                  (RHYME, VERSE[:3], '卡在押韵'), (OWNER, VERSE, '听众自己写'),
                                  ('哪儿卡住了？', VERSE, '卡在押韵'), (WHOLE, VERSE, '只写到一半'),
                                  ('我写完了没有？', VERSE, '只写到一半')):
            with self.subTest(q=q):
                self.assertIn(clue, self.cue(q, *previous))
                self.precise()
        self.assertIn('还没提歌名', self.cue('那首歌叫什么？', HALF, RHYME, OK))

    def test_not_a_review_or_an_audio_clip(self):
        self.assertIn('他自己觉得', self.cue(OK, *VERSE))
        self.assertIn('你没听到', self.cue(NOT_SENT, *VERSE, OK))
        self.assertIn('听众自己说', self.cue(WHO, *VERSE, (OK, '小八觉得挺好。'), NOT_SENT))
        for q in (HEARD, '我唱给你听了吗？', '现在你觉得我唱得好吗？'):
            self.assertIn('你没听到', self.cue(q, *DRAFT))
            self.precise()
        self.assertNotIn('听众自己说', self.cue(WHO, *VERSE, NOT_SENT))
        self.assertNotIn('听众自己说', self.cue(WHO, *VERSE, '同桌说唱起来还行。'))
        self.assertNotIn('听众自己说', self.cue(WHO, *VERSE, '唱起来还行吗？'))

    def test_leave_a_space_and_change_point_of_view(self):
        self.assertIn('又把纸摊开了', self.cue(PAPER, *DRAFT, WHO, WHOLE))
        self.assertIn('先留白', self.cue(BLANK, *LATER[:-1]))
        self.assertIn('你自己卡住时', self.cue(BLOCK, *LATER))
        self.assertIn('今晚停笔', self.cue(PAUSE, *LATER, BLOCK))
        self.assertIn('有没有补还不知道', self.cue('我后来把那一句补上了吗？', *LATER))
        self.assertNotIn('先留白', self.cue(BLANK, '我在填表。'))
        self.assertNotIn('今晚停笔', self.cue(PAUSE, '我在填表。'))

    def test_new_state_comes_from_a_clear_statement(self):
        finish = '我后来把这首歌的词写完了。'
        self.assertIn('后来写完', self.cue(WHOLE, *DRAFT, finish))
        self.assertIn('后来写完', self.cue('我写完了没有？', *LATER, finish))
        self.assertNotIn('后来写完', self.cue(WHOLE, *DRAFT, '要不干脆把它写完？'))
        self.assertNotIn('只写到一半', self.cue(WHOLE, *DRAFT, '刚才是我说错了。'))
        self.assertNotIn('听众自己说', self.cue(WHO, *DRAFT, '那句话是我同学说的。'))

    def test_voice_switch_topic_changes_and_breaks(self):
        for line in ('我室友写了一半的歌词。', '要是我写了一半的歌词呢？', '不是我写的歌词。', '歌词里有一句“我写了一半”。',
                     '我写了一半的作业。', '这张纸背面其实是歌词。'):
            self.assertNotIn('他写了一半', self.cue(line, BOAT))
            self.assertNotIn('只写到一半', self.cue(WHOLE, line))
        for kw in (dict(adjacent=False), dict(gaps=(2,)), dict(flag=(2, 'web_search'))):
            self.assertNotIn('只写到一半', self.cue(WHOLE, *VERSE, **kw))

    def test_different_phrasing_and_no_false_completion(self):
        for line in ('我这首歌的词只写了一半。', '我的歌词才写到一半。', '我只写了半首歌。'):
            self.assertIn('他写了一半', self.cue(line))
            self.assertIn('只写到一半', self.cue('我写完了吗？', line))
        self.assertNotIn('他写了一半', self.cue('我自己唱了半首歌。'))
        self.assertNotIn('只写到一半', self.cue('我唱完了吗？', HALF))
