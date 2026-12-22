"""Recover a specific author snapshot from verified, project-relative source records."""
import io
import json
from pathlib import Path
import tempfile

from app.ai_author import CATALOG, NOVEL_INDEX, archive, material_digest
from app.ai_baseline import ROOT
from app.ai_memory_store import StoreError


_REQUIRED = {'assets/ai/yachiyo_knowledge.json', 'assets/ai/yachiyo_baseline.json'}


def project_paths(root):
    """Stable allowlist for both archiving and recovery, including from an empty checkout."""
    docs = root / 'docs'
    research = docs / 'nuwa-yachiyo'
    references = research / 'references'
    studies = references / 'research'
    chats = studies / 'chat-evaluation'
    validation = studies / 'persona-validation-20261214'
    sources = [(root / 'assets/ai' / name, label) for name, label in (
        ('yachiyo_knowledge.json', '角色知识'), NOVEL_INDEX,
        ('yachiyo_baseline.json', '基础习惯'))]
    sources += [(research / name, '人物研究') for name in (
        'SKILL.md', 'FIDELITY.md', 'YACHIYO_PERSONA_DOSSIER.md', 'RELATIONSHIP_READING_REVIEW.md',
        'RESEARCH_REVIEW.md', 'QUESTION_OWNERSHIP_FIX.md', 'CHAT_BEHAVIOR_REVIEW.md',
        'RELATIONSHIP_IMPLEMENTATION.md', 'STATUS.md')]
    sources += [(references / name, '人物研究') for name in ('casebook.md', 'voice.md')]
    sources += [(docs / name, '原作考据') for name in (
        'YACHIYO_NOVEL_EXCERPTS.json', 'YACHIYO_NOVEL_EXCERPTS.md', 'YACHIYO_GUIDEBOOK_NOTES.md', 'YACHIYO_BACKGROUND_SOURCES.md',
        'YACHIYO_DIALOGUE_NOVEL_RESEARCH.md', 'YACHIYO_PERSONA_VALIDATION.md')]
    sources += [(docs / name, '形象研究') for name in ('YACHIYO_2D.md', 'YACHIYO_2D_PROMPT.txt')]
    sources += [(root / name, '早期立绘') for name in (
        'assets/yachiyo_pet/yachiyo-2d-sprites.png', 'docs/previews/yachiyo-front.png', 'docs/previews/yachiyo-happy.png')]
    sources += [(docs / 'prototypes/yachiyo-3d' / name, '早期模型') for name in (
        'viewer.html', 'model.js', 'yachiyo-chibi.glb', 'vendor/GLTFExporter.js', 'vendor/three.core.js',
        'vendor/three.module.js', 'vendor/LICENSE-three.txt')]
    output = root / 'output'
    sources.append((output / 'pdf' / '八千代人格档案.pdf', '人物档案'))
    sources += [(output / 'yachiyo-astra' / name, '形象演示') for name in (
        'cry.png', 'cry.webp', 'expressions.png', 'gestures.png', 'hands.png', 'preview.png',
        'tears.png', 'wave.png', 'yachiyo.mp4', 'yachiyo.png', 'yachiyo.webp')]
    sources += [(docs / name, '应用设计') for name in (
        'YACHIYO_MEMORY.md', 'AI_YACHIYO_INTEGRATION.md', 'YACHIYO_NOVEL_EXAMPLES_INTEGRATION.md',
        'YACHIYO_PROMPT_WORKFLOW.md', 'YACHIYO_PROMPT_TRIAL_001.md', 'YACHIYO_PROMPT_TRIAL_002.md',
        'YACHIYO_PROMPT_TRIAL_003.md', 'YACHIYO_PROMPT_TRIAL_004.md', 'YACHIYO_PROMPT_TRIAL_005.md',
        'YACHIYO_PROMPT_TRIAL_006.md', 'YACHIYO_PROMPT_TRIAL_007.md', 'YACHIYO_PROMPT_TRIAL_008.md')]
    # No author ratings, trial output or local score sheets.
    sources += [(root / 'evaluations' / 'yachiyo' / name, '回归题组') for name in ('cases.json', 'lessons.json')]
    sources += [(root / 'evaluations' / 'yachiyo' / name, '对白试写')
                for name in ('dialogue_01.md', 'dialogue_02.md')]
    sources += [(studies / name, '人物研究') for name in (
        '00-prior.md', '01-writings.md', '02-conversations.md', '03-expression-dna.md', '04-external-views.md',
        '05-decisions.md', '06-timeline.md', '07-open-yachiyo.md', '08-kaguya-pancake-memory.md',
        '09-kaguya-official.md', '10-kaguya-novel-continuity.md', '11-remember-web.md', '12-remember-novel.md',
        '13-novel-early-relationships.md', '14-novel-middle-relationships.md', '15-novel-ending-relationships.md',
        '16-guidebook-emotional-direction.md', '17-guidebook-relationships.md', '18-persona-distillation.md')]
    sources += [(chats / name, '调研题') for name in (
        'conversation-openings.json', 'phrasing-openings.json', 'song-openings.json')]
    sources += [(chats / (name + '-20261218.png'), '界面演示') for name in (
        'base-once', 'compare-rewrite', 'event-check', 'event-choice', 'habit-batch', 'habit-layers', 'habit-reviews',
        'memory-removal', 'mixed-note', 'openings-preview', 'project-catalog', 'rewrite-review', 'same-question')]
    # Old experiments are archived as sources, never as votes from the author.
    # Only the named inputs, responses and blind-test mappings below are included.
    for folder, category, names in (
            (studies, '研究核对', ('holdout.md', 'package-quality-check.txt', 'package-quote-check.json')),
            (chats, '历史试聊', ('before.json', 'after.json', 'final.json', 'question-ownership.json',
                               'question-ownership-final.json', 'remember-delivered-context-only.json')),
            (chats / 'relationships', '人物关系评测', (
                'always-full-check.json', 'before-prompts.json', 'blind-review-input.json', 'blind-review-key.json',
                'blind-review.md', 'boundary-followup.json', 'chronology-check.json', 'comparison.json',
                'final-story-check.json', 'final.json', 'memory-cards-check.json', 'recognition-routing-check.json',
                'source-boundary-check.json')),
            (validation, '人格盲评', (
                'app-blind-input.json', 'app-blind-key.json', 'application-comparison.json', 'assisted-v2.md',
                'assisted.md', 'before-prompts.json', 'correction-check.json', 'final-artifact-hashes.json',
                'final-conversation.json', 'review.md', 'skill-blind-input.json', 'skill-blind-key.json',
                'test-design.md', 'unassisted.md'))):
        sources += [(folder / name, category) for name in names]
    for revision, category in (('isolated', '独立试读一稿'), ('isolated-v2', '独立试读二稿')):
        sources += [(validation / revision / name, category)
                    for name in ('SKILL.md', 'references/casebook.md', 'references/voice.md')]
    return sources


def source_files(root):
    """Enumerate project material only. Research files never become authored reviews or trial notes."""
    # A checkout may omit the historical comparisons. Do not pick up unrelated
    # JSON files, account settings or local paths placed in the same directories.
    for file, group in project_paths(root):
        if file.is_symlink() or root.resolve() not in file.resolve().parents:
            raise StoreError('资料来源必须在项目目录内。')
        if file.is_file():
            yield file, group
        elif group in ('角色知识', '基础习惯'):
            raise StoreError('缺少基础资料文件。')


def save_catalog(library, root, sources, *, summary=None):
    """Record exact revisions, never absolute paths, provider settings or user memories."""
    by_content = {(m.name, m.category, m.size, m.sha256): m for m in library.materials()}
    items = {}
    for file, category in sources:
        with file.open('rb') as reader:
            item = by_content.get((file.name, category, *material_digest(reader)))
        if not item:
            raise StoreError('归档时原件有变化，请核对后再试。未写入这次资料目录。')
        items[file.relative_to(root).as_posix()] = dict(id=item.uid, sha256=item.sha256)
    payload = dict(version=1, items=items)
    _resolve(payload, by_content.values())
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode('utf-8')
    added = archive(library, io.BytesIO(raw), *CATALOG)
    if summary is not None:
        digest = material_digest(io.BytesIO(raw))[1]
        # Reverting all sources can select an older snapshot rather than the most recent one.
        item = next((m for m in library.materials() if (m.name, m.category) == CATALOG and m.sha256 == digest), None)
        if not item:
            raise StoreError('未找到刚保存的资料目录。')
        summary.update(catalog=item.uid, files=len(items), created=added)
    return added


def _resolve(payload, materials):
    """Only return paths from the built-in file list. Never write to a path supplied by JSON."""
    if (not isinstance(payload, dict) or type(payload.get('version')) is not int or payload['version'] != 1
            or not isinstance(payload.get('items'), dict) or not _REQUIRED.issubset(payload['items'])):
        raise StoreError('归档目录不完整或格式不支持。')
    known = {path.as_posix(): (path, category) for path, category in project_paths(Path('.'))}
    lookup = {m.uid: m for m in materials}
    plan = {}
    for name, ref in payload['items'].items():
        if name not in known or not isinstance(ref, dict) or not isinstance(ref.get('id'), str):
            raise StoreError('归档目录含有未登记的文件。')
        path, category = known[name]
        item = lookup.get(ref['id'])
        if not item or (item.name, item.category, item.sha256) != (path.name, category, ref.get('sha256')):
            raise StoreError('资料目录与归档版本不符。')
        plan[path] = item
    return plan


def read_catalog(library, db, catalog, materials):
    if (catalog.name, catalog.category) != CATALOG or not 0 < catalog.size <= 1024 * 1024:
        raise StoreError('请选择项目资料目录编号。')
    with io.BytesIO() as stream:
        library.stream(db, catalog, stream)
        try:
            payload = json.loads(stream.getvalue().decode('utf-8'))
        except (ValueError, RecursionError) as exc:
            raise StoreError('项目资料目录无法读取。') from exc
    return _resolve(payload, materials)


def restore_sources(library, uid, output, *, progress=None):
    """Check the full set before creating a new directory. Never run a restored script."""
    output = Path(output)
    target = output.resolve()
    if target == ROOT.resolve() or ROOT.resolve() in target.parents:
        raise StoreError('请在仓库外新建资料目录。')
    if output.exists() or output.is_symlink() or not target.parent.is_dir():
        raise StoreError('请选择已有文件夹下尚不存在的新目录。')
    materials = library.materials()
    catalog = next((m for m in materials if m.uid == uid), None)
    if not catalog:
        raise StoreError('找不到该资料目录。')
    with library.connect() as db:
        plan = read_catalog(library, db, catalog, materials)
        for position, item in enumerate(plan.values(), 1):
            if progress:
                progress(f'正在核对整套原件　{position} / {len(plan)}')
            library.stream(db, item)
        # Stage on the selected volume. A failed write must not leave a partial
        # set of private files under the requested name or in a reusable folder.
        with tempfile.TemporaryDirectory(dir=target.parent, prefix='.yachiyo-') as temporary:
            stage = Path(temporary) / 'sources'
            stage.mkdir(mode=0o700)
            for position, (relative, item) in enumerate(plan.items(), 1):
                if progress:
                    progress(f'正在还原明文副本　{position} / {len(plan)}')
                file = stage / relative
                file.parent.mkdir(parents=True, exist_ok=True)
                if file.resolve() != file:
                    raise StoreError('还原位置发生变化，已停止写入。')
                with file.open('xb') as stream:
                    library.stream(db, item, stream)
            if (target.exists() or target.is_symlink() or target.resolve() != target
                    or stage.resolve() != stage or stage.parent.parent != target.parent):
                raise StoreError('还原位置发生变化，未覆盖文件。')
            stage.rename(target)
    return len(plan)
