"""A pair in a described photo. Keep the two owners and a simile distinct."""
from dataclasses import dataclass, field
import re

from app.ai_naming import PHOTO_TITLE
from app.ai_perception import VISUAL_SOURCE
from app.ai_sharing import short_statement
from app.ai_turn import QUOTED_SPEECH


_NOUN = {
    '把': '雨伞|伞|椅子|吉他|扇子',
    '只': '猫|小猫|狗|小狗|杯子|玩偶|玩具熊|兔子|手套|气球|风筝',
    '个': '杯子|玩偶|书包|抱枕|气球|风筝|水杯',
    '辆': '自行车|单车|车',
    '顶': '帽子',
    '双': '鞋|鞋子',
}
_UNITS = ''.join(_NOUN)
_THINGS = '|'.join(_NOUN.values())
_PHOTO = re.compile(
    rf'(?:这张|我的|我拍的|我拍的这张)?(?:照片|相片)(?:里|上|里面)(?:是|有|拍的是|只有|放着|摆着|停着)?'
    rf'两(?P<unit>[{_UNITS}])(?:(?:并排|一起)?(?:靠在一起|在一起|挨在一起|挨着|坐着|放着|摆着|停着|靠着|'
    rf'靠在墙角|并排|放在一起|一模一样|排在一起)的)?(?P<item>{_THINGS})')
_SHADE = r'(?:透明|半透明|天蓝|粉红|橘黄|橙|银|金|米白|[红黄绿白黑蓝灰粉紫棕青])色?'
_DUO = re.compile(
    rf'一(?P<unit>[{_UNITS}])(?:是)?(?P<a>{_SHADE})的?[，,、 ]*'
    rf'(?:另)?一(?P=unit)(?:是)?(?P<b>{_SHADE})的?')
_WHICH = (
    rf'(?:(?:(?P<shade>{_SHADE})的?(?:这|那)一?|(?P<other>另一)|(?P<side>第一|第二))(?P<unit>[{_UNITS}])'
    rf'|(?:那|这)一?(?P<measure>[{_UNITS}])(?P<after>{_SHADE})的?)(?P<noun>{_THINGS})?')
_OWNER = re.compile(
    rf'(?:其实|刚才|原来|后来才知道|[，, ]){{0,2}}{_WHICH}(?:其实|才|原来)?是'
    r'(?P<name>我|(?:我的?)?(?:妹妹|姐姐|弟弟|哥哥|室友|同桌|朋友|同学|同事|妈妈|爸爸|邻居))的')
_WHO = re.compile(rf'(?:那|所以|你知道|[，, ]){{0,3}}{_WHICH}(?:到底)?是谁的(?:呢|呀|啊|吗|来着)?')
_MINE = re.compile(rf'(?:哪一?(?P<unit>[{_UNITS}])(?P<noun>{_THINGS})?是我的|我的是哪一?(?P<which>[{_UNITS}]))(?:呢|来着|呀)?')
_UNKNOWN = re.compile(
    rf'(?:其实|我|也|还|都|[，, ]){{0,4}}(?:不知道|不清楚|没问到)(?:是谁的)?'
    rf'(?:[，, ]*(?:我)?(?:没等到|没见到|没碰到|没找到)(?:(?P<noun>{_THINGS})的?)?主人)?')
_SIMILE = re.compile(
    r'(?:我|只是|就|是|突然|刚才|觉得|感觉|[，, ]){0,6}它们(?:俩|两个)?(?:好像|像是|像|仿佛)'
    r'(?P<action>(?:一起|在|正在|偷偷|互相|悄悄){0,3}(?:等雨停|等人|等车|晒太阳|躲雨|等日出|等日落|'
    r'聊天|说话|说悄悄话|发呆|打瞌睡|等我|等主人|睡觉|看风景|看夕阳|吵架|闹别扭))')


def _text(raw):
    if len(raw) > 72 or '\n' in raw or QUOTED_SPEECH.search(raw):
        return ''
    return raw.strip().rstrip('。？?!！…~～ ')


def _shade(name):
    return name.rstrip('色')


@dataclass
class _Pair:
    photo: str
    unit: str
    item: str
    shades: tuple = ()
    owners: dict = field(default_factory=dict)
    focus: str = ''
    simile: str = ''
    asking: bool = False

    def identify(self, match):
        if (self.unit != (match['unit'] or match['measure']) or not self.shades
                or match['noun'] not in (None, self.item)):
            return ''
        if match['other'] and self.focus:
            return self.shades[1 - self.shades.index(self.focus)]
        if match['side']:
            return self.shades[1 if match['side'] == '第二' else 0]
        color = _shade(match['shade'] or match['after'] or '')
        if color in self.shades:
            return color
        return ''

    def mine(self, ask):
        return (ask['unit'] or ask['which']) == self.unit and ask['noun'] in (None, self.item)

    def unanswered(self, match):
        return self.asking and self.focus and match['noun'] in (None, self.item)

    def colors(self, duo):
        pair = _shade(duo['a']), _shade(duo['b'])
        if self.unit != duo['unit'] or pair[0] == pair[1]:
            return False
        if pair != self.shades:
            self.owners.clear()
            self.focus = ''
        self.shades = pair
        return True

    def remember(self, raw):
        line = short_statement(raw)
        if unknown := _UNKNOWN.fullmatch(line):
            if not self.unanswered(unknown):
                return False
            self.asking = False
            self.owners.pop(self.focus, None)
            return True
        self.asking = False
        if duo := _DUO.fullmatch(line):
            return self.colors(duo)
        if owner := _OWNER.fullmatch(line):
            if not (color := self.identify(owner)):
                return False
            self.focus = color
            self.owners[color] = owner['name']
            return True
        if comparison := _SIMILE.fullmatch(line):
            self.simile = comparison['action']
            return True
        q = _text(raw)
        if ask := _WHO.fullmatch(q):
            self.focus = self.identify(ask)
            self.asking = True
            return bool(self.focus)
        return bool(VISUAL_SOURCE.fullmatch(q) or ((mine := _MINE.fullmatch(q)) and self.mine(mine)))


def _open(line):
    scene, _, extra = line.partition('，')
    found = _PHOTO.fullmatch(scene)
    if not found or found['item'] not in _NOUN[found['unit']].split('|'):
        return None
    pair = _Pair(scene, found['unit'], found['item'])
    if not extra or ((duo := _DUO.fullmatch(extra)) and pair.colors(duo)):
        return pair


def photo_followup(question):
    q = _text(question)
    return bool(q and any(regex.fullmatch(q) for regex in (
        _DUO, _WHO, _MINE, _OWNER, _UNKNOWN, _SIMILE, VISUAL_SOURCE, PHOTO_TITLE)))


def photo_turn(question, previous):
    line = short_statement(question)
    if _open(line):
        return '他说这两个小家伙凑在一起。你觉得好可爱。一句感叹就够了。', {}
    if not photo_followup(question):
        return '', {}
    pair = None
    for raw in previous:
        if opened := _open(short_statement(raw)):
            pair = opened
        elif pair and not pair.remember(raw):
            pair = None
    if not pair:
        return '', {}
    text = _text(question)
    if VISUAL_SOURCE.fullmatch(text):
        return '照片里的事是听他描述才知道的。只说听他讲的，几个字。', {}
    if (duo := _DUO.fullmatch(line)) and pair.colors(duo):
        return '他说了两样东西的颜色。你喜欢其中一个，挑一个说说，十来个字。', {'他描述的照片': pair.photo}
    if (owner := _OWNER.fullmatch(line)) and pair.identify(owner):
        if owner['name'] == '我':
            return '他说这是他的。用“原来”开头，十个字之内说你明白了。', {'照片里有': pair.item}
        return '他补充了其中一件是谁的。顺着这点发现应一声就好。', {'照片里有': pair.item}
    if (ask := _WHO.fullmatch(text)) and (color := pair.identify(ask)):
        if name := pair.owners.get(color):
            if name == '我':
                return '他其实说过这是他的。只说是他的，称呼他为“你”。', {}
            relation = name.lstrip('我的')
            return f'他问这东西是谁的。是他{relation}的。只说是谁，用“是你”起头。', {'主人': '你的' + relation}
        return '他没说这件东西是谁的。你也不知道。只答不知道，别猜。', {}
    if (ask := _MINE.fullmatch(text)) and pair.mine(ask):
        colors = [color for color in pair.shades if pair.owners.get(color) == '我']
        if len(colors) == 1:
            return '他刚才说过颜色。用“你的是”开头，末尾报颜色。', {'听众自己的': colors[0] + '的那' + pair.unit}
    if (unknown := _UNKNOWN.fullmatch(line)) and pair.unanswered(unknown):
        return '他也不知道。轻轻应一声你明白啦，不猜主人。', {}
    if _SIMILE.fullmatch(line):
        return '你也喜欢这个比喻。想象它们的心情，轻轻说一句。', {'他描述的照片': pair.photo}
    if PHOTO_TITLE.fullmatch(text):
        facts = {'他描述的照片': pair.photo}
        if pair.shades:
            facts['他说的两种颜色'] = list(pair.shades)
        if pair.simile:
            facts['他想象它们'] = pair.simile
            return '用他刚才想象的事给照片取个短标题。只说一个名字，带书名号。', facts
        return '给他的照片取个短标题。借他描述里的趣味。只说一个名字，用书名号括起来。', facts
    return '', {}
