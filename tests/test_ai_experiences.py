"""Shared memories belong to the person chatting, never to the released character."""
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_growth import GrowthTurn
from app.ai_learning import personal_record, proposals_for, recall
from app.ai_memory_store import MemoryStore, StoreError


CHOICES = '上次你选了《雨夜》，我选了《鲸落》'
WATCHED = '昨天我们一起看完了《雨夜》'
FIX = '我记错了，上次我们一起看的不是《雨夜》，是《夏日》。'


class ExperienceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        local = patch.dict(os.environ, LOCALAPPDATA=folder.name)
        local.start()
        self.addCleanup(local.stop)
        self.store = MemoryStore(Path(folder.name) / 'test.db', codec=lambda data, **kw: data)

    def turn(self, message, mode='auto'):
        return GrowthTurn(message, {'learning_mode': mode}, store=self.store)

    def request(self, question, previous=''):
        history = []
        if previous:
            history += [{'role': 'user', 'content': previous}, {'role': 'assistant', 'content': '嗯。'}]
        turn = self.turn(question)
        result = messages_for(history + [{'role': 'user', 'content': question}], {'_growth': turn})
        data = json.loads(result[1]['content'].split('\n', 1)[1])
        return [r['内容'] for r in data.get('与此刻有关的成长记录', [])], result, turn

    def test_paired_choices_preserve_words_speakers_and_title_boundaries(self):
        for phrase in (CHOICES, '上次我选的是《鲸落》，你选的是《雨夜》', '昨天我挑了《你，好吗？》；八千代选了《才怪》',
                       '上次我们俩都选了《鲸落》', '昨晚咱俩一起选好了《鲸落》'):
            with self.subTest(phrase=phrase):
                self.assertEqual([(r.text, r.kind, r.state) for r in proposals_for(phrase + '。')],
                                 [(phrase, 'event', 'active')])
        for message in ('你选《雨夜》，我选《鲸落》', '上次你选了《雨夜》', CHOICES + '？', CHOICES + '，对不对',
                        '我选了《雨夜》，我又选了《鲸落》', '我和朋友聊过，上次你选了《雨夜》，我选了《鲸落》',
                        '如果' + CHOICES, '上次一起挑片，你想看《雨夜》，我更想看《鲸落》。',
                        '比如说，' + CHOICES, '朋友说，' + CHOICES, '“' + CHOICES + '”', CHOICES + '，才怪'):
            with self.subTest(message=message):
                self.assertFalse(proposals_for(message))
        neutral = self.turn('你觉得呢')
        self.assertEqual(neutral.receive(CHOICES), CHOICES)
        self.assertFalse(neutral.commit())
        self.assertFalse(self.store.records())

    def test_quoted_titles_and_sarcasm(self):
        for text in ('我喜欢恐怖片，才怪', '我喜欢恐怖片。开玩笑的', '我喜欢恐怖片，逗你的', '我喜欢恐怖片，别当真'):
            turn = self.turn(text)
            self.assertFalse(turn.ask or turn.proposals)
            self.assertEqual(turn.receive('嗯。<yachiyo_note>{"kind":"preference","quote":"我喜欢恐怖片"}</yachiyo_note>'), '嗯。')
            self.assertFalse(turn.commit())
        self.assertEqual(proposals_for('我最喜欢你唱的《Remember》')[0].key, 'taste/remember')
        self.assertEqual(proposals_for('我不喜欢你唱的《Remember》')[0].key, 'taste/remember')
        self.assertEqual(proposals_for('我喜欢《你，好吗？》')[0].text, '我喜欢《你，好吗？》')
        self.assertEqual(proposals_for('我现在不喝咖啡了')[0].key, 'taste/咖啡')
        self.assertEqual([p.key for p in proposals_for('我喜欢看推理片，但我不喜欢血腥的')], ['taste/推理片', 'taste/血腥的'])

    def test_separate_choosing_listening_watching_and_promises(self):
        song = '我和你前天一起听过《Remember》'
        pact = '我们上次约好周末一起看电影'
        for event in (CHOICES, pact, song, '我最喜欢你唱的《Remember》', '我喜欢《雨夜》', '我们昨天一起看完了《辉夜姬物语》'):
            self.assertTrue(self.turn(event).commit(), event)
        for q in ('我们看过《雨夜》吗', '上次我们和朋友一起看了什么', '我们听过《鲸落》吗', '我们一起看过《Remember》吗',
                  '上次《雨夜》和《大海》你选哪部来着？', '你和彩叶上次选了什么', '你听过我最爱的歌吗',
                  '上次你和小夏选了什么', '你看过《辉夜姬物语》吗', '上次她选了哪部'):
            with self.subTest(q=q):
                self.assertEqual(self.request(q)[0], [])
        for q in ('上次你选了哪一部电影', '我们上次挑了哪部电影', '你当时选的什么来着', '《雨夜》是谁挑的？',
                  '《鲸落》和《雨夜》我们上次分别选了哪一部？'):
            found, prompt, turn = self.request(q)
            self.assertEqual(found, [CHOICES], q)
            self.assertNotIn(CHOICES, prompt[0]['content'])
            self.assertNotIn('自己选一项', prompt[-1]['content'])
            self.assertFalse(turn.ask or turn.proposals)
        for q in ('那我呢？', '那你呢？', '你挑的呢'):
            self.assertEqual(self.request(q, '上次你选了哪一部电影')[0], [CHOICES])
            self.assertEqual(self.request(q, '上次你和彩叶选了哪部')[0], [])
        self.assertEqual(self.request('我们上次约好了什么')[0], [pact])
        self.assertEqual(self.request('我们一起看过《辉夜姬物语》吗')[0], ['我们昨天一起看完了《辉夜姬物语》'])
        found, prompt, turn = self.request('我们一起听过《Remember》吗')
        self.assertEqual(found, [song])
        self.assertFalse(turn.references.knowledge or turn.ask or turn.proposals)
        self.assertIn('听过、看过和看完', prompt[-1]['content'])
        found, _, turn = self.request('《Remember》对你来说意味着什么')
        self.assertFalse(found)
        self.assertTrue(turn.references.knowledge)

    def test_denials_pause_only_the_named_experience_after_delivery(self):
        original, = self.turn(WATCHED).commit()
        song = '上回我和你一起听了《雨夜》'
        for text in (song, CHOICES, '我们上次约好周末一起看《雨夜》', '我喜欢《雨夜》', '别总反问我'):
            self.assertTrue(self.turn(text).commit())
        question = '我们一起看过《雨夜》吗？'
        for mode, action, statement in (('review', 'delete', '你记错了，我们根本没一起看过《雨夜》'),
                                        ('auto', 'retire', '我没说过我们一起看完了《雨夜》')):
            with self.subTest(mode=mode):
                turn = self.turn(statement, mode)
                self.assertFalse(turn.ask)
                history = [{'role': 'user', 'content': question}, {'role': 'assistant', 'content': '当然看完了《雨夜》呀。'},
                           {'role': 'user', 'content': statement}]
                prompt = messages_for(history, {'_growth': turn})
                self.assertNotIn(WATCHED, str(prompt))
                self.assertNotIn('当然看完', str(prompt))
                self.assertIn('没说过这件事' if mode == 'auto' else '没一起看过', prompt[-1]['content'])
                self.assertEqual(self.request(question)[0], [WATCHED])
                check, = turn.commit()
                self.assertEqual((check.kind, check.origin, check.state, check.enabled, check.targets),
                                 ('event', 'dispute', 'pending', False, original.version))
                self.assertFalse(self.turn('《雨夜》我们从来没看过').commit())
                for provider in ('qwen', 'deepseek', 'custom'):
                    follow = GrowthTurn(question, {'provider': provider, 'learning_mode': 'auto'}, store=self.store)
                    self.assertEqual(follow.memories(question, [], []), [])
                self.assertEqual(self.request('我们一起听过《雨夜》吗')[0], [song])
                self.assertEqual(self.request('上次《雨夜》是谁选的')[0], [CHOICES])
                self.assertEqual(self.request('我喜欢《雨夜》吗')[0], ['我喜欢《雨夜》'])
                self.assertEqual(self.request('我们上次约好什么')[0], ['我们上次约好周末一起看《雨夜》'])
                with self.assertRaises(ValueError):
                    self.store.change(check, 'accept')
                self.store.change(check, action)
                if action == 'retire':
                    self.assertEqual(self.request(question)[0], [])
                    old, = [r for r in self.store.records() if r.state == 'replaced']
                    self.assertEqual(old.text, WATCHED)
                    self.store.change(old, 'restore')
                self.assertEqual(self.request(question)[0], [WATCHED])
                self.assertFalse(any(r.origin == 'dispute' for r in self.store.records()))

    def test_partial_and_repeated_viewings_do_not_imply_completion(self):
        first, = self.turn('上周我们一起看了《雨夜》').commit()
        done, = self.turn(WATCHED).commit()
        song, = self.turn('我和你昨晚一起听完了《雨夜》').commit()
        complaint = '我和你其实没看完《雨夜》'
        check, = self.turn(complaint).commit()
        self.assertEqual(check.targets, done.version)
        self.assertEqual(self.request('我们看过《雨夜》吗')[0], [first.text])
        self.assertIn('没看完', self.request(complaint)[1][-1]['content'])
        self.assertEqual(self.turn('我们没听完《雨夜》').proposals[0].targets, song.version)
        self.store.change(check, 'delete')
        selection, = self.turn('昨晚我们没看过《雨夜》').commit()
        self.assertEqual(selection.origin, 'choose_event')
        self.assertEqual(set(self.request('我们看过《雨夜》吗')[0]), {done.text, first.text})
        self.assertEqual({r.targets for r in self.turn('我们从来没看过《雨夜》').commit()},
                         {first.version, done.version})
        self.assertNotIn(selection, self.store.records())
        self.assertFalse(self.request('我们看过《雨夜》吗')[0])
        self.assertEqual(self.request('我们听过《雨夜》吗')[0], [song.text])

    def test_disputing_a_viewing_keeps_unrelated_replies_in_this_window(self):
        for question, answer, removed in (
                ('我们听过《雨夜》吗', '那首歌我们昨天一起听了。', False),
                ('我们看过《雨夜》吗', '我们上次只看了一会儿。', False),
                ('是不是看完了《雨夜》？', '没有，我们没看完。', False),
                ('一起看完《雨夜》的预告片吗？', '当然看完了。', False),
                ('上次看完《雨夜》了吗？', '只看完了第三集。', False),
                ('上次看完《雨夜》了吗？', '看完的是《夏日》呀。', False),
                ('上次看完《雨夜》了吗？', '彩叶和我看完了。', False),
                ('上次看完《雨夜》了吗？', '嗯。', True),
                ('上次看的什么？', '当然看完了《雨夜》呀。', True)):
            with self.subTest(answer=answer):
                history = [{'role': 'user', 'content': question}, {'role': 'assistant', 'content': answer},
                           {'role': 'user', 'content': '我们没看完《雨夜》'}]
                messages = messages_for(history, {'_growth': self.turn(history[-1]['content'])})
                self.assertEqual(history[1] not in messages, removed)
                self.assertEqual(history[1]['content'], answer)

    def test_review_a_single_occurrence_without_withholding_the_rest(self):
        first, = self.turn('上周我们一起看完了《雨夜》').commit()
        second, = self.turn(WATCHED).commit()
        unrelated, = self.turn('我和你昨晚一起听完了《雨夜》').commit()
        complaint = '我和你昨晚根本没看完《雨夜》'
        for action in ('delete', 'retire'):
            review, = self.turn(complaint, 'review').commit()
            self.assertEqual((review.origin, review.state, review.enabled), ('choose_event', 'pending', False))
            self.assertEqual(set(review.targets.split()), {first.version, second.version})
            self.assertFalse(self.turn(complaint).commit())
            self.assertEqual(set(self.request('我们看过《雨夜》吗')[0]), {first.text, second.text})
            for method, uid in (('accept', ''), ('edit', first.version), ('retire', ''), ('retire', unrelated.version)):
                with self.assertRaises(ValueError):
                    self.store.change(review, method, target=uid)
            self.store.change(review, action, target=second.version if action == 'retire' else '')
            self.assertNotIn(review, self.store.records())
        self.assertEqual(self.request('我们看过《雨夜》吗')[0], [first.text])
        self.assertEqual(self.request('我们听过《雨夜》吗')[0], [unrelated.text])
        retired, = [r for r in self.store.records() if r.state == 'replaced']
        self.store.change(retired, 'restore')
        self.assertEqual(set(self.request('我们看过《雨夜》吗')[0]), {first.text, second.text})

    def test_occurrence_picker_never_silently_retargets_after_an_edit(self):
        first, = self.turn('上周我们一起看完了《雨夜》').commit()
        second, = self.turn(WATCHED).commit()
        question = '我们上次没看完《雨夜》'
        late = self.turn(question)
        pending, = self.turn(question).commit()
        self.store.change(first, 'edit', edited=personal_record('event', '上周我们一起看完了《晴天》'))
        self.assertFalse(late.commit())
        with self.assertRaises(StoreError):
            self.store.change(pending, 'retire', target=first.version)
        self.assertIn(pending, self.store.records())
        self.store.change(second, 'delete')
        self.assertNotIn(pending, self.store.records())
        self.assertEqual(self.request('我们一起看过《晴天》吗')[0], ['上周我们一起看完了《晴天》'])

    def test_ambiguous_or_reported_denials_never_create_new_events(self):
        original, = self.turn(WATCHED).commit()
        for text in ('我们没看过《雨夜》吗？', '我们没看过《雨夜》，对吧', '我跟朋友没看过《雨夜》',
                     '我跟你没看过《海边》', '我们没看过《雨夜》和《海边》', '我们可能没看过《雨夜》',
                     '假如我们没看过《雨夜》', '朋友说，我们没看过《雨夜》', '我没说过我们一起看完了',
                     '我没说过，我们一起看完了《雨夜》', '我没说过“我们一起看完了《雨夜》”',
                     '我什么时候说过我们一起看了《雨夜》', '我没说过我们没看过《雨夜》',
                     '我们没看过《雨夜》，开玩笑的', '我们没看过《雨夜》，别记', '我没说过我们一起看过《雨夜》吗？'):
            with self.subTest(text=text):
                turn = self.turn(text)
                self.assertFalse(turn.proposals or turn.ask)
                turn.receive('好。<yachiyo_note>{"kind":"event","quote":"' + text + '"}</yachiyo_note>')
                self.assertFalse(turn.commit())
        self.assertEqual(self.store.records(), [original])
        self.assertFalse(recall([personal_record('event', '我没说过我们一起看完了《雨夜》')], '我们一起看过《雨夜》吗？'))
        for title in ('《没有明天》', '《我不是药神》', '《你，好吗？》'):
            row, = self.turn('我们昨天一起看完了' + title).commit()
            check, = self.turn('我没和你一起看过' + title).commit()
            self.assertEqual(check.targets, row.version)
        items = self.turn('我们没看过《雨夜》，我喜欢红茶，别总反问我').proposals
        self.assertEqual({r.kind for r in items}, {'event', 'preference', 'habit'})

    def test_disputed_source_cannot_supply_a_title_or_overwrite_later_edits(self):
        source, suggestion = self.turn(WATCHED + '，我喜欢这部电影').commit()
        self.assertEqual(suggestion.reference, source.uid)
        denial = '我没说过我们一起看完了《雨夜》'
        late = self.turn(denial)
        check, = self.turn(denial).commit()
        pending, = [r for r in self.store.records() if r.kind == 'preference']
        self.assertEqual((pending.text, pending.reference, pending.state), ('我喜欢这部电影', '', 'pending'))
        self.assertFalse(self.request('我喜欢这部电影', WATCHED)[2].proposals[0].reference)
        self.store.change(source, 'edit', edited=personal_record('event', '昨天我们一起看了《夏日》'))
        self.assertFalse(late.commit())
        self.assertFalse(any(r.origin == 'dispute' for r in self.store.records()))
        with self.assertRaises(StoreError):
            self.store.change(check, 'retire')
        self.assertEqual(self.request('我们一起看过《夏日》吗？')[0], ['昨天我们一起看了《夏日》'])

    def test_progress_stays_with_its_own_work_and_action(self):
        early = '上次我们一起看了《雨夜》，只看了十分钟，还没看完'
        latest = '我和你昨晚看到《雨夜》第三集'
        song = '我们一起听了《雨夜》，只听了开头'
        first, = self.turn(early).commit()
        self.assertEqual(first.text, early)
        self.assertEqual(self.request('我们上次一起看了多长时间')[0], [early])
        self.assertFalse(self.request(latest)[0])
        self.turn(latest).commit()
        self.turn(song).commit()
        for query in ('上次我们一起看到哪集了', '我们《雨夜》看到第几集了？', '我们上次一起看到哪儿了',
                      '你记得《雨夜》我们看到哪了吗？', '上次我们看到第几集了？', '《雨夜》看到哪了'):
            found, prompt, turn = self.request(query)
            self.assertEqual(found, [latest], query)
            self.assertIn('他在问进度', prompt[-1]['content'])
            self.assertFalse(turn.ask or turn.proposals)
        self.assertEqual(self.request('我们上次听到哪了')[0], [song])
        self.assertEqual(self.request('我们听完《雨夜》了吗？')[0], [song])
        other = '我和你一起看到《星空》第四集'
        self.turn(other).commit()
        self.assertEqual(self.request('我们上次一起看到哪了')[0], [other])
        self.assertEqual(self.request('我们上次《雨夜》看到哪了')[0], [latest])
        self.assertFalse(self.request('上次你看到第几集了？')[0])
        self.assertFalse(self.request('我们《假日》看到哪了？')[0])
        updated, = self.turn('我们一起看了《雨夜》，好像只看到第九集').commit()
        self.assertEqual((updated.state, updated.text), ('pending', '我们一起看了《雨夜》，好像只看到第九集'))
        self.assertEqual(self.request('《雨夜》看到哪了')[0], [latest])
        self.store.change(first, 'edit', edited=personal_record('event', '上次我们一起看了《雨夜》，只看了五分钟'))
        self.assertEqual(self.request('《雨夜》看到哪了')[0], [latest])

    def test_explicit_partial_progress_is_not_the_disputed_completion(self):
        done, = self.turn(WATCHED).commit()
        statement = '我们没看完《雨夜》，只看到第五集'
        check, progress = self.turn(statement).commit()
        self.assertEqual(check.targets, done.version)
        self.assertEqual((progress.text, progress.state), (statement, 'active'))
        self.assertEqual(self.request('我们上次看到第几集了？')[0], [statement])
        self.assertFalse(self.turn('我没有说过我们一起看完了《雨夜》').commit())
        self.store.change(check, 'retire')
        self.assertEqual(self.request('我们一起看完《雨夜》了吗')[0], [statement])
        check, = self.turn('我们从没看过《雨夜》').commit()
        self.assertEqual(check.targets, progress.version)
        self.assertFalse(self.request('《雨夜》看到哪了')[0])
        song = '咱俩没听完《风》，只听到副歌'
        self.assertEqual(self.turn(song).commit()[0].text, song)
        self.assertEqual(self.request('上次我们《风》听到哪了')[0], [song])
        self.assertFalse(self.turn('我没说过我们一起看完了《鲸落》，只看到第三集').commit())

    def test_trailers_discussions_games_and_promises_do_not_prove_playback(self):
        entries = {'我们之前约好看哪部': '我们约好下次一起看《雨夜》',
                   '我们昨晚一起聊了什么': '昨晚我们一起聊了《雨夜》',
                   '上次我们一起玩了什么': '我和你刚一起玩了《雨夜》',
                   '我们一起看过《雨夜》的预告吗': '我和你上次看完了《雨夜》的预告片',
                   '我们上次一起听过《雨夜》的主题曲吗': '我和你一起听了《雨夜》的主题曲'}
        for text in entries.values():
            row, = self.turn(text).commit()
            self.assertEqual(row.state, 'active')
        for query, expected in entries.items():
            self.assertEqual(self.request(query)[0], [expected], query)
        for q in ('我们一起看过《雨夜》吗？', '我们上次一起听过《雨夜》吗？', '我们一起看完《雨夜》了吗？'):
            self.assertFalse(self.request(q)[0], q)
        for text in ('我和你上次看到《雨夜》上线的消息', '我们没一起看过《雨夜》', FIX,
                     '我们明天一起看到《雨夜》第四集吧', '我们约好下次一起看《雨夜》吧',
                     '我们一起玩了《雨夜》吧', '我们一起看了《雨夜》，只看了十分钟吗？'):
            self.assertFalse(self.turn(text).proposals, text)

    def test_real_discussion_or_viewing_does_not_put_the_listener_inside_the_story(self):
        watched = '我们一起看完了《辉夜姬物语》'
        discussion = '我们上次一起讨论过彩叶和辉夜吃松饼的那段'
        for text in (watched, discussion, WATCHED):
            saved, = self.turn(text).commit()
            self.assertEqual((saved.kind, saved.state), ('event', 'active'))
        before = self.store.records()
        for text in ('彩叶和辉夜一起吃过松饼', '我和彩叶一起听过《Remember》', '你和辉夜一起听过《Remember》',
                     '彩叶和我一起看完了《雨夜》', '我们在小说里一起吃过松饼', '原作里，我们一起看完了《雨夜》',
                     '我和你在电影里一起看过花火', '八千年前我们一起看了流星雨', '我们在月读一起听过你的歌',
                     '我梦见我们一起看完了《雨夜》', '假设我们一起看完了《雨夜》', '你说我们一起看完了《雨夜》',
                     '你之前说我们一起看了《雨夜》', '你之前说，我们一起看完了《雨夜》',
                     '我们以后一起看《雨夜》', '我想和你一起看电影', '我们准备一起看《雨夜》了'):
            with self.subTest(text=text):
                turn = self.turn(text)
                self.assertFalse(turn.proposals or turn.ask)
                turn.receive('嗯。\n<yachiyo_note>' + json.dumps({'kind': 'event', 'quote': text}) + '</yachiyo_note>')
                self.assertFalse(turn.commit())
        self.assertEqual(before, self.store.records())
        for text in ('原作里，我们一起看完了《雨夜》吗？', '你和彩叶一起吃过什么？',
                     '我梦见我们一起看完了《雨夜》', '我们一起吃过什么？'):
            self.assertFalse(self.request(text)[0], text)
        self.assertEqual(self.request('我们一起看过《辉夜姬物语》吗？')[0], [watched])
        self.assertEqual(self.request('你还记得我们上次讨论过什么吗？')[0], [discussion])

    def test_pending_singing_and_listening_have_different_evidence(self):
        heard = '我们昨天一起听了《Remember》'
        sang = '我和你刚才一起唱了《Remember》'
        self.turn(heard).commit()
        for kind in ('habit', 'preference', 'event'):
            turn = self.turn(sang)
            self.assertTrue(turn.ask)
            note = {'kind': kind, 'quote': sang}
            if kind == 'habit':
                note['key'] = 'natural'
            turn.receive('好。\n<yachiyo_note>' + json.dumps(note) + '</yachiyo_note>')
            saved = turn.commit()
            if kind != 'event':
                self.assertFalse(saved)
                continue
            pending, = saved
            self.assertEqual((pending.kind, pending.state, pending.origin), ('event', 'pending', 'model'))
            self.assertFalse(self.request('我们上次一起唱过《Remember》吗？')[0])
            self.store.change(pending, 'accept')
        for query in ('我们上次一起唱过《Remember》吗？', '你陪我唱过《Remember》吗？', '还记得我们上次一起唱过什么吗'):
            self.assertEqual(self.request(query)[0], [sang], query)
        for query in ('你和我一起听过《Remember》吗？', '我们一起听过你唱的《Remember》吗？'):
            self.assertEqual(self.request(query)[0], [heard], query)
        for query in ('你还想唱《Remember》吗？', '你还愿意唱《Remember》吗？', '你唱《Remember》唱腻了吗？'):
            self.assertFalse(self.request(query)[0], query)

    def test_asking_about_a_promise_without_a_date_still_only_retrieves_the_promise(self):
        agreed = '我们已经说好下次一起看《雨夜》了'
        discussed = '我们昨晚一起聊了《雨夜》'
        code = '以后咱俩的暗号是小海星'
        for value in (agreed, discussed, '我们一起看完了《雨夜》的预告片', WATCHED, code):
            self.assertEqual(self.turn(value).commit()[0].state, 'active')
        self.assertEqual(self.request('我们约好的暗号是啥？')[0], [code])
        for question in ('我们约好看《雨夜》了吗？', '我们约好下次一起看《雨夜》了吗？'):
            self.assertEqual(self.request(question)[0], [agreed])
        self.assertEqual(self.request('我们一起看过《雨夜》吗？')[0], [WATCHED])
        self.assertEqual(self.request('我们上次一起聊过《雨夜》吗？')[0], [discussed])

    def test_legacy_fictional_events_are_not_recalled_or_deleted(self):
        old = [personal_record('event', t) for t in ('我和你在小说里一起看完了《雨夜》', '你之前说我们一起看了《雨夜》')]
        self.store.add(old)
        before = self.store.records()
        self.assertEqual(len(before), 2)
        self.assertFalse(self.request('我们一起看过《雨夜》吗？')[0])
        self.assertEqual(before, self.store.records())

    def test_correcting_the_work_keeps_the_progress_and_recording_time(self):
        for text in ('上次我们一起看了《雨夜》，只看到第三集，还没看完', '我们没看完《雨夜》，只看到第五集',
                     '我和你上次看到《雨夜》第三集', '我们一起看了《雨夜》，只看了十分钟'):
            with self.subTest(text=text):
                self.store.clear('memories')
                event, = self.turn(text).commit()
                fixed, = self.turn(FIX).commit()
                self.assertEqual(fixed.text, text.replace('雨夜', '夏日'))
                self.assertEqual(fixed.first_recorded, event.first_recorded)
                self.assertEqual(self.request('我们《夏日》看到哪了')[0], [fixed.text])
                self.assertEqual(self.request('我们《雨夜》看到哪了')[0], [])
                self.assertFalse(self.turn('我们没有一起看完《夏日》').proposals)
                check, = self.turn('我们根本没有一起看过《夏日》').proposals
                self.assertEqual(check.targets, fixed.version)
        for text in ('我们没有一起看《雨夜》', '我们一起看了《雨夜》，才怪，没看', '我没说过我们一起看完了《雨夜》'):
            self.assertFalse(proposals_for(FIX, records=[personal_record('event', text)]))

    def test_progress_does_not_absorb_other_facts_or_dialogue_habits(self):
        text = '我们一起看了《雨夜》，只看了一半'
        rows = proposals_for(text + '，我不喜欢它的结局，别总反问我')
        self.assertEqual({r.kind for r in rows}, {'event', 'preference', 'habit'})
        event, = [r for r in rows if r.kind == 'event']
        preference, = [r for r in rows if r.kind == 'preference']
        self.assertEqual((event.text, preference.reference, preference.state), (text, event.uid, 'pending'))
        self.assertNotIn(text, next(r.evidence for r in rows if r.kind == 'habit'))
        for tail in ('只听了十秒', '他只看到第三集', '别学这个', '下回再看', '下次看到第八集'):
            items = proposals_for('我和你一起看了《雨夜》，' + tail)
            self.assertFalse(any(tail in r.text for r in items if r.kind == 'event'))

    def test_delivery_words_do_not_stand_in_for_an_unquoted_title(self):
        song = '我们上次一起听了《Remember》'
        for text in (song, WATCHED, CHOICES, '平时一次只说一句'):
            self.turn(text).commit()
        for question, expected in (
                ('这次详细说说，我们上次一起听了什么歌？', song),
                ('我们上次一起听的是哪首歌？这次只说一句。', song),
                ('麻烦你告诉我，我们上回一起听了啥歌？', song),
                ('这次只说歌名，我们上次一起听的是哪一首？', song),
                ('请帮我回忆一下我们上回一起看的是啥电影？', WATCHED),
                ('我一下想不起来了，咱俩上次一起看过哪部电影呀？', WATCHED),
                ('用一句话告诉我上次你选的哪部电影？', CHOICES)):
            found, messages, turn = self.request(question)
            self.assertEqual(found, [expected], question)
            self.assertNotIn(expected, messages[0]['content'])
            self.assertFalse(turn.ask or turn.proposals, question)
            if '详细' in question:
                self.assertFalse(turn.one_sentence)
            if '只说一句' in question or '用一句话' in question:
                self.assertTrue(turn.one_sentence)
        for question in ('这次详细说说，我们上次一起听的是不是夜曲？', '我们上次一起听的是不是夜曲？只说一句。',
                         '请帮我回忆一下我们上次在商场一起听了什么歌？', '我忘了，咱俩上次一起看过星际穿越吗？',
                         '麻烦你告诉我，我上次和同学一起看了啥？', '上次咱俩看的电影是不是《告诉我》？'):
            self.assertFalse(self.request(question)[0], question)

    def test_comparison_keeps_each_activity(self):
        for text in (CHOICES, WATCHED, '前天我们一起看完了《夏日》', '上星期咱俩看完了《晚霞》', '上次咱俩看完了《云》'):
            self.turn(text).commit()
        found, _, turn = self.request('我们上次选的和看的分别是哪两部')
        self.assertEqual(len(found), 3)
        self.assertIn(CHOICES, found)
        self.assertTrue(any('看完' in text for text in found))
        self.assertFalse(turn.ask or turn.proposals)

    def test_unquoted_titles_and_story_requests_do_not_match_on_activity_alone(self):
        song = '上次咱俩一起听完了《Remember》'
        for text in (song, WATCHED, CHOICES):
            self.turn(text).commit()
        for question in ('我们上次看过星际穿越吗', '记得上次咱俩在游乐场一起看过的烟花吗', '咱们上次一起听的是不是夜曲',
                         '讲讲《Remember》这首歌的故事', '《Remember》第一次在什么地方唱的'):
            self.assertFalse(self.request(question)[0], question)
        for question, expected in (('咱们上次看过雨夜吗', WATCHED), ('上次我们一起听的是不是Remember', song),
                                   ('记得上次咱俩选电影吗', CHOICES)):
            self.assertEqual(self.request(question)[0], [expected], question)

    def test_revision_applies_after_commit_retains_date_and_restores(self):
        old = replace(proposals_for(WATCHED)[0], changed='2024-08-30T15:20:35.000001+08:00')
        self.store.add([old])
        choice = self.turn(CHOICES).commit()[0]
        turn = self.turn(FIX)
        self.assertEqual(turn.memories(FIX, [], []), [])
        self.assertIn(old, self.store.records())
        active = turn.commit()[0]
        self.assertFalse(active.targets or active.evidence)
        self.assertNotIn('雨夜', active.key)
        rows = self.store.records()
        self.assertIn(choice, rows)
        previous = next(row for row in rows if row.state == 'replaced')
        self.assertEqual(previous.text, WATCHED)
        self.assertEqual(recall(rows, '我们看过《夏日》吗'), [
            {'种类': '共同经历', '内容': '昨天我们一起看完了《夏日》', '记录日期': '2024-08-30'}])
        self.assertFalse(recall(rows, '我们看过《雨夜》吗'))
        self.store.change(previous, 'restore')
        self.assertEqual(self.request('我们看过《雨夜》吗')[0], [WATCHED])
        self.assertFalse(self.request('我们看过《夏日》吗')[0])
        self.assertEqual(self.request('上次我选了什么')[0], [CHOICES])
        self.turn(WATCHED).commit()
        self.assertEqual(sum(r.state == 'active' for r in self.store.records()), 2)

    def test_reversed_choices_require_both_speakers_and_exact_titles(self):
        old = self.turn(CHOICES).commit()[0]
        watched = self.turn(WATCHED).commit()[0]
        reversed_picks = '上次你选了《鲸落》，我选了《雨夜》'
        for text in ('你说反了，我挑的是《雨夜》，你挑的是《鲸落》', '我记反了，上次你选的《鲸落》，我选的《雨夜》',
                     '我把咱俩的选择弄反了，八千代选的是《鲸落》，我选了《雨夜》。'):
            correction, = self.turn(text).proposals
            self.assertEqual((correction.text, correction.targets, correction.state),
                             (reversed_picks, old.version, 'active'))
        for text in ('我记反了，你选了《雨夜》，我选了《鲸落》', '我记反了，我选了《雨夜》，你选了《晴天》',
                     '你说反了', '说反了，我选的是《雨夜》', '我记反了，我选的是《雨夜》，你选的是《鲸落》？'):
            self.assertFalse(any(p.targets for p in self.turn(text).proposals), text)
        uncertain = self.turn('我可能记反了，那天你选了《鲸落》，我选了《雨夜》').commit()[0]
        self.assertEqual(uncertain.state, 'pending')
        self.assertEqual(self.request('我上次选了哪部？')[0], [CHOICES])
        self.store.change(uncertain, 'accept')
        self.assertIn(watched, self.store.records())
        self.assertEqual(self.request('我上次选了哪部？')[0], [reversed_picks])
        self.assertEqual(self.request('那你呢？', '我上次选了哪部？')[0], [reversed_picks])
        self.assertEqual(sum(r.state == 'replaced' for r in self.store.records()), 1)

    def test_reviewed_uncertain_multiple_and_stale_targets(self):
        original = self.turn(WATCHED).commit()[0]
        for text in ('不是《雨夜》，昨天我们一起看完的是《夏日》。', '我说错了，上次不是一起看《雨夜》，是《夏日》。',
                     '那天我们没看《雨夜》，只看了《夏日》', '我记错了，昨天我们看的是《夏日》，不是《雨夜》。'):
            revision = self.turn(text)
            self.assertEqual([r.text for r in revision.proposals], ['昨天我们一起看完了《夏日》'], text)
        for text, mode in ((FIX, 'review'), ('我可能记错了，咱俩看的不是《雨夜》是《夏日》', 'auto')):
            review = self.turn(text, mode).commit()[0]
            self.assertEqual(review.state, 'pending')
            self.assertEqual(self.request('我们看过《雨夜》吗')[0], [WATCHED])
            self.assertFalse(self.request('我们看过《夏日》吗')[0])
            self.store.change(review, 'delete')
            self.assertEqual(self.store.records(), [original])
        late = self.turn(FIX)
        second = self.turn('上星期咱俩看了《雨夜》').commit()[0]
        ambiguous = self.turn(FIX).commit()[0]
        self.assertEqual(ambiguous.state, 'pending')
        self.assertEqual(set(ambiguous.targets.split()), {original.version, second.version})
        with self.assertRaises(StoreError):
            self.store.change(ambiguous, 'accept')
        self.store.change(ambiguous, 'accept', target=original.version,
                          edited=personal_record('event', '昨天我们一起看了《夏天》'))
        self.assertIn(second, self.store.records())
        self.assertEqual(self.request('我们看过《夏天》吗')[0], ['昨天我们一起看了《夏天》'])
        before = self.store.records()
        self.assertFalse(late.commit())
        self.assertTrue(late.warning)
        self.assertEqual(before, self.store.records())

    def test_mismatched_correction_and_manual_revision(self):
        row = self.turn(WATCHED).commit()[0]
        for text in ('我记错了，咱俩听的不是《雨夜》，是《夏日》', '我们看到的是《星空》，不是《雨夜》吗？',
                     '我和同学看的不是《雨夜》，是《晚霞》', '你和彩叶看的不是《雨夜》，是《夏日》',
                     '如果我们看的不是《雨夜》，是《夏日》', '假如' + FIX, FIX + '，才怪', '忘掉' + FIX):
            self.assertFalse(any(p.targets for p in self.turn(text).proposals), text)
        self.store.change(row, 'edit', edited=personal_record('event', '我们俩上周看了《晚霞》'))
        replaced = next(r for r in self.store.records() if r.state == 'replaced')
        self.assertFalse(self.request('我们看过《雨夜》吗')[0])
        self.store.change(replaced, 'restore')
        self.assertFalse(self.request('我们看过《晚霞》吗')[0])
        self.assertEqual(self.request('我们看过《雨夜》吗')[0], [WATCHED])


if __name__ == '__main__':
    unittest.main()
