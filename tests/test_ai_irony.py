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

    def packet(self, text, prior=(), *, provider='deepseek', mode='auto', gaps=()):
        settings = dict(provider=provider, model='example', api_key='', endpoint='', learning_mode=mode,
                        author_notes=False, _turn_gaps=frozenset(gaps))
        growth = GrowthTurn(text, settings, store=self.store)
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
