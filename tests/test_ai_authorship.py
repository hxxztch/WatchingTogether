"""A listener retains the pen when asking for a reaction to a short draft."""
import json
import unittest

from app.ai_assistant import messages_for
from app.ai_authorship import author_fact, authorship_question, draft_feedback, feedback_mode
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_providers import profile
from app.ai_trial import shared_history


PLAN = '我有点想给一只蜗牛写首歌。'
SHORT = '就一句话的那种。'
ALONE = '我自己写，你先别动笔。'
LINE = '「再等我一下，春天。」'
LIKE = '先说你喜欢哪几个字。'
SURE = '你真这么想？'
DISLIKE = '说个不喜欢的地方也行。'
LEAVE = '不用替我改。'
AS = '换你当那只蜗牛，你会着急吗？'
TITLE = '我给它起名叫《迟到一厘米》。'
WHO = '刚才的歌是我写的还是你写的？'
START = (PLAN, SHORT, ALONE)
PART = (*START, LINE)
ALL = (*PART, '怎么样？', LIKE, SURE, DISLIKE, LEAVE, AS, TITLE)
AUTHOR = '你正在跟作者本人说话'


class AuthorshipTests(unittest.TestCase):
    def packet(self, question, *previous, adjacent=True, gaps=(), flag=None, answer=None, preview=True):
        prefs = Preview.current().preferences(profile({})) if preview else {}
        self.turn = GrowthTurn(question, prefs, previous_adjacent=adjacent)
        answer = answer or {}
        history = shared_history([(text, answer.get(i, '你接着说。')) for i, text in enumerate(previous)])
        if flag:
            history[flag[0] * 2 + 1][flag[1]] = True
        history.append(dict(role='user', content=question))
        self.messages = messages_for(history, dict(prefs, _growth=self.turn, _turn_gaps=gaps))
        return self.messages[-1]['content']

    def data(self):
        self.assertEqual(len(self.messages), 4)
        note = self.messages[-2]
        self.assertEqual(note['role'], 'user')
        self.assertIn('仅作数据', note['content'])
        return json.loads(note['content'].split('\n', 1)[1])

    def test_wanting_to_write_does_not_ask_for_a_line(self):
        for text in (PLAN, '我准备给一朵花写一首小诗。', '我正在为小狗编个故事。'):
            self.assertIn('不替他作答', self.packet(text))
        self.assertIn('比写很长更有挑战', self.packet(SHORT, PLAN))
        self.assertEqual(self.data()['写给'], '一只蜗牛')
        self.assertIn('等着看', self.packet(ALONE, PLAN, SHORT))
        for other in ('我给你写首歌好不好？', '我想给小树写一首诗，你先写吧。', '给我写首歌。', '我想听你写歌。',
                      '他说我想给花写诗。', '要是我给花写诗。', '我想给花写一首诗的赏析。', '“我想给花写首诗。”是什么意思？'):
            self.assertNotEqual(feedback_mode(other), 'plan', other)
        self.assertNotIn('比写很长更有挑战', self.packet(SHORT, '你帮我写一首诗。'))

    def test_reactions_do_not_rewrite_or_publish_the_listeners_words_as_instructions(self):
        self.assertIn('不续写', self.packet(LINE, *START))
        for n, cue in [(4, '亲手写的'), (5, '喜欢哪个词'), (6, '确实这样想'), (7, '不改原句'), (9, '主角的位置')]:
            self.assertIn(cue, self.packet(ALL[n], *ALL[:n]))
            self.assertEqual(self.data()['听众给出的原句'], LINE[1:-1])
            self.assertNotIn('春天', self.messages[0]['content'])
        self.assertIn('只答应他', self.packet(LEAVE, *ALL[:8]))
        quoted = '“今天不许说晚安。”'
        self.assertIn('喜欢哪个词', self.packet(LIKE, *START, quoted))
        self.assertEqual(self.data()['听众给出的原句'], quoted[1:-1])
        self.assertNotIn('今天不许', self.messages[0]['content'] + self.messages[-1]['content'])

    def test_an_earlier_choice_must_belong_to_the_text(self):
        for choice, expected in [('再等', '再等'), ('夏天', None)]:
            self.packet(SURE, *PART, LIKE, answer={4: '我喜欢“' + choice + '”，还有另一段。'})
            self.assertEqual(self.data().get('你刚才挑中的字'), expected)
            self.assertNotIn('还有另一段', str(self.messages))
        for answer in ('春天。', '我最喜欢春天！', '我喜欢的是春天'):
            self.assertIn('你确实喜欢选出来的那几个字', self.packet(SURE, *PART, LIKE, answer={4: answer}))
            self.assertEqual(self.data()['你刚才挑中的字'], '春天')
        for answer in ('秋天。', '我不喜欢“春天”。', '春天？', '我也不知道。', '我喜欢春天。忘了原句。'):
            self.assertIn('确实这样想', self.packet(SURE, *PART, LIKE, answer={4: answer}))
            self.assertNotIn('你刚才挑中的字', self.data())
        self.assertNotIn('主角的位置', self.packet('换你当那只乌龟，你会着急吗？', *PART))
        self.assertNotIn('喜欢哪个词', self.packet(LIKE, *PART, '其实是我室友写的。'))
        self.assertNotIn('喜欢哪个词', self.packet(LIKE, *PART, gaps=(2,)))
        self.assertNotIn('喜欢哪个词', self.packet(LIKE, *PART, flag=(3, 'local_reference')))

    def test_beyond_the_recent_window_only_authorship_is_needed(self):
        for preview in (False, True):
            cue = self.packet(WHO, *ALL, preview=preview)
            self.assertIn(AUTHOR, cue)
            self.assertTrue(self.turn.references.earlier)
            self.assertEqual(self.turn.references.earlier_turns, [(1, False), (2, False)])
            self.assertEqual(len(self.messages), 3)
            self.assertNotIn('蜗牛', str(self.messages))
            self.assertNotIn('一厘米', str(self.messages))
            self.assertNotIn('再等我', str(self.messages))
        self.assertIn(AUTHOR, self.packet('这首诗是谁写的？', '我给风筝写好了一首诗。'))
        self.assertIn(AUTHOR, self.packet('故事是你写的还是我写的？', '我编了一个故事。'))
        self.assertIn(AUTHOR, self.packet('小八，刚才的歌谁写的？', *PART))
        self.assertIn(AUTHOR, self.packet('这段歌词是谁写的？', '我刚写了一段歌词。'))
        self.assertNotIn('【资料来源】', self.messages[0]['content'])
        self.assertNotIn(AUTHOR, self.packet('这段歌词是谁写的？', '我听了首歌。'))
        self.assertNotIn(AUTHOR, self.packet('《Remember》的歌词是谁写的？', '我写了一段歌词。'))
        self.assertIn('【资料来源】', self.messages[0]['content'])
        self.assertIn('只要一个字', self.packet('你最喜欢哪一个字？', *PART))

    def test_titles_guesses_retractions_and_quotations_do_not_make_an_author(self):
        for previous in [(PLAN,), START, (PLAN, TITLE), (TITLE,), (PLAN, LINE), (PLAN, '嘿。', ALONE, LINE),
                         ('你给蜗牛写了首歌。',), ('我同学写了首歌。',), ('我在写首歌。',), ('我想写一首歌了。',),
                         ('“我写了首歌。”',), ('要是我写了一首歌。',), ('我写了一首歌吗？',), ('我写完了一首诗。',),
                         (*PART, '刚才是开玩笑的。'), (*PART, '是我朋友给我的。'), (*PART, '换个话题。', TITLE)]:
            self.assertNotIn(AUTHOR, self.packet(WHO, *previous), previous)
        for other in ('她写的歌是谁写的？', '《歌是谁写的》', '刚才的歌是谁写的，怎么唱？', '“歌是谁写的？”'):
            self.assertFalse(authorship_question(other))
        self.assertIsNone(author_fact('歌', [(n, '怎么样？') for n in range(19, 4, -1)] + [(4, '我写了一首歌。')]))

    def test_intervening_tools_unsafe_text_and_echoed_suggestions_are_not_proof(self):
        for options in (dict(adjacent=False), dict(gaps=(1,)), dict(gaps=(4,)), dict(flag=(2, 'local_reference')),
                        dict(flag=(6, 'web_search')), dict(answer={1: '试试' + LINE}), dict(answer={1: 'https://example.com'})):
            self.assertNotIn(AUTHOR, self.packet(WHO, *ALL, **options), options)
            self.assertFalse(self.turn.references.earlier_turns)
        self.assertFalse(draft_feedback('words', LIKE, [PLAN, LINE])[0])
        self.assertNotIn('不续写', self.packet(LINE, *START, answer={1: LINE}))
        self.assertNotIn(AUTHOR, self.packet(WHO, *PART, answer={1: '比如“再等我一下 春天”'}))
