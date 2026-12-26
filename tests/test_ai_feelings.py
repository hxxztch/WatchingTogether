"""A listener's own statement outranks guesses from friends or the assistant."""
import unittest

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_feelings import feeling_turn
from app.ai_growth import GrowthTurn
from app.ai_persona import brief_contact
from app.ai_providers import profile
from app.ai_story import close_story_question
from app.ai_trial import shared_history


CHANGE = '我排练了好几天，结果今天演出取消了。'
PAUSE = '别急着安慰我，我还没说完。'
THEY = '大家都以为我很难过。'
MINE = '其实我松了口气。'
WORRY = '一直都很怕上台。'
CHECK = '你觉得我是在失望吗？'
HER = '那你呢，你也有过上台前紧张的时候吗？'
WHO = '你当时跟谁说了？'
WHY = '你当时最担心什么？'
GUESS = '原来你是因为评委不喜欢你。'
FRIENDS = ('刚跟朋友聊了一会儿。', '她说她有点难过。', '我倒还挺开心的。', '我们说的根本不是同一件事。')
TICKETS = ('我拿到了想看的演出票。', '她没能买到。')
SAD = '刚才说难过的是谁？'
ME = '那我呢？'
REPLY = '怎么跟她说才好啊？'


class FeelingsTests(unittest.TestCase):
    def packet(self, question, *previous, adjacent=True, gaps=(), tool=None, answer=GUESS, preview=True):
        prefs = Preview.current().preferences(profile({})) if preview else {}
        self.turn = GrowthTurn(question, prefs, previous_adjacent=adjacent)
        history = shared_history([(q, answer) for q in previous])
        if tool:
            history[1][tool] = True
        history.append(dict(role='user', content=question))
        self.messages = messages_for(history, dict(prefs, _growth=self.turn, _turn_gaps=gaps))
        return self.messages[-1]['content']

    def test_cancellation_and_change_of_address_do_not_supply_a_feeling(self):
        for text in (CHANGE, '准备了一个星期的辩论赛，临时取消了。', '今天的节目被临时撤了。'):
            with self.subTest(text=text):
                cue = self.packet(text, '我有一件事想跟你说。')
                self.assertIn('突然', cue)
                self.assertNotIn('评委', str(self.messages))
                self.assertNotIn('难过', cue)
                self.assertNotIn('松了口气', cue)
                self.assertNotIn('登台前也会紧张', self.turn.references.knowledge)
        for text in ('我下个月要搬家了。', '下周我就要转学了。', '我快毕业了！'):
            self.assertIn('心情', self.packet(text))
            self.assertNotIn('问他', feeling_turn(text, [], can_ask=False))
            self.assertNotIn('问他', feeling_turn(text, [PAUSE]))
        for other in ('我爸下个月要搬家了。', '你要搬家了吗？', '如果我下个月要搬家了。', '他们说“节目取消了”。',
                      '演出取消了？', '活动没有取消。', '演出取消了，我怎么办？', '演出取消了这句话怎么翻译？'):
            self.assertFalse(feeling_turn(other, []), other)

    def test_the_view_of_the_group_is_not_a_statement_of_the_listeners_mood(self):
        for text in (THEY, '大家都觉得我应该很开心。', '同学都觉得我特别失望。', '他们以为我会生气。'):
            cue = self.packet(text, CHANGE, PAUSE)
            self.assertIn('说一声你在听', cue)
            self.assertNotIn('评委', str(self.messages))
            self.assertNotIn('他在问自己刚才的心情', self.packet(CHECK, text))
        cue = self.packet(MINE, PAUSE, THEY)
        self.assertIn('松了口气的是他', cue)
        self.assertNotIn('难过', str(self.messages))
        self.assertNotIn('评委', str(self.messages))
        self.assertFalse(self.turn.ask or self.turn.proposals or self.turn.references.earlier_turns)

    def test_the_same_feeling_can_be_stated_denied_quoted_or_ambiguous(self):
        self.assertIn('最舍不得什么', self.packet('其实我有点舍不得。', '大家都觉得我应该很开心。'))
        self.assertNotIn('最舍不得什么', self.packet('我有点舍不得。', PAUSE))
        first, second = '我没有不开心。', '也没觉得轻松。'
        self.assertIn('他亲口说没有', self.packet(first))
        self.assertIn('你愿意等他讲完', self.packet(second, first))
        self.assertIn('说不清楚', self.packet('就是有点说不上来。', first, second))
        self.assertNotIn('说不清楚也没关系', self.packet('就是有点说不上来。', '这个字读什么？'))
        for text in ('其实我松了口气吗？', '她说“其实我松了口气”。', '如果我松了口气。', '其实我想听你讲。',
                     '我不想说了。', '你觉得我有点舍不得吗？', '我不想听我舍不得这首歌。', '《其实我松了口气》'):
            self.assertFalse(feeling_turn(text, [THEY]), text)
            self.assertNotIn('他在问自己刚才的心情', self.packet(CHECK, text))

    def test_only_the_second_speaker_can_correct_a_guess_in_one_turn(self):
        for text in ('他们都以为我很难过，但我松了口气。', '大家以为我会难过其实我松了一口气',
                     '他们以为我很失望。我反倒松了口气。'):
            with self.subTest(text=text):
                self.assertIn('松了口气的是他', self.packet(text))
                self.assertIn('他在问自己刚才的心情', self.packet(CHECK, text))
                self.assertIn('"刚才的心情": "自己松了口气"', self.messages[-2]['content'])
        for text in ('大家觉得我很难过，其实是她松了口气。', '她以为我开心，我没有。', '其实朋友觉得我紧张。',
                     '大家以为我高兴，但我不知道。', '大家都以为我很难过，她说“我松了口气”。'):
            self.assertFalse(feeling_turn(text, [THEY]), text)
            self.assertNotIn('他在问自己刚才的心情', self.packet(CHECK, text))

    def test_a_nod_does_not_always_mean_please_continue(self):
        for prior in ('先陪我待一会儿吧。', '可以安静陪我一会儿吗？', '就是有点说不上来。', WORRY):
            self.assertIn('只说你在', self.packet('嗯。', prior), prior)
        for prior in ('让我一个人静静。', '你说，我听。', '我朋友想让我陪她一会儿。', '说完了吗？',
                      '她说“先陪我待一会儿吧”。', '我还想听你讲海边的事。'):
            self.assertNotIn('只说你在', self.packet('嗯。', prior), prior)
        self.assertNotIn('只说你在', self.packet('嗯？', '先陪我待一会儿吧。'))
        self.assertNotIn('只说你在', self.packet('嗯。', '先陪我待一会儿吧。', adjacent=False))
        self.assertIn('问他有什么好事', self.packet('我有点高兴。'))
        self.assertIn('直说你替他开心', self.packet('这回我真的有点高兴了。', '下周还可以再演一次。'))
        self.assertIn('直说你替他开心', self.packet('我有点高兴。', PAUSE))
        self.assertIn('问他有什么好事', self.packet('我有点高兴。', PAUSE, '你也可以问我问题。'))

    def test_thanks_and_goodbye_must_be_the_whole_turn(self):
        for q in ('谢谢你。', '今天谢谢小八了。'):
            self.assertIn('说一声不用客气', self.packet(q), q)
        for q in ('谢谢你听我说了这么久。', '今天陪我说话，谢谢你啦。', '谢谢你今天听我说完。', '谢谢小八陪我聊天。'):
            self.assertIn('听他说话', self.packet(q), q)
        for q in ('我现在得走啦。', '那我先走了。', '我先下线了。', '回头见。'):
            self.assertIn('愉快地道个别', self.packet(q), q)
        for q in ('等会儿回来。', '待会儿回来。', '等我吃完再来找你。'):
            self.assertIn('暂时离开', self.packet(q), q)
        for q in ('我真是谢谢你了。', '谢谢你啊，你可真会安慰。', '谢谢你听我说完。你觉得呢？',
                  '她说明天见。', '她走了。', '我还没说完，她就走了。', '我先走了可以吗？',
                  '她说“等会儿回来”。', '我等会儿回来吗？', '《谢谢你》', '我刚回来。'):
            self.assertFalse(any(word in brief_contact(q) for word in ('道个别', '不用客气', '听他说话', '暂时离开')), q)

    def test_slow_questions_are_not_an_invitation_to_ask_another(self):
        for q in ('别一下子问这么多。', '别一口气问我那么多。', '不要连续问我好几个问题。'):
            self.assertIn('先不问了', self.packet(q, '这回我真的有点高兴了。'), q)
            self.assertFalse(self.turn.ask or self.turn.proposals)
        for q in ('她跟我说“别一下子问这么多”。', '别一下子问我这么多题的答案。', '你可以问我几个问题。'):
            self.assertNotIn('先不问了', self.packet(q), q)
        self.assertIn('还有机会', self.packet('下周还可以再演一次。'))
        self.assertNotIn('还有机会', self.packet('下周还可以再演一次吗？'))

    def test_each_person_supplies_their_own_feeling_regardless_of_tickets(self):
        self.assertIn('朋友心情有点低落', self.packet(FRIENDS[1], FRIENDS[0]))
        self.assertIn('说的是两件不同的事', self.packet(FRIENDS[3], *FRIENDS[:3]))
        self.assertIn('自己买到了票', self.packet(TICKETS[0]))
        self.assertIn('那个人没能买到票', self.packet(TICKETS[1], TICKETS[0]))
        reverse = ('我朋友抢到了想看的电影票。', '我没抢到。')
        self.assertIn('他自己没买到票', self.packet(reverse[1], reverse[0]))
        for results in ((), TICKETS, reverse):
            prior = FRIENDS + results
            with self.subTest(results=results):
                self.assertIn('他的朋友难过', self.packet(SAD, *prior, answer='你多难过啊。'))
                self.assertNotIn('你多难过啊', str(self.messages))
                self.assertIn('他在问自己刚才的心情', self.packet(ME, *prior, SAD))
                self.assertIn('"刚才的心情": "自己挺开心"', self.messages[-2]['content'])
                self.assertNotIn('挺开心', self.messages[-1]['content'])
                self.assertIn('他在问自己朋友刚才的心情', self.packet('那她呢？', *prior, SAD))
                self.assertIn('"朋友刚才的心情": "朋友有点难过"', self.messages[-2]['content'])
                self.assertNotIn('自己挺开心', str(self.messages))
                self.assertFalse(self.turn.ask or self.turn.proposals or self.turn.references.earlier_turns)
        pair = ('我朋友很开心。', '我有点难过。')
        for prior in (pair, pair[::-1]):
            for ask in (SAD, '刚才谁说自己难过了？'):
                self.assertIn('他在问难过的是谁', self.packet(ask, *prior))
                self.assertIn('"刚才的心情": "自己有点难过"', self.messages[-2]['content'])
                self.assertNotIn('朋友很开心', str(self.messages))
            self.assertIn('他在问自己朋友刚才的心情', self.packet('那我朋友呢？', *prior, SAD))
            self.assertIn('"朋友刚才的心情": "朋友很开心"', self.messages[-2]['content'])
            self.assertNotIn('自己有点难过', str(self.messages))

    def test_the_other_person_must_be_identifiable_and_advice_must_be_requested(self):
        prior = FRIENDS + TICKETS
        self.assertIn('问问她愿不愿意聊聊', self.packet(REPLY, *prior, SAD, ME))
        self.assertIn('问问她愿不愿意聊聊', self.packet(REPLY, *prior))
        self.assertNotIn('愿不愿意聊聊', self.packet('怎么跟他说才好？', *prior))
        self.assertNotIn('愿不愿意聊聊', self.packet(REPLY, *FRIENDS, SAD, ME))
        self.assertNotIn('愿不愿意聊聊', self.packet(REPLY, *FRIENDS, '我朋友拿到了票。', '我没买到。'))
        self.assertNotIn('愿不愿意聊聊', self.packet('暂时不用给建议，先让我自己想想。', *prior))
        self.assertFalse(feeling_turn(REPLY, prior + (ME,)))
        self.assertFalse(feeling_turn(REPLY, prior + (SAD, '那他呢？')))
        self.assertFalse(feeling_turn(ME, prior + ('说失望的是谁？',)))
        for role in ('我们同学特别开心。', '她说她很难过。', '我朋友问我是不是很难过。', '我朋友说“我有点难过”。',
                     '我朋友说我朋友很难过。', '朋友说朋友很难过。', '她说他很难过。'):
            self.assertNotIn('他的朋友难过', self.packet(SAD, role, '我倒是开心。'))
        for earlier in (TICKETS, FRIENDS[1:], ('我有点难过。', '我朋友也很难过。'),
                        prior + ('我刚才骗你的。',), prior + ('换个话题。',), FRIENDS + (TICKETS[0], '他没有买到。')):
            self.assertFalse(feeling_turn(SAD, earlier), earlier)
        self.assertFalse(feeling_turn(ME, prior))
        self.assertFalse(feeling_turn('那他呢？', prior + (SAD,)))
        for options in ({'adjacent': False}, {'tool': 'web_search'}, {'tool': 'local_reference'},
                        *({'gaps': (gap,)} for gap in range(1, len(prior) + 1))):
            self.assertNotIn('他的朋友难过', self.packet(SAD, *prior, **options))
            self.assertNotIn('愿不愿意聊聊', self.packet(REPLY, *prior, SAD, ME, **options))

    def test_a_check_of_what_i_said_uses_the_latest_explicit_statement(self):
        for preview in (True, False):
            for history in ((MINE,), (THEY, MINE, WORRY), (MINE, WORRY, '嗯。')):
                cue = self.packet(CHECK, *history, preview=preview)
                self.assertIn('他在问自己刚才的心情', cue)
                self.assertIn('"刚才的心情": "自己松了口气"', self.messages[-2]['content'])
                self.assertNotIn('松了口气', cue)
                self.assertNotIn('评委', str(self.messages))
                self.assertFalse(self.turn.ask or self.turn.proposals or self.turn.references.earlier_turns)
        later = self.packet(CHECK, MINE, '但其实我有点失望。')
        self.assertIn('他在问自己刚才的心情', later)
        self.assertIn('"刚才的心情": "自己有点失望"', self.messages[-2]['content'])
        self.assertNotIn('松了口气', str(self.messages))
        for prior in ((THEY,), ('我没有失望。',), ('朋友说“其实我松了口气”。',), (MINE, '算了。', '嗯。'),
                      (MINE, '嗯。', '嗯。'), (MINE, '刚才是骗你的。'), (MINE, '我应该怎么办？')):
            self.assertNotIn('他在问自己刚才的心情', self.packet(CHECK, *prior))
        for options in ({'adjacent': False}, {'gaps': (1,)}, {'gaps': (2,)}, {'gaps': (3,)},
                        {'tool': 'web_search'}, {'tool': 'local_reference'}):
            self.assertNotIn('他在问自己刚才的心情', self.packet(CHECK, MINE, WORRY, '嗯。', **options))

    def test_a_new_question_can_turn_to_her_own_stage_moment(self):
        self.assertIn('他告诉你自己怕上台', self.packet(WORRY, THEY, MINE))
        self.assertIn('自己怕当众说话', self.packet('因为我一直很怕当着那么多人的面说话。', MINE))
        self.assertNotIn('他告诉你自己怕', self.packet(WORRY, THEY))
        self.assertNotIn('他告诉你自己怕', self.packet('她一直都很怕上台。', MINE))
        for question in (HER, '你也会在登台前紧张吗？', '登台前你也会紧张吗？', '那你会怯场吗？', '那你呢？你会怯场吗？'):
            self.assertIn('一起登台', self.packet(question, WORRY))
            self.assertIn('登台前也会紧张', self.turn.references.knowledge)
        for question, prior, fact in ((WHO, (HER,), '彩叶'), (WHY, (HER,), '玩得不尽兴'),
                                      ('跟谁说的？', (HER,), '彩叶'), ('当时你为什么紧张？', (HER,), '玩得不尽兴'),
                                      (WHY, (HER, WHO), '玩得不尽兴'), (WHO, (HER, WHY), '彩叶')):
            cue = self.packet(question, *prior, answer='我告诉了站在幕布后面的同学。')
            self.assertIn(fact, cue)
            self.assertNotIn('幕布', str(self.messages))
            self.assertIn('登台前也会紧张', self.turn.references.knowledge)
        for earlier in ((WORRY,), ('我上台前也很紧张。',), ('她说“你也会怯场吗？”',), (HER, '我说的是我同桌。')):
            self.assertFalse(close_story_question(WHO, earlier))
            self.assertNotIn('问的是你当时跟谁说的', self.packet(WHO, *earlier))
        for options in ({'adjacent': False}, {'gaps': (1,)}, {'tool': 'web_search'}, {'tool': 'local_reference'}):
            self.assertNotIn('问的是你当时跟谁说的', self.packet(WHO, HER, **options))
