"""Separate hearing about someone from knowing them or seeing them in person."""
from dataclasses import dataclass
import re

from app.ai_appearance import COLOUR, GARMENT
from app.ai_handoffs import in_script
from app.ai_sharing import refers_to_contact, short_statement


CONTACT = r'(?:我的?)?(?:姐姐?|哥哥?|妹妹?|弟弟?|妈妈?|爸爸?|母亲|父亲|奶奶|爷爷|外公|外婆|姥姥|姥爷|朋友|同学|同桌|室友|同事|老师)'
_WHO = rf'(?P<who>{CONTACT}|[他她])'
_WEAR = r'(?:穿|戴)(?:了|着|上了?)?(?:一?[件条顶])?'
_SHADE = rf'(?P<shade>{COLOUR})'
_ITEM = rf'(?P<item>{GARMENT})'
_OUTFIT = _SHADE + '的?' + _ITEM
_DESCRIPTION = re.compile(
    r'(?:今天|刚才)?' + _WHO + r'(?:今天|刚才|现在)?' + _WEAR + '(?:的是)?' +
    rf'(?P<outfit>{_OUTFIT})了?')
_REPAIR = re.compile(
    r'(?:(?:我?刚才|我)?说错了|不对|我说的)[，, 。]*(?:' + _WHO + _WEAR + r'的)?是' +
    rf'(?P<outfit>{_OUTFIT})')
_PREFIX = r'(?:那|所以|刚才|可是|但是|小八|[，, ]){0,4}'
_YOU = r'你(?:之前|以前|刚才|刚刚|是|也|真的|亲眼|是不是|有没有|有|到底){0,4}'
_SAW = r'(?:见过|看见过?|看过|看到过?)'
_LOOK = r'(?:长什么样子?|长啥样|是什么样子)'
_TOLD = r'(?:你记得|你还记得|还记得|我(?:刚才|刚刚)?说过?)?'
_GUESS = re.compile(
    r'^(?:我猜|我想|大概|我觉得|是不是|会不会|可能|是|[，, ]){0,4}(?:你的?)?' + _WHO +
    r'(?:今天|刚才|现在|是不是|会|可能|大概){0,3}' +
    _WEAR + r'(?:的|是不是|是|那|一|件|条|顶){0,6}' + _SHADE + rf'的?{_ITEM}?')
_DENIAL = re.compile(r'没说|没有说|不知道|没猜|不清楚|没提')
_CLAIM = re.compile(r'我(?:刚才|刚刚|以前|也|的确|真的|在校门口){0,3}(?:见过|看见|看到|认识)了?'
                    r'(?:你的?)?' + _WHO + '(?!们)')
_NEGATED = re.compile(r'不认识|没.{0,3}(?:见|看)|不可能|看不见')
_PATTERNS = (
    ('seen', _YOU + rf'(?:在(?:校门口|学校|机场|车站))?{_SAW}' + _WHO + r'(?:本人)?了?'),
    ('know', _YOU + '认识' + _WHO),
    ('know', r'你(?:和|跟)' + _WHO + '认识'),
    ('identity', r'(?:好吧[，, ]*那?)?(?:你知道)?(?=我)' + _WHO + '是谁'),
    ('suits', '(?:你觉得)?' + _WHO + _WEAR + _SHADE + rf'的?{_ITEM}?(?:好看|合适|漂亮)'),
    ('presence', _WHO + r'(?:看到|看见|见过)你了?'),
    ('look', r'(?:你(?:也|还)?知道)?' + _WHO + _LOOK),
    ('saw_clothes', _YOU + _SAW + _WHO + _WEAR + _OUTFIT + '了?的?'),
    ('doubt', r'你(?:又|根本|明明|都|也){0,3}没(?:有)?(?:亲眼)?(?:见过|看到|看见)' + _WHO + '(?:本人)?'),
    ('garment', _TOLD + _WHO + r'(?:今天|刚才|现在)?(?:穿|戴)(?:着|了|的|的是)?什么(?:衣服)?'),
    ('shade', _TOLD + _WHO + r'(?:今天|刚才|现在)?(?:穿|戴)(?:着|了|的|的是)?什么颜色的?'),
    ('source', r'你(?:是)?怎么知道(?:是|' + _WHO + _WEAR + ')' + _SHADE + rf'的?{_ITEM}?的?'),
    ('not_told', r'我还?没(?:有)?(?:跟你|告诉你|和你)?(?:说过?)?' + _WHO +
                 rf'(?:(?P<look>{_LOOK})|(?:穿|戴)(?:的?什么|{_OUTFIT}))'),
    ('withdraw', r'(?:我(?:刚才)?说错了[，,。 ]*)?' + _WHO + r'没' + _WEAR + _OUTFIT),
    ('only', r'我只说了?(?:去)?(?:接|等)' + _WHO),
    ('guess', r'(?:你(?:刚才|刚刚)?是?在?猜的?|是你猜的)'),
)
_QUERIES = tuple((kind, re.compile(_PREFIX + pattern + '吗?')) for kind, pattern in _PATTERNS)


def contact_name(text):
    name = re.sub('^我的?', '', text)
    return name * 2 if len(name) == 1 and name in '姐哥妹弟妈爸' else name


def person_answer(name):
    """A short kinship term identifies the person. It is not a cue to speak in their voice."""
    if len(name) == 2:
        return f'他正问自己刚提到的人。用两个字回答。只说“{name}”。'
    return f'只回答他刚刚提到的人。只说“{name}”。'


@dataclass(frozen=True)
class Contact:
    name: str
    outfit: str = ''
    colour: str = ''
    item: str = ''

    def matches(self, who):
        if not who:
            return True
        if self.name in ('他', '她', '一个人', '有人'):
            return who == self.name
        return refers_to_contact(contact_name(who), self.name)

    def described(self, fields):
        return (self.outfit and (not fields.get('item') or fields['item'] == self.item)
                and (not fields.get('shade') or fields['shade'].rstrip('色') + '色' == self.colour))


def _query(raw):
    if not raw or len(raw) > 72:
        return None
    plain = raw.strip().rstrip('？?！!。.呢呀啊嘛吧~～ ')
    for kind, pattern in _QUERIES:
        if match := pattern.fullmatch(plain):
            return kind, match.groupdict()
    return None


def _resolve(who, prior):
    if not who or (prior and prior.matches(who)):
        return prior
    if who not in ('他', '她'):
        return Contact(contact_name(who))
    return None


def _described(match, prior):
    if match.re is _REPAIR and not (prior and prior.outfit and prior.matches(match['who'])):
        return None
    person = _resolve(match['who'], prior)
    if not person:
        return None
    return Contact(person.name, match['outfit'], match['shade'].rstrip('色') + '色', match['item'])


def _description(line):
    text = short_statement(line)
    return _DESCRIPTION.fullmatch(text) or _REPAIR.fullmatch(text)


def contact_step(line, prior):
    """A different name switches subject. A pronoun alone can't establish one."""
    if match := _description(line):
        return _described(match, prior)
    if not (query := _query(line)):
        return None
    kind, fields = query
    person = _resolve(fields.get('who'), prior)
    if (person and kind in ('not_told', 'only', 'withdraw') and not fields.get('look')
            and person.described(fields)):
        return Contact(person.name)
    return person


def described_contact(previous):
    person = None
    for i, line in enumerate(previous):
        person = None if i and in_script(previous[i-1:i]) else contact_step(line, person)
    return person


def contact_followup(question):
    return bool(_query(question) or _description(question))


def _guessed(reply, person, fields):
    """An unrelated colour in a reply need not be a guess about this person."""
    if not reply or _DENIAL.search(reply) or _NEGATED.search(reply):
        return False
    match = _GUESS.search(reply)
    if not match or match['who'].startswith('我') or not person.matches(match['who']):
        return False
    return (not fields.get('shade') or fields['shade'].rstrip('色') == match['shade'].rstrip('色')) and (
        not fields.get('item') or fields['item'] == match['item'])


def contact_turn(question, prior, last_reply):
    """The assistant's last reply can need repair but cannot establish a fact."""
    if match := _description(question):
        if person := _described(match, prior):
            if match.re is _REPAIR:
                return f'他改了刚才的衣着。只说“哦，是{person.outfit}”。', {}
            return ('他在用文字跟你说对方穿的衣服。你只说对这个颜色的喜好，十几个字。',
                    {'他刚说的穿着': person.outfit})
        return '', {}
    if not (query := _query(question)):
        return '', {}
    kind, fields = query
    person = _resolve(fields.get('who'), prior)
    if not person:
        return '', {}
    if kind == 'identity':
        return '他在问现实里亲友的身份。只说“我还不知道名字”。', {}
    if kind == 'suits':
        return '你没见过本人。只说“我没见过，拿不准”。', {}
    if kind in ('seen', 'know', 'presence', 'look', 'doubt'):
        intro = '你没在场。没有亲身见过他提起的这个人。'
        if kind == 'know':
            return intro + '只说“我不认识”。', {}
        if kind == 'look':
            return intro + '只说“我不知道长什么样”。', {}
        if kind == 'presence':
            return intro + '你不知道对方有没有看到你的聊天窗口。只说“我不知道”。', {}
        if (kind == 'doubt' and (claim := _CLAIM.match(last_reply)) and person.matches(claim['who'])
                and not _NEGATED.search(last_reply)):
            return intro + '你刚才说得像亲眼看见了。只说“我说错了，我没见过”。', {}
        return intro + '只说“我没见过”。', {}
    if kind in ('garment', 'shade'):
        item = person.colour if kind == 'shade' else person.outfit
        if not item:
            return '他还没给你明确的穿着信息。只说“我还不知道”。', {}
        return f'他告诉过你亲友穿着{item}。只说“{item}”。', {}
    if kind == 'saw_clothes':
        if person.described(fields):
            return '你没亲眼见到。只说“我是听你说的”。', {}
        return '你没有在场。只说“我没看到”。', {}
    if kind == 'source' and person.outfit:
        if person.described(fields):
            return '他自己说过。直接答“是你刚才说的”。', {}
        return f'你只知道他亲口告诉你的衣着。只说“你说的是{person.outfit}”。', {}
    if kind == 'withdraw':
        return '他否定了这身穿着。只说“哦，我记错了”。', {}
    if kind in ('guess', 'source', 'only', 'not_told'):
        if not person.outfit and _guessed(last_reply, person, fields):
            return '你刚才自己猜了穿着。直接承认，答“是我猜的”。', {}
        if kind == 'source':
            return '你并不知道他提的颜色。只说“我不知道”。', {}
        if kind == 'only':
            return '他刚刚纠正了你听到的内容。只说“抱歉，我听岔了”。', {}
        if kind == 'not_told':
            return '刚才听到的不足以让你知道对方长什么样。只说“我还不知道”。', {}
    return '', {}
