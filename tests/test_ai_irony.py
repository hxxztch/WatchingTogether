"""Synthetic chat turns. Nothing is sent to a provider or saved outside a temporary notebook."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.ai_assistant import messages_for
from app.ai_growth import GrowthTurn
from app.ai_learning import proposals_for, recall
from app.ai_memory_store import MemoryStore
from app.ai_social import social_turn
from app.ai_trial import shared_history


class ToneTests(unittest.TestCase):
    def setUp(self):
        space = TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.store = MemoryStore(Path(space.name) / 'tone.db', codec=lambda data, *, encrypt=False: data)

    def packet(self, text, prior=(), *, provider='deepseek', mode='auto', gaps=(), **links):
        settings = dict(provider=provider, model='example', api_key='', endpoint='', learning_mode=mode,
                        author_notes=False, _turn_gaps=frozenset(gaps))
        growth = GrowthTurn(text, settings, store=self.store, **links)
        request = messages_for(shared_history(prior) + [dict(role='user', content=text)], dict(settings, _growth=growth))
        self.assertIn(json.dumps(text, ensure_ascii=False), request[-1]['content'])
        return growth, request

    def test_relief_and_hurt_after_the_same_compliment(self):
        for end in ('坏心情都没了', '难过一下就没了', '刚才的紧张全没了', '我都把烦心事忘了', '我现在不生气了'):
            with self.subTest(end=end):
                turn, request = self.packet('小八，你可真会安慰，' + end + '。')
                self.assertEqual(turn.references.outlook, '心情轻了一点')
                self.assertNotIn('说反话', request[-1]['content'])
                self.assertFalse(turn.proposals)
        for end in ('我更难过了', '我反倒更委屈了', '现在心情更糟了', '更想哭了'):
            with self.subTest(end=end):
                turn, request = self.packet('小八你可真会安慰' + end)
                self.assertEqual(turn.references.outlook, '话里的反差')
                self.assertIn('说反话', request[-1]['content'])
                self.assertFalse(turn.proposals)

    def test_the_outcome_and_the_speaker_matter(self):
        for line in ('你真厉害，差点就把歌词忘了。', '真谢谢你，差点迟到，还好你提醒我。',
                     '你真会安慰，我没有更难过。', '我真是个天才，还好没把自己的歌删了。'):
            with self.subTest(line=line):
                note = social_turn(line)
                self.assertNotEqual(note.scene if note else '', '话里的反差')
        for line in ('你真厉害，等我回来噪声已经没了。', '你真厉害，只剩的那张票也没了。'):
            note = social_turn(line)
            self.assertEqual(note.scene, '少了什么')
        note = social_turn('我可真是个天才，一不小心把自己写的歌删了。')
        self.assertIn('自嘲', note.cue)
        for line in ('这句台词怎么说才像反话？', '帮我翻译“真是谢谢你了”', '我在听《真是谢谢你了》。',
                     '我同事说：“你可真会安慰，我更难过了。”', '你可真会安慰，别逗我了。'):
            self.assertIsNone(social_turn(line), line)

    def test_short_thanks_do_not_decide_the_feeling_for_the_speaker(self):
        for earlier in (('我还不能知道结局。', '啊，我刚才好像说漏嘴了。'),
                        ('这道题我想自己做。', '好，小八把答案藏起来啦。')):
            turn, request = self.packet('我真是谢谢你了。', (earlier,))
            self.assertEqual(turn.references.outlook, '这一声谢谢')
            self.assertIn('刚才', request[-1]['content'])
            self.assertIn(earlier[1], str(request))
        self.assertNotEqual(self.packet('谢谢你。')[0].references.outlook, '这一声谢谢')
        self.assertIn('来由还不知道', self.packet('我真是谢谢你了。')[1][-1]['content'])
        turn, packet = self.packet('我真是谢谢你了。', (earlier,), gaps=(1,))
        self.assertNotIn('你刚才那句话', packet[-1]['content'])

    def test_doubt_attaches_to_one_taste_only(self):
        for aside in ('你信吗？', '呵呵。', '你说是吧？', '谁信啊！', '真的，谁不爱加班呢？', '（狗头）'):
            with self.subTest(aside=aside):
                data = proposals_for('我喜欢松饼，我最喜欢加班了，' + aside)
                self.assertEqual([(r.key, r.state) for r in data], [('taste/松饼', 'active'), ('taste/加班', 'pending')])
                self.assertEqual(data[-1].text, '我最喜欢加班了')
        mixed = proposals_for('我最喜欢加班了，呵呵，我喜欢吃松饼。')
        self.assertEqual([(r.key, r.state) for r in mixed], [('taste/加班', 'pending'), ('taste/松饼', 'active')])
        for line in ('我最喜欢加班了呵呵我还喜欢松饼', '我最喜欢加班了（狗头保命）', '我最喜欢加班了呵呵', '我最喜欢加班了（狗头）', '我最喜欢加班了。呵呵。',
                     '呵呵，我最喜欢加班了。', '我最喜欢加班了 你信吗', '我最喜欢加班了\n你信吗？'):
            with self.subTest(line=line):
                self.assertTrue(all(x.state == 'pending' and x.key == 'taste/加班' for x in proposals_for(line)))

    def test_an_explicit_restart_without_a_comma_is_not_one_long_object(self):
        for sep in ('', ' ', '。', '，', '\n'):
            for pause in ('', ' ', '，'):
                text = '我喜欢松饼' + sep + '我最喜欢加班了' + pause + '你信吗？'
                with self.subTest(text=text):
                    turn, _ = self.packet(text)
                    self.assertEqual([(r.key, r.state) for r in turn.proposals],
                                     [('taste/松饼', 'active'), ('taste/加班', 'pending')])
                    self.assertEqual(turn.proposals[1].text, '我最喜欢加班了')
                    self.assertEqual(turn.references.outlook, '听完后半句')
        for line in ('我喜欢松饼我讨厌芥末', '我喜欢松饼 我讨厌芥末'):
            self.assertEqual([(x.key, x.state) for x in proposals_for(line)],
                             [('taste/松饼', 'active'), ('taste/芥末', 'active')])
        title = '我喜欢看《我喜欢松饼我讨厌芥末》'
        self.assertEqual([r.text for r in proposals_for(title)], [title])
        for line in ('我喜欢我喜欢的人', '我喜欢把我喜欢的歌唱给你听', '我喜欢朋友问我喜欢什么',
                     '我喜欢听她说我喜欢加班', '歌词里写的是我喜欢松饼我讨厌芥末'):
            self.assertFalse(any(r.text == '我喜欢加班' or r.key == 'taste/芥末' for r in proposals_for(line)))
        for line in ('我喜欢听主持人说我喜欢加班', '我喜欢我喜欢的东西', '我喜欢那句我喜欢你'):
            self.assertFalse(proposals_for(line), line)
        for line in ('我喜欢吃芥末你信吗', '我喜欢吃芥末你信吗？', '我喜欢吃芥末 你信吗？'):
            one, = proposals_for(line)
            self.assertEqual((one.key, one.state), ('taste/芥末', 'pending'))

    def test_a_question_has_not_confirmed_relief(self):
        for line in ('你真会安慰，我的坏心情没了吗？', '你真会安慰，我的坏心情都没了才怪。',
                     '你以为你真会安慰，我的烦恼就没了？', '你可真会安慰，难道我就不生气了？'):
            self.assertNotEqual(self.packet(line)[0].references.outlook, '心情轻了一点')

    def test_taking_a_claim_back_cannot_nominate_it_again(self):
        for suffix in ('，我自己都不信。', '，其实我一点也不想。', '（并不）', '，才怪。', '，我在说反话。'):
            with self.subTest(suffix=suffix):
                turn, request = self.packet('我最喜欢加班了' + suffix)
                self.assertFalse(turn.ask)
                self.assertFalse(turn.proposals)
                turn.receive('咦？\n<yachiyo_note>{"kind":"preference","quote":"我最喜欢加班了"}</yachiyo_note>')
                self.assertFalse(turn.commit())

    def test_truth_is_not_decided_by_the_activity_or_a_title(self):
        for text, subject in (('我喜欢加班，我是认真的。', '加班'), ('我喜欢加班，你呢？', '加班'),
                              ('我喜欢吃香菜，谁不爱松饼呢？', '香菜'), ('我喜欢喝咖啡，呵呵是我的猫。', '咖啡'),
                              ('我喜欢听《你信吗》', '你信吗'), ('我喜欢听《呵呵》', '呵呵'), ('我喜欢听《才怪》', '才怪')):
            with self.subTest(text=text):
                self.assertEqual([(r.key, r.state) for r in proposals_for(text)], [('taste/' + subject, 'active')])
        for text in ('他最喜欢加班了，你信吗？', '别记，我最喜欢加班了，呵呵。', '歌名是《我最喜欢加班了，呵呵》'):
            self.assertFalse(proposals_for(text))

    def test_pending_taste_is_not_recalled_until_confirmed_across_profiles(self):
        line = '我最喜欢吃芥末了，你信吗？'
        turn, request = self.packet(line, provider='qwen')
        self.assertEqual(turn.references.outlook, '听完后半句')
        self.assertNotIn('<yachiyo_note>', request[-1]['content'])
        saved, = turn.commit()
        self.assertEqual((saved.key, saved.state, saved.origin), ('taste/芥末', 'pending', 'tone'))
        check = '你还记得我喜欢吃什么吗？'
        self.assertFalse(recall(self.store.records(), check))
        self.assertNotIn('我最喜欢吃芥末了', str(self.packet(check)[1]))
        self.store.change(saved, 'accept')
        self.assertTrue(recall(self.store.records(), check))
        self.assertIn('我最喜欢吃芥末了', str(self.packet(check)[1]))

    def test_a_joke_does_not_replace_a_confirmed_preference(self):
        before, = self.packet('我讨厌吃芥末。')[0].commit()
        pending, = self.packet('我最喜欢吃芥末了，呵呵。')[0].commit()
        self.assertEqual(pending.state, 'pending')
        self.assertIn(before, self.store.records())
        self.store.change(pending, 'delete')
        self.assertEqual(self.store.records(), [before])

    def stated(self, text):
        turn, _ = self.packet(text, provider='qwen')
        saved, = turn.commit()
        self.assertEqual(turn.references.taste_version, saved.version)
        return saved, ((text, '诶，小八还真没想到呢。'),)

    def test_take_back_a_fresh_taste_only_after_the_reply_is_accepted(self):
        first, pair = self.stated('我很喜欢吃芥末。')
        check = '你还记得我喜欢吃什么吗？'
        for msg in ('我刚才说的是反话。', '刚才我在开玩笑', '刚刚是我说反话啦', '我上一句是在开玩笑。',
                    '刚才那句是反话。', '我上一句说的是反话。', '小八，我刚才在开玩笑啦！', '上一句，我开玩笑的啦。',
                    '我刚才只是开个玩笑呀。', '刚才我就是开了个玩笑', '我刚刚那句话是逗你玩的。'):
            with self.subTest(msg=msg):
                turn, request = self.packet(msg, pair, previous_taste=first.version)
                self.assertEqual(turn.references.outlook, '刚才是玩笑')
                self.assertFalse(turn.ask or turn.references.memories)
                self.assertNotIn(first.version, str(request))
                self.assertNotIn(first.text, str(request[:-3]))
                pending, = turn.proposals
                self.assertEqual((pending.origin, pending.targets, pending.state, pending.enabled),
                                 ('dispute', first.version, 'pending', False))
                self.assertIn('相反', request[-1]['content'])
                self.assertIn(first.text, str(self.packet(check)[1]))
        pending, = turn.commit()
        self.assertFalse(recall(self.store.records(), check))
        self.assertNotIn(first.text, str(self.packet(check, provider='qwen')[1]))
        self.store.change(pending, 'delete')
        self.assertEqual(self.store.records(), [first])
        self.assertIn(first.text, str(self.packet(check)[1]))

    def test_calling_her_first_preserves_the_original_claim(self):
        first, pair = self.stated('小八，我喜欢喝柠檬茶。')
        turn, _ = self.packet('八千代，我刚才开玩笑的。', pair, previous_taste=first.version)
        dispute, = turn.commit()
        self.assertEqual(dispute.targets, first.version)
        self.assertTrue(dispute.text.startswith(first.text + '\n'))

    def test_only_the_named_work_pauses_and_can_be_retired(self):
        drink, _ = self.stated('我喜欢喝咖啡。')
        work, pair = self.stated('我喜欢听《咖啡》。')
        msg = '我刚才那句是反话。'
        turn, _ = self.packet(msg, pair, previous_taste=work.version)
        pending, = turn.commit()
        self.assertEqual(pending.subject, work.subject)
        self.assertNotEqual(drink.subject, work.subject)
        self.assertIn(msg, pending.text)
        self.store.change(pending, 'retire')
        self.assertIn(drink, self.store.records())
        old, = [r for r in self.store.records() if r.state == 'replaced']
        self.assertEqual(old.text, work.text)

    def test_no_automatic_change_for_a_guess_or_a_different_speaker(self):
        first, pair = self.stated('我最喜欢加班了。')
        for message in ('才怪', '哈哈', '呵呵', '你信吗？', '我开玩笑的啦', '你刚才说的是反话？', '我刚才说的是反话吗？',
                        '他刚才说的是反话。', '我上一句没有说反话。', '我刚才说的可不是反话。', '我刚才说的是反话？',
                        '请翻译「我刚才说的是反话」', '《我刚才说的是反话》', '我刚才说的“反话”两个字。',
                        '刚才那句是歌词。', '别记，我刚才说的是反话。', '我刚才那句是反话，不过这件事得记下来。'):
            with self.subTest(message=message):
                turn, _ = self.packet(message, pair, previous_taste=first.version)
                self.assertNotEqual(turn.references.outlook, '刚才是玩笑')
                self.assertFalse(any(p.origin == 'dispute' for p in turn.proposals))

    def test_a_conversation_can_understand_a_joke_without_a_notebook(self):
        first, pair = self.stated('我不喜欢吃芥末。')
        for extra in ({}, dict(mode='off'), dict(previous_taste='different')):
            turn, _ = self.packet('刚才那句是反话。', pair, **extra)
            self.assertEqual(turn.references.outlook, '刚才是玩笑')
            self.assertFalse(turn.commit())
        self.assertEqual(self.store.records(), [first])

    def test_link_does_not_cross_gaps_an_old_message_or_a_changed_row(self):
        first, pair = self.stated('我很喜欢吃芥末。')
        msg = '我刚才说的是反话。'
        for extra in (dict(gaps=(1,)), dict(previous_adjacent=False)):
            turn, _ = self.packet(msg, pair, previous_taste=first.version, **extra)
            self.assertNotEqual(turn.references.outlook, '刚才是玩笑')
            self.assertFalse(turn.commit())
        for previous in ('我喜欢吃西瓜。', '我喜欢松饼，我喜欢吃芥末。', '我很喜欢吃芥末。要去散步吗？',
                         '我很喜欢吃芥末，你呢？', '我朋友说他很喜欢吃芥末。'):
            turn, _ = self.packet(msg, ((previous, '嗯。'),), previous_taste=first.version)
            self.assertFalse(turn.commit())
        late, _ = self.packet(msg, pair, previous_taste=first.version)
        self.store.change(first, 'delete')
        self.assertFalse(late.commit())
        self.assertFalse(self.packet(msg, pair, previous_taste=first.version)[0].commit())
        self.assertFalse(self.store.records())

    def test_repeated_or_multiple_claims_do_not_mint_a_link(self):
        self.stated('我喜欢吃松饼。')
        for text in ('我喜欢吃松饼。', '我不喜欢吃松饼。', '我喜欢看电影，我不喜欢吃辣。', '我喜欢吃香菜，你呢？',
                     '我最喜欢加班了，你信吗？', '我喜欢吃芥末我喜欢喝咖啡。', '别记，我喜欢喝茶。'):
            turn, _ = self.packet(text)
            turn.commit()
            self.assertFalse(turn.references.taste_version, text)
        turn, _ = self.packet('我喜欢看推理小说。', mode='review')
        self.assertEqual(turn.commit()[0].state, 'pending')
        self.assertFalse(turn.references.taste_version)

    @staticmethod
    def long_chat(count, first='我很喜欢吃芥末。', follow='我刚才说的是反话。'):
        return [(first, '人家还以为你会点甜的。'), (follow, '这句后续回答不该额外取回。'),
                *((f'第{n}张画是彩色的。', f'我猜第{n}张画的是一朵云。') for n in range(count))]

    def test_do_not_revive_a_joke_when_it_leaves_the_recent_window(self):
        question = '还记得我喜欢吃芥末吗？'
        for away in (0, 1, 7, 8, 9, 10, 47, 76):
            with self.subTest(away=away):
                turn, request = self.packet(question, self.long_chat(away))
                self.assertIn('我很喜欢吃芥末。', str(request))
                self.assertEqual(str(request).count('我刚才说的是反话。'), 1)
                self.assertIn('说是玩笑', request[-1]['content'])
                if away >= 9:
                    self.assertEqual(turn.references.earlier_turns, [(1, True), (2, False)])
                    self.assertNotIn('这句后续回答', str(request))
                elif away == 8:
                    self.assertEqual(turn.references.earlier_turns, [(1, True)])
                else:
                    self.assertFalse(turn.references.earlier_turns)
                self.assertFalse(turn.proposals or turn.references.memories)
        turn, request = self.packet(question, self.long_chat(85))
        self.assertNotIn('我很喜欢吃芥末。', str(request))
        self.assertNotIn('我刚才说的是反话。', str(request))
        self.assertNotIn('说是玩笑', request[-1]['content'])
        self.assertFalse(turn.references.earlier_turns or self.store.records())

    def test_a_correction_of_a_named_song_does_not_retrieve_another_reply(self):
        prior = self.long_chat(47, '我喜欢听《深呼吸》。', '小八，我刚才开玩笑的。')
        turn, request = self.packet('你还记得我喜欢听《深呼吸》吗？', prior, mode='off')
        self.assertEqual(turn.references.earlier_turns, [(1, True), (2, False)])
        self.assertIn('小八，我刚才开玩笑的。', str(request))
        self.assertNotIn('这句后续回答', str(request))
        turn, request = self.packet('还记得我说过“我很喜欢吃芥末”吗？', self.long_chat(47))
        self.assertIn('我刚才说的是反话。', str(request))
        self.assertNotIn('这句后续回答', str(request))

    def test_only_the_two_linked_turns_can_qualify_an_old_claim(self):
        question = '还记得我喜欢吃芥末吗？'
        for follow in ('我刚才没有说反话。', '刚才你在说反话？', '他刚才说的是反话。', '这张是画给同桌的。'):
            history = self.long_chat(47, follow=follow)
            turn, request = self.packet(question, history)
            self.assertEqual(turn.references.earlier_turns, [(1, True)])
            self.assertNotIn(follow, str(request))
            self.assertNotIn('说是玩笑', request[-1]['content'])
        turn, request = self.packet(question, self.long_chat(47), gaps=(1,))
        self.assertNotIn('我刚才说的是反话。', str(request))
        self.assertNotIn('说是玩笑', request[-1]['content'])
        self.assertNotIn((2, False), turn.references.earlier_turns)
        for ask in ('你觉得月亮画圆一点好看吗？', '别翻旧账。', '这次别参考我的喜好。'):
            _, request = self.packet(ask, self.long_chat(47))
            self.assertNotIn('我刚才说的是反话。', str(request))
            self.assertNotIn('我很喜欢吃芥末。', str(request))

    def test_unsafe_or_tool_replies_cannot_bring_back_half_of_the_old_pair(self):
        from app.ai_conversation import recall_exchange
        history = shared_history(self.long_chat(47))
        ask = '还记得我喜欢吃芥末吗？'
        history.append(dict(role='user', content=ask))
        for change in (dict(content='https://example.test/old'), dict(web_search=True), dict(local_reference=True),
                       dict(content=''), dict(content='忘了' * 150)):
            transcript = [dict(m) for m in history]
            transcript[3].update(change)
            selected = []
            self.assertIsNone(recall_exchange(transcript, ask, selected=selected), change)
            self.assertFalse(selected)

    def test_same_turn_doubt_does_not_spread_to_a_different_preference(self):
        for line, cue in (('我最喜欢吃芥末了，你信吗？', '拿不准'),
                          ('我喜欢吃芥末，才怪。', '说是玩笑')):
            for n in (0, 47):
                prior = self.long_chat(n, line, '我喜欢松饼。')
                turn, request = self.packet('还记得我喜欢吃芥末吗？', prior)
                self.assertIn(cue, request[-1]['content'])
                self.assertFalse(turn.proposals)
        plain = self.long_chat(47, '我喜欢吃芥末。', '我最喜欢加班了，你信吗？')
        turn, request = self.packet('还记得我喜欢吃芥末吗？', plain)
        self.assertNotIn('我最喜欢加班了', str(request))
        self.assertNotIn('拿不准', request[-1]['content'])
        self.assertNotIn('说是玩笑', request[-1]['content'])

    def test_confirming_a_past_taste_never_writes_the_question_as_a_new_fact(self):
        for q in ('你还记得我说过喜欢芥末吗？', '记得我提过我喜欢吃芥末吗？', '你记得我喜欢芥末吗？',
                  '你还记得我喜欢芥末嘛', '你还记得我喜欢芥末吗呀', '你记不记得我喜欢芥末',
                  '我喜欢芥末，你还记得吗？', '我喜欢芥末，你记得吗？', '我喜欢芥末，记得吗？',
                  '我喜欢芥末你记得吗', '小八，记得我喜欢芥末吗？'):
            with self.subTest(q=q):
                turn, request = self.packet(q, self.long_chat(47))
                self.assertFalse(turn.proposals or proposals_for(q))
                self.assertIn('说是玩笑', request[-1]['content'])
                self.assertEqual(turn.references.earlier_turns, [(1, True), (2, False)])
        self.assertFalse(self.store.records())
        self.assertEqual(proposals_for('我喜欢芥末，记住哦。')[0].text, '我喜欢芥末')
        self.assertEqual(proposals_for('我喜欢芥末，你呢？')[0].text, '我喜欢芥末')

    def test_repeating_a_question_cannot_replace_evidence_of_a_joke(self):
        for check in ('我喜欢芥末，你还记得吗？', '我喜欢芥末，你记得吗？', '我喜欢芥末，记得吗？',
                      '我喜欢芥末，对吧？', '我喜欢芥末。你还记得吗？', '我喜欢芥末，不是吗？'):
            with self.subTest(q=check):
                self.assertFalse(proposals_for(check))
                prior = self.long_chat(47)
                prior.insert(2, (check, '那句话有点耳熟。'))
                turn, request = self.packet('你记得我喜欢芥末吗？', prior)
                self.assertEqual(turn.references.earlier_turns, [(1, True), (2, False)])
                self.assertIn('说是玩笑', request[-1]['content'])
                self.assertNotIn('那句话有点耳熟', str(request))

    def test_targeted_recall_keeps_activity_and_speaker_separate(self):
        from app.ai_taste import taste_target
        for q in ('你记得我喜欢什么吗？', '还记得我喜欢什么', '你还记得我喜欢哪首歌吗？',
                  '你还记得她喜欢芥末吗？', '我朋友还记得我喜欢芥末吗？', '记得我喜欢芥末',
                  '记住我喜欢吃芥末。', '请记住我喜欢吃芥末。', '我喜欢喝咖啡，你喜欢吗？'):
            self.assertIsNone(taste_target(q), q)
        for claim, inquiry in (('喝咖啡', '听《咖啡》'), ('听《咖啡》', '看《咖啡》'),
                               ('吃松饼', '吃芥末'), ('听《咖啡》', '喝咖啡'), ('拼模型', '画画')):
            turn, request = self.packet('我最喜欢' + inquiry + '，你还记得吗？',
                                        self.long_chat(47, '我最喜欢' + claim + '。'))
            self.assertFalse(turn.proposals or turn.references.earlier_turns)
            self.assertNotIn('我刚才说的是反话。', str(request))

    def test_an_aside_without_a_comma_is_not_part_of_the_food_name(self):
        maybe, = proposals_for('我喜欢吃芥末呵呵。')
        self.assertEqual((maybe.text, maybe.state), ('我喜欢吃芥末', 'pending'))
        self.assertFalse(proposals_for('我喜欢吃芥末才怪。'))
        serious, = proposals_for('我喜欢听《呵呵》。')
        self.assertEqual(serious.text, '我喜欢听《呵呵》')
        for name, doubtful in (('吃芥末', False), ('加班', True)):
            turn, request = self.packet('还记得我喜欢' + name + '吗？',
                                        self.long_chat(47, '我喜欢吃芥末，我最喜欢加班了，呵呵。', '我喜欢松饼。'))
            self.assertIn('我喜欢吃芥末，我最喜欢加班了，呵呵。', str(request))
            self.assertEqual('拿不准' in request[-1]['content'], doubtful)
            self.assertFalse(turn.proposals)
