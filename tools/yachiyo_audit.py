"""Read-only checks for the archive manifest, Git paths and optional exact copies."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess

from app.ai_assets import author_material, client_assets, reviewed_asset
from app.ai_author import material_digest
from app.ai_memory_store import StoreError
from app.ai_overlap import OVERLAP_LENGTH, WHOLE_LINE, compact


_PUBLIC_LABELS = frozenset('id title kind access url scope locator text sources chat_text chat_intro recall '
                           'basis setting detail continuation exclude reaction outlook topics checked_on version'.split())


def _public_fields(published):
    """Scan every string separately. Only schema names and positions may leave this function."""
    def descend(value, path):
        if isinstance(value, str):
            yield path, value
        elif isinstance(value, list):
            for n, child in enumerate(value, 1):
                yield from descend(child, f'{path}[{n}]')
        elif isinstance(value, dict):
            for n, (name, child) in enumerate(value.items(), 1):
                label = name if name in _PUBLIC_LABELS else f'field[{n}]'
                field = f'{path}.{label}' if path else label
                if name not in _PUBLIC_LABELS:
                    yield field + '.key', name
                yield from descend(child, field)

    sections = ('entries', 'perspectives', 'public_notes', 'sources')
    for section in sections:
        rows = published.get(section, [])
        if section == 'sources' and isinstance(rows, dict):
            for n, name in enumerate(rows, 1):
                yield section, n, 'id', name
            rows = list(rows.values())
        if not isinstance(rows, list):
            raise StoreError('公开资料的栏目结构无法核对。')
        for n, row in enumerate(rows, 1):
            for label, value in descend(row, ''):
                yield section, n, label or 'value', value
    for n, (name, content) in enumerate(published.items(), 1):
        if name not in sections:
            for label, value in descend({name: content}, ''):
                yield 'metadata', n, label, value


def dialogue_matches(index, published):
    """Flag copied lines for review. Report positions only, never excerpts or public prose."""
    if not index.get('scenes') or not published.get('entries'):
        raise StoreError('核对原句需要可用的小说索引和公开知识。')
    fields = [(section, n, label, compact(value)) for section, n, label, value in _public_fields(published)]
    for scene in index['scenes']:
        for turn in scene['turns']:
            quote = compact(turn['quote'])
            if len(quote) < WHOLE_LINE:
                continue
            # Scan within one field only. Adjacent unrelated fields are never concatenated.
            width = min(OVERLAP_LENGTH, len(quote))
            segments = {quote[i:i + width] for i in range(len(quote) - width + 1)}
            for section, position, key, text in fields:
                if any(segment in text for segment in segments):
                    yield section, position, key, scene['chapter'], turn['paragraph']


def local_source(name):
    """Local-only author paths. Project documentation has a different sharing policy."""
    path = Path(name.replace('\\', '/'))
    if path.as_posix().casefold().startswith('assets/'):
        return not reviewed_asset(path)
    return author_material(path)


def _git_reader(root):
    git = shutil.which('git')
    if not git:
        raise StoreError('未找到 Git，无法核对跟踪与暂存状态。')

    # Keep inspection local even for a partial clone. Ignore replace
    # refs so they cannot hide an original tree from the history check.
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='',
               GIT_TERMINAL_PROMPT='0', GIT_NO_REPLACE_OBJECTS='1')

    def read(*args, data=None, allow_missing=False, digest_size=None):
        command = [git, '--no-optional-locks', *args]
        if digest_size is not None:
            # Only a regular blob with a matching length reaches this path. No
            # checkout, temporary plaintext, text conversion or configured filter.
            with subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, env=env) as child:
                try:
                    remaining = digest_size
                    checksum = sha256()
                    while remaining:
                        block = child.stdout.read(min(remaining, 1024 * 1024))
                        if not block:
                            break
                        remaining -= len(block)
                        checksum.update(block)
                    if remaining or child.stdout.read(1) or child.wait(timeout=30):
                        raise StoreError('未能完整核对 Git 索引里的文件。')
                    return checksum.hexdigest()
                finally:
                    if child.poll() is None:
                        child.kill()
        output = subprocess.run(command, cwd=root, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, input=data, stdin=subprocess.DEVNULL if data is None else None,
                                timeout=30, env=env)
        if output.returncode and not (allow_missing and output.returncode == 1):
            output.check_returncode()
        return output.stdout.decode('utf-8')

    if not Path(read('rev-parse', '--show-toplevel').rstrip('\r\n')).samefile(root):
        raise StoreError('Git 仓库根目录与作者工作区不符，未检查源码。')
    return read


def _private_names(raw):
    return frozenset(path for path in raw.split('\0') if path and local_source(path))


def _git_paths(root):
    def names(command, *args):
        return _private_names(read(command, '-z', *args))

    try:
        read = _git_reader(root)
        # Excluding deletions distinguishes staging removal from staging a new
        # copy. Treat both sides of a rename separately to catch the destination.
        diff = ('diff', '--name-only', '--no-ext-diff', '--no-textconv', '--no-renames')
        tracked = names('ls-files', '--cached')
        removed = names(*diff, '--cached', '--diff-filter=D')
        candidates = tracked | removed
        if candidates:
            raw = ''.join(name + '\0' for name in sorted(candidates)).encode('utf-8')
            ignored = read('check-ignore', '--no-index', '-z', '--stdin', data=raw, allow_missing=True)
            candidates = candidates.difference(ignored.split('\0'))
        local = names('ls-files', '--others', '--ignored', '--exclude-standard', '--', 'assets', 'docs', 'output')
        return (tracked, names(*diff, '--diff-filter=d'), names(*diff, '--cached', '--diff-filter=d'),
                names('ls-files', '--others', '--exclude-standard'), removed, candidates, local)
    except (subprocess.SubprocessError, OSError, UnicodeError) as exc:
        raise StoreError('无法完整读取本机 Git 状态，请核对源码目录。') from exc


@dataclass(frozen=True)
class SourceHistory:
    current: frozenset
    ancestry: frozenset
    branches: frozenset
    remotes: frozenset
    shallow: bool

    @property
    def needs_review(self):
        return bool(self.current or self.ancestry or self.branches or self.remotes or self.shallow)

    def lines(self, paths=False):
        yield '另查本机已有的提交，只统计已知的作者资料路径。'
        if self.shallow:
            yield '这是浅克隆，历史记录不完整。'
        groups = (('当前提交', self.current),
                  ('当前提交的历史中出现过，当前已移除', self.ancestry - self.current),
                  ('其他本地分支或标签中额外出现过的路径', self.branches - self.ancestry - self.current),
                  ('本机远程跟踪分支的历史，含当前及已移除的路径', self.remotes))
        for title, items in groups:
            yield f'{title}　{len(items)} 条'
        if paths:
            for name in sorted(self.current | self.ancestry | self.branches | self.remotes):
                labels = [tag for tag, (_, items) in zip(('当前', '旧版', '其他分支或标签', '远程缓存'), groups)
                          if name in items]
                yield '  ' + '、'.join(labels) + '　' + json.dumps(name, ensure_ascii=False)
        yield '没有连接远端。远程跟踪分支只代表本机缓存。移除当前文件不能清除旧提交中的副本。'


def source_history(root):
    """Separate present trees from reachable past paths. Never request file contents."""
    try:
        read = _git_reader(root)
        shallow = read('rev-parse', '--is-shallow-repository').strip()
        if shallow not in ('true', 'false'):
            raise StoreError('无法确认本机 Git 历史范围。')
        head = read('rev-parse', '--verify', '--quiet', 'HEAD^{commit}', allow_missing=True).strip()

        def past(*refs):
            # Include roots and all parents of a merge, including paths added and
            # then removed on a side branch. Never request log text or patches.
            return _private_names(read('log', '--root', '-m', '--full-history', '--name-only', '--no-decorate',
                                       '--no-color', '--no-notes', '--no-show-signature', '--format=', '-z',
                                       '--no-renames', '--no-ext-diff', '--no-textconv', *refs, '--'))

        current = _private_names(read('ls-tree', '-r', '--name-only', '-z', head)) if head else frozenset()
        return SourceHistory(current, past(head) if head else frozenset(),
                             past('--branches', '--tags'), past('--remotes'), shallow == 'true')
    except (subprocess.SubprocessError, OSError, UnicodeError) as exc:
        raise StoreError('无法完整读取本机 Git 历史，未能核对旧提交。') from exc


@dataclass(frozen=True)
class SourceCopies:
    originals: int
    working: frozenset
    indexed: frozenset
    unchecked: frozenset

    @property
    def needs_review(self):
        return not self.originals or bool(self.working or self.indexed or self.unchecked)

    def lines(self, paths=False):
        yield f'另查已知本机路径以外的整份副本，按 {self.originals} 种已归档内容比对。'
        if not self.originals:
            yield '没有可比较的本机资料摘要。请先核对作者库。'
        for title, items in (('工作区文件与本机资料内容相同', self.working),
                             ('Git 索引中的文件与本机资料内容相同', self.indexed),
                             ('未能核对的链接、子模块或其他路径', self.unchecked)):
            yield f'{title}　{len(items)} 个'
        if paths:
            for path in sorted(self.working | self.indexed | self.unchecked):
                labels = [k for k, items in (('工作区', self.working), ('索引', self.indexed), ('未核对', self.unchecked))
                          if path in items]
                yield '  ' + '、'.join(labels) + '　' + json.dumps(path, ensure_ascii=False)
        yield '仅查字节完全相同的文件。换行转换、改写、摘录、忽略的未跟踪文件和历史正文不在此项范围内。'


def _index_files(read, unchecked):
    files = {}
    for record in read('ls-files', '--stage', '-z').split('\0'):
        if not record:
            continue
        info, name = record.split('\t', 1)
        mode, oid, stage = info.split()
        if local_source(name):
            continue
        if mode not in ('100644', '100755') or stage != '0':
            unchecked.add(name)
            continue
        if not re.fullmatch(r'[0-9a-f]{40}(?:[0-9a-f]{24})?', oid):
            raise StoreError('无法确认索引中要核对的文件。')
        files[name] = oid
    return files


def _index_matches(read, files, sizes, originals):
    if not files:
        return frozenset()
    ids = sorted(set(files.values()))
    metadata = read('cat-file', '--batch-check', data=('\n'.join(ids) + '\n').encode('ascii')).splitlines()
    if len(metadata) != len(ids):
        raise StoreError('索引中有文件缺少本机内容，无法完成核对。')
    matches = set()
    for oid, line in zip(ids, metadata):
        fields = line.split()
        if len(fields) != 3 or fields[:2] != [oid, 'blob']:
            raise StoreError('索引中有文件缺少本机内容，无法完成核对。')
        size = int(fields[2])
        if size in sizes and (size, read('cat-file', 'blob', oid, digest_size=size)) in originals:
            matches.add(oid)
    return frozenset(name for name, oid in files.items() if oid in matches)


def source_copies(root, materials):
    """Look for whole-file copies at unrelated paths, including an index that differs from disk."""
    from tools.yachiyo_catalog import project_paths
    public = {(p.name, category) for p, category in project_paths(root)
              if not local_source(p.relative_to(root).as_posix())}
    originals = {(m.size, m.sha256) for m in materials if (m.name, m.category) not in public and m.size > 0}
    if not originals:
        return SourceCopies(0, frozenset(), frozenset(), frozenset())
    sizes = {size for size, _ in originals}
    unchecked, working = set(), set()
    try:
        root = root.resolve(strict=True)
        read = _git_reader(root)
        files = _index_files(read, unchecked)
        indexed = _index_matches(read, files, sizes, originals)
        untracked = read('ls-files', '--others', '--exclude-standard', '-z').split('\0')
        paths = set(files) | {p for p in untracked if p and not local_source(p)}
        for name in paths:
            path = root / name
            try:
                if root not in path.parents or '..' in path.parts:
                    unchecked.add(name)
                    continue
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or path.resolve(strict=True) != path:
                    unchecked.add(name)
                    continue
                if info.st_size in sizes:
                    with path.open('rb') as reader:
                        signature = material_digest(reader)
                    if signature[0] != info.st_size:
                        unchecked.add(name)
                    elif signature in originals:
                        working.add(name)
            except FileNotFoundError:
                # A tracked file may have been removed from disk. Its index
                # version was already covered above.
                if name not in files:
                    unchecked.add(name)
            except (RuntimeError, OSError):
                unchecked.add(name)
        return SourceCopies(len(originals), frozenset(working), indexed, frozenset(unchecked))
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        raise StoreError('未能核对工作区与 Git 索引中的整份副本。') from exc


@dataclass(frozen=True)
class Inventory:
    public: tuple
    manifest: frozenset
    missing: frozenset
    tracked: frozenset
    modified: frozenset
    staged: frozenset
    unignored: frozenset
    removed: frozenset
    unprotected: frozenset
    ignored_local: frozenset

    @property
    def unlisted(self):
        return (self.ignored_local | self.tracked | self.removed | self.unignored) - self.manifest

    @property
    def needs_review(self):
        return bool(self.missing or self.tracked or self.staged or self.unignored or self.unprotected or self.unlisted)

    def lines(self, paths=False):
        yield '客户端 AI 资料　' + '、'.join(self.public)
        yield f'项目清单 {len(self.manifest)} 份，其中 {len(self.manifest - self.missing)} 份有相同内容的归档。'
        for title, items in (('清单内尚未归档的版本', self.missing), ('未列入项目清单的本机资料', self.unlisted),
                             ('Git 仍跟踪的本机资料', self.tracked), ('已暂存移除的本机资料', self.removed),
                             ('本机资料有未暂存的改动', self.modified), ('本机资料已暂存新增或修改', self.staged),
                             ('本机资料未跟踪且未忽略', self.unignored),
                             ('停止跟踪后仍可能被添加的路径', self.unprotected)):
            yield f'{title}　{len(items)} 份'
            if paths:
                for name in sorted(items):
                    yield '  ' + json.dumps(name, ensure_ascii=False)
        if self.needs_review:
            yield '提交源码前请单独核对这些文件。已有跟踪的文件修改后仍能被加入提交。'
        yield '本组仅查当前工作区的已知路径及归档摘要。可加 --history 另查本机已有的提交。'


def inventory(root, sources, materials):
    """Match by the same tuple as snapshot. A previous revision alone is insufficient."""
    public = tuple(Path(source).name for source, dest in client_assets(root) if dest == 'assets/ai')
    archived = {(m.name, m.category, m.size, m.sha256) for m in materials}
    manifest, missing = set(), set()
    for source, category in sources:
        path = source.relative_to(root).as_posix()
        manifest.add(path)
        with source.open('rb') as reader:
            if (source.name, category, *material_digest(reader)) not in archived:
                missing.add(path)
    return Inventory(public, frozenset(manifest), frozenset(missing), *_git_paths(root))
