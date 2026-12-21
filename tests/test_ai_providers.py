"""No external calls. All keys and profiles here are synthetic."""
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import config
from app.ai_assistant import complete, preferences, private_preferences, save_preferences
from app.ai_private import merge_edits
from app.ai_providers import DEEPSEEK, QWEN, _dpapi, NoRedirect


class ProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'config.json'
        self.qwen = self.path.parent / 'WatchingTogether/ai/qwen.json'
        self.qwen.parent.mkdir(parents=True)
        for context in (patch.object(config, 'CONFIG_PATH', str(self.path)),
                        patch.dict(os.environ, LOCALAPPDATA=temp.name)):
            context.start()
            self.addCleanup(context.stop)
        if os.name != 'nt':
            fake = patch('app.ai_providers._dpapi', side_effect=lambda raw, **kwargs: raw[::-1])
            fake.start()
            self.addCleanup(fake.stop)

    def test_fresh_official_defaults_and_model_remembered(self):
        self.assertEqual(preferences()['provider'], 'deepseek')
        self.assertTrue(save_preferences(provider='qwen', api_key='test-q'))
        self.assertEqual(preferences()['model'], 'qwen-plus')
        self.assertEqual(preferences()['endpoint'], QWEN)
        self.assertTrue(save_preferences(model='qwen-flash'))
        self.assertTrue(save_preferences(provider='deepseek', api_key='test-d'))
        self.assertEqual(preferences()['model'], 'deepseek-flash')
        self.assertEqual(preferences('qwen')['model'], 'qwen-flash')
        self.assertEqual(preferences('qwen')['api_key'], 'test-q')

    def test_private_settings_migrate_together_and_stay_independent_of_api_profiles(self):
        private = {'memory': '【聊电影时】我喜欢无声片\n不喜欢剧透', 'persona': '给我留点思考时间', 'user_name': '小莓'}
        config.save(**{'ai_' + field: value for field, value in private.items()}, nickname='公开昵称')
        before = self.path.read_bytes()
        self.assertEqual(preferences()['memory'], private['memory'])
        self.assertEqual(before, self.path.read_bytes())
        self.assertTrue(save_preferences(provider='qwen', api_key='test-q'))
        self.assertEqual(config.load()['ai_persona'], private['persona'])
        self.assertTrue(save_preferences(user_name='小莓子'))
        private['user_name'] = '小莓子'
        first = config.load()['ai_private_personal']
        self.assertTrue(save_preferences(provider='deepseek', api_key='test-d', **private))
        self.assertEqual(config.load()['ai_private_personal'], first)
        for service in ('deepseek', 'qwen', 'custom'):
            prefs = preferences(service)
            self.assertFalse(prefs['private_error'])
            self.assertEqual({k: prefs[k] for k in private}, private)
        for secret in ('无声片', '思考时间', '小莓', 'test-q', 'test-d'):
            self.assertNotIn(secret, self.path.read_text(encoding='utf-8'))
        self.assertTrue(save_preferences(memory=''))
        self.assertFalse(preferences()['memory'])
        self.assertEqual(preferences()['persona'], private['persona'])
        self.assertEqual(config.load()['nickname'], '公开昵称')
        self.assertEqual(preferences('deepseek')['api_key'], 'test-d')
        self.assertEqual(preferences('qwen')['api_key'], 'test-q')

    def test_author_and_personal_settings_are_bound_to_their_own_environment(self):
        with patch('app.ai_assistant.author_workspace', return_value=True):
            self.assertTrue(save_preferences(memory='作者手写', user_name='作者称呼', style='lively', learning_mode='auto'))
        self.assertFalse(preferences()['memory'])
        self.assertFalse(preferences()['user_name'])
        self.assertEqual(preferences()['style'], 'balanced')
        self.assertEqual(preferences()['learning_mode'], 'off')
        self.assertTrue(save_preferences(memory='日常手写', user_name='普通称呼', style='calm', learning_mode='review'))
        with patch('app.ai_assistant.author_workspace', return_value=True):
            self.assertEqual(preferences()['memory'], '作者手写')
            self.assertEqual(preferences()['user_name'], '作者称呼')
            self.assertEqual(preferences('qwen')['style'], 'lively')
            self.assertEqual(preferences('deepseek')['learning_mode'], 'auto')
        self.assertEqual(preferences('deepseek')['style'], 'calm')
        self.assertEqual(preferences('custom')['learning_mode'], 'review')
        self.assertEqual(preferences()['memory'], '日常手写')
        self.assertEqual(preferences()['user_name'], '普通称呼')
        config.save(ai_private_personal=config.load()['ai_private_author'], ai_memory='不可回退')
        self.assertTrue(preferences()['private_error'])
        self.assertFalse(preferences()['memory'])
        self.assertFalse(preferences()['user_name'])

    def test_legacy_options_follow_the_existing_profile_and_do_not_enable_another_environment(self):
        with patch('app.ai_assistant.author_workspace', return_value=True):
            self.assertTrue(save_preferences(memory='旧的作者资料'))
            config.save(ai_learning_mode='auto', ai_style='lively')
            self.assertEqual(preferences()['style'], 'lively')
        self.assertEqual(preferences()['learning_mode'], 'off')
        self.assertEqual(preferences()['style'], 'balanced')
        self.assertTrue(save_preferences(style='calm', memory='新的个人资料', learning_mode='review'))
        with patch('app.ai_assistant.author_workspace', return_value=True):
            self.assertEqual(preferences()['style'], 'lively')
            self.assertEqual(preferences()['learning_mode'], 'auto')
            self.assertEqual(preferences()['memory'], '旧的作者资料')
        self.assertEqual(preferences()['learning_mode'], 'review')

    def test_legacy_settings_are_assigned_on_save_without_hijacking_the_other_role(self):
        config.save(ai_learning_mode='off', ai_style='calm')
        before = self.path.read_bytes()
        self.assertEqual(preferences()['style'], 'calm')
        self.assertEqual(self.path.read_bytes(), before)
        self.assertTrue(save_preferences(learning_mode='review'))
        with patch('app.ai_assistant.author_workspace', return_value=True):
            self.assertEqual(preferences()['learning_mode'], 'auto')
            self.assertEqual(preferences()['style'], 'balanced')
            self.assertTrue(save_preferences(learning_mode='off', style='lively'))
        self.assertEqual(preferences()['style'], 'calm')
        self.assertEqual(preferences()['learning_mode'], 'review')

    def test_failed_sealing_or_failed_replacement_leaves_legacy_materials_intact(self):
        config.save(ai_persona='原有偏好', ai_memory='旧档案', ai_api_key='legacy')
        before = self.path.read_bytes()
        for context in (patch('app.ai_providers._dpapi', side_effect=OSError()),
                        patch('app.ai_providers._dpapi', return_value=b'wrong'),
                        patch('app.config.os.replace', side_effect=OSError())):
            with context:
                self.assertFalse(save_preferences(memory='更新'))
            self.assertEqual(self.path.read_bytes(), before)
            self.assertEqual(preferences()['memory'], '旧档案')
            self.assertEqual(preferences()['persona'], '原有偏好')

    def test_independent_profile_edits_merge_only_reviewed_fields(self):
        before = dict(user_name='小雨', memory='周五看电影', style='calm', persona='像朋友聊天')
        actual = dict(before, memory='', persona='先听我说')
        here = dict(before, user_name='小夏', style='lively')
        merged, conflicts = merge_edits(before, dict(here, api_key='test-only'), actual)
        self.assertFalse(conflicts)
        self.assertEqual(merged, dict(actual, user_name='小夏', style='lively'))
        merged, conflicts = merge_edits(before, {'memory': '只在这里增加的新笔记'}, actual)
        self.assertEqual(conflicts, ['memory'])
        self.assertEqual(merged, {})
        self.assertEqual(merge_edits(before, {'memory': ''}, actual), ({'memory': ''}, []))

    def test_profile_edited_during_review_cannot_overwrite_a_newer_version_or_cross_roles(self):
        self.assertTrue(save_preferences(memory='旧一版', api_key='temporary'))
        seen = private_preferences()
        self.assertFalse({'api_key', 'endpoint', 'provider'} & set(seen))
        self.assertTrue(save_preferences(memory=''))
        raw = self.path.read_bytes()
        self.assertFalse(save_preferences(_private_seen=seen, memory='旧草稿'))
        current = private_preferences()
        with patch('app.ai_assistant.author_workspace', return_value=True):
            self.assertFalse(save_preferences(_private_seen=current, memory='未核对的资料'))
        self.assertEqual(self.path.read_bytes(), raw)

        def interleave(**changes):
            self.assertTrue(config.save(ai_private_personal='changed-before-replace'))
            return config.save(**changes)

        with patch('app.ai_assistant.save', side_effect=interleave):
            self.assertFalse(save_preferences(_private_seen=current, memory='旧草稿'))
        self.assertEqual(config.load()['ai_private_personal'], 'changed-before-replace')
        self.assertFalse(list(self.path.parent.glob('*.lock')))

    def test_unreadable_private_profile_is_never_overwritten_by_empty_fields(self):
        config.save(ai_private_personal='broken', ai_memory='不应读取旧明文')
        before = self.path.read_bytes()
        self.assertTrue(preferences()['private_error'])
        self.assertFalse(preferences()['memory'])
        self.assertFalse(save_preferences(memory='', user_name='', persona=''))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertTrue(save_preferences(provider='deepseek', api_key='test-d'))
        self.assertEqual(config.load()['ai_private_personal'], 'broken')
        self.assertEqual(preferences()['api_key'], 'test-d')

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI integration')
    def test_windows_legacy_migration_both_profiles_survive(self):
        config.save(ai_endpoint=DEEPSEEK[1], ai_model='existing', ai_api_key='legacy-d', nickname='昵称')
        raw = _dpapi('legacy-q'.encode('utf-16-le'), encrypt=True)
        self.qwen.write_text(json.dumps({'endpoint': QWEN, 'model': 'qwen-plus',
                                         'api_key_dpapi': raw.hex()}), encoding='utf-8-sig')
        original = self.qwen.read_bytes()
        before = self.path.read_bytes()
        self.assertEqual(preferences('qwen')['api_key'], 'legacy-q')
        self.assertEqual(self.path.read_bytes(), before)
        self.assertTrue(save_preferences(provider='qwen', memory='爱看侦探片'))
        self.assertEqual(preferences()['api_key'], 'legacy-q')
        self.assertEqual(config.load()['ai_api_key'], 'legacy-d')
        self.assertTrue(save_preferences(provider='deepseek'))
        self.assertEqual(preferences()['api_key'], 'legacy-d')
        self.assertEqual(preferences()['endpoint'], DEEPSEEK[1])
        self.assertEqual(preferences()['model'], 'existing')
        self.assertEqual(preferences()['memory'], '爱看侦探片')
        self.assertEqual(config.load()['nickname'], '昵称')
        for key in ('legacy-d', 'legacy-q'):
            self.assertNotIn(key, self.path.read_text('utf-8'))
        self.assertEqual(self.qwen.read_bytes(), original)
        self.assertTrue(save_preferences(provider='qwen', api_key='new-q'))
        self.assertEqual(preferences()['api_key'], 'new-q')
        self.assertEqual(preferences('deepseek')['api_key'], 'legacy-d')

    def test_custom_address_binding_and_damaged_profile(self):
        config.save(ai_endpoint='https://one.test/v1', ai_model='custom-a', ai_api_key='test-a')
        self.assertEqual(preferences()['provider'], 'custom')
        self.assertFalse(preferences('deepseek')['api_key'])
        self.assertTrue(save_preferences(provider='custom'))
        for address in ('https://two.test/v1', 'https://one.test/v2', 'http://one.test/v1',
                        DEEPSEEK[0], QWEN, 'https://person@one.test'):
            with self.assertRaises(ValueError):
                save_preferences(provider='custom', endpoint=address)
        self.assertEqual(preferences()['api_key'], 'test-a')
        stored = config.load()['ai_profile_custom']
        config.save(ai_profile_custom=dict(stored, endpoint='https://two.test/v1'))
        self.assertTrue(preferences()['key_error'])
        self.assertFalse(preferences()['api_key'])
        with self.assertRaises(ValueError):
            save_preferences(provider='custom')
        self.assertTrue(save_preferences(provider='custom', api_key='test-b'))
        self.assertEqual(preferences()['api_key'], 'test-b')

    def test_broken_import_does_not_fall_back_to_another_key(self):
        config.save(ai_api_key='legacy-d')
        for value in ('invalid', json.dumps(dict(endpoint='https://proxy.test', api_key_dpapi='aa')),
                      json.dumps(dict(endpoint=QWEN, api_key_dpapi='broken'))):
            self.qwen.write_text(value, encoding='utf-8')
            self.assertTrue(preferences('qwen')['key_error'])
            self.assertFalse(preferences('qwen')['api_key'])
            with self.assertRaises(ValueError):
                save_preferences(provider='qwen')
            self.assertEqual(preferences()['api_key'], 'legacy-d')

    def test_write_failure_preserves_original_and_memory_only_does_not_migrate(self):
        config.save(ai_api_key='legacy-d')
        self.assertTrue(save_preferences(memory='偏好'))
        self.assertNotIn('ai_provider', config.load())
        before = self.path.read_bytes()
        for path in ('app.ai_providers._dpapi', 'app.config.os.replace'):
            with patch(path, side_effect=OSError()):
                self.assertFalse(save_preferences(provider='deepseek', memory='变化'))
            self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(preferences()['api_key'], 'legacy-d')

    def test_chat_does_not_follow_redirect_or_send_to_another_provider(self):
        prefs = dict(preferences(), api_key='test-d')
        with patch('app.ai_assistant.urllib.request.build_opener') as build:
            with self.assertRaises(ValueError):
                complete([], dict(prefs, endpoint=QWEN))
            build.assert_not_called()
            build.return_value.open.return_value = io.BytesIO(b'{"choices":[{"message":{"content":"hi"}}]}')
            self.assertEqual(complete([], prefs), 'hi')
            handler = build.call_args.args[0]
            self.assertIsInstance(handler, NoRedirect)
            self.assertIsNone(handler.redirect_request(None))
