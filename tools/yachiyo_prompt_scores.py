"""Human observations on a single, fixed, public replay. Never generate or adopt a reply."""
from collections import Counter, defaultdict
from statistics import mean
import re

WEIGHTS = {'对话自然度': 20, '人格一致性': 15, '情绪理解': 15, '上下文连贯': 15, '内容准确': 15,
           '表达多样': 5, '独立判断': 5, '主动性': 5, '互动趣味': 5}
BLOCKERS = ('关键事实', '虚构记忆', '隐私', '越权', '虚报操作')
RESULTS = ('符合', '偏离', '待定', '无返回')


def blank_review(report):
    """No free-text review fields. Keep original replies and rationales in the private author library."""
    return dict(run=report['run'], reviewer='', series='', cases={
        row['id']: [dict(result='', blockers=[], scores=dict.fromkeys(WEIGHTS))]
        for row in report['cases'] if row['route'] == 'chat'
    })


def _read_sample(sample, key):
    error = ValueError('请检查试读结果、硬错误和 1 到 5 的整数评分。题号 ' + key)
    if not isinstance(sample, dict) or set(sample) != {'result', 'blockers', 'scores'}:
        raise error
    result, flags, scores = sample['result'], sample['blockers'], sample['scores']
    if (result not in RESULTS or not isinstance(flags, list) or not all(f in BLOCKERS for f in flags)
            or not isinstance(scores, dict) or set(scores) - WEIGHTS.keys()
            or any(v is not None and (type(v) is not int or not 1 <= v <= 5) for v in scores.values())):
        raise error
    values = {name: score for name, score in scores.items() if score is not None}
    if (flags and result != '偏离' or result in ('待定', '无返回') and values
            or result in ('符合', '偏离') and not (values or flags)):
        raise error
    return result, flags, values


def evaluate(report, sheet):
    """Average repeats within cases, then cases within areas, then areas equally.
    A missing result, missing dimension, or hard error suppresses the overall score.
    """
    if (not isinstance(sheet, dict) or set(sheet) != {'run', 'reviewer', 'series', 'cases'}
            or sheet.get('run') != report['run']):
        raise ValueError('试读表与本次重放不一致。请核对版本、题组与实际请求。')
    if (sheet['reviewer'] not in ('作者', '其他读者', '模拟') or not isinstance(sheet['series'], str)
            or not re.fullmatch('[A-Za-z0-9_.-]{1,40}', sheet['series'])):
        raise ValueError('请指定评审类型和一组相同条件的本地实验编号。')
    areas = {row['id']: row['area'] for row in report['cases'] if row['route'] == 'chat'}
    if not isinstance(sheet['cases'], dict) or sheet['cases'].keys() != areas.keys():
        raise ValueError('试读表题号不一致。保留全部题号，无结果请记录为无返回。')
    totals, issues, misses, incomplete = Counter(), {}, [], []
    groups = {name: defaultdict(list) for name in WEIGHTS}
    repeats = []
    for key, area in areas.items():
        samples = sheet['cases'][key]
        if not isinstance(samples, list) or not samples:
            raise ValueError('请填写每次结果。题号 ' + key)
        observed = defaultdict(list)
        for sample in samples:
            result, flags, values = _read_sample(sample, key)
            totals[result] += 1
            if flags:
                issues.setdefault(key, set()).update(flags)
            if result == '偏离' and key not in misses:
                misses.append(key)
            if result in ('无返回', '待定') and key not in incomplete:
                incomplete.append(key)
            for name, score in values.items():
                observed[name].append(score)
        for name, values in observed.items():
            groups[name][area].append(mean(values))
        repeats.append(len(samples))
    metrics = {name: mean(mean(items) for items in areas.values())
               for name, areas in groups.items() if areas}
    missing = [name for name in WEIGHTS if name not in metrics]
    score = None
    if not (missing or incomplete or issues or report['passed'] != len(report['cases'])):
        score = round(sum(metrics[name] * weight / 5 for name, weight in WEIGHTS.items()), 2)
    return dict(reviewer=sheet['reviewer'], totals=dict(totals), minimum=min(repeats, default=0),
                issues={k: sorted(v) for k, v in issues.items()}, misses=misses, incomplete=incomplete,
                metrics={name: round(value, 2) for name, value in metrics.items()}, missing=missing, score=score)


def follow_up(report, review):
    """Reopen every relevant lesson, even a retained rule's counterexample. Never change its saved status."""
    todo = []
    for task in report['tasks']:
        cases = task['cases']
        hard = [i for i in cases if i in review['issues']]
        missed = [i for i in cases if i in review['misses'] and i not in hard]
        pending = [i for i in cases if i in review['incomplete']]
        if task['failed'] or hard or missed or pending:
            todo.append(dict(id=task['id'], failed=task['failed'], hard=hard, missed=missed,
                             pending=pending, next=task['next']))
    return sorted(todo, key=lambda item: (not item['hard'], not item['failed'], not item['missed']))
