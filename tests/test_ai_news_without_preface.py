"""A factual question should not require announcing a mood or a ‘good news’ preface."""
from test_ai_speaking_turns import Exchange
from test_ai_shared_joy import FIRST, MOOD, MY_WHY, WHAT
from test_ai_good_news_tickets import PLAY
from test_ai_news_details import TICKET
from test_ai_ticket_additions import IDENTIFIED, TWO
from test_ai_news_guess import GUESS


FINISHED = ('我终于写完了那份报告。', '真棒。')
QUANTITY = '几张？'
KIND = '什么票？'
REVIEW = '我写得怎么样？'
WHY = '那你为什么高兴？'


class NoPreface(Exchange):
    def test_ticket_questions_need_the_purchase_only(self):
        self.assertIn('没说几张', self.cue(QUANTITY, TICKET))
        self.assertIn('没说是什么票', self.cue(KIND, TICKET))
        for h in ((PLAY,), (TICKET, IDENTIFIED, TWO), (TICKET, '什么票？', IDENTIFIED, TWO)):
            self.assertIn('两张', self.cue(QUANTITY, *h))
            self.assertIn('话剧票', self.cue('我说过是电影票吗？', *h))
            self.assertIn('没说和谁去', self.cue('我和谁一起去？', *h))
            self.assertNotIn('电影票', self.packet[-1]['content'])
            self.short()
        self.assertIn('是你呀', self.cue('谁抢到的？', PLAY))
        self.assertIn('刚才告诉', self.cue('你怎么知道的？', TICKET))
        self.assertNotIn('你说的是两张', self.cue(QUANTITY, PLAY, gaps=(1,)))
        self.assertNotIn('你说的是两张', self.cue(QUANTITY, PLAY, adjacent=False))
        self.assertNotIn('你说的是两张', self.cue(QUANTITY, '我们来对戏。', PLAY, gaps=(1,)))
        self.assertNotIn('你说的是两张', self.cue(QUANTITY, PLAY, flag=(0, 'web_search')))

    def test_finishing_does_not_imply_the_contents_were_read(self):
        self.assertIn('没看到内容', self.cue(REVIEW, FINISHED))
        self.assertIn('只听他说', self.cue('你看过我的报告吗？', FINISHED, REVIEW))
        self.assertIn('还不知道', self.cue('我写了多久？', FINISHED, REVIEW))
        self.assertIn('是你呀', self.cue('谁写的？', FINISHED))
        self.assertNotIn('只听他说', self.cue('你看过我的作文吗？', FINISHED))
        self.assertNotIn('没看到内容', self.cue(REVIEW, FINISHED, '我给你看一下开头。'))
        self.assertNotIn('没看到内容', self.cue(REVIEW, FINISHED, gaps=(1,)))
        self.assertNotIn('没看到内容', self.cue(REVIEW, FINISHED, adjacent=False))
        self.assertNotIn('没看到内容', self.cue(REVIEW, '先让我讲完。', FINISHED, gaps=(1,)))

    def test_no_implicit_mood_confidant_or_guessing_game(self):
        for intro in (PLAY, TICKET, FINISHED):
            self.assertNotIn('他在问自己刚才分享', self.cue(WHAT, intro))
            self.assertNotIn('还没说原因', self.cue(MY_WHY, intro))
            self.assertNotIn('他告诉你票到手', self.cue(WHY, intro))
            self.assertNotIn('听你说终于', self.cue(WHY, intro))
            self.assertNotIn('好消息', self.cue('你问吧。', intro))
            self.assertNotIn('我是第一个', self.cue(FIRST[0], intro))
            self.assertNotIn('随口猜', self.cue('为什么这么猜？', intro, GUESS))
            self.assertNotIn('押一件', self.cue(GUESS[0], intro))

    def test_weak_mentions_or_a_different_object_do_not_supply_a_count(self):
        for line in ('我买了两张明信片。', '我没买到两张票。', '我朋友买到了两张票。', '我买了两张票吗？',
                     '他说我抢到了两张话剧票。', '台词是我抢到了两张话剧票。'):
            self.assertNotIn('你说的是两张', self.cue(QUANTITY, line))
        for intro in ('我们来对戏。', '先让我讲完。'):
            self.assertNotIn('你说的是两张', self.cue(QUANTITY, intro, PLAY))
            self.assertNotIn('没看到内容', self.cue(REVIEW, intro, FINISHED))
        for gap in ('明天去爬山。', '这次聊照片。', '我还拍了三张照片。', '换个话题。', '她抢到了两张票。'):
            self.assertNotIn('你说的是两张', self.cue(QUANTITY, PLAY, gap))
        self.assertNotIn('还没说', self.cue(KIND, FINISHED))
        self.assertNotIn('没看到内容', self.cue(REVIEW, PLAY))

    def test_the_other_person_heard_the_news_and_did_not_deliver_it(self):
        for q, person in (('其实我先告诉了朋友。', '朋友'), ('我先跟我妈说了。', '妈妈'), ('我先告诉了室友。', '室友')):
            for h in ((MOOD,), (MOOD, FIRST), ('我有个好消息。',)):
                cue = self.cue(q, *h)
                self.assertIn('你先告诉', cue)
                self.assertIn(person, cue)
                self.assertNotIn('是他' + person + '先', cue)
                self.short()
        self.assertNotIn('你先告诉', self.cue('我朋友先告诉我的。', MOOD))
        self.assertNotIn('你先告诉', self.cue('我先告诉了朋友吗？', MOOD))

    def test_a_wish_can_already_be_in_the_opener(self):
        for line in ('我有个好消息想第一个告诉你。', '我今天有个好消息想先告诉你。'):
            self.assertIn('想到你', self.cue('那你呢？', line))
            self.assertIn('是想先告诉我', self.cue('我说的是想。', line))
            self.assertIn('还不知道', self.cue('你是第几个知道的？', line))
            self.assertNotIn('第一个听到', self.cue(WHY, line))
        self.assertNotIn('想到你', self.cue('那你呢？', '我有个好消息想告诉你。'))
        self.assertNotIn('想到你', self.cue('那你呢？', '我朋友想先告诉你。'))
        self.assertNotIn('想到你', self.cue('那你呢？', '我有个好消息想先告诉你。', '我又有个好消息。'))
