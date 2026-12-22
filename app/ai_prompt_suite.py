"""Shared schema for the author's public synthetic test cases, never a prompt source for everyday chat."""
from dataclasses import dataclass
from datetime import date
import json
import re

from app.ai_baseline import ROOT
from app.ai_review_patterns import FEATURES
from app.ai_turn import RECENT_MESSAGES

DATA = ROOT / 'evaluations' / 'yachiyo'
AREAS = frozenset(('persona', 'voice', 'knowledge', 'interaction', 'state', 'context', 'memory', 'tools'))
GROUPS = ('replay', 'variants', 'controls')
STATUS = {'observed': '待复现', 'pending': '待评', 'reverted': '已撤回', 'kept': '已采用'}


def _require(condition, field):
    if not condition:
        raise ValueError('请检查题库字段 ' + field)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _index(rows):
    _require(isinstance(rows, list) and rows, 'list')
    result = {}
    for row in rows:
        key = row.get('id') if isinstance(row, dict) else None
        _require(_text(key) and re.fullmatch('[A-Z]+[0-9]+', key) and key not in result, 'id')
        _require(_text(row.get('area')) and row['area'] in AREAS, key + '.area')
        result[key] = row
    return result


def read_suite(folder=DATA):
    cases = _index(json.loads((folder / 'cases.json').read_text('utf-8')))
    lessons = _index(json.loads((folder / 'lessons.json').read_text('utf-8')))
    for key, row in cases.items():
        check = row.get('check')
        _require(_text(row.get('ask')) and _text(row.get('read')), key)
        _require(not set(row) - {'id', 'area', 'ask', 'read', 'prior', 'rounds', 'records', 'record_days_ago', 'check'}, key)
        _require(isinstance(check, dict) and check and
                 not set(check) - {'cue', 'contains', 'avoid', 'outlook', 'memory', 'route'}, key + '.check')
        if 'route' in check:
            _require(len(check) == 1 and check['route'] in ('search', 'blocked', 'local'), key + '.route')
        if 'cue' in check:
            _require(_text(check['cue']), key + '.cue')
        for name in ('contains', 'avoid'):
            if name in check:
                _require(isinstance(check[name], list) and check[name] and all(map(_text, check[name])), key + '.' + name)
        if 'outlook' in check:
            _require(isinstance(check['outlook'], str), key + '.outlook')
        _require('prior' not in row or isinstance(row['prior'], list), key + '.prior')
        for turn in row.get('prior', ()):
            _require(isinstance(turn, list) and len(turn) >= 2 and all(map(_text, turn[:2]))
                     and turn[2:] in ([], ['web']), key + '.prior')
        _require('rounds' not in row or (type(row['rounds']) is int and row['rounds'] == 50
                                        and ('prior' not in row or (len(row['prior']) == row['rounds'] - 1
                                             and all(len(pair) == 2 for pair in row['prior'])))
                                        and 'records' not in row and not {'route', 'memory'}.intersection(check)),
                 key + '.rounds')
        records = row.get('records', [])
        _require(isinstance(records, list) and (not records or 'memory' in check), key + '.records')
        for item in records:
            _require(isinstance(item, list) and len(item) == 3 and item[0] in ('preference', 'event')
                     and _text(item[1]) and item[2] in ('active', 'pending'), key + '.records')
        if 'record_days_ago' in row:
            ages = row['record_days_ago']
            _require(records and isinstance(ages, list) and len(ages) == len(records)
                     and all(type(n) is int and 0 <= n < date.today().toordinal() for n in ages), key + '.record_days_ago')
        wanted = check.get('memory', [])
        _require(isinstance(wanted, list) and all(type(i) is int and 0 <= i < len(records)
                 and records[i][2] == 'active' for i in wanted) and len(wanted) == len(set(wanted)), key + '.memory')
    linked = set()
    for key, lesson in lessons.items():
        _require(_text(lesson.get('status')) and lesson['status'] in STATUS
                 and _text(lesson.get('phase')) and re.fullmatch('P[0-6]', lesson['phase']), key)
        _require(all(_text(lesson.get(k)) for k in ('title', 'symptom', 'hypothesis', 'change', 'limit', 'next')), key)
        clues = lesson.get('clues', [])
        _require(isinstance(clues, list) and all(_text(c) and c in FEATURES for c in clues), key + '.clues')
        group = set()
        for role in GROUPS:
            ids = lesson.get(role)
            _require(isinstance(ids, list) and ids and all(map(_text, ids)) and set(ids) <= cases.keys()
                     and not group.intersection(ids) and len(ids) == len(set(ids)), key + '.' + role)
            group.update(ids)
        linked.update(group)
    _require(linked == cases.keys(), '存在未关联开发经验的用例 ' + ','.join(sorted(cases.keys() - linked)))
    return cases, lessons


@dataclass(frozen=True)
class LabCase:
    """Only the question and its synthetic ordinary turns may enter a trial."""
    uid: str
    title: str
    question: str
    pairs: tuple
    read: str
    skip: str


def lesson_cases(key, folder=DATA):
    cases, lessons = read_suite(folder)
    if key not in lessons:
        raise ValueError('题组已变化，请重新选择。')
    lesson = lessons[key]
    result = {}
    for role, label in zip(GROUPS, ('复现', '变体', '反例')):
        for code in lesson[role]:
            row = cases[code]
            prior = row.get('prior', ())
            reason = ''
            if row.get('rounds'):
                reason = '需要逐轮重放完整脚本。'
            elif 2 * len(prior) >= RECENT_MESSAGES:
                reason = '这段前文超过短试聊的长度，可在固定体验版填入完整话题。'
            elif row.get('records'):
                reason = '需要隔离的测试记忆。'
            elif 'route' in row['check'] or any(len(pair) != 2 for pair in prior):
                reason = '需要核对操作分流或先前的查询简答。'
            pairs = () if reason else tuple(tuple(pair) for pair in prior)
            result[code] = LabCase(code, f'{code} · {label}', row['ask'], pairs, row['read'], reason)
    return result
