"""A poster is a conversation starter, not a view into the listener's cinema."""
from test_ai_speaking_turns import Exchange

from app.ai_knowledge import wants_sources


WAIT = '我在电影院门口等朋友。'
WHICH = '你想看哪张海报？'
EMPTY = '还没跟你说有什么电影呢。'
LIKE = '你也爱看海报吗？'
HERE = '她来了。'
GO = '我去看电影啦。'
BYE = '回头聊。'
TWO = '门口有两张海报。'
POSTERS = '电影院门口有两张海报。'
ART = '我在看电影海报。'
PAIR = '一张是雨里的车站，一张是海边的灯塔。'
SIDES = '左边是一只猫，右边是一艘船。'
PICK = '你选左边还是右边？'
THEIRS = '你刚才选的哪张？'
MINE = '那我选了什么？'
FIRST = '我选左边那只猫。'


class AtTheDoor(Exchange):
    def test_whose_habit_when_he_asks_again(self):
        history = (WAIT, ('你会看海报的哪里？', '我先看画面，感觉氛围对了再找片名。'))
        share = '我会先看导演的名字。'
        reaction = self.cue(share, *history)
        self.assertIn('下回我也', reaction)
        self.assertIn('到这里就停', reaction)
        for q in ('你刚才说你先看什么？', '那你呢？'):
            hers = self.cue(q, *history, share)
            self.assertIn('问你刚才说的习惯', hers)
            self.assertIn('“我会先看画面”', hers)
            for other in ('我刚才说我先看哪儿？', '那我呢？'):
                his = self.cue(other, *history, share, q)
                self.assertIn('问自己刚才说的习惯', his)
                self.assertIn('“你会先看导演”', his)
                self.assertNotIn('“我会先看导演”', his)

    def test_the_first_credit_on_the_poster_is_not_a_lookup(self):
        for line in ('我先找导演。', '小八，谁先找导演？', '我先找主演，然后看画面。'):
            self.assertFalse(wants_sources(line), line)
        self.assertIn('“你会先看导演”', self.cue('谁先找导演？', WAIT, '我先找导演。'))
        for line in ('帮我先找导演。', '这部电影谁是导演？', '帮我先找导演的资料。', '我先找导演，他叫什么名字？'):
            self.assertTrue(wants_sources(line), line)

    def test_looking_at_the_director_credit_is_not_asking_for_a_name(self):
        for text in ('我会先看导演的名字。', '小八，谁会先看导演？', '八千代，我会先看演员表。'):
            self.assertFalse(wants_sources(text), text)
        for q in ('导演是谁？', '这部片子的导演叫什么名字？', '我先看导演《雨天》',
                  '导演和演员表，先查一下。', '我会先看导演的名字，能帮我查一下吗？'):
            self.assertTrue(wants_sources(q), q)
            self.assertNotIn('你会先看导演', self.cue(q, WAIT, LIKE, '我会先看导演的名字。'))

    def test_waiting_does_not_give_the_listener_the_users_companion(self):
        for whom in ('我哥', '同学', '我朋友'):
            msg = self.cue('我在影院门口等' + whom + '。')
            self.assertIn('海报', msg)
            self.assertNotIn('猜片名', msg)
            self.assertIn('片名', self.cue(LIKE, '我在影院门口等' + whom + '。'))
            self.assertNotIn('我在影院等人时', msg)
            self.assertNotIn(whom, msg)
            self.short()

    def test_trying_the_listeners_habit_does_not_invent_poster_details(self):
        first = ('你会看海报的哪里？', '我先看画面，感觉氛围对了再找片名。')
        for part in ('导演', '演员表', '上映日期'):
            line = '我会先看' + part + '。'
            cue = self.cue(line, WAIT, first)
            self.assertIn('下', cue)
            self.assertIn('先看' + part, cue)
            self.assertNotIn('角落里', cue)
            self.assertIn('“我会先看画面”', self.cue('那你呢？', WAIT, first, (line, '下次我也试试先看' + part + '。')))
            self.short()

    def test_a_question_does_not_name_the_films(self):
        for preview in (True, False):
            for request in (WHICH, '你想看哪一张？', '小八，你会选哪张海报？'):
                with self.subTest(request=request):
                    self.assertIn('哪几张', self.cue(request, WAIT, preview=preview))
                    self.short()
            self.assertIn('不追问', self.cue(WHICH, (WAIT, '你在等谁呀？'), preview=preview))
            self.assertIn('还不知道', self.cue(EMPTY, WAIT, (WHICH, '我选那部有猫的电影。'), preview=preview))
            self.short()
            self.assertNotIn('猫', str(self.packet))
            self.assertIn('片名', self.cue(LIKE, WAIT, WHICH, EMPTY, preview=preview))
            self.short()

    def test_who_arrived_is_distinct_from_who_was_expected(self):
        bro = '我在影院门口等我哥。'
        waiting = '他还没到。'
        unknown = '他到了吗？'
        found = '我哥来了。'
        who = '谁到了？'
        self.assertIn('还不知道', self.cue(unknown, bro))
        self.assertIn('还不知道', self.cue(who, bro))
        self.assertIn('“哥哥还没到”', self.cue(unknown, bro, waiting))
        self.assertIn('“哥哥”', self.cue('谁还没来？', bro, waiting))
        self.assertIn('“哥哥”', self.cue(who, bro, waiting, LIKE, found))
        self.assertIn('“哥哥到了”', self.cue('我哥来了吗？', bro, found))
        self.assertIn('“朋友到了”', self.cue('人来了没？', WAIT, HERE, TWO))
        self.assertIn('“朋友”', self.cue('刚才谁来了？', WAIT, HERE, ART, PAIR))
        self.assertIn('“朋友还没到”', self.cue('她到了吗？', WAIT, HERE, '她还没来。'))
        for line in ('她可能到了。', '她到了吗？', '有人到了。', '她说她快到了。', '“她来了”怎么翻译？'):
            self.assertNotIn('“朋友到了”', self.cue('她到了吗？', WAIT, line))
        self.assertNotIn('“哥哥到了”', self.cue('她到了吗？', bro, found))
        self.assertNotIn('“哥哥”', self.cue(who, bro, '她来了。'))
        self.assertNotIn('“哥哥”', self.cue(who, bro, found, GO))
        self.assertNotIn('“哥哥”', self.cue(who, bro, found, '去吃饭了。'))
        self.assertNotIn('“哥哥”', self.cue(who, bro, found, gaps=(1,)))

    def test_an_arrival_question_asking_for_a_name_is_distinct_from_a_status(self):
        start = '我在影院门口等我妈。'
        for question in ('我在等谁？', '谁来了？'):
            self.assertIn('用两个字回答', self.cue(question, start, HERE))
            self.assertIn('只说“妈妈”', self.cue(question, start, HERE))
        self.assertNotIn('用两个字回答', self.cue('她到了吗？', start, HERE))
        self.assertNotIn('用两个字回答', self.cue('谁来了？', start))

    def test_arrival_and_leaving_end_the_detour(self):
        history = (WAIT, WHICH, EMPTY, LIKE)
        self.assertIn('等的人到了', self.cue(HERE, *history))
        self.short()
        self.assertIn('“朋友”', self.cue('我在等谁来着？', *history, HERE))
        self.assertIn('看得开心', self.cue(GO, *history, HERE))
        self.short()
        for goodbye in (BYE, '回头再聊！', '待会儿聊。', '小八，下次聊。'):
            with self.subTest(bye=goodbye):
                self.assertIn('回头聊', self.cue(goodbye, *history, HERE, GO))
                self.short()
        self.assertNotIn('等的人到了', self.cue(HERE, '我在影院门口等我哥。', LIKE))
        self.assertNotIn('看得开心', self.cue('我昨天去看电影了。', *history, HERE))

    def test_do_not_keep_a_poster_alive_across_unrelated_turns(self):
        for context in ((), ('我在车站等朋友。',), ('我在画电影海报。',), ('下面是角色说的话。', WAIT),
                        (WAIT, '我看了一本书。'), (WAIT, '我在电影院门口等朋友吗？'),
                        ('她说“我在电影院门口等朋友”。',)):
            self.assertNotIn('哪几张', self.cue(WHICH, *context))
        for options in (dict(adjacent=False), dict(gaps=(1,)), dict(flag=(0, 'web_search')),
                        dict(flag=(0, 'local_reference'))):
            self.assertNotIn('哪几张', self.cue(WHICH, WAIT, **options))
        for q in ('我去看电影吗？', '我去看电影了这句怎么翻译？', '我不去看电影了。', '让她去看电影吧。'):
            self.assertNotIn('看得开心', self.cue(q, WAIT))
        self.assertNotIn('回头聊', self.cue('“回头聊”还有别的说法吗？', WAIT, GO))

    def test_a_poster_habit_can_be_mine_yours_or_both(self):
        direct = '谁会先看导演？'
        role = '我会先看导演的名字。'
        hers = (LIKE, role)
        self.assertIn('“我会先看导演”', self.cue(direct, WAIT, hers))
        self.assertIn('“我会先看导演”', self.cue(direct, WAIT, hers, '我喜欢先看片名。'))
        self.assertIn('“你会先看片名”', self.cue('谁会先看片名？', WAIT, hers, '我喜欢先看片名。'))
        self.assertIn('“咱俩都会先看导演”', self.cue(direct, WAIT, hers, role))
        self.assertIn('“我还不知道呢”', self.cue(direct, WAIT, (LIKE, '嗯。')))
        self.assertIn('“我还不知道呢”', self.cue('谁会先看上映日期？', WAIT, hers, role))
        self.assertIn('“你会先看导演”', self.cue(direct, WAIT, (LIKE, '我猜你会先看导演。'), role))
        self.assertNotIn('“我会先看导演”', self.cue(direct, (WAIT, role)))
        for clue in ('我会先看导演？', '我猜你会先看导演。', '我偶尔会先看导演。', '她说“我会先看导演。”'):
            self.assertIn('“我还不知道呢”', self.cue(direct, WAIT, (LIKE, clue)))
        self.assertNotIn('“我会先看导演”', self.cue(direct, WAIT, hers, flag=(1, 'local_reference')))
        self.assertNotIn('“我会先看导演”', self.cue(direct, WAIT, hers, '那我去看电影啦。'))

    def test_a_second_look_does_not_replace_the_first(self):
        prompt = '你会看海报的哪里？'
        reply = '我先看画面，感觉氛围对了再找片名。'
        role = '我会先看导演的名字。'
        own = '谁先看画面？'
        for answer in (reply, '我先看画面，然后找片名。', '我先看画面再看片名。', '我先看画面。'):
            h = (WAIT, (prompt, answer), role)
            with self.subTest(answer=answer):
                self.assertIn('“我会先看画面”', self.cue(own, *h))
                self.short()
                self.assertIn('“我还不知道呢”', self.cue('谁先看片名？', *h))
                self.assertIn('“你会先看导演”', self.cue('谁会先看导演？', *h))
                self.assertIn('“我会先看画面”', self.cue('你刚才说你先看什么？', *h))
                self.assertIn('“你会先看导演”', self.cue('我刚才说我先看哪儿？', *h))
                self.assertIn('“我会先看画面”', self.cue('那你呢？', *h))
                self.assertIn('“你会先看导演”', self.cue('那我呢？', *h, '那你呢？'))
                self.assertIn('“咱俩都会先看画面”', self.cue(own, *h, '我先看画面，再找导演。'))
        swapped = (WAIT, (prompt, '我先找片名，再看画面。'), '我喜欢先看画面。')
        self.assertIn('“你会先看画面”', self.cue(own, *swapped))
        self.assertIn('“我会先看片名”', self.cue('谁先找片名？', *swapped))
        self.assertIn('“我会先看片名”', self.cue('那你呢？', *swapped, own))
        self.assertIn('“你会先看画面”', self.cue('那我呢？', *swapped, own))
        self.assertIn('“我会先看画面”', self.cue(own, WAIT, ('你看海报会先看什么？', reply)))

    def test_uncertain_or_quoted_preferences_do_not_become_her_habit(self):
        q = '谁先看画面？'
        hers = '我会先看画面'
        for answer in ('我先看画面？', '我先看画面，才怪。', '我先看画面，算了。', '我先看画面，又不是每次。',
                       '我猜你会先看画面。', '我先看画面还是先找片名呢？', '她说“我先看画面。”',
                       '我先看画面。其实是先找片名。', '我可能会先看画面。', '我先看画面，然后也许会看片名。'):
            self.assertNotIn(hers, self.cue(q, WAIT, (LIKE, answer)))
        self.assertNotIn(hers, self.cue(q, (WAIT, '我先看画面。')))
        h = (WAIT, (LIKE, '我先看画面。'), '我喜欢先看导演。')
        for later in (HERE, TWO, WHICH, '我想听完片尾曲。', '我在写台词。', '我们聊点别的吧。'):
            self.assertNotIn(hers, self.cue('那你呢？', *h, later))
        for setting in (dict(flag=(1, 'web_search')), dict(gaps=(2,)), dict(adjacent=False)):
            self.assertNotIn(hers, self.cue(q, *h, **setting))
        self.assertNotIn(hers, self.cue('我刚才说你先看什么？', *h))
        self.assertNotIn(hers, self.cue('你刚才说我先看什么？', *h))
        self.assertNotIn('你会先看导演', self.cue('那我呢？', *h, HERE))

    def test_a_habit_is_not_a_request_to_supply_a_title(self):
        self.assertIn('第一眼', self.cue(ART))
        self.assertNotIn('第一眼看见了什么', self.cue(ART, ('你在做什么？', '你呢？')))
        self.assertIn('遮住片名', self.cue(LIKE, WAIT, WHICH, EMPTY))
        self.assertIn('先看画面', self.cue('你会看海报的哪里？', WAIT))
        self.assertIn('问自己刚才说的习惯', self.cue('谁会先看导演？', WAIT, LIKE, '我会先看导演的名字。'))
        self.short()

    def test_taste_is_the_assistants_own(self):
        for line in (LIKE, '你爱看电影海报吗？', '你会看海报的哪里？', '你喜欢研究海报吗？'):
            self.assertIn('片名', self.cue(line, '我在影院门口等我哥。'))
            self.short()
        self.assertIn('你会先看导演', self.cue('谁会先看导演？', WAIT, LIKE, '我会先看导演的名字。'))
        self.assertNotIn('你会先看导演', self.cue('谁会先看导演？', WAIT, (LIKE, '我会先看导演的名字。')))
        history = ('我在影院门口等我哥。', LIKE, '我会先看导演的名字。', '谁会先看导演？')
        self.assertIn('陪他等', self.cue('他还没到。', *history))
        self.assertIn('等的人到了', self.cue('他到了。', *history, '他还没到。'))
        self.assertIn('看得开心', self.cue('我去看电影了。', *history, '他到了。'))
