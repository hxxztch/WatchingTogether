"""The audience's request at the credits is not a command to control playback."""
import json
import unittest

from app.ai_assistant import messages_for
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_providers import profile
from app.ai_trial import shared_history


INVITE = '小八，这次换我约你啦，周六晚上七点陪我看《纸船邮局》好不好？'
LIMIT = '先说好只看一集噢，到片尾你可得拦着我。'
REVERSE = '这次换我负责，到片尾我来拦着你。'
SHIFT = '呀，我周六有课，咱们把《纸船邮局》改到星期天晚上吧，还是七点。'
OTHER = '我同桌周六也约我看《纸船邮局》，他想一口气看完。'
PREVIEW = '他先看了预告，我是先听了片尾曲。'
INTRO = ((INVITE, '周六晚上七点，好呀。'), (LIMIT, '明明是你来拦我。'), (SHIFT, '好呀，那就星期天晚上七点。'))
SUMMARY = '我们之前约好看哪部动画，后来改到哪天，一次只看几集来着？'
WHO = '片尾谁拦着谁？'
PAST = '我们之前说好，到了片尾谁拦谁来着？'
SWAP = '改一下，还是你拦着我吧。'
RELEASE = '我改主意啦，别拦我了。'
AGAIN = '你还要拦我吗？'
ACK = '你说的是河狸在搭积木。'
HER_JOB = '由你来提醒听众'
MY_JOB = '由听众来提醒你'


def aside(n):
    return [('我在本子上画了第%d只小兔子。' % (i + 1), ACK) for i in range(n)]


class Exchange(unittest.TestCase):
    def cue(self, question, *previous, preview=True, adjacent=True, gaps=(), flag=None, provider='deepseek'):
        prefs = profile({}, provider)
        if preview:
            prefs = Preview.current().preferences(prefs)
        self.growth = GrowthTurn(question, prefs, previous_adjacent=adjacent)
        rows = [v if isinstance(v, tuple) else (v, ACK) for v in previous]
        history = shared_history(rows)
        if flag:
            history[2 * flag[0] + 1][flag[1]] = True
        history.append(dict(role='user', content=question))
        original = [dict(r) for r in history]
        self.packet = messages_for(history, dict(prefs, _turn_gaps=gaps, _growth=self.growth))
        self.refs = self.growth.references
        self.assertEqual(history, original)
        return self.packet[-1]['content'].partition('\n')[2]

    def precise(self, data=None):
        self.assertEqual(len(self.packet), 4 if data else 3)
        self.assertNotIn(ACK, str(self.packet))
        self.assertFalse(self.growth.ask or self.growth.proposals)
        if data:
            self.assertEqual(self.packet[-2]['role'], 'user')
            head, raw = self.packet[-2]['content'].split('\n', 1)
            self.assertIn('数据', head)
            self.assertEqual(json.loads(raw), data)

    def no_role(self, question, *prior, **kwargs):
        cue = self.cue(question, *prior, **kwargs)
        for term in (HER_JOB, MY_JOB, '已经撤回了提醒'):
            self.assertNotIn(term, cue)


class DirectionAtCredits(Exchange):
    def test_the_two_sides_of_the_same_promise(self):
        for line, expected, opposite in ((LIMIT, HER_JOB, MY_JOB), (REVERSE, MY_JOB, HER_JOB)):
            for q in (WHO, '那到片尾该谁提醒谁？', '到片尾是我拦你吗？', '这次谁拦谁来着？',
                      '说好了是我提醒你停下，还是你提醒我？'):
                for preview in (True, False):
                    cue = self.cue(q, INVITE, (line, '片尾还是我自己提醒我自己吧。'), preview=preview)
                    self.assertIn(expected, cue, (q, line))
                    self.assertNotIn(opposite, cue)
                    self.precise()
                    self.assertFalse(self.refs.earlier_turns)

    def test_roles_at_the_credits_are_not_control_actions(self):
        for line, expected in ((LIMIT, '你来喊停'), (REVERSE, '他来喊停'),
                               ('到了片尾提醒我别点下一集。', '你来喊停'), ('到片尾我提醒你停下。', '他来喊停')):
            cue = self.cue(line, INVITE)
            self.assertIn(expected, cue)
            self.assertIn('只在对话里', cue)
            self.assertFalse(self.growth.proposals)
        for unrelated in ('片尾女主拦着我。', '同学说“到片尾我来拦着你”。', '片尾自动暂停能设置吗？',
                          '电影里到片尾我来拦着你。', '我没有说到片尾你来拦着我。', '把片尾曲设置成闹钟。'):
            self.assertNotIn('来喊停', self.cue(unrelated, INVITE))

    def test_a_change_of_mind_does_not_force_another_episode(self):
        chain = ('咱们今天只看两集。', REVERSE, WHO, '真看到最精彩的地方，你会舍得关吗？', '我就知道。')
        self.assertIn('你来喊停', self.cue(SWAP, *chain))
        self.assertIn(HER_JOB, self.cue('这次谁拦谁来着？', *chain, SWAP))
        self.assertIn('已经撤回了提醒', self.cue(AGAIN, *chain, SWAP, WHO, RELEASE))
        self.assertIn('已经撤回了提醒', self.cue(WHO, LIMIT, RELEASE))
        self.assertIn(MY_JOB, self.cue(WHO, LIMIT, RELEASE, REVERSE))
        self.no_role(AGAIN, '我在赶末班车。')
        self.no_role(AGAIN, LIMIT, '我们现在在说过马路。')

    def test_reminders_are_not_the_models_old_lines(self):
        for line in ('我打算把漫画再翻一遍。', '到片尾有人拦着我。', '片尾记得提醒他。',
                     '片尾我来拦着她。', '你说过“片尾我来拦着你”。', '要是我说片尾你来拦着我呢？',
                     '《片尾我来拦着你》是片名。', '片尾是不是我来拦你？', '先说好只看一集。'):
            self.no_role(WHO, (line, LIMIT))
        for q in ('你猜片尾谁拦住了谁？', '片尾曲是谁唱的？', '她问“片尾谁拦着谁？”',
                  '你说片尾警察会拦谁？', '帮我翻译“到片尾谁提醒谁”。', '片尾自动暂停怎么弄？'):
            self.no_role(q, INVITE, LIMIT)
        self.no_role(WHO, INVITE, LIMIT, flag=(1, 'web_search'))
        self.no_role(WHO, INVITE, LIMIT, flag=(1, 'local_reference'))
        self.no_role(WHO, INVITE, LIMIT, adjacent=False)
        self.no_role(WHO, INVITE, LIMIT, gaps=(2,))

    def test_invitation_and_reminder_can_be_many_turns_apart_from_the_question(self):
        for provider in ('deepseek', 'qwen'):
            for q in (WHO, PAST, '到片尾是我拦你吗？'):
                old = (*INTRO, *aside(31), OTHER, PREVIEW, *aside(13))
                self.assertEqual(len(old), 49)
                self.assertIn(HER_JOB, self.cue(q, *old, provider=provider))
                self.assertEqual(self.refs.earlier_turns, [(2, False)])
                self.precise()
                self.assertNotIn('一口气', str(self.packet))
                self.assertNotIn('明明是你来拦我', str(self.packet))
        self.assertIn(MY_JOB, self.cue(PAST, INVITE, REVERSE, *aside(19)))
        self.assertEqual(self.refs.earlier_turns, [(2, False)])

    def test_followup_after_the_summary_uses_the_request_not_the_recap(self):
        self.assertIn(HER_JOB, self.cue(WHO, *INTRO, OTHER, PREVIEW, *aside(11),
                                        (SUMMARY, '片尾你得拦着我。')))
        self.assertEqual(self.refs.earlier_turns, [(2, False)])
        self.no_role('这次谁拦谁来着？', *INTRO, *aside(17))
        self.no_role(PAST, *INTRO, *aside(81))

    def test_retraction_new_activity_window_and_privacy_close_the_old_promise(self):
        for break_off in ('不要再提之前的约定了。', '忘掉这件事。', '当我没说。', '我刚才只是在开玩笑。',
                          '那次约好看《纸船邮局》的事取消了。', '换一下，明天一起看《雨停了》吧。',
                          '我们说好只看一集的约定作废了。', '我们换成听歌吧。', '换人了，我让同桌来提醒我。'):
            self.no_role(PAST, *INTRO, break_off, *aside(16))
            self.assertNotIn((2, False), self.refs.earlier_turns)
        for gaps in ((2,), (5,), (19,)):
            self.no_role(PAST, *INTRO, *aside(16), gaps=gaps)
        for flag in ('local_reference', 'web_search'):
            self.no_role(PAST, *INTRO, *aside(16), flag=(1, flag))
        self.no_role(PAST, INVITE, (LIMIT, 'https://example.invalid/skip'), *aside(16))
        self.no_role(PAST, *INTRO, *aside(16), adjacent=False)

    def test_last_agreement_wins_only_for_the_same_topic(self):
        old = (INVITE, LIMIT, SWAP, REVERSE, *aside(16))
        self.assertIn(MY_JOB, self.cue(PAST, *old))
        self.assertEqual(self.refs.earlier_turns, [(4, False)])
        self.assertIn('已经撤回了提醒', self.cue(PAST, *INTRO, RELEASE, *aside(16)))
        for claim in ('她说她会拦着我。', '他约我周五一起看《纸船邮局》。', OTHER):
            self.assertIn(HER_JOB, self.cue(PAST, *INTRO, claim, *aside(16)))


class RequestedFields(Exchange):
    def test_the_summary_can_end_at_the_limit(self):
        for provider in ('deepseek', 'qwen', 'custom'):
            for aside_count in (0, 2, 12, 42):
                old = (*INTRO, OTHER, PREVIEW, *aside(aside_count))
                cue = self.cue(SUMMARY, *old, provider=provider)
                self.assertIn('之前的邀约', cue)
                self.assertIn('说完集数就停', cue)
                self.assertNotIn(HER_JOB, cue)
                if aside_count > 10:
                    self.assertEqual(self.refs.earlier_turns, [(1, True), (2, False), (3, True)])
                    self.assertNotIn(OTHER, str(self.packet))
                    self.assertNotIn(PREVIEW, str(self.packet))
                self.assertFalse(self.growth.proposals)

    def test_only_the_requested_dimension(self):
        for q, part in (('我们之前约好看哪部动画来着？', '只说作品名'),
                        ('还记得我们之前约好只看几集吗？', '直接报出约定的集数'),
                        ('之前我们说好几点看？', '只说几点'),
                        ('我们后来把《纸船邮局》改到哪天了？', '只说改后的那一天')):
            self.assertIn(part, self.cue(q, *INTRO, *aside(14), OTHER, *aside(12)), q)
            self.assertEqual(self.refs.earlier_turns, [(1, True), (2, False), (3, True)])
            self.assertNotIn(OTHER, str(self.packet))

    def test_proposals_disagreement_and_cancellation_are_not_a_confirmed_schedule(self):
        for reply in ('那天不行，我有事。', '那得看情况。', '好呀，不过我星期天没空。', '星期几来着？', '听你的？'):
            self.assertNotIn('说完集数就停', self.cue(SUMMARY, *INTRO[:2], (SHIFT, reply), *aside(11)))
        for earlier in ((INTRO[0], INTRO[2]), (INTRO[0], INTRO[1]), (INTRO[0],),
                        (('周日听《纸船邮局》的原声带好吗？', '好呀。'),),
                        (*INTRO, ('我们约好看《纸船邮局》的事取消了。', '知道了。'))):
            self.assertNotIn('说完集数就停', self.cue(SUMMARY, *earlier, *aside(14)))
        self.assertNotIn('说完集数就停', self.cue(SUMMARY, *INTRO, *aside(14), flag=(1, 'web_search')))
        self.assertNotIn('说完集数就停', self.cue(SUMMARY, *INTRO, *aside(14), gaps=(1,)))

    def test_the_summary_is_not_a_generic_plan_template(self):
        for q in ('我们之前说好看几集，为什么后来改了时间？', '咱们改到周五好吗？',
                  '我们说好一起看的电影看完了没有？', '我同桌约我看《纸船邮局》是哪天？',
                  '你答应过给我推荐哪部电影？', '我们上次说好看哪部动画，看到第几集了？',
                  '我们说好看几集、到片尾是谁拦谁来着？'):
            cue = self.cue(q, *INTRO, *aside(13))
            self.assertFalse(any(s in cue for s in ('说完集数就停', '直接报出约定的集数', '只说作品名', '只说几点')), q)


    def test_the_last_accepted_date_can_confirm_an_invitation(self):
        first = (INVITE, '周六你要约我看《纸船邮局》？我也想看。')
        last = (SHIFT, '星期天七点？好呀，那就等你。')
        for aside_reply in ('你能不能把船放进水里？', '可以呀。', '到时候你要不要拦我？'):
            cue = self.cue(SUMMARY, first, (LIMIT, aside_reply), last, *aside(40))
            self.assertIn('说完集数就停', cue)
            self.assertNotIn(aside_reply, str(self.packet))
        self.assertNotIn('说完集数就停', self.cue(SUMMARY, first, INTRO[1], (SHIFT, '我还得想想。'), *aside(14)))

    def test_asking_about_a_named_change_is_not_a_new_reschedule(self):
        q = '我们后来把《纸船邮局》改到哪天了？'
        self.assertIn('只说改后的那一天', self.cue(q, *INTRO, OTHER, *aside(21)))
        for question in ('我们把《纸船邮局》改到哪天合适？', '同桌后来把《纸船邮局》改到哪天了？',
                         '我们后来把《纸船邮局》改成什么片名了？', '我们后来把《别的电影》改到哪天了？',
                         '我们后来把《纸船邮局》的预告改到哪一天放了？'):
            self.assertNotIn('只说改后的那一天', self.cue(question, *INTRO, *aside(17)))

    def test_no_date_is_inferred_from_a_reply_which_withdraws_acceptance(self):
        for reply in ('好呀，可是星期天没时间。', '我本来想说好呀，后来没答应。', '那就先不看。', '不行，改天吧。'):
            self.assertNotIn('只说改后的那一天', self.cue('我们后来把《纸船邮局》改到哪天了？',
                                                   *INTRO[:2], (SHIFT, reply), *aside(13)))


    def test_a_limit_for_today_does_not_change_a_weekend_plan(self):
        q = '咱们说好看几集来着？'
        limit = ('咱们今天只看两集。', '那就两集。')
        self.assertNotIn('直接报出约定的集数', self.cue(q, ('周末陪我一起看《云朵搬家》好吗？', '好呀。'), limit))
        self.assertIn('直接报出约定的集数', self.cue(q, ('今晚陪我一起看《云朵搬家》好吗？', '好呀。'), limit))


class KeepingTheLimit(Exchange):
    def test_releasing_a_role_does_not_revive_it(self):
        old = ('今晚一起看《云朵搬家》吧。', '咱们今天只看两集。', REVERSE, WHO,
               '真看到最精彩的地方，你会舍得关吗？', '我就知道。', SWAP, WHO, RELEASE, AGAIN)
        hold = '不过先说好的集数没改。'
        self.assertIn('仍按原先的集数', self.cue(hold, *old))
        self.precise()
        self.assertIn('已经撤回了提醒', self.cue(WHO, *old, hold))
        self.assertNotIn('仍按原先的集数', self.cue(hold, '昨天我跟朋友说好了。'))
        self.assertNotIn('仍按原先的集数', self.cue(hold, *old, gaps=(len(old),)))

    def test_asking_about_her_own_interest_is_not_permission_to_overrule(self):
        for query in ('真看到最精彩的地方，你会舍得关吗？', '你要是到时候也舍不得停呢？',
                      '到时候你舍得停吗？', '要是你也舍不得关呢？'):
            for old in ((INVITE, LIMIT, SHIFT), (REVERSE, WHO)):
                self.assertIn('你自己的舍不得', self.cue(query, *old), query)
                self.precise()
            self.assertNotIn('你自己的舍不得', self.cue(query, '你最近玩什么游戏？'))
            self.assertNotIn('你自己的舍不得', self.cue(query, LIMIT, '换个话题吧。'))
        self.assertNotIn('你自己的舍不得', self.cue('他要是也舍不得关呢？', LIMIT))
        self.assertNotIn('你自己的舍不得', self.cue('我舍不得关怎么办？', LIMIT))
        self.assertNotIn('你自己的舍不得', self.cue('你会舍得关吗？', LIMIT, RELEASE))

    def test_only_a_question_about_the_pair_needs_directed_roles(self):
        for q in ('你提醒你吗？', '我拦我吗？', '是我提醒你停下，还是我提醒你？', '片尾我拦我吗？',
                  '到片尾你提醒我做作业吗？', '到片尾谁来提醒我给他打电话？'):
            self.no_role(q, LIMIT)
        for text in ('先不聊这个了。', '她跟我换了位置。', '今天换小说了。'):
            self.no_role('到底谁拦谁？', LIMIT, text)
        self.no_role(WHO, LIMIT, '说说电影里那个警察。')
        self.no_role(WHO, LIMIT, '刚才那句我说着玩的。')
        self.no_role(WHO, LIMIT, '到片尾你该提醒的是我同学。')

    def test_changes_are_not_transitive_through_unrelated_topics(self):
        self.no_role(WHO, LIMIT, '咱们聊聊滑板吧。', RELEASE)
        self.no_role(WHO, LIMIT, '我今天听了场音乐会。', SWAP)
        self.no_role(WHO, LIMIT, SWAP, gaps=(1,))
        self.no_role(WHO, LIMIT, RELEASE, flag=(1, 'local_reference'))
        self.no_role(WHO, LIMIT, '刚才说的片尾分工不算。')
        self.assertNotIn('你来喊停', self.cue(SWAP, '你要去拦公交车吗？'))
        self.assertNotIn('你来喊停', self.cue(SWAP, REVERSE, adjacent=False))


class WatchTogether(Exchange):
    def test_title_does_not_imply_a_plot(self):
        for q in (INVITE, '今晚一起看《云朵搬家》吧。', '周日陪我看《空气邮票》好吗？'):
            cue = self.cue(q, ('今天太忙了。', '我看过这封没寄出的信。'))
            self.assertIn('他是来约你的', cue)
            self.assertIn('一起看', cue)
            self.assertNotIn('没寄出的信', str(self.packet))
        for q in ('我同桌周六约我看《纸船邮局》。', '你能搜一下《云朵搬家》吗？',
                  '你知道《空气邮票》的结尾吗？', '我自己刚看完《纸船邮局》。'):
            self.assertNotIn('他是来约你的', self.cue(q))

    def test_a_new_date_does_not_require_him_to_pay_for_the_change(self):
        self.assertIn('跟他约定新日期', self.cue(SHIFT, *INTRO[:2]))
        self.precise()
        for q in ('改期到哪天合适？', '我们约好今晚一起看《纸船邮局》，改到哪天合适？',
                  '她说，改到明晚看《纸船邮局》。', '我们原来把《纸船邮局》改到哪天了？'):
            self.assertNotIn('跟他约定新日期', self.cue(q, *INTRO[:2]))

    def test_the_next_episode_has_not_happened(self):
        cue = self.cue('咱们今天只看两集。', ('今晚一起看《云朵搬家》吧。', '我看到片尾一朵云。'))
        self.assertIn('追到精彩的地方', cue)
        self.assertIn('陪他停在这个集数', cue)
        self.assertNotIn('片尾一朵云', str(self.packet))
        self.assertNotIn('陪他停在这个集数', self.cue('我昨天看完两集了。', INVITE))


class ScopeOfCreditQuestions(Exchange):
    def test_reminders_do_not_cross_non_chat_sources(self):
        for flag in ('web_search', 'local_reference'):
            self.no_role(WHO, LIMIT, '能查一下今天有几场吗？', flag=(1, flag))
        self.no_role(PAST, LIMIT, '这件事不要记住。', *aside(10))
        self.no_role(PAST, LIMIT, '先不聊这个。', *aside(10))
        self.no_role(PAST, LIMIT, '忘掉刚才的话。', *aside(10))

    def test_a_change_that_needs_the_previous_line_shows_both_sources(self):
        self.assertIn(HER_JOB, self.cue(PAST, REVERSE, SWAP, *aside(15)))
        self.assertEqual(self.refs.earlier_turns, [(1, False), (2, False)])
        self.precise()
        self.assertIn('已经撤回了提醒', self.cue(PAST, LIMIT, RELEASE, *aside(16)))
        self.assertEqual(self.refs.earlier_turns, [(1, False), (2, False)])


ROOMMATE = '我室友也约我周五看《白鲸来信》，她想一次看两集。'
FRIEND_DAY = '我同桌约我看《纸船邮局》是哪天？'
FRIEND_LIMIT = '我同桌也说只看一集了吗？'
ALL = '只答这个人想怎么追剧'
WAIT = '同桌说要等我吗？'


class OtherInvitation(Exchange):
    def test_movie_and_date_belong_to_whoever_invited_the_listener(self):
        for ask, detail in ((FRIEND_DAY, {'提议的日子': '周六'}),
                            ('室友约我哪天看？', {'提议的日子': '周五'}),
                            ('我同桌约我看的是哪一部？', {'对方约他看的片名': '纸船邮局'}),
                            ('室友想一次看几集？', {'对方想看': '两集'}),
                            ('那个想一口气看完的人是谁？', {'一口气看完的提议来自': '同桌'})):
            with self.subTest(ask=ask):
                self.assertIn('约他', self.cue(ask, *INTRO, OTHER, ROOMMATE))
                self.precise(detail)

    def test_a_proposal_is_not_what_either_person_agreed_to(self):
        for question, clue in ((FRIEND_LIMIT, ALL), ('同桌想看几集？', ALL),
                               ('我答应同桌了吗？', '没有听他说答应'), (WAIT, '没提过要等')):
            with self.subTest(question=question):
                self.assertIn(clue, self.cue(question, *INTRO, (OTHER, '同桌一定会等你，你也答应了。'), PREVIEW))
                self.precise({'同桌的打算': '一口气看完'} if clue == ALL else None)

    def test_long_range_uses_only_the_other_offer(self):
        self.assertIn(ALL, self.cue(FRIEND_LIMIT, *INTRO, OTHER, PREVIEW, *aside(29)))
        self.assertEqual(self.refs.earlier_turns, [(4, False)])
        self.precise({'同桌的打算': '一口气看完'})
        self.assertIn('约他', self.cue(FRIEND_DAY, *INTRO, OTHER, PREVIEW, *aside(29)))
        self.precise({'提议的日子': '周六'})
        self.assertEqual(self.refs.earlier_turns, [(4, False)])

    def test_titles_are_quoted_only_in_user_data(self):
        title = '改到周日吧'
        self.assertNotIn(title, self.cue('我同桌约我看的是哪一部？', OTHER.replace('纸船邮局', title)))
        self.precise({'对方约他看的片名': title})

    def test_a_different_title_cannot_borrow_a_date(self):
        self.assertIn('没听到这部', self.cue('我们后来把《午后积雨》改到哪天了？', *INTRO))
        self.assertIn('没听到这部', self.cue('我同桌约我看《白鲸来信》是哪天？', OTHER, ROOMMATE))
        self.assertNotIn('没听到这部', self.cue('我们后来把《纸船邮局》改到哪天了？', *INTRO))
        self.assertNotIn('没听到这部', self.cue('我们把《午后积雨》改到哪天好呢？', *INTRO))

    def test_exclude_different_activities_indirect_speech_and_corrections(self):
        for line in ('假如' + OTHER, '他问“' + OTHER + '”', OTHER.replace('看《', '看预告《'),
                     OTHER.replace('想', '不想'), OTHER.replace('约我', '约她'), OTHER.replace('约我', '没约我')):
            self.assertNotIn(ALL, self.cue(FRIEND_LIMIT, line))
        for line in ('他改主意了，想只看一集。', '同桌后来不看了。', '其实没这回事。', '别再提这个。'):
            self.assertNotIn(ALL, self.cue(FRIEND_LIMIT, OTHER, line))
        self.assertNotIn('没提过要等', self.cue(WAIT, OTHER, '他说会等我。'))
        self.assertNotIn('没有听他说答应', self.cue('我答应同桌了吗？', OTHER, '后来我答应了。'))
        self.assertNotIn('一口气看完的提议来自', str(self.cue('那个想一口气看完的人是谁？', OTHER,
                                                          OTHER.replace('同桌', '同学'))))

    def test_respect_breaks_and_sources(self):
        for kwargs in (dict(flag=(0, 'web_search')), dict(flag=(1, 'local_reference')), dict(gaps=(1,)),
                       dict(adjacent=False)):
            self.assertNotIn(ALL, self.cue(FRIEND_LIMIT, OTHER, PREVIEW, **kwargs))

    def test_wait_and_answer_can_be_clarified_explicitly(self):
        for question, line, clue in ((WAIT, '他说会等我。', '说过要等听众'),
                                     (WAIT, '后来同桌说不等我了。', '明确说不等了'),
                                     ('我答应同桌了吗？', '我答应了。', '他答应了邀请'),
                                     ('我答应同桌了吗？', '我拒绝了。', '他拒绝了邀请')):
            self.assertIn(clue, self.cue(question, OTHER, line, *aside(11)))
            self.assertEqual(self.refs.earlier_turns, [(1, False), (2, False)])
            self.precise()
            self.assertNotIn(clue, self.cue(question, OTHER, ROOMMATE, line))
            self.assertNotIn(clue, self.cue(question, OTHER, line, '说错了，刚才是室友。'))

    def test_another_invitation_or_another_pronoun_does_not_answer_for_them(self):
        self.assertNotIn('说过要等听众', self.cue(WAIT, OTHER, '她说会等我。'))
        self.assertNotIn('没有听他说答应', self.cue('我答应同桌了吗？', OTHER, '同桌又约我吃晚饭。'))
        self.assertNotIn('没提过要等', self.cue(WAIT, OTHER, '同桌今天约我去买书。'))
        self.assertNotIn(ALL, self.cue('同桌想看几集？', OTHER, '同桌后来改成看两集。'))

    def test_a_bare_statement_is_not_a_recall_question(self):
        for line in ('我答应同桌了', '同桌想看两集', '同桌说要等我', '同桌想看两集吗？我也想。'):
            self.assertNotIn('你只听', self.cue(line, OTHER))
            self.assertNotIn(ALL, self.cue(line, OTHER))
            self.assertNotIn('没有听他说答应', self.cue(line, OTHER))

    def test_the_pace_in_the_new_offer_is_not_a_prediction(self):
        self.assertIn('对方想一次看完', self.cue(OTHER, *INTRO))
        self.precise()
        self.assertNotIn('对方想一次看完', self.cue(OTHER.replace('他想', '我想')))


class DirectInvites(Exchange):
    def test_no_judgment_or_added_clock_in_an_invitation(self):
        self.assertIn('一起看', self.cue(INVITE))
        self.assertNotIn('烂片', str(self.packet))
        self.assertIn('不补钟点', self.cue('我们约好今晚七点一起看《纸船邮局》，能改到明晚吗？'))
        self.assertNotIn('不补钟点', self.cue(SHIFT, *INTRO[:2]))

    def test_role_reversal_is_not_inferred_from_a_title(self):
        self.assertIn('等到他主动开口', self.cue(INVITE))
        self.assertNotIn('等到他主动开口', self.cue('今晚一起看《这次换我约你》吧。'))

    def test_holding_back_is_not_a_reassignment(self):
        hold = '咱俩总得有一个人忍住吧。'
        tempted = '你要是到时候也舍不得停呢？'
        self.assertIn('一起忍', self.cue(hold, *INTRO, tempted))
        self.assertIn(HER_JOB, self.cue(WHO, *INTRO, tempted, hold))
        self.assertNotIn('一起忍', self.cue(hold, '我听见了一个很好笑的笑话。'))
