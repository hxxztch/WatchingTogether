"""Who was at the screening and what each of them actually disclosed."""
from test_ai_speaking_turns import Exchange

from app.ai_listening import requests_time_to_finish


DAD = '我陪爸爸去看电影了。'
MUM = '昨天妈妈陪我看了一场电影。'
FRIEND = '我今天和朋友去看电影了。'
SIS = '我刚和妹妹看完电影。'
ROOM = '我刚陪室友看完电影。'
WHO = '谁陪谁看的？'
MY_GUEST = '你还记得我陪谁看电影了吗？'
SLEPT = '他看了一半就睡着了。'
NAP = '我看着看着睡着了。'
BOTH = '我俩都睡着了。'
TEARS = '她哭了，我没哭。'
ASK = '刚才谁哭了？'
NO = '没哭也不代表我不喜欢啊。'
QUIET = '看完以后我们一路上都没说话。'


class FilmCompanions(Exchange):
    def test_floor_request_survives_a_second_clause(self):
        for first in ('先听我说完，别问。', '让我讲完，先别问。', '你等我说完，别急着追问。', '先让我讲完别猜。'):
            with self.subTest(first=first):
                self.assertTrue(requests_time_to_finish(first))
                self.assertIn('不想打岔', self.cue(SIS, first))
                self.short()
        for first in ('她说“先听我说完，别问”。', '等我说完别问她了。', '如果让我讲完，别猜。',
                      '昨天你等我说完了。', '先听我说完，别问这道题怎么做。'):
            self.assertFalse(requests_time_to_finish(first))

    def test_their_thoughts_are_never_unqualified_facts(self):
        self.assertIn('同行人', self.cue('你觉得她在想什么？', FRIEND, QUIET))
        self.short()
        self.assertNotIn('同行人', self.cue('你觉得她在想什么？', FRIEND, '我去接我妹妹。'))
        self.assertNotIn('同行人', self.cue('你觉得她在想什么？', DAD, QUIET))

    def test_departing_for_a_cinema_does_not_mean_the_screening_has_ended(self):
        for line in (DAD, FRIEND, '我跟我妹去看电影了。'):
            self.assertNotIn('散场', self.cue(line))
            self.assertNotIn('看完', self.cue(line))
            self.assertIn('一起看电影', self.cue(line))
        self.assertIn('散场', self.cue('我陪我爸刚看完一场电影。'))
        self.assertNotIn('散场', self.cue(SIS, '先听我说完，别问。'))

    def test_cinema_outing_is_distinct_from_a_future_appointment(self):
        for msg in (DAD, MUM, SIS, ROOM, FRIEND, '刚才我陪我妹去看了一场电影。'):
            for preview in (False, True):
                with self.subTest(msg=msg, preview=preview):
                    cue = self.cue(msg, preview=preview)
                    self.assertIn('一起看电影', cue)
                    self.assertNotIn('想看什么', cue)
                    self.short()
                    self.assertIn('不追问', self.cue(msg, ('我回来了。', '去哪儿了？'), preview=preview))
        for q in ('明天我和朋友去看电影。', '我想和朋友去看电影了。', '今天我跟朋友约好去看电影了。'):
            self.assertIn('想看什么', self.cue(q))
        for q in ('跟你看完电影了。', '我要陪妈妈去看电影了。', '我陪妈妈去看电影了吗？',
                  '“我今天和妈妈去看电影了”是我的台词。', '如果我陪妈妈去看电影了。', '妈妈没陪我看电影。'):
            self.assertNotIn('“你陪妈妈”', self.cue(WHO, q))
            self.assertNotIn('“妈妈陪你”', self.cue(WHO, q))

    def test_family_terms_stay_in_the_listeners_own_words(self):
        for person, pronoun, wrong in (('姥爷', '他', '她'), ('姥姥', '她', '他'), ('外公', '他', '她'),
                                       ('外婆', '她', '他'), ('父亲', '他', '她'), ('母亲', '她', '他')):
            with self.subTest(person=person):
                start = '我昨晚陪' + person + '看完一部电影。'
                self.assertIn('“你陪' + person + '”', self.cue(WHO, start))
                self.short()
                self.assertIn('“' + person + '睡着了”', self.cue('谁睡着了？', start, pronoun + '睡着了。'))
                self.assertNotIn('“' + person + '睡着了”', self.cue('谁睡着了？', start, wrong + '睡着了。'))
                lines = (start, '我不喜欢，可' + pronoun + '挺喜欢的。', '不对，刚才我说颠倒了。')
                self.assertIn('“' + person + '不喜欢”', self.cue(person + '喜欢吗？', *lines))
                self.assertIn('“' + person + '”', self.cue(MY_GUEST, *lines))
                self.assertIn('“' + person + '的名字”', self.cue('是谁的名字？', start,
                                                             '我在字幕里看到了' + person + '的名字。'))
        for line in ('明天是母亲节。', '我跟父亲节有个约定。', '我陪他父亲去看了电影。', '我在演姥爷。'):
            self.assertNotIn('你陪', self.cue(WHO, line))

    def test_who_accompanied_whom(self):
        for q, opening, answer in (
                (MY_GUEST, DAD, '爸爸'), ('谁陪我看的电影？', MUM, '妈妈'),
                (WHO, MUM, '妈妈陪你'), (WHO, ROOM, '你陪室友'),
                ('我跟谁看的？', SIS, '妹妹'), ('我刚才和谁一起看的电影？', FRIEND, '朋友'),
                (WHO, SIS, '你只说和妹妹一起看'), ('我们看了什么片？', DAD, '片名我还不知道')):
            with self.subTest(q=q, opening=opening):
                self.assertIn('“' + answer + '”', self.cue(q, opening))
                self.short()
        for args in ((MUM, '他睡着了。'), (DAD, '我在写剧本。'), ('这是台词。', DAD),
                     (DAD, '后来去买东西了。'), (DAD, '我们来聊点别的吧。')):
            self.assertNotIn('“你陪爸爸”', self.cue(WHO, *args))
        for kw in (dict(gaps=(1,)), dict(adjacent=False), dict(flag=(1, 'local_reference'))):
            self.assertNotIn('“你陪爸爸”', self.cue(WHO, DAD, SLEPT, **kw))
        self.assertNotIn('“你陪爸爸”', self.cue(WHO, DAD, MUM))

    def test_should_not_assign_a_review_when_dad_fell_asleep(self):
        sleep = '谁睡着了？'
        wonder = '你觉得他不喜欢这部电影吗？'
        tired = '其实他昨晚没睡好。'
        self.assertIn('睡着', self.cue(SLEPT, DAD))
        self.assertIn('“爸爸睡着了”', self.cue(sleep, DAD, SLEPT))
        self.assertIn('拿不准', self.cue(wonder, DAD, SLEPT, sleep))
        self.assertIn('昨晚没睡好', self.cue(tired, DAD, SLEPT, sleep, wonder))
        history = (DAD, SLEPT, sleep, wonder, tired)
        self.assertIn('“爸爸”', self.cue(MY_GUEST, *history))
        self.assertIn('片名我还不知道', self.cue('我们看了什么片？', *history, MY_GUEST))
        self.assertIn('“你睡着了”', self.cue('所以谁睡着了？', MUM, NAP, '不是她，是我。'))
        self.assertIn('“妈妈陪你”', self.cue(WHO, MUM, NAP, '不是她，是我。', '所以谁睡着了？'))
        self.assertIn('拿不准', self.cue('你觉得她喜欢吗？', MUM, NAP, '她一直看到最后。'))

    def test_speaker_perspective_on_film_ratings(self):
        family = self.cue('你知道我妹妹觉得好看吗？', SIS, '她说很好看。')
        self.assertIn('对方妹妹对电影的评价', family)
        self.assertIn('只说“妹妹觉得好看”', family)
        mine = self.cue('我觉得好看吗？', DAD, '他说不好看。', '不是他，是我。')
        self.assertIn('对方自己对电影的评价', mine)
        self.assertIn('只说“你觉得不好看”', mine)
        self.assertNotIn('爸爸对电影的评价', mine)

    def test_recall_does_not_turn_a_correction_into_a_guess(self):
        visit = '我今天跟外婆一起看完了一场电影。'
        opinion = '她说挺好看，可我觉得这部电影不太好看。'
        tears = '我没有哭，但她却哭了。'
        correction = '刚才我说反了。'
        for preview in (True, False):
            fixed = self.cue('那她呢？', visit, opinion, tears, correction, '谁哭了？', preview=preview)
            self.assertIn('他刚才讲过的事', fixed)
            self.assertIn('只说“外婆没哭”', fixed)
            echo = self.cue('不对，我说反了？', visit, tears, opinion, preview=preview)
            self.assertIn('复述刚才的两种感想', echo)
            self.assertIn('你刚说你觉得不太好看，外婆觉得好看', echo)
            self.assertNotIn('复述刚才的两种感想',
                             self.cue(correction, visit, tears, opinion, preview=preview))
            self.assertNotIn('他刚才讲过的事', self.cue('她哭了吗？', visit, opinion, preview=preview))

    def test_recall_the_father_and_the_listeners_poster(self):
        movie = ('昨晚我跟爸爸一起看了一部电影。', '我哭了，他没哭。',
                 '我不喜欢，他很喜欢。', '刚才我说反了。', '刚才谁哭了？')
        posters = ('我在看电影海报。', '右边是吉他，左边是星星。',
                   ('你选左边还是右边？', '我选右边的吉他。'), '我喜欢左边那张。')
        father = self.cue('那他呢？', *movie)
        self.assertIn('直接回答他。只说“爸爸没哭”', father)
        self.assertIn('用陈述句', father)
        chosen = self.cue('那我喜欢哪一张？', *posters)
        self.assertIn('自己刚才挑的海报', chosen)
        self.assertIn('直接回答他。只说“你喜欢星星那张”', chosen)
        self.assertNotIn('自己刚才挑的海报', self.cue('那我喜欢哪一张？', *posters[:-1]))

    def test_a_false_start_must_be_followed_by_an_actual_reversal(self):
        visit = '昨天我陪母亲看完了一部电影。'
        h = (visit, '她说很喜欢。', '她哭了，我没哭。')
        check = '我说错了，刚才我说反了？'
        for line in ('我说错了，刚才我说反了。', '我说错了,刚才我说反了!', '我说错了 刚才我说反了',
                     '我说错了刚才我说反了', '我说错了。我把两个人说颠倒了。'):
            with self.subTest(line=line):
                self.assertIn('哦，是你哭了', self.cue(line, *h))
                self.assertIn('“母亲没哭”', self.cue('那她呢？', *h, line, '谁哭了？'))
                self.assertIn('“母亲很喜欢”', self.cue('她喜欢它吗？', *h, line))
        self.assertIn('你刚说母亲哭了', self.cue(check, *h))
        self.assertIn('“母亲哭了”', self.cue(ASK, *h, check))
        for line in ('我说错了。', '她说错了，刚才我说反了。', '我说错了，换个话题。',
                     '我说错了？刚才我说反了。', '“我说错了，刚才我说反了。”', '我说错了，我没说反。'):
            self.assertNotIn('哦，是你哭了', self.cue(line, *h))
        self.assertNotIn('哦，是你哭了', self.cue('我说错了，刚才我说反了。', visit, '她哭了。'))

    def test_two_previous_questions_do_not_add_a_reaction_to_a_fact(self):
        prior = ('昨天我陪母亲看完了一部电影。', '她说很喜欢。', '她哭了，我没哭。',
                 '我说错了，刚才我说反了。', '谁哭了？')
        for preview in (True, False):
            history = [(q, '哦，接着呢？') for q in prior]
            cue = self.cue('那她呢？', *history, preview=preview)
            self.assertIn('只说“母亲没哭”', cue)
            self.assertNotIn('把自己的反应说出来', cue)
            self.assertIn('别接问题', self.cue('后来我去散步了。', *history, preview=preview))

    def test_it_is_the_listeners_parent_after_two_questions(self):
        for parent in ('爸爸', '父亲', '爷爷'):
            with self.subTest(parent=parent):
                turns = ('昨天我陪' + parent + '看完了一部电影。', '他说很喜欢。', '他哭了，我没哭。',
                         '我说错了，刚才我说反了。', '谁哭了？')
                history = [(line, '哦，接着呢？') for line in turns]
                other = self.cue('那他呢？', *history)
                self.assertIn('对方' + parent + '的反应', other)
                self.assertIn('只说“' + parent + '没哭”', other)
                self.assertNotIn('把自己的反应说出来', other)
                own = self.cue('那我呢？', *history)
                self.assertIn('只说“你哭了”', own)
                self.assertNotIn('对方' + parent + '的反应', own)
                unknown = self.cue('他哭了吗？', *history[:2])
                self.assertIn('你还没说呢', unknown)
                self.assertNotIn('对方' + parent + '的反应', unknown)

    def test_a_two_character_kinship_answer_is_not_a_new_speaker(self):
        for base, who, what in ((MUM, '谁陪我看的电影？', '妈妈'),
                                (DAD, '我陪谁看电影了？', '爸爸'),
                                (SIS, '我跟谁一起看的？', '妹妹'),
                                (ROOM, '我陪谁看完电影了？', '室友')):
            with self.subTest(base=base):
                cue = self.cue(who, base)
                self.assertIn('用两个字回答', cue)
                self.assertIn('只说“' + what + '”', cue)
                self.short()
        self.assertNotIn('用两个字回答', self.cue('谁陪谁看的？', MUM))
        self.assertNotIn('用两个字回答', self.cue('我陪谁看电影了？', MUM))

    def test_her_experience_stays_separate_from_the_listeners_film(self):
        own = self.cue(TEARS, SIS)
        self.assertIn('有没有哭', own)
        self.assertIn('我有时候', own)
        self.assertIn('音乐', own)
        self.assertIn('不追问', own)
        self.assertIn('打盹', self.cue('你也会睡着吗？', ROOM, BOTH))
        self.assertIn('电影', self.cue(SLEPT, DAD))
        self.assertNotIn('然后呢', self.cue('我先醒的。', ROOM, BOTH))
        self.assertIn('陈述句', self.cue('你知道我妹妹觉得好看吗？', SIS, '她说很好看。'))
        self.assertIn('“妹妹觉得好看”', self.cue('你知道我妹妹觉得好看吗？', SIS, '她说很好看。'))

    def test_reactions_belong_to_the_right_viewer(self):
        self.assertIn('爸爸', self.cue(DAD))
        self.assertIn('妈妈', self.cue(MUM))
        self.assertIn('妹妹', self.cue(SIS))
        self.assertIn('爸爸睡着了', self.cue(SLEPT, DAD))
        self.assertIn('补剧情', self.cue(NAP, MUM))
        self.assertIn('闭眼听配乐', self.cue('你也会睡着吗？', MUM, NAP))
        self.assertIn('闭眼听', self.cue('你也会睡着吗？', ROOM, BOTH))

    def test_correcting_a_wakeup_does_not_rewrite_sleep_or_its_order(self):
        sleep = '谁睡着了？'
        first = '谁先睡着的？'
        woke = '那谁先醒的？'
        correction = '不是她，是我。'
        a = (SIS, '我先睡着的。', '她也睡着了。', '她先醒的。')
        self.assertIn('你先醒的', self.cue(correction, *a))
        self.assertIn('“你先醒的”', self.cue(woke, *a, correction))
        self.assertIn('“你先睡着的”', self.cue(first, *a, correction))
        self.assertIn('“你俩都睡着了”', self.cue(sleep, *a, correction))
        b = (SIS, BOTH, '她先睡着了。', '她先醒的。', first)
        self.assertIn('你先睡着的', self.cue(correction, *b))
        self.assertIn('“妹妹先醒的”', self.cue(woke, *b, correction))
        self.assertIn('“你先睡着的”', self.cue(first, *b, correction))
        self.assertIn('“你俩都睡着了”', self.cue(sleep, *b, correction))
        self.assertIn('“妹妹先醒的”', self.cue(woke, SIS, BOTH, '我先醒的。', '不是我，是妹妹。'))
        self.assertIn('“你先醒的”', self.cue(woke, SIS, BOTH, '她先醒的。', '不是她，是我先醒的。'))
        for other in (WHO, '她醒了。', '她醒来正好散场。', '你也会睡着吗？', woke, '她昨晚没睡好。'):
            with self.subTest(other=other):
                self.assertNotIn('是你睡着了', self.cue(correction, SIS, '她睡着了。', other))
                self.assertNotIn('“你睡着了”', self.cue(sleep, SIS, '她睡着了。', other, correction))
        self.assertNotIn('是你睡着了', self.cue(correction, SIS, BOTH))
        self.assertNotIn('“你先醒的”', self.cue(woke, DAD, BOTH, '他先醒的。', correction))

    def test_waking_first_does_not_supply_the_order_of_sleep(self):
        early = '我先醒的。'
        history = (ROOM, BOTH, early)
        self.assertIn('“我还不知道谁先睡着”', self.cue('谁先睡着的？', *history))
        self.assertIn('“你先醒的”', self.cue('那谁先醒的？', *history, '谁先睡着的？'))
        self.assertIn('“你俩都睡着了”', self.cue('谁睡着了？', *history))
        self.assertIn('散场', self.cue('她醒来正好散场。', *history))
        self.assertIn('闭眼听配乐', self.cue('你也会睡着吗？', *history, '她醒来正好散场。'))
        self.assertIn('“妹妹先睡着的”', self.cue('谁先睡着的？', SIS, '她先睡着了。', '我也睡着了。'))
        self.assertIn('“我还不知道谁先醒”', self.cue('谁先醒的？', SIS, '她先睡着了。', '我也睡着了。'))
        self.assertNotIn('“你俩都睡着了”', self.cue('谁睡着了？', ROOM, '我差点睡着了。', '她睡着了。'))

    def test_opinion_statements_are_not_requests_to_guess_a_viewers_taste(self):
        mine = '我喜欢这部电影吗？'
        hers = '她喜欢吗？'
        for said, reply in [('我喜欢。', '你喜欢'), ('我不喜欢这部电影。', '你不喜欢'),
                            ('我很喜欢这部电影。', '你很喜欢'), ('我不太喜欢。', '你不太喜欢'),
                            ('我觉得挺好看。', '你觉得好看')]:
            with self.subTest(said=said):
                self.assertNotIn('还没说', self.cue(said, SIS))
                self.assertIn('“' + reply + '”', self.cue(mine, SIS, said))
                self.assertIn('拿不准', self.cue(hers, SIS, said))
                self.assertIn('“' + reply + '”', self.cue('那我呢？', SIS, said, hers))
        for said, reply in [('她喜欢。', '妹妹喜欢'), ('她说她喜欢。', '妹妹喜欢'),
                            ('她不喜欢这部电影。', '妹妹不喜欢'), ('妹妹说她不太喜欢。', '妹妹不太喜欢'),
                            ('她说她觉得好看。', '妹妹觉得好看'), ('她觉得不好看。', '妹妹觉得不好看')]:
            with self.subTest(said=said):
                self.assertIn('“' + reply + '”', self.cue(hers, SIS, said))
                self.assertIn('还没说', self.cue('那我呢？', SIS, said, hers))
        for line in ('她喜欢？', '她喜欢吗', '我觉得她喜欢。', '她说我喜欢。', '她可能喜欢。', '她说他喜欢。',
                     '她好像不喜欢。', '她喜欢猫。', '他喜欢。', '我没说她喜欢。', '她说「我喜欢」。'):
            self.assertNotIn('“妹妹喜欢”', self.cue(hers, SIS, line))
        self.assertIn('“妹妹不喜欢”', self.cue(hers, SIS, '她不喜欢。', '她喜欢？'))
        self.assertIn('“妹妹喜欢”', self.cue(hers, SIS, '她不喜欢。', '她说她喜欢。'))
        self.assertIn('“你喜欢”', self.cue(mine, SIS, '我喜欢。', '她不喜欢。'))
        self.assertIn('“你没哭”', self.cue('那我呢？', SIS, TEARS, ASK))
        self.assertIn('“妹妹没哭”', self.cue('那她呢？', SIS, '我哭了，她没哭。', '我哭了吗？'))
        self.assertIn('“你没哭”', self.cue('那我呢？', SIS, '我喜欢。', TEARS, ASK))
        self.assertIn('“你喜欢”', self.cue('那我呢？', SIS, '我喜欢。', TEARS, hers))
        self.assertNotIn('你喜欢', self.cue('那我呢？', SIS, '我喜欢。', WHO))

    def test_calling_a_person_good_looking_is_not_a_film_review(self):
        for line in ('妹妹很好看。', '她好看。', '她说她好看。', '她说我好看。', '她今天挺好看的。'):
            with self.subTest(line=line):
                self.assertNotIn('妹妹觉得好看', self.cue(line, SIS))
                self.assertNotIn('妹妹觉得好看', self.cue('你觉得她喜欢吗？', SIS, line))
        for line in ('妹妹说电影很好看。', '她觉得好看。', '妹妹说挺好看。', '她说她觉得好看。'):
            self.assertIn('“妹妹觉得好看”', self.cue('她喜欢这部电影吗？', SIS, line))

    def test_swapping_two_reports_changes_only_the_pair_just_spoken(self):
        taste, flip = '我喜欢，她不喜欢。', '我刚才说反了。'
        for preview in (True, False):
            with self.subTest(preview=preview):
                a = (SIS, TEARS, taste, flip)
                self.assertIn('你不喜欢，妹妹喜欢', self.cue(flip, *a[:-1], preview=preview))
                self.short()
                self.assertIn('“妹妹喜欢”', self.cue('她喜欢吗？', *a, preview=preview))
                self.assertIn('“你不喜欢”', self.cue('那我呢？', *a, '她喜欢吗？', preview=preview))
                self.assertIn('“妹妹哭了”', self.cue(ASK, *a, preview=preview))
                b = (SIS, taste, TEARS, '不对，说反了。')
                self.assertIn('“你哭了”', self.cue(ASK, *b, preview=preview))
                self.assertIn('“妹妹没哭”', self.cue('那她呢？', *b, ASK, preview=preview))
                self.assertIn('“你喜欢”', self.cue('我喜欢吗？', *b, preview=preview))
        c = (ROOM, '他觉得好看，我觉得不太好看。', '说反了。')
        self.assertIn('“室友觉得不太好看”', self.cue('他觉得好看吗？', *c))
        self.assertIn('“你觉得好看”', self.cue('那我呢？', *c))

    def test_correcting_one_report_does_not_invent_an_opposite_opinion(self):
        change = '不是我，是她。'
        h = (SIS, '我喜欢这部电影。', change)
        self.assertIn('是妹妹喜欢', self.cue(change, *h[:-1]))
        self.assertIn('“妹妹喜欢”', self.cue('她喜欢吗？', *h))
        self.assertIn('“你还没说呢”', self.cue('那我呢？', *h))
        self.assertIn('“妹妹哭了”', self.cue(ASK, SIS, '我哭了。', change))
        self.assertIn('“你没哭”', self.cue('那我呢？', SIS, '我哭了。', change))
        self.assertIn('“你哭了”', self.cue(ASK, SIS, '她哭了。', '不是她，是我。'))
        self.assertIn('“你觉得不好看”', self.cue('我觉得好看吗？', DAD, '他说不好看。', '不是他，是我。'))

    def test_a_question_about_reversal_repeats_the_record_without_swapping_it(self):
        pair = '我喜欢，她不喜欢。'
        for q in ('我刚才说反了？', '我刚说反了么？', '说颠倒了吗', '我刚把我们俩说反了吧。', '说反了?'):
            with self.subTest(q=q):
                self.assertIn('你刚说你喜欢，妹妹不喜欢', self.cue(q, SIS, pair))
                self.assertIn('“妹妹不喜欢”', self.cue('她喜欢吗？', SIS, pair, q))
                self.assertIn('你不喜欢，妹妹喜欢', self.cue('不对，我说反了。', SIS, pair, q))
                self.assertIn('你刚说妹妹哭了', self.cue(q, SIS, TEARS))
                self.assertIn('“妹妹哭了”', self.cue(ASK, SIS, TEARS, q))
        for s in ('我刚说反了。', '我说反啦！', '刚才说颠倒了。', '我把我俩说反了。', '我刚刚把两个人说反了。'):
            with self.subTest(s=s):
                self.assertIn('“妹妹喜欢”', self.cue('她喜欢吗？', SIS, pair, s))
        for s in ('如果我说反了呢？', '不对，我说反了才怪。', '你是不是说反了？', '我在想他有没有说反了。'):
            self.assertNotIn('你刚说你喜欢', self.cue(s, SIS, pair))

    def test_reversal_with_an_interjection_keeps_the_previous_subject(self):
        start = '我今天跟外婆一起看完了一场电影。'
        ratings = '她说挺好看，可我觉得这部电影不太好看。'
        for change in ('刚才我说反了。', '不对，说颠倒了！', '不对，我刚把我们俩说反了。',
                       '不对，刚刚我说颠倒了！', '不对，刚说反了。'):
            with self.subTest(change=change):
                self.assertIn('你觉得好看，外婆觉得不太好看', self.cue(change, start, ratings))
                self.assertIn('“外婆觉得不太好看”', self.cue('她觉得好看吗？', start, ratings, change))
                self.assertIn('“你觉得好看”', self.cue('那我呢？', start, ratings, change))
                self.short()
        for check in ('不对，我说反了？', '不对，刚才我说颠倒了吗？', '不对，我刚才说反了吧。'):
            with self.subTest(check=check):
                self.assertIn('你刚说你觉得不太好看，外婆觉得好看', self.cue(check, start, ratings))
                self.assertIn('“外婆觉得好看”', self.cue('她觉得好看吗？', start, ratings, check))
                self.assertIn('“你觉得好看”', self.cue('那我呢？', start, ratings, check, '刚才我说反了。'))
        for change in ('不对，换个话题。', '不对，我刚才说反了，还是不聊电影了。', '她说“不对，刚才我说反了。”',
                       '不对，刚才我说反了这句怎么翻译？', '如果我说不对，刚才我说反了呢？'):
            self.assertNotIn('外婆觉得不太好看', self.cue(change, start, ratings))
            self.assertNotIn('“外婆觉得不太好看”', self.cue('她觉得好看吗？', start, ratings, change))

    def test_reversal_needs_a_fresh_pair_and_a_clear_statement(self):
        pair = '我喜欢，妹妹不喜欢。'
        flip = '我说反了。'
        for quote in ('我说反了？', '她说反了。', '“我说反了”。', '我没说反。', '要是我说反了呢？', '不是我，是他。'):
            self.assertNotIn('你不喜欢，妹妹喜欢', self.cue(quote, SIS, pair))
        for seq in ((pair, '她喜欢吗？'), (pair, '谁陪谁看的？'), (pair, '我还在等彩蛋。'),
                    ('我喜欢。',), (pair, '我刚从电影院出来。'), (pair, flip), ('我哭了。',)):
            self.assertNotIn('你不喜欢，妹妹喜欢', self.cue(flip, SIS, *seq))
        for kw in (dict(adjacent=False), dict(gaps=(1,)), dict(flag=(1, 'local_reference'))):
            self.assertNotIn('你不喜欢，妹妹喜欢', self.cue(flip, SIS, pair, **kw))
        for seq in (('我哭了。', '不是我，是他。'), ('我哭了。', '不是我，是姐姐。'),
                    ('我没哭。', '不是我，是她。'), ('我哭了。', '不是我，是她先睡着的。')):
            self.assertNotIn('“妹妹哭了”', self.cue(ASK, SIS, *seq))
        self.assertNotIn('是妹妹喜欢', self.cue('不是我，是她。', SIS, pair))
        self.assertNotIn('是妹妹喜欢', self.cue('不是我，是她。', SIS, '她喜欢。'))
        self.assertNotIn('是妹妹喜欢', self.cue('不是我，是她。', SIS, '我喜欢。', '她喜欢吗？'))

    def test_different_ratings_are_a_topic_to_talk_about_not_a_quarrel(self):
        two = '我刚和我哥看完一部电影。'
        for last, history in (('我挺喜欢的，可他却不太喜欢。', (two,)),
                              ('我喜欢，她不喜欢。', (SIS,)),
                              ('妹妹说她不太喜欢。', (SIS, '我喜欢这部电影。'))):
            cue = self.cue(last, *history)
            self.assertIn('两种', cue)
            self.assertIn('聊', cue)
            self.assertNotIn('用“那你俩”', cue)
            self.short()
        self.assertNotIn('两种', self.cue('我喜欢，妹妹也喜欢。', SIS))

    def test_two_viewers_can_report_opposite_feelings_in_the_same_message(self):
        mine, hers = '我喜欢吗？', '她喜欢吗？'
        for line, a, b in (
                ('我喜欢，她不喜欢。', '你喜欢', '妹妹不喜欢'),
                ('她不喜欢我喜欢。', '你喜欢', '妹妹不喜欢'),
                ('我挺喜欢的，可她却不太喜欢。', '你挺喜欢', '妹妹不太喜欢'),
                ('她说她很喜欢，但我不喜欢。', '你不喜欢', '妹妹很喜欢'),
                ('我觉得很好看，妹妹说不好看。', '你觉得好看', '妹妹觉得不好看'),
                ('妹妹说她喜欢，我也喜欢。', '你喜欢', '妹妹喜欢'),
                ('我倒是喜欢，可她觉得不太好看。', '你喜欢', '妹妹觉得不太好看')):
            with self.subTest(line=line):
                self.assertIn('“' + a + '”', self.cue(mine, SIS, line))
                self.assertIn('“' + b + '”', self.cue(hers, SIS, line, mine))
                self.assertIn('“' + a + '”', self.cue('那我呢？', SIS, line, hers))
                self.short()
        self.assertIn('“你喜欢”', self.cue(mine, SIS, '我喜欢，她不喜欢。', '她说喜欢。'))
        self.assertIn('“妹妹喜欢”', self.cue(hers, SIS, '我喜欢，她不喜欢。', '她说喜欢。'))
        for line in ('我喜欢，她不喜欢吗？', '我喜欢，但可能她不喜欢。', '我喜欢，我不喜欢。', '我喜欢，他不喜欢。',
                     '我喜欢她，她不喜欢我。', '我喜欢她不喜欢的那部电影。', '她说“我喜欢”，我不喜欢。'):
            self.assertNotIn('“妹妹不喜欢”', self.cue(hers, SIS, line))
            self.assertNotIn('“你喜欢”', self.cue(mine, SIS, line))

    def test_linking_tear_reports_does_not_create_an_opinion(self):
        for line in ('我哭了，但她没哭。', '她没哭我却哭了。', '她没有哭，可我哭了。'):
            self.assertIn('“你哭了”', self.cue(ASK, SIS, line))
            self.assertIn('“妹妹没哭”', self.cue('她哭了吗？', SIS, line))
            self.assertIn('拿不准', self.cue('她喜欢吗？', SIS, line))
        for line in ('我俩都哭了。', '我们都哭了。', '我跟她都哭了。', '妹妹和我都哭了。'):
            self.assertIn('“你俩都哭了”', self.cue(ASK, SIS, line))
        self.assertIn('“你俩都没哭”', self.cue(ASK, SIS, '我们俩都没哭。'))
        self.assertNotIn('你俩都哭了', self.cue(ASK, SIS, '我跟他都哭了。'))
        self.assertNotIn('你俩都哭了', self.cue(ASK, SIS, '我和朋友都哭了。'))

    def test_tears_and_opinions_do_not_transfer(self):
        ask = '你知道我妹妹觉得好看吗？'
        verdict = '她说很好看。'
        self.assertIn('哭', self.cue(TEARS, SIS))
        self.assertIn('“妹妹哭了”', self.cue(ASK, SIS, TEARS))
        self.assertIn('“你没哭”', self.cue('我哭了吗？', SIS, TEARS))
        self.assertIn('没哭', self.cue(NO, SIS, TEARS, ASK))
        self.assertIn('拿不准', self.cue(ask, SIS, TEARS, ASK, NO))
        self.assertIn('“妹妹觉得好看”', self.cue(ask, SIS, TEARS, ASK, NO, ask, verdict))
        self.assertIn('还没说', self.cue('那我呢？', SIS, TEARS, ASK, NO, ask, verdict))
        self.assertIn('“你哭了”', self.cue(ASK, SIS, '我哭了，她没哭。'))
        self.assertIn('“妹妹没哭”', self.cue('她哭了吗？', SIS, '我哭了，她没哭。'))
        self.assertNotIn('“妹妹哭了”', self.cue(ASK, SIS, '她没哭。', '我没哭。'))
        self.assertNotIn('“妹妹觉得好看”', self.cue(ask, SIS, ('她哭了。', '她一定觉得好看。')))

    def test_listen_at_the_end_instead_of_guessing_for_them(self):
        wonder = '你觉得她在想什么？'
        end = '其实我还在想结尾。'
        offer = '你想听结尾吗？'
        self.assertIn('没说话', self.cue(QUIET, FRIEND))
        self.assertIn('猜', self.cue(wonder, FRIEND, QUIET))
        self.assertIn('结尾', self.cue(end, FRIEND, QUIET, wonder))
        self.assertIn('想听', self.cue(offer, FRIEND, QUIET, wonder, end))
        self.short()
        self.assertIn('你说', self.cue('先别猜。', FRIEND, QUIET, wonder, end, offer))
        self.assertNotIn('你陪爸爸', self.cue(WHO, DAD, '我在看一本书。', '我睡着了。'))
