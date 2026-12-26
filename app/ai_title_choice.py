"""Two people choosing a film. Use the title as data, never as a synopsis."""
from dataclasses import dataclass
import re

from app.ai_sharing import refers_to_contact


_COMPANION = r'(?:室友|舍友|朋友|同桌|同事|同学|姐姐|妹妹|哥哥|弟弟|爸爸|妈妈|家人)'
_PLAYER = rf'(?:(?:我的?)?{_COMPANION}|我|他|她)'
_TITLE = r'[^《》\r\n]{1,48}'
_WANT = r'也?(?:更?想看|选了|挑了)'
_PICKING = re.compile(rf'我[跟和]我?(?P<other>{_COMPANION})(?:正在|在|想)(?:挑|选)(?:今晚的?|今天的?)?(?:片子?|电影)')
_TWO = re.compile(
    rf'(?P<a>{_PLAYER}){_WANT}\s*《(?P<first>{_TITLE})》[，,。 ]*(?:而|但|可是|不过)?'
    rf'(?P<b>{_PLAYER}){_WANT}\s*《(?P<second>{_TITLE})》')
_NEW = re.compile(rf'(?P<who>{_PLAYER})(?:刚才|后来|现在|又)?(?:改主意了[，, ]*{_WANT}|改成看?|改看)《(?P<title>{_TITLE})》了?')
_MAYBE = re.compile(rf'(?:可|可是|不过)?我(?:又|还|也)?有点(?:儿)?想看《(?P<title>{_TITLE})》了?')
_WAIT = re.compile(r'我还没(?:有)?(?:决定|想好)(?:要不要)?换')
_END = re.compile(rf'(?:最后|后来|结果)?我们(?:俩)?(?:最后|终于|还是)?(?:挑了|选了|决定看|定了)《(?P<title>{_TITLE})》')
_LATER = re.compile(rf'(?:我们)?把?《(?P<title>{_TITLE})》留到明天(?:看)?了?')
_WHICH = r'(?:哪一?部|什么)(?:电影|片子)?'
_ASK = re.compile(
    rf'(?:那|后来|现在|所以|先不管我俩|你还记得|[，, ]){{0,3}}(?:'
    rf'(?P<choice>你(?:自己)?(?:更?想看|想?选|挑){_WHICH})|'
    rf'(?:刚才|刚刚)?(?P<who>{_PLAYER})(?P<first>最早|一开始|最初)?(?:刚才|现在)?'
    rf'(?:选|挑|想看|改成|改看)(?:的?是|了|的)?{_WHICH}|'
    rf'(?P<mine>我呢)|'
    rf'(?P<same>我们(?:俩|两个)?(?:现在)?想看的是(?:不是)?同一部)|'
    rf'(?P<changed>我(?:已经)?(?:决定换|改成《{_TITLE}》)了?)|'
    rf'(?P<finished>我们(?:俩)?(?:最后|后来|到底)?(?:挑|选|决定看)(?:的是|了)?{_WHICH})|'
    rf'(?P<tomorrow>(?:有一部留到明天了[，, ]*是|明天我们要看|留到明天的是){_WHICH})'
    rf')(?:了|吗|来着|呢|呀|啊)*')


def _event(text):
    if not text or len(text) > 155:
        return None
    line = text.strip().rstrip('。！!~～啊呀啦 ')
    ask = _ASK.fullmatch(line.rstrip('？? '))
    if ask and (not (ask['changed'] or ask['same']) or line.endswith(('吗', '？', '?')) or '是不是' in line):
        return ask
    if line.endswith(('？', '?', '吗')):
        return None
    for pattern in (_TWO, _PICKING, _NEW, _MAYBE, _WAIT, _END, _LATER):
        if item := pattern.fullmatch(line.rstrip('呢')):
            return item
    return None


def title_followup(text):
    return _event(text) is not None


def _role(text):
    return text if text == '我' else text.lstrip('我的')


@dataclass
class _Votes:
    mate: str
    pronoun: str
    original: tuple
    mine: str
    theirs: str
    possible: str = ''
    final: str = ''

    def role(self, who):
        who = _role(who)
        if who == '我':
            return 'mine'
        if who in ('他', '她') and self.pronoun and who != self.pronoun:
            return ''
        return 'theirs' if refers_to_contact(who, self.mate) else ''

    def apply(self, item):
        title = item['title'].strip() if 'title' in item.groupdict() else ''
        if item.re is _ASK:
            return not item['who'] or bool(self.role(item['who']))
        if item.re is _WAIT:
            return bool(self.possible)
        if item.re is _END and title:
            self.final = title
            return True
        if self.final or title not in self.original:
            return False
        if item.re is _MAYBE:
            self.possible = title
        elif item.re is _NEW:
            side = self.role(item['who'])
            if not side:
                return False
            if side == 'mine':
                self.mine, self.possible = title, ''
            else:
                self.theirs = title
                if item['who'] in ('他', '她'):
                    self.pronoun = item['who']
        else:
            return False
        return True


def _pair(item, before):
    if (item['a'] == '我') == (item['b'] == '我'):
        return None
    mine, theirs, who = (item['first'], item['second'], item['b']) if item['a'] == '我' else (
        item['second'], item['first'], item['a'])
    other = _role(who)
    pronoun = other if other in ('他', '她') else ''
    mate = before['other'] if before and before.re is _PICKING else other
    if not refers_to_contact(other, mate) or not mine.strip() or not theirs.strip():
        return None
    original = mine.strip(), theirs.strip()
    return _Votes(mate, pronoun, original, *original)


def _recent(previous):
    votes = last = None
    for text in previous:
        item = _event(text)
        if item and item.re is _TWO:
            votes = _pair(item, last)
        elif not item or not votes or not votes.apply(item):
            votes = None
        last = item
    return votes


def _answer(ask, votes, previous):
    if ask['choice']:
        if votes.original[0].casefold() == votes.original[1].casefold():
            return '', {}
        return '只凭片名。选两部里你自己想看的一部。用“我想看《”开头，只说片名。', {'两部候选片': list(votes.original)}
    if ask['same']:
        if votes.mine.casefold() == votes.theirs.casefold():
            return '两人现在想看同一部。直接说是同一部。', {'两个人现在都想看': votes.mine}
        return '他们选的还不是同一部。只答不一样，不替他们选。', {}
    if ask['changed'] and votes.possible:
        return '他只是有点想，自己还没换。只说没定下来，简短。', {}
    if ask['finished']:
        if votes.final:
            return '他们最后选定了这一部。只报片名。', {'最后挑的片': votes.final}
        return '听说了两个想法，最后还没定下来。只说还没有告诉你。', {}
    if ask['mine']:
        prior = _event(previous[-1])
        if not (prior and prior.re is _ASK and prior['who'] and votes.role(prior['who']) == 'theirs'):
            return '', {}
    if ask['who'] or ask['mine']:
        side = votes.role(ask['who'] or '我')
        if not side:
            return '', {}
        own = side == 'mine'
        person = '听众' if own else votes.mate
        if ask['first']:
            return '只回答最开始的选择，直接说片名。', {person + '最早选': votes.original[0 if own else 1]}
        label = '听众自己想看' if own else '另一位想看'
        return '他问' + label + '哪一部。只报片名，用“是《”起头。', {person + '想看': votes.mine if own else votes.theirs}
    return '', {}


def title_turn(text, previous, *, can_ask):
    item = _event(text)
    if not item:
        return '', {}
    if item.re is _PICKING:
        return ('他们在挑片。你想听听他们各自想看什么。只问这一句。' if can_ask
                else '他们在挑片。只说你有点好奇他们会选什么。'), {}
    if item.re is _TWO:
        pair = _pair(item, _event(previous[-1]) if previous else None)
        if pair and pair.mine.casefold() == pair.theirs.casefold():
            return '两人现在想看同一部。只说他俩想到一块儿去了，用“你们”开头，简短。', {}
        if pair:
            return '他们一个人挑了一部。只接两个人各有心头好这点，不给片子编剧情。', {}
        return '', {}
    if item.re is _ASK and item['finished'] and previous:
        # The final announcement is sufficient even after the names of the
        # two voters and their initial preferences have scrolled away.
        last = _event(previous[-1])
        if last and last.re is _END and last['title'].strip():
            return '他们最后选定了这一部。只报片名。', {'最后挑的片': last['title'].strip()}
    if item.re is _ASK and item['tomorrow']:
        # Even a confirmed choice for tonight doesn't identify tomorrow's film.
        for line in reversed(previous):
            earlier = _event(line)
            if not earlier:
                break
            if earlier.re is _LATER and earlier['title'].strip():
                return '他们明确说过留到明天的片名。只答片名。', {'留到明天的片': earlier['title'].strip()}
            if earlier.re is _END:
                return '没听到留了哪部。只说你不知道。用“这我”开头，几个字。', {}
        return '', {}
    votes = _recent(previous)
    if not votes:
        return '', {}
    if item.re is _ASK:
        return _answer(item, votes, previous)
    if votes.apply(item):
        if item.re is _NEW:
            if votes.mine.casefold() == votes.theirs.casefold():
                return '两人现在选到一起了。只说他俩想到一块儿去了，用“你们”开头，简短。', {}
            return '其中一位改了主意。只接这个变化，不猜理由。', {}
        if item.re is _MAYBE:
            return '他还在犹豫。你也懂越选越难的感觉。只说是会有点难选，几个字。', {}
        if item.re is _WAIT:
            return '他还没换主意。只说慢慢选就好，简短。', {}
        if item.re is _END:
            return '他们已经挑好了。用“祝你们”开头，只说希望他们看得开心。', {}
    return '', {}
