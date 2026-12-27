"""Separate plans, actual words, a friend's reply and a hypothetical farewell."""
from test_ai_speaking_turns import Exchange

from app.ai_goodbye import goodbye_turn


MOMENT = '你有没有过这种时候？'
WORDS = '明明有一大堆话。'
STUCK = '等见了面，一句也说不出来。'
START = '我先讲，你别急着替我接。'
VISIT = '我昨天去给朋友送行。'
INTENT = '本来想说路上小心。'
BEAT = '结果呢。'
ACTUAL = '就说了句“到了给我发消息”。'
REPLY = '她说“好”。'
FEW = '我是不是说得有点少啊？'
OWN = '你要是去送朋友，你会说什么？'
AGAIN = '我想听你自己会说的那一句。'
PLANNED = '我本来想说什么？'
RECALL = '我最后说了什么？'
STORY = (VISIT, INTENT, BEAT, ACTUAL, REPLY)


class GoodbyeTests(Exchange):
    def test_ask_about_the_goodbye_without_assuming_their_last_words(self):
        for line in (VISIT, '我昨天到机场送我姐。', '我去火车站送我妹妹。', '今天去送同学上了车。',
                     '我今天送我哥去坐火车。', '我刚去送朋友回来。', '我昨晚送室友去了车站。'):
            with self.subTest(line=line):
                cue = self.cue(line)
                self.assertIn('刚说去送行', cue)
                self.assertIn('临别', cue)
                self.assertIn('只问一句', cue)
                self.assertNotIn('后来呢', cue)
                self.short()
                self.assertNotIn('只问', goodbye_turn(line, [], can_ask=False)[0])
                self.assertIn('送行前想好', self.cue(INTENT, line))
                self.assertIn('问的是本来想说的', self.cue(PLANNED, line, INTENT))
                self.assertEqual(self.data(), {'本来想说的': '路上小心'})
        self.assertIn('怎么道别', self.cue(VISIT))
        self.assertIn('说上话', self.cue('我刚送朋友上车。'))
        for line in ('我要去送同学上车。', '我想送一个朋友去机场。', '昨天去机场接朋友。', '我去车站送快递。',
                     '我送我姐一张车票。', '我明天去给弟弟送行。', '她今天去送我同学上车。',
                     '我送朋友去了车站吗？', '我去车站送我姐，还是去机场接她？', '我送朋友去上班。'):
            self.assertEqual(goodbye_turn(line, [], can_ask=True), ('', {}), line)
            self.assertNotIn('问的是本来想说的', self.cue(PLANNED, line, INTENT))

    def test_hold_back_until_a_reaction_is_invited(self):
        visit = '我今天去送姐姐上车。'
        wanted = '我原来想说“别太累了”。'
        real = '最后我只说了句“别忘了吃饭”。'
        told = (START, visit, wanted, real, '她只说了句“嗯”。')
        for preview in (True, False):
            cue = self.cue(visit, (START, '好，我在听。'), preview=preview)
            self.assertIn('不想打岔', cue)
            self.assertIn('送的那个人', cue)
            self.assertNotIn('只问', cue)
            self.short()
            self.assertNotIn('轮到你了', self.cue(real, *told[:3], preview=preview))
            self.short()
            self.assertIn('轮到你了', self.cue('我讲完了，换你了。', *told, preview=preview))
            self.assertEqual(self.data(), {'听众告别时说的': '别忘了吃饭'})
            self.assertNotIn('别太累了', str(self.packet))
            self.assertNotIn('别忘了吃饭', self.packet[-1]['content'])
        self.assertIn('关心', self.cue(real, visit, wanted))
        self.assertNotIn('关心', self.cue('最后只说了句“你走吧”。', visit, wanted))
        for ending in ('我只说了句“你别联系我了”。', '她说“别忘了吃饭”。', '我说“我没给他送行”。',
                       '她说“好”。', '我说“你先听我说完”。', '我说“别忘了吃饭”。她笑了。'):
            self.cue('我讲完了，换你了。', *told[:3], ending)
            self.assertNotIn('听众告别时说的', str(self.packet), ending)
        for opts in (dict(gaps=(2,)), dict(adjacent=False), dict(flag=(1, 'web_search'))):
            self.cue('我讲完了，换你了。', *told, **opts)
            self.assertNotIn('听众告别时说的', str(self.packet))

    def test_the_empty_station_is_the_listeners_observation(self):
        for line in ('送走我姐以后，站台一下就空了。', '我送走了朋友，车站忽然安静下来了。',
                     '刚送走同桌，候车室突然就空了。'):
            self.assertIn('人走之后', self.cue(line))
            self.short()
        for line in ('你送走朋友以后，站台一下就空了。', '送走我姐以后，站台一下就空了吗？',
                     '她说“送走我姐以后，站台一下就空了”。', '我送走同桌，车站一下就空了。帮我改改这句话。',
                     '我送走姐姐，车站还是人山人海。', '送走我姐以后，我心里一下就空了。'):
            self.assertFalse(goodbye_turn(line, [], can_ask=True)[0], line)

    def test_an_abbreviated_family_role_is_still_the_person_being_seen_off(self):
        for name in ('哥', '姐', '弟', '妹'):
            visit = f'我去车站送我{name}。'
            cue = self.cue(ACTUAL, visit, INTENT)
            self.assertIn('他对' + name * 2 + '的关心', cue)
            self.assertIn('叮嘱了' + name * 2, self.cue('我讲完了，换你了。', START, visit, INTENT, ACTUAL))
        self.assertIn('人走之后', self.cue('送走朋友以后站台一下就空了'))

    def test_start_from_the_sendoff_even_without_a_preamble(self):
        for preview in (False, True):
            self.assertIn('刚说去送行', self.cue(VISIT, preview=preview))
            self.assertIn('送行前想好', self.cue(INTENT, VISIT, preview=preview))
            self.assertIn('送别时实际说的', self.cue(ACTUAL, VISIT, INTENT, preview=preview))
            self.assertIn('送别的人回了话', self.cue(REPLY, VISIT, INTENT, ACTUAL, preview=preview))
            self.assertNotIn('刚说去送行', self.cue('你昨天去给朋友送行了吗？', preview=preview))
            self.assertNotIn('送行前想好', self.cue(INTENT, '我在写两句对白。', preview=preview))
            self.assertNotIn('送别时实际说的', self.cue(ACTUAL, INTENT, preview=preview))
            self.assertNotIn('送别的人回了话', self.cue(REPLY, ACTUAL, preview=preview))
        for question, earlier in ((VISIT, []), (INTENT, [VISIT])):
            self.assertNotIn('只问', goodbye_turn(question, earlier, can_ask=False)[0])
            self.assertIn('只问一句', goodbye_turn(question, earlier, can_ask=True)[0])
        self.assertIn('只用“我在听”', self.cue(INTENT, (VISIT, '后来呢？')))
        self.assertIn('他对别人说的', self.cue(ACTUAL, VISIT, INTENT))
        self.assertFalse(goodbye_turn(ACTUAL, [VISIT, INTENT, '你最近好吗？'], can_ask=True)[0])

    def test_the_event_is_still_unknown(self):
        for preview in (False, True):
            self.assertIn('还没说是哪种', self.cue(MOMENT, preview=preview))
            self.short()
            self.assertIn('留了一半', self.cue(WORDS, MOMENT, preview=preview))
            self.assertIn('开口有时候很难', self.cue(STUCK, MOMENT, WORDS, preview=preview))
            self.short()
        self.assertNotIn('只问', goodbye_turn(MOMENT, [], can_ask=False)[0])
        self.assertNotIn('只问是哪种', self.cue(MOMENT, '本来要跟同桌道歉，结果说不出口。'))
        self.assertNotIn('留了一半', self.cue(WORDS, '我刚听了一首歌。'))
        self.assertNotIn('开口有时候很难', self.cue(STUCK, MOMENT, WORDS, adjacent=False))

    def test_do_not_say_goodbye_to_a_person_in_the_story(self):
        for i, expected in enumerate(('不想打岔', '只回一个语气词', '还没讲完', '有人说的一句话', '有人说的一句话')):
            with self.subTest(i=i):
                self.assertIn(expected, self.cue(STORY[i], START, *STORY[:i]))
                self.short()
        self.assertNotIn('只回一个语气词', self.cue('结果呢。', START, VISIT, (INTENT, '嗯。')))

    def test_one_sentence_can_say_a_lot(self):
        for preview in (False, True):
            for q in (FEW, '你觉得我刚才说得太少了吗？', '我当时是不是说得有点少了？'):
                with self.subTest(preview=preview, q=q):
                    self.assertIn('担心说少了', self.cue(q, START, *STORY, preview=preview))
                    self.assertEqual(self.data(), {'听众告别时说的': '到了给我发消息'})
        for line in ('路上小心', '到家了跟我说一声', '到了记得给我发条消息', '一路平安', '下车报个平安'):
            self.assertIn('关心那位朋友', self.cue(FEW, '昨天我去车站送同学。', '只说了句「' + line + '」。'), line)
            self.assertEqual(self.data(), {'听众告别时说的': line})

    def test_remembering_a_mental_draft_and_what_came_out(self):
        planned = '肚子里打好草稿的那句，你记得吗？'
        said = '哪一句是真的说出口了呀？'
        prior = ('我今天去送姐姐上车。', '原本想说“别忘了带书”。', '我最后只说了句“记得浇花”。')
        for preview in (False, True):
            self.assertIn('问的是本来想说的', self.cue(planned, *prior, preview=preview))
            self.assertEqual(self.data(), {'本来想说的': '别忘了带书'})
            self.assertIn('问的是实际说出口的', self.cue(said, *prior, planned, preview=preview))
            self.assertEqual(self.data(), {'实际说出口的': '记得浇花'})
            self.assertNotIn('问的是实际说出口的', self.cue(said, *prior[:-1], preview=preview))
            for q in (planned, said):
                self.assertNotIn('他问的是', self.cue(q, *prior[1:], preview=preview))
                self.assertNotIn('他问的是', self.cue(q, *prior, '我先去做饭。', preview=preview))
                self.assertNotIn('他问的是', self.cue('她问“' + q + '”', *prior, preview=preview))

    def test_different_quotes_are_kept_in_data_fields(self):
        for preview in (False, True):
            self.assertIn('问的是本来想说的', self.cue(PLANNED, *STORY, FEW, preview=preview))
            self.assertEqual(self.data(), {'本来想说的': '路上小心'})
            self.assertIn('问的是实际说出口的', self.cue(RECALL, *STORY, PLANNED, preview=preview))
            self.assertEqual(self.data(), {'实际说出口的': '到了给我发消息'})
        before = ('我送室友上车了。', '原本准备说“我们下次见”。', '最后我说了句「先别讲了」。')
        self.assertIn('本来想说的', self.cue('我原本准备说哪句话？', *before))
        self.assertEqual(self.data(), {'本来想说的': '我们下次见'})
        self.assertIn('实际说出口的', self.cue('那后来我说了什么？', *before))
        self.assertEqual(self.data(), {'实际说出口的': '先别讲了'})

    def test_unknown_words_are_not_borrowed_from_other_people_or_plans(self):
        for q, prior in ((PLANNED, [VISIT, ACTUAL]), (RECALL, [VISIT, INTENT, REPLY]),
                         (RECALL, [VISIT, INTENT, '她说“路上小心”。']),
                         ('我本来说了什么？', STORY), ('我最后想说什么？', STORY),
                         (PLANNED, [VISIT, '我本来说路上小心。']), (RECALL, [VISIT, '就说了句“别走”？']),
                         (RECALL, [VISIT, INTENT, ACTUAL, '我还说了别的。']),
                         (RECALL, [VISIT, ACTUAL, '我后来去给同学送行了。']),
                         (RECALL, [VISIT, ACTUAL, '说了句“换个话题”。']),
                         (FEW, STORY[1:]), (FEW, [VISIT, '我只说了句“路上不小心摔了”。']),
                         (FEW, [VISIT, '就说了句“你别再联系我”。']), (FEW, [VISIT, INTENT, REPLY]),
                         (FEW, [VISIT, ACTUAL, '那是剧本里的情节。'])):
            self.assertEqual(goodbye_turn(q, prior, can_ask=True), ('', {}), (q, prior))
        for opts in (dict(adjacent=False), dict(gaps=(2,)), dict(flag=(3, 'local_reference')),
                     dict(flag=(0, 'web_search'))):
            self.assertNotIn('实际说出口的', self.cue(RECALL, *STORY, **opts))
            self.assertNotIn('担心说少了', self.cue(FEW, *STORY, **opts))

    def test_her_own_farewell_is_hypothetical(self):
        for preview in (False, True):
            self.assertIn('是设想', self.cue(OWN, *STORY, FEW, preview=preview))
            self.short()
            self.assertIn('一起唱歌', self.cue(AGAIN, *STORY, FEW, OWN, preview=preview))
            self.short()
        for q in ('她说“你要是去送朋友，你会说什么？”', '你去送朋友说过什么？',
                  '要是我去送朋友，我应该说什么？', '你要是去送朋友，你会说什么？帮我翻译。', AGAIN):
            self.assertFalse(goodbye_turn(q, STORY, can_ask=True)[0], q)
        self.assertNotIn('一起唱歌', self.cue(AGAIN, OWN, adjacent=False))
