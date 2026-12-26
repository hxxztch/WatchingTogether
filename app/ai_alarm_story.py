"""An alarm in a story. Never change a device or attribute an unspoken action."""
import re

from app.ai_other_screening import screening_companion
from app.ai_sharing import refers_to_contact


_CLOCK = r'(?:闹钟|闹铃|起床铃(?:声)?)'
_WHO = r'(?:同桌|室友|舍友|朋友|同学|同事|妹妹|弟弟|姐姐|哥哥)'
_ID = rf'(?:(?:我的?)?{_WHO}|[我他她])'
_IDEA = re.compile(
    rf'(?P<who>{_ID})(?:还)?(?:想|打算)把(?:那首)?(?P<song>片尾曲?|主题曲|片头曲|插曲)'
    rf'(?:设[为成]|做成|用作|当作?){_CLOCK}')
_LATE = re.compile(rf'(?:今天|今早|今天早上)?(?P<who>{_ID})?(?:今天|今早)?(?:还真|真的|竟然|果然|还真就)?迟到了')
_OFF = re.compile(rf'{_CLOCK}没(?:有)?响[，,。 ]*(?P<who>{_ID})把(?:闹钟的?)?音量(?:关了|关掉了|调成了?零)')
_ANOTHER = re.compile(r'(?:说起来|其实)?我(?:以前|之前)?也(?:有过)?迟到过')
_RING = re.compile(rf'我的?{_CLOCK}(?:那天|当时)?(?:倒是|其实|还真|是)?响了')
_SNOOZE = re.compile(r'(?:就是|不过|只是|然后|结果)?(?:被我|我把(?:它|闹钟)|我又)(?:给)?按掉了?[，, ]*(?:我)?又睡(?:了|着了|过去了)')
_PERSONAL = re.compile(rf'(?:那)?(?:换你|让你|你来)(?:选|挑){_CLOCK}[，, ]*你(?:会)?(?:想听|喜欢|想要|会选)什么声音')
_ASK = re.compile(
    rf'(?:(?P<change>{_ID})(?:真的|已经)?换了?{_CLOCK}|'
    rf'(?P<late>(?:今天|今早)?(?:迟到的是(?:谁|{_ID})|(?:是)?谁迟到了?))|'
    rf'(?P<off>是?(?:谁|{_ID})(?:也)?把(?:{_CLOCK}(?:的音量)?|音量)(?:给)?关(?:了|掉了?))|'
    rf'(?P<sleep>谁把{_CLOCK}按掉了?又睡了?)|'
    rf'(?P<compare>我们(?:两人|俩|两个)?的{_CLOCK}(?:有啥|有什么|怎么)(?:不一样|区别|不同)))')
_REPORTS = (_IDEA, _LATE, _OFF, _ANOTHER, _RING, _SNOOZE)


def _part(raw):
    text = raw.strip().rstrip('。！!呀啦呢 ')
    if len(text) > 80:
        return None
    if ask := _ASK.fullmatch(text.rstrip('？?吗啊呀呢 ')):
        if '谁' in text or ask['compare'] or text.endswith(('？', '?', '吗')):
            return ask
    for pattern in _REPORTS + (_PERSONAL,):
        if match := pattern.fullmatch(text.rstrip('？?') if pattern is _PERSONAL else text):
            return match
    return None


def alarm_followup(text):
    return _part(text) is not None


def _recent(previous):
    facts = {}
    for index in reversed(range(len(previous))):
        line = previous[index]
        item = _part(line)
        if item and item.re is _ASK:
            continue
        if item and item.re in _REPORTS:
            if item.re in facts:
                break
            facts[item.re] = item
            if item.re is _IDEA:
                facts['person'] = screening_companion(previous[:index])
                break
            continue
        break
    return facts


def _subject(who):
    return '听众' if who == '我' else who.lstrip('我')


def _answer_ask(ask, facts):
    if ask['change'] and (idea := facts.get(_IDEA)):
        person = facts.get('person')
        if (ask['change'] == idea['who'] or
                (person and refers_to_contact(idea['who'], person) and refers_to_contact(ask['change'], person))):
            return '只听到想换，实际还不知道换没换。说一声这点还不清楚。'
    if ask['late'] and (late := facts.get(_LATE)):
        if not late['who']:
            return '没说谁迟到。只说你不知道。用“这我”开头，几个字。'
        subject = _subject(late['who'])
        if subject == '听众':
            return '听众迟到了。只答是他，用“你”开头。'
        start = subject if subject in ('他', '她') else '你' + subject
        return f'是{subject}迟到。只说是{subject}迟到了，用“{start}”开头，几个字。'
    if ask['off'] and (off := facts.get(_OFF)):
        subject = _subject(off['who'])
        start = '你' if subject == '听众' else subject
        return f'是{subject}关的音量。用“{start}关”开头，只说{start}关了音量。'
    if ask['sleep'] and _SNOOZE in facts and _RING in facts:
        return '听众按掉了闹钟又睡了。只说是听众本人，用“你”开头。'
    if ask['compare'] and _RING in facts and (off := facts.get(_OFF)) and off['who'] != '我':
        other = _subject(off['who'])
        return f'听众这边响了。另一个人的没响。只说“你的响了”和“{other}的没响”两点。'
    return ''


def alarm_turn(text, previous, *, can_ask):
    item = _part(text)
    if not item:
        return ''
    if item.re is _PERSONAL:
        return '说一种你喜欢的起床声。想象醒来时听到它的样子，一小句，别把他也拉进来。'
    if item.re is _IDEA:
        if item['who'] == '我':
            return ''
        song = '片尾' if item['song'].startswith('片尾') else item['song']
        if song == '片尾':
            return '他想把片尾当闹铃。只说用结尾开始新一天真好玩。'
        return f'有人想把{song}当闹铃。你觉得拿一部片的歌来叫人起床有点好玩。只接这个主意，还没真换。'
    facts = _recent(previous)
    if item.re is _ASK:
        return _answer_ask(item, facts)
    if item.re is _LATE and not item['who'] and _IDEA in facts:
        return ('刚才没说谁迟到。好奇地问一句到底是谁迟到了。' if can_ask
                else '刚才没说谁迟到。只对迟到表示一点惊讶。')
    if item.re is _OFF:
        return '原来是音量关着，闹钟才没响。只接一下原来如此，不猜是谁迟到了。'
    if item.re is _ANOTHER and _OFF in facts:
        return '他也有过迟到，刚开了个头。轻轻应一声，等他接着说。'
    if item.re is _RING and _OFF in facts:
        return '听众这边响了。只问他然后呢，几个字。' if can_ask else '听众这边响了。你在听，轻轻应一声。'
    if item.re is _SNOOZE and _RING in facts:
        return '响了又按掉。你也想多睡五分钟。只说你也想，简短。'
    return ''
