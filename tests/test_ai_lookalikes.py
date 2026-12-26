"""A description is not the identity of a lookalike."""
import json
import unittest

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_lookalikes import lookalike_turn
from app.ai_providers import profile
from app.ai_trial import shared_history


SAW = '修灯的人在下面摆了一排小橘子。'
FACT = '哈哈，是橘色的小路锥啦。'
GUESS = '你想成什么了？'
SIMILAR = '远看真的一模一样。'
CLOSE = '走过去才发现。'
RETURN = '我还特地绕回去看了一眼。'
SHARE = '就是想讲给你听。'
EDIBLE = '我说的橘子能吃吗？'
NAME = '你给它们起个名字吧。'
PRIOR = (SAW, FACT, GUESS, SIMILAR, CLOSE, RETURN, SHARE)
WRONG = '那一定是给你吃的苹果。'


class LookalikeTests(unittest.TestCase):
    def cue(self, question, *prior, gaps=(), adjacent=True, flag=None, answer=WRONG):
        prefs = Preview.current().preferences(profile({}))
        turn = GrowthTurn(question, prefs, previous_adjacent=adjacent)
        history = shared_history([(message, answer) for message in prior])
        if flag:
            history[-1][flag] = True
        history.append(dict(role='user', content=question))
        self.messages = messages_for(history, dict(prefs, _growth=turn, _turn_gaps=gaps))
        return self.messages[-1]['content']

    def fields(self):
        self.assertEqual(len(self.messages), 4)
        note = self.messages[-2]
        self.assertEqual(note['role'], 'user')
        self.assertIn('数据', note['content'])
        return json.loads(note['content'].split('\n', 1)[1])

    def test_keep_both_descriptions_without_conflating_them(self):
        for n, text in enumerate(('揭晓', '最初的形容', '容易看岔', '走近以后', '你也想多看一眼'), 1):
            self.assertIn(text, self.cue(PRIOR[n], *PRIOR[:n]))
            self.assertEqual(self.fields(), {'听众起先的形容': '小橘子', '听众后来认出来的实物': '路锥'})
            self.assertNotIn(WRONG, str(self.messages))
            self.assertNotIn('小橘子', self.messages[0]['content'])
        self.assertIn('你喜欢他讲这些小事', self.cue(SHARE, *PRIOR[:-1]))
        for question in (EDIBLE, '小八，刚才那排小橘子能不能吃？', '那橘子真的可以吃吗？'):
            self.assertIn('其实是路锥，当然不能吃', self.cue(question, '路口那盏灯今天坏了。', *PRIOR))
            self.assertEqual(len(self.messages), 3)
            self.assertNotIn(WRONG, str(self.messages))
        self.assertIn('俏皮的外号', self.cue(NAME, '今天在修路。', *PRIOR, EDIBLE))
        self.assertEqual(self.fields()['听众后来认出来的实物'], '路锥')

    def test_different_descriptions_and_objects(self):
        for first, second, question, actual in (
                ('桌上有一个蛋糕。', '原来是个橡皮擦。', '这个蛋糕可以吃吗？', '橡皮擦'),
                ('树上挂了几颗苹果。', '其实是红色的灯笼。', '那颗苹果是真的吗？', '灯笼'),
                ('我看到了一朵花。', '走近一看，是纸做的折纸。', '那朵花究竟是什么？', '折纸'),
                ('我捡到了一颗小月亮。', '其实是气球。', '我说的月亮是什么？', '气球')):
            expected = '其实是' + actual + '，当然不能吃' if '吃' in question else '那是' + actual
            self.assertIn(expected, self.cue(question, first, second))

    def test_quoted_or_uncertain_identification_and_another_object(self):
        for first in ('我买了一袋橘子。', '你看到一排橘子了吗？', '我没有看到一排橘子。',
                      '要是看到一排橘子。', '“我看到一排小橘子。”', '朋友问我有没有看见一排橘子。'):
            self.assertFalse(lookalike_turn(EDIBLE, [first, FACT])[0], first)
        for answer in ('会不会是路锥？', '是路锥吗？', '可能是小路锥。', '“是路锥。”', '她说是路锥。', '其实就是真橘子。'):
            self.assertFalse(lookalike_turn(EDIBLE, [SAW, answer])[0])
        for question in ('苹果能吃吗？', '这橘子是什么做的？', '我买的橘子能吃吗？', '她问橘子能吃吗？',
                         '给我起个名字吧。', '把“我说的橘子能吃吗”翻成日语。'):
            self.assertFalse(lookalike_turn(question, PRIOR)[0])

    def test_retraction_turn_gap_or_tool_breaks_the_link(self):
        for extra in ('刚刚说反了。', '后来我又买了一袋橘子。', '说点别的。', '我想起来其实是气球。'):
            self.assertNotIn('其实是路锥，当然不能吃', self.cue(EDIBLE, *PRIOR, extra))
        for flags in (dict(gaps=(2,)), dict(gaps=(4,)), dict(adjacent=False), dict(flag='web_search'),
                      dict(flag='local_reference')):
            self.assertNotIn('其实是路锥，当然不能吃', self.cue(EDIBLE, *PRIOR, **flags))
        self.assertNotIn('其实是路锥，当然不能吃', self.cue(EDIBLE, SAW, answer=FACT))

    def test_too_many_questions_then_a_goodbye(self):
        for first in ('你老是问我。', '小八，你怎么一直在问我问题呀？', '你总是追问我。'):
            self.assertIn('问题太多了', self.cue(first, '我在吃饭。'))
            self.assertIn('不想每句都得答题', self.cue('我又不在答题。', first))
        for different in ('我同桌老是问我。', '你老是问我，我还挺喜欢的。', '你能采访我吗？', '我不是在考试。'):
            self.assertNotIn('问题太多了', self.cue(different))
            self.assertNotIn('不想每句都得答题', self.cue(different))
        for parting in ('明天见。', '待会儿见。', '晚点见！', '等会见。'):
            self.assertIn('相同的告别语', self.cue(parting, '你明天会唱歌吗？'))
            self.assertNotIn('唱歌吗', str(self.messages))
        for keep in ('明天见面穿什么好？', '她刚说晚点见。', '晚点见是什么意思？', '先别说明天见。'):
            self.assertNotIn('相同的告别语', self.cue(keep))
