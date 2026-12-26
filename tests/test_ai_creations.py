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

    def test_recording_is_not_audio_input_and_a_description_gets_the_floor(self):
        for statement in ('还录了一小段。', '我刚才录了段海浪声。', '我录了一小段雨声。'):
            for question in ('你听见了吗？', '听到了吗', '小八，能听见吗？'):
                with self.subTest(statement=statement, question=question):
                    packet, turn = self.packet(question, statement, reply='我听见风铃响了。')
                    self.assertEqual(turn.references.outlook, '文字里提到的录音')
                    self.assertIn('没有听到录音', packet[-1]['content'])
                    self.assertNotIn('风铃', str(packet))
                    self.assertFalse(turn.proposals or turn.ask or turn.references.earlier_turns)
            self.assertNotEqual(self.scene('你听见了吗？', statement, gap=True), '文字里提到的录音')
        for statement in ('他说“我录了一小段”。', '我准备录一小段。', '我刚才说的话', '我还没录好。'):
            self.assertNotEqual(self.scene('你听见了吗？', statement), '文字里提到的录音')
        for question in ('你那时听到彩叶的歌了吗？', '你听过《Remember》吗？', '你猜我录了什么？',
                         '同桌问我“你听到了吗？”', '你能教我怎么录吗？'):
            self.assertNotEqual(self.scene(question, '我录了一小段。'), '文字里提到的录音')
        packet, _ = self.packet('那我形容给你听。', '还录了一小段。', '你听见了吗？')
        self.assertIn('他要给你形容一下', packet[-1]['content'])
        self.assertIn('直接告诉他你在听', packet[-1]['content'])
        self.assertNotIn('直接告诉他你在听', self.packet('哗啦一下，后面几秒特别安静。', '那我形容给你听。')[0][-1]['content'])

    def test_an_unseen_craft_and_a_correction_after_her_guess(self):
        for made in ('闲着没事，我折了条纸船。', '我折了一只纸鹤。', '刚才我叠了个纸飞机。'):
            packet, turn = self.packet('你觉得怎么样？', made, reply='翅膀上有颗红星。')
            self.assertEqual(turn.references.outlook, '还没看见的手工')
            self.assertNotIn('红星', str(packet))
            self.assertIn('还没看到成品', packet[-1]['content'])
            packet, turn = self.packet('可是我还没给你看呢。', made, '你觉得怎么样？', reply='蓝色的好漂亮。')
            self.assertIn('还没给你看成品', packet[-1]['content'])
            self.assertNotIn('蓝色', str(packet))
            self.assertNotEqual(self.scene('你觉得怎么样？', made, gap=True), '还没看见的手工')
            self.assertNotEqual(self.scene('你觉得怎么样？', made, '我买了张车票。'), '还没看见的手工')
        for text in ('我朋友折了一只纸鹤。', '我没折过纸船。', '我把纸船送人了。', '如果我折了条纸船。',
                     '我折了条纸船这句话怎么翻译？', '我刚才录了段话。'):
            self.assertNotEqual(self.scene('你觉得怎么样？', text), '还没看见的手工')

    def test_an_added_drawing_and_its_imperfection_belong_to_the_listener(self):
        for line, drawing in (('我在船头画了颗小星星。', '小星星'), ('我在书签上画了一朵花。', '一朵花'),
                              ('我在明信片背面画了一只兔子。', '一只兔子')):
            with self.subTest(line=line):
                self.assertIn('自己加的小图案', self.packet(line)[0][-1]['content'])
                packet, turn = self.packet('歪得有点好笑。', line, reply='是颗红心吗？')
                self.assertIn('他画歪了', packet[-1]['content'])
                self.assertNotIn('红心', str(packet))
                self.assertNotIn(drawing, packet[0]['content'])
                self.assertIn(line, packet[-2]['content'])
                self.assertFalse(turn.proposals or turn.ask or turn.references.earlier_turns)
        for text in ('我在船头画了颗小星星？', '我朋友在船头画了颗星星。', '我在纸上画了什么？',
                     '我在纸上画了颗星星吗', '我打算在纸上画只老虎。', '他问“我在纸上画了什么？”'):
            self.assertNotIn('他画歪了', self.packet('歪得有点好笑。', text)[0][-1]['content'])
        self.assertNotIn('他画歪了', self.packet('歪得有点好笑。', line, gap=True)[0][-1]['content'])

    def test_compare_two_designs_only_after_a_first_person_choice(self):
        drawing, joke = '我在船头画了颗小星星。', '歪得有点好笑。'
        colour, sketch = '你要是也折一只，想用什么颜色？', '那你会在上面画什么？'
        compare = '咱俩的小船有什么不一样？'
        prior = (drawing, joke, colour, sketch)
        self.assertIn('自己选一种颜色', self.packet(colour, drawing, joke)[0][-1]['content'])
        self.assertIn('自己想画的一个', self.packet(sketch, drawing, joke, colour)[0][-1]['content'])
        for reply in ('我想画一只蜗牛。', '我画个蜗牛，看看能走多远。'):
            packet, turn = self.packet(compare, *prior, reply=reply)
            self.assertIn('按图案来回答', packet[-1]['content'])
            self.assertNotIn('蜗牛', packet[0]['content'])
            self.assertIn('"听众画的图案": "小星星"', packet[-2]['content'])
            self.assertIn('"你刚说想画的图案": "蜗牛"', packet[-2]['content'])
            self.assertNotIn('看看能走多远', str(packet))
            self.assertFalse(turn.proposals or turn.ask or turn.references.earlier_turns)
        for reply in ('你画的是蜗牛。', '我画什么呢？', '我没画蜗牛。', '我画个小猫，还是画蜗牛？',
                      '我画风筝，改成蜗牛。', '同学说“我画蜗牛”。', '你喜欢画蜗牛吗？', '我画个蜗牛和小狗。'):
            self.assertNotIn('你刚说想画的图案', str(self.packet(compare, *prior, reply=reply)[0]))
        for other in ((drawing, joke, '天气不错。', sketch), (drawing, '我画错了。', colour, sketch),
                      (drawing, colour), (drawing, colour, sketch, '不说这个了。'), ('我在贺卡上画了头鹿。', sketch)):
            self.assertNotIn('听众画的图案', str(self.packet(compare, *other, reply='我画个蜗牛。')[0]))
        self.assertNotIn('按图案来回答', str(self.packet(compare, *prior, gap=True, reply='我画个蜗牛。')[0]))
        self.assertNotIn('自己选一种颜色', self.packet('我要是也折一只，想用什么颜色？', drawing)[0][-1]['content'])

    def test_questions_do_not_confirm_finished_work(self):
        self.assertNotEqual(self.scene('你看到了吗？', '我拍了张照片？'), '文字里提到的画面')
        self.assertNotEqual(self.scene('你觉得怎么样？', '我折了个纸飞机？'), '还没看见的手工')
        self.assertNotEqual(self.scene('我还没给你看呢？', '我折了个纸飞机。'), '还没看见的手工')

    def test_picture_sound_and_ambiguous_clip_stay_distinct(self):
        for last in ('我拍了张照片。', '我刚才录了一小段视频。', '我还录了几秒。'):
            packet, _ = self.packet('看得见吗？', last, reply='是蓝天吧？')
            self.assertIn('没有看到画面', packet[-1]['content'])
            self.assertNotIn('蓝天', str(packet))
            self.assertNotIn('没有听到录音', packet[-1]['content'])
        for statement, question in (('我拍了一张照片。', '听得到吗？'), ('我录了段风声。', '看得见吗？'),
                                    ('我录了个视频教程。', '看见了吗？'), ('我跟他说“我拍了张照片”。', '看到了吗？')):
            self.assertNotIn(self.scene(question, statement), ('文字里提到的录音', '文字里提到的画面'))
        self.assertIn('录的是什么', shared_work('我录了一小段。').cue)
        self.assertIn('声音是什么样的', shared_work('我录了一小段。', ['刚才的雨声真好听。']).cue)
        for prior in ('如果有鸟叫声就好了。', '没听到风声。', '他说“刚才的雨声很好听”。', '她说话的声音很小。'):
            self.assertIn('录的是什么', shared_work('我录了一小段。', [prior]).cue)
        for text in ('我录了一小段。', '我录了段海浪声。', '我拍了张照片。'):
            cue = shared_work(text, can_ask=False).cue
            self.assertNotIn('问他', cue)
            packet, _ = self.packet(text, '一件事。', '正想说。', reply='是什么？')
            self.assertNotIn('问他', packet[-1]['content'])
            self.assertIn('别接问题', packet[-1]['content'])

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
