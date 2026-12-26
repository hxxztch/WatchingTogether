"""An invitation reported by the listener, distinct from one with Yachiyo."""
import re

from app.ai_plan_dates import DAYS
from app.ai_sharing import refers_to_contact
from app.ai_turn import titles, without_titles


_PERSON = r'(?:同桌|室友|舍友|同学|朋友|同事|哥哥|弟弟|姐姐|妹妹|爸爸|妈妈)'
_UNIT = r'[一二两三四五六七八九十\d]{1,2}集'
_ONCE = r'(?:一口气|一次性|一下子|一气)'
_DAY = rf'(?:{DAYS.pattern})(?:上午|下午|晚上)?'
_OFFER = re.compile(
    rf'(?:我的?)?(?P<person>{_PERSON})(?P<when>{_DAY})?也?约了?我(?P<later>{_DAY})?'
    rf'(?:一起)?看\s*《(?P<title>[^《》\r\n]{{1,64}})》'
    rf'(?:[，,。 ]*(?P<pronoun>[他她])(?:说)?(?:想|要|打算)(?:要)?'
    rf'(?:(?P<all>{_ONCE}看完)|(?:一次|先|只|就|最多){{0,2}}看(?P<count>{_UNIT})))?[啊呀呢啦。！!~～ ]*')
_END = r'(?:了|的|来着|呢|啊|呀|吗|么|吧|[？? ])*'
_ASK = re.compile(
    rf'(?:那|所以|之前|你还记得|还记得|[，, ]){{0,3}}(?:'
    rf'(?:我(?P<accepted>答应)了?)?(?:我的?)?(?P<person>{_PERSON})(?:之前|刚才|也)?(?:'
    rf'约了?我(?:一起)?(?:看\s*…?\s*(?:的|是|的是|约在|定在)?|(?:是|约在)?)'
    rf'(?:(?P<day>哪天|哪一天|周几|星期几|几号)(?:一起)?看?\s*…?|(?P<title>哪部|哪一部|什么电影))'
    rf'|(?:是|也)?(?:说过?)?(?:只?想要?|要|打算)?(?:一次)?[只就]?(?P<limit>看(?:几集|{_UNIT})|{_ONCE}看完)'
    rf'|说过?(?:要|会|想)?(?P<wait>等我)|(?:的邀约|的邀请)?)'
    rf'|(?:那个)?(?:想要?|要|说要|打算){_ONCE}看完的(?:人)?是?(?P<who>谁)'
    rf'|(?P<whose>谁)(?:想要?|要|说要|打算){_ONCE}看完){_END}')
_CHANGE = re.compile(r'改主意|改到|改在|改约|改期|改看|换成|改口|没这回事|记错|说错|不约|没约|约错|不看|取消|'
                     r'只看|就看|看完|看[一二两三四五六七八九十\d]{1,2}集|约了?我.*看')
_NO_DATE = '没听到这部片的约定。只说你不清楚是哪天，不报另一部片的日子。'
_FROM = '这是别人约他看电影。'
_ANSWER = re.compile(r'(?:后来|然后|最后)?我(?:就)?(?P<yes>答应|拒绝)了')
_WAIT = re.compile(rf'(?:后来|然后|最后)?(?P<who>[他她]|{_PERSON})说(?P<no>不|会|要)?等我了?')


def _invitation(text):
    item = _OFFER.fullmatch(text.strip())
    if (not item or not item['title'].strip() or (item['when'] and item['later'])
            or (item['pronoun'] and not refers_to_contact(item['pronoun'], item['person']))):
        return None
    return item


def guest_question(text):
    if len(text) > 100 or len(titles(text)) > 1:
        return None
    plain = without_titles(text).strip()
    if not re.search(r'谁|哪|什么|几|[吗么呢？?]|来着|还记得', plain):
        return None
    ask = _ASK.fullmatch(plain.rstrip('。'))
    if not ask or not any(ask[field] for field in ('day', 'title', 'who', 'whose', 'accepted', 'wait', 'limit')):
        return None
    if ask['accepted'] and (ask['day'] or ask['wait'] or ask['limit'] or ask['title']):
        return None
    return ask


def guest_offer(text):
    item = _invitation(text)
    if item and item['all']:
        return '对方想一次看完。你一听就想到追到停不下来的滋味。只感叹一句那个人好有干劲。'
    return ''


def _clarified(ask, text, offer):
    """A pronoun or bare acceptance can only follow the invitation directly."""
    line = text.strip().rstrip('。！!呀啦 ')
    if ask['accepted'] and (answer := _ANSWER.fullmatch(line)):
        if answer['yes'] == '答应':
            return '他答应了邀请。只说他答应了，用“你答应”开头，几个字。'
        return '他拒绝了邀请。只说他没答应，用“你没”开头，几个字。'
    if ask['wait'] and (wait := _WAIT.fullmatch(line)) and refers_to_contact(wait['who'], ask['person']):
        person = ask['person']
        subject = wait['who']
        if subject in ('他', '她') and offer['pronoun'] and subject != offer['pronoun']:
            return ''
        if wait['no'] == '不':
            return f'{person}明确说不等了。只说{person}不等，用“{subject}说”开头。'
        return f'{person}说过要等听众。只说{person}会等，用“{subject}说”开头。'
    return ''


def _reply(ask, item):
    if ask['day']:
        if day := item['when'] or item['later']:
            return _FROM + '只报提议的日子，几个字。', {'提议的日子': day}
    if ask['title']:
        return _FROM + '只报片名。用“是《”起头，简短。', {'对方约他看的片名': item['title'].strip()}
    if ask['limit']:
        if item['all']:
            # person is a closed set of roles, never a name or a free-form title.
            person = item['person']
            return '只答这个人想怎么追剧。用“想”开头，几个字。', {person + '的打算': '一口气看完'}
        if item['count']:
            return _FROM + '只答那个人想看几集。', {'对方想看': item['count']}
    if ask['wait']:
        return '没提过要等。你不确定，用“这我”起头，几个字。', {}
    if ask['accepted']:
        return '没有听他说答应与否。只说没听他提过，几个字。', {}
    return None


def guest_fact(ask, question, turns):
    """Do not infer acceptance, timing, or sequence from a prior bot response."""
    target = titles(question)
    other = None
    owners = {}
    for i, (number, text) in enumerate(turns):
        item = _invitation(text)
        if item:
            if not ask['person']:
                if item['all']:
                    owners.setdefault(item['person'], number)
                continue
            if item['person'] != ask['person']:
                continue
            if target and target != titles(text):
                other = number
                continue
            if answer := _reply(ask, item):
                return (number,), answer
            return None
        line = without_titles(text)
        if line.endswith(('?', '？')) or guest_question(text):
            continue
        if (ask['wait'] or ask['accepted']) and i + 1 < len(turns):
            source, previous = turns[i + 1]
            invitation = _invitation(previous)
            if invitation and invitation['person'] == ask['person']:
                if clarified := _clarified(ask, text, invitation):
                    return (source, number), (clarified, {})
        if (ask['wait'] or ask['accepted']) and re.search(r'约了?我|邀请我|我约了?', line):
            break
        if (_CHANGE.search(line) or (ask['wait'] and '等' in line)
                or (ask['accepted'] and re.search(r'答应|同意|拒绝|说好|回绝|应下', line))):
            break
    if len(owners) == 1:
        person, number = next(iter(owners.items()))
        return (number,), (_FROM + '只说是他的谁提的。', {'一口气看完的提议来自': person})
    if other and ask['day']:
        return (other,), (_NO_DATE, {})
    return None


# Who came to the same movie by its trailer, and who by its music?
_PIECE = r'(?:看[了的过]?(?:是)?预告片?|听[了的过]?(?:是)?(?:片[头尾]曲|主题曲|插曲))'
_ENTRY = re.compile(
    rf'(?P<a>我|[他她]|我?{_PERSON})是?先(?P<first>{_PIECE})[，,。 ]*(?:而|但|不过)?'
    rf'(?P<b>我|[他她]|我?{_PERSON})是?先(?P<second>{_PIECE})')
_MUSIC = r'(?:片[头尾]曲|主题曲|插曲)'
_FIRST = re.compile(rf'(?:那|所以|你还记得)?(?:谁是?先{_PIECE}|我是?先听[了的]?是?(?:什么|哪首歌|{_MUSIC})'
                    r'|我(?:已经|有)?看[了过]?预告片?了?)')
_NOT_SEEN = re.compile(r'我(?:还|其实|其实还)?没(?:有)?看过?预告片?')
_NOW_SEEN = re.compile(r'(?:刚[刚才]?|后来)?我(?:也|刚[刚才]?|已经|后来|终于){0,2}看[了过]预告片?了?')


def _entry(text):
    pair = _ENTRY.fullmatch(text.strip().rstrip('。！!呀啦呢 '))
    if not pair or (pair['a'] == '我') == (pair['b'] == '我') or pair['first'][0] == pair['second'][0]:
        return None
    mine, theirs = (pair['first'], pair['second']) if pair['a'] == '我' else (pair['second'], pair['first'])
    who = pair['b'] if pair['a'] == '我' else pair['a']
    return who.lstrip('我'), mine[0], re.search(_MUSIC, mine + theirs)[0]


def screening_companion(previous):
    """Accept a single intervening trailer/music pair referring to that companion."""
    if not previous:
        return ''
    pair = _entry(previous[-1])
    if pair and len(previous) < 2:
        return ''
    invitation = _invitation(previous[-2 if pair else -1])
    if invitation and (not pair or refers_to_contact(pair[0], invitation['person'])):
        return invitation['person']
    return ''


def first_look(text, previous):
    line = text.strip().rstrip('。！!呀啦呢 ')
    if entry := _entry(line):
        focus = '听歌' if entry[1] == '听' else '看预告'
        return f'他们聊的是各自先接触的部分。只接他一个人先{focus}这点，用“原来你”开头，十来个字。'
    ask = line.rstrip('？?吗呢呀啊 ')
    denial = not line.endswith(('？', '?', '吗')) and _NOT_SEEN.fullmatch(line)
    if not (denial or _FIRST.fullmatch(ask)):
        return ''
    state = ''
    for part in reversed(previous[-4:]):
        raw = part.strip().rstrip('。！!呀啦呢 ')
        if pair := _entry(raw):
            person, mine, song = pair
            if '听' in ask:
                named = re.search(_MUSIC, ask)
                if named and named[0] != song:
                    break
                if mine == '听':
                    return f'听众先听{song}。只说是听众先听的什么，用“你”开头，简短。'
                if '谁' in ask:
                    return f'是{person}先听{song}。只说是{person}先听的，用“是{person}”起头。'
            elif '谁' in ask:
                if mine == '看':
                    return '听众先看预告。只说是他先看的，用“你”开头。'
                return f'是{person}先看预告。只说是{person}先看的，用“是{person}”起头。'
            elif mine == '看':
                return '' if denial or state else '听众先看预告。只告诉他是他看过，用“你看过”开头，几个字。'
            elif denial:
                return '他还没看预告。只说那就慢慢来。不许诺别的事。'
            elif state == 'no':
                return '听众还没看预告。只说他还没看，用“还没”开头，几个字。'
            elif state == 'yes':
                return '听众后来也看了预告。只告诉他是他看过，用“你看过”开头，几个字。'
            else:
                return '没说有没有看预告。只说你不知道。用“这我”开头，几个字。'
            break
        if _NOT_SEEN.fullmatch(raw):
            state = state or 'no'
        elif _NOW_SEEN.fullmatch(raw):
            state = state or 'yes'
        elif not _FIRST.fullmatch(raw.rstrip('？?吗呢呀啊 ')):
            break
    return ''
