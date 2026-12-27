"""A direct invitation, request or closing always interrupts the wait."""
from test_ai_speaking_turns import Exchange

from app.ai_company import company_turn
from app.ai_listening import hearing_request, requests_time_to_finish, while_telling
from app.ai_outings import outing_step, outing_update


HOLD = '先听我讲完再说你的看法。'
PICTURE = '我第一次把画发到网上。'
REACTION = '有人给我留了个问号。'
TAIL = '他说是他家小猫踩的。'
DRAWING = (HOLD, PICTURE, REACTION, '就一个问号。', '我盯着它看了半天。', '……', '后来我去问他了。', TAIL)
GO = '我想跟同桌去看展。'
BUSY = '结果她刚发消息说临时有事。'
TICKET = '我都已经把票买好了。'
AFTER = '她后来又说，下午三点以后能来。'
POSTPONE = '我刚才其实还没说完呢。'
ENDING = '好啦，我说完了。'
GUEST = (GO, BUSY, '先听我说完。', TICKET, '买了两张。', '一张是给她的。', '我不是来问怎么办的。')
RELIEF = '你听到哪句才松了口气？'
NO_WORDS = '我今天有点不想说话。'
STAY = '能陪我待一会儿吗？'
IDEAS = '不用替我想办法。'
HERE = '你还在吗？'
READY = '我现在想说了。'
TOGETHER = (NO_WORDS, STAY, IDEAS, '嗯。', '……', HERE, '我也没走。', '刚才我想了好久。')


class FinishFirst(Exchange):
    def test_asking_who_passed_what_after_the_story(self):
        setup = (HOLD, '我去车站送朋友。', '她忽然不说了。')
        ask = '你还记得是谁把东西递给谁的吗？'
        for action, outgoing, incoming in (
                ('我把外套塞给了她。', '你', '她'),
                ('他把那条围巾递给了我。', '他', '你'),
                ('她把书留给了我。', '她', '你')):
            with self.subTest(action=action):
                for preview in (True, False):
                    self.assertIn('只问递给了谁', self.cue(ask, *setup, action, '我说完了，换你了。', preview=preview))
                    self.assertIn(outgoing + '给' + incoming, self.packet[-1]['content'])
                    self.short()
        self.assertIn('你给她', self.cue('那件外套是谁给谁的？', *setup, '我把外套塞给了她。'))
        self.assertIn('她给你', self.cue('刚才谁递给谁来着？', *setup, '她把伞递给了我。'))
        for q in ('那本书是谁给谁的？', '你记得那件外套是谁的吗？', '那件外套是谁买的？', '谁还给谁的？',
                  '我问你，谁把这句话说给谁的？', '她问“刚才谁递给谁来着？”', '刚才谁递给谁来着？帮我改得更自然。'):
            self.assertNotIn('只问递给了谁', self.cue(q, *setup, '我把外套塞给了她。'))
        for ending in ('她说“我把外套塞给了她”。', '他把那件外套交给了她。', '我想把围巾递给她。', '我把帽子递给她了吗？'):
            self.assertNotIn('只问递给了谁', self.cue(ask, *setup, ending))
        self.assertNotIn('只问递给了谁', self.cue(ask, *setup, '她把书递给了我。', '我们先聊聊电影。'))
        self.assertNotIn('只问递给了谁', self.cue(ask, *setup, '她把书递给了我。', adjacent=False))
        for opts in (dict(gaps=(4,)), dict(gaps=(5,)), dict(flag=(3, 'web_search')), dict(flag=(4, 'local_reference'))):
            self.assertNotIn('只问递给了谁', self.cue(ask, *setup, '她把书递给了我。', '我说完了。', **opts))

    def test_another_person_falling_quiet_does_not_end_the_listeners_story(self):
        beginning = (HOLD, '我去车站送弟弟。', '他一直在跟我说话。', '车来了。')
        for pause in ('他突然就不说了。', '她一下子不讲了。', '同桌说着说着就不说了。',
                      '我姐忽然不说话了。', '他没再说话。'):
            with self.subTest(pause=pause):
                self.assertIn('故事里的人安静了', self.cue(pause, *beginning))
                self.short()
                self.assertIn('你在听', self.cue('我把外套塞给了他。', *beginning, pause))
                self.short()
        story = (*beginning, '他突然就不说了。', '我把外套塞给了他。')
        for preview in (True, False):
            self.assertIn('他自己的事', self.cue('我讲完了，换你了。', *story, preview=preview))
            self.assertEqual(self.data(), {'他刚讲的事': ['他突然就不说了。', '你把外套塞给了他。']})

    def test_stopping_now_and_talking_about_a_stop_are_different(self):
        previous = [HOLD, '我去车站送弟弟。']
        for line in ('我不说了。', '他不说了，我也先不说了。', '我突然就不讲了。', '我也先不讲了。',
                     '他不说了？', '他不说了你接着讲吧。', '她不说了怎么办', '刚才你怎么不说了？',
                     '如果他突然不说了呢？', '他不说了。先别聊这件事。'):
            with self.subTest(line=line):
                self.assertFalse(while_telling(line, previous)[0])
                self.assertFalse(while_telling('我把外套塞给了他。', [*previous, line])[0])
        for opts in (dict(adjacent=False), dict(gaps=(2,)), dict(flag=(0, 'local_reference'))):
            self.assertNotIn('故事里的人安静了', self.cue('她忽然不说了。', *previous, **opts))
        self.assertNotIn('故事里的人安静了', self.cue('他不说了。'))
        self.assertNotIn('故事里的人安静了', self.cue('她说“他不说了”。', *previous))

    def test_too_late_to_say_thanks_is_a_detail_not_a_new_speaker(self):
        story = (HOLD, '下台以后。', '我看见老师站在门口。', '她拿了一大束向日葵。',
                 '她把花全递给了我。', '我还没来得及说谢谢。', '她就走了。')
        self.assertIn('全给他了', self.cue(story[4], *story[:4]))
        self.assertIn('还没来得及开口', self.cue(story[5], *story[:5]))
        self.assertNotIn('全给他了', self.cue('我把花全递给了她。', *story[:4]))
        self.assertNotIn('全给他了', self.cue('她把花全递给了同学。', *story[:4]))
        self.assertNotIn('还没来得及开口', self.cue('谢谢你听我讲完。', *story[:5]))
        self.assertIn('他自己的事', self.cue('我讲完了，你怎么想？', *story))
        self.assertEqual(self.data(), {'他刚讲的事': ['你还没来得及说谢谢。', '她就走了。']})
        for line in ('我还没来得及说“谢谢”。', '她没来得及说谢谢。', '我跟她说谢谢。', '我本来想说谢谢。'):
            self.assertFalse(while_telling('我说完了，换你了。', [HOLD, line])[1])

    def test_notice_a_detail_then_let_the_narrator_keep_the_floor(self):
        for line in ('她拿了一大束向日葵。', '他手里捧着一杯热茶。', '我拎着一小袋橘子。'):
            with self.subTest(line=line):
                cue = self.cue(line, HOLD, (PICTURE, '我在听。'))
                self.assertIn('名词', cue)
                self.assertNotIn('只说你愿意等', cue)
                self.short()
        for q in ('我拿了一个主意。', '她拿了一束花吗？', '我手里拿着一本《你好吗》。',
                  '你拿了一束花。', '他拿了一束花，帮我写首诗。', '她说“他拿了一束花”。'):
            self.assertNotIn('名词', while_telling(q, [HOLD, PICTURE])[0], q)
        self.assertNotIn('名词', self.cue('她拿了一束花。', PICTURE))
        self.assertNotIn('名词', self.cue('她拿了一束花。', HOLD, PICTURE, adjacent=False))
        for event in ('车来了。', '火车进站了。', '车门开了。'):
            self.assertIn('一个语气词', self.cue(event, HOLD, '我送同学到车站。'), event)
            self.short()
        self.assertFalse(while_telling('车来了吗？', [HOLD, '我去车站了。'])[0])

    def test_handing_something_over_in_the_story_does_not_make_yachiyo_the_recipient(self):
        before = [HOLD, '我到机场送朋友。', '她突然不说了。']
        ask = '我说完了，换你了。'
        for line, direction in (('我把外套塞给了她。', '听众把东西递给了别人'),
                                ('我把那条围巾递给了他。', '听众把东西递给了别人'),
                                ('她把围巾递给了我。', '听众从别人手里接到东西'),
                                ('他把那件大衣塞给了我。', '听众从别人手里接到东西')):
            with self.subTest(line=line):
                self.assertIn('你在听', self.cue(line, *before))
                self.short()
                self.assertIn(direction, self.cue(ask, *before, line))
                self.assertEqual(self.data()['他刚讲的事'][-1], line.replace('我', '你'))
        for line in ('我想把外套递给她。', '他把围巾塞给了她。', '她说“我把外套递给他”。',
                     '我没把外套给她。', '我把外套塞给她了吗？', '我把他写的信递给了她。'):
            self.assertNotIn('听众把东西递给了别人', self.cue(ask, *before, line))
        self.assertNotIn('听众把东西递给了别人', self.cue(ask, *before, '我把外套递给她。', gaps=(2,)))

    def test_the_opinion_is_requested_later(self):
        for q in (HOLD, '这次先让我从头讲完。', '你听我说完，再说说你的感受。', '能不能等我讲完再说你的看法？',
                  '我先讲，你别急着替我接。', '这回先不要猜，让我从头讲完。', '让我把这件事讲完。', POSTPONE):
            with self.subTest(q=q):
                self.assertTrue(requests_time_to_finish(q))
                self.assertIn('让他接着讲', hearing_request(q))
                self.assertIn('不想打岔', self.cue(PICTURE, q))
                self.short()

    def test_quotations_and_conditionals_do_not_claim_the_floor(self):
        for q in ('我先讲完了，你呢？', '如果我先讲，你别急着替我接。', '不是要你先听我讲完再说你的看法。',
                  '我让他听我说完。', '她让我从头讲完。', '她说“听我讲完再说你的看法”。',
                  '先听我讲完再说你的看法怎么翻译？', '我说了句“你先听我讲完”。',
                  '第一句是“你先听我说完”。', '《我还没说完》', '我要演一个不停说“听我说完”的人。',
                  '下次请你先听我讲完。', '刚才我还没说完她就跑了。', '其实我已经说完了。'):
            self.assertFalse(requests_time_to_finish(q), q)
            self.assertNotIn('不想打岔', self.cue(PICTURE, q), q)

    def test_art_news_does_not_trigger_an_interview(self):
        for preview in (False, True):
            self.assertIn('不想打岔', self.cue(PICTURE, HOLD, preview=preview))
            self.short()
            self.assertIn('他还没说完', self.cue(REACTION, *DRAWING[:2], preview=preview))
            self.short()
            self.assertIn('数量', self.cue('就一个问号。', *DRAWING[:3], preview=preview))
            self.assertIn('正在停顿', self.cue('……', *DRAWING[:5], preview=preview))
            self.assertIn('他还没说完', self.cue(TAIL, *DRAWING[:-1], preview=preview))
            self.short()
            self.assertIn('轮到你了', self.cue('我讲完了，现在换你了。', *DRAWING, preview=preview))
            self.assertEqual(self.data(), {'听众转述的解释': '他说是他家小猫踩的'})
        self.assertIn('发出去', self.cue(PICTURE))

    def test_hearing_the_explanation_does_not_tell_us_what_the_person_thought(self):
        first = '你听到问号的时候，也以为他不喜欢吗？'
        favourite = '这件事里，你最喜欢哪一小段？'
        for q in ('我讲完了，现在换你了。', '我说完了，你觉得呢？', '你怎么看？'):
            for preview in (True, False):
                self.assertIn('问号是对方家的猫踩出来的', self.cue(q, *DRAWING, preview=preview))
                self.assertEqual(self.data(), {'听众转述的解释': '他说是他家小猫踩的'})
                self.assertIn('看不出那个人喜不喜欢', self.cue(first, *DRAWING, q, preview=preview))
                self.short()
                self.assertIn('最喜欢猫踩出了问号', self.cue(favourite, *DRAWING, q, first, preview=preview))
                self.short()
        for q in ('你听到问号的时候，也以为她不喜欢吗？', '你听到感叹号的时候，也以为他喜欢吗？'):
            self.assertNotIn('看不出那个人喜不喜欢', self.cue(q, *DRAWING, '我讲完了，轮到你了。'))
        for opts in (dict(adjacent=False), dict(gaps=(5,)), dict(flag=(3, 'web_search'))):
            self.assertNotIn('最喜欢猫踩出了问号', self.cue(favourite, *DRAWING, '你怎么看？', first, **opts))
        self.assertNotIn('最喜欢猫踩出了问号', self.cue(favourite, *DRAWING, '你怎么看？', '说说别的。'))

    def test_a_different_keypress_keeps_the_mark_and_owner(self):
        q = '我讲完了，轮到你了。'
        other = (HOLD, '有人给我留了个感叹号。', '就一个感叹号。', '我看着它好久。', '后来我问她了。')
        cause = '她说是她家的小狗按的。'
        self.assertIn('感叹号是对方家的狗按出来的', self.cue(q, *other, cause))
        self.assertIn('最喜欢狗按出了感叹号', self.cue('这个故事里你最喜欢哪段？', *other, cause, q))
        for ending in ('他说是他家的小狗按的。', '她说那个问号是她家的小狗按的。', '她说是她自己按的。'):
            self.assertNotIn('感叹号是对方家的狗', self.cue(q, *other, ending))
        self.assertNotIn('对方家的狗', self.cue(q, HOLD, '我刚才写了个问号。', cause))

    def test_an_unpunctuated_question_interrupts_the_account(self):
        for q in ('她是不是没看见', '她有没有来', '他要不要来', '她该不该去', '老师愿不愿意听'):
            self.assertFalse(while_telling(q, [HOLD, PICTURE])[0], q)
            self.assertFalse(while_telling(REACTION, [HOLD, PICTURE, q])[0], q)
        self.assertFalse(while_telling('她说“救命”。', [HOLD, PICTURE])[0])

    def test_reported_reply_does_not_become_instructions(self):
        for q in ('她说“听我讲完”。', '我就说了句“先别猜”。', '他回了句“换你讲”。', '她说「好」。'):
            self.assertIn('有人说的一句话', self.cue(q, HOLD, PICTURE))
            self.short()
            self.assertNotIn(q, self.cue(REACTION, HOLD, PICTURE, q))
            self.assertFalse(while_telling('我讲完了，现在换你了。', [HOLD, PICTURE, q])[1])
        for end in ('她说“最好明天去”。', '他说是我自己写的。', '他说是《另一个故事》。'):
            self.assertFalse(while_telling('我讲完了，现在换你了。', [HOLD, PICTURE, end])[1])

    def test_ellipsis_fragments_and_a_new_question(self):
        before = ('这回先不要猜，让我从头讲完。', '我在门口等我姐。')
        self.assertIn('还没讲完', self.cue('等着等着。', *before))
        more = before + ('等着等着。', '有个小朋友跑了过来。', '我还没来得及说谢谢。')
        self.assertIn('他还没说完', self.cue('他就跑了。', *more))
        for q in ('结果呢？', '你来猜，好不好？', '你会怎么办？', '你能不能给我一点建议？',
                  '你喜欢这样的结尾吗？', '我要不要再问问她？', '她是不是已经走了？', '换个话题吧。'):
            self.assertFalse(while_telling(q, more)[0], q)
        self.assertFalse(while_telling(PICTURE, (*more, '你会怎么办？'))[0])
        self.assertNotIn('不想打岔', self.cue(PICTURE, *more, ENDING))

    def test_no_crossing_gaps_tools_or_the_eight_turn_limit(self):
        for opts in (dict(gaps=(1,)), dict(adjacent=False), dict(flag=(0, 'web_search')),
                     dict(flag=(0, 'local_reference'))):
            self.assertNotIn('不想打岔', self.cue(PICTURE, HOLD, **opts))
        for i in (1, 3, 6):
            self.assertNotIn('轮到你了', self.cue('我讲完了，现在换你了。', *DRAWING, gaps=(i,)))
        self.assertFalse(while_telling('她后来走了。', [HOLD] + [PICTURE] * 8)[0])

    def test_quoted_instructions_are_not_transferred_to_a_later_turn(self):
        dialogue = ('我在写一小段对白。', '第一句是“你先听我说完”。', '第二句是“我在听”。')
        self.assertNotIn('不想打岔', self.cue(PICTURE, *dialogue))
        self.assertFalse(while_telling(PICTURE, dialogue)[0])

    def test_listening_is_not_a_reason_to_ignore_a_distress_signal(self):
        for q in ('我受伤了。', '我遇到危险了。', '我得去医院了。', '她说是有人威胁她。'):
            self.assertFalse(while_telling(q, [HOLD, PICTURE])[0], q)


class TwoTickets(Exchange):
    def test_the_extra_details_belong_to_the_same_pair(self):
        for preview in (False, True):
            self.assertIn('先听他讲', self.cue(TICKET, *GUEST[:3], preview=preview))
            self.assertIn(GO, self.data().values())
            self.assertIn('数量', self.cue('买了两张。', *GUEST[:4], preview=preview))
            self.assertIn('同桌又能来了', self.cue(AFTER, *GUEST, preview=preview))
            self.assertIn(GO, self.data().values())
            self.assertIn('不想打岔', self.cue('她说想把那张票留作纪念。', *GUEST, AFTER, POSTPONE,
                                              preview=preview))
            self.assertIn('只答听到能来', self.cue(RELIEF, *GUEST, AFTER, POSTPONE,
                                                '她说想把那张票留作纪念。', ENDING, preview=preview))
            self.short()

    def test_reactions_keep_their_local_context(self):
        self.assertIn('只感叹一句', self.cue(TICKET, GO, BUSY))
        self.assertNotIn('先听他讲', self.cue(TICKET, GO, BUSY, '同桌说“你等我讲完”。'))
        for extra in (('买了两张。',), (TICKET, '一张是给我姐的。'), (TICKET, '先不聊这事了。'),
                      (TICKET, '我去买了两张明信片。'), (TICKET, '其实我跟她取消了。')):
            self.assertNotIn('同桌又能来了', self.cue(AFTER, GO, BUSY, *extra))
        self.assertNotIn('同桌又能来了', self.cue(AFTER, *GUEST, gaps=(3,)))

    def test_a_free_evening_and_a_confirmed_meeting_are_separate(self):
        who = '我和室友约好去看电影。'
        busy = '她突然说来不了。'
        start = (who, busy, '可以先听我讲完吗？', '可是票已经买好了。')
        pair = (*start, '我买了两张电影票。', '其中一张留给她的。')
        free = '她刚说晚上八点以后有空。'
        distinction = '八点以后有空，也不等于八点见面。'
        choice = '如果是你呢，你会怎么做？'
        settled = '那我们最后定了几点？'
        self.assertIn('还没定下几点见', self.cue(free, *pair))
        self.assertIn('区分有空和约好', self.cue(distinction, *pair, free))
        self.assertIn('先跟室友确认', self.cue(choice, *pair, free, distinction))
        self.assertIn('还没有定好', self.cue(settled, *pair, free, distinction, choice))
        self.short()
        for prefix in ((*start, '一张是留给她的。'), (*start, '一张是给她的。'),
                       (*start, '买了两张。', '一张给他的。'), (*pair, '我去画画了。')):
            self.assertNotIn('有空的时间', self.cue(free, *prefix))
        self.assertNotIn('还没定下几点见', self.cue('他刚说晚上八点以后有空。', *pair))
        for line in ('我们定了晚上九点在影院见面。', '不去了。', '其实是我同桌。', '换个话题。'):
            self.assertNotIn('还没有定好', self.cue(settled, *pair, free, line))
        self.assertNotIn('先跟室友确认', self.cue(choice, *pair, free, distinction.replace('八', '七')))
        self.assertNotIn('还没有定好', self.cue(settled, *pair, free, gaps=(2,)))

    def test_an_open_afternoon_is_not_a_promise(self):
        self.assertIn('说能来了', self.cue(RELIEF, AFTER))
        for lines in (('她说三点后有空。',), (AFTER, '他说想把那张票留作纪念。', ENDING),
                      (AFTER, '她说她已经不想来了。'), (AFTER, '我也吃过晚饭了。'), ()):
            self.assertFalse(outing_update(outing_step(RELIEF), lines)[0])
        self.assertNotIn('说能来了', self.cue(RELIEF, AFTER, adjacent=False))


class QuietTime(Exchange):
    def test_a_request_to_stay_is_not_an_invitation_to_guess(self):
        for preview in (False, True):
            for i, cue in ((1, '告诉他你在这里'), (2, '愿意陪他'), (3, '安静地待着'), (4, '安静地待着'),
                           (5, '确认你还在'), (6, '两个人都还在'), (7, '他花了些时间')):
                with self.subTest(i=i, preview=preview):
                    self.assertIn(cue, self.cue(TOGETHER[i], *TOGETHER[:i], preview=preview))
                    if i > 1:
                        self.short()
            self.assertIn('愿意开口', self.cue(READY, *TOGETHER, preview=preview))
            self.assertIn('只是小事', self.cue('好像也没什么大事。', *TOGETHER, READY, preview=preview))

    def test_do_not_fill_a_pause_or_repeat_a_nod(self):
        self.assertIn('告诉他你还在', self.cue('……', STAY, ('嗯。', '嗯。')))
        self.assertIn('语气词', self.cue('……', STAY, ('嗯。', '我在呢。')))
        for q in ('嗯？', '……？', '我没走吗？', '她问“你还在吗？”', '你是不是还在等同桌？',
                  '《你还在吗》', '你还在吗？给我出个主意。', '我想到一个办法。'):
            self.assertFalse(company_turn(q, TOGETHER, '嗯。'), q)

    def test_a_first_acknowledgement_is_different_from_a_later_pause(self):
        for preview in (False, True):
            self.assertIn('你陪着他，只说你在', self.cue('嗯。', '先陪我待一会儿吧。', preview=preview))
            self.assertIn('安静地待着', self.cue('嗯。', STAY, IDEAS, preview=preview))
            self.assertIn('轻轻应一声', self.cue('……', (STAY, '我在呢。'), preview=preview))

    def test_wishing_someone_good_morning_does_not_commit_to_an_all_nighter(self):
        self.assertIn('眼下愿意陪他', self.cue('就是想有人陪我坐到天亮。', STAY))
        self.assertIn('道早安', self.cue('天快亮了，和我说声早安吧。', STAY))
        for q in ('她说想有人陪她到天亮。', '我想一个人坐到天亮。', '我同桌想有人陪我到天亮。',
                  '“天快亮了，跟我说声早安”这句话怎么样？'):
            self.assertFalse(company_turn(q, TOGETHER, '嗯。'), q)

    def test_no_inference_of_company_from_solitude_or_habit(self):
        for args in ((NO_WORDS,), ('我想一个人静静。',), ('她说“能陪我待一会儿吗”。',),
                     (STAY, '我今天去打球了。'), (STAY, '先聊别的。'), (STAY, '你先说我听。')):
            self.assertFalse(company_turn(HERE, args, '嗯。'), args)
        for opts in (dict(adjacent=False), dict(gaps=(2,)), dict(flag=(2, 'local_reference')),
                     dict(flag=(2, 'web_search'))):
            self.assertNotIn('确认你还在', self.cue(HERE, *TOGETHER[:5], **opts))
        self.assertFalse(company_turn(HERE, [STAY] + ['嗯。'] * 9, '嗯。'))
