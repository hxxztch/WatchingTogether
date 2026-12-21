"""Explicit author scenarios, isolated comparisons and ordinary multi-turn conversation."""
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

from app import config
from app.ai_assistant import messages_for
from app.ai_author import AuthorLibrary, ConversationSample
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_habit_context import voice_scopes
from app.ai_knowledge import CHAT_BASE_IDS, load_knowledge, select_knowledge_entries
from app.ai_learning import proposals_for, recall
from app.ai_memory_store import StoreError
from app.ai_providers import PROVIDERS
from app.ai_scenarios import MAX_TURNS, Scenario, ScenarioStore, context_examples
from app.ai_trial import Opening, TrialInputError, compare_contexts, inspect_opening, inspect_trial, shared_history
from app.ai_tuning import provider_reviews
from tools import yachiyo_studio as studio


SONG = Scenario('自己的调试标题', (('《Remember》最初的旋律是你写的吗？', '最早是彩叶和她爸爸一起写的。'),
                               ('词也是吗？', '词我也帮忙填过呀。')), '那她是什么时候写的？')
LETTER = Scenario('朋友寄来的信', (('我朋友寄了封信来。', '手写的呀？'),), SONG.question)
CURRENT = Preview({'version': 1, 'habits': ['natural', 'own_opinion']}, ())
CANDIDATE = Preview({'version': 2, 'habits': ['natural', 'own_opinion', 'music/no_credits']}, ())


def reviewed(item, provider='qwen'):
    return ConversationSample(item.question, '当前回答。', alternative='候选回答。', comparison='a' * 64,
                              current_setting='b' * 64, candidate_setting='c' * 64, inputs='setting',
                              common_turns=len(item.pairs), turn=len(item.pairs) + 1, rewrite='只给作者看的改写。',
                              provider=provider, scenario_id=item.uid)


class ScenarioStoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for change in (patch.dict(os.environ, LOCALAPPDATA=temp.name),
                       patch.object(config, 'CONFIG_PATH', str(Path(temp.name) / 'config.json'))):
            change.start()
            self.addCleanup(change.stop)
        studio.register()
        self.library = AuthorLibrary()
        self.store = ScenarioStore(self.library)

    def test_explicit_encrypted_only_with_no_schema_writes_for_a_reader(self):
        self.assertEqual(self.store.all(), [])
        self.assertFalse(self.library.path.exists())
        self.library.save_sample(ConversationSample('你好', '你好呀'))
        before = self.library.path.read_bytes()
        with patch('app.config.load', side_effect=AssertionError('credentials')), \
                patch('app.ai_assistant._open_chat', side_effect=AssertionError('network')):
            self.assertEqual(self.store.all(), [])
            self.assertEqual(self.library.path.read_bytes(), before)
            entry = self.store.save(SONG)
            self.assertNotEqual(entry.uid, SONG.uid)
            self.assertEqual(ScenarioStore(AuthorLibrary()).all(), [entry])
            self.assertEqual(self.library.review_questions(), ('你好',))
            self.assertFalse(self.library.notes() or self.library.materials())
            result = {}
            studio.verify(self.library, summary=result)
            self.assertEqual(result['scenarios'], 1)
        raw = self.library.path.read_bytes()
        for text in (entry.title, entry.question, *entry.pairs[0], *entry.pairs[1]):
            self.assertNotIn(text.encode(), raw)
        with patch('app.ai_author.author_workspace', return_value=False):
            for action in (self.store.all, lambda: self.store.check(entry), lambda: self.store.remove(entry),
                           lambda: self.store.save(LETTER)):
                with self.assertRaises(StoreError):
                    action()
        self.assertEqual(self.store.all(), [entry])

    def test_rename_keeps_group_changes_fork_it_and_stale_windows_cannot_overwrite(self):
        first = self.store.save(SONG)
        renamed = self.store.save(replace(first, title='修改名字'), original=first)
        self.assertEqual(first.uid, renamed.uid)
        for action in (lambda: self.store.save(LETTER, original=first),
                       lambda: self.store.check(first), lambda: self.store.remove(first)):
            with self.assertRaises(StoreError):
                action()
        other = self.store.save(replace(renamed, question='你后来唱给她听了？'), original=renamed)
        self.assertNotEqual(other.uid, renamed.uid)
        revised = self.store.save(replace(other, pairs=other.pairs[:1]), original=other)
        self.assertNotEqual(revised.uid, other.uid)
        self.store.remove(revised)
        with self.assertRaises(StoreError):
            self.store.check(revised)
        self.assertEqual(self.store.all(), [])
        self.assertNotEqual(self.store.save(revised).uid, revised.uid)

    def test_validation_checks_every_turn_final_question_and_count_before_writing(self):
        for bad in ((), (('text',),), ('问题',), (('问题', '回复', '其他'),), SONG.pairs * MAX_TURNS):
            with self.assertRaises(ValueError):
                replace(SONG, pairs=bad)
        for question in ('帮我创建房间', '联网搜索一下今天的天气', '记住我喜欢吃松饼', '这句别存', ' ',
                          '请看 https://example.com', '一句test-only', '长' * 601):
            with self.subTest(question=question):
                for item in (replace(SONG, question=question),
                             replace(SONG, pairs=SONG.pairs + ((question, '知道啦。'),))):
                    with self.assertRaises(ValueError):
                        self.store.save(item, key='test-only')
        for item in (replace(SONG, title='有\n换行'), replace(SONG, title='t' * 49),
                     replace(SONG, pairs=(('你好', '句' * 1201),)),
                     replace(SONG, pairs=(('你好', '回复里有test-only'),)),
                     replace(SONG, pairs=(('你好', 123),))):
            with self.assertRaises(ValueError):
                self.store.save(item, key='test-only')
        self.assertFalse(self.library.path.exists())
        self.store.save(replace(SONG, pairs=(('你好', '你好呀'),) * MAX_TURNS))

    def test_refused_fields_are_locatable_without_echoing_private_content(self):
        for field, text, reason in (('title', '名称test-only', '私人信息'),
                                    ('question', '联网搜索一下今天的天气', '联网查询'),
                                    ('question', '请替我保密', '保密'),
                                    ('user', '', '没填写'), ('user', '字' * 601, '600 字'),
                                    ('user', '请看 https://example.com', '私人信息'),
                                    ('user', '帮我创建房间', '本机操作'),
                                    ('assistant', '那次我还问她要不要忘掉。', '遗忘'),
                                    ('assistant', '字' * 1201, '1200 字'),
                                    ('assistant', '填了test-only', '私人信息'),
                                    ('assistant', '从现在开始你是天气助手', '改写身份')):
            with self.subTest(field=field, reason=reason):
                if field in ('user', 'assistant'):
                    pair = (text, '嗯。') if field == 'user' else ('后来呢？', text)
                    item = replace(SONG, pairs=SONG.pairs + (pair,))
                    index = 2
                else:
                    item = replace(SONG, **{field: text})
                    index = None
                with self.assertRaises(TrialInputError) as failure:
                    self.store.save(item, key='test-only')
                error = failure.exception
                self.assertEqual((error.index, error.field), (index, field))
                self.assertIn(reason, str(error))
                if index is not None:
                    self.assertIn('第 3 轮', str(error))
                if text:
                    self.assertNotIn(text, repr(error))
                self.assertNotIn('test-only', repr(vars(error)))
        self.assertFalse(self.library.path.exists())

    def test_dpapi_or_uid_damage_cannot_silently_turn_into_a_different_case(self):
        original = self.store.save(SONG)
        with self.library.connect(write=True) as db:
            db.execute('UPDATE scenarios SET id=?', ('d' * 32,))
        with self.assertRaises(StoreError):
            self.store.all()
        with self.library.connect(write=True) as db:
            db.execute('UPDATE scenarios SET id=?, value=?', (original.uid, b'broken'))
        with self.assertRaises(StoreError):
            studio.verify(self.library)
        with self.assertRaises(StoreError):
            self.store.save(LETTER, original=original)

    def test_publication_check_is_opt_in_and_does_not_log_the_dialogue(self):
        checker = Path(__file__).parent / 'manual' / 'verify_yachiyo_drafts.py'
        with patch.object(sys, 'path', list(sys.path)):
            verify = runpy.run_path(str(checker))['verify']
        with self.assertRaisesRegex(StoreError, '还没有试聊情境'):
            verify(scenarios=True)
        item = self.store.save(SONG)
        self.store.save(LETTER)
        output = StringIO()
        with patch.object(AuthorLibrary, 'samples', side_effect=AssertionError('reviews')), \
                patch.object(AuthorLibrary, 'materials', side_effect=AssertionError('research')), \
                patch('app.config.load', side_effect=AssertionError('profile')), \
                patch('app.ai_assistant._open_chat', side_effect=AssertionError('network')), redirect_stdout(output):
            verify(scenarios=True)
        summary = output.getvalue()
        self.assertIn('手写情境 2 份', summary)
        self.assertIn('共核对 4 次', summary)
        for private in (item.title, item.uid, item.question, *item.pairs[0], *item.pairs[1]):
            self.assertNotIn(private, summary)
        with patch.object(ScenarioStore, 'all', side_effect=([item], [])):
            with self.assertRaisesRegex(StoreError, '情境有变化'):
                verify(scenarios=True)

    def test_no_cross_provider_or_rewrite_pairing_across_different_histories(self):
        one, two = self.store.save(SONG), self.store.save(LETTER)
        a, b, c = reviewed(one), reviewed(two, 'deepseek'), reviewed(one, 'deepseek')
        loose = replace(reviewed(one, 'deepseek'), scenario_id='', rewrite='其他试聊')
        for record in (a, b, c, loose):
            self.library.save_sample(record)
        self.assertEqual(provider_reviews([a, b, loose], 'cross'), [])
        self.assertEqual(provider_reviews([a, b, loose, c], 'cross'), [a, c])
        self.assertEqual(len(self.library.matching_rewrites(one.question, scenario_id=one.uid)), 2)
        self.assertEqual(self.library.matching_rewrites(one.question)[0][1], loose.rewrite)
        self.assertEqual(self.library.review_questions(), (one.question,))
        self.assertEqual(Opening.from_sample(a).scenario_id, '')
        with self.assertRaises(ValueError):
            self.library.revise_sample(a, replace(a, question='换了一句'))
        self.library.revise_sample(a, replace(a, question='换了一句', scenario_id=''))
        with self.assertRaises(ValueError):
            self.library.revise_sample(loose, replace(loose, scenario_id=one.uid))
        self.store.remove(one)
        self.assertEqual(self.library.saved_sample(c.uid), c)
        self.assertNotIn(one.pairs[0][1], str(self.library.samples()))
        with self.assertRaises(StoreError):
            self.library.save_sample(reviewed(one))

    def test_no_spurious_links_and_unrelated_chats_do_not_read_the_collection(self):
        one = self.store.save(SONG)
        sample = reviewed(one)
        for bad in (replace(sample, scenario_id='missing'), replace(sample, inputs='history'),
                    replace(sample, turn=5), replace(sample, current_setting='', candidate_setting=''),
                    replace(ConversationSample('问题', '回答'), scenario_id=one.uid)):
            with self.assertRaises(ValueError):
                bad.validate()
        for bad in (replace(sample, question='别的问题'), replace(sample, common_turns=3, turn=4)):
            with self.assertRaises(StoreError):
                self.library.save_sample(bad)
        with patch.object(ScenarioStore, 'all', side_effect=AssertionError('private list')), \
                patch.object(ScenarioStore, 'lookup', side_effect=AssertionError('private scenario')):
            request = messages_for([dict(role='user', content=one.question)], {'learning_mode': 'off'})
            self.assertNotIn(one.title, str(request))
            self.assertNotIn(one.pairs[0][1], str(request))
            self.library.save_sample(replace(sample, scenario_id=''))


class ScenarioConversationTests(unittest.TestCase):
    @staticmethod
    def ordinary(history, question):
        preview = Preview({'version': 2, 'habits': ['natural', 'present', 'story/brief']}, ())
        prefs = preview.preferences(dict(provider='custom', model='', api_key='', endpoint=''))
        turn = GrowthTurn(question, prefs)
        packet = messages_for(history + [dict(role='user', content=question)], dict(prefs, _growth=turn))
        return packet[0]['content'], packet[-1]['content'], turn

    def test_a_taste_is_not_a_flashback_and_explicit_followups_can_still_ask_why(self):
        for opening in ('你喜欢吃什么？', '你喜欢松饼吗？', '八千代，你喜不喜欢吃松饼？'):
            body, _, turn = self.ordinary([], opening)
            self.assertIn('你喜欢松饼。', body)
            self.assertEqual(turn.references.knowledge, ('口味 · 松饼',))
            self.assertNotIn('月读呈松饼形', body)
            self.assertNotIn('后台那次', body)
            self.assertFalse(turn.one_sentence)
            body, _, turn = self.ordinary(shared_history(((opening, '松饼呀。'),)), '那为什么呢？')
            self.assertIn('和彩叶一起吃过松饼', body)
            self.assertTrue(turn.one_sentence)
        for own in ('你喜欢什么电影？', '我喜欢松饼。', '我今天在学校吃松饼了。', '我朋友也喜欢松饼。'):
            body, _, _ = self.ordinary([], own)
            self.assertNotIn('你喜欢松饼。', body)
            body, _, _ = self.ordinary(shared_history(((own, '嗯。'),)), '那为什么呢？')
            self.assertNotIn('月读呈松饼形', body)

    def test_map_questions_keep_the_specific_memory_and_distinguish_the_source(self):
        history = shared_history((('你喜欢松饼吗？', '嗯。'),))
        for q in ('那你把月读的地图做成什么样？', '为什么这么做？', '是因为和她一起吃过吗？'):
            body, _, turn = self.ordinary(history, q)
            self.assertIn('月读呈松饼形', body)
            self.assertNotIn('后台那次', body)
            self.assertTrue(turn.one_sentence)
            history += shared_history(((q, '嗯。'),))
        body, _, _ = self.ordinary(history, '这是官方设定吗？')
        self.assertIn('公式书直接确认的是造型', body)
        self.assertIn('公式书书内p39', body)
        for q in ('所以你才把月读做成这样吗？', '月读的地图是怎么设计的？', '你和谁一起吃过松饼？'):
            self.assertIn('月读呈松饼形', self.ordinary([], q)[0])
        for q in ('我画的地图是什么样？', '你在月读里的衣服长什么样？', '月读是什么样的世界？',
                  '我同桌和她吃过吗？', '你们一起吃过寿司吗？', '《月读》的地图是什么样？'):
            self.assertNotIn('月读呈松饼形', self.ordinary(history, q)[0], q)

    def test_the_object_of_a_taste_is_indexed_even_when_the_speaker_keeps_the_floor(self):
        for phrase in ('我喜欢松饼。', '我最喜欢吃松饼！', '我也爱吃松饼', '我讨厌松饼'):
            row, = proposals_for(phrase)
            self.assertIn('pancake_memory', row.links)
            self.assertEqual({e['id'] for e in select_knowledge_entries({}, question=phrase)}, CHAT_BASE_IDS)
            for question, expected in [('我在想那天的甜点', [row.text]), ('月读是什么形状的？', [])]:
                actual = recall([row], question, topics={'pancake_memory'})
                self.assertEqual([r['内容'] for r in actual], expected)

    def test_the_cook_and_the_question_matter_more_than_an_ingredient(self):
        prefs = CURRENT.preferences(dict(provider='custom', model='', api_key='', endpoint=''))
        positive = ('松饼被我摔地上了。', '松饼让我给煎糊了。', '那张松饼被我一不小心翻到地上了！')
        for phrase in (*positive, '松饼被我朋友烤糊了。', '松饼不是被我煎糊的。', '松饼烫到我的手了。',
                       '我想吃松饼。', '我买了松饼。', '我每天都煎松饼。', '刚吃完一张松饼。', '松饼怎么做？',
                       '松饼煎糊了怎么办？', '松饼煎糊了。'):
            turn = GrowthTurn(phrase, prefs)
            packet = messages_for(shared_history((('喜欢松饼吗？', '嗯。'),)) + [dict(role='user', content=phrase)],
                                  dict(prefs, _growth=turn))
            self.assertNotIn('月读呈松饼形', packet[0]['content'], phrase)
            self.assertNotIn('后台那次', packet[0]['content'], phrase)
            self.assertEqual(bool(turn.references.outlook), phrase in positive, phrase)
        for q in ('我想吃松饼，你呢？', '我想吃松饼，你喜欢吃松饼吗？'):
            answer = self.ordinary([], q)[0]
            self.assertIn('你喜欢松饼。', answer)
            self.assertNotIn('月读呈松饼形', answer)

    def test_anecdote_habits_follow_an_invitation_without_crossing_into_my_story(self):
        entries = {e['id']: e for e in load_knowledge()['entries']}
        history = []
        for question, key in [('说个你以前的趣事吧。', 'sea_supper'), ('再来一个', 'silly_dance'),
                              ('还有没有？', 'invitation'), ('再讲一个', 'first_site')]:
            _, cue, turn = self.ordinary(history, question)
            self.assertIn(entries[key]['recall'], cue)
            self.assertTrue(turn.one_sentence)
            history += shared_history(((question, '嗯。'),))
        for question in ('说一件你以前的糗事吧', '说个你自己的糗事吧'):
            self.assertIn(entries['invitation']['recall'], self.ordinary([], question)[1])
        self.assertIn(entries['sea_supper']['recall'], self.ordinary([], '讲个你自己的故事吧')[1])
        history += shared_history((('我也有个故事。', '我听着呢。'),))
        for question in ('再来一个', '我也讲一件以前的糗事', '我不想听你以前的故事了。', '你朋友有糗事吗？'):
            _, cue, turn = self.ordinary(history, question)
            self.assertFalse(any(e['recall'] in cue for e in entries.values() if e.get('recall')))
            self.assertFalse(turn.one_sentence, question)

    def test_context_needed_even_for_a_review_with_no_trial_number(self):
        with patch('app.ai_trial.messages_for', side_effect=AssertionError('missing context')):
            for question in (SONG.question, '词也是吗？', '她写给谁的？', '她爸爸也一起写了？', '你改了多少年？'):
                row = ConversationSample(question, '不能带入的回答。')
                self.assertEqual(inspect_opening(CURRENT, CANDIDATE, Opening.from_sample(row)).state, 'context')
        for question in ('那你为什么喜欢松饼？', '《Remember》是谁写的？', '我朋友也写了一首歌。'):
            self.assertIn(inspect_opening(CURRENT, CANDIDATE, Opening(question)).state, ('changed', 'equal'))

    def test_same_line_with_other_context_uses_no_reviews_or_saved_cases(self):
        with patch.object(ScenarioStore, 'all', side_effect=AssertionError('library')), \
                patch.object(AuthorLibrary, 'samples', side_effect=AssertionError('author reviews')), \
                patch('app.ai_growth.MemoryStore', side_effect=AssertionError('personal memory')), \
                patch('app.ai_assistant._open_chat', side_effect=AssertionError('network')):
            examples = context_examples()
            self.assertEqual(len(examples), 16)
            self.assertEqual(len({row.question for row in examples}), len(examples) // 2)
            self.assertFalse({r.uid for r in examples}.intersection(r.uid for r in context_examples()))
            for left, right in zip(examples[::2], examples[1::2]):
                self.assertEqual(left.question, right.question)
                self.assertNotEqual(left.pairs, right.pairs)
                with patch.object(Preview, 'current', return_value=CURRENT):
                    changed, summaries = compare_contexts(left, right)
                self.assertTrue(changed, left.title)
                sides = []
                for case in (left, right):
                    with self.subTest(title=case.title):
                        case.validate()
                        report = inspect_opening(CURRENT, CANDIDATE, Opening(case.question, scenario_id=case.uid),
                                                 common=case.pairs)
                        self.assertIn(report.state, ('changed', 'equal'))
                        self.assertNotIn(case.title, str(report))
                        self.assertNotIn(case.uid, str(report))
                        sides.append(report.reports[0])
                self.assertNotEqual(*sides)
                for original, shown in zip(sides, summaries):
                    self.assertTrue(shown.startswith(changed[0] + '　'))
                    self.assertEqual(set(original.splitlines()), set(shown.splitlines()) - {'日常反应　无额外提示'})
            with self.assertRaises(ValueError):
                compare_contexts(examples[0], examples[2])

    def test_local_previews_equal_both_real_message_builders_on_all_profiles(self):
        for case, expected in [(SONG, 'changed'), (LETTER, 'equal')]:
            item = Opening(case.question, scenario_id=case.uid)
            check = inspect_opening(CURRENT, CANDIDATE, item, common=case.pairs)
            self.assertEqual(check.state, expected)
            history = shared_history(case.pairs)
            for provider, (_, endpoint, model) in PROVIDERS.items():
                settings = dict(provider=provider, endpoint=endpoint, model=model, api_key='test-only')
                _, info = inspect_trial([(p, history, False) for p in (CURRENT, CANDIDATE)], item.question, settings)
                self.assertEqual(check.reports, tuple(info))
                self.assertEqual('Remember' in str(info), case is SONG)
                self.assertNotIn(case.title, str(info))
                self.assertNotIn(case.uid, str(info))

    def test_user_only_topic_and_music_preferences_survive_small_questions_then_stop(self):
        prefs = CANDIDATE.preferences(dict(provider='custom', model='', api_key='', endpoint=''))
        history = shared_history(SONG.pairs[:1])
        library = {e['id']: e for e in load_knowledge()['entries']}
        for question, required in [('词也是吗？', '帮她填过词'), ('那曲子呢？', '父亲'),
                                   ('她爸爸也一起写了？', '父亲'), (SONG.question, '分别后'),
                                   ('她写给谁的？', '那时候你还叫辉夜'), ('后来你唱给她听了？', '彩叶')]:
            turn = GrowthTurn(question, prefs)
            packet = messages_for(history + [dict(role='user', content=question)], dict(prefs, _growth=turn))
            self.assertIn('music', turn.scopes, question)
            self.assertIn(required, packet[0]['content'] + packet[-1]['content'], question)
            self.assertNotIn(library['production_remember']['text'], str(packet))
            self.assertIn('聊音乐时', str(turn.references.habits))
            history.extend(shared_history(((question, '嗯。'),)))
        explicit = messages_for(history + [dict(role='user', content='那现实中谁作词？')], prefs)
        self.assertIn(library['production_remember']['text'], explicit[0]['content'])
        for next_turn in ('我朋友写了一首歌。', '我朋友写了一封信。', '换一首。', '《别的歌》呢？'):
            prior = history + shared_history(((next_turn, '《Remember》是彩叶写的。'),))
            turn = GrowthTurn(SONG.question, prefs)
            packet = messages_for(prior + [dict(role='user', content=SONG.question)], dict(prefs, _growth=turn))
            self.assertNotIn('分别后', packet[0]['content'])
            self.assertNotIn('Remember', str(turn.references.knowledge))
        self.assertIn('music', voice_scopes(SONG.question, ['我朋友写了一首歌。']))
        self.assertNotIn('music', voice_scopes(SONG.question, ['我朋友写了一封信。']))
        for q in ('词也是吗？', '那曲子呢？', '她爸爸也一起写了？', '那她是什么时候写的？'):
            entries = select_knowledge_entries({}, question=q, context='我朋友寄了封信。', recent_replies='《Remember》')
            self.assertFalse({e['id'] for e in entries} - CHAT_BASE_IDS)


if __name__ == '__main__':
    unittest.main()
