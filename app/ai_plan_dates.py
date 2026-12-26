"""Resolve dates in a saved promise at read time. No alarms, storage or network."""

from dataclasses import dataclass
from datetime import date, timedelta
import re
from typing import Optional


_WEEKDAY = r'(?:一(?!起|块|同|共|直|部|人|首|场|定|下)|[二三四五六日天末])'
DAYS = re.compile(
    r'(?<!\d)(?:\d{4}年)?\d{1,2}月\d{1,2}[日号]|(?<!\d)\d{4}-\d{1,2}-\d{1,2}(?!\d)'
    rf'|(?:[上下这本]个?(?:星期|礼拜|周){_WEEKDAY}?|(?:星期|礼拜|周){_WEEKDAY})'
    r'|大前天|大后天|后天|前天|[今昨明][晚早天日]|前晚|后晚')
PERIOD = re.compile(r'上午|早上|早晨|清晨|中午|下午|傍晚|晚上|[今昨明前后]晚|[今昨明]早|凌晨')
PERIOD_NAMES = {'早上': '上午', '清晨': '上午', '早晨': '上午', '今早': '上午', '昨早': '上午',
                '明早': '上午', '今晚': '晚上', '明晚': '晚上', '昨晚': '晚上', '前晚': '晚上', '后晚': '晚上'}
_RELATIVE = {'大前天': -3, '前天': -2, '昨天': -1, '今天': 0, '明天': 1, '后天': 2, '大后天': 3}
_WEEK = '一二三四五六日'
_AGREEMENT = re.compile(r'约好|约了|约过|约定|说好|答应|说定|定下')
_PAST = re.compile(r'大?前[天晚]|昨[天日早晚]|上个?(?:周|星期|礼拜)')
_UNCLEAR = re.compile(r'改到|改成|推迟|延期|改期|另外一天|[前后明昨今]天[之以][后前]|[一二三四五六七八九十几\d]+天[之以]?[前后]')


def local_today():
    """Use the device's calendar, not a provider's clock."""
    return date.today()


def recorded_day(stamp):
    # The offset in the timestamp is the one in effect when the words were said.
    # Converting a historical midnight to today's time zone could change the day.
    try:
        return date.fromisoformat(stamp[:10])
    except (TypeError, ValueError):
        return None


def normalize(word):
    day = re.sub(r'星期|礼拜', '周', word).replace('周天', '周日').replace('个', '').replace('本周', '这周')
    return re.sub(r'^([今昨明前后])[早晚日]$', r'\1天', day)


def periods(text):
    return {PERIOD_NAMES.get(p, p) for p in PERIOD.findall(text)}


@dataclass(frozen=True)
class _When:
    # Empty means no date specified. None means a date was given but cannot be resolved.
    dates: Optional[frozenset] = frozenset()
    literal: str = ''

    def accepts(self, offered):
        if self.literal:
            # A question like “1 月 1 号” may refer to a dated record. The converse
            # would give an undated record a made-up year.
            when = offered.single()
            return self.literal == offered.literal or bool(when and self.literal == when.strftime('%m-%d'))
        if self.dates is None:
            return False
        return not self.dates or bool(offered.dates and self.dates.intersection(offered.dates))

    def single(self):
        if self.dates and len(self.dates) == 1:
            return next(iter(self.dates))
        return None


def _resolve(word, anchor):
    """Bare weekdays remain literal. Do not invent a particular Saturday."""
    day = normalize(word)
    if day.startswith('周'):
        return _When(literal=day)
    try:
        if day in _RELATIVE:
            if not anchor:
                return _When(None)
            return _When(frozenset((anchor + timedelta(days=_RELATIVE[day]),)))
        if '周' in day:
            if not anchor:
                return _When(None)
            offset = {'上': -1, '这': 0, '下': 1}[day[0]]
            monday = anchor + timedelta(days=7 * offset - anchor.weekday())
            tail = day[2:]
            indices = range(7) if not tail else (5, 6) if tail == '末' else (_WEEK.index(tail),)
            return _When(frozenset(monday + timedelta(days=i) for i in indices))
        parts = [int(x) for x in re.findall(r'\d+', day)]
        if len(parts) == 3:
            return _When(frozenset((date(*parts),)))
        # Validate the month/day even if the year is absent. Do not guess a year.
        return _When(literal=date(2000, *parts).strftime('%m-%d'))
    except (ValueError, OverflowError):
        return _When(None)


def _date_in(text, anchor):
    if _UNCLEAR.search(text):
        return _When(None)
    values = {_resolve(word, anchor) for word in DAYS.findall(text)}
    if len(values) > 1:
        return _When(None)
    return next(iter(values), _When())


_CLOCK = re.compile(
    r'(?<![\d一二三四五六七八九十])(?:(?P<digital>\d{1,2})[:：](?P<mm>\d{2})(?!\d)'
    r'|(?P<hour>\d{1,2}|二十[一二三]?|十[一二]?|(?<![有晚早差])一|[两二三四五六七八九零])点'
    r'(?P<minute>半|一刻|三刻|\d{1,2}分|整)?(?![儿都也点心]))')
_HOURS = {w: n for n, w in enumerate('零一二三四五六七八九')}
_HOURS.update({'两': 2, '十': 10, '十一': 11, '十二': 12, '二十': 20, '二十一': 21, '二十二': 22, '二十三': 23})
_MINUTES = {'半': 30, '一刻': 15, '三刻': 45, '整': 0, '': 0}


def _clock(text, slots):
    """Compare explicit start times only. Missing or ambiguous times do not prove a match."""
    times = set()
    for found in _CLOCK.finditer(text):
        digits = found['digital'] or found['hour']
        hour = int(digits) if digits.isdecimal() else _HOURS[digits]
        part = found['mm'] or found['minute'] or ''
        minute = _MINUTES[part] if part in _MINUTES else int(part.rstrip('分'))
        if hour > 23 or minute > 59:
            return None
        if 1 <= hour < 12 and (slots & {'下午', '傍晚', '晚上'} or hour == 1 and '中午' in slots):
            hour += 12
        if hour == 12 and '凌晨' in slots:
            hour = 0
        times.add(hour * 60 + minute)
    if len(times) > 1:
        return None
    return next(iter(times), -1)


@dataclass(frozen=True)
class Timing:
    agreement: _When
    activity: _When
    periods: frozenset
    minute: Optional[int]

    def accepts(self, saved):
        if not (self.agreement.accepts(saved.agreement) and self.activity.accepts(saved.activity)):
            return False
        if self.minute is None or (self.minute != -1 and self.minute != saved.minute):
            return False
        return (not self.periods or bool(self.periods & saved.periods)
                or (self.minute != -1 and not saved.periods))


def timing(text, anchor, *, question=False):
    """'昨天约好明晚看' has a date of agreement and a separate date of viewing."""
    made = _When() if question or not anchor else _When(frozenset((anchor,)))
    marker = _AGREEMENT.search(text)
    if marker:
        prefix = text[:marker.start()]
        if _PAST.search(prefix) or (DAYS.search(prefix) and DAYS.search(text, marker.end())):
            made = _date_in(prefix, anchor)
            text = text[marker.end():]
    slots = frozenset(periods(text))
    minute = _clock(text, slots)
    if not slots and minute is not None:
        if minute >= 18 * 60:
            slots = frozenset({'晚上'})
        elif 13 * 60 <= minute < 18 * 60:
            slots = frozenset({'下午'})
    return Timing(made, _date_in(text, anchor), slots, minute)


def activity_label(saved, today):
    when = saved.activity.single()
    if not when:
        return ''
    distance = (when - today).days
    vicinity = {-2: '前天', -1: '昨天', 0: '今天', 1: '明天', 2: '后天'}.get(distance, '')
    day = (vicinity + '，' if vicinity else '') + '周' + _WEEK[when.weekday()]
    return f'{when.isoformat()}（{day}）'
