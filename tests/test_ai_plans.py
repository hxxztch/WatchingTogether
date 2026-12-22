"""The same work, different interlocutors, and a changed plan several turns later."""
from itertools import product
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assistant import messages_for
from app.ai_conversation import recall_exchange
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_learning import personal_record, proposals_for, recall
from app.ai_memory_store import MemoryStore
from app.ai_plans import plan_question, same_plan
from app.ai_providers import profile


OFFER = '月见八千代小姐，我想约你周六晚上一起看《纸船》，你愿意吗？'
YES = '我刚才还在想星期六会不会有人来约我呢。'
LIMIT = '不过只看一集噢，到了片尾记得拦我一下。'
BOOKED = '我们上次约好周六一起看《纸船》'
CANCEL = '周六我们约好看《纸船》的事取消了。'


def pair(text, answer, **flags):
    return [dict(role='user', content=text), dict(role='assistant', content=answer, **flags)]


def aside(n=13):
    return [item for i in range(n) for item in pair(f'第{i}只纸鹤飞起来了。', '它往哪边飞呀？')]


def ask(old, question):
    return old + [dict(role='user', content=question)]


def find(old, question, **kwargs):
    return recall_exchange(ask(old, question), question, **kwargs)


def request(old, question, provider='deepseek', *, gap=False, store=None, mode='auto'):
    prefs = dict(profile({}, provider), learning_mode=mode)
    if store is None:
        prefs = Preview.current().preferences(prefs)
    growth = GrowthTurn(question, prefs, previous_adjacent=not gap, store=store)
    packet = messages_for(ask(old, question), dict(prefs, _growth=growth))
    return packet, growth


class WindowPlans(unittest.TestCase):
    def setUp(self):
        self.first = pair(OFFER, YES) + pair(LIMIT, '到了片尾我可真的要喊停啦。')

    def test_date_and_medium_are_independent_of_the_title(self):
        # Seven distinct times expressed in two ways, five activities on the
        # same title. All cross combinations, including mismatches in only one.
        dates = [('周六早上', '星期六上午'), ('礼拜六晚上', '周六晚上'), ('周日下午', '星期天下午'),
                 ('明天晚上', '明晚'), ('今天晚上', '今晚'), ('下周日', '下星期天'), ('下周六晚上', '下个礼拜六晚上')]
        media = [('听《纸船》', '听《纸船》'), ('看《纸船》', '看《纸船》'),
                 ('听《纸船》的电影原声', '听《纸船》的电影原声带'),
                 ('看《纸船》的预告', '看《纸船》的预告片'), ('玩《纸船》', '玩《纸船》')]
        scenarios = list(product(dates, media))
        for a, b in product(scenarios, repeat=2):
            question = '我们约好' + a[0][0] + '一起' + a[1][0] + '吗？'
            statement = '我们说好' + b[0][1] + '一起' + b[1][1]
            self.assertEqual(same_plan(question, statement), a == b, (question, statement))
            rows = [personal_record('event', statement)]
            self.assertEqual(bool(recall(rows, question)), a == b, (question, statement))
            cancel = question[:-2] + '的事取消了。'
            suspended = any(p.origin == 'dispute' for p in proposals_for(cancel, records=rows))
            self.assertEqual(suspended, a == b, (cancel, statement))

    def test_retrieve_only_for_an_earlier_invitation(self):
        for question in ('我们约好了什么时候看《纸船》？', '咱们上次说好看什么来着？', '我上次约你看哪部片呀？',
                         '之前我们说好一次最多看几集？', '我们约了哪天见来着？', '周六晚上我们说好一起做什么？',
                         '你还记得我约你周六晚上一起看什么电影吗？'):
            with self.subTest(question=question):
                old = self.first + aside()
                self.assertEqual(find(old, question), {'对方当时说': OFFER, '你当时回': YES, '对方随后说': LIMIT})
                packet, growth = request(old, question)
                self.assertTrue(growth.references.earlier)
                self.assertIn(OFFER, str(packet))
                self.assertIn('提议和答应有分别', packet[-1]['content'])
                self.assertNotIn('自己选一项', packet[-1]['content'])
                self.assertFalse(growth.proposals or growth.ask)

    def test_declined_invitation_remains_a_proposal(self):
        no = '不好意思呀，那天小八已经约好和人一起唱歌了。'
        old = pair(OFFER, no) + aside()
        for provider in ('deepseek', 'qwen'):
            packet, growth = request(old, '上次约你看哪部电影来着？', provider)
            self.assertTrue(growth.references.earlier)
            self.assertIn(no, str(packet))
            self.assertNotIn(YES, str(packet))
            self.assertFalse(growth.proposals)

    def test_change_is_included_without_replaying_unrelated_plans(self):
        question = '周六晚上我们约好看哪部电影来着？'
        other = '同桌周六晚上约我一起看《纸船》。'
        for amendment in (CANCEL, '改到星期天晚上吧。', '我周六有事，之前说好的电影就先取消啦。', '我们先不看《纸船》了。'):
            with self.subTest(amendment=amendment):
                old = self.first + pair(amendment, '知道啦。') + pair(other, '那你会答应吗？') + aside()
                exchange = find(old, question)
                self.assertEqual(exchange['对方当时说'], OFFER)
                self.assertEqual(exchange['对方接着说'], amendment)
                self.assertNotIn(other, str(exchange))
                output = request(old, question)[0]
                self.assertIn('改期、改口或取消', output[-1]['content'])
                self.assertNotIn(other, str(output))
        old = self.first + pair('临时有事，《纸船》改到星期天晚上吧。', '嗯。') + aside()
        self.assertIn('改到星期天', str(find(old, '我们周日约好看什么来着？')))
        self.assertIsNone(find(old, '我们周三说好要看哪部来着？'))

    def test_last_two_date_proposals_keep_her_responses_and_the_episode_limit(self):
        first = '推到周日吧。'
        yes = '那我就把星期天留给你啦。'
        last = '要不改到星期一晚上吧。'
        no = '可是星期一我要跟大家一起彩排呀。'
        q = '我们最后约好哪天看《纸船》，说好一次看几集呀？'
        old = self.first + pair(first, yes) + pair(last, no) + aside()
        answer = find(old, q)
        self.assertEqual(list(answer.values()), [OFFER, YES, LIMIT, first, yes, last, no])
        packet, _ = request(old, q)
        self.assertIn('两个人都同意', packet[-1]['content'])
        self.assertIn(yes, packet[1]['content'])
        self.assertIn(no, packet[1]['content'])
        self.assertIsNone(find(self.first + pair(last, no, web_search=True) + aside(), q))
        self.assertIsNone(find(self.first + pair(last, no, local_reference=True) + aside(), q))

    def test_nearby_day_is_not_proof_of_a_shared_change(self):
        q = '还记得我约你看《纸船》的事吗？'
        for unrelated in ('周六的课取消了。', '我把周六的机票取消了。', '同学和我周六的电影取消了。',
                          '明天和姐姐的约取消了。', '朋友说“取消吧”。', '我要是取消周六约好的电影会怎么样？',
                          '我取消了周六的《大海》。', '我周六先不听《纸船》了。', '周六上午一起看《纸船》的事取消了。',
                          '周日我们约好看《纸船》的事取消了。', '周六我们约好看《纸船》预告片的事取消了。'):
            last = find(self.first + pair(unrelated, '嗯。') + aside(), q)
            self.assertIn(OFFER, str(last))
            self.assertNotIn(unrelated, str(last))
        for title, medium in (('声响', '听'), ('纸船', '听'), ('纸船', '玩')):
            another = f'周六我还想约你一起{medium}《{title}》，好不好？'
            self.assertEqual(find(self.first + pair(another, '好呀。') + aside(), q)['对方当时说'], OFFER)

    def test_recent_messages_and_previous_question_are_not_evidence_twice(self):
        question = '之前我们约好看哪一部来着？'
        near = aside() + self.first
        self.assertIsNone(find(near, question))
        self.assertEqual(str(request(near, question)[0]).count(OFFER), 1)
        partial = self.first + aside(8) + pair(CANCEL, '没关系。')
        packet, _ = request(partial, question)
        self.assertEqual(str(packet).count(CANCEL), 1)
        self.assertEqual(str(packet).count(OFFER), 1)
        old = self.first + aside() + pair(question, '你约我看《云上》呀。')
        packet, _ = request(old, '那时间呢？')
        self.assertIn(OFFER, str(packet))
        self.assertNotIn('云上', packet[1]['content'])
        self.assertNotIn(OFFER, str(request(old, '那时间呢？', gap=True)[0]))

    def test_do_not_overrule_recorded_boundaries_or_use_tool_content(self):
        q = '我们约好周六看什么来着？'
        for tag in ('local_reference', 'web_search'):
            self.assertIsNone(find(pair(OFFER, YES, **{tag: True}) + aside(), q))
        for answer in ('', 'https://example.test', 'a'*241, 'test-transport'):
            self.assertIsNone(find(pair(OFFER, answer) + aside(), q, key='test-transport'))
        for stop in ('别再提了。', '别提之前邀请的事了。', '不要再聊我们约好的电影了。'):
            self.assertIsNone(find(self.first + pair(stop, '好。') + aside(), q))
        self.assertIsNone(find(self.first + aside(83), q))
        self.assertIsNone(find(self.first + aside(), '这次不要用记忆，我们约好周六看什么来着？'))
        bad_change = pair('周六之前约好的电影取消了。', 'https://example.test')
        self.assertIsNone(find(self.first + bad_change + aside(), q))

    def test_invite_song_then_ask_for_context_or_credits(self):
        for statement in ('今晚一起听《Remember》好不好？', '你愿意和我一起看电影吗？', '有空陪我听首歌吗？',
                          '今晚我想邀请八千代陪我看部电影。', '我想约你周日去看《纸船》。'):
            packet, turn = request([], statement)
            self.assertEqual(turn.references.outlook, '这回是你先来找我', statement)
            self.assertFalse(turn.references.knowledge or turn.proposals or turn.ask)
            self.assertIn('先让他知道你愿不愿意', packet[-1]['content'])
        for question, topic in (('想约你听《Remember》，先给我讲讲这首歌吧。', 'Remember与彩叶的歌'),
                                ('想约你一起听《Remember》，先告诉我这歌是谁写给谁的呢？', 'Remember：传达到的歌'),
                                ('我想约你听《Remember》，先查下这首歌现实中的作词作曲好吗？', 'Remember现实制作署名')):
            packet, turn = request([], question)
            self.assertIn(topic, turn.references.knowledge)
            self.assertNotIn('他是来约你的', packet[-1]['content'])
        packet, _ = request([], '我能约你看一部电影吗，你来挑？')
        self.assertIn('自己选一项', packet[-1]['content'])

    def test_immediate_change_has_context_but_never_promises_to_manage_playback(self):
        for text, label in (('先说好，只看一集。', '说好看到哪儿'), ('最多两集哦。', '说好看到哪儿'),
                            ('改到周日吧。', '要换个时间'), ('小八，我把我们看《纸船》的时间改到周日可以吗？', '要换个时间'),
                            ('周六我走不开，咱们看电影的事先取消吧。', '这次来不了'), ('取消吧。', '这次来不了')):
            packet, turn = request(self.first[:2], text)
            self.assertEqual(turn.references.outlook, label, text)
            if label == '说好看到哪儿':
                self.assertIn('不声称已经设了闹钟或会自动暂停', packet[-1]['content'])
        for line in ('最多两集哦。', '我们改到星期天吧。', '取消吧。'):
            self.assertFalse(request([], line)[1].references.outlook, line)
            self.assertFalse(request(self.first[:2], line, gap=True)[1].references.outlook, line)
        amendment = '改到周日吧。'
        old = self.first[:2] + pair(amendment, '那天晚上我有空哦。') + aside()
        question = '我们说好什么时候看《纸船》？'
        self.assertIn(amendment, str(find(old, question)))
        self.assertNotIn(amendment, str(find(old, question, gaps=(1,))))

    def test_changes_belong_to_the_participants_and_the_correct_object(self):
        prior = self.first[:2]
        for line in ('周六小荷约我看《纸船》。', '约我看《纸船》的是我姐。', '我想请你看看我写的《小山》。',
                     '你知道《纸船》为什么取消吗？', '我周六有课，电影取消上映了。', '刚看到《纸船》的上映延期了。',
                     '我先不看书了。', '我不想约你去看电影。', '小雪打算周六和我一起看《纸船》。',
                     '周六咱们一起看的《纸船》从片库中取消了收藏。', '我周六和你看的《纸船》提前取消了放映。',
                     '我们约好周六看《纸船》的事我并不想取消。', '周六一起看《纸船》之后的培训班取消了。',
                     '谁说我们周六看《纸船》的约会取消了。', '我周六看《纸船》，取消之前约好的《雾》。'):
            with self.subTest(text=line):
                self.assertFalse(request(prior, line)[1].references.outlook)
                exchange = find(prior + pair(line, '噢。') + aside(), '我们约好什么时候看《纸船》？')
                self.assertEqual(exchange, {'对方当时说': OFFER, '你当时回': YES})
                self.assertFalse(any(x.origin in ('choose_event', 'dispute')
                                     for x in proposals_for(line, records=[personal_record('event', BOOKED)])))

    def test_a_spare_ticket_is_a_hint_not_acceptance(self):
        tickets = '演出票还剩一张哎。'
        opener = '我多买了一张电影票，还没想好带谁。'
        for q in (tickets, opener, '小八，我旁边的座位还空着诶。'):
            packet, turn = request([], q)
            self.assertEqual(turn.references.outlook, '多出来的一个位置')
            self.assertIn('还没说定', packet[-1]['content'])
            self.assertFalse(turn.proposals or turn.ask)
        invitation = '八千代小姐，周日肯不肯赏个脸呢？'
        old = pair(opener, '你在等我举手吗？') + pair('那你猜呢？', '小八有点想去。')
        packet, turn = request(old, invitation)
        self.assertEqual(turn.references.outlook, '这回是你先来找我')
        self.assertIn('别凭空说这是头一回', packet[-1]['content'])
        self.assertFalse(turn.proposals or turn.ask)
        self.assertIsNone(find(old + aside(), '上次我们约好看什么来着？'))
        self.assertFalse(request(old, invitation, gap=True)[1].references.outlook)
        for q in ('多买了两张电影票，怎么退呀？', '电影票我多买了一张，想留给朋友。', '小八今晚几点有空开直播？',
                  '你是不是也有空位？', '你愿意陪我一起去看医生吗？', '我有一张多余的机票。', '我朋友今晚有空吗？',
                  '今晚有空吗这句该怎么翻译？', '我是要跟小雨一起去。', '票不是给你的。'):
            self.assertFalse(request(old, q)[1].references.outlook, q)
        for reply in ('不说这个了。', '座位是给我妹妹的。', '我突然想起有件事要问你。'):
            self.assertFalse(request(old[:2] + pair(reply, '哦。'), invitation)[1].references.outlook, reply)

    def test_teasing_about_watch_limit_expires_after_this_conversation(self):
        start = '他们这集能赶上末班车吗？我今晚就看这一集，你拦着我呀。'
        packet, turn = request([], start)
        self.assertEqual(turn.references.outlook, '说好追到这里')
        self.assertIn('只在对话里答应', packet[-1]['content'])
        self.assertFalse(turn.ask or turn.proposals)
        old = pair(start, '等我也看完片尾那段好不好？') + pair('你可比我还急呀。', '谁叫我也想知道呢。')
        for q in ('偏要再看一集呢？', '那我要是还想看下一集呢？', '我忍不住点开下一集怎么办？', '再看下一集可以不可以？'):
            packet, turn = request(old, q)
            self.assertEqual(turn.references.outlook, '还想往下看', q)
            self.assertIn('真要换主意也由他决定', packet[-1]['content'])
            self.assertFalse(request([], q)[1].references.outlook)
            self.assertFalse(request(old, q, gap=True)[1].references.outlook)
            self.assertFalse(request(old + aside(1), q)[1].references.outlook)
        for q in ('小八，你想看下一集吗？', '那八千代自己想不想继续看呀？'):
            packet, turn = request(old, q)
            self.assertEqual(turn.references.outlook, '自己也想知道下文')
            self.assertNotIn('自己选一项', packet[-1]['content'])
        for q in ('我决定多看一集，别拦我。', '帮我切到下一集。', '下一集什么时候更新？', '我朋友想再看一集。',
                  '你想看下一集吗？', '要是我明天想看下一集呢？', '上次我只看一集，你监督我了吗？',
                  '我就看一集，你不用监督我了。', '你猜她还想看下一集吗？'):
            self.assertNotIn(request(old, q)[1].references.outlook, ('还想往下看', '说好追到这里'), q)

    def test_controls_for_new_requests_in_story_and_playback(self):
        for line in ('周六陪我一起看《纸船》好不好？', '我想约你周六去看场电影。', '我们已经一起看完《纸船》了吗？',
                     '我们听过《纸船》了吗？', '我们上次一起看到第几集？', '你和彩叶之前说好看哪一部？',
                     '周六我想约同桌看《纸船》，你觉得怎么样？', '翻译“我们上次约好看哪部电影来着？”',
                     '我们上次约好的暗号是什么？', '你上次约我玩什么游戏的那句话出自哪一集？'):
            self.assertFalse(plan_question(line), line)
        for text in ('小林周六约我看《纸船》。', '同桌借我一张票，约我看《纸船》。', '朋友让我约你周六看《纸船》。',
                     '如果我约你周六看《纸船》，你会答应吗？', '你要不要陪我看医生？', '我今天自己看完了《纸船》。',
                     '小说里我们周六约好一起看《纸船》。', '要不你猜猜我约你看什么？', '我周六已经陪你看完了电影。'):
            self.assertIsNone(find(pair(text, YES) + aside(), '我们之前约好看什么来着？'), text)


class SavedPlans(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=root.name, APPDATA=root.name)
        env.start()
        self.addCleanup(env.stop)
        self.path = Path(root.name) / 'isolated.db'
        self.store = MemoryStore(self.path, codec=lambda data, **kw: data)

    def run_turn(self, line, provider='deepseek', mode='auto'):
        packet, growth = request([], line, provider, store=self.store, mode=mode)
        info = json.loads(packet[1]['content'].split('\n', 1)[1])
        rows = [d['内容'] for d in info.get('与此刻有关的成长记录', ())]
        return rows, growth

    def test_never_save_half_of_a_cancelled_offer(self):
        for suffix in ('后来又取消了。', '但没去成。', '不过临时改期了。', '后来没空去。', '这次先不看了。', '后来可能得改成周日。'):
            line = BOOKED + '，' + suffix
            self.assertEqual(proposals_for(line), [], line)
            self.assertFalse(self.run_turn(line)[1].ask, line)
        self.assertFalse(self.run_turn(OFFER)[1].commit())
        self.assertFalse(self.run_turn('周六要不要陪我看《纸船》？')[1].commit())
        self.assertTrue(self.run_turn('我们上次约好周六一起看《取消》')[1].commit())

    def test_suspension_survives_restart_and_does_not_rewrite_or_erase_the_event(self):
        watched = '昨晚我们一起看完了《纸船》'
        listening = '我们约好下次一起听《纸船》'
        for p in (BOOKED, watched, listening):
            self.assertTrue(self.run_turn(p)[1].commit())
        q = '我们约好周六看《纸船》了吗？'
        self.assertEqual(self.run_turn(q, 'qwen')[0], [BOOKED])
        rows, turn = self.run_turn(CANCEL, 'qwen')
        self.assertEqual(rows, [])
        self.assertEqual(self.run_turn(q)[0], [BOOKED])  # Abandoning the turn must have no effect.
        self.assertEqual(len(turn.proposals), 1)
        check, = turn.commit()
        self.assertEqual((check.origin, check.state), ('dispute', 'pending'))
        self.store = MemoryStore(self.path, codec=lambda data, **kw: data)
        self.assertEqual(self.run_turn(q)[0], [])
        self.assertEqual(self.run_turn('我们上次一起看完了什么？')[0], [watched])
        self.assertEqual(self.run_turn('我们约好下次听《纸船》了吗？')[0], [listening])
        self.store.change(check, 'delete')
        self.assertEqual(self.run_turn(q, 'qwen')[0], [BOOKED])
        check, = self.run_turn(CANCEL)[1].commit()
        self.store.change(check, 'retire')
        self.assertEqual(self.run_turn(q)[0], [])

    def test_ambiguous_dates_and_which_event_was_cancelled(self):
        second = '我们约好周日一起看《纸船》'
        for text in (BOOKED, second):
            self.run_turn(text)[1].commit()
        q = '我们约好看《纸船》了吗？'
        self.assertCountEqual(self.run_turn(q)[0], [BOOKED, second])
        choice, = self.run_turn('我们之前约好一起看《纸船》的事取消了。')[1].commit()
        self.assertEqual(choice.origin, 'choose_event')
        self.assertCountEqual(self.run_turn(q)[0], [BOOKED, second])
        self.store.change(choice, 'delete')
        self.assertEqual(self.run_turn('我们说好周六一起看哪一部？')[0], [BOOKED])
        self.assertEqual(self.run_turn('我们说好周日一起看哪一部？')[0], [second])

    def test_only_direct_unambiguous_changes_can_interrupt_recall(self):
        self.run_turn(BOOKED)[1].commit()
        for q in ('周六我们看《纸船》的安排取消了吗？', '我跟同学的电影取消了。', '我没取消周六约好的《纸船》。',
                  '我们约好的《纸船》可能要取消了。', '要是我们约好的《纸船》取消了呢？', '同桌约我看《纸船》，后来取消了。',
                  '我们约好的电影《纸船》没改期。', '别取消我们约好的《纸船》。', '周六我跟妹妹约好看《纸船》，后来不去了。',
                  '我们约好周日看《纸船》的事取消了。', '我们之前说好的周六看《大海》的事取消了。', '翻译“我们约好看《纸船》的事取消了”。'):
            _, turn = self.run_turn(q)
            self.assertFalse(any(p.origin in ('dispute', 'choose_event') for p in turn.proposals), q)
        self.assertEqual(self.run_turn(CANCEL, mode='off')[1].proposals, [])
        self.assertEqual(self.run_turn(CANCEL, mode='review')[1].proposals[0].state, 'pending')

    def test_title_alone_cannot_supply_an_invitation_or_a_third_person_event(self):
        listened = '我们约好周六一起听《纸船》'
        watched = '我们周六一起看完了《纸船》'
        for row in (BOOKED, listened, watched):
            self.assertTrue(self.run_turn(row)[1].commit())
        for line in ('小荷约我周六看什么来着？', '小荷和我约好周六看什么？', '周六和小荷说好看什么？',
                     '我想约你周六一起看《纸船》呀。', '我不打算取消我们看《纸船》的约会。'):
            self.assertEqual(self.run_turn(line)[0], [], line)
        self.assertEqual(self.run_turn('听《纸船》的事还算数吗？')[0], [listened])
        self.assertEqual(self.run_turn('我们约好看《纸船》没取消吧')[0], [BOOKED])
        self.assertEqual(self.run_turn('我还记得咱们一起看《纸船》，你还记得吗？')[0], [watched])
        last = pair('我们上次约好看《纸船》是星期几呀？', '我记得是周日呀。')
        for gap in (True, False):
            packet, _ = request(last, '那时间呢？', store=self.store, gap=gap)
            self.assertEqual(BOOKED in packet[1]['content'], not gap)
            self.assertNotIn(listened, packet[1]['content'])
            self.assertNotIn(watched, packet[1]['content'])

    def test_saved_plans_do_not_supplant_a_watched_film_or_a_different_medium(self):
        rows = [personal_record('event', text) for text in (BOOKED, '我们约好周六一起听《纸船》',
                                                          '我们上次约好周六吃饭', '我们周六一起看完了《纸船》')]
        def selected(question):
            return [item['内容'] for item in recall(rows, question)]
        self.assertEqual(recall(rows, '我们说好周六看什么来着？')[0]['种类'], '约定')
        self.assertEqual(recall(rows, '我们上次一起看过《纸船》吗？')[0]['种类'], '共同经历')
        self.assertEqual(selected('我们说好周六看什么来着？'), [BOOKED])
        self.assertEqual(selected('我们说好周六听什么来着？'), [rows[1].text])
        self.assertEqual(selected('我们上次一起看过《纸船》吗？'), [rows[-1].text])
