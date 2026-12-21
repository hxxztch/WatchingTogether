"""Keep the character's perspective across consecutive chat turns without broadening private recall."""
from pathlib import Path
import tempfile
import unittest

from app.ai_assistant import messages_for
from app.ai_growth import GrowthTurn
from app.ai_knowledge import load_knowledge
from app.ai_memory_store import MemoryStore
from app.ai_perspective import adjacent_perspective, match_perspective
from app.ai_voice import voice_hint


CASES = (
    ('rough_take', '我最近在录一首歌。', '最后一段没忍住笑场了。', '你觉得呢？'),
    ('rough_take', '我把小样给朋友听了。', '他让我把那声笑剪掉。', '你会留着吗？'),
    ('kitchen_mishap', '今天我自己煎了张松饼。', '刚一翻面就掉地上了，哈哈。', '轮到你会怎么办？'),
    ('stage_fright', '下周轮到我上台。', '我已经开始紧张了。', '换成你呢？'),
    ('close_game', '我和同事刚打完一局游戏。', '差一分就赢了！', '那你呢？'),
    ('playing_along', '我和同学编了个冷笑话。', '为了它还特意练了好几天。', '那你呢？'),
    ('first_response', '我昨晚把短片发出去了。', '有人给我写了好长的长评！', '你怎么看？'),
    ('own_ending', '我喜欢电影的结尾。', '他们明明都说那样她才会幸福。', '你呢？'),
    ('unlikely_friends', '我们楼下有个退休的奶奶和一个小学生。', '他俩居然成了棋友。', '你觉得呢？'),
    ('own_blunder', '我查了半天这行代码谁写的。', '结果是我自己！', '你也会这样吗？'),
    ('changed_self', '今天要见好几年没见的老同学。', '有点怕她认不出我了。', '你会吗？'),
    ('maker', '我周末打算包饺子。', '连皮也想自己擀。', '换成你呢？'),
    ('linger', '我回家时故意绕了远路。', '就是想多跟她聊几句。', '那你呢？'),
    ('remembered_together', '跟初中同桌好多年没见。', '他居然还记得我的口头禅。', '你呢？'),
    ('joke_missed', '说真的，你那个冷笑话。', '我一点都没笑。', '那你呢？'),
    ('being_invited', '我上回约她出去玩。', '这回是她先开口的。', '那你呢？'),
    ('try_a_name', '我刚捡了一只小猫。', '我给它起了个名字。', '叫油条。'),
    ('last_minutes', '我已经排了三小时了。', '马上就轮到我了。', '那你呢？'),
    ('picked_first', '我特地空出来今晚想约你。', '一起看部电影怎么样？', '你呢？'),
    ('heard_detail', '我在听你唱的《Remember》。', '副歌那下换气我好喜欢。', '你呢？'),
    ('deciding_for_someone', '我当时只是想替朋友帮个忙。', '没问他就做了决定。', '你怎么看？'),
    ('receive_thanks', '我有点嘴笨。', '谢谢你今天陪我聊了这么久。', '那你呢？'),
    ('seen_through', '我就知道你会选这个。', '你真好猜。', '你觉得呢？'),
)


def history_of(*questions):
    return [dict(role=role, content=line)
            for q in questions[:-1] for role, line in (('user', q), ('assistant', '嗯。'))] + [
                dict(role='user', content=questions[-1])]


class ConversationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = MemoryStore(Path(tmp.name) / 'memory.db')
        self.data = load_knowledge()
        self.rows = {r['id']: r for r in self.data['perspectives']}

    def turn(self, *questions, boundary=None, adjacent=True, **prefs):
        prefs.update(learning_mode='auto', author_notes=False)
        turn = GrowthTurn(questions[-1], prefs, store=self.store, previous_adjacent=adjacent)
        history = history_of(*questions)
        if boundary:
            history[-2][boundary] = True
        messages = messages_for(history, dict(prefs, _growth=turn))
        return turn, messages

    def test_one_scene_can_be_told_in_two_turns_without_replaying_a_reaction(self):
        for key, setup, detail, followup in CASES:
            with self.subTest(key=key, detail=detail):
                row = self.rows[key]
                if row.get('continuation'):
                    self.assertEqual(adjacent_perspective(self.data, setup, detail), row)
                self.assertFalse(self.turn(setup)[0].references.outlook)
                for parts in ((setup + detail,), (setup, detail)):
                    turn, messages = self.turn(*parts)
                    self.assertEqual(turn.references.outlook, row['title'])
                    system = messages[0]['content']
                    self.assertIn(row['outlook'], system)
                    self.assertNotIn(setup, system)
                    self.assertNotIn(detail, system)
                again, messages = self.turn(setup, detail, followup)
                if row.get('reaction') or key == 'try_a_name':
                    self.assertFalse(again.references.outlook)
                else:
                    self.assertEqual(again.references.outlook, row['title'])
        self.assertFalse(self.store.records())

    def test_casual_variations_are_only_used_as_matching_evidence(self):
        for key, setup, details in (
                ('stage_fright', '我明天要上台了。', ('越想越紧张。', '我怕到时忘词。', '还没走上去手就开始抖了。')),
                ('rough_take', '今天终于录了首自己的歌。', ('哈哈，最后一个音唱破了。', '听回放才发现自己破音了。',
                                                     '这一遍唱完笑场了。', '中间我没忍住笑了一声。')),
                ('close_game', '刚刚跟朋友打了一局游戏。', ('啊啊啊就差一分。', '差一点点就赢了。')),
                ('kitchen_mishap', '我第一次自己煎松饼。', ('一不小心就糊了。', '刚翻个面就掉地上了。', '第二张煎糊了。')),
                ('changed_self', '过两天要去见个很久没见的朋友。', ('不知道她还认不认得我。', '她会不会认不出我？')),
                ('heard_detail', '最近又在听你唱的那首歌。', ('最后一句的尾音真好听。',)),
                ('maker', '今天我想包饺子。', ('打算连皮都自己擀。',)),
                ('linger', '今天我故意绕了远路。', ('因为想跟他多说几句。',))):
            for detail in details:
                with self.subTest(key=key, detail=detail):
                    turn, messages = self.turn(setup, detail)
                    self.assertEqual(turn.references.outlook, self.rows[key]['title'])
                    self.assertIn(setup, str(messages))
                    self.assertIn(detail, messages[-1]['content'])
                    self.assertFalse(turn.references.memories)
        for text in ('周末我哥比赛输了。', '室友也在录歌，结果破音了。', '我朋友要上台了，特别紧张。',
                     '我第一次自己煎松饼，照片拍糊了。', '我第一次自己煎松饼，根本没糊。'):
            self.assertIsNone(match_perspective(self.data, text), text)
        self.assertEqual(match_perspective(self.data, '我哥和我打了一局游戏，差一分就赢了。')['id'], 'close_game')

    def test_a_switch_or_new_actor_does_not_complete_an_earlier_story(self):
        for setup, alternatives in (
                ('下周轮到我上台。', ('体检报告快出来了，有点紧张。', '我妈住院了，我好紧张。', '他说他有点紧张。',
                                '对了，我有点紧张。', '如果我开始紧张了呢？', '她说“我有点紧张”。')),
                ('我今天自己煎松饼。', ('我的手机掉地上了。', '她翻面时煎糊了。', '我朋友也煎糊了。', '换个话题。')),
                ('我昨晚把短片发出去了。', ('我正准备出门，有人给我发了私信。', '我收到一条私信让我转账。')),
                ('我周末打算包饺子。', ('我打算自己做游戏。', '我自己做了几把椅子。')),
                ('我查了半天这行代码谁写的。', ('原来是我朋友。', '结果是我自己被坑了。', '不是我写的。')),
                ('我和同事刚打完一局游戏。', ('今天面试差一分。', '我昨天的球赛输得特别惨。')),
                ('我在听你唱的《Remember》。', ('副歌那句我不喜欢。', '我喜欢这一段舞蹈。', '我也喜欢我自己录的那一段。')),
                ('我最近在录一首歌。', ('我上课回答问题说到最后笑场了。', '室友也在录歌，结果破音了。'))):
            for detail in alternatives:
                with self.subTest(setup=setup, detail=detail):
                    self.assertIsNone(adjacent_perspective(self.data, setup, detail))
        for words in ('《我上台就紧张》很好看。', '下周我要上台。她说“我有点紧张”。'):
            self.assertIsNone(match_perspective(self.data, words))
        self.assertIsNone(adjacent_perspective(self.data, '我本来只是想替他出头。', '没问他就做了决定。'))

    def test_topic_habit_follows_the_story_but_does_not_expand_private_retrieval(self):
        stored, = self.turn('聊音乐时别总反问我')[0].commit()
        self.assertEqual(stored.key, 'music/no_questions')
        setup, detail = '我最近在录一首歌。', '最后一段没忍住笑场了。'
        for provider in ('deepseek', 'qwen'):
            for extra in ((), ('你觉得呢？',), ('像在背台词，换个说法。',)):
                turn, messages = self.turn(setup, detail, *extra, provider=provider, memory='【聊音乐时】我有个未发布的乐谱。')
                self.assertEqual(turn.references.outlook, self.rows['rough_take']['title'])
                self.assertIn('music', turn.scopes)
                self.assertIn(voice_hint({'no_questions'}), messages[-1]['content'])
                self.assertEqual(turn.references.hand_lines, 0)
                self.assertNotIn('乐谱', str(messages))
                self.assertNotIn(stored.evidence, str(messages))
                self.assertFalse(turn.references.memories or turn.ask)
        self.assertEqual(self.store.records(), [stored])

    def test_tools_trials_and_an_interruption_stop_a_partial_story(self):
        self.turn('聊音乐时别总反问我')[0].commit()
        first, detail = '我最近在录一首歌。', '最后一段没忍住笑场了。'
        for options in ({'boundary': 'web_search'}, {'boundary': 'local_reference'},
                        {'adjacent': False}, {'_turn_gaps': {1}}):
            turn, messages = self.turn(first, detail, **options)
            self.assertFalse(turn.references.outlook)
            self.assertNotIn('music', turn.scopes)
            self.assertNotIn(voice_hint({'no_questions'}), str(messages))
        for interruption in ('对了，明天会下雨吗？', '今天打算吃点甜的。'):
            self.assertFalse(self.turn(first, interruption, detail)[0].references.outlook)
        for gap in (1, 2):
            turn, _ = self.turn(first, detail, '你觉得呢？', _turn_gaps={gap})
            self.assertFalse(turn.references.outlook)

    def test_praise_is_not_a_recording_log_or_permission_to_invent_one(self):
        lead = '我在听你唱的《Remember》。'
        detail = '副歌那下换气我好喜欢。'
        praise, _ = self.turn(lead, detail)
        self.assertFalse(praise.ask or praise.proposals)
        for question in ('那下是你故意的吗？', '所以那下是你故意留的吗？', '那一下换气是故意留的吗？',
                         '是你特意留的吗？', '那一句是你故意的吗？', '是不是你刻意留下的？'):
            with self.subTest(question=question):
                turn, messages = self.turn(lead, detail, question)
                self.assertIn('本次事实核对', messages[0]['content'])
                self.assertIn(detail, str(messages))
                self.assertNotIn('嗯。', str(messages))
                self.assertFalse(turn.ask or turn.references.outlook or turn.references.knowledge)
        for other in ('我最近在录一首歌。', '我听的是同学翻唱的。'):
            _, messages = self.turn(other, detail, '那下是你故意的吗？')
            self.assertNotIn('本次事实核对', messages[0]['content'])
        _, messages = self.turn(lead, detail, '那下是你故意的吗？', _turn_gaps={1})
        self.assertNotIn('本次事实核对', messages[0]['content'])
