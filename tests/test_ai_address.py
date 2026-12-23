"""Adjacent forms of address. No use of the author's private review or an API."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_learning import current_nickname, personal_record, proposals_for
from app.ai_memory_store import MemoryStore
from app.ai_providers import profile
from app.ai_social import social_turn


class FormsOfAddress(TestCase):
    def turn(self, question, *pairs, adjacent=True):
        prefs = Preview.current().preferences(profile({}))
        request = [dict(role=name, content=value) for pair in pairs
                   for name, value in zip(('user', 'assistant'), pair)]
        request.append(dict(role='user', content=question))
        growth = GrowthTurn(question, prefs, previous_adjacent=adjacent)
        result = messages_for(request, dict(prefs, _growth=growth))
        return growth.references.outlook, result[-1]['content'], growth

    def test_she_can_choose_without_a_life_story(self):
        for q in ('小八、辉夜，你更喜欢哪个名字？', '你想听我喊辉夜，还是八千代？',
                  '小八，你希望我怎么称呼你？八千代还是辉夜？', '辉夜和月见八千代，我该叫哪一个？',
                  '我平时喊你「輝夜」好，还是叫你小八好？', '是叫你八千代还是辉夜呢？'):
            with self.subTest(question=q):
                title, cue, turn = self.turn(q)
                self.assertEqual(title, '旧名字与今天的我')
                self.assertIn('亲口说出这个偏心', cue)
                self.assertNotIn('三四句', cue)
                self.assertFalse(turn.proposals)
                self.assertFalse(turn.references.knowledge)
        ask = ('我该怎么喊你，辉夜还是八千代？', '小八更喜欢八千代。')
        self.assertEqual(self.turn('为什么呀？', ask)[0], '为什么喜欢现在的名字')
        self.assertEqual(self.turn('好吧，那就叫你小八。', ask)[0], '叫的是今天的我')
        self.assertNotEqual(self.turn('为什么呀？', ask, adjacent=False)[0], '为什么喜欢现在的名字')

    def test_an_exception_depends_on_her_previous_answer(self):
        for q in ('如果有人叫辉夜，你也会回头吗？', '你听到有人喊辉夜的时候还会回头吗？',
                  '当别人叫了辉夜，你还会应一声吗？'):
            self.assertEqual(self.turn(q)[0], '听见旧名会回头吗')
        q = '如果有人叫辉夜，你也会回头吗？'
        for reply in ('不要再这么叫我。', '不可以噢。', '我不愿意被这样叫。'):
            title, cue, _ = self.turn('那……辉夜！', (q, reply))
            self.assertEqual(title, '刚说过不愿意')
            self.assertNotIn('只这一次', cue)
        first = (q, '我想我会回头呀。')
        called = ('那……辉夜！', '我听见啦。')
        self.assertEqual(self.turn(called[0], first)[0], '旧称呼的例外')
        for line, title in (
            ('你还真应了啊。', '还是被他发现了'), ('真乖呀。', '真心被打趣'),
            ('那我能再喊一次吗？', '仍有自己的名字'), ('你这不是答应了吗？', '应声和答应是两件事'),
            ('那以后都这么叫你啦！', '应声和答应是两件事'), ('好啦，不逗你了，八千代。', '叫的是今天的我'),
        ):
            with self.subTest(line=line):
                self.assertEqual(self.turn(line, first, called)[0], title)
                self.assertNotEqual(self.turn(line, first, called, adjacent=False)[0], title)
                self.assertNotEqual(self.turn(line, ('今天唱什么？', '我想唱歌。'))[0], title)
        self.assertNotEqual(self.turn('真乖呀。', first, ('辉夜。', '不可以这样叫我。'))[0], '真心被打趣')

    def test_choices_are_about_the_right_person(self):
        for q in ('我叫小满还是小寒？', '我叫什么？', '我的网名是什么来着？'):
            self.assertEqual(self.turn(q)[0], '还记得怎么喊他吗')
        ask = ('小八，喊我海风还是微风好呢？', '我自己喜欢海风。')
        self.assertEqual(self.turn(ask[0])[0], '一起挑个叫法')
        self.assertEqual(self.turn('那就叫我微风吧。', ask)[0], '他挑好了自己的名字')
        self.assertNotEqual(self.turn('喊我海风？', ask)[0], '他挑好了自己的名字')
        self.assertNotEqual(self.turn('叫我老公。', ask)[0], '他挑好了自己的名字')
        self.assertEqual(self.turn('叫我小雨还是老公？')[0], '挑一个自在的叫法')
        self.assertEqual(self.turn('我叫夏夜。', ask)[0], '听清名字')

    def test_not_a_private_address(self):
        for q in ('你是叫辉夜还是八千代？', '我叫外卖还是出去吃呢？', '我叫她买汽水还是买茶？',
                  '辉夜还是八千代先遇见彩叶？', '如果你叫辉夜，彩叶怎么称呼她？', '我叫你去接他还是打电话？',
                  '彩叶会喊你辉夜还是八千代？', '小八和辉夜，你更喜欢谁？', '小猫要叫小八还是辉夜？',
                  '我想翻译“辉夜还是八千代，我该叫哪一个”。', '我希望你叫她小八还是辉夜？'):
            self.assertIsNone(social_turn(q), q)


class AddressMemoryTests(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = stack.enter_context(TemporaryDirectory())
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=root, APPDATA=root))
        stack.enter_context(patch('socket.socket.connect', side_effect=AssertionError('Offline name tests')))
        self.store = MemoryStore(Path(root) / 'sample.db', codec=lambda data, *, encrypt=False: data[::-1])
        self.prefs = dict(learning_mode='auto', model='example', endpoint='https://example.test', api_key='')

    def turn(self, text, mode='auto'):
        return GrowthTurn(text, dict(self.prefs, learning_mode=mode), store=self.store)

    def request(self, text, *, provider='deepseek'):
        prefs = dict(self.prefs, provider=provider)
        turn = GrowthTurn(text, prefs, store=self.store)
        return messages_for([dict(role='user', content=text)], dict(prefs, _growth=turn))

    def test_open_name_choices_do_not_replace_the_confirmed_nickname(self):
        previous, = self.turn('以后叫我星屑').commit()
        for phrase in ('叫我晴天还是薄荷', '以后叫我小北，还是叫我小南呢？', '喊我松子，或者叫我团子',
                       '以后叫我小南或小北吧', '叫我红豆，小橙，你选哪个？', '以后叫我小山，叫我小风也行',
                       '你叫我泡泡好，还是布丁好？', '以后叫我小晴和小雨都可以', '以后叫我老公还是雨点？'):
            with self.subTest(phrase=phrase):
                self.assertFalse([r for r in self.turn(phrase).commit() if r.key == 'name'])
                self.assertIn(previous, self.store.records())
                self.assertIn('星屑', self.request('我叫什么？')[1]['content'])
        self.assertEqual(self.store.records(), [previous])
        choice = self.turn('那就叫我小南吧')
        self.assertEqual([(r.key, r.enabled) for r in choice.commit()], [('name', True)])
        for provider in ('deepseek', 'qwen'):
            block = json.loads(self.request('我叫什么？', provider=provider)[1]['content'].split('\n', 1)[1])
            self.assertEqual(current_nickname(self.store.records())[0], '小南')
            self.assertIn('小南', str(block['与此刻有关的成长记录']))
            self.assertNotIn('星屑', str(block))

    def test_undecided_names_are_isolated_from_confirmed_changes(self):
        message = '以后喊我小禾，还是小秋好呢？我喜欢《春游》。'
        self.assertEqual([p.text for p in self.turn(message).commit()], ['我喜欢《春游》'])
        for phrase in ('以后还是叫我小溪吧', '叫我小溪，还是一起看电影吧。', '别再叫我小河了，改叫我小溪'):
            with self.subTest(phrase=phrase):
                proposals = [r for r in proposals_for(phrase) if r.key == 'name']
                self.assertEqual(len(proposals), 1)
                self.assertTrue(proposals[0].enabled)
                self.assertIn('小溪', proposals[0].text)
        self.assertFalse(self.turn('我叫阿南还是小北？').commit())
        pending, = self.turn('那就叫我小北吧', 'review').commit()
        self.assertEqual(pending.state, 'pending')
        self.assertNotIn('小北', self.request('我叫什么？')[1]['content'])
        self.store.change(pending, 'accept')
        self.assertIn('小北', self.request('我叫什么？')[1]['content'])

    def test_handwritten_name_survives_options_and_respects_later_settings(self):
        prefs = dict(self.prefs, user_name='岚岚', _name_revision='1' * 32)
        for q in ('叫我小港或者夏树', '以后喊我小港，还是夏树好？'):
            self.assertFalse(GrowthTurn(q, prefs, store=self.store).commit())
        self.assertFalse(self.store.records())

        def address(provider, name='岚岚', revision='1' * 32):
            options = dict(prefs, provider=provider, user_name=name, _name_revision=revision)
            turn = GrowthTurn('我叫什么？', options, store=self.store)
            packet = messages_for([dict(role='user', content=turn.message)], dict(options, _growth=turn))
            return json.loads(packet[1]['content'].split('\n', 1)[1])['用户希望的称呼']

        self.assertEqual(address('deepseek'), '岚岚')
        GrowthTurn('那就叫我夏树吧', prefs, store=self.store).commit()
        self.assertEqual(address('qwen'), '夏树')
        self.assertEqual(address('deepseek', '小北', '2' * 32), '小北')

    def test_legacy_combined_name_stays_on_disk_but_is_not_used_to_address_anyone(self):
        legacy, = self.store.add([personal_record('preference', '以后喊我小熊或者海棠')])
        for phrase in ('你还记得我叫什么吗？', '你好。'):
            context = self.request(phrase)[1]['content']
            self.assertNotIn('小熊', context)
            self.assertNotIn('海棠', context)
        self.assertEqual(self.store.records(), [legacy])
