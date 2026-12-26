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
    def test_advice_about_the_last_event_requires_a_clear_request(self):
        offer = '那要不要我帮你想个办法？'
        late = '约好一起看电影，可我赶不上开场了。'
        library = '我的书还在图书馆，可现在图书馆已经关门了。'
        show = '我排练的节目被临时取消了。'
        for issue, step in ((late, '跟约好的人说会迟到'), (library, '下次几点开门'), (show, '问清变动的原因')):
            with self.subTest(issue=issue):
                pairs = [(issue, offer)]
                self.assertIn(step, hint('嗯', pairs))
                self.assertIn(step, hint('那还是帮我想个办法吧。', [(issue, '嗯。')]))
                self.assertIn(step, hint(issue + '怎么办？'))
                for q in ('我只想吐槽。', '我还没说完。', '你会怎么办？', '嗯？', '算了，谢谢。', '我的画该怎么改？'):
                    self.assertNotIn(step, hint(q, pairs), q)
                for opts in (dict(adjacent=False), dict(gaps=(1,)), dict(flag='web_search'), dict(flag='local_reference')):
                    self.assertNotIn(step, hint('嗯', pairs, **opts))
                    self.assertNotIn(step, hint('给我点建议吧。', pairs, **opts))
        self.assertIn('下次几点开门', hint(library + '怎么办？', [(late, offer)]))
        self.assertNotIn('跟约好的人说会迟到', hint(library + '怎么办？', [(late, offer)]))

    def test_skip_an_inapplicable_or_already_taken_step(self):
        for issue in ('约好一起看电影，可我赶不上开场了。我已经发消息了。',
                      '约好跟室友看电影，可室友赶不上开场了。', '如果约好一起看电影，可我赶不上开场呢？',
                      '我约好见面，来不及化妆了。', '我们约好看电影，我差点就要迟到了。',
                      '约好看电影，我不会迟到。', '我和你约好看电影，我要迟到了。',
                      '同桌说“图书馆现在关门了”。', '图书馆关门了。我知道明天几点开。',
                      '我的节目被删了，已经问过负责人了。', '她说她的节目被撤了。'):
            cue = hint('嗯', [(issue, '要不要我帮你想个办法？')])
            self.assertIn('他愿意听你出主意了', cue, issue)
            for step in ('跟约好的人说会迟到', '下次几点开门', '问清变动的原因'):
                self.assertNotIn(step, cue, issue)

    def test_an_embedded_question_does_not_overrule_a_refusal(self):
        for q in ('不是让你给我建议，我就想抱怨两句。', '我不是问你怎么办。', '谁要你给我建议了？',
                  '我不需要你的建议。', '别告诉我该怎么办。', '先别问我怎么办。', '我没有让你给我建议。',
                  '我也不知道该怎么办，不用帮我想办法。', '我只是想吐槽一下。', '还是先别出主意。',
                  '小八，我不是来问怎么办的。', '我又不是来听建议的。', '我不是要你帮我想办法。'):
            with self.subTest(q=q):
                self.assertIn('他不想听安慰或建议', hint(q, [START]))
                self.assertTrue(listening_context([q]).no_advice)
        for q in ('我还没说完呢。', '你先听我讲完，别给建议。', '就听我说，好吗？',
                  '我不知道该怎么办了，你先让我说完。', '等我说完再给建议。'):
            self.assertIn('他还没说完', hint(q, [('我昨晚改了一个通宵。', '改好了？')]), q)
        self.assertIn('还没拿定主意', hint('我也不知道怎么办了。'))

    def test_distinguish_asking_for_help_from_an_opinion_or_a_report(self):
        for q in ('帮我想个办法吧。', '你有什么主意吗？', '有点难办，能给我出个主意吗？',
                  '不用安慰我，我想听你的建议。', '我还没想好怎么办，你能给点建议吗？',
                  '先别给建议，算了还是帮我想个办法吧。', '要不要给我建议？'):
            with self.subTest(q=q):
                self.assertIn('主动来商量', hint(q, [START]))
                self.assertIsNone(listening_context([START[0], q]))
        for q in ('如果是你，你会怎么做？', '那你会怎么办？', '你要是我会怎么选？'):
            self.assertIn('换成你会怎么做', hint(q, [START]))
        self.assertIn('另一个人会怎么做', hint('你觉得她会怎么办？'))
        for q in ('我还没说完他就走了。', '我还没说完，她就走了。', '先听我说完的那个人是妈妈。', '我自己想办法。', '他不知道怎么办。',
                  '同桌刚问我怎么办。', '我喜欢听你给我建议。', '老师说“你有什么建议吗？”',
                  '今天看完《我不知道怎么办》。', '我不是不想听建议。', '你还记得我问你怎么办吗？',
                  '我没说完她就挂了。', '姐姐不想听建议。', '我问他怎么办。'):
            with self.subTest(q=q):
                cue = hint(q)
                for marker in ('主动来商量', '还没拿定主意', '他还没说完', '他不想听安慰或建议'):
                    self.assertNotIn(marker, cue)
                self.assertIsNone(listening_context([q]))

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
