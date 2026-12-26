"""Follow two people exchanging short notes, without joining the exchange."""
from dataclasses import dataclass
import re

from app.ai_sharing import refers_to_contact
from app.ai_turn import QUOTED_SPEECH


_PEER = r'(?:同桌|同学|室友|朋友|姐姐|哥哥|妹妹|弟弟|同事|搭档|队友|老师)'
_NOTE = r'(?:小?纸条|便利贴|便签|小?卡片|留言条)'
_TIME = r'(?:(?:今天|刚才|昨天|上课时|下课后?|放学后?|后来|然后|刚刚)[，, ]*)?'
_OPEN = re.compile(
    rf'{_TIME}(?:我(?:刚刚?|今天|昨天|先)?给(?:我的?|那位)?(?P<to>{_PEER})|'
    rf'(?:我的?)?(?P<by>{_PEER})(?:先|刚才|今天|昨天)?给我)'
    rf'(?:写|递|留|塞|传)了(?:一?张)?{_NOTE}')
_BACK = re.compile(
    rf'{_TIME}(?P<who>我|他|她|{_PEER})(?:也|就|又|后来|再){{0,2}}'
    rf'(?:给(?P<to>我|他|她|{_PEER}))?(?:回|写|递|留|传)了一?张(?:{_NOTE})?')
_WORDS = re.compile(
    rf'(?P<who>我|她|他|{_PEER})(?:在(?:上面|{_NOTE}上))?(?:写|回)(?:的是|的|了|着|道|的是这句)?'
    r'[：:,， ]*(?P<quote>.+)')
# A narrow set of ordinary notes. Reject additional sentences, nested
# quotations and anything outside this vocabulary, even as attributed data.
_WHEN = r'(?:明天|今天|明早|明晚|下次|下课后?|放学后?|中午|晚上|下午|早上)?'
_ACT = r'(?:等|接|来找|去找|陪|来接|去接)'
_WAIT = re.compile(
    rf'(?P<when>{_WHEN})(?:(?:我|你)先到[，, ]*)?(?:换|这次|这回|轮到|就|让){{0,2}}'
    rf'(?P<agent>我|你)(?:在(?:门口|校门口|楼下|车站|这里|老地方|教室|图书馆))?'
    rf'(?P<act>{_ACT})(?P<target>我|你)(?:一下|吧|呀|啊)?')
_FAVOR = re.compile(
    rf'{_WHEN}(?:我(?:先|已经|会)?(?:替|帮|给)你(?:带|留|拿|买|占|准备)(?:好|了|好了)?'
    r'(?:一[个杯份把张]|靠窗的|最后的|前排的|旁边的|最好的|你喜欢的){0,2}'
    r'(?:座位|位子|位置|伞|车票|票|早饭|早餐|面包|牛奶|蛋糕|糖|书|热茶|笔)|'
    r'谢谢你|等你回来|路上小心|回家小心|祝你好运|你也加油|加油|我也想你|我也会去|明天见|一起走)(?:哦|啦|啊|吧|呀)?')
_SLOT = r'(?:第[一二]张|前一张|后一张|这张|那张|这回|这次|刚才)'
_PRONOUN = re.compile(
    rf'那?(?P<which>{_SLOT})?(?:{_NOTE})?(?:上面?|里|里面|这句话里|这句里)?(?:的)?[，, ]*'
    r'(?P<pronoun>我|你|“[我你]”|「[我你]」|『[我你]』|"[我你]"|‘[我你]’)'
    r'(?:指的?是?谁|说的是谁|是谁|呢)(?:来着|呢|呀|啊)?')
_AUTHOR = re.compile(
    rf'那?(?P<which>{_SLOT})(?:{_NOTE})?(?:是)?谁(?:给谁)?写的(?:来着|啊|呢|呀)?')
_RECALL = re.compile(
    rf'那?(?P<who>我|她|他|{_PEER})(?:当时|刚才)?(?P<verb>收到|写|回)'
    rf'(?:的(?:那张)?(?:{_NOTE})?(?:上)?(?:写的)?(?:是)?哪一?句|了什么|的是什么|了哪一句)(?:来着|呀|呢)?')
_WAITING = re.compile(rf'(?P<when>{_WHEN})(?:到底|是|所以|[，, ]){{0,3}}谁(?P<act>{_ACT})谁(?:来着|呀|呢|啊)?')
_IF = re.compile(rf'(?:要是|如果|那|换成|假如|[，, ]){{0,3}}你(?:也)?(?:收到|拿到)(?:这样|这种|这张|这句话|这么一张)(?:的?{_NOTE})?'
                 r'(?:你会(?:怎么样|怎么做|怎么想|怎样)|呢|呀|啊)?')
_KEPT = re.compile(rf'我(?:已经|还|就)?把(?:这|那)?两张(?:{_NOTE})?都?(?:夹|放|收|藏)(?:在|进)(?:了)?'
                   r'(?P<place>书|日记本|笔记本|抽屉|盒子|书包|相册)(?:里|里头|中间)了?')


def _text(line):
    if len(line) > 75 or '\n' in line:
        return ''
    return line.strip().rstrip('。！？!?…~～ ')


def _statement(line):
    return '' if '?' in line or '？' in line else _text(line)


def _wait(phrase):
    match = _WAIT.fullmatch(phrase)
    if match and match['agent'] != match['target']:
        return match


def _words(text):
    match = _WORDS.fullmatch(text)
    if match and QUOTED_SPEECH.fullmatch(match['quote']):
        phrase = match['quote'][1:-1].strip()
        content = phrase.rstrip('。!！')
        if _wait(content) or _FAVOR.fullmatch(content):
            return match['who'], phrase
    return '', ''


@dataclass
class _Note:
    mine: bool
    phrase: str = ''


def _matches(who, mine, peer):
    return who == '我' if mine else refers_to_contact(who, peer)


def _index(which):
    if which in ('第一张', '前一张'):
        return 0
    if which in ('第二张', '后一张'):
        return 1
    return -1


def _ask(text):
    choice = _PRONOUN.fullmatch(text)
    if choice and choice['pronoun'] in ('我', '你') and not choice['which'] and '里' not in text:
        choice = None
    return choice or _AUTHOR.fullmatch(text) or _RECALL.fullmatch(text) or _WAITING.fullmatch(text)


def note_followup(raw):
    text = _text(raw)
    return bool(_ask(text) or _IF.fullmatch(text) or _BACK.fullmatch(text) or _KEPT.fullmatch(text)
                or _words(text)[0])


def _exchange(previous):
    notes, peer = [], ''
    for raw in previous:
        text = _statement(raw)
        if first := _OPEN.fullmatch(text):
            peer = first['to'] or first['by']
            notes = [_Note(bool(first['to']))]
        elif not notes:
            continue
        elif (back := _BACK.fullmatch(text)) and len(notes) == 1 and _reply(back, notes[0], peer):
            notes.append(_Note(not notes[0].mine))
        elif (words := _words(text))[0] and not notes[-1].phrase and _matches(words[0], notes[-1].mine, peer):
            notes[-1].phrase = words[1]
        elif not (_ask(_text(raw)) or _IF.fullmatch(_text(raw))):
            notes, peer = [], ''
    return notes, peer


def _reply(back, first, peer):
    return (_matches(back['who'], not first.mine, peer)
            and (not back['to'] or _matches(back['to'], first.mine, peer)))


def _role(mine, peer):
    return '你' if mine else '你的' + peer


def _read(phrase):
    # The time is a fixed marker from _WHEN. Never put free prose in a cue.
    when = re.match(_WHEN, phrase)[0]
    cue = ('他想再听一遍便签原话。只读便签上的话，第一句从“' + when + '”开始。' if when
           else '他问的是一张便签的原话。只念这句话，保留原来的人称。')
    return cue, {'便签原话': phrase}


def _answer(ask, notes, peer):
    if ask.re is _WAITING:
        for note in reversed(notes):
            wait = _wait(note.phrase.rstrip('。！!'))
            if not wait or wait['act'] != ask['act'] or (ask['when'] and wait['when'] != ask['when']):
                continue
            mine = note.mine == (wait['target'] == '你')
            act = wait['act']
            cue = '他们两个人的约定写在上面。把约定原样告诉他，别加人。'
            if mine:
                cue = f'是他{act}{peer}。你在跟他说话。用“你”起头，几个字说完。'
            elif act == '等':
                cue = f'{wait["when"]}是他的{peer}等他。只答是{peer}等你。'
            return cue, {'约定': _role(mine, peer) + act + _role(not mine, peer)}
        return '', {}
    if ask.re is _RECALL:
        if ask['who'] != '我' and not _matches(ask['who'], False, peer):
            return '', {}
        mine = (ask['who'] == '我') != (ask['verb'] == '收到')
        for i, note in enumerate(notes):
            if mine == note.mine and note.phrase and (ask['verb'] != '回' or i == 1):
                return _read(note.phrase)
        return '', {}
    index = _index(ask['which'])
    if index >= len(notes):
        return '', {}
    note = notes[index]
    if ask.re is _AUTHOR:
        cue = ('在说话的听众写了这张。称呼他“你”，只说是他写的。' if note.mine
               else f'这张是他{peer}写给他的。只说写的人。')
        if '给谁' in ask[0]:
            cue = '问谁写的便签。只说写的人和收的人。'
        return cue, {
            '写的人': _role(note.mine, peer), '收的人': _role(not note.mine, peer)}
    word = ask['pronoun'].strip('「」“”『』"‘’')
    if word in note.phrase:
        mine = note.mine == (word == '我')
        cue = ('他问便签里的代词。这个字指听众本人。用“是你”起头。' if mine
               else f'他想确认便签里的人称。用“是”起头，只说你的{peer}。')
        return cue, {'该怎么称呼那个人': _role(mine, peer)}
    return '', {}


def paper_note_turn(question, previous, *, can_ask):
    line = _statement(question)
    if _OPEN.fullmatch(line):
        if can_ask:
            return '他在说一张手写便签。只问纸条上写了什么。', {}
        return '你喜欢这种手写的小纸条，轻轻感叹一句。', {}
    if not note_followup(question):
        return '', {}
    text = _text(question)
    kept = _KEPT.fullmatch(line)
    if kept or _IF.fullmatch(text):
        return _keepsake(text, previous, kept)
    notes, peer = _exchange(previous)
    if not notes:
        return '', {}
    if ask := _ask(text):
        return _answer(ask, notes, peer)
    if (reply := _BACK.fullmatch(line)) and len(notes) == 1 and _reply(reply, notes[0], peer):
        if notes[0].mine and can_ask:
            return peer + '回信了，你也想听。一句好奇的短问。', {}
        return '他俩开始互传小纸条了。你有点开心，等他讲回信的内容。', {}
    who, phrase = _words(line)
    if who and not notes[-1].phrase and _matches(who, notes[-1].mine, peer):
        cue = (f'这句是他写给{peer}的。你听了很暖，只说自己的感受。' if notes[-1].mine
               else '对方给他写回了便签。你觉得他俩很有默契。只说你也喜欢这样的默契。' if len(notes) == 2
               else '对方给他写了便签。你喜欢这份心意，轻轻感叹一句。')
        return cue, {'写的人': _role(notes[-1].mine, peer), '收的人': _role(not notes[-1].mine, peer)}
    return '', {}


def _keepsake(text, previous, kept):
    """A reply can be in view even if the opening is beyond the window."""
    for i in range(len(previous) - 1, -1, -1):
        raw = previous[i]
        if phrase := _words(_statement(raw))[1]:
            intro = _statement(previous[i - 1]) if i else ''
            if not (re.search(_NOTE, text) or _OPEN.fullmatch(intro) or _BACK.fullmatch(intro)):
                break
            if kept:
                if kept['place'] == '书':
                    return '他把两张纸条夹在书里了。你觉得就像两张特别的书签。只说这一点。', {}
                return '他把两张纸条都珍藏起来了。你也很喜欢这个收法。只说这一下。', {}
            return '收到这样的便签，你会偷偷高兴。只说你的反应。用“我会”起头。', {'纸条上的话': phrase}
        if not (_ask(_text(raw)) or _IF.fullmatch(_text(raw))):
            break
    return '', {}
