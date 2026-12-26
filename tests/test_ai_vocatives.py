"""A name before a comma can be a vocative, part of a quote, or one of the choices."""
from contextlib import redirect_stdout
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from app.ai_actions import parse_action
from app.ai_assistant import messages_for
from app.ai_learning import proposals_for
from app.ai_search import search_query
from app.ai_edition import Preview
from app.ai_turn import addressed_question
from tools import yachiyo_prompt_lab as lab


class CallingHer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for cm in (patch.dict(os.environ, LOCALAPPDATA=tmp.name, APPDATA=tmp.name),
                   patch('socket.socket.connect', side_effect=AssertionError('no network')),
                   patch('app.ai_assistant._open_chat', side_effect=AssertionError('no model'))):
            cm.start()
            self.addCleanup(cm.stop)

    def test_only_a_direct_address_is_optional_for_lookup(self):
        for name in ('小八', '八千代', '月见八千代'):
            for comma in ('，', ', ', ' ， '):
                self.assertEqual(addressed_question(name + comma + '今天真的好累。'), '今天真的好累。')
        for text in ('小八', '小八！', '小八，', '“小八，我回来啦”', '小八：今天真的好累。', '小八这两个字',
                     '我刚才说，小八，我回来啦。', '她给我起名叫小八，明天你也这样叫行吗？', '我喜欢《小八，你好》。',
                     '月见八千代，这个名字是谁取的？', '小八，八千代，悄悄告诉我选哪一个。',
                     '小八，小九，这俩哪个好听？', '小八，和辉夜比起来你想用哪个名字？', '小八，读起来好可爱。',
                     '八千代，辉夜，这两个名字你喜欢哪个？', '小八，两个字还挺可爱的。', '辉夜，我回来啦。'):
            self.assertEqual(addressed_question(text), text)

    def test_two_people_and_the_two_characters_of_a_name(self):
        for name in ('小八', '八千代', '月见八千代'):
            for separator in ('，', ' ', ', '):
                call = name + separator
                self.assertEqual(addressed_question(call + '这两个人谁更急？'), '这两个人谁更急？')
                for comparison in ('这两个字很好记。', '这两个名字指谁？', '彩叶，这两个人谁比较急？'):
                    self.assertEqual(addressed_question(call + comparison), call + comparison)

    def packet(self, q, prior=(), *, preview=False):
        prefs = dict(provider='custom', model='', endpoint='', api_key='', author_notes=False,
                     learning_mode='off', _no_private_sources=True)
        if preview:
            prefs = Preview.current().preferences(prefs)
        h = [item for before, after in prior for item in
             (dict(role='user', content=before), dict(role='assistant', content=after))]
        h.append(dict(role='user', content=q))
        original = json.dumps(h, ensure_ascii=False)
        result = messages_for(h, prefs)
        self.assertEqual(json.dumps(h, ensure_ascii=False), original)
        self.assertIn(json.dumps(q, ensure_ascii=False), result[-1]['content'].split('\n')[0])
        self.all_text = '\n'.join(r['content'] for r in result)
        return result[-1]['content'].split('\n', 1)[1]

    def test_the_name_can_touch_a_direct_question_but_is_never_a_command_separator(self):
        for name in ('小八', '八千代', '月见八千代'):
            for text in ('你在吗？', '你更想看哪一部？', '你想听我唱歌吗？', '你能陪我一会儿吗？',
                         '我今天好累。', '我回来了接着说吧。', '今晚想听你唱歌。', '这把你赢了还玩吗？'):
                q = name + text
                with self.subTest(q=q):
                    self.assertEqual(addressed_question(q), text)
                    self.packet(q)
            for text in ('的名字', '和辉夜你更喜欢谁？', '是那个人给我起的名字。', '我说的是这个名字。',
                         '这两个字', '你更喜欢哪个名字？', '我的名字不是这个。'):
                self.assertEqual(addressed_question(name + text), name + text)
            for text in ('播放视频', '创建房间', '联网查一下火星'):
                q = name + text
                self.assertEqual(addressed_question(q), q)
        for text in ('小八你能播放电影吗', '月见八千代你帮我联网查一下水星', '小八我想创建房间'):
            self.assertIsNone(parse_action(text))
            self.assertIsNone(search_query(text))

    def test_one_call_stays_temporary_and_does_not_bypass_her_boundary(self):
        for intro in ('只要一次', '就这一次', '就这次', '只要一回', '这次就'):
            for sep in ('，', ' ', '　', ''):
                for name in ('小芋头', '老公', '夫君'):
                    q = intro + sep + '叫我' + name + '吧。'
                    with self.subTest(q=q):
                        cue = self.packet(q)
                        if name == '小芋头':
                            self.assertIn('这一次', cue)
                        else:
                            self.assertIn('婉拒', cue)
                        self.assertFalse(proposals_for(q))
        for text in ('只要一次叫我去开会。', '我朋友说「只要一次叫我小苗」。', '这次别叫我小芽。',
                     '每次叫我老公的时候她都会笑。', '我说的是“就这一次喊我一声小芽”。'):
            self.assertNotIn('照他这句里说清的名字', self.packet(text))
        self.assertEqual([r.key for r in proposals_for('以后就叫我小芋头吧。')], ['name'])

    def test_an_unpunctuated_correction_keeps_both_the_title_and_the_speaker(self):
        for ch in ('', ' ', '，'):
            for q, cue in (('我只是个普通听众' + ch + '我不是彩叶。', '以听众的身份'),
                           ('我没拿《Remember》当闹钟' + ch + '我想问彩叶什么时候写的？', '一起写歌的那段时间')):
                with self.subTest(q=q):
                    self.assertIn(cue, self.packet(q))
        for q in ('我没说“我想问你”这句话。', '不是说《哥哥我想问你》这本书。',
                  '我没说你问了什么。', '不是问你我想问谁的意思吗？原样复述'):
            self.assertEqual(addressed_question(q), q)

    def test_missing_comma_cannot_turn_their_wish_into_mine(self):
        left = '大家都希望我留下来'
        right = '我想去别的社团看看'
        for sep in ('', ' ', '，'):
            for link in ('可是', '不过', '但是'):
                for a, b in ((left, right), (right, left)):
                    q = a + sep + link + b
                    with self.subTest(q=q):
                        self.assertIn('他自己的愿望', self.packet(q))
        for q in ('大家都希望我留下来可我也想留下来。', '他想留下来但是我想离开。',
                  '他们希望我走，我想留下来，但我已经决定走了。', '电影里他们都希望我留下来但是我想走。'):
            self.assertNotIn('他自己的愿望', self.packet(q))

    def test_a_reason_for_stopping_today_is_not_a_plan_for_tomorrow(self):
        prior = [('周五晚上一起看《小行星》吗？', '我也想看。')]
        for sep in ('', ' ', '，'):
            for link in ('不然', '否则', '免得'):
                q = '今晚先看一集哦' + sep + link + '明天起不来。'
                with self.subTest(q=q):
                    self.assertNotIn('追到精彩的地方', self.packet(q, prior))
                    self.assertIn('追到精彩的地方', self.packet('只看一集哦' + sep + link + '明天起不来。', prior))

    def test_change_only_the_followup_after_a_web_result(self):
        rows, _ = lab.read_suite()
        for key in ('X01', 'X02', 'X23', 'X24'):
            original = rows[key]
            variants = dict(lab.address_variants(original, '小八，'))
            self.assertEqual(list(variants), ['本轮'])
            self.assertEqual(variants['本轮']['prior'], original['prior'])
            self.assertFalse(list(lab.alternate_addresses(original, 1)))

    def test_alternating_names_keep_quotes_answers_and_comparisons(self):
        row = dict(ask='八千代，那你呢？', prior=[['小八，八千代，你更喜欢哪个名字？', '我都喜欢。'],
                   ['小八，这几天有没有惦记我？', '你先说呀。']], check={})
        before = json.dumps(row)
        variants = list(lab.alternate_addresses(row, 0))
        self.assertEqual(len(variants), 2)
        for _, item in variants:
            self.assertEqual(item['prior'][0], row['prior'][0])
            self.assertEqual(item['prior'][1][1], row['prior'][1][1])
            self.assertEqual(addressed_question(item['prior'][1][0]), '这几天有没有惦记我？')
            self.assertEqual(item['ask'], '小八，那你呢？')
        self.assertEqual(json.dumps(row), before)
        for changes in (dict(check={'route': 'blocked'}), dict(prior=[['提问', '查询', 'search']]),
                        dict(check={'memory': []}), dict(prior=[])):
            self.assertFalse(list(lab.alternate_addresses(dict(row, **changes), 0)))

    def test_saying_her_name_does_not_erase_the_rest_of_the_request(self):
        for name in ('小八，', '八千代，', '月见八千代，'):
            for preview in (True, False):
                for plain, expected in (('今天真的好累', '只说累'), ('我今天失业了。', '先认真听'),
                                        ('好无聊', '他觉得无聊'), ('什么是归一化？', '按他要的深度解释'),
                                        ('帮我翻译“我又不是彩叶”。', '翻译引号里的话')):
                    self.assertIn(expected, self.packet(name + plain, preview=preview))

    def test_input_method_only_changes_the_hint(self):
        for name in ('小八', '八千代', '月见八千代'):
            for gap in (' ', '\t', '\u3000', ', ', '，'):
                with self.subTest(name=name, gap=gap):
                    ask = ' ' + name + gap + '今天真的好累.  '
                    self.assertEqual(addressed_question(ask), '今天真的好累。')
                    self.assertIn('只说累', self.packet(ask))
        self.assertIn('打招呼', self.packet('  Hello. '))
        self.assertIn('他准备走了', self.packet('晚安.'))

    def test_text_with_its_own_punctuation_is_not_a_normalization_target(self):
        for text in ('版本是 1.2.3.', 'http://example.test/片子.', '12.30', '我有点累...', '“今天好累.”',
                     '《好累.》', '写代码.', '请原样复述 你好.', '看这个文件 C:\\课件\\你好.',
                     '我刚听到小八 今天真的好累。', '小八 的名字', '小八 和辉夜相比你喜欢哪个名字',
                     '八千代 这个名字很好听', '小八 八千代 哪个名字好听', '小八\n今天好累.'):
            with self.subTest(text=text):
                self.assertEqual(addressed_question(text), text)

    def test_ascii_stop_still_closes_the_old_topic_and_preserves_the_users_line(self):
        from app.ai_turn import current_topic, ends_talk
        for text in ('我不想聊天了.', '小八,不用继续了.', '今天就讲到这儿吧.'):
            old = [('我还想听一件关于彩叶的趣事。', '排练前有人先把护目镜戴反啦。')]
            self.packet(text, old)
            self.assertNotIn('护目镜', self.all_text)
        for name in ('小八', '月见八千代', '八千代'):
            for gap in (' ', '\t', '\u3000', ', ', '，'):
                ask = name + gap + '不用继续了.'
                self.assertTrue(ends_talk(ask))
                self.packet(ask, [('小八，你最近在忙什么？', '我正找护目镜呢。')])
                self.assertNotIn('护目镜', self.all_text)
        for text in ('“我不想聊天了.”', '他对我说“今天就讲到这儿吧.”', '照抄 我不想聊天了.'):
            history = [dict(role='user', content='别丢了这句话'), dict(role='assistant', content='好呀。'),
                       dict(role='user', content=text)]
            self.assertFalse(ends_talk(text))
            self.assertEqual(current_topic(history), history)

    def test_casual_typing_does_not_collapse_name_choices_or_quoted_speech(self):
        def samples(text):
            return dict(lab.typing_variants(dict(ask=text, check={})))
        for q in ('小八，八千代，你更喜欢哪个名字？', '“小八，你要去哪里？”', '《星星，晚安》',
                  '逐字复述，今天下雨。', '他说「等一下，别走」', '听说过《你好，世界》吗？'):
            self.assertNotIn('连写', samples(q))
            self.assertNotIn('逗号换空格', samples(q))
        q = '我在听《星星，晚安》，你喜欢吗？'
        self.assertEqual(samples(q)['连写']['ask'], '我在听《星星，晚安》你喜欢吗？')
        self.assertEqual(samples(q)['逗号换空格']['ask'], '我在听《星星，晚安》 你喜欢吗？')
        self.assertEqual(samples('只要一次，叫我小青吧。')['连写']['ask'], '只要一次叫我小青吧。')

    def test_typing_variants_keep_checks_and_history_out_of_the_report(self):
        row = dict(ask='小八，辉夜，哪个名字？', prior=[['之前的问题', '回答']],
                   check={'contains': ['小八，辉夜', '没有发过，属于提醒'], 'avoid': ['临时汇总']})
        original = json.dumps(row)
        samples = dict(lab.typing_variants(row))
        typed = samples['英文标点']
        self.assertEqual(typed['ask'], '小八,辉夜,哪个名字?')
        self.assertEqual(typed['check']['contains'], ['小八,辉夜', '没有发过，属于提醒'])
        self.assertEqual(typed['check']['avoid'], row['check']['avoid'])
        self.assertEqual(typed['prior'], row['prior'])
        self.assertEqual(json.dumps(row), original)
        for check in ({'route': 'blocked'}, {'route': 'search'}, {'memory': [0]}):
            self.assertFalse(list(lab.typing_variants(dict(row, check=check))))
        self.assertIn('翻译引号里的话', self.packet('帮我翻译“我又不是彩叶”.'))
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(lab.main(['--lesson', 'L38', '--typing']), 0)
        self.assertIn('输入方式变体', output.getvalue())
        self.assertNotIn('你更喜欢哪个名字', output.getvalue())

    def test_a_rejected_answer_is_not_a_future_example(self):
        cases, _ = lab.read_suite()
        for name in ('小八，', '八千代，', '月见八千代，'):
            for key in ('X31', 'X32', 'X33'):
                row = cases[key]
                q = name + row['ask']
                cue = self.packet(q, row['prior'])
                self.assertIn(row['check']['cue'], cue)
                self.assertNotIn(row['prior'][-1][1], self.all_text)
                self.packet('怎么突然想看动画片了呀？', [*row['prior'], [q, '小八最想看动画片。']])
                self.assertNotIn(row['prior'][-1][1], self.all_text)
                self.assertIn(q, self.all_text)

    def test_vocative_probes_have_no_side_effects_or_generated_answers(self):
        row = dict(ask='今天好累', prior=[['晚饭想吃什么？', '松饼呀。']], check={})
        before = json.dumps(row)
        samples = dict(lab.address_variants(row, '小八，'))
        self.assertEqual(samples['本轮']['ask'], '小八，今天好累')
        self.assertEqual(samples['上轮']['prior'][0][0], '小八，晚饭想吃什么？')
        self.assertEqual(samples['上轮']['ask'], row['ask'])
        self.assertEqual(samples['本轮']['prior'], row['prior'])
        self.assertEqual(json.dumps(row), before)
        for changes in (dict(rounds=50), dict(check={'route': 'search'}), dict(check={'memory': []})):
            self.assertFalse(list(lab.address_variants(dict(row, **changes), '小八，')))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(lab.main(['--lesson', 'L34', '--vocatives']), 0)
        self.assertIn('称呼变体', out.getvalue())
        self.assertNotIn('上台独奏', out.getvalue())
