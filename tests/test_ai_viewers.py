"""An old live message belongs to its author, not to the assistant's memory."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_learning import current_nickname, proposals_for
from app.ai_memory_store import MemoryStore, Record
from app.ai_providers import PROVIDERS
from app.ai_voice import session_changes


NOTE = '我上学时在你的直播间里发过一条弹幕。'
ASK = '小八，你真的不记得了吗？'
WISH = '那会儿我只想让你喊我一声荔枝。'
HISTORY = [(NOTE, '当时你写了什么呀？'), (ASK, '我可猜不出哪一条是你发的呀。')]
ARRIVAL = '有人说起给你的旧留言'
RECALL = '还记得直播里的那句话吗'
OPENS = '原来这就是当时的留言'
CALL = '那时想听小八喊一声'
ONCE = '只想听你喊一次'
SCENES = {ARRIVAL, RECALL, OPENS, CALL, ONCE}


class ViewerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for guard in (patch.dict(os.environ, LOCALAPPDATA=temp.name, APPDATA=temp.name),
                      patch('socket.socket.connect', side_effect=AssertionError('offline only')),
                      patch('app.ai_assistant._open_chat', side_effect=AssertionError('offline only'))):
            guard.start()
            self.addCleanup(guard.stop)
        self.store = MemoryStore(Path(temp.name) / 'local.db', codec=lambda data, **kw: data[::-1])

    def build(self, text, history=(), *, provider='qwen', preview=False, adjacent=True, gaps=(), flags=None, name=''):
        _, url, model = PROVIDERS[provider]
        prefs = dict(provider=provider, endpoint=url, model=model, api_key='', learning_mode='auto',
                     author_notes=False, user_name=name, _no_private_sources=True)
        if preview:
            prefs = Preview.current().preferences(prefs)
        self.turn = GrowthTurn(text, prefs, store=self.store, previous_adjacent=adjacent)
        chat = [dict(role=role, content=value) for pair in history for role, value in zip(('user', 'assistant'), pair)]
        if flags:
            chat[-1].update(flags)
        result = messages_for(chat + [dict(role='user', content=text)],
                              dict(prefs, _growth=self.turn, _turn_gaps=gaps))
        self.assertIn(json.dumps(text, ensure_ascii=False), result[-1]['content'].split('\n', 1)[0])
        self.packet = result
        self.cue = result[-1]['content'].partition('\n')[2]
        self.scene = self.turn.references.outlook
        return self.turn

    def test_returning_viewer_stays_the_same_listener_across_turns(self):
        for provider in ('qwen', 'deepseek'):
            for preview in (False, True):
                with self.subTest(provider=provider, preview=preview):
                    opts = dict(provider=provider, preview=preview)
                    self.build(NOTE, **opts)
                    self.assertEqual(self.scene, ARRIVAL)
                    self.assertIn('当时写了什么', self.cue)
                    self.assertIn('没说你看见过', self.cue)
                    self.build(ASK, HISTORY[:1], **opts)
                    self.assertEqual(self.scene, RECALL)
                    self.assertIn('哪条是他发的', self.cue)
                    self.assertIn('不索要账号', self.cue)
                    self.build(WISH, HISTORY, **opts)
                    self.assertEqual(self.scene, CALL)
                    self.assertIn('现在喊一声', self.cue)
                    self.assertNotIn('对方想听你讲', self.cue)
                    self.assertFalse(self.turn.proposals)
                    self.assertFalse(self.turn.ask)

    def test_last_two_user_messages_only_no_guessed_old_accounts(self):
        for text in ('我从前给小八留过言。', '第一次看你直播时，我发过弹幕。', '我很早以前就给你发过弹幕啦。'):
            self.build(text)
            self.assertEqual(self.scene, ARRIVAL, text)
        self.build('我以前在你直播间发过弹幕，你还记得吗？')
        self.assertEqual(self.scene, RECALL)
        for text in ('我那时写的是「明天我还来看你」。', '那条留言是，谢谢你陪我练琴。'):
            self.build(text, HISTORY)
            self.assertEqual(self.scene, OPENS, text)
            self.assertIn('他刚刚告诉你的', self.cue)
            self.assertNotIn('当时写了什么', self.cue)
        self.build('我那条弹幕写的是“喊我一声早禾吧”。', HISTORY[:1])
        self.assertEqual(self.scene, CALL)
        self.build('我说，能不能喊我一声海风呀？', HISTORY)
        self.assertEqual(self.scene, CALL)
        self.build('我想听你喊一声小满。', HISTORY[:1])
        self.assertEqual(self.scene, CALL)
        self.build('我在你的直播间里发过弹幕。', [('今天听什么？', '我想听自己的歌。')])
        self.assertEqual(self.scene, ARRIVAL)

    def test_do_not_replay_a_wish_after_a_break_or_a_change_of_topic(self):
        for h, opts in (([], {}), ([('我看过别人的直播。', '是吗？')], {}),
                        (HISTORY[:1], dict(flags={'web_search': True})),
                        (HISTORY[:1], dict(flags={'local_reference': True})),
                        (HISTORY[:1], dict(adjacent=False)),
                        (HISTORY, dict(gaps=(1,))), (HISTORY, dict(gaps=(2,))),
                        (HISTORY[:1] + [('我想吃西瓜。', '我也想。')], {})):
            self.build(WISH, h, **opts)
            self.assertNotEqual(self.scene, CALL)
        for q in ('我朋友在你直播间发过弹幕。', '我在别人的直播间发过弹幕。', '我要给你发一条弹幕。',
                  '如果我给你发过弹幕呢？', '“我给你发过弹幕”用英语怎么说？', '我没给你发过弹幕。',
                  '怎么发弹幕？', '你记得你直播时说过什么吗？', '你知道我以前叫什么吗？', '我想换个话题。',
                  '上网查一下弹幕的起源。', '别再问我弹幕的事。', '我喜欢《叫我一声夏天》。', '请叫一下房主。', '能不能读一下结果？',
                  '我想听你讲故事。', '我想让你给我读一次天气预报。', '你能再读一次最后一句吗？',
                  '忘了。', '叫一下我的朋友。', '请再念一遍题目吧。'):
            self.build(q, HISTORY[:1])
            self.assertNotIn(self.scene, SCENES, q)
        self.build('我发的是“早点睡”。', HISTORY[:1])
        self.assertEqual(self.scene, OPENS)
        self.build('你还记得吗？', HISTORY[:1] + [('我发的是“早点睡”。', '那时你在催我睡觉呀。')])
        self.assertNotEqual(self.scene, RECALL)

    def test_once_and_permanent_names_never_trade_places(self):
        before, = self.build('以后叫我夜航。').commit()
        for phrase in ('叫我一次霜叶。', '小八，喊我一回小满。', '叫我一声阿杏。', '喊我小米一次就好。',
                       '一次就好，叫我晚霞。', '就叫我小溪一遍。', '请喊我一遍海边。', '叫我小云，一次就好。'):
            with self.subTest(phrase=phrase):
                self.build(phrase)
                self.assertFalse([p for p in self.turn.proposals if p.key == 'name'])
                self.assertFalse(self.turn.commit())
                self.assertEqual(self.scene, ONCE)
                self.assertNotIn('夜航', str(self.packet))
        self.build(WISH, HISTORY, name='手工称呼')
        self.assertNotIn('手工称呼', str(self.packet))
        self.assertNotIn('夜航', str(self.packet))
        self.assertFalse(self.turn.commit())
        self.assertEqual(self.store.records(), [before])
        for p in ('qwen', 'deepseek'):
            self.build('我的名字你还记得吗？', provider=p)
            self.assertIn('夜航', str(self.packet))
        after, = self.build('以后就叫我青果吧。', HISTORY).commit()
        self.assertEqual(current_nickname(self.store.records())[0], '青果')
        self.assertEqual(after.key, 'name')

    def test_a_one_time_name_can_come_before_or_after_the_limit(self):
        saved, = self.build('以后叫我夜航。').commit()
        for separator in ('', ' ', '　', '，', ',', '。', '.', '！', '；', '\n'):
            for before, after in (('只要一次', '叫我小柚吧'), ('小八只叫一次就好', '喊我紫苏'),
                                  ('叫我小枫', '只能叫一次'), ('叫我小芽吧', '只要一声'),
                                  ('我只要一次', '叫我小苗')):
                q = before + separator + after
                with self.subTest(q=q):
                    self.assertFalse([p for p in proposals_for(q) if p.key == 'name'])
                    self.build(q)
                    self.assertEqual(self.scene, ONCE)
                    self.assertNotIn('夜航', str(self.packet))
                    self.assertFalse(self.turn.commit())
                    self.assertEqual(self.store.records(), [saved])
        self.build('你还记得我的名字吗？')
        self.assertIn('夜航', str(self.packet))

    def test_an_inline_limit_is_not_part_of_the_new_name(self):
        for limit in ('仅此一次', '只要这一次', '只需要一次', '只要一次噢', '只叫一声就好了',
                      '就只喊一声', '今天就一次', '只喊这一次', '只限这一次', '叫一次就行'):
            for phrase in ('小八' + limit + '，叫我小七', '叫我小七。' + limit, '喊我小七' + limit):
                with self.subTest(q=phrase):
                    self.assertFalse([p for p in proposals_for(phrase) if p.key == 'name'])
                    self.build(phrase)
                    self.assertEqual(self.scene, ONCE)
        for phrase in ('叫我小七，不用一直这么叫', '别每次都这么叫。叫我小七。'):
            self.assertFalse([p for p in proposals_for(phrase) if p.key == 'name'])

    def test_doing_something_once_is_not_a_nickname(self):
        for q in ('就这次叫我写作业。', '这次叫我给她帮忙。', '只要一次叫我帮她写作文。', '这次叫我看电影。',
                  '这次叫我去开会。', '这次别叫我青果。', '喊我起床一次就好。', '朋友喊我去见他一次。'):
            self.build(q)
            self.assertNotEqual(self.scene, ONCE, q)
        self.build('歌只听一次。以后叫我小七吧。')
        self.assertEqual([p.key for p in self.turn.proposals], ['name'])

    def test_unquoted_old_remarks_are_not_fresh_instructions(self):
        for text in ('我写的是，请叫我小芽。', '那年我在你直播间发过一条弹幕，叫我西米。',
                     '我发的那条弹幕是，以后叫我石榴。', '我以前发过一条留言，别再叫我星星。',
                     '我之前给你留过言，叫我春卷。', '我说的是以前发的弹幕，我喜欢《青树》。',
                     '以前的留言里我写的是，我喜欢《鸢尾》。', '我当时发的是，叫我小西，我喜欢《风声》。',
                     '我那条留言写的是，以后你别反问我。'):
            self.assertEqual(proposals_for(text), [], text)
            self.build(text, HISTORY[:1])
            self.assertFalse(self.turn.ask, text)
            self.assertFalse(self.turn.commit(), text)
        h = [dict(role='user', content='我那条留言写的是，以后你别反问我。'), dict(role='assistant', content='嗯。')]
        self.assertFalse(session_changes(h))
        for q in ('我当时写的是，叫我小鱼。以后叫我阿夜。', '叫我一回小禾。以后叫我阿夜。',
                  '我在你的直播间里发过弹幕。以后叫我阿夜。'):
            self.assertEqual([p.text for p in proposals_for(q) if p.key == 'name'], ['以后叫我阿夜'], q)
        self.assertEqual(len(proposals_for('你喊我一声小桃，我喜欢《夜风》。')), 1)

    def test_an_old_one_time_record_is_not_reused_as_a_nickname(self):
        saved, = self.store.add([Record(kind='preference', key='name', text='喊我一次流苏', origin='chat')])
        self.assertFalse(current_nickname(self.store.records())[0])
        self.build('我叫什么来着？')
        self.assertNotIn('一次流苏', str(self.packet))
        self.assertEqual(self.store.records(), [saved])

    def test_current_name_can_be_spoken_without_claiming_it_was_the_old_handle(self):
        saved, = self.build('以后叫我秋葵。').commit()
        for text in ('请喊一次我的名字。', '小八，念一下我的网名。', '你能不能叫我一声？'):
            self.build(text)
            self.assertIn('秋葵', str(self.packet), text)
            self.assertNotIn('猜旧账号', self.cue)
            self.assertFalse(self.turn.commit())
        self.build('我那时想听你念一次我的网名。', HISTORY)
        self.assertNotIn('秋葵', str(self.packet))
        self.assertIn('想听哪个名字', self.cue)
        self.assertEqual(self.store.records(), [saved])

    def test_followup_about_the_old_comment_needs_an_actual_viewer(self):
        for text in ('你还记得我给你发的那条弹幕吗？', '你记不记得我在你直播间发的留言呀？'):
            self.build(text)
            self.assertEqual(self.scene, RECALL, text)
        for text in ('那你还记得是哪一条吗？', '你早就不记得了，对不对？', '还记得我当时发的是什么吗？'):
            self.build(text, HISTORY[:1])
            self.assertEqual(self.scene, RECALL, text)
            self.build(WISH, HISTORY[:1] + [(text, '我想不起来是谁写的啦。')])
            self.assertEqual(self.scene, CALL)
        for text in ('我在你直播时收到过别人给我发的留言。', '你直播时有人给我发过弹幕。',
                     '我给你发过弹幕吗？', '我看见他给你写过留言。', '我没在你直播间发过留言。'):
            self.build(text)
            self.assertNotIn(self.scene, SCENES, text)

    def test_one_time_wording_does_not_grant_an_intimate_title(self):
        for q in ('叫我一次老公吧。', '喊我一遍老婆。', '能叫我男朋友一回吗？'):
            self.build(q, HISTORY[:1])
            self.assertIn('亲昵称呼', self.scene)
            self.assertNotIn('现在喊一声', self.cue)
            self.assertFalse(self.turn.proposals)
        self.build('那年我想让你喊我一声老公。', HISTORY)
        self.assertNotIn(self.scene, (ONCE, CALL))
        self.assertFalse(self.turn.proposals)
