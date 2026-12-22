"""Exercise the stable desktop UI under slow uploads and interrupted updates."""
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.runtime import configure_runtime
configure_runtime()
from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from app.ui.chat_images import prepare_image
from app.ui.main_window import MainWindow
from app.update_recovery import Recovery
import app.config as config


def main(root):
    config.CONFIG_PATH = str(root / "config.json")
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    errors = []

    def report(kind, error, tb):
        errors.append(str(error))
        sys.__excepthook__(kind, error, tb)
    sys.excepthook = report

    def wait(predicate):
        end = time.monotonic() + 10
        while not predicate():
            app.processEvents()
            assert not errors, errors
            assert time.monotonic() < end, "Qt operation timed out"
            time.sleep(.01)
        app.processEvents()

    window = MainWindow()
    panel = window._room_panel
    upload = window._upload
    started, release = threading.Event(), threading.Event()

    def block(raw):
        assert threading.current_thread() is not threading.main_thread()
        started.set()
        assert release.wait(8)
        return prepare_image(raw)

    def join(room, resumed=False):
        window._on_message({"type": "room_joined", "room": room, "resumed": resumed,
                            "chat_images": True, "chat_gifs": True, "state": {"position": 720}})

    try:
        join("1234")
        panel._chat_input.setText("draft")
        window._controls._bar_danmaku_input.setText("danmaku draft")
        window._danmaku.show_danmaku("me", "old room")
        assert window._danmaku._labels
        window._on_disconnected()
        join("1234", True)
        assert panel._chat_input.text() == "draft"
        assert window._controls._bar_danmaku_input.text() == "danmaku draft"
        gif = root / "图片.gif"
        frames = [Image.new("RGB", (72, 72), color) for color in ("red", "blue", "green")]
        frames[0].save(gif, save_all=True, append_images=frames[1:], duration=100, loop=0)
        ticks = []
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(gif), "")) as chooser, \
                patch.object(window._network, "send") as send:
            with patch("app.ui.chat_upload.prepare_image", side_effect=block):
                upload.choose()
                upload.choose()
                QTimer.singleShot(0, lambda: ticks.append(True))
                wait(lambda: ticks and started.is_set())
                assert chooser.call_count == 1
                window._on_message({"type": "room_closed"})
                assert not panel._chat_input.text()
                assert not window._controls._bar_danmaku_input.text()
                assert not window._danmaku._labels
                join("5678")
                panel._chat_input.undo()
                window._controls._bar_danmaku_input.undo()
                assert not panel._chat_input.text() and not window._controls._bar_danmaku_input.text()
                release.set()
                wait(lambda: not upload.busy)
                send.assert_not_called()
            upload.choose()
            wait(lambda: not upload.busy)
            send.assert_called_once()
            assert "animation" in send.call_args.args[0]
        print("PASS: room draft isolation, reconnect preservation, background GIF and stale result cancellation")

        page = window._shell.settings
        target = root / "download.zip"
        target.write_bytes(b"keep")
        page._target = target
        page._release = SimpleNamespace(tag="beta9.9.9")
        page._download_is_delta = False
        controls = [page.check_button, page.channel_combo, page.download_button,
                    page.install_button, page.recovery]
        with patch.object(sys, "executable", str(root / "client.exe")), \
                patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "_MEIPASS", str(root), create=True):
            with patch("app.ui.update_recovery.inspect_recovery", return_value=Recovery("active", "等待确认")) as state, \
                    patch.object(page, "_start_check") as check:
                page.check_updates(True)
                assert not page.recovery.isHidden() and page.recovery.restore.isHidden()
                check.assert_not_called()
                state.return_value = Recovery()
                wait(lambda: check.called)
                assert page.recovery.isHidden() and not page.recovery._timer.isActive()
                assert page._automatic and check.call_count == 1
                page.check_button.setEnabled(True)
            with patch("app.update_workers.tempfile.mkdtemp", side_effect=PermissionError("unwritable")):
                page.install_update()
                wait(lambda: page._prepare_worker is None)
                assert all(control.isEnabled() for control in controls)
                assert "已保留" in page.status.text()
            with patch("app.ui.settings.FullUpdateWorker", side_effect=RuntimeError("start")):
                page.install_update()
                assert all(control.isEnabled() for control in controls)
            folders = []

            def prepare(*args, **_):
                output = args[-1]
                output.write_bytes(b"prepared")
                folders.append(output.parent)

            with patch("app.full_update.prepare_full_update", side_effect=prepare), \
                    patch("app.update_recovery.start_update_helper", side_effect=OSError("unavailable")) as start:
                page.install_update()
                wait(lambda: page._prepare_worker is None)
                start.assert_not_called()
                assert all(control.isEnabled() for control in controls)
                (root / "updater").mkdir()
                (root / "updater/apply_update.ps1").write_bytes(b"mock")
                page.install_update()
                wait(lambda: page._prepare_worker is None)
                assert start.call_count == 1 and not start.call_args.args[1].exists()
                assert len(folders) == 2 and not any(path.exists() for path in folders)
                assert target.read_bytes() == b"keep"
                assert all(control.isEnabled() for control in controls)
            page._download_finished(None)
            assert page._target == target and not page.install_button.isHidden()
            target.unlink()
            page.install_update()
            assert "重新下载" in page.status.text() and page.install_button.isHidden()
            assert page._prepare_worker is None and page._target is None
            target.write_bytes(b"changed after download")
            for delta in (True, False):
                page._download_is_delta = delta
                page._expected_digest = "sha256:" + "0" * 64
                page._set_target(target)
                page.install_update()
                wait(lambda: page._prepare_worker is None)
                assert "校验未通过" in page.status.text() and page.install_button.isHidden()
                assert page._target is None and target.read_bytes() == b"changed after download"
                assert all(control.isEnabled() for control in controls)
            print("PASS: deferred update check, retryable preparation/launch failures and missing or modified packages")

            with patch("app.ui.update_recovery.inspect_recovery",
                       return_value=Recovery("pending", "恢复", True, True)), \
                    patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
                    patch("app.ui.update_recovery.launch_helper") as launch, \
                    patch.object(QApplication, "quit") as quit_app:
                page.recovery.refresh()
                assert not page.recovery.keep.isHidden()
                host = object()
                window._rooms.stopping_hosts.add(host)
                page.recovery.restore.click()
                app.processEvents()
                assert launch.called and "-Recover" in launch.call_args.args[1]
                assert not quit_app.called and not window._shutdown_complete
                window._rooms.stopping_hosts.remove(host)
                wait(lambda: quit_app.called)
                assert window._shutdown_complete and quit_app.call_count == 1
            print("PASS: update rollback defers quit until room shutdown completes")
    finally:
        release.set()
        window.close()
        wait(lambda: window._shutdown_complete)
    assert not errors, errors


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        main(Path(folder))
