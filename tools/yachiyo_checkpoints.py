"""Freeze one local experience from a reviewed commit. No scheduler, packager or upload."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory, NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from tools.yachiyo_audit import local_source
from tools.yachiyo_feedback import Feedback, encode, offline_path, verify, version_key

HOME = ROOT.parent / '八千代体验版'
PYTHON = ROOT.parent / 'watching-together/.venv/Scripts/python.exe'
FIXED = {
    'app/__init__.py', 'app/ui/__init__.py', 'app/config.py', 'app/room_share.py',
    'app/version.py', 'app/ui/shell.py', 'assets/ai/yachiyo_knowledge.json',
    'assets/ai/yachiyo_baseline.json', 'evaluations/yachiyo/cases.json',
    'tools/yachiyo_experience.py', 'tools/yachiyo_feedback.py',
}
TOPICS = {
    'X47': '最后那声换气', 'X46': '彩叶什么时候写的歌', 'X55': '追问具体日期', 'X56': '副歌里的一声笑',
    'X57': '尾音录了几遍', 'X41': '室友的闹钟', 'X29': '到底看哪部电影', 'X43': '煮泡面时听的歌',
}
LAUNCH = r'''@echo off
setlocal
chcp 65001 >nul
set "BIN=%~dp0..\..\watching-together\.venv\Scripts"
if /I "%~1"=="--check" goto check
if not exist "%BIN%\pythonw.exe" goto missing
start "" "%BIN%\pythonw.exe" -I -B -X utf8 "%~dp0tools\yachiyo_experience.py"
exit /b %errorlevel%
:missing
echo 未找到本机主程序的 Python 环境。
pause
exit /b 1
:check
"%BIN%\python.exe" -I -B -X utf8 "%~dp0tools\yachiyo_experience.py" --check
exit /b %errorlevel%
'''
POINTER = '@echo off\r\nchcp 65001 >nul\r\ncall "%~dp0{}\\打开八千代.cmd"\r\n'


def git(*args, data=None):
    return subprocess.run(['git', '--no-optional-locks', '-c', 'core.quotepath=false', *args],
                          input=data, cwd=ROOT, capture_output=True, check=True).stdout


def included(path):
    return (path in FIXED or bool(re.fullmatch(r'app/(?:ui/)?(?:ai|yachiyo)_[a-z0-9_]+\.py', path))) \
        and not local_source(path)


def files_from(commit):
    names = git('ls-tree', '-r', '--name-only', '-z', commit).decode('utf-8').split('\0')
    selected = sorted(p for p in names if included(p))
    if not FIXED.issubset(selected):
        raise ValueError('当前提交缺少体验版源文件。')
    if git('diff', '--name-only', commit, '--', *selected):
        raise ValueError('体验版源文件尚有未提交的变动，请先核对。')
    stream = git('cat-file', '--batch', data=''.join(commit + ':' + p + '\n' for p in selected).encode())
    result, offset = {}, 0
    for name in selected:
        end = stream.index(b'\n', offset)
        _, kind, size = stream[offset:end].split()
        offset = end + 1
        if kind != b'blob':
            raise ValueError('体验版只接受普通文件。')
        result[name] = stream[offset:offset+int(size)]
        offset += int(size) + 1
    if offset != len(stream):
        raise ValueError('提交内容读取不完整。')
    return result


def samples(inputs, deck, topics):
    """Only three matching, explicitly synthetic studies can supply offline examples."""
    from app.ai_archive_replies import read_archive
    from app.ai_author import AuthorLibrary
    from app.ai_baseline import author_workspace
    if not author_workspace():
        return {}
    reading = read_archive(AuthorLibrary(), studies=True)
    found = {}
    for item in reading.replies:
        side = item.study
        if not side or side.case not in topics or side.series not in ('P1-002C', 'P1-003', 'P1-003C'):
            continue
        source = deck[side.case]
        if (side.side == 'B' and side.assembled == inputs[side.case] and item.sample.question == source['ask']
                and item.context == tuple(map(tuple, source.get('prior', ())))):
            item.sample.validate()
            answers = found.setdefault(side.case, {})
            if side.repeat in answers:
                raise ValueError('同一题出现多份试读，请先核对。')
            answers[side.repeat] = item.sample.answer
    return {key: [answers[i] for i in sorted(answers)] for key, answers in found.items()}


def put(directory, files, meta):
    """Write to a brand new staging directory. Never repair or overwrite an older edition."""
    target = directory / meta['slot']
    target.mkdir()
    files = dict(files, **{'打开八千代.cmd': LAUNCH.replace('\n', '\r\n').encode('utf-8')})
    for name, data in files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    meta = dict(meta, files={p: sha256(raw).hexdigest() for p, raw in files.items()})
    (target / 'version.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    verify(target)
    return target


def check(target):
    verify(target)
    result = subprocess.run([str(PYTHON), '-I', '-B', '-X', 'utf8', str(target / 'tools/yachiyo_experience.py'),
                             '--check'], check=True, capture_output=True, timeout=40)
    if not result.stdout.startswith(b'OK '):
        raise ValueError('离线试启动失败。')
    return result.stdout.decode('utf-8').strip()


def create(slot, focus, topics, with_samples):
    from tools.yachiyo_prompt_lab import replay
    from app.ai_release import validate_release_data
    commit = git('rev-parse', 'HEAD').decode().strip()
    version_key(slot, commit)
    if not focus.strip() or len(focus) > 95:
        raise ValueError('请用一句话说明这次想体验的变化。')
    if not PYTHON.is_file() or not PYTHON.with_name('pythonw.exe').is_file():
        raise ValueError('本机运行环境不完整。')
    target = HOME / slot
    pointer = HOME / '打开最新版.cmd'
    if target.exists():
        raise FileExistsError('固定版已存在。')
    if pointer.exists() and not re.fullmatch(re.escape(POINTER).replace(r'\{\}', r'(\d{8}-\d{4})'),
                                             pointer.read_bytes().decode('utf-8')):
        raise ValueError('已有同名入口，请先检查。')
    files = files_from(commit)
    validate_release_data(ROOT)
    report = replay()
    if any(c['errors'] for c in report['cases']):
        raise ValueError('公开试题未通过。')
    deck = {it['id']: it for it in json.loads(files['evaluations/yachiyo/cases.json'])}
    inputs = {c['id']: c['assembled'] for c in report['cases']}
    for key in topics:
        if key not in inputs or key not in deck:
            raise ValueError('题目不存在。')
    payload = samples(inputs, deck, topics) if with_samples else {}
    meta = dict(slot=slot, commit=commit, focus=focus, topics=list(topics.items()),
                public_cases=len(inputs), requests=sum(c['requests'] for c in report['cases']))
    HOME.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=HOME, prefix='.preparing-') as stage:
        if payload:
            data = encode(payload)
            meta['offline_hash'] = sha256(data).hexdigest()
            deck_path = offline_path(slot, commit)
            deck_path.parent.mkdir(exist_ok=True, parents=True)
            if deck_path.exists():
                from tools.yachiyo_feedback import decode
                stored = deck_path.read_bytes()
                if decode(stored) != payload:
                    raise ValueError('同版已有不同的试读资料。')
                meta['offline_hash'] = sha256(stored).hexdigest()
            else:
                with deck_path.open('xb') as out:
                    out.write(data)
        prepared = put(Path(stage), files, meta)
        check(prepared)
        if target.exists() or git('rev-parse', 'HEAD').decode().strip() != commit:
            raise ValueError('准备期间版本发生变化。')
        prepared.rename(target)
    print(check(target))
    latest = max([slot] + [p.name for p in HOME.iterdir()
                           if re.fullmatch(r'\d{8}-\d{4}', p.name) and (p / 'version.json').is_file()])
    if latest == slot:
        with NamedTemporaryFile(dir=HOME, delete=False) as f:
            f.write(POINTER.format(slot).encode('utf-8'))
        Path(f.name).replace(pointer)
    print(target / '打开八千代.cmd')


def summary():
    reviews, skipped = Feedback().read()
    print('明确保存的评价', len(reviews), '未读', skipped)
    for key, count in sorted(Counter(
            (r.slot, r.commit[:7], r.origin, r.case or '-', r.sample.provider or '-', r.sample.focus,
             r.sample.kind) for r in reviews).items()):
        print(*key, count)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest='command', required=True)
    create_cmd = command.add_parser('create')
    create_cmd.add_argument('slot')
    create_cmd.add_argument('--focus', required=True)
    create_cmd.add_argument('--topics', nargs='+', choices=TOPICS, default=list(TOPICS))
    create_cmd.add_argument('--with-samples', action='store_true')
    command.add_parser('feedback')
    check_cmd = command.add_parser('check')
    check_cmd.add_argument('slot')
    args = parser.parse_args()
    if args.command == 'feedback':
        summary()
    elif args.command == 'check':
        version_key(args.slot, '0' * 40)
        print(check(HOME / args.slot))
    else:
        create(args.slot, args.focus, {k: TOPICS[k] for k in args.topics}, args.with_samples)
