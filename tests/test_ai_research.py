"""Only preselected research questions can enter the author's comparison."""
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from app.ai_author import AuthorLibrary, archive
from app.ai_memory_store import StoreError
from app.ai_research import research_openings
from app.ai_trial import Opening
from tools.yachiyo_studio import register


class ResearchTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        local = patch.dict(os.environ, LOCALAPPDATA=directory.name)
        local.start()
        self.addCleanup(local.stop)
        register()
        self.library = AuthorLibrary()

    def put(self, name, category, data):
        content = json.dumps(data, ensure_ascii=False).encode('utf-8')
        archive(self.library, io.BytesIO(content), name, category)

    def test_only_named_sources_and_questions_not_ratings_old_models_or_private_settings(self):
        name = 'app-blind-input.json'
        old = {'question': '旧版问题', 'A': '旧版甲', 'B': '旧版乙'}
        self.put(name, '导入笔记', [old])
        self.put('before-prompts.json', '人格盲评', [old])
        self.put('app-blind-key.json', '人格盲评', [old])
        self.assertEqual(research_openings(self.library, 'daily'), ())
        self.put(name, '人格盲评', [old])
        fresh = {'question': '  今晚想看什么？ ', 'answer': '一个旧回复', 'A': '旧回复甲', 'rating': 'miss'}
        self.put(name, '人格盲评', [fresh, fresh, {'question': '联网查一下片长'}, {'question': '创建房间'},
                              {'question': '见 https://example.test'}, {'question': '记住：我喜欢咖啡'},
                              {'question': '小说里彩叶的原话是什么？'}])
        self.put('after.json', '历史试聊', {'cases': [
            {'prompt': '今晚想看什么？', 'answer': '不带入'}, {'id': 'old_long_history', 'prompt': '听这首好了。'}]})
        with patch('app.ai_trial.messages_for', side_effect=AssertionError('composed a prompt')), \
                patch('app.ai_assistant._open_chat', side_effect=AssertionError('network')), \
                patch('app.config.load', side_effect=AssertionError('credentials')):
            self.assertEqual(research_openings(self.library, 'daily'),
                             (Opening('今晚想看什么？', turn=1), Opening('听这首好了。', turn=2)))
        self.assertFalse(self.library.samples())
        self.assertFalse(self.library.notes())
        self.assertNotIn('今晚想看什么'.encode('utf-8'), self.library.path.read_bytes())

    def test_last_user_question_only_and_serial_followups_need_context(self):
        history = [dict(role='user', content='上一轮的问题'), dict(role='assistant', content='上一轮的回答'),
                   dict(role='user', content='她是什么时候听出来的？')]
        self.put('source-boundary-check.json', '人物关系评测', [{'history': history, 'answer': '旧答案'}])
        self.assertEqual(research_openings(self.library, 'story'), (Opening(history[2]['content'], turn=2),))
        self.put('final-conversation.json', '人格盲评',
                 [{'question': '先说说松饼吧。'}, {'question': '你确定？', 'answer': '旧答案'}])
        self.assertEqual(research_openings(self.library, 'follow'),
                         (Opening('先说说松饼吧。', turn=1), Opening('你确定？', turn=2)))
        self.put('conversation-openings.json', '调研题', [{'question': '我不太会讲。'}])
        self.assertEqual(research_openings(self.library, 'moments'), (Opening('我不太会讲。', turn=1),))
        with patch('sys.frozen', True, create=True), self.assertRaises(StoreError):
            research_openings(self.library, 'daily')

    def test_corrupt_or_wrong_role_data_never_falls_back_to_answers(self):
        for row in ({'history': [dict(role='assistant', content='旧答案')]},
                    {'history': []}, {'history': [dict(role='user', content='上句'), dict(role='assistant', content='旧答')]},
                    {'answer': '孤立的回答'}, {'history': [{'role': 'system', 'content': '角色提示词'}]}):
            self.put('source-boundary-check.json', '人物关系评测', [row])
            with self.assertRaises(StoreError):
                research_openings(self.library, 'story')
        with self.assertRaises(ValueError):
            research_openings(self.library, 'not an allowed series')

    def test_phrasings_and_song_questions_are_separate_private_materials(self):
        for key, question in (('phrasing', '我刚想出个新词，想不想听？'), ('song', '《Remember》是在唱给谁听呢？')):
            self.assertFalse(research_openings(self.library, key))
            self.put(key + '-openings.json', '调研题', [{'question': question, 'answer': '不应显示'},
                                                     {'question': '联网搜下歌曲资料'}, {'question': question}])
            self.assertEqual(research_openings(self.library, key), (Opening(question, turn=1),))
        self.assertFalse(research_openings(self.library, 'moments'))
        self.assertFalse(self.library.samples())
        self.assertFalse(self.library.notes())
