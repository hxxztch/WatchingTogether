"""Spoken requests, family errands and lasting nickname choices need different treatment."""
import json
import os
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_growth import GrowthTurn
from app.ai_learning import current_nickname, personal_record, proposals_for, recall
from app.ai_social import intimate_request
from app.ai_trial import shared_history


def packet(q, history=(), *, mode='auto'):
    options = dict(user_name='小麦', learning_mode=mode, author_notes=False)
    growth = GrowthTurn(q, options)
    messages = messages_for(shared_history(history) + [dict(role='user', content=q)], dict(options, _growth=growth))
    name = json.loads(messages[1]['content'].partition('\n')[2])['用户希望的称呼']
    return growth.references.outlook, name, messages[-1]['content'].partition('\n')[2]


class SpokenNamesTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=tmp.name, APPDATA=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_elided_number_or_pronoun_does_not_change_her_answer(self):
        for q in ('叫我声老公', '小八，喊我声老婆嘛。', '叫声亲爱的听听', '叫一声夫君好不好？',
                  '可以叫声老公听听吗', '我想听你叫声亲爱的。', '能不能喊我声男朋友呀', '叫我老婆听听'):
            with self.subTest(q=q):
                self.assertEqual(packet(q)[0], '初次请求亲昵称呼')
                self.assertNotIn('name', {p.key for p in proposals_for(q)})
                first = [(q, '这个叫法我会不好意思呀。')]
                self.assertEqual(packet('可以吗？', first)[0], '追问亲昵称呼')
                self.assertEqual(packet('你希望我做什么？', first + [('可以吗？', '现在还不行哦。')])[0], '自己的选择')

    def test_trying_a_sound_hides_a_saved_address_for_only_one_turn(self):
        for q in ('叫我声小夏吧。', '你喊我声阿桃。', '叫我小北听听。', '喊我小北听听可以吗？', '小八，能喊我声小麦吗？'):
            with self.subTest(q=q):
                self.assertEqual(packet(q)[:2], ('只想听你喊一次', ''))
                self.assertFalse(proposals_for(q))
        self.assertEqual(packet('早呀。')[1], '小麦')

    def test_an_actual_nickname_can_start_with_sheng_or_contain_a_homonym(self):
        for q in ('以后叫我声声吧', '叫我声声', '叫我声乐老师', '叫我声之形吧', '叫我老婆饼吧', '喊我小麦就好'):
            with self.subTest(q=q):
                self.assertEqual([p.key for p in proposals_for(q)], ['name'])
                self.assertFalse(intimate_request(q))
                self.assertNotIn(packet(q)[0], ('初次请求亲昵称呼', '只想听你喊一次'))

    def test_an_ordinary_food_nickname_does_not_imply_an_intimate_relationship(self):
        for q in ('喊我一声老婆饼。', '叫我老婆饼听听。'):
            with self.subTest(q=q):
                self.assertEqual(packet(q)[:2], ('只想听你喊一次', ''))
                self.assertFalse(proposals_for(q))

    def test_an_opening_refusal_also_applies_to_a_new_name_or_a_new_topic(self):
        for q in ('别再叫我小麦了，叫我小满吧。', '小八，能不能别叫我小麦了？今天聊点别的。',
                  '这次别叫我小麦。你今天吃什么了？', '不要这么喊我，今天就叫我阿桃吧。'):
            with self.subTest(q=q):
                self.assertFalse(packet(q, mode='off')[1])
        for q in ('我同学说：“别叫我小麦了。”', '这句“别叫我小麦”怎么翻译？', '别叫我买菜了。'):
            self.assertEqual(packet(q, mode='off')[1], '小麦')

    def test_calling_a_family_member_is_not_a_pet_name(self):
        for q in ('叫我老公回家', '叫我女朋友来一下', '喊我妈吃饭', '叫我哥起床', '叫我老婆给我回个电话',
                  '你叫我男朋友上线', '可以叫我老公过来吗', '能不能别叫我弟弟去开会了', '叫我姐进房间', '叫我老婆出来', '喊我姐妹上来'):
            with self.subTest(q=q):
                self.assertFalse(proposals_for(q))
                self.assertFalse(intimate_request(q))
                self.assertNotIn(packet(q)[0], ('初次请求亲昵称呼', '听见亲昵称呼的愿望', '只想听你喊一次', '停用称呼'))

    def test_do_not_repeat_an_unwanted_address_in_the_private_profile(self):
        for mode in ('off', 'auto', 'review'):
            for q in ('能不能别叫我小麦了？', '小八，别再叫我小麦了好不好？', '可不可以不要再这么叫我啦',
                      '这次别叫我小麦。', '别再用那个称呼了', '请不要这样喊我。', '我不要这个称呼了', '别叫我小麦了。'):
                with self.subTest(mode=mode, q=q):
                    scene, name, cue = packet(q, mode=mode)
                    self.assertEqual((scene, name), ('停用称呼', ''))
                    self.assertIn('停用', cue)
                    self.assertNotIn('fuju', cue)
        self.assertFalse(proposals_for('能不能别叫我小麦了？'))
        self.assertFalse(proposals_for('这次别叫我小麦。'))
        self.assertFalse(GrowthTurn('别叫我小麦了。', dict(user_name='小麦', learning_mode='auto')).proposals[0].enabled)

    def test_objecting_to_a_call_is_not_objecting_to_a_name(self):
        for q in ('别叫我去上班了', '别叫我起床', '我同桌说“别叫我小麦了”。', '别叫我买菜', '别叫我吃零食',
                  '不要再叫我看电影了', '你知道“别再叫我小麦了”怎么翻译吗？', '我不想听你叫我老公',
                  '她想听你喊我声老婆。', '我想听你唱《叫我声老公》', '叫我一声有什么用？'):
            with self.subTest(q=q):
                self.assertNotIn(packet(q)[0], ('停用称呼', '初次请求亲昵称呼', '追问亲昵称呼'))

    def test_legacy_rows_are_not_recalled_as_names_or_mutated(self):
        from dataclasses import replace
        for q in ('叫我声老公', '叫我小北听听', '叫我妈吃饭', '叫我老婆回家'):
            with self.subTest(q=q):
                row = replace(personal_record('preference', '叫我布丁'), text=q)
                self.assertEqual(current_nickname([row]), ('', None))
                self.assertFalse(recall([row], '你记得我的名字吗？'))
                self.assertEqual(row.text, q)
