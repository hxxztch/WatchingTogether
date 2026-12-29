"""Keep a short detour to the posters attached to a wait outside a cinema."""
from dataclasses import dataclass, replace
import re
from typing import Optional

from app.ai_contacts import CONTACT, Contact, person_answer
from app.ai_handoffs import in_script
from app.ai_meeting import waiting_at_cinema
from app.ai_poster_detail import detail_followup, detail_turn
from app.ai_posters import POSTER_HABIT, WHO_LOOKS, Posters, described, expressed_curiosity, poster_update
from app.ai_sharing import short_statement


_VENUE = r'(?:(?:电影院|影院)(?:门口|大厅|外面))'
_DISPLAY = re.compile(rf'{_VENUE}(?:贴着|挂着|有)两张(?:电影)?海报')
_ART = re.compile(rf'我(?:现在)?(?:(?:正在|正|在){_VENUE}?看着?|看着)电影海报')
_TWO = re.compile(r'(?:门口|这里|这儿|眼前)?(?:贴着|挂着|有)两张(?:电影)?海报')
_PICK = re.compile(r'(?:那|换成|如果是|要是)?你(?:会|想|要|更|最|先|愿意|比较|自己|来){0,3}'
                   r'(?:挑|选|喜欢|看|看中|想看)(?:哪一?[张部个](?:海报|电影)?|左边还是右边|哪边)')
_LIKE = re.compile(r'你(?:也|平时|也会|会|是不是|最|一般|都|先){0,4}(?:爱|喜欢|想|会)?'
                   r'(?:看|研究)(?:电影)?海报(?:的?哪(?:里|儿|个部分|一点)|的?什么(?:地方)?)?吗?')
_FIRST_LOOK = re.compile(r'你(?:平时)?看(?:电影)?海报(?:时|的时候)?(?:会|一般|一般会)?先(?:看|找)(?:什么|哪里|哪儿)')
_RECALL = re.compile(r'(?P<who>你|我)(?:刚才|刚刚|之前)说(?:(?P=who)|自己)?会?先(?:看|找)(?:什么|哪里|哪儿)(?:来着)?')
_OTHER = re.compile(r'那?(?P<who>我|你)(?:自己)?呢')
_ONLY = re.compile(r'(?:只说|就说|只要)(?:你(?:刚才)?(?:选|挑|喜欢)的那张|答案)')
_SECOND = re.compile(r'[，,。？? ]+')
_UNKNOWN = re.compile(r'(?:可是|可|但)?我?(?:都|又|可|也|刚才|还){0,3}没(?:有)?(?:跟你说|告诉你|说|提过)'
                      r'(?:这里)?(?:有什么电影|有什么片子|电影的名字|片名|有哪些电影|海报上有什么|哪几张|有什么海报)')
_SEEN = re.compile(r'(?:那)?你(?:刚才|是不是真|是不是|真的?|亲眼|能|也|已经){0,3}看(?:得)?(?:到|见)(?:了|过)?'
                   r'(?:那两张|这两张|那张|这张)?(?:海报)?了?吗?')
_NAME = re.compile(r'(?:那|你知道|所以|这部|你说|[，, ]){0,4}(?:电影|片子|片名)(?:叫|是)什么(?:名字)?吗?')
_PLOT = re.compile(r'你(?:又|只|是|在|刚才){0,4}猜(?:的)?剧情吗?')
_POSTER = re.compile(r'我说的是(?:电影)?海报')
_GUESS = re.compile(r'(?:那)?你猜猜?我(?:会|更|最|想)?(?:喜欢|想看|选|挑)哪一?张(?:海报)?')
_YOU = re.compile(r'(?:那)?你(?:刚才|刚刚|之前|自己)?(?:选|挑|喜欢)(?:了|的|的是)?哪一?张(?:海报)?(?:来着)?')
_ME = re.compile(r'(?:那|还记得|你还记得|刚才|所以|[，, ]){0,4}我(?:刚才|刚刚|之前|自己)?'
                 r'(?:选|挑|喜欢)(?:了|的|的是)?(?:哪一?张(?:海报)?|什么)(?:来着|吗)?')
_ARRIVAL = re.compile(rf'(?P<who>{CONTACT}|[他她])(?:刚刚?|终于)?(?:(?P<no>还没)(?:来|到)|(?:来|到)了)')
_WHO_CAME = re.compile(r'(?:那|刚才)?谁(?:刚刚?|终于)?(?:(?P<no>还没)(?:来|到)|(?:来|到)了)(?:来着)?')
_HERE = re.compile(rf'(?:(?P<who>{CONTACT}|[她他])|人)(?:来|到)了(?:吗|没|没有)')
_WAITING = re.compile(r'(?:你记得|还记得|你还记得)?我(?:刚才)?在?等(?:的是?)?谁(?:来着|吗)?')
_LEAVING = re.compile(r'(?:好啦|好|那|[，, ]){0,3}我(?:们|俩)?(?:要|先|得)?(?:进场|进去了|去看电影|去看了|进场看电影)了?')
_BYE = re.compile(r'(?:好|好啦|那|嗯|[，, ]){0,3}(?:回头|待会儿?|下次|一会儿?)再?聊')
_CANDIDATE = re.compile(r'海报|电影|片名|剧情|先看|先找|[我你](?:自己)?呢|哪|喜欢|看见|看到|等|左|右|选|挑|门口|'
                        r'进场|[张部]|为什么|为啥|来了|到了|还没|聊|进去|去看了|理由|怎么想的')


@dataclass(frozen=True)
class Foyer:
    person: Optional[Contact] = None
    posters: Optional[Posters] = None
    focus: str = ''
    my_focus: str = ''
    topic: str = ''
    arrived: Optional[bool] = None
    leaving: bool = False


def foyer_followup(line):
    return len(line) <= 72 and bool(_CANDIDATE.search(line) or detail_followup(line))


def poster_reply_used(line, reply):
    """Only mark replies used for her own choice, habit or expressed curiosity."""
    q = line.strip().rstrip('？?。.!！呢呀啊吧啦~～ ')
    asks = _LIKE.fullmatch(q) or _FIRST_LOOK.fullmatch(q)
    other = _OTHER.fullmatch(line.strip().rstrip('？?。.!！呀啊吧啦~～ '))
    return bool(_PICK.fullmatch(q) or (other and other['who'] == '你')
                or (asks and POSTER_HABIT.fullmatch(_as_statement(reply)))
                or (expressed_curiosity(reply) and re.search('为什么|为啥|怎么|理由|喜欢', q)))


def _as_statement(line):
    return short_statement(line).rstrip('.')


def _choose(state, reply, *, guessing, can_ask):
    posters = state.posters
    if not posters:
        if can_ask:
            return state, '还没听说有什么海报，先问他一句“你面前有哪几张呀？”', {}
        return state, '还不知道有哪几张海报。只说“我还不知道有哪几张呢”，不追问。', {}
    if guessing:
        cue = '你在猜他喜欢哪张海报。只猜一个画面，用“我猜你喜欢”开头，十来个字，不追问。'
    else:
        pick = posters.pick(reply)
        selected = replace(posters, mine=pick, wondered=bool(pick and expressed_curiosity(reply)))
        state = replace(state, posters=selected, topic='pick')
        cue = '他在等你选一张海报。用“我选”加画面中的东西作答。只说选中的东西，不评价。'
    return state, cue, posters.data


def _recall_choice(state, mine, question=''):
    state = replace(state, topic='recall' if mine else 'theirs')
    posters = state.posters
    if mine:
        pick = posters.mine if posters else ''
        answer = f'我选的是{pick}那张' if pick else '我还没选好'
        return state, f'他在问你上一次的选择。只说“{answer}”。', {}
    if not posters or not posters.theirs:
        return state, '他在问自己的选择。只说“我还不知道”。', {}
    answer = posters.recall(question)
    return state, f'他在问自己刚才挑的海报。直接回答他。只说“{answer}”。', {}


def _opinion(state, cue, reply):
    posters = state.posters
    if not posters.wondered and expressed_curiosity(reply):
        posters = replace(posters, wondered=True)
    return replace(state, posters=posters, topic='pick'), cue, {}


def _choice_followup(state, q, reply, can_ask, topic, other):
    posters = state.posters
    if answer := posters.compare(q):
        return replace(state, topic='comparison'), f'他要核对两人的选择。只说“{answer}”。', {}
    if who := posters.check_owner(q):
        return _recall_choice(state, who == '你', q)
    if cue := posters.assumption(q, topic):
        return state, cue, {}
    # A bare "and you?" inherits the last question or invitation.
    if other and topic in ('share', 'recall', 'theirs', 'pick', 'comparison'):
        mine = other['who'] == '你'
        if topic in ('recall', 'theirs', 'comparison') or not mine:
            return _recall_choice(state, mine)
        if not posters.mine:
            return _choose(state, reply, guessing=False, can_ask=can_ask)
        return _opinion(state, posters.impression(sharing=True), reply)
    if not posters.mine:
        return None
    parts = _SECOND.split(q, maxsplit=1)
    if len(parts) == 2 and (_PICK.fullmatch(parts[0]) or _YOU.fullmatch(parts[0])):
        if _ONLY.fullmatch(parts[1]):
            return _recall_choice(state, True)
        if cue := posters.reason(parts[1], about_choice=True):
            return _opinion(state, cue, reply)
    if _PICK.fullmatch(q):
        if '喜欢' in q:
            return _opinion(state, posters.impression(sharing=True), reply)
        return _recall_choice(state, True)
    if _ONLY.fullmatch(q):
        return _recall_choice(state, True)
    if cue := posters.reason(q, about_choice=topic in ('share', 'recall', 'pick')):
        return _opinion(state, cue, reply)
    return None


def _questions(state, q, reply, can_ask, topic, other):
    if state.posters and (choice := _choice_followup(state, q, reply, can_ask, topic, other)):
        return choice
    if _PICK.fullmatch(q) or _GUESS.fullmatch(q):
        return _choose(state, reply, guessing=bool(_GUESS.fullmatch(q)), can_ask=can_ask)
    if _LIKE.fullmatch(q) or _FIRST_LOOK.fullmatch(q):
        if own := POSTER_HABIT.fullmatch(_as_statement(reply)):
            state = replace(state, my_focus=own['part'], topic='habit')
        if any(word in q for word in ('哪里', '哪儿', '哪一', '哪个', '什么', '先看')):
            return state, '你在分享看海报的习惯。用“我先看”起头，只说先看画面还是先找片名。', {}
        return state, '你喜欢看海报。和他说“我爱遮住片名，看看自己猜得中不”。', {}
    if _NAME.fullmatch(q):
        return state, '他没有说过片名。只答“片名我还不知道”。', {}
    if _PLOT.fullmatch(q):
        return state, '从海报想象出来的情节也只能是猜的。只说“剧情我只能猜呀”。', {}
    if _SEEN.fullmatch(q) or (state.posters and state.posters.asks_to_see(q)):
        if topic in ('detail', 'guess', 'unknown'):
            state = replace(state, topic=topic)
        return state, '他那边的海报你没看到。只说“我没看到呀”。', {}
    if _YOU.fullmatch(q):
        return _recall_choice(state, True)
    if _ME.fullmatch(q):
        return _recall_choice(state, False, q)
    if who := WHO_LOOKS.fullmatch(q):
        state = replace(state, topic='habit')
        part = who['part']
        if part == state.focus == state.my_focus:
            answer = f'咱俩都会先看{part}'
        elif part == state.focus:
            return state, f'他在问自己刚才说的习惯。直接回答他。只说“你会先看{part}”。', {}
        elif part == state.my_focus:
            answer = f'我会先看{part}'
        else:
            answer = '我还不知道呢'
        return state, f'他问的是刚才谁说过这个习惯。直接回答他。只说“{answer}”。', {}
    if state.person:
        name = state.person.name
        if _WAITING.fullmatch(q):
            return state, person_answer(name), {}
        who = _WHO_CAME.fullmatch(q)
        status = _HERE.fullmatch(q)
        if who or (status and state.person.matches(status['who'])):
            if state.arrived is None:
                return state, '他还没说等的人到了没有。只说“我还不知道呢”。', {}
            if who and bool(who['no']) != state.arrived:
                return state, person_answer(name), {}
            answer = name + ('到了' if state.arrived else '还没到')
            return state, f'他说过在电影院等人。只说“{answer}”。', {}
    return None


def _step(state, line, reply='', *, can_ask=False):
    s = _as_statement(line)
    if _DISPLAY.fullmatch(s) or _ART.fullmatch(s):
        state = replace(state, posters=None, focus='', my_focus='', topic='') if state and not state.leaving else Foyer()
    if _ART.fullmatch(s):
        cue = ('他在看电影海报。你想问他海报上什么最显眼。只问“第一眼看见了什么？”' if can_ask else
               '他说在看电影海报。你爱玩把片名遮住的游戏。只说“我喜欢先把片名挡住”。')
        return state, cue, {}
    if not state:
        return None
    if state.leaving:
        if _BYE.fullmatch(s):
            return state, '他去看电影了。只说“好，回头聊”。', {}
        return None
    raw = line.strip().rstrip('？?。.!！呀啊吧啦~～ ')
    other = _OTHER.fullmatch(raw)
    topic = state.topic
    asking = _RECALL.fullmatch(raw) or (topic == 'habit' and other)
    if asking:
        mine = asking['who'] == '你'
        part = state.my_focus if mine else state.focus
        if not part:
            return None
        answer = ('我' if mine else '你') + '会先看' + part
        subject = '你' if mine else '自己'
        cue = f'他在问{subject}刚才说的习惯。直接回答他。只说“{answer}”。'
        return replace(state, topic='habit'), cue, {}
    if topic:
        state = replace(state, topic='')
    if _LEAVING.fullmatch(s):
        return replace(state, leaving=True), '他要去看电影了。只说“去吧，看得开心呀”。', {}
    if state.person and (arrival := _ARRIVAL.fullmatch(s)):
        if not state.person.matches(arrival['who']):
            return None
        if arrival['no']:
            return replace(state, arrived=False), '他等的人还没到。想陪他等，跟他说“那我再陪你等一会儿”。', {}
        return replace(state, arrived=True), '他等的人到了。只说“啊，来啦”。', {}
    if _DISPLAY.fullmatch(s) or _TWO.fullmatch(s):
        cue = '他眼前有两张海报。只问“两张都画的什么呀？”' if can_ask else '他提到了两张海报。你很好奇画的什么。只说“我有点好奇了”，不追问。'
        return replace(state, posters=None), cue, {}
    if posters := described(s):
        cue = '他描述了两张海报。你想和他各选一张，先卖个关子。只说“我好像有点偏心了”。'
        return replace(state, posters=posters), cue, posters.data
    if _UNKNOWN.fullmatch(s):
        return state, '你还不知道片名。只说“对呀，片名我还不知道呢”。', {}
    if _POSTER.fullmatch(s):
        return state, '他想聊海报。只说“嗯，咱们就聊海报”。', {}
    if fav := POSTER_HABIT.fullmatch(s):
        part = fav['part']
        cue = f'他说起看海报的习惯。你想试试他的看法。用“下回我也”起头，只说下次先看{part}。到这里就停。'
        return replace(state, focus=part, topic='habit'), cue, {}
    q = line.strip().rstrip('？?。.!！呢呀啊吧啦~～ ')
    if state.posters:
        found = poster_update(state.posters, s, q) or detail_turn(state.posters, s, q, topic, can_ask=can_ask)
        if found:
            posters, cue, topic = found
            return replace(state, posters=posters, topic=topic), cue, {}
    return _questions(state, q, reply, can_ask, topic, other)


def foyer_turn(question, previous, replies, *, can_ask):
    if not foyer_followup(question) or in_script(previous[-1:]):
        return '', {}
    state = None
    for i, line in enumerate(previous):
        if in_script(previous[max(0, i-1):i]) or not foyer_followup(line):
            state = None
        elif person := waiting_at_cinema(line):
            state = Foyer(person)
        else:
            turn = _step(state, line, replies[i])
            state = turn[0] if turn else None
    turn = _step(state, question, can_ask=can_ask)
    return turn[1:] if turn else ('', {})
