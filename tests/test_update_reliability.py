import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from app.download_resume import resume_state
from app.full_update import INVENTORY, prepare_full_update
from app.updates import DownloadPart

ROOT = Path(__file__).resolve().parents[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


class UpdateReliabilityTests(unittest.TestCase):
    def test_resume_rehashes_existing_data_and_restarts_corrupt_part(self):
        chunks = [b'first part', b'second part']
        parts = [DownloadPart('unused', 'sha256:' + digest(data), len(data)) for data in chunks]
        with tempfile.TemporaryDirectory() as folder:
            partial = Path(folder) / 'download.part'
            partial.write_bytes(chunks[0] + chunks[1][:4])
            state = resume_state(partial, parts)
            self.assertEqual((state['index'], state['count']), (1, 4))
            self.assertEqual(state['total'].hexdigest(), digest(partial.read_bytes()))
            partial.write_bytes(chunks[0] + b'X' * len(chunks[1]))
            state = resume_state(partial, parts)
            self.assertEqual((state['index'], state['count']), (1, 0))
            self.assertEqual(state['total'].hexdigest(), digest(chunks[0]))

    def test_full_repair_preserves_unknown_files_with_missing_or_bad_inventory(self):
        for old in (None, b'broken', b'{"version":"wrong","files":["personal.txt"]}'):
            with self.subTest(old=old), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                install = root / 'install'
                (install / '_internal').mkdir(parents=True)
                if old:
                    (install / INVENTORY).write_bytes(old)
                personal = install / 'personal.txt'
                personal.write_bytes(b'keep')
                package = root / 'full.zip'
                with zipfile.ZipFile(package, 'w') as archive:
                    archive.writestr('app/' + INVENTORY, json.dumps({
                        'version': 'test0.1.11', 'files': [INVENTORY, 'client.exe']}))
                    archive.writestr('app/client.exe', b'new')
                output = root / 'delta.zip'
                prepare_full_update(package, install, 'test0.1.10', 'test0.1.11',
                                    'sha256:' + digest(package.read_bytes()), output)
                with zipfile.ZipFile(output) as archive:
                    manifest = json.loads(archive.read('manifest.json'))
                self.assertEqual(manifest['removed'], [])
                self.assertEqual(personal.read_bytes(), b'keep')

    @unittest.skipUnless(os.name == 'nt', 'Windows updater recovery')
    def test_accept_current_only_cleans_a_matching_installed_version(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            recovery = root / '.wt-update'
            recovery.mkdir()
            (root / 'new.dll').write_bytes(b'new')
            (recovery / 'state.json').write_text(json.dumps({
                'schema': 1, 'from_version': 'test0.1.9', 'to_version': 'test0.1.10',
                'phase': 'installed'}), encoding='utf-8')
            for version in ('test0.1.9', 'test0.1.10'):
                result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                    '-File', str(ROOT / 'packaging/apply_update.ps1'), '-InstallDir', str(root),
                    '-AcceptCurrent', '-ToVersion', version, '-NoRestart'], capture_output=True, timeout=20)
                self.assertEqual(result.returncode == 0, version == 'test0.1.10', result.stderr)
                self.assertEqual(recovery.exists(), version != 'test0.1.10')
                self.assertEqual((root / 'new.dll').read_bytes(), b'new')

    @unittest.skipUnless(os.name == 'nt', 'Windows updater recovery')
    def test_persistent_recovery_after_interruption_and_bad_backup(self):
        for corrupt in (False, True):
            with self.subTest(corrupt=corrupt), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                recovery = root / '.wt-update'
                (recovery / 'backup').mkdir(parents=True)
                (root / 'changed.dll').write_bytes(b'new')
                (root / 'added.dll').write_bytes(b'added')
                (root / 'config.json').write_bytes(b'personal')
                (recovery / 'backup/changed.dll').write_bytes(b'bad' if corrupt else b'old')
                (recovery / 'backup/removed.dll').write_bytes(b'removed')
                manifest = {'schema': 1, 'from_version': 'test0.1.9', 'to_version': 'test0.1.10',
                            'files': [{'path': 'changed.dll', 'old_sha256': digest(b'old')},
                                      {'path': 'added.dll', 'old_sha256': None}],
                            'removed': [{'path': 'removed.dll', 'old_sha256': digest(b'removed')}]}
                (recovery / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
                (recovery / 'state.json').write_text(json.dumps({
                    'schema': 1, 'from_version': 'test0.1.9', 'to_version': 'test0.1.10',
                    'phase': 'installing'}), encoding='utf-8')
                result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                    '-File', str(ROOT / 'packaging/apply_update.ps1'), '-InstallDir', str(root),
                    '-Recover', '-NoRestart'], capture_output=True, timeout=20)
                self.assertEqual(result.returncode == 0, not corrupt, result.stderr)
                self.assertEqual((root / 'changed.dll').read_bytes(), b'new' if corrupt else b'old')
                self.assertEqual((root / 'added.dll').exists(), corrupt)
                self.assertEqual(recovery.exists(), corrupt)
                self.assertEqual((root / 'config.json').read_bytes(), b'personal')
