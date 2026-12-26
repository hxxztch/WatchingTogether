"""Picking a film with someone else. Only the current exchange supplies choices."""
from dataclasses import dataclass
import re

from app.ai_support import ACTION_QUERY, own_request, request_only, support_mode
from app.ai_taste import FILM_GENRE


_MATE = r'(?:室友|朋友|同事|同学|同桌|姐姐|妹妹|哥哥|弟弟|爸爸?|妈妈?|家人)'
_PERSON = rf'(?:我|他|她|{_MATE})'
_TURN = re.compile(r'(?:今天|今晚|这回|这次)?(?:轮到|该)我(?:来|负责)?(?:挑|选)(?:片子?|电影)了?')
_DIFFER = re.compile(
    rf'(?:我[和跟](?P<who>{_MATE})|(?P<first>{_MATE})[和跟]我)(?:俩)?(?:都)?'
    r'(?:想看的(?:电影|片子|类型)?|想看的?电影|想看的?片子|挑的片子)(?:不太|不|完全不)一样')
_PICK = re.compile(
    rf'(?P<who>{_PERSON})(?:今天|今晚|这次|刚才|现在)?(?:其实|还是|更|比较|只|就|偏偏|也|又|倒是|突然|改成){{0,2}}'
    rf'想看(?:一部|个)?(?P<what>{FILM_GENRE})')
_SPLIT = re.compile(r'^[，,。；; ]*(?:但|可是|而|不过|倒是)?')
_ALMOST = re.compile(r'我(?:刚才|刚刚)?(?:差一?点[儿]?|险些)(?:就|又|直接|脱口而出){0,3}说[了]?[“「"]?随便[”」"]?了?')
_SAID = re.compile(r'我(?:刚才|最后|刚刚|已经|真的|还真|还是){0,3}说了?[“「"]?随便[”」"]?了?')
_IF_BOTH = re.compile(rf'(?:那)?(?:要是|如果|万一)(?P<who>她|他|{_MATE})也说[“「"]?随便[”」"]?(?:呢|怎么办|咋办)?')
_SPOKEN = re.compile(r'我(?:刚才|刚刚|到底|真的){0,2}(?:有没有?|有)?说[了过]?[“「"]?随便[”」"]?(?:了没|了|吗|来着){0,2}')
_DRAFT = re.compile(
    r'(?:就当你是我|假装你是我|替我|帮我|那你|那|直接|你来|试着|用我的口气|[，, ]){1,5}'
    r'(?:说给[他她]听|跟[他她]说|回[他她]|说一句|说一遍|你会怎么说)(?:[，, ]*(?:就|只要)?一?句(?:话)?)?')
_WHO = re.compile(
    rf'(?:那|所以|你还记得|还记得)?(?:刚才|刚刚|之前|一开始)?'
    rf'(?:是?谁(?:刚才)?(?:更|最|说过?|说自己)?想看(?P<kind>{FILM_GENRE})'
    rf'|想看(?P<genre>{FILM_GENRE})的是谁|(?P<who>{_PERSON})(?:刚才|刚刚|说过?|说自己)?'
    r'(?:更)?想看(?:哪种|什么|啥|哪类)(?:电影|片子|来着)?)(?:来着|吗|呀|呢|啊)?')
_DECIDE = re.compile(
    rf'(?:那|最后|后来|现在|结果)?我们(?:俩)?(?:最后|还是|已经|终于)?(?:说好|决定|选|定|改成)(?:了)?(?:看)?(?P<film>{FILM_GENRE})')
_FINAL = re.compile(r'(?:那|所以)?我们(?:俩)?(?:最后|到底|刚才)?(?:决定|选|说好|定)(?:了)?(?:看)?(?:什么|哪种|哪类)(?:片子|电影)?(?:来着)?')
_LEAVE = re.compile(r'(?:(?:等一下|等会儿|那|好|行|先这样)[，, ]*)?我去(?:找|跟|和)[他她](?:聊聊|聊两句|商量一下|说一下|说一声|说说)')


_INVITE = re.compile(
    r'(?:换一?个话题[，, ]*)?(?:今天|今晚|现在|这会儿)?(?:你?(?:想不想|要不要|愿不愿意)|你(?:想|要)|我想[跟和]你)'
    r'(?:一起)?(?:挑|选)一?部(?:片子?|电影)(?:看|看看)?(?:吗|呢|呀|啊)?')
_LET_HER = re.compile(
    r'(?:那|这次|这回|还是|就|今晚|[，, ]){0,4}你(?:自己|来|自己来)?(?:选|挑)(?:一部|部片子?|电影)?(?:吧|啊)?'
    r'(?:[，, ]*(?:不要|别|不用)(?:再)?让?我(?:来)?(?:选|挑)(?:了)?)?')
_WHY_HER = re.compile(
    r'(?:那|你|就|到底|是|[，, ]){0,3}(?:图什么|图啥|为什么(?:想看|选|挑)?(?:它|这部|这个)?|'
    r'为啥(?:选|挑|想看)?(?:它|这部|这个)?|理由)(?:呀|呢|啊)?')
_STARTED = re.compile(
    r'(?:等下|等等|对了|刚才|[，, ]){0,3}(?:我们|咱们|咱俩|咱们俩|我们俩)(?:这次|刚才|现在)?'
    r'(?:还没|没有|没)(?:开始看|开看|开始放|开始播放)(?:片子?|电影)?(?:对吗|对吧|吧|是吧|呢)?')


def film_invitation(question):
    """An invitation to choose together, without titles or a report about others."""
    text = question.strip().rstrip('。？！!?…～~ ')
    return len(text) <= 48 and bool(_INVITE.fullmatch(text))


def pick_together(question, previous):
    if film_invitation(question):
        return '他邀你一起挑部电影。你很愿意。还在选片，先说想看一部讲忘年交的电影。别编片名、剧情或共同经历。'
    if not previous or len(question) > 48:
        return ''
    text = question.strip().rstrip('。？！!?…～~ ')
    if not any(pattern.fullmatch(text) for pattern in (_LET_HER, _WHY_HER, _STARTED)):
        return ''
    offered = picked = False
    for line in previous[-3:]:
        part = line.strip().rstrip('。？！!?…～~ ')
        if film_invitation(line):
            offered, picked = True, False
        elif offered and _LET_HER.fullmatch(part):
            picked = True
        elif not (picked and _WHY_HER.fullmatch(part)):
            offered = picked = False
    if not offered:
        return ''
    if _STARTED.fullmatch(text):
        return '你俩还没开始看电影。他说得对。只说对呀。'
    if _LET_HER.fullmatch(text):
        return ('他让你来挑。你喜欢电影里的忘年交。只从《飞屋环游记》和《实习生》挑一部提议。'
                '用“我选”起头，只报一个片名，别反问。')
    if picked:
        return ('他在问你刚才选片的理由。你偏爱忘年交，想看差了好多岁的人怎么成了玩伴。'
                '用“我想看”起头，说自己的期待。只谈兴趣，别复述片名、剧情或以前一起看过的事。')
    return ''


def _genre(name):
    return re.sub(r'(?:电影|片)$', '', name)


def _picks(text):
    first = _PICK.match(text)
    if not first:
        return []
    if first.end() == len(text):
        return [first]
    # With no comma, the next subject still has to start a complete
    # second declaration. Never infer a second vote from a fragment.
    other = _PICK.fullmatch(_SPLIT.sub('', text[first.end():], count=1))
    return [first, other] if other else []


def film_followup(question):
    if len(question) > 66:
        return False
    text = question.strip().rstrip('。？！!?…～~ ')
    return any(p.fullmatch(text) for p in (
        _WHO, _FINAL, _ALMOST, _SPOKEN, _SAID, _IF_BOTH, _DRAFT, _DECIDE, _LEAVE, _PICK,
        _LET_HER, _WHY_HER, _STARTED
    )) or bool(ACTION_QUERY.fullmatch(question.strip()))


@dataclass
class _Choices:
    mate: str = ''
    mine: str = ''
    theirs: str = ''
    said: str = ''
    decided: str = ''
    pronoun: str = ''

    def same(self, subject):
        if subject == self.mate:
            return True
        if subject not in ('他', '她') or (self.pronoun and self.pronoun != subject):
            return False
        if (subject == '他' and self.mate in ('妈妈', '妈', '妹妹', '姐姐')
                or subject == '她' and self.mate in ('爸爸', '爸', '哥哥', '弟弟')):
            return False
        return self.mate not in ('他', '她')

    def add(self, picks):
        if len(picks) == 2 and sum(p['who'] == '我' for p in picks) != 1:
            return False
        for pick in picks:
            if pick['who'] == '我':
                self.mine = pick['what']
            elif not self.mate or self.same(pick['who']):
                self.mate = self.mate or pick['who']
                if pick['who'] in ('他', '她'):
                    self.pronoun = pick['who']
                self.theirs = pick['what']
            else:
                return False
        return True

    @property
    def label(self):
        return '另一位' if self.mate in ('他', '她') else '听众的' + self.mate

    @property
    def detail(self):
        return {'听众想看': self.mine, self.label + '想看': self.theirs}

    def addressed(self, text):
        match = re.search(r'[他她]', text)
        return not match or self.same(match[0])


def _recent(previous):
    """An unrelated statement, question or change of company breaks the link."""
    pair = None
    for raw in previous:
        text = raw.strip().rstrip('。？！!?…～~ ')
        asking = raw.rstrip().endswith(('？', '?'))
        if not asking and (match := _DIFFER.fullmatch(text)):
            pair = _Choices(match['who'] or match['first'])
        elif not asking and (picks := _picks(text)):
            pair = pair or _Choices()
            if not pair.add(picks):
                pair = None
        elif not pair:
            continue
        elif not asking and (_ALMOST.fullmatch(text) or _SAID.fullmatch(text)):
            pair.said = 'almost' if _ALMOST.fullmatch(text) else 'said'
        elif not asking and (agreed := _DECIDE.fullmatch(text)):
            pair.decided = agreed['film']
        elif hypothetical := _IF_BOTH.fullmatch(text):
            if not pair.same(hypothetical['who']):
                pair = None
        elif ACTION_QUERY.fullmatch(raw.strip()) or _DRAFT.fullmatch(text):
            if not pair.addressed(text):
                pair = None
        elif _WHO.fullmatch(text) or _FINAL.fullmatch(text) or _SPOKEN.fullmatch(text):
            continue
        else:
            own = own_request(raw)
            if support_mode(own) not in ('wait', 'listen') or not request_only(own):
                pair = None
    return pair if pair and pair.mine and pair.theirs else None


def _recall(ask, pair):
    if who := ask['who']:
        if who != '我' and not pair.same(who):
            return '', {}
        if who == '我':
            return ('他在问本来自己想看的类型。用“你”开头，说' + pair.mine + '。', {'听众想看': pair.mine})
        mate = pair.mate
        label = mate if mate in ('他', '她') else '你' + mate
        return ('他在问' + mate + '想看的类型。用“' + label + '”开头，说' + pair.theirs + '。',
                {pair.label + '想看': pair.theirs})
    kind = _genre(ask['kind'] or ask['genre'])
    mine, theirs = (_genre(choice) == kind for choice in (pair.mine, pair.theirs))
    if mine and theirs:
        return ('他们想看同一种电影。用“你们俩”起头，直接答都想看。',
                {'想看' + kind + '片的人': '听众和' + pair.label})
    if mine:
        return '想看这种片子的是听众自己。面对听众回答，用“你”起头，只说是谁。', {}
    if theirs:
        cue = '问的是谁。只回答一个称呼，' + pair.mate + '。'
        if pair.mate not in ('他', '她'):
            cue += '用第二人称说是他的' + pair.mate + '。'
        return cue, pair.detail
    return '他俩都没说过想看这种电影。只说没听他们提过。', {}


def film_turn(question, previous, *, can_ask):
    if len(question) > 66:
        return '', {}
    text = question.strip().rstrip('。？！!?…～~ ')
    asking = question.rstrip().endswith(('？', '?'))
    if not asking:
        if _TURN.fullmatch(text):
            return ('今天轮到他挑片。你有点好奇他想看什么，只问这个。' if can_ask
                    else '今天轮到他挑片。你很期待他的选择。只说自己的期待。'), {}
        if _DIFFER.fullmatch(text):
            return ('他跟别人想看的片子不同。好奇他们各想看什么，只问这个。' if can_ask
                    else '他俩想看的不同。你在听，先应一声让他接着讲。'), {}
        if len(picks := _picks(text)) == 2:
            pair = _Choices()
            if pair.add(picks) and _genre(pair.mine) != _genre(pair.theirs):
                return ('听众想看' + pair.mine + '，另一位想看' + pair.theirs + '。'
                        '你想到两类片子有个共同的乐趣，短短说一点。'), {}
    if not film_followup(question) or not (pair := _recent(previous)):
        return '', {}
    if ask := _WHO.fullmatch(text):
        return _recall(ask, pair)
    if _FINAL.fullmatch(text):
        if pair.decided:
            return ('你记得他们已经选好了' + pair.decided + '。只报片种，不接建议。', {'他们最后选定的类型': pair.decided})
        return '关于他们俩挑片的结果，你还没听说。陈述句，只说你没听说。', pair.detail
    if not asking and (agreed := _DECIDE.fullmatch(text)):
        return '他俩商量好了，决定看' + agreed['film'] + '。为他们终于选好开心一下。', {}
    if pair.decided:
        return '', {}
    if not asking and _ALMOST.fullmatch(text):
        return '幸好他没说随便。你也不想放弃自己真正想看的电影。只感叹一句。', {}
    if _SPOKEN.fullmatch(text) and (asking or '没' in text or '吗' in text):
        if pair.said == 'almost':
            return '他问自己有没有说过这句话。只回答没说，他忍住了。', {'他刚才说的情况': '差点说随便，没说出口'}
        if pair.said:
            return '他在问刚才有没有讲随便。你记得他确实讲了。直接对他说，用“你”字开头。', {'他刚才说的情况': '说了随便'}
        return '', {}
    if not asking and _SAID.fullmatch(text):
        return '这次他真的说了随便。轻轻应一声，别推断他们最后挑了哪部。', {}
    if not asking and (pick := _PICK.fullmatch(text)) and pick['who'] == '我':
        return '他说自己想看' + pick['what'] + '。顺着这类片子说一点你也感兴趣的地方，先别替他安排。', {}
    if hypothetical := _IF_BOTH.fullmatch(text):
        if pair.same(hypothetical['who']):
            return '假如两个人都说随便，你会和同伴轮流挑片。用第一人称，别把建议塞给听众。', {}
        return '', {}
    if not pair.addressed(text):
        return '', {}
    if _DRAFT.fullmatch(text):
        return '请帮他拟一句跟' + pair.mate + '商量的话，第一人称说自己想看' + pair.mine + '。只给这一句对白。', {}
    if not asking and _LEAVE.fullmatch(text):
        return '他想先去和同伴聊两句。等他回来再聊，只应一声。', {}
    if action := ACTION_QUERY.fullmatch(question.strip()):
        if action['self']:
            return '他想听你的做法。你会先说你想看哪种电影。讲一句你的打算。', pair.detail
        if action['ask']:
            return '他主动来商量。建议他坦白说自己想看' + pair.mine + '。只给这一步建议，不替人回应。', {}
        return '只知道另一位想看' + pair.theirs + '。你还不知道对方会怎么选。', pair.detail
    return '', {}
