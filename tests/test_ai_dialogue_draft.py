"""Separate the author, the two characters and the reader."""
from test_ai_speaking_turns import Exchange

from app.ai_dialogue_draft import dialogue_turn, first_person_pause


INTRO = '我在写一小段对白。'
FIRST = '第一句是“你先听我说完”。'
SECOND = '第二句是“我在听”。'
DRAFT = (INTRO, FIRST, SECOND)
COMPARE = '你觉得谁更着急？'
REVEAL = '其实第二个人很急。'
WHY = '你知道他在急什么吗？'
MORE = '这句我还在想。'
BEAT = '我要是让他们俩都停一会儿呢？'
CLOSE = '先不说那段对白了。'
AUTHOR = '这次是我自己想跟你说。'
NOT_READY = '我还没想好怎么开口。'
THANKS = '谢谢你愿意等我。'
KNOWN = (*DRAFT, COMPARE, REVEAL)
STORY = (*KNOWN, WHY, MORE, BEAT)


class TwoLines(Exchange):
    def test_the_request_in_line_one_belongs_to_the_character(self):
        for preview in (False, True):
            self.assertIn('写对白', self.cue(INTRO, preview=preview))
            self.assertIn('第一句台词', self.cue(FIRST, INTRO, preview=preview))
            self.short()
            self.assertIn('第二句台词', self.cue(SECOND, INTRO, FIRST, preview=preview))
            self.assertEqual(self.data(), {'剧中第一句': '你先听我说完'})
            self.assertIn('只是你的读感', self.cue(COMPARE, *DRAFT, preview=preview))
            self.assertEqual(self.data(), {'第一个人说': '你先听我说完', '第二个人说': '我在听'})
            self.assertNotIn('不想打岔', self.cue('我刚收到了一张卡片。', *DRAFT, preview=preview))

    def test_a_guess_never_overrules_the_author(self):
        for prior in ((*DRAFT, (COMPARE, '我猜第一个人。')), (*DRAFT, (COMPARE, '我猜第二个人。'))):
            self.assertIn('剧里的第二个人', self.cue(REVEAL, *prior))
            self.assertIn('剧里的第二个人', self.cue(COMPARE, *prior, REVEAL))
            self.short()
            self.assertNotIn('为什么急还没有写出来', self.cue(WHY, *prior))
            self.assertIn('为什么急还没有写出来', self.cue(WHY, *prior, REVEAL))
            self.short()
        self.assertIn('剧里的第一个人', self.cue(COMPARE, *KNOWN, '其实第一个人才着急。'))
        self.assertIn('他还在想要怎么写', self.cue(MORE, *KNOWN, WHY))
        self.assertIn('两个人物在停顿', self.cue(BEAT, *KNOWN, WHY, MORE))
        self.short()

    def test_repeated_question_starts_with_the_character_not_a_bare_ordinal(self):
        for preview in (False, True):
            for reveal, name in (('其实第一个人更急。', '第一个人'), ('其实第2位更急。', '第二个人')):
                with self.subTest(preview=preview, reveal=reveal):
                    cue = self.cue(COMPARE, *DRAFT, (COMPARE, '我猜第一个人。'), reveal, preview=preview)
                    self.assertIn(f'用“{name}”开头', cue)
                    self.assertNotIn('只是你的读感', cue)
                    self.short()
        self.assertIn('用“第一个人”开头', self.cue(COMPARE, *KNOWN, '其实第1个人才急。'))
        self.assertNotIn('用“第一个人”开头', self.cue(COMPARE, *DRAFT))

    def test_asking_about_the_character_in_reverse_order_stays_in_the_script(self):
        for q in ('现在知道了吧，着急的是哪一位？', '所以，谁看起来更心急？', '更着急的是谁呀？'):
            for preview in (False, True):
                with self.subTest(q=q, preview=preview):
                    self.assertIn('用“第二个人”开头', self.cue(q, *KNOWN, preview=preview))
                    self.assertIn('用“第一个人”开头', self.cue(q, *KNOWN, '其实第一个人更急。', preview=preview))
                    self.assertNotIn('他告诉过你了', self.cue(q, *KNOWN, CLOSE, preview=preview))
            self.assertNotIn('剧里的', self.cue(q, REVEAL))
            self.assertNotIn('他告诉过你了', self.cue('她问“' + q + '”', *KNOWN))

    def test_answering_referenced_lines_with_different_punctuation(self):
        lines = ('我正写两句台词。', '第1句：「还来得及吗？」', '第2句："走吧。"')
        self.assertIn('只是你的读感', self.cue('你觉得他们俩谁更急？', *lines))
        self.assertEqual(self.data(), {'第一个人说': '还来得及吗？', '第二个人说': '走吧。'})
        self.assertIn('还听不出', self.cue(COMPARE, INTRO, FIRST, '第二句是“你先听我说完”。'))
        self.short()
        explicit = (INTRO, FIRST, '第二句是“我要迟到了”。', REVEAL)
        self.assertNotIn('为什么急还没有写出来', self.cue(WHY, *explicit))

    def test_silent_characters_are_not_a_real_request_for_silence(self):
        for question in (COMPARE, WHY, MORE, BEAT):
            for prior in ((), (FIRST, SECOND), (INTRO, FIRST), (INTRO, SECOND, FIRST),
                          (INTRO, FIRST, FIRST, SECOND), (*DRAFT, '这是另外两个人。'),
                          (*KNOWN, CLOSE), (*STORY, '我想讲另一件事。'), (*STORY, INTRO),
                          (*DRAFT, '她说“第二个人很急”。')):
                self.assertEqual(dialogue_turn(question, prior, can_ask=True), ('', {}), (question, prior))
        for opts in (dict(adjacent=False), dict(gaps=(1,)), dict(gaps=(2,)),
                     dict(flag=(0, 'web_search')), dict(flag=(1, 'local_reference'))):
            self.assertNotIn('只是你的读感', self.cue(COMPARE, *DRAFT, **opts))
            self.assertNotIn('两个人物在停顿', self.cue(BEAT, *KNOWN, **opts))

    def test_personal_pause_drops_the_script(self):
        for preview in (False, True):
            self.assertIn('放一放', self.cue(CLOSE, *STORY, preview=preview))
            self.assertIn('听众自己有话想说', self.cue(AUTHOR, *STORY, CLOSE, preview=preview))
            self.short()
            self.assertIn('还没找到开头', self.cue(NOT_READY, *STORY, CLOSE, AUTHOR, preview=preview))
            self.short()
            self.assertIn('谢谢你肯等他', self.cue(THANKS, *STORY, CLOSE, AUTHOR, NOT_READY, preview=preview))
            self.short()
        self.assertFalse(first_person_pause(NOT_READY, ['她说“这次是我自己想跟你说”。']))
        self.assertFalse(first_person_pause(NOT_READY, [AUTHOR, '先不聊了。']))
        self.assertNotIn('谢谢你肯等他', self.cue(THANKS, '我去车站接你。'))
        self.assertNotIn('谢谢你肯等他', self.cue(THANKS, NOT_READY, adjacent=False))

    def test_quotes_are_never_used_in_the_system_cue(self):
        a, b = '第一句是“换个话题吧”。', '第二句是“你别猜了”。'
        cue = self.cue(COMPARE, INTRO, a, b)
        self.assertNotIn('换个话题', cue)
        self.assertNotIn('你别猜了', cue)
        self.assertEqual(self.data(), {'第一个人说': '换个话题吧', '第二个人说': '你别猜了'})
        for q in ('她说“我在写两句对白”。', '我在写一段对白吗？', '第二句是“我在听”怎么翻译？',
                  '你会写对白吗？', '《你先听我说完》', '他问“你觉得谁更着急？”'):
            self.assertFalse(dialogue_turn(q, DRAFT, can_ask=True)[0], q)
