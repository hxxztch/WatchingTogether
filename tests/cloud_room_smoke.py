"""Opt-in public room lifecycle check using the unmodified public channel UI."""
import os
from pathlib import Path
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"  # Never access the desktop clipboard.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.runtime import configure_runtime
configure_runtime()
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from app import config
from app.cloud import CloudHost, HOST_PATH, PUBLIC_ORIGIN
from app.room_share import parse_share
from app.ui.main_window import MainWindow


def run():
    app = QApplication([])
    errors = []
    sys.excepthook = lambda kind, value, tb: errors.append(kind.__name__)

    def wait(check):
        end = time.monotonic() + 18
        while not check():
            app.processEvents()
            if errors or time.monotonic() > end:
                print("Timeout at check line", check.__code__.co_firstlineno,
                      "active", guest.isActiveWindow(), "busy", guest._sharing.busy(),
                      "modal", bool(app.activeModalWidget()), "errors", errors)
                raise RuntimeError("Cloud check did not finish")
            QTest.qWait(20)

    with tempfile.TemporaryDirectory(prefix="wt-wss-") as directory:
        config.CONFIG_PATH = str(Path(directory) / "config.json")
        host = MainWindow()
        config.CONFIG_PATH = str(Path(directory) / "guest.json")
        guest = MainWindow()
        try:
            host.show()
            host.activateWindow()
            assert host._room_panel.mode.currentIndex() == 0
            assert guest._room_panel.mode.currentIndex() == 0
            host._on_create_room("cloud-owner")
            wait(lambda: host._room_ready)
            assert isinstance(host._rooms.host, CloudHost)
            assert host._network.url == PUBLIC_ORIGIN + HOST_PATH
            host._sharing.copy_share()
            text = app.clipboard().text()
            invite = parse_share(text)
            assert not invite.legacy and invite.endpoint.startswith(PUBLIC_ORIGIN + "/room/")
            assert invite.room == host._room_code
            print("PASS Created a server room and copied a complete invitation.", flush=True)
            guest.show()
            guest.activateWindow()
            guest.raise_()
            guest._sharing.dirty = True
            wait(lambda: guest._sharing.dialog is not None)
            assert not guest._room_code
            print("PASS Incoming invitation opened a confirmation dialog.", flush=True)
            guest._sharing.dialog.cancel_button.click()
            assert not guest._room_code and not guest._network.isRunning()
            guest.activateWindow()
            guest.raise_()
            wait(lambda: guest.isActiveWindow() and not app.activeModalWidget())
            guest._sharing.manual(text)
            wait(lambda: guest._sharing.dialog is not None)
            print("PASS The cancelled invitation reopened on a manual paste.", flush=True)
            guest._sharing.dialog.nickname.setText("cloud-member")
            guest._sharing.dialog.join_button.click()
            wait(lambda: guest._room_ready)
            assert guest._room_code == invite.room and guest._network.url == invite.endpoint
            assert config.load()["server"] == "ws://localhost:9877"
            print("PASS Detected invitation, cancelled, then joined after explicit confirmation.", flush=True)
            host._network._loop.call_soon_threadsafe(host._network._ws.transport.abort)
            wait(lambda: not host._room_ready)
            wait(lambda: host._room_ready and guest._room_panel._member_list.count() == 2)
            assert host._room_panel.invitation.text() == invite.link
            guest._sharing.copy_share()
            assert parse_share(app.clipboard().text()).identity == invite.identity
            print("PASS Owner reconnected with original invitation and both members.", flush=True)
            host._on_leave_room()
            wait(lambda: not host._room_ready and not guest._room_code and not guest._network.isRunning())
            assert not errors
            print("PASS Owner departure disbanded the room.", flush=True)
        finally:
            app.clipboard().clear()
            host.close()
            guest.close()
            wait(lambda: host._shutdown_complete and guest._shutdown_complete)


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        # Keep private addresses and invitation text out of reports.
        sys.exit("Cloud room check failed: " + type(exc).__name__)
