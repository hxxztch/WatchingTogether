"""Only reviewed character assets belong in a distributed client."""
from pathlib import Path
import stat


PUBLIC_AI_FILES = ('yachiyo_knowledge.json', 'yachiyo_baseline.json')
# File paths, never directory globs. A research export or an unreviewed
# image alongside an icon must not travel with the client.
PUBLIC_UI_FILES = ('app.ico', 'app_icon.ico', 'bilibililogo.png', 'finder.svg', 'icon.ico', 'icon.svg', 'img.png',
                   'link.svg', 'no_login.svg', 'person.svg', 'play.svg', 'release_notes.txt', 'sync.svg',
                   'sync_icon.png')
_PUBLIC_PATHS = frozenset(['assets/' + name for name in PUBLIC_UI_FILES] +
                          ['assets/ai/' + name for name in PUBLIC_AI_FILES])
_SEPARATE_ASSETS = {'ai', 'yachiyo_pet'}
_AUTHOR_FOLDERS = {'nuwa-yachiyo', 'yachiyo-astra', 'yachiyo_pet', 'yachiyo-3d'}
_PRIVATE_FILES = {'yachiyo_dialogue_examples.json', 'yachiyo_novel_excerpts.json', 'yachiyo_novel_excerpts.md',
                  'conversation-openings.json', 'phrasing-openings.json', 'song-openings.json', 'yachiyo-source-map.json',
                  'yachiyo_persona_dossier.md', 'yachiyo_2d_prompt.txt',
                  'yachiyo_guidebook_notes.md', 'yachiyo_dialogue_novel_research.md', 'yachiyo_persona_validation.md',
                  'yachiyo-front.png', 'yachiyo-happy.png', 'yachiyo-2d-sprites.png', 'yachiyo-chibi.glb',
                  'workspace.dat', 'public-writing.dat', 'qwen.json', '八千代人格档案.pdf', 'yachiyo.mp4',
                  '八千代基础人格.txt'}


def author_material(path):
    """Recognize author files in the source tree and copies in a client directory."""
    name = path.name.casefold()
    parts = {part.casefold() for part in path.parts}
    return (name in _PRIVATE_FILES or name.startswith(('yachiyo-baseline-v', '八千代交流习惯 v', '公开文稿 v'))
            or (name.startswith('knowledge-') and name.endswith('.dat'))
            or not parts.isdisjoint(_AUTHOR_FOLDERS) or name.endswith('.epub')
            or name in {'library.db', 'yachiyo-memory.db'}
            or name.startswith(('library.db-', 'yachiyo-memory.db-')))


def reviewed_asset(path):
    """One path relative to the source root, preserving the spelling used by Git."""
    return path.as_posix() in _PUBLIC_PATHS


def _link(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _files(root):
    """Inspect links before descending, including NTFS junctions on Windows Python 3.8."""
    if _link(root):
        raise ValueError('Link in client assets')
    for path in root.iterdir():
        if _link(path):
            raise ValueError('Link in client assets')
        if path.is_dir():
            yield from _files(path)
        elif path.is_file():
            yield path
        else:
            raise ValueError('Unsupported entry in client assets')


def _private_file(path):
    parts = {part.casefold() for part in path.parts}
    return (author_material(path) or path.name.casefold() == 'yachiyo_memory.md'
            or (path.suffix.casefold() == '.pdf'
                and (len(path.parts) == 1 or not parts.isdisjoint({'assets', 'docs', 'author'}))))


def check_client_tree(folder, source_root):
    """Check a directory without running the app or creating a package."""
    folder = Path(folder)
    source_root = Path(source_root)
    found = set()
    for file in _files(folder):
        relative = file.relative_to(folder)
        if _private_file(relative):
            raise ValueError('Private material in client directory')
        asset = Path(*relative.parts[1:]) if relative.parts[0].casefold() == '_internal' else relative
        if not asset.parts or asset.parts[0].casefold() != 'assets':
            if 'assets/ai/' in relative.as_posix().casefold() or file.name.casefold() in PUBLIC_AI_FILES:
                raise ValueError('Unexpected AI file in client directory')
            continue
        if not reviewed_asset(asset) or asset in found:
            raise ValueError('Unexpected or duplicate file in client assets')
        expected = source_root / asset
        if (not expected.is_file() or any(_link(source_root / item) for item in (asset, *tuple(asset.parents)[:-1]))
                or file.stat().st_size != expected.stat().st_size
                or file.read_bytes() != expected.read_bytes()):
            raise ValueError('Client asset differs from the reviewed copy')
        found.add(asset)
    if any(Path('assets/ai') / name not in found for name in PUBLIC_AI_FILES):
        raise ValueError('Missing reviewed AI files in client directory')
    from app.ai_release import validate_release_data
    validate_release_data(source_root)


def client_assets(root):
    """PyInstaller data pairs. New AI files are private until explicitly included."""
    assets = Path(root) / 'assets'
    for path in _files(assets):
        relative = path.relative_to(assets)
        if relative.parts[0].casefold() not in _SEPARATE_ASSETS and _private_file(Path('assets') / relative):
            raise ValueError('Private material in client assets')
    result = [(str(assets / name), 'assets') for name in PUBLIC_UI_FILES if (assets / name).is_file()]
    # Older clients declare an empty emotes destination. Never give the
    # recursive collector a populated directory, even for an image suffix.
    emotes = assets / 'emotes'
    if emotes.is_dir() and not any(emotes.iterdir()):
        result.append((str(emotes), 'assets/emotes'))
    for name in PUBLIC_AI_FILES:
        path = assets / 'ai' / name
        if not path.is_file() or path.is_symlink():
            raise ValueError('Missing reviewed AI asset: ' + name)
        result.append((str(path), 'assets/ai'))
    return result


def release_assets(root):
    """Collect only named resources and check both documents before a build can use them."""
    from app.ai_release import validate_release_data
    files = client_assets(root)
    validate_release_data(root)
    return files
