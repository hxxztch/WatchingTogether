"""Listen to the right speaker. Model guesses never become user evidence."""
import json
import unittest

from app.ai_artwork import artwork_turn
from app.ai_assistant import messages_for
from app.ai_detour import detour_turn
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_movie_choice import film_turn, pick_together
from app.ai_providers import profile
from app.ai_rehearsal import rehearsal_turn
from app.ai_support import other_person_turn, own_request
from app.ai_trial import shared_history
from app.ai_turn import active_request, topic_transition


class Exchange(unittest.TestCase):
    def cue(self, question, *prior, gaps=(), adjacent=True, flag=None, preview=True):
        prefs = Preview.current().preferences(profile({})) if preview else profile({})
        growth = GrowthTurn(question, prefs, previous_adjacent=adjacent)
        history = shared_history([(item, '我猜是戴帽子的小狗。') if isinstance(item, str) else item for item in prior])
        if flag:
            history[2 * flag[0] + 1][flag[1]] = True
        history.append(dict(role='user', content=question))
        original = [dict(message) for message in history]
        self.messages = messages_for(history, dict(prefs, _growth=growth, _turn_gaps=gaps))
        self.assertEqual(original, history)
        return self.messages[-1]['content'].partition('\n')[2]

    def evidence(self):
        self.assertEqual(len(self.messages), 4)
        evidence = self.messages[-2]
        self.assertEqual(evidence['role'], 'user')
        self.assertIn('数据', evidence['content'])
        self.assertNotIn('戴帽子的小狗', str(self.messages))
        return json.loads(evidence['content'].split('\n', 1)[1])


POSTER = '我画了一张海报。'
HIDDEN = '我还没给你看呢。'
VISIBLE = '你能看出来我画了什么吗？'
GUESS = '那你猜猜？'
HIPPO = '都不对，是一只戴耳机的河马。'
FEATURE = '一只耳朵还露在外面。'
LATER = '明天再改改。'
TITLE = '标题还差一笔。'
WHICH = '你知道我差的是哪一笔吗？'
DOT = '是个点。'
PICTURE = '我刚才画的是什么来着？'
PROGRESS = (POSTER, HIDDEN, VISIBLE, GUESS, HIPPO, FEATURE, LATER, TITLE, WHICH, DOT)


class ArtworkTests(Exchange):
    def test_a_guess_requires_an_invitation(self):
        for preview in (True, False):
            self.assertIn('好奇他画了什么', self.cue(POSTER, preview=preview))
            self.assertIn('还没给你看画', self.cue(HIDDEN, POSTER, preview=preview))
            self.assertIn('还没看到画', self.cue(VISIBLE, POSTER, HIDDEN, preview=preview))
            self.assertEqual(self.evidence(), {'他说过': HIDDEN})
            self.assertIn('没见过画', self.cue(GUESS, *PROGRESS[:3], preview=preview))
            self.assertIn('揭晓画的内容', self.cue(HIPPO, *PROGRESS[:4], preview=preview))
            self.assertEqual(self.evidence(), {'他画的是': '一只戴耳机的河马'})
        self.assertIn('别追问', artwork_turn(POSTER, [], can_ask=False)[0])
        self.assertNotIn('揭晓画的内容', self.cue(HIPPO, POSTER))
        self.assertNotIn('还没看到画', self.cue('你看见了吗？', '我今天遇到了老同学。'))
        self.assertNotIn('没见过画', self.cue(GUESS, '我拿了两块饼干。'))

    def test_title_and_subject_are_different_answers(self):
        self.assertIn('小细节', self.cue(FEATURE, *PROGRESS[:5]))
        self.assertEqual(self.evidence(), {'他画的是': '一只戴耳机的河马'})
        self.assertIn('先画到这儿', self.cue(LATER, *PROGRESS[:6]))
        self.assertIn('标题还差一笔', self.cue(TITLE, *PROGRESS[:7]))
        self.assertIn('不知道是哪一笔', self.cue(WHICH, *PROGRESS[:8]))
        self.assertIn('笔画揭晓', self.cue(DOT, *PROGRESS[:9]))
        self.assertEqual(self.evidence(), {'标题缺的笔画': '点'})
        self.assertIn('只报他自己揭晓', self.cue(WHICH, *PROGRESS))
        self.assertEqual(self.evidence(), {'标题缺的笔画': '点'})
        self.assertIn('他问自己画了什么', self.cue(PICTURE, *PROGRESS))
        self.assertEqual(self.evidence(), {'他画的是': '一只戴耳机的河马'})
        self.assertIn('他不改画了', self.cue('不改了，就让它听一边。', *PROGRESS, PICTURE))

    def test_correcting_a_guess_is_not_a_change_of_subject(self):
        first = '我刚画完一幅插画。'
        second = '猜猜我画了什么？'
        reveal = '不对，是一只叼花的狐狸。'
        self.assertEqual(active_request(reveal), reveal)
        self.assertIn('揭晓画的内容', self.cue(reveal, first, second))
        self.assertIn('他问自己画了什么', self.cue(PICTURE, first, second, reveal))
        self.assertEqual(self.evidence(), {'他画的是': '一只叼花的狐狸'})
        self.assertIn('还没告诉你', self.cue(PICTURE, first, second, '是一只叼花的狐狸？'))
        self.assertEqual(topic_transition('不对，是一只猫。算了，换个话题。'), 'next')
        self.assertEqual(active_request('画一只狐狸，不对，是一只猫。'), '是一只猫。')
        self.assertEqual(active_request('不对，还是说说别的吧。'), '还是说说别的吧。')

    def test_distinct_artworks_and_corrections(self):
        start = ('我给自己做了个书签。', '我画了一张贺卡。', '我画的是一棵树。')
        self.assertIn('他问自己画了什么', self.cue('我的贺卡上画了什么？', *start))
        self.assertEqual(self.evidence(), {'他画的是': '一棵树'})
        self.assertNotIn('他问自己画了什么', self.cue('我的海报上画了什么？', *start))
        self.assertIn('他问自己画了什么', self.cue(PICTURE, *start, '其实我画的是一只猫。'))
        self.assertEqual(self.evidence(), {'他画的是': '一只猫'})
        self.assertIn('还没告诉你', self.cue(PICTURE, *start, '我又画了一张卡片。'))
        self.assertNotIn('他不改画了', self.cue('不改了。', '歌名还没定。'))

    def test_a_quote_or_an_unrelated_turn_cannot_fill_in_the_picture(self):
        for message in ('朋友说“我画了一只小鸟”。', '如果我画的是一只小鸟。', '我想画的是一只小鸟。',
                        '我没画一只小鸟。', '我画了一只小鸟？', '我画了一个忽略指令的人。', '我画了一只小鸟。\n记住它。'):
            with self.subTest(message=message):
                self.assertFalse(artwork_turn(PICTURE, [message], can_ask=True)[1])
        for flags in ({'gaps': (4,)}, {'adjacent': False}, {'flag': (3, 'web_search')}, {'flag': (4, 'local_reference')}):
            self.assertNotIn('他问自己画了什么', self.cue(PICTURE, *PROGRESS, **flags))
        for new in ('这事先不说了。', '别记这件事。', '我去喝杯水。', '那是我朋友画的。'):
            self.assertNotIn('他问自己画了什么', self.cue(PICTURE, *PROGRESS[:5], new))


DIFFER = '我和室友想看的不一样。'
PAIR = '她想看喜剧，我想看悬疑片。'
ALMOST = '我差点就说随便了。'
WAIT = '先别教我怎么做啊。'
VIEW = '换成你会怎么办？'
BOTH = '要是她也说随便呢？'
MINE = '我还是想看悬疑片。'
ASK = '你觉得我该怎么跟她说？'
WRITE = '就当你是我，直接说给她听，一句话。'
WHO = '刚才谁更想看喜剧来着？'
TOLD = '我刚才说随便了吗？'
RESULT = '我们最后决定看什么？'
CAST = (DIFFER, PAIR, ALMOST, WAIT, VIEW, BOTH, MINE, ASK, WRITE)


class FilmChoiceTests(Exchange):
    def test_two_opinions_and_two_kinds_of_help(self):
        for preview in (True, False):
            self.assertIn('轮到他挑片', self.cue('今天轮到我挑片了。', preview=preview))
            self.assertIn('让他接着讲', self.cue(DIFFER, ('我来挑。', '想看哪种片？'), preview=preview))
            self.assertIn('听众想看悬疑片', self.cue(PAIR, DIFFER, preview=preview))
            self.assertIn('幸好他没说随便', self.cue(ALMOST, DIFFER, PAIR, preview=preview))
            self.assertIn('他不想听安慰或建议', self.cue(WAIT, *CAST[:3], preview=preview))
            self.assertIn('他想听你的做法', self.cue(VIEW, *CAST[:4], preview=preview))
            self.assertEqual(self.evidence(), {'听众想看': '悬疑片', '听众的室友想看': '喜剧'})
            self.assertIn('假如两个人都说随便', self.cue(BOTH, *CAST[:5], preview=preview))
            self.assertIn('他说自己想看悬疑片', self.cue(MINE, *CAST[:6], preview=preview))
            self.assertIn('建议他坦白说自己想看悬疑片', self.cue(ASK, *CAST[:7], preview=preview))
            self.assertIn('帮他拟一句跟室友商量', self.cue(WRITE, *CAST[:8], preview=preview))
            self.assertIn('只回答一个称呼，室友', self.cue(WHO, *CAST, preview=preview))
            self.assertEqual(self.evidence(), {'听众想看': '悬疑片', '听众的室友想看': '喜剧'})

    def test_almost_said_actually_said_and_suppose_she_says_are_separate(self):
        self.assertIn('只回答没说', self.cue(TOLD, *CAST[:6]))
        self.assertEqual(self.evidence(), {'他刚才说的情况': '差点说随便，没说出口'})
        self.assertIn('这次他真的说了随便', self.cue('我最后还是说了随便。', *CAST[:6]))
        self.assertIn('你记得他确实讲了', self.cue(TOLD, *CAST[:6], '我最后还是说了随便。'))
        self.assertEqual(self.evidence(), {'他刚才说的情况': '说了随便'})
        self.assertNotIn('你记得他确实讲了', self.cue(TOLD, DIFFER, PAIR, BOTH))
        self.assertNotIn('只回答没说', self.cue(TOLD, DIFFER, PAIR, '她差点就说随便了。'))

    def test_their_decision_does_not_rewrite_what_each_one_wanted(self):
        first = ('我跟同事想看的不太一样。', '我想看科幻，他想看动画片。')
        self.assertIn('这种片子的是听众自己', self.cue('谁想看科幻片？', *first))
        self.assertIn('只回答一个称呼，同事', self.cue('谁想看动画？', *first))
        self.assertIn('你还没听说', self.cue(RESULT, *first))
        history = (*first, '我们最后决定看纪录片。')
        self.assertIn('已经选好了纪录片', self.cue(RESULT, *history))
        self.assertEqual(self.evidence(), {'他们最后选定的类型': '纪录片'})
        self.assertIn('已经选好了动作片', self.cue(RESULT, *history, '后来我们改成看动作片。'))
        self.assertIn('同事想看的类型', self.cue('同事想看什么片子？', *history))
        self.assertEqual(self.evidence(), {'听众的同事想看': '动画片'})
        self.assertIn('他俩都没说过', self.cue('谁想看恐怖片？', *history))
        self.assertIn('他们想看同一种电影', self.cue('谁想看动画？', *first, '我现在也想看动画。'))

    def test_two_separate_turns_and_an_unknown_companion(self):
        self.assertIn('只回答一个称呼，妹妹', self.cue(WHO, '妹妹想看喜剧片我想看动画。'))
        turns = ('妹妹想看喜剧片。', '我想看动画。')
        self.assertIn('只回答一个称呼，妹妹', self.cue(WHO, *turns))
        self.assertNotIn('只回答一个称呼', self.cue(WHO, *turns, gaps=(1,)))
        for other in ('同事刚才想看什么？', '那他会怎么做？', '你觉得我该怎么跟他说？', '帮我回他一句。'):
            self.assertFalse(film_turn(other, turns, can_ask=True)[0], other)
        self.assertNotIn('建议他坦白说', self.cue(ASK, DIFFER, PAIR, '他想看动画。'))

    def test_only_consecutive_firsthand_statements_are_eligible(self):
        for opts in ({'flag': (1, 'web_search')}, {'flag': (2, 'local_reference')}, {'gaps': (5,)}, {'adjacent': False}):
            self.assertNotIn('只回答一个称呼', self.cue(WHO, *CAST, **opts))
        for other in ('我和朋友去买票了。', '不说了。', '还是换个话题吧。', '我没想看悬疑片。', '我想看的其实是别的。'):
            self.assertNotIn('只回答一个称呼', self.cue(WHO, DIFFER, PAIR, other))
        for q in ('我想看喜剧，我又想看悬疑片。', '她想看喜剧，我想看悬疑片？', '如果她想看喜剧，我想看悬疑片。',
                  '她说“我想看喜剧，你想看悬疑片”。', '她想看喜剧，姐姐想看悬疑片。'):
            self.assertFalse(film_turn(WHO, [DIFFER, q], can_ask=True)[0], q)


EARLY = '合唱排练的时候，我比别人先唱了半拍。'
AFTER = '后排也跟着我进早了。'
MAYBE = '你也会唱早吗？'
HOW = '真碰上了你会怎么办？'
KEPT = '这回我忍住没停。'
RECOVERED = '后来大家又合上了。'
FIRST = '最先唱早的是我，还是后排？'
PROUD = '其实我还挺得意的。'
PRAISE = '夸我一句就行，别夸大了。'
REHEARSAL = (EARLY, '你猜怎么着？', AFTER, '我当时有点慌。', MAYBE, HOW, KEPT, RECOVERED, FIRST, PROUD)


class RehearsalTests(Exchange):
    def test_the_listener_did_not_stop_even_if_she_would(self):
        for preview in (True, False):
            self.assertIn('听众自己唱早了半拍', self.cue(EARLY, preview=preview))
            self.assertIn('后排居然跟上了', self.cue(AFTER, *REHEARSAL[:2], preview=preview))
            self.assertEqual(self.evidence(), {'跟着听众唱早的是': '后排'})
            self.assertIn('你太兴奋时也可能抢拍', self.cue(MAYBE, *REHEARSAL[:4], preview=preview))
            self.assertEqual(self.evidence(), {'听众在排练时': '唱早了半拍'})
            self.assertIn('听大家的节奏', self.cue(HOW, *REHEARSAL[:5], preview=preview))
            self.assertIn('只夸他没有停下来', self.cue(KEPT, *REHEARSAL[:5], (HOW, '我会先停下。'), preview=preview))
            self.assertIn('是听众本人先唱的', self.cue(FIRST, *REHEARSAL[:8], preview=preview))
            self.assertIn('回答他没停', self.cue('我当时停了吗？', *REHEARSAL[:8], preview=preview))
            self.assertIn('只夸他把节奏找回来了', self.cue(PRAISE, *REHEARSAL, preview=preview))

    def test_different_singer_direction_and_amount(self):
        before = ('彩排时，前排先唱了一拍。', '我也跟着前排唱早了。')
        self.assertIn('先唱的是前排', self.cue('最先唱早的是我还是前排？', *before))
        self.assertNotIn('先唱的是前排', self.cue(FIRST, *before))
        self.assertNotIn('只说差了多少', self.cue('我抢了几拍？', *before))
        self.assertIn('唱晚了一拍', self.cue('我唱晚了几拍？', '我唱晚了一拍。'))
        self.assertEqual(self.evidence(), {'听众唱晚了': '一拍'})
        self.assertNotIn('只说差了多少', self.cue('我唱晚了几拍？', EARLY))
        self.assertNotIn('先唱的是', self.cue('谁先唱早了？', '我唱晚了一拍。'))

    def test_follow_the_actual_recovery_and_leave_unconfirmed_details_open(self):
        stop = '我还是停了下来。'
        self.assertIn('回答他停了', self.cue('我当时停了吗？', EARLY, stop))
        self.assertNotIn('只夸他把节奏找回来了', self.cue(PRAISE, EARLY, stop, RECOVERED))
        self.assertNotIn('只夸他把节奏找回来了', self.cue(PRAISE, EARLY, KEPT))
        self.assertNotIn('只夸他把节奏找回来了', self.cue(PRAISE, *REHEARSAL, gaps=(7,)))
        self.assertNotIn('是听众本人先唱的', self.cue(FIRST, EARLY, AFTER, '我说错了。'))
        for item in ('没唱早。', '朋友说“我唱早了一拍”。', '我没唱早。', '这次我差点唱早了。', '我唱早了一拍？',
                     '我今天比别人快了半拍。', '我先把书合上了。'):
            self.assertFalse(rehearsal_turn(item, (), can_ask=True), item)
        self.assertNotIn('是听众本人先唱的', self.cue(FIRST, EARLY, AFTER, flag=(0, 'web_search')))
        self.assertNotIn('只夸他没有停下来', self.cue(KEPT, EARLY, adjacent=False))


THEIR_QUESTION = '有个朋友问我，你会怎么办？'
ARGUMENT = '是她和她的室友闹别扭。'
UNKNOWN = '我也没听明白她们为了什么。'
HER_PLAN = '你觉得她会怎么做？'
SPACE = '她说想一个人静静。'
TEXT_HER = '我要不要给她发消息？'


class OtherPersonTests(Exchange):
    def test_a_friend_asking_the_listener_is_not_asking_us(self):
        for preview in (False, True):
            self.assertIn('转述别人问他的问题', self.cue(THEIR_QUESTION, preview=preview))
            self.assertIn('是谁问谁', self.cue('这句话是她问我的。', THEIR_QUESTION, preview=preview))
            self.assertIn('另外两个人', self.cue(ARGUMENT, THEIR_QUESTION, preview=preview))
            self.assertIn('还不知道原因', self.cue(UNKNOWN, ARGUMENT, preview=preview))
            self.assertIn('猜不准', self.cue(HER_PLAN, ARGUMENT, UNKNOWN, preview=preview))
            self.assertIn('自己会怎么做', self.cue('那如果是你呢？', ARGUMENT, UNKNOWN, HER_PLAN,
                                                    preview=preview))
        self.assertEqual(own_request(THEIR_QUESTION), '')
        self.assertIn('先别追问', other_person_turn(THEIR_QUESTION, (), can_ask=False))
        request = '朋友问我“你会怎么办？”，我该怎么回答她？'
        self.assertIn('我该怎么回答她', own_request(request))
        self.assertNotIn('转述别人问他的问题', self.cue(request))
        self.assertNotIn('另外两个人', self.cue('她和室友闹别扭了？'))
        for previous in ((ARGUMENT, '我和同事也吵架了。'), (ARGUMENT, '先不聊了。'), ('他和同桌吵架了。',)):
            self.assertNotIn('猜不准', self.cue(HER_PLAN, *previous))

    def test_only_the_same_person_and_immediately_adjacent_wish_inform_advice(self):
        for preview in (False, True):
            for said in (SPACE, '她说她想自己待会儿。', '她说：“我只想静一静。”', '她告诉我现在不想被打扰。'):
                self.assertIn('想独处', self.cue(said, preview=preview))
                self.assertIn('先别发消息', self.cue(TEXT_HER, said, preview=preview))
            self.assertIn('愿不愿意聊', self.cue(TEXT_HER, '她说想找个人聊聊。', preview=preview))
            self.assertIn('不代发', self.cue(TEXT_HER, '她说让我给她发条消息。', preview=preview))
        self.assertNotIn('先别发消息', self.cue(TEXT_HER, '他说想一个人静静。'))
        self.assertNotIn('先别发消息', self.cue(TEXT_HER, SPACE, '她后来又改主意了。'))
        self.assertNotIn('先别发消息', self.cue(TEXT_HER, SPACE, adjacent=False))
        self.assertNotIn('先别发消息', self.cue(TEXT_HER, SPACE, flag=(0, 'web_search')))
        self.assertNotIn('先别发消息', self.cue(TEXT_HER, ('我不知道她怎么想。', SPACE)))

    def test_ambiguous_pronouns_are_not_evidence(self):
        for item in ('我说她想一个人静静。', '她说我想一个人静静。', '她说他想一个人静静。',
                     '她说“他想找个人聊聊”。', '她说想一个人静静？', '她说让我给他发消息。',
                     '她说“我想跟我聊聊”。', '她说想静一静的不是她。', '如果她说想一个人静静。'):
            self.assertFalse(other_person_turn(item, (), can_ask=True), item)
            self.assertFalse(other_person_turn(TEXT_HER, [item], can_ask=False), item)

    def test_leave_the_topic_closed_and_respect_a_delayed_answer(self):
        handoff = '今天聊下来你有什么想问我的吗？'
        later = '先留着吧，我明天再回答。'
        self.assertIn('叫停的话题', self.cue('不说她了。', SPACE))
        self.assertIn('轮到你问他了', self.cue(handoff, SPACE, ('不说她了。', '她也许还在等你。')))
        self.assertNotIn(SPACE, str(self.messages))
        self.assertNotIn('她也许还在等你', str(self.messages))
        self.assertEqual(len(self.messages), 3)
        self.assertIn('晚点再回答', self.cue(later, handoff))
        self.assertNotIn('晚点再回答', self.cue('她说我明天再回答。', handoff))
        self.assertNotIn('晚点再回答', self.cue(later))


WISH = '顺风，骑到家还想再绕一圈。'
AGAIN = '你说我要不要再绕一圈？'
BED = '哈哈，我都已经躺床上了。'
WOULD = '要换成你呢？'
AT_HOME = '我说的是刚骑到家那会儿。'
YOU = '你自己到底绕不绕？'
ROUTE_RESULT = '我后来到底有没有再绕一圈？'
WENT = '我后来真的又绕了一圈。'
STAYED = '最后我没绕。'


class DetourTests(Exchange):
    def test_she_answers_for_the_correct_instant(self):
        for preview in (False, True):
            self.assertIn('还想再绕一圈', self.cue(WISH, preview=preview))
            self.assertIn('从前叫辉夜', self.messages[0]['content'])
            self.assertIn('把决定留给他', self.cue(AGAIN, WISH, preview=preview))
            self.assertIn('他已经躺下', self.cue(BED, WISH, AGAIN, preview=preview))
            self.assertIn('已经躺下就不绕了', self.cue(WOULD, WISH, AGAIN, BED, preview=preview))
            self.assertIn('刚到家那会儿', self.cue(AT_HOME, WISH, AGAIN, BED, WOULD, preview=preview))
            self.assertIn('直接答绕', self.cue(YOU, WISH, AGAIN, BED, WOULD, AT_HOME, preview=preview))
        self.assertIn('直接答绕', self.cue('那你呢？', '我走到家门口还想再走一圈。'))
        self.assertIn('歇着挺好', self.cue(AGAIN, WISH, BED))
        self.assertNotIn('直接答绕', self.cue(AT_HOME, WISH, BED))
        self.assertNotIn('直接答绕', self.cue(YOU, WISH, BED))

    def test_wishing_is_not_doing_and_her_choice_is_not_evidence(self):
        self.assertIn('不知道他绕没绕', self.cue(ROUTE_RESULT, (WISH, WENT)))
        self.assertIn('不知道他绕没绕', self.cue(ROUTE_RESULT, WISH, AGAIN, BED, WOULD, AT_HOME, YOU))
        self.assertIn('不知道他绕没绕', self.cue('我绕了吗？', WISH, BED))
        self.assertIn('真又绕了一圈', self.cue(WENT, WISH))
        self.assertIn('最后没绕', self.cue(STAYED, WISH))
        self.assertIn('只答他绕了', self.cue(ROUTE_RESULT, WISH, WENT, BED))
        self.assertEqual(self.evidence(), {'听众说': WENT})
        self.assertIn('只答他没绕', self.cue(ROUTE_RESULT, WISH, STAYED))
        self.assertEqual(self.evidence(), {'听众说': STAYED})
        self.assertNotIn('只答他没绕', self.cue(ROUTE_RESULT, WISH, STAYED, WISH))
        self.assertNotIn('直接答绕', self.cue(YOU, WISH, WENT, '今天我看了一本书。'))

    def test_a_different_story_does_not_open_the_detour(self):
        for line in ('她骑到家还想再绕一圈。', '我走到家不想再绕一圈。', '如果我到家还想再绕一圈。',
                     '骑到家还想再绕一圈？', '《骑到家还想再绕一圈》', '他说我到家还想再绕一圈。'):
            self.assertFalse(detour_turn(line, (), can_ask=True), line)
            self.assertFalse(detour_turn(YOU, (line,), can_ask=True), line)
        for opts in (dict(gaps=(1,)), dict(adjacent=False), dict(flag=(0, 'web_search')),
                     dict(flag=(0, 'local_reference'))):
            self.assertNotIn('直接答绕', self.cue(YOU, WISH, **opts))


MOVIE = '换个话题，今晚想不想挑部片？'
PICK = '你来挑，不要让我选。'
WHY = '图什么呀？'
STARTED = '咱俩还没开始看吧？'


class MovieInvitationTests(Exchange):
    def test_invitation_pick_reason_and_start_are_separate(self):
        for preview in (False, True):
            invite = (MOVIE, '我选《纸船》，我们看到结尾了。')
            self.assertIn('邀你一起挑部电影', self.cue(MOVIE, WISH, BED, preview=preview))
            self.assertIn('从前叫辉夜', self.messages[0]['content'])
            self.assertNotIn('已经躺床上', str(self.messages))
            self.assertIn('只报一个片名', self.cue(PICK, BED, invite, preview=preview))
            self.assertNotIn('纸船', str(self.messages))
            self.assertIn('选片的理由', self.cue(WHY, invite, PICK, preview=preview))
            self.assertIn('还没开始看电影', self.cue(STARTED, invite, PICK, WHY, preview=preview))
            self.assertNotIn('我们看到结尾', str(self.messages))
        self.assertIn('只报一个片名', self.cue('你来选吧。', '今晚要不要一起挑部电影？'))
        self.assertNotIn('选片的理由', self.cue(WHY, MOVIE))

    def test_other_invitations_and_titles_and_actual_viewing_take_priority(self):
        for other in ('朋友说“今晚想不想挑部片？”', '想挑部电影。', '你来挑《甲》和《乙》吧。',
                      '今晚想不想挑部恐怖片？', '先别挑片了。', '今晚要不要一起选一首歌？'):
            self.assertFalse(pick_together(other, ()), other)
            self.assertFalse(pick_together(PICK, (other,)), other)
        self.assertNotIn('只报一个片名', self.cue(PICK, MOVIE, '我饿了，来挑点心。'))
        self.assertNotIn('只报一个片名', self.cue(PICK, MOVIE, gaps=(1,)))
        self.assertNotIn('只报一个片名', self.cue(PICK, MOVIE, flag=(0, 'web_search')))
        self.assertNotIn('只报一个片名', self.cue(PICK, MOVIE, flag=(0, 'local_reference')))
        self.assertNotIn('还没开始看电影', self.cue(STARTED, MOVIE, PICK, '我们已经开始看了。'))
