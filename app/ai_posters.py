"""Two described posters. Only the speaker's own choice can be attributed to them."""
from dataclasses import dataclass, replace
import re
from typing import Optional, Tuple


_PART = r'(?:导演|主演|片名|演员表|上映日期|画面|构图|色调|颜色)'
_FIRST = rf'先(?:看|找)(?P<part>{_PART})(?:的名字)?'
# Only a clear next step may follow the first one. A question or a take-back
# after a comma invalidates the whole claim.
_LATER = (r'[，, ]*(?:(?:感觉|觉得)?(?:氛围|感觉)对了)?(?:再|然后再?|才)(?:去)?(?:看|找)'
          + _PART + r'(?:的名字)?')
POSTER_HABIT = re.compile(r'我(?:会|一般会|喜欢|通常|一般)?' + _FIRST + f'(?:{_LATER})?')
WHO_LOOKS = re.compile(r'(?:那|刚才|还记得)?谁(?:会|喜欢)?' + _FIRST)


def poster_habit(line):
    text = line.strip().rstrip('？?。.!！呢呀啊吧啦~～ ')
    return bool(POSTER_HABIT.fullmatch(text) or WHO_LOOKS.fullmatch(text))


# The full description is shown as data. Only short, unambiguous nouns and
# positions from this vocabulary are used for an elliptical reply.
_NOUN = (r'灯塔|车站|火车|列车|电车|公交车|自行车|单车|飞机|飞船|小船|帆船|船|小猫|黑猫|白猫|猫|'
         r'小狗|狗|兔子|鲸鱼|鲸|小鸟|鸟|蝴蝶|月亮|月球|星星|星空|太阳|日落|天空|云|花|树|海|'
         r'雪人|烟花|气球|房子|雨伞|伞|窗户|长椅|小路|路灯|钟楼|桥|钢琴|吉他|背影|女孩|男孩')
_ARTICLE = r'(?:一(?:张|个|只|艘|辆|列|条|朵|架|座|颗|棵|把|盏|轮|片|间|块))?'
_QUALIFIER = (r'(?:(?:雨里|雪里|雾里|海边|湖边|窗边|山上|海上|水里|夜里|夜空中|黄昏|夕阳下|'
              r'红色|黄色|蓝色|绿色|金色|白色|黑色|发光|撑伞|下雨天)的)?')
_VERB = r'(?:画着|画了|画的是|印着|上面是|上是|是|有)'
_JOIN = r'[，,。 ]*(?:还有|和|而)?'


def _image(side):
    return (f'(?P<{side}_where>一张|另一张|左边|右边|左边那张|右边那张|第一张|第二张)' + _VERB +
            _ARTICLE + f'(?P<{side}_image>{_QUALIFIER}(?P<{side}>{_NOUN}))')


_PAIR = re.compile(_image('a') + _JOIN + _image('b'))
_SIDE = re.compile(r'(?:那|刚才)?(?P<side>左边|右边|第一张|第二张)(?:画的|画着的|的)?是什么(?:来着)?')
_FLIP = re.compile(r'(?:不对|我?说反了|我?说错了)[，,。 ]*(?P<side>左边|右边)是' + _ARTICLE + f'(?P<name>{_NOUN})')
_CHOICE = re.compile(r'(?:但是?|不过|可是)?(?:其实|这回|这次|那)?(?P<who>我)?(?:还是|更|偏偏|也|就)?'
                     r'(?P<verb>选|喜欢|想看)(?:的是|了)?'
                     rf'(?P<what>另一张|左边|右边|第一张|第二张|{_NOUN})(?:的?那张|的?这张)?(?:海报)?')
_CONTRAST = re.compile(r'[，, ]+(?=但|不过|可是|这[次回])')
_HER_PICK = re.compile(r'^(?:嗯|那|我嘛|[，, ]){0,3}我(?:会|想|就|更|要|还是)?(?:先看|选|喜欢|偏心|挑|想看)'
                       r'(?:的是|的是那张|了)?(?P<choice>[^，,。！!、\n]{1,24})')
_AMBIGUOUS = re.compile(r'不选|都|再选|改选|反悔|选错|[?？]|还是|或者|另外|另一张|、|和|也选|两张|'
                        r'不对|算了|改主意|想改|说反|说错|[，,。 ]不[，,。 ]')
_IMAGE = rf'(?:左边|右边|第一张|第二张|{_QUALIFIER}(?:{_NOUN}))(?:的?那张)?'
_WHY = re.compile(
    r'(?:那|你|是|到底|刚才|选它|[，, ]){0,4}(?:为什么|为啥|怎么会|怎么就|理由)'
    r'(?:(?:偏偏|会|就)?(?:选|挑|喜欢|看上)(?:了|中)?'
    rf'(?P<target>它|这张|那张|{_IMAGE}))?(?:来着)?')
_IMPRESSION = re.compile(r'(?:那)?你(?:是|最|更)?喜欢(?:它|那张|这张)(?:的)?哪(?:里|儿|一点)|(?:想听听|说说)你的理由'
                         r'|(?:我|可我)?(?:还)?(?:想听听|好奇)你(?:是)?怎么想的')
_COMPARE = re.compile(
    r'(?:那|所以)?(?:咱俩|咱们俩?|我们俩?|我和你|你和我)(?:刚才|刚刚|到底)?(?:各自|各|都)?'
    r'(?:选|挑)(?:了|的|的是)?(?:一样吗|一样不一样|什么|哪一?张)(?:来着)?')
_CHECK = re.compile(
    rf'(?:那)?(?P<who>我|你)(?:刚才|刚刚)?(?:说过?)?(?:选|挑|喜欢)(?:的?还是|了|的是|的)?'
    rf'(?P<name>{_IMAGE})(?:[，, ]?(?:对吗|对不对|是吗|没错|吗))')
_NEGATIVE = re.compile(
    rf'(?:那)?你(?:为什么|为啥)(?:不喜欢|不选|没选)(?P<name>{_IMAGE})'
    rf'|你没选(?P<other>{_IMAGE})[，, ]*是(?:不喜欢|讨厌)(?:吗|才没选的吗)')
_OTHER_LIKE = re.compile(rf'(?:那)?你(?P<ask>是不是)?(?:会|也|还){{0,2}}喜欢(?P<name>{_IMAGE})(?(ask)吗?|吗)')
_MOTIVE = re.compile(rf'你是因为(?:不喜欢|讨厌)(?P<other>{_IMAGE})才选(?P<mine>{_IMAGE})的吗')
_THEIR_REASON = re.compile(rf'(?:那)?我(?:为什么|为啥)(?:喜欢|选|挑)(?:了)?(?P<name>{_IMAGE})')
_SIGHT = re.compile(rf'(?:那)?你(?:真的?|亲眼|能|也|已经){{0,3}}看得?(?:到|见)了?(?P<item>它|{_IMAGE})吗')
_WONDER = re.compile(r'我(?:就|也|还|有点|最|挺|真|倒是){0,3}(?:想看看|好奇|想知道|想瞧瞧)')


def expressed_curiosity(reply):
    """Keep only a pacing signal. Never import details from a generated reply."""
    return 0 < len(reply) <= 120 and bool(_WONDER.search(reply)) and not re.search(r'[“「"\n]|你说|他说|她说', reply)


@dataclass(frozen=True)
class Detail:
    actor: str
    action: str
    target: str
    guess: bool = False

    @property
    def words(self):
        return f'{self.actor}在{self.action}{self.target}'


@dataclass(frozen=True)
class Posters:
    names: Tuple[str, str]
    images: Tuple[str, str]
    labels: Tuple[str, str]
    mine: str = ''
    chosen: str = ''
    liked: str = ''
    wondered: bool = False
    detail: Optional[Detail] = None

    @property
    def data(self):
        return {side + '的海报': picture for side, picture in zip(self.labels, self.images)}

    @property
    def theirs(self):
        return self.chosen or self.liked

    def recall(self, question):
        if self.liked and ('喜欢' in question or not self.chosen):
            return f'你喜欢{self.liked}那张'
        return f'你选的是{self.chosen}那张'

    def name_at(self, description):
        description = re.sub('的?那张$', '', description)
        if description in self.names:
            return description
        if description in self.images:
            return self.names[self.images.index(description)]
        if description in self.labels:
            return self.names[self.labels.index(description)]
        return ''

    def other(self, name):
        return self.names[1 - self.names.index(name)] if name in self.names else ''

    def compare(self, question):
        if not _COMPARE.fullmatch(question):
            return ''
        if not self.mine:
            return '我还没选呢'
        if not self.theirs:
            return '你还没说呢'
        if self.mine == self.theirs:
            if not self.chosen:
                return f'我选{self.mine}，你也说喜欢{self.mine}'
            return f'咱俩都选了{self.mine}那张'
        verb = '选' if self.chosen else '喜欢'
        return f'我选{self.mine}，你{verb}{self.theirs}'

    def check_owner(self, question):
        match = _CHECK.fullmatch(question)
        return match['who'] if match and self.name_at(match['name']) else ''

    def asks_to_see(self, question):
        match = _SIGHT.fullmatch(question)
        return bool(match and (match['item'] == '它' or self.name_at(match['item'])))

    def assumption(self, question, topic):
        if self.mine:
            other = ''
            if match := _NEGATIVE.fullmatch(question):
                other = match['name'] or match['other']
            elif match := _OTHER_LIKE.fullmatch(question):
                other = match['name']
            elif (match := _MOTIVE.fullmatch(question)) and self.name_at(match['mine']) == self.mine:
                other = match['other']
            if other and self.name_at(other) == self.other(self.mine):
                return f'没选不等于不喜欢。只说“我只是更偏心{self.mine}”。'
        if self.theirs:
            reason = _THEIR_REASON.fullmatch(question)
            if (topic == 'theirs' and question in ('为什么', '为啥', '理由')
                    or reason and self.name_at(reason['name']) == (self.liked if '喜欢' in question else self.chosen)):
                return '你知道他挑了什么，不知道他的理由。只说“你还没说原因呀”。'
        return ''

    def impression(self, *, sharing=False):
        image = self.images[self.names.index(self.mine)]
        if sharing and self.theirs:
            if self.theirs == self.mine:
                return (f'你俩都想看{self.mine}那张。你还没看到海报，对它很好奇。'
                        '想和他猜拳，赢了的先看。只提这个主意。')
            other = '他选好了另一张' if self.chosen else '他喜欢另一张'
            return (f'{other}。你还没看到海报，对{image}那张很好奇。'
                    f'想把{self.mine}那张留给自己。用“{self.mine}那张归我”说出你的小愿望，别替他挑。')
        if self.wondered:
            return (f'已经说过自己好奇什么了。你还没看到海报。你觉得光凭{self.mine}猜电影会很好玩。'
                    f'只补一句“我想拿{self.mine}当线索猜片名”，说得随意一点。')
        cue = f'你选的是{image}那张。说说{self.mine}让你有什么感觉。你还没看到海报。'
        return cue + f'用“我想看看”说你对画里的{self.mine}最好奇的一点，答案还不知道。'

    def reason(self, question, *, about_choice):
        if not self.mine:
            return ''
        if match := _WHY.fullmatch(question):
            target = match['target']
            if target and target not in ('它', '这张', '那张'):
                name = self.name_at(target)
                if not name:
                    return ''
                if name != self.mine and '喜欢' in question:
                    return f'他提到另一张海报。只说“我更偏心{self.mine}那张”。'
                if name != self.mine:
                    return f'他记岔了。只说“我选的是{self.mine}那张”。'
                return self.impression()
            if about_choice:
                return self.impression()
        if about_choice and _IMPRESSION.fullmatch(question):
            return self.impression()
        return ''

    def pick(self, reply):
        """Only a clear answer to a direct invitation to pick, never a guess."""
        if not reply or len(reply) > 120:
            return ''
        match = _HER_PICK.match(reply.strip())
        if not match or _AMBIGUOUS.search(reply[match.start('choice'):]) or reply.count('选') > 1:
            return ''
        words = match['choice'].rstrip('呢啊呀吧啦哦嘛了~～ ')
        for side, name, image in zip(self.labels, self.names, self.images):
            if words in (side, side + '那张', side + '这张', side + '的'):
                return name
            if re.fullmatch(rf'(?:{side}的?)?(?:那|这)?(?:张|只|艘|辆|座|把|朵|盏)?{_ARTICLE}'
                            rf'(?:{name}|{image})(?:的)?(?:那张|这张)?(?:海报)?', words):
                return name
        return ''


def described(text):
    pair = _PAIR.fullmatch(text)
    if not pair or pair['a'] == pair['b']:
        return None
    labels = (pair['a_where'][:2], pair['b_where'][:2])
    if labels == ('右边', '左边'):
        order = ('b', 'a')
    elif labels in (('左边', '右边'), ('一张', '一张'), ('一张', '另一'), ('第一', '第二')):
        order = ('a', 'b')
    else:
        return None
    return Posters(tuple(pair[k] for k in order), tuple(pair[k+'_image'] for k in order),
                   ('左边', '右边') if '左边' in labels else ('第一张', '第二张'))


def _listener_choice(posters, statement):
    """One choice and one like may coexist. Reject an incomplete second clause."""
    changes = {}
    for part in _CONTRAST.split(statement, maxsplit=1):
        claim = _CHOICE.fullmatch(part)
        if not claim or not (changes or claim['who']):
            return None
        what = claim['what']
        name = posters.other(posters.mine) if what == '另一张' else posters.name_at(what)
        field = 'liked' if claim['verb'] == '喜欢' else 'chosen'
        if not name or field in changes:
            return None
        changes[field] = name
    now = replace(posters, **changes)
    if now.chosen and now.liked and now.chosen != now.liked:
        cue = (f'他喜欢{now.liked}，这次选的是{now.chosen}。你有点意外。'
               f'只说没想到他会选{now.chosen}，别替他猜原因。')
    elif not now.mine:
        cue = f'他中意{name}那张海报。只说“原来是{name}那张呀”。'
    elif now.mine == name:
        cue = '你们中意同一张海报。用“嘿”起头，只感叹咱俩眼光还挺像。'
    else:
        cue = '他中意另一张海报。只说“这下正好，一人一张”。'
    return now, cue, 'share'


def poster_update(posters, statement, question):
    if not posters:
        return None
    if match := _SIDE.fullmatch(question):
        side = match['side']
        if name := posters.name_at(side):
            return posters, f'只回答他问的那一边。只说“{side}是{name}”。', ''
    if match := _FLIP.fullmatch(statement):
        side, name = match['side'], match['name']
        if name in posters.names and posters.name_at(side) == posters.other(name):
            now = replace(posters, names=posters.names[::-1], images=posters.images[::-1])
            return now, f'他刚把左右说正了。只说“哦，{side}是{name}”。', ''
    return _listener_choice(posters, statement)
