"""A sound imitated in text, its source, and what it reminds the listener of."""
from dataclasses import dataclass
import re

from app.ai_sharing import refers_to_contact, short_statement
from app.ai_turn import QUOTED_SPEECH


_NOISE = r'(?:咔哒|咔嗒|咔嚓|咔咔|嗒嗒|哒哒|滴答|嘀嗒|滴嗒|滴滴|叮咚|叮铃|叮当|叮叮|咚咚|砰砰|沙沙|哗啦|吱呀|咕噜|噼啪|啪嗒|扑通|嗡嗡|呼呼)'
_IMITATE = re.compile(
    rf'(?:那|好|所以|[，, ]){{0,3}}我(?:给你|来|先|试着){{0,2}}(?:学|模仿)(?:一下|一遍|给你听|一学)?'
    rf'[，,：: ]*(?P<noise>{_NOISE}(?:[，,、。… ]*{_NOISE}){{0,4}})')
_GUESS = re.compile(
    r'(?:那|你|来|这次|[，, ]){0,4}猜(?:猜|一猜|一下)?(?:这|那)?(?:是)?(?:什么|啥)?(?:东西|声音|发出的|发出来的)?[呀啊呢吗吧看]*')
_MACHINE = r'(?:老?缝纫机|老?打字机|老?座钟|钟摆|闹钟|挂钟|门铃|琴键|键盘|机械键盘|相机|快门|风铃|自行车|水龙头|鼓|木鱼|雨滴|雨声|脚步声|敲门声|织布机|钢琴|手表|电话|秒针)'
_THING = re.compile(
    rf'(?:猜错了|不对|不是啦|其实|原来|[，, ]){{0,3}}(?:是|那是|就是)(?:一个|一台|一架)?'
    rf'(?P<thing>{_MACHINE})(?:的声音|发出的声音|声)?')
_PERSON = r'(?:外公|外婆|姥姥|姥爷|爷爷|奶奶|妈妈|爸爸|母亲|父亲|哥哥|弟弟|姐姐|妹妹|同桌|室友|朋友|老师)'
_ACTION = r'(?:踩|敲|用|弹|按|摇|打字|打|骑|拍照|缝衣服)'
_OPERATOR = re.compile(
    rf'(?:是|原来|其实|[，, ]){{0,3}}我(?:的)?(?P<person>{_PERSON})(?:刚才|那时候|当时|那会儿|还)?'
    rf'正?在(?P<action>{_ACTION})(?P<thing>{_MACHINE})?')
_BREAK = re.compile(
    r'(?:它|声音|录音|这段声音|这段录音|中间|后来|刚才|[，, ]){0,4}(?:忽然|突然|还|又)?(?:停|断|停顿|停下)了'
    r'(?P<span>(?:好?几|十几|[一二两三四五六七八九十]{1,3}|[1-9][0-9]?)秒钟?|一小?会儿?|一下)')
_WHY = re.compile(
    r'(?:那|所以|[，, ]){0,3}你(?:是)?(?:怎么|为什么|咋)(?:会|能)?知道(?:它|录音|声音)?'
    r'(?:中间|刚才|后来)?(?:停|断|停顿|停下)(?:了|过|下来的|下)?(?:的|呀|啊|呢)?')
_LENGTH = re.compile(r'(?:那|所以|中间|刚才|它|声音|我说|我刚才说|[，, ]){0,4}停(?:顿|下)?了(?:多久|几秒钟?|多长时间)(?:来着|呀|呢)?')
_SOURCE = re.compile(
    r'(?:你|那|所以|刚才|刚刚|[，, ]){0,4}听(?:到|见)?的(?:是)?(?:我发的|原来那段|那段|我的)?(?:录音|音频|声音)'
    r'[，, ]*还是我(?:刚才|刚刚|自己)?(?:学|模仿|描述|写|打出来)的(?:呀|啊|呢)?')
_WHO = re.compile(rf'(?:那|刚才|当时|所以|到底|[，, ]){{0,3}}(?:是)?谁在(?P<action>{_ACTION})'
                  rf'(?P<thing>{_MACHINE})?(?:呢|呀|来着)?')
_MISS = re.compile(
    rf'(?:其实|我|就|是|突然|有点|还|也|只是|真的|挺|很|[，, ]){{0,7}}(?:想|想念)(?P<who>他|她|我?{_PERSON})了')


def _text(raw):
    if len(raw) > 62 or '\n' in raw or QUOTED_SPEECH.search(raw):
        return ''
    return raw.strip().rstrip('。！!？?…~～ ')


def sound_followup(question):
    text = _text(question)
    return bool(text and any(p.fullmatch(text) for p in (
        _GUESS, _THING, _OPERATOR, _BREAK, _WHY, _LENGTH, _SOURCE, _WHO, _MISS)))


def sound_guess(question, neighbours):
    """An immediate invitation/reveal can have a general guessing cue already."""
    return bool(neighbours and (_GUESS.fullmatch(_text(question)) or _THING.fullmatch(short_statement(question)))
                and any(_IMITATE.fullmatch(short_statement(raw)) for raw in neighbours))


@dataclass
class _Imitation:
    noise: str
    thing: str = ''
    person: str = ''
    action: str = ''
    span: str = ''
    pause: str = ''

    def remember(self, raw):
        line = short_statement(raw)
        if answer := _THING.fullmatch(line):
            self.thing = answer['thing']
            self.person = self.action = self.span = self.pause = ''
            return True
        if actor := _OPERATOR.fullmatch(line):
            if self.thing and actor['thing'] and actor['thing'] != self.thing:
                return False
            self.thing = actor['thing'] or self.thing
            if not self.thing:
                return False
            self.person, self.action = actor['person'], actor['action']
            return True
        if pause := _BREAK.fullmatch(line):
            self.span = pause['span']
            self.pause = line
            return True
        q = _text(raw)
        return bool(_GUESS.fullmatch(q) or _WHY.fullmatch(q) or _LENGTH.fullmatch(q)
                    or _SOURCE.fullmatch(q) or _WHO.fullmatch(q))


def sound_turn(question, previous):
    line = short_statement(question)
    if _IMITATE.fullmatch(line):
        return '他正在用文字模仿声音。跟他一起学一遍，只重复他写的那几个拟声词。', {}
    if not sound_followup(question):
        return '', {}
    story = None
    for raw in previous:
        if first := _IMITATE.fullmatch(short_statement(raw)):
            story = _Imitation(first['noise'])
        elif story and not story.remember(raw):
            story = None
    if not story:
        return '', {}
    text = _text(question)
    if _GUESS.fullmatch(text) and not story.thing:
        return '看他写的拟声词，想一件会这样响的东西。用“我猜”开头，几个字。', {'他学的声音': story.noise}
    if _THING.fullmatch(line):
        return '他说了谜底。用“原来是”开头，只重复那个物件的名字。', {'他学的声音': story.noise}
    if _OPERATOR.fullmatch(line) and story.remember(line):
        item = '' if story.action in ('拍照', '打字', '缝衣服') else story.thing
        cue = f'他{story.person}在{story.action}{item}。用“原来”起头，说你刚明白是谁。'
        return cue, {'发出声音的是': story.thing}
    if _BREAK.fullmatch(line):
        return '他在给你讲那段录音。中间停了一下，你也轻声应一下。只用一个语气词。', {}
    if _SOURCE.fullmatch(text):
        return '你跟他打字。用“是你学的”起头。只答是哪一个。', {}
    if story.span and _WHY.fullmatch(text):
        return '只说他说过。用“你刚才”起头，重复他刚提到的那件事。说完就停。', {'他刚才说': story.pause}
    if _LENGTH.fullmatch(text):
        if story.span:
            return '他刚才讲过。只说停了多长时间，用“停了”开头。', {'停了多久': story.span}
        return '他还没讲停了多久。只说不知道。', {}
    if story.person:
        if (who := _WHO.fullmatch(text)) and who['thing'] in (None, story.thing) and who['action'] == story.action:
            return f'他问当时是谁。用“你”起头，只说他{story.person}的称呼，不带动作。', {'当时的人': '你' + story.person}
        if (miss := _MISS.fullmatch(line)) and refers_to_contact(miss['who'], story.person):
            return f'他想{story.person}了。用“我陪你”起头，陪他安静地想一会儿。', {}
    return '', {}
