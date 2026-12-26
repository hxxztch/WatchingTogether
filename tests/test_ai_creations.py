"""Unseen work, the person who made it and the difference between versions."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_creations import creator_reconsidering, shared_work
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_memory_store import MemoryStore
from app.ai_providers import profile
from app.ai_search import search_query


class SharingWork(unittest.TestCase):
    own = '我昨晚自己编了一段旋律。'
    cover = '我在录《Remember》的时候特意停了一下。'
    friend = '我室友在录《Remember》的时候没有忍住笑。'

    def packet(self, question, *previous, gap=False, reply='然后呢？'):
        prefs = Preview.current().preferences(profile({}))
        history = []
        for message in previous:
            history += [dict(role='user', content=message), dict(role='assistant', content=reply)]
        history.append(dict(role='user', content=question))
        growth = GrowthTurn(question, prefs, previous_adjacent=not gap)
        messages = messages_for(history, dict(prefs, _growth=growth))
        return messages, growth

    def scene(self, *args, **options):
        return self.packet(*args, **options)[1].references.outlook

    def test_title_is_not_a_recording_and_her_guess_is_not_a_theme(self):
        start = '我自己也写了首歌，也叫《Remember》。'
        unheard = '我还没给你听过呢。'
        question = '所以你知道我这首歌唱的是什么吗？'
        wrong = '是写被雨淋湿的猫，我听过小样。'
        theme = '我写的是周末大家一起去海边的事。'
        for text, prior, cue in (
                (start, ['彩叶唱给你的歌呢？'], '只为名字碰巧一样'),
                (unheard, [start], '先承认确实没听过'),
                (question, [start, unheard], '你还不知道他这首歌写了什么'),
                (theme, [start, unheard, question], '亲口告诉你的歌曲主题'),
                (question, [start, theme], '照他的描述回答')):
            with self.subTest(text=text):
                messages, growth = self.packet(text, *prior, reply=wrong)
                self.assertIn(cue, messages[-1]['content'])
                self.assertNotIn(wrong, str(messages))
                self.assertNotIn(theme, messages[0]['content'])
                self.assertFalse(growth.proposals or growth.references.knowledge)
                if theme in prior:
                    self.assertIn(theme, messages[-2]['content'])
                    self.assertEqual('user', messages[-2]['role'])
        for prior in ([self.cover], ['我同桌自己写了一首歌。'], [start, '我们先聊聊明天的午饭。'],
                      ['他问我“我自己也写了首歌。”'], ['假如我写了一首歌。'], ['我在写一首歌的读后感。']):
            self.assertNotIn('你还不知道他这首歌写了什么', self.packet(question, *prior)[0][-1]['content'])
        self.assertNotIn('照他的描述回答', self.packet(question, start, theme, gap=True)[0][-1]['content'])

    def test_draft_options_are_not_two_known_movies_or_a_confirmed_title(self):
        theme = '我写的是一起坐上夜班车。'
        name = '你要是给它起个名字呢？'
        options = '请你在《远岸》和《Night Bus》里面挑一个。'
        choice = '我想听你自己的选择。'
        recall = '这两个名字我刚才是给什么起的？'
        start = ['我刚写了一首歌。', theme]
        history = start + [name, options]
        messages, _ = self.packet(name, *start)
        self.assertIn('只提一个', messages[-1]['content'])
        self.assertIn(theme, messages[-2]['content'])
        messages, growth = self.packet(choice, *history, reply='我选《Night Bus》，我听到你清唱的第一句了。')
        self.assertIn('你上一句选的歌名', messages[-2]['content'])
        self.assertIn('Night Bus', messages[-2]['content'])
        self.assertNotIn('清唱', str(messages))
        self.assertNotIn('Night Bus', messages[0]['content'])
        self.assertNotIn('Night Bus', messages[-1]['content'])
        self.assertFalse(growth.proposals)
        for old in ('《远岸》和《Night Bus》都行。', '我不选《远岸》。', '你说的是《远岸》？',
                    '他选《远岸》。', '我选《车窗》。', '我还没决定。'):
            messages, _ = self.packet(choice, *history, reply=old)
            self.assertNotIn('你上一句选的歌名', str(messages))
        for earlier in (history, history + [choice]):
            self.assertIn('给自己写的歌取名字', self.packet(recall, *earlier)[0][-1]['content'])
        for earlier in (start + [options], [self.cover, name, options], history + ['再说说电影吧。'],
                        ['我画完了一幅画。', name, options], start + [name, '你想看《远岸》还是《Night Bus》？']):
            self.assertNotIn('给自己写的歌取名字', self.packet(recall, *earlier)[0][-1]['content'])
        self.assertNotIn('给自己写的歌取名字', self.packet(recall, *history, gap=True)[0][-1]['content'])

    def test_finished_is_different_from_starting_or_naming_a_work(self):
        for text in (self.own, '我总算把第一部动画剪好了。', '刚画完一张表情包！',
                     '八千代，我的第一首曲子终于写完啦。'):
            with self.subTest(text=text):
                messages, turn = self.packet(text)
                self.assertEqual(turn.references.outlook, '他刚做出了自己的作品')
                self.assertIn('没说是第一次', messages[-1]['content'])
                self.assertFalse(turn.proposals)
        for text in ('我还在做动画。', '我在画插画。', '我明天也要写歌。', '我做了一首歌的宣传页。',
                     '我给自己写了首歌的听后感。', '我编了首歌名。', '我剪了短片里的一个镜头。',
                     '我朋友做了动画。', '我在听《我昨天做了一首歌》。', '我没写完这首歌。',
                     '我同桌说“我写完一首歌了。”', '把“我刚画完一幅画”翻译成日语。'):
            self.assertIsNone(shared_work(text), text)

    def test_when_singing_is_only_the_background(self):
        for text in ('我在录《Remember》的时候和朋友吵架了。', '我在录《Remember》的时候突然停电，文件都丢了。'):
            messages, turn = self.packet(text)
            self.assertEqual(turn.references.outlook, '唱歌时发生的另一件事')
            self.assertFalse(turn.recording_check or turn.references.knowledge)
            self.assertIn('先回应后来发生的事', messages[-1]['content'])
        for text in ('我昨天刚做完一首歌，今天就和朋友绝交了。', '我把《Remember》改成了门铃。',
                     '我把这首歌改成晚自习的下课铃。', '我把《Remember》做成了一张壁纸。'):
            self.assertIsNone(shared_work(text), text)
        for text in ('我自己做了一首歌，不过我觉得不好听。', '我刚剪完一部短片，可是很不满意。'):
            messages, turn = self.packet(text)
            self.assertEqual(turn.references.outlook, '刚做完又有点拿不准')
            self.assertIn('别急着替他下结论', messages[-1]['content'])
            self.assertNotIn('跟着他雀跃', str(messages))

    def test_a_small_palette_lasts_only_as_long_as_its_owner_and_topic(self):
        for made, limit, now in (
                (self.own, '我只会按三个键。', '突然觉得这三个键还挺能干的。'),
                ('我刚做了一部动画。', '说起来我就只用了两种颜色。', '原来这两种颜色也挺有用的嘛。'),
                (self.own, '可我只会弹四个音啊。', '我现在有点舍不得把它们换掉了。')):
            with self.subTest(limit=limit):
                self.assertEqual(self.scene(limit, made), '手边只有这么一点')
                self.assertTrue(creator_reconsidering(now, [made, limit]))
                self.assertIn('手里这点本事', self.packet(now, made, limit)[0][-1]['content'])
                self.assertNotIn('手里这点本事', self.packet(now, made, limit, gap=True)[0][-1]['content'])
                self.assertNotEqual(self.scene(limit, made, gap=True), '手边只有这么一点')
        for text in ('突然觉得有点饿了。', '这么一想，我好困啊。', '我有点舍不得删聊天记录。',
                     '这么一想，他还挺厉害的。', '我突然觉得你还挺厉害的。', '我舍不得换手机。',
                     '还是想把它们换掉。', '这样一想，我又不想聊了。', '我同学挺有用。'):
            self.assertFalse(creator_reconsidering(text, [self.own, '我只会弹四个音。']), text)
        for lead in ('我同学画了幅画。', '我在看《我画了一幅画》。', '我写了首歌评。', '请复述“我写了首歌”。'):
            self.assertFalse(creator_reconsidering('它还挺厉害的。', [lead, '只会画圆圈。']))

    def test_the_same_song_can_have_different_performers(self):
        for text in (self.cover, '我哼着《Remember》去上班了。', '刚试着把这首歌弹成了华尔兹。',
                     '我试着翻唱了一遍《リメンバー》。', '我把《Remember》改成了小提琴独奏。'):
            with self.subTest(text=text):
                messages, turn = self.packet(text)
                self.assertEqual(turn.references.outlook, '有人把歌唱成自己的样子')
                self.assertFalse(turn.recording_check)
                self.assertFalse(turn.references.knowledge)
                self.assertIn('还没听见', messages[-1]['content'])
        for text in (self.friend, '她唱《Remember》的时候想起了同学。', '我同桌录那首歌的时候在打哈欠。'):
            messages, turn = self.packet(text)
            self.assertFalse(turn.recording_check)
            self.assertEqual(turn.references.outlook, '他在说另一位演唱者')
            self.assertFalse(turn.references.knowledge)
            self.assertNotIn('这回在唱或改编的是他', str(messages))
            self.assertFalse(self.packet('他是故意留那一声的吗？', text)[1].recording_check)

    def test_recording_a_broadcast_or_changing_a_setting_is_not_performing(self):
        for text in ('我录了《今日新闻》。', '我录了《Remember》演唱会。', '我在录《Remember》歌词。',
                     '我录了《Remember》的舞台实况。', '朋友把《Remember Me》做成了闹钟。',
                     '我把《Remember》换成了手机铃声。', '我用录音笔录了她的演出。'):
            self.assertIsNone(shared_work(text), text)

    def test_a_comparison_asks_about_the_singers_take_only_when_explicit(self):
        for earlier in (self.cover, self.friend):
            for text in ('那你录原版的时候也会这样吗？', '你当时也这样吗？'):
                messages, turn = self.packet(text, earlier, reply='她当时录了六十七遍。')
                self.assertTrue(turn.recording_check)
                self.assertIn('录音细节未知', str(messages))
                self.assertNotIn('六十七遍', str(messages))
                self.assertFalse(self.packet(text, earlier, gap=True)[1].recording_check)
            self.assertFalse(self.packet('那一下是故意留的吗？', earlier)[1].recording_check)
        self.assertTrue(self.packet('我录《Remember》的时候很紧张，你当时也这样吗？')[1].recording_check)
        self.assertFalse(self.packet('你当时也这样吗？', self.cover, '说到别的事，我买了袋糖。')[1].recording_check)

    def test_she_can_be_curious_without_having_heard_anything(self):
        for text in ('好听吗？', '你听过了吗？', '我的声音你听出来了吗？', '那你喜欢我的声音吗？',
                     '你又没听过，怎么知道？', '我还没唱给你听呢！'):
            with self.subTest(text=text):
                messages, turn = self.packet(text, self.cover)
                self.assertEqual(turn.references.outlook, '还没听到的作品')
                self.assertIn('只读到他的描述', messages[-1]['content'])
                self.assertFalse(turn.recording_check)
                self.assertNotEqual(self.scene(text, self.cover, gap=True), '还没听到的作品')
        for text in ('你要听吗？', '你想不想听？', '你想听听吗？'):
            messages, turn = self.packet(text, self.own)
            self.assertIn('想听的那点急切', messages[-1]['content'])
            self.assertNotEqual(turn.references.outlook, '还没听到的作品')
        for text in ('你觉得你的《Remember》好听吗？', '你喜欢雨声吗？', '你听过室友的歌吗？'):
            self.assertNotEqual(self.scene(text, self.cover), '还没听到的作品')

    def test_a_second_clause_can_still_teach_a_habit(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp, APPDATA=tmp):
            store = MemoryStore(Path(tmp) / 'work.db', codec=lambda b, **kwargs: b)
            prefs = dict(profile({}), learning_mode='auto')

            def submit(text):
                turn = GrowthTurn(text, prefs, store=store, previous_adjacent=True)
                messages_for([dict(role='user', content=text)], dict(prefs, _growth=turn))
                return turn

            for text in (self.cover, self.friend, self.own, '我剪完第一部动画了。'):
                turn = submit(text)
                self.assertFalse(turn.ask)
                self.assertFalse(turn.proposals)
            for note in ('我喜欢听木吉他。', '以后别句句都问我。'):
                self.assertTrue(submit(note).ask)
                self.assertTrue(submit('我刚写完一首歌，' + note).ask)
            turn = submit('我刚写完一首歌，以后叫我风铃就好。')
            self.assertEqual([(row.kind, row.key) for row in turn.proposals], [('preference', 'name')])
            self.assertEqual(list(store.snapshot().rows), [])

    def test_her_own_story_does_not_replace_the_question(self):
        message, _ = self.packet('我翻唱过《Remember》，原来是谁写给谁的？')
        self.assertIn('先答写给谁', message[-1]['content'])
        message, _ = self.packet('我翻唱过《Remember》，想核对现实里是谁作词作曲的。')
        self.assertIn('Remember现实制作署名', str(message))
        self.assertEqual(search_query('请联网搜索《Remember》的官方专辑页面。'), '《Remember》的官方专辑页面。')
        self.assertIsNone(search_query('我刚翻唱了《Remember》，请联网搜索这首歌的官方专辑页面。'))
        self.assertEqual(self.scene('你知道我为什么会翻唱这首歌吗？', self.cover), '为什么偏偏选了它')
        for text in ('我只会按三个键，你帮我想想怎么改？', '我刚做了一首歌，别再追问。',
                     '室友说“我刚做完一首歌”。', '我想知道你会怎么做。'):
            self.assertNotIn(self.scene(text, self.own), ('他刚做出了自己的作品', '手边只有这么一点'))
