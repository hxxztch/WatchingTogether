"""The same interrupted installation is inspected by the client and both Windows helpers."""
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

from app.update_recovery import inspect_recovery, launch_helper
from app.update_workers import FullUpdateWorker


ROOT = Path(__file__).resolve().parents[1]
OLD, NEW = "beta1.0.0", "beta1.0.1"
VERSIONS = {"schema": 1, "from_version": OLD, "to_version": NEW}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def record(folder, phase):
    (folder / "state.json").write_text(json.dumps(dict(VERSIONS, phase=phase)), encoding="utf-8-sig")


def manifest():
    return dict(VERSIONS, files=[{"path": "app.dll", "old_sha256": digest(b"old"),
                                  "sha256": digest(b"new")}], removed=[])


class RecoveryInspection(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.recovery = self.root / ".wt-update"
        self.recovery.mkdir()

    def test_empty_or_early_preparation_is_reusable_but_never_deleted_on_read(self):
        self.assertFalse(inspect_recovery(self.root, OLD).blocked)
        (self.recovery / "stage").mkdir()
        (self.recovery / "backup").mkdir()
        self.assertFalse(inspect_recovery(self.root, OLD).blocked)
        record(self.recovery, "preparing")
        self.assertFalse(inspect_recovery(self.root, OLD).blocked)
        self.assertTrue(inspect_recovery(self.root, NEW).blocked)
        (self.recovery / "backup/app.dll").write_bytes(b"backup")
        self.assertEqual(inspect_recovery(self.root, OLD).kind, "prepared")
        self.assertEqual((self.recovery / "backup/app.dll").read_bytes(), b"backup")

    def test_unknown_content_and_invalid_state_are_preserved(self):
        for content in ["[", "null", "{}", "[]", '{"schema":1,"phase":"installed"}']:
            (self.recovery / "state.json").write_text(content)
            status = inspect_recovery(self.root, OLD)
            self.assertTrue(status.blocked)
            self.assertFalse(status.restore or status.keep)
            self.assertNotIn("recover.cmd", status.message)
        record(self.recovery, "preparing")
        (self.recovery / "other.dat").write_bytes(b"keep")
        self.assertEqual(inspect_recovery(self.root, OLD).kind, "incomplete")

    def test_unconfirmed_restart_needs_matching_metadata_and_version(self):
        record(self.recovery, "installed")
        self.assertEqual(inspect_recovery(self.root, NEW).kind, "incomplete")
        (self.recovery / "manifest.json").write_text(json.dumps(manifest()))
        self.assertEqual(inspect_recovery(self.root, NEW).kind, "incomplete")
        (self.recovery / "backup").mkdir()
        (self.recovery / "backup/app.dll").write_bytes(b"old")
        state = inspect_recovery(self.root, NEW)
        self.assertTrue(state.keep and state.restore)
        self.assertNotIn("recover.cmd", state.message)
        self.assertFalse(inspect_recovery(self.root, OLD).keep)
        record(self.recovery, "installing")
        self.assertFalse(inspect_recovery(self.root, NEW).keep)

    def test_partial_conflicting_and_ambiguous_manifests_cannot_offer_restore(self):
        record(self.recovery, "installed")
        (self.recovery / "backup").mkdir()
        metadata = self.recovery / "manifest.json"
        metadata.write_text(json.dumps(manifest()))
        self.assertEqual(inspect_recovery(self.root, NEW).kind, "incomplete")
        (self.recovery / "backup/app.dll").write_bytes(b"old")
        for files, removed in [
                ([{"path": "app.dll"}], []),
                ([{"path": "app.dll", "old_sha256": None}], []),
                ([{"path": "app.dll", "old_sha256": "invalid"}], []),
                ([{"path": "config.json", "old_sha256": None}], []),
                ([{"path": "new.dll", "old_sha256": None}, {"path": "NEW.DLL", "old_sha256": None}], []),
                ([], [{"path": "app.dll", "old_sha256": None}])]:
            with self.subTest(files=files, removed=removed):
                metadata.write_text(json.dumps(dict(VERSIONS, files=files, removed=removed)))
                self.assertEqual(inspect_recovery(self.root, NEW).kind, "incomplete")

    def test_stale_lock_is_harmless_and_active_lock_defers_checks(self):
        (self.root / ".wt-update.lock").touch()
        self.assertFalse(inspect_recovery(self.root, OLD).blocked)
        busy = PermissionError()
        busy.winerror = 32
        with patch("app.update_recovery._probe_lock", side_effect=busy):
            self.assertEqual(inspect_recovery(self.root, OLD).kind, "active")

    def test_failed_helper_launch_removes_only_the_private_copy(self):
        with patch("sys._MEIPASS", str(self.root), create=True):
            (self.root / "updater").mkdir()
            source = self.root / "updater/apply_update.ps1"
            source.write_bytes(b"script")
            with patch("app.update_recovery.start_update_helper", side_effect=OSError) as start:
                with self.assertRaises(OSError):
                    launch_helper(self.root, [], recovery=True)
            self.assertFalse(start.call_args.args[1].exists())
            self.assertEqual(source.read_bytes(), b"script")

    def test_worker_temp_creation_failure_does_not_touch_package(self):
        package = self.root / "full.zip"
        package.write_bytes(b"download")
        with patch("app.update_workers.tempfile.mkdtemp", side_effect=PermissionError()):
            worker = FullUpdateWorker(package, self.root, OLD, NEW, "")
            worker.run()
        self.assertTrue(worker.error)
        worker.cleanup()
        self.assertIsNone(worker.directory)
        self.assertEqual(package.read_bytes(), b"download")


@unittest.skipUnless(os.name == "nt", "Windows installer")
class PortableRecovery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "临时 安装"
        self.recovery = self.root / ".wt-update"
        self.recovery.mkdir(parents=True)
        self.library = self.root / "app.dll"
        self.library.write_bytes(b"old")
        self.package = self.root.parent / "delta.zip"
        with zipfile.ZipFile(self.package, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest()))
            archive.writestr("files/app.dll", b"new")

    def run_helper(self, name, *args):
        return subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
            str(ROOT / "packaging" / name), "-InstallDir", str(self.root), *args],
            capture_output=True, timeout=30)

    def install(self):
        return self.run_helper("apply_update.ps1", "-NoRestart", "-FromVersion", OLD, "-ToVersion", NEW,
                               "-DeltaZip", str(self.package))

    def test_updater_appends_diagnostics_while_client_log_is_open(self):
        log = self.root / "crash.log"
        with log.open("a", encoding="utf-8") as client:
            client.write("client started\n")
            client.flush()
            (self.root / "updater").mkdir()
            script = (ROOT / "packaging/apply_update.ps1").read_bytes()
            (self.root / "updater/apply_update.ps1").write_bytes(script)
            args = ["-NoRestart", "-FromVersion", OLD, "-ToVersion", NEW, "-DeltaZip", str(self.package)]
            with patch("sys._MEIPASS", str(self.root), create=True):
                with launch_helper(self.root, args) as process:
                    helper = Path(process.args[process.args.index("-File") + 1]).parent
                    self.assertEqual(process.wait(timeout=30), 0)
                    self.assertFalse(helper.exists())
            client.write("client finished\n")
        text = log.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("client started\n"))
        self.assertIn("updater: start from=", text)
        self.assertIn("updater: files committed", text)
        self.assertIn("updater: finished\n", text)
        self.assertTrue(text.endswith("client finished\n"))

    def test_real_windows_installer_lock_is_active_only_until_release(self):
        script = ("$lock=[IO.File]::Open('.wt-update.lock','OpenOrCreate','ReadWrite','None');"
                  "try { [Console]::WriteLine('locked'); $null=[Console]::ReadLine() }"
                  "finally { $lock.Dispose() }")
        with subprocess.Popen(["powershell.exe", "-NoProfile", "-Command", script],
                              cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            try:
                self.assertEqual(process.stdout.readline().strip(), b"locked")
                self.assertEqual(inspect_recovery(self.root, OLD).kind, "active")
            finally:
                process.communicate(b"done\n", timeout=10)
        self.assertFalse(inspect_recovery(self.root, OLD).blocked)

    def test_empty_and_preparing_without_recover_cmd_can_install(self):
        for kind in ("empty", "preparing"):
            with self.subTest(kind=kind):
                self.library.write_bytes(b"old")
                self.recovery.mkdir(exist_ok=True)
                (self.recovery / "backup").mkdir()
                (self.recovery / "stage").mkdir()
                if kind == "preparing":
                    record(self.recovery, kind)
                probe = self.run_helper("apply_update.ps1", "-InspectRecovery")
                self.assertEqual(probe.stdout.strip(), kind.encode(), probe.stderr)
                self.assertFalse(inspect_recovery(self.root, OLD).blocked)
                result = self.install()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.library.read_bytes(), b"new")
                self.assertFalse(self.recovery.exists())

    def test_no_automatic_overwrite_of_unknown_or_populated_backup(self):
        (self.recovery / "backup").mkdir()
        saved = self.recovery / "backup/app.dll"
        saved.write_bytes(b"unknown")
        for phase in (None, "preparing", "installing"):
            if phase:
                record(self.recovery, phase)
            self.assertTrue(inspect_recovery(self.root, OLD).blocked)
            result = self.install()
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(saved.read_bytes(), b"unknown")
            self.assertEqual(self.library.read_bytes(), b"old")

    def test_recovery_with_an_ambiguous_baseline_leaves_both_copies_intact(self):
        record(self.recovery, "installing")
        (self.recovery / "backup").mkdir()
        saved = self.recovery / "backup/app.dll"
        saved.write_bytes(b"old")
        self.library.write_bytes(b"new")
        for fields in ({}, {"old_sha256": None}, {"old_sha256": ""}):
            with self.subTest(fields=fields):
                data = dict(VERSIONS, files=[dict(path="app.dll", **fields)], removed=[])
                (self.recovery / "manifest.json").write_text(json.dumps(data))
                result = self.run_helper("apply_update.ps1", "-Recover", "-NoRestart")
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(saved.read_bytes(), b"old")
                self.assertEqual(self.library.read_bytes(), b"new")

    def test_packaged_assistant_restores_an_absent_client_and_releases_its_working_directory(self):
        spec = importlib.util.spec_from_file_location("repair_builder", ROOT / "packaging/build_current_repair.py")
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        builder.install_into(self.root)
        record(self.recovery, "installing")
        (self.recovery / "backup").mkdir()
        previous = "超时空会夜机" + OLD + ".exe"
        (self.recovery / "backup" / previous).write_bytes(b"old client")
        data = dict(VERSIONS, files=[], removed=[{"path": previous, "old_sha256": digest(b"old client")}])
        (self.recovery / "manifest.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        (self.root / "config.json").write_bytes(b"keep")
        env = dict(os.environ, TEMP=self.temp.name, TMP=self.temp.name)
        subprocess.run([str(self.root / "更新修复助手.exe"), "-InstallDir", str(self.root),
                        "-Recover", "-NoRestart", "-NonInteractive"], cwd=self.root, env=env,
                       timeout=15, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        deadline = time.monotonic() + 35
        while self.recovery.exists() or any(self.root.parent.glob("wt-repair-*")):
            self.assertLess(time.monotonic(), deadline, "Assistant did not finish recovery and cleanup")
            time.sleep(.1)
        self.assertEqual((self.root / previous).read_bytes(), b"old client")
        self.assertEqual((self.root / "config.json").read_bytes(), b"keep")

    def test_independent_helper_recovers_offline_without_client_or_saved_script(self):
        record(self.recovery, "installing")
        (self.recovery / "backup").mkdir()
        (self.recovery / "backup/app.dll").write_bytes(b"old")
        (self.recovery / "manifest.json").write_text(json.dumps(manifest()))
        self.library.write_bytes(b"new")
        (self.root / "config.json").write_bytes(b"keep")
        result = self.run_helper("repair_current.ps1", "-Recover", "-NonInteractive", "-NoRestart")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.library.read_bytes(), b"old")
        self.assertEqual((self.root / "config.json").read_bytes(), b"keep")
        self.assertFalse(self.recovery.exists())
