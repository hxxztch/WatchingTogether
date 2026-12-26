"""Public chat packets. Exercise adjacency, evidence and crossed boundaries."""
import json
import unittest

from app.ai_appearance import appearance_turn
from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_feelings import feeling_turn, shared_laughter
from app.ai_growth import GrowthTurn
from app.ai_ideas import IDEAS, idea_detail, idea_step, starts_idea
from app.ai_providers import profile
from app.ai_sharing import sharing_turn
from app.ai_smalltalk import ADDING, ANSWERING, DAILY_PERSONA, DAILY_RULES, SHARING, daily_reaction
from app.ai_snacks import shared_food
from app.ai_trial import shared_history


START = '今天你先说。'
MOVIE = '我想给路过的配角自己留一个镜头。'
WHY = '你为什么想试这个啊？'
QUIZ = '我又不在答题。'
MANY = '你老是问我。'
SECOND = '另一个是用来装西瓜的。'
BOWLS = '她说看我拿了两个碗，以为还有个人。'
SPLIT = '我把汤分给同桌了。'
KEPT = '西瓜一块也没分。'
GUESS = '你猜我最想留的是哪个？'
SING = '你会再唱一首吗？'
WAIT = '我可能就坐着等灯亮。'
RECALL = '我刚才说要再唱一首吗？'
GLASSES = '我换了一副圆框眼镜。'
SUITS = '你觉得适合我吗？'
MISTAKE = '特别适合你，这张脸绝了！'


class PacketTests(unittest.TestCase):
    def packet(self, question, *turns, adjacent=True, gaps=(), flag=None, preview=True, **prefs):
        base = Preview.current().preferences(profile({})) if preview else profile({})
        settings = dict(base, **prefs)
        turn = GrowthTurn(question, settings, previous_adjacent=adjacent)
        history = shared_history([(msg, '你接着说。') if isinstance(msg, str) else msg for msg in turns])
        if flag:
            history[flag[0] * 2 + 1][flag[1]] = True
        history.append(dict(role='user', content=question))
        self.messages = messages_for(history, dict(settings, _growth=turn, _turn_gaps=gaps))
        return self.messages[-1]['content']

    def data(self):
        self.assertEqual(len(self.messages), 4)
        note = self.messages[-2]
        self.assertEqual(note['role'], 'user')
        self.assertIn('数据', note['content'])
        return json.loads(note['content'].split('\n', 1)[1])

    def test_casual_reaction_keeps_identity_and_separate_profile(self):
        first = '我今天看见一只猫坐在门口。'
        for preview in (False, True):
            self.assertIn('发生在他那边的事', self.packet(first, preview=preview))
            self.assertIn(DAILY_PERSONA, self.messages[0]['content'])
            self.assertIn(DAILY_RULES, self.messages[0]['content'])
            self.assertIn('与彩叶的经历分开', self.messages[0]['content'])
        self.packet(first, preview=False, user_name='灯芯', persona='聊天时喜欢听到具体细节。')
        self.assertIn('灯芯', self.messages[1]['content'])
        self.assertIn('喜欢听到具体细节', self.messages[1]['content'])
        self.assertNotIn('灯芯', self.messages[0]['content'])
        self.assertIn('你这才知道实际情况', self.packet('原来是屋顶上的水管。', ('有动静。', '是只猫吗？')))
        self.assertEqual(self.messages[-2]['content'], '是只猫吗？')
        self.assertIn('他刚补充的消息', self.packet('只不过有点歪。', ('我画了棵树。', '画完啦。')))

    def test_a_short_answer_identifies_a_person_or_object_without_adding_a_history(self):
        cue = '说出他提到的人或东西'
        for q in ('我的围巾。', '我的小狗。', '我的手机。', '和我同事。', '跟我的朋友。', '只夹了一张车票。'):
            self.assertIn(cue, daily_reaction(q, ANSWERING))
            self.assertNotIn(cue, daily_reaction(q, SHARING))
        for q in ('我的天。', '我的错。', '我的朋友还没来。', '我的意思是明天。', '不是我的东西。'):
            self.assertNotIn(cue, daily_reaction(q, ANSWERING))
        for q in ('只不过有点歪。', '放在那儿也挺好看的。', '我觉得折得挺可爱的。', '歪得有点好笑。'):
            self.assertIn('这点也挺好', daily_reaction(q, ADDING))
            self.assertNotIn('这点也挺好', daily_reaction(q, SHARING))
        for q in ('有人说歪了。', '我觉得不好看。', '有点好笑。', '我有点不舒服。'):
            self.assertNotIn('这点也挺好', daily_reaction(q, ADDING))

    def test_reaction_must_not_hide_a_different_request(self):
        self.assertTrue(daily_reaction('窗外在下雪。', SHARING))
        self.assertFalse(daily_reaction('窗外在下雪。', '另有要求'))
        for q in ('你今天过得怎么样', '刚才说错了。', '今天不聊了。', '现在帮我翻译。', '我刚自己写了首歌。',
                  '今天我们约好了吗？', '我刚才忘了什么', '答应过我了吧。', '我喜欢《今天》。',
                  '路上有人哭了。', '有点担心。', '今天有人受伤了。', '我刚才把事情搞砸了。',
                  '我昨天借钱了。', '我刚才跟他说“喜欢”。', '今天\n下雨了。', '今天下雨了。还有件事。',
                  '没想到还是没能进复赛。', '今天不想上学。', '我有点撑不下去了。', '我今天失望透了。',
                  '我好像感冒了。', '我刚才被人跟踪了。', '我刚才丢了钱包。', '我昨天跟室友吵架了。'):
            for kind in (SHARING, ADDING, ANSWERING):
                self.assertFalse(daily_reaction(q, kind), q)
        for q in ('你现在喜欢彩叶吗？', '今天下雨了，你会做什么？', '你答应明天跟我去了吗？',
                  '这电影是我和同桌约了明天去看的。', '我今天很难过。', '我不想再聊了。'):
            self.packet(q)
            self.assertNotIn(DAILY_PERSONA, self.messages[0]['content'], q)

    def test_proposed_idea_is_the_one_in_the_visible_reply(self):
        examples = {'电影': MOVIE, '配乐': '我想敲一下这两个杯子。', '比赛': '我想和你一笔画月亮。',
                    '吃': '我想试一下画一张点心地图。', '制作': '我想折一顶指尖小帽子。'}
        self.assertEqual(set(examples), set(IDEAS))
        for key, example in examples.items():
            idea = IDEAS[key]
            prior = [(START, example), ('先别问我。', '我来讲。'), ('我想听你多说两句。', '听我说。')]
            self.assertIn(idea.why, self.packet(WHY, *prior))
            self.assertIn(idea.detail, self.packet('说具体一点？', *prior))
            self.assertIn(idea.retry, self.packet('要是失败了呢？', *prior))
            self.assertIn(idea.detail, self.packet('嗯哼。', prior[0]))
            self.assertNotIn(idea.detail, self.packet('嗯哼。', *prior))
            self.assertIn('他只听就好', self.packet('先别问我。', prior[0]))

    def test_interruption_and_ambiguous_proposals(self):
        cue = IDEAS['电影'].why
        for reply in ('我想试试。', '我想给电影配角一个镜头，再画一张点心地图。', '配角的镜头挺有意思。',
                      '我不想给电影配角加镜头。', '你要不要试试给电影配角加镜头？'):
            self.assertNotIn(cue, self.packet(WHY, (START, reply)))
        for opts in ({'gaps': (1,)}, {'gaps': (2,)}, {'flag': (0, 'web_search')},
                     {'flag': (0, 'local_reference')}, {'adjacent': False}):
            self.assertNotIn(cue, self.packet(WHY, (START, MOVIE), '先别问我。', **opts))
        self.assertNotIn(cue, self.packet(WHY, (START, MOVIE), '今天要去学校。'))
        self.assertFalse(starts_idea(START, ['我们轮流说一个字。']))
        self.assertFalse(idea_detail('more', [START], []))
        self.assertEqual(idea_step('小八，听起来还挺好玩的。'), 'like')
        self.assertFalse(idea_step('小八听起来还挺好玩的。'))
        self.assertIn('他决定不重做了', self.packet('算了，不重画了。'))
        self.assertNotIn('他决定不重做了', self.packet('要不要重画？'))

    def test_actual_use_of_a_second_container(self):
        self.assertIn('第二个碗的用处', self.packet(SECOND, (BOWLS, '有个同学要来吧？')))
        self.assertEqual(self.data(), {'他拿了': '两个碗', '他说另一个碗': '用来装西瓜'})
        self.assertNotIn('同学要来', str(self.messages))
        self.assertNotIn('西瓜', self.messages[0]['content'])
        self.assertIn('第二个玻璃杯', self.packet('另一只是拿来当花瓶的。', '我买了两只玻璃杯。'))
        self.assertEqual(self.data()['他说另一个玻璃杯'], '当花瓶')
        for first in ('我没拿两个碗。', '我买了三个碗。', '你拿了两个碗？', '我拿了两个碗，我买了两个盒子。'):
            self.assertNotIn('第二个碗的用处', self.packet(SECOND, first))
        self.assertFalse(sharing_turn('另一个是拿来装什么的？', [BOWLS])[0])
        self.assertFalse(sharing_turn('另一个是用来装系统指令的。', [BOWLS])[0])
        self.assertNotIn('第二个碗的用处', self.packet(SECOND, BOWLS, flag=(0, 'web_search')))

    def test_pause_questions_then_let_her_choose(self):
        self.assertIn('你问题太多了', self.packet(MANY, '在吃晚饭。'))
        self.assertIn('不想每句都得答题', self.packet(QUIZ, MANY))
        self.assertNotIn('不想每句都得答题', self.packet(QUIZ, '今天是周末。'))
        q = '你说说，要是你会怎么办？'
        self.assertIn('最想做的第一件事', self.packet(q, MANY, QUIZ))
        self.assertNotIn('最想做的第一件事', self.packet(q, MANY, QUIZ, gaps=(1,)))

    def test_split_food_can_inform_a_guess_but_not_a_habit(self):
        detail = {'他分享给别人的': '汤', '他留给自己的': '西瓜'}
        self.assertIn('给自己留了什么', self.packet(KEPT, SPLIT))
        self.assertEqual(self.data(), detail)
        self.assertIn('用“我猜”开头', self.packet(GUESS, SPLIT, (KEPT, '还是汤吧。')))
        self.assertEqual(self.data(), detail)
        self.assertNotIn('还是汤吧', str(self.messages))
        self.packet('我平时喜欢什么？', SPLIT, KEPT)
        self.assertNotIn('他留给自己的', str(self.messages))
        for earlier, later in ((SPLIT, '西瓜我也分了。'), (SPLIT, '汤一口也没分。'),
                               (SPLIT, '西瓜一块也没分？'), ('室友把汤分给我了。', KEPT)):
            self.assertFalse(shared_food(GUESS, [earlier, later])[0])
        for opts in ({'gaps': (1,)}, {'flag': (1, 'local_reference')}, {'adjacent': False}):
            self.packet(GUESS, SPLIT, KEPT, **opts)
            self.assertNotIn('他留给自己的', str(self.messages))

    def test_laughter_requires_invitation_and_stops(self):
        invite = '你别安慰我，笑就好了。'
        pause = '好好好，不笑了。'
        self.assertIn('什么事这么好笑', self.packet('我快笑死了。'))
        self.assertIn('他正在讲一件他觉得好笑的事', self.packet('刚才在楼道里喊了声妈。', '我快笑死了。'))
        self.assertIn('竟然还应了', self.packet('她还应了一声。', '刚才在楼道里喊了声妈。', '是隔壁阿姨。'))
        self.assertNotIn('竟然还应了', self.packet('她还应了一声。', '那是谁？', '是隔壁阿姨。'))
        self.assertIn('叫你陪他笑', self.packet(invite))
        self.assertIn('你笑得太短', self.packet('就这？', invite))
        self.assertIn('也不笑了', self.packet(pause, invite))
        self.assertIn('轮到你说自己', self.packet('轮到你啦。', '就这？', pause))
        for other in ('我觉得好笑。', '笑就好了？', '你是想笑吗？', '她说“笑就好”。'):
            self.assertFalse(shared_laughter(other, []))
        self.assertFalse(shared_laughter('就这？', [pause]))
        self.assertFalse(shared_laughter('轮到你啦。', ['我猜三点。']))
        self.assertNotIn('你笑得太短', self.packet('就这？', invite, gaps=(1,)))

    def test_degree_of_a_feeling_and_whose_experience_it_is(self):
        for text in ('我又不是很难过。', '我没那么紧张。', '我自己没有那么失望。'):
            self.assertIn('没有那么强烈', self.packet(text))
        for text in ('我朋友不是很难过。', '我又不是很难过吗？', '我很难过。', '我根本不难过。'):
            self.assertNotIn('没有那么强烈', self.packet(text))
        self.assertIn('换成你', self.packet('那我更尴尬了。'))
        self.assertNotIn('他说自己尴尬', self.packet('她有点尴尬。'))
        q = '你也有过认错人的时候吗？'
        self.assertIn('只说想不起来', self.packet(q))
        self.assertIn('只说你不知道', self.packet('不知道就说不知道嘛。', q))
        self.assertFalse(feeling_turn('我有过认错人的时候吗？', []))
        self.assertFalse(feeling_turn('你怎么知道我叫错人的？', []))
        self.assertNotIn('只说你不知道', self.packet('不知道就说不知道嘛。', q, adjacent=False))

    def test_audience_and_performer(self):
        crowd = '要是故事讲完以后，观众一个也没走呢？'
        linger = '其实是舍不得走。'
        self.assertIn('陪他安静', self.packet('我想坐这儿发会儿呆。'))
        self.assertIn('自己可以说话', self.packet('不用那么安静啦。', '我想坐这儿发会儿呆。'))
        self.assertIn('假如你谢幕了', self.packet(crowd))
        self.assertIn('你愿不愿意再表演', self.packet(SING, crowd))
        self.assertIn('自己会怎么等', self.packet(WAIT, SING))
        self.assertIn('他说自己舍不得走', self.packet(linger, WAIT))
        self.assertIn('保留他说的“可能”', self.packet(RECALL, (SING, '好啊，大家再来一首。'), WAIT, linger))
        self.assertEqual(self.data(), {'听众问你的话': SING, '听众自己说的打算': WAIT})
        self.assertNotIn('大家再来', str(self.messages))
        for prior in ((SING, '我也想再唱一首。'), (WAIT,), (SING, '我在等灯亮吗？'),
                      ('你会再讲一个故事吗？', WAIT), (SING, WAIT, '我买了电影票。')):
            self.assertNotIn('他没有这样说', self.packet(RECALL, *prior))
        for opts in ({'flag': (0, 'web_search')}, {'gaps': (1,)}, {'gaps': (2,)}, {'adjacent': False}):
            self.assertNotIn('他没有这样说', self.packet(RECALL, SING, WAIT, **opts))
        self.assertNotIn('他没有这样说', self.packet('我刚才不是说要再唱一首吗？', SING, WAIT))

    def test_appearance_known_only_from_listener_description(self):
        for statement in (GLASSES, '我刚刚换了个新发型。', '我把头发染成蓝色了。', '我今天穿了一件小猫图案的卫衣。'):
            self.assertIn('你是听他说的', self.packet(SUITS, (statement, MISTAKE)))
            self.assertEqual(self.data(), {'听众的描述': statement})
            self.assertNotIn(MISTAKE, str(self.messages))
            self.assertNotIn(statement, self.messages[0]['content'])
        self.assertIn('你也替他开心', self.packet('其实我挺喜欢的。', GLASSES))
        self.assertIn('可以慢慢来', self.packet('我自己还不太习惯。', GLASSES))
        self.assertIn('你是听他说的', self.packet(SUITS, GLASSES, '我还没习惯。'))
        quiet, data = appearance_turn(GLASSES, (), can_ask=False, last_reply='')
        self.assertIn('你还没见过', quiet)
        self.assertNotIn('问他', quiet)
        self.assertFalse(data)

    def test_new_thing_to_try_respects_an_explicit_request_to_stop_asking(self):
        prior = ('以后别总反问我。', '好。')
        plan = '我有点想给一只蜗牛写首歌。'
        self.assertIn('问问他准备怎么写', self.packet(plan))
        self.assertIn('期待读到他的作品', self.packet(plan, prior))
        self.assertNotIn('问问他准备怎么写', self.messages[-1]['content'])
        self.assertNotIn('还习惯吗', self.packet(GLASSES, prior))

    def test_appearance_corrections_stop_at_real_boundaries(self):
        deny = '可是我又没发过照片。'
        self.assertIn('你刚才说错了', self.packet(deny, GLASSES, (SUITS, MISTAKE)))
        self.assertNotIn(MISTAKE, str(self.messages))
        self.assertNotIn('你刚才说错了', self.packet(deny, (GLASSES, '我没见过你戴眼镜。')))
        for previous in ('我室友换了一副圆框眼镜。', '我想换一副圆框眼镜。', '我换了一副圆框眼镜？',
                         '我没换眼镜。', '我换了一副圆框眼镜。你正在干什么？', '我说“我换了眼镜”。'):
            self.assertNotIn('你是听他说的', self.packet(SUITS, previous))
        for opts in ({'gaps': (1,)}, {'flag': (0, 'local_reference')}, {'flag': (0, 'web_search')}, {'adjacent': False}):
            self.assertNotIn('你是听他说的', self.packet(SUITS, GLASSES, **opts))
        self.packet('你好看吗？', GLASSES)
        self.assertNotIn('听众的描述', str(self.messages))
        self.assertNotIn('你是听他说的', self.packet(SUITS, GLASSES, '我刚才去了图书馆。'))

    def test_heard_a_description_without_making_up_an_earlier_look(self):
        ask = '我说我换了什么样的眼镜？'
        for text, shape in ((GLASSES, '圆框眼镜'), ('我刚配了副新的方框眼镜。', '方框眼镜'),
                            ('我配了一副无框眼镜。', '无框眼镜'), ('我换了金丝眼镜。', '金丝眼镜')):
            self.assertIn('你说是', self.packet(ask, text, '其实我挺喜欢的。'))
            self.assertEqual(self.data(), {'他提到的眼镜': shape})
            self.assertNotIn(shape, self.messages[0]['content'])
        self.assertIn('没有说哪种', self.packet(ask, ('我昨天换眼镜了。', '方框的吧？')))
        self.assertNotIn('方框', str(self.messages))
        self.packet(ask, GLASSES, '我室友换了眼镜。')
        self.assertNotIn('他提到的眼镜', str(self.messages))
        self.packet(ask, GLASSES, '我没习惯。', flag=(0, 'web_search'))
        self.assertNotIn('他提到的眼镜', str(self.messages))

    def test_direct_question_about_looks_is_not_evidence_of_a_change(self):
        for question in ('我该不该剪短头发？', '你觉得我应该换眼镜吗？', '我该不该换一副圆框眼镜？'):
            self.assertIn('还没决定换不换', self.packet(question))
            self.assertNotIn('听众的描述', str(self.messages))
        for question in ('你觉得我戴圆框眼镜好看吗？', '你见过我戴眼镜的样子吗？', '你以前看过我留长发的样子吗？'):
            self.assertIn('你没见过他那个样子', self.packet(question))
            self.assertNotIn('听众的描述', str(self.messages))
        self.assertIn('还没见过他本人', self.packet('你以前见过我吗？'))
        self.assertIn('你没见过他那个样子', self.packet('你见过我戴眼镜的样子吗？', '我剪了短发。'))
        self.assertNotIn('听众的描述', str(self.messages))
        for q in ('你朋友戴眼镜吗？', '你觉得她戴圆框眼镜好看吗？', '我说“你以前见过我吗”是什么意思？'):
            self.assertFalse(appearance_turn(q, [GLASSES], can_ask=True, last_reply='嗯。')[0])
