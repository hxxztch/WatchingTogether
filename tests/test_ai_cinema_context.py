"""Targeted, attributed recall when a single cinema conversation spans ten turns."""
from test_ai_speaking_turns import Exchange


DOOR = '我在电影院门口等妹妹。'
CHAT = ('你爱看电影海报吗？', '你先看海报的哪里？', '我会先看导演的名字。', '谁会先看导演？', '她还没到。')
ART = ('门口有两张海报。', '左边是黑猫，右边是一盏路灯。', ('你选左边还是右边？', '我选左边的黑猫。'))
CHOSEN = ('你刚才选的哪张？', '我喜欢黑猫那张。', '那我喜欢哪一张？', '我说反了，左边是路灯。', '右边画的是什么？')
WAITING = (DOOR, *CHAT, *ART, *CHOSEN)
ENTRANCE = WAITING + ('她来了。',)
SITTING = ('我还在等彩蛋。', '你知道这部电影有没有彩蛋吗？', '没有彩蛋。', '等了个寂寞。', '换成你会觉得亏吗？',
           '灯亮了，大家都走了。', '我还坐着。', '不是为了彩蛋。', '我就是还不想走。', '你陪我再坐一会儿。')


class LongCinemaConversation(Exchange):
    def test_a_wait_is_still_in_progress_after_a_detour_to_the_posters(self):
        for preview in (False, True):
            self.assertIn('黑猫', self.cue('那我喜欢哪一张？', *WAITING[:11], preview=preview))
            self.assertIn('“右边是黑猫”', self.cue(WAITING[-1], *WAITING[:-1], preview=preview))
            self.assertIn('“妹妹”', self.cue('谁到了？', *ENTRANCE, preview=preview))
            self.assertEqual(len(self.packet), 3)
            self.assertNotIn('萤火虫', str(self.packet))
            refs = self.turn.references
            self.assertTrue(refs.earlier)
            self.assertEqual(refs.earlier_turns, [(n, False) for n in range(1, 7)])
            self.assertFalse(self.turn.ask or self.turn.proposals)
        self.assertIn('“好，回头聊”', self.cue('回头聊。', *ENTRANCE, '谁到了？', '我要进场了。'))

    def test_an_older_answer_used_for_a_choice_credits_both_speakers(self):
        h = (DOOR, *ART, *CHOSEN, '你会看海报的哪里？', '我会先看导演的名字。', '谁会先看导演？',
             '她还没到。', '右边是什么？')
        self.assertIn('“我选的是黑猫那张”', self.cue('你刚才选的哪张？', *h))
        self.assertIn((4, True), self.turn.references.earlier_turns)
        self.assertNotIn('萤火虫', str(self.packet))
        self.assertNotIn('我选左边的黑猫', str(self.packet))
        self.assertIn('“我选的是路灯那张”', self.cue('你刚才选的哪张？', *h[:3],
                                         ('你选左边还是右边？', '我选路灯。'), *h[4:]))
        self.assertNotIn('“我选的是', self.cue('你刚才选的哪张？', *h[:3],
                                           ('你选左边还是右边？', '我选路灯。算了。'), *h[4:]))

    def test_silence_and_opinions_each_belong_to_a_single_continuous_screening(self):
        start = ('我刚和妹妹看完电影。', '她哭了，我没哭。', '刚才谁哭了？', '没哭也不代表我不喜欢啊。',
                 '我很喜欢这部电影。', '妹妹说她不太喜欢。', '她喜欢吗？', '那我呢？', '我哭了吗？', '她哭了吗？')
        self.assertIn('“你没哭”', self.cue('那我呢？', *start))
        self.assertEqual(self.turn.references.earlier_turns, [(1, False)])
        self.assertIn('“妹妹”', self.cue('我和谁一起看的？', *start, '那我呢？'))
        self.assertIn('“在呢”', self.cue('嗯。', *SITTING))
        self.assertIn('“好，回头聊”', self.cue('回头聊。', *SITTING, '嗯。', '好啦，我要走啦。'))
        self.assertNotIn('只说“在呢”', self.cue('嗯。', *SITTING, '我去吃饭。'))
        self.assertFalse(self.turn.references.earlier_turns)

    def test_waiting_for_credits_does_not_erase_ones_companion(self):
        sister = '我刚和妹妹看完电影。'
        tear = '她哭了，我没哭。'
        person = '我和谁一起看的？'
        credits = '我在等字幕走完。'
        tune = '我其实是想听完片尾曲。'
        extra = '我还在等彩蛋。'
        lights = '灯亮了，大家都走了。'
        h = (sister, tear, credits, tune, '你听得到吗？', extra)
        self.assertIn('“妹妹”', self.cue(person, *h))
        self.assertIn('“妹妹哭了”', self.cue('刚才谁哭了？', *h, person))
        self.assertIn('歌名我还不知道', self.cue('片尾曲叫什么？', *h, person))
        self.assertIn('“你刚说有彩蛋”', self.cue('有彩蛋吗？', sister, extra, '有彩蛋！', credits, person))
        self.assertIn('字幕', self.cue('我最喜欢的是片尾字幕。', sister))
        self.assertIn('灯', self.cue(lights, sister))
        self.assertIn('我在这儿陪你', self.cue('陪我坐一会儿吧。', sister, lights, '我还坐着。'))
        self.assertIn('“妹妹”', self.cue(person, sister, lights, '我还坐着。'))
        self.short()

    def test_starting_again_or_leaving_ends_the_previous_screening(self):
        h = ('我刚和妹妹看完电影。', '她哭了，我没哭。', '我在等字幕走完。', '我还在等彩蛋。', '有彩蛋！')
        for end in ('我刚看完一场电影。', '我刚和哥哥看完电影。', '我要走了。', '你会打网球吗？', '我在写剧本。'):
            self.assertNotIn('“妹妹”', self.cue('我和谁一起看的？', *h, end))
            self.assertNotIn('“妹妹哭了”', self.cue('谁哭了？', *h, end))
            self.assertNotIn('你刚说有彩蛋', self.cue('有没有彩蛋？', *h, end))
        self.assertNotIn('“你没哭”', self.cue('那我呢？', *h))
        self.assertNotIn('只说“在呢”', self.cue('嗯。', *h, '你陪我坐一会儿。', '我哭了吗？'))
        self.assertNotIn('我在这儿陪你', self.cue('你陪我坐一会儿。', '我和同学去看电影了。'))
        self.assertNotIn('你俩都没哭', self.cue('谁哭了？', '我刚和妹妹看完电影。', '还没听到片尾曲。'))

    def test_a_second_step_in_her_habit_leaves_a_trace_on_the_original_reply(self):
        own = ('你会看海报的哪里？', '我先看画面，感觉氛围对了再找片名。')
        h = (DOOR, own, *ART, *CHOSEN, '她还没到。', '右边是什么？')
        q = '刚才谁先看画面？'
        self.assertIn('“我会先看画面”', self.cue(q, *h))
        self.assertIn((2, True), self.turn.references.earlier_turns)
        self.assertNotIn('感觉氛围', str(self.packet))
        self.assertNotIn('“我会先看画面”', self.cue(q, *h, gaps=(2,)))
        self.assertFalse(self.turn.references.earlier_turns)

    def test_an_old_reply_counts_only_when_it_was_a_response_about_her_habit(self):
        direct = '谁会先看导演？'
        role = '我会先看导演的名字。'
        own = ('你喜欢看海报吗？', role)
        h = (*ART, *CHOSEN, '她还没到。', '右边是什么？')
        self.assertIn('“我会先看导演”', self.cue(direct, DOOR, own, *h))
        self.assertIn((2, True), self.turn.references.earlier_turns)
        self.assertIn('“我还不知道呢”', self.cue(direct, DOOR, (own[0], '我猜你会先看导演。'), *h))
        self.assertIn((2, False), self.turn.references.earlier_turns)
        self.assertNotIn('“我会先看导演”', self.cue(direct, DOOR, own, *h, gaps=(2,)))
        self.assertFalse(self.turn.references.earlier_turns)

    def test_no_recall_across_a_gap_a_different_request_or_unsafe_replies(self):
        def stop(history, **settings):
            self.assertNotIn('只说“妹妹”', self.cue('谁到了？', *history, **settings))
            self.assertFalse(self.turn.references.earlier_turns)
        for gap in (1, 4, 7, 11, 15):
            stop(ENTRANCE, gaps=(gap,))
        for flag in ('web_search', 'local_reference'):
            for i in (0, 2, 8, 13):
                stop(ENTRANCE, flag=(i, flag))
        stop(ENTRANCE, adjacent=False)
        stop(('我在写剧本。', *ENTRANCE))
        stop((DOOR, *CHAT, *CHAT, *ART, *CHOSEN, '她来了。'))
        for event in ('我们换个话题。', '不要再提这件事。', '帮我查一下票价。', '我刚才去买了本书。', '我去看电影啦。'):
            stop((DOOR, event, *ENTRANCE[2:]))
        for answer in ('不访问 https://example.invalid/abc', '很长' * 130):
            stop(((DOOR, answer), *ENTRANCE[1:]))
        self.assertIn('“妹妹”', self.cue('谁到了？', '我买了本书。', *ENTRANCE))
        self.assertNotIn((1, False), self.turn.references.earlier_turns)
        self.assertIn('“妹妹”', self.cue('谁到了？', DOOR, '她来了。'))
        self.short()
