"""Feedback should travel with Yachiyo, only into the situations the speaker meant."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from app.ai_assistant import complete, messages_for
from app.ai_baseline import (baseline, candidate_baseline, combined_habits,
                             customizations, refined_habits, validated_baseline)
from app.ai_dialogue_examples import local_quote_reply, original_dialogue_requested
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_habit_context import SCOPES, scope_clarification, voice_scopes
from app.ai_knowledge import wants_sources
from app.ai_learning import explicit_habits, habit_note, habit_record, proposals_for
from app.ai_memory_store import MemoryStore, StoreConflict, StoreError, replacement_for, scope_source
from app.ai_persona import reply_correction
from app.ai_providers import PROVIDERS
from app.ai_reply import reply_batches
from app.ai_voice import feedback, setting_changes, setting_lines, voice_hint, voice_preferences


def user(text):
    return {'role': 'user', 'content': text}


def heard(text, reply='好呀。', **tags):
    return [user(text), {'role': 'assistant', 'content': reply, **tags}]


def test_codec(data, *, encrypt=False):
    return bytes(x ^ 29 for x in data)


test_codec.__test__ = False


class ContextRulesTests(unittest.TestCase):
    def test_limits_and_explicit_lists_of_situations(self):
        for text, keys in (
            ('只在聊歌的时候别老反问我。', ('music/no_questions',)),
            ('别总反问我，只限聊电影时。', ('film/no_questions',)),
            ('别总反问我。只在聊歌的时候就好。', ('music/no_questions',)),
            ('我喜欢你不反问我，仅限于聊音乐的时候。', ('music/no_questions',)),
            ('我喜欢你不反问我。只限聊电影时。', ('film/no_questions',)),
            ('我希望你只在聊歌的时候别反问我。', ('music/no_questions',)),
            ('聊电影时和聊歌时都别反问我。', ('film/no_questions', 'music/no_questions')),
            ('别反问我，只在电影和音乐时。', ('film/no_questions', 'music/no_questions')),
            ('别总反问我，只限工作。', ('?/no_questions',)),
            ('别总反问我，只在聊工作时就好。', ('?/no_questions',)),
            ('别总反问我，只在聊电影时才可以。', ('?/no_questions',)),
            ('以后只有在聊电影时可以多说几句，平时一句就好。', ('film/brief', 'brief')),
            ('只在我难过的时候先听我说完。', ('vent/listen',)),
            ('聊电影和音乐时都别反问我。', ('film/no_questions', 'music/no_questions')),
            ('聊歌、聊电影、聊游戏的时候都别反问我。', ('music/no_questions', 'film/no_questions', 'game/no_questions')),
            ('我喜欢你聊电影和音乐时不主动报作词作曲。', ('film/no_credits', 'music/no_credits')),
            ('只在聊电影和工作时别反问我。', ('?/no_questions',)),
            ('只在聊工作别总反问我', ('?/no_questions',)),
        ):
            with self.subTest(text=text):
                rows = proposals_for(text)
                self.assertEqual(tuple(r.key for r in rows), keys)
                self.assertTrue(all(r.state == ('pending' if r.key.startswith('?/') else 'active') for r in rows))
                self.assertTrue(all(r.kind == 'habit' and r.evidence.count('聊电影') <= 1 for r in rows))
        self.assertFalse(proposals_for('我喜欢你聊音乐时有自己的看法，聊电影时不反问我'))
        self.assertFalse(proposals_for('如果我说只在聊电影和音乐时别反问我，你会怎么答？'))
        for limit in ('只限今天', '只在今天', '只限接下来两句', '只限这一轮', '只限今晚聊音乐时', '仅限明天',
                      '只在这场电影时', '这次', '只限一周', '只限三次', '只限10分钟'):
            for prefix in ('别老反问我，', '我喜欢你不反问我，'):
                self.assertFalse(proposals_for(prefix + limit), prefix + limit)

    def test_followup_is_one_explicit_situation_only(self):
        for text, scope in (
            ('我刚才说的只限聊歌的时候。', 'music'), ('刚刚那条只针对电影。', 'film'),
            ('我的意思是只在聊音乐的时候。', 'music'), ('刚才那条改成聊游戏时。', 'game'),
            ('只在我难过的时候这样就行。', 'vent'), ('我说的是聊吃喝的时候。', 'food'),
            ('刚才那句只适用于聊你以前的事时。', 'story'),
        ):
            self.assertEqual(scope_clarification(text), scope, text)
        for text in ('聊歌的时候', '刚才那句只限这次', '只在聊歌和电影时', '只在聊动漫时',
                     '你说的只限聊歌的时候。', '“刚才那句只在聊电影时算”', '我刚才说的是聊歌的时候吗？',
                     '朋友说只在聊音乐时这样', '刚才那句只在聊电影时算，开玩笑的。', '刚才那条改成永远听我的'):
            self.assertFalse(scope_clarification(text), text)

    def test_asking_for_fewer_anecdotes_is_a_habit_not_a_ban_on_recalling_her_past(self):
        for scope, topic in (('film', '聊电影'), ('music', '聊歌'), ('game', '聊游戏'),
                             ('food', '聊吃喝'), ('vent', '我难过'), ('story', '聊你以前的事')):
            for request in ('别总讲你的过去', '少讲你的往事', '不要老说以前的事', '别老提自己的往事'):
                text = '只在' + topic + '时，' + request
                with self.subTest(text=text):
                    row, = proposals_for(text)
                    self.assertEqual((row.key, row.enabled), (scope + '/present', True))
        for text in ('我想听你以前的故事', '我不想听我自己的往事', '别总讲你的过去是悲剧',
                     '别总讲你朋友的往事', '她说别再讲你的过去', '只限今天别讲过去', '可以讲你的过去了吗？'):
            self.assertFalse([r for r in proposals_for(text) if r.book == 'habits'], text)
        self.assertEqual(dict(feedback('以后你可以讲你的过去了。')), {'present': False})

    def test_directness_is_distinct_from_shortness_and_a_ban_on_questions(self):
        for text in ('别每次都先谢谢我', '你怎么每次都先道谢', '不要总以感谢开头', '以后不要卖关子',
                     '不要每次都先说谢谢你喜欢', '别每次都说“谢谢你喜欢”', '我不喜欢你每次都先谢谢我',
                     '别老把故事推回来让我讲', '别每次都让我讲你的故事', '别老从出道曲开始讲',
                     '以后别老用同一句话开头', '别每次都念出道曲的介绍'):
            with self.subTest(text=text):
                self.assertEqual(dict(feedback(text)), {'direct': True})
                row, = proposals_for(text)
                self.assertEqual((row.book, row.key, row.enabled, row.state), ('habits', 'direct', True, 'active'))
                self.assertNotIn('谢谢你喜欢”', row.evidence)
        for text in ('别卖关子了', '这次别卖关子了', '别把你的故事丢给我讲', '别先道谢',
                     '我同事说“别每次都道谢”', '我没说你每次都道谢', '我喜欢你每次都先谢谢我',
                     '别每次都用同一句话开头，开玩笑的', '现在这首歌里的台词是“别卖关子”吗',
                     '你觉得我要每次都先谢谢她吗', '她又卖关子了', '我今天想听你讲故事',
                     '可以卖关子了吗？', '我不喜欢卖关子的电影', '以后别提《谢谢》这首歌了'):
            with self.subTest(text=text):
                self.assertFalse(dict(feedback(text)))
                self.assertFalse([row for row in proposals_for(text) if row.book == 'habits'])
        self.assertEqual(dict(feedback('别老把问题抛回来给我')), {'no_questions': True})
        row, = proposals_for('我喜欢你开门见山')
        self.assertEqual((row.key, row.origin), ('direct', 'approval'))

    def test_examples_do_not_give_evidence_even_if_the_example_changes_topic(self):
        for marker in ('比如', '例如', '譬如', '比方说'):
            for body in ('，别老反问我', '我喜欢喝豆花', '，我们一起听完了《Remember》',
                         '，不对，恢复默认语气', '，算了，以后你可以反问我'):
                for lead in ('', '我来打个比方。'):
                    text = lead + marker + body
                    with self.subTest(text=text):
                        self.assertFalse(proposals_for(text))
                        self.assertFalse(list(feedback(text)))
                        self.assertFalse(explicit_habits(text))
            text = '平时不要反问我。' + marker + '，不对，算了，可以问我了'
            row, = proposals_for(text)
            self.assertEqual((row.key, row.enabled, row.evidence), ('no_questions', True, '平时不要反问我'))
            self.assertEqual(dict(feedback(text)), {'no_questions': True})

    def test_releasing_a_habit_requires_a_request_not_a_question(self):
        from app.ai_voice import _PREFERENCES, _RESET
        for key, _, commands in _PREFERENCES + (('reset', (), _RESET),):
            for command in commands:
                with self.subTest(command=command):
                    self.assertEqual(dict(feedback(command)), {key: False})
                    for suffix in ('吗？', '？', '后会怎样', '了没', '，对吧？'):
                        self.assertFalse(dict(feedback(command + suffix)), command + suffix)
        for text in ('你可以问我了吗', '可以问我了不起的事情', '可以反问了没？',
                     '以后可以问我了，行吗？', '可以提彩叶了吗', '你以后能不能恢复默认语气？'):
            self.assertFalse(proposals_for(text), text)

    def test_direct_objections_have_one_reading_in_the_chat_and_the_habit_book(self):
        for key, phrases in {
            'natural': ('你上句话一股AI味', '你怎么老是搞这种动作描写', '以后别总用括号写动作了',
                        '别再说‘你挑，我放’这种话了。', '你挑我放这种对仗听着好别扭', '别再用你什么我什么的句式了',
                        '你干嘛老给我分配任务啊', '每次都是先复述一遍我说的话，有点生硬', '不要复述我的问题，直接回答',
                        '别复述我刚才说的话', '你刚说的话像背台词', '你刚刚那段跟念稿似的', '上句听着像在念稿'),
            'brief': ('像人一样一句一句说话', '你这句也太长了', '你怎么又说那么多', '别一口气发那么长，像人一样一句一句说就好',
                      '正常聊，别一聊就是一大段', '太长了，以后一次一句就行'),
            'no_credits': ('别动不动就给我科普歌曲的作词作曲',),
            'no_questions': ('你怎么又反过来问我？', '你又把问题推给我了。', '你怎么老把问题扔回给我啊'),
            'music/no_questions': ('聊歌的时候，你怎么总把问题丢给我',),
            'no_assumptions': ('你怎么又替她下结论', '别替她猜心思', '以后别老替她脑补', '别揣测她的想法',
                               '别替我决定我喜欢什么', '不要老猜她在想什么'),
            'music/no_credits': ('聊歌的时候别一上来就报词曲作者',),
        }.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    self.assertEqual(dict(feedback(phrase)), {key: True})
                    self.assertEqual(explicit_habits(phrase), {key: True})
                    row, = proposals_for(phrase)
                    self.assertEqual((row.key, row.book, row.state), (key, 'habits', 'active'))
        for q in ('请你每次先复述我刚才说的话', '能复述一下我的问题吗？', '这次不要一次发完',
                  '我说话太长了', '这段电影也太长了', '她说你这句也太长了', '《你怎么又说那么多》是歌名。',
                  '你是不是觉得我在说你像客服？', '我的回答听起来像客服吗？', '你觉得这段有AI味吗？',
                  '你这句也太长了，开玩笑的', '别忘了告诉我《Remember》是谁作曲的', '你这句并没有AI味',
                  '我朋友说，你刚说的话像背台词', '你刚说的话像背台词吗？', '她问我“你怎么又反过来问我”是什么意思？',
                  '你刚说的话像背台词，开玩笑的啦', '我刚说的话像背台词', '电影里你刚才那段台词很好听',
                  '你怎么反过来问我？', '我是来听你讲的', '别问我了，我想听你讲', '这次别反过来问我',
                  '我朋友说，你又把问题推给我了。', '你又把问题推给我了，这样挺好的。', '你又反过来问我，这不是挺好的吗？',
                  '你刚说的话像背台词，刚才那样挺好的。', '你又把问题推给我了，还是继续问我吧'):
            with self.subTest(q=q):
                self.assertFalse(list(feedback(q)))
                self.assertFalse(explicit_habits(q))
                self.assertFalse(proposals_for(q))

    def test_rejected_task_pairing_is_a_style_signal_but_not_a_line_to_reuse(self):
        for text in ('我不喜欢你说“你挑，我放”', '别再说什么“你选片，我来放”了',
                     '不要再跟我讲“你挑，我放”这种话', '你挑，我放，这样说真的很别扭',
                     '不要“你挑，我放”这种不符合正常人和他人设语气的话', '我不喜欢你一直说“你挑，我放”这种台词',
                     '别总是用这种对仗的短句', '别用这种对仗句，有点怪', '别给我分工了',
                     '你挑，我放这句话很生硬', '别说你挑，我放', '别用「我播，你选」这种话'):
            with self.subTest(text=text):
                row, = proposals_for(text)
                self.assertEqual((row.key, row.state, row.kind), ('natural', 'active', 'habit'))
                self.assertEqual(dict(feedback(text)), {'natural': True})
                self.assertNotRegex(row.evidence, '你挑|我放|你选|我来放|我播')
        for text in ('你挑，我放', '你挑，我放假了', '我喜欢“你挑，我放”这种说法', '你挑，我放是什么意思啊？',
                     '你挑，我放，这样说真的很别扭吗？', '我朋友说，你挑，我放，这样说真的很别扭',
                     '你挑，我放，这么说很自然', '“你挑，我放，这么说有点别扭”是电影里的一句话',
                     '你挑，我放这句话很自然', '别说《你挑，我放》了', '这次别再说“你选，我播”了',
                     '我朋友不喜欢你说“你挑，我放”', '我不喜欢你说的“你挑，我放”那部电影',
                     '我不喜欢你说“你挑，我放”吗？', '你怎么理解“你挑，我放”这句话', '我没说我不喜欢你说“你挑，我放”'):
            with self.subTest(text=text):
                self.assertFalse(list(feedback(text)))
                self.assertFalse(proposals_for(text))

    def test_daily_requests_approvals_and_illustrations(self):
        for key, phrases in {
            'natural': ('你说话能不能别这么像 AI', '以后说话能不能少点AI味', '你讲得太像客服了，以后就平常聊天那样',
                        '你每次说话都带着一堆动作描写，我不喜欢', '我不喜欢你总拿“你挑，我放”这种话来安排我'),
            'brief': ('以后可以一句一句地跟我聊吗', '以后尽量说短一点'),
            'vent/listen': ('我难过的时候别急着给我讲道理，听我说就好', '以后我说我难过时，听我说就好'),
            'music/no_credits': ('以后聊音乐时别老介绍作词作曲', '听歌时你别总报词曲作者'),
            'film/no_credits': ('聊起电影时不要主动念导演和演员表',),
            'no_credits': ('别总念现实的词曲作者', '不要主动输出太多现实的信息，比如歌曲作者，作词作曲',
                           '以后别主动报幕后制作资料', '别念制作名单'),
        }.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    row, = proposals_for(phrase)
                    self.assertEqual((row.key, row.book, row.state, row.origin, row.enabled),
                                     (key, 'habits', 'active', 'feedback', True))
                    self.assertNotIn('比如', row.evidence)
                    self.assertNotIn('你挑', row.evidence)
        self.assertTrue(habit_note('不要主动输出太多现实的信息，比如歌曲作者，作词作曲'))
        for q, key in (('我很喜欢你一句一句跟我说', 'brief'), ('我喜欢你一句一句和我讲', 'brief'),
                       ('我喜欢你不猜别人的心思', 'no_assumptions'), ('我喜欢你别猜别人的心思', 'no_assumptions')):
            row, = proposals_for(q)
            self.assertEqual((row.key, row.state, row.origin), (key, 'active', 'approval'))
        self.assertEqual(proposals_for('刚才那样一句一句跟我讲我很喜欢')[0].state, 'pending')

    def test_robotic_wording_is_a_correction_not_an_invitation_to_quote_the_novel(self):
        for q in ('你说话 AI 味还是很重', '你说话的AI味还是很重', '你说话AI味太浓了', '你的回答还是有点 AI 味',
                  '你太像机器人了', '你说话机器人感很重', '你讲话怎么那么像客服啊', '以后少来这种客服式的结尾',
                  '你说话能不能别那么生硬', '以后能不能日常一点', '你怎么老是先复述一遍我的问题啊',
                  '你总像在背小说原文，别这样。', '别总套原话', '别说你挑我放这种话'):
            with self.subTest(q=q):
                row, = proposals_for(q)
                self.assertEqual((row.key, row.book), ('natural', 'habits'))
                self.assertIsNone(local_quote_reply(q))
        q = '你总像在背小说原文，那句到底是不是小说原话？'
        self.assertTrue(original_dialogue_requested(q))
        self.assertIsNotNone(local_quote_reply(q, public_only=True))
        self.assertFalse(proposals_for(q))
        for q in ('你说话的 AI 味没那么重了', '你觉得这段话 AI 味重吗？', '她说，别像机器人',
                  '别人都说那个人很像客服', '你看过那部机器人感很重的电影吗', '你说话真的不像 AI'):
            self.assertFalse(proposals_for(q), q)
        self.assertEqual([r.key for r in proposals_for('平时聊天不要一连串输出很长的文本，像人一样一句一句说话')],
                         ['brief'])

    def test_candidate_summary_lists_a_strengthened_habit_once(self):
        a = {'version': 1, 'habits': ['natural', 'own_opinion']}
        b = {'version': 2, 'habits': ['brief', 'natural', 'own_opinion', 'no_credits'], 'refined': ['natural']}
        self.assertEqual(setting_changes(a, b), ['平常一次只说一句', '用日常口语，少用套话（加强）',
                                                 '聊作品时少主动报署名和制作资料'])
        self.assertFalse(setting_changes(a, a))
        self.assertEqual(len(setting_changes(b, a)), 3)

    def test_natural_objections_do_not_turn_a_title_or_source_request_into_an_objection(self):
        for text, key in (('你说的还是有很浓的 AI 味', 'natural'), ('别直接套原文的话', 'natural'),
                          ('你怎么又在背公式书', 'natural'), ('你又在背设定集了', 'natural'),
                          ('你说的听起来像在念设定集', 'natural'), ('别每次都介绍一遍你是谁', 'direct'),
                          ('别老把问题扔回来', 'no_questions'), ('你每次都把话题丢回给我', 'no_questions'),
                          ('聊歌时别总把问题问回来', 'music/no_questions'), ('以后别总是一个人说一大段了', 'brief')):
            with self.subTest(text=text):
                row, = proposals_for(text)
                self.assertEqual((row.key, row.state, row.book), (key, 'active', 'habits'))
                self.assertIsNone(local_quote_reply(text))
        for text in ('你又把问题扔回来了，我还挺喜欢的', '你又在背台词，我很喜欢',
                     '你又在背公式书，这样挺好', '你又问回我了，好喜欢', '我朋友说你又在背公式书',
                     '你说的这首歌有很浓的 AI 味', '你说的 AI 味是什么意思', '你刚才说的有点 AI 味才怪',
                     '我觉得配音太像在背设定集了', '你又在背公式书，能帮我核对一下出处吗'):
            with self.subTest(text=text):
                self.assertFalse(proposals_for(text))
                self.assertFalse(dict(feedback(text)))
                previous = heard('你对哪段配乐印象最深？', '这是上一条。')
                self.assertIn(previous[-1], messages_for(previous + [user(text)], {}))
        title, = proposals_for('我喜欢听《你又在背公式书》')
        self.assertEqual(title.kind, 'preference')
        for text in ('我喜欢这种感觉', '我不喜欢刚才那样', '我喜欢这种口味'):
            self.assertEqual(proposals_for(text)[0].state, 'pending')
        self.assertEqual(proposals_for('我喜欢这样做的蛋糕')[0].state, 'active')

    def test_declined_intent_and_work_titles_are_not_speaking_directions(self):
        for text in ('我不觉得你说话太像 AI', '我没有说你说话太像AI', '你说话太像AI才怪',
                     '你说话能不能别这么像AI，开玩笑的', '这次你说话能不能别这么像 AI',
                     '我朋友说你讲话太像客服', '我喜欢你说话很像机器人，超可爱', '我喜欢你一句一句讲故事',
                     '我喜欢你把歌词一句一句跟我说出来', '我喜欢听故事的时候讲详细一点',
                     '你别像AI画画那样随便画', '谁让你以后别报作词作曲了', '你不要说作词是我啊',
                     '别忘了告诉我作词作曲', '别把作词作曲说错', '别漏了作词作曲', '以后别报署名了吗？',
                     '这句只是例子，比如以后别说这么长', '《你说话能不能别这么像AI》这歌挺好'):
            with self.subTest(text=text):
                self.assertFalse(proposals_for(text))
                self.assertFalse(explicit_habits(text))
                self.assertFalse(list(feedback(text)))
        for title in ('以后别总反问我', '别再报词曲作者', '一句一句和我讲', '你说话太像AI了'):
            text = '我喜欢听《' + title + '》'
            self.assertEqual([r.kind for r in proposals_for(text)], ['preference'])
            self.assertFalse(list(feedback(text)))

    def test_direct_tastes_and_feedback_do_not_share_evidence(self):
        for name, phrase in (('brief', '但你以后尽量说短一点'), ('brief', '我也喜欢你一句一句跟我说'),
                             ('no_questions', '但你以后别总反问我'),
                             ('no_credits', '别总跟我报作词作曲'),
                             ('no_credits', '但我不喜欢你每次都把歌手的资料跟着讲一遍')):
            text = '我喜欢《Remember》，' + phrase
            with self.subTest(phrase=phrase):
                rows = {r.key: r for r in proposals_for(text)}
                self.assertEqual(set(rows), {'taste/remember', name})
                self.assertEqual(rows['taste/remember'].text, '我喜欢《Remember》')
                self.assertEqual(rows[name].evidence, phrase)
                self.assertNotEqual(rows[name].book, rows['taste/remember'].book)
                self.assertFalse(habit_note(text))
        self.assertEqual(dict(feedback('我喜欢《别说那么长》，但你以后别总反问我')), {'no_questions': True})

    def test_conversational_feedback_and_scoped_exception(self):
        for text, name in (('感觉你这句话还是有点机器人味', 'natural'),
                           ('别再套用小说原文了，自己说啊', 'natural'),
                           ('我不喜欢你括号里的动作', 'natural'),
                           ('希望你以后和我聊天更自然一些', 'natural'),
                           ('我讨厌你总在介绍歌曲作者', 'no_credits'),
                           ('我不喜欢你老报这首歌的作词作曲', 'no_credits'),
                           ('我不喜欢你每次都把这首歌的作词作曲跟着讲一遍', 'no_credits'),
                           ('我不爱听你讲一大堆现实的资料', 'no_credits'),
                           ('我不喜欢你动不动就给我上价值', 'listen')):
            self.assertEqual(explicit_habits(text), {name: True})
            self.assertEqual([r.key for r in proposals_for(text)], [name])
        self.assertEqual(explicit_habits('平时别说这么长，聊起电影再多说点'),
                         {'brief': True, 'film/brief': False})
        praise, = proposals_for('我喜欢你刚刚停下来听我讲话')
        self.assertEqual((praise.key, praise.state), ('listen', 'pending'))
        for text in ('她说别再套用小说原文了', '我不觉得你这句话有机器人味', '不要跟我说作词是我',
                     '她说，也不喜欢你老反问我', '我讨厌你总在介绍歌曲作者吗？',
                     '别再跟我报作词作曲了吗？', '我只想让你帮我找小说原文'):
            self.assertFalse(proposals_for(text), text)

    def test_approval_evidence_excludes_names_tastes_and_events_in_the_same_message(self):
        for other, praise, key in (
                ('我讨厌吃香菜', '也不喜欢你老反问我', 'no_questions'),
                ('我喜欢你唱的《Remember》', '我喜欢你有自己的主意', 'own_opinion'),
                ('我不喜欢喝咖啡', '我也不喜欢你总在介绍歌曲作者', 'no_credits'),
                ('我喜欢松饼', '也很喜欢你一句一句跟我说话', 'brief'),
                ('我喜欢悬疑片', '我喜欢你有自己的看法', 'own_opinion'),
                ('以后叫我小新', '我喜欢你说话很自然', 'natural'),
                ('上次我们一起看了电影', '我喜欢你有自己的看法', 'own_opinion'),
                ('我喜欢松饼', '聊音乐时你有自己的看法，我挺喜欢的', 'music/own_opinion'),
                ('我喜欢松饼', '你每次说话都带着一堆动作描写，我不喜欢', 'natural')):
            for text in (other + '，' + praise, praise + '，' + other):
                with self.subTest(text=text):
                    rows = proposals_for(text)
                    self.assertEqual(len(rows), 2)
                    habit, = [row for row in rows if row.kind == 'habit']
                    self.assertEqual((habit.key, habit.evidence), (key, praise))
                    personal, = [row for row in rows if row.kind != 'habit']
                    self.assertEqual(personal.text, other)
        self.assertEqual([r.kind for r in proposals_for('你刚才没问回来，我喜欢悬疑片')], ['preference'])

    def test_feedback_does_not_keep_an_errand_or_turn_unrelated_praise_into_a_habit(self):
        for evidence, extra, key, state in (
                ('我喜欢你这么一句一句说', '我明天要出差', 'brief', 'active'),
                ('你刚才没反问我，这样挺好', '另外我喜欢吃豆花', 'no_questions', 'pending'),
                ('聊音乐时你有自己的看法，我挺喜欢的', '一会儿我还要赶车', 'music/own_opinion', 'active'),
                ('你每次说话都带着一堆动作描写，我不喜欢', '明天有考试', 'natural', 'active'),
                ('你刚才没反问我，这样挺好，以后也这么说', '我要走了', 'no_questions', 'active'),
                ('你刚才没反问我，这样挺好', '以后我打算学钢琴', 'no_questions', 'pending')):
            with self.subTest(evidence=evidence, extra=extra):
                items = proposals_for(evidence + '，' + extra)
                habit, = [r for r in items if r.kind == 'habit']
                self.assertEqual((habit.key, habit.evidence, habit.state), (key, evidence, state))
        for message in ('你刚才没反问我，我做了道菜，味道挺好', '你刚才没反问我，我今天心情很好',
                        '你刚才没反问我，我喜欢悬疑片，这样挺好', '你刚才没反问我，我们一起看了电影，挺好'):
            self.assertFalse([r for r in proposals_for(message) if r.kind == 'habit'], message)

    def test_common_corrections_do_not_request_a_quote_or_turn_into_personal_facts(self):
        for name, sentences in {
            'natural': ('别老用“你挑，我放”这种句式，听着很像机器人', '以后少点客服腔',
                        '你每次都像客服一样回答', '你刚才有点太像AI了', '不要那些动作描述',
                        '我不喜欢你每次都先复述我的问题', '你又念原文了，别直接套台词'),
            'brief': ('我不喜欢你一口气说一堆话', '以后聊天一句一句来'),
            'plain': ('别每句话都加省略号', '少用这么多省略号'),
            'present': ('我喜欢听你讲你自己的事，可是别每句话都提彩叶',),
            'no_assumptions': ('别老替别人猜心思', '以后别总替我下结论', '不要揣测我的心思',
                               '我不喜欢你总是替我下结论', '少猜别人的心思'),
            'no_questions': ('你怎么总是要反问我', '你不用每次说完都问我问题', '你怎么老爱问我问题啊',
                             '以后聊天的时候别总是反问我'),
        }.items():
            for text in sentences:
                with self.subTest(text=text):
                    self.assertFalse(original_dialogue_requested(text))
                    result, = proposals_for(text)
                    self.assertEqual((result.key, result.state, result.enabled, result.book),
                                     (name, 'active', True, 'habits'))
        self.assertTrue(original_dialogue_requested('你又念原文了，刚才那句到底是不是小说原话？'))
        for text in ('我不是彩叶', '你又把我当彩叶了', '你能举一个不要写动作描写的例子吗',
                     '她知道啊，我跟她说了。', '我朋友说，以后别替我下结论', '我想知道她怎么想',
                     '这次别猜我在想什么', '她说“别替我下结论”', '别猜我想看哪部电影',
                     '你这句一点都不像客服', '你每次都演得太像机器人了', '你同事说，以后少点客服腔',
                     '我喜欢你没有主见', '我喜欢你不太有主见', '我喜欢你反问我才怪',
                     '我喜欢你反问我是不是喜欢你', '我喜欢你问我问题吗？'):
            with self.subTest(text=text):
                self.assertFalse(proposals_for(text))

    def test_reaction_to_conversation_is_never_an_ordinary_taste(self):
        for key, messages in {
            'natural': ('我不喜欢这种客服腔', '我不太喜欢这种动作描写', '我讨厌你每次写动作',
                        '我不喜欢你这么客套', '你每次回答都特别生硬', '不用那么客套啦',
                        '我不喜欢每次聊天都先复述我的话', '别这么端着'),
            'brief': ('我讨厌一大段的回复', '我不喜欢你一次说一大段'),
            'film/brief': ('聊电影时，我不喜欢你一口气说一大段',),
            'listen': ('我不喜欢一上来就给建议',),
            'no_questions': ('我不喜欢每句话都要反问',),
            'no_credits': ('我不喜欢听作曲作词这些现实信息',),
            'own_opinion': ('我喜欢你直接讲你的想法',),
        }.items():
            for message in messages:
                with self.subTest(message=message):
                    row, = proposals_for(message)
                    self.assertEqual((row.book, row.key, row.state), ('habits', key, 'active'))
                    self.assertTrue(habit_note(message))
        habit, song = proposals_for('我喜欢《Remember》，但我不喜欢“你挑，我放”这种话')
        self.assertEqual((habit.key, song.text), ('natural', '我喜欢《Remember》'))
        self.assertNotIn('你挑', habit.evidence)
        self.assertNotIn('Remember', habit.evidence)
        for q in ('我喜欢看带动作描写的小说', '我讨厌看机器人电影', '我喜欢听《你又在背台词》'):
            row, = proposals_for(q)
            self.assertEqual((row.kind, row.text), ('preference', q))
        for phrase, name in (('我不喜欢一大段文字', 'brief'), ('我不喜欢动作描写', 'natural')):
            row, = proposals_for(phrase)
            self.assertEqual((row.book, row.key, row.state), ('habits', name, 'pending'))
            self.assertFalse(explicit_habits(phrase))
        for q in ('我不喜欢这种客服腔？', '我不是不喜欢动作描写', '你觉得我不喜欢每句话都反问吗？',
                  '她说我不喜欢这种动作描写', '这次我不喜欢你这么客套', '我不喜欢这种动作描写才怪'):
            self.assertFalse(proposals_for(q), q)

    def test_scope_survives_punctuation_and_adjacent_directions(self):
        for phrase, expected in (
                ('聊电影的时候，别总反问我', {'film/no_questions': True}),
                ('聊电影时别总反问我', {'film/no_questions': True}),
                ('我在看电影的时候，别反问我', {'film/no_questions': True}),
                ('聊电影就只说一句', {'film/brief': True}),
                ('平时一次只说一句，聊电影时可以多说点了。', {'brief': True, 'film/brief': False}),
                ('日常就一句一句来，聊歌时可以多说一点。', {'brief': True, 'music/brief': False}),
                ('日常聊天就一句一句说。', {'brief': True}),
                ('平常跟我一句一句聊就行。', {'brief': True}),
                ('以后别一口气说完。', {'brief': True}),
                ('聊电影时别顺着我，别总反问我，平时可以反问了。',
                 {'film/own_opinion': True, 'film/no_questions': True, 'no_questions': False}),
                ('我在吐槽的时候，别急着给我建议', {'vent/listen': True}),
                ('我很难过的时候你就先听我说完就行', {'vent/listen': True}),
                ('我向你诉苦时不用一直讲道理', {'vent/listen': True}),
                ('聊到音乐就可以多说几句', {'music/brief': False}),
                ('你在说音乐的时候可以多说点', {'music/brief': False}),
                ('聊游戏时，别老附和我。', {'game/own_opinion': True}),
                ('我在吐槽时别替我下结论。', {'vent/no_assumptions': True}),
                ('说起吃的，别每次都反问我', {'food/no_questions': True}),
                ('平时简短一点。讲你的往事时就展开讲。', {'brief': True, 'story/brief': False}),
                ('说话的时候，别总反问我', {'no_questions': True})):
            with self.subTest(phrase=phrase):
                rows = proposals_for(phrase)
                self.assertEqual({r.key: r.enabled for r in rows}, expected)
                self.assertEqual(dict(feedback(phrase)), expected)
                self.assertTrue(all(r.book == 'habits' and r.evidence for r in rows))
                self.assertTrue(habit_note(phrase))
        self.assertEqual(proposals_for('聊电影的时候，别总反问我')[0].evidence, '聊电影的时候，别总反问我')
        self.assertEqual(proposals_for('聊电影时你说话很像客服')[0].key, 'film/natural')
        self.assertFalse(habit_note('聊电影的时候，别总反问我。我喜欢悬疑片。'))

    def test_no_widening_from_examples_unknown_conditions_or_temporary_requests(self):
        scoped = proposals_for('日常就一句一句来，聊你的歌时可以多说点。')
        self.assertEqual({(r.key, r.state) for r in scoped}, {('brief', 'active'), ('?/brief', 'pending')})
        self.assertEqual(dict(feedback('日常就一句一句来，聊你的歌时可以多说点。')), {'brief': True})
        for text in ('我朋友说，聊电影时别反问我', '朋友说，上班时别反问',
                     '这次别一口气说完。', '以后别一口气说完这段台词。', '我妈妈说以后别一口气说完。',
                     '我没说让你以后别一口气说完。', '你能把剩下的一次发完吗？', '她说“日常就一句一句来”。',
                     '同事跟我说，聊电影时别反问我', '我姐姐希望，别总反问',
                     '仅今天，聊电影时别总反问我', '暂时，别反问我',
                     '这次聊电影时别反问我', '你这句话一点都不像客服', '把“聊电影时别反问我”翻译成日语',
                     '她说，讲你的往事时就多讲一点', '聊音乐时想听什么？', '你喜欢看电影时吃点什么？'):
            with self.subTest(text=text):
                self.assertFalse(proposals_for(text))
                self.assertFalse(list(feedback(text)))
                self.assertFalse(voice_preferences(heard(text), '今天想看电影'))
        self.assertFalse(voice_preferences(heard('聊电影时，别反问', web_search=True), '想看一部电影'))
        self.assertFalse(voice_preferences(heard('聊电影时，别反问', local_reference=True), '想看一部电影'))
        self.assertEqual(voice_preferences(heard('聊电影时，别反问'), '想看一部电影'), {'no_questions'})
        self.assertFalse(voice_preferences(heard('聊电影时，别反问'), '今天想吃什么？'))
        for phrase in ('上班的时候，别总反问我', '提到老同学的时候，别总反问我', '上班时别总反问我',
                       '聊工作，别总反问我', '关于工作，别总反问我', '我喜欢你上班时没用波浪号'):
            self.assertEqual([r.state for r in proposals_for(phrase)], ['pending'])
            self.assertFalse(list(feedback(phrase)))
            self.assertFalse(voice_preferences(heard(phrase), '今天好累'))

    def test_situations_follow_the_user_not_the_assistant(self):
        for statement, case in (('帮我挑部电影', 'film'), ('你喜欢听什么歌', 'music'), ('有点委屈', 'vent'),
                                ('今晚吃什么', 'food'), ('打排位吗', 'game'), ('你以前的故事', 'story')):
            self.assertIn(case, voice_scopes(statement))
            self.assertIn(case, voice_scopes('为什么？', [statement]))
            self.assertNotIn(case, voice_scopes('我先去洗澡了。', [statement]))
        self.assertIn('film', voice_scopes('别管我的口味，给我挑部电影'))
        self.assertEqual(set(voice_scopes('我有点委屈，想看一部电影。')), {'film', 'vent'})
        self.assertEqual(len(SCOPES), 6)

    def test_praising_a_specific_omission_is_not_a_request_for_it(self):
        for key, message in (
                ('music/no_credits', '我喜欢你讲歌的时候不报词曲作者'),
                ('music/no_credits', '聊音乐时，我喜欢你不主动报作词作曲'),
                ('film/no_credits', '我喜欢你聊电影的时候不念导演和演员表'),
                ('no_credits', '我喜欢你不主动介绍制作人员'),
                ('no_credits', '我喜欢你不念制作名单'),
                ('no_credits', '你刚才没报词曲作者，这样挺好，以后也这么说'),
                ('natural', '我喜欢你没照搬小说里的原文'),
                ('natural', '我喜欢你用自己的话说'),
                ('natural', '我喜欢你说话的时候不带动作描写'),
                ('natural', '我喜欢你不写旁白'),
                ('no_questions', '我喜欢你不把问题丢回来'),
                ('direct', '我喜欢你不先谢谢我')):
            with self.subTest(message=message):
                self.assertFalse(wants_sources(message) or original_dialogue_requested(message) or reply_correction(message))
                self.assertTrue(habit_note(message))
                item, = proposals_for(message)
                self.assertEqual((item.book, item.key, item.state, item.origin, item.enabled),
                                 ('habits', key, 'active', 'approval', True))
                self.assertEqual(item.evidence, message)
        for key, message in (
                ('no_credits', '你刚才没报作词作曲，这样挺好'),
                ('film/no_credits', '聊电影时，你刚才没有念演员表，这样挺好'),
                ('natural', '你刚才没加动作描写，挺好的'),
                ('natural', '你刚才没写旁白，很像在聊天'),
                ('natural', '你刚才是用自己的话说的，这样我很喜欢'),
                ('natural', '你刚才没背小说里的原文，这样很好'),
                ('no_questions', '你刚才没有把问题丢给我，我很喜欢'),
                ('direct', '你刚才没有先谢谢我，直接说到了正题，这样挺好')):
            with self.subTest(message=message):
                item, = proposals_for(message)
                self.assertEqual((item.key, item.origin, item.state), (key, 'approval', 'pending'))
                self.assertFalse(wants_sources(message) or original_dialogue_requested(message) or reply_correction(message))

    def test_past_approvals_are_pending_and_not_corrections(self):
        for subject in ('你这次', '这次你', '你这句', '你上一句', '你这一句', '你刚才'):
            for key, action in (('natural', '没有用那种套话'), ('natural', '没照搬漫画里的原文'),
                                ('no_credits', '没直接报出作词作曲'), ('no_credits', '没提现实的制作人员'),
                                ('direct', '没先道谢'), ('no_questions', '没把问题抛回来'),
                                ('brief', '没说得那么长')):
                message = subject + action + '，这样我很喜欢。'
                with self.subTest(message=message):
                    item, = proposals_for(message)
                    self.assertEqual((item.key, item.origin, item.state, item.evidence),
                                     (key, 'approval', 'pending', message[:-1]))
                    self.assertFalse(wants_sources(message) or original_dialogue_requested(message)
                                     or reply_correction(message) or list(feedback(message)))
                    self.assertFalse(voice_preferences(heard(message), '你今天想看什么？'))
        item, = proposals_for('你刚才没用客服腔。这样挺好。')
        self.assertEqual((item.key, item.state), ('natural', 'pending'))
        self.assertTrue(wants_sources('你这次没报词曲作者，这样挺好，那《Remember》现实作曲是谁？'))

    def test_omission_does_not_reverse_a_criticism_or_lose_its_topic(self):
        for phrase in ('你刚才没有用套话', '你上一句没有用客服口吻', '你刚才没怎么用套话',
                       '你这句没说得很生硬', '你刚才并没有用套话', '你刚才不像个机器人'):
            for ending in ('', '，我不喜欢', '吗？', '，我很喜欢你的歌', '，这样挺好才怪'):
                with self.subTest(message=phrase + ending):
                    self.assertFalse(reply_correction(phrase + ending))
                    self.assertFalse([p for p in proposals_for(phrase + ending) if p.book == 'habits'])
        for text in ('我不喜欢你不写动作描写', '我不喜欢你不报作词作曲', '你刚才不是没用套话',
                     '我不喜欢你没有用套话', '我喜欢的小说里，你刚才没有用套话，这样挺好'):
            with self.subTest(message=text):
                self.assertFalse(reply_correction(text))
                self.assertFalse([p for p in proposals_for(text) if p.book == 'habits'])
        item, = proposals_for('聊歌时你刚才没有用套话，但你这句太长了')
        self.assertEqual((item.key, item.origin, item.state), ('music/brief', 'feedback', 'active'))
        self.assertNotIn('套话', item.evidence)
        self.assertEqual(list(feedback('以后不用套话')), [('natural', True)])
        for text in ('这次不要说套话', '你这次别用套话，这样挺好', '这次你没用套话，我其实不太喜欢',
                     '这次不要念原文，这样我很喜欢', '你这次没报词曲作者，这样挺好？'):
            self.assertFalse(proposals_for(text))

    def test_approval_excludes_unrelated_tastes_quotes_questions_and_counterexamples(self):
        for text in ('你刚才没有报演员表，挺好？', '你刚才没说作词作曲，挺好，对吧', '你没报作词作曲，这样好吗？',
                     '我喜欢你不报词曲作者的那首歌', '我喜欢你没有念制作人员名字的那部电影', '我喜欢你不写动作描写的那本小说',
                     '我朋友说，我喜欢你不写旁白', '她说“我喜欢你不写动作描写”', '我不喜欢你不念作词作曲',
                     '你刚才没有把问题丢给我，我也没说过我喜欢', '假如我说我喜欢你不写旁白',
                     '你没报作词作曲，我很喜欢你唱的《Remember》', '我不喜欢你不报词曲作者',
                     '我喜欢你没说套话吗？', '你刚才没写动作描写，这样挺好才怪', '我喜欢你用自己的话说吗？'):
            with self.subTest(text=text):
                self.assertFalse([r for r in proposals_for(text) if r.book == 'habits'])
        for praise, key in (('我也喜欢你不主动报署名', 'no_credits'), ('我喜欢你用自己的话说', 'natural')):
            for text in ('我喜欢松饼，' + praise, praise + '，我喜欢松饼'):
                habit, food = proposals_for(text)
                self.assertEqual((habit.key, habit.evidence, food.text), (key, praise, '我喜欢松饼'))

    def test_explicit_positive_feedback_has_to_name_the_speaking_quality(self):
        for message, expected in (
                ('我挺喜欢你有自己的想法', {'own_opinion'}),
                ('我喜欢你有自己的选择', {'own_opinion'}),
                ('我很喜欢你不急着给我建议', {'listen'}),
                ('我喜欢你不说教', {'listen'}),
                ('我挺喜欢你不替我下结论', {'no_assumptions'}),
                ('我喜欢你这样回答，不啰嗦也不会每句都反问', {'brief', 'no_questions'}),
                ('聊电影的时候，你有自己的看法我很喜欢', {'film/own_opinion'}),
                ('我挺喜欢你聊电影的时候有自己的看法', {'film/own_opinion'}),
                ('我喜欢你聊音乐时一句一句说', {'music/brief'}),
                ('我喜欢你在我吐槽时先听我说完', {'vent/listen'}),
                ('我喜欢你说话很自然', {'natural'})):
            with self.subTest(message=message):
                rows = proposals_for(message)
                self.assertEqual({r.key for r in rows}, expected)
                self.assertTrue(all(r.state == 'active' and r.origin == 'approval' for r in rows))
                self.assertTrue(habit_note(message))
        for message in ('你刚才没问回来，这样挺好的', '刚才那样一句一句说我挺喜欢的', '你刚才没替我脑补，这样挺好。',
                        '听我倾诉时，你先听我说完就挺好的', '你刚才没写动作描写，这样挺好', '我喜欢你上班时不反问'):
            with self.subTest(message=message):
                self.assertEqual([(r.origin, r.state) for r in proposals_for(message)], [('approval', 'pending')])
        for message in ('你刚才那样说就挺好', '你这样很自然', '我喜欢你推荐的那首歌，那个人有自己的想法',
                        '我喜欢你不说教的那首歌', '我喜欢你有自己的主意的那个角色',
                        '我喜欢你有自己的选择这句台词', '我不喜欢你一直反问我的那首歌',
                        '我喜欢听别人有自己的看法', '你明明没有自己的看法，我喜欢有自己的看法的人',
                        '她说“我喜欢你有自己的看法”', '这次那样说就挺好', '我朋友说，刚才你先听我讲完，这样很好'):
            with self.subTest(message=message):
                self.assertFalse(proposals_for(message))
        self.assertFalse(habit_note('我喜欢你有自己的看法，我喜欢悬疑片'))
        self.assertEqual([r.key for r in proposals_for('我最喜欢你的《Remember》')], ['taste/remember'])
        self.assertEqual([r.key for r in proposals_for('我不喜欢你总是在反问我')], ['no_questions'])
        self.assertEqual([r.key for r in proposals_for('你不用每次都同意我')], ['own_opinion'])
        self.assertFalse(proposals_for('以后别每次都只说一句')[0].enabled)


class ScopedLearningTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'private.db'
        self.store = MemoryStore(self.path, codec=test_codec)
        self.prefs = {'learning_mode': 'auto', 'author_notes': False}

    def learn(self, text, mode='auto'):
        return GrowthTurn(text, dict(self.prefs, learning_mode=mode), store=self.store).commit()

    def follow(self, initial='别总反问我。', extra='我刚才说的只限聊歌的时候。', *, mode='auto', save=True):
        prefs = dict(self.prefs, learning_mode=mode)
        first = GrowthTurn(initial, prefs, store=self.store)
        first.commit()
        turn = GrowthTurn(extra, prefs, store=self.store, previous_feedback=first.references.feedback_version)
        payload = messages_for(heard(initial) + [user(extra)], dict(prefs, _growth=turn))
        if first.references.feedback_version:
            self.assertNotIn(first.references.feedback_version, str(payload))
        self.assertFalse(turn.references.memories)
        self.assertFalse(turn.references.author_notes)
        self.assertFalse(turn.references.edition)
        if save:
            turn.commit()
        return turn

    def test_pending_move_preserves_the_last_setting_and_never_promotes_a_personal_fact(self):
        before = baseline()
        move, = self.follow().proposals
        rows = self.store.records()
        old = scope_source(rows, move)
        self.assertEqual((move.origin, move.key, move.state, move.targets),
                         ('rescope', 'music/no_questions', 'pending', old.version))
        self.assertTrue(all(r.kind == 'habit' for r in rows))
        self.assertEqual([r.key for r in customizations(rows)], ['no_questions'])
        self.assertIn('no_questions', combined_habits(rows, scopes=('film',)))
        self.store.change(move, 'accept', reviewed=rows)
        rows = self.store.records()
        active, = [r for r in rows if r.state == 'active']
        self.assertEqual((active.key, active.origin, active.targets, active.count),
                         ('music/no_questions', 'confirmed', '', 1))
        self.assertIn(old.evidence, active.evidence)
        self.assertIn(move.evidence, active.evidence)
        self.assertEqual([r.key for r in customizations(rows)], [active.key])
        for provider in ('qwen', 'deepseek'):
            music, _ = self.turn('想听歌了，唱首歌吧', provider=provider)
            film, _ = self.turn('想看电影', provider=provider)
            self.assertIn(voice_hint({'no_questions'}), music)
            self.assertNotIn(voice_hint({'no_questions'}), film)
            self.assertNotIn(move.evidence, music)
            self.assertNotIn(old.evidence, music)
        history, = [r for r in rows if r.state == 'replaced']
        self.assertEqual(history.key, old.key)
        self.store.change(history, 'restore', reviewed=rows)
        self.assertIn('no_questions', combined_habits(self.store.records(), scopes=('film',)))
        self.assertEqual(baseline(), before)

    def test_asking_about_her_past_suspends_only_the_relevant_reminder(self):
        from app.ai_knowledge import load_knowledge
        library = {e['id']: e for e in load_knowledge()['entries']}
        saved, = self.learn('别总讲你的过去。')
        present = voice_hint({'present'})
        for questions, expected in (
            (('你小时候有什么好玩的事吗？', '再讲一个吧。'), ('old_nickname', 'cafe_name')),
            (('我想听你的往事。', '再讲一个。'), ('sea_supper', 'first_site')),
        ):
            history = []
            for question, key in zip(questions, expected):
                body, _ = self.turn(question, previous=history)
                self.assertIn(library[key]['recall'], body, question)
                self.assertNotIn(present, body)
                history.extend(heard(question))
            self.assertIn(present, self.turn('我今天在家煎了松饼。', previous=history)[0])
        self.assertIn(present, self.turn('说说你对这部电影的看法。')[0])
        self.assertEqual(self.store.records(), [saved])

    def test_narrow_song_followups_survive_a_fewer_stories_setting_and_stop_at_a_new_song(self):
        saved = self.learn('别总讲你的过去。平时一次只说一句。')
        history = []
        for question, required, excluded in (
                ('能给我讲讲《Remember》吗？', '变奏无数次', '时间闭环'),
                ('那她是什么时候写的？', '一起写歌的那段时间', '变奏无数次'),
                ('你唱歌的时候还会想起她吗？', '人群中寻找彩叶', '手镯'),
                ('那最后是怎么完成的？', '变奏无数次', '时间闭环'),
                ('我要听完整的来龙去脉。', '时间闭环', '别把故事讲出来')):
            with self.subTest(question=question):
                turn = GrowthTurn(question, self.prefs, store=self.store)
                packet = messages_for(history + [user(question)], dict(self.prefs, _growth=turn))
                prompt = packet[0]['content'] + packet[-1]['content']
                self.assertIn(required, prompt)
                self.assertNotIn(excluded, prompt)
                self.assertNotIn(voice_hint({'present'}), prompt)
                self.assertEqual(turn.one_sentence, '完整' not in question)
                self.assertFalse(turn.commit())
                history.extend(heard(question))
        history.extend(heard('换首歌吧。', '我还在想《Remember》。'))
        for question in ('她是什么时候写的？', '你唱歌的时候还会想起她吗？', '能说细一点吗？'):
            body, _ = self.turn(question, previous=history)
            self.assertIn(voice_hint({'present'}), body)
            self.assertNotIn('彩叶', body)
        self.assertEqual(set(self.store.records()), set(saved))

    def test_pending_approval_and_unknown_scope_do_not_activate_before_confirmation(self):
        for text, mode, origin in (('我喜欢你不反问。', 'review', 'approval'),
                                   ('聊工作时别反问我。', 'auto', 'confirmed')):
            with self.subTest(text=text):
                self.store.clear('habits')
                move, = self.follow(initial=text, mode=mode).proposals
                rows = self.store.records()
                self.assertEqual(len(rows), 2)
                self.assertFalse(customizations(rows))
                self.assertTrue(all(r.state == 'pending' for r in rows))
                self.store.change(move, 'accept', reviewed=rows)
                current, = self.store.records()
                self.assertEqual((current.key, current.origin, current.state), ('music/no_questions', origin, 'active'))

    def test_move_is_not_authority_to_rewrite_the_habit_or_an_unseen_destination(self):
        existing, = self.store.add([habit_record('music/no_questions', False)])
        move, = self.follow().proposals
        rows = self.store.records()
        self.assertEqual(replacement_for(rows, move), existing)
        self.assertFalse(replace(move, targets='').valid())
        self.assertFalse(replace(move, state='active').valid())
        self.assertFalse(replace(move, key='no_questions').valid())
        self.assertFalse(scope_source(rows, replace(move, enabled=False)))
        self.assertFalse(scope_source(rows, replace(move, key='music/direct')))
        with self.assertRaises(ValueError):
            self.store.change(move, 'accept', edited=habit_record('game/direct'))
        with self.assertRaises(StoreConflict):
            self.store.change(move, 'accept')
        self.store.add([habit_record('music/no_questions', False)])
        with self.assertRaises(StoreConflict):
            self.store.change(move, 'accept', reviewed=rows)
        rows = self.store.records()
        self.assertIn(move, rows)
        self.store.change(move, 'accept', reviewed=rows)
        self.assertEqual([(r.key, r.enabled) for r in self.store.records() if r.state == 'active'],
                         [('music/no_questions', True)])
        self.assertEqual({r.key for r in self.store.records() if r.state == 'replaced'},
                         {'music/no_questions', 'no_questions'})

    def test_ignore_or_repeated_destination_does_not_strengthen_or_erase_an_existing_preference(self):
        existing, = self.store.add([habit_record('music/no_questions')])
        move, = self.follow().proposals
        source = scope_source(self.store.records(), move)
        self.store.change(move, 'delete')
        self.assertEqual(set(self.store.records()), {source, existing})
        move, = self.follow().proposals
        self.store.change(move, 'accept', reviewed=self.store.records())
        self.assertEqual([r for r in self.store.records() if r.state == 'active'], [existing])

    def test_move_expires_when_another_window_changes_the_source(self):
        turn = self.follow(save=False)
        self.learn('别老反问我。')
        self.assertFalse(turn.commit())
        self.assertTrue(turn.conflicted)
        move, = self.follow().proposals
        source = scope_source(self.store.records(), move)
        self.store.change(source, 'delete')
        self.assertFalse(self.store.records())
        with self.assertRaises(StoreError):
            self.store.change(move, 'accept')

    def test_unbound_ambiguous_or_interrupted_followup_never_moves_anything(self):
        question, follow = '别总反问我。', '只在聊歌的时候。'
        first = GrowthTurn(question, self.prefs, store=self.store)
        self.assertFalse(first.references.feedback_version)
        record, = first.commit()
        for earlier, flags, version, adjacent in (
            (question, {}, '', True), (question, {}, record.version, False),
            ('你比较喜欢哪首歌？', {}, record.version, True),
            (question, {'web_search': True}, record.version, True),
            (question, {'local_reference': True}, record.version, True),
        ):
            turn = GrowthTurn(follow, self.prefs, store=self.store, previous_feedback=version,
                              previous_adjacent=adjacent)
            messages_for(heard(earlier, **flags) + [user(follow)], dict(self.prefs, _growth=turn))
            self.assertFalse(turn.proposals)
        for text in ('聊电影和音乐时都别反问我。', '别反问我，我喜欢喝咖啡。'):
            first = GrowthTurn(text, self.prefs, store=self.store)
            self.assertGreater(len(first.proposals), 1)
            first.commit()
            self.assertFalse(first.references.feedback_version)

    def turn(self, text, *, previous=(), provider='qwen', mode='auto'):
        prefs = dict(self.prefs, provider=provider, learning_mode=mode)
        growth = GrowthTurn(text, prefs, store=self.store)
        history = list(previous) + [user(text)]
        prompt = messages_for(history, dict(prefs, _growth=growth))
        return prompt[-1]['content'], growth.references.habits

    def test_queries_one_turn_invitations_and_persistent_permissions_are_distinct(self):
        self.learn('以后别反问我，聊电影时别总提制作名单。')
        before = self.store.records()
        hint = voice_hint({'no_questions'})
        self.assertIn(hint, self.turn('今晚吃什么？')[0])
        for text in ('恢复默认语气后会怎样', '恢复默认语气？', '可以反问了，对吗？', '你可以问我了吗？',
                     '你可以问我问题了吗', '例如，不对，别总反问我', '例如，我喜欢咖啡'):
            with self.subTest(text=text):
                growth = GrowthTurn(text, self.prefs, store=self.store)
                self.assertFalse(growth.ask)
                self.assertFalse(growth.commit())
                self.assertEqual(self.store.records(), before)
                self.assertIn('no_questions', growth.voice([user(text)], text))
        for text in ('你可以反问我', '这次你可以追问我', '这回你可以问我问题'):
            self.assertNotIn(hint, self.turn(text)[0])
            self.assertFalse(self.learn(text))
            self.assertEqual(before, self.store.records())
            self.assertIn(hint, self.turn('今晚吃什么？')[0])
        for text in ('聊电影时可以追问我', '聊电影时，你可以问我问题'):
            self.assertEqual(dict(feedback(text)), {'film/no_questions': False})
        for text in ('以后你可以问我问题', '今后你可以追问我', '平时可以反问我', '可以继续问我了'):
            self.assertEqual(dict(feedback(text)), {'no_questions': False})
        row, = self.learn('以后你可以问我问题')
        self.assertEqual((row.key, row.enabled), ('no_questions', False))
        self.store = MemoryStore(self.path, codec=test_codec)
        for provider in PROVIDERS:
            self.assertNotIn(hint, self.turn('下次吃什么？', provider=provider)[0])

    def test_music_opening_habit_travels_across_providers_separately_from_a_taste(self):
        before = baseline()
        statement = '我喜欢《Remember》，以后聊歌时别总先谢谢我'
        records = {r.book: r for r in self.learn(statement)}
        self.assertEqual((records['habits'].key, records['habits'].evidence), ('music/direct', '以后聊歌时别总先谢谢我'))
        self.assertEqual(records['memories'].text, '我喜欢《Remember》')
        self.store = MemoryStore(self.path, codec=test_codec)
        hint = voice_hint({'direct'})
        for provider in PROVIDERS:
            for question in ('给我讲讲《Remember》吧', '详细讲讲《Remember》的完整来历。'):
                packet, used = self.turn(question, provider=provider)
                self.assertIn(hint, packet)
                self.assertNotIn('先谢谢我', packet)
                self.assertNotIn(voice_hint({'brief'}), packet)
                self.assertNotIn(voice_hint({'no_questions'}), packet)
                self.assertTrue(any('固定开场' in line for line in used))
            for question in ('你想看哪部电影？', '《Remember》现实中是谁作曲的？'):
                self.assertNotIn(hint, self.turn(question, provider=provider)[0])
        self.assertFalse(self.learn('这次别卖关子了'))
        disabled, = self.learn('以后聊音乐你可以慢慢铺垫了')
        self.assertEqual((disabled.key, disabled.enabled), ('music/direct', False))
        self.assertNotIn(hint, self.turn('《Remember》对你来说是什么？')[0])
        self.assertEqual(baseline(), before)

    def test_repeated_bounced_question_and_taste_are_learned_separately(self):
        statement = '我喜欢《Remember》，聊歌的时候，你怎么总把问题丢给我'
        records = {r.book: r for r in self.learn(statement)}
        habit, taste = records['habits'], records['memories']
        self.assertEqual((habit.book, habit.key, habit.evidence),
                         ('habits', 'music/no_questions', '聊歌的时候，你怎么总把问题丢给我'))
        self.assertEqual((taste.book, taste.text), ('memories', '我喜欢《Remember》'))
        self.store = MemoryStore(self.path, codec=test_codec)
        before = self.store.records()
        hint = voice_hint({'no_questions'})
        for provider in PROVIDERS:
            for text in ('《Remember》对你来说是什么？', '上次我说过喜欢你的哪首歌？'):
                packet, _ = self.turn(text, provider=provider)
                self.assertIn(hint, packet)
                self.assertNotIn(habit.evidence, packet)
            for text in ('你喜欢哪部电影？', '《Remember》现实中谁作曲？'):
                self.assertNotIn(hint, self.turn(text, provider=provider)[0])
        self.assertEqual(self.store.records(), before)
        self.assertFalse(self.learn('你又把问题推给我了，挺好的。'))
        self.assertFalse(self.learn('我是来听你讲的。'))

    def test_positive_feedback_follows_the_speaker_across_services_but_never_the_first_contact(self):
        text = '我喜欢你聊音乐时不主动报词曲作者'
        previous = heard('能给我讲讲《Remember》吗？', '唱了那么多遍，我还是很喜欢。')
        prefs = dict(self.prefs, memory='【聊音乐时】我的私藏曲目只在聊歌时提起\n不分话题的手写信息')
        request = GrowthTurn(text, prefs, store=self.store)
        packet = messages_for(previous + [user(text)], dict(prefs, _growth=request, provider='qwen'))
        self.assertIn(previous[-1], packet)
        self.assertNotIn('yuigot', str(packet))
        self.assertNotIn('我的私藏曲目', str(packet))
        self.assertIn('不分话题的手写信息', str(packet))
        self.assertIn('他在说喜欢怎么聊', packet[-1]['content'])
        self.assertFalse(request.ask)
        saved, = request.commit()
        self.assertEqual((saved.key, saved.origin, saved.state), ('music/no_credits', 'approval', 'active'))
        self.store = MemoryStore(self.path, codec=test_codec)
        hint = voice_hint({'no_credits'})
        for provider in ('qwen', 'deepseek', 'custom'):
            song = '我喜欢你的《Remember》，能给我讲讲吗？'
            reply = messages_for([user(song)], dict(prefs, provider=provider,
                                                     _growth=GrowthTurn(song, prefs, store=self.store)))
            self.assertIn(hint, reply[-1]['content'])
            self.assertIn('我的私藏曲目', str(reply))
            self.assertNotIn(text, str(reply))
            self.assertNotIn(hint, self.turn('最近想看哪部电影？', provider=provider)[0])
            transport = dict(provider=provider, model='offline', api_key='unused', endpoint='https://example.test')
            fresh = messages_for([user(song)], Preview.current().preferences(transport))
            self.assertNotIn(text, str(fresh))
            self.assertNotIn('我的私藏曲目', str(fresh))
            self.assertNotIn(hint, fresh[-1]['content'])
        for query in ('你刚才没有念词曲作者，这样挺好，那《Remember》现实作曲是谁？',
                      '我喜欢你不报制作人员，不过《Remember》的词曲作者是谁？', '那《Remember》的词曲作者呢？'):
            check = GrowthTurn(query, prefs, store=self.store)
            messages = messages_for(previous + [user(query)], dict(prefs, _growth=check))
            self.assertTrue(wants_sources(query))
            self.assertIn('yuigot', messages[0]['content'])
            self.assertIn('如实回答', messages[-1]['content'])
            self.assertNotIn(hint, messages[-1]['content'])
            self.assertFalse(check.commit())
        self.assertTrue(original_dialogue_requested('你刚才没背原文，这样很好，我想核对一下小说原文'))
        self.assertEqual(self.store.records(), [saved])

    def test_story_and_production_questions_stay_independent_of_learned_style(self):
        message = '我喜欢《Remember》，但我不喜欢你每次都把歌手的资料跟着讲一遍'
        self.assertEqual({x.key for x in self.learn(message)}, {'no_credits', 'taste/remember'})
        self.store = MemoryStore(self.path, codec=test_codec)
        before = self.store.records()
        hint = voice_hint({'no_credits'})
        for provider in ('qwen', 'deepseek', 'custom'):
            normal, _ = self.turn('我很喜欢你的《Remember》，能给我讲一讲这首歌吗', provider=provider)
            self.assertIn(hint, normal)
            self.assertNotIn(message, normal)
            self.assertNotIn(hint, self.turn('晚上好', provider=provider)[0])
            for q in ('《Remember》的作词和作曲分别是谁？', '谁给《Remember》作词作曲？', '现实里《Remember》的创作署名呢？'):
                growth = GrowthTurn(q, self.prefs, store=self.store)
                reply = messages_for([user(q)], dict(self.prefs, provider=provider, _growth=growth))
                self.assertIn('yuigot', reply[0]['content'])
                self.assertNotIn(hint, reply[-1]['content'])
                self.assertFalse(growth.references.habits)
        for question in ('故事里《Remember》的作曲是谁？', '别报现实署名，想听你说说《Remember》'):
            response = messages_for([user(question)], dict(self.prefs, _growth=GrowthTurn(question, self.prefs, store=self.store)))
            self.assertNotIn('yuigot', response[0]['content'])
        self.assertEqual(self.store.records(), before)
        self.assertNotIn(hint, self.turn('我喜欢你唱的这首歌', mode='off')[0])
        self.learn('可以报署名了')
        self.assertNotIn(hint, self.turn('说说这首歌吧')[0])

    def test_topic_habits_follow_multiple_rephrases_until_the_topic_changes(self):
        self.learn('聊歌的时候别总反问我')
        hint = voice_hint({'no_questions'})
        history = []
        for q in ('讲讲《Remember》', '你刚说的话像背台词，换成你现在自己想说的。', '你这句也太长了', '那后来呢？'):
            self.assertIn(hint, self.turn(q, previous=history)[0], q)
            history.extend(heard(q))
        self.assertNotIn(hint, self.turn('换个话题，我想吃松饼', previous=history)[0])
        after_source = heard('《Remember》的出处在哪里？')
        self.assertNotIn(hint, self.turn('你刚说的话像背台词', previous=after_source)[0])

    def test_feedback_survives_provider_changes_without_crossing_into_a_new_user_trial(self):
        def send(provider, q, history=(), preview=None):
            _, url, model = PROVIDERS[provider]
            opts = dict(self.prefs, provider=provider, endpoint=url or 'https://example.test/chat',
                        api_key='fixture', model=model or 'test', user_name='私人的称呼')
            if preview:
                opts = preview.preferences(opts)
            turn = GrowthTurn(q, opts, store=MemoryStore(self.path, codec=test_codec))
            data = {'choices': [{'message': {'content': '（托腮）第一句。第二句。'}}]}
            with patch('app.ai_assistant._open_chat', return_value=io.BytesIO(json.dumps(data).encode())) as api:
                spoken = complete(list(history) + [user(q)], dict(opts, _growth=turn))
            api.assert_called_once()
            request = api.call_args.args[0]
            self.assertEqual(request.full_url, opts['endpoint'])
            messages = json.loads(request.data)['messages']
            turn.commit()
            return messages, reply_batches(spoken, q, one_sentence=turn.one_sentence), turn

        original = Preview.current()
        first = heard('给我讲讲《Remember》吧', '等你开口，我再听你讲。')
        q = '你这句也太长了，别再写动作描写了'
        corrected, parts, _ = send('qwen', q, first)
        self.assertNotIn(first[1]['content'], str(corrected))
        self.assertIn('变奏无数次', corrected[-1]['content'])
        self.assertEqual(parts, [['第一句。'], ['第二句。']])
        send('deepseek', '我们上周一起听过《Remember》')
        send('custom', '我喜欢听《Remember》')
        rows = self.store.records()
        self.assertEqual({r.kind for r in rows}, {'habit', 'event', 'preference'})
        self.assertEqual({r.key for r in rows if r.book == 'habits'}, {'brief', 'natural'})
        for provider in PROVIDERS:
            with self.subTest(provider=provider):
                incoming, parts, turn = send(provider, '上次我们一起听了哪首歌？')
                self.assertIn('我们上周一起听过《Remember》', incoming[1]['content'])
                self.assertNotIn(q, str(incoming))
                self.assertTrue(turn.one_sentence)
                self.assertEqual(len(parts), 2)
                _, parts, expanded = send(provider, '这次详细讲一下')
                self.assertFalse(expanded.one_sentence)
                self.assertEqual(len(parts), 1)
                _, parts, _ = send(provider, '晚上好')
                self.assertEqual(len(parts), 2)
                fresh, _, clean = send(provider, '上次我们一起听了哪首歌？', preview=original)
                self.assertNotIn('私人的称呼', str(fresh))
                self.assertNotIn('我们上周一起听过', str(fresh))
                self.assertFalse(clean.records or clean.references.memories)
                self.assertEqual(clean.one_sentence, 'brief' in original.habits['habits'])
        self.assertEqual(self.store.records(), rows)
        self.assertEqual(Preview.current(), original)

    def test_listener_identity_gets_an_immediate_correction_without_changing_her_past(self):
        for line in ('为什么是听我说，我又不是彩叶', '你又在把我当彩叶了', '我不喜欢你把我当彩叶', '别把我当成彩葉',
                     '不要把彩叶的故事安在我身上', '别拿彩叶的经历往我身上套', '你又把你和彩叶的回忆当成我的了',
                     '把我当成彩叶了？我想听你说啊', '你是不是又把我当成彩叶了？'):
            with self.subTest(line=line):
                turn = GrowthTurn(line, self.prefs, store=self.store)
                prompt = messages_for(heard('讲讲《Remember》吧', '下次听你讲吧。') + [user(line)],
                                      dict(self.prefs, _growth=turn))
                self.assertIn('别把他当成彩叶', prompt[-1]['content'])
                self.assertFalse(turn.proposals or turn.ask)
                self.assertFalse(turn.commit())
        self.assertFalse(self.store.records())

    def test_reply_only_corrections_and_vague_praise_leave_both_books_alone(self):
        self.learn('昨天我们一起看完了《小岛》')
        before = self.store.records()
        for line in ('我问的是你，不是想让你再问我', '别把问题扔回来', '别动不动就给我编共同回忆',
                     '你又在编咱俩的共同回忆了', '我喜欢这样聊天', '我不喜欢这种聊法', '我喜欢这样说'):
            with self.subTest(line=line):
                turn = GrowthTurn(line, self.prefs, store=self.store)
                previous = heard('你自己的事呢？', '这是旧回答。')
                packet = messages_for(previous + [user(line)], dict(self.prefs, _growth=turn))
                if '喜欢' not in line:
                    self.assertNotIn(previous[-1], packet)
                if '编' in line:
                    self.assertIn('不要补别的往事', packet[-1]['content'])
                self.assertFalse(turn.ask or turn.proposals)
                self.assertFalse(turn.commit())
                self.assertEqual(self.store.records(), before)

    def test_different_providers_honor_scopes_followups_and_one_off_requests(self):
        feedback_text = '平时一次只说一句，聊电影时可以多说点。'
        self.learn(feedback_text)
        self.learn('聊电影的时候，别总反问我')
        self.learn('我在吐槽的时候，别急着给我建议')
        self.store = MemoryStore(self.path, codec=test_codec)
        before = self.store.records()
        self.assertEqual(len(before), 4)
        self.assertEqual({r.book for r in before}, {'habits'})
        for provider in ('qwen', 'deepseek', 'custom'):
            ordinary, _ = self.turn('晚上好', provider=provider)
            self.assertIn(voice_hint({'brief'}), ordinary)
            self.assertNotIn(voice_hint({'no_questions'}), ordinary)
            self.assertNotIn(voice_hint({'listen'}), ordinary)
            film, used = self.turn('今晚看什么电影？', provider=provider)
            self.assertNotIn(voice_hint({'brief'}), film)
            self.assertIn('多听几句', film)
            self.assertIn(voice_hint({'no_questions'}), film)
            self.assertIn('聊电影时 · 可以多说几句', used)
            self.assertNotIn(feedback_text, film)
            self.assertIn(voice_hint({'listen'}), self.turn('我有点委屈', provider=provider)[0])
        self.assertIn('多听几句', self.turn('为什么？', previous=heard('今晚看什么电影'))[0])
        self.assertNotIn('多听几句', self.turn('为什么？', previous=heard('电影原句', local_reference=True))[0])
        self.assertNotIn('多听几句', self.turn('为什么？', previous=heard('电影推荐', web_search=True))[0])
        self.assertNotIn('多听几句', self.turn('这次用一句话推荐一部电影')[0])
        self.assertIn('多听几句', self.turn('推荐一部电影')[0])
        self.assertNotIn('多听几句', self.turn('推荐一部电影', mode='off')[0])
        self.assertEqual(self.store.records(), before)

    def test_a_guess_by_invitation_neither_overrides_nor_exports_personal_feedback(self):
        feedback_text = '以后别总替别人猜心思。'
        row, = self.learn(feedback_text)
        self.assertEqual((row.book, row.key, row.state), ('habits', 'no_assumptions', 'active'))
        self.store = MemoryStore(self.path, codec=test_codec)
        hint = voice_hint({'no_assumptions'})
        for provider in ('deepseek', 'qwen', 'custom'):
            prompt, used = self.turn('她没回我消息。', provider=provider)
            self.assertIn(hint, prompt)
            self.assertNotIn(feedback_text, prompt)
            self.assertIn('少揣测我和别人的心思', used)
            for question in ('你猜她知道吗？', '你觉得她怎么想？', '我没告诉她，你猜她会发现吗？',
                             '你猜我为什么选那一部', '你觉得我为什么要选《落雪》？'):
                prompt, used = self.turn(question, provider=provider)
                self.assertNotIn(hint, prompt)
                self.assertNotIn('少揣测我和别人的心思', used)
                self.assertIn('猜一个可能', prompt)
            self.assertIn(hint, self.turn('她今天约我出门了。', provider=provider)[0])
        self.assertEqual(len(self.store.records()), 1)
        self.assertNotIn(hint, self.turn('别管刚才的话。', mode='off')[0])
        self.learn('可以猜我的心思了')
        self.assertNotIn(hint, self.turn('她没回我消息。')[0])

    def test_reinforce_reset_and_manual_reassignment_target_only_one_situation(self):
        self.learn('平时别总反问我')
        self.learn('聊电影时可以反问了')
        pending = self.learn('聊到音乐时别反问', 'review')[0]
        ordinary = voice_hint({'no_questions'})
        refined = voice_hint({'no_questions'}, refined={'no_questions'})
        self.assertIn(ordinary, self.turn('听歌吗')[0])
        self.assertNotIn(ordinary, self.turn('挑电影吧')[0])
        self.store.change(pending, 'accept')
        self.learn('聊音乐时别反问我')
        self.assertIn(refined, self.turn('唱什么歌')[0])
        self.assertNotIn(refined, self.turn('想打游戏吗')[0])
        self.assertEqual({r.key for r in self.learn('聊电影时恢复默认语气')}, {'film/no_questions'})
        self.assertIn(ordinary, self.turn('挑电影吧')[0])
        self.assertIn(refined, self.turn('唱什么歌')[0])
        row = next(r for r in self.store.records() if r.key == 'music/no_questions' and r.state == 'active')
        self.store.change(row, 'edit', edited=habit_record('game/no_questions'))
        self.assertIn(ordinary, self.turn('唱什么歌')[0])
        self.assertIn('聊游戏时', str(self.turn('打游戏吧')[1]))
        self.assertTrue(any(r.uid == row.uid and r.state == 'replaced' for r in self.store.records()))
        self.learn('恢复默认语气')
        for message in ('玩游戏吗', '听歌吗', '晚安'):
            self.assertNotIn(ordinary, self.turn(message)[0])

    def test_unattributed_praise_never_invites_a_model_to_guess_the_reason(self):
        for text in ('你刚才那样说就挺好', '你刚才很棒', '你刚才那样就好', '以后就保持这样',
                     '我喜欢你刚才那句', '以后就像刚才那样'):
            with self.subTest(text=text):
                turn = GrowthTurn(text, self.prefs, store=self.store)
                self.assertFalse(turn.ask)
                self.assertFalse(turn.proposals)

    def test_explicit_request_to_repeat_a_temporary_style_waits_for_approval(self):
        for request, follow, key in (
                ('这次只说一句', '以后就这样说吧', 'brief'),
                ('这次别用括号写动作', '这句才像八千代，以后就这样说吧', 'natural'),
                ('这次先听我说完', '就这么聊，保持这个语气', 'listen'),
                ('这次请不要反问我', '以后就像刚才那样', 'no_questions'),
                ('这次别一直顺着我', '这样就很好，以后就这样说话', 'own_opinion'),
                ('这次直接说重点', '你刚才这句挺像八千代的，以后就这样说吧', 'direct'),
                ('这次别用省略号', '刚才这样听着挺自然的。以后就像刚才一样聊吧', 'plain'),
                ('这次别报作词作曲', '以后就保持这样', 'no_credits')):
            with self.subTest(request=request):
                first = GrowthTurn(request, self.prefs, store=self.store)
                messages_for([user(request)], dict(self.prefs, _growth=first))
                self.assertEqual(first.applied[key], (key, True))
                self.assertFalse(first.proposals or first.ask or first.commit())
                second = GrowthTurn(follow, self.prefs, store=self.store)
                history = heard(request, '临时回答不能入库。') + [user(follow)]
                messages_for(history, dict(self.prefs, _growth=second))
                self.assertFalse(second.ask)
                suggestion, = second.commit()
                self.assertEqual((suggestion.key, suggestion.origin, suggestion.state, suggestion.evidence),
                                 (key, 'approval', 'pending', follow))
                self.assertNotIn('临时回答不能入库', str(self.store.records()))
                self.assertNotIn(request, str(suggestion))
                self.assertNotIn(key, [r.key for r in customizations(self.store.records())])
                self.store.change(suggestion, 'accept')
                self.assertIn(key, combined_habits(self.store.records()))
                self.assertNotIn(key, refined_habits(self.store.records()))
        before = self.store.records()
        for provider in ('qwen', 'deepseek', 'custom'):
            hint, _ = self.turn('你觉得今晚吃点什么？', provider=provider)
            self.assertIn(voice_hint({'brief'}), hint)
            self.assertNotIn('以后就这样说', hint)
        self.assertEqual(self.store.records(), before)

    def test_general_praise_cannot_infer_what_to_save_from_an_answer_or_nonchat(self):
        for previous, follow in (
                (heard('我喜欢吃松饼', '这次只说一句'), '以后就这样说'),
                (heard('这次只说一句', web_search=True), '以后就这样说'),
                (heard('这次只说一句', local_reference=True), '以后就这样说'),
                (heard('这次只说一句，别总反问我'), '以后就这样说'),
                (heard('这次别反问我今天看了什么'), '以后就这样说'),
                (heard('这次只说一句') + heard('晚上好'), '以后就这样说'),
                (heard('这次只说一句'), '挺好'),
                (heard('这次只说一句'), '以后就这样说吗？'),
                (heard('这次只说一句'), '以后就这样说才怪'),
                (heard('这次只说一句'), '以后就这样说，别记下来'),
                (heard('今天好累', '这次先听我说完'), '你刚才这句挺像八千代的，以后就这样说吧'),
                (heard('这次只说一句'), '你刚才这句挺像八千代的'),
                (heard('这次只说一句'), '这才像你嘛'),
                (heard('我喜欢听歌', '这次只说一句'), '这句才像八千代，以后就这样说吧'),
                ([], '就这么聊，保持这个语气')):
            with self.subTest(follow=follow, previous=previous):
                turn = GrowthTurn(follow, self.prefs, store=self.store)
                messages_for(previous + [user(follow)], dict(self.prefs, _growth=turn))
                self.assertFalse(turn.ask or turn.proposals)
        self.assertFalse(self.store.records())

    def test_explicit_approval_can_relax_an_earlier_instruction_in_one_situation(self):
        self.learn('别总反问我，平时一次只说一句')
        question_cue = voice_hint({'no_questions'})
        shorter = voice_hint({'brief'})
        for text, key in (('我喜欢你聊电影时偶尔也问我', 'film/no_questions'),
                          ('我喜欢你听音乐时多说几句', 'music/brief')):
            row, = self.learn(text)
            self.assertEqual((row.key, row.origin, row.enabled, row.state), (key, 'approval', False, 'active'))
        film = self.turn('你最喜欢什么电影？')[0]
        self.assertNotIn(question_cue, film)
        self.assertIn(shorter, film)
        music = self.turn('推荐一首歌')[0]
        self.assertIn(question_cue, music)
        self.assertIn('多听几句', music)
        self.assertNotIn(shorter, music)
        common = self.turn('午饭想吃什么？')[0]
        self.assertIn(question_cue, common)
        self.assertIn(shorter, common)
        self.learn('我挺喜欢你反问我的')
        self.assertNotIn(question_cue, self.turn('午饭想吃什么？')[0])
        self.assertIn(shorter, self.turn('午饭想吃什么？')[0])

    def test_selecting_a_situation_for_approval_is_not_negative_feedback(self):
        praise = self.learn('我喜欢你上班时说话很自然')[0]
        self.assertEqual((praise.key, praise.state), ('?/natural', 'pending'))
        self.store.change(praise, 'accept', edited=habit_record('film/natural'))
        chosen, = self.store.records()
        self.assertEqual((chosen.key, chosen.origin), ('film/natural', 'approval'))
        self.assertFalse(refined_habits([chosen]))
        self.store.change(chosen, 'edit', edited=habit_record('game/natural'))
        self.assertFalse(refined_habits(self.store.records()))

    def test_praise_does_not_escalate_a_reminder_or_overwrite_correction_evidence(self):
        self.learn('我挺喜欢你有自己的想法')
        self.learn('我挺喜欢你有自己的想法')
        self.assertNotIn('own_opinion', refined_habits(self.store.records()))
        self.assertNotIn('own_opinion', {r.key for r in customizations(self.store.records())})
        pending = self.learn('你刚才没写动作描写，这样挺好')[0]
        self.store.change(pending, 'accept')
        self.assertNotIn('natural', refined_habits(self.store.records()))
        self.learn('我喜欢你这样回答，不啰嗦也不会每句都反问')
        self.learn('我喜欢你这样回答，不啰嗦也不会每句都反问')
        self.assertNotIn('brief', refined_habits(self.store.records()))
        self.learn('以后一次只说一句')
        self.assertNotIn('brief', refined_habits(self.store.records()))
        self.learn('以后简短一点')
        self.assertIn('brief', refined_habits(self.store.records()))
        before = self.store.records()
        self.assertFalse(self.learn('我喜欢你这样回答，不啰嗦也不会每句都反问'))
        self.assertEqual(before, self.store.records())
        self.assertNotIn('我喜欢你这样回答', self.turn('今天好了吗')[0])

    def test_unknown_situation_requires_a_choice_before_adoption(self):
        general = self.learn('平时别总反问我')[0]
        pending = self.learn('上班的时候，可以反问了')[0]
        second = self.learn('出差的时候，可以反问了')[0]
        self.assertNotEqual(pending.evidence, second.evidence)
        self.assertEqual(pending.state, 'pending')
        self.assertIn(general, self.store.records())
        self.assertNotIn(pending, customizations(self.store.records()))
        with self.assertRaises(ValueError):
            self.store.change(pending, 'accept')
        self.assertEqual(len(self.store.records()), 3)
        self.assertIn(voice_hint({'no_questions'}), self.turn('推荐一部电影')[0])
        self.store.change(pending, 'accept', edited=habit_record('film/no_questions', False))
        self.assertNotIn(voice_hint({'no_questions'}), self.turn('推荐一部电影')[0])
        self.assertIn(voice_hint({'no_questions'}), self.turn('听什么歌')[0])
        self.assertIn(second, self.store.records())
        with self.assertRaises(ValueError):
            habit_record('?/brief')

    def test_model_cannot_choose_its_own_scope_or_activate_it(self):
        text = '聊音乐时，你能不能别总问到最后'
        for value in ('no_questions', 'film/no_questions', 'new-key'):
            turn = GrowthTurn(text, self.prefs, store=self.store)
            self.assertTrue(turn.ask)
            data = json.dumps({'kind': 'habit', 'key': value, 'quote': '你能不能别总问到最后'}, ensure_ascii=False)
            self.assertEqual(turn.receive('嗯。\n<yachiyo_note>' + data + '</yachiyo_note>'), '嗯。')
            if value == 'no_questions':
                self.assertEqual([(p.key, p.state) for p in turn.proposals], [('music/no_questions', 'pending')])
                self.assertIn('聊音乐时', turn.proposals[0].evidence)
            else:
                self.assertFalse(turn.proposals)

    def test_only_selected_scoped_identifiers_reach_baseline_and_preview(self):
        self.learn('平时一次只说一句，聊电影时可以多说点。')
        self.learn('我向你诉苦时不用一直讲道理')
        self.learn('聊电影时别老反问我')
        rows = self.store.records()
        keys = {'brief', 'film/brief', 'film/no_questions'}
        self.assertTrue(keys.issubset({r.key for r in customizations(rows)}))
        with patch('app.ai_baseline.author_workspace', return_value=True):
            proposed = candidate_baseline(rows, keys)
        self.assertEqual(proposed['disabled'], ['film/brief'])
        self.assertIn('film/no_questions', proposed['habits'])
        self.assertNotIn('vent/listen', str(proposed))
        self.assertNotIn('聊电影时', json.dumps(proposed, ensure_ascii=False))
        self.assertIn('聊电影时 · 可以多说几句', setting_lines(proposed))
        profile = Preview(proposed, ()).preferences({'provider': 'custom', 'model': 'test', 'api_key': '',
                                                     'endpoint': 'https://example.test/chat'})
        self.assertIn('多听几句', messages_for([user('推荐一部电影')], profile)[-1]['content'])
        self.assertIn(voice_hint({'brief'}), messages_for([user('早上好')], profile)[-1]['content'])
        self.assertNotIn('brief', combined_habits([], base=proposed, scopes=('film',)))
        self.assertIn('brief', combined_habits([habit_record('brief')], base=proposed, scopes=('film',)))
        self.assertNotIn('brief', baseline()['habits'])
        for broken in (['brief'], ['film/no_questions'], ['film/private'], ['unknown/brief'],
                       ['film/brief', 'film/brief'], [{'text': '私人资料'}], 'film/brief'):
            with self.assertRaises(ValueError):
                validated_baseline(dict(proposed, disabled=broken))
        with self.assertRaises(ValueError):
            habit_record('alex/brief')
