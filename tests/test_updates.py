"""Release selection and file-level update checks."""
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile

from app.updates import find_update


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("make_delta", ROOT / "packaging/make_delta.py")
make_delta = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_delta)


def release(tag, assets):
    base = "https://github.com/hxxztch/WatchingTogether/releases"
    return {"tag_name": tag, "html_url": base + "/tag/" + tag,
            "assets": [{"name": name, "browser_download_url": base + "/download/" + tag + "/" + name,
                        "digest": "sha256:" + "0" * 64} for name in assets]}


class UpdateTests(unittest.TestCase):
    def test_selects_latest_beta_with_matching_delta(self):
        releases = [
            release('repair-beta0.1.4', ['beta0.1.4-更新修复助手.zip']),
            release("server1.2.0", ["server1.2.0.zip"]),
            release("beta0.1.1", ["beta0.1.1.zip", "beta0.1.0-to-beta0.1.1.delta.zip"]),
            release("beta0.1.2", ["beta0.1.2.zip", "beta0.1.0-to-beta0.1.2.delta.zip",
                                    "beta0.1.0-to-beta0.1.2.delta.json"]),
            release("v1.4.0", ["v1.4.0.zip"]),
        ]
        selected = find_update(releases, "beta0.1.0")
        self.assertEqual(selected.tag, "beta0.1.2")
        self.assertEqual(selected.delta_name, "beta0.1.0-to-beta0.1.2.delta.zip")
        self.assertTrue(selected.manifest_url.endswith(".delta.json"))
        self.assertIsNone(find_update(releases, "beta0.1.2"))

    def test_delta_lists_only_changed_and_deleted_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old_zip = root / "old.zip"
            new_zip = root / "new.zip"
            delta_zip = root / "beta0.1.0-to-beta0.1.1.delta.zip"
            with zipfile.ZipFile(old_zip, "w") as archive:
                archive.writestr("client-beta0.1.0/same.txt", "same")
                archive.writestr("client-beta0.1.0/change.txt", "old")
                archive.writestr("client-beta0.1.0/remove.txt", "remove")
            with zipfile.ZipFile(new_zip, "w") as archive:
                archive.writestr("client-beta0.1.1/same.txt", "same")
                archive.writestr("client-beta0.1.1/change.txt", "new")
                archive.writestr("client-beta0.1.1/add.txt", "add")
            manifest = make_delta.create_delta(old_zip, new_zip, "beta0.1.0", "beta0.1.1", delta_zip)
            self.assertEqual([item["path"] for item in manifest["files"]], ["add.txt", "change.txt"])
            self.assertEqual([item["path"] for item in manifest["removed"]], ["remove.txt"])
            with zipfile.ZipFile(delta_zip) as archive:
                self.assertEqual(set(archive.namelist()),
                                 {"manifest.json", "files/add.txt", "files/change.txt"})
            self.assertEqual(json.loads(delta_zip.with_suffix(".json").read_text(encoding="utf-8")), manifest)
            if os.name == "nt":
                install = root / "installed"
                install.mkdir()
                (install / "same.txt").write_text("same")
                (install / "change.txt").write_text("old")
                (install / "remove.txt").write_text("remove")
                (install / 'stickers').mkdir()
                (install / 'stickers/custom.png').write_bytes(b'personal image')
                personal_config = b'{"nickname":"User","bili_cookie":"test-only","update_source":"gitee"}'
                (install / 'config.json').write_bytes(personal_config)
                result = subprocess.run([
                    "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(ROOT / "packaging/apply_update.ps1"), "-InstallDir", str(install),
                    "-DeltaZip", str(delta_zip), "-FromVersion", "beta0.1.0",
                    "-ToVersion", "beta0.1.1", "-NoRestart",
                ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((install / "change.txt").read_text(), "new")
                self.assertEqual((install / "add.txt").read_text(), "add")
                self.assertFalse((install / "remove.txt").exists())
                self.assertEqual((install / "same.txt").read_text(), "same")
                self.assertEqual((install / 'stickers/custom.png').read_bytes(), b'personal image')
                self.assertEqual((install / 'config.json').read_bytes(), personal_config)
                tampered = root / "tampered"
                tampered.mkdir()
                (tampered / "change.txt").write_text("user edit")
                (tampered / "remove.txt").write_text("remove")
                rejected = subprocess.run([
                    "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(ROOT / "packaging/apply_update.ps1"), "-InstallDir", str(tampered),
                    "-DeltaZip", str(delta_zip), "-FromVersion", "beta0.1.0",
                    "-ToVersion", "beta0.1.1", "-NoRestart",
                ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
                self.assertNotEqual(rejected.returncode, 0)
                self.assertEqual((tampered / "change.txt").read_text(), "user edit")
                self.assertFalse((tampered / "add.txt").exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows updater process waiting')
    def test_waits_for_client_exit_before_replacing_files(self):
        self._check_process_wait('delayed')

    @unittest.skipUnless(os.name == 'nt', 'Windows updater process waiting')
    def test_already_exited_client_does_not_block_install(self):
        self._check_process_wait('gone')

    @unittest.skipUnless(os.name == 'nt', 'Windows updater process waiting')
    def test_wait_timeout_keeps_client_and_configuration_untouched(self):
        self._check_process_wait('timeout')

    @unittest.skipUnless(os.name == 'nt', 'Windows updater startup confirmation')
    def test_download_cleanup_requires_matching_digest_and_startup(self):
        with tempfile.TemporaryDirectory(prefix='wt-updater-cleanup-') as temporary:
            root = Path(temporary)
            stub = root / 'client.exe'
            compile_stub = root / 'compile.ps1'
            compile_stub.write_text("""param([string]$Output)
$ErrorActionPreference = 'Stop'
Add-Type -OutputAssembly $Output -OutputType WindowsApplication -TypeDefinition @'
using System;
using System.IO;
using System.Diagnostics;
using System.Threading;
public static class UpdatedClient {
    public static void Main() {
        if (Environment.GetEnvironmentVariable("WT_TEST_REPLY") == "hang") {
            Thread.Sleep(22000);
            return;
        }
        if (Environment.GetEnvironmentVariable("WT_TEST_REPLY") == "yes") {
            File.WriteAllText(Environment.GetEnvironmentVariable("WATCHING_TOGETHER_UPDATE_READY"),
                Process.GetCurrentProcess().Id + " beta0.1.4");
            Thread.Sleep(1800);
        }
    }
}
'@
""", encoding='utf-8')
            ps = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File']
            args = {'capture_output': True, 'timeout': 25, 'creationflags': subprocess.CREATE_NO_WINDOW}
            built = subprocess.run(ps + [str(compile_stub), str(stub)], **args)
            self.assertEqual(built.returncode, 0, built.stderr)
            old_zip, new_zip = root / 'old.zip', root / 'new.zip'
            for path, data in ((old_zip, b'old'), (new_zip, b'new')):
                with zipfile.ZipFile(path, 'w') as archive:
                    archive.writestr('client/change.txt', data)
                    if path == new_zip:
                        archive.write(stub, 'client/超时空会夜机beta0.1.4.exe')
            managed = root / 'WatchingTogether'
            managed.mkdir()
            original = managed / 'beta0.1.4.zip'
            unrelated = managed / 'beta0.1.2.zip'
            unrelated.write_bytes(b'keep')
            delta = managed / 'beta0.1.3-to-beta0.1.4.delta.zip'
            original.write_bytes(new_zip.read_bytes())
            make_delta.create_delta(old_zip, new_zip, 'beta0.1.3', 'beta0.1.4', delta)
            delta_bytes = delta.read_bytes()
            staging = root / 'portable.delta.zip'
            staging.write_bytes(delta_bytes)
            for index, (download, reply, correct, remove) in enumerate((
                    (original, 'no', True, False),
                    (original, 'yes', False, False),
                    (original, 'yes', True, True),
                    (delta, 'yes', True, True),
                    (original, 'hang', True, False),
            )):
                with self.subTest(reply=reply, correct=correct, download=download.name):
                    install = root / ('install' + str(index))
                    install.mkdir()
                    (install / 'change.txt').write_bytes(b'old')
                    if not download.exists():
                        download.write_bytes(new_zip.read_bytes())
                    digest = hashlib.sha256(download.read_bytes()).hexdigest() if correct else '0' * 64
                    result = subprocess.run(ps + [str(ROOT / 'packaging/apply_update.ps1'),
                        '-InstallDir', str(install), '-DeltaZip', str(delta if download == delta else staging),
                        '-FromVersion', 'beta0.1.3', '-ToVersion', 'beta0.1.4',
                        '-DownloadedZip', str(download), '-DownloadedDigest', 'sha256:' + digest],
                        env=dict(os.environ, WT_TEST_REPLY=reply, TEMP=str(root), TMP=str(root)), **args)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual((install / 'change.txt').read_bytes(), b'old' if reply == 'no' else b'new')
                    if reply == 'no':
                        self.assertFalse((install / '超时空会夜机beta0.1.4.exe').exists())
                    recovery = [install / '.wt-update'] if (install / '.wt-update').exists() else []
                    if reply == 'hang':
                        self.assertEqual(len(recovery), 1)
                        self.assertEqual((recovery[0] / 'backup/change.txt').read_bytes(), b'old')
                        self.assertTrue((recovery[0] / 'manifest.json').exists())
                    else:
                        self.assertFalse(recovery)
                    self.assertEqual(download.exists(), not remove)
                    self.assertEqual(unrelated.read_bytes(), b'keep')
                    if reply in ('yes', 'hang'):
                        # Let the short confirmation fixture release its EXE on Windows.
                        time.sleep(2)

    @unittest.skipUnless(os.name == 'nt', 'Windows repair updater')
    def test_repair_helper_rejects_unverified_zip_before_changing_files(self):
        with tempfile.TemporaryDirectory(prefix='wt-repair-reject-') as temporary:
            root = Path(temporary)
            exe = root / '超时空会夜机beta0.1.2.exe'
            exe.write_bytes(b'original-exe-sentinel')
            personal = root / 'config.json'
            personal.write_bytes(b'{"nickname":"keep-me"}')
            delta = root / 'untrusted.delta.zip'
            delta.write_bytes(b'not-a-published-delta')
            result = subprocess.run(['powershell.exe', '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass',
                '-File', str(ROOT / 'packaging/repair_update.ps1'), '-ClientExe', str(exe),
                '-DeltaZip', str(delta), '-NoRestart'], capture_output=True, text=True,
                encoding='utf-8', errors='replace', timeout=15)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('SHA256', result.stderr)
            self.assertEqual(exe.read_bytes(), b'original-exe-sentinel')
            self.assertEqual(personal.read_bytes(), b'{"nickname":"keep-me"}')
            self.assertFalse((root / 'crash.log').exists())

    def _check_process_wait(self, mode):
        with tempfile.TemporaryDirectory(prefix='wt-updater-wait-') as temporary:
            root = Path(temporary)
            old_zip, new_zip, delta = root / 'old.zip', root / 'new.zip', root / 'delta.zip'
            for path, value in ((old_zip, b'old'), (new_zip, b'new')):
                with zipfile.ZipFile(path, 'w') as archive:
                    archive.writestr('client/change.txt', value)
            make_delta.create_delta(old_zip, new_zip, 'beta0.1.3', 'beta0.1.4', delta)
            install = root / 'installed'
            install.mkdir()
            (install / 'change.txt').write_bytes(b'old')
            configuration = b'{"nickname":"preserved","bili_cookie":"test-only"}'
            (install / 'config.json').write_bytes(configuration)
            client = None
            target_pid = 2147483647  # Deliberately nonexistent Windows PID.
            try:
                if mode != 'gone':
                    child_code = 'import time; time.sleep(30)'
                    if mode == 'delayed':
                        # Signal via the updater log so a slow Windows runner
                        # cannot let the test process exit before waiting starts.
                        child_code = (
                            'import pathlib, sys, time\n'
                            'log = pathlib.Path(sys.argv[1])\n'
                            'end = time.monotonic() + 12\n'
                            'while not log.exists() or "waiting for client" not in log.read_text(encoding="utf-8"):\n'
                            '    if time.monotonic() > end: sys.exit(2)\n'
                            '    time.sleep(.02)\n'
                            'time.sleep(.3)\n')
                    client = subprocess.Popen([getattr(sys, '_base_executable', sys.executable),
                        '-c', child_code, str(install / 'crash.log')],
                        creationflags=subprocess.CREATE_NO_WINDOW)
                    target_pid = client.pid
                started = time.monotonic()
                result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                    '-File', str(ROOT / 'packaging/apply_update.ps1'), '-InstallDir', str(install),
                    '-DeltaZip', str(delta), '-FromVersion', 'beta0.1.3', '-ToVersion', 'beta0.1.4',
                    '-TargetProcessId', str(target_pid), '-ExitWaitSeconds', '1' if mode == 'timeout' else '5',
                    '-NoRestart'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=15)
                log = (install / 'crash.log').read_text(encoding='utf-8')
                self.assertEqual((install / 'config.json').read_bytes(), configuration)
                if mode == 'timeout':
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIsNone(client.poll(), 'Updater must never kill the client')
                    self.assertEqual((install / 'change.txt').read_bytes(), b'old')
                    self.assertIn('phase=waiting_for_exit', log)
                    self.assertIn('Client exit timed out', log)
                    self.assertNotIn('manifest verified', log)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual((install / 'change.txt').read_bytes(), b'new')
                    self.assertIn('client exit confirmed' if mode == 'delayed' else 'client already exited', log)
                    if client:
                        self.assertIsNotNone(client.poll())
                        self.assertGreater(time.monotonic() - started, .2)
            finally:
                if client:
                    if client.poll() is None:
                        client.terminate()
                    client.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
