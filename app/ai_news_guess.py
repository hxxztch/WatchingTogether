"""Explicit guesses in the current exchange, separate from what he has told her."""
from dataclasses import dataclass
import re

from app.ai_sharing import short_statement


_TRY = re.compile(r'(?:你?猜(?:猜|一猜)?(?:是什么(?:好消息)?)?|我想让你猜猜|你猜我为什么(?:开心|高兴))')
_AGAIN = re.compile(r'(?:(?:那|不对|你?猜错了?)[，, ]*)?你?再猜(?:一次|一回|一个|猜)?')
_BASIS = re.compile(r'(?:你)?(?:为什么这么猜|怎么猜(?:到)?的|怎么看出来的|听出来的吗)')
_SURE = re.compile(r'你确定吗')
_RECALL = re.compile(r'你(?:还记得你?)?(?:刚刚?|刚才)?猜(?:的是什么|了什么)吗?')
_COUNT = re.compile(r'你(?:刚才|一共)?猜了几次')
_ROUND = re.compile(r'你?第(?P<number>[一二三])次你?猜(?:(?P<score>对|中)了?吗|的是什么|了什么)')
_SHORT_ROUND = re.compile(r'那?第[一二三]次呢')
_SCORE = re.compile(r'(?:那)?你猜(?:对|中)了?吗')
_RIGHT = re.compile(r'你?猜(?:对|中)了?')
_WRONG = re.compile(r'(?:你?又?(?:猜错了?|没猜中)|还是不对)')
_WAIT = re.compile(r'(?:我)?(?:还没说|可没这么说)')
# A closed set of whole guesses. No text from a reply becomes an instruction.
_TICKET = re.compile(r'(?P<action>买|抢)到了?票了?')
_WORK = re.compile(r'写完了?(?P<item>报告|作业)了?')
_SWEETS = re.compile(r'吃(?:到了?|了)(?:你|自己)?喜欢的甜点了?')
_SINGLE = re.compile(r'(?:[那嗯唔嘿][，, ]*)?我猜[，, ]*是?你(.+)')


def same_question(raw, question, previous):
    """‘And the second time?’ repeats the immediately preceding question only."""
    if _SHORT_ROUND.fullmatch(question) and (prior := _ROUND.fullmatch(previous)):
        return question.lstrip('那')[:-1] + ('猜对了吗' if prior['score'] else '猜了什么')
    return raw


def guess_turn(q, statement):
    for pattern, turn in ((_TRY, 'guess'), (_AGAIN, 'again'), (_BASIS, 'basis'),
                          (_COUNT, 'count_tries'), (_ROUND, 'round'),
                          (_RECALL, 'guessed'), (_SCORE, 'score'), (_SURE, 'sure')):
        if pattern.fullmatch(q):
            return turn
    for pattern, turn in ((_RIGHT, 'hit'), (_WRONG, 'miss'), (_WAIT, 'unrevealed')):
        if pattern.fullmatch(statement):
            return turn
    return ''


def _single_guess(reply):
    # “我猜你……吧？” is one tentative guess, never a confirmation.
    answer = re.sub(r'吧[？?。！!]?$', '', reply.strip())
    single = _SINGLE.fullmatch(short_statement(answer))
    if not single:
        return ''
    body = single[1]
    if ticket := _TICKET.fullmatch(body):
        return ticket['action'] + '到票了'
    if work := _WORK.fullmatch(body):
        return '写完了' + work['item']
    if _SWEETS.fullmatch(body):
        return '吃到了喜欢的甜点'
    return ''


def _quote(value):
    words = value.replace('写完了', '写完')
    return f'他想听刚才你怎么猜。这只是你那时的猜想。只说“我猜你{words}”。'


def _score(result):
    if result == 'hit':
        return '他确认你猜中了。只说“嘿，我猜中啦”。'
    if result == 'miss':
        return '这次是你猜偏了。用“哎呀”开头，承认自己没猜中就停，几个字。'
    return '他还没揭晓。只说“我还等你揭晓呢”。'


@dataclass
class NewsGuess:
    """Only the current guess can be confirmed. Prior tries are for recall."""

    tried: bool = False
    value: str = ''
    reason: bool = False
    verdict: str = ''
    prior: tuple = ()
    reviewing: bool = False

    @property
    def confirmed(self):
        return self.verdict == 'hit' and bool(self.value)

    def attempt(self, raw, reply, repeat):
        if self.tried:
            rejected = raw.startswith(('不对', '猜错', '你猜错'))
            self.prior += ((self.value, 'miss' if rejected else self.verdict),)
        self.tried = True
        self.value = _single_guess(reply)
        self.reason = '为什么' in raw or (repeat and self.reason)
        self.verdict = ''
        self.reviewing = False

    def reference(self, kind, text):
        if kind == 'guessed':
            self.reviewing = False
        elif kind == 'round':
            number = '一二三'.index(_ROUND.fullmatch(text)['number'])
            self.reviewing = number != len(self.prior)

    def _next(self, mood):
        tried = [v for v, _ in self.prior] + [self.value]
        choices = [('票', '抢到票了'), ('甜点', '吃到了喜欢的甜点'), ('报告', '写完了报告')]
        if mood:
            choices[0], choices[1] = choices[1], choices[0]
        for topic, guess in choices:
            if not any(topic in value for value in tried):
                return f'他请你猜。只押一件事。用“我猜”开头，猜他{guess}。只说这一句。'
        return '你猜不出来了，乐意认输，等他自己揭晓。只说“我认输啦，等你揭晓”。'

    def answer(self, kind, known, mood, text):
        if kind in ('guess', 'again') and not known:
            if kind == 'again' and not self.tried:
                return ''
            return self._next(mood)
        if not self.tried:
            return ''
        if kind == 'unrevealed':
            return '他还没揭晓。只说“那我等你说”。'
        if kind in ('count_tries', 'round'):
            tries = self.prior + ((self.value, self.verdict),)
            if len(tries) > 9 or not all(v for v, _ in tries):
                return ''
            if kind == 'count_tries':
                count = '一两三四五六七八九'[len(tries) - 1]
                return f'只说“我猜了{count}次”。'
            query = _ROUND.fullmatch(text)
            index = '一二三'.index(query['number'])
            if index >= len(tries):
                return '还没猜到那一轮。只说“还没那么多次呀”。'
            value, result = tries[index]
            return _score(result) if query['score'] else _quote(value)
        if not self.value:
            return ''
        if kind == 'sure':
            if not self.verdict:
                return '刚才只是随口猜。只答“不确定呀，等你揭晓”。'
            kind = 'score'
        if kind == 'basis':
            if '为什么这么猜' in text:
                return '只是随口猜的，刚好想到那个答案。直说你只是在猜，几个字。'
            return '刚才只是随口猜。只说“我就随口猜的呀”。'
        if kind == 'guessed':
            return _quote(self.value)
        if kind in ('hit', 'miss') and self.reviewing:
            return ''
        if kind in ('score', 'hit', 'miss'):
            return _score(self.verdict if kind == 'score' else kind)
        return ''
