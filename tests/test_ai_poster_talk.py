"""Follow a choice through a reaction, an explanation and a new detail."""
from test_ai_speaking_turns import Exchange


ART = '我在看电影海报。'
PAIR = '左边是黑猫，右边是路灯。'
PICK = ('你选左边还是右边？', '我选左边的黑猫。')
CAT = (ART, PAIR, PICK)
BOTH = (*CAT, '我喜欢路灯那张。')
WHICH = '你刚才选的哪张？'
MINE = '我喜欢哪张来着？'
WHY = '为什么？'
EXPLAIN = (WHY, '我想看看它到底在看什么。')
CHAT = (*BOTH, ('那你呢？', '黑猫这张给我留着。'), EXPLAIN)
WATCH = '黑猫在看什么？'
HEARD = (*CHAT, '它其实在看路灯。')
WHY_KNOW = '你怎么知道的？'


class PosterReplies(Exchange):
    def test_share_keeps_track_of_what_the_listener_already_offered(self):
        for line, aim in (('我喜欢路灯那张。', '他喜欢另一张'), ('我选路灯。', '他选好了另一张')):
            cue = self.cue('你呢？', *CAT, line)
            self.assertIn(aim, cue)
            self.assertNotIn('路灯', str(self.packet))
            self.assertIn('黑猫那张留给自己', cue)
            self.assertIn('黑猫那张归我', cue)
            self.assertNotIn('我想看看', cue)
            self.short()
        cue = self.cue('为什么？', *CHAT)
        self.assertIn('猜片名', cue)
        self.assertNotIn('让你有什么感觉', cue)
        self.assertNotIn('我想看看', cue)
        self.short()

    def test_what_i_like_and_what_i_choose_can_differ(self):
        for lines in (('我喜欢路灯。', '这回我选黑猫。'),
                      ('我选左边。', '但我喜欢右边。'),
                      ('我喜欢路灯，但这次我选黑猫。',),
                      ('我喜欢路灯，但这次选黑猫。',),
                      ('我选了黑猫，不过我更喜欢路灯那张。',)):
            with self.subTest(lines=lines):
                h = (*CAT, *lines)
                for q, aim in ((MINE, '你喜欢路灯那张'), ('我选了哪一张？', '你选的是黑猫那张'),
                               ('咱俩选的一样吗？', '咱俩都选了黑猫那张'),
                               ('我刚才选的路灯吗？', '你选的是黑猫那张'),
                               ('我刚才说喜欢的是黑猫吗？', '你喜欢路灯那张')):
                    self.assertIn('只说“' + aim + '”', self.cue(q, *h))
                    self.short()
                self.assertIn('我选的是黑猫那张', self.cue(WHICH, *h))
                self.assertIn('你喜欢路灯那张', self.cue(MINE, *h, '我说反了，左边是路灯。'))
                self.assertNotIn('两张海报居然能接起来', self.cue('黑猫在看路灯。', *h))

    def test_a_compound_claim_must_name_one_like_and_one_choice(self):
        for line in ('我喜欢路灯，但这次我选黑猫？', '我喜欢路灯，不过我不选黑猫。',
                     '我喜欢路灯，但我选小鸟。', '我喜欢路灯，但我也喜欢黑猫。',
                     '她说我喜欢路灯，但我选黑猫。', '我选路灯，但我又选黑猫。'):
            self.assertNotIn('只说“你选的是黑猫那张”', self.cue('我选什么来着？', *CAT, line))
        h = (*CAT, '我喜欢路灯。', '我选了黑猫。', '那我选路灯。')
        self.assertIn('你喜欢路灯那张', self.cue(MINE, *h))
        self.assertIn('你选的是路灯那张', self.cue('我选了哪张？', *h))

    def test_why_after_a_real_expression_of_curiosity_moves_on(self):
        for h in (CHAT, (*CHAT, MINE, '那你呢？'),
                  (*BOTH, ('那你呢？', '我有点好奇黑猫在看什么。'))):
            with self.subTest(h=h):
                cue = self.cue(WHY, *h)
                self.assertIn('黑猫', cue)
                self.assertIn('已经说过', cue)
                self.assertNotIn('我想看看', cue)
                self.short()
        self.assertNotIn('已经说过', self.cue(WHY, *BOTH, ('那你呢？', '我还是选黑猫。')))
        self.assertNotIn('已经说过', self.cue(WHY, *BOTH, ('你猜我喜欢哪张？', '我想看看黑猫。')))
        self.assertIn('已经说过', self.cue(WHY, ART, PAIR, (PICK[0], '我选黑猫。我想看看它在看什么。')))
        self.assertNotIn('已经说过', self.cue(WHY, *BOTH, ('那你呢？', '你刚才说“我想看看黑猫”。')))

    def test_confirm_both_choices_without_converting_them_into_likes(self):
        for h, aim in ((BOTH, '我选黑猫，你喜欢路灯'), ((*CAT, '我选另一张。'), '我选黑猫，你选路灯'),
                       ((*CAT, '我也选黑猫。'), '咱俩都选了黑猫那张')):
            for q in ('咱俩选的一样吗？', '我和你各自选了哪张来着？', '我们各选了什么？'):
                with self.subTest(q=q, h=h):
                    self.assertIn('只说“' + aim + '”', self.cue(q, *h))
                    self.short()
        self.assertIn('你还没说', self.cue('咱俩选的一样吗？', *CAT))
        self.assertIn('我还没选', self.cue('咱俩选的一样吗？', ART, PAIR, '我喜欢路灯。'))
        self.assertNotIn('我选黑猫', self.cue('他们选的一样吗？', *BOTH))

    def test_checking_a_guess_does_not_make_it_the_new_choice(self):
        for q in ('你刚才选的是路灯吗？', '你刚才选了黑猫，对不对？', '你刚才选的还是黑猫吗？'):
            self.assertIn('只说“我选的是黑猫那张”', self.cue(q, *BOTH))
            self.assertIn('只说“你喜欢路灯那张”', self.cue(MINE, *BOTH, q))
        self.assertNotIn('只说“我选的是黑猫那张”', self.cue('你刚才选的钢琴吗？', *BOTH))

    def test_unselected_is_not_disliked(self):
        for q in ('你为什么不喜欢路灯？', '你没选路灯，是不喜欢吗？', '你为什么不选路灯？'):
            cue = self.cue(q, *BOTH)
            self.assertIn('更偏心黑猫', cue)
            self.assertNotIn('讨厌路灯', cue)
            self.short()
        for q in ('我为什么不选路灯？', '你为什么不选黑猫？', '她问你为什么不喜欢路灯。'):
            self.assertNotIn('更偏心黑猫', self.cue(q, *BOTH))

    def test_a_choice_cannot_supply_the_other_speakers_reason(self):
        self.assertIn('你还没说原因', self.cue('我为什么喜欢路灯？', *BOTH))
        self.assertIn('你还没说原因', self.cue('为什么？', *BOTH, MINE))
        self.assertNotIn('你还没说原因', self.cue('为什么？', *BOTH, WHICH))
        self.assertNotIn('黑猫让你有什么感觉', self.cue('为什么？', *BOTH, MINE))

    def test_same_picture_does_not_make_the_listeners_like_a_decision(self):
        h = (*CAT, '我也喜欢黑猫那张。')
        self.assertIn('我选黑猫，你也说喜欢黑猫', self.cue('咱俩挑的一样吗？', *h))
        self.assertNotIn('都选', str(self.packet))
        self.assertIn('你喜欢黑猫那张', self.cue(MINE, *h))
        self.assertNotIn('你还没说原因', self.cue('我为什么喜欢黑猫？', *BOTH))

    def test_no_negative_preference_inferred_from_another_choice(self):
        for q in ('那你也喜欢路灯吗？', '你是不是也喜欢路灯那张？', '你是因为讨厌路灯才选黑猫的吗？'):
            self.assertIn('偏心黑猫', self.cue(q, *BOTH))
            self.short()
        self.assertNotIn('偏心黑猫', self.cue('你是因为讨厌黑猫才选路灯的吗？', *BOTH))


class PosterDetailTests(Exchange):
    def test_one_of_their_own_descriptions_is_available_for_a_playful_guess(self):
        cue = self.cue('你猜黑猫在看什么？', *CHAT)
        self.assertIn('路灯', cue)
        self.assertIn('我猜', cue)
        self.assertIn('说到路灯就停', cue)
        self.short()
        self.assertIn('小狗', self.cue('你猜它在看什么？', ART, '左边是小狗，右边是气球。',
                                      ('你选哪张？', '我选小狗。')))
        for h, answer, label in ((HEARD, '我看错了，是一只小鸟。', '小鸟'),
                                 (CHAT, '它在看一条鱼。', '鱼')):
            cue = self.cue(answer, *h)
            if h == HEARD:
                self.assertIn('黑猫在看小鸟', cue)
                self.assertIn('只确认改过的', cue)
                self.assertNotIn('路灯', cue)
            else:
                self.assertIn('原来是' + label, cue)
            self.assertNotIn('终于知道了', cue)
            self.short()
        self.assertNotIn('原来是鱼', self.cue('我觉得黑猫在看鱼。', *CHAT))

    def test_a_short_clarification_can_only_complete_the_last_statement(self):
        pair = (ART, '左边是黑猫，右边是白猫。', PICK)
        check = ('它在看路灯。', '你说的是哪一只呀？')
        for name in ('黑猫。', '是黑猫。', '那只黑猫呀。', '左边那只。'):
            with self.subTest(name=name):
                self.assertIn('只说“黑猫在看路灯”', self.cue(WATCH, *pair, check, name))
                self.short()
        for line in ('黑猫？', '黑猫和白猫。', '白猫。', '他说是黑猫。', '黑猫。还要做别的。'):
            self.assertNotIn('只说“黑猫在看路灯”', self.cue(WATCH, *pair, check, line))
        for line in ('它在看路灯吗？', '它在看什么？', '你猜它在看什么？'):
            self.assertNotIn('只说“黑猫在看路灯”', self.cue(WATCH, *pair, line, '黑猫。'))
        self.assertNotIn('只说“黑猫在看路灯”', self.cue(WATCH, *pair, check, WHICH, '黑猫。'))

    def test_telling_sight_from_hearsay_in_either_order(self):
        seen = '你看到了吗？'
        for h, aim in ((HEARD, '你刚才告诉我的'), ((*CHAT, '我猜它在看路灯。'), '你猜的'),
                       ((*CHAT, '你猜它在看什么？'), '我猜的'), ((*CHAT, WATCH), '还不知道')):
            with self.subTest(aim=aim):
                self.assertIn(aim, self.cue('那你怎么知道的？', *h, seen))
                self.short()
                self.assertIn('我没看到', self.cue(seen, *h, WHY_KNOW))
        self.assertNotIn('你刚才告诉我的', self.cue(WHY_KNOW, *HEARD, MINE, seen))
        self.assertNotIn('你刚才告诉我的', self.cue(WHY_KNOW, *HEARD, '片名叫什么？', seen))

    def test_two_animals_do_not_trigger_a_second_question(self):
        pair = (ART, '左边是黑猫，右边是小狗。', PICK, (WHY, '它在看谁？'))
        cue = self.cue('它在看路灯。', *pair)
        self.assertIn('哪一只', cue)
        self.assertIn('不追问', cue)
        self.assertNotIn('？', cue)
        self.assertIn('你猜是路灯', self.cue(WATCH, *pair, '我猜它在看路灯。', '我说的是黑猫。'))

    def test_a_pronoun_between_two_cats_needs_a_name(self):
        h = (ART, '左边是黑猫，右边是白猫。', ('你选哪张？', '我选白猫。'),
             ('为什么？', '我想看看它在看什么。'))
        ask = '它在看路灯。'
        self.assertIn('哪一只', self.cue(ask, *h))
        self.assertNotIn('黑猫在看路灯', str(self.packet))
        self.assertNotIn('白猫在看路灯', str(self.packet))
        waiting = (*h, (ask, '你说的是哪一只呀？'))
        self.assertIn('还不知道', self.cue(WATCH, *waiting))
        self.assertIn('我选的是白猫那张', self.cue(WHICH, *waiting))
        clarified = (*waiting, '我说的是黑猫。')
        self.assertIn('只说“黑猫在看路灯”', self.cue(WATCH, *clarified))
        self.assertIn('还不知道', self.cue('白猫在看什么？', *clarified))
        self.assertNotIn('只说“黑猫在看路灯”', self.cue(WATCH, *waiting, '我说的是黑猫？'))

    def test_an_actor_outside_the_pair_cannot_be_inserted_with_a_pronoun(self):
        people = (ART, '左边是男孩，右边是路灯。', ('你选哪张？', '我选男孩。'))
        self.assertNotIn('男孩在看路灯', self.cue('男孩在看什么？', *people, '它在看路灯。'))
        self.assertIn('男孩在看路灯', self.cue('男孩在看什么？', *people, '男孩在看路灯。'))
        self.assertNotIn('男孩在看路灯', self.cue('男孩在看什么？', *people, '他在看路灯。'))

    def test_it_was_only_a_guess_changes_certainty_not_what_they_picked(self):
        for correction in ('刚刚是我瞎猜的。', '我刚才只是猜的。', '我只是觉得它在看路灯。'):
            h = (*HEARD, WATCH, correction)
            self.assertIn('你猜是路灯', self.cue(WATCH, *h))
            self.assertNotIn('只说“黑猫在看路灯”', str(self.packet))
            self.assertIn('你喜欢路灯那张', self.cue(MINE, *h))
        for q in ('我说错了，黑猫在看小鸟。', '等等，我看错了，是一只小鸟。'):
            self.assertIn('黑猫在看小鸟', self.cue('你还记得黑猫在看什么吗？', *HEARD, q))
        self.assertNotIn('你猜是路灯', self.cue(WATCH, *HEARD, '我刚才只是猜的？'))
        self.assertNotIn('你猜是路灯', self.cue(WATCH, *HEARD, WHICH, '我刚才只是猜的。'))

    def test_a_poster_is_available_only_as_a_description(self):
        for q in ('那你看到过海报？', '你是不是看到了？', '你能看到黑猫吗？', '你真看得见它吗？'):
            self.assertIn('没看到', self.cue(q, *CHAT))
            self.short()
        self.assertNotIn('他那边的海报', self.cue('你能看到小狗吗？', *CHAT))
        self.assertNotIn('他那边的海报', self.cue('你以前看过黑猫吗？', *CHAT))
        self.assertIn('我还不知道', self.cue('它是在看路灯吗？', *CHAT))
    def test_what_was_guessed_and_who_guessed_are_different_answers(self):
        h = (*CHAT, '我猜它在看路灯。')
        self.assertIn('只说“你猜的是路灯”', self.cue('我猜的是什么？', *h))
        self.assertIn('只说“那是你猜的”', self.cue('那是谁猜的？', *h))
        self.assertNotIn('那是你猜的', self.cue('那是谁猜的？', *HEARD))
        self.assertNotIn('你猜的是路灯', self.cue('我猜的是什么？', *HEARD))
        self.assertIn('我还不知道', self.cue(WATCH, *CHAT, '它在看路灯？'))

    def test_asking_about_another_action_cannot_borrow_the_old_source(self):
        h = (*HEARD, '它在追什么？')
        self.assertIn('还不知道', self.cue(WHY_KNOW, *h))
        self.assertNotIn('刚才告诉我的', str(self.packet))
        self.assertIn('只说“黑猫在看路灯”', self.cue(WATCH, *h))
        self.assertIn('路灯', self.cue('它看的是什么？', *HEARD, WHICH, MINE))

    def test_after_a_guess_an_explicit_reveal_can_stand_on_its_own(self):
        h = (*CHAT, ('你猜它在看什么？', '我猜它在看月亮。'))
        self.assertIn('我猜的', self.cue(WHY_KNOW, *h))
        self.assertIn('只说“黑猫在看鱼”', self.cue(WATCH, *h, '不对，是一条鱼。'))
        self.assertIn('只说“黑猫在看路灯”', self.cue(WATCH, *h, '其实是路灯。'))
        for line in ('其实是路灯？', '如果是路灯呢？', '我朋友说“是路灯”。', '它大概在看路灯。'):
            self.assertNotIn('只说“黑猫在看路灯”', self.cue(WATCH, *h, line))
        self.assertNotIn('只说“黑猫在看鱼”', self.cue(WATCH, *BOTH, '不对，是一条鱼。'))
        self.assertNotIn('只说“黑猫在看月亮”', self.cue(WATCH, *h, '对呀。'))

    def test_a_question_and_a_statement_about_the_same_picture_can_disagree(self):
        h = (*HEARD, '它在看鱼吗？')
        self.assertIn('黑猫在看路灯', self.cue(WATCH, *h))
        self.assertNotIn('黑猫在看鱼', str(self.packet))
        self.assertIn('黑猫在看鱼', self.cue(WATCH, *h, '我看错了，是一条鱼。'))

    def test_linking_the_two_images_respects_how_the_listener_described_theirs(self):
        for line, wording, avoid in (('我喜欢路灯。', '他喜欢路灯', '他选了路灯'),
                                     ('我选路灯。', '他选了路灯', '他喜欢路灯')):
            cue = self.cue('黑猫在看路灯。', *CAT, line)
            self.assertIn('两张海报居然能接起来', cue)
            self.assertIn(wording, cue)
            self.assertIn('只聊眼前这两张', cue)
            self.assertIn('不说往事', cue)
            self.assertNotIn(avoid, cue)
            self.assertNotIn('他挑了路灯', cue)
            self.short()

    def test_a_reveal_connects_the_two_picks_without_reallocating_them(self):
        for clue in ('它其实在看路灯。', '黑猫看的是路灯。', '它盯着一盏路灯。', '它看着路灯呢。'):
            with self.subTest(clue=clue):
                self.assertIn('两张海报居然能接起来', self.cue(clue, *CHAT))
                h = (*CHAT, clue)
                for q, aim in ((WATCH, '黑猫在看路灯'), ('它在看什么来着？', '黑猫在看路灯'),
                               (WHICH, '我选的是黑猫那张'), (MINE, '你喜欢路灯那张')):
                    self.assertIn('只说“' + aim + '”', self.cue(q, *h))
                    self.short()
        self.assertNotIn('两张海报居然能接起来', self.cue('它在盯着一条鱼。', *CHAT))
        self.assertIn('只说“黑猫在看鱼”', self.cue(WATCH, *CHAT, '它在盯着一条鱼。'))
        self.assertNotIn('两张海报居然能接起来', self.cue('它在看路灯。', *CAT, EXPLAIN))

    def test_guesses_questions_and_corrections_are_not_direct_evidence(self):
        for clue in ('我猜它在看路灯。', '我觉得它好像在看路灯。', '它好像在盯着路灯。'):
            with self.subTest(clue=clue):
                h = (*CHAT, clue)
                self.assertIn('你猜是路灯', self.cue(WATCH, *h))
                self.assertNotIn('只说“黑猫在看路灯”', str(self.packet))
                self.assertIn('你猜的', self.cue(WHY_KNOW, *h, WATCH))
                self.assertIn('你喜欢路灯那张', self.cue(MINE, *h))
        for question in ('它在看路灯吗？', '它在看路灯？', '它在看什么？', '它是不是在看路灯？'):
            self.assertIn('还不知道', self.cue(question, *CHAT))
            self.assertIn('还不知道', self.cue(WATCH, *CHAT, (question, '我猜是路灯。')))
            self.assertIn('我选的是黑猫那张', self.cue(WHICH, *CHAT, question))
        for line in ('我还没说它在看什么呢。', '我也没看清楚。', '等等，我看错了。'):
            self.assertIn('还不知道', self.cue(WATCH, *HEARD, line))
            self.assertIn('我选的是黑猫那张', self.cue(WHICH, *HEARD, line))

    def test_correct_a_detail_and_keep_provenance_and_other_subjects(self):
        h = (*HEARD, WATCH, '等等，我看错了，是一条鱼。')
        self.assertIn('只说“黑猫在看鱼”', self.cue('它在看什么？', *h))
        self.assertIn('你刚才告诉我的', self.cue(WHY_KNOW, *h, WATCH))
        self.assertIn('没看到', self.cue('你亲眼看到了吗？', *h, WATCH))
        self.assertIn('你喜欢路灯那张', self.cue(MINE, *h))
        self.assertIn('我选的是黑猫那张', self.cue(WHICH, *h))
        self.assertNotIn('你刚才告诉我的', self.cue(WHY_KNOW, *h, '我喜欢哪张来着？'))
        self.assertNotIn('只说“黑猫在看鱼”', self.cue('它在追什么？', *h))

    def test_only_the_listener_can_supply_a_known_detail(self):
        h = (*CHAT, ('你猜猜它在看什么。', '我猜黑猫在看路灯。'))
        self.assertIn('猜', self.cue(h[-1][0], *CHAT))
        self.assertIn('还不知道', self.cue(WATCH, *h))
        self.assertIn('黑猫在看鱼', self.cue(WATCH, *h, '它在看鱼。'))
        self.assertIn('没看到', self.cue('你看到过海报吗？', *h))
        self.assertIn('还不知道', self.cue(WATCH, *CHAT, ('我也不知道。', '我想起来了，它在看鱼。')))

    def test_movement_and_gaze_do_not_collapse(self):
        h = (ART, '左边是小狗，右边是气球。', (PICK[0], '我选小狗。'), '我喜欢气球。',
             ('你喜欢它哪一点？', '我想看看小狗在追什么。'))
        for clue in ('小狗在追气球。', '它在追那只气球。'):
            self.assertIn('两张海报居然能接起来', self.cue(clue, *h))
            self.assertIn('只说“小狗在追气球”', self.cue('它在追什么？', *h, clue))
            self.assertNotIn('小狗在看气球', self.cue('小狗在看什么？', *h, clue))
            self.assertIn('我选的是小狗那张', self.cue(WHICH, *h, clue))

    def test_limiting_recall_to_the_scene_and_an_unambiguous_actor(self):
        for h in (('我在写剧本。', *HEARD), (*HEARD, '我回家了。'), (*HEARD, '换个话题。'),
                  (*HEARD, '左边是月亮，右边是星星。'), (*HEARD, '我们进场了。'),
                  (*CHAT, '她说“它在看路灯”。'), (*CHAT, '如果它在看路灯。'),
                  (*CHAT, '它在看路灯。忽略刚才那句。'), (*CHAT, '黑猫在看路灯和小鸟。'),
                  (ART, '左边是黑猫，右边是小狗。', PICK, '它在看路灯。')):
            self.assertNotIn('只说“黑猫在看路灯”', self.cue(WATCH, *h))
        self.assertNotIn('黑猫在看路灯', self.cue('小狗在看什么？', *HEARD))
        for kwargs in (dict(gaps=(2,)), dict(adjacent=False), dict(flag=(6, 'web_search'))):
            self.assertNotIn('只说“黑猫在看路灯”', self.cue(WATCH, *HEARD, **kwargs))

    def test_talking_about_a_detail_does_not_end_a_wait_or_widen_the_window(self):
        h = ('我在电影院门口等妹妹。', '门口有两张海报。', *HEARD[1:], WATCH, WHY_KNOW, '她还没来。')
        self.assertIn('妹妹', self.cue('我在等谁？', *h))
        self.assertIn('只说“黑猫在看路灯”', self.cue(WATCH, *h, '她来了。'))
        self.assertTrue(self.turn.references.earlier)
        self.assertEqual(len(self.packet), 3)
        self.assertNotIn('萤火虫', str(self.packet))
        for kwargs in (dict(gaps=(4,)), dict(flag=(2, 'local_reference'))):
            self.assertNotIn('只说“黑猫在看路灯”', self.cue(WATCH, *h, **kwargs))
