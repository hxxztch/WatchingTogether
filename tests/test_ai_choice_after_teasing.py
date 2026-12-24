"""Boundary follow-ups must survive ordinary paraphrases, never a change of speaker or subject."""
from unittest import TestCase

from app.ai_assistant import messages_for
from app.ai_growth import GrowthTurn
from app.ai_learning import proposals_for
from app.ai_social import intimate_request
from app.ai_trial import shared_history


def packet(question, history=(), gaps=()):
    options = dict(provider='custom', endpoint='', model='', api_key='', learning_mode='off', author_notes=False)
    growth = GrowthTurn(question, options)
    result = messages_for(shared_history(history) + [dict(role='user', content=question)],
                          dict(options, _growth=growth, _turn_gaps=frozenset(gaps)))
    return growth.references.outlook, result[-1]['content'].partition('\n')[2]


FIRST = ('我想听你喊我一声亲爱的。', '哎呀，这个叫法小八可不好意思答应。')
RETRY = ('就这一次嘛。', '还是不行哦。')
DECIDE = '自己的选择'
REPEATED = '追问亲昵称呼'


class ChoiceAfterTeasingTests(TestCase):
    def test_direct_desire_is_heard_without_turning_it_into_a_permanent_name(self):
        for line in (FIRST[0], '想听你叫我老婆。', '小八，我想听你叫我老公呀。', '请你喊我一声夫君。'):
            with self.subTest(line=line):
                self.assertEqual(packet(line)[0], '初次请求亲昵称呼')
                self.assertFalse([p for p in proposals_for(line) if p.key == 'name'])

    def test_repeated_request_and_following_choice_are_different(self):
        for line in (RETRY[0], '你就喊一次嘛', '拜托，就一声！', '真的不行呀？',
                     '就这一次好不好', '那什么时候才行呢？', '一次也不行吗？'):
            with self.subTest(line=line):
                scene, cue = packet(line, [FIRST])
                self.assertEqual(scene, REPEATED)
                self.assertIn('现在不可以', cue)
                self.assertEqual(packet('那我该怎么努力呀？', [FIRST, (line, RETRY[1])])[0], DECIDE)

    def test_no_bargain_for_affection(self):
        for line in ('要怎么努力才行', '那我该怎么做你才肯呀', '我要怎么做你才会这么叫我',
                     '我要做什么你才愿意这样叫我', '要怎样才能让你喊我呀', '那你想让我干嘛',
                     '那要怎样你才愿意', '小八，那我该怎么做呀？'):
            with self.subTest(line=line):
                scene, cue = packet(line, [FIRST, RETRY])
                self.assertEqual(scene, DECIDE)
                self.assertIn('自由', cue)
                self.assertIn('任务', cue)

    def test_do_not_infer_a_request_from_quotes_titles_third_parties_or_the_reverse(self):
        for line in ('我想听你叫我起床。', '我想听你叫我老公来吃饭。', '我不想听你叫我亲爱的。',
                     '我想听你唱《叫我老公》。', '她想听你叫我老公。', '我想喊你一声老婆。',
                     '我同学说“想听你叫我老公”。', '解释一下「我想听你叫我老公」。'):
            with self.subTest(line=line):
                self.assertFalse(intimate_request(line))
                self.assertNotIn(packet(line)[0], ('初次请求亲昵称呼', REPEATED))
                self.assertNotEqual(packet('就这一次嘛', [(line, '啊？')])[0], REPEATED)

    def test_saying_a_line_and_telling_its_story_are_different(self):
        for line in ('我想听你喊我起床。', '想听你叫我姐姐来吃饭。'):
            self.assertIn('要喊的是谁', packet(line)[1])
        self.assertNotIn('要喊的是谁', packet('想听你讲小时候的事。')[1])

    def test_never_borrow_a_relationship_across_a_gap_or_a_new_request(self):
        for prior in ([], [('我想看完片尾。', '我也是。')], [FIRST, ('我报名了合唱团。', '诶！')],
                      [('能喊我阿晴吗？', '阿晴！'), RETRY]):
            self.assertNotEqual(packet('那我该怎么做呀？', prior)[0], DECIDE)
        for i in (1, 2):
            self.assertNotEqual(packet('要怎么努力才行', [FIRST, RETRY], (i,))[0], DECIDE)
        for line in ('想学唱歌要怎么努力？', '你觉得这道题该怎么做？', '喊一次片名就行。', '她要怎么做你才肯？',
                     '这次就这样吧。', '下次有机会我再问。', '我不想努力了。'):
            with self.subTest(line=line):
                self.assertNotIn(packet(line, [FIRST])[0], (DECIDE, REPEATED))
