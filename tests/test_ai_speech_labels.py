"""Only the assistant's own chat label may be dropped. Keep dialogue the listener asked to read."""
import unittest

from app.ai_reply import delivery_batches, display_part, gesture_note, spoken_text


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
