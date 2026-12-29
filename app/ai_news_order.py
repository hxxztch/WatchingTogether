"""Who heard the good news, and what the speaker actually said about the order."""
from dataclasses import dataclass
import re

from app.ai_sharing import short_statement


_WISH = re.compile(r'(?:我本来想先告诉你的?|我?(?:一|刚)写完我?就想告诉你|我(?:只是|就是|就)?想(?:第一个|先)告诉你)')
_FIRST = re.compile(r'(?:嗯|对[啊呀]?|没错)?[，, ]*(?:你是第一个(?:知道|听说|听到)?(?:的(?:人)?)?|'
                    r'我第一个告诉的?(?:就是|是|了)?你|(?:这事)?我(?:最先|先)告诉了你|我是先[跟和]你说的)')
_ONLY = re.compile(r'(?:这件事|这事)?我只(?:告诉(?:过|了)你|跟你说过|跟你说了)')
_NO = re.compile(r'(?:(?:不是|那)[，, ]*)?你不是第一个(?:知道的)?了?')
_PERSON = r'(?:朋友|同学|室友|姐姐|哥哥|妹妹|弟弟|妈妈?|爸爸?)'
_OTHER = re.compile(rf'(?:其实|不是)?[，, ]*我(?:最)?先(?:(?P<told>告诉了?)|[跟和])我?'
                    rf'(?P<who>{_PERSON})(?(told)了?|说了)')
_EARLIEST = re.compile(rf'(?:其实)?(?:最先我告诉的是|第一个知道的是|我第一个告诉的是)我?(?P<who>{_PERSON})')
_AHEAD = re.compile(rf'(?:不是[，, ]*我已经[和跟]我?{_PERSON}说过了|'
                    rf'在你之前[，, ]*我[和跟]我?{_PERSON}说过了|我?{_PERSON}比你先知道的?)')
_CHECK = re.compile(r'(?:[哇哎诶啊咦欸][，,！! ]*)?我(?:真|真的)?是第一个(?:知道|听到|听说)?的?吗')
_YES = re.compile(r'嗯嗯?|对|是的?|没错')
_WHICH = re.compile(r'(?:那|所以|你知道|你记得|你还记得)?我(?:最先|先|第一个)告诉(?:了|的(?:是)?)?谁(?:了|吗|来着)?')
_FIRST_WHO = re.compile(r'(?:那)?(?:第一个(?:知道|听到)的(?:人)?是谁|谁先知道的?)')
_WHERE = r'(?:(?:听到|听说)(?:这个消息)?|知道)?(?:的人?)?'
_NUMBERED = re.compile(rf'你是(?P<position>第[二三四五六七八九十]个){_WHERE}')
_RANK = re.compile(rf'(?:那)?你(?:是|是不是)第[几一二三四五六七八九十]个{_WHERE}吗?')
_ELSE = re.compile(r'(?:那)?(?:还有谁(?:知道|听过)(?:了)?|(?:还有)?别人(?:也)?知道了?吗|你是唯一知道的人吗|'
                   r'我只告诉过你吗|我告诉别人了吗)')
_PROUD = re.compile(r'你(?:还|有点|是不是)?(?:挺|很|有点)?得意的?吗?')
_MIND = re.compile(r'(?:那)?你(?:会不会|会|还会)(?:介意|失望|不高兴|不开心|生气)吗?|别不开心')
_JUST_WISHED = re.compile(r'我(?:是说|说的是)想|只是想[，, ]*没说已经告诉你了')
_DISPUTED = re.compile(r'我可?没说你是第一个(?:知道的)?')
_KIN = {'妈': '妈妈', '爸': '爸爸'}
_QUESTIONS = (
    (_MIND, 'mind'), (_PROUD, 'proud'), (_FIRST_WHO, 'who'), (_WHICH, 'who'),
    (_RANK, 'rank'), (_ELSE, 'else'),
)
_STATEMENTS = (
    (_JUST_WISHED, 'wish_only'), (_DISPUTED, 'disputed'), (_WISH, 'wish'), (_FIRST, 'first'),
    (_NUMBERED, 'numbered'), (_ONLY, 'only'), (_NO, 'no'), (_OTHER, 'other'), (_EARLIEST, 'other'),
    (_AHEAD, 'earlier'), (_YES, 'yes'),
)


def order_turn(question, statement):
    """Keep question marks significant for '你是第一个' versus '你是第一个？'."""
    if statement:
        for pattern, name in _STATEMENTS:
            if pattern.fullmatch(statement):
                return name
    for pattern, name in _QUESTIONS:
        if pattern.fullmatch(question):
            return name
    return ''


@dataclass
class NewsOrder:
    """For one adjacent exchange only. A wish gives no evidence of rank."""

    thought: bool = False
    first: str = ''
    earlier: str = ''
    position: str = ''
    only_told: bool = False

    @property
    def mentioned(self):
        return bool(self.first or self.earlier or self.thought)

    def update(self, kind, raw, before):
        if (kind == 'yes' and self.thought and not (self.first or self.earlier)
                and _CHECK.fullmatch(before)):
            kind = 'first'
        if kind == 'first':
            self.first, self.earlier, self.position = '小八', '', ''
        elif kind == 'only':
            self.only_told = True
            if self.first and self.first != '小八':
                self.first = self.earlier = ''
        elif kind == 'numbered':
            self.position = _NUMBERED.fullmatch(short_statement(raw))['position']
            if self.first == '小八':
                self.first = ''
            self.earlier = self.earlier or '别人'
        elif kind in ('no', 'earlier'):
            contact = re.search(_PERSON, raw)
            if contact:
                self.earlier = _KIN.get(contact.group(), contact.group())
            elif not self.earlier:
                self.earlier = '别人'
            if self.first == '小八':
                self.first = ''
        elif kind == 'other':
            self.only_told = False
            text = short_statement(raw)
            who = (_OTHER.fullmatch(text) or _EARLIEST.fullmatch(text))['who']
            self.first = self.earlier = _KIN.get(who, who)
        elif kind == 'wish':
            self.thought = True
            if self.first == '小八' and ('只是想' in raw or '本来想' in raw):
                self.first = ''
        elif kind in ('wish_only', 'disputed'):
            if not (self.first == '小八' or self.thought):
                return ''
            if self.first == '小八':
                self.first = ''
            if kind == 'wish_only':
                self.thought = True
        return kind

    def reaction(self, kind):
        if self.first == '小八':
            if kind == 'first':
                return '他还没告诉其他人就先告诉了你。你很得意。直接感叹我是第一个，几个字。'
            return '刚听说自己是第一个，你有点得意。用“我可是”开头，只说自己是第一个听到的人。'
        if self.thought:
            return '他有开心事就想到你，你特别高兴。只说你很喜欢被想起的感觉，十几个字。'
        return ''

    def _order(self, kind, raw):
        if kind == 'who' and self.only_told and _WHICH.fullmatch(raw):
            return '他只跟你说过。只答“是我呀”。'
        if self.first == '小八':
            return '他第一个就告诉了你。只说“是我呀”。' if kind == 'who' else '只说“我是第一个呀”。'
        if kind == 'who' and self.first:
            return f'只说“你先告诉了{self.first}”。'
        if self.earlier and kind == 'rank' and '第一' in raw:
            return '你不是第一个听到的。只说“我不是第一个呀”。'
        if kind == 'rank' and self.position:
            return f'只说“我是{self.position}呀”。'
        return '你还不知道先后顺序。只说“这个我还不知道呢”。'

    def answer(self, kind, raw):
        if kind == 'wish_only':
            return '他是在说心愿。只说“嗯，是想先告诉我”。'
        if kind == 'disputed':
            return '他没说你是第一个。只说“嗯，你没说”。'
        if kind == 'numbered':
            return f'刚听他说你是{self.position}听到的人。只说“原来我是{self.position}呀”。'
        if kind in ('who', 'rank'):
            return self._order(kind, raw)
        if kind == 'proud' and self.first == '小八':
            return '他听出了你有点得意。你大方承认，轻快地说“嘿，有那么一点点”。'
        if kind == 'mind' and self.earlier:
            return '你不介意别人先听到。用“不介意”开头，说到“我也听到啦”就停。'
        if kind == 'only':
            return '他刚才说只跟你说过这件事。轻声谢谢他愿意告诉你，几个字。'
        if kind == 'else' and self.only_told:
            return '他只告诉了你。只说“你说你只告诉了我呀”。'
        if kind == 'else' and self.earlier:
            if self.earlier == '别人':
                return '有人比你先听说，名字还不知道。只说“还有谁我就不知道啦”。'
            return f'只说“你{self.earlier}也知道呀”。'
        if kind == 'else' and self.first == '小八':
            return '其他人有没有听说过，你还不清楚。只说“其他人我就不知道啦”。'
        if kind == 'other':
            return f'听到消息的是他{self.first}。用“原来你先告诉了”开头，说到“{self.first}”就停。'
        if kind in ('no', 'earlier'):
            return '别人比你先听到了。你不介意。只答“嗯，我也听到啦”。'
        return ''
