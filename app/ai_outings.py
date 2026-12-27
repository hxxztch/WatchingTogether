"""Short, attributed facts about an outing the listener mentioned in this chat.

These are separate from invitations to the assistant. Only completed user
turns are supplied by ai_conversation. No calendar, names or persistent state.
"""
from dataclasses import dataclass
import re

from app.ai_listening import requests_time_to_finish
from app.ai_movie_visit import movie_visit
from app.ai_support import ACTION_QUERY, own_request, support_mode


_PERSON = r'(?:同桌|同学|同事|室友|朋友|姐姐|妹妹|哥哥|弟弟|爸爸|妈妈|家人)'
_DAY = r'(?:今天|明天|后天|周末|周[一二三四五六日天]|星期[一二三四五六日天])'
_CLOCK = (r'(?:早上|上午|中午|下午|傍晚|晚上)?'
          r'(?:(?:[一二两三四五六七八九十]|十[一二]|[01]?\d|2[0-3])点(?:一刻|三刻|半)?|(?:[01]?\d|2[0-3])[:：][0-5]\d)')
_PLACES = {
    '看展': ('展馆', '展览馆', '美术馆', '博物馆'),
    '看电影': ('电影院', '影院'),
    '看书': ('图书馆', '书店'),
    '打球': ('球场', '体育馆'),
    '吃饭': ('餐厅', '饭店', '食堂'),
}
_PLACE = r'(?:' + '|'.join(p for places in _PLACES.values() for p in places) + ')'
_ACTIVITY = r'(?:' + '|'.join(_PLACES) + '|' + _PLACE + ')'
_ENDS = r'[啊呀啦了哦呢吧。！! ]*'
_START = re.compile(
    rf'(?P<day>{_DAY})?[，, ]*我(?P<date>{_DAY})?(?P<tentative>想|打算|准备|计划)?'
    rf'(?:已经|要)?(?:(?:约好|说好|决定)了?)?(?:和|跟|约了?)(?:我(?:的)?)?(?P<who>{_PERSON})'
    rf'(?:(?:约好|说好|决定)了?|约了)?(?P<later>{_DAY})?(?P<time>{_CLOCK})?(?:一起)?去?(?P<where>{_ACTIVITY})' + _ENDS)
_MEET = re.compile(
    rf'(?:后来|最后|现在)?(?:我们(?:俩)?|我[跟和](?P<who>{_PERSON}|他|她))'
    rf'(?:最后|已经)?(?:决定|定了|说好|约好|约在|定在|约了)了?[，, ]*'
    rf'(?P<day>{_DAY})?(?P<time>{_CLOCK})在(?P<place>{_PLACE})(?P<gate>门口|入口|大门口)?'
    r'(?:见面?|碰头|集合)' + _ENDS)
_MOVED = re.compile(
    rf'(?:后来|最后|现在)?(?:我们(?:俩)?|我[跟和](?P<who>{_PERSON}|他|她))'
    rf'(?:最后|后来|又)?(?:改到|改成|改在)了?(?P<day>{_DAY})?(?P<time>{_CLOCK})(?:见面?|碰头|集合)?' + _ENDS)
_INTERRUPTION = re.compile(r'不去|不约|去不了|没约|没定|没说好|取消|改[了成到在期]|变卦|另约|延期|推迟|'
                           r'其实是|说错了|不是[跟和约]|开玩笑|换个地方')
_OTHER_PLAN = re.compile(r'约[好了在过]|说好|碰头|见面|陪我去|一起去|(?:今天|明天|后天).{0,10}去')
_IN_A_WORK = re.compile(r'^(?:我写的是|我画的是|我写的这首歌|这首歌写的是|(?:歌词|小说|剧本|故事|电影|台词)(?:里|中))'
                        r'[^，,。！？?!]*[。！! ]*$')
_TITLE_UNDECIDED = re.compile(r'(?:这个|那个|这首歌的)?(?:歌名|片名|名字)(?:还|我还)?没定')
_CORRECT_PERSON = re.compile(rf'不是(?:约你|跟你|和你)[哦啦啊呀]?[，, ]*是[跟和]?我?的?(?P<who>{_PERSON})' + _ENDS)
_CANCELLED = re.compile(
    r'(?:不去了[，, ]*)?(?:这次|那次|今天|明天|现在)?(?:我们|计划|约定|安排|活动)?(?:已经|临时|最后|还是|又)?'
    r'(?:取消了|不去了|去不了了)[。！! ]*')
_ASK = re.compile(
    rf'(?:对了|那|所以)?[，, ]*(?:你(?:还)?记得)?(?:我?(?:刚才|刚刚|之前|前面)(?:说过?|提过?)?)?'
    rf'(?P<day>{_DAY})?(?:'
    r'(?P<who>[跟和]我(?:说好|约好)(?:要)?(?:去哪儿?|去哪里)?的是谁|'
    rf'我(?P<who_day>{_DAY})?(?:说好|约好|要|想)?[和跟]谁(?:约好|说好)?(?:一起)?去(?:哪儿?|哪里|{_ACTIVITY}))'
    rf'|我(?P<time_day>{_DAY})?[跟和](?P<person>{_PERSON}|他|她)(?:最后|到底|后来)?(?:约好|说好|约在|约|定在|定)?了?'
    r'(?:(?P<when>几点(?:见面?|碰头)?)|(?P<where>要?去哪[儿里]?|在哪[儿里]?见面?))'
    rf'|除了(?P<other>{_PLACE})[，, ]*我还(?:说过|提过)(?:要)?去(?:别的地方|哪[儿里]?))'
    r'(?:来着|呢|呀|吗|啊)?[？?。！! ]*')


def outing_question(text, previous=()):
    """“她” can follow a question about the same outing, not any earlier woman."""
    if len(text) > 96 or not any(w in text for w in ('谁', '几', '哪', '别的地方')):
        return None
    match = _ASK.fullmatch(text.strip())
    if match and match['person'] in ('他', '她'):
        if not previous:
            return None
        before = previous[-1].strip()
        earlier = _ASK.fullmatch(before)
        if not (_START.fullmatch(before) or _MEET.fullmatch(before) or (earlier and earlier['who'])):
            return None
    return match


def unclear_companion(question, previous):
    if len(question) > 96 or not previous or not any(w in question for w in ('她', '他')):
        return ''
    match = _ASK.fullmatch(question.strip())
    if match and match['person'] in ('她', '他') and re.search(_PERSON, previous[-1]):
        return '他在问和别人的约定，眼下还不能确定“' + match['person'] + '”指的是谁。先弄清他问的是哪位，别猜时间或地点。'
    return ''


@dataclass
class _Outing:
    person: str
    day: str
    activity: str
    time: str
    place: str
    turns: tuple
    tentative: bool
    cancelled: bool = False


def _same_place(activity, place):
    return activity == place or place in _PLACES.get(activity, ())


_BUSY = re.compile(
    rf'(?:结果|可是|可|但是|不过|没想到|[，, ]){{0,3}}我?(?P<who>[他她]|{_PERSON})'
    r'(?:刚才?|刚刚|突然|又|发消息|告诉我|跟我|说|[，, ]){1,6}(?:临时|突然|那天)?(?:有事|走不开|来不了|没空)' + _ENDS)
_TICKETS = re.compile(
    r'(?:可是|可|但|我|已经|都|还|早就|[，, ]){1,5}(?:把)?(?:门票|电影票|票)(?:都|已经|早就){0,3}买好?了' + _ENDS)
_HOW_MANY = re.compile(r'(?:我|一共|总共|就|只|买了|是){1,4}(?:两|二|2)张(?:门票|电影票|票)?' + _ENDS)
_ONE_FOR = re.compile(r'(?:其中)?一张(?:是|留)?给(?P<who>[他她])的?' + _ENDS)
_RELIEF = re.compile(r'(?:那|所以)?你(?:是)?听到哪一?句(?:话)?(?:才|最|就)?松了?一?口气(?:的)?[啊呀呢？?。!！ ]*')
_KEPT = re.compile(r'(?P<who>他|她)说想把(?:这|那)张票(?:留下来?|留着|留作纪念|留个纪念)' + _ENDS)
_ENDING = re.compile(r'(?:好啦?|好了|好吧|嗯|[，, ]){0,4}我[讲说]完' + _ENDS)
_FREE_AFTER = re.compile(
    rf'(?:结果|不过|可是|后来|[，, ]){{0,3}}我?(?P<who>[他她]|{_PERSON})'
    rf'(?:后来|又|刚才?|才|现在|说|告诉我|[，, ]){{1,5}}(?P<time>{_CLOCK})(?:之|以)?后(?:才|就|应该)?'
    r'(?:有空|可以来|能来|能到|可以到|有时间)' + _ENDS)
_NOT_FREE = re.compile(rf'(?:[他她]|我?{_PERSON})(?:刚|刚才|又|说|[，, ]){{0,4}}{_CLOCK}'
                       r'(?:之|以)?后(?:还是|也|还)?(?:没空|不能来|不行|没时间|来不了)' + _ENDS)
_DISTINCTION = re.compile(
    rf'(?P<time>{_CLOCK})(?:之|以)?后(?:有空|能来|有时间)[，, ]*(?:(?:跟|和)(?P=time)见面?[，, ]*'
    r'(?:还是|可|又)?(?:差一?点|有区别|不一样)|(?:又|可|也)?(?:不等于|不代表|不是说)(?:就)?(?P=time)见面?)'
    r'[啊呀呢吧。！!？? ]*')


_SETTLED = re.compile(r'(?:那|所以|现在)?我们(?:最后|到底|后来)?(?:定|约好|定好)了几点(?:见面?)?(?:来着)?[呢啊呀？?。!！ ]*')


def outing_step(text):
    if 2 <= len(text) <= 90:
        for pattern in (_START, _CORRECT_PERSON, _BUSY, _TICKETS, _FREE_AFTER, _DISTINCTION, ACTION_QUERY,
                        _MEET, _RELIEF, _SETTLED):
            if match := pattern.fullmatch(text.strip()):
                if pattern is _START and movie_visit(text):
                    return None
                return match
    return None


def _ticket_detail(previous, i):
    if _ONE_FOR.fullmatch(previous[i]):
        i -= 1
    return i > 0 and _HOW_MANY.fullmatch(previous[i]) and _TICKETS.fullmatch(previous[i - 1])


def _can_come(update):
    return bool(re.search(r'(?:能|可以)(?:来|到)', update[0]))


def _about_same_time(event, clarification):
    return (event['time'] == clarification['time']
            or re.sub(r'^(?:早上|上午|中午|下午|傍晚|晚上)', '', event['time']) == clarification['time'])


def _relieved(previous):
    # A free afternoon and a promise to come aren't the same thing.
    recent = list(previous)
    if recent and _ENDING.fullmatch(recent[-1]):
        recent.pop()
    kept = _KEPT.fullmatch(recent[-1]) if recent else None
    if kept:
        recent.pop()
        if recent and requests_time_to_finish(recent[-1]):
            recent.pop()
    update = _FREE_AFTER.fullmatch(recent[-1]) if recent else None
    if not update or (kept and update['who'] != kept['who']):
        return ''
    if not _can_come(update):
        return ''
    return '刚听到对方说能来了。你也替他松了一口气。只答听到能来那一句，六个字。'


def _thread(previous, current=None):
    """Only consecutive updates can identify the companion in a short remark."""
    events = {}
    pronouns = {current} if current in ('他', '她') else set()
    for i in reversed(range(len(previous))):
        text = previous[i]
        event = outing_step(text)
        if event and event.re is _START:
            if len(pronouns) > 1:
                break
            if any(m['who'] not in ('他', '她', event['who']) for k, m in events.items() if k in (_BUSY, _FREE_AFTER)):
                break
            return event, events
        if event and event.re in (_BUSY, _TICKETS, _FREE_AFTER, _DISTINCTION, ACTION_QUERY):
            if event.re in (_BUSY, _FREE_AFTER) and event['who'] in ('他', '她'):
                pronouns.add(event['who'])
            events.setdefault(event.re, event)
        elif _ticket_detail(previous, i):
            if kept := _ONE_FOR.fullmatch(text):
                pronouns.add(kept['who'])
        elif (not requests_time_to_finish(text)
              and support_mode(own_request(text)) not in ('wait', 'listen')):
            break
    return None, {}


def outing_update(match, previous, *, can_ask=True):
    """Respond to the current development without treating it as a new appointment."""
    if match.re is _RELIEF:
        return _relieved(previous), {}
    if match.re is _START:
        if can_ask and match['where'] in ('看展', '看电影', '看书'):
            return ('听众想和' + match['who'] + '去' + match['where'] + '。你对他们想看什么有点好奇。'
                    '只问一个简短的问题，别预设答案。'), {}
        return '他和' + match['who'] + '有个出行打算。只说一点和他同样的期待，不做安排，不追问。', {}
    if match.re is _CORRECT_PERSON:
        return '他在纠正你，约好的是他和' + match['who'] + '。认清同行的人，简短应一句，不猜别的事。', {}
    if match.re is _DISTINCTION:
        return '他在区分有空和约好。确实是两回事。用“对”开头，说是两回事。', {}
    if match.re is ACTION_QUERY and len(previous) >= 2 and _START.fullmatch(previous[-2]):
        if _NOT_FREE.fullmatch(previous[-1]):
            if match['self']:
                return '他说对方那时也没空。只说你会和同行的人商量换个时间，不替他们决定。', {}
            return '', {}
        earlier = _FREE_AFTER.fullmatch(previous[-1])
        if earlier and earlier['who'] not in ('他', '她', _START.fullmatch(previous[-2])['who']):
            return '刚才提到了两个不同的人。先问他在商量哪一个人的时间，不代替任何人定时间。', {}
    start, events = _thread(previous, match.groupdict().get('who'))
    if not start:
        return '', {}
    person = start['who']
    if 'who' in match.groupdict() and match['who'] not in (None, '他', '她', person):
        return '', {}
    if match.re is _BUSY and not events:
        return '他刚说到出行，同行的人临时有事。你也觉得好突然。只说这声惊讶，等他说完。', {}
    data = {'听众想做的事': start[0]}
    for pattern, label in ((_BUSY, '临时变动'), (_TICKETS, '他补充的事实'), (_FREE_AFTER, '同行人刚说的情况')):
        if pattern in events:
            data[label] = events[pattern][0]
    if match.re is _TICKETS and _BUSY in events and _FREE_AFTER not in events:
        news = '听众已经买好票，同行的' + person + '却临时有事。'
        if any(requests_time_to_finish(line) for line in previous[-2:]):
            return news + '他还没说完。先听他讲，只轻轻用“嗯”应一声。', data
        return news + '只感叹一句票都买好了，把话留给他，不提建议。', data
    if match.re is _FREE_AFTER:
        if _BUSY in events and _can_come(match):
            return '他的' + person + '又能来了。你是隔着屏幕听说的人。只说替他俩高兴，用“太好”开头，五个字。', data
        if any(requests_time_to_finish(line) for line in previous[-6:]):
            return '他只说了同行的人有空的时间。还没定下几点见。顺着他说的消息，只回一个轻轻的语气词。', data
        return '他只说了同行的人有空的时间。还没定下几点见，别替他们做决定。', data
    if match.re is _SETTLED and _FREE_AFTER in events and not start['time']:
        if _DISTINCTION in events and not _about_same_time(events[_FREE_AFTER], events[_DISTINCTION]):
            return '', {}
        return '他只说过同行的人有空，还没有定好几点见。只说还没定，三个字。', {}
    if match.re is ACTION_QUERY and _FREE_AFTER in events:
        # A listener can correct the point of view immediately after our
        # last answer. The reply itself never supplies a time or a companion.
        caveat = _DISTINCTION.fullmatch(previous[-1])
        if caveat and not _about_same_time(events[_FREE_AFTER], caveat):
            return '', {}
        offset = 2 if caveat or ACTION_QUERY.fullmatch(previous[-1]) else 1
        if not _FREE_AFTER.fullmatch(previous[-offset]):
            return '', {}
        availability = person + events[_FREE_AFTER]['time'] + '以后才有空。'
        detail = availability + '还没约定见面时间。'
        if match['other']:
            return person + '会怎么做？你还不知道对方有什么打算。只用几个字表达不知道。', data
        if match['ask']:
            return '还没约定时间。用第二人称建议他先问' + person + '几点方便。只提一个小建议，不评判。', data
        if '回' in match['self'] or '说' in match['self']:
            return detail + '你会怎么回' + person + '？替自己拟一句问对方几点方便的消息，只说原话。', data
        if caveat:
            who = events[_FREE_AFTER]['who']
            return f'他想听你会怎么做。你会先跟{person}确认几点见。只说你会先问{who}几点方便。用“我会”开头。', {}
        if offset == 2:
            return ('他在问你的选择。站在他的处境，你会先跟' + person + '确认几点见。用第一人称，短短一句。'), data
        return (availability + '换成你，你会先问' + person + '几点方便。用第一人称“我会”起头，只说这一句。'), data
    if match.re is _MEET and _same_place(start['where'], match['place']):
        return '他和同行的人已经约好了。为他们终于定下来高兴一下。你在听他说，不参加这次见面，也不用再安排。', {}
    return '', {}


def outing_fact(ask, turns):
    """Resolve a single outing from short declarations in chronological order."""
    outings = []
    current = None
    turns = list(turns)
    for index, (number, text) in enumerate(turns):
        if _ASK.fullmatch(text) or _IN_A_WORK.fullmatch(text):
            continue
        text = _TITLE_UNDECIDED.sub('', text)
        if '换个话题' in text:
            current = None
            continue
        start = _START.fullmatch(text)
        if start:
            days = {start[k] for k in ('day', 'date', 'later') if start[k]}
            if len(days) > 1:
                return None
            current = _Outing(start['who'], next(iter(days), ''), start['where'], start['time'] or '',
                              '', (number,), bool(start['tentative']))
            outings.append(current)
            continue
        meet = _MEET.fullmatch(text)
        change = meet or _MOVED.fullmatch(text)
        if change:
            if (not current or number - current.turns[-1] > 9
                    or change['who'] not in (None, '她', '他', current.person)
                    or (meet and not _same_place(current.activity, meet['place']))
                    or (meet and change['day'] and current.day and change['day'] != current.day)):
                return None
            if number - current.turns[-1] == 9:
                # The last visible turn is only useful when the listener
                # kept updating this very plan, with no intervening topic.
                start, updates = _thread([s for _, s in turns[index - 9:index]], change['who'])
                if not start or _FREE_AFTER not in updates:
                    return None
            if meet:
                current.place = meet['place'] + (meet['gate'] or '')
            current.day = change['day'] or current.day
            current.time = change['time']
            current.tentative = False
            current.turns = (*current.turns[:2], number)
        elif (correction := _CORRECT_PERSON.fullmatch(text)) and current and current.person == correction['who']:
            continue
        elif current and number == current.turns[-1] + 1 and _CANCELLED.fullmatch(text):
            current.cancelled = True
            current.turns += (number,)
            current = None
        elif _INTERRUPTION.search(text) or _OTHER_PLAN.search(text):
            outings.clear()
            current = None
    if ask['person'] and ask['person'] not in ('他', '她'):
        outings = [o for o in outings if o.person == ask['person']]
    day = ask['day'] or ask['who_day'] or ask['time_day']
    if day:
        outings = [o for o in outings if o.day == day]
    if ask['who'] and '去' in ask['who']:
        target = ask['who'].rsplit('去', 1)[-1]
        if not target.startswith('哪'):
            matches = [o for o in outings if o.activity == target or o.place.startswith(target)]
            if (not matches and len(outings) == 1 and _same_place(outings[0].activity, target)
                    and not outings[0].cancelled):
                return outings[0].turns, '他只提过要去' + outings[0].activity + '。不能确定是这家场馆。说你还不知道这次和谁去。'
            outings = matches
    if len(outings) != 1:
        return None
    event, = outings
    if event.cancelled:
        return event.turns, '他刚说那次约定已经取消了。只提醒他取消了，不再报原时间或重新邀约。'
    if ask['who']:
        if event.tentative and '想' not in ask['who']:
            return None
        cue = '他提到的同行人是他的' + event.person + '。只说这个称呼，不编姓名。'
    elif ask['when'] and event.time and not event.tentative:
        return event.turns, '他和' + event.person + '最后定的时间是' + event.time + '。只报时间。'
    elif ask['when']:
        cue = '只听他提过和' + event.person + '的打算，还不知道双方定下的时间。说自己不清楚，别拿有空的时间当约定。'
    elif ask['where'] and (event.place or ask['where'].startswith(('去', '要去'))):
        target = event.place if ask['where'].startswith('在') else event.activity
        cue = '他说的是跟' + event.person + '去' + target + '。只说他提到的地点或活动。'
    elif ask['other'] and (event.place.startswith(ask['other']) or event.activity == ask['other']):
        cue = '你能确认的只有他和' + event.person + '去' + ask['other'] + '这件事。别处的安排没有把握，坦白说不记得。'
    else:
        return None
    return event.turns, '他在问自己提过的外出安排。你没参与。' + cue
