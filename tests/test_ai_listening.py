"""A short-lived request to listen is evidence about turn-taking, not about emotions."""
from unittest import TestCase

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_persona import listening_context
from app.ai_trial import shared_history


START = ('我只想吐槽，我剪了五天的视频，没人看。', '五天呢。')
NEWS = '结果那条评论是一条广告。'
WORK = '有没有收到回应'


def hint(question, pairs=(), *, adjacent=True, flag='', gaps=()):
    transport = dict(provider='custom', endpoint='', api_key='', model='')
    # Only the ordinary conversation can contain gaps caused by an intervening trial.
    prefs = (dict(transport, learning_mode='off', author_notes=False) if gaps
             else Preview.current().preferences(transport))
    growth = GrowthTurn(question, prefs, previous_adjacent=adjacent)
    history = shared_history(pairs)
    if flag:
        history[-1][flag] = True
    packet = messages_for(history + [dict(role='user', content=question)],
                          dict(prefs, _growth=growth, _turn_gaps=gaps))
    return packet[-1]['content'].partition('\n')[2]


class ListeningTests(TestCase):
    def test_an_interruption_after_a_question_may_contain_a_new_event(self):
        marker = '未必是在回答你'
        prior = [('我想画张海报。', '你喜欢什么颜色？')]
        for q in ('等一下，原来有人看完了。', '等等，只有她收到了。', '诶，等会儿！刚刚有人敲门。',
                  '等一下刚发现她发错群了。'):
            with self.subTest(q=q):
                self.assertIn(marker, hint(q, prior))
                self.assertNotIn(marker, hint(q, prior, adjacent=False))
                self.assertNotIn(marker, hint(q, prior, gaps=(1,)))
                self.assertNotIn(marker, hint(q, [('我想画张海报。', '好呀。')]))
        for q in ('等等。', '等一下', '红色、粉色等等。', '等一下，你自己呢？', '等一下，还是别聊了。',
                  '等一下，能帮我想想吗？', '等一下，别给我建议。', '同事答“等一下，我去看看”。'):
            self.assertNotIn(marker, hint(q, prior), q)
        self.assertIn('你刚问过他了', hint('粉色。', prior))
        self.assertIn('主动来商量', hint('等等，给点建议吧。', prior))

    def test_an_explicit_request_carries_only_as_far_as_its_evidence(self):
        state = listening_context([START[0]])
        self.assertEqual((state.turns_ago, state.about_work, state.no_advice), (1, True, True))
        self.assertEqual(listening_context([START[0], '唉。']).turns_ago, 2)
        self.assertIsNone(listening_context([START[0], '唉。', '算了。']))
        self.assertIsNone(listening_context(['我只想吐槽。', '你觉得我该怎么做？']))
        self.assertFalse(listening_context(['不用问我。']).no_advice)
        # The older subject came before the boundary, and cannot be supplied by the assistant.
        self.assertFalse(listening_context(['我做视频的。', '别追问了。']).about_work)
        self.assertNotIn(WORK, hint(NEWS, [('我只想吐槽。', '说的是你的视频吗？')]))
        self.assertNotIn(WORK, hint(NEWS, [('我只想吐槽。', '我在听。'), ('我剪了三天视频。', '唔。')],
                                     gaps=(1,)))
        self.assertIn(WORK, hint(NEWS, [('我只想吐槽。', '我在听。'), ('我剪了三天视频。', '唔。')]))

    def test_the_last_sentence_may_change_who_received_something(self):
        for q in ('结果评论是个广告。', '有人留言说结尾的鼓声好像下雨。', '突然发现点赞的都是我自己。',
                  '等一下，好像没有人看完。', '居然有人给我画了同人图！', '原来收到回复的是朋友。'):
            with self.subTest(q=q):
                message = hint(q, [START])
                self.assertIn(WORK, message)
                self.assertNotIn('现在他收到回应了', message)
                self.assertNotIn('刚才还在替他不甘心', message)
                self.assertNotIn(WORK, hint(q))
        self.assertNotIn(WORK, hint('有人留言了吗？', [START]))
        self.assertNotIn(WORK, hint('结果地铁又停运了。', [START]))
        self.assertNotIn(WORK, hint('等一下，他明明说了“有人给我留言”。', [START]))

    def test_local_search_and_skipped_turns_break_adjacent_context(self):
        for options in (dict(adjacent=False), dict(flag='web_search'), dict(flag='local_reference'), dict(gaps=(1,))):
            self.assertNotIn(WORK, hint(NEWS, [START], **options))
        self.assertNotIn(WORK, hint(NEWS, [START, ('等一下，有人留言了。', '说什么啦？')]))
        self.assertNotIn(WORK, hint(NEWS, [START, ('我想聊点别的。', '嗯。')]))
        self.assertNotIn(WORK, hint(NEWS, [START, ('我想自己静一会儿。', '嗯。')], adjacent=False))

    def test_reporting_a_request_and_making_one_are_different(self):
        for q in ('老师说“别给我建议”。', '同事跟我说别问我。', '今天读了一本《别给我建议》。',
                  '如果我说别问我呢？', '她问我，怎么办？', '他告诉我“我只想吐槽”。'):
            with self.subTest(q=q):
                self.assertIsNone(listening_context([q]))
                text = hint(q)
                for phrase in ('主动来商量', '他不想听安慰', '他不想被追问'):
                    self.assertNotIn(phrase, text)
        for q in ('她说“别问我”，可是我想请你给点建议。', '老师说我做的作品没有意思，怎么办？',
                  '同事说我没做什么，能帮我想想吗？'):
            self.assertIn('主动来商量', hint(q), q)
        for q in ('同事说我没努力，我只想吐槽。', '别给我建议，朋友跟我说“想开点”已经听够了。'):
            self.assertIn('他不想听安慰', hint(q))
            self.assertTrue(listening_context([q]).no_advice)
