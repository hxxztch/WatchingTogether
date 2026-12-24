"""Keep a short-lived address inside its own utterance, including a two-clause change."""
from unittest import TestCase

from app.ai_assistant import messages_for
from app.ai_learning import proposals_for
from app.ai_social import day_name, intimate_request, social_turn


def names(q):
    return [(p.enabled, p.text) for p in proposals_for(q) if p.key == 'name']


class LimitedNamesTests(TestCase):
    def test_date_binds_to_both_halves_of_the_same_request(self):
        for q in ('今天别叫我小夏，叫我月亮吧。', '今天不要叫我小夏了。改叫我小满。',
                  '别叫我小夏，今天喊我小满。', '今天我想换个称呼，喊我小星。', '今天不想用原名，就喊我小满。',
                  '那今天，叫我小满吧。', '今儿个，叫我小满。', '今天改个称呼，别叫我小夏，喊我小满吧。',
                  '今天改口，喊我小夏。', '小八，今晚，喊我小满吧。', '叫我小满，就今天。',
                  '叫我小满今天就好。', '今晚先别叫我小夏，改叫我小柚吧。', '今天晚上别喊我小满，称呼我小夏就好。', '叫我小满吧，今天就好。',
                  '别叫我小夏，喊我小满吧，就今晚。', '这会儿，叫我小满。', '喊我小满就今天。'):
            with self.subTest(q=q):
                self.assertFalse(names(q))

    def test_one_day_name_in_the_turn_without_the_old_setting(self):
        for q in ('今天别叫我小麦，叫我豆豆吧。', '小八，叫我豆豆，就今晚。', '今天可以喊我豆豆吗？',
                  '今天我想换个称呼，喊我豆豆。', '今儿个，喊我豆豆！', '八千代今天，叫我豆豆。',
                  '月见八千代 今晚别喊我小夏，叫我豆豆。', '月见八千代叫我豆豆，就今天。',
                  '小八、今天，叫我豆豆。'):
            with self.subTest(q=q):
                self.assertFalse(names(q))
                self.assertEqual(day_name(q), '豆豆')
                self.assertEqual(social_turn(q).scene, '临时换个叫法')
                msgs = messages_for([dict(role='user', content=q)],
                                    dict(user_name='另一称呼', learning_mode='off', author_notes=False))
                self.assertNotIn('另一称呼', str(msgs))
                self.assertIn('换个叫法', msgs[-1]['content'])
        for q in ('今天可以叫我老公吗？', '喊我亲爱的，就今天。', '今晚喊我老婆吧。'):
            self.assertTrue(intimate_request(q))
            self.assertEqual(social_turn(q).scene, '初次请求亲昵称呼')
            self.assertFalse(names(q))
        for q in ('今天想喝奶茶，叫我豆豆吧。', '今天叫我小满。你知道我喜欢什么吗？',
                  '我朋友说今天喊我豆豆。', '“今天喊我豆豆。”', '今天喊我小夏还是小满？',
                  '今天别叫我小麦了。', '今天喊我妈吃饭。'):
            self.assertFalse(day_name(q), q)

    def test_other_preferences_are_not_discarded_with_a_one_day_name(self):
        for sep in ('，', ',', '。', '！', '；', '\n'):
            for left, right in (('今天别叫我小夏', '叫我小满吧'), ('喊我小满吧', '就今天')):
                with self.subTest(sep=sep, left=left):
                    self.assertEqual([p.key for p in proposals_for(left + sep + right + '。我喜欢抹茶。')],
                                     ['taste/抹茶'])

    def test_mentions_of_time_do_not_silence_distinct_or_explicit_lasting_requests(self):
        for q in ('叫我小满，今天想聊什么？', '今天我去了公园，叫我小满吧。',
                  '今天别叫我去开会，叫我小满吧。', '以后叫我小满吧，今天叫我小霜。', '叫我小满，今天就好好休息。',
                  '今天我想听你唱歌。喊我小满吧。', '今天晚上聊电影，叫我小满就好。',
                  '今天叫我小霜。以后叫我小满吧。', '今天到这儿吧。以后叫我小满。'):
            with self.subTest(q=q):
                picked = names(q)
                self.assertEqual(len(picked), 1)
                self.assertTrue(picked[0][0] and '小满' in picked[0][1])
        self.assertEqual(names('别叫我小麦了，改叫我小夏。'), [(True, '改叫我小夏')])
        self.assertEqual(names('别叫我小夏了。'), [(False, '别叫我小夏了')])
