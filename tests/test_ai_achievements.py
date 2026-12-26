"""Once the listener says it was a joke, it cannot be their happy news."""
import json
import unittest

from app.ai_achievements import achievement_turn
from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_providers import profile
from app.ai_sharing import ListenerFact
from app.ai_snacks import her_snack_choice
from app.ai_trial import shared_history


JOY = '我今天有一点高兴。'
MAP = '我在图书馆捡到了藏宝图。'
JOKE = '骗你的，哪有什么藏宝图。'
DONE = '其实是我终于背完了那篇很长的课文。'
CELEBRATE = '要是你，会怎么庆祝？'
CHOOSE = '甜甜圈和布丁，你选一个。'
WHY = '你为什么选它？'
ACCEPT = '这次就听你的。'
RECALL = '你还记得我今天为什么高兴吗？'
AGAIN = '那张藏宝图呢？'
GUESS = '我把藏宝图藏进课本的最后一页了。'
MOMENT = (JOY, MAP, JOKE, DONE, CELEBRATE, CHOOSE, WHY, ACCEPT)


def turns(*questions):
    return [(q, GUESS) for q in questions]


class NewsTests(unittest.TestCase):
    def packet(self, question, prior=(), *, preview=True, adjacent=True, gaps=(), tool=None):
        prefs = Preview.current().preferences(profile({})) if preview else {}
        self.growth = GrowthTurn(question, prefs, previous_adjacent=adjacent)
        history = shared_history(prior)
        if tool:
            history[1][tool] = True
        history.append(dict(role='user', content=question))
        self.messages = messages_for(history, dict(prefs, _growth=self.growth, _turn_gaps=gaps))
        return self.messages[-1]['content']

    def test_end_of_one_class_need_not_be_the_end_of_school(self):
        for word in ('放学', '下课'):
            message = '我刚' + word + '了。'
            self.assertIn(word + '了，你想问', self.packet(message))
            self.assertNotIn('你想问', achievement_turn(message, (), can_ask=False))
            self.assertNotIn('你想问', self.packet(message, turns('你先听我说完。')))
        self.assertFalse(achievement_turn('你下课了吗？', ()))
        self.assertFalse(achievement_turn('我朋友放学了。', ()))

    def test_only_the_correction_can_supply_the_reason(self):
        self.assertIn('问他有什么好事', self.packet(JOY))
        self.assertIn('逗了你一下', self.packet(JOKE, turns(JOY, MAP)))
        self.assertIn('真心夸他', self.packet(DONE, turns(JOY, MAP, JOKE)))
        self.assertIn('你自己会怎么办', self.packet(CELEBRATE, turns(DONE)))
        self.assertNotIn('你自己会怎么办', self.packet('我要怎么庆祝？', turns(DONE)))
        for preview in (True, False):
            self.assertIn('今天高兴的原因', self.packet(RECALL, turns(*MOMENT), preview=preview))
            fact = self.messages[-2]
            self.assertEqual(fact['role'], 'user')
            self.assertEqual(json.loads(fact['content'].split('\n', 1)[1]), {'今天高兴的原因': '终于背完了那篇很长的课文'})
            self.assertNotIn('课文', self.messages[-1]['content'])
            self.assertFalse(any(w in str(self.messages) for w in ('图书馆', '藏宝图', '甜甜圈', '最后一页')))
            self.assertFalse(self.growth.ask or self.growth.proposals or self.growth.references.earlier_turns)
            self.assertIn('他开的玩笑', self.packet(AGAIN, turns(*MOMENT, RECALL), preview=preview))
            self.assertNotIn('最后一页', str(self.messages))
            self.assertNotIn('课文', str(self.messages))

    def test_transfer_to_a_problem_and_a_different_joke(self):
        other = ('今天出了件小事，我有点高兴。', '抽屉里的仙人掌开花了。', '骗你的啦，抽屉里哪有仙人掌。',
                 '其实是我把一道纠结了两天的题做出来了。', '你要是我，会怎么庆祝？', '奶茶还是冰淇淋，只能选一样。',
                 '理由呢？', '我想听小八的想法。', '那就听你的。')
        q = '我刚才为什么高兴？'
        self.assertIn('逗了你一下', self.packet(other[2], turns(*other[:2])))
        self.assertIn('刚才高兴的原因', self.packet(q, turns(*other)))
        self.assertIn('把一道纠结了两天的题做出来了', self.messages[-2]['content'])
        self.assertNotIn('仙人掌', str(self.messages))
        self.assertIn('他开的玩笑', self.packet('那盆仙人掌呢？', turns(*other[:4])))
        self.assertNotIn('他开的玩笑', self.packet(AGAIN, turns(*other[:4])))
        self.assertIn('今天高兴的原因', self.packet(RECALL, turns(JOY, '因为我写完了那份报告。')))
        self.assertIn('写完了那份报告', self.messages[-2]['content'])

    def test_no_unsupported_or_interrupted_cause(self):
        for episode in ((JOY, MAP), (JOY, MAP, JOKE), (JOY, MAP, DONE), ('我朋友开心。', DONE), (JOY, '我背完了课文。'),
                        (JOY, '刚才说错了。', DONE), ('我有点高兴。', DONE), MOMENT + ('刚才说错了。',),
                        MOMENT + ('我其实没有高兴。',), MOMENT + ('换个话题。',), MOMENT + ('这件事忘了吧。',),
                        MOMENT + ('不是因为这件事。',), MOMENT + ('我又完成了一件别的事。',)):
            self.assertNotIsInstance(achievement_turn(RECALL, episode), ListenerFact, episode)
        for q in ('她终于背完了课文。', '其实是我终于背完了课文吗？', '其实是我还没有背完课文。',
                  '我把那道题。', '我朋友说“我终于背完了课文”。', '如果我终于背完那篇课文。', '我在听《写完了作业》。'):
            self.assertFalse(achievement_turn(q, (JOY,)), q)
        for line in ('她在图书馆捡到了藏宝图。', '我捡到了一本书。', '如果我捡到了一张藏宝图。', '我没有捡到藏宝图。'):
            self.assertFalse(achievement_turn(JOKE, [line]))
            self.assertFalse(achievement_turn(AGAIN, [JOY, line, JOKE, DONE]))
        for options in ({'adjacent': False}, {'tool': 'web_search'}, {'tool': 'local_reference'},
                        *({'gaps': (i,)} for i in range(1, len(MOMENT) + 1))):
            self.assertNotIn('今天高兴的原因', self.packet(RECALL, turns(*MOMENT), **options), options)
            self.assertNotIn('他开的玩笑', self.packet(AGAIN, turns(*MOMENT, RECALL), **options), options)

    def test_her_preference_comes_only_from_a_clear_visible_pick(self):
        for q in (CHOOSE, '奶茶还是冰淇淋，只能选一样。', '你会选布丁还是蛋糕？', '蛋挞和松饼你选哪个'):
            self.assertIn('从他给的两个里选一个', self.packet(q), q)
        for q in ('我选布丁还是甜甜圈？', '我买了甜甜圈和布丁。', '你喜欢甜甜圈和布丁。', '你选布丁还是布丁？',
                  '朋友说“甜甜圈和布丁，你选一个”。', '《甜甜圈》和《布丁》你挑一部。', '猜我选了甜甜圈还是布丁？'):
            self.assertFalse(her_snack_choice(q, (), ()), q)
        for reply, pick in (('布丁。', '布丁'), ('我选甜甜圈。', '甜甜圈'), ('那我就挑布丁吧。', '布丁')):
            prior = [(CHOOSE, reply)]
            self.assertIn('你刚才选了' + pick, self.packet(WHY, prior))
            self.assertFalse(self.growth.ask or self.growth.proposals)
            prior += [('理由呢？', '口感好啊。')]
            self.assertIn('你刚才选了' + pick, self.packet('我想听小八的想法。', prior))
            self.assertIn('他接受了你刚才的选择', self.packet(ACCEPT, prior))
            prior += [('我想听小八的想法。', '我喜欢那种松软的感觉。')]
            self.assertIn('他接受了你刚才的选择', self.packet(ACCEPT, prior))
        for reply in ('我选布丁？', '布丁还是甜甜圈，你呢？', '我不选布丁。', '我选布丁，改成甜甜圈。', '我想吃蛋挞。',
                      '我猜你选布丁。', '都行。', '我选甜甜圈和布丁。', '我选布丁，但又想换成另一种。',
                      '我选布丁，都可以。', '我选布丁。算了，我还没决定。', '我选布丁，骗你的。'):
            self.assertNotIn('你刚才选了', self.packet(WHY, [(CHOOSE, reply)]), reply)
        for opts in ({'tool': 'local_reference'}, {'tool': 'web_search'}, {'adjacent': False}, {'gaps': (1,)}):
            self.assertNotIn('你刚才选了', self.packet(WHY, [(CHOOSE, '我选甜甜圈。')], **opts))
        self.assertNotIn('接受了你刚才的选择', self.packet(ACCEPT, [(CHOOSE, '我选布丁。'), (WHY, '我换成蛋糕。')]))
        self.assertFalse(her_snack_choice(WHY, (CHOOSE,), ('我选布丁。', '嗯？')))
        self.assertFalse(her_snack_choice('那我就听你的？', (CHOOSE,), ('我选布丁。',)))
