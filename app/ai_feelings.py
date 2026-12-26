"""A listener can report other people's impressions before saying how they feel.

Read only explicit, adjacent statements. Never infer a mood from an event, a
denial or the assistant's reaction. No state from this exchange is persisted.
"""
import re

from app.ai_persona import asked_for_company, listening_context
from app.ai_sharing import ListenerFact, short_statement


_PEOPLE = r'(?:大家|别人|周围的人|身边的人|所有人|同学们?|同事们?|父母|朋友们?|队友们?|同桌|室友|老师|[他她]们?)'
_FEELING = r'(?:难过|伤心|失望|失落|沮丧|紧张|难受|生气|害怕|舍不得|轻松|放松|高兴|开心|兴奋|激动|感动|惊喜|遗憾|不开心|不高兴)'
_DEGREE = r'(?:有一?点点?|有些|挺|很|可|特别|非常|这么|那么|真|太)?'
_THINK = re.compile(
    _PEOPLE + r'(?:都|还|也|全|好像){0,3}(?:觉得|以为|认为|猜|担心)我(?:应该|一定|会|肯定|得|现在|在){0,3}'
    + _DEGREE + _FEELING + r'[了的]?')
_LEAD = r'(?:其实|不过|可是?|但是?|结果|说真的|说实话|反而|现在|今天|这次|这回|[，,。 ]){0,5}'
_SELF = re.compile(
    _LEAD + r'我(?:自己|倒|反而|其实|倒是|反倒|现在|今天|这次|真的|才|却|还|觉得|感觉|是|突然){0,4}'
    + rf'(?P<degree>{_DEGREE})(?P<mood>{_FEELING}|松了?一?口气)(?:了|的)?')
_DENIAL = re.compile(
    _LEAD + r'(?:我(?:其实|也|真的|倒|自己|并|现在|反而){0,3}|也)'
    r'(?:没有|并不|没|不觉得|不是)(?:觉得|感到|那么|很|特别|有多|在){0,3}' + _FEELING + r'的?')
_UNSURE = re.compile(
    r'(?:就是|只是|其实|不过|也|我|自己|有点|还|现在|这会儿|心里|[，, ]){0,8}'
    r'(?:说不上来|说不清楚?|不知道怎么形容)(?:是什么(?:心情|感觉)|自己的心情)?')
_STAGE = re.compile(
    r'(?:因为|其实|就是|主要是|毕竟|[，, ]){0,3}(?P<self>我)?(?:从小|一直|都|特别|很|有点|还|挺|比较){0,4}'
    r'(?:很?怕|害怕)(?:上台(?:演出|表演|唱歌|说话|发言)?|登台|当众(?:发言|说话|讲话|演讲)|'
    r'当着(?:这么|那么|很)?多人(?:的面|面前)(?:发言|说话|讲话|演讲))')
_AFFIRM = re.compile(r'(?:嗯嗯?|唔|是啊|对呀|是这样的|对的|是的)')
_CHECK = re.compile(
    r'(?:那|所以|你|觉得|刚才|[，, ]){0,5}我(?:刚才|自己|真|真的|其实|是|在|很|有点){0,5}'
    r'(?P<asked>' + _FEELING + r')(?:了|的)?[吗么嘛]')
_TROUBLE = re.compile(r'(?:我|今天|刚才|现在|[，, ]){0,4}有一?件事(?:让|弄得)?我(?:心里)?有(?:一?点|些)(?:堵|闷|烦|难受)')
_CHANGE = re.compile(
    r'(?:我|这次|今天|原本|本来|刚才|我们|[，, ]){0,4}'
    r'(?:(?:准备|练|排练|彩排|训练)(?:好|完|过)?了(?:好?几|[一二两三四五六七八九十\d]{1,2}|大半|半|整整一)'
    r'(?:个)?(?:星期|礼拜|月|天|周|晚上|小时)(?:的|[，, ]*(?:结果|没想到|可是|却|谁知道)?[，, ]*))?'
    r'(?:今天|明天|今晚|周末|原定)?的?(?:演出|表演|排练|彩排|比赛|辩论赛|运动会|节目|活动)'
    r'[，, ]*(?:却|突然|临时|被|刚刚?|又|给|通知){0,4}(?:取消|撤掉|撤|砍掉|砍)了')
_MILESTONE = re.compile(
    r'(?:(?:这个月|下个月|下周|明天|过几天)我|我(?:这个月|下个月|下周|明天|过几天)?)'
    r'(?:快|就|快要|准备|马上|要){1,3}(?:搬家|转学|毕业|换学校|换工作|搬到新家)了')
_ANOTHER_CHANCE = re.compile(
    r'(?:今天|明天|这周|下周|下星期|下个月|周末)?(?:我们|我)?(?:还|又)?(?:可以|能|有机会)'
    r'(?:再|重新)?(?:演|演出|表演)一(?:次|场)')
_FRIEND = re.compile(
    r'我?(?:刚才?|刚刚|今天|上午|下午|刚刚才)?(?:和|跟)(?:我|一[个位])?朋友'
    r'(?:聊了(?:一?会儿?|几句|天)|说了(?:一?会儿?话|几句话))')
_THEIR_MOOD = re.compile(
    r'(?P<person>我的?朋友|朋友|(?P<pronoun>她|他))(?:刚才|也|倒是|还)?'
    r'(?:说(?:自己|(?P=pronoun))?(?:觉得|感觉)?|觉得|感觉)?'
    + rf'(?P<degree>{_DEGREE})(?P<mood>{_FEELING}|松了?一?口气)(?:了|的)?')
_LOW = ('难过', '难受', '伤心', '失落', '失望', '沮丧', '不开心', '不高兴')
_APART = re.compile(
    r'(?:我和她|我跟他|我跟她|我和他|我们俩?|我俩)(?:说|聊|讲)的(?:根本|其实|本来|并)?'
    r'(?:不是一回事|不是同一件事|是两件(?:不同的)?事)')
_TICKET = re.compile(
    r'(?P<who>我朋友|我的朋友|朋友|她|他|我)(?:这次|刚刚?|终于|已经|总算|也){0,3}'
    r'(?P<got>买|抢|拿|订)到了?(?:我?想看的|那张|一张|两张|那场|喜欢的){0,2}'
    r'(?:演出|电影|音乐会|演唱会|话剧|音乐节|比赛|的)?票')
_MISSED = re.compile(
    r'(?P<who>我朋友|我的朋友|朋友|她|他|我)(?:这次|却|还是|也|竟然|就){0,3}(?:没|没能|没有)'
    r'(?:买|抢|拿|订)到票?')
_WHO = re.compile(
    r'(?:那|所以|[，, ]){0,3}(?:刚刚?|刚才|之前)?(?:说|觉得|说自己)?' + _DEGREE
    + rf'(?P<mood>{_FEELING})的(?:人)?是(?:谁|哪一?个)')
_WHO_SAID = re.compile(
    r'(?:那|所以|[，, ]){0,3}(?:刚刚?|刚才|之前)?谁(?:刚刚?|刚才|之前)?(?:说|觉得|说自己)'
    + _DEGREE + rf'(?P<mood>{_FEELING})(?:了|的)?')
_ABOUT = re.compile(r'(?:那|那么|所以|[，, ]){0,3}(?P<who>我朋友|我的朋友|朋友|她|他|我)(?:自己)?呢')
_HOW_TO_SAY = re.compile(
    r'(?:那|我|该|要|应该|现在|[，, ]){0,4}怎么(?:跟|和|对)(?P<who>我朋友|我的朋友|朋友|她|他)说'
    r'(?:才|比较|会比较)?好?')


def _self_report(text):
    # "大家以为我很难过，其实我松了口气" contains two different voices.
    # Only a complete, explicitly first-person second clause is evidence.
    if guess := _THINK.match(text):
        text = text[guess.end():]
    text = re.sub(r'^(?:今天|刚才)(?:发生了|出了|有)一?件小?事[，, ]*', '', text)
    return _SELF.fullmatch(text)


def _mood(said, *, detailed=False):
    if not said:
        return ''
    name = '松了口气' if said['mood'].startswith('松') else said['mood']
    return (said['degree'] if detailed else '') + name


def _own_mood(text):
    return _mood(_self_report(text))


def disclosed_feeling(raw):
    return _own_mood(short_statement(raw))


def _plain(question):
    return question.strip().rstrip('。！!？?~～呀啊呢 ')


def _asks_about(question):
    # Keep the final 呢 in a follow-up such as 那我呢.
    return _ABOUT.fullmatch(question.strip().rstrip('。！!？?~～呀啊 '))


def _whose_mood(text):
    match = _WHO.fullmatch(text) or _WHO_SAID.fullmatch(text)
    return match['mood'] if match else ''


def feeling_context_length(question):
    """Limit the wider lookback to follow-ups that actually need both speakers."""
    if len(question) > 80:
        return 2
    text = _plain(question)
    if _whose_mood(text) or _asks_about(question) or _HOW_TO_SAY.fullmatch(text):
        return 8
    if _CHECK.fullmatch(text) or _APART.fullmatch(text):
        return 3
    return 2


def _friend_mood(text, before):
    """Do not turn 'she' into a friend unless the speaker established that link."""
    said = _THEIR_MOOD.fullmatch(text)
    if said and ('朋友' in said['person'] or _FRIEND.fullmatch(before)):
        return said
    return None


def _ticket_pair(first, second):
    """Accept two consecutive results. Getting a ticket never proves a mood."""
    won, lost = _TICKET.fullmatch(first), _MISSED.fullmatch(second)
    if not won or not lost or (won['who'] == '我') == (lost['who'] == '我'):
        return ''
    return lost['who']


def _two_moods(prior):
    """Two speakers can each name a feeling. No arbitrary intervening turns."""
    if prior and _APART.fullmatch(prior[-1]):
        prior = prior[:-1]
    if len(prior) < 2:
        return None, None
    first, second = prior[-2:]
    if mine := _self_report(second):
        return mine, _friend_mood(first, prior[-3] if len(prior) > 2 else '')
    return _self_report(first), _friend_mood(second, first)


def _pair_question(question, previous):
    text = _plain(question)
    advice = _HOW_TO_SAY.fullmatch(text)
    about = _asks_about(question)
    asked = _whose_mood(text)
    if not (advice or about or asked):
        return ''
    turns = previous[-8:]
    followup = _asks_about(turns[-1]) if advice and turns else None
    if followup:
        turns = turns[:-1]
    earlier = _whose_mood(_plain(turns[-1])) if (advice or about) and turns else ''
    if earlier:
        turns = turns[:-1]
    elif about or followup:
        return ''
    recent = [short_statement(q) for q in turns]
    missed = _ticket_pair(*recent[-2:]) if len(recent) >= 2 else ''
    if missed:
        recent = recent[:-2]
    own, friend = _two_moods(recent)
    if not (own and friend):
        return ''
    # A different pronoun may introduce a third person. Do not combine them.
    people = {friend['person'], missed}
    if advice or about:
        people.add((advice or about)['who'])
    if followup:
        people.add(followup['who'])
    if '他' in people and '她' in people:
        return ''
    mine, theirs = _mood(own), _mood(friend)
    if earlier and (mine == earlier) == (theirs == earlier):
        return ''
    if advice:
        if missed and missed != '我' and theirs in _LOW:
            who = advice['who'] if advice['who'] in ('他', '她') else '朋友'
            return '他想安慰没买到票的朋友。你的建议是问问' + who + '愿不愿意聊聊。说得口语一点，短一点。'
        return ''
    if about:
        if about['who'] == '我':
            return ListenerFact('刚才的心情', '自己' + _mood(own, detailed=True))
        return ListenerFact('朋友刚才的心情', '朋友' + _mood(friend, detailed=True))
    if (mine == asked) == (theirs == asked):
        return ''
    if theirs == asked:
        return '他说过是他的朋友' + theirs + '。用“你朋友”来指那个人。只说几个字。'
    return ListenerFact('刚才的心情', '自己' + _mood(own, detailed=True),
                        '他在问' + asked + '的是谁。回答他是他本人。用“你”来称呼他，只说两个字。')


def _previous_mood(previous):
    # One short acknowledgement and one stage-fright explanation may come
    # between the listener's words and a question about those same words.
    recent = [short_statement(line) for line in previous[-3:]]
    if recent and _AFFIRM.fullmatch(recent[-1]):
        recent.pop()
    if recent and _STAGE.fullmatch(recent[-1]):
        recent.pop()
    return _mood(_self_report(recent[-1]), detailed=True) if recent else ''


def feeling_turn(question, previous, *, can_ask=True):
    """Return a cue about one disclosure. The only variable is a named feeling."""
    if len(question) > 100:
        return ''
    if _CHECK.fullmatch(_plain(question)) and (said := _previous_mood(previous)):
        return ListenerFact('刚才的心情', '自己' + said,
                            '他在问自己刚才的心情。用“你刚才说”开头，只说他表达的心情，十个字左右。')
    if pair := _pair_question(question, previous):
        return pair
    text = short_statement(question)
    if not text:
        return ''
    if _TROUBLE.fullmatch(text):
        return '他想讲一件事。你想让他知道你有空听。直接说你愿意听。'
    if _CHANGE.fullmatch(text):
        return '临时取消的事让你很意外。你只想感叹这也太突然了。只用感叹句。'
    if _ANOTHER_CHANCE.fullmatch(text):
        return '他有机会再演一次了。替他高兴。只说一句，真好还有机会。'
    if _MILESTONE.fullmatch(text):
        if can_ask and not listening_context(previous):
            return '你很想知道他现在的心情。只问他现在心情怎么样，用“那你现在”开头。'
        return '他在说生活里的一个大变化。你想听他讲。应一声就好。'
    last = short_statement(previous[-1]) if previous else ''
    other = _friend_mood(text, last)
    if other:
        if other['mood'] in _LOW and can_ask and not listening_context(previous):
            return '听起来，他朋友心情有点低落。你正听着他讲。只问一句怎么了。'
        return '他说的是他朋友的心情。你在听，轻声应一句。'
    if _APART.fullmatch(text) and all(_two_moods([short_statement(q) for q in previous[-3:]])):
        return '他和朋友说的是两件不同的事。你总算听明白了。只说你听懂了。'
    if (won := _TICKET.fullmatch(text)) and won['who'] == '我':
        return '他在说自己买到了票。你也跟着高兴。只说一句很短的感叹。'
    if missed := _ticket_pair(last, text):
        return ('他自己没买到票。你替他觉得可惜。只说这一点。' if missed == '我' else
                '他说的那个人没能买到票。只对这件事感叹一声可惜。')
    if _THINK.fullmatch(text):
        return '他还没讲完。你静静听着。说一声你在听就好。'
    mood = _own_mood(text)
    if mood == '松了口气':
        return '他的心情以他自己说的为准。松了口气的是他。用“你”称呼他，轻轻应一声。'
    if mood == '舍不得' and can_ask and not listening_context(previous):
        return '这是他自己说的感受。你也懂舍不得的心情。轻轻问一句，最舍不得什么。'
    if mood in ('开心', '高兴'):
        if can_ask and not listening_context(previous) and not re.search(r'现在|这次|这回|反而|反倒', text):
            return '他亲口说自己挺开心。你也替他高兴。问他有什么好事。'
        return '你自己也开心起来了。直说你替他开心。只用一句感叹句。'
    if mood:
        if listening_context(previous):
            return '他亲口说出了自己的感受。你静静听着。说一声你在听就好。'
        return '他亲口说出了自己的感受。你听明白了。只接住他说的那一点，轻轻回应一句。'
    if _DENIAL.fullmatch(text) and ('我' in text or _DENIAL.fullmatch(last)):
        if _DENIAL.fullmatch(last):
            return '他在慢慢地说自己的感受。你愿意等他讲完。只说一句你听着呢。'
        return '他亲口说没有。不用再猜，简单地回应你明白了。'
    if _UNSURE.fullmatch(text) and (_DENIAL.fullmatch(last) or _THINK.fullmatch(last) or _own_mood(last)):
        return '这会儿说不清楚也没关系。只说这点，语气轻一点。'
    stage = _STAGE.fullmatch(text)
    if stage and (stage['self'] or _own_mood(last)):
        concern = '上台' if re.search(r'上台|登台', text) else '当众说话'
        if _own_mood(last) == '松了口气':
            return '他告诉你自己怕' + concern + '。听到这里，你才明白他为何松了口气。只说一声难怪。'
        return '他告诉你自己怕' + concern + '。只轻轻确认你听明白了，一句短话。'
    if _AFFIRM.fullmatch(text) and previous and (
            _STAGE.fullmatch(last) or _UNSURE.fullmatch(last) or asked_for_company(previous[-1])):
        return '他轻声应了一下。你陪着他，只说你在。'
    return ''
