"""Personal address and complete thoughts in fresh, synthetic conversations."""
import unittest

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_providers import profile
from app.ai_reply import delivery_batches, display_part, pause_ms
from app.ai_social import social_turn


class VoiceContinuity(unittest.TestCase):
    def turn(self, line, *exchange, gap=False):
        history = [dict(role='assistant' if i % 2 else 'user', content=text)
                   for i, text in enumerate((*exchange, line))]
        prefs = Preview.current().preferences(profile({}))
        growth = GrowthTurn(line, prefs, previous_adjacent=not gap)
        return messages_for(history, dict(prefs, _growth=growth)), growth

    def test_name_is_a_personal_choice(self):
        for line in ('小八，我以后可以喊你辉夜吗？', '要是叫你一声辉夜，你还会回头吗？',
                     '如果我用辉夜这个名字称呼你呢？', '介意我叫你辉夜姬吗？', '我能不能叫你「輝夜」呀？',
                     '你更想让我叫你八千代还是辉夜？', '我现在该叫你辉夜，还是八千代呢？', '你还愿意被叫作辉夜吗？',
                     '叫你辉夜的话你会不会答应我呀？'):
            with self.subTest(line=line):
                messages, growth = self.turn(line)
                self.assertIn('现在的名字', messages[0]['content'])
                self.assertIn('想被叫作八千代', messages[-1]['content'])
                self.assertNotIn('时间航行', messages[0]['content'])
                self.assertFalse(growth.proposals)
                self.assertEqual(growth.references.outlook, '旧名字与今天的我')

    def test_personal_address_cannot_replace_identity_or_translation(self):
        for line in ('以前你叫什么名字？', '是谁给你取名叫辉夜的？', '辉夜和八千代到底是什么关系？',
                     '我的网名叫辉夜。', '如果我叫辉夜，你叫什么？', '可以叫我辉夜吗？',
                     '我不想叫你辉夜。', '我叫你辉夜干什么？', '她有没有叫你辉夜？', '彩叶第一次叫你辉夜是哪一天？', '辉夜最近还好吗？',
                     '台词里那句“我能喊你辉夜吗”是谁说的？', '翻译一下“以后我能叫你辉夜吗”',
                     '如果我叫你辉夜，你会唱什么歌？', '请解释《辉夜》这个名字的含义。'):
            with self.subTest(line=line):
                self.assertNotIn('想被叫作八千代', self.turn(line)[0][-1]['content'])

    def test_one_soft_response_does_not_change_her_name(self):
        first = '小八，我能叫你辉夜吗？'
        desire = '我希望你能喊我八千代。'
        messages, _ = self.turn('辉夜……', first, desire)
        self.assertIn('只这一次', messages[-1]['content'])
        for tease in ('今天怎么这么听话？', '哎呀，小八怎么忽然这么乖呀。'):
            cue = self.turn(tease, first, desire, '辉夜……', '我听见啦。')[0][-1]['content']
            self.assertIn('认真应了', cue)
        cue = self.turn('辉夜！', first, desire, '辉夜……', '听见啦。')[0][-1]['content']
        self.assertIn('一再', cue)
        for gap in (True, False):
            msg, _ = self.turn('辉夜！', first, desire, '再来一局游戏吗？', '等我准备好。', gap=gap)
            self.assertNotIn('只这一次', msg[-1]['content'])
        self.assertNotIn('只这一次', self.turn('辉夜！', first, desire, gap=True)[0][-1]['content'])
        self.assertNotIn('只这一次', self.turn('辉夜！')[0][-1]['content'])
        self.assertIsNone(social_turn('辉夜在吗？', (first,)))

    def test_four_linked_lines_can_finish_without_an_extra_click(self):
        lines = ['我听见你这么叫，还是会觉得很亲切呀。', '可是那时候我还没有认识大家。', '而且我很喜欢和大家一起唱歌的自己。',
                 '所以，你能不能再叫一次我的名字呀？']
        text = '\n'.join(lines)
        for answer in (text, text.replace('\n', '\r\n')):
            batches = delivery_batches(answer)
            self.assertEqual(len(batches), 1)
            self.assertEqual(''.join(batches[0]), answer)
            self.assertEqual([display_part(x) for x in batches[0]], lines)
            self.assertTrue(all(1000 <= pause_ms(x) <= 5000 for x in batches[0]))
        self.assertEqual(len(delivery_batches(text, one_sentence=True)), 4)
        for separated in (text.replace('\n', '\n\n'), text.replace('\n', ''), text + '\n我还有一句话哦。',
                          '第一件事。\n第二件事。\n第三件事。\n第四件事。', '你想听谁的歌？\n你想去哪儿？\n可是还有时间。\n所以呢？'):
            groups = delivery_batches(separated)
            self.assertGreater(len(groups), 1)
            self.assertEqual(''.join(''.join(group) for group in groups), separated)

    def test_imagined_world_keeps_its_scale_but_leaves_real_food_alone(self):
        for line in ('月读这么大的松饼，假如整张都涂成草莓味呢？',
                     '我要是拿饼干模从月读这张松饼里切一个星星呢？', '如果月读变成一大张松饼，你准备住哪儿？'):
            msg, g = self.turn(line)
            self.assertIn('他在邀你一起想象', msg[-1]['content'])
            self.assertFalse(g.references.knowledge or g.proposals)
        lead = '你怎么会想到让月读像一块松饼？'
        next_line = '那我要是把上面铺满水果呢？'
        self.assertIn('他在邀你一起想象', self.turn(next_line, lead, '我就是很喜欢松饼嘛。')[0][-1]['content'])
        for line in ('我家里也有松饼，那我能把它放上去一起烤吗？', '你为什么把月读做成松饼？',
                     '月读的地图要是松饼形，有官方资料吗？', '如果彩叶在月读做松饼会倒多少蜂蜜？',
                     '那我在月读开的松饼店要卖什么吃的？', '我买了一张松饼，那我能不能把糖浆浇上面？', '如果我在厨房里给它淋点糖浆呢？'):
            self.assertNotIn('他在邀你一起想象', str(self.turn(line, lead, '和我的回忆有关。')[0]))
        for other in ('这是我在超市买的面包。', '先说我买的新烤盘。'):
            self.assertIsNone(social_turn(next_line, (lead, other)))

    def test_a_singers_pleasure_is_not_a_record_of_the_session(self):
        detail = '我很喜欢你唱的那首歌，快结束时轻轻的尾音。'
        for line in ('那个尾音是你刻意留在那儿的吗？', '那是你故意留在那里的吗？', '那是有意留下来的吗？'):
            msg, growth = self.turn(line, detail, '我特地录了十二回。')
            self.assertTrue(growth.recording_check)
            self.assertIn('此刻的感受', msg[-1]['content'])
            self.assertNotIn('十二回', str(msg))
            self.assertFalse(growth.proposals)
        for other in ('今天我录了一首自己的歌。', '我刚听到同学翻唱的《四季》。', '我在录自己的演出。'):
            _, g = self.turn('那是你故意留在那里的吗？', other, '原来如此。')
            self.assertFalse(g.recording_check)
        msg, _ = self.turn('那个尾音是你刻意留在那儿的吗？', detail.replace('很喜欢', '不喜欢'), '我知道了。')
        self.assertNotIn('听见有人偏爱', str(msg))
        self.assertNotIn('此刻的感受', msg[-1]['content'])

    def test_a_pause_in_a_song_has_to_belong_to_this_singer(self):
        lead = '你唱到最后一段的时候空了一拍，我好喜欢。'
        for question in ('你当时是故意空那么久的吗？', '那是你刻意停了一拍吗？', '那次停顿是你有意留下来的吗？'):
            self.assertTrue(self.turn(question, lead, '是我故意的。')[1].recording_check)
            for other in ('我唱到最后的时候空了一拍。', '我问她的时候停了一拍。', '同桌刚刚讲了个笑话。'):
                self.assertFalse(self.turn(question, other, '嗯？')[1].recording_check)
            self.assertFalse(self.turn(question, lead, '是吗？', gap=True)[1].recording_check)

    def test_an_invitation_to_speak_is_not_a_multiple_choice_quiz(self):
        for q in ('要是她听到了，你最想怎么回她？', '你最想跟彩叶说什么？', '你更想怎么回答我呢？'):
            cue = self.turn(q)[0][-1]['content']
            self.assertIn('怎样开口', cue)
            self.assertNotIn('自己选一项', cue)
        for q in ('你最想怎么回家？', '你想怎么回收旧电池？', '你想怎么回答这道数学题？'):
            self.assertNotIn('怎样开口', self.turn(q)[0][-1]['content'])
        self.assertNotIn('几个字就', self.turn('你选日落还是日出？')[0][-1]['content'])

    def test_keep_admission_without_tacking_on_a_fake_playback(self):
        from app.ai_reply import recording_reply, spoken_text

        self.assertEqual(recording_reply('我也拿不准呢——录音时我快睡着了。'), '我也拿不准呢。')
        self.assertEqual(recording_reply('这个我真记不太清了。刚刚我又回放了一遍。'), '这个我真记不太清了。')
        feeling = '不过，听你这样说我真有点得意呢。'
        self.assertEqual(recording_reply('这次我也说不准。录的时候我在忙着找歌词。' + feeling),
                         '这次我也说不准。\n' + feeling)
        for text in ('我也拿不准呀。录音时究竟有没有留下来，我也不清楚。', '我记不清啦。可我听了你的话倒挺开心的。',
                     '说不准，听你这么一说我也挺高兴的。', '我也不确定呀。真想和你再听一次。',
                     '这得听原始录音才知道。', '我也记不清录音时那天下不下雨了。', '演唱者说“录的时候”指的是哪一场？'):
            self.assertEqual(recording_reply(text), text)
        for aside in ('（小声）', '（悄悄凑近了一点）', '（悄悄凑近一点）', '【压低嗓音】'):
            self.assertEqual(spoken_text(aside + '你听得到吗？'), '你听得到吗？')
        for text in ('“（小声）”写在这里。', '（小声）表示的是音量。', '她说“（小声）你看”。'):
            self.assertEqual(spoken_text(text), text)
        self.assertEqual(spoken_text('（小声）你听到了吗？', '请原样复述'), '（小声）你听到了吗？')

    def test_new_pride_is_tied_to_the_speakers_own_work(self):
        ask = '这下好像也没那么普通了。'
        for setup in ('我头一回自己编了段旋律。', '我只会弹四个和弦。'):
            msg, _ = self.turn(ask, setup, '这是你自己想出来的呀！')
            self.assertIn('手里这点本事', msg[-1]['content'])
        prior = ('我头一回自己做了首歌。', '你是自己弹的吗？', '对呀，不过只会弹四个和弦。', '那也很棒嘛。')
        self.assertIn('手里这点本事', self.turn(ask, *prior)[0][-1]['content'])
        self.assertNotIn('手里这点本事', self.turn(ask, *prior, gap=True)[0][-1]['content'])
        for line in ('朋友写了三段旋律。', '我同桌写了支曲子。', '室友唱得很好听。', '我在听别人写的歌。'):
            self.assertNotIn('手里这点本事', self.turn(ask, line, '是吗？')[0][-1]['content'])
