"""A short exchange over two named snacks. Read the actual answers in speaking order."""
from dataclasses import dataclass, replace
import re
from typing import Literal, Optional, Tuple

from app.ai_sharing import short_statement
from app.ai_snacks import (TREAT, accepts_treat, other_detail, picked_treat, pretend_choice, treat_options,
                           treat_reason)
from app.ai_taste import her_food_question


_CHOICES = re.compile(r'还是|和|跟|、|或者')
_FIRST = re.compile(r'(?:好[呀啊的]?[，, ]+(?=我)|(?:我)?(?:改主意了|想了想|又想了想)[，, ]*)')
_ATTITUDE = re.compile(
    r'(?:刚才|不过|可是?|但是?|那)?(?:这次|今天|这回)?(?P<speaker>我)?'
    r'(?:其实|也|平时|平常|一般|还是|最|今天|这次|这回|就|更|比较|刚才|刚刚?){0,4}'
    r'(?:(?P<like>喜欢[吃喝]?|爱[吃喝])|(?:选|挑|改选|换成|换回)(?:了|的是|的)?|(?P<buy>买了)(?:一?[杯份个块])?)'
    rf'(?P<name>{TREAT}|另外?一个|它|那个)')
_CONTRAST = re.compile(r'[，, ]+(?=但|可|不过|这次|这回|今天)')
_BACK = re.compile(r'[，,。 ]*(?:那)?你(?:自己)?呢[？?。!！啊呀 ]*$')
_HERS = re.compile(
    r'(?:那)?(?:小八|你)(?:自己)?呢|(?:那|刚才|可)?(?:你|小八|八千代)(?:自己|刚才|之前|当时)?'
    r'(?:选|挑)(?:(?:了|的|的是)?(?:什么|哪一?[个样种杯])(?:来着|呢)?|的呢)')
_MINE = re.compile(
    r'(?:那)?我呢|(?:那|所以|你还记得|这次|今天|刚才)?我(?:刚才|现在|今天|这次|最后|到底){0,2}'
    r'(?:选|挑)(?:了|的|的是)?(?:什么|哪一?[个样种杯])(?:了|来着)?吗?')
_FIRST_PICK = re.compile(r'(?:那)?我(?:一开始|最开始|原来|之前)(?:选|挑)(?:的|了|的是)?(?:什么|哪一?[个样种杯])(?:来着)?')
_COMPARE = re.compile(
    r'(?:那)?(?:我们俩?|咱们俩?|咱俩|我和你|你和我)(?:分别|各自|各|最后)?(?:选|挑)(?:的|了|的是)?'
    r'(?:什么|哪一?[个种样杯]|一样吗|相同吗)(?:来着)?')
_LIKE = re.compile(r'(?:那|你还记得)?我(?:平时|平常|更|刚才更|刚才|自己){0,2}'
                   r'(?:喜欢|爱)(?:吃|喝)?(?:什么|哪一?[个样种杯])吗?')
_DISLIKE = re.compile(rf'(?:那)?我(?:是不是不喜欢(?P<stated>{TREAT})了?|现在不喜欢(?P<now>{TREAT})了吗)')
_ME_WHY = re.compile(rf'(?:那)?我(?:为什么|为啥)(?:改主意|换|选|挑|喜欢吃?)(?P<name>{TREAT})?')
_WHY = re.compile(r'(?:那|所以)?你?(?:为什么|为啥|怎么)(?:会|要)?(?:这么|这样)?'
                  rf'(?:选|挑|喜欢|想吃|想喝)?(?P<name>{TREAT}|它|这个|那个)?'
                  r'|理由呢?|你喜欢它(?:的)?哪(?:里|一点)')
_OTHER = re.compile(rf'(?:那)?你(?:也|是|是不是|为什么)?(?:不喜欢|不选|讨厌)(?P<name>{TREAT})吗?')
_REFUSE = re.compile(r'^(?:我)?(?:不选|不对|还是换|改主意|换成)|开玩笑|(?<!你)改选|我改主意|说错了|我换成')
_OWN = re.compile(rf'^我(?:其实|才|还是|刚才)?(?:选|挑)(?:了|的是)?(?P<name>{TREAT})[。！!呀啊啦 ]*')
_DRINKS = frozenset(('柠檬茶', '奶茶', '可可', '热可可', '咖啡', '果汁', '奶昔', '酸奶'))
_MORE = re.compile(r'(?:那)?(?:还有呢|换个理由呢?|再说一个理由|你还喜欢它哪(?:里|一点))')


_DECIDING = re.compile(rf'(?:我?选)?(?P<a>{TREAT})[，,？? ]*还是(?P<b>{TREAT})呢?')
_REVISE = re.compile(rf'(?:(?:等等|等一下|不对)[，, ]*)?我(?:还是)?(?:换成|改选)(?P<name>{TREAT})了?')
_THINKING = re.compile(r'我?还没想好(?:理由)?')
_GUESS = re.compile(r'(?:那|来)?你?猜(?:一?猜|猜看|一下)?我(?:今天|这次)?(?:会|要)?(?:挑|选)(?:了|的是|的)?(?:哪一?[个样杯种]|什么)')
_GUESSED = re.compile(r'(?:那我|我)?猜(?:是|你(?:会|想|要)?选(?:了|的是|的)?)?'
                      rf'(?P<name>{TREAT})(?:吧|呀|啦)?')
_ASK_GUESS = re.compile(r'(?:那)?你(?:刚才)?猜(?:的那个是|的是|了|我会选)(?:什么|哪一?[个样种杯])')
_GUESS_REASON = re.compile(r'(?:那)?你?(?:为什么|为啥)(?:这样|这么)?猜(?:的)?|你怎么猜的')
_GUESS_CHECK = re.compile(rf'(?:那)?你(?:刚才)?猜的是(?P<name>{TREAT})吗')
_RESULT = re.compile(r'(?:那)?你(?:刚才|当时)?猜(?:对|中|错)了吗')
_VERDICT = re.compile(
    r'(?:(?P<yes>对|是的|(?:你)?猜(?:对|中)了?)|不对|(?:你)?(?:猜错了?|没猜中))'
    rf'(?:[，, ]+(?:是|我选(?:了|的是)?)(?P<name>{TREAT}))?')
_RELATIVE = re.compile(r'(?:那)?我(?:也|就|还是)?(?:想)?(?:选|挑|改选)(?:了)?(?:它|那个|另外?一个)吧?')
_ASK_BUY = re.compile(r'(?:那)?我(?:到底|最后|今天|刚刚?|刚才)?买(?:了|的|的是)?(?:什么|哪一?[个样杯种])(?:来着)?')
_BOUGHT = re.compile(r'(?:刚才|刚刚)?我(?:已经|刚刚?|刚才|真的)?买了')
_NOT_BOUGHT = re.compile(r'(?:其实|但是|可是)?我还没(?:有)?买')
_ASK_BOUGHT = re.compile(r'(?:那)?(?:你说|我说过?)我买了?吗')
_WAS_IT = re.compile(rf'(?:我买的是|是)(?P<name>{TREAT})吗')
_SAME_BUY = re.compile(r'我(?:选的和买的|买的和选的)(?:一样|相同)吗')


_CHANGED = re.compile(rf'(?:我)?改主意了[，, ]+我?(?:换成|换回|改选|选|要)了?(?P<name>{TREAT})吧?')
_UNDECIDED = re.compile(r'我还没(?:决定|选好|想好|选)')
_NOT_OFFERED = re.compile(rf'(?:那)?你(?:怎么|为什么|为啥)(?:没选|不选)(?P<name>{TREAT})')
_ADDITION = re.compile(r'(?:那|要是|如果)?(?:再)?加上松饼呢')
_BOUGHT_WHAT = re.compile(r'(?:(?:那|哎|咦|哦)[，, ]*)?你?(?:刚才|到底)?买(?:的是|的|了)?(?:什么|啥|哪一?[样个杯])(?:呀|呢|啊)?')
_SAID_PICK = re.compile(rf'我(?:就)?(?:选|挑)(?:了|的是)?(?P<name>{TREAT})')
_CLARIFY = re.compile(rf'(?:那)?你(?:说|指)(?:的是)?(?P<a>{TREAT})还是(?P<b>{TREAT})')
_REVEALED = re.compile(rf'(?:是|我是说)?(?P<name>{TREAT})')
_CHECK_PICK = re.compile(r'(?:那|所以)?(?P<who>你|我|小八)(?:刚才|这次|今天|自己)?(?P<ask>是不是|是)?'
                         rf'(?:选|挑)(?:了|的是|的)?(?P<name>{TREAT})了?(?P<ending>吗|对吗)?')
_CHECK_LIKE = re.compile(rf'(?:那|所以|我说过?)?我(?:现在|平时|刚才)?喜欢[吃喝]?(?P<name>{TREAT})吗')


def _guessed_name(response, choices):
    line = short_statement(response)
    guess = _GUESSED.fullmatch(line)
    if guess:
        return guess['name'] if guess['name'] in choices else ''
    word = line.rstrip('吧')
    return word if word in choices else ''


def _question(text):
    return text.strip().rstrip('。？！?!啊呀啦~～ ')


def _named_pick(q, options):
    check = _CHECK_PICK.fullmatch(q)
    if check and check['name'] in options and (check['ending'] or check['ask'] == '是不是'):
        return check['who']
    return ''


def _treat_change(text):
    """A whole, affirmative switch, not a general request to restart."""
    return _CHANGED.fullmatch(short_statement(text))


def _visible_change(q, previous, replies):
    """The offer can leave the window before her own explicit answer does."""
    if q not in ('你也换了吗', '你也改主意了吗'):
        return ''
    changed = False
    for i in range(len(previous) - 1, -1, -1):
        line, reply = previous[i], replies[i]
        if not reply or _REFUSE.search(reply):
            break
        ask = _question(line)
        if _HERS.fullmatch(ask):
            if changed and _SAID_PICK.fullmatch(short_statement(reply)) and not pretend_choice(previous[max(0, i - 1):i]):
                return '你刚才一直选的是同一样。只说“我没换呀”。'
            break
        if _treat_change(line):
            changed = True
        elif not (_FIRST_PICK.fullmatch(ask) or _MINE.fullmatch(ask) or _ME_WHY.fullmatch(ask)
                  or ask in ('谁改主意了', '谁换了')):
            break
    return ''


def fresh_choice(question):
    """An unqualified request after moving on should not pick up a new example."""
    q = _question(question)
    return '我呢' not in q and '记得' not in q and _MINE.fullmatch(q)


def treat_question(previous, text, redirected):
    if redirected:
        return bool(_treat_change(text) or _VERDICT.fullmatch(short_statement(text)))
    if not previous:
        return False
    if _BOUGHT.fullmatch(short_statement(previous[-1])) or previous[0].startswith(
            ('换成', '换回', '改选', '我要', '我改选', '我选', '选')):
        return True
    return any(_CHOICES.search(s) and treat_options(s) for s in previous[-9:])


@dataclass(frozen=True)
class _Choices:
    """One exchange rebuilt from the visible turns. No state crosses requests."""

    options: Tuple[str, str]
    hers: str
    first: str = ''
    choice: str = ''
    preference: str = ''
    switched: bool = False
    she_switched: bool = False
    guess: str = ''
    correct: Optional[bool] = None
    purchase: Optional[str] = None  # None if unconfirmed, empty if unnamed.
    unbought: bool = False
    next_detail: str = ''
    pending: Literal['', 'name', 'verdict', 'more', 'reason'] = ''

    @property
    def other(self):
        return self.options[1 - self.options.index(self.hers)]

    def choose(self, name):
        if name not in self.options:
            return None
        correct = self.correct
        if self.guess and correct is None:
            correct = self.guess == name
        changed = self.switched or bool(self.choice and self.choice != name)
        return replace(self, choice=name, first=self.first or name, switched=changed, correct=correct)

    def judge(self, verdict):
        """Only the listener can reveal the outcome. A miss names no alternative."""
        yes = bool(verdict['yes'])
        name = verdict['name']
        if name and yes != (name == self.guess):
            return None
        if yes or name:
            return self.choose(name or self.guess)
        return replace(self, correct=False)

    def statement(self, text):
        clause = short_statement(_BACK.sub('', text.strip())).rstrip('吧')
        if not clause:
            return None
        if self.pending == 'name' and (reveal := _REVEALED.fullmatch(clause)):
            return self.choose(reveal['name'])
        if self.pending == 'verdict' and (verdict := _VERDICT.fullmatch(clause)):
            return self.judge(verdict)
        if switch := _treat_change(clause):
            return self.choose(switch['name'])
        if _UNDECIDED.fullmatch(clause):
            return replace(self, choice='')
        if _BOUGHT.fullmatch(clause):
            return replace(self, purchase='', unbought=False)
        if _NOT_BOUGHT.fullmatch(clause):
            return replace(self, purchase=None, unbought=True)
        if accepts_treat(clause):
            return self.choose(self.hers)
        changed = _FIRST.match(clause)
        parts = _CONTRAST.split(clause[changed.end():] if changed else clause)
        if len(parts) > 2:
            return None
        update = {}
        # With multiple live candidates, a bare “它” cannot settle which one.
        subject = '' if self.guess or self.choice or self.preference or self.purchase is not None else self.hers
        for i, part in enumerate(parts):
            match = _ATTITUDE.fullmatch(part)
            if not match or (not i and not changed and not match['speaker']):
                return None
            name = match['name']
            if subject and name in ('它', '那个'):
                name = subject
            if subject and name in ('另一个', '另外一个'):
                name = next(a for a in self.options if a != subject)
            key = 'preference' if match['like'] else 'purchase' if match['buy'] else 'choice'
            if name not in self.options or key in update:
                return None
            update[key] = subject = name
        if 'purchase' in update:
            update['unbought'] = False
        state = self.choose(update.pop('choice')) if 'choice' in update else self
        return replace(state, **update)

    def compare(self):
        if self.choice == self.hers:
            return f'咱俩都选了{self.hers}'
        if self.choice:
            return f'我选{self.hers}，你选{self.choice}'
        if self.preference:
            return f'我选{self.hers}，你喜欢{self.preference}，还没说选哪个'
        return f'我选{self.hers}，你还没说呢'

    def reason(self, q):
        if not self.hers:
            return ''
        excluded = _NOT_OFFERED.fullmatch(q)
        if excluded and excluded['name'] not in self.options:
            return f'只说“刚才那两样里没有{excluded["name"]}呀”。'
        if _ADDITION.fullmatch(q) and '松饼' not in self.options:
            return '这次可以选松饼了。高兴地改挑松饼，说名字就好。'
        negative = _OTHER.fullmatch(q)
        if negative and negative['name'] == self.other:
            verb = '喝' if self.hers in _DRINKS else '吃'
            return f'只说“我今天更想{verb}{self.hers}呀”。'
        why = _WHY.fullmatch(q)
        if not why:
            return ''
        if why['name'] == self.other:
            return f'你选的是{self.hers}。只说“我选的是{self.hers}呀”。'
        if why['name'] not in (None, '这个', '那个', '它', self.hers):
            return ''
        return treat_reason(self.hers, self.next_detail)

    def recall(self, q):
        if self.hers and _COMPARE.fullmatch(q):
            return f'问的是各自的选择。只说“{self.compare()}”。'
        speaker = _named_pick(q, self.options)
        if self.hers and (speaker in ('你', '小八') or _HERS.fullmatch(q)):
            return f'你自己选了{self.hers}。只说“我选{self.hers}”。'
        if speaker == '我' or _MINE.fullmatch(q):
            if self.choice:
                return f'只说“你选了{self.choice}”。'
            return '他没说选了哪个。只说“你还没说你选哪个呢”。'
        like = _CHECK_LIKE.fullmatch(q)
        if _LIKE.fullmatch(q) or (like and like['name'] in self.options):
            if self.preference:
                if '平' in q:
                    return f'问的是对方。只说“你平时喜欢{self.preference}呀”。'
                return f'只说“你喜欢{self.preference}”。'
            return '只知道他这次选的。只说“喜欢什么你还没告诉我呢”。'
        if (denied := _DISLIKE.fullmatch(q)) and (denied['stated'] or denied['now']) == self.preference:
            return f'只说“你刚说过你喜欢{self.preference}呀”。'
        if self.switched and _FIRST_PICK.fullmatch(q):
            return f'只说“你一开始选了{self.first}”。'
        if q in ('谁改主意了', '谁换了'):
            if self.she_switched:
                return '只说“咱俩都换了”。' if self.switched else '只说“我换了呀”。'
            if self.switched:
                return '只说“你改了呀”。'
        if self.hers and self.switched and q == '你也换了吗':
            return ('你也换了。只说“我也换啦”。' if self.she_switched else '只说“我没换呀”。')
        if (ask := _ME_WHY.fullmatch(q)) and ask['name'] in (self.choice, self.preference, None):
            return '对方只说过自己的答案。只说“这个你还没告诉我呢”。'
        return ''

    def guessing(self, q):
        if _GUESS.fullmatch(q):
            if self.choice:
                return f'只说“你选了{self.choice}，刚才就告诉我了呀”。'
            a, b = self.options
            return f'他让你猜他会选什么。从{a}和{b}里猜一样。就说“我猜”加名字。'
        if self.guess:
            if _GUESS_REASON.fullmatch(q):
                return '只说“我随口猜的呀”。'
            check = _GUESS_CHECK.fullmatch(q)
            if _ASK_GUESS.fullmatch(q) or (check and check['name'] in self.options):
                return f'只说“我猜的是{self.guess}”。'
            if _RESULT.fullmatch(q):
                if self.correct is None:
                    return '只说“你还没说答案呢”。'
                if self.correct:
                    return '只说“我猜对啦”。'
                return '只说“哎呀，我猜错了”。'
        return ''

    def bought(self, q):
        if _ASK_BOUGHT.fullmatch(q):
            if self.unbought:
                return '只说“你说还没买”。'
            return '只说“你说买了呀”。' if self.purchase is not None else '只说“你还没说呢”。'
        confirm = _WAS_IT.fullmatch(q)
        if _ASK_BUY.fullmatch(q) or (confirm and self.purchase is not None and confirm['name'] in self.options):
            if self.unbought:
                return '只说“你说还没买呀”。'
            if self.purchase is None:
                return '只说“你还没说买了什么呢”。'
            if not self.purchase:
                return '只说“你只说买了，没说买了什么呀”。'
            return f'只说“你买了{self.purchase}”。'
        if _SAME_BUY.fullmatch(q):
            if not self.purchase or not self.choice:
                return '只说“你还没说全呢”。'
            if self.purchase == self.choice:
                return f'只说“都是{self.purchase}呀”。'
            return f'只说“你选了{self.choice}，买了{self.purchase}”。'
        return ''

    def advance(self, line, reply):
        """Interpret the preceding pair. Only the next reply can answer a pending question."""
        q = _question(line)
        why = _WHY.fullmatch(q)
        her_reason = why and self.hers and why['name'] in (None, '它', '这个', '那个', self.hers)
        if her_reason and (revision := _REVISE.fullmatch(short_statement(reply))):
            if revision['name'] == self.other:
                return replace(self, hers=self.other, she_switched=True, next_detail='', pending='')
            return None
        if not reply or _REFUSE.search(reply):
            return None
        if (said := _OWN.fullmatch(reply.strip())) and said['name'] != self.hers:
            return None
        if _ADDITION.fullmatch(q):
            return None
        if her_reason or (self.pending in ('more', 'reason') and _MORE.fullmatch(q)):
            if _THINKING.fullmatch(short_statement(reply)):
                return replace(self, next_detail='', pending='reason')
            note = other_detail(self.hers, reply)
            return replace(self, next_detail=note, pending='more' if note else '')
        if _GUESS.fullmatch(q) and not self.choice:
            name = _guessed_name(reply, self.options)
            return replace(self, guess=name, correct=None, pending='verdict' if name else '')
        if update := self.statement(line):
            return replace(update, pending='')
        if _RELATIVE.fullmatch(short_statement(line)):
            check = _CLARIFY.fullmatch(_question(reply))
            if check and {check['a'], check['b']} == set(self.options):
                return replace(self, choice='', pending='name')
            return None
        if her_food_question(line) or self.question(q):
            return replace(self, pending='')
        return None

    def question(self, q):
        return self.recall(q) or self.reason(q) or self.guessing(q) or self.bought(q)

    def reaction(self, new):
        if self.guess and self.correct is None and not self.choice:
            if self.guess == new.choice:
                return '你猜中了他的选择。只说“蒙对啦”。'
            return f'你猜错了。小声感叹一句“原来你挑的是{new.choice}呀”。'
        if new.preference and new.preference != self.preference and new.preference != new.choice:
            return f'他喜欢{new.preference}，今天选了{new.choice}。只说“今天换成{new.choice}啦”。'
        if not self.hers:
            return f'只说“原来你选{new.choice}呀”。'
        if new.choice == self.hers:
            if self.choice:
                return f'他改选了{new.choice}。只说“这回咱俩选一样的啦”。'
            return '你俩挑中了同一个。开心地说“咱俩想到一块儿去了”。'
        if self.choice:
            return f'他改选了{new.choice}。接一句“这回咱俩一人一样了”。'
        if new.choice == self.preference:
            return f'刚才他就说喜欢{new.choice}。笑着说“{new.choice}留给你，我要{self.hers}”。'
        return f'你选了{self.hers}，他选了{new.choice}。只感叹一句“正好，一人一样”。'

    def answer(self, text, *, can_ask):
        q = _question(text)
        if cue := self.question(q):
            return cue
        if self.hers and accepts_treat(text):
            if self.she_switched:
                return f'你刚改了主意，他也同意了。只说“好，那就{self.hers}”。'
            return '他接受了你刚才的选择。你很高兴。你想说，那就这么定了。只有一句。'
        if new := self.statement(text):
            if self.pending == 'name' and new.choice:
                return f'你问清了对方的选择。只说“原来你选{new.choice}呀”。'
            if self.correct is None and new.correct is False and not new.choice:
                return '这次你没猜中。只说“哎，猜错了呀”。'
            if self.hers and _BACK.search(text) and new.choice:
                return f'他问你选哪样。只说“那我就选{self.hers}”。'
            if new.purchase is not None and new.purchase != self.purchase:
                if not can_ask:
                    return '他刚买好了。只用一句陈述句替他高兴，说“这么快就买好啦”。'
                if new.purchase:
                    return f'只说“{new.purchase}到手啦”。'
                return '他只说买了。只问他“买了哪样呀”。'
            if new.unbought and not self.unbought:
                return '他说还没买。只说不着急。'
            if new.choice and new.choice != self.choice:
                return self.reaction(new)
            if new.preference and new.preference != self.preference:
                if new.preference == self.hers:
                    return '他喜欢的恰好和你选的一样。笑着跟他说“眼光一样嘛”。'
                return f'他喜欢{new.preference}。跟他说“那就把{new.preference}留给你啦”。'
        elif _RELATIVE.fullmatch(short_statement(text)):
            if not can_ask:
                return '只说“光说它，我还分不清呢”。'
            a, b = self.options
            return f'问清他指哪样。只问“你说{a}还是{b}呀”。'
        return ''


def treat_turn(question, previous, replies, *, can_ask):
    """Track a visible offer. Attribute each answer to its original speaker."""
    if len(question) > 72 or len(previous) != len(replies) or pretend_choice(previous[-1:]):
        return ''
    q = _question(question)
    if (previous and _ASK_BUY.fullmatch(q) and _BOUGHT.fullmatch(short_statement(previous[-1]))
            and _BOUGHT_WHAT.fullmatch(_question(replies[-1])) and not pretend_choice(previous[-2:-1])):
        return '只说“你只说买了，没说买了什么呀”。'
    state = None
    for i, (line, response) in enumerate(zip(previous, replies)):
        if options := treat_options(line):
            pick = picked_treat(response, options)
            # Her indecision cannot erase the listener's subsequent clear answer.
            staged = pretend_choice(previous[max(0, i - 1):i])
            if i == len(previous) - 1 and _HERS.fullmatch(q):
                if staged and pick and '选' in q:
                    return f'你们在对戏。只说“台词里说的是{pick}”。'
                if not staged and not pick and len(response) <= 48:
                    pair = _DECIDING.fullmatch(_question(response))
                    if (pair and set(pair.groups()) == set(options)) or _UNDECIDED.fullmatch(short_statement(response)):
                        return '你还在犹豫。只说“我还没定呢”。'
            state = None if staged else _Choices(options, pick)
        elif state:
            state = state.advance(line, response)
    if not state:
        return _visible_change(q, previous, replies)
    if _MORE.fullmatch(q):
        if state.pending == 'more':
            return treat_reason(state.hers, state.next_detail)
        if state.pending == 'reason' and ('理由' in q or '喜欢' in q):
            return f'这回说说你喜欢{state.hers}的什么口感。只用八个字。'
    if q in ('为什么', '那为什么', '为啥', '理由呢') and not (
            treat_options(previous[-1]) or _HERS.fullmatch(_question(previous[-1]))):
        return ''
    return state.answer(question, can_ask=can_ask)
