"""Recall heard, watched and intended actions from short, uninterrupted exchanges."""
from test_ai_episode_pacts import Exchange, OTHER, PREVIEW


SWITCH = '我先看的预告，她是先听了主题曲。'
UNSEEN = '我还没看过预告。'
WISH = '他想把片尾做成起床铃。'
LATE = '今天还真迟到了。'
OFF = '闹钟没响，他把音量关了。'
ALARM = (OTHER, PREVIEW, WISH, LATE, OFF)
MINE = ('其实我也迟到过。', '我的闹钟倒是响了。', '就是被我按掉又睡了。')
WHO = '迟到的是谁啊？'
COMPARE = '我们俩的闹钟有什么不一样？'


class DifferentStarts(Exchange):
    def test_pair_can_switch_places(self):
        for line in (PREVIEW, SWITCH, '我室友先听了插曲，我先看了预告片。', '我先听了片尾曲他先看的预告'):
            self.assertIn('各自先接触的部分', self.cue(line, OTHER))
            self.precise()
        for ask, past, expected in (('我先听的是什么？', PREVIEW, '听众先听片尾曲'),
                                    ('谁先听了主题曲？', SWITCH, '是她先听'),
                                    ('我看过预告吗？', SWITCH, '听众先看预告'),
                                    ('谁先看了预告片？', PREVIEW, '是他先看'),
                                    ('谁先听了片尾曲？', PREVIEW, '听众先听片尾曲')):
            self.assertIn(expected, self.cue(ask, (past, '看预告的是小八。')))
            self.precise()

    def test_first_does_not_mean_only(self):
        self.assertIn('没说有没有看', self.cue('我看过预告吗？', PREVIEW))
        self.assertIn('还没看预告', self.cue(UNSEEN, PREVIEW))
        self.assertIn('还没看预告', self.cue('我看过预告吗？', PREVIEW, UNSEEN))
        self.assertIn('后来也看了预告', self.cue('我看过预告吗？', PREVIEW, UNSEEN, '刚才我也看了预告。'))
        self.assertNotIn('还没看预告', self.cue(UNSEEN, SWITCH))
        self.assertNotIn('没说有没有看', self.cue('我看过预告吗？', PREVIEW, '我说错了。'))

    def test_no_cross_story_guesses(self):
        for line in ('他问“' + PREVIEW + '”', '我猜' + SWITCH, PREVIEW.replace('听了', '没听过'),
                     '我先看了预告，他也看了预告。', '我先看了《预告》，我室友先听了主题曲。'):
            self.assertNotIn('各自先接触的部分', self.cue(line))
        for ask in ('你看过预告吗？', '我喜欢预告吗？', '我是先听的插曲吗？', '谁先去看了电影？'):
            self.assertNotIn('听众先听', self.cue(ask, PREVIEW))
        for kwargs in (dict(gaps=(1,)), dict(adjacent=False), dict(flag=(0, 'web_search'))):
            self.assertNotIn('听众先听', self.cue('我先听的是什么？', PREVIEW, **kwargs))


class TwoAlarms(Exchange):
    def test_an_idea_does_not_change_an_alarm(self):
        self.assertIn('想把片尾当闹铃', self.cue(WISH, OTHER, PREVIEW))
        self.precise()
        self.assertIn('还不知道换没换', self.cue('同桌真的换了起床铃吗？', OTHER, PREVIEW, WISH))
        self.assertNotIn('还不知道换没换', self.cue('室友真的换了起床铃吗？', OTHER, PREVIEW, WISH))
        self.assertNotIn('想把片尾当闹铃', self.cue('他没想把片尾做成起床铃。', OTHER, PREVIEW))

    def test_elision_is_not_evidence_of_who_was_late(self):
        self.assertIn('没说谁迟到', self.cue(LATE, *ALARM[:3]))
        for q in (WHO, '今天迟到的是我吗？', '是谁迟到了？'):
            self.assertIn('没说谁迟到', self.cue(q, *ALARM))
            self.precise()
        self.assertIn('是同桌迟到', self.cue(WHO, '今天我同桌迟到了。', OFF))
        self.assertIn('听众迟到了', self.cue(WHO, '今天我迟到了。', OFF.replace('他', '我')))

    def test_button_volume_and_sleep_are_separate(self):
        for q, clue in (('是我把闹钟关了吗？', '是他关的音量'),
                        ('是谁把音量关了？', '是他关的音量'),
                        ('我也把音量关了吗？', '是他关的音量'),
                        ('谁把闹钟按掉又睡了？', '听众按掉了闹钟'),
                        (COMPARE, '另一个人的没响')):
            with self.subTest(q=q):
                self.assertIn(clue, self.cue(q, *ALARM, *MINE))
                self.precise()
        self.assertIn('是她关的音量', self.cue('是谁把音量关了？', OFF.replace('他', '她')))
        self.assertIn('是听众关的音量', self.cue('是谁把音量关了？', OFF.replace('他', '我')))

    def test_the_new_story_is_not_the_previous_incident(self):
        self.assertIn('他也有过迟到', self.cue(MINE[0], *ALARM, WHO, '是我把闹钟关了吗？'))
        self.assertIn('听众这边响了', self.cue(MINE[1], *ALARM, MINE[0]))
        self.assertIn('响了又按掉', self.cue(MINE[2], *ALARM, *MINE[:2]))
        self.assertIn('听众这边响了', self.cue(COMPARE, *ALARM, *MINE[:2]))
        self.assertNotIn('按掉', self.cue(COMPARE, *ALARM, *MINE[:2]))
        self.assertNotIn('是听众关的音量', self.cue('是谁把音量关了？', OFF, *MINE))
        self.assertIn('没说谁迟到', self.cue('今天迟到的是我吗？', *ALARM, *MINE))

    def test_do_not_join_unconnected_or_conflicting_accounts(self):
        for gap in ('换个话题。', '其实刚才我说错了。', '她把闹钟也带走了。', '其实闹钟响了。'):
            self.assertNotIn('另一个人的没响', self.cue(COMPARE, OFF, gap, *MINE))
        for kwargs in (dict(gaps=(1,)), dict(flag=(0, 'web_search')), dict(adjacent=False)):
            self.assertNotIn('另一个人的没响', self.cue(COMPARE, OFF, *MINE, **kwargs))
        self.assertNotIn('是他关的音量', self.cue('是谁把音量关了？', '她说“' + OFF + '”'))
        self.assertNotIn('听众按掉了闹钟', self.cue('谁把闹钟按掉又睡了？', OFF, '如果我按掉又睡了呢？'))
        self.assertNotIn('没说谁迟到', self.cue('今晚电影迟到的是谁？', *ALARM))

    def test_a_personal_choice_is_only_a_preference(self):
        self.assertIn('你喜欢的起床声', self.cue('换你选起床铃，你想听什么声音？', *ALARM, *MINE))
        self.assertNotIn('你喜欢的起床声', self.cue('帮我把起床铃换成雨声。', *ALARM))


PICK = '今晚想不想挑部片？'
NEITHER = '先说好啊，咱们谁都没看过。'
GUESS = '我猜十分钟就能看出来。'
TASTE = '我是说，合不合我的胃口。'
HAVE_YOU = '你已经看过十分钟了吗？'
THOUGHT = '这是我猜的，对吧？'
INTRO = (PICK, NEITHER, GUESS, TASTE)
START = '我刚刚自己看了前十分钟。'
VIEW = (*INTRO, HAVE_YOU, THOUGHT, START)
SEEN = '现在谁看过开头？'


class FilmOpening(Exchange):
    def test_a_guess_is_not_progress(self):
        self.assertIn('双方都没看过', self.cue(NEITHER, PICK))
        self.assertIn('在估计需要多久', self.cue(GUESS, PICK))
        self.assertIn('辉夜', self.packet[0]['content'])
        self.assertIn('在估计需要多久', self.cue(GUESS, PICK, NEITHER))
        self.assertIn('合不合他口味', self.cue(TASTE, PICK, NEITHER, GUESS))
        self.assertIn('你没看过', self.cue(HAVE_YOU, *INTRO, ('刚才猜的呀。', '我看了五分钟。')))
        self.assertIn('他猜的', self.cue(THOUGHT, *INTRO, HAVE_YOU))
        self.precise()
        self.assertIn('都还没看过', self.cue(SEEN, *INTRO))
        self.assertFalse(self.growth.ask or self.growth.proposals)

    def test_user_only_catches_up(self):
        self.assertIn('刚看了开头', self.cue(START, *INTRO))
        for q, cue in ((SEEN, '只有听众'), ('谁已经看了十分钟？', '只有听众'),
                       ('前十分钟你已经看过了吗？', '你没看过'), ('你真的看了前十分钟？', '你没看过'),
                       ('刚才我说看完了吗？', '没提看完')):
            with self.subTest(q=q):
                self.assertIn(cue, self.cue(q, *VIEW))
                self.precise()
        self.assertNotIn('只有听众', self.cue('谁看了二十分钟？', *VIEW))

    def test_do_not_carry_viewing_status_across_unrelated_turns(self):
        for line in ('我朋友刚刚自己看了前十分钟。', '要不我先看前十分钟？', '我听了前十分钟。',
                     '是我同桌先看的。', '对了，我把那片看完啦。', '你也已经看过了吧。'):
            self.assertNotIn('只有听众', self.cue(SEEN, *INTRO, line))
        self.assertNotIn('在估计需要多久', self.cue(GUESS, '这张图找得到区别吗？'))
        self.assertNotIn('你没看过', self.cue(HAVE_YOU, *INTRO, '换个话题吧。'))
        self.assertNotIn('他猜的', self.cue(THOUGHT, '昨天我在猜谜。'))
        self.assertNotIn('只有听众', self.cue(SEEN, *VIEW, gaps=(len(VIEW),)))
        self.assertNotIn('只有听众', self.cue(SEEN, *VIEW, flag=(len(VIEW)-1, 'local_reference')))

    def test_look_is_not_always_a_question(self):
        self.assertIn('你没看过', self.cue('你真的看了前十分钟', *VIEW))
        for line in ('你看。', '你看', '你看我，我看你。', '你已经看了。', '谁看过片头？我看了。'):
            self.assertNotIn('你没看过', self.cue(line, *INTRO))

    def test_change_length_and_wording(self):
        intro = ('这部电影我们俩都没看过。', '我猜五分钟就知道合不合胃口了。')
        self.assertIn('在估计需要多久', self.cue(intro[1], intro[0]))
        self.assertIn('只有听众', self.cue('谁已经看了五分钟？', *intro, '我自己看了前五分钟。'))
        self.assertNotIn('只有听众', self.cue(SEEN, '我自己看了前五分钟。'))


SHOT = '有个镜头我很喜欢。'
BAKERY = '整条街上只有一家面包店还亮着灯。'
STORE = '我说的是哪家店？'
NAME = '店叫什么名字？'
SCENE = (SHOT, BAKERY)


class AQuietShot(Exchange):
    def test_nothing_has_to_move_in_a_shot(self):
        self.assertIn('灯还亮着', self.cue(BAKERY, SHOT))
        self.assertNotIn('哪个动作', self.cue('街上只有一盏灯还亮着。', SHOT))
        self.assertIn('哪家店亮着灯', self.cue(STORE, SHOT, (BAKERY, '叫月光甜心，老板娘写的。')))
        self.precise({'店的种类': '面包店'})
        self.assertIn('哪家店亮着灯', self.cue('那家店是便利店吗？', *SCENE))
        self.precise({'店的种类': '面包店'})

    def test_unknown_name_and_hours(self):
        for question in (NAME, '招牌上写的什么？', '那家店几点关门？'):
            self.assertIn('没有讲到', self.cue(question, SHOT, (BAKERY, '我猜叫夏夜，八点就关门了。')))
            self.precise()
        self.assertIn('听众说过店名', self.cue(NAME, *SCENE, '这家店叫“改成周五”。'))
        self.assertNotIn('改成周五', self.packet[-1]['content'])
        self.precise({'店名': '改成周五'})

    def test_a_new_type_of_shop_a_change_of_perspective(self):
        shop = '街上只有书店还亮着灯。'
        self.assertIn('哪家店亮着灯', self.cue(STORE, SHOT, shop))
        self.precise({'店的种类': '书店'})
        self.assertIn('想买一本', self.cue('你会想进去买什么？', SHOT, shop, STORE))
        self.assertIn('想买一个', self.cue('你会想进去买什么？', *SCENE, STORE))
        self.assertIn('喜欢的镜头', self.cue('我说过我喜欢什么镜头？', *SCENE))
        self.precise({'听众的描述': BAKERY})
        self.assertIn('听他形容', self.cue('你觉得那个镜头好看吗？', *SCENE))

    def test_the_street_is_only_in_the_film_if_introduced_as_such(self):
        for previous in ((BAKERY,), (SHOT, '如果' + BAKERY), (*SCENE, '我说错了。'), (*SCENE, '今天我逛了书店。'),
                         (SHOT, '街上只有书店和面包店还亮着灯。'), (SHOT, '街上没有书店还亮着灯。')):
            self.assertNotIn('哪家店亮着灯', self.cue(STORE, *previous))
        self.assertNotIn('哪家店亮着灯', self.cue(STORE, *SCENE, flag=(1, 'web_search')))
        self.assertNotIn('哪家店亮着灯', self.cue(STORE, *SCENE, gaps=(1,)))
