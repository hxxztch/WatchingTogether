"""The speaker's preference, other people's wishes, and Yachiyo's are separate."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_decisions import choice_turn, divided
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_knowledge import load_knowledge
from app.ai_memory_store import MemoryStore
from app.ai_providers import profile

OTHERS = '乐队的朋友们都希望我留下。'
SELF = '但我还是想去另一个社团试试。'
TORN = '乐队的朋友们都希望我留下，可我还是想去另一个社团试试。'
WORRY = '我只是不想让大家难过。'
WISH = '那小八呢，你希望我留下来吗？'


class Choices(unittest.TestCase):
    def test_opposite_choices_in_both_orders_without_picking_a_side(self):
        for group in ('队友们都', '大家都', '老师', '同学们', '朋友们都', '他们都'):
            for theirs, outside in (('劝我退出', False), ('希望我留下', True)):
                for own, inside in (('我想留下', True), ('我还是想走', False),
                                    ('我不太想离开', True), ('我自己不想留下来', False)):
                    reported = group + theirs
                    for first, last in ((reported, own), (own, reported)):
                        together = first + '，可' + last
                        with self.subTest(text=together):
                            self.assertEqual(divided(together), outside != inside)
                            self.assertEqual(choice_turn(together), 'torn' if outside != inside else '')
                            self.assertEqual(choice_turn('可是' + last, [first]), 'torn' if outside != inside else '')

    def test_one_sentence_at_a_time_is_supported_too(self):
        self.assertEqual(choice_turn(TORN), 'torn')
        self.assertFalse(choice_turn(OTHERS))
        self.assertFalse(choice_turn(SELF))
        self.assertEqual(choice_turn(SELF, [OTHERS]), 'torn')
        self.assertEqual(choice_turn(WORRY, [OTHERS, SELF]), 'concern')
        self.assertFalse(choice_turn(WORRY, [SELF]))
        self.assertFalse(choice_turn(SELF, [OTHERS, '你吃晚饭了吗？']))
        self.assertFalse(choice_turn(WORRY, [TORN, '我还要参加考试。']))

    def test_questions_about_her_own_feeling(self):
        self.assertEqual(choice_turn(WISH, [TORN, WORRY]), 'club')
        private = '大家都劝我留下，可是我还是想走。'
        self.assertEqual(choice_turn(WISH, [private, WORRY]), 'wish')
        self.assertEqual(choice_turn('小八，你希望我留在合唱团吗？'), 'club')
        self.assertEqual(choice_turn('你希望我留下来陪你吗？', [TORN, WORRY]), 'wish')
        self.assertEqual(choice_turn('我想好了，我还是去试试。', [TORN, WORRY]), 'decided')
        self.assertEqual(choice_turn('我想好了，还是留下来。', [TORN, WORRY]), 'decided')
        self.assertFalse(choice_turn('我想好了，我还是去试试。', ['午饭吃什么？']))
        self.assertEqual(choice_turn('你会希望我留下来陪你吗？'), 'wish')
        self.assertEqual(choice_turn('我要是走了，你会难过吗？', [TORN, WORRY]), 'club_cost')
        self.assertEqual(choice_turn('我要是走了，你会难过吗？', [private, WORRY]), 'cost')
        self.assertEqual(choice_turn('那我听你的。', [WISH]), 'yield')
        self.assertFalse(choice_turn('那我听你的。', ['再吃一块？']))
        self.assertFalse(choice_turn('我要是走了，你会难过吗？'))

    def test_do_not_recruit_the_user_for_an_unrelated_disagreement(self):
        for text in ('大家都想让我留下，我自己也想留下。', '他们希望我退出，我不想留下。', '家里人都劝我留下，我不想走。',
                     '队友让我留下签名，可我想走。', '大家都希望我留下来，但我已经决定走了。', '你希望我留下哪张照片？',
                     '今天大家让我留下一个电话，我想走。', '要是他们希望我走，我想留下。', '这句台词是“' + TORN + '”',
                     '他跟我说' + TORN, '帮我翻译' + TORN, '先别劝我。' + TORN, '大家要我退出房间，可我想留下。',
                     '大家希望我留下，我想走，我该怎么做？', '我没有说过我想走。', '他们希望我留下，其实我想走？'):
            with self.subTest(text=text):
                self.assertFalse(choice_turn(text))
        for q in ('你希望我留下吗？', '你希望我留下来陪你吗？'):
            self.assertFalse(choice_turn(q, ['我刚才在说电影的结局。']))

    def test_they_made_a_choice_for_me(self):
        for text in ('他们都没问过我，就把我的名字填进去了。', '他们没问我的意思就替我报名了。',
                     '我明明说了不去，班长还是替我答应了。', '同学们没问我就帮我报了合唱团。',
                     '同学擅自替我答应了。', '我还没答应，队长就把我排进去了。', '我没同意，他们就把我报上去了。'):
            with self.subTest(text=text):
                self.assertEqual(choice_turn(text), 'overruled')
                for ask in ('我只是想让你也替我生一下气。', '你陪我一起生气好吗？', '别替他们找借口，跟我生会儿气就好。'):
                    self.assertEqual(choice_turn(ask, [text]), 'ally')
                    self.assertEqual(choice_turn('对，我气的是这一点。', [text, ask]), 'heard')
                    self.assertEqual(choice_turn(ask), 'share')
                    self.assertFalse(choice_turn('我气的就是这个。', [ask]))
                for calm in ('你别替我生气啦。', '不用跟着我生气啊。', '小八，别跟着我着急呀。'):
                    self.assertEqual(choice_turn(calm, [text]), 'calm')

    def test_positive_feelings_and_negation_do_not_need_indignation(self):
        for text in ('他们没问我，也没替我报名。', '他们没问我，最后让我自己决定。', '他们没问我就给我报名了，我还挺高兴的。',
                     '他们没问我就把我排进去了，但后来道歉了。', '刚才他们问了我才替我答应的。', '我其实不介意他们没问我就替我决定。',
                     '他们没问我的意见，结果没替我答应。', '如果他们没问我就替我报名，我该怎么说？', '他们不想让你替我生气。',
                     '我只是想知道为什么他们没问我就替我决定了。', '没有说不愿意。', '他们没问我就替我报名了，我应该怎么办？'):
            with self.subTest(text=text):
                self.assertFalse(choice_turn(text))


class PresentOnly(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for context in (patch.dict(os.environ, LOCALAPPDATA=tmp.name, APPDATA=tmp.name),
                        patch('socket.socket.connect', side_effect=AssertionError('No network in tests')),
                        patch('app.ai_assistant._open_chat', side_effect=AssertionError('No model in tests'))):
            context.start()
            self.addCleanup(context.stop)
        self.db = MemoryStore(Path(tmp.name) / 'records.db', codec=lambda data, **kw: data)

    def packet(self, q, prior=(), *, public=False, adjacent=True):
        prefs = dict(profile({}), author_notes=False, learning_mode='auto', _no_private_sources=True)
        if public:
            prefs = Preview.current().preferences(prefs)
        turns = [message for question, answer in prior for message in
                 (dict(role='user', content=question), dict(role='assistant', content=answer))]
        self.turn = GrowthTurn(q, prefs, previous_adjacent=adjacent, store=self.db)
        self.packet_data = messages_for(turns + [dict(role='user', content=q)], dict(prefs, _growth=self.turn))
        self.cue = self.packet_data[-1]['content'].partition('\n')[2]
        return self.turn.references.outlook

    def test_the_backstory_can_inform_her_wish_without_retelling_it(self):
        knowledge = load_knowledge()
        row = next(r for r in knowledge['perspectives'] if r['id'] == 'free_choice')
        self.assertTrue(row['basis'])
        prior = [(TORN, '要是没人来劝，你自己最想去哪里呀？'), (WORRY, '嗯，这就有点难办了。')]
        for public in (True, False):
            self.assertEqual(self.packet(WISH, prior, public=public), '他在问自己的去留')
            self.assertIn('你没有参加那个团体', self.cue)
            self.assertNotIn('多待一会儿', self.cue)
            self.assertEqual(self.packet('你希望我留下来陪你吗？', prior, public=public), '他想听小八的私心')
            self.assertIn('他问的是你的心意', self.cue)
            self.assertIn(row['outlook'], self.packet_data[0]['content'])
            for item in knowledge['entries']:
                if item['id'] in row['basis']:
                    self.assertNotIn(item.get('chat_text', item['text']), self.packet_data[0]['content'])
            self.assertFalse(self.turn.proposals)
            self.assertFalse(self.turn.ask)
        self.assertEqual(self.packet(WORRY, prior[:1]), '自己的愿望也会让在意的人难过')
        self.assertFalse(self.packet(WORRY, prior[:1], adjacent=False))
        self.assertFalse(self.packet('我怕他们会失望。', prior[:1] + [('我在练新歌。', '好听吗？')]))

    def test_shared_indignation_is_not_a_lasting_request(self):
        story = '我说了不参加，他们还是给我报了名。'
        want = '我就是想让你替我生一下气。'
        prior = [(story, '会不会是他们太喜欢听你唱歌了？')]
        self.assertEqual(self.packet(want, prior), '他想让你也替他生点气')
        self.assertIn('替别人解释', self.cue)
        self.assertFalse(self.turn.proposals)
        self.assertFalse(self.turn.commit())
        prior.append((want, '可是你说过不参加呀。'))
        self.assertEqual(self.packet('对，我气的就是这一点。', prior), '就是刚才那一点')
        self.assertFalse(self.turn.proposals)
        self.assertEqual(self.packet('你不用替我生气啦。', prior), '他希望你别跟着着急')
        self.assertFalse(self.turn.proposals)
        self.assertFalse(self.packet('你觉得我应该怎么办？', prior))
        self.assertIn('他现在主动来商量', self.cue)
        self.assertFalse(self.db.records())
        self.packet('以后我吐槽时先听我说完，别急着教我怎么做。', prior)
        self.assertIn('habit', {item.kind for item in self.turn.proposals})
