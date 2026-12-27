"""Telling who gave what to whom never proves who owned it."""
from test_ai_speaking_turns import Exchange

from app.ai_turn import active_request, topic_transition


UMBRELLA = '我把伞递给了她。'
SCARF = '她把围巾塞给了我。'
BOTH = '我把伞递给了她，她把围巾塞给了我。'
PASS = '我讲完了，换你了。'
ASK = '伞是谁给谁的？'


class TwoGestures(Exchange):
    def test_short_facts_address_the_listener_without_impersonating_either_participant(self):
        for q, answer in ((ASK, '你给她的'), ('她把围巾递给谁了？', '给你了'),
                          ('围巾是谁给我的？', '她给你的'), ('我给她的是什么？', '伞'),
                          ('我拿到的是什么？', '围巾'), ('伞是谁的？', '我还不知道是谁的'),
                          ('那把伞是谁买的？', '我还不知道谁买的')):
            for preview in (True, False):
                with self.subTest(q=q, preview=preview):
                    cue = self.cue(q, BOTH, preview=preview)
                    self.assertIn(f'只说“{answer}”', cue)
                    self.short()
        self.assertNotIn('只说“', self.cue('我给她的是什么？', '我把一张写着“退出”的纸给她。'))

    def test_a_named_item_without_an_earlier_question_keeps_only_the_known_action(self):
        self.assertIn('她给你', self.cue('围巾呢？', BOTH))
        self.short()
        self.assertIn('你给她', self.cue('那伞呢？', UMBRELLA, SCARF, PASS))
        self.short()
        for q in ('围巾。', '那条围巾放哪儿了？', '别管伞了，围巾呢？', '那把伞呢，是谁的？'):
            self.assertNotIn('她给你', self.cue(q, BOTH))

    def test_the_listener_can_hand_the_floor_back_in_a_single_phrase(self):
        for q in ('换你了，你怎么想？', '换你说，你怎么看？', '该你了，你有什么感觉？'):
            self.assertIn('彼此', self.cue(q, '先听我讲完。', BOTH))
            self.assertIn('她给你', self.cue('那条围巾是谁给谁的？', BOTH, q))
            self.short()
        for q in ('换你了，你接着编。', '有人问“换你了，你怎么想？”', '我还没说完，等会儿才换你。'):
            self.assertNotIn('彼此', self.cue(q, '先听我讲完。', BOTH))

    def test_finish_and_invite_can_be_two_separate_turns(self):
        start = ('先听我说完。', UMBRELLA, SCARF, '好啦，我说完了。')
        for turn in ('换你了。', '现在轮到你啦。', '那你说吧。', '该你说说了。', '你怎么想？'):
            with self.subTest(turn=turn):
                self.assertIn('彼此', self.cue(turn, *start))
                self.assertIn('你给她', self.cue(ASK, *start, turn))
                self.short()
        self.assertNotIn('彼此', self.cue('换你了。', '我们玩接龙吧。', BOTH))
        self.assertNotIn('你给她', self.cue(ASK, BOTH, '我说完了？'))
        self.assertNotIn('你给她', self.cue(ASK, *start, '现在我们玩个游戏。', '换你了。'))
        self.assertNotIn('你给她', self.cue(ASK, *start, '换你了。', gaps=(4,)))
        for turn in ('你讲。', '那你说吧。', '换你啦。', '该你了。'):
            self.assertNotIn('你给她', self.cue(ASK, BOTH, turn))
            self.assertNotIn('你给她', self.cue(ASK, BOTH, '我讲完了？', turn))

    def test_an_object_named_twice_has_two_directions_in_story_order(self):
        for question, history, order in (
                (ASK, (UMBRELLA, '她把伞递给了我。'), '先是你给她，后来她给你'),
                (ASK, ('她把雨伞给了我，我又把伞给了她。',), '先是她给你，后来你给她'),
                ('围巾是谁给谁的？', (SCARF, '我把围巾又递给了她。', PASS), '先是她给你，后来你给她')):
            with self.subTest(history=history):
                self.assertIn(order, self.cue(question, *history))
                self.short()
        for second in ('她想把伞给我。', '她把伞给了朋友。', '我把雨伞递给她。', '他把伞给了我。'):
            self.assertNotIn('先是', self.cue(ASK, UMBRELLA, second))
        for q in ('书是谁给谁的？', '是谁给谁的？', '伞是谁借给谁的？', '伞是谁的？'):
            self.assertNotIn('先是', self.cue(q, UMBRELLA, '她把伞递给我。'))
        self.assertNotIn('先是', self.cue(ASK, UMBRELLA, '她把伞递给了我。', gaps=(1,)))

    def test_her_take_on_the_exchange_uses_both_gestures(self):
        for prior in ((BOTH,), (UMBRELLA, SCARF), (SCARF, UMBRELLA)):
            self.assertIn('彼此', self.cue(PASS, '先听我说完。', *prior))
            data = str(self.data())
            self.assertIn('你把伞递给了她', data)
            self.assertIn('她把围巾塞给了你', data)
        for other in ('她把伞又还给了我。', '我又把围巾递给了她。', '他把围巾塞给了我。', '她把伞塞给了我。'):
            self.assertNotIn('彼此', self.cue(PASS, '先听我说完。', UMBRELLA, other))
        self.assertNotIn('彼此', self.cue(PASS, UMBRELLA, SCARF))

    def test_find_the_named_object_in_either_order_or_in_one_message(self):
        for prior in ((UMBRELLA, SCARF), (SCARF, UMBRELLA), (BOTH,), (UMBRELLA, SCARF, PASS)):
            for preview in (True, False):
                with self.subTest(prior=prior, preview=preview):
                    self.assertIn('你给她', self.cue(ASK, *prior, preview=preview))
                    self.short()
                    self.assertIn('她给你', self.cue('那条围巾是谁给谁的？', *prior, preview=preview))
                    self.short()

    def test_follow_up_switches_items_without_borrowing_her_previous_answer(self):
        for reply in ('你给她的。', '她给你的。', '你给我的。'):
            self.assertIn('你给她', self.cue('那把伞呢？', BOTH, ('围巾是谁给谁的？', reply)))
            self.short()
            self.assertIn('她给你', self.cue('围巾呢？', UMBRELLA, SCARF, PASS, (ASK, reply)))
            self.short()

    def test_can_also_ask_what_was_received(self):
        for prior in ((BOTH,), (SCARF, UMBRELLA, PASS)):
            self.assertIn('围巾', self.cue('我收到了什么？', *prior))
            self.short()
            self.assertIn('伞', self.cue('我给她的是什么？', *prior))
            self.short()
            self.assertIn('围巾', self.cue('她给我的呢？', *prior, '我给她的是什么？'))
            self.short()

    def test_questions_with_a_first_person_pronoun_need_the_listener_viewpoint(self):
        prior = '我把外套递给了他，他把帽子给我。'
        for line, expected in (('帽子谁给我的？', '他给你的'), ('谁把帽子递给我的？', '他给你的'),
                               ('我给他的是什么？', '外套'), ('我拿到的是什么？', '帽子')):
            with self.subTest(line=line):
                cue = self.cue(line, prior)
                self.assertIn('你在听故事，没有拿东西', cue)
                self.assertIn(f'只说“{expected}”', cue)
                self.short()

    def test_a_question_can_name_both_objects_in_either_order(self):
        for a, b in (('伞', '围巾'), ('围巾', '伞')):
            for prior in ((BOTH,), (SCARF, UMBRELLA, PASS)):
                cue = self.cue(f'{a}和{b}分别是谁给谁的？', *prior)
                self.assertIn('围巾是她给你', cue)
                self.assertIn('伞是你给她', cue)
                self.assertLess(cue.index(a), cue.index(b))
                self.short()
        for q in ('书和伞分别是谁给谁的？', '伞和伞是谁给谁的？', '伞和围巾都是她给我的？'):
            self.assertNotIn('围巾是她给你', self.cue(q, BOTH))

    def test_reordered_clauses_other_pronouns_and_item_aliases(self):
        for q in ('他把那本书留给了我，我把一把雨伞递给了他。',
                  '他留给了我一本书。我递给了他一把伞！', '他给了我一本书我给了他一把雨伞',
                  '他把书留给了我 然后我就把伞塞给了他'):
            with self.subTest(q=q):
                self.assertIn('他给你', self.cue('那本书是谁给谁的？', q))
                self.assertIn('你给他', self.cue('伞呢？', q, '书是谁递给谁的？'))
                self.assertIn('你给他', self.cue('雨伞是谁给谁的？', q))
                self.short()

    def test_only_established_direction_carries_into_a_short_question(self):
        self.assertIn('物主', self.cue('那围巾呢？', BOTH, '那把伞是谁的？'))
        for previous in ('她把伞还给了我。', '伞是我借来的。', '我没有说伞是谁的。'):
            self.assertNotIn('只问递给了谁', self.cue('那围巾呢？', BOTH, previous))
        cue = self.cue('那把伞是谁的？', '那把伞是我自己的。', BOTH)
        self.assertIn('你自己的', cue)
        self.assertNotIn('看不出物主', cue)
        for opts in ({'adjacent': False}, {'gaps': (1,)}, {'gaps': (2,)},
                     {'flag': (0, 'local_reference')}, {'flag': (1, 'web_search')}):
            self.assertNotIn('她给你', self.cue('那条围巾呢？', BOTH, ASK, **opts))

    def test_an_ambiguous_pair_or_a_different_person_does_not_get_a_guess(self):
        for q in ('谁给谁的？', '是谁给我的伞？', '他给我的是什么？', '我给他什么了？', '围巾是谁送给她的？'):
            cue = self.cue(q, BOTH)
            self.assertNotIn('只问递给了谁', cue)
            self.assertNotIn('没有拿东西', cue)
        for prior in ((UMBRELLA, '她把伞递给了我。'), ('我把伞递给了她，她把雨伞递给了我。',)):
            self.assertNotIn('只问递给了谁', self.cue(ASK, *prior))
        self.assertNotIn('没有拿东西', self.cue('我收到了什么？', SCARF, '她把书递给了我。'))

    def test_having_seen_a_handover_does_not_establish_ownership(self):
        for prior in ((BOTH,), (UMBRELLA, SCARF, PASS), (SCARF, UMBRELLA, ASK)):
            self.assertIn('物主', self.cue('那把伞是谁的？', *prior))
            self.short()
        for q in ('那本书是谁的？', '伞是谁买的？', '你猜伞是谁的？', '要不要把伞还给她？'):
            self.assertNotIn('物主', self.cue(q, BOTH))

    def test_treat_separate_turns_and_explicit_questions_as_boundaries(self):
        for q in ('她说“我把伞递给了她”。', '我没把伞递给她。', '如果我把伞递给她。', '我把伞递给了她吗？',
                  '我把伞递给了她，她把这句话写在纸上。', '他把伞递给了她。', '我准备把伞递给她。'):
            self.assertNotIn('你给她', self.cue(ASK, q, SCARF), q)
        for bridge in ('现在说点别的。', '我忘了，可能记反了。', '我也不太确定。', '换个故事吧。', '我把那把伞弄丢了。'):
            self.assertNotIn('你给她', self.cue(ASK, UMBRELLA, bridge, SCARF))
        for opts in ({'adjacent': False}, {'gaps': (1,)}, {'gaps': (2,)}):
            self.assertNotIn('你给她', self.cue(ASK, UMBRELLA, SCARF, **opts))
        self.assertNotIn('她给你', self.cue('那条围巾呢？', BOTH, '那件外套是谁的？'))


class Revisions(Exchange):
    fix = '不对，我说反了。是她把伞递给我的。'
    wait = '等一下，我刚才说反了。'

    def test_an_initial_self_correction_keeps_the_subject_until_a_real_redirect(self):
        for text in (self.fix, '不对，刚才我记错了，是明天。', '不对，我说错了。', '不对，我刚才弄反了。'):
            self.assertEqual(active_request(text), text)
            self.assertFalse(topic_transition(text))
        for text, subject, shift in (
                ('不对，我刚才说反了。换个话题，你爱看什么？', '你爱看什么？', 'next'),
                ('不对，我刚才说错了。先不说这个了。', '先不说这个了。', 'stop'),
                ('不对，我想问的是别的。', '我想问的是别的。', ''),
                ('现在要讲故事，不对，我说反了。', '我说反了。', '')):
            self.assertEqual(active_request(text), subject)
            self.assertEqual(topic_transition(text), shift)

    def test_only_replace_the_named_action(self):
        for prior in ((BOTH,), (UMBRELLA, SCARF), (SCARF, UMBRELLA, PASS, ASK)):
            with self.subTest(prior=prior):
                self.assertIn('她给你', self.cue(self.fix, *prior))
                self.short()
                self.assertIn('她给你', self.cue('那现在伞是谁给谁的？', *prior, self.fix))
                self.short()
                self.assertIn('她给你', self.cue('那围巾呢？', *prior, self.fix, ASK))
                self.short()
                self.assertNotIn('没有拿东西', self.cue('我收到了什么？', *prior, self.fix))

    def test_self_correction_can_take_two_messages(self):
        wait = self.cue(self.wait, BOTH)
        self.assertIn('我在', wait)
        self.assertNotIn('自己说反了', wait)
        for line in ('是她把雨伞递给了我。', '其实是她递给了我一把伞。', '她把那把伞给我的。'):
            for preview in (True, False):
                cue = self.cue(line, BOTH, self.wait, preview=preview)
                self.assertIn('只确认“是她给你的”', cue)
                self.assertIn('句号收尾', cue)
                self.assertIn('她给你', self.cue(ASK, BOTH, self.wait, line, preview=preview))
                self.short()
        self.assertIn('你给她', self.cue(ASK, BOTH, self.fix, '又记错了，我把伞递给她的。'))

    def test_dont_repair_the_story_for_the_listener(self):
        for line in ('我说反了。', '等等，说反了。', '不是，刚才我记错了。'):
            self.assertIn('等他改口', self.cue(line, BOTH))
            self.short()
            self.assertNotIn('只问递给了谁', self.cue(ASK, BOTH, line))
        for q in ('她说“我说反了”。', '要是我说反了呢？', '我说反了吗？', '我不是说反了。',
                  '不对，我说反了。是他把伞递给我的。', '我说反了，是她把一本书塞给我的。',
                  '你把这个故事说反了吧？', '那就把伞和围巾都说反了试试。', '说反了，怎么补救？'):
            cue = self.cue(q, BOTH)
            self.assertNotIn('等他改口', cue)
            self.assertNotIn('这次说清了', cue)
        for opts in ({'gaps': (1,)}, {'gaps': (2,)}, {'flag': (0, 'web_search')}, {'adjacent': False}):
            self.assertNotIn('只问递给了谁', self.cue(ASK, BOTH, self.fix, **opts))
        self.assertNotIn('这次说清了', self.cue(self.fix, '我在编一个故事。'))

    def test_neither_ownership_nor_a_loan_follows_from_receipt(self):
        for q in ('这把伞是她自己的吗？', '那是她自己的东西吗？', '那是我的吗？'):
            cue = self.cue(q, UMBRELLA)
            self.assertIn('物主', cue)
            self.assertIn('我还不知道是谁的', cue)
            self.short()
        self.assertIn('物主', self.cue('那伞原来是谁的？', BOTH, self.fix))
        self.assertNotIn('物主', self.cue('那是她自己的东西吗？', BOTH))
        self.assertNotIn('物主', self.cue('那是他自己的东西吗？', SCARF))
        self.assertNotIn('物主', self.cue('那是她的。', UMBRELLA))
        self.assertNotIn('物主', self.cue('你猜猜那把伞原来是谁的？', UMBRELLA))


class ExplicitParticipants(Exchange):
    family = '我把手套递给我姐，姐姐把外套留给了我。'
    classmate = '同桌借给了我一把伞，我把那本书借给了同桌。'

    def test_a_possessive_is_evidence_when_the_question_is_about_the_original_owner(self):
        for action, q, fact in (
                ('我把我的围巾留给哥哥。', '围巾原来是谁的？', '你自己的'),
                ('姐姐把自己的帽子塞给了我。', '那顶帽子本来是谁的？', '姐姐的'),
                ('我把她的伞递给她。', '这把伞是谁的？', '她的'),
                ('她把我的书交给了我。', '那本书原来是谁的？', '你自己的')):
            with self.subTest(action=action):
                self.assertIn(f'只说“原来是{fact}”', self.cue(q, action))
                self.short()
                self.assertNotIn('看不出物主', self.cue(q, action))
        self.assertIn('你给她的', self.cue(ASK, '我把她的伞递给她。'))
        self.assertNotIn('你自己的', self.cue('伞现在归谁？', '我把自己的伞送给了她。'))
        self.assertNotIn('你自己的', self.cue('那把伞本来是谁的？', '要是我把自己的伞送给她。'))
        self.assertNotIn('看不出物主', self.cue('围巾原来是谁的？', '我把她的围巾递给她。', '我说反了，是她把围巾给我的。'))
        self.assertNotIn('原来的物主', self.cue('书是谁的？', '她递给我自己的书。'))
        self.assertIn('她给你', self.cue('书是谁给谁的？', '她递给我自己的书。'))

    def test_keep_an_adjacent_declaration_but_never_promote_a_question_to_evidence(self):
        owner = '这把伞原来是谁的？'
        for stated in ('那把伞是我自己的。', '伞本来是我的。'):
            self.assertIn('你自己的', self.cue(owner, stated, BOTH, ASK))
            self.short()
            for opts in ({'gaps': (1,)}, {'flag': (0, 'local_reference')}):
                self.assertNotIn('你自己的', self.cue(owner, stated, BOTH, **opts))
        for first in ('伞是我自己的吗？', '那把伞是我自己的？', '朋友说“伞是我自己的”。', '假如伞是我自己的。'):
            self.assertNotIn('你自己的', self.cue(owner, first, UMBRELLA))
        self.assertNotIn('你自己的', self.cue(owner, '伞是我自己的。', '我收回刚才那句。', UMBRELLA))

    def test_use_the_people_actually_named(self):
        for preview in (True, False):
            for prior, item, expected in (
                    (self.family, '外套', '姐姐给你'), (self.family, '手套', '你给姐姐'),
                    ('我弟弟递给我一条围巾。', '围巾', '弟弟给你'),
                    ('我给了我的室友一杯热茶。', '热茶', '你给室友')):
                with self.subTest(prior=prior, item=item, preview=preview):
                    self.assertIn(expected, self.cue(item + '是谁给谁的？', prior, preview=preview))
                    self.short()
        self.assertIn('彼此', self.cue(PASS, '先听我讲完。', self.family))
        self.assertNotIn('彼此', self.cue(PASS, '先听我讲完。', '我把书递给了哥哥。', '弟弟把手套留给了我。'))
        self.assertNotIn('彼此', self.cue(PASS, '先听我讲完。', '我把书递给了哥哥。', '他把手套留给了我。'))

    def test_answer_the_missing_person_with_the_action_not_a_possessive(self):
        for q, prior, expected in (
                ('我把手套递给谁了？', self.family, '给姐姐了'),
                ('外套是谁给我的？', self.family, '姐姐给你的'),
                ('我把书给谁了？', '我给了他一本书。', '给他了'),
                ('那条围巾谁给我的？', BOTH, '她给你的'),
                ('还记得是谁把那条围巾塞给我的吗？', BOTH, '她给你的'),
                ('那把伞是谁给她的？', BOTH, '你给她的'),
                ('她把围巾塞给了谁？', BOTH, '给你了'),
                ('我把书借给谁了？', self.classmate, '借给同桌了')):
            with self.subTest(q=q):
                self.assertIn(expected, self.cue(q, prior))
                self.short()
        for q in ('我把外套给谁了？', '那是谁给他的外套？', '是你把衣服送给我的吗？', '他把手套递给了谁？',
                  '到底谁送的？', '你说我该把手套递给谁？', '我姐问“外套是谁给我的？”'):
            cue = self.cue(q, self.family)
            self.assertNotIn('给姐姐了', cue)
            self.assertNotIn('姐姐给你', cue)

    def test_a_loan_remains_a_loan_in_both_directions(self):
        for q, expected in (('那把伞是谁借给谁的？', '同桌借给你'), ('那本书是谁给谁的？', '你借给同桌'),
                            ('我借给同桌的是什么？', '书'), ('我拿到了什么？', '伞')):
            self.assertIn(expected, self.cue(q, self.classmate))
            self.short()
        self.assertIn('她借给你', self.cue(ASK, UMBRELLA, '我说反了，其实是她把伞借给我。'))
        self.assertNotIn('同桌借给你', self.cue('那把伞是谁送给谁的？', self.classmate))
        self.assertNotIn('你给她', self.cue('那把伞是谁借给谁的？', UMBRELLA))
        self.assertNotIn('没有拿东西', self.cue('我借给她的是什么？', BOTH))

    def test_rumours_wishes_and_more_than_two_objects(self):
        for line in ('姐姐可能会把外套留给我。', '我本来想把外套给姐姐。', '我说“姐姐把外套留给了我”。',
                     '我问过姐姐会把外套给谁。', '姐姐把外套留给了我弟弟。', '我和姐姐把外套递给了她。',
                     '姐姐把外套留给了我吗？', '如果是我把外套塞给姐姐。', '我听说姐姐把外套留给了我。'):
            self.assertNotIn('只问递给了谁', self.cue('那件外套是谁给谁的？', line))
        self.assertNotIn('没有拿东西', self.cue('我收到了什么？', '她把手套留给了我。', BOTH))
        self.assertNotIn('没有拿东西', self.cue('我收到了什么？', BOTH, '她把手套留给了我。'))
        self.assertNotIn('只问递给了谁', self.cue('伞是谁给谁的？', BOTH, '她把伞又递给了我。'))


class StoryCorrections(Exchange):
    first = '我把手套递给了哥哥。'
    corrected = '不对，我说反了，是哥哥把手套递给我的。'
    second = '然后我给了哥哥一条围巾。'
    back = '我说完了。你怎么看？'
    scene = ('先听我说完。', first, corrected, second)
    two = '我把围巾塞给了她，她留给我一个水杯。'
    fix = '我记错了，水杯是我给她的。'

    def test_allow_a_second_gesture_after_a_revision_without_stealing_the_floor(self):
        for pause in ((), ('先听我讲完。',)):
            cue = self.cue(self.second, *pause, self.first, self.corrected)
            if pause:
                self.assertIn('小小的意外', cue)
                self.assertNotIn('暖和', cue)
            else:
                self.assertIn('暖和', cue)
                self.assertIn('哥哥把手套递给了你', str(self.data()))
            self.assertNotIn('你把手套递给了哥哥', str(self.packet))
        self.assertNotIn('暖和', self.cue(self.second, self.first, self.corrected, gaps=(1,)))
        self.assertNotIn('暖和', self.cue(self.second, self.first, '我刚说反了。'))

    def test_spoken_corrections_also_survive_mixed_punctuation_and_no_separator(self):
        for q in ('不对,我说反了.是她把伞递给我的.', '不对，我说反了.是她把伞递给我的。'):
            self.assertIn('伞是她给你的', self.cue(q, BOTH, ASK))
        self.assertIn('水杯是你给她的', self.cue('我记错了水杯是我给她的。', self.two))
        self.assertIn('彼此', self.cue('我说完了.你怎么看?', *self.scene))
        self.assertIn('哥哥给你', self.cue('手套是谁给谁的?', *self.scene, '我说完了.你怎么看?'))
        self.assertNotIn('这次说清了', self.cue('我记错了吧,水杯是我给她的吗?', self.two))

    def test_hear_a_new_detail_after_a_correction(self):
        for preview in (True, False):
            for q in ('我讲完了，换你了。', self.back, '换你了，你怎么想？'):
                self.assertIn('彼此', self.cue(q, *self.scene, preview=preview))
                data = str(self.data())
                self.assertIn('哥哥把手套递给了你', data)
                self.assertIn('你把围巾给了哥哥', data)
                self.assertNotIn('你把手套递给了哥哥', data)
            self.assertIn('哥哥给你', self.cue('手套是谁给谁的？', *self.scene, self.back, preview=preview))
            self.short()
            self.assertIn('给哥哥了', self.cue('我把围巾给谁了？', *self.scene, self.back, '手套是谁给谁的？'))
        for i in (2, 3, 4, 5):
            self.assertNotIn('哥哥给你', self.cue('手套是谁给谁的？', *self.scene, self.back, gaps=(i,)))

    def test_dont_celebrate_reciprocity_after_one_act_is_corrected(self):
        scene = ('先等我说完。', '我把书递给了同桌。', '同桌借给了我一把伞。', '不对，我说反了。是我借给了同桌一把伞。')
        cue = self.cue(PASS, *scene)
        self.assertIn('两样', cue)
        self.assertNotIn('彼此', cue)
        self.assertIn('你把伞借给了同桌', str(self.data()))
        self.assertNotIn('同桌借给了你', str(self.packet))
        self.assertIn('你借给同桌', self.cue('那把伞是谁借给谁的？', *scene, PASS))
        self.assertIn('你给同桌', self.cue('那本书是谁给谁的？', *scene, PASS, '那把伞是谁借给谁的？'))

    def test_confirm_the_two_items_only_after_both_are_known(self):
        for q in ('她收到了哪两样东西？', '我给她的是哪两件？', '现在是我给了她哪两样东西？'):
            cue = self.cue(q, self.two, '水杯是谁给谁的？', self.fix)
            self.assertIn('围巾和水杯', cue)
            self.short()
            self.assertNotIn('围巾和水杯', self.cue(q, self.two))
        self.assertIn('你给她', self.cue('水杯是谁给谁的？', self.two, self.fix))
        self.assertNotIn('你给她', self.cue('水杯是谁给谁的？', self.two, '水杯是我给她的吗？'))
        self.assertNotIn('围巾和水杯', self.cue('我给她的是哪两件？', self.two, '要是水杯是我给她的。'))

    def test_do_not_infer_the_owner_or_buyer_from_person_and_item_answers(self):
        scene = (UMBRELLA, SCARF, PASS, '你还记得伞是谁给谁的吗？', '那围巾呢？', '我给她的是什么？', '她给我的呢？')
        self.assertIn('物主', self.cue('那谁才是伞的主人？', *scene))
        self.assertIn('热茶的物主', self.cue('热茶呢？', '她递给我一杯热茶，我把面包递给了她。', '面包是谁的？'))
        self.assertIn('不知道谁买的', self.cue('那是她自己买的吗？', self.two, self.fix, '她收到了哪两样东西？'))
        for line in ('她昨天在网上买的水杯。', '之前她买了个水杯。'):
            self.assertNotIn('不知道谁买的', self.cue('水杯是谁买的？', line, self.two))
        for q in ('你觉得应该谁买？', '我忘了买水杯了。', '她想买个一样的吗？', '那个杯子贵不贵？'):
            self.assertNotIn('不知道谁买的', self.cue(q, self.two))


class HerOwnReaction(Exchange):
    snack = '她把热茶递给我，我把面包递给了她。'
    winter = '我把手套留给了姐姐，姐姐给了我一条围巾。'
    books = '我把书借给了同桌，同桌把雨伞借给了我。'
    free = '我把围巾塞给了她，她留给我一个水杯。'

    def test_take_a_personal_dispute_seriously_before_either_person_explains_it(self):
        for statement in ('我和她刚刚吵了一架。', '我跟我姐吵架了。', '我和同桌闹了矛盾。', '我和他刚吵了两句。',
                          '我和哥哥刚才闹别扭了。', '昨天我跟我弟拌嘴了。', '我跟她刚吵架了。'):
            for preview in (True, False):
                with self.subTest(statement=statement):
                    cue = self.cue(statement, preview=preview)
                    self.assertIn('先听他讲经过', cue)
                    self.assertNotIn('感叹句', cue)
                    self.assertNotIn('快和好', cue)
                    self.short()
        for line in ('我跟他刚刚吵了一架吗？', '她说“我和妹妹刚吵了两句”。',
                     '我和她真的吵架了该怎么办？', '她和朋友吵了一架。', '我跟她没吵架。', '我跟她吵了一架的戏怎么写？'):
            self.assertNotIn('先听他讲经过', self.cue(line))

    def test_terse_acknowledgments_respect_the_request_without_a_story_in_progress(self):
        for line in ('先别开玩笑。', '你别拿这事开玩笑。', '别拿我开玩笑了。'):
            for earlier in ((), ('我刚跟哥哥吵了一架。',), ('我把热茶递给了她。',)):
                with self.subTest(line=line, earlier=earlier):
                    cue = self.cue(line, *earlier)
                    self.assertIn('认真听', cue)
                    self.assertIn('答应', cue)
                    self.short()
        self.assertNotIn('认真听', self.cue('你让我别开玩笑吗？'))

    def test_do_not_switch_the_other_person_after_an_apology(self):
        prior = ('我和她刚吵了一架。', '我已经向她道过歉了。')
        q = '谁向谁道的歉？'
        self.assertIn('你向她', self.cue(q, *prior))
        self.assertEqual('你向她道歉', self.data()['道歉的经过'])
        self.assertIn('她向你', self.cue(q, prior[0], '她已经向我道过歉了。'))
        self.assertNotIn('他的她', str(self.packet))
        self.assertEqual('她向你道歉', self.data()['道歉的经过'])
        self.assertNotIn('道歉的方向', self.cue(q, prior[0], '我已经向他道过歉了。'))
        self.cue(q, '我跟我姐吵了两句。', prior[1])
        self.assertEqual('你向姐姐道歉', self.data()['道歉的经过'])
        self.assertNotIn('道歉的方向', self.cue(q, '我跟我哥吵了两句。', prior[1]))

    def test_an_apology_alone_cannot_settle_the_outcome(self):
        fight = '我跟她刚吵了一架。'
        mine = '我已经向她道过歉了。'
        hers = '她已经向我道过歉了。'
        ask = '那我们和好了吗？'
        for action in (mine, hers):
            for bridge in ((), ('谁向谁道的歉？',)):
                self.assertIn('只知道道歉的经过', self.cue(ask, fight, action, *bridge))
                self.short()
        for q in ('她原谅我了吗？', '那她是不是原谅我了？', '所以我们俩算是和好了？'):
            self.assertIn('只知道道歉的经过', self.cue(q, fight, mine))
        for q in ('我们和好了。', '她原谅我了。', '他原谅我了吗？', '我们还能和好吗？', '她说“我们和好了吗？”'):
            self.assertNotIn('只知道道歉的经过', self.cue(q, fight, mine))
        self.assertNotIn('只知道道歉的经过', self.cue('她原谅我了吗？', fight, hers))
        self.assertNotIn('只知道道歉的经过', self.cue(ask, fight, mine, '她亲口说和好了。'))
        self.assertNotIn('只知道道歉的经过', self.cue(ask, fight, mine, gaps=(2,)))

    def test_reacting_from_outside_the_story_does_not_make_her_the_borrower(self):
        for q in (self.books, self.free, self.snack):
            self.assertIn('你俩', self.cue(q))
            self.assertIn('你俩', self.cue(PASS, '听我讲完。', q))
        self.assertIn('收尾', self.cue(self.winter))
        self.assertNotIn('“暖和”收尾', self.cue(self.winter))
        self.assertNotIn('说到“下午茶”就停', self.cue(self.snack))
        self.assertIn('心情”就停', self.cue(self.books, '我们才吵过架，心情很糟。'))
        self.assertNotIn('你俩', self.cue(self.free, '我今天一点都不开心。'))

    def test_tone_just_before_the_pause_survives_without_retelling_the_argument(self):
        tea = '她把热茶递给我。'
        bread = '我把面包递给她。'
        pause = '先听我说完。'
        for line in ('她很难过。', '我跟她在老车站吵了一架。', '先别拿这件事开玩笑。', '我们刚闹了点矛盾。'):
            for parts in ((line, pause, tea, bread, PASS), (pause, line, self.snack, PASS),
                          (line, pause, self.snack, '我说完了。', '你说吧。'),
                          (line, '她那天没说话。', tea, bread)):
                with self.subTest(parts=parts):
                    cue = self.cue(parts[-1], *parts[:-1])
                    self.assertIn('更在意', cue)
                    self.assertNotIn('下午茶', cue)
                    self.assertNotIn('老车站', str(self.packet))
        self.assertIn('下午茶', self.cue(PASS, line, pause, tea, bread, gaps=(1,)))
        self.assertIn('下午茶', self.cue(bread, line, '那天在校门口。', tea, gaps=(1,)))
        self.assertIn('下午茶', self.cue(PASS, line, '今天说点开心的。', pause, tea, bread))

    def test_a_request_not_to_joke_is_not_part_of_the_story(self):
        first = '你先听我讲完。'
        for line in ('别开玩笑了。', '先别拿这件事开玩笑。', '你别拿我开玩笑。'):
            self.assertIn('认真听', self.cue(line, first, self.snack))
            self.assertIn('更在意', self.cue(PASS, first, self.snack, line))
            self.assertNotIn('开玩笑', str(self.data()))
        self.assertNotIn('认真听', self.cue('她又说“别开玩笑了”。', first))
        self.assertNotIn('认真听', self.cue('别开玩笑了，换个话题。', first))

    def test_a_line_in_a_game_is_not_a_story_about_the_person_here(self):
        for intro in ('咱俩玩句子接龙吧。', '我在写一段剧本。', '下面是她说的台词。', '现在咱俩来角色扮演。',
                      '这只是个剧本。', '下面是角色说的话。'):
            with self.subTest(intro=intro):
                self.assertNotIn('彼此递东西', self.cue(self.snack, intro))
                self.assertNotIn('只问递给了谁', self.cue(ASK, intro, BOTH))
                self.assertNotIn('你给她', self.cue(ASK, intro, UMBRELLA, SCARF))
                self.assertNotIn('下午茶', self.cue(PASS, '先等我说完。', intro, self.snack))
        self.assertIn('你给她', self.cue(ASK, '我在写剧本。', '回到我自己的事。', UMBRELLA))

    def test_a_listening_pause_does_not_turn_a_stage_direction_into_a_personal_fact(self):
        for intro in ('我在写剧本。', '下面是她说的台词。', '咱俩先来角色扮演。'):
            for story in ((BOTH,), (UMBRELLA, SCARF)):
                previous = (intro, '先听我讲完。', *story)
                self.assertNotIn('他自己的事', self.cue(PASS, *previous))
                self.assertNotIn('你给她', self.cue(ASK, *previous))
                self.assertNotIn('你给她', self.cue(ASK, *previous, PASS))
                self.assertIn('你给她', self.cue(ASK, *previous, PASS, gaps=(1,)))
            self.assertIn('你给她', self.cue(ASK, intro, '回到我自己的事。', '先等我说完。', BOTH))

    def test_hearing_one_action_after_a_dispute_is_not_an_invitation_to_praise_it(self):
        for action in (SCARF, UMBRELLA):
            for previous in (('先听我讲完。', '我在校门口跟她吵架了。', action),
                             ('我在校门口跟她吵架了。', '你先听我说完。', action)):
                self.assertIn('更在意', self.cue(PASS, *previous))
                self.assertNotIn('我喜欢', str(self.packet))
                self.assertNotIn('校门口', str(self.packet))

    def test_react_to_the_two_actions_even_without_a_request_to_wait(self):
        for story, focus in ((self.snack, '下午茶'), (self.winter, '暖和'), (self.books, '还东西'),
                             (self.free, '水杯')):
            for prefix in ((), ('放学碰到了朋友。',)):
                with self.subTest(story=story, prefix=prefix):
                    cue = self.cue(story, *prefix)
                    self.assertIn(focus, cue)
                    self.assertIn('彼此', cue)
                    self.assertNotIn('我喜欢你把', cue)
                    self.data()
                    self.assertIn(focus, self.cue(PASS, '你先听我讲完。', *prefix, story))
                    self.data()
        self.assertIn('下午茶', self.cue('我把面包递给了她。', '她把热茶递给我。'))
        self.assertIn('暖和', self.cue('哥哥给了我一条围巾。', '我把手套留给了哥哥。'))

    def test_pause_first_and_take_the_invitation_later(self):
        for current, before in ((SCARF, (UMBRELLA,)), (UMBRELLA, (SCARF,)), (self.winter, ())):
            cue = self.cue(current, '先听我讲完。', *before)
            self.assertIn('还没讲完', cue)
            self.assertIn('小小的意外', cue)
            self.assertIn('句号收尾', cue)
            self.assertNotIn('暖和', cue)
            self.short()
        self.assertIn('暖和', self.cue(PASS, '先听我讲完。', self.winter))

    def test_no_cheerful_assumption_on_a_break_or_a_difficult_topic(self):
        for story in ('她说“我把伞给了她，她把围巾留给了我”。', '我想把热茶给她，她也许会给我面包。',
                      '同桌把书借给我，我给朋友一把伞。', '我把手套给我姐，我哥把围巾给我。', '她把伞给我，我又把伞给她。'):
            self.assertNotIn('彼此', self.cue(story))
        for opts in ({'adjacent': False}, {'gaps': (1,)}, {'flag': (0, 'local_reference')}):
            self.assertNotIn('下午茶', self.cue('我把面包递给她。', '她把热茶递给我。', **opts))
        for prior in ('我现在特别难过。', '我跟姐姐吵架了。', '我一点也不觉得好笑。', '先别开玩笑了。'):
            self.assertNotIn('下午茶', self.cue(self.snack, prior))
            self.assertNotIn('下午茶', self.cue(PASS, '先听我说完。', prior, self.snack))
            cue = self.cue(PASS, '先听我讲完。', prior, '她把热茶递给我。', '我把面包递给她。')
            self.assertNotIn('最喜欢', cue)
            self.assertNotIn('下午茶', cue)
