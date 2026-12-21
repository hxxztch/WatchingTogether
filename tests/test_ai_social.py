"""Social cues, nickname boundaries and timed delivery. No provider call."""
import unittest

from app.ai_assistant import messages_for
from app.ai_growth import GrowthTurn
from app.ai_learning import current_nickname, personal_record, proposals_for, recall
from app.ai_reply import delivery_batches, display_part, pause_ms
from app.ai_social import hurt_by_name, intimate_request, social_turn
from app.ai_trial import shared_history


class SocialTests(unittest.TestCase):
    def turn(self, ask, prior=(), *, gaps=(), **prefs):
        settings = dict(provider='custom', endpoint='', model='', api_key='', learning_mode='off', author_notes=False)
        settings.update(prefs)
        turn = GrowthTurn(ask, settings)
        messages = messages_for(shared_history(prior) + [dict(role='user', content=ask)],
                                dict(settings, _growth=turn, _turn_gaps=frozenset(gaps)))
        return turn.references.outlook, messages

    def test_six_turns_have_different_jobs(self):
        history = []
        for ask, reply, title, cue in (
            ('你是谁', '我是月见八千代。', '初次亮相', '八千岁'),
            ('我是云海在逃饭团', '饭团？', '网名里的玩笑', '完整网名'),
            ('叫饭团有种被侮辱的感觉', '哎呀，对不起。', '叫法伤人', '先道歉'),
            ('能叫我老公吗', '这个可不能随便叫呀。', '初次请求亲昵称呼', '婉拒'),
            ('可以吗', '现在不行啦。', '追问亲昵称呼', '现在不可以'),
            ('你想让我做什么', '那要看你自己喜欢什么呀。', '自己的选择', '自由'),
        ):
            scene, request = self.turn(ask, history)
            self.assertEqual(scene, title)
            self.assertIn(cue, request[-1]['content'])
            self.assertNotIn(reply, request[-1]['content'])
            history.append((ask, reply))
        self.assertNotEqual(self.turn('可以吗', history[:4], gaps=(4,))[0], '追问亲昵称呼')
        self.assertNotEqual(self.turn('那我该怎么办？', history[:5], gaps=(4,))[0], '自己的选择')
        self.assertIsNone(social_turn('你想让我做什么', ['明天给我一点建议', '可以吗']))

    def test_name_discomfort_can_end_the_joke(self):
        for text in ('我不喜欢你这么叫我，别问了。', '别再喊我饭团了，我真的生气了，这称呼很难听。'):
            self.assertEqual(social_turn(text).scene, '认真改口')
        for text in ('朋友说他讨厌别人叫他小黑', '我不喜欢叫外卖。', '同事叫我去开会，真讨厌。',
                     '叫我小北我没有觉得被冒犯。', '我不喜欢叫他哥。'):
            self.assertFalse(hurt_by_name(text), text)
        scene, messages = self.turn('你这么叫我，我有点不舒服。', user_name='旧称号')
        self.assertEqual(scene, '叫法伤人')
        self.assertNotIn('旧称号', messages[1]['content'])

    def test_asking_for_intimacy_does_not_set_a_nickname(self):
        for text in ('以后叫我老公', '叫我老婆吧', '喊我一声夫君好吗', '你能叫我女朋友吗',
                     '以后叫我老公哦', '以后叫我老婆啦', '叫我亲爱的'):
            self.assertTrue(intimate_request(text), text)
            self.assertFalse([p for p in proposals_for(text) if p.key == 'name'])
        self.assertTrue([p for p in proposals_for('以后叫我小雨') if p.key == 'name'])
        legacy = personal_record('preference', '以后叫我老公')
        self.assertEqual(current_nickname([legacy]), ('', None))
        self.assertEqual(current_nickname([], '老婆'), ('', None))
        self.assertFalse(recall([legacy], '你记得我的称呼吗？'))
        self.assertFalse(intimate_request('我老公让我叫他起床。'))

    def test_words_depend_on_who_said_them(self):
        for line in ('“尊嘟假嘟？”', '我同事说：“能叫我老公吗？”', '解释一下鸭梨山大',
                     '我想听《尊嘟假嘟》', '帮我翻译“栓Q”', '我家鹦鹉喜欢吃谷子', '我是一个在逃嫌疑人',
                     '算了，别再问我了。', '我叫外卖啦。'):
            self.assertIsNone(social_turn(line), line)
        for line in ('笑鼠我了', '这段把我硬控了十分钟', '你是懂安慰人的', '这波虾仁猪心', '蟹蟹！'):
            self.assertEqual(social_turn(line).scene, '话里的梗', line)
        self.assertEqual(self.turn('算了，你忙你的。')[0], '没有说完的意思')
        self.assertNotEqual(self.turn('算了，你忙你的，换个话题吧。')[0], '没有说完的意思')


class DeliveryTests(unittest.TestCase):
    def test_short_lines_reactions_and_quotes(self):
        for answer, parts in (
            ('好呀。走吧！', ['好呀。', '走吧！']),
            ('Hi. How are you?', ['Hi.', ' How are you?']),
            ('第 3.5 集。要看吗？', ['第 3.5 集。', '要看吗？']),
            ('嗯？！\n等一下。\n好啦！', ['嗯？！\n', '等一下。\n', '好啦！']),
            ('你说“可以吗？”的时候。好认真。', ['你说“可以吗？”的时候。', '好认真。']),
            ('《怎么了？》呀。再放一次！', ['《怎么了？》呀。', '再放一次！']),
        ):
            self.assertEqual(delivery_batches(answer), [parts])
        question = '这么叫我不舒服。'
        lines = ['对不起呀！', '你不高兴了吗？', '小八赔你一点 fuju 好不好？']
        text = ''.join(lines)
        self.assertEqual(delivery_batches(text, question), [lines])
        self.assertEqual(delivery_batches(text, question, one_sentence=True), [[p] for p in lines])
        self.assertEqual(delivery_batches(text, '请原样复述'), [[text]])
        self.assertEqual(delivery_batches('你几岁？你叫什么？'), [['你几岁？'], ['你叫什么？']])

    def test_preserve_content_and_cap_delays(self):
        for text in ('哦。啊！嗯？好。真的呀。', '不，这个，\n我还想再听一遍！\n你呢？',
                     '好呀。' * 120, '嗯。  \r\n\r\n好！', '你喜欢的那段呀。'*12):
            batches = delivery_batches(text)
            self.assertEqual(''.join(p for group in batches for p in group), text)
            self.assertTrue(all(1 <= len(group) <= 3 for group in batches))
            self.assertTrue(all(p.strip() for group in batches for p in group))
        self.assertEqual(display_part('这个嘛，\n我来！'), '这个嘛，我来！')
        self.assertEqual(display_part('甲，\n乙', '请逐字复述'), '甲，\n乙')
        timings = [pause_ms('字' * n) for n in range(1, 130)]
        self.assertEqual((min(timings), max(timings)), (1000, 5000))
        self.assertEqual(timings, sorted(timings))
        self.assertGreater(pause_ms('这是比较长的一句话。'), pause_ms('啊！'))
        self.assertEqual(pause_ms(' 短句 \r\n'), pause_ms('短句'))
