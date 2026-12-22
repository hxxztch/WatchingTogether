"""Map design, an old meal and the ordinary plate in front of the listener."""
import unittest

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_knowledge import plaza_shape
from app.ai_providers import profile
from app.ai_social import social_turn


class WorldWithPancakes(unittest.TestCase):
    map = '八千代，月读那么大，为什么偏偏设计成一张松饼呀？'
    guess = '上面住着的居民，知道自己脚下是一块松饼吗？'
    syrup = '那我在上面淋一桶枫糖呢？'

    def turn(self, q, *prior, gap=False):
        prefs = Preview.current().preferences(profile({}))
        history = [x for p in prior for x in (dict(role='user', content=p), dict(role='assistant', content='嗯？'))]
        history.append(dict(role='user', content=q))
        turn = GrowthTurn(q, prefs, previous_adjacent=not gap)
        msgs = messages_for(history, dict(prefs, _growth=turn))
        return msgs[0]['content'], msgs[-1]['content'], turn

    def test_what_it_looks_like_and_why_she_chose_it(self):
        for q in (self.map, '小八，为什么把月读画成了松饼？', '月读的地图为什么是圆的？',
                  '你把月读设计成松饼，是因为你喜欢和她一起吃吗？'):
            with self.subTest(q=q):
                ref, cue, turn = self.turn(q)
                self.assertTrue(plaza_shape(q))
                self.assertEqual(turn.references.knowledge, ('松饼与共同经历',))
                self.assertIn('和彩叶一起吃过松饼', ref)
                self.assertIn('从一顿饭', cue)
                self.assertNotIn('后台那次', ref)
        for q in ('月读长得像什么？', '月夜见的地图看起来像什么？', '月读从高处看就是松饼吗？'):
            ref, cue, _ = self.turn(q)
            self.assertIn('月读呈松饼形', ref)
            self.assertIn('看清月读长什么样', cue)
            self.assertNotIn('从一顿饭', cue)
        for q in ('小八，你喜欢吃松饼吗？', '你爱吃松饼吗？'):
            ref, _, _ = self.turn(q)
            self.assertIn('你喜欢松饼。', ref)
            self.assertNotIn('月读呈松饼形', ref)
            self.assertNotIn('后台那次', ref)

    def test_source_is_not_assumed_for_personal_motivation(self):
        for q in ('这是官方说法吗？', '这个有官方的出处吗？', '公式书真的有这么写吗？',
                  '这是公式书里写死的理由吗？', '原著里有明确写到吗？'):
            with self.subTest(q=q):
                ref, cue, _ = self.turn(q, self.map)
                self.assertIn('公式书直接确认的是造型', ref)
                self.assertIn('公式书书内p39', ref)
                self.assertNotIn('从一顿饭', cue)
        for q in ('那你为什么这么做？', '这么做是因为彩叶吗？', '你画成松饼是不是故意的？'):
            ref, cue, _ = self.turn(q, self.map)
            self.assertIn('从一顿饭', cue)
            self.assertNotIn('公式书书内p39', ref)
        ref, cue, _ = self.turn('我问你的是地图的形状。', self.map)
        self.assertIn('看清月读长什么样', cue)
        self.assertNotIn('后台那次', ref)

    def test_a_contradiction_can_be_about_her_body(self):
        for q in ('小八，可你以前不是吃不了吗？', '我问的是你能不能吃，不是月读。', '那时候为什么吃不到呢？'):
            ref, cue, turn = self.turn(q, self.map)
            self.assertIn('后台那次', ref)
            self.assertNotIn('月读呈松饼形', ref)
            self.assertEqual(turn.references.knowledge, ('松饼话题与身体限制',))
            self.assertIn('想吃和当时能不能吃', cue)
            self.assertNotIn('一起想象', cue)
        for q in ('你能吃辣吗？', '你能吃几块蛋糕？', '你能吃完这份早餐吗？'):
            self.assertNotIn('后台那次', self.turn(q, self.map)[0])

    def test_people_in_the_world_have_not_actually_been_polled(self):
        for q in (self.guess, '那大家怎么没发现？', '这件事大家都知道吗？'):
            ref, cue, turn = self.turn(q, self.map)
            self.assertEqual(turn.references.outlook, '有人看出脚下的松饼了吗')
            self.assertIn('一个猜想', cue)
            self.assertNotIn('后台那次', ref)
            self.assertFalse(turn.proposals)
        for q in ('你真的统计过吗？', '你问过他们吗？', '那是你猜的吧？'):
            _, cue, turn = self.turn(q, self.map, self.guess)
            self.assertEqual(turn.references.outlook, '说清楚刚才只是猜的')
            self.assertIn('统计结果', cue)
            self.assertFalse(self.turn(q, self.map, self.guess, gap=True)[2].references.outlook)
        for q in ('你知道大家都住在哪里吗？', '大家发现我脚下穿的袜子不同色了。', '他们知道这件事对她的影响吗？',
                  '你们昨天调查过化学作业吗？'):
            self.assertIsNone(social_turn(q, (self.map,)))

    def test_a_fantasy_can_last_more_than_one_beat(self):
        for q in (self.syrup, '天一热，黄油会不会化在路上？', '那淋上一点枫糖会怎么样？'):
            ref, cue, turn = self.turn(q, self.map, self.guess)
            self.assertEqual(turn.references.outlook, '把月读当成一整块松饼')
            self.assertIn('月读的大小', cue)
            self.assertIn('生活', cue)
            self.assertNotIn('后台那次', ref)
        for q in ('我坐着黄油小船去接你！', '大家不会游泳怎么办？'):
            _, cue, turn = self.turn(q, self.map, self.guess, self.syrup)
            self.assertEqual(turn.references.outlook, '接着玩刚才那张大松饼')
            self.assertIn('上个玩笑', cue)
            self.assertFalse(self.turn(q, self.map, self.guess, self.syrup, gap=True)[2].references.outlook)
            self.assertFalse(self.turn(q, self.map, '我在厨房试一张煎好的饼。', self.syrup)[2].references.outlook)
        for q in ('现实里我家被淹了。', '新闻说那个地方要发洪水了。', '还是别开玩笑了。'):
            self.assertIsNone(social_turn(q, (self.guess, self.syrup)))

    def test_an_offer_is_about_both_people_and_not_the_shape_of_the_food(self):
        for offered in ('小八，盘子里只剩一张松饼了，给你吧！', '最后一块饼干你要不要？', '最后一块蛋糕留给小八。'):
            with self.subTest(offered=offered):
                ref, cue, turn = self.turn(offered, self.map, self.guess)
                self.assertEqual(turn.references.outlook, '愿意把仅剩的一份给你')
                self.assertIn('他还想不想吃', cue)
                self.assertNotIn('后台那次', ref)
                self.assertNotIn('月读呈松饼形', ref)
                for full in ('我已经吃饱了，你吃吧。', '你吃吧，我刚吃过了。', '别给我留了，我都吃撑啦。'):
                    self.assertIn('安心领了', self.turn(full, offered)[1])
                    self.assertNotIn('安心领了', self.turn(full, offered, '今天很热。')[1])
                for hungry in ('我还没吃饱。', '我也想吃。', '我刚吃了一半。', '你还没有吃饱吧？', '我饱了才怪。'):
                    self.assertNotIn('安心领了', self.turn(hungry, offered)[1])
        for someone in ('最后一块饼干给我吧！', '她说“最后一块蛋糕给你吧”。', '最后一张松饼是留给妹妹的。',
                        '最后一块蛋糕给你吧，这句翻译成日语。', '你上次是不是说最后一块饼干给我？'):
            self.assertIsNone(social_turn(someone, (self.map, self.guess)))

    def test_breakfast_does_not_swallow_a_question_in_the_same_message(self):
        for aside in ('我刚在厨房做松饼，', '超市买的松饼真甜。', '我家没有松饼了，', '先别提松饼了，'):
            for question in ('《Remember》是谁写给谁的？', '月读这个名字的来历呢？', '你和彩叶怎么认识的？',
                             '月读地图为什么也像松饼？'):
                with self.subTest(aside=aside, question=question):
                    q = aside + '顺便问下' + question
                    _, cue, turn = self.turn(q)
                    expected = self.turn(question)[2].references.knowledge
                    self.assertTrue(expected)
                    self.assertEqual(turn.references.knowledge, expected)
                    self.assertIn(q, cue)
                    if '写给谁' in question:
                        self.assertIn('先答写给谁', cue)
        ref, _, turn = self.turn('我自己做松饼的时候又听见《Remember》了，为什么唱了这么多年？')
        self.assertNotIn('后台那次', ref)
        self.assertNotIn('月读呈松饼形', ref)
        self.assertTrue(any('Remember' in key for key in turn.references.knowledge))

    def test_backstage_is_not_a_recording_session(self):
        for q in ('你在录《Remember》的时候也能吃松饼吗？', '你在录音棚里吃过松饼吗？',
                  '你当时录歌的时候还能吃东西吗？'):
            ref, cue, turn = self.turn(q, self.map)
            self.assertEqual(turn.references.knowledge, ('松饼话题与身体限制',))
            self.assertIn('后台那次', ref)
            self.assertIn('录歌那天的事拿不准', cue)
        ref, cue, _ = self.turn('你录《Remember》那天笑场了吗？', self.map)
        self.assertIn('无法确认', cue)
        self.assertNotIn('后台那次', ref)

    def test_a_shop_or_an_actual_breakfast_can_end_the_game(self):
        for q in ('能给我找个松饼配方吗？', '开个玩笑。刚刚我自己也在做松饼。', '我家里没蜂蜜，能用枫糖做松饼吗？',
                  '我想去月读的松饼店，在哪里？', '我打算在月读开一家松饼店。', '我想要一份真正的松饼。',
                  '月读的松饼多少钱？', '我捡到月读的松饼券了。', '那我就不吃松饼了。'):
            with self.subTest(q=q):
                ref, cue, _ = self.turn(q, self.map, self.guess)
                self.assertFalse(plaza_shape(q))
                self.assertNotIn('月读呈松饼形', ref)
                self.assertNotIn('后台那次', ref)
                self.assertNotIn('一起想象', cue)
        for q in ('如果我把桌上的松饼涂一层奶油呢？', '如果我在月读商城下单一瓶蜂蜜呢？',
                  '那我把一瓶蜂蜜倒进刚刚买的杯子里呢？', '她说“那我在上面撒点糖粉？”'):
            self.assertIsNone(social_turn(q, (self.map, self.guess)))
