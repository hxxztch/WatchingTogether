"""Check who is talking, who is listening and when it is time to answer."""
import json
import unittest

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_ideas import IDEAS, quiet_company, starts_idea
from app.ai_listening import hearing_request, listening_reply
from app.ai_providers import profile
from app.ai_song_exchange import gift_after_pick
from app.ai_song_listening import named_reply, song_chat
from app.ai_support import own_request, support_mode
from app.ai_trial import shared_history


class Exchange(unittest.TestCase):
    def cue(self, question, *prior, preview=True, adjacent=True, gaps=(), flag=None):
        prefs = Preview.current().preferences(profile({})) if preview else profile({})
        self.turn = GrowthTurn(question, prefs, previous_adjacent=adjacent)
        history = shared_history([p if isinstance(p, tuple) else (p, '我上次还在海底捉过萤火虫。') for p in prior])
        if flag:
            history[2 * flag[0] + 1][flag[1]] = True
        history.append(dict(role='user', content=question))
        original = [dict(row) for row in history]
        self.packet = messages_for(history, dict(prefs, _growth=self.turn, _turn_gaps=gaps))
        self.assertEqual(history, original)
        return self.packet[-1]['content'].partition('\n')[2]

    def short(self, count=3):
        self.assertEqual(len(self.packet), count)
        self.assertNotIn('捉过萤火虫', str(self.packet))
        self.assertFalse(self.turn.ask or self.turn.proposals or self.turn.references.earlier_turns)

    def data(self):
        self.short(4)
        self.assertEqual(self.packet[-2]['role'], 'user')
        label, payload = self.packet[-2]['content'].split('\n', 1)
        self.assertIn('数据', label)
        return json.loads(payload)


class SongChatTests(Exchange):
    listening = '我听《Remember》时常常忘记接着做手里的事。'
    slow = '有一段旋律我跟着哼的时候总会慢半拍。'
    like = '对，听起来居然也不错。'
    special = '别的歌我可不敢这么唱。'
    ask = '你有没有特别偏心的歌？'
    name = '那我偏偏还想听你说它的名字。'
    just = '光说歌名就行。'
    giver = '当初写给你的是谁呀？'
    me = '那个人是我吗？'
    choice = (ask, '我偏心《Remember》。')
    first = (name, '《Remember》。')
    second = (just, '《Remember》')
    before = (listening, slow, like, special, choice, first, second)

    def test_a_title_is_not_an_invitation_to_tell_a_story(self):
        for preview in (True, False):
            for q in (self.ask, '你最喜欢哪首歌？', '小八，哪首歌你最偏爱？'):
                self.assertIn('私心', self.cue(q, preview=preview))
                self.short()
            for previous, q in (([self.choice], self.name), ([self.choice, self.first], self.just),
                                ([self.choice], '它叫什么名字？')):
                cue = self.cue(q, *previous, preview=preview)
                self.assertIn('他只想听歌名', cue)
                self.assertNotIn('讲一件', cue)
                self.assertEqual(self.data(), {'上句歌名': 'Remember'})
                self.assertNotIn('听众亲口', self.packet[-2]['content'])

    def test_the_only_thing_we_can_restate_is_what_she_actually_named(self):
        answer = '我选《纸飞机》。我上次还在海底捉过萤火虫。'
        self.cue(self.name, (self.ask, answer))
        self.assertEqual(self.data(), {'上句歌名': '纸飞机'})
        self.assertNotIn('纸飞机', self.packet[0]['content'])
        self.assertNotIn('纸飞机', self.packet[-1]['content'])
        for r in ('我还没选。', '我不喜欢《纸飞机》。', '你喜欢《晚风》？', '《甲》还是《乙》？',
                  '不如留给你选《纸飞机》', '《春天》还是没想好。', '《名字\n分两行》', '《甲》《乙》《甲》'):
            self.assertFalse(named_reply(r), r)
        for other in ('这张照片怎么取名？', '我最喜欢哪首歌？', '你有没有偏心的电影？', '先聊点别的。'):
            self.assertNotIn('只读回', self.cue(self.just, (other, answer)))

    def test_the_song_must_be_named_by_the_listener_for_a_story(self):
        for preview in (True, False):
            self.assertIn('为你写歌', self.cue(self.giver, *self.before, preview=preview))
            self.short()
            self.assertIn('Remember与彩叶的歌', self.turn.references.knowledge)
            self.assertIn('当年给你写歌', self.cue(self.me, *self.before, self.giver, preview=preview))
            self.short()
        for start in ('你喜欢月亮吗？', '我自己写了一首《Remember》。', '我听的是《Remember Me》。',
                      '室友唱了《Remember》。', '我不想听《Remember》了。', '听听《纸飞机》和《Remember》。'):
            self.assertNotIn('为你写歌', self.cue(self.giver, start, *self.before[1:]), start)
        for alternate in ((self.ask, '《晚风》。'), (self.name, '你是说《Remember》吗？'),
                          ('后来我去超市了。', '那你买了什么？')):
            self.assertNotIn('为你写歌', self.cue(self.giver, *self.before, alternate))
        self.assertFalse(gift_after_pick(self.giver, [self.listening], []))
        for question in ('那个人是我吗？', '网上查查是谁写的。', '是我朋友写的吗？', '她问“当初写给你的是谁？”'):
            self.assertFalse(gift_after_pick(question, [self.listening], ['嗯']))

    def test_another_person_or_a_negation_cannot_supply_her_choice(self):
        for reply in ('我只知道你朋友喜欢《纸飞机》。', '我没想好，先听《纸飞机》吧。',
                      '“我选《纸飞机》”是同桌说的。', '我不太想听《纸飞机》。',
                      '我还没决定是不是选《Remember》。', '我同桌说她选《Remember》。',
                      '《Remember》是你挑的。', '她选了《纸飞机》。'):
            self.assertFalse(named_reply(reply), reply)
            self.assertNotIn('只读回', self.cue(self.just, (self.ask, reply)))
        for reply in ('《你不知道的事》', '我喜欢《我不喜欢下雨》。', '我偏爱《你喜欢的歌》。'):
            self.assertTrue(named_reply(reply), reply)

    def test_singing_along_is_not_a_request_to_do_something_else(self):
        for line in ('我跟着你哼的时候就会慢半拍。', '我跟着哼慢了半拍。'):
            self.assertIn('慢半拍', self.cue(line, '我在听你的歌。'))
            self.assertNotIn('慢半拍', self.cue(line, '我刚写了一首新歌，叫《Remember》。'))
        for q in ('我跟着你哼了。', '我可以跟你一起拍手吗？', '我可以跟着他哼吗？',
                  '要不要我帮你唱？', '我想跟唱，但是跟不上。'):
            self.assertFalse(song_chat(q, [self.listening], '')[0], q)

    def test_a_detour_cannot_cross_a_change_of_subject_or_an_implicit_title(self):
        questions = (self.listening, self.ask, self.just)
        for chosen in ('我同学偏爱《Remember》。', '我也不知道你想不想听《Remember》。', '《纸飞机》'):
            self.assertFalse(gift_after_pick(self.giver, questions, ('嗯。', chosen, '《Remember》')), chosen)
        for initial in ('我写了一首新歌《Remember》。', '我在听室友唱《Remember》。',
                        '我也写了首叫《Remember》的歌。', '有人说“我在听《Remember》”。'):
            self.assertFalse(gift_after_pick(self.giver, [initial, self.ask], ['好。', '《Remember》']), initial)
        self.assertEqual(gift_after_pick('最早是谁写给你的？', questions, ('嗯。', '我选《Remember》。', '《Remember》')), 'giver')

    def test_do_not_bridge_a_break_in_visible_dialogue(self):
        for boundary in (dict(adjacent=False), dict(flag=(0, 'web_search')), dict(gaps=(1,)),
                         dict(flag=(0, 'local_reference'))):
            self.assertNotIn('只读回', self.cue(self.name, self.choice, **boundary))
            self.assertNotIn('为你写歌', self.cue(self.giver, *self.before, **boundary))
        self.assertNotIn('为你写歌', self.cue(self.giver, *self.before, gaps=(4,)))
        self.assertNotIn('当年给你写歌', self.cue(self.me, *self.before, self.giver, gaps=(7,)))

    def test_experiments_with_the_rhythm_belong_to_the_listener(self):
        self.assertIn('慢半拍', self.cue(self.slow, self.listening))
        self.short()
        self.assertIn('节奏', self.cue(self.like, self.listening, self.slow))
        self.assertIn('跟唱的方式', self.cue(self.special, self.listening, self.slow, self.like))
        self.assertEqual(self.data(), {'听众刚说的唱法': '跟着哼时慢半拍'})
        for not_her_song in ('我也写了一首《Remember》。', '朋友在唱你的歌。', '这首是《Remember Me》。',
                             '我把你的歌和《回来》放在一起听。', '我骑车回家。'):
            self.assertFalse(song_chat(self.slow, [not_her_song], '')[0])
            self.assertFalse(song_chat(self.special, [not_her_song, self.slow, self.like], '')[0])
        self.assertFalse(song_chat(self.special, [self.slow, self.like], '')[0])
        self.assertNotIn('跟唱的方式', self.cue(self.special, self.listening, self.slow, self.like, gaps=(1,)))

    def test_a_new_listener_is_welcome_to_hum_along(self):
        audience = '我就是现在听你唱的一个普通听众。'
        join = '所以我也可以跟着哼吗？'
        self.assertIn('听你唱歌', self.cue(audience))
        self.assertIn('一起哼', self.cue(join, audience))
        self.assertIn('下次', self.cue('下次我试着跟上你。', audience, join))
        self.short()
        for question in ('她也可以跟着哼吗？', '我不想跟你一起唱。', '我跟着哼总是走调。', '我能跟着你走吗？',
                         '他问“我能跟着哼吗？”。', '下次我试着跟上你。'):
            self.assertFalse(song_chat(question, [audience], '')[0])
        self.assertFalse(song_chat(join, ['我在听同桌唱歌。'], '')[0])


class ListeningTests(Exchange):
    tell = '有件事想跟你讲。'
    hesitate = '等一下，我还没想好怎么说。'
    hold = '我想从头慢慢说，可以先别打断我吗？'
    start = '我今天把准备了一周的节目演完了。'
    fragment = '结果下台的时候。'
    sight = '我看见我妈站在门口。'
    news = '她请假来看我了。'
    finish = '好啦，我说完啦。'
    ask = '这回换我听听你怎么想。'
    told = (hold, start, fragment, '嗯……', sight, news)

    def test_openers_do_not_become_a_new_anecdote(self):
        for q in ('小八，在不在呀。', '在吗？', '八千代在吗'):
            self.assertIn('想确认你在不在', self.cue(q))
            self.short()
        for q in (self.tell, '我有句话想跟你说。', '小八，有个问题想问你。'):
            self.assertIn('有话想跟你说', self.cue(q))
            self.short()
        for q in ('我妈还在吗？', '问问小八在不在。', '在吗？我想跟你说一件事。', '月读还在吗？'):
            self.assertNotIn('想确认你在不在', self.cue(q))
        for q in ('他问我“有件事想跟你说”。', '如果我有问题想问你怎么办？', '我有个问题想问你，彩叶是谁？'):
            self.assertFalse(hearing_request(q))

    def test_ellipsis_and_uncertainty_only_borrow_an_explicit_pause(self):
        self.assertIn('还在找词', self.cue(self.hesitate, self.tell))
        for dots in ('……', '...', '嗯……', '唔…'):
            self.assertIn('安静了一会儿', self.cue(dots, self.hesitate))
            self.short()
        for before in ('我同桌没想好怎么说。', '她说“我还没想好怎么说”。', '我还没想好怎么办。', '我也想听个故事。'):
            self.assertNotIn('安静了一会儿', self.cue('……', before))
        self.assertNotIn('安静了一会儿', self.cue('嗯？', self.hesitate))
        self.assertNotIn('安静了一会儿', self.cue('……', self.hesitate, adjacent=False))
        self.assertIn('主动来商量', self.cue('我还没想好怎么办，给我点建议吧。', self.hesitate))

    def test_hold_the_floor_across_a_fragment_then_release_it(self):
        for preview in (True, False):
            self.assertIn('让他接着讲', self.cue(self.hold, preview=preview))
            self.assertIn('不想打岔', self.cue(self.start, self.hold, preview=preview))
            self.assertIn('还没讲完', self.cue(self.fragment, self.hold, self.start, preview=preview))
            self.assertIn('正在停顿', self.cue('嗯……', *self.told[:3], preview=preview))
            self.assertIn('你在听', self.cue(self.news, *self.told[:-1], preview=preview))
            self.short()
            self.assertIn('他讲完了', self.cue(self.finish, *self.told, preview=preview))
            self.short()
            self.assertIn('他自己的事', self.cue(self.ask, *self.told, self.finish, preview=preview))
            self.assertEqual(self.data(), {'他刚讲的事': ['你看见你妈站在门口。', '她请假来看你了。']})
            self.assertNotIn('请假来看', self.packet[0]['content'])
            self.assertNotIn('请假来看', self.packet[-1]['content'])
            self.assertFalse(self.turn.references.knowledge)

    def test_a_request_for_a_reaction_can_itself_end_the_pause(self):
        story = ('先听我说完。', '我在台上讲了五分钟。', '下台后我看见老师站在门口。')
        for q in ('你怎么看？', '我说完了，你觉得呢？', '我说完了 你觉得呢', '我讲完了你怎么看？',
                  '好啦，我讲完了。听听你的想法。', '这次想听听你的想法。'):
            self.assertIn('他自己的事', self.cue(q, *story), q)
            self.assertEqual(self.data()['他刚讲的事'][-1], '下台后你看见老师站在门口。')
        for q in ('你会怎么办？', '你觉得我该怎么办？', '再帮我想个办法。', '那她还想来吗？',
                  '我讲完了吗？', '帮我翻译“我讲完了”。'):
            self.assertEqual(listening_reply(q, story), ('', {}), q)
        # This is an event in the story, not a handoff to Yachiyo.
        self.assertIn('还没说完', listening_reply('我说完她就走了。', story)[0])
        self.assertIn('他自己的事', listening_reply('你怎么看？', [*story, '我说完她就走了。'])[0])
        self.assertNotIn('不想打岔', self.cue(self.start, *self.told, self.finish))

    def test_reported_interruptions_and_negated_or_future_requests(self):
        for q in ('我还没说完，她就走了。', '我还没说完就被打断了。', '我还没讲完被老师打断了。',
                  '不是要你听我说完。', '我没让你听我说完。', '谢谢你听我说完。', '听我说完我就去吃饭。',
                  '同桌说你先听我说完。', '他说“别打断我”。', '她问“能不能让我说完”。'):
            self.assertNotEqual('wait', support_mode(own_request(q)), q)
            self.assertFalse(hearing_request(q))
            self.assertFalse(listening_reply(self.start, [q])[0])
        for q in ('以后每次都听我说完。', '先让我讲完。算了，你有什么建议？',
                  '下次聊天别打断我。', '“你还没听我说完”怎么翻译？'):
            self.assertFalse(hearing_request(q), q)
        for q in (self.hold, '我还没讲完。', '先让我把话说完。', '你能不能别打断我？', '听我说完再给建议。'):
            self.assertIn('让他接着讲', hearing_request(q), q)

    def test_no_rephrasing_quotes_or_old_or_ambiguous_first_person(self):
        for end in ('我们先一起回家了。', '朋友说“我在门口等你”。', '看《我在门口》了。',
                    '我在学自我介绍。', '刚才说到哪儿了？', '不用再说了。', '请你帮我想想。'):
            self.assertFalse(listening_reply(self.ask, [self.hold, self.start, end])[1], end)
        for boundary in (dict(adjacent=False), dict(flag=(1, 'web_search')), dict(gaps=(2,)),
                         dict(gaps=(6,)), dict(flag=(4, 'local_reference'))):
            self.assertNotIn('他刚讲的事', str(self.cue(self.ask, *self.told, self.finish, **boundary)))
            self.assertNotIn('他刚讲的事', str(self.packet))
        for middle in ('改天再说吧。', '先不说这个了。', '你最喜欢哪首歌？', '给我出个主意吧。', self.finish):
            self.assertFalse(listening_reply(self.ask, [self.hold, middle, self.sight])[0], middle)
        self.assertFalse(listening_reply(self.ask, [self.hold] + [self.start] * 8)[0])

    def test_when_the_speaker_reveals_the_punchline(self):
        before = ('你先别猜，让我讲完。', '有个小朋友在学鸽子走路。', '一开始只有他一个。', '后来旁边有个人也跟着走了起来。')
        self.assertIn('他揭晓了', self.cue('那个人就是我。', *before))
        self.short()
        self.assertNotIn('他揭晓了', self.cue('那个人就是我。', before[-1]))
        self.assertNotIn('他揭晓了', self.cue('那个人就是我？', *before))
        self.assertNotIn('他还没说完', self.cue('我可没有想到。', *before, '那个人就是我。'))

    def test_the_listener_does_not_rejoin_every_pause_with_the_same_sound(self):
        self.assertIn('不想打岔', self.cue(self.start, self.hold))
        paused = (self.fragment, '嗯。')
        self.assertIn('安静地说你在', self.cue('嗯……', self.hold, self.start, paused))
        self.assertIn('一个轻轻的语气词', self.cue('嗯……', self.hold, self.start, (self.fragment, '在呢。')))
        self.assertIn('只说你愿意等', self.cue(self.news, self.hold, self.start, (self.sight, '嗯，我在听。')))
        self.assertNotIn('只说你愿意等', self.cue(self.news, self.hold, self.start, (self.sight, '请你慢慢说。')))
        self.assertNotIn('只说你愿意等', self.cue(self.news, (self.sight, '嗯，我在听。')))

    def test_requests_for_the_floor_are_not_reports_or_partial_instructions(self):
        for q in ('昨天你听我说完了。', '我想谢谢你听我说完。', '你喜欢听我讲完吗？', '先听我说完整个故事的人是爷爷。',
                  '没人让我说完。', '我问她能不能让我讲完。', '我先听我妈妈讲完。', '我还没说完这句话她就走了。',
                  '先听我说完这首歌的歌名是什么？', '先听我说完。我要去睡了。', '如果你先听我说完就好了。',
                  '她说先听我说完。', '你先听我讲完是什么意思？', '我没说完的那段是台词。', '我很想听我说完时的掌声。'):
            self.assertFalse(hearing_request(q), q)
            self.assertFalse(listening_reply(self.start, [q])[0], q)
        for q in ('你先听我讲完，别给建议。', '就听我说，好吗？', '我还没有说完。', '可以先让我讲完吗？',
                  '等我说完再给建议。', '先别打断我。', '先让我说完，好不好？', '听我慢慢讲完，好吗？'):
            self.assertIn('让他接着讲', hearing_request(q), q)
            self.assertIn('不想打岔', listening_reply(self.start, [q])[0], q)

    def test_avoids_reinterpreting_special_uses_of_first_person(self):
        for q in ('她跟我说我赢了。', '灯上写着我想你了。', '他们演完了《我》。',
                  '我在学自我介绍。', '我问他是不是我迟到了。', '我说我不讲了。', '我同学又喊我一声我哥。'):
            self.assertFalse(listening_reply(self.ask, [self.hold, q])[1], q)
        self.cue(self.ask, self.hold, '朋友给我带了花。')
        self.assertEqual(self.data(), {'他刚讲的事': ['朋友给你带了花。']})

    def test_opening_a_funny_story_is_not_the_punchline(self):
        for q in ('我刚刚在楼下碰见一件特别好笑的事。', '刚才碰到件好玩的事。',
                  '我有一件挺有趣的事情想跟你讲。', '我今天遇到了一件很好笑的事。'):
            self.assertIn('还没讲呢', self.cue(q), q)
            self.short()
        for q in ('你觉得我碰见这件事很好笑吗？', '我遇到一件不好笑的事。', '我遇到一件好笑的事，原来是我忘了拿钥匙。',
                  '我觉得这件事情好笑吗？', '他在楼下碰到一件有趣的事。', '昨天我摔倒了，一点也不好笑。'):
            self.assertNotIn('还没讲呢', self.cue(q), q)

    def test_playful_challenge_and_a_whisper_are_not_witness_accounts(self):
        for q in ('那你觉得咱俩谁学得更像？', '你说我们俩谁模仿得像？', '咱们俩谁学得像？'):
            self.assertIn('比过才知道', self.cue(q), q)
            self.short()
        for q in ('悄悄告诉你，我学到一半就笑场了。', '我讲到一半笑场了。', '其实我自己唱到一半就笑场了。'):
            self.assertIn('半途笑场', self.cue(q), q)
            self.short()
        for q in ('这事咱俩知道就好。', '这件事只有你和我知道就行。', '这事就我们俩知道，好吗？'):
            self.assertIn('请你保密', self.cue(q, '我讲到一半就笑场了。'), q)
            self.short()
        for q in ('我和朋友谁学得更像？', '我们俩谁学得更好？', '她说“悄悄告诉你，我学到一半就笑场了”。',
                  '我什么时候笑场了？', '我忍住了，没有笑场。', '这事你知道就好。', '咱俩知道这事吗？',
                  '我们俩知道就好，还要查查出处。', '只有你和我知道结果是什么。'):
            cue = self.cue(q)
            for marker in ('比过才知道', '半途笑场', '请你保密'):
                self.assertNotIn(marker, cue, q)


class QuietThenTalkTests(Exchange):
    rest = '什么都不想干，就想待会儿。'
    leave = '不用给我找事情做。'
    here = '你在就好。'
    active = '这次你主动说点什么吧。'
    choose = '别问我想聊什么，你来挑。'
    why = '你怎么想到这个的？'
    music = '我想拿两个杯子敲敲看。'
    film = '我想给电影里那个配角多加一个镜头。'

    def test_take_a_break_without_making_up_a_shared_memory(self):
        for q in ('你有没有也会想偷懒的时候？', '你偶尔也想偷懒吗？', '你有时候会不会想偷懒？'):
            self.assertIn('偶尔也想偷懒', self.cue(q), q)
            self.short()
        for q in ('我今天就想偷懒。', '我也想偷个懒。'):
            self.assertIn('陪他偷个懒', self.cue(q), q)
        for q in ('她今天就想偷懒。', '你是不是又偷懒了？', '我今天不想偷懒。', '你偷懒的时候我该怎么办？',
                  '你刚才跟谁在偷懒？', '我今天想偷懒，可以吗？', '我朋友问你偶尔也想偷懒吗？'):
            self.assertFalse(quiet_company(q, []), q)

    def test_presence_is_not_a_request_for_an_activity(self):
        for preview in (False, True):
            self.assertIn('只想安静', self.cue(self.rest, preview=preview))
            self.assertIn('他不想做事', self.cue(self.leave, self.rest, preview=preview))
            self.assertIn('还在', self.cue(self.here, self.rest, self.leave, '嗯。', preview=preview))
            self.assertIn('安静下来', self.cue('……', self.here, preview=preview))
            self.short()
        for q in ('我不想干了。', '我什么都不想干，我很痛苦。', '你在就好吗？', '我一个人待着就好。',
                  '不用你管，我在找事做。', '不用给我找事情做，你有什么想法？', '她说“你在就好”。'):
            self.assertFalse(quiet_company(q, [self.here]), q)
        for prev in ('今天的作业写完了。', '明天见。', '她说你在就好。'):
            self.assertFalse(quiet_company('……', [prev]), prev)
        self.assertNotIn('安静下来', self.cue('……', self.here, gaps=(1,)))
        self.assertNotIn('安静下来', self.cue('……', self.here, adjacent=False))

    def test_an_invitation_to_lead_can_end_the_quiet(self):
        for q in (self.active, self.choose, '轮到你主动聊点什么了。', '你挑个话题吧。', '这次你来开个头。'):
            self.assertIn('只说这一件事', self.cue(q, self.rest, self.here), q)
            self.short()
        self.assertIn('由你开头', self.cue('你开个头吧。'))
        self.assertIn('他不想做事。你愿意陪他安静待着', self.cue('别替我找事儿做。'))
        for q in ('你先说。', '假如让你先说呢？', '她说“这次你主动说点什么吧”。',
                  '你来挑。', '这次你来挑电影。', '这次你先说歌名。', '先别问我要聊什么。'):
            self.assertFalse(starts_idea(q, ['我们轮流说一个字。']), q)

    def test_let_her_expand_the_proposal_she_just_made(self):
        start = (self.active, self.music)
        self.assertIn(IDEAS['配乐'].detail, self.cue(self.choose, start))
        self.short()
        for q in (self.why, '那你是怎么想到这个主意的？', '怎么会想到这件事？'):
            self.assertIn(IDEAS['配乐'].why, self.cue(q, start), q)
            self.assertIn(IDEAS['电影'].why, self.cue(q, start, (self.choose, self.film)), q)
        for options in ({'adjacent': False}, {'flag': (0, 'web_search')}, {'flag': (0, 'local_reference')}, {'gaps': (1,)}):
            self.assertNotIn(IDEAS['配乐'].why, self.cue(self.why, start, **options))
        for reply in ('我想敲杯子，也想给配角加一个镜头。', '我不想敲杯子。', '我想听你敲杯子。', '她想敲杯子。'):
            self.assertNotIn(IDEAS['配乐'].why, self.cue(self.why, (self.active, reply)), reply)
        self.assertNotIn(IDEAS['配乐'].why, self.cue(self.why, start, '今天老师没来。'))
        self.assertNotIn(IDEAS['配乐'].why, self.cue(self.why, start, (self.choose, '没想好。')))

    def test_a_shortened_detail_still_needs_the_same_topic(self):
        start = (self.active, '我想给小拇指折一顶小帽子。')
        detail = (self.choose, '我想先折一顶戴在指尖的，再给小拇指折一顶更小的。')
        self.assertIn(IDEAS['制作'].why, self.cue(self.why, start, detail))
        self.assertNotIn(IDEAS['制作'].why, self.cue(self.why, (self.active, self.music), detail))
        self.assertNotIn(IDEAS['制作'].why, self.cue(self.why, detail))
        self.assertNotIn(IDEAS['制作'].why, self.cue(self.why, start, detail, gaps=(1,)))
        self.assertNotIn(IDEAS['制作'].why, self.cue(self.why, start, (self.choose, '我想用手指弹琴。')))
        self.assertNotIn(IDEAS['制作'].why, self.cue(self.why, start, (self.choose, '我想给小拇指折一顶，但没想好。')))
