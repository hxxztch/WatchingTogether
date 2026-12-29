"""Two described posters. Only the speaker's own choice can be attributed to them."""
from dataclasses import dataclass, replace
import re
from typing import Tuple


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
_CHOICE = re.compile(r'(?:其实|这回|那)?我(?:还是|更|偏偏|也|就)?(?P<verb>选|喜欢|想看)(?:的是|了)?'
                     rf'(?P<what>另一张|左边|右边|第一张|第二张|{_NOUN})(?:的?那张|的?这张)?(?:海报)?')
_HER_PICK = re.compile(r'^(?:嗯|那|我嘛|[，, ]){0,3}我(?:会|想|就|更|要|还是)?(?:先看|选|喜欢|偏心|挑|想看)'
                       r'(?:的是|的是那张|了)?(?P<choice>[^，,。！!、\n]{1,24})')
_AMBIGUOUS = re.compile(r'不选|都|再选|改选|反悔|选错|[?？]|还是|或者|另外|另一张|、|和|也选|两张|'
                        r'不对|算了|改主意|想改|说反|说错|[，,。 ]不[，,。 ]')
_WHY = re.compile(
    r'(?:那|你|是|到底|选它|[，, ]){0,3}(?:为什么|为啥|怎么会|怎么就|理由)'
    r'(?:(?:偏偏|会|就)?(?:选|挑|喜欢|看上)(?:了|中)?'
    rf'(?P<target>它|这张|那张|左边|右边|第一张|第二张|{_QUALIFIER}(?:{_NOUN}))(?:的?那张)?)?')
_IMPRESSION = re.compile(r'(?:那)?你(?:是|最|更)?喜欢(?:它|那张|这张)(?:的)?哪(?:里|儿|一点)|(?:想听听|说说)你的理由'
                         r'|(?:我|可我)?(?:还)?(?:想听听|好奇)你(?:是)?怎么想的')


@dataclass(frozen=True)
class Posters:
    names: Tuple[str, str]
    images: Tuple[str, str]
    labels: Tuple[str, str]
    mine: str = ''
    theirs: str = ''
    liked: bool = False

    @property
    def data(self):
        return {side + '的海报': picture for side, picture in zip(self.labels, self.images)}

    def name_at(self, description):
        if description in self.names:
            return description
        if description in self.images:
            return self.names[self.images.index(description)]
        if description in self.labels:
            return self.names[self.labels.index(description)]
        return ''

    def other(self, name):
        return self.names[1 - self.names.index(name)] if name in self.names else ''

    def impression(self):
        image = self.images[self.names.index(self.mine)]
        return (f'你选的是{image}那张。说说{self.mine}让你有什么感觉。你还没看到海报。'
                f'用“我想看看”说你对画里的{self.mine}最好奇的一点，答案还不知道。')

    def reason(self, question, *, about_choice):
        if not self.mine:
            return ''
        if match := _WHY.fullmatch(question):
            target = match['target']
            if target and target not in ('它', '这张', '那张'):
                name = self.name_at(target)
                if not name:
                    return ''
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
    if match := _CHOICE.fullmatch(statement):
        what = match['what']
        name = posters.other(posters.mine) if what == '另一张' else posters.name_at(what)
        if name:
            liked = match['verb'] == '喜欢'
            now = replace(posters, theirs=name, liked=liked)
            if posters.mine and posters.mine != name:
                return now, '他选了另一张海报。只说“这下正好，一人一张”。', 'share'
            if posters.mine:
                return now, '他和你挑了同一张海报。用“嘿”起头，只感叹咱俩眼光还挺像。', 'share'
            return now, f'他中意{name}那张海报。只说“原来是{name}那张呀”。', 'share'
    return None
