"""The source tree, the archive and the client each have their own file boundary."""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.ai_assets import PUBLIC_AI_FILES, PUBLIC_UI_FILES
from app.ai_memory_store import StoreError
from tools.yachiyo_audit import dialogue_matches, inventory, local_source, source_copies, source_history
from tools.yachiyo_studio import source_files


class AuthorInventoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.assets = self.root / 'assets/ai'
        self.assets.mkdir(parents=True)
        for file in PUBLIC_AI_FILES:
            (self.assets / file).write_bytes(b'public')
        self.index = self.assets / 'yachiyo_dialogue_examples.json'
        self.index.write_bytes(b'not public')

    def test_content_and_category_must_both_match_even_after_an_earlier_archive(self):
        def entry(file, group):
            raw = file.read_bytes()
            return SimpleNamespace(name=file.name, category=group, size=len(raw), sha256=sha256(raw).hexdigest())

        materials = [entry(file, group) for file, group in source_files(self.root)]
        materials.append(entry(self.index, '调研题'))
        with patch('tools.yachiyo_audit._git_paths', return_value=(frozenset(),) * 7):
            def inspect():
                return inventory(self.root, source_files(self.root), materials)
            report = inspect()
            self.assertEqual(report.public, PUBLIC_AI_FILES)
            self.assertEqual(len(report.manifest), 3)
            self.assertFalse(report.missing)
            self.index.write_bytes(b'new public')
            self.assertEqual(inspect().missing, {'assets/ai/yachiyo_dialogue_examples.json'})
            materials.append(entry(self.index, '调研题'))
            self.assertEqual(len(inspect().missing), 1)
            materials.append(entry(self.index, '小说原句'))
            self.assertFalse(inspect().missing)
            self.assertNotIn('new public', '\n'.join(inspect().lines(paths=True)))

    def test_no_git_means_unknown_instead_of_an_empty_stage(self):
        with patch('tools.yachiyo_audit.shutil.which', return_value=None), self.assertRaises(StoreError):
            inventory(self.root, source_files(self.root), ())
        with patch('tools.yachiyo_audit.shutil.which', return_value=None), self.assertRaises(StoreError):
            source_history(self.root)

    def test_copies_need_an_author_archive_to_compare(self):
        data = b'public'
        public = [SimpleNamespace(name=n, category=g, size=len(data), sha256=sha256(data).hexdigest())
                  for n, g in (('yachiyo_knowledge.json', '角色知识'), ('YACHIYO_MEMORY.md', '应用设计'))]
        for materials in ((), public):
            result = source_copies(self.root, materials)
            self.assertTrue(result.needs_review)
            self.assertEqual(result.originals, 0)
            self.assertIn('没有可比较', '\n'.join(result.lines()))

    @unittest.skipUnless(shutil.which('git'), 'Needs local Git')
    def test_exact_copies_check_working_content_and_staged_content_separately(self):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        archived = b'\xff\x00' + b'fictional paragraph' * 70000
        original = SimpleNamespace(name='unrelated-private-name.pdf', category='公式书与文档',
                                   size=len(archived), sha256=sha256(archived).hexdigest())
        other = self.index.read_bytes()
        materials = [original, original, SimpleNamespace(name=self.index.name, category='小说原句',
                                                         size=len(other), sha256=sha256(other).hexdigest()),
                     SimpleNamespace(name='yachiyo_knowledge.json', category='角色知识',
                                     size=len(b'public'), sha256=sha256(b'public').hexdigest())]

        def run(*args):
            subprocess.run([shutil.which('git'), *args], cwd=self.root, check=True, capture_output=True)

        with patch.dict(os.environ, env, clear=True):
            run('init', '--quiet', '--template=')
            (self.root / '.gitignore').write_text('/ignored.dat\n', encoding='utf-8')
            (self.root / 'ignored.dat').write_bytes(archived)
            (self.root / 'unchanged-length.dat').write_bytes(b'x' * len(other))
            (self.root / 'guide-01.dat').write_bytes(archived)
            (self.root / 'guide-02.dat').write_bytes(archived)
            (self.root / 'guide-03.dat').write_bytes(archived)
            (self.root / 'only-on-disk.dat').write_bytes(b'public')
            run('add', '--', '.')
            (self.root / 'guide-01.dat').write_bytes(b'changed after git add')
            (self.root / 'guide-02.dat').unlink()
            (self.root / 'only-on-disk.dat').write_bytes(archived)
            (self.root / '改了名字 的副本.txt').write_bytes(other)
            index = self.root / '.git/index'
            before = index.read_bytes()
            report = source_copies(self.root, materials)
            self.assertEqual(index.read_bytes(), before)
            self.assertEqual(report.originals, 2)
            self.assertTrue(report.needs_review)
            self.assertEqual(report.working, {'guide-03.dat', 'only-on-disk.dat', '改了名字 的副本.txt'})
            self.assertEqual(report.indexed, {'guide-01.dat', 'guide-02.dat', 'guide-03.dat'})
            self.assertFalse(report.unchecked)
            lines = '\n'.join(report.lines(paths=True))
            self.assertNotIn('guide-03', '\n'.join(report.lines()))
            self.assertEqual(lines.count('guide-03.dat'), 1)
            for value in (original.sha256, original.name, 'fictional paragraph', 'not public', 'public',
                          'ignored.dat', 'unchanged-length.dat', self.index.name):
                self.assertNotIn(value, lines)
            with patch('tools.yachiyo_audit.shutil.which', return_value=None), self.assertRaises(StoreError):
                source_copies(self.root, materials)

    @unittest.skipUnless(shutil.which('git'), 'Needs local Git')
    def test_history_is_offline_and_remembers_removed_paths_across_local_refs(self):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        name = self.index.relative_to(self.root).as_posix()
        old = 'docs/nuwa-yachiyo/手记 一.md'
        other = '只在另一版.epub'
        git = shutil.which('git')

        def run(*args):
            return subprocess.check_output([git, '-c', 'user.name=Local test', '-c', 'user.email=test@example.invalid',
                                            *args], cwd=self.root, stderr=subprocess.PIPE).decode().strip()

        with patch.dict(os.environ, env, clear=True):
            run('init', '--quiet', '--template=')
            self.assertFalse(source_history(self.root).needs_review)
            (self.root / old).parent.mkdir(parents=True)
            (self.root / old).write_bytes(b'local research body')
            run('add', '--', 'assets', old)
            run('commit', '-qm', 'private notes should not be printed')
            run('rm', '-q', '--cached', '--', old)
            run('commit', '-qm', 'remove an old path')
            report = source_history(self.root)
            self.assertEqual(report.current, {name})
            self.assertEqual(report.ancestry, {name, old})
            self.assertFalse(report.remotes)
            (self.root / other).write_bytes(b'other source body')
            run('add', '--', other)
            tree = run('write-tree')
            extra = run('commit-tree', tree, '-p', 'HEAD', '-m', 'unpublished local example')
            run('update-ref', 'refs/tags/other-example', extra)
            run('update-ref', 'refs/remotes/example/trial', extra)
            index = self.root / '.git/index'
            before = index.read_bytes()
            with patch('tools.yachiyo_audit.subprocess.run', wraps=subprocess.run) as git_calls:
                report = source_history(self.root)
            self.assertTrue(report.needs_review)
            self.assertEqual(report.current, {name})
            self.assertEqual(report.ancestry, {name, old})
            self.assertEqual(report.remotes, {name, old, other})
            self.assertEqual(report.branches, {name, old, other})
            self.assertEqual(index.read_bytes(), before)
            for call in git_calls.call_args_list:
                self.assertIn(call.args[0][2], ('rev-parse', 'log', 'ls-tree'))
                self.assertEqual(call.kwargs['env']['GIT_ALLOW_PROTOCOL'], '')
                self.assertEqual(call.kwargs['env']['GIT_NO_LAZY_FETCH'], '1')
            hidden = '\n'.join(report.lines())
            detail = '\n'.join(report.lines(paths=True))
            for path in (old, other, name):
                self.assertNotIn(path, hidden)
                self.assertEqual(detail.count(path), 1)
            self.assertNotIn('private notes', detail)
            self.assertNotIn('source body', detail)
            self.assertNotIn('example/trial', detail)
            self.assertNotIn('yachiyo_knowledge.json', detail)
            self.assertIn('旧版、远程缓存', detail)
            self.assertIn('其他分支或标签、远程缓存', detail)

    def test_source_overlap_check_uses_positions_and_keeps_text_local(self):
        index = dict(scenes=[dict(chapter='甲', turns=[
            dict(paragraph=4, quote='「六字示例对白。」'), dict(paragraph=5, quote='「好呀。」'),
            dict(paragraph=7, quote='「这是测试时特意准备的一段长对白。」')])])
        public = dict(entries=[dict(text='好呀', chat_text='回答里有六字，示例对白。'),
                               dict(recall='六字示例', chat_intro='对白')],
                      perspectives=[dict(outlook='测试时特意准备的一段长对白')],
                      public_notes=[dict(text='六字示例对白')])
        self.assertEqual(list(dialogue_matches(index, public)), [
            ('entries', 1, 'chat_text', '甲', 4), ('public_notes', 1, 'text', '甲', 4),
            ('perspectives', 1, 'outlook', '甲', 7)])
        with self.assertRaises(StoreError):
            list(dialogue_matches({}, public))

    def test_overlap_in_new_cues_topics_and_nested_fields_is_reported_without_their_content(self):
        quote = '长句测试时特意准备的虚构对白'
        index = dict(scenes=[dict(chapter='甲', turns=[dict(paragraph=8, quote=quote),
                                                      dict(paragraph=9, quote='ABCDEF')])])
        public = dict(entries=[dict(text='长句测试时', chat_text='特意准备的虚构对白', locator=quote)],
                      perspectives=[dict(continuation=quote, exclude=quote)],
                      sources={'fake': dict(title=quote)},
                      public_notes=[dict(topics=quote, title='ＡＢＣＤＥＦ')],
                      extra=[{'private-name': [quote]}, {quote: 'other'}])
        matches = list(dialogue_matches(index, public))
        self.assertEqual(len(matches), 8)
        self.assertEqual({m[2] for m in matches if m[0] == 'perspectives'}, {'continuation', 'exclude'})
        self.assertEqual([m[2] for m in matches if m[0] == 'entries'], ['locator'])
        self.assertIn(('public_notes', 1, 'topics', '甲', 8), matches)
        self.assertIn(('public_notes', 1, 'title', '甲', 9), matches)
        self.assertIn(('sources', 1, 'title', '甲', 8), matches)
        self.assertNotIn(quote, str(matches))
        self.assertNotIn('private-name', str(matches))
        self.assertNotIn('extra', str(matches))

    def test_local_only_paths_do_not_include_the_two_release_assets(self):
        for file in ('docs/nuwa-yachiyo/references/research/chat 12/盲评.txt', 'output/yachiyo-astra/cry.png',
                     'assets/ai/new.json', 'assets/ai/private/yachiyo_knowledge.json',
                     'docs/nuwa-yachiyo/STATUS.md', 'docs/nuwa-yachiyo/references/voice.md',
                     'docs/previews/yachiyo-happy.png', 'docs/prototypes/yachiyo-3d/vendor/LICENSE-three.txt',
                     'docs/YACHIYO_GUIDEBOOK_NOTES.md', 'docs/YACHIYO_PERSONA_VALIDATION.md',
                     'assets/private-notes/voice.txt', 'assets/unreviewed.png', 'ASSETS/ARCHIVE.CSV',
                     'assets/yachiyo_pet/other.png', 'assets/ai/YACHIYO_BASELINE.json', r'docs\nuwa-yachiyo\review.md',
                     'local/library.db-wal', 'notes/yachiyo-memory.db', 'out/workspace.dat',
                     'docs/YACHIYO_NOVEL_EXCERPTS.json', 'backup/小说.EPUB', 'public-writing.dat'):
            self.assertTrue(local_source(file), file)
        for file in ('app/ai_author.py', 'docs/YACHIYO_MEMORY.md', 'tests/test_ai_inventory.py',
                     'docs/YACHIYO_2D.md', 'docs/YACHIYO_BACKGROUND_SOURCES.md', 'assets/icon.ico',
                     'assets/release_notes.txt',
                     *('assets/ai/' + n for n in PUBLIC_AI_FILES)):
            self.assertFalse(local_source(file), file)

    @unittest.skipUnless(shutil.which('git'), 'Needs local Git')
    def test_new_assets_stay_local_until_approved_in_both_lists(self):
        rules = Path(__file__).resolve().parents[1] / '.gitignore'
        shutil.copyfile(rules, self.root / '.gitignore')
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        git = shutil.which('git')
        subprocess.run([git, 'init', '-q', '--template='], cwd=self.root, env=env, check=True)
        private = ('assets/试聊记录.txt', 'assets/copy.png', 'assets/old/icon.svg',
                   'assets/emotes/draft.png', 'assets/ai/new.json', 'assets/ai/old/yachiyo_baseline.json')
        public = tuple('assets/' + f for f in PUBLIC_UI_FILES) + tuple('assets/ai/' + f for f in PUBLIC_AI_FILES)
        data = '\0'.join(private + public).encode('utf-8') + b'\0'
        ignored = subprocess.check_output([git, 'check-ignore', '--no-index', '-z', '--stdin'],
                                          input=data, env=env, cwd=self.root)
        self.assertEqual(set(ignored.decode().strip('\0').split('\0')), set(private))
        self.assertTrue(all(local_source(p) == (p in private) for p in private + public))

    @unittest.skipUnless(shutil.which('git'), 'Needs local Git')
    def test_ignored_tracked_staged_and_untracked_without_changing_the_index(self):
        git = shutil.which('git')
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        with patch.dict(os.environ, env, clear=True):
            def run(*args):
                subprocess.run([git, *args], cwd=self.root, check=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            run('init', '--quiet', '--template=')
            (self.root / '.gitignore').write_text('/assets/ai/*.json\n', encoding='utf-8')
            self.assertFalse(inventory(self.root, source_files(self.root), ()).unignored)
            path = self.index.relative_to(self.root).as_posix()
            run('add', '--force', '--', path)
            self.index.write_bytes(b'changed only in this folder')
            loose = '未归档 文件.epub'
            (self.root / loose).write_bytes(b'not in manifest')
            index = self.root / '.git/index'
            original = index.read_bytes()
            report = inventory(self.root, source_files(self.root), ())
            self.assertEqual(original, index.read_bytes())
            self.assertEqual(report.tracked, {path})
            self.assertEqual(report.staged, {path})
            self.assertEqual(report.modified, {path})
            self.assertEqual(report.unignored, {loose})
            self.assertFalse(report.unprotected)
            self.assertFalse(report.removed)
            self.assertTrue(report.needs_review)
            self.assertEqual(report.unlisted, {loose})
            self.assertNotIn(loose, report.manifest)
            self.assertNotIn(loose, '\n'.join(report.lines()))
            self.assertIn(loose, '\n'.join(report.lines(paths=True)))
            self.assertNotIn('changed only', '\n'.join(report.lines(paths=True)))
            self.assertEqual(self.index.read_bytes(), b'changed only in this folder')

    @unittest.skipUnless(shutil.which('git'), 'Needs local Git')
    def test_staged_removal_requires_ignored_local_original_and_archived_contents(self):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        name = self.index.relative_to(self.root).as_posix()
        materials = [SimpleNamespace(name=p.name, category=g, size=p.stat().st_size,
                                     sha256=sha256(p.read_bytes()).hexdigest()) for p, g in source_files(self.root)]

        def inspect():
            return inventory(self.root, source_files(self.root), materials)

        def run(*args):
            subprocess.run([shutil.which('git'), *args], cwd=self.root, check=True, capture_output=True)

        with patch.dict(os.environ, env, clear=True):
            run('init', '--quiet', '--template=')
            run('add', '--', name)
            run('-c', 'user.name=Local test', '-c', 'user.email=test@example.invalid',
                'commit', '-q', '-m', 'disposable test repository')
            self.assertEqual(inspect().unprotected, {name})
            run('rm', '--cached', '--quiet', '--', name)
            (self.root / '.gitignore').write_text('/assets/ai/*\n/docs/nuwa-yachiyo/\n', encoding='utf-8')
            index = self.root / '.git/index'
            before = index.read_bytes()
            report = inspect()
            self.assertEqual(report.removed, {name})
            self.assertFalse(report.unprotected | report.tracked | report.staged)
            self.assertFalse(report.needs_review)
            self.assertEqual(self.index.read_bytes(), b'not public')
            other = self.root / 'docs/nuwa-yachiyo/new.md'
            other.parent.mkdir(parents=True)
            other.write_text('unlisted material')
            self.assertEqual(inspect().unlisted, {'docs/nuwa-yachiyo/new.md'})
            self.index.write_bytes(b'different version')
            self.assertEqual(inspect().missing, {name})
            self.assertEqual(before, index.read_bytes())
