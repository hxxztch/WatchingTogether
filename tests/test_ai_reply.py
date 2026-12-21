"""Short chat delivery, topic invitations and independent judgments."""
import io
import json
import unittest
from unittest.mock import patch

from app.ai_assistant import complete, messages_for
from app.ai_growth import GrowthTurn
from app.ai_reply import (continue_reply, finish_reply, next_question, pause_ms, reply_batches, reply_interruption,
                          reply_parts, spoken_text)


class ReplyTests(unittest.TestCase):
    scene = ('那场戏我最喜欢的是开头，大家刚坐下就开始抢话了。',
             '谁知道最吵的那个一碰见喜欢的人连招呼都不敢打。',
             '我还等着她下次见面能先开口，电影居然就这么结束了。')

    def test_wait_after_one_independent_question_even_in_a_short_reply(self):
        parts = ['你上次去电影院是什么时候？\n', '看的是哪部？', '后来又看过吗？']
        answer = ''.join(parts)
        for text in ('刚下班。', '今天你先问。', '你来问我，别一句话问三个啊。', '一次只问我一个问题，别连问。',
                     '她说“问我三个问题”。', '我喜欢《你问我三个问题》。', '这次换你问吧，以后聊歌时多说几句。'):
            with self.subTest(text=text):
                for expand in (True, False):
                    self.assertEqual(reply_batches(answer, text, more_room=expand), [[s] for s in parts])
        for text in ('问我三个问题吧。', '这次你问我三个关于电影的问题吧。', '你给我列出三个问题。',
                     '来玩快问快答。', '一次发完。', '翻译这句话。', '帮我写一份采访提纲。'):
            batches = reply_batches(answer, text)
            self.assertEqual(len(batches), 1, text)
            self.assertEqual(''.join(batches[0]), answer)
        for text in ('你想先看电影？还是先去吃饭？', '你知道吗？你能想象吗？那个人竟然是她。',
                     '我吗？我喜欢松饼。你吃过吗？', '“你叫什么？你住哪儿？”我才不会那样问呢。',
                     '我刚刚在看《你好吗？》和《真的是你吗？》。', '真的吗？！你也去过？',
                     '1. 你想看哪部？\n2. 明天再看吗？'):
            self.assertEqual(len(reply_batches(text)), 1, text)
        self.assertEqual(reply_batches('你会弹琴吗？或者更喜欢唱歌？会跳舞吗？'),
                         [['你会弹琴吗？', '或者更喜欢唱歌？'], ['会跳舞吗？']])

    def test_only_an_existing_adjacent_question_can_be_advanced_locally(self):
        first, second, third = '你听过哪一首？', '还记得旋律吗？', '你想唱吗？'
        for control in ('再问我一个吧。', '下一个问题', '继续问。', '下一问！', '八千代，接着问吧。'):
            self.assertTrue(next_question(control, first, second), control)
            self.assertTrue(next_question(control, first + second, third), control)
            self.assertFalse(next_question(control, first, '我也喜欢。'))
            self.assertFalse(next_question(control, '我喜欢这首歌。', second))
        for text in ('我当然会，继续问。', '再问一个关于电影的问题', '继续播放', '那下一个问题是什么？',
                     '不要继续问', '她说“再问一个吧”。'):
            self.assertFalse(next_question(text, first, second), text)

    def test_ordinary_chat_can_pause_after_a_complete_thought_under_120_chars(self):
        first, second, third = self.scene
        answer = ''.join(self.scene)
        for q in ('你喜欢哪场戏？', '你喜欢《你说？我说？》吗？', '我说“分别讲讲”。算了，聊聊这场戏。'):
            self.assertEqual(reply_batches(answer, q), [[first, second], [third]], q)
        for q in ('喜欢哪场戏？为什么？', '分别介绍两部电影', '推荐三部你喜欢的电影', '先讲开头，再说结尾'):
            self.assertEqual(reply_batches(answer, q), [list(self.scene)], q)
        self.assertEqual(reply_batches(answer, '一次发完吧'), [[answer]])
        self.assertEqual(reply_batches(answer, more_room=True), [list(self.scene)])
        self.assertEqual(reply_batches(answer, more_room=True, one_sentence=True), [[p] for p in self.scene])
        self.assertEqual(reply_batches('真的啊！我也想去。在哪儿？'), [['真的啊！', '我也想去。', '在哪儿？']])

    def test_a_pause_keeps_the_reason_the_answer_and_an_intro_together(self):
        first, second, third = self.scene
        long_second = second[:-1] + '，我还以为她肯定会第一个站出来，跟大家说个没完呢。'
        for left, right in (('这部我也很喜欢呀。', long_second),
                            ('知道为什么我一看到这场戏就会忍不住笑出来吗？', long_second),
                            ('当时我看见他们都往同一个方向看过去的时候，\n', long_second),
                            (first, '不过' + long_second),
                            (first, '因为' + long_second)):
            answer = left + right + third
            batches = reply_batches(answer)
            self.assertEqual(''.join(batches[0]), left + right)
            self.assertEqual(''.join(part for batch in batches for part in batch), answer)
        self.assertEqual(reply_batches(first + second + '太可惜了。'), [[first, second, '太可惜了。']])

    def test_a_film_exception_gives_more_room_only_on_eligible_turns(self):
        answer = ''.join(self.scene)
        for provider in ('qwen', 'deepseek'):
            for q, single, room, count in (('今晚看什么电影？', False, True, 1),
                                           ('这次只说一句，今晚看什么电影？', True, False, 3),
                                           ('今晚听什么歌？', True, False, 3)):
                turn = GrowthTurn(q, {'learning_mode': 'off'})
                history = [{'role': 'user', 'content': '平时一次只说一句，聊电影时可以多说点。'},
                           {'role': 'assistant', 'content': '嗯。'}, {'role': 'user', 'content': q}]
                messages = messages_for(history, {'provider': provider, '_growth': turn})
                self.assertIn('留点空给他接话', messages[0]['content'])
                self.assertEqual('多听几句' in messages[-1]['content'], room)
                self.assertEqual((turn.one_sentence, turn.more_room), (single, room))
                batches = reply_batches(answer, q, one_sentence=turn.one_sentence, more_room=turn.more_room)
                self.assertEqual(len(batches), count)
                self.assertEqual(''.join(part for batch in batches for part in batch), answer)

    def test_a_wrapped_clause_is_not_a_pause_even_at_the_end_of_a_full_group(self):
        opening = '我还以为大家会看完就走。'
        middle = '后来才发现居然没人愿意先离开。'
        for separator in ('，\n', '：\r\n', '、\n\n', ', \r\n\r\n', '—\n'):
            line = '大家还在等着看的那一段' + separator + '偏偏是最后才放出来的。'
            answer = opening + middle + line + '我果然还是喜欢这种出其不意的结尾。' * 5
            for mode in ({}, {'one_sentence': True}, {'more_room': True}):
                batches = reply_batches(answer, **mode)
                beats = [beat for batch in batches for beat in batch]
                self.assertIn(line, beats)
                self.assertEqual(''.join(beats), answer)
        question = '你知道最后大家为什么都没走吗？'
        reason = '因为在那之前谁都没见到过那只猫出现。'
        answer = opening + middle + question + reason + '我还以为这回没有它了。' * 6
        for mode in ({}, {'more_room': True}):
            batches = reply_batches(answer, **mode)
            self.assertTrue(any(question + reason in ''.join(batch) for batch in batches))
            self.assertTrue(all(1 <= len(batch) <= 3 for batch in batches))
            self.assertEqual(''.join(part for batch in batches for part in batch), answer)

    def test_the_prompt_and_display_agree_when_a_long_reply_is_declined(self):
        short = ('不用详细讲', '别讲得那么详细', '别展开讲', '别一口气说完', '不用一次发完',
                 '别给我列清单', '不要一口气发完', '别讲太多', '不用完整说一遍', '这次不要一次说完',
                 '别说太多，讲讲《Remember》吧', '这次详细点。算了，还是用一句话就好')
        whole = ('这次详细讲', '别光用一句话', '请一次性讲完', '我想听完整的', '不用分句', '别只说一句',
                 '上次你只说了一句，这次能详细讲吗？')
        for q in short + whole:
            with self.subTest(q=q):
                turn = GrowthTurn(q, {'learning_mode': 'off'})
                history = [{'role': 'user', 'content': '以后一次说一句。'},
                           {'role': 'assistant', 'content': '好呀。'}, {'role': 'user', 'content': q}]
                prompt = messages_for(history, {'_growth': turn})[-1]['content']
                self.assertEqual(turn.one_sentence, q in short)
                if q in short:
                    self.assertNotIn('可以多讲几句', prompt)
                answer = '是呀。等我一下！'
                self.assertEqual(reply_batches(answer, q, one_sentence=turn.one_sentence),
                                 [['是呀。'], ['等我一下！']] if q in short else [[answer]])
        for q in ('你第一次发歌是什么时候？', '歌名是《一次说完》吗？', '她说“一口气说完”是什么意思？'):
            self.assertEqual(reply_batches('好呀。等我一下！', q, one_sentence=True), [['好呀。'], ['等我一下！']])

    def test_gestures_are_distinct_from_quotes_and_typographic_emphasis(self):
        for prefix in ('（眨了眨眼睛，笑着摆了摆手）', '八千代：（凑过来小声说）', '（托腮）',
                       '*轻轻地歪了歪头* ', '（沉默了一会儿）', '**（小声地笑了笑）** '):
            answer = prefix + '我也想再听一遍。'
            for q in ('聊聊这首歌吧', '别复述我刚才说的话', '不要复述我的问题，直接回答'):
                self.assertEqual(spoken_text(answer, q), '我也想再听一遍。')
            for q in ('请你复述我刚才说的话', '帮我写个剧本', '请原样引用'):
                self.assertEqual(spoken_text(answer, q), answer)
        self.assertEqual(spoken_text('好呀。（眼睛亮晶晶的）'), '好呀。')
        for text in ('**微笑**是歌名。', '（笑）可以指语气。', '（眨眼，第三版）我听过。',
                     '“（歪头）”是动作吗？', '（眼睛亮晶晶的画面）在片尾。', '你说的（托腮）是什么意思？'):
            self.assertEqual(spoken_text(text), text)

    def test_one_sentence_preference_pauses_even_on_short_ordinary_messages(self):
        for parts in (['好呀。', '走吧！'], ['你也看了？！', '我还以为就我一个人。', '你看到哪儿了？'],
                      ['我选《往哪走？》。\n', '她说“好呀！明天见。”就走了。', '我没跟上。'],
                      ['你听这个。', '第一段我改了好几次。' * 12, '好了。']):
            answer = ''.join(parts)
            batches = reply_batches(answer, '别一口气说那么多', one_sentence=True)
            expected = parts if len(answer) < 120 else [parts[0], *['第一段我改了好几次。'] * 12, parts[-1]]
            self.assertEqual(batches, [[part] for part in expected])
            self.assertEqual(''.join(part for part, in batches), answer)
        self.assertEqual(reply_batches('好呀。走吧！'), [['好呀。走吧！']])

    def test_one_sentence_never_splits_a_quote_source_or_requested_whole_text(self):
        answer = '好呀。等我一下！'
        for q in ('查一下来源', '一次发完就好', '一口气讲完', '完整说一遍', '你详细说说', '把原文念给我听'):
            self.assertEqual(reply_batches(answer, q, one_sentence=True), [[answer]], q)
        for text in ('1. 第一步。\n2. 第二步。', '介绍。https://example.test/', '「刚好！一起去吧。」'):
            self.assertEqual(reply_batches(text, one_sentence=True), [[text]])

    def test_long_ordinary_chat_pauses_at_unquoted_complete_sentences(self):
        first = '我记得。'
        middle = '喜欢的那一段是她说“别着急！我明天再来。”之后，大家都站着不动。'
        answer = first + middle + '\n\n' + ''.join('再往后是第%d段。' % i for i in range(22)) + '嗯。'
        batches = reply_batches(answer, '你喜欢哪一段？')
        self.assertGreater(len(batches), 1)
        self.assertEqual(''.join(part for batch in batches for part in batch), answer)
        self.assertIn(middle, ''.join(batches[0]))
        self.assertTrue(all(1 <= len(batch) <= 3 and all(p.strip() for p in batch) for batch in batches))
        self.assertNotEqual(batches[-1], ['嗯。'])
        self.assertEqual(reply_batches('《' + answer + '》'), [['《' + answer + '》']])
        self.assertEqual(reply_batches('好呀。'), [['好呀。']])
        self.assertGreater(len(reply_batches('好呀！' * 120)), 1)

    def test_explicit_long_requests_and_structured_content_never_pause(self):
        answer = '我想先说说那天晚上的事。' * 19
        for q in ('完整说一遍', '把原文念给我听', '你展开讲吧', '一次发完就好', '查一下来源', '写一篇影评',
                  '我想听你说。算了，还是列个清单吧。'):
            self.assertEqual(reply_batches(answer, q), [[answer]], q)
        for text in ('1. ' + answer, '《第一章》\n> ' + answer, answer + ' https://example.test/'):
            self.assertEqual(reply_batches(text), [[text]])
        self.assertGreater(len(reply_batches(answer, '先给我清单。算了，聊聊这场戏吧。')), 1)

    def test_a_story_has_room_before_a_separate_unsolicited_follow_up(self):
        q = '能给我讲一讲这首歌吗？'
        for first, last in (
                ('我那时还叫辉夜。', '你听的时候，记住了哪一段？'),
                ('我那时还叫辉夜。\n\n', '你听起来，是什么感觉？'),
                ('我最喜欢的就是那一小节呀～\n\n', '至于后来……想听的话，我可以接着讲。'),
                ('我也帮着填过词。', '等哪天你想说的时候，八千代再听你说。'),
                ('我唱过很多遍了。', '你想听哪一段？')):
            answer = first + last
            self.assertEqual(reply_batches(answer, q), [[first], [last]])
            self.assertEqual(reply_batches(answer, '别再把话题丢给我，我不是彩叶。'), [[first], [last]])
            self.assertEqual(spoken_text(answer, q), answer)
            for invitation in ('讲讲这首歌，讲完再问我一个问题。', '这次你问我吧', '我想跟你讲讲我的经历',
                               '我不是彩叶，你能不能问问我喜欢的歌？', '讲讲这首歌，别说太长，最后再问我。',
                               '我刚听完这首歌。', '我们轮流讲讲自己的事。'):
                self.assertEqual(len(reply_batches(answer, invitation)), 1)
            for explicit in ('这次完整讲讲这首歌', '把这段原样发给我', '告诉我这段话的出处'):
                self.assertEqual(reply_batches(answer, explicit), [[answer]])
        long_answer = '我还记得那回。' * 22 + '你听它的时候，最喜欢哪一句？'
        result = reply_batches(long_answer, q)
        self.assertEqual(result[-1], ['你听它的时候，最喜欢哪一句？'])
        self.assertEqual(''.join(part for batch in result for part in batch), long_answer)

    def test_rewording_keeps_an_unrequested_self_evaluation_separate(self):
        for q in ('你刚说的话像背台词，换成你现在自己想说的。', '像在背台词。', '换个说法。'):
            first = '我想看的还是第二部。'
            for check in ('这样总不像背台词了吧？', '这样说自然点了吗？', '这样是不是更像我了？',
                          '你觉得我这样说自然吗？', '这回听起来自然一点了吗？'):
                self.assertEqual(reply_batches(first + check, q), [[first], [check]])
                self.assertEqual(reply_batches(first + check, '你可以问问我。'), [[first, check]])
            for answer in ('这样说自然点了吗？', first + '彩叶来了吗？', first + '她当时问“这样说自然点了吗？”',
                           first + '这样你能听见我了吗？', first + '她当时问：\n\n这样说自然点了吗？'):
                self.assertEqual(len(reply_batches(answer, q)), 1)

    def test_a_refusal_to_be_interviewed_is_not_an_invitation(self):
        first = '我当时还没写完。'
        last = '你想听哪一段？'
        for q in ('请讲讲这首歌，不要再问我。', '能讲一讲吗？不是让你来问我。',
                  '我不是彩叶，也没说你可以问我。', '能不能别再问我想听哪段，讲讲当年的事吧。',
                  '我不是说让你采访我，讲讲你的故事吧。', '她说你来问我，还是先讲讲你的事吧。',
                  '我和同事轮流上班。讲讲你的近况吧。', '讲讲这首歌，帮我选一段。'):
            self.assertEqual(reply_batches(first + last, q), [[first], [last]], q)

    def test_the_only_sentence_quoted_questions_and_real_clarifications_stay_visible(self):
        q = '能给我讲讲这首歌吗？'
        for answer in ('你想听哪一段？', '我还记得她问我“你想听哪一段？”', '我当时也拿不准。她来了吗？',
                       '我问她选哪一段。\n她说“你想听哪一段？”', '我没听清歌名。你说的是哪一首？',
                       '我刚唱完一小段。你想听哪一段我就先唱哪一段。', '我记得当时她说：\n\n你想听哪一段？'):
            self.assertEqual(len(reply_batches(answer, q)), 1, answer)

    def test_request_to_hear_more_is_standalone(self):
        for text in ('请继续', '继续讲', '接着说吧。', '八千代，你往下讲！', ' 继续 '):
            self.assertTrue(continue_reply(text))
        for text in ('继续播放', '继续视频', '你继续说，我想知道他们后来怎么样了。', '“接着说”',
                     '联网查一下接着说', '别继续了', '接着说是什么意思？', '记住：接着说'):
            self.assertFalse(continue_reply(text))

    def test_finish_is_a_standalone_request_for_the_existing_remainder(self):
        for text in ('八千代，剩下的一次发完。', '请把剩下的都发给我', '你先把剩下的直接说完吧',
                     '后面的内容，全部显示出来！', '接着讲完吧', '立即看完', '显示全部', '一次性说完'):
            self.assertTrue(finish_reply(text), text)
            self.assertFalse(continue_reply(text))
        for text in ('继续讲', '播放剩下的视频', '继续播放', '你一次性说完了吗？', '别一次发完', '她说“接着说完”',
                     '先说完再问我', '下一次说完吧', '一次讲完这个故事', '剩下的一次发完，顺便帮我查个歌名',
                     '请你现在把记忆里剩下的都发给我', '帮我查一下“接着讲完”', '我想看完这部电影'):
            self.assertFalse(finish_reply(text), text)

    def test_stop_is_distinct_from_playback_and_from_quoting_someone(self):
        for text in ('先别讲了', '八千代，打住吧。', '说到这里就好', '不用说了！',
                     '等等，别讲了。', '八千代，等一下！', '等下', '先等等，打住。'):
            self.assertEqual(reply_interruption(text), 'stop')
        for text in ('别讲了，聊聊别的。', '换个话题吧。', '不聊这个了，我想看电影。',
                     '等等，我说的是你想看什么。', '我又不是彩叶，你接着讲。', '先不聊电影了，讲讲松饼。',
                     '换个说法。', '你能再说一遍吗？', '我没听清，能再讲一次吗？', '你怎么又把问题推给我了？'):
            self.assertEqual(reply_interruption(text), 'change')
        for text in ('暂停一下', '暂停视频', '停一下视频', '她说“先别讲了”', '别讲了是什么意思？', '联网查一下电影',
                     '我等等再看', '等一下我朋友', '等等我', '等下去吃饭', '她说“算了，还是明天”。',
                     '她说“换个说法吧”', '再说一遍是什么意思？', '刚才你唱的那首歌可以再放一次吗？'):
            self.assertEqual(reply_interruption(text), '')

    def test_short_opening_does_not_leave_one_long_final_block(self):
        answer = '是呀！我也没想到。\n\n' + ('一开始我还以为她这次也不会来。' * 6)
        parts = reply_parts(answer)
        self.assertEqual(''.join(parts), answer)
        self.assertEqual(len(parts), 3)
        self.assertLess(max(map(len, parts)), len(answer) // 2)

    def test_spoken_reply_keeps_the_models_own_words(self):
        for answer, expected in (
                ('八千代：（轻轻歪了歪头）我倒是想听听最早那版。', '我倒是想听听最早那版。'),
                ('**月见八千代：** *眨眨眼* 你听出来啦？', '你听出来啦？'),
                ('八千代（小声地笑了笑）：刚才那局不算。', '刚才那局不算。'),
                ('【八千代】：「再来一局！」', '「再来一局！」'),
                ('（歪头，托着下巴）那首啊。 （轻笑一声）我也喜欢。', '那首啊。 我也喜欢。'),
                ('（点亮放映机）\n我想看这部。\n\n八千代：你呢？', '我想看这部。\n\n你呢？'),
                ('八千代：好呀！\n八千代：等一下。', '好呀！\n等一下。'),
                ('下一场也算我一个。（挥挥手）', '下一场也算我一个。'),
                ('想看第一部。 如果还有其他问题，随时告诉我！', '想看第一部。'),
                ('就叫放映会吧。\n如果您还有其他疑问，欢迎随时向我提问。', '就叫放映会吧。')):
            with self.subTest(answer=answer):
                self.assertEqual(spoken_text(answer), expected)
                self.assertEqual(spoken_text(expected), expected)

    def test_notes_quoted_speech_code_and_deliberate_writing_stay_intact(self):
        for text in ('她说“八千代：（歪头）等一等！”', '「好呀。（笑）那明天见。」',
                     '第一版（现场录音）我很喜欢。', '演唱的是月见八千代（CV：早见沙织）。',
                     '（2026 年版）有两个声道。', '（笑声采样）是那首歌的开头。', '我喜欢你画的（微笑）',
                     '八千代：好呀。\n彩叶：出发。', '（・∀・）我也想看。', '还是（没看过的那部）吧。',
                     '如果还有其他问题，随时告诉我。', '你说的是“如果还有其他问题，随时告诉我。”这句吗？',
                     '八千代是我呀。', '（歪头）\n> 引用', '（歪头）\n1. 电影\n2. 音乐',
                     '（歪头）https://example.test/'):
            with self.subTest(text=text):
                self.assertEqual(spoken_text(text), text)
        for question in ('要原文', '帮我写个剧本', '把这句翻译一下', '原样发给我', '请核实出处', '别改一个字，逐字复述'):
            self.assertEqual(spoken_text('八千代：（歪头）我也去。', question), '八千代：（歪头）我也去。')

    def test_api_cleans_once_and_never_fabricates_an_empty_reply(self):
        prefs = {'api_key': 'test', 'endpoint': 'https://example.test/chat', 'model': 'test'}
        history = [{'role': 'user', 'content': '你准备好了没？'}]
        for raw, expected in (('（歪了歪头）好啦。', '好啦。'), ('八千代：（轻轻一笑）', None)):
            body = io.BytesIO(json.dumps({'choices': [{'message': {'content': raw}}]}).encode())
            with patch('app.ai_assistant._open_chat', return_value=body) as api:
                if expected:
                    self.assertEqual(complete(history, prefs), expected)
                else:
                    with self.assertRaisesRegex(RuntimeError, '没有可显示的对白'):
                        complete(history, prefs)
                api.assert_called_once()

    def test_short_paragraphs_play_without_cutting_inside_quotes(self):
        answer = '还真画了？\n\n我有点想看是哪一幕。'
        self.assertEqual(reply_parts(answer), ['还真画了？\n\n', '我有点想看是哪一幕。'])
        for text in ('我记得你说过“晚安！\n明天见。”\n结果你还没睡呀。', '第一句呀。\r\n第二句呀。\r\n第三句呀。'):
            parts = reply_parts(text)
            self.assertEqual(''.join(parts), text)
            self.assertTrue(all(part.strip() for part in parts))
            self.assertLessEqual(len(parts), 3)
        self.assertIn('明天见', reply_parts('我记得你说过“晚安！\n明天见。”\n结果你还没睡呀。')[0])

    def test_plain_chat_breaks_only_between_whole_sentences(self):
        samples = [
            ['我倒想看他们排练。', '一开始谁跟得上谁呀？'],
            ['咦？真让他们上台了？！', '我还以为要等到下周呢。'],
            ['片名叫《今天要下雨吗？》。', '你看过吗？'],
            ['他问“你听过《后来呢？》吗？”我就知道了。', '这人肯定去过。'],
            ['我想看这个！', '还有下一集吗？', '不对，我先看完。嗯。'],
        ]
        for expected in samples:
            with self.subTest(expected=expected):
                answer = ''.join(expected)
                self.assertEqual(reply_parts(answer), expected)
                self.assertEqual(''.join(reply_parts(answer)), answer)
        self.assertEqual(pause_ms('嗯'), 1000)
        self.assertEqual(pause_ms('一' * 120), 5000)
        self.assertGreater(pause_ms('一' * 20), pause_ms('一' * 8))

    def test_copyable_or_explicit_answers_arrive_together(self):
        for answer in ('哦。好呀！', '第一步。\n接下来是第二步。', '看这个地址。https://example.test?q=42',
                       '示例。这里的参数是 `test?`，只在本地使用。', '今天看点什么？' * 30):
            self.assertEqual(reply_parts(answer), [answer])
        answer = '这句台词是彩叶说的。下一句话才是八千代说的。'
        for question in ('请给我原文', '详细讲讲', '查一下出处', '一次发完就好', '列出步骤'):
            self.assertEqual(reply_parts(answer, question), [answer])

    def test_only_the_final_request_controls_ordinary_speech_format(self):
        text = '先把这版留着吧。以后想重录还能再录。'
        staged = '八千代：（眨眼）' + text
        changed = '先详细查一下出处。算了，还是聊聊我的录音吧。'
        self.assertEqual(spoken_text(staged, changed), text)
        self.assertEqual(len(reply_parts(text, changed)), 2)
        for request in ('聊聊录音。算了，详细查一下出处。', '逐字复述“算了，还是聊聊录音”。'):
            self.assertEqual(spoken_text(staged, request), staged)
            self.assertEqual(reply_parts(text, request), [text])

    def test_chat_initiative_is_invited_and_not_automatic(self):
        def current(question):
            return messages_for([{'role': 'user', 'content': question}], {})[-1]['content']
        self.assertIn('由你开头', current('今天换你找个话题吧。'))
        self.assertNotIn('由你开头', current('不用找个话题，我就想安静一会儿。'))
        self.assertNotIn('由你开头', current('今天有点累。'))
        self.assertIn('自己选', current('你选哪部？'))
        opinion = current('我觉得这部片子很有意思。你觉得呢？')
        self.assertIn('自己的喜好', opinion)
        self.assertNotIn('自己选', opinion)
        self.assertIn('画面没有给你', current('我觉得应该删了片尾。你觉得呢？'))
        self.assertIn('实际工具能力', current('你觉得这首歌好听吗？查一下作词。'))
        self.assertNotIn('自己选', current('你想起了什么？'))


if __name__ == '__main__':
    unittest.main()
