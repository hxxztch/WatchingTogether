"""Follow what happened after an apology without inferring forgiveness or anger."""
from dataclasses import dataclass
import re
from typing import Optional

from app.ai_sharing import refers_to_contact
from app.ai_support import request_for_space
from app.ai_turn import QUOTED_SPEECH


_PEER = r'(?:同桌|朋友|室友|同事|同学|姐姐|哥哥|妹妹|弟弟|队友|搭档)'
_TIME = r'(?:刚才|刚刚?|昨天|今天|昨晚|后来|前天|刚刚才)'
_WHEN = r'(?:(?:今天|明天)(?:早上|上午|中午|下午|晚上)?|明早|明晚|晚点|晚上|(?:放学|下课|[早午晚]饭)以?后|(?:星期|周)[一二三四五六日天])'
_START = re.compile(
    rf'(?:{_TIME}[，, ]*)?我(?:{_TIME})?(?:就|又)?(?:和|跟|对)'
    rf'(?:(?:我)?(?P<peer>{_PEER}|[哥姐弟妹])|(?P<pronoun>[他她]))(?:{_TIME}|又)?'
    r'(?:(?P<fight>吵了一架|吵架了|吵了两句|拌嘴了|闹了?点?(?:别扭|矛盾)了?)|'
    r'(?:说了?重话|(?:把)?话说重了|说重了|说话太重了))')
_WAIT_ADVICE = re.compile(r'(?:你)?(?:先|现在)?(?:别|不用|不要)劝我(?:现在|先)?(?:去)?道歉')
_APOLOGY = re.compile(
    rf'(?:{_TIME}[，, ]*)?(?:我(?:{_TIME})?(?:已经|也|先)?(?:(?:向|跟|和|给)(?P<to>[他她]|{_PEER}))?'
    rf'|(?P<by>[他她]|{_PEER})(?:{_TIME})?(?:已经|也|先)?(?:向|跟|和|给)我)(?:已经)?'
    r'道(?:(?:过|完|了)歉了?|歉了)')
_ROLES = re.compile(r'(?:那|所以|刚才)?是?谁[跟向和给]谁道的?歉(?:来着)?')
_FORGIVE = re.compile(r'(?:那|所以)?(?P<who>[她他])(?:是不是|会不会)(?:已经)?原谅我了?')
_RESULT = re.compile(r'(?:那|所以|你说|你觉得){0,2}(?:我们俩?(?:算是|是不是|已经){0,2}和好|'
                     r'(?P<who>[她他])(?:已经)?原谅我)了?')
_QUIET = re.compile(rf'(?P<who>[他她]|{_PEER})(?:到现在|到现在为止|现在|一直|都|还|也){{0,3}}'
                    r'没(?:有)?(?:回|回复|理)我(?:的?消息)?')
_TINY = re.compile(r'(?P<who>[她他])(?:只|就|刚才|刚刚){0,2}(?:回了?|回复了|发了)(?:一?[个句字])?'
                   r'(?P<quote>[“「『"‘].+)')
_SHORT = re.compile(r'(?:嗯+|哦|好|好的|知道了|行|收到)[。.！!]?')
_DISMISS = re.compile(r'(?:那|所以)?(?P<who>[她他])?(?:就是|是不是)(?:真的?)?不想理我了?(?:吧)?')
_ARRIVED = re.compile(r'(?:啊|哦|哎|呀)?[，, ]*(?P<who>[他她])?(?:刚刚|刚才|终于|刚|现在)(?:回了|回复了|回我了|回消息了)')
_REPORT = re.compile(r'(?:后来|刚刚|刚才)?(?P<who>[她他])(?:后来|刚才|又|亲口|改口){0,2}'
                     r'(?:跟我)?(?:说了?(?:一?句)?|补了一?句|告诉我)[，,：: ]*(?P<quote>[“「『"‘].+)')
_SAID_MOOD = re.compile(r'我(?:现在)?(?P<mood>还在生气|已经不生气了|不生气了|还在气头上|有点生气|很生气)[。！!.]?')
_FEELING = re.compile(r'(?:那|所以|你说|你觉得|你知道|你觉得现在|你能看出){0,2}(?P<who>[她他])(?:是不是|会不会|到底)?'
                      r'(?:现在)?(?:还|还在|在)?生气了?')
_ASK_SAID = re.compile(r'(?:那|所以)?(?P<who>[她他])(?:有没(?:有)?|有|有没有明确)说(?:自己)?(?:还在|还|在)?生气')
_UNKNOWN = re.compile(r'我(?:其实|也|还|真){0,3}(?:不知道|不清楚|说不清|拿不准)')
_CORRECT = re.compile(r'(?:我)?(?:刚才|之前)?问的是(?P<who>[她他])的(?:心情|想法|感受)')
_MORE = re.compile(r'(?P<who>[她他])(?:后来|又|还|接着){0,2}(?:补|加|说)了一句')
_TIME_QUOTE = re.compile(rf'(?P<when>{_WHEN})[，, ]*(?:我们|咱们)?再(?:聊|聊聊|说|谈谈)(?:吧|啊|呀)?[。！!.]?')
_ASK_TIME = re.compile(r'(?:那|所以|现在呢[，, ]*)?(?P<who>[她他])(?:说|想|打算|约我)?(?:什么时候|几点|啥时候)'
                       r'(?:跟我)?再?(?:聊|聊聊|说|谈谈)(?:来着)?')
_WAIT = re.compile(rf'(?:好|行|嗯)?[，, ]*那?我(?:就|再|先)?等到(?P<when>{_WHEN})(?:吧)?')
_QUESTIONS = (_FEELING, _ASK_SAID, _ROLES, _DISMISS, _ASK_TIME, _FORGIVE)
_STATEMENTS = (_START, _WAIT_ADVICE, _APOLOGY, _QUIET, _ARRIVED, _TINY, _REPORT, _MORE, _UNKNOWN, _CORRECT, _WAIT)


def _parse(raw):
    if len(raw) > 86 or '\r' in raw or '\n' in raw:
        return None
    text = raw.strip().rstrip('。.!！…~～ ')
    question = text.endswith(('?', '？', '吗', '呢', '么'))
    plain = text.rstrip('？?吗呢呀啊 ')
    # “我们和好了” is a new fact, never a request for a verdict.
    if question and (outcome := _RESULT.fullmatch(plain)):
        return outcome
    for pattern in _QUESTIONS if question else _QUESTIONS + _STATEMENTS:
        if match := pattern.fullmatch(plain):
            return match
    if not question and QUOTED_SPEECH.fullmatch(text):
        return _TIME_QUOTE.fullmatch(text[1:-1])


def _quote(event, pattern):
    if event and event.re in (_REPORT, _TINY) and QUOTED_SPEECH.fullmatch(event['quote']):
        return pattern.fullmatch(event['quote'][1:-1])
    return None


def apology_followup(question):
    event = _parse(question)
    return event and event.re not in (_START, _WAIT_ADVICE)


@dataclass
class _Exchange:
    peer: str = ''
    pronoun: str = ''
    mine: Optional[bool] = None
    reply: str = ''
    mood: str = ''
    asked: bool = False
    has_time: bool = False

    def same(self, who):
        if not who:
            return True
        if self.peer and not refers_to_contact(who, self.peer):
            return False
        if who in ('她', '他'):
            if self.pronoun and self.pronoun != who:
                return False
            self.pronoun = who
        elif not self.peer:
            self.peer = who
        return True


def _advance(pair, event):
    kind = event.re
    if kind is _APOLOGY:
        if pair.mine is not None or not pair.same(event['by'] or event['to']):
            return False
        pair.mine = not event['by']
        return True
    if kind is _WAIT_ADVICE:
        return True
    if kind is _ROLES:
        return bool(pair.peer and pair.mine is not None)
    who = event.groupdict().get('who')
    if not pair.same(who):
        return False
    if kind is _REPORT:
        if _quote(event, _TIME_QUOTE):
            pair.has_time = True
            return True
        if not (quote := _quote(event, _SAID_MOOD)):
            return False
        pair.mood = quote['mood']
        pair.reply = 'mood'
    elif kind is _ASK_TIME:
        return pair.has_time
    elif kind in (_FEELING, _ASK_SAID) and pair.reply:
        pair.asked = True
    elif pair.mine is None:
        return False
    elif kind is _QUIET and not pair.reply:
        pair.reply = 'silent'
    elif kind is _DISMISS:
        return pair.reply == 'silent'
    elif kind is _ARRIVED and pair.reply == 'silent':
        pair.reply = 'arrived'
    elif kind is _TINY and not pair.mood:
        if not _quote(event, _SHORT):
            return False
        pair.reply = 'brief'
    elif kind is _FORGIVE:
        return pair.mine and pair.reply in ('', 'brief', 'silent')
    elif kind is _RESULT:
        return not who or pair.mine
    elif kind in (_CORRECT, _UNKNOWN):
        return pair.asked
    else:
        return False
    return True


def _participant(event):
    if event['pronoun']:
        return event['pronoun']
    peer = event['peer']
    return peer * 2 if len(peer) == 1 else peer


def _exchange(previous):
    pair = None
    for raw in previous:
        event = _parse(raw)
        if not event:
            pair = None
        elif event.re is _START:
            pair = _Exchange(_participant(event), pronoun=event['pronoun'] or '')
        else:
            if not pair and event.re in (_APOLOGY, _REPORT):
                pair = _Exchange()
            if pair and not _advance(pair, event):
                pair = None
    return pair


def _proposal(message, before):
    """A split quote needs an identified speaker and a visible request to be alone."""
    if message.re is _REPORT and (when := _quote(message, _TIME_QUOTE)):
        return message['who'], when['when'], before
    if message.re is _TIME_QUOTE and before:
        speaker = _parse(before[-1])
        who, start = request_for_space(before[:-1])
        if not speaker or speaker.re is not _MORE or speaker['who'] != who:
            return None
        return who, message['when'], before[:start]


def _recent_proposal(previous):
    who = ''
    for index in range(len(previous) - 1, -1, -1):
        part = _parse(previous[index])
        if not part:
            break
        if part.re not in (_ASK_TIME, _ASK_SAID, _FEELING):
            proposal = _proposal(part, previous[:index])
            if proposal and (not who or who == proposal[0]):
                return proposal
            break
        if who and who != part['who']:
            break
        who = part['who']


def _mood(who, feeling):
    return f'{who}亲口说了自己的感受。只说{who}自己刚才怎么说的。用“{who}说”开头，十来个字。', {who + '说的心情': feeling}


def _later(event, previous):
    kind = event.re
    if kind is _MORE and event['who'] == request_for_space(previous)[0]:
        return '他后面还有一句话要转述。表示你听着。用“嗯”开头，简短。', {}
    if proposal := _proposal(event, previous):
        return '那是对方约他再聊的话。不是约你。用“原来你们”开头，只说他们再聊的时间。', {'对方提到的时间': proposal[1]}
    if kind not in (_ASK_TIME, _ASK_SAID, _WAIT, _FEELING) or not (proposal := _recent_proposal(previous)):
        return '', {}
    who, when, before = proposal
    if kind is _WAIT:
        if event['when'] == when:
            return '他愿意等对方。只说你赞成他的决定。用“这样”开头，四五个字。', {'对方提到的时间': when}
    elif event['who'] == who:
        if kind is _ASK_TIME:
            return '他问对方说的时间。只念给出的时间。', {'对方提到的时间': when}
        while (earlier := _recent_proposal(before)) and earlier[0] == who:
            before = earlier[2]
        pair = _exchange(before)
        if pair and pair.mood and pair.pronoun == who:
            return _mood(who, pair.mood)
        return '对方提了时间。还没听到对方说自己在生气。只说没听到。', {}
    return '', {}


def apology_turn(question, previous):
    event = _parse(question)
    if not event:
        return '', {}
    kind = event.re
    if kind is _START:
        peer = '对方' if event['pronoun'] else _participant(event)
        if event['fight']:
            opening = '他刚跟人有了点争执。' if event['pronoun'] else f'他和{peer}有了点争执。'
            return opening + '先听他讲经过。用“我在”起头，只说让他慢慢讲，十个字。', {}
        return f'他对{peer}说话重了。你在听。用“嗯”开头，只说让他慢慢讲。', {}
    if kind is _WAIT_ADVICE:
        return '他希望你先不劝他。答应他，先听他说。只说几个字。', {}
    if kind is _APOLOGY:
        if event['by']:
            return '对方已经向他道歉。你听到了，轻轻应一声。', {}
        return '他已经道过歉了。用“嗯”起头，只说你在听他讲，几个字。', {}
    cue, data = _later(event, previous)
    if cue:
        return cue, data
    pair = _exchange(previous)
    if not pair or not _advance(pair, event):
        return '', {}
    if kind is _ROLES:
        action = f'你向{pair.peer}道歉' if pair.mine else f'{pair.peer}向你道歉'
        if pair.peer in ('他', '她'):
            return f'他在问道歉的方向。直接对他回答“{action}了”。', {'道歉的经过': action}
        cue = (f'他问道歉的方向。用“你向”起头，只说他向{pair.peer}道歉。' if pair.mine else
               f'他在确认道歉的方向。是他的{pair.peer}向他道歉了。只说谁道歉，用“你”开头。')
        return cue, {'道歉的经过': action}
    if kind is _QUIET:
        return '对方还没回。你明白他在等。只说你愿意陪他等，简短。', {}
    if kind is _DISMISS:
        return '他有些担心。你不清楚原因。你也不能确定，用“这还”开头，轻声说你也说不准。', {}
    if kind is _ARRIVED:
        return '对方终于回消息了。你跟着松了口气，听他说下去。', {}
    if kind is _TINY:
        return '对方只回了一句，心情还不知道。先听他往下说，用“我”开头，说你在听。', {}
    if kind in (_FORGIVE, _RESULT):
        if kind is _RESULT or pair.reply != 'brief':
            return '只知道道歉的经过。你也不能替他们下结论。只说“这我还不知道”。', {}
        return f'只凭那句简短的回复，不能确定{pair.pronoun}原谅了他。只说还看不出来，用“这”开头。', {}
    if kind in (_FEELING, _ASK_SAID, _CORRECT):
        who = pair.pronoun
        if pair.mood:
            return _mood(who, pair.mood)
        if kind is _ASK_SAID:
            return '还没听到对方说自己在生气。只说没听到。', {}
        if kind is _CORRECT:
            return f'他问的是对方的心情，你确实不清楚。只说你不清楚，开头用“{who}”，简短。', {}
        return '你也看不出对方的心情。你对他很坦白。用“我也”开头，只答不知道，几个字。', {}
    if kind is _UNKNOWN:
        return '你们都还不知道对方的心情。你在听。用“嗯”起头，只说你明白。', {}
    return '', {}
