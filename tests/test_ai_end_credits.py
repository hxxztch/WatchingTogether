"""Listening at the end of a film without having its pictures, audio or title."""
from test_ai_speaking_turns import Exchange


WAIT = '电影结束了，我在等字幕走完。'
YOU = '你会等到最后吗？'
SONG = '我其实是想听完片尾曲。'
HEAR = '你听得到吗？'
SOURCE = '那你怎么知道我在听片尾曲？'
STAY = '我就是还不想走。'
SEAT = '陪我坐一会儿吧。'
EXTRA = '我还在等彩蛋。'
EGG = '你知道这部电影有没有彩蛋吗？'
NONE = '没有彩蛋。'
WASTE = '等了个寂寞。'
LEAVE = '好啦，我要走啦。'
HOME = '我刚从电影院出来。'
FAV = '最喜欢的居然是片尾字幕。'
GUESS = '你猜为什么？'
NAME = '我在上面找到了朋友的名字。'
WHO = '是谁的名字？'
END = '刚看完一场电影。'
LIGHTS = '灯亮了，大家都走了。'
ALONE = '我还坐着。'


class StayingThroughTheCredits(Exchange):
    def test_she_can_like_listening_without_claiming_to_hear_the_song(self):
        self.assertIn('配乐', self.cue(WAIT))
        self.assertIn('不追问', self.cue(WAIT))
        self.assertIn('不追问', self.cue('片尾曲叫什么？', WAIT, SONG))
        self.assertIn('歌名我还不知道', self.cue('片尾曲叫什么？', WAIT, SONG))
        self.assertIn('不追问', self.cue(FAV, (HOME, '现在还记得哪个画面呀？')))
        self.assertIn('眯一下眼', self.cue(LIGHTS, END))

    def test_own_preference_can_be_shared_but_no_sound_was_heard(self):
        for start in (WAIT, '我在等字幕走完。', '我还在等片尾字幕走完。'):
            self.assertIn('字幕', self.cue(start))
            self.short()
            self.assertIn('我会', self.cue(YOU, start))
            self.assertIn('片尾曲', self.cue(SONG, start, YOU))
            self.short()
            self.assertIn('没听到', self.cue(HEAR, start, YOU, SONG))
            self.short()
            self.assertIn('你刚才说的', self.cue(SOURCE, start, YOU, SONG, HEAR))
            self.assertIn('不知道', self.cue('片尾曲叫什么？', start, YOU, SONG))
        self.assertNotIn('你刚才说的', self.cue(SOURCE, (WAIT, '我猜你在听片尾曲。')))
        self.assertNotIn('你刚才说的', self.cue(SOURCE, WAIT, '要是能听到片尾曲就好了。'))
        self.assertNotIn('你刚才说的', self.cue(SOURCE, WAIT, SONG, '我开始看下一部了。'))

    def test_a_short_announcement_and_a_question_with_the_same_words(self):
        for line in ('有彩蛋！', '有片尾彩蛋', '有彩蛋呀。', '有彩蛋.'):
            with self.subTest(line=line):
                self.assertIn('等到啦', self.cue(line, EXTRA))
                self.assertIn('你刚说有彩蛋', self.cue(EGG, EXTRA, line))
        for line in ('有彩蛋？', '有片尾彩蛋吗', '没有彩蛋？', '没彩蛋吗？', '那有彩蛋吗？'):
            with self.subTest(line=line):
                self.assertIn('不知道', self.cue(line, EXTRA))
                self.assertNotIn('你刚说', self.cue(EGG, EXTRA, line))
        self.assertIn('你刚说有彩蛋', self.cue(EGG, EXTRA, NONE, '有彩蛋！'))
        self.assertIn('你刚说没有彩蛋', self.cue(EGG, EXTRA, '有彩蛋！', NONE))
        self.assertIn('你刚说有彩蛋', self.cue(EGG, EXTRA, '有彩蛋！', '没有彩蛋？'))

    def test_two_names_in_the_credits_follow_the_last_subject(self):
        h = (HOME, FAV, GUESS, NAME, WHO)
        self.assertIn('朋友叫什么', self.cue('叫什么？', *h))
        for later in ((SONG,), (SONG, HEAR), (SONG, HEAR, SOURCE), (SONG, '这首歌叫什么？')):
            with self.subTest(later=later):
                cue = self.cue('叫什么？', *h, *later)
                self.assertIn('歌名我还不知道', cue)
                self.assertNotIn('朋友叫什么', cue)
                self.short()
        self.assertIn('歌名我还不知道', self.cue('那叫什么名字？', WAIT, SONG))
        self.assertIn('朋友叫什么', self.cue('她叫什么？', *h, SONG))
        self.assertIn('朋友叫什么', self.cue('叫什么？', WAIT, SONG, NAME, WHO))
        self.assertIn('歌名我还不知道', self.cue('这首歌叫什么名字？', WAIT, SONG, NAME, WHO))
        self.assertIn('朋友的名字', self.cue(WHO, WAIT, NAME, SONG))
        self.assertNotIn('朋友叫什么', self.cue('叫什么？', WAIT, NAME, EXTRA, NONE))
        self.assertNotIn('朋友叫什么', self.cue('叫什么？', HOME, NAME, LIGHTS, ALONE))
        self.assertNotIn('朋友叫什么', self.cue('她叫什么？', '我刚和妹妹看完电影。', NAME, '她哭了。'))
        self.assertNotIn('歌名我还不知道', self.cue('她叫什么？', WAIT, SONG))
        self.assertNotIn('歌名我还不知道', self.cue('叫什么？', WAIT, SONG, '我在看另一部电影。'))
        self.assertNotIn('歌名我还不知道', self.cue('叫什么？', (WAIT, '你想听完片尾曲？')))
        self.assertNotIn('我猜是看到熟人', self.cue(GUESS, HOME, FAV, EXTRA, NONE))
        self.assertNotIn('只说“在呢”', self.cue('嗯。', WAIT, NAME, SEAT, '她叫什么？'))
        self.assertNotIn('只说“在呢”', self.cue('嗯。', WAIT, SEAT, '嗯。'))

    def test_waiting_for_an_extra_does_not_confirm_it_exists(self):
        self.assertIn('彩蛋', self.cue(EXTRA))
        for extra in (EXTRA, '我在等彩蛋。'):
            self.assertIn('不知道', self.cue(EGG, extra))
            self.assertIn('没等到', self.cue(NONE, extra, EGG))
            self.assertIn('没有彩蛋', self.cue(EGG, extra, EGG, NONE))
            self.assertIn('白等', self.cue(WASTE, extra, EGG, NONE))
            self.assertIn('换成我', self.cue('换成你会觉得亏吗？', extra, EGG, NONE, WASTE))
        self.assertIn('有彩蛋', self.cue(EGG, EXTRA, '真的有彩蛋。'))
        self.assertNotIn('没有彩蛋', self.cue(EGG, EXTRA, '可能没有彩蛋。'))
        self.assertNotIn('没有彩蛋', self.cue(EGG, EXTRA, '她问我有没有彩蛋。'))
        self.assertIn('回头聊', self.cue('回头聊。', EXTRA, EGG, NONE, WASTE, LEAVE))
        self.short()

    def test_a_bare_name_question_is_about_the_person_in_the_credits(self):
        for who in ('朋友', '姐姐', '同事'):
            h = (HOME, FAV, '我在上面找到了' + who + '的名字。', WHO)
            self.assertIn('还没说你' + who + '叫什么', self.cue('叫什么？', *h))
            self.short()
            self.assertNotIn('还没说你' + who + '叫什么', self.cue('你叫什么？', *h))
        self.assertIn('换成我', self.cue(NAME, HOME, FAV))
        self.assertIn('回头聊', self.cue('回头聊。', EXTRA, NONE, LEAVE))
        self.assertNotIn('回头聊', self.cue(LEAVE, EXTRA, NONE))

    def test_a_name_in_the_credits_is_not_an_invitation_to_invent_it(self):
        self.assertIn('电影', self.cue(HOME))
        self.assertIn('片尾字幕', self.cue(FAV, HOME))
        self.assertIn('猜', self.cue(GUESS, HOME, FAV))
        h = (HOME, FAV, (GUESS, '我猜上面有你的名字。'))
        self.assertIn('朋友的名字', self.cue(NAME, *h))
        self.assertIn('“朋友的名字”', self.cue(WHO, *h, NAME))
        self.assertIn('没说', self.cue('叫什么？', *h, NAME, WHO))
        self.assertIn('告诉', self.cue('我想告诉她我看到了。', *h, NAME, WHO, '叫什么？'))
        self.assertNotIn('“朋友的名字”', self.cue(WHO, *h))
        self.assertNotIn('“朋友的名字”', self.cue(WHO, HOME, FAV, '我差点找到朋友的名字。'))
        self.assertNotIn('“朋友的名字”', self.cue(WHO, HOME, (FAV, '我猜是朋友的名字。')))

    def test_when_the_lights_come_on_she_can_still_stay_quiet(self):
        h = (END, LIGHTS, ALONE, '不为彩蛋。', '其实是不想马上回去。')
        for i in range(len(h)):
            self.assertNotIn('发生在他那边的事', self.cue(h[i], *h[:i]))
            self.short()
        for prior in (h, (WAIT, YOU, SONG, HEAR, SOURCE, STAY), (EXTRA, NONE, STAY)):
            self.assertIn('陪你', self.cue(SEAT, *prior))
            self.assertIn('不追问', self.cue(SEAT, *prior))
            self.short()
            self.assertIn('在呢', self.cue('嗯。', *prior, SEAT))
            self.short()
        for q in ('还没看完电影。', '要是等不到彩蛋怎么办？', '朋友说“我还在等彩蛋”。',
                  '她在等我回去。', '我在等电影开场。', '看完电影没？', '我在给动画加字幕。'):
            self.assertNotIn('等字幕', self.cue(YOU, q))
        self.assertNotIn('你刚才说的', self.cue(SOURCE, WAIT, SONG, gaps=(1,)))
        self.assertNotIn('你刚才说的', self.cue(SOURCE, '下面是角色说的话。', WAIT, SONG))
        self.assertNotIn('没听到', self.cue('把“你听得到吗”翻译成英文。', WAIT, SONG))
