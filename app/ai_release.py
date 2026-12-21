"""Offline checks for files shared with every user. Do not load an account or the author library."""
import json
from pathlib import Path
import re

from app.ai_baseline import validated_baseline
from app.ai_edition import validate_notes
from app.ai_perspective import perspectives


def _unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError('公开资料有重名字段，请先核对。')
        result[name] = value
    return result


def _document(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_unique)
    except (OSError, ValueError, RecursionError):
        raise ValueError('无法读取公开资料，请检查 JSON 格式和重名字段。') from None


def _fields(row, location, required, optional=(), grouped=()):
    if not isinstance(row, dict) or not set(required) <= row.keys() <= set(required).union(optional):
        raise ValueError(location + '缺少必要字段或含有未公开的字段。')
    for name, value in row.items():
        if name not in grouped and (not isinstance(value, str) or not value.strip()):
            raise ValueError(location + '的文字字段格式不正确。')


def _identifier(value):
    return isinstance(value, str) and bool(re.fullmatch('[a-zA-Z0-9_-]+', value))


def _section(data, key, title):
    rows = data.get(key, [])
    if not isinstance(rows, list):
        raise ValueError(title + '应为列表。')
    known = set()
    for n, row in enumerate(rows, 1):
        location = f'{title}第 {n} 条'
        if not isinstance(row, dict) or not _identifier(row.get('id')) or row['id'] in known:
            raise ValueError(location + '的标识无效或重复。')
        known.add(row['id'])
        yield row, location


def validate_public_knowledge(data):
    """Reject unreviewed metadata, including fields ignored by the conversation renderer."""
    _fields(data, '角色知识', ('version', 'checked_on', 'entries', 'sources'), ('perspectives', 'public_notes'),
            ('version', 'entries', 'sources', 'perspectives', 'public_notes'))
    if type(data['version']) is not int or data['version'] < 1:
        raise ValueError('角色知识缺少版本号。')
    sources = data['sources']
    if not isinstance(sources, dict) or not sources or not data['entries']:
        raise ValueError('请核对公开资料的来源和知识条目。')
    for n, (source, row) in enumerate(sources.items(), 1):
        location = f'资料来源第 {n} 条'
        _fields(row, location, ('title', 'kind', 'access'), ('url',), ('url',))
        url = row.get('url')
        if not _identifier(source) or (url is not None and (
                not isinstance(url, str) or not re.fullmatch(r'https?://[^\s]+', url))):
            raise ValueError(location + '的来源标识或链接无效。')
    for row, location in _section(data, 'entries', '知识'):
        _fields(row, location, ('id', 'title', 'kind', 'sources', 'text'),
                ('locator', 'scope', 'chat_text', 'chat_intro', 'recall'), ('sources',))
        refs = row['sources']
        if (not isinstance(refs, list) or not refs or any(not isinstance(v, str) or v not in sources for v in refs)
                or row.get('scope', 'story') not in ('story', 'production')):
            raise ValueError(location + '的来源或范围不正确。')
    for row, location in _section(data, 'perspectives', '日常反应'):
        _fields(row, location, ('id', 'title', 'basis', 'setting', 'detail', 'outlook'),
                ('continuation', 'exclude', 'reaction'), ('basis',))
    if len(perspectives(data)) != len(data.get('perspectives', [])):
        raise ValueError('请核对日常反应引用的故事条目。')
    validate_notes(data.get('public_notes', []))


def validate_release_data(root):
    """Read the files to be copied, bypassing application caches and graceful fallbacks."""
    ai = Path(root) / 'assets' / 'ai'
    validate_public_knowledge(_document(ai / 'yachiyo_knowledge.json'))
    validated_baseline(_document(ai / 'yachiyo_baseline.json'))
