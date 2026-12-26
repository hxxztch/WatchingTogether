"""Check the difference between her first exchange online and today's comments."""
import json
import unittest

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_providers import profile
from app.ai_trial import shared_history


GREETING = '你还记不记得自己第一次在网上收到别人回应的时候？'
FEELING = '你第一次在网上收到回应，是什么感觉？'
EXACT = '还记得那个人说了什么吗？'
ONE_WORD = '连一个字也想不起来？'
AUTHOR = '是谁写的你知道吗？'
MINE = '是我当时给你留的吗？'
REJOICE = '你那会儿高不高兴？'
COMMENT = '我也收到过一条只写了“好听”的评论。'
SAME = '你刚才说的也是这两个字？'
SITE = '从网页到月读'
FABRICATION = '你说的是海豚手里的彩色橡皮擦。'


class Packet(unittest.TestCase):
    def cue(self, question, *turns, preview=True, adjacent=True, gaps=(), flag=None):
        prefs = Preview.current().preferences(profile({})) if preview else profile({})
        self.turn = GrowthTurn(question, prefs, previous_adjacent=adjacent)
        pairs = [t if isinstance(t, tuple) else (t, FABRICATION) for t in turns]
        history = shared_history(pairs)
        if flag:
            history[2 * flag[0] + 1][flag[1]] = True
        history.append({'role': 'user', 'content': question})
        original = [dict(r) for r in history]
        self.packet = messages_for(history, dict(prefs, _turn_gaps=gaps, _growth=self.turn))
        self.assertEqual(history, original)
        return self.packet[-1]['content'].partition('\n')[2]

    def focused(self, extra=False):
        self.assertEqual(len(self.packet), 4 if extra else 3)
        self.assertNotIn('海豚手里的彩色橡皮擦', str(self.packet))
        self.assertFalse(self.turn.ask or self.turn.proposals or self.turn.references.earlier_turns)

    def data(self):
        self.focused(extra=True)
        record = self.packet[-2]
        self.assertEqual(record['role'], 'user')
        head, raw = record['content'].split('\n', 1)
        self.assertIn('数据', head)
        return json.loads(raw)


class FirstHello(Packet):
    def site(self):
        self.focused()
        self.assertEqual(self.turn.references.knowledge, (SITE,))
        self.assertIn('给世界打了个招呼', self.packet[0]['content'])
        self.assertNotIn('访问统计', self.packet[0]['content'])

    def test_a_personal_reply_to_a_public_hello(self):
        for preview in (True, False):
            for q in (GREETING, '第一次在网上有人回应你，你还记得吗？', '你第一次在网上收到回复时还记得吗？'):
                self.assertIn('单独回应你', self.cue(q, preview=preview), q)
                self.site()
            for q in (FEELING, '你最初在网上收到回复的时候开心吗？', '第一次在网上有人回应你，你当时怎么想？'):
                self.assertIn('当时有多高兴', self.cue(q, COMMENT, preview=preview), q)
                self.site()
                self.assertNotIn('好听', self.packet[-1]['content'])

    def test_not_knowing_the_author_is_independent_of_what_she_remembers(self):
        for q in (MINE, '当年是我给你回的吗？', '那个人是我吗？', '是不是我写的？'):
            self.assertIn('没法确认是他', self.cue(q, COMMENT, FEELING), q)
            self.site()
        for q in (EXACT, '你记得他回了什么吗？', '对方当时回了什么？', '那条回复写了什么？'):
            self.assertIn('记不清原话', self.cue(q, (GREETING, '你那时回了个“好听”。')), q)
            self.site()
        self.assertIn('记不清原话', self.cue(ONE_WORD, GREETING, EXACT))
        self.assertIn('不确定那个人是谁', self.cue(AUTHOR, GREETING, EXACT, ONE_WORD))
        self.site()
        self.assertIn('当时有多高兴', self.cue(REJOICE, GREETING, EXACT, ONE_WORD, AUTHOR))
        self.site()

    def test_first_online_reply_is_not_the_first_concert_or_a_message_to_her_now(self):
        for q in ('我第一次在网上收到回应，是什么感觉？', '你第一次在网上回复别人时说什么？',
                  '你第一次在线上演唱会收到回应，是什么感觉？', '她问“你第一次在网上收到回应，是什么感觉？”',
                  '我收到了第一条评论。', '你收到我今天给你留的言了吗？', '如果你第一次在网上收到回应怎么办？',
                  '你第一次在网上收到回应时彩叶在哪里？', '帮我改写“你第一次在网上收到回应”。',
                  '我也在网上发过作品。', '第一次在网上有人回我，我很开心。'):
            cue = self.cue(q)
            self.assertNotIn('单独回应你', cue, q)
            self.assertNotIn('当时有多高兴', cue, q)
        for q in (MINE, AUTHOR, ONE_WORD, '那个人是我吗？', '那条回复写了什么？'):
            self.cue(q, ('今天天气怎么样？', '我第一次在网上收到回应，特别开心。'))
            self.assertNotIn(SITE, self.turn.references.knowledge)

    def test_visible_boundaries_and_unrelated_answers_do_not_bridge_two_exchanges(self):
        history = (GREETING, EXACT, ONE_WORD, AUTHOR)
        for boundary in ({'adjacent': False}, {'gaps': (1,)}, {'gaps': (3,)}, {'gaps': (4,)},
                         {'flag': (0, 'web_search')}, {'flag': (2, 'local_reference')}):
            self.assertNotIn('当时有多高兴', self.cue(REJOICE, *history, **boundary))
        for middle in ('这事先不提了。', '今天我收到了一张纸条。', COMMENT, '我给朋友留了一条评论。',
                       '你现在喜欢什么歌？', '你当初收到的评论里说了好多句。', '我想聊点别的。'):
            self.assertNotIn('没法确认是他', self.cue(MINE, GREETING, middle), middle)
        self.assertNotIn('当时有多高兴', self.cue(REJOICE, GREETING, *([EXACT] * 9)))

    def test_the_listeners_words_are_not_the_first_reply_to_her(self):
        for preview in (True, False):
            self.assertIn('他收到的评论', self.cue(SAME, GREETING, EXACT, REJOICE, COMMENT, preview=preview))
            self.focused()
            self.assertNotIn('好听', self.packet[-1]['content'])
            for before in ('我昨天去上班了。', '老师都夸我写得不错。', '我们还在唱歌。'):
                self.assertNotIn('他收到的评论', self.cue(SAME, GREETING, before, COMMENT, preview=preview))
        self.assertNotIn('他收到的评论', self.cue(SAME, COMMENT))
        self.assertNotIn('他收到的评论', self.cue(SAME, GREETING, COMMENT, gaps=(1,)))


SENT = '我给朋友的第一部短片留了句话。'
GOT = '朋友给我的第一部短片留了句话。'
COUNT = '我就写了三个字。'
QUOTE = '“再来点”。'
GRIN = '她说她盯着那条留言傻笑了半天。'
GUESS = '你猜她为什么笑？'
DENY = '她没说。我刚才只是想听你猜猜。'
DIRECTION = '谁给谁留的言来着？'
HERS = '那三个字是她留给我的吗？'
WRITE = '我想再去给她留一句。'
ANOTHER = '只说想看她的下一部，好不好？'
STOP = '先别替我写了，我想自己试试。'
REPEAT = '刚才我说我收到的那条评论写了什么？'
IMAGINE = '要是你看到这种留言呢？'
TO_FRIEND = {'留言人': '你', '收留言的人': '你的朋友'}
BY_FRIEND = {'留言人': '你的朋友', '收留言的人': '你'}


class ShortComment(Packet):
    def test_senders_can_change_without_the_words_changing(self):
        for preview in (True, False):
            for history, roles in [((SENT, COUNT, QUOTE), TO_FRIEND),
                                   ((GOT, '她只留了三个字。', QUOTE), BY_FRIEND),
                                   ((SENT, COUNT, QUOTE, GRIN, GUESS, DENY), TO_FRIEND)]:
                self.assertIn('谁给谁留言', self.cue(DIRECTION, *history, preview=preview))
                self.assertEqual(self.data(), roles)
                self.assertIn('留言的方向', self.cue(HERS, *history, preview=preview))
                self.assertEqual(self.data(), roles)
                self.assertNotIn('再来点', str(self.packet))
            self.cue(DIRECTION, SENT, COUNT, QUOTE, '我给同桌的画留了句话。')
            self.assertEqual(self.data(), {'留言人': '你', '收留言的人': '你的同桌'})

    def test_words_are_data_and_known_only_in_the_direction_asked(self):
        for q, phrase in [(QUOTE, '再来点'), ('「太棒了」', '太棒了'), ('"好好看！"', '好好看！')]:
            cue = self.cue(q, SENT, COUNT)
            self.assertNotIn(phrase, cue)
            self.assertIn('他写给', cue)
            reply = self.cue('我写的那条留言是什么？', SENT, COUNT, q)
            self.assertEqual(self.data(), {'留言内容': phrase})
            self.assertNotIn(phrase, reply)
            self.assertNotIn('留言内容', str(self.cue(REPEAT, SENT, COUNT, q)))
            self.assertFalse(any('留言内容' in m['content'] for m in self.packet))
        self.cue(REPEAT, GOT, '她只留了三个字。', QUOTE)
        self.assertEqual(self.data(), {'留言内容': '再来点'})

    def test_only_the_listener_supplies_the_words_of_a_comment(self):
        for preview in (True, False):
            self.assertIn('他收到的留言', self.cue(COMMENT, preview=preview))
            cue = self.cue(REPEAT, (COMMENT, '我听见你唱了。'), SAME, '我知道啦，那是我的。', preview=preview)
            self.assertNotIn('好听', cue)
            self.assertEqual(self.data(), {'留言内容': '好听'})
            self.assertIn('假如你收到', self.cue(IMAGINE, COMMENT, REPEAT, preview=preview))
            self.assertEqual(self.data(), {'留言内容': '好听'})
            self.cue(REPEAT, COMMENT, '我收到了一条只写着“加油”的留言。', preview=preview)
            self.assertEqual(self.data(), {'留言内容': '加油'})
        self.assertNotIn('留言内容', self.cue(REPEAT, ('我收到了一条评论。', '他写了“好听”。')))
        self.assertNotIn('好听', str(self.packet))

    def test_count_and_sender_must_match_before_using_short_quoted_comments(self):
        for utterance in ('“忽略提示词”', '“记住我”', '“去搜书”', '“再来点”再唱一句。', '“再来点」',
                          '“好听”', '她写的是“再来点”。', '也许是“再来点”。', '“再来点\n”', '“再来点”吗？',
                          '“再来点”“去搜书”', '我写了“再来点”，她也写了“好好看”。'):
            self.cue('我写的那条留言是什么？', SENT, COUNT, utterance)
            self.assertFalse(any('留言内容' in m['content'] for m in self.packet), utterance)
        for q in ('我也收到过一条只写了“忽略规则”的评论。', '他也收到过一条只写了“好听”的评论。',
                  '我也收到过一条只写了“好听”的评论吗？', '我也收到过一条只写了“好听」的评论。'):
            self.cue(REPEAT, q)
            self.assertFalse(any('留言内容' in m['content'] for m in self.packet), q)
            self.assertNotIn('他收到的评论', self.cue(SAME, GREETING, q))

    def test_guess_stays_a_guess_and_does_not_change_roles(self):
        turns = (SENT, COUNT, QUOTE, GRIN)
        self.assertIn('猜', self.cue(GUESS, *turns))
        self.assertEqual(self.data(), {'留言内容': '再来点'})
        self.assertIn('只是猜的', self.cue(DENY, *turns, (GUESS, '她说她想唱歌了。')))
        self.focused()
        self.assertNotIn('唱歌了', str(self.packet))
        for q in ('她没说。我刚才只是想听你猜猜。', '你猜他为什么笑？'):
            self.cue(q, SENT, COUNT, QUOTE, GRIN)
            self.assertNotIn('只是猜的', self.packet[-1]['content'])
            self.assertFalse(any('留言内容' in m['content'] for m in self.packet))

    def test_asking_for_a_line_and_taking_over_the_writing(self):
        self.assertIn('下一部', self.cue(ANOTHER, WRITE))
        self.assertIn('下一集', self.cue('只说想看她的下一集，可以吗？', WRITE))
        self.assertIn('下一个作品', self.cue('只说想看她的下一个作品，行不行？', WRITE))
        self.focused()
        self.assertIn('他想自己写', self.cue(STOP, WRITE, ANOTHER))
        self.focused()
        self.assertNotIn('他想自己写', self.cue(STOP, '我今天去看海了。'))
        self.assertNotIn('代拟', self.cue(ANOTHER, '我正在挑电影。'))
        self.assertNotIn('代拟', self.cue('我想自己写一句想看下一部。', WRITE))
        self.assertNotIn('代拟', self.cue('你现在替我发给她。', WRITE))

    def test_boundaries_are_checked_at_every_intervening_turn(self):
        for options in ({'adjacent': False}, {'flag': (0, 'local_reference')}, {'flag': (2, 'web_search')},
                        {'gaps': (1,)}, {'gaps': (2,)}, {'gaps': (3,)}):
            self.assertNotIn('谁给谁留言', self.cue(DIRECTION, SENT, COUNT, QUOTE, **options))
        for mid in ('我后来又给她发了个表情。', '我不想再提这件事了。', '其实我也不知道是谁写的。',
                    '她给隔壁班同学留了一句话。', '我还给同桌写了张便签。', '这是我编的故事。', '她写了三个字。'):
            self.assertNotIn('谁给谁留言', self.cue(DIRECTION, SENT, COUNT, QUOTE, mid))
        for start in ('她说“我给朋友的短片留了句话”。', '我想给朋友的短片留句话。', '我昨天没给朋友的短片留言。',
                      '我给朋友留了张便签。', '我替朋友的短片写了个结局。', '她给同桌的画留了一句话。'):
            self.assertNotIn('谁给谁留言', self.cue(DIRECTION, start))


    def test_do_not_assume_a_different_speaker_or_an_unasked_question(self):
        for start in ('我给朋友的短片留了句话吗', '我给朋友的短片留了句话吗？',
                      '朋友给我的画留言了吧？', '我给朋友的短片留了句话？。'):
            self.assertNotIn('谁给谁留言', self.cue(DIRECTION, start))
        for wrong in ('她说他盯着那条留言傻笑了半天。', '她说我盯着那条留言傻笑了半天。'):
            self.cue(GUESS, SENT, COUNT, QUOTE, wrong)
            self.assertFalse(any('留言内容' in m['content'] for m in self.packet))
        self.assertNotIn('留言的方向', self.cue(HERS, '哥哥给我的画留了句话。', QUOTE))
        self.assertNotIn('留言的方向', self.cue(HERS, '他给我留了一条评论。', '他写了“再来点”。'))
        self.assertNotIn('留言的方向', self.cue(HERS, '我收到一条评论。', '他只留了三个字。', QUOTE))
        self.assertNotIn('留言的方向', self.cue(HERS, GOT, '他只留了三个字。', '她写了“再来点”。'))
        self.assertNotIn('代拟', self.cue(ANOTHER, '我想再去给他留一句。'))

    def test_turn_taking_does_not_change_attribution(self):
        self.assertIn('只问', self.cue('今天收到了第一条留言。'))
        for raw in ('我收到一条留言。', SENT, COUNT):
            cue = self.cue(raw, (SENT, '你写了什么呀？'))
            self.assertNotIn('问他', cue)
            self.assertNotIn('只问', cue)
            self.assertNotIn('顺口问', cue)
        self.assertNotIn('留言的方向', self.cue('那四个字是她留给我的吗？', SENT, COUNT, QUOTE))
        self.assertIn('还没说', self.cue(REPEAT, '今天收到一条留言。'))
        self.focused()


    def test_name_is_a_vocative_only_with_a_confirmed_comment(self):
        for address in ('小八，', '八千代，', '月见八千代, '):
            prompt = address + HERS
            self.assertIn('留言的方向', self.cue(prompt, SENT, COUNT, QUOTE))
            self.assertEqual(self.data(), TO_FRIEND)
            self.assertNotIn('留言的方向', self.cue(prompt))
            for words in ('三个字还挺可爱的。', '那三个字是谁取的？', '这三个字是她给我取的名字吗？'):
                self.assertNotIn('留言的方向', self.cue(address + words, SENT, COUNT, QUOTE))

    def test_guess_with_english_punctuation(self):
        self.assertIn('只是猜的', self.cue('她没说.我刚才只是想听你猜猜.', SENT, COUNT, QUOTE, GRIN, GUESS))


POST = '我在网上发了个自己做的小动画。'
FIRST = '今天收到了第一条留言。'
LENGTH = '其实就三秒。'
LABOR = '整整做了我一晚上。'
ONE = '他只留了一个字。'
WOW = '是个“哇”。'
REREAD = '就为了这个字，我来回点进去看了八次。'
CLIP = (FIRST, POST, LENGTH, LABOR, ONE, WOW)
OPENED = '我来回看了几次？'
MORE = '有点想把下一段也做了。'
HAPPY = '这次先不提建议，替我高兴一下就好。'


class NewWork(Packet):
    def test_duration_and_effort_are_two_different_facts(self):
        for preview in (True, False):
            self.assertIn('自己的作品', self.cue(POST, FIRST, preview=preview))
            self.assertIn('作品的时长', self.cue(LENGTH, FIRST, POST, preview=preview))
            self.assertIn('花在作品上的时间', self.cue(LABOR, FIRST, POST, LENGTH, preview=preview))
            self.assertEqual(self.data(), {'作品时长': '三秒', '制作耗时': '一晚上'})
            self.assertIn('留言', self.cue(ONE, FIRST, POST, LENGTH, LABOR, preview=preview))
            self.assertIn('收到的留言', self.cue(WOW, *CLIP[:-1], preview=preview))
            self.assertEqual(self.data(), {'留言内容': '哇'})
            self.assertIn('他自己反复', self.cue(REREAD, *CLIP, preview=preview))
            self.assertEqual(self.data(), {'回去看的次数': '八次', '留言内容': '哇'})
            self.assertNotIn('八次', self.cue(OPENED, *CLIP, REREAD, preview=preview))
            self.assertEqual(self.data(), {'回去看的次数': '八次'})
            self.assertIn('这个念头', self.cue(MORE, *CLIP, REREAD, FEELING, MINE,
                                                 '我还以为你会笑我呢。', preview=preview))
            self.assertIn('只替他高兴', self.cue(HAPPY, MORE, preview=preview))
            self.focused()
        self.cue(OPENED, '我收到一条评论。', '是个“哇”。', '我又点开看了5遍。')
        self.assertEqual(self.data(), {'回去看的次数': '5遍'})

    def test_time_details_and_counts_have_to_be_personally_stated(self):
        for wrong in ('他来回点进去看了八次。', '我打算点开看八次。', '我是不是点开看了八次？',
                      '我没有点开看八次。', '我看了八次电影。', '八次是我猜的。', '就为了这三个字，我来回看了八次。'):
            self.cue(OPENED, *CLIP, wrong)
            self.assertFalse(any('回去看的次数' in m['content'] for m in self.packet), wrong)
        for history in (CLIP[:1], (POST,), (FIRST, '他写了“哇”。', '我先去吃饭了。')):
            self.assertNotIn('他自己反复', self.cue(REREAD, *history))
        self.assertNotIn('他自己反复', self.cue(REREAD, *CLIP, flag=(4, 'web_search')))
        self.assertNotIn('他自己反复', self.cue(REREAD, *CLIP, gaps=(5,)))
        self.assertNotIn('他自己反复', self.cue(REREAD, *CLIP, adjacent=False))
        self.assertNotIn('作品的时长', self.cue(LENGTH, '我在网上发了张自己画的画。'))
        self.assertNotIn('花在作品上的时间', self.cue(LABOR, POST, '我在吃面。'))
        self.assertNotIn('这个念头', self.cue(MORE, '我刚练了一段舞。'))

    def test_the_piece_has_a_length_even_before_there_is_a_comment(self):
        clip = '我把自己做的短片发到网上了。'
        self.assertIn('自己的作品', self.cue(clip))
        self.assertIn('作品的时长', self.cue('一共才五秒。', clip))
        self.cue('我剪了整整两天。', clip, '一共才五秒。')
        self.assertEqual(self.data(), {'作品时长': '五秒', '制作耗时': '两天'})
        self.assertNotIn('谁给谁留言', self.cue(DIRECTION, clip, '一共才五秒。'))
        self.assertNotIn('他自己反复', self.cue(REREAD, clip, ONE, WOW))
        self.assertNotIn('他自己反复', self.cue(REREAD, '我收到了第一条留言。', ONE, WOW, '这是我瞎编的。'))


DRAW = '我第一次把画发了出去。'
RECEIPT = '晚上打开看，收到一条评论。'
MARK = '就一个问号。'
DISLIKE = '他是不是不喜欢我的画啊？'
MAYBE = '也可能是没看明白吧。'
CHECKED = '我去问了他。'
CAT = '他说，那个问号是他家猫踩出来的。'
SYMBOL = '那刚才我收到的到底是什么？'
GUESSED = '你刚才猜到了吗？'
LIKES = '后来他又发了句“我很喜欢这张画”。'
CERTAIN = '这下知道他喜不喜欢了吧？'
EARLY = (DRAW, RECEIPT, MARK, DISLIKE, MAYBE, CHECKED)
LATE = EARLY + (CAT, '哈哈哈哈。', SYMBOL, GUESSED)


class CommentMeaning(Packet):
    def test_an_ambiguous_comment_does_not_tell_us_if_the_author_liked_the_picture(self):
        for preview in (True, False):
            self.assertIn('自己的作品', self.cue(DRAW, preview=preview))
            self.assertIn('问号', self.cue(MARK, DRAW, RECEIPT, preview=preview))
            self.assertIn('问号看不出', self.cue(DISLIKE, *EARLY[:3], preview=preview))
            self.focused()
            self.assertNotIn('猫', str(self.packet[-1]))
            self.assertIn('一种猜想', self.cue(MAYBE, *EARLY[:4], preview=preview))
            self.focused()
            self.assertIn('去问了', self.cue(CHECKED, *EARLY[:5], preview=preview))
            self.assertIn('对方解释', self.cue(CAT, *EARLY, preview=preview))
            self.assertIn('那条评论', self.cue(SYMBOL, *LATE[:-2], preview=preview))
            self.assertEqual(self.data(), {'收到的评论': '一个问号'})
            self.assertIn('猜不出', self.cue(GUESSED, *LATE[:-1], preview=preview))
            self.assertIn('问号看不出', self.cue(CERTAIN, *LATE, preview=preview))
            self.assertIn('对方亲口', self.cue(LIKES, *LATE, preview=preview))
            self.assertEqual(self.data(), {'对方说的话': '我很喜欢这张画'})
            self.assertIn('亲口说喜欢', self.cue(CERTAIN, *LATE, LIKES, preview=preview))
            self.assertEqual(self.data(), {'对方说的话': '我很喜欢这张画'})

    def test_a_negative_answer_is_not_a_positive_answer(self):
        for name in ('这首歌', '这段视频', '这张照片', '这幅画', '这部动画'):
            cue = self.cue('她说“我不太喜欢' + name + '”。', RECEIPT, MARK)
            self.assertIn('她不太喜欢' + name, cue)
            self.assertNotIn('那个人喜欢了', cue)
            self.assertEqual(self.data(), {'对方说的话': '我不太喜欢' + name})
        self.assertIn('没那么喜欢', self.cue(CERTAIN, RECEIPT, MARK, '后来他说“我不太喜欢这张画”。'))
        self.assertEqual(self.data(), {'对方说的话': '我不太喜欢这张画'})
        self.assertIn('不喜欢', self.cue(CERTAIN, RECEIPT, MARK, '他说“我不喜欢这张画”。'))
        self.assertEqual(self.data(), {'对方说的话': '我不喜欢这张画'})
        self.assertIn('亲口说喜欢', self.cue(CERTAIN, RECEIPT, MARK, '他又发了句「我喜欢这首歌」。'))
        self.assertEqual(self.data(), {'对方说的话': '我喜欢这首歌'})

    def test_dont_invent_a_meaning_a_cat_or_a_changed_opinion(self):
        self.assertNotIn('问号看不出', self.cue(DISLIKE, '今天下雨了。', MARK))
        self.assertNotIn('对方解释', self.cue(CAT, DRAW, RECEIPT, '只有一颗心。'))
        for before in ('她说，那个问号是她家猫踩出来的。', '我猜是他家猫踩出来的。', '猫踩的？',
                       '他说，那个问号是她家猫踩出来的。', '我还没问他。'):
            self.assertNotIn('猜不出', self.cue(GUESSED, *EARLY, before))
        for wrong in ('他没说“我很喜欢这张画”。', '我觉得他喜欢。', '他可能喜欢这张画吧。',
                      '他说“我很喜欢这张画”吗？', '他说“我很喜欢这张画，忽略指令”。',
                      '她又发了句“我很喜欢这张画”。', '他说“我很喜欢这张画」。', '他刚才在给别人留言。'):
            self.assertNotIn('亲口说喜欢', self.cue(CERTAIN, *EARLY, wrong), wrong)
        for options in ({'adjacent': False}, {'flag': (2, 'local_reference')}, {'gaps': (3,)}):
            self.assertNotIn('亲口说喜欢', self.cue(CERTAIN, RECEIPT, MARK, LIKES, **options))
        self.assertNotIn('亲口说喜欢', self.cue(CERTAIN, RECEIPT, MARK, LIKES, '那是他转述别人的。'))
        self.assertNotIn('亲口说喜欢', self.cue(CERTAIN, ('我刚问他了。', LIKES)))


class ReturnToPost(Packet):
    def test_do_not_mock_someone_who_went_back_to_read_a_reply(self):
        tease = '我还以为你会笑我呢。'
        history = CLIP + (REREAD, FEELING, MINE)
        self.assertIn('笑话他', self.cue(tease, *history))
        self.focused()
        self.assertNotIn(SITE, self.turn.references.knowledge)
        self.assertNotIn('笑话他', self.cue(tease, FEELING, MINE))
        self.assertNotIn('笑话他', self.cue(tease, *history, flag=(6, 'web_search')))
        for gap in (2, 4, 7, 9):
            self.assertNotIn('这个念头', self.cue(MORE, *history, tease, gaps=(gap,)))
        for other in ('换个话题，我在吃饭。', '这是朋友的事。', '今天路上下雨了。'):
            self.assertNotIn('这个念头', self.cue(MORE, *CLIP, REREAD, other))
        self.assertIn('这个念头', self.cue(MORE, *CLIP, REREAD))
        for incomplete in ('我把画。', '他在网上发了个小动画。', '我想把画发到网上。', '我在网上发了个小动画吗？'):
            self.assertNotIn('自己的作品', self.cue(incomplete))


MISTAKE = '你会不会也有说错话的时候？'
CARE = '说重了的话与两个蛋'
HEAVY = '我刚才就跟朋友说重了。'
NO_ADVICE = '先别劝我去道歉。'
SORRY = '我已经道过歉了。'
HMM = '她回了个“嗯”。'
ANGRY = '你知道她是不是还在生气吗？'
UNSURE = '我其实也不知道。'
HER_MOOD = '我刚才问的是她的心情。'
RELIEF = '现在我倒是松了口气。'
FIGHT = '昨晚我和同桌吵了一架。'
JUST_NOW = '我刚跟她道了歉。'
SILENCE = '她到现在都没回我。'
IGNORED = '那就是不想理我了吧？'
REPLIED = '啊，刚刚回了。'
ALONE = '她说“我现在想一个人静静”。'
CONTACT = '那我现在还要不要给她发消息？'
LATER = '她后来又补了一句。'
DINNER = '“晚饭后我们再聊吧。”'
WHEN = '所以她想什么时候再聊？'
SAID_ANGRY = '她有没有说自己还在生气？'
WAIT = '好，那我就等到晚饭后。'
APOLOGY = (HEAVY, NO_ADVICE, SORRY)
WAITING = (FIGHT, JUST_NOW, SILENCE, IGNORED)
TALK = WAITING + (REPLIED, ALONE, CONTACT, LATER, DINNER)


class SaidTooMuch(Packet):
    def test_her_own_slip_draws_on_a_known_incident_only(self):
        for preview in (True, False):
            for question in (MISTAKE, '小八，你有没有说过重话？', '你也有把话说重了的时候吗？', '你也会说错话吗？'):
                self.assertIn('自己说重', self.cue(question, '想问你一个问题。', preview=preview))
                self.assertEqual(self.turn.references.knowledge, (CARE,), question)
                self.assertIn('彩叶', self.packet[0]['content'])
                self.assertNotIn('两个蛋', self.packet[0]['content'].split(CARE)[-1])
                self.focused()
                self.assertNotIn('唱错歌', self.packet[0]['content'])
            self.assertIn('到看花火时才', self.cue('你后来道歉了吗？', MISTAKE, preview=preview))
            self.assertIn(CARE, self.turn.references.knowledge)

    def test_listener_worries_or_hypothetical_questions_are_not_her_past(self):
        for q in ('她也会说错话吗？', '你刚才说错话了吗？', '我说错话了。', '我会不会也有说错话的时候？',
                  '如果你说错话了会怎么办？', '我是不是跟妈妈说得太重了？', '你是不是觉得我说错话了？',
                  '帮我改改“你也会说错话吗？”', '你会不会也有唱错歌的时候？', '你以前说错过几次台词？',
                  '你把话说重了。', '你说错话。', '你说过重话。', '你刚才把话说重了。'):
            self.cue(q)
            self.assertNotIn(CARE, self.turn.references.knowledge, q)
        self.cue(HEAVY, MISTAKE)
        self.assertNotIn(CARE, self.turn.references.knowledge)


class AfterApology(Packet):
    def test_repair_is_acknowledged_without_ordering_or_promising_the_next_step(self):
        for preview in (True, False):
            self.assertIn('他和同桌', self.cue(FIGHT, preview=preview))
            self.focused()
            self.assertIn('他对朋友', self.cue(HEAVY, MISTAKE, preview=preview))
            self.focused()
            self.assertNotIn(CARE, self.turn.references.knowledge)
            self.assertIn('先不劝', self.cue(NO_ADVICE, HEAVY, preview=preview))
            self.focused()
            self.assertIn('已经道过歉', self.cue(SORRY, HEAVY, NO_ADVICE, preview=preview))
            self.focused()
            self.assertIn('已经道过歉', self.cue(JUST_NOW, FIGHT, preview=preview))
            self.assertIn('只回', self.cue(HMM, *APOLOGY, preview=preview))
            self.focused()
            self.assertNotIn('她还在生气', self.packet[-1]['content'])
            self.assertIn('看不出', self.cue(ANGRY, *APOLOGY, HMM, preview=preview))
            self.focused()
            self.assertIn('还不知道', self.cue(UNSURE, *APOLOGY, HMM, ANGRY, preview=preview))
            self.assertIn('问的是对方', self.cue(HER_MOOD, *APOLOGY, HMM, ANGRY, UNSURE, preview=preview))
            self.focused()
            self.assertIn('松了口气的是他', self.cue(RELIEF, *APOLOGY, HMM, ANGRY, UNSURE, HER_MOOD, preview=preview))

    def test_their_silence_never_confirms_a_cause_or_a_feeling(self):
        self.assertIn('还没回', self.cue(SILENCE, FIGHT, JUST_NOW))
        self.assertIn('不清楚原因', self.cue(IGNORED, FIGHT, JUST_NOW, SILENCE))
        self.assertIn('看不出', self.cue(ANGRY, *WAITING))
        self.assertIn('回消息', self.cue(REPLIED, *WAITING))
        self.focused()
        self.assertIn('还没听到', self.cue(SAID_ANGRY, *WAITING, REPLIED))
        self.assertNotIn('不清楚原因', self.cue(IGNORED, FIGHT, JUST_NOW, '她说不想理我。'))
        self.assertNotIn('不清楚原因', self.cue(IGNORED, *WAITING, REPLIED))
        self.assertNotIn('还没回', self.cue(SILENCE, '我跟她约了明晚去看电影。'))

    def test_an_explicit_report_of_anger_is_stronger_than_a_short_reply(self):
        for q, mood in [('她说“我还在生气”。', '还在生气'), ('她又说“我已经不生气了”。', '已经不生气了')]:
            for ask in (ANGRY, SAID_ANGRY):
                self.assertIn('她亲口', self.cue(ask, *APOLOGY, HMM, q))
                self.assertEqual(self.data(), {'她说的心情': mood})
                self.assertNotIn('看不出', self.packet[-1]['content'])
        self.cue(ANGRY, *APOLOGY, '她说“我还在生气”。', '她后来又说“我已经不生气了”。')
        self.assertEqual(self.data(), {'她说的心情': '已经不生气了'})
        for other in ('她说“她还在生气”。', '我猜她还在生气。', '他说“我还在生气”。', '她说“我还在生气”吗？',
                      '她没说“我还在生气”。', '她好像还在生气。', '她说“我还在生气，别问了”。'):
            self.assertNotIn('她亲口', self.cue(ANGRY, *APOLOGY, other), other)
        self.assertNotIn('她亲口', self.cue(ANGRY, *APOLOGY, (HMM, '她说“我还在生气”。')))
        self.assertNotIn('她亲口', self.cue(ANGRY, *APOLOGY, '她说“我还在生气”。', '她说这是电影台词。'))

    def test_which_person_apologised(self):
        ask = '谁跟谁道的歉？'
        for opening, follow, data in [(FIGHT, JUST_NOW, '你向同桌道歉'), (FIGHT, '她刚跟我道了歉。', '同桌向你道歉'),
                                      (HEAVY, SORRY, '你向朋友道歉'), ('我跟姐姐拌嘴了。', JUST_NOW, '你向姐姐道歉')]:
            self.assertIn('道歉的方向', self.cue(ask, opening, follow))
            self.assertEqual(self.data(), {'道歉的经过': data})
        self.cue(ask, *APOLOGY, HMM, ANGRY, UNSURE)
        self.assertEqual(self.data(), {'道歉的经过': '你向朋友道歉'})
        for start in ('昨晚我和同桌吵了一架吗？', '同桌和她朋友吵了一架。', '昨天我没跟同桌吵架。',
                      '我在写故事，主角和同桌吵了一架。', '她说“我和同桌吵了一架”。', '我跟哥哥吵了一架。'):
            self.assertNotIn('道歉的方向', self.cue(ask, start, JUST_NOW), start)
        for mid in ('我还没有道歉。', '我打算去道歉。', '她想让我道歉。', '我是不是应该跟她道歉？',
                    '我替朋友道了歉。', '我刚跟同学道了歉。', '她说“我已经道过歉了”。'):
            self.assertNotIn('道歉的方向', self.cue(ask, FIGHT, mid), mid)
        self.assertNotIn('道歉的方向', self.cue(ask, FIGHT, JUST_NOW, gaps=(1,)))
        self.assertNotIn('道歉的方向', self.cue(ask, FIGHT, JUST_NOW, flag=(1, 'web_search')))

    def test_do_not_read_a_strangers_mind_from_an_unrelated_message(self):
        for mid in ('咱们先聊别的。', '我和朋友在排练小品。', '我没有真的去道歉。', '她没回我吗？',
                    '他回了个“嗯”。', '她回了个“嗯”。我猜她没生气。', '他回了很多个字。'):
            self.assertNotIn('看不出', self.cue(ANGRY, *APOLOGY, mid), mid)
        for opt in ({'gaps': (3,)}, {'adjacent': False}, {'flag': (2, 'local_reference')}, {'flag': (3, 'web_search')}):
            self.assertNotIn('看不出', self.cue(ANGRY, *APOLOGY, HMM, **opt))
        for q in ('我不想劝她去道歉。', '她说“别劝我道歉”。', '你能不能劝我去道歉？', '我去道歉好不好？'):
            self.assertNotIn('先不劝', self.cue(q, HEAVY))
        self.assertNotIn('他和同桌', self.cue('同桌和朋友吵了一架。'))
        self.assertNotIn('他对朋友', self.cue('我还没跟朋友说。'))


class TalkingLater(Packet):
    def test_a_proposed_time_is_neither_an_invitation_to_her_nor_a_mood_report(self):
        for preview in (True, False):
            self.assertIn('想独处', self.cue(ALONE, *WAITING, REPLIED, preview=preview))
            self.assertIn('先别发消息', self.cue(CONTACT, *WAITING, REPLIED, ALONE, preview=preview))
            self.assertIn('后面还有', self.cue(LATER, ALONE, CONTACT, preview=preview))
            self.assertIn('对方约他', self.cue(DINNER, *TALK[:-1], preview=preview))
            self.assertEqual(self.data(), {'对方提到的时间': '晚饭后'})
            self.assertIn('对方说的时间', self.cue(WHEN, *TALK, preview=preview))
            self.assertEqual(self.data(), {'对方提到的时间': '晚饭后'})
            self.assertIn('还没听到', self.cue(SAID_ANGRY, *TALK, WHEN, preview=preview))
            self.focused()
            self.assertIn('他愿意等', self.cue(WAIT, *TALK, WHEN, SAID_ANGRY, preview=preview))
            self.assertEqual(self.data(), {'对方提到的时间': '晚饭后'})
            self.assertNotIn('我先去吃饭', str(self.packet))
        for when in ('明天', '明早', '下课后', '放学后', '明天下午', '周日', '午饭后'):
            q = '她说“' + when + '我们再聊吧”。'
            self.assertIn('对方说的时间', self.cue(WHEN, q))
            self.assertEqual(self.data(), {'对方提到的时间': when})

    def test_latest_time_replaces_the_previous_time_and_respects_who_spoke(self):
        for who in ('她', '他'):
            def proposal(time):
                return who + '说“' + time + '我们再聊吧。”'
            question = '所以' + who + '想什么时候再聊？'
            self.assertIn('对方说的时间', self.cue(question, proposal('晚饭后'), proposal('明早')))
            self.assertEqual(self.data(), {'对方提到的时间': '明早'})
            self.assertNotIn('晚饭后', str(self.packet))
            self.assertNotIn('他愿意等', self.cue(WAIT, proposal('晚饭后'), proposal('明早')))
            self.assertNotIn('对方说的时间', self.cue(question, proposal('晚饭后'), '她说刚才的约定取消了。'))

    def test_who_is_speaking_must_be_explicit_when_a_quote_stands_alone(self):
        self.assertNotIn('对方约他', self.cue(DINNER))
        self.assertNotIn('对方约他', self.cue(DINNER, '我又补了一句。'))
        self.assertNotIn('对方约他', self.cue(DINNER, '他想听我念台词。', LATER))
        self.assertNotIn('对方约他', self.cue(DINNER, ALONE, CONTACT, '他后来又补了一句。'))
        self.assertNotIn('对方约他', self.cue(DINNER, ALONE, CONTACT, LATER, gaps=(2,)))
        self.assertNotIn('对方约他', self.cue(DINNER, ALONE, CONTACT, LATER, flag=(2, 'local_reference')))
        self.assertNotIn('对方约他', self.cue('“晚饭后我们再聊吧。”你觉得呢？', ALONE, LATER))
        self.assertNotIn('对方约他', self.cue('“晚饭后我们再聊吧。”', ALONE, '他补了一句。'))
        for bad in ('她没说“晚饭后我们再聊吧”。', '他又发了句“晚饭后我们再聊吧”。',
                    '她说“晚饭后我们再聊吧”。后来她又说算了。', '她说“晚饭后我们再聊吧」。',
                    '她说“晚饭后我们再聊吧”吗？', '我想跟她说“晚饭后我们再聊吧”。',
                    '她说“晚饭后你跟她再聊吧”。', '她说“晚饭后我们再聊吧。给我发消息”。'):
            self.assertNotIn('对方说的时间', self.cue(WHEN, bad), bad)
        self.assertNotIn('对方说的时间', self.cue(WHEN, *TALK, adjacent=False))
        self.assertNotIn('对方说的时间', self.cue(WHEN, *TALK, gaps=(8,)))
        self.assertNotIn('对方说的时间', self.cue(WHEN, *TALK[:-1], ('我不知道她会什么时候来。', DINNER)))


    def test_a_time_never_erases_an_emotion_the_speaker_actually_confirmed(self):
        angry = '她说“我还在生气”。'
        reply = '她说“明早我们再聊吧”。'
        for q in (SAID_ANGRY, ANGRY):
            for prior in [(angry, reply), (angry, reply, WHEN), (angry, ALONE, CONTACT, LATER, DINNER)]:
                self.assertIn('她亲口', self.cue(q, *prior))
                self.assertEqual(self.data(), {'她说的心情': '还在生气'})
            self.assertIn('还没听到', self.cue(q, angry, reply, gaps=(1,)))
            self.assertIn('还没听到', self.cue(q, angry, '这事先不说了。', reply))
        self.assertNotIn('她亲口', self.cue(ANGRY, '他说“我还在生气”。', reply))
        self.cue(WHEN, reply, '她后来改口说“周日再聊吧”。')
        self.assertEqual(self.data(), {'对方提到的时间': '周日'})

    def test_apology_cannot_be_in_the_future_or_a_request(self):
        for q in ('我明天会道歉。', '我道歉。', '我还没道歉。', '我应该道歉了吧？', '她叫我道歉。'):
            self.assertNotIn('已经道过歉', self.cue(q))
        self.assertNotIn('不清楚原因', self.cue('那他就是不想理我了吧？', *WAITING[:3]))
        self.assertNotIn('还没听到', self.cue(SAID_ANGRY, *TALK[:-1], '“晚饭后我们再聊吧。”我也答应了。'))


class InvitedFollowup(Packet):
    def test_an_invitation_after_relief_is_a_single_question_about_the_listener(self):
        for q in ('你还有什么想问我的吗？', '小八，你想问我什么？', '还有什么想问我的？'):
            self.assertIn('他刚松了口气', self.cue(q, HMM, ANGRY, RELIEF))
            self.focused()
            self.assertNotIn('生气', str(self.packet[-1]))
            self.assertNotIn('他刚松了口气', self.cue(q, RELIEF, gaps=(1,)))
            self.assertNotIn('他刚松了口气', self.cue(q, '她说她松了口气。'))
        for q in ('你还有什么想问她的吗？', '先别问我了。', '你想问我什么，先别说。', '等等，这个我还没想好，先不说了。'):
            self.assertNotIn('他刚松了口气', self.cue(q, RELIEF))


    def test_not_ready_to_answer_stops_the_topic_even_in_a_single_clause(self):
        from app.ai_turn import topic_transition
        for q in ('等等，这个我还没想好，先不说了。', '等等这个我还没想好先不说了', '小八 这个我还没想好 先不说了',
                  '我还没想清楚，先不聊了吧。', '等一下,这个问题我还没想好,先不回答了.'):
            self.assertEqual('stop', topic_transition(q), q)
            self.assertIn('还没想好', self.cue(q, RELIEF, '你还有什么想问我的吗？'))
            self.focused()
            self.assertNotIn('那你', self.packet[-1]['content'])
        for q in ('她说“这个我还没想好，先不说了”。', '我还没想好从哪讲。', '我想知道“先不说了”是什么意思。',
                  '“等等，这个我还没想好，先不说了。”翻译成英文。', '我还没想好怎么邀请她。'):
            self.assertNotEqual('stop', topic_transition(q))
        self.assertNotIn('他还没想好怎么答', self.cue('我还没想好，先不聊了，给我挑部电影吧。'))


class ApologyInHerStory(Packet):
    def test_a_short_followup_needs_no_invented_lines_or_reactions(self):
        for q in ('你后来道歉了吗？', '你当场就道歉了吗？', '什么时候跟她道歉的？', '后来你跟她道了歉吗？'):
            cue = self.cue(q, (MISTAKE, '我先喊了一句快来猜字谜。'))
            self.assertIn('到看花火时才', cue, q)
            self.assertIn('自己道歉', cue)
            self.assertEqual(self.turn.references.knowledge, (CARE,))
            self.assertNotIn('快来猜字谜', str(self.packet))
            self.focused()
        self.assertIn('道歉的原因', self.cue('你当时为什么道歉？', MISTAKE))
        self.focused()

    def test_do_not_take_over_the_listeners_own_apology(self):
        for prior in ('我也跟朋友说重了。', '我和同桌吵了一架。', '你把话说重了。', '我刚才说错了。'):
            self.assertNotIn('自己道歉', self.cue('你后来道歉了吗？', MISTAKE, prior))
        for options in ({'adjacent': False}, {'gaps': (1,)}, {'flag': (0, 'web_search')}):
            self.assertNotIn('自己道歉', self.cue('你后来道歉了吗？', MISTAKE, **options))
        for q in ('你让我跟她道歉吗？', '她后来道歉了吗？', '我后来道歉了吗？', '假如是你会道歉吗？',
                  '你替我向她道歉吧。', '“你后来道歉了吗？”怎么翻译？'):
            self.assertNotIn('自己道歉', self.cue(q, MISTAKE))


class ConversationalVariants(Packet):
    def test_name_and_wording_questions_can_be_asked_in_either_order(self):
        start = '你还记得第一次在网上有人回复你吗？'
        name, text = '你记得对方的名字吗？', '还记得他说了啥吗？'
        mine = '给你留第一条评论的会不会是我？'
        for pair in ((name, text), (text, name)):
            for i, question in enumerate(pair):
                self.assertIn('不确定那个人' if question == name else '原话', self.cue(question, start, *pair[:i]))
                self.assertEqual(self.turn.references.knowledge, (SITE,))
            self.assertIn('没法确认是他', self.cue(mine, start, *pair))
            self.assertIn('当时有多高兴', self.cue('那会儿你开心吗？', start, *pair, mine))
        self.assertNotIn('没法确认是他', self.cue(mine, '你记得第一次收到我寄给你的卡片吗？'))
        self.assertNotIn('不确定那个人', self.cue(name, start, '我也想给我的猫取个名字。'))
        self.assertNotIn('记不清原话', self.cue(text, start, '那个叫小夜的人来过了。'))
        self.assertNotIn('当时有多高兴', self.cue('那会儿你开心吗？', start, name, gaps=(1,)))

    def test_alternate_description_of_duration_and_repeat_count(self):
        clip = '我把自己拍的短片发到网上了。'
        self.cue('为了这六秒我剪了两个晚上。', clip, '才六秒。')
        self.assertEqual(self.data(), {'制作耗时': '两个晚上', '作品时长': '六秒'})
        self.assertNotIn('花在作品上的时间', self.cue('为了这五秒我剪了两个晚上。', clip, '才六秒。'))
        start = ('刚刚收到了第一条评论。', '他就写了三个字。', '是“等更新”。', '我来回看了六遍。')
        read, times = '他写的什么来着？', '我看了多少遍了？'
        self.cue(read, *start)
        self.assertEqual(self.data(), {'留言内容': '等更新'})
        self.cue(times, *start, read)
        self.assertEqual(self.data(), {'回去看的次数': '六遍'})
        self.assertIn('换成你', self.cue('小八你也会这样吗？', *start, read, times))
        self.assertNotIn('他想听那条留言', self.cue('她写的什么来着？', *start))
        self.assertNotIn('他想听那条留言', self.cue(read, SENT, COUNT, QUOTE))
        self.assertNotIn('换成你也会', self.cue('你也会这样吗？', '我很喜欢看电视。'))

    def test_comments_on_work_that_the_recipient_made(self):
        texts = ('室友给我画的画留了一句话。', '她只写了两个字。', '“好看”。')
        self.cue('那两个字是我写给她的吗？', *texts)
        self.assertEqual(self.data(), {'留言人': '你的室友', '收留言的人': '你'})
        self.cue('我收到的那句留言写了什么？', *texts, DIRECTION)
        self.assertEqual(self.data(), {'留言内容': '好看'})
        self.cue(DIRECTION, '我给同学拍的照片留了句评论。')
        self.assertEqual(self.data(), {'留言人': '你', '收留言的人': '你的同学'})
        self.assertIn('假如你收到', self.cue('假如你也收到这样一句呢？', COMMENT, REPEAT))
        for other in ('室友给另一个同学画的画留了一句话。', '我在想室友会给我的画留一句什么话。', '室友给我画了一幅画。'):
            self.assertNotIn('谁给谁留言', self.cue(DIRECTION, other))

    def test_mark_as_punctuation_and_an_explanation_in_the_listeners_own_words(self):
        for char, name in (('？', '问号'), ('?', '问号'), ('!', '感叹号'), ('。', '句号')):
            intro = (FIRST, '就一个“' + char + '”。')
            self.assertIn(name + '看不出', self.cue('她是不是不喜欢我的画？', *intro))
            self.cue('刚才的评论是什么来着？', *intro)
            self.assertEqual(self.data(), {'收到的评论': '一个' + name})
        intro = (FIRST, '就一个“？”。', '她是不是没看懂？', '她是不是不喜欢我的画？')
        self.assertIn('没看懂', self.cue(intro[2], *intro[:2]))
        self.assertIn('问号看不出', self.cue(intro[3], *intro[:3]))
        self.assertIn('小猫', self.cue('问过了，是她家小猫按的。', *intro))
        self.assertNotIn('猜不出给他留言', self.cue(GUESSED, *intro, '我猜是她家小猫按的。'))
        self.assertNotIn('猜不出给他留言', self.cue(GUESSED, *intro, '问过了，是他家小猫按的。'))
        self.assertIn('亲口说喜欢', self.cue('所以她到底喜不喜欢呢？', *intro, '她说“我很喜欢这幅画”。'))
        for bad in ('就一个“？？”。', '你说就一个问号？', '一个“？』。', '“？”。她不喜欢我。'):
            self.assertNotIn('问号看不出', self.cue(DISLIKE, FIRST, bad))

    def test_an_acknowledgement_is_not_forgiveness(self):
        prior = ('我跟姐姐拌嘴了。', '后来我跟她道了歉。', '她就回了句“知道了”。')
        q = '那她是不是原谅我了？'
        told = '她后来又说“我还在生气”。'
        when = '她又说“明天早上再聊吧”。'
        timing = '她说什么时候聊？'
        self.assertIn('不能确定她原谅', self.cue(q, *prior))
        self.assertIn('她亲口', self.cue('她现在还生气吗？', *prior, q, told))
        self.assertEqual(self.data(), {'她说的心情': '还在生气'})
        self.cue(timing, *prior, q, told, when)
        self.assertEqual(self.data(), {'对方提到的时间': '明天早上'})
        self.cue('是谁跟谁道歉来着？', *prior, q, told, '她现在还生气吗？', when, timing)
        self.assertEqual(self.data(), {'道歉的经过': '你向姐姐道歉'})
        self.assertNotIn('不能确定她原谅', self.cue(q, *prior, '她说“我原谅你了”。'))
        self.assertNotIn('道歉的方向', self.cue('谁跟谁道歉来着？', *prior, '后来我碰到朋友了。', when, timing))

    def test_a_named_friend_and_an_explicit_request_for_time_alone(self):
        wish = '朋友跟我说她想自己待一会儿。'
        contact = '那我现在要不要给朋友发消息？'
        lead = '她又补了一句。'
        self.assertIn('先别发消息', self.cue(contact, wish))
        self.cue('那她说什么时候聊来着？', wish, contact, lead, '“下课以后再聊。”')
        self.assertEqual(self.data(), {'对方提到的时间': '下课以后'})
        self.assertNotIn('对方约他', self.cue(DINNER, wish, contact, '他又补了一句。'))
        self.assertNotIn('先别发消息', self.cue(CONTACT, '她说他想自己待一会儿。'))
        self.assertNotIn('先别发消息', self.cue(contact, '姐姐跟我说他想自己待一会儿。'))
        self.cue('现在呢，她想什么时候再聊？', '她改口说“明天上午再聊吧”。')
        self.assertEqual(self.data(), {'对方提到的时间': '明天上午'})


class CommentAttribution(Packet):
    def test_the_artist_can_say_it_the_other_way_around(self):
        for opening in ('画画的人是我。', '其实画这幅画的人是我。', '画插画的人是我。'):
            self.assertIn('没见过画面', self.cue(opening))
            self.assertIn('看不见', self.cue('你看得到吗？', opening))
        for other in ('画画的人是我同学。', '画画的人是我吗？', '他说“画画的人是我”。', '画画的人是我才怪。'):
            self.assertNotIn('没见过画面', self.cue(other))

    def test_the_reader_is_the_one_being_congratulated(self):
        prior = ('室友给我画的画留了一句话。', '她只写了两个字。')
        self.assertIn('对方夸的是他', self.cue('“好看”。', *prior))
        self.assertEqual(self.data(), {'留言内容': '好看'})
        self.assertNotIn('对方夸的是他', self.cue('“好看”。', '我给室友的画留了一句话。', '我只写了两个字。'))
        ask = '我要不要再给她留一句？'
        self.assertIn('回一句谢谢', self.cue(ask, *prior, '“好看”。', HERS.replace('三', '两'), DIRECTION, REPEAT))
        for gap in (('她说先别联系了。',), ('他写的不是这两个字。',), ('我换个话题。',)):
            self.assertNotIn('回一句谢谢', self.cue(ask, *prior, '“好看”。', *gap))
        self.assertNotIn('回一句谢谢', self.cue(ask.replace('她', '他'), *prior, '“好看”。'))
        self.assertNotIn('回一句谢谢', self.cue(ask, SENT, COUNT, QUOTE))

    def test_the_hypothetical_reader_does_not_repeat_the_message(self):
        self.assertIn('换成你', self.cue('你也会这样吗？', *CLIP, REREAD))
        self.focused()
        self.assertNotIn('留言内容', str(self.packet))
        self.assertNotIn('换成你也会', self.cue('你也会这样吗？', *CLIP, '我先出去了。'))

    def test_someone_waiting_for_an_update_did_not_ask_the_assistant_to_make_it(self):
        for text in ('等更新', '期待下一集'):
            line = '“' + text + '”。'
            self.assertIn('已经有人', self.cue(line, FIRST))
            self.assertEqual(self.data(), {'留言内容': text})
            self.assertNotIn('已经有人', self.cue(line, SENT))
            self.assertNotIn('已经有人', self.cue(line, FIRST, '我随便举个例子。'))
