"""Recovery tests use a disposable profile, synthetic files and no live author data."""
from contextlib import ExitStack
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.ai_assets import PUBLIC_AI_FILES
from app.ai_author import AuthorLibrary, archive
from app.ai_baseline import ROOT
from app.ai_memory_store import StoreError
from tools.yachiyo_catalog import CATALOG, project_paths, restore_sources, save_catalog, source_files
from tools.yachiyo_studio import register, snapshot, verify


class ArchiveCatalogTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=str(self.folder)))
        if os.name != 'nt':
            for module in ('app.ai_baseline', 'app.ai_author', 'tools.yachiyo_studio'):
                stack.enter_context(patch(module + '._dpapi', lambda data, **kwargs: data))
        register()
        self.library = AuthorLibrary()
        self.source = self.folder / 'source'
        paths = ['assets/ai/' + name for name in PUBLIC_AI_FILES]
        paths += ['docs/nuwa-yachiyo/references/voice.md',
                  'docs/nuwa-yachiyo/references/research/persona-validation-20261214/isolated/references/voice.md']
        paths += [p.as_posix() for p, kind in project_paths(Path()) if kind in ('早期模型', '早期立绘')]
        self.originals = {path: ('test ' + path).encode() for path in paths}
        for name, raw in self.originals.items():
            file = self.source / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(raw)
        self.extra = self.source / 'docs/nuwa-yachiyo/references/research/99-private.md'
        self.extra.write_bytes(b'not a project file')

    def collect(self):
        with patch('tools.yachiyo_studio.ROOT', self.source), patch('tools.yachiyo_studio.archive_base_sources', return_value=0):
            count = snapshot(self.library, [])
        item = next(m for m in self.library.materials() if (m.name, m.category) == CATALOG)
        return item, count

    def test_restore_pins_versions_preserves_paths_and_never_overwrites(self):
        first, count = self.collect()
        self.assertEqual(count, len(self.originals) + 1)
        self.assertEqual(self.collect(), (first, 0))
        raw = self.library.preview(first)
        self.assertNotIn(self.source.as_posix(), raw)
        self.assertNotIn(self.extra.name, raw)
        self.assertNotIn('not a project file', raw)
        name = 'docs/prototypes/yachiyo-3d/model.js'
        (self.source / name).write_bytes(b'new version')
        with self.assertRaises(StoreError):
            save_catalog(self.library, self.source, list(source_files(self.source)))
        second, count = self.collect()
        self.assertNotEqual(second.uid, first.uid)
        self.assertEqual(count, 2)
        self.assertEqual(verify(self.library)[0], len(self.originals) + 3)
        (self.source / name).unlink()
        output = self.folder / 'recovered'
        self.assertEqual(restore_sources(self.library, first.uid, output), len(self.originals))
        actual = {p.relative_to(output).as_posix(): p.read_bytes() for p in output.rglob('*') if p.is_file()}
        self.assertEqual(actual, self.originals)
        self.assertIn('docs/prototypes/yachiyo-3d/vendor/LICENSE-three.txt', actual)
        for path in (ROOT / 'assets/recovery-test', output):
            with self.assertRaises(StoreError):
                restore_sources(self.library, second.uid, path)
        self.assertEqual((output / name).read_bytes(), self.originals[name])
        newer = self.folder / 'newer'
        restore_sources(self.library, second.uid, newer)
        self.assertEqual((newer / name).read_bytes(), b'new version')
        self.assertFalse(self.library.notes())
        self.assertFalse(self.library.samples())

    def test_restore_io_error_and_late_conflict_leave_no_partial_copy(self):
        first, _ = self.collect()
        destination = self.folder / 'recovered'
        original = self.library.stream

        def interrupted(db, material, out=None):
            original(db, material, out)
            if out is not None and material.name == 'viewer.html':
                raise OSError('simulated late write failure')

        with patch.object(self.library, 'stream', side_effect=interrupted), self.assertRaises(StoreError):
            restore_sources(self.library, first.uid, destination)
        self.assertFalse(destination.exists())
        self.assertFalse(list(self.folder.glob('.yachiyo-*')))

        def conflict(message):
            if '明文副本' in message and not destination.exists():
                destination.mkdir()
                (destination / 'untouched.txt').write_bytes(b'original')

        with self.assertRaises(StoreError):
            restore_sources(self.library, first.uid, destination, progress=conflict)
        self.assertEqual(list(destination.iterdir()), [destination / 'untouched.txt'])
        self.assertEqual((destination / 'untouched.txt').read_bytes(), b'original')
        self.assertFalse(list(self.folder.glob('.yachiyo-*')))

    def test_bad_links_paths_or_missing_blocks_do_not_create_partial_output(self):
        first, _ = self.collect()
        folder = self.folder / 'restore'
        for key in ('../escaped.md', r'..\escaped.md', 'app/config.py', 'docs/prototypes/yachiyo-3d/vendor/other.js',
                    'assets/ai/yachiyo_baseline.json'):
            data = json.loads(self.library.preview(first))
            data['items'][key] = data['items']['assets/ai/yachiyo_knowledge.json']
            archive(self.library, io.BytesIO(json.dumps(data).encode()), *CATALOG)
            with self.assertRaises(StoreError):
                restore_sources(self.library, self.library.materials()[0].uid, folder)
            self.assertFalse(folder.exists())
        with self.assertRaises(StoreError):
            verify(self.library)
        item = next(m for m in self.library.materials() if m.name == 'viewer.html')
        with self.library.connect(write=True) as db:
            db.execute('DELETE FROM chunks WHERE id=?', (item.uid,))
        for uid in ('wrong', item.uid, first.uid):
            with self.assertRaises(StoreError):
                restore_sources(self.library, uid, folder)
            self.assertFalse(folder.exists())
