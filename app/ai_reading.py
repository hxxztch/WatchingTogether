"""Author-only source reading. No disk extraction, HTML display or provider calls."""
from dataclasses import dataclass
import io
from pathlib import Path
import posixpath
import re
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree
import zipfile
import zlib

from app.ai_memory_store import StoreError


_MB = 1024 * 1024
_LIMITS = {'.txt': 4, '.md': 4, '.json': 4, '.epub': 96, '.pdf': 256,
           '.jpg': 32, '.jpeg': 32, '.gif': 32, '.webp': 32, '.png': 32}
_TEXT_LIMIT = 4 * _MB
_BOOK_LIMIT = 16 * _MB


@dataclass(frozen=True)
class Section:
    member: str
    title: str
    lines: tuple


@dataclass(frozen=True)
class Reading:
    """Sections for text, or the verified original bytes for page/image display."""
    kind: str
    sections: tuple = ()
    data: bytes = b''


def _member(parent, path):
    # Resolve only within the ZIP, without extracting files or following URLs.
    url = urlsplit(path)
    name = unquote(url.path)
    if not name or url.netloc or url.scheme or '\\' in name or name.startswith('/'):
        return ''
    name = posixpath.normpath(posixpath.join(posixpath.dirname(parent), name))
    return '' if name.startswith('../') or name == '..' else name


def _plain(node):
    return ' '.join(''.join(node.itertext()).split())


def epub_sections(reader, cancelled=lambda: False, *, exact=False):
    """Read the book's spine in order. Number the same paragraphs as the verifier."""
    consumed = 0

    def xml(name):
        nonlocal consumed
        info = book.getinfo(name)
        consumed += info.file_size
        if info.file_size > _TEXT_LIMIT or consumed > _BOOK_LIMIT:
            raise StoreError('电子书的文字超过本机阅读上限。')
        raw = book.read(info)
        if b'<!ENTITY' in raw or b'\x00' in raw:
            raise StoreError('电子书包含不支持的文档声明或编码。')
        return ElementTree.fromstring(raw)

    try:
        with zipfile.ZipFile(reader) as book:
            if len(book.infolist()) > 10000:
                raise StoreError('电子书文件数量过多。')
            root = xml('META-INF/container.xml').find('.//{*}rootfile')
            if root is None:
                raise ValueError()
            package = _member('', root.get('full-path', ''))
            opf = xml(package)
            files = {}
            labels = {}
            for item in opf.findall('.//{*}manifest/{*}item'):
                path = _member(package, item.get('href', ''))
                if not path or item.get('media-type') not in ('application/xhtml+xml', 'text/html'):
                    continue
                files[item.get('id')] = path
                if 'nav' in item.get('properties', '').split():
                    for link in xml(path).findall('.//{*}a'):
                        dest = _member(path, link.get('href', ''))
                        if dest and _plain(link):
                            labels.setdefault(dest, _plain(link)[:80])
            sections = []
            for item in opf.findall('.//{*}spine/{*}itemref'):
                if cancelled():
                    raise StoreError('已停止读取。')
                path = files.get(item.get('idref'))
                if not path:
                    continue
                root = xml(path)
                lines = []
                heading = ''
                for elem in root.iter():
                    tag = elem.tag.rsplit('}', 1)[-1]
                    if tag not in ('p', 'h1', 'h2', 'h3'):
                        continue
                    text = ''.join(elem.itertext()).strip() if exact else _plain(elem)
                    if text:
                        lines.append(text)
                        if not heading and tag != 'p':
                            heading = text[:80]
                if lines:
                    title = labels.get(path) or heading or posixpath.basename(path)
                    sections.append(Section(path, title, tuple(lines)))
            if not sections:
                raise StoreError('电子书中没有可阅读的文字段落。')
            return tuple(sections)
    except (zipfile.BadZipFile, ElementTree.ParseError, ValueError, KeyError, LookupError,
            RuntimeError, NotImplementedError, zlib.error, OSError, EOFError) as exc:
        raise StoreError('电子书的章节无法读取。请检查格式或使用原阅读器。') from exc


def read_material(library, item, *, progress=lambda _: None, cancelled=lambda: False, exact=False):
    suffix = Path(item.name).suffix.lower()
    limit = _LIMITS.get(suffix, 0) * _MB
    if not 0 < item.size <= limit:
        raise StoreError('这份原件的大小或类型不适合在这里打开。可以另存后用本机软件查看。')

    class Buffer(io.BytesIO):
        def write(self, block):
            if cancelled():
                raise StoreError('已停止读取。')
            if self.tell() + len(block) > item.size:
                raise StoreError('原件大小与登记不符。')
            result = super().write(block)
            progress(int(100 * self.tell() / item.size))
            return result

    with Buffer() as raw:
        with library.connect() as db:
            if db is None:
                raise StoreError('未找到作者资料。')
            library.stream(db, item, raw)
        if cancelled():
            raise StoreError('已停止读取。')
        if suffix == '.epub':
            raw.seek(0)
            return Reading('epub', epub_sections(raw, cancelled, exact=exact))
        if suffix in ('.txt', '.md', '.json'):
            try:
                text = raw.getvalue().decode('utf-8-sig')
            except UnicodeDecodeError as exc:
                raise StoreError('本机阅读器只支持 UTF-8 编码的文本。') from exc
            lines = text.splitlines()
            if not lines:
                raise StoreError('没有可阅读的文字。')
            return Reading('text', (Section('', item.name, tuple(lines)),))
        return Reading('pdf' if suffix == '.pdf' else 'image', data=raw.getvalue())


def matches(sections, query, limit=2000):
    """Literal, case-insensitive positions. Qt counts UTF-16 units, not code points."""
    query = query.strip()
    if not query:
        return
    pattern = re.compile(re.escape(query), re.I)
    for section, part in enumerate(sections):
        for line, text in enumerate(part.lines):
            previous = offset = 0
            for hit in pattern.finditer(text):
                offset += len(text[previous:hit.start()].encode('utf-16-le')) // 2
                length = len(hit.group().encode('utf-16-le')) // 2
                yield section, line, offset, length
                limit -= 1
                if limit <= 0:
                    return
                previous = hit.end()
                offset += length
