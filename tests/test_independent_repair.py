import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'packaging/repair_core.ps1'


def quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def run_ps(root, body):
    script = root / 'test.ps1'
    script.write_text("$ErrorActionPreference = 'Stop'\n. " + quote(CORE) + '\n' + body,
                      encoding='utf-8-sig')
    return subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                           '-File', str(script)], capture_output=True, timeout=90)


@unittest.skipUnless(os.name == 'nt', 'Windows repair helper')
class IndependentRepairTests(unittest.TestCase):
    def test_missing_exe_version_from_inventory_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '_internal').mkdir()
            (root / '_internal/package-files.json').write_text('{"version":"test9.0.0"}')
            result = run_ps(root, "if ((Get-RepairInstalledVersion " + quote(root) + ") -ne 'test9.0.0') { throw 'inventory' }")
            self.assertEqual(result.returncode, 0, result.stderr)
            (root / '.wt-update').mkdir()
            (root / '.wt-update/state.json').write_text('{"from_version":"test8.0.0"}')
            result = run_ps(root, "if ((Get-RepairInstalledVersion " + quote(root) + ") -ne 'test8.0.0') { throw 'recovery' }")
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_installer_rechecks_running_clients_without_target_pid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sentinel = root / 'client.exe'; sentinel.write_bytes(b'unchanged')
            body = 'function Get-Process { [pscustomobject]@{Path=' + quote(sentinel) + '} }\n'
            body += '& ' + quote(ROOT / 'packaging/apply_update.ps1')
            body += ' -InstallDir ' + quote(root) + ' -FromVersion test8.0.0 -ToVersion test9.0.0 -NoRestart'
            result = run_ps(root, body)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(sentinel.read_bytes(), b'unchanged')
            self.assertFalse((root / '.wt-update').exists())
            self.assertIn('Close all clients', (root / 'crash.log').read_text(encoding='utf-8-sig'))

    def test_exe_handoff_releases_its_own_file_and_preserves_arguments(self):
        spec = importlib.util.spec_from_file_location('handoff_builder', ROOT / 'packaging/build_current_repair.py')
        builder = importlib.util.module_from_spec(spec); spec.loader.exec_module(builder)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sources = root / 'sources'; sources.mkdir()
            (sources / 'repair_launcher.cs').write_bytes((ROOT / 'packaging/repair_launcher.cs').read_bytes())
            (sources / 'repair_core.ps1').write_text('', encoding='utf-8-sig')
            (sources / 'apply_update.ps1').write_text('', encoding='utf-8-sig')
            (sources / 'repair_current.ps1').write_text(r'''
param([int]$LauncherProcessId, [string]$ClientExe)
$ErrorActionPreference = 'Stop'
$parent = Get-Process -Id $LauncherProcessId -ErrorAction SilentlyContinue
if ($parent -and -not $parent.WaitForExit(10000)) { throw 'Launcher did not exit' }
$exe = Join-Path (Split-Path $ClientExe) '更新修复助手.exe'
[IO.File]::WriteAllText($exe, 'replaced')
[IO.File]::WriteAllText(($ClientExe + '.done'), $ClientExe)
foreach ($name in @('repair_current.ps1','repair_core.ps1','apply_update.ps1')) {
    Remove-Item -LiteralPath (Join-Path $PSScriptRoot $name)
}
Set-Location ([IO.Path]::GetTempPath())
Remove-Item -LiteralPath $PSScriptRoot
''', encoding='utf-8-sig')
            with patch.object(builder, 'ROOT', sources):
                binary = builder.executable()
            install = root / "Chinese 中文 space & ' path"; install.mkdir()
            executable = install / '更新修复助手.exe'; executable.write_bytes(binary)
            client = install / '超时空会夜机test9.0.0.exe'; client.write_bytes(b'client')
            subprocess.run([str(executable), '-ClientExe', str(client)], check=True, timeout=10)
            marker = Path(str(client) + '.done')
            deadline = time.monotonic() + 15
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(.1)
            self.assertTrue(marker.exists(), 'Independent worker did not complete')
            self.assertEqual(marker.read_text(encoding='utf-8-sig'), str(client))
            self.assertEqual(executable.read_text(), 'replaced')

    def test_windows_powershell_feed_arrays_are_flat(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_ps(Path(tmp), r'''
function Open-RepairResponse($url, $offset) {
    $response = [pscustomobject]@{}
    $response | Add-Member ScriptMethod GetResponseStream {
        $bytes = [Text.Encoding]::UTF8.GetBytes('[{"tag_name":"test9.0.0"},{"tag_name":"beta8.0.0"}]')
        return New-Object IO.MemoryStream(,$bytes)
    }
    $response | Add-Member ScriptMethod Dispose {}
    return $response
}
$items = @(Read-RepairJson 'https://example.invalid')
if ($items.Count -ne 2 -or $items[0].tag_name -ne 'test9.0.0') { throw 'Nested feed array' }
$items = @(Get-RepairReleases)
if ($items.Count -ne 4) { throw 'Nested merged feed array' }
''')
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_future_versions_and_channel_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            releases = []
            for tag in ['test9.0.0', 'test9.1.0', 'beta8.0.0', 'beta8.0.2', 'test99.0.0']:
                releases.append({'tag_name': tag, 'draft': tag == 'test99.0.0', 'assets': [{
                    'name': tag + '.zip', 'size': 10, 'digest': 'sha256:' + 'a' * 64,
                    'browser_download_url': 'https://github.com/hxxztch/WatchingTogether/releases/download/' + tag + '/' + tag + '.zip'}]})
            feed = root / 'feed.json'
            feed.write_text(json.dumps(releases), encoding='utf-8')
            result = run_ps(root, '$r = Get-Content -Raw ' + quote(feed) + r''' | ConvertFrom-Json
if ((Select-RepairRelease $r 'test').tag -ne 'test9.1.0') { throw 'test selection' }
if ((Select-RepairRelease $r 'stable').tag -ne 'beta8.0.2') { throw 'stable selection' }
if ((Select-RepairRelease $r 'test' 'test9.0.0').tag -ne 'test9.0.0') { throw 'explicit selection' }
''')
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_future_full_package_repairs_without_old_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); install = root / 'install'; install.mkdir()
            old = '超时空会夜机test0.1.10.exe'
            (install / old).write_bytes(b'broken old exe')
            (install / 'config.json').write_bytes(b'personal config')
            (install / 'notes.txt').write_bytes(b'personal notes')
            (install / 'stickers').mkdir(); (install / 'stickers/a.gif').write_bytes(b'personal sticker')
            files = {'超时空会夜机test9.0.0.exe': b'future exe',
                     'update-repair/repair_core.ps1': b'future helper', '_internal/runtime.dll': b'future runtime'}
            files['_internal/package-files.json'] = json.dumps({'version': 'test9.0.0',
                'files': sorted([*files, '_internal/package-files.json'])}).encode()
            package = root / 'future.zip'
            with zipfile.ZipFile(package, 'w') as archive:
                for name, data in files.items(): archive.writestr('client/' + name, data)
            delta = root / 'prepared.zip'
            digest = 'sha256:' + hashlib.sha256(package.read_bytes()).hexdigest()
            result = run_ps(root, 'Convert-RepairFullPackage ' + ' '.join(map(quote,
                [package, install, 'test0.1.10', 'test9.0.0', digest, delta])))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                '-File', str(ROOT / 'packaging/apply_update.ps1'), '-InstallDir', str(install),
                '-FromVersion', 'test0.1.10', '-ToVersion', 'test9.0.0', '-DeltaZip', str(delta),
                '-NoRestart'], capture_output=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for name, data in files.items(): self.assertEqual((install / name).read_bytes(), data)
            self.assertFalse((install / old).exists())
            self.assertEqual((install / 'config.json').read_bytes(), b'personal config')
            self.assertEqual((install / 'notes.txt').read_bytes(), b'personal notes')
            self.assertEqual((install / 'stickers/a.gif').read_bytes(), b'personal sticker')

    def test_untrusted_paths_and_wrong_hash_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in ['../outside', 'config.json', 'stickers/a.gif', '.wt-update/state.json', 'a/../b', 'a/NUL.txt']:
                result = run_ps(root, 'Assert-RepairPath ' + quote(path))
                self.assertNotEqual(result.returncode, 0, path)
            package = root / 'bad.zip'; package.write_bytes(b'not authentic')
            result = run_ps(root, 'Convert-RepairFullPackage ' + ' '.join(map(quote,
                [package, root, 'test0.1.10', 'test9.0.0', 'sha256:' + 'a' * 64, root / 'out.zip'])))
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((root / 'out.zip').exists())

    def test_bundled_and_standalone_helpers_are_identical(self):
        spec = importlib.util.spec_from_file_location('repair_builder', ROOT / 'packaging/build_current_repair.py')
        builder = importlib.util.module_from_spec(spec); spec.loader.exec_module(builder)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); package = root / 'client'
            builder.install_into(package)
            with zipfile.ZipFile(builder.build(root / 'output')) as archive:
                self.assertIn('更新修复助手.exe', archive.namelist())
                self.assertTrue(archive.read('更新修复助手.exe').startswith(b'MZ'))
                for name in archive.namelist():
                    self.assertEqual(archive.read(name), (package / name).read_bytes())
                self.assertFalse(any(name.endswith(('.cmd', '.ps1')) for name in archive.namelist()))


if __name__ == '__main__':
    unittest.main()
