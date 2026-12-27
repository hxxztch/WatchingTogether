"""A listener's account of a call gives neither audio nor permission to place one."""
from test_ai_speaking_turns import Exchange
from unittest.mock import patch

from app.ai_assistant import complete
from app.ai_dialogue_examples import local_quote_reply
from app.ai_trial import shared_history, trial_route


MUM = '我妈刚给我打了个电话。'
DAD = '我给爸爸打了个电话。'
SIS = '我刚和姐姐通完电话。'
LITTLE = '我刚接到妹妹的电话。'
MISSED = '他没接。'
BACK = '后来他又打回来了。'
DINNER = '她就问我吃饭了没。'
JOKE = '她给我讲了个笑话。'
WHO = '谁打给谁？'
START = '一开始是谁先打的？'
END = '谁先挂了电话？'
HEARD = '你听见了吗？'


class FamilyCall(Exchange):
    def test_a_call_coming_in_with_or_without_a_reported_question(self):
        for line, answer in (('爸爸刚给我来电话了。', '爸爸打给你'), ('我妈刚来电话了。', '妈妈打给你'),
                             ('我哥刚打来一个电话。', '哥哥打给你'), ('我妈刚打来电话问我吃饭了没。', '妈妈打给你')):
            with self.subTest(line=line):
                self.assertIn('电话', self.cue(line))
                self.assertIn('“' + answer + '”', self.cue(WHO, line))
                self.short()
        for line in ('我妈刚打来电话问我吃饭了没。', '我妈刚来电话了，她问我吃饭了没。'):
            self.assertIn('“问你吃饭了没”', self.cue('她问了什么？', line))
        for line in ('我妈给我哥来电话了。', '我妈刚来电话了吗？', '我妈刚来电话的事是我编的。',
                     '我妈没给我来电话。', '我妈刚打来电话问我爸吃饭了没。'):
            self.assertNotIn('“妈妈打给你”', self.cue(WHO, line))

    def test_a_phone_call_is_not_a_pickup_or_immediate_good_news(self):
        for preview in (False, True):
            for opening in (MUM, SIS, DAD, LITTLE, '刚才我哥给我打电话了。', '我刚和我弟通了个电话。'):
                with self.subTest(opening=opening, preview=preview):
                    cue = self.cue(opening, preview=preview)
                    self.assertIn('电话', cue)
                    self.assertNotIn('感叹句', cue)
                    self.assertNotIn('接人', cue)
                    self.assertNotIn('热闹', cue)
                    self.short()
            self.assertIn('不追问', self.cue(MUM, ('我刚忙完。','发生什么了？'), preview=preview))
            self.assertNotIn('聊了什么', self.cue(SIS, '先别问，让我把话讲完。', preview=preview))

    def test_who_called_and_who_ended_it_are_different_facts(self):
        for line, q, answer in (
                (MUM, WHO, '妈妈打给你'), (DAD, WHO, '你打给爸爸'), (SIS, WHO, '还不知道谁先打的'),
                (LITTLE, '你还记得谁给我打电话吗？', '妹妹'), (DAD, '我打给谁了？', '爸爸'),
                ('今天我给室友打了电话。', START, '你先打的'), ('我刚接到我哥的电话。', START, '哥哥先打的'),
                (SIS, '我刚才和谁通电话？', '姐姐'), (SIS, '你知道是谁打的吗？', '还不知道谁先打的'),
                (MUM, '是我打给她的吗？', '妈妈打给你'), (MUM, END, '还不知道谁先挂的')):
            for preview in (False, True):
                with self.subTest(request=q, line=line, preview=preview):
                    self.assertIn(answer + '”', self.cue(q, line, preview=preview))
                    self.short()
        self.assertIn('“妈妈先挂的”', self.cue(END, MUM, '是她先挂的。'))
        self.assertIn('“你先挂的”', self.cue(END, MUM, '我先挂了。'))
        self.assertIn('“妈妈打给你”', self.cue(WHO, MUM, '我先挂了。', END))
        self.assertIn('“妹妹先打的”', self.cue(START, LITTLE, JOKE, HEARD))
        self.assertNotIn('妈妈打给你', self.cue('是我打给他的吗？', MUM))
        self.assertNotIn('“妹妹”', self.cue('我去接谁？', LITTLE))

    def test_both_parties_can_explain_or_correct_the_direction(self):
        first = (SIS, ('你猜是谁先打的？', '我猜是姐姐先打的。'))
        self.assertIn('我猜', self.cue(first[1][0], SIS))
        self.assertIn('还不知道谁先打的', self.cue(START, *first))
        self.assertIn('还不知道谁先打的', self.cue(START.rstrip('？'), *first))
        actual = first + ('你知道是谁打的吗？', '是我打给她的。')
        self.assertIn('“你打给姐姐”', self.cue(WHO, *actual))
        revised = actual + (WHO, '我说反了，是她打给我。')
        self.assertIn('“姐姐先打的”', self.cue('这次是谁先打的？', *revised))
        self.assertIn('“姐姐打给你”', self.cue(WHO, *revised))
        self.assertNotIn('姐姐先打的', self.cue(START, SIS, '是他打给我的。'))
        self.assertNotIn('你打给姐姐', self.cue(WHO, SIS, '我可能打给她了。'))

    def test_a_missed_call_then_a_return_call(self):
        self.assertIn('没接', self.cue(MISSED, DAD))
        self.assertNotIn('聊了', self.cue(MISSED, DAD))
        why = '你知道我爸为什么没接吗？'
        self.assertIn('只说“这个我也不知道”', self.cue(why, DAD, MISSED))
        back = (DAD, MISSED, why, BACK)
        self.assertIn('“你打给爸爸”', self.cue('那一开始是谁打给谁的？', *back))
        self.assertIn('“爸爸打给你”', self.cue('后来是谁打回来的？', *back))
        self.assertIn('“爸爸打给你”', self.cue(WHO, *back))
        self.assertIn('还不知道', self.cue('我爸说了什么？', *back))
        self.assertIn('还不知道', self.cue('后来电话接通了吗？', *back))
        self.assertIn('“没接”', self.cue('电话接通了吗？', DAD, MISSED))
        self.assertIn('“接通了”', self.cue('电话接通了吗？', MUM, DINNER))
        self.assertNotIn('“没接”', self.cue('电话接通了吗？', DAD, '她没接。'))
        self.assertNotIn('“爸爸打给你”', self.cue(WHO, DAD, MISSED, '他可能会打回来。'))

    def test_direction_is_recorded_only_if_the_verb_specifies_it(self):
        for line, who, answer in (
                ('刚跟我妈打完电话。', '妈妈', '我还不知道谁先打的'),
                ('我刚刚和老师打了个电话。', '老师', '我还不知道谁先打的'),
                ('昨天我陪外公打电话。', '', ''),
                ('早上我打电话给我姐。', '姐姐', '你打给姐姐'),
                ('我弟刚打电话给我。', '弟弟', '弟弟打给你'),
                ('刚才我给奶奶打了一通电话。', '奶奶', '你打给奶奶'),
                ('爸爸回了我一个电话。', '爸爸', '爸爸打给你')):
            with self.subTest(line=line):
                if not who:
                    self.assertNotIn('直接回答听众', self.cue(WHO, line))
                    continue
                self.assertIn('“' + answer + '”', self.cue('谁打给谁来着？', line))
                self.assertIn('“' + who + '”', self.cue('我刚才和谁通电话？', line, WHO))
        self.assertIn('“爸爸打给你”', self.cue('谁打给谁来着？', DAD, MISSED, BACK))
        self.assertIn('“爸爸先打的”', self.cue('这次是谁先打的？', DAD, MISSED, BACK))
        self.assertIn('“你先打的”', self.cue(START, DAD, MISSED, BACK))
        self.assertIn('“你打给爸爸”', self.cue('最早是谁打给谁的？', DAD, MISSED, BACK))
        self.assertIn('“爸爸打给你”', self.cue('最后是谁打给谁的？', DAD, MISSED, BACK))
        self.assertIn('“你先打的”', self.cue('最初是谁打的？', DAD, MISSED, BACK))
        self.assertIn('“我还不知道谁先打的”', self.cue(START, '爸爸回了我一个电话。'))
        for bad in ('我想打电话给妈妈。', '下午可能会给我妈打电话。', '如果我刚和姐姐打完电话。',
                    '你应该给我回个电话。', '明天我打电话给奶奶。', '她说“我给奶奶打了个电话”。'):
            self.assertNotIn('刚说起电话', self.cue(bad))
            self.assertNotIn('谁先打的”', self.cue(START, bad))

    def test_listener_testimony_is_not_audio(self):
        for q in ('你听得到吗？', HEARD, '你刚才也听到她说话了？', '你能听见电话里的声音吗？'):
            for word in (DINNER, JOKE):
                self.assertIn('没听到', self.cue(q, MUM, word))
                self.short()
        self.assertIn('你刚才说的', self.cue('那你怎么知道她问了什么？', MUM, DINNER, HEARD))
        self.assertIn('你刚才说的', self.cue('那你怎么知道是笑话？', LITTLE, JOKE, HEARD))
        self.assertIn('“问你吃饭了没”', self.cue('她刚说了什么？', MUM, DINNER, HEARD))
        self.assertIn('还不知道', self.cue('她说了什么？', (MUM, '她问你吃饭了没吧？')))
        self.assertNotIn('你刚才说的', self.cue('你怎么知道是笑话？', MUM, DINNER))
        self.assertIn('没听到', self.cue('你觉得好笑吗？', LITTLE, JOKE, HEARD))
        self.assertIn('“妹妹”', self.cue('是谁在讲笑话？', LITTLE, JOKE, HEARD, '你觉得好笑吗？', '不是你的笑话，是她讲的。'))
        self.assertIn('可能', self.cue('她是不是想我了？', MUM, DINNER, '是她先挂的。', END))
        self.assertNotIn('想你', self.cue('她是不是想我了？', DAD, MISSED))

    def test_the_actual_quote_button_stays_local_and_does_not_consult_a_novel_for_a_call(self):
        history = shared_history([(MUM, '后来呢？'), (DINNER, '这句话听着好暖。')])
        q = '她的原话是什么？'
        with patch('app.ai_dialogue_examples.load_dialogue_examples', side_effect=AssertionError('unrelated novel')):
            route = trial_route(q, history, False, '')
            self.assertEqual(route.kind, 'local')
            self.assertIn('没听到', route.value)
            self.assertNotIn('小说', route.value)
            self.assertEqual(complete(history + [dict(role='user', content=q)], {}), route.value)
            self.assertEqual(local_quote_reply(q, history), route.value)
        for question in ('小说里她的原话是什么？', '八千代的原话是什么？', '他的原话是什么？'):
            self.assertIn('小说', local_quote_reply(question, history, public_only=True))
        for other in ('这段话发生在小说里。', '我想聊聊八千代。', '这次换个话题。'):
            self.assertNotIn('电话', local_quote_reply(q, history + shared_history([(other, '嗯。')]), public_only=True))
        for flag in ('web_search', 'local_reference'):
            masked = [dict(row) for row in history]
            masked[-1][flag] = True
            self.assertNotIn('电话', local_quote_reply(q, masked, public_only=True))

    def test_unsupported_conclusions_and_new_topics_do_not_carry_old_answers(self):
        for other in ('我假装给妈妈打了个电话。', '昨天的电影里，爸爸给我打了个电话。', '要是我给爸爸打个电话。',
                      '我没给爸爸打电话。', '我给爸爸打了个电话吗？', '我哥给爸爸打了个电话。', '帮我给爸爸打电话。',
                      '你能给我打电话吗？', '我想问一下接到陌生电话该怎么办。', '他说“我给爸爸打了个电话”。'):
            self.assertNotIn('“你打给爸爸”', self.cue(WHO, other))
            self.assertNotIn('刚说起电话', self.cue(other))
        for line in ('这段是台词。', '先聊别的。', '她说“一开始是谁先打的”。', '后来我出去了。', LITTLE):
            self.assertNotIn('“妈妈打给你”', self.cue(WHO, MUM, line))
        for opt in ({'adjacent': False}, {'gaps': (1,)}, {'flag': (0, 'web_search')}, {'flag': (1, 'local_reference')}):
            self.assertNotIn('“妈妈打给你”', self.cue(WHO, MUM, DINNER, **opt))
            self.assertNotIn('问你吃饭了没', self.cue('她说了什么？', MUM, DINNER, **opt))
        self.assertNotIn('“妈妈打给你”', self.cue(WHO, '下面是剧本里的对白。', MUM))
        self.assertNotIn('“妈妈打给你”', self.cue(WHO, ('我刚联系了她。', '是你妈妈给你打电话。')))
        self.assertNotIn('没听到', self.cue('你听见了吗？', '电影里响了一声。'))
