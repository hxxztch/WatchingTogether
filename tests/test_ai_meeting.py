"""What a friend can know while hearing about a meeting from a distance."""
from test_ai_speaking_turns import Exchange


SCHOOL = '我去学校接妹妹。'
WAIT = '我在校门口等我弟。'
TRAIN = '我刚从火车站接到姐姐。'
HOME = '哥哥来接我下班。'
WHO = '所以是谁接谁？'


class MeetingOpenings(Exchange):
    def test_repeat_only_the_role_for_an_unnamed_person(self):
        for relation in ('朋友', '室友', '老师', '同学', '同事', '弟弟'):
            for q in ('你还记得我去接谁吗？', '去接谁？'):
                with self.subTest(relation=relation, q=q):
                    h = ('今天我去高铁站接我' + relation + '。', '先接你吧。')
                    cue = self.cue(q, h)
                    self.assertIn('两个字', cue)
                    self.assertIn('只说“' + relation + '”', cue)
                    self.assertNotRegex(cue, '男孩|女孩|男生|女生')
                    self.short()
        self.assertNotIn('两个字', self.cue('我去接谁？', '我去高铁站接她。'))
        self.assertNotIn('两个字', self.cue('我去接谁？', '我会去接朋友吗？'))

    def test_no_place_is_needed_for_a_wait(self):
        for preview in (False, True):
            for line, answer in (('我在等我弟。', '你在等弟弟'), ('我姐在等我。', '姐姐在等你')):
                with self.subTest(line=line):
                    self.assertIn('等', self.cue(line, preview=preview))
                    self.assertIn('“' + answer + '”', self.cue('谁在等谁？', line, preview=preview))
                    self.assertNotIn('说过的地点', self.cue('我在哪儿？', line, preview=preview))

    def test_a_short_update_in_the_same_message_as_the_meeting(self):
        for first, second, q, answer in (
                ('我在校门口等我妹', '她还没出来', '我等到她了吗？', '你还在等'),
                ('我去学校接妹妹', '她先认出我了', '谁先认出谁？', '妹妹先认出你'),
                ('我去机场接我哥', '我还没见到他', '我接到他了吗？', '你说没见到'),
                ('我在等我妹', '她终于来了', '谁在等谁？', '你在等妹妹'),
                ('我刚从车站接到姐姐', '我们同时挥了手', '谁先挥的手？', '你俩同时挥的手')):
            for sep in ('，', '。', ', ', ' ', ''):
                with self.subTest(first=first, update=second, sep=sep):
                    line = first + sep + second + '。'
                    self.assertEqual(self.cue(second, first), self.cue(line))
                    self.assertIn('“' + answer + '”', self.cue(q, line))
                    self.assertIn('“' + answer + '”', self.cue(q, first, second))
                    self.short()

    def test_mismatched_or_uncertain_updates_do_not_supply_a_meeting(self):
        for update in ('明天她可能会先认出我', '我没见到他', '他先认出我了', '我先认出她了吗？',
                       '我还在等，其实我没去', '我没等到她才怪', '“她还没出来”', '她没出来的原因是什么'):
            self.assertNotIn('“你去学校接妹妹”', self.cue(WHO, '我去学校接妹妹，' + update))
        self.assertNotIn('你说没见到', self.cue('我接到她了吗？', SCHOOL, '还没见到他。'))
        self.assertNotIn('“你去学校接妹妹”', self.cue(WHO, '我在写剧本。', '我去学校接妹妹，她还没出来。'))

    def test_wait_can_end_in_a_sighting_before_a_pickup(self):
        for waiting in ('我还没接到她。', '我还没等到妹妹。', '还没等到她呢。'):
            with self.subTest(waiting=waiting):
                self.assertIn('陪他等', self.cue(waiting, SCHOOL))
                self.assertIn('“你还在等”', self.cue('我接到她了吗？', SCHOOL, waiting))
                for arrived in ('我见到她了。', '我终于见到妹妹了。', '见到她了。'):
                    self.assertIn('“我还不知道”', self.cue('我接到她了吗？', SCHOOL, waiting, arrived))
                    self.assertIn('“接到了”', self.cue('我接到她了吗？', SCHOOL, waiting, arrived, '接到了。'))
        for text in ('还没接到他。', '我还没等到我哥。', '见到她了吗？', '我终于能见到她了。'):
            self.assertNotIn('“你去学校接妹妹”', self.cue(WHO, SCHOOL, text))

    def test_react_from_the_other_side_of_the_screen(self):
        for preview in (False, True):
            for line, detail in (
                    (SCHOOL, '去接人'), ('明天我去接我哥。', '去接人'),
                    ('我今晚去接室友。', '去接人'), ('我刚去学校接妹妹了。', '去接人'),
                    (WAIT, '还在等'), ('小八，我在机场等我姐。', '还在等'),
                    ('我去地铁口等朋友。', '去等人'), ('我在电影院门口等我朋友。', '还在等'),
                    (TRAIN, '接到了'), ('我接我弟放学回来了。', '接到了'),
                    (HOME, '来接他'), ('今天换妈妈来接我。', '来接他'),
                    ('妹妹在家等我。', '在等他')):
                with self.subTest(line=line, preview=preview):
                    cue = self.cue(line, preview=preview)
                    self.assertIn(detail, cue)
                    self.assertNotIn('感叹句', cue)
                    self.assertNotIn('最感兴趣的一点', cue)
                    self.short()

    def test_an_unknown_person_stays_unknown(self):
        self.assertIn('等的是谁', self.cue('我在车站等一个人。'))
        self.assertIn('谁来接他', self.cue('刚刚有人来接我。'))
        self.assertNotIn('等的是谁', self.cue(WAIT))
        self.assertNotIn('谁来接他', self.cue(HOME))

    def test_the_game_is_between_the_two_people_meeting_and_stops_once_they_meet(self):
        self.assertIn('你猜', self.cue(SCHOOL))
        self.assertIn('谁会先认出谁', self.cue(WAIT))
        self.assertIn('打招呼', self.cue(TRAIN))
        self.assertNotIn('你猜', self.cue(TRAIN))
        self.assertIn('惦记', self.cue(HOME))
        for start in (SCHOOL, WAIT, TRAIN, HOME):
            self.assertNotIn('你猜', self.cue(start, ('我出门了。', '你去哪里呀？')))

    def test_follow_a_question_with_a_statement_and_wait_when_asked(self):
        for line in (SCHOOL, WAIT, TRAIN):
            with self.subTest(line=line):
                cue = self.cue(line, ('今天又出门了。', '你去哪儿呀？'))
                self.assertNotIn('只问', cue)
                self.assertIn('不追问', cue)
                self.short()
                cue = self.cue(line, '先听我讲完。')
                self.assertNotIn('谁先看见谁', cue)
                self.assertRegex(cue, '他还|你在听')
        self.assertNotIn('等的是谁', self.cue('我在机场等一个人。', ('到了。', '你在做什么？')))

    def test_an_errand_in_the_past_is_not_an_upcoming_reunion(self):
        for line in ('我昨天去机场接朋友。', '我刚去学校接妹妹了。', '昨晚我去车站等同事。'):
            with self.subTest(line=line):
                cue = self.cue(line)
                self.assertNotIn('谁会先', cue)
                self.assertIn('见到', cue)
                self.assertNotIn('“接到了”', self.cue('我接到了吗？', line))
        self.assertIn('打招呼', self.cue('我昨天去机场接到朋友。'))
        self.assertIn('你俩', self.cue(TRAIN))
        self.assertIn('谁先看见谁', self.cue('我在机场等我姐。'))
        self.assertIn('海报', self.cue('我在电影院门口等朋友。'))
        self.assertNotIn('海报', self.cue('我在电影院门口等朋友。', '先听我说完。'))
        self.assertIn('招手', self.cue('我今晚去接室友。'))

    def test_nearby_words_and_fiction_are_not_pickups(self):
        for line in ('我刚接到妹妹的电话。', '我在机场接了一个电话。', '我去学校接妹妹吗？',
                     '我和妹妹要接着看电影。', '你替我去学校接妹妹吧。', '我想让你去接我。',
                     '要是我去学校接妹妹。', '我去校门口接妹妹，该几点出门？', '下雨了，我很怕，没人来接我。',
                     '她说“我去学校接妹妹”。', '我在写一段我去学校接妹妹的戏。', '去学校接妹妹这句怎么翻译？',
                     '我没去接到妹妹。', '我应该不去学校接妹妹了。', '我不是去接妹妹。', '她在学校等哥哥。'):
            with self.subTest(line=line):
                cue = self.cue(line)
                self.assertNotIn('去接人', cue)
                self.assertNotIn('接到了', cue)
                self.assertNotIn('还在等', cue)
                self.assertNotIn('谁先看见谁', cue)
        for scene in ('咱俩来玩接龙吧。', '我在写剧本。', '下面是角色说的话。'):
            self.assertNotIn('去接人', self.cue(SCHOOL, scene))
            self.assertNotIn('你去接妹妹', self.cue(WHO, scene, SCHOOL))


class MeetingRecall(Exchange):
    def test_pickup_roles_and_locations_are_independent(self):
        for start, q, answer in (
                (SCHOOL, WHO, '你去接妹妹'), (TRAIN, '刚才谁接的谁？', '你去接姐姐'),
                (HOME, WHO, '哥哥来接你'), ('我妈来学校接我放学了。', '是谁来接我的？', '妈妈来接你'),
                (SCHOOL, '还记得我去接谁吗？', '妹妹'), (SCHOOL, '我刚才说我去哪儿了？', '学校'),
                (TRAIN, '我从哪儿接到她的？', '火车站'), (WAIT, '你还记得我在哪等他吗？', '校门口'),
                (WAIT, '等的人是谁？', '弟弟'), (WAIT, '谁在等谁？', '你在等弟弟'),
                ('妹妹在家等我。', '刚才是谁在等谁？', '妹妹在等你'),
                ('我在电影院门口等我朋友。', '我刚才说我在等谁？', '朋友')):
            for preview in (True, False):
                with self.subTest(start=start, q=q, preview=preview):
                    self.assertIn('“' + answer + '”', self.cue(q, start, preview=preview))
                    self.short()

    def test_one_question_does_not_erase_the_other_fact(self):
        history = (SCHOOL, ('我去接谁？', '我去接我哥。'))
        self.assertIn('“学校”', self.cue('我去哪接她？', *history))
        self.short()
        self.assertIn('“你去接妹妹”', self.cue(WHO, *history, '我刚才说我去哪里了？'))
        self.assertNotIn('你去接妹妹', self.cue(WHO, *history, '她今天的数学成绩怎么样？'))
        self.assertNotIn('学校', self.cue('我去哪接他？', *history))
        self.assertNotIn('学校', self.cue('我在哪买的电影票？', *history))

    def test_no_memory_from_a_gap_a_quote_or_the_model(self):
        for opts in ({'gaps':(1,)}, {'adjacent':False}, {'flag':(0,'local_reference')}, {'flag':(0,'web_search')}):
            self.assertNotIn('你去接妹妹', self.cue(WHO, SCHOOL, **opts))
        for line in ('我去学校接妹妹吗？', '我想想要不要去学校接妹妹。', '我哥去学校接妹妹。', '我说“我去学校接妹妹”。'):
            self.assertNotIn('你去接妹妹', self.cue(WHO, line))
        for prior in ((SCHOOL, '我记错了。'), (SCHOOL, '今天换个话题。'), (SCHOOL, '我忽然想起来今天不用去了。'),
                      (('我今天很忙。', '你去接妹妹。'),)):
            self.assertNotIn('你去接妹妹', self.cue(WHO, *prior))
        for line in ('谁先走的？', '我应该去接谁？', '那我明天去哪里？', '你要等谁？', '我在等谁？'):
            self.assertNotIn('妹妹', self.cue(line, SCHOOL))
        self.assertNotIn('你去接', self.cue(WHO, WAIT))
        self.assertNotIn('你去接', self.cue('你是谁？', SCHOOL))


class SpottingEachOther(Exchange):
    at_the_gate = '我在学校门口等我妹。'
    her = '她先认出我了。'
    me = '我先看见她了。'
    both = '我俩同时挥了手。'

    def test_credit_the_person_in_the_story_and_do_not_invent_a_crowd(self):
        for start, outcome, subject in (
                (SCHOOL, self.her, '你妹妹'), (WAIT, '他先看见我了。', '你弟弟'),
                (HOME, '我先看见哥哥了。', '你眼睛'), (TRAIN, '她一眼就看到我了。', '你姐姐'),
                ('我在电影院门口等朋友。', '朋友先认出我了。', '你朋友')):
            cue = self.cue(outcome, start)
            self.assertIn(subject, cue)
            self.assertIn('不追问', cue)
            self.assertNotIn('人群', cue)
        self.assertNotIn('一眼', self.cue('她认出我了。', SCHOOL))
        self.assertNotIn('人群', self.cue('她认出我了。', SCHOOL))
        self.assertIn('满分', self.cue(self.both, SCHOOL, self.her))
        self.assertIn('等我回家', self.cue('妹妹在家等我。'))

    def test_an_outcome_is_a_reaction_not_another_interview(self):
        for update, fact in ((self.her, '妹妹先认出你'), (self.me, '你先看见妹妹'),
                             ('她一眼就看到我了。', '妹妹看到你'), ('我俩同时挥了手。', '你俩同时挥手')):
            for preview in (False, True):
                with self.subTest(line=update, preview=preview):
                    cue = self.cue(update, self.at_the_gate, preview=preview)
                    self.assertIn('不追问', cue)
                    self.assertIn(fact, str(self.data()))
                    self.assertNotIn('看到了我', str(self.packet))

    def test_distinguish_being_seen_from_being_the_first_one(self):
        for seen, q, answer in (
                (self.her, '刚才是谁先认出谁的？', '妹妹先认出你'),
                (self.her, '我刚才说她认出谁了？', '妹妹认出你'),
                (self.me, '谁先看到谁？', '你先看到妹妹'),
                ('她先看到我的。', '谁先看见谁？', '妹妹先看见你'),
                ('她一眼就看到我了。', '她看见谁了？', '妹妹看见你'),
                ('我俩同时挥手了。', '谁先挥的手？', '你俩同时挥的手')):
            with self.subTest(seen=seen, q=q):
                self.assertIn('“' + answer + '”', self.cue(q, SCHOOL, seen))
                self.short()
        self.assertIn('还不知道谁先', self.cue('谁先看到谁？', SCHOOL, '她一眼就看到我了。'))
        self.assertIn('还不知道谁先', self.cue('谁先挥的手？', SCHOOL, self.her))
        self.assertIn('“妹妹”', self.cue('我去接谁？', SCHOOL, self.her, '她认出谁了？', self.both))
        self.assertIn('“妹妹先认出你”', self.cue('谁先认出谁？', SCHOOL, self.her, self.both, '谁先挥手？'))

    def test_waiting_still_waiting_and_finally_meeting(self):
        for progress in ('还没等到。', '她还没出来。', '我还在等呢。'):
            self.assertIn('还在等', self.cue(progress, self.at_the_gate))
            self.assertNotIn('迟到', str(self.packet))
            self.assertIn('“你还在等”', self.cue('我等到了吗？', self.at_the_gate, progress))
            self.assertIn('等到了', self.cue('等到了。', self.at_the_gate, progress))
            self.assertIn('“等到了”', self.cue('我等到了吗？', self.at_the_gate, progress, '等到了。'))
            self.assertIn('“校门口”', self.cue('我在哪儿等他？', WAIT, '还没等到。', '等到了。'))
        self.assertIn('“接到了”', self.cue('我接到谁了吗？', SCHOOL, '接到了。'))
        self.assertIn('还不知道', self.cue('我接到她了吗？', SCHOOL))
        self.assertIn('“接到了”', self.cue('我接到姐姐了吗？', TRAIN))
        self.assertNotIn('“接到了”', self.cue('我接到她了吗？', '我刚去学校接妹妹了。'))

    def test_same_verb_different_people_and_unrelated_updates(self):
        for bad in ('他先看见我。', '妈妈认出我了。', '我看见的是姐姐。', '手机上有人发来一条消息。',
                    '我说错了。', '我没去。', '刚才那段是台词。', '她说“我先看到你了”。',
                    '我猜她会先看到我。', '要是我先认出她。', '她先看到我了吗？'):
            self.assertNotIn('妹妹先', self.cue('谁先看见谁？', SCHOOL, bad))
            self.assertNotIn('你去接妹妹', self.cue(WHO, SCHOOL, bad))
        for q in ('我先收到通知了。', '你先看看。', '还没接到她的电话。', '我接到电话了。', '我说过这句话吗？'):
            self.assertNotIn('不追问', self.cue(q, self.at_the_gate))
        for opts in ({'gaps': (1,)}, {'flag': (1, 'web_search')}, {'adjacent': False}):
            self.assertNotIn('妹妹先', self.cue('谁先认出谁？', SCHOOL, self.her, **opts))
        self.assertNotIn('妹妹先', self.cue('谁先认出谁？', (SCHOOL,'是妹妹先认出了你啊。')))


class ChangesAtTheGate(Exchange):
    plan = '我去电影院门口接我哥。'
    fixed = '我说反了。是我哥来接我。'
    outside = '我今晚去接室友。'

    def test_a_correction_changes_direction_not_the_people_or_order_of_spotting(self):
        for revision in (self.fixed, '我说反了.是我哥来接我.', '来接我的是他。', '说反了，是哥哥来接我。', '不对，是他来接我。'):
            for preview in (True, False):
                with self.subTest(revision=revision, preview=preview):
                    self.assertIn('哥哥来接你', self.cue(revision, self.plan, preview=preview))
                    self.short()
                    story = (self.plan, revision)
                    self.assertIn('“哥哥来接你”', self.cue(WHO, *story, preview=preview))
                    self.assertIn('你提过电影院门口', self.cue('我在哪儿等他？', *story, WHO))
                    self.assertIn('“哥哥先看到你”', self.cue('谁先看到谁？', *story, WHO, '我在哪儿等他？', '他先看到我了。'))
        self.assertIn('“你去接哥哥”', self.cue(WHO, HOME, '是我去接他的。'))
        self.assertIn('“妈妈来接你”', self.cue('那她是来接谁的？', '今天换妈妈来接我。', '我先看到她了。'))
        self.assertIn('“你先看见妈妈”', self.cue('我刚刚说谁先看见谁？', '今天换妈妈来接我。', '我先看到她了。'))

    def test_no_change_based_on_incompatible_or_hypothetical_corrections(self):
        for line in ('是她来接我。', '是我姐来接我。', '会是他来接我吗？', '也许他来接我。', '他说“来接我的是他”。',
                     '是他来接我同学。', '他明天来接我。', '是他来接我电话。'):
            self.assertNotIn('哥哥来接你', self.cue(WHO, self.plan, line))
            self.assertNotIn('电影院门口', self.cue('我在哪儿等他？', self.plan, line))
        self.assertNotIn('“哥哥来接你”', self.cue('那她是来接谁的？', self.plan, self.fixed))
        self.assertNotIn('哥哥来接你', self.cue(WHO, self.plan, self.fixed, gaps=(1,)))
        self.assertNotIn('“哥哥来接你”', self.cue(WHO, self.plan, '我说反了。'))
        self.assertNotIn('你提过', self.cue('我在哪儿接他？', self.plan, self.fixed))

    def test_an_invitation_does_not_move_the_chat_to_the_venue(self):
        for invite in ('你也来吗？', '那你也一起来吗？', '小八，你要不要跟我一起去？', '你来接我吗？'):
            with self.subTest(invite=invite):
                self.assertIn('屏幕', self.cue(invite, self.outside))
                self.short()
                self.assertIn('“室友”', self.cue('我去接谁？', self.outside, invite))
        history = (self.outside, '你也来吗？', '我自己去。')
        self.assertIn('你自己去', self.cue(history[2], *history[:2]))
        self.assertIn('“我还不知道”', self.cue('我接到了吗？', *history))
        pause = '等一下，我还没出门呢。'
        self.assertIn('还没出门', self.cue(pause, *history, '我接到了吗？'))
        self.assertIn('“还没出门”', self.cue('我接到了吗？', *history, pause))
        self.assertIn('“接到了”', self.cue('我接到了吗？', *history, pause, '接到了。'))
        for q in ('你也来吗？', '我自己去。', pause):
            self.assertNotIn('屏幕这边', self.cue(q, '我在写剧本。'))
            self.assertNotIn('“室友”', self.cue('我去接谁？', self.outside, q, adjacent=False))
        for q in ('你来接我下班好吗？', '我自己去买票。', '我忘记带伞了。', '你也来吗？这句日语怎么说？'):
            self.assertNotIn('“室友”', self.cue('我去接谁？', self.outside, q))

    def test_mention_a_place_and_a_person_together(self):
        for account, q, answer in (
                ((SCHOOL,), '我去哪儿接谁？', '你去学校接妹妹'),
                ((WAIT,), '你记得我在哪里等谁吗？', '你在校门口等弟弟'),
                ((TRAIN,), '我从哪儿接到了谁？', '你从火车站接到了姐姐'),
                ((('我在车站等一个人。', '你在等谁？'), '我弟。', '他穿了件黄色的外套。'),
                 '我刚才说我在哪儿等谁来着？', '你在车站等弟弟'),
                (('我妈来学校接我放学了。',), '谁来哪里接我？', '妈妈来学校接你')):
            with self.subTest(account=account):
                self.assertIn('“' + answer + '”', self.cue(q, *account))
                self.short()
        for line, q in ((WAIT, '我在哪儿接谁？'), (SCHOOL, '我在哪儿等谁？'), ('我在家等人。', '我在哪儿等谁？'),
                        (SCHOOL, '我从哪儿接到了谁？'), ('我在医院等我弟。', '我在校门口等谁？')):
            self.assertNotIn('直接回答听众', self.cue(q, line))

    def test_seeing_each_other_does_not_alone_mean_the_pickup_is_done(self):
        pickup = '我刚去学校接妹妹了。'
        prior = (pickup, '没见到。', '她还没出来。')
        self.assertIn('“妹妹”', self.cue('我在等谁呀？', *prior))
        self.assertNotIn('“妹妹”', self.cue('我在等谁呀？', pickup))
        self.assertIn('“你说的是在等弟弟”', self.cue('我去接谁来着？', WAIT))
        self.assertIn('“你去接妹妹”', self.cue('是谁接谁？', *prior))
        self.assertIn('“你还在等”', self.cue('我接到她了吗？', *prior))
        for came in ('她出来了。', '她来了。', '她刚到了。', '我看见她了。', '见到了。'):
            with self.subTest(came=came):
                history = prior + (came,)
                self.assertIn('“我还不知道”', self.cue('我接到她了吗？', *history))
                self.assertIn('“你去接妹妹”', self.cue(WHO, *history))
                self.assertIn('“接到了”', self.cue('我接到她了吗？', *history, '我接到她了。'))
                self.assertIn('“学校”', self.cue('我去哪儿接她？', *history, '我接到她了。'))
        self.assertIn('“我还不知道”', self.cue('我接到她了吗？', *prior, '我俩同时挥了手。'))
        self.assertIn('“我还不知道”', self.cue('我接到她了吗？', *prior, '她先看到我了。'))
        self.assertIn('“等到了”', self.cue('我等到了吗？', WAIT, '我等到他了。'))
        for bad in ('他出来了。', '她要来了。', '我在电视里看到她了。', '她发了消息。', '她刚接到电话。'):
            self.assertNotIn('“你去接妹妹”', self.cue(WHO, *prior, bad))
