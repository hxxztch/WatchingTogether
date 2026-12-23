"""Only the words of the present speaker can establish a constraint on their time."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_learning import proposals_for
from app.ai_memory_store import MemoryStore
from app.ai_persona import turn_guidance
from app.ai_providers import PROVIDERS


TIRED = '小八，今天有点儿累。'
SHIFT = '可是我还在值班呢。'
WORKING = '他累了还在工作'
HELLO = '他在跟你打招呼'


def pair(ask=TIRED, answer='那要不要先躺会儿呀？', **flags):
    return [dict(role='user', content=ask), dict(role='assistant', content=answer, **flags)]


class DailyCompanyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for guard in (patch.dict(os.environ, LOCALAPPDATA=temp.name, APPDATA=temp.name),
                      patch('socket.socket.connect', side_effect=AssertionError('offline test')),
                      patch('app.ai_assistant._open_chat', side_effect=AssertionError('offline test'))):
            guard.start()
            self.addCleanup(guard.stop)
        self.store = MemoryStore(Path(temp.name) / 'day.db', codec=lambda data, **kw: data)

    def guidance(self, message, history=(), *, preview=True, provider='qwen', adjacent=True, gaps=()):
        _, endpoint, model = PROVIDERS[provider]
        prefs = dict(model=model, provider=provider, endpoint=endpoint, api_key='', _no_private_sources=True,
                     author_notes=False, learning_mode='auto')
        if preview:
            prefs = Preview.current().preferences(prefs)
        growth = GrowthTurn(message, prefs, store=self.store, previous_adjacent=adjacent)
        packet = messages_for(list(history) + [dict(role='user', content=message)],
                              dict(prefs, _growth=growth, _turn_gaps=gaps))
        self.assertIn(message, packet[-1]['content'])
        return packet[-1]['content'].partition('\n')[2]

    def test_greeting_stands_on_its_own(self):
        for text in ('Hi!', 'hello，月见八千代！', '小八，HEy～', '八千代，哈啰。', '晚上好呀！'):
            cue = self.guidance(text)
            self.assertIn(HELLO, cue, text)
            self.assertIn('不让他先选话题', cue)
            self.assertIn('今天过得怎样', cue)
        for text in ('在吗？', '月见八千代，在不在？'):
            cue = self.guidance(text)
            self.assertIn('想确认你在不在', cue)
            self.assertNotIn('今天过得怎样', cue)

    def test_greeting_inside_another_request_is_not_a_salutation(self):
        for text in ('我刚听完《Hello》。', 'Hey，我要走了。', 'high five', '你好，帮忙翻译一下。',
                     '“hi”是什么意思？', '有人和我说了hello。', '哈喽，你是谁？', 'Hello World!'):
            self.assertNotIn(HELLO, self.guidance(text), text)

    def test_same_public_cue_for_both_providers_and_modes(self):
        for preview in (True, False):
            for provider in ('qwen', 'deepseek'):
                with self.subTest(preview=preview, provider=provider):
                    opts = dict(preview=preview, provider=provider)
                    self.assertIn(HELLO, self.guidance('Hi！', **opts))
                    cue = self.guidance(TIRED, **opts)
                    self.assertIn('心疼', cue)
                    self.assertIn('先别急着', cue)
                    self.assertNotIn('下播', cue)
                    now = self.guidance(SHIFT, pair(), **opts)
                    self.assertIn(WORKING, now)
                    self.assertIn('顺口改过来', now)
                    self.assertIn('盼着下播', now)
                    self.assertIn('别打听还有多久', now)
                    self.assertNotIn(pair()[1]['content'], now)

    def test_order_and_distance_between_two_volunteered_facts(self):
        for text in ('哎，累坏了。', '今天好累哦', '我有点儿累', '月见八千代，我好累。'):
            cue = self.guidance(text, pair('我还在加班。', '今天可真忙呀。'))
            self.assertIn(WORKING, cue, text)
            self.assertNotIn('顺口改过来', cue)
        for text in ('好累，不过还没下班呀。', '还在工作，我真的好累。', '小八，今天好累，我还得加班！'):
            self.assertIn(WORKING, self.guidance(text), text)
        for text in ('可还没到下班时间。', '八千代，我这会儿正在上班。', '我还在公司加班。'):
            self.assertIn(WORKING, self.guidance(text, pair()), text)
        self.assertNotIn(WORKING, self.guidance(SHIFT))
        self.assertNotIn(WORKING, self.guidance(SHIFT, pair('想看电影。', '我好累。')))
        self.assertNotIn(WORKING, self.guidance(SHIFT, pair() + pair('小八，早。', '早呀。')))
        self.assertNotIn(WORKING, self.guidance('我好累。', pair('还在开会吗？', SHIFT)))

    def test_breaks_and_tool_results_end_the_connection(self):
        for flags in ({'local_reference': True}, {'web_search': True}):
            self.assertNotIn(WORKING, self.guidance(SHIFT, pair(**flags)))
        self.assertNotIn(WORKING, self.guidance(SHIFT, pair(), adjacent=False))
        # Preview allows transport fields only. The UI also passes the current
        # adjacency on GrowthTurn. The full set of gaps belongs to ordinary chat.
        self.assertNotIn(WORKING, self.guidance(SHIFT, pair(), preview=False, gaps=(1,)))
        self.assertNotIn(WORKING, turn_guidance(SHIFT, previous=(TIRED,), adjacent=()))
        self.assertNotIn(WORKING, turn_guidance(SHIFT, previous=(TIRED,), sourced=True))

    def test_no_assumed_job_or_automatic_advice(self):
        for text in ('我还在公司。', '我还在工位上。', '我下班啦。', '我还没上班。', '假如我还在加班呢？',
                     '我没在工作。', '他说他还在上班。', '我还在上班吗？', '我唱的是《还没下班》。',
                     '我还在上班，先别聊这个。', '我昨天还在值班。', '小八你还在加班吗？'):
            self.assertNotIn(WORKING, self.guidance(text, pair()), text)
        for previous in ('“今天好累”怎么翻译？', '同学说很累。', '刚下班，好累。', '我不累。'):
            self.assertNotIn(WORKING, self.guidance(SHIFT, pair(previous)), previous)
        self.assertIn('主动来商量', self.guidance('我还在值班，你说我该怎么办？', pair()))
        self.assertIn('道个别', self.guidance('我先去睡了。', pair()))
        for text in (TIRED, SHIFT, '我现在还没下班。', '我好累，可是还在上班。'):
            self.assertFalse(proposals_for(text), text)
