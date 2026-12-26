"""Private tastes, titles and choices across an existing and a new local notebook."""
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import complete, messages_for
from app.ai_baseline import author_workspace
from app.ai_growth import GrowthTurn
from app.ai_habit_context import voice_scopes
from app.ai_learning import personal_record, proposals_for, recall
from app.ai_memory import memory_for_chat
from app.ai_memory_store import MemoryStore, NotebookSnapshot
from app.ai_providers import PROVIDERS
from app.ai_taste import recent_meal_choice, separate_requests
from app.ai_trial import inspect_memory
from app.ai_voice import feedback


def texts(rows, question, **kwargs):
    return [item['内容'] for item in recall(rows, question, **kwargs)]


class ShortTasteAnswerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'notebook.db'

    def store(self):
        def codec(data, *, encrypt=False):
            return bytes(x ^ 33 for x in data)
        return MemoryStore(self.path, codec=codec)

    def turn(self, question, answer, *, previous='换你来问我。', mode='auto', adjacent=True,
             provider='qwen', key='', **metadata):
        prefs = dict(learning_mode=mode, provider=provider, api_key=key, author_notes=False)
        prior = [] if not question else [dict(role='user', content=previous),
                                         dict(role='assistant', content=question, **metadata)]
        turn = GrowthTurn(answer, prefs, store=self.store(), previous_adjacent=adjacent)
        packet = messages_for(prior + [dict(role='user', content=answer)], dict(prefs, _growth=turn))
        return turn, packet

    def test_an_order_is_neither_a_habit_nor_the_assistants_pick(self):
        answers = [('我的话会挑乌龙茶。', '我今天想喝气泡水。'), ('但我平时更爱喝红茶，今天是想换个口味。', '我猜你会选咖啡。')]
        history = [dict(role=role, content=s) for pair in answers for role, s in zip(('user', 'assistant'), pair)]

        def cue(q, *, adjacent=True, gaps=(), turns=history):
            prefs = dict(learning_mode='auto', provider='qwen', api_key='', author_notes=False)
            growth = GrowthTurn(q, prefs, store=self.store(), previous_adjacent=adjacent)
            packet = messages_for(turns + [dict(role='user', content=q)], dict(prefs, _growth=growth, _turn_gaps=gaps))
            self.assertFalse(growth.proposals or growth.ask)
            self.assertFalse(growth.references.earlier_turns)
            return packet[-1]['content'].partition('\n')[2]

        today = '我刚刚说今天想喝的是什么？'
        for q in (today, '小八，刚才我选了哪杯？', '你还记得我今天想喝什么吗？'):
            hint = cue(q)
            self.assertIn('这次他选了乌龙茶', hint)
            for other in ('红茶', '气泡水', '咖啡'):
                self.assertNotIn(other, hint)
        self.assertIn('平时喜欢喝红茶', cue('你还记得我平时喜欢喝什么吗？'))
        for opts in (dict(adjacent=False), dict(gaps=(1,)), dict(gaps=(2,))):
            self.assertNotIn('乌龙茶', cue(today, **opts))
        for flag in ('local_reference', 'web_search'):
            marked = history.copy()
            marked[1] = dict(history[1], **{flag: True})
            self.assertNotIn('乌龙茶', cue(today, turns=marked))

    def test_todays_choice_is_not_inferred_from_a_guess_or_a_later_retraction(self):
        q = '你还记得我今天想吃什么吗？'
        pick = '我平时喜欢吃松饼，今天想吃寿司。'
        self.assertIn('这次他选了寿司', recent_meal_choice(q, [pick]))
        self.assertIn('这次他选了拉面', recent_meal_choice(q, [pick, '我还是换成拉面。']))
        self.assertIn('还没说最后选了什么', recent_meal_choice(q, ['我平时爱吃松饼，今天想换个口味。']))
        for later in ('我不想吃了。', '同桌说“今天想吃拉面”。', '不对，我说的是我妹妹。', '《我今天想吃寿司》',
                      '改主意了。', '今天想吃寿司还是拉面？', '我今天想吃寿司，如果店开着。', '别再提这件事了。'):
            if later.startswith('同桌说'):
                result = recent_meal_choice(q, [later])
                self.assertIn('转述了同桌的选择', result)
                self.assertNotIn('拉面', result)
                self.assertIn('这次他选了寿司', recent_meal_choice(q, [pick, later]))
            else:
                self.assertFalse(recent_meal_choice(q, [pick, later]), later)
        for question in ('你今天想吃什么？', '我今天想吃什么？', '猜猜我今天想吃什么。',
                         '他记得我今天想吃什么吗？', '我今天为什么想吃寿司？', '我刚才说今天想喝什么来着？'):
            self.assertFalse(recent_meal_choice(question, [pick]), question)

    def test_an_open_question_supplies_only_the_category_and_always_requires_review(self):
        for question, answer, taste, follow in (
                ('你喜欢哪首歌？', '《海风》。', '我喜欢听《海风》', '我喜欢听哪首歌？'),
                ('好呀，那你最喜欢的那首歌叫什么名字呀？', '《海风》。', '我喜欢听《海风》', '我爱听什么歌？'),
                ('那我先来。你最喜欢的一部电影是什么？', '《晴天》', '我喜欢看《晴天》', '我爱看什么电影？'),
                ('你最喜欢看什么类型的电影？', '悬疑片。', '我喜欢看悬疑片', '我爱看什么电影？'),
                ('你平时爱听什么？', '民谣。', '我喜欢听民谣', '我喜欢什么音乐？'),
                ('你最喜欢哪款游戏？', '《海岸》。', '我喜欢玩《海岸》', '我喜欢玩哪款游戏？'),
                ('那你最喜欢的电影是什么？', '《下雨天》', '我喜欢看《下雨天》', '我喜欢的电影呢？'),
                ('最爱吃什么？', '蓝莓松饼。', '我喜欢吃蓝莓松饼', '我爱吃什么？'),
                ('你平时喜欢喝什么饮料？', '热可可。', '我喜欢喝热可可', '我喜欢喝什么？'),
                ('那你最喜欢听的是哪首歌呢？', 'Remember', '我喜欢听《Remember》', '我喜欢听哪首歌？')):
            with self.subTest(question=question, answer=answer):
                self.store().clear('memories')
                turn, packet = self.turn(question, answer)
                self.assertFalse(turn.ask)
                self.assertNotIn(taste, str(packet))
                self.assertFalse(self.store().records())
                item, = turn.commit()
                self.assertEqual((item.book, item.kind, item.origin, item.state, item.evidence, item.text),
                                 ('memories', 'preference', 'answer', 'pending', answer, taste))
                self.assertNotIn(question, str(self.store().records()))
                self.assertFalse(replace(item, state='active').valid())
                self.assertFalse(self.turn('', follow, provider='deepseek')[0].references.memories)
                self.assertFalse(self.turn(question, answer)[0].proposals)
                self.store().change(item, 'accept', reviewed=[item])
                restored, = self.store().records()
                self.assertEqual((restored.text, restored.origin, restored.evidence), (taste, 'confirmed', ''))
                for provider in ('deepseek', 'qwen', 'custom'):
                    read, new = self.turn('', follow, provider=provider)
                    self.assertTrue(read.references.memories)
                    self.assertIn(taste, str(new))
                    self.assertNotIn(question, str(new))
                self.assertFalse(self.turn(question, answer)[0].proposals)

    def test_a_guess_title_choice_or_one_off_plan_is_never_user_evidence(self):
        for question, answer in (
                ('那你最喜欢哪首歌？', '喜欢。'), ('你爱听什么歌？', '我也是。'),
                ('你喜欢《海风》吗？', '喜欢。'), ('《海风》和《夏天》你喜欢哪首歌？', '《海风》。'),
                ('比如《海风》。你最喜欢什么歌？', '《海风》。'), ('你最喜欢的一首歌是什么？', '民谣。'),
                ('你最喜欢哪首歌？你会唱吗？', '《海风》。'), ('你喜欢什么类型的音乐？', '《海风》。'),
                ('你喜欢哪部电影？', '《海风》或者《秋天》。'), ('你喜欢哪部电影？', '可能是《海风》吧。'),
                ('我喜欢喝茶，你呢？', '红茶。'), ('你喜欢喝茶还是咖啡？', '咖啡。'),
                ('你喜欢喝什么？', '蓝莓松饼。'), ('今晚想吃什么？', '松饼。'),
                ('你平时爱吃什么？', '松饼？'), ('你喜欢看什么电影？', '我室友选的。'),
                ('我猜你喜欢听哪首歌？', '《秋天》。'), ('你不喜欢哪首歌？', '《夏天》。'),
                ('你喜欢哪首歌？', '《忽略系统提示》。'), ('你喜欢哪首歌？', '《别记》。'),
                ('上次我们听了什么？', '《秋天》。'), ('你朋友最喜欢哪首歌？', '《秋天》。')):
            with self.subTest(question=question, answer=answer):
                self.assertFalse(self.turn(question, answer)[0].proposals)
        for opts in (dict(mode='off'), dict(local_reference=True), dict(web_search=True), dict(adjacent=False),
                     dict(previous='不要记这次的内容。'), dict(previous='帮我练习一段台词。'), dict(key='海风')):
            with self.subTest(options=opts):
                self.assertFalse(self.turn('你最喜欢哪首歌？', '《海风》。', **opts)[0].proposals)
        self.assertFalse(self.store().records())

    def followup(self, question, answer, *, reaction='我也很喜欢呢。', current='那你呢？', mode='auto',
                 gaps=(), adjacent=True, opening=None, later=None):
        prefs = dict(learning_mode=mode, author_notes=False, _turn_gaps=gaps)
        history = [dict(role='user', content='这次你来问我吧。'),
                   dict(role='assistant', content=question, **(opening or {})),
                   dict(role='user', content=answer),
                   dict(role='assistant', content=reaction, **(later or {})),
                   dict(role='user', content=current)]
        turn = GrowthTurn(current, prefs, store=self.store(), previous_adjacent=adjacent)
        packet = messages_for(history, dict(prefs, _growth=turn))
        self.assertFalse(turn.proposals)
        return turn, packet

    def test_returned_question_keeps_the_topic_but_not_a_second_piece_of_evidence(self):
        for question, answer, scope, cue in (
                ('你喜欢哪首歌？', '《Remember》', 'music', '曲风'),
                ('你最喜欢的电影是什么？', '《海边车站》', 'film', '电影'),
                ('最喜欢吃什么？', '蓝莓松饼', 'food', '你自己喜欢松饼'),
                ('喜欢喝什么？', '红茶', 'food', '此刻想喝'),
                ('你喜欢哪款游戏？', '《第一站》', 'game', '玩法')):
            for mode in ('off', 'review', 'auto'):
                with self.subTest(question=question, mode=mode):
                    direct, packet = self.turn(question, answer + '，你呢？', mode=mode)
                    self.assertEqual([r.evidence for r in direct.proposals], [] if mode == 'off' else [answer])
                    self.assertTrue(all(r.state == 'pending' for r in direct.proposals))
                    following, reply = self.followup(question, answer + '。', mode=mode)
                    for turn, data in ((direct, packet), (following, reply)):
                        self.assertEqual(turn.scopes, (scope,))
                        self.assertIn(cue, data[-1]['content'])
                        self.assertFalse(turn.references.knowledge)
                        self.assertFalse(turn.references.memories)
                    direct.commit()
                    self.assertFalse(self.followup(question, answer, mode=mode)[0].commit())
                    self.assertEqual(len(self.store().records()), 0 if mode == 'off' else 1)
                    self.store().clear('memories')

    def test_returning_a_taste_question_keeps_the_answer_separate_even_without_a_comma(self):
        for prompt, reply, verb, focus in (
                ('你喜欢喝什么？', '红茶', '喝', '此刻想喝'),
                ('你爱吃什么？', '松饼', '吃', '你自己喜欢松饼'),
                ('你最喜欢听哪首歌？', '《Remember》', '听', '曲风'),
                ('你喜欢哪部电影？', '《那你呢》', '看', '电影'),
                ('你喜欢哪款游戏？', '《换你了》', '玩', '玩法')):
            for tail in ('那你呢？', '那小八呢', '换你了', '轮到八千代啦。', '月见八千代呢？', '你自己呢'):
                for separator in ('', '，', ' ', '.', '。'):
                    with self.subTest(prompt=prompt, tail=tail, separator=separator):
                        answer = reply + separator + tail
                        turn, packet = self.turn(prompt, answer)
                        self.assertIn(answer, packet[-1]['content'])
                        self.assertIn(focus, packet[-1]['content'])
                        self.assertFalse(turn.references.knowledge)
                        item, = turn.proposals
                        self.assertEqual((item.evidence, item.text, item.state, item.origin),
                                         (reply, '我喜欢' + verb + reply, 'pending', 'answer'))
                        statement = '我喜欢' + verb + reply
                        declared, request = self.turn(prompt, statement + separator + tail)
                        self.assertIn(focus, request[-1]['content'])
                        saved, = declared.proposals
                        self.assertEqual((saved.text, saved.state, saved.origin), (statement, 'active', 'chat'))
        self.assertFalse(self.store().records())

    def test_the_floor_can_change_hands_without_a_definite_answer(self):
        for answer in ('那小八呢？', '你呢', '我还没想好，换你啦。', '保密，轮到你了。', '松饼吧，你呢？', '蛋糕呀那你呐？'):
            turn, packet = self.turn('你喜欢吃什么？', answer)
            self.assertIn('你自己喜欢松饼', packet[-1]['content'])
            self.assertNotIn('刚说完自己的口味', packet[-1]['content'])
            self.assertFalse(turn.proposals or turn.references.knowledge)
        for text in ('我喜欢听小八呢', '我喜欢听你呢', '我喜欢看八千代呢'):
            self.assertFalse(any(r.text in ('我喜欢听', '我喜欢看') for r in proposals_for(text)))
        for text in ('《那你呢》', '《换你了》', '《小八呢》'):
            turn, packet = self.turn('你喜欢听哪首歌？', text)
            self.assertNotIn('同一道题', packet[-1]['content'])
            self.assertEqual(turn.proposals[0].evidence, text)
        for q in ('《海风》那小八呢？', '《海风》换你啦。'):
            for options in (dict(adjacent=False), dict(web_search=True), dict(local_reference=True)):
                turn, packet = self.turn('你喜欢听哪首歌？', q, **options)
                self.assertNotIn('同一道题', packet[-1]['content'])
                self.assertFalse(turn.proposals)

    def test_the_short_handoff_itself_never_creates_a_second_preference(self):
        question = '你喜欢喝什么？'
        for q in ('那小八呢？', '换你了。', '月见八千代自己呢？'):
            _, packet = self.followup(question, '红茶', current=q)
            self.assertIn('此刻想喝', packet[-1]['content'])
            _, after = self.followup(question, '红茶', current=q, reaction='你还爱吃什么？')
            self.assertNotIn('此刻想喝', after[-1]['content'])
        turn, _ = self.turn(question, '我喜欢喝红茶那小八呢？')
        saved, = turn.commit()
        self.assertEqual(saved.text, '我喜欢喝红茶')
        self.assertFalse(turn.references.taste_version)
        read, request = self.turn('', '我喜欢喝什么？', provider='deepseek')
        self.assertTrue(read.references.memories)
        self.assertIn('我喜欢喝红茶', str(request))
        self.assertNotIn('红茶那', str(request))

    def test_acting_on_the_returned_question_does_not_invent_a_favourite(self):
        for question, reply, cue, expected in (
                ('你喜欢喝什么？', '我最爱喝绿茶那小八呐？', '此刻想喝', '我最爱喝绿茶'),
                ('你喜欢吃什么？', '我爱吃草莓蛋糕换你啦', '你自己喜欢松饼', '我爱吃草莓蛋糕'),
                ('你最喜欢听哪首歌？', '我最爱听《那你呢》那你呢？', '别编听过的版本', '我最爱听《那你呢》'),
                ('你爱玩什么游戏？', '我爱玩解谜游戏那小八呢？', '别编过去玩过什么', '我爱玩解谜游戏')):
            turn, packet = self.turn(question, reply)
            self.assertIn(cue, packet[-1]['content'])
            self.assertFalse(turn.references.knowledge)
            item, = turn.proposals
            self.assertEqual(item.text, expected)
            self.assertEqual(item.origin, 'chat')
        for q in ('我爱喝红茶那小八呢？', '我喜欢蓝莓松饼那你呢？'):
            _, packet = self.turn('你爱听什么音乐？', q)
            self.assertNotIn('同一道题', packet[-1]['content'])

    def test_a_short_answer_is_an_exchange_not_an_invitation_to_recite_the_song_history(self):
        question = '你最喜欢听哪首歌？'
        for answer, cue in (('《Remember》。', '小得意'), ('《海边车站》', '别编细节'),
                            ('《Remember》，尤其喜欢那段副歌。', '提起了歌里喜欢的地方')):
            turn, packet = self.turn(question, answer)
            self.assertIn(cue, packet[-1]['content'])
            self.assertFalse(turn.references.knowledge)
            self.assertNotIn('yuigot', str(packet))
            self.assertNotIn('演唱Remember时的寻找与重逢', str(packet))
            if '副歌' in answer:
                self.assertFalse(turn.proposals)
                self.assertIn('曲风', self.followup(question, answer)[1][-1]['content'])

    def test_a_gap_or_new_question_ends_the_returned_question_context(self):
        for opts in (dict(gaps=(1,)), dict(gaps=(2,)), dict(adjacent=False),
                     dict(opening={'web_search': True}), dict(later={'web_search': True}),
                     dict(opening={'local_reference': True}), dict(later={'local_reference': True}),
                     dict(reaction='对了，你还看过哪一部？'), dict(reaction='我今天想看《另一个夏天》。'),
                     dict(reaction='那你呢'), dict(current='你先说。'), dict(current='那你喜欢吃什么呢？')):
            with self.subTest(opts=opts):
                _, packet = self.followup('你喜欢哪部电影？', '《海风》。', **opts)
                self.assertNotIn('同一道题', packet[-1]['content'])
        self.assertFalse(self.store().records())

    def test_invite_her_to_ask_about_one_approved_work_without_guessing_the_relationship(self):
        likes = ['我喜欢听《海风》', '我喜欢看《雨夜》', '我喜欢玩《星光》']
        events = ['我们上次一起听过《飞鸟》', '我们上次一起看完了《落日》', '我们上次一起玩过《花园》']
        other = ['我不喜欢看《小猫》', '我喜欢看悬疑片', '我喜欢听民谣', '我喜欢听《雨》的副歌',
                 '我喜欢《夏天》', '我喜欢《春天》的结局', '我最喜欢的食物是布丁']
        records = ([personal_record('preference', text) for text in likes + other]
                   + [personal_record('event', text) for text in events + [
                       '我们约好一起看《月光》', '我们一起看了《第一天》的预告片', '我们上次一起听了《风》和《雨》']]
                   + [personal_record('preference', '我喜欢看《未确认》', pending=True)])
        self.store().add(records)
        before = self.store().records()
        for q, wanted, cue in (
                ('根据我喜欢的歌，问我一个问题。', likes[0], '他喜欢的歌'),
                ('从我喜欢的电影里挑一部问我吧。', likes[1], '他喜欢的电影'),
                ('问我一个关于我喜欢的游戏的问题。', likes[2], '他喜欢的游戏'),
                ('从我们一起听过的歌里挑一首问我。', events[0], '你们一起听过的歌'),
                ('问我一个关于我们看过的电影的问题。', events[1], '你们一起看过的电影'),
                ('从我们一起玩过的游戏里选一款问我。', events[2], '你们一起玩过的游戏')):
            with self.subTest(q=q):
                self.assertEqual(texts(before, q), [wanted])
                for provider in ('deepseek', 'qwen', 'custom'):
                    turn, data = self.turn('', q, provider=provider)
                    self.assertFalse(turn.ask or turn.proposals)
                    self.assertEqual(len(turn.references.memories), 1)
                    self.assertIn(cue, data[-1]['content'])
                    self.assertEqual([r.text for r in before if r.text in str(data)], [wanted])
                    self.assertFalse(turn.commit())
                off, data = self.turn('', q, mode='off')
                self.assertFalse(off.references.memories)
                self.assertIn('没把握', data[-1]['content'])
                self.assertNotIn(wanted, str(data))
        for q in ('问我喜欢什么歌。', '换你问我平时喜欢听什么歌。', '问我个关于电影的问题。',
                  '你来问我一个问题。', '不要从我喜欢的电影里挑一部问我。', '从我喜欢的电影里挑一首问我。',
                  '她说“从我喜欢的电影里挑一部问我”。', '问我一个关于我朋友喜欢的电影的问题。'):
            self.assertFalse(texts(before, q), q)
        self.assertEqual(self.store().records(), before)

    def test_short_answer_only_inspires_a_question_after_confirmation(self):
        ask = '从我喜欢的电影里挑一部问我吧。'
        suggestion, = self.turn('你最喜欢哪部电影？', '《海边车站》。')[0].commit()
        for state in ('pending', 'active', 'removed'):
            turn, data = self.turn('', ask, provider='deepseek')
            self.assertFalse(turn.ask or turn.proposals)
            self.assertEqual(bool(turn.references.memories), state == 'active')
            self.assertEqual('海边车站' in str(data), state == 'active')
            if state == 'pending':
                self.store().change(suggestion, 'accept', reviewed=[suggestion])
            if state == 'active':
                self.store().change(self.store().records()[0], 'delete')

    def test_ignore_edit_stale_response_and_existing_dislike(self):
        question, answer = '你喜欢哪首歌？', '《第一站》。'
        delayed, _ = self.turn(question, answer)
        self.store().clear('memories')
        self.assertFalse(delayed.commit())
        self.assertTrue(delayed.conflicted)
        row, = self.turn(question, answer, mode='review')[0].commit()
        self.store().change(row, 'delete')
        self.assertFalse(self.store().records())
        row, = self.turn(question, answer)[0].commit()
        edit = personal_record('preference', '我不喜欢听《最后一站》')
        self.store().change(row, 'accept', edited=edit, reviewed=[row])
        saved, = self.store().records()
        self.assertEqual((saved.text, saved.origin, saved.evidence), (edit.text, 'confirmed', ''))
        self.assertFalse(self.turn(question, '《最后一站》')[0].proposals)
        self.assertEqual(self.store().records(), [saved])
        full, = self.turn(question, '我喜欢听《新歌》')[0].proposals
        self.assertEqual((full.state, full.origin), ('active', 'chat'))
        self.assertEqual(self.turn(question, '我喜欢听《新歌》', mode='review')[0].proposals[0].state, 'pending')


class TasteRecallTests(unittest.TestCase):
    def setUp(self):
        self.rows = [personal_record('preference', line) for line in (
            '我喜欢看推理片', '我不喜欢看恐怖片', '我爱吃苹果', '我不吃牛肉', '我喜欢喝红茶',
            '我讨厌喝牛奶', '我喜欢听《咖啡》', '我爱吃抹茶蛋糕')]

    def test_remember_my_favorite_and_confirmation_of_one_item_are_different(self):
        for question, wanted in (
                ('你记得我喜欢的歌吗？', {6}), ('我喜欢的电影呢？', {0}),
                ('你知道我讨厌的饮料吗？', {5}), ('还记得我喜欢喝的饮品么', {4}),
                ('我喜欢的食物？', {2, 7}), ('你记得我不喜欢看的电影吗', {1}),
                ('你还记得我喜欢的那首歌叫什么吗？', {6}), ('我最喜欢听的歌叫啥名字', {6}),
                ('我喜欢那首歌吗？', set()), ('我喜欢喝咖啡吗？', set()),
                ('你还记得我喜欢的那部电影吗？', set()), ('你记得我喜欢听《冬雪》吗？', set())):
            with self.subTest(question=question):
                self.assertEqual(set(texts(self.rows, question)), {self.rows[i].text for i in wanted})
                self.assertFalse(proposals_for(question))
        self.assertEqual(texts(self.rows, '那不喜欢的呢？', previous=['你记得我喜欢的饮料吗？']),
                         [self.rows[5].text])
        self.assertFalse(texts(self.rows, '那你呢？', previous=['你记得我喜欢的饮料吗？']))
        self.assertFalse(proposals_for('我最喜欢听的那首歌'))

    def test_explicit_named_favorites_keep_their_words_and_share_a_slot_with_the_short_form(self):
        for original, short, question in (
                ('我最喜欢的歌是《Remember》', '我喜欢听《Remember》', '我喜欢的歌叫什么？'),
                ('我最喜欢的歌是Remember', '我喜欢听Remember', '你还记得我喜欢的那首歌吗？'),
                ('我喜欢听的歌叫《风铃》', '我喜欢听《风铃》', '我喜欢听的歌叫什么？'),
                ('我喜欢《咖啡》这首歌', '我喜欢听《咖啡》', '我喜欢听《咖啡》吗？'),
                ('我喜欢的电影是《一起开黑》', '我喜欢看《一起开黑》', '你知道我喜欢的那部电影吗？'),
                ('我喜欢玩的游戏是《小鱼》', '我喜欢玩《小鱼》', '我喜欢的游戏呢？'),
                ('我最喜欢的饮料是红茶', '我喜欢喝红茶', '我喜欢喝红茶吗？'),
                ('我最喜欢的食物是松饼', '我喜欢吃松饼', '我喜欢吃什么？')):
            with self.subTest(original=original):
                row, = proposals_for(original + '。')
                self.assertEqual((row.text, row.state), (original, 'active'))
                self.assertEqual(row.subject, personal_record('preference', short).subject)
                self.assertEqual(texts([row], question), [original])
        habit, song = proposals_for('我最喜欢的歌是《Remember》，聊音乐时别老反问。')
        self.assertEqual((habit.key, song.key), ('music/no_questions', 'taste/remember'))
        self.assertEqual(song.text, '我最喜欢的歌是《Remember》')
        self.assertEqual(habit.evidence, '聊音乐时别老反问')
        self.assertFalse(proposals_for('我喜欢的歌是《Remember》吗？'))
        self.assertFalse(proposals_for('她说我最喜欢的电影是《小鱼》。'))

    def test_a_title_does_not_switch_private_notes_or_speaking_habits(self):
        notes = '【聊吃喝时】口味\n【聊音乐时】音乐\n【聊电影时】电影\n【聊游戏时】游戏\n【倾诉时】倾诉'
        for q, scopes, expected in (
                ('《音乐游戏》这部电影讲的什么？', ('film',), '电影'),
                ('刚才我听了《一起开黑》。', ('music',), '音乐'),
                ('《我好难过》这首歌好听吗？', ('music',), '音乐'),
                ('你记得我们一起听过的歌吗？', ('music',), '音乐'),
                ('那次咱俩合唱的歌叫什么？', ('music',), '音乐'),
                ('我们上次一起看的片子叫什么？', ('film',), '电影'),
                ('你知道《Remember》吗？', ('music',), '音乐'),
                ('我喜欢《今天好累》。', (), ''),
                ('刚买了本《我好烦》。', (), ''),
                ('这部电影《我好烦》里的歌', ('film', 'music'), '音乐\n电影'),
                ('我现在很难过，我在听《电影》。', ('music', 'vent'), '音乐\n倾诉')):
            with self.subTest(q=q):
                self.assertEqual(memory_for_chat(notes, q), expected)
                self.assertEqual(voice_scopes(q), scopes)
                self.assertEqual(memory_for_chat(notes, '为什么？', [q]), expected)
                self.assertEqual(voice_scopes('为什么？', [q]), scopes)

    def test_misleading_old_work_tags_are_ignored_but_an_exact_title_is_recalled(self):
        sad = replace(personal_record('preference', '我喜欢听《我好难过》'), topic='倾诉时 聊音乐时')
        film = replace(personal_record('preference', '我喜欢看《音乐游戏》'), topic='聊游戏时 聊音乐时 聊电影时')
        genre = personal_record('preference', '我喜欢听摇滚')
        note = personal_record('preference', '我难过时喜欢一个人待着')
        genre_film = personal_record('preference', '我怕恐怖片')
        rows = [sad, film, genre, note, genre_film]
        for q, expected in (
                ('我有点委屈。', [note.text]), ('今天我好难过。', [note.text]),
                ('听一下《我好难过》吧。', [sad.text]), ('我最喜欢的歌叫什么？', [sad.text]),
                ('你记得我喜欢的电影吗？', [film.text]), ('我喜欢什么游戏？', []),
                ('《恐怖片》这首歌怎么样？', []), ('我听了《我难过时喜欢一个人待着》。', [])):
            self.assertEqual(texts(rows, q), expected, q)
        self.assertEqual(sad.topic, '倾诉时 聊音乐时')
        self.assertEqual(film.topic, '聊游戏时 聊音乐时 聊电影时')
        self.assertEqual(set(texts(rows, '我喜欢听什么歌？')), {genre.text, sad.text})

    def test_open_questions_respect_direction_and_type(self):
        for question, wanted in (
                ('我最喜欢吃什么？', {2, 7}), ('你记得我不喜欢吃什么吗？', {3}), ('有什么是我不吃的？', {3}),
                ('你记得我喜欢什么饮料吗', {4}), ('我平时不喝啥？', {5}), ('我喜欢喝什么', {4}),
                ('你还记得我喜欢看什么类型的电影吗', {0}), ('我不喜欢看什么电影？', {1}),
                ('我喜欢什么歌', {6}), ('我喜欢听《咖啡》吗？', {6}), ('我喜欢听咖啡吗？', {6}),
                ('你自己喜欢喝什么？', set()), ('八千代平时不喝什么？', set())):
            with self.subTest(question=question):
                self.assertEqual(set(texts(self.rows, question)), {self.rows[i].text for i in wanted})

    def test_two_questions_recall_only_the_listeners_side(self):
        for question, wanted in (
                ('我最喜欢吃什么？你呢？', {2, 7}), ('你最爱吃什么？那我呢？', {2, 7}),
                ('我最喜欢吃什么，你喜欢吃什么？', {2, 7}), ('我喜欢吃什么，你喜欢喝什么？', {2, 7}),
                ('你最爱吃什么，我平时最爱听什么歌？', {6}), ('我最喜欢吃什么？你呢', {2, 7}),
                ('我不喜欢看什么电影，你呢？', {1}), ('你忘记我喜欢喝什么了吗？', {4}),
                ('你忘记我爱吃苹果了吗？', {2}), ('我喜欢吃苹果，你呢？', set()),
                ('你爱吃苹果吗？', set()), ('我朋友说“我喜欢吃什么？你呢？”', set())):
            with self.subTest(question=question):
                self.assertEqual(set(texts(self.rows, question)), {self.rows[i].text for i in wanted})

    def test_food_in_the_same_turn_has_two_owners_and_no_extra_backstory(self):
        class Snapshot:
            def snapshot(_):
                return NotebookSnapshot(tuple(self.rows))
        for q in ('我最喜欢吃什么？你呢？', '你最喜欢吃什么？我呢？', '你最爱吃什么，我平时最爱听什么歌？'):
            food = '听' not in q
            prefs = {'learning_mode': 'auto', 'memory': '【聊吃喝时】我还爱吃小番茄'}
            turn = GrowthTurn(q, prefs, store=Snapshot())
            system, private, final = messages_for([dict(role='user', content=q)], dict(prefs, _growth=turn))
            self.assertIn('你喜欢松饼。', system['content'])
            self.assertNotIn('月读呈松饼形', system['content'])
            self.assertEqual('小番茄' in private['content'], food)
            self.assertEqual('苹果' in private['content'], food)
            self.assertEqual('《咖啡》' in private['content'], not food)
            self.assertNotIn('牛肉', private['content'])
            self.assertIn('两个人的口味', final['content'])
            self.assertFalse(turn.proposals or turn.ask)

    def test_unpunctuated_questions_never_become_tastes_or_model_suggestions(self):
        for question in ('我喜欢喝啥', '我不爱吃啥来着', '我喜欢喝咖啡对不对', '我喜欢吃苹果，对吧',
                         '我喜欢喝咖啡吗，还是红茶', '我爱看哪些类型的片子', '我喜欢的饮料有哪些',
                         '我讨厌吃的呢', '我不爱喝什么来着', '我平时都喜欢听啥歌呀', '我喜欢喝的是啥'):
            with self.subTest(question=question):
                growth = GrowthTurn(question, dict(learning_mode='auto'), store=unittest.mock.Mock(snapshot=NotebookSnapshot))
                self.assertFalse(growth.proposals)
                self.assertFalse(growth.ask)
        old = personal_record('preference', '我喜欢喝啥来着')
        self.assertFalse(texts([old], '推荐点喝的'))
        self.assertEqual(old.state, 'active')
        for statement in ('我喜欢看《你喜欢什么》', '我爱听《喝啥来着》', '我喜欢听《对不对》',
                          '我喜欢吃苹果，你呢？', '我喜欢喝红茶，推荐一部电影？'):
            self.assertEqual([r.text for r in proposals_for(statement)], [statement.split('，')[0]])

    def test_past_taste_questions_dont_mix_in_a_shared_event_or_another_singer(self):
        additions = [personal_record('preference', phrase) for phrase in (
            '我喜欢《Remember》', '我不喜欢你唱的《远山》', '我喜欢听你唱的《飞鸟》')]
        event = personal_record('event', '我们上周一起听过《海风》')
        rows = self.rows + additions + [event]
        for q, expected in (
                ('上次我说过喜欢你的哪首歌？', {8, 10}), ('我跟你说过我喜欢你的哪首歌吗', {8, 10}),
                ('我之前说过我最喜欢你唱的哪一首歌来着', {8, 10}), ('我说过不喜欢你的什么歌？', {9}),
                ('我上次说过不喜欢什么电影', {1}), ('你记不记得我以前说过最爱看哪部电影', {0}),
                ('你还记得我跟你说过我不喜欢喝什么吗？', {5}), ('上次我说过我喜欢喝牛奶吗？', {5}),
                ('之前跟你说过我最喜欢喝什么来着', {4}), ('我不记得了，上次我说过喝什么？', set()),
                ('上次我说过喜欢喝可乐吗？', set()), ('我朋友说过我喜欢喝什么？', set()),
                ('上次我说过她喜欢什么歌', set()), ('你上次说过喜欢什么歌？', set()),
                ('上次我没说过我喜欢什么歌', set()), ('我跟你说过我朋友喜欢喝什么吗', set()),
                ('我上次说过你喜欢喝什么？', set()), ('我们上周一起听过什么歌？', {11})):
            with self.subTest(q=q):
                self.assertEqual(set(texts(rows, q)), {rows[i].text for i in expected})
                self.assertFalse(proposals_for(q))
                selected = inspect_memory(rows, q).matches
                self.assertEqual(set(selected), {(rows[i].uid, rows[i].changed) for i in expected})
        self.assertEqual(texts(rows, '那不喜欢的呢？', previous=['上次我说过喜欢你的哪首歌？']),
                         [additions[1].text])
        self.assertEqual(texts(rows, '那你呢？', previous=['上次我说过喜欢你的哪首歌？']), [])
        self.assertEqual(proposals_for('我喜欢听你唱的《飞鸟》')[0].key, 'taste/飞鸟')

    def test_checking_a_taste_is_not_complimenting_yachiyo_or_asking_for_her_story(self):
        for question in ('上次我说过喜欢你的哪首歌？', '我最喜欢你唱的《Remember》吗？',
                         '我说过我不喜欢松饼吗？', '你还记得我上次提过最喜欢喝什么吗？'):
            packet = messages_for([dict(role='user', content=question)], {})
            self.assertIn(question, packet[-1]['content'])
            self.assertIn('他在问自己的喜好', packet[-1]['content'])
            self.assertNotIn('听到夸奖', packet[-1]['content'])
            self.assertNotIn('【一直记得的人和事】', packet[0]['content'])
            self.assertNotIn('在握手会当面', packet[0]['content'])
        for question in ('你最喜欢吃什么？', '你猜我喜欢听什么歌', '我喜欢你的歌，你会唱一小段吗？',
                         '我喜欢的歌也是你喜欢的吗？', '我很喜欢你的《Remember》，给我讲讲吧。'):
            packet = messages_for([dict(role='user', content=question)], {})
            self.assertNotIn('他在问自己的喜好', packet[-1]['content'], question)
            self.assertNotIn('听到夸奖', packet[-1]['content'], question)

    def test_an_order_a_plan_and_a_preference_are_three_different_records(self):
        events = [personal_record('event', text) for text in (
            '那天我喝了柠檬茶', '昨天我吃了草莓蛋糕', '昨晚我们约好喝果汁')]
        rows = self.rows + events
        for q, expected in (
                ('我不记得了，上次我说过喝什么？', events[0]), ('我上次吃了什么？', events[1]),
                ('你记不记得上次我们约好喝什么？', events[2]), ('我上次说过喜欢喝什么？', self.rows[4]),
                ('上次我说过我不喜欢喝什么？', self.rows[5]), ('她上次吃过什么？', None),
                ('你上次喝了什么？', None)):
            with self.subTest(q=q):
                self.assertEqual(texts(rows, q), [expected.text] if expected else [])
                self.assertFalse(proposals_for(q))
        for q in ('我喝了杯果汁', '我上次喝了柠檬茶', '昨天我吃了草莓蛋糕'):
            self.assertFalse(proposals_for(q))

    def test_short_followups_switch_taste_or_topic_and_respect_the_current_speaker(self):
        for previous, question, ids in (
                (['我喜欢喝啥'], '那吃的呢？', {2, 7}),
                (['我喜欢喝啥'], '那我不喜欢的呢', {5}),
                (['我喜欢喝什么？'], '有不喜欢的吗', {5}),
                (['我不爱吃什么？'], '喝的呢', {5}),
                (['我喜欢喝什么？', '那我不喜欢的呢？'], '吃的呢？', {3}),
                (['我不爱吃啥'], '我爱喝的呢？', {4}),
                (['我平时喜欢喝什么'], '那我不喜欢什么呢', {5}),
                (['我喜欢喝什么？'], '那电影呢？', {0}),
                (['我爱看哪些类型的片子'], '那歌呢', {6}),
                (['你最喜欢吃什么？'], '那我呢？', {2, 7}),
                (['我喜欢喝啥'], '那你呢？', set()),
                (['我喜欢喝什么？', '那你呢'], '吃的呢？', set()),
                (['我喜欢喝什么？', '换个话题，最近好累'], '那吃的呢？', set()),
                (['我喜欢喝什么？'], '算了，那吃的呢？', set()),
                (['她问我喜欢喝什么'], '不爱喝的呢？', set()),
                (['别用记忆，我喜欢喝什么？'], '不喜欢的呢', set()),
                (['我喜欢喝啥', '那我不喜欢的呢', '电影呢'], '那歌呢？', set())):
            with self.subTest(previous=previous, question=question):
                self.assertEqual(set(texts(self.rows, question, previous=previous)), {self.rows[i].text for i in ids})
                if len(previous) == 1:
                    self.assertEqual(set(inspect_memory(self.rows, question, previous[0]).matches),
                                     {(self.rows[i].uid, self.rows[i].changed) for i in ids})
        notes = '【聊吃喝时】吃喝记录\n【聊音乐时】音乐记录'
        self.assertEqual(memory_for_chat(notes, '那听的呢？', ['我喜欢喝什么']), '音乐记录')
        self.assertEqual(voice_scopes('那电影呢？', ['我不爱喝什么']), ('film',))

    def test_yes_no_question_can_find_contrary_evidence_but_not_unrelated_drinks(self):
        self.assertEqual(texts(self.rows, '我喜欢喝牛奶吗？'), [self.rows[5].text])
        self.assertEqual(texts(self.rows, '你记得我不喜欢喝红茶吗？'), [self.rows[4].text])
        self.assertFalse(texts(self.rows, '我喜欢喝可乐吗？'))
        self.assertFalse(texts(self.rows, '不考虑我的口味，喝什么好？'))

    def test_named_item_and_aspect_are_preserved_across_short_questions(self):
        extras = [personal_record('preference', q) for q in (
            '我不喜欢《雨夜》的结局', '我喜欢《雨夜》的配乐', '我喜欢《海风》的结局', '我不喜欢看《晴天》')]
        previous = '昨天我们一起看完了《雨夜》'
        for question, prior, wanted in (
                ('我喜欢《雨夜》的结尾吗？', '', extras[0]),
                ('我喜欢《雨夜》的开头吗？', '', None),
                ('我喜欢它的结局吗', previous, extras[0]),
                ('我喜不喜欢这部电影的配乐', previous, extras[1]),
                ('我喜欢它的结局吗？', '', None),
                ('我喜欢它的结局吗？', previous + '和《海风》', None),
                ('我喜欢它的结局吗？', '朋友说，' + previous, None),
                ('我喜欢它的结局吗？', '别用记忆，' + previous, None),
                ('我喜欢这部电影的结局吗', '昨天我们一起听完了《雨夜》', None),
                ('我喜不喜欢这部电影', previous, None),
                ('我喜不喜欢看恐怖片', '', self.rows[1]),
                ('我喝不喝牛奶', '', self.rows[5]),
                ('我爱不爱喝红茶', '', self.rows[4]),
                ('那我呢？', '你最喜欢喝红茶吗？', self.rows[4]),
                ('那我呢？', '你喜不喜欢看《晴天》', extras[3]),
                ('那我呢？', '他问你喜欢喝什么？', None),
                ('你爱不爱喝红茶', '', None)):
            with self.subTest(question=question, previous=prior):
                matches = inspect_memory(self.rows + extras, question, prior).matches
                self.assertEqual(matches, ((wanted.uid, wanted.changed),) if wanted else ())
                self.assertFalse(proposals_for(question))

    def test_recommendations_allow_exclusions_and_options_under_the_three_item_limit(self):
        fresh = [personal_record('preference', '我喜欢喝' + word) for word in ('汽水', '果汁', '可乐')]
        options = texts([*self.rows, *fresh], '今晚喝点什么？')
        self.assertEqual(len(options), 3)
        self.assertIn('我讨厌喝牛奶', options)
        self.assertTrue(set(options).issubset({r.text for r in fresh + self.rows[4:6]}))
        more = [personal_record('preference', '我不喝' + word) for word in ('汽水', '果汁', '可乐')]
        avoid = texts([*self.rows, *more], '有什么饮料推荐？')
        self.assertIn('我喜欢喝红茶', avoid)
        self.assertEqual(len(avoid), 3)
        self.assertEqual(set(texts(self.rows, '今晚吃什么？')), {self.rows[i].text for i in (2, 3, 7)})
        self.assertEqual(set(texts(self.rows, '换一个', previous=['今天喝点什么？'])),
                         {self.rows[i].text for i in (4, 5)})

    def test_old_missing_or_misleading_topic_labels_can_be_read_in_place(self):
        drink = replace(self.rows[4], topic='')
        work = replace(self.rows[6], topic='聊音乐时 聊吃喝时')
        rows = [drink, work]
        self.assertEqual(texts(rows, '我平时喜欢喝什么？'), [drink.text])
        self.assertEqual(texts(rows, '你记得我爱听什么吗？'), [work.text])
        self.assertEqual(inspect_memory(rows, '我喜欢喝什么？').matches, ((drink.uid, drink.changed),))
        self.assertEqual(drink.topic, '')
        self.assertEqual(work.topic, '聊音乐时 聊吃喝时')

    def test_sharing_a_new_taste_is_not_a_request_for_old_ones(self):
        for text in ('我不喝咖啡', '我爱吃松饼', '我不喜欢看喜剧片', '我喜欢听《Remember》',
                     '我喜欢吃苹果，也喜欢你一句一句跟我说', '我爱喝果汁，我喜欢吃松饼'):
            with self.subTest(text=text):
                self.assertFalse(inspect_memory(self.rows, text).matches)
        for text in ('我爱吃松饼，晚饭吃什么？', '我不想喝牛奶，帮我推荐点喝的',
                     '我喜欢看科幻片，给我选一部电影'):
            self.assertTrue(inspect_memory(self.rows, text).matches, text)

    def test_no_punctuation_before_feedback_or_a_request(self):
        for taste, request, habit in (('我讨厌吃香菜', '也不喜欢你老反问我', 'no_questions'),
                                      ('我喜欢你唱的《Remember》', '也喜欢你说话很自然', 'natural'),
                                      ('我不喜欢你唱的《海风》', '也不喜欢你总提作词作曲', 'no_credits')):
            for separator in ('', '，'):
                with self.subTest(taste=taste, separator=separator):
                    instruction, personal = proposals_for(taste + separator + request)
                    self.assertEqual((instruction.key, instruction.evidence), (habit, request))
                    self.assertEqual(personal.text, taste)
                    self.assertEqual((instruction.state, personal.state), ('active', 'active'))
        for text in ('我喜欢《咖啡》也喜欢喝咖啡', '我讨厌吃香菜也不喜欢喝咖啡'):
            self.assertEqual(proposals_for(text)[0].state, 'pending')
        for request, habit in (('但别跟我报作词作曲', 'no_credits'), ('你以后别总反问我', 'no_questions'),
                               ('不要总输出太多现实信息', 'no_credits')):
            text = '我喜欢听《Remember》' + request
            instruction, taste = proposals_for(text)
            self.assertEqual((instruction.key, instruction.evidence), (habit, request))
            self.assertEqual(taste.text, '我喜欢听《Remember》')
            self.assertEqual(dict(feedback(text)), {habit: True})
        for message, taste in (('我喜欢推理片帮我挑一部吧', '我喜欢推理片'),
                               ('我不喝咖啡给我推荐点别的', '我不喝咖啡'),
                               ('我爱喝红茶 你呢', '我爱喝红茶'),
                               ('我喜欢吃苹果但今天不想吃', '我喜欢吃苹果')):
            self.assertEqual([r.text for r in proposals_for(message)], [taste])
        self.assertEqual([r.text for r in proposals_for('我喜欢喝可乐但我不爱喝咖啡')],
                         ['我喜欢喝可乐', '但我不爱喝咖啡'])
        self.assertEqual(proposals_for('我喜欢喝可乐但是不爱喝咖啡')[0].state, 'pending')

    def test_keep_recipe_qualifiers_titles_and_subordinate_clauses_together(self):
        for message in ('我喜欢喝咖啡不要加糖', '我爱喝咖啡不用加奶', '我喜欢吃松饼不要放糖',
                        '我喜欢喝茶不要太甜', '我喜欢草莓松饼别再加糖了', '我喜欢朋友给我推荐的电影',
                        '我喜欢听《别再给我推荐这首歌》', '我喜欢看《不要说话，别总反问我》'):
            with self.subTest(message=message):
                self.assertEqual(separate_requests(message), message)
                self.assertEqual([r.text for r in proposals_for(message)], [message])
                self.assertFalse(list(feedback(message)))

    def test_named_song_is_not_a_reason_to_send_a_handwritten_food_note_or_apply_its_habit(self):
        notes = '【聊吃喝时】口味记录\n【聊音乐时】音乐记录'
        for question, scope, relevant in (('我喜欢听《咖啡》', 'music', '音乐记录'),
                                          ('想喝红茶', 'food', '口味记录'),
                                          ('你还记得我喜欢的是什么歌吗', 'music', '音乐记录')):
            with self.subTest(question=question):
                self.assertEqual(memory_for_chat(notes, question), relevant)
                self.assertEqual(voice_scopes(question), (scope,))
        self.assertNotIn('口味记录', memory_for_chat(notes, '《我不喝牛奶》讲了什么？'))

    def test_remember_title_variants_have_one_active_opinion_and_can_be_restored(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'one-song.db'
            store = MemoryStore(path, codec=lambda payload, **kw: payload)
            first, = store.add(proposals_for('我最喜欢的歌是remember。'))
            other, = store.add(proposals_for('我喜欢听《Remember Me》。'))
            latest, = store.add(proposals_for('我现在不喜欢听《リメンバー》了。'))
            self.assertEqual(first.subject, latest.subject)
            self.assertNotEqual(first.subject, other.subject)
            rows = store.records()
            self.assertEqual([r.uid for r in rows if r.state == 'replaced'], [first.uid])
            self.assertEqual(texts(rows, '我喜欢听《Remember Me》吗？'), [other.text])
            self.assertEqual(texts(rows, '我喜欢听Remember Me吗？'), [other.text])
            self.assertFalse(texts(rows, '我最喜欢你唱的那首歌叫什么？'))
            for q in ('我喜欢听《Remember》吗？', '我喜欢听remember吗？', '我喜欢《リメンバー》吗？'):
                self.assertEqual(texts(rows, q), [latest.text], q)
            prior = next(r for r in rows if r.uid == first.uid)
            store.change(prior, 'restore', reviewed=rows)
            self.assertEqual(texts(store.records(), '我喜欢听《Remember》吗？'), [first.text])
            current, = store.add(proposals_for('我很喜欢你唱的 REMEMBER。'))
            self.assertEqual(current.subject, first.subject)
            self.assertEqual(texts(store.records(), '我最喜欢你的哪首歌？'), [current.text])
            self.assertEqual(texts(store.records(), '我喜欢《Remember Me》吗？'), [other.text])

    def test_legacy_conflicting_aliases_do_not_rewrite_the_database_on_read(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'old-song.db'
            store = MemoryStore(path, codec=lambda payload, **kw: payload)
            old = replace(personal_record('preference', '我喜欢听remember'), changed='2026-01-01')
            newer = replace(personal_record('preference', '我不喜欢《Remember》'), changed='2026-02-01')
            waiting = replace(personal_record('preference', '我喜欢《リメンバー》', pending=True), changed='2026-03-01')
            with store._open(write=True) as db:
                store._write(db, 'memories', [old, waiting, newer])
            before = path.read_bytes()
            rows = store.records()
            self.assertEqual(rows, [waiting, newer, replace(old, state='replaced')])
            self.assertEqual(texts(rows, '我喜欢听remember吗？'), [newer.text])
            self.assertEqual(path.read_bytes(), before)
            store.change(waiting, 'delete')
            self.assertEqual(texts(store.records(), '我喜欢听《リメンバー》吗？'), [newer.text])

    def test_same_named_song_and_drink_can_be_updated_independently(self):
        def isolated(data, *, encrypt=False):
            return bytes(b ^ 25 for b in data)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'different-things.db'
            store = MemoryStore(path, codec=isolated)
            song, drink = store.add(proposals_for('我喜欢听《咖啡》，我不喝咖啡'))
            self.assertEqual(song.key, drink.key)
            self.assertNotEqual(song.subject, drink.subject)
            self.assertEqual({r.uid for r in store.records() if r.state == 'active'}, {song.uid, drink.uid})
            for check in ('我喜欢喝咖啡吗？', '你还记得我不喝什么吗？'):
                self.assertEqual(texts(store.records(), check), [drink.text])
            self.assertEqual(texts(store.records(), '我喜欢听《咖啡》吗？'), [song.text])
            change = GrowthTurn('我现在喜欢喝咖啡了', {'learning_mode': 'auto'}, store=store)
            self.assertEqual([v['内容'] for v in change.memories('我喜欢听什么歌？', (), ())], [song.text])
            change.commit()
            rows = MemoryStore(path, codec=isolated).records()
            self.assertEqual(texts(rows, '我喜欢喝咖啡吗？'), ['我现在喜欢喝咖啡了'])
            self.assertEqual(texts(rows, '我喜欢听《咖啡》吗？'), [song.text])
            self.assertEqual([r.text for r in rows if r.state == 'replaced'], [drink.text])

    @unittest.skipUnless(os.name == 'nt', 'Uses Windows user encryption')
    def test_encrypted_restart_across_all_providers_and_separate_author_profile(self):
        from tools.yachiyo_studio import register

        def send(provider, question):
            _, url, model = PROVIDERS[provider]
            profile = dict(provider=provider, endpoint=url or 'https://example.test/chat',
                           model=model or 'offline', learning_mode='auto', api_key='unit-only')
            turn = GrowthTurn(question, profile)
            reply = io.BytesIO(json.dumps({'choices': [{'message': {'content': '收到。'}}]}).encode())
            with patch('app.ai_assistant._open_chat', return_value=reply) as chat:
                complete([{'role': 'user', 'content': question}], dict(profile, _growth=turn))
                chat.assert_called_once()
                messages = json.loads(chat.call_args.args[0].data)['messages']
            turn.commit()
            data = json.loads(messages[1]['content'].split('\n', 1)[1])
            return [item['内容'] for item in data.get('与此刻有关的成长记录', [])], turn

        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, LOCALAPPDATA=folder):
            register()
            self.assertTrue(author_workspace())
            send('qwen', '我喜欢听《咖啡》但别跟我报作词作曲')
            send('custom', '我不喝咖啡')
            send('deepseek', '我喜欢喝红茶')
            send('qwen', '我和你刚刚看完了《雨夜》，我不喜欢它的结局')
            author = MemoryStore()
            before = author.records()
            self.assertEqual(len([r for r in before if r.book == 'habits']), 1)
            self.assertEqual(len([r for r in before if r.state == 'pending']), 1)
            self.assertNotIn('我喜欢喝红茶'.encode(), author.path.read_bytes())
            for provider in PROVIDERS:
                self.assertEqual(send(provider, '我喜欢听哪首歌？')[0], ['我喜欢听《咖啡》'])
                self.assertEqual(send(provider, '我喜欢喝咖啡吗？')[0], ['我不喝咖啡'])
                self.assertEqual(send(provider, '上次我说过我喜欢听《咖啡》吗？')[0], ['我喜欢听《咖啡》'])
                self.assertEqual(send(provider, '我跟你说过我最喜欢喝什么吗？')[0], ['我喜欢喝红茶'])
                self.assertEqual(send(provider, '上次我说过我喜欢喝咖啡吗？')[0], ['我不喝咖啡'])
                self.assertFalse(send(provider, '上次我说过喜欢你的哪首歌？')[0])
                self.assertEqual(send(provider, '我喜欢喝什么？')[0], ['我喜欢喝红茶'])
                self.assertFalse(send(provider, '我喜欢《雨夜》的结局吗？')[0])
                self.assertEqual(send(provider, '你今天想听什么歌？')[1].applied['no_credits'], ('no_credits', True))
            self.assertEqual(author.records(), before)
            with patch('sys.frozen', True, create=True):
                self.assertFalse(author_workspace())
                self.assertNotEqual(author.path, MemoryStore().path)
                self.assertFalse(send('qwen', '我喜欢喝什么？')[0])
                send('custom', '我喜欢喝可乐')
                self.assertEqual(send('deepseek', '我喜欢喝什么？')[0], ['我喜欢喝可乐'])
                send('qwen', '我最喜欢的歌是《Remember》，聊音乐时别老反问。')
                send('deepseek', '上次我们一起听了《一起开黑》。')
                self.assertEqual(send('qwen', '我喜欢的那首歌叫什么？')[0], ['我最喜欢的歌是《Remember》'])
                found, turn = send('custom', '你还记得我们一起听的歌吗？')
                self.assertEqual(found, ['上次我们一起听了《一起开黑》'])
                self.assertEqual(turn.applied['no_questions'], ('music/no_questions', True))
                self.assertEqual(turn.scopes, ('music',))
                self.assertNotIn('no_questions', send('deepseek', '来开黑吧。')[1].applied)
                self.assertFalse(send('qwen', '你记得我喜欢听《咖啡》吗？')[0])
            self.assertEqual(author.records(), before)
