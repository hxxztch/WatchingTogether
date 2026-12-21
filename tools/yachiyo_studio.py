"""Local author tools. Run from the checkout with python tools/yachiyo_studio.py --help."""
import argparse
import io
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ai_author import AuthorLibrary, CATALOG, NOVEL_INDEX, NOVEL_INDEX_LIMIT, archive, archive_file
from app.ai_baseline import BASELINE, ROOT, author_workspace, baseline, local_root
from app.ai_dialogue_examples import parse_dialogue_examples
from app.ai_edition import adopt_habits, archive_base_sources, read_candidate, save_checkpoint
from app.ai_memory_store import StoreError
from app.ai_providers import _dpapi
from app.ai_reading import read_material
from tools.yachiyo_catalog import read_catalog, restore_sources, save_catalog, source_files


def register():
    if getattr(sys, 'frozen', False):
        raise StoreError('请从源码工作区登记。')
    directory = local_root() / 'author'
    directory.mkdir(parents=True, exist_ok=True)
    marker = directory / 'workspace.dat'
    if marker.exists():
        if not author_workspace():
            raise StoreError('已有其他作者工作区或当前账户不能解密，保留原登记。')
        return
    data = bytes(ROOT.resolve())
    sealed = _dpapi(data, encrypt=True)
    if _dpapi(sealed) != data:
        raise StoreError('无法核对作者登记。')
    with marker.open('xb') as f:
        f.write(sealed)


def check_novel_index(library, raw, materials):
    """Only promote passages checked against the exact encrypted edition and its spine."""
    data = parse_dialogue_examples(raw)
    if not data['scenes']:
        raise StoreError('小说原句索引格式或段落顺序有误。')
    book = next((m for m in materials if m.name.casefold().endswith('.epub')
                 and m.sha256 == data['source_sha256']), None)
    if book is None:
        raise StoreError('作者资料库缺少与原句索引匹配的 EPUB 版本。')
    chapters = {s.member: s.lines for s in read_material(library, book, exact=True).sections}
    for scene in data['scenes']:
        lines = chapters.get(scene['member'], ())
        for turn in scene['turns']:
            n = turn['paragraph']
            if (n > len(lines) or lines[n - 1] != turn['quote']
                    or (scene.get('form', '对白') == '对白' and not turn['quote'].startswith('「'))):
                raise StoreError('小说原句与归档版本的对应段落不符。')


def archive_novel_index(library, reader):
    """Validate and save exactly the same bytes, leaving a prior good version usable on error."""
    raw = reader.read(NOVEL_INDEX_LIMIT + 1)
    if len(raw) > NOVEL_INDEX_LIMIT:
        raise StoreError('小说原句索引过大。')
    check_novel_index(library, raw, library.materials())
    return archive(library, io.BytesIO(raw), *NOVEL_INDEX)


def snapshot(library, extra_files, *, summary=None, progress=None):
    """A curated set of sources, never a recursive snapshot of a working tree or config."""
    count = 0
    included = []
    for file in extra_files:
        count += archive_file(library, file)
    sources = list(source_files(ROOT))
    for position, (file, group) in enumerate(sources, 1):
        if progress:
            progress(f'正在归档并核对项目资料　{position} / {len(sources)}')
        with file.open('rb') as reader:
            if (file.name, group) == NOVEL_INDEX:
                if not any(m.name.casefold().endswith('.epub') for m in library.materials()):
                    if summary is None:
                        print('作者库暂无 EPUB，跳过小说原句索引。可在归档时同时指定原书。')
                    else:
                        summary['skipped_novel'] = True
                    continue
                count += archive_novel_index(library, reader)
            else:
                count += archive(library, reader, file.name, group)
            included.append((file, group))
    if progress:
        progress('正在核对基础人格与交流习惯，保存本次项目资料目录…')
    count += archive_base_sources(library, baseline())
    return count + save_catalog(library, ROOT, included, summary=summary)


def _check_positions(document, positions):
    """Compare saved one-based reader positions against this exact version."""
    if document.kind == 'pdf':
        try:
            from PySide6.QtCore import QBuffer, QByteArray, QIODevice
            from PySide6.QtPdf import QPdfDocument
        except ImportError as exc:
            raise StoreError('核对 PDF 页码需要用装有 PySide6.QtPdf 的客户端 Python 环境。') from exc
        buffer = QBuffer()
        buffer.setData(QByteArray(document.data))
        buffer.open(QIODevice.ReadOnly)
        pdf = QPdfDocument()
        try:
            pdf.load(buffer)
            if pdf.status() != QPdfDocument.Status.Ready:
                raise StoreError('关联的 PDF 无法读取。')
            pages = pdf.pageCount()
        finally:
            pdf.close()
            buffer.close()
        if any(line or not 1 <= page <= pages for page, line in positions):
            raise StoreError('笔记关联的 PDF 页码超出原件范围。')
    elif document.kind in ('text', 'epub'):
        for section, line in positions:
            if not (1 <= section <= len(document.sections) and 1 <= line <= len(document.sections[section - 1].lines)):
                raise StoreError('笔记关联的章节或段落超出原件范围。')
    elif positions:
        raise StoreError('图片没有章节或页码。')


def verify(library, *, summary=None):
    """Check encrypted records and reader positions without printing their contents."""
    items = library.materials()
    if any((m.name, m.category) == NOVEL_INDEX for m in items):
        check_novel_index(library, library.novel_index(), items)
    notes, reviews = library.notes(), library.samples()
    from app.ai_scenarios import ScenarioStore
    scenarios = ScenarioStore(library).all()
    anchors = {item.uid: set() for item in items}
    for note in notes:
        if note.source and note.source not in anchors:
            raise StoreError('存在找不到关联原件的笔记。')
        if note.section:
            anchors[note.source].add((note.section, note.paragraph))
    with library.connect() as db:
        for item in items:
            if (item.name, item.category) == CATALOG:
                read_catalog(library, db, item, items)
            if anchors[item.uid]:
                # The reader also checks length and SHA-256 during decryption.
                _check_positions(read_material(library, item), anchors[item.uid])
            elif (item.name, item.category) != CATALOG:
                library.stream(db, item)
    if summary is not None:
        summary.update(notes=len(notes), linked=sum(bool(note.section) for note in notes), reviews=len(reviews))
        if scenarios:
            summary.update(scenarios=len(scenarios))
    return len(items), sum(item.size for item in items)


def adopt(candidate):
    """An explicit author decision, never called from the chat or a build hook."""
    adopt_habits(candidate, read_candidate(candidate), target=BASELINE)


def main():
    parser = argparse.ArgumentParser(description='八千代作者资料库。仅在本地读写，绝不联网。')
    run = parser.add_subparsers(dest='action', required=True)
    run.add_parser('init', help='登记当前源码工作区，和普通用户分开记录')
    run.add_parser('checkpoint', help='留存已采用的文稿和习惯，另存基础人格与交流习惯说明')
    snap = run.add_parser('snapshot', help='归档研究、设定和指定资料，按内容去重')
    snap.add_argument('files', type=Path, nargs='*')
    run.add_parser('verify', help='核对原件、笔记出处和对话评价')
    audit = run.add_parser('audit', help='核对项目资料是否已归档，区分客户端、Git 跟踪与暂存范围')
    audit.add_argument('--paths', action='store_true', help='列出各组相对路径，默认只显示数量')
    audit.add_argument('--history', action='store_true', help='另查本地提交、分支、标签和远程跟踪分支中的已知路径，不联网')
    audit.add_argument('--copies', action='store_true', help='用已归档的本机资料摘要核对工作区和 Git 索引里的整份副本')
    audit.add_argument('--strict', action='store_true', help='发现未归档或有共享风险的已知路径时返回非零状态')
    run.add_parser('list', help='仅在本地列出归档编号和文件名')
    run.add_parser('catalogs', help='查看项目资料目录编号、时间和文件数')
    recover = run.add_parser('restore-sources', help='按归档目录编号将项目资料还原到仓库外的新目录')
    recover.add_argument('id')
    recover.add_argument('output', type=Path)
    extract = run.add_parser('restore', help='按编号还原一份原件，不覆盖已有文件')
    extract.add_argument('id')
    extract.add_argument('output', type=Path)
    promote = run.add_parser('adopt', help='审阅后将候选采用到本地项目，不提交或发布')
    promote.add_argument('file', type=Path)
    args = parser.parse_args()
    if args.action == 'init':
        register()
        print('已登记本机作者工作区。')
        return
    library = AuthorLibrary()
    if args.action == 'snapshot':
        print('新增归档', snapshot(library, args.files), '份。')
    elif args.action == 'checkpoint':
        print('当前基础版已留存。' if save_checkpoint() else '当前基础版已有留档。')
    elif args.action == 'verify':
        summary = {}
        count, size = verify(library, summary=summary)
        print(f'校验通过。原件 {count} 份，共 {size:,} 字节。'
              '笔记 {notes} 条，其中 {linked} 条已定位。对话评价 {reviews} 条。'.format(**summary)
              + '试聊情境 %d 份。' % summary.get('scenarios', 0))
    elif args.action == 'audit':
        from app.ai_release import validate_release_data
        from tools.yachiyo_audit import inventory, source_copies, source_history
        materials = library.materials()
        result = inventory(ROOT, source_files(ROOT), materials)
        for line in result.lines(args.paths):
            print(line)
        validate_release_data(ROOT)
        print('公开基础习惯、知识字段和故事引用已核对。')
        history = source_history(ROOT) if args.history else None
        if history:
            for line in history.lines(args.paths):
                print(line)
        copies = source_copies(ROOT, materials) if args.copies else None
        if copies:
            for line in copies.lines(args.paths):
                print(line)
        if args.strict and any(report.needs_review for report in (result, history, copies) if report):
            sys.exit(1)
    elif args.action == 'list':
        for item in library.materials():
            print(item.uid, item.created[:10], item.category, item.name)
    elif args.action == 'catalogs':
        items = library.materials()
        with library.connect() as db:
            for item in items:
                if (item.name, item.category) == CATALOG:
                    plan = read_catalog(library, db, item, items)
                    print(item.uid, item.created[:19], len(plan), '份项目资料')
    elif args.action == 'restore-sources':
        count = restore_sources(library, args.id, args.output)
        print('已还原', count, '份项目资料。')
    elif args.action == 'restore':
        library.restore(args.id, args.output)
        print('已还原一份原件。')
    elif args.action == 'adopt':
        adopt(args.file)
        print('基础习惯已更新到本地项目。重启客户端后生效。')


if __name__ == '__main__':
    try:
        main()
    except (StoreError, ValueError) as error:
        sys.exit(str(error))
    except OSError:
        sys.exit('无法打开资料，请检查文件、Windows 账户和本地权限。')
