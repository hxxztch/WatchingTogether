"""Only the assistant's own chat label may be dropped. Keep dialogue the listener asked to read."""
import unittest

from app.ai_reply import delivery_batches, display_part, gesture_note, pause_ms, spoken_text


class SpokenLabelTests(unittest.TestCase):
    def test_names_used_for_the_same_speaker_keep_the_stops(self):
        text = '我还想再听一遍呢。\n你能再唱一次吗？'
        for name in ('小八', '八千代', '月见八千代', '月見八千代', '月見ヤチヨ', 'ヤチヨ', 'Yachiyo'):
            for prefix in (name + '：', '【' + name + '】：', name + '（眨眨眼）：',
                           '**' + name + '：** ', '**' + name + '**: ', name + ': **（轻笑）** '):
                with self.subTest(prefix=prefix):
                    answer = spoken_text(prefix + text, '那一小段你还想听吗？')
                    self.assertEqual(answer, text)
                    self.assertEqual([display_part(line) for group in delivery_batches(answer)
                                      for line in group], text.splitlines())
                    self.assertEqual(spoken_text(answer), answer)
        self.assertEqual(spoken_text('小八：欸？\n  小八：我也有份呀。'), '欸？\n我也有份呀。')
        self.assertEqual(spoken_text('小八：**那当然啦！**'), '**那当然啦！**')
        self.assertEqual(spoken_text('**小八**：**那当然啦！**'), '**那当然啦！**')

    def test_the_subject_in_a_gesture_can_be_her_nickname(self):
        for intro in ('（小八眨了眨眼睛）', '（月見八千代轻轻点头）', '（小八歪头，托着下巴）'):
            self.assertTrue(gesture_note(intro))
            self.assertEqual(spoken_text(intro + '怎么啦？'), '怎么啦？')
            with self.assertRaises(RuntimeError):
                spoken_text('小八：' + intro)
        self.assertEqual(spoken_text('（小八在草地上看星星）是画名。'), '（小八在草地上看星星）是画名。')

    def test_lyrics_quotes_and_other_people_are_not_speaker_noise(self):
        raw = '小八：（眨眼）你来啦！\n小八：要坐哪边？'
        for q in ('请逐字复述', '帮我写个剧本', '请原样引用', '翻译一下这句话', '查一下出处'):
            with self.subTest(q=q):
                self.assertEqual(spoken_text(raw, q), raw)
        examples = ('“小八：这张票给你。”是第二句。', '我叫小八：你还记得吗？', '（小八眨眼）是什么意思？',
                    '【小八】这幅画挺有意思的呀。', '（小八的微笑）是歌名。', '小八：12 票\n辉夜：5 票',
                    '小八：嗯。\n  **彩叶：** 好。', '【小八】：嗯。\n【辉夜】：好。', '八千代唱段：第一段',
                    '小八：这句照抄。\n> 引用', '小八：看这里。\nhttps://example.test/', '小八：\n1. 柠檬\n2. 糖')
        for item in examples:
            with self.subTest(item=item):
                self.assertEqual(spoken_text(item), item)

    def test_chinese_chat_keeps_a_delay_at_typed_stops(self):
        for lines in (['我还当真了.', '小八哪知道你在逗我呢.', '好险呀.'],
                      ['还想唱一首.', '《雪.夜》怎么样？'],
                      ['已经听了两遍啦.', ' 小八也会唱了.'],
                      ['我也试了一下.', '这块松饼居然是方的。']):
            line = ''.join(lines)
            self.assertEqual(delivery_batches(line), [lines])
            self.assertEqual(delivery_batches(line, one_sentence=True), [[part] for part in lines])
        self.assertEqual(delivery_batches('Hello. Good night.', one_sentence=True), [['Hello.'], [' Good night.']])

    def test_a_name_number_or_copyable_answer_keeps_its_periods(self):
        for text in ('第 3.5 集的歌我还记得。', '还不到 2.0 呢。', '小八......本来还想瞒着你呢。',
                     '小八...... 其实不太行。', '小八听了《月亮.海风》呀。', '他说“我来.你等着”就跑了。',
                     '小八也看过 Dr. Stone 呀。', '小八知道Dr. Stone。', '她把歌存在 duet.v2.wav 里了。', '看这张 夕阳.照片.jpg 呀。',
                     '去 月读.中国 看看。', r'图片在 C:\画集\月亮.星星', '我把它存在 /画集/月亮.星星 了。', '你看 https://example.org/小八.生日',
                     '是「你要.这个」里面的那一个点吗？', '第一句呢.第二句 `abc.efg` 和后面的。'):
            with self.subTest(text=text):
                self.assertEqual(delivery_batches(text, one_sentence=True), [[text]])
        source = '小八也在听.那我\n就再陪你一会儿.'
        for question in ('请逐字复述', '一次发完就好', '查一下出处'):
            self.assertEqual(delivery_batches(source, question), [[source]])
            self.assertEqual(display_part(source, question), source)

    def test_a_wrapped_subject_gets_one_pause_for_the_whole_thought(self):
        for start in ('那我', '那小八', '那我们', '不过我', '可是人家', '所以我', '其实我', '这次我', '原来小八',
                      '下次我们', '明天我', '现在人家'):
            for sep in ('\n', '\r\n', '\n    '):
                raw = start + sep + '就留下来再唱一首。'
                with self.subTest(start=start, sep=sep):
                    for single in (False, True):
                        self.assertEqual(delivery_batches(raw, one_sentence=single), [[raw]])
                    shown = start + '就留下来再唱一首。'
                    self.assertEqual(display_part(raw), shown)
                    self.assertEqual(pause_ms(raw), pause_ms(shown))
                    self.assertGreater(pause_ms(raw), 1000)

    def test_consecutive_wraps_do_not_tear_the_last_sentence_in_half(self):
        for nl in ('\n', '\r\n'):
            first = '好呀！' + nl
            middle = nl.join(['不过，', '那我', '其实', '还想听一遍。']) + nl
            last = '刚才那句唱得可真好听。'
            text = first + middle + last
            speech = delivery_batches(text)
            self.assertEqual(speech, [[first, middle, last]])
            self.assertEqual(''.join(speech[0]), text)
            self.assertEqual(display_part(middle), '不过，那我其实还想听一遍。')
        for text in ('那我呢？\n我也想去呀！', '其实我先到的\n你没看见吧？', '我也去\n明天见啦。'):
            self.assertEqual([display_part(s) for group in delivery_batches(text) for s in group], text.splitlines())
