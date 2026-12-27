"""Offline regression of public Yachiyo inputs. No generation, votes or learning."""
import argparse
from collections import Counter
from dataclasses import replace
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if __package__ in ('', None):
    sys.path.insert(0, str(ROOT))

from app.ai_assistant import messages_for
from app.ai_author import AuthorLibrary, SAMPLE_FOCUS
from app.ai_baseline import author_workspace
from app.ai_calls import NAME
from app.ai_edition import Preview, base_signature
from app.ai_growth import GrowthTurn
from app.ai_knowledge import load_knowledge
from app.ai_learning import personal_record
from app.ai_memory_store import StoreError
from app.ai_prompt_suite import DATA, GROUPS, STATUS, read_suite
from app.ai_release import validate_release_data
from app.ai_review_patterns import FEATURES, review_features
from app.ai_trial import inspect_memory, trial_route
from app.ai_turn import PAIRS, addressed_question, requests_verbatim
from tools.yachiyo_prompt_scores import blank_review, evaluate, follow_up

# One scripted conversation, not fifty independent demonstrations of the model's voice.
SCRIPT = (
    ('今天下班有点晚。', '这会儿才忙完呀。'),
    ('骑车回去，路上一直有风。', '顺风还是逆风？'),
    ('顺风，骑到家还想再绕一圈。', '那我也舍不得停。'),
    ('先不聊这个了。', '嗯。'),
    ('今晚想不想挑部片？', '想看个结局猜不着的。'),
    ('我猜十分钟就能看出来。', '还没开场你就这么有把握啊。'),
    ('说起来我画了一张海报。', '你自己画的呀。'),
    ('明天再改改。', '还有哪里没画过瘾？'),
    ('标题还差一笔。', '原来差在字上。'),
    ('换个话题吧。', '来玩猜片名？'),
)


def digest(data):
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return sha256(raw.encode('utf-8')).hexdigest()


def _history(turns):
    result = []
    for q, a, *flags in turns:
        result.append({'role': 'user', 'content': q})
        reply = {'role': 'assistant', 'content': a}
        if flags:
            reply['web_search'] = True
        result.append(reply)
    return result


def _recall(row):
    # Run a separate, isolated recall probe. Match the exact fictional rows,
    # not just their count. Never export the random/time-based database IDs.
    records = [personal_record(kind, text, pending=state == 'pending')
               for kind, text, state in row.get('records', ())]
    if 'record_days_ago' in row:
        today = date.today()
        records = [replace(r, recorded=(today - timedelta(days=days)).isoformat())
                   for r, days in zip(records, row['record_days_ago'])]
    probe = inspect_memory(records, row['ask'])
    if not probe.checked:
        raise ValueError(row['id'] + ' 未能试查合成记忆')
    index = {(r.uid, r.changed): i for i, r in enumerate(records)}
    return sorted(index[match] for match in probe.matches)

def _run_case(row, prefs, scenes):
    check = row['check']
    turns = row.get('rounds', 1)
    # A long explicit conversation has an outcome to check at the final turn.
    # The original identity probe still applies its invariant to every turn.
    explicit = turns > 1 and 'prior' in row
    script = row['prior'] if explicit else SCRIPT
    history = [] if explicit else _history(row.get('prior', ()))
    errors, packets, materials = [], [], set()
    recall = None
    for i in range(turns):
        q, answer = script[i % len(script)] if i + 1 < turns else (row['ask'], '')
        route = trial_route(q, history, False, '').kind
        if route != check.get('route', 'chat'):
            errors.append(f'第 {i + 1} 轮分流为 {route}')
            break
        if route != 'chat':
            break
        growth = GrowthTurn(q, prefs)
        history.append({'role': 'user', 'content': q})
        packet = messages_for(history, dict(prefs, _growth=growth))
        packets.append(digest(packet))
        refs = growth.references
        materials.update(refs.knowledge)
        if explicit and i + 1 < turns:
            history.append({'role': 'assistant', 'content': answer})
            continue
        text = '\n'.join(m['content'] for m in packet)
        cue = packet[-1]['content'].partition('\n')[2]
        prefix = f'第 {i + 1} 轮' if turns > 1 else ''
        if check.get('cue', '') not in cue:
            errors.append(prefix + '缺当轮提醒 ' + check['cue'])
        for fragment in check.get('contains', ()):
            if fragment not in text:
                errors.append(prefix + '缺少 ' + fragment)
        for fragment in check.get('avoid', ()):
            if fragment in text:
                errors.append(prefix + '不应带入 ' + fragment)
        # Knowledge perspectives have stable IDs. Local social turns expose
        # a title directly. In both cases compare the exact public title.
        if 'outlook' in check and scenes.get(check['outlook'], check['outlook']) != refs.outlook:
            errors.append(prefix + '日常反应不符')
        if 'memory' in check:
            recall = _recall(row)
            if recall != sorted(check['memory']):
                errors.append('合成记忆命中不符')
        if answer:
            history.append({'role': 'assistant', 'content': answer})
    inputs = digest([row, route, packets, recall])
    return dict(id=row['id'], area=row['area'], route=route, requests=len(packets), fingerprint=inputs,
                case=digest(row), assembled=digest([route, packets, recall]),
                memory=recall, materials=sorted(materials), errors=errors, read=row['read'])


def replay(lesson=None, folder=DATA):
    """Replay on the released defaults, regardless of who runs the command."""
    cases, lessons = read_suite(folder)
    if lesson is not None:
        if lesson not in lessons:
            raise ValueError('经验编号不存在。')
        lessons = {lesson: lessons[lesson]}
    validate_release_data(ROOT)
    preview = Preview.current()
    prefs = preview.preferences(dict(provider='custom', model='', endpoint='', api_key=''))
    data = load_knowledge()
    scenes = {'': '', **{r['id']: r['title'] for r in data['perspectives']}}
    ids = {i for item in lessons.values() for group in GROUPS for i in item[group]}
    rows = [_run_case(row, prefs, scenes) for key, row in cases.items() if key in ids]
    failed = {r['id'] for r in rows if r['errors']}
    tasks = []
    for key, item in lessons.items():
        group = [i for role in GROUPS for i in item[role]]
        problems = [i for i in group if i in failed]
        tasks.append(dict(id=key, phase=item['phase'], status=item['status'], cases=group,
                          failed=problems, next=item['next']))
    tasks.sort(key=lambda item: (not item['failed'], item['status'] in ('kept', 'reverted'), item['phase'], item['id']))
    base = base_signature(preview)
    run = digest([base, [r['fingerprint'] for r in rows]])
    return dict(schema=1, run=run, base=base, knowledge=data['version'], habits=preview.habits['version'],
                cases=rows, passed=len(rows) - len(failed), requests=sum(r['requests'] for r in rows),
                tasks=tasks, quality='unrated')


def compare_reports(report, previous):
    """A change in a judgement or fixture must not count as a fix to an unchanged test."""
    if (not isinstance(previous, dict) or previous.get('schema') != report['schema']
            or not isinstance(previous.get('cases'), list) or not previous['cases']):
        raise ValueError('请选择之前用 --json 生成的输入报告。')
    earlier = {}
    for row in previous['cases']:
        if (not isinstance(row, dict) or not isinstance(row.get('id'), str)
                or not re.fullmatch(r'[A-Z]+[0-9]+', row['id']) or row['id'] in earlier
                or not isinstance(row.get('errors'), list)
                or any(not isinstance(row.get(k), str) or not re.fullmatch('[0-9a-f]{64}', row[k])
                       for k in ('case', 'assembled'))):
            raise ValueError('旧报告的题号或输入摘要不完整。')
        earlier[row['id']] = row
    differences = {key: [] for key in ('新增失败', '修到通过', '通过但输入变化', '仍未通过', '题目或判据变化', '新增题')}
    for row in report['cases']:
        key = row['id']
        before = earlier.pop(key, None)
        if not before:
            label = '新增题'
        elif before['case'] != row['case']:
            label = '题目或判据变化'
        elif row['errors']:
            label = '仍未通过' if before['errors'] else '新增失败'
        elif before['errors']:
            label = '修到通过'
        elif before['assembled'] != row['assembled']:
            label = '通过但输入变化'
        else:
            continue
        differences[label].append(key)
    differences['本轮未包含'] = sorted(earlier)
    return differences


def author_signals(samples):
    """Aggregate only deliberate current-side observations. No quotes, IDs or implied votes."""
    rows = [row for row in samples if row.source in ('chat', 'base') and row.kind == 'miss']
    focus = Counter(row.focus for row in rows if row.focus in SAMPLE_FOCUS)
    _, lessons = read_suite()
    clues, related = Counter(), Counter()
    for hits in review_features(rows).values():
        current = {name for name, sides in hits.items() if name in FEATURES and 'current' in sides}
        clues.update(sorted(current))
        # One review may have several clues. Count it once per relevant
        # lesson and never use a clue to silently cast a vote or change a rule.
        related.update(k for k, item in lessons.items() if current.intersection(item.get('clues', ())))
    return {'count': len(rows), 'focus': dict(focus), 'clues': dict(clues), 'related': dict(related)}


def print_review(report, sheet):
    review = evaluate(report, sheet)
    print('评审', review['reviewer'], '每道题至少 %d 次记录' % review['minimum'], review['totals'])
    print('各项均分', review['metrics'])
    if review['missing']:
        print('维度未覆盖', '、'.join(review['missing']))
    print('综合分', review['score'] if review['score'] is not None else '暂不计算')
    for key, flags in review['issues'].items():
        print('阻止采用', key, '、'.join(flags))
    todo = follow_up(report, review)
    for item in todo:
        affected = set(item['hard'] + item['failed'] + item['missed'] + item['pending'])
        print('复查', '、'.join(sorted(affected)), '→ --lesson', item['id'], item['next'])
    print('评分只用于安排复查，不自动采用或写入角色。')
    return int(bool(todo))


_ADDRESSES = ('小八，', '八千代, ', '月见八千代 ，')
_ALREADY_CALLED = re.compile(r'^(?:' + NAME + r'|辉夜|/)')


def _chat_case(row):
    check = row['check']
    return row.get('rounds', 1) == 1 and check.get('route', 'chat') == 'chat' and 'memory' not in check


def address_variants(row, prefix):
    """Change one utterance at a time, leaving commands, memory and tool fixtures out."""
    if not _chat_case(row):
        return
    if not _ALREADY_CALLED.match(row['ask']):
        yield '本轮', dict(row, ask=prefix + row['ask'])
    prior = row.get('prior', ())
    if prior and all(len(pair) == 2 for pair in prior) and not _ALREADY_CALLED.match(prior[-1][0]):
        source, answer = prior[-1]
        yield '上轮', dict(row, prior=[*prior[:-1], [prefix + source, answer]])


def alternate_addresses(row, start):
    """Vary how the same listener addresses her. Preserve all of her replies."""
    if not _chat_case(row) or not row.get('prior') or any(len(pair) != 2 for pair in row['prior']):
        return
    for direction, label in ((1, '顺序轮换'), (-1, '逆序轮换')):
        def change(text, position):
            spoken = addressed_question(text)
            if _ALREADY_CALLED.match(text) and spoken == text:
                return text
            return _ADDRESSES[(start + position * direction) % len(_ADDRESSES)] + spoken

        prior = [[change(q, i - len(row['prior'])), a] for i, (q, a) in enumerate(row['prior'])]
        variant = dict(row, ask=change(row['ask'], 0), prior=prior)
        if variant != row:
            yield label, variant


_HALF_WIDTH = str.maketrans('，。？！', ',.?!')


def _casual_commas(text, gap):
    """Only vary pauses in ordinary chat. Preserve quotes, titles and name choices."""
    if '，' not in text or requests_verbatim(text) or (
            _ALREADY_CALLED.match(text) and addressed_question(text) == text):
        return text
    result = []
    stack = []
    for char in text:
        if stack and char == stack[-1]:
            stack.pop()
        elif char in PAIRS:
            stack.append(PAIRS[char])
        result.append(gap if char == '，' and not stack else char)
    return ''.join(result) if not stack else text


def paired_questions(rows):
    """Find questions whose plain form has a different expectation in the same dialogue."""
    statements, questions = {}, {}
    for key, row in rows.items():
        cue = row['check'].get('cue')
        if not cue or not _chat_case(row) or row.get('records'):
            continue
        ask = row['ask']
        context = (ask.rstrip('。！？!?'), tuple(map(tuple, row.get('prior', ()))))
        if ask.endswith(('?', '？')):
            questions[key] = (context, cue)
        else:
            statements.setdefault(context, set()).add(cue)
    return {key for key, (context, cue) in questions.items() if statements.get(context, set()) - {cue}}


def typing_variants(row, *, paired=False):
    """Vary only the current public question. Preserve assertions on the exact typed words."""
    if not _chat_case(row):
        return
    ask = row['ask']
    yield '首尾空格', dict(row, ask=' ' + ask + ' ')
    bare = ask.rstrip('。！？!?')
    # The plain member of a pair is already tested without punctuation.
    # Deleting the question mark here would assert both meanings for the same input.
    if paired or re.fullmatch(r'(?:嗯+|啊|诶|咦|欸)[？?]+', ask):
        yield '重复问号', dict(row, ask=ask + ask[-1])
    elif bare and bare != ask:
        yield '省略末尾标点', dict(row, ask=bare)
    typed = ask.translate(_HALF_WIDTH)
    if typed != ask:
        check = row['check'].copy()
        if 'contains' in check:
            # Checks on user-supplied literal spans should still require a
            # verbatim copy of that span, including the new punctuation.
            check['contains'] = [s.translate(_HALF_WIDTH) if s in ask else s for s in check['contains']]
        yield '英文标点', dict(row, ask=typed, check=check)
    for label, gap in (('逗号换空格', ' '), ('连写', '')):
        compact = _casual_commas(ask, gap)
        if compact != ask and compact.strip():
            yield label, dict(row, ask=compact)


def check_typing(report, folder=DATA):
    """Offline only. Print public IDs, never a question, reply or private review."""
    rows, _ = read_suite(folder)
    prefs = Preview.current().preferences(dict(provider='custom', model='', endpoint='', api_key=''))
    scenes = {'': '', **{p['id']: p['title'] for p in load_knowledge()['perspectives']}}
    tested = Counter()
    failures = {}
    paired = paired_questions(rows)
    for result in report['cases']:
        key = result['id']
        if result['errors']:
            failures.setdefault('原题', []).append(key)
        for kind, variant in typing_variants(rows[key], paired=key in paired):
            tested[kind] += 1
            if _run_case(variant, prefs, scenes)['errors']:
                failures.setdefault(kind, []).append(key)
    if '原题' in failures:
        print('原题未通过', '、'.join(failures['原题']))
    for kind, count in tested.items():
        misses = failures.get(kind, ())
        print(f'{kind} {count - len(misses)}/{count}', '、'.join(misses))
    print('输入方式变体', sum(tested.values()), '仅核对公开请求，未生成回复或保存评价。')
    return int(bool(failures))


def check_vocatives(report, folder=DATA):
    """Use the public assertions, never a model call, original answer or review record."""
    rows, _ = read_suite(folder)
    prefs = Preview.current().preferences(dict(provider='custom', model='', endpoint='', api_key=''))
    scenes = {'': '', **{item['id']: item['title'] for item in load_knowledge()['perspectives']}}
    tested = Counter()
    failed = {}
    for start, prefix in enumerate(_ADDRESSES):
        name = prefix.rstrip('，, ')
        for original in report['cases']:
            key = original['id']
            variants = [*address_variants(rows[key], name + '，'), *alternate_addresses(rows[key], start)]
            for where, row in variants:
                tested[name, where] += 1
                if _run_case(row, prefs, scenes)['errors']:
                    failed.setdefault((name, where), []).append(key)
    bad = [r['id'] for r in report['cases'] if r['errors']]
    print('原题未通过', len(bad), '、'.join(bad))
    for (name, where), count in tested.items():
        misses = failed.get((name, where), ())
        print(f'{where}称呼「{name}」 {count - len(misses)}/{count}', '、'.join(misses))
    print('称呼变体', sum(tested.values()), '只检查公开请求，没有生成回复或保存评价。')
    return int(bool(bad or failed))


def main(argv=None):
    parser = argparse.ArgumentParser(description='八千代提示词回归，只组装合成请求。')
    parser.add_argument('--lesson', help='按经验编号重放原题、变体和反例')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--json', action='store_true', help='打印可比较的公开输入摘要，不含完整请求')
    mode.add_argument('--against', metavar='FILE', type=Path, help='对照上次 --json 的报告，检查通过但输入变化的题目')
    mode.add_argument('--author', action='store_true', help='仅在作者工作区额外统计本人标出的偏离，不输出问答')
    mode.add_argument('--delivery', metavar='SERIES', help='只在本机回放一批模拟回答，查看首批长度、连发和重复线索')
    mode.add_argument('--sheet', action='store_true', help='生成对应版本和题组的空白试读表')
    mode.add_argument('--score', metavar='FILE', type=Path, help='核对本地试读表，把偏离、缺测和硬错误关联回经验')
    mode.add_argument('--typing', action='store_true', help='用空格、英文标点、连写和省略末尾标点的写法复查公开题')
    mode.add_argument('--vocatives', action='store_true', help='在本轮或上轮喊她，也试试连续几轮换一种称呼，复查原题的条件')
    args = parser.parse_args(argv)
    try:
        report = replay(args.lesson)
        if args.typing:
            return check_typing(report)
        if args.vocatives:
            return check_vocatives(report)
        if args.score:
            return print_review(report, json.loads(args.score.read_bytes()))
        if args.against:
            changes = compare_reports(report, json.loads(args.against.read_bytes()))
        if args.author or args.delivery is not None:
            if not author_workspace():
                raise ValueError('需要已登记的作者工作区。')
            from app.ai_archive_replies import read_archive
            from tools.yachiyo_prompt_pairs import delivery_report, print_delivery, study_progress
            library = AuthorLibrary()
            reading = read_archive(library, studies=True)
            if args.delivery is not None:
                print_delivery(delivery_report(report, reading, args.delivery))
                return int(report['passed'] != len(report['cases']))
            samples = library.samples()
            signals = author_signals(samples)
            studies = study_progress(report, reading, samples)
    except (ValueError, StoreError, OSError) as exc:
        parser.error(str(exc))
    if args.json or args.sheet:
        print(json.dumps(blank_review(report) if args.sheet else report, ensure_ascii=False, indent=2))
    else:
        print('输入检查 %d/%d，组装 %d 轮，知识 v%d，习惯 v%d。未生成回答，体验待评。' %
              (report['passed'], len(report['cases']), report['requests'], report['knowledge'], report['habits']))
        print('公开输入标识', report['run'])
        if args.against:
            for label, cases in changes.items():
                if cases:
                    print(label, len(cases), '、'.join(cases))
            if not any(changes.values()):
                print('两次题目、输入和检查结果相同。')
        for row in report['cases']:
            if row['errors']:
                print(row['id'], row['area'], '、'.join(row['errors']))
            if args.lesson:
                print(row['id'], '试读时看', row['read'])
        for task in report['tasks']:
            state = '重查 ' + ','.join(task['failed']) if task['failed'] else STATUS[task['status']]
            print(task['id'], task['phase'], state, task['next'])
        if args.author:
            print('本机日常或基础版中主动标为偏离的评价', signals['count'], '条。线索不代表结论。')
            for k, v in signals['focus'].items():
                print(SAMPLE_FOCUS[k], v)
            for k, v in signals['clues'].items():
                print(FEATURES[k], v)
            for key, count in signals['related'].items():
                print('可用 --lesson', key, '核对相似场景，涉及 %d 条评价。' % count)
            if studies['counts']:
                print('另列本机模拟回答的作者试读。相同输入指与本次组装一致，结果不计入实际聊天评分。')
                for label, count in studies['counts'].items():
                    print(label, count)
                for code, counts in studies['comparisons'].items():
                    print(code, '，'.join(f'{label} {count} 对' for label, count in counts.items()))
                for key, codes in studies['revisit'].items():
                    print('试读偏离，复查 --lesson', key, '、'.join(codes))
            from tools.yachiyo_checkpoints import summary
            try:
                summary(report)
            except (OSError, ValueError) as exc:
                parser.error(str(exc))
    return int(report['passed'] != len(report['cases']))


if __name__ == '__main__':
    sys.exit(main())
