"""Local paired reading of simulations. No service requests, model scores or automatic votes."""
import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from statistics import median
import sys

if __package__ in ('', None):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ai_archive_replies import STUDY_CATEGORY, read_archive, study_content
from app.ai_author import AuthorLibrary, archive
from app.ai_baseline import author_workspace
from app.ai_memory_store import StoreError
from app.ai_prompt_suite import read_suite
from app.ai_trial import shared_history
from app.ai_turn import requests_verbatim, without_titles
from app.ai_voice_contrast import playback_groups
from tools.yachiyo_prompt_lab import compare_reports, digest, replay


def pair_sheet(previous, current, series, repeats, only=()):
    """Lock both inputs. Repeated replies are paired within the same case and draw."""
    changes = compare_reports(current, previous)
    if any(changes[name] for name in ('题目或判据变化', '新增题', '本轮未包含')):
        raise ValueError('请先固定相同的题目、判据和题组，再比较两版请求。')
    if (not isinstance(series, str) or not re.fullmatch('[A-Za-z0-9_-]{1,32}', series)
            or type(repeats) is not int or not 1 <= repeats <= 20):
        raise ValueError('请用 1 到 32 位匿名批次编号，并指定每题 1 到 20 次采样。')
    older = {row['id']: row for row in previous['cases']}
    cases, _ = read_suite()
    inputs = {}
    for row in current['cases']:
        key = row['id']
        if only and key not in only:
            continue
        before, source = older[key], cases[key]
        if digest(source) != row['case']:
            raise ValueError('公开题库已更新，请重新生成报告。')
        if (any(r.get('route') != 'chat' or r.get('requests') != 1 for r in (before, row))
                or source.get('records') or any(len(turn) != 2 for turn in source.get('prior', ()))):
            continue
        if row['assembled'] == before['assembled']:
            continue
        if row['errors']:
            raise ValueError('候选的输入检查尚未通过，请先核对 ' + key)
        inputs[key] = dict(case=row['case'], A=before['assembled'], B=row['assembled'])
    if only and (len(only) != len(inputs) or set(only) != inputs.keys()):
        raise ValueError('请指定不重复且输入发生变化的普通对话题号。')
    if not inputs:
        raise ValueError('本组没有请求发生变化的普通单轮或共同前文题。')
    if len(inputs) * repeats > 200:
        raise ValueError('最多存放 200 对回答，请分题组准备。')
    return dict(series=series, inputs=inputs, pairs=[
        dict(case=key, repeat=number, A='', B='')
        for number in range(1, repeats + 1) for key in inputs
    ])


def prepare(expected, answers):
    """Copy only answers. Always reconstruct the context from the matching public cases."""
    if (not isinstance(answers, dict) or set(answers) != set(expected)
            or any(answers[k] != expected[k] for k in ('series', 'inputs'))
            or not isinstance(answers['pairs'], list) or len(answers['pairs']) != len(expected['pairs'])):
        raise ValueError('两版输入、批次或采样次数已变化，请核对试读表。')
    cases, _ = read_suite()
    rows = []
    for template, filled in zip(expected['pairs'], answers['pairs']):
        if (not isinstance(filled, dict) or filled.keys() != template.keys()
                or any(filled[k] != template[k] for k in ('case', 'repeat'))):
            raise ValueError('请按原题号和采样顺序填写两侧模拟回答。')
        key = template['case']
        case = cases[key]
        if digest(case) != expected['inputs'][key]['case']:
            raise ValueError('公开题库已更新，请重新生成报告。')
        history = shared_history(case.get('prior', ())) + [dict(role='user', content=case['ask'])]
        inputs = {side: expected['inputs'][key][side] for side in ('A', 'B')}
        rows.append(dict(filled, inputs=inputs, history=history))
    return study_content(expected['series'], rows)


def save(library, series, data):
    """An earlier batch remains addressable. Never substitute different answers under its name."""
    name = series + '.json'
    for item in library.materials():
        if (item.name, item.category) == (name, STUDY_CATEGORY):
            if item.sha256 != sha256(data).hexdigest():
                raise ValueError('这个批次已有不同的试读内容。请给新采样另一个编号。')
    return archive(library, BytesIO(data), name, STUDY_CATEGORY)


def _fragments(text, width=2):
    # Keep punctuation boundaries. A repeated name or the given choices
    # shouldn't by themselves make a reply look formulaic.
    return {part[i:i + width] for part in re.findall(r'[\u4e00-\u9fff]+', without_titles(text))
            for i in range(len(part) - width + 1)}


def reread_cases(rows):
    """A clue, never a grade. Don't print the fragment or reveal which side repeated it."""
    groups = {}
    for row in rows:
        key = row['case']
        given = set().union(*(_fragments(line['content']) for line in row['history']))
        sides = groups.setdefault(key, ([], []))
        for side, answers in zip(('A', 'B'), sides):
            answers.append(_fragments(row[side]) - given)
    return [key for key, sides in groups.items() if len(sides[0]) >= 3 and any(
        set.intersection(*same) - set.union(*other) for same, other in (sides, sides[::-1]))]


def delivery_report(report, reading, series):
    """Replay existing words in ordinary mode. No grades, raw answers or authors' notes."""
    if not re.fullmatch('[A-Za-z0-9_-]{1,32}', series):
        raise ValueError('请指定一个本机试读批次。')
    inputs = {row['id']: row['assembled'] for row in report['cases']}
    cases, _ = read_suite()
    groups = {}
    for entry in reading.replies:
        side = entry.study
        if side and side.series == series and side.case in inputs:
            key = (side.case, side.repeat)
            pair = groups.setdefault(key, {})
            if side.side in pair:
                raise ValueError('批次内题号与采样序号重复，无法对照。')
            pair[side.side] = entry
    if not groups:
        raise ValueError('所选题组没有这个批次的可读回答。')
    results, versions = {}, {}
    for (key, _), pair in groups.items():
        source = cases[key]
        if (pair.keys() != {'A', 'B'} or pair['A'].reference[:-1] != pair['B'].reference[:-1]
                or any(e.sample.question != source['ask'] or e.context != tuple(map(tuple, source.get('prior', ())))
                       for e in pair.values())):
            raise ValueError('题目或前文已变，或缺少配对。请核对 ' + key)
        version = tuple(pair[side].study.assembled for side in ('A', 'B'))
        if version[0] == version[1] or versions.setdefault(key, version) != version:
            raise ValueError('不能合并输入不同的采样或比较相同请求。请核对 ' + key)
        for side, entry in pair.items():
            q, answer = entry.sample.question, entry.sample.answer
            batches = playback_groups(q, answer, 'ordinary')
            shown = ''.join(batches[0]) if batches else ''
            if not shown.strip():
                raise ValueError('有回答无法显示，请核对 ' + key)
            overlap = not requests_verbatim(q) and bool(_fragments(q, 6) & _fragments(shown, 6))
            results.setdefault(key, {}).setdefault(side, []).append(
                (len(answer), len(shown), len(batches[0]) >= 3, len(batches) > 1, overlap))

    def describe(rows):
        full, first, several, paused, overlap = zip(*rows)
        return dict(n=len(rows), raw=median(full), first=median(first), several=sum(several),
                    paused=sum(paused), overlap=sum(overlap))

    checks = {}
    for key, sides in results.items():
        versions_here = versions[key]
        current = 'AB'[versions_here.index(inputs[key])] if inputs[key] in versions_here else ''
        checks[key] = dict(current=current, A=describe(sides['A']), B=describe(sides['B']))
    totals = {s: describe([row for sides in results.values() for row in sides[s]]) for s in ('A', 'B')}
    flagged = {k for k, row in checks.items() if row['current']
               and (row[row['current']]['several'] or row[row['current']]['overlap'])}
    related = {task['id']: [k for k in task['cases'] if k in flagged] for task in report['tasks']}
    return dict(cases=checks, totals=totals, related={k: v for k, v in related.items() if v},
                skipped=reading.skipped + reading.unreadable)


def print_delivery(summary):
    print('本机模拟试读，按当前日常聊天节奏回放。A 为改动前，B 为改动后，界面左右顺序另行随机。')
    print('各侧依次列出采样数、原文和首批字数中位数、首批连发至少三条、还有下文、首批与问题连续六个汉字相同的次数。')

    def row(values):
        return '{n} · {raw:g} / {first:g} · {several} · {paused} · {overlap}'.format(**values)

    for key, case in summary['cases'].items():
        marker = case['current'] + ' 与当前输入相同' if case['current'] else '两侧均为历史输入'
        print(key, marker, 'A', row(case['A']), 'B', row(case['B']))
    print('全批所选题 A', row(summary['totals']['A']), 'B', row(summary['totals']['B']))
    for key, items in summary['related'].items():
        print('可连读核对 --lesson', key, '、'.join(items))
    if summary['skipped']:
        print('本机全部试读资料中跳过的记录或文件', summary['skipped'])
    print('长答、术语和必要事实也可能命中。只用于回看，不计入作者评分。')


def study_progress(report, reading, samples):
    """Only deliberate author ratings of the matching snapshots count here, never as live evidence."""
    inputs = {row['id']: row['assembled'] for row in report['cases']}
    cases, _ = read_suite()
    saved = {s.archive_ref: s for s in samples if s.archive_ref}
    stats, pairs = Counter(), {}
    revisit = set()
    for entry in reading.replies:
        side = entry.study
        if not side or side.case not in inputs:
            continue
        source = cases[side.case]
        if (source['ask'] != entry.sample.question
                or tuple(map(tuple, source.get('prior', ()))) != entry.context):
            stats['情境已变'] += 1
            continue
        rated = saved.get(entry.reference)
        if rated and (rated.question, rated.answer, rated.turn) != (
                entry.sample.question, entry.sample.answer, entry.sample.turn):
            stats['原件不符'] += 1
            continue
        current = side.assembled == inputs[side.case]
        status = {None: '未评', 'like': '像她', 'miss': '偏离', 'unsure': '待观察'}[rated.kind if rated else None]
        stats[('相同输入' if current else '其他输入') + '·' + status] += 1
        pairs.setdefault(entry.reference[:-1], []).append((side.case, current, status))
        if current and rated and rated.kind == 'miss':
            revisit.add(side.case)
    # Never infer a vote from a single rating. The code under test may
    # already have changed again, or have been rolled back to the first side.
    comparisons = {}
    for entries in pairs.values():
        if len(entries) != 2 or entries[0][1] == entries[1][1]:
            continue
        (key, _, here), (_, _, other) = sorted(entries, key=lambda x: x[1], reverse=True)
        if '待观察' in (here, other) or '未评' in (here, other):
            comparison = '尚无成对判断'
        elif here == other:
            comparison = '两边都' + here
        else:
            comparison = '只有当前版像她' if here == '像她' else '只有另一版像她'
        counts = comparisons.setdefault(key, {})
        counts[comparison] = counts.get(comparison, 0) + 1
    if reading.skipped or reading.unreadable:
        stats['跳过记录或文件'] = reading.skipped + reading.unreadable
    tasks = {t['id']: [k for k in t['cases'] if k in revisit] for t in report['tasks']}
    return dict(counts=dict(stats), comparisons=comparisons, revisit={k: v for k, v in tasks.items() if v})


def main(argv=None):
    parser = argparse.ArgumentParser(description='准备作者本机的提示词试读。只接收模拟回答，不请求服务。')
    parser.add_argument('--against', required=True, type=Path, help='改动前同组 --json 报告')
    parser.add_argument('--lesson', help='与原报告相同的经验编号，默认全套')
    parser.add_argument('--series', required=True, help='本机匿名批次编号，例如 P1-002C')
    parser.add_argument('--repeats', default=3, type=int)
    parser.add_argument('--only', nargs='+', default=(), help='只准备指定的变更题，例如 Y07 X04')
    parser.add_argument('--answers', type=Path, help='已填好的本地模拟回答表。默认只检查')
    parser.add_argument('--save', action='store_true', help='核对后加入加密作者库的提示词试读')
    args = parser.parse_args(argv)
    try:
        if args.save and not args.answers:
            raise ValueError('保存前请指定已填写的 --answers 文件。')
        expected = pair_sheet(json.loads(args.against.read_bytes()), replay(args.lesson), args.series, args.repeats,
                              args.only)
        if not args.answers:
            print(json.dumps(expected, ensure_ascii=False, indent=2))
            return 0
        data = prepare(expected, json.loads(args.answers.read_bytes()))
        print('已核对', len(expected['pairs']), '对模拟回答。')
        repeated = reread_cases(json.loads(data))
        if repeated:
            print('同一题有多次重复用语，建议连读，不计分。', '、'.join(repeated))
        if args.save:
            if not author_workspace():
                raise ValueError('需要已登记的作者工作区。')
            added = save(AuthorLibrary(), args.series, data)
            print('已加入本机提示词试读。' if added else '本机已有相同试读。')
        else:
            print('仅检查，未保存。')
    except (OSError, ValueError, RecursionError, StoreError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == '__main__':
    sys.exit(main())
