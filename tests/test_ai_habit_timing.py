"""A standing habit and a one-off request can arrive in the same message."""
import json
from pathlib import Path
import tempfile
import unittest

from app.ai_assistant import messages_for
from app.ai_baseline import baseline
from app.ai_growth import GrowthTurn
from app.ai_learning import explicit_habits, proposals_for
from app.ai_memory_store import MemoryStore
from app.ai_reply import reply_batches
from app.ai_turn import length_request
from app.ai_voice import separate_turn_habit, voice_hint


def user(text):
    return {'role': 'user', 'content': text}


def heard(text, reply='嗯。'):
    return [user(text), {'role': 'assistant', 'content': reply}]


def codec(data, *, encrypt=False):
    return bytes(x ^ 39 for x in data)


def ordered(usual, now):
    return (usual + '，但' + now, now + '。' + usual + '。')


class HabitTimingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def profile(self, name='one'):
        return MemoryStore(self.home / (name + '.db'), codec=codec)

    def turn(self, text, *, previous=None, mode='auto', provider='qwen', name='one', **options):
        prefs = dict(learning_mode=mode, provider=provider, author_notes=False, **options)
        growth = GrowthTurn(text, prefs, store=self.profile(name))
        packet = messages_for((previous or []) + [user(text)], dict(prefs, _growth=growth))
        return growth, json.dumps(packet, ensure_ascii=False)

    def test_standing_habit_and_explicit_exception_in_either_order(self):
        before = baseline()
        answer = '她先把歌留给了我。我把它唱了好多遍。等到她真的站在我面前，反倒有点紧张。'
        for n, message in enumerate(ordered('以后一次只说一句', '这次请详细讲讲《Remember》')):
            name = 'profile%d' % n
            with self.subTest(message=message):
                growth, packet = self.turn(message, name=name)
                self.assertEqual(packet.count(message), 1)
                self.assertNotIn(voice_hint({'brief'}), packet)
                self.assertFalse(growth.one_sentence)
                self.assertEqual(length_request(message), 'detail')
                self.assertEqual(reply_batches(answer, message, one_sentence=True), [[answer]])
                self.assertFalse(self.profile(name).records())
                growth.commit()
                row, = self.profile(name).records()
                self.assertEqual((row.book, row.key, row.enabled, row.state, row.evidence),
                                 ('habits', 'brief', True, 'active', '以后一次只说一句'))
                later, request = self.turn('中午吃什么？', provider='deepseek', name=name)
                self.assertTrue(later.one_sentence)
                self.assertNotIn('以后一次只说一句', request)
                self.assertNotIn('Remember', request)
                self.assertFalse(self.turn('中午吃什么？', name='other')[0].one_sentence)
        self.assertEqual(before, baseline())

    def test_scoped_expansion_never_beats_this_turn_only(self):
        for n, message in enumerate(ordered('以后聊歌的时候可以多说几句', '这次就一句话，喜欢哪首歌？')):
            name = 'profile%d' % n
            with self.subTest(message=message):
                growth, packet = self.turn(message, name=name)
                self.assertTrue(growth.one_sentence)
                self.assertFalse(growth.more_room)
                self.assertIn('music', growth.scopes)
                self.assertIn(voice_hint({'brief'}), packet)
                self.assertEqual(length_request(message), 'brief')
                growth.commit()
                row, = self.profile(name).records()
                self.assertEqual((row.key, row.enabled, row.evidence),
                                 ('music/brief', False, '以后聊歌的时候可以多说几句'))
                self.assertTrue(self.turn('想听你说说喜欢的歌。', name=name)[0].more_room)
                self.assertFalse(self.turn('想和你聊聊电影。', name=name)[0].more_room)

    def test_music_feedback_does_not_pull_music_memories_into_film(self):
        self.turn('我最喜欢听的歌是《风车谣》。')[0].commit()
        notes = '【聊音乐时】想听红木琴的现场版\n【聊电影时】留意最后一排座位'
        for message in ordered('以后聊歌的时候可以多说几句', '这次就一句话，推荐哪部电影？'):
            with self.subTest(message=message):
                turn, packet = self.turn(message, memory=notes)
                self.assertIn('film', turn.scopes)
                self.assertNotIn('music', turn.scopes)
                self.assertIn('最后一排座位', packet)
                self.assertNotIn('红木琴', packet)
                self.assertNotIn('风车谣', packet)
                self.assertFalse(turn.references.memories)
        _, music = self.turn('我喜欢听哪首歌？', memory=notes)
        self.assertIn('红木琴', music)
        self.assertIn('风车谣', music)

    def test_same_song_carries_over_even_if_the_habit_was_last(self):
        first = heard('想聊聊《Remember》。', '我还记得那段旋律。')
        for message in ordered('平时一句一句说', '这次详细讲讲'):
            with self.subTest(message=message):
                now, packet = self.turn(message, previous=first, mode='off')
                self.assertIn('music', now.scopes)
                self.assertIn('可以多讲几句', packet)
                self.assertFalse(now.one_sentence)
                later, _ = self.turn('后来呢？', previous=first + heard(message, '她先把曲子留给了我。'), mode='off')
                self.assertIn('music', later.scopes)
                self.assertTrue(later.one_sentence)
                self.assertFalse(self.turn('后来呢？', mode='off')[0].one_sentence)
        self.assertFalse(self.profile().records())

    def test_invited_question_is_not_a_permanent_change_of_mind(self):
        for n, message in enumerate(ordered('以后别总反问我', '这次你来问我吧')):
            name = 'profile%d' % n
            with self.subTest(message=message):
                turn, packet = self.turn(message, name=name)
                self.assertEqual(explicit_habits(message), {'no_questions': True})
                self.assertNotIn(voice_hint({'no_questions'}), packet)
                self.assertIn('这回轮到你问他了', packet)
                turn.commit()
                _, later = self.turn('下雨了。', name=name)
                self.assertIn(voice_hint({'no_questions'}), later)

    def test_confirmation_and_incomplete_turns(self):
        text = '这一次就一句话，以后聊歌的时候可以多说几句。'
        uncommitted, _ = self.turn(text)
        self.assertTrue(uncommitted.proposals)
        self.assertFalse(self.profile().records())
        pending, _ = self.turn(text, mode='review')
        pending.commit()
        pending_row, = self.profile().records()
        self.assertEqual(pending_row.state, 'pending')
        self.assertFalse(self.turn('你最喜欢哪首歌？')[0].more_room)
        self.profile().change(pending_row, 'accept', reviewed=self.profile().records())
        self.assertTrue(self.turn('你最喜欢哪首歌？', provider='deepseek')[0].more_room)
        unknown = '以后聊工作的时候别总反问我，这次你问我。'
        self.assertEqual([(r.key, r.state) for r in proposals_for(unknown)], [('?/no_questions', 'pending')])
        self.assertFalse(explicit_habits(unknown))

    def test_only_the_supported_habit_is_evidence(self):
        for text in ('以后别总反问我是不是喜欢这首歌', '以后别总问我今天要听什么', '以后用我自称只是个例子',
                     '以后一次只说一句我不喜欢', '以后聊歌时只说一句和弦的意思', '以后别主动报词曲作者我说错了'):
            for message in (text, *ordered(text, '这次想看电影')):
                with self.subTest(message=message):
                    self.assertFalse(proposals_for(message))
                    self.assertFalse(explicit_habits(message))
        for text in ('以后只说一句吗？这次讲讲电影。', '如果以后只说一句，这次就详细点。',
                     '以后只说一句。这次就当我没说过。', '朋友说，以后只说一句。这次请详细点。',
                     '“以后只说一句。这次讲讲电影。”', '以后只说一句。这次请详细讲讲。这回先别说。',
                     '以后只说一句，我随口说的。这次讲讲电影。', '以后只说一句。这次别记。'):
            with self.subTest(text=text):
                self.assertFalse(proposals_for(text))
                self.assertFalse(explicit_habits(text))
        text = '以后一次只说一句。这次我喜欢听钢琴曲。'
        self.assertEqual([(r.key, r.evidence) for r in proposals_for(text)], [('brief', '以后一次只说一句')])
        for text in ('这次就一句话。', '这一回只要一句话。', '这次一句就好。'):
            self.assertEqual(length_request(text), 'brief')
        self.assertEqual(length_request('这次就一句话让我很感动。'), '')
        text = '以后只说一句。今天先讲讲《这次，以后》吧。'
        self.assertEqual(separate_turn_habit(text), ('以后只说一句', '今天先讲讲《这次，以后》吧。'))
