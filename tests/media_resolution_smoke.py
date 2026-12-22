"""Qt and spawned worker regression checks, with no external network access."""
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.media_resolver import MediaSource


def resolve(url):
    if url.endswith("blocked"):
        Path("started").touch()
        time.sleep(60)
    if "?p=" in url:
        page = int(url.split("?p=")[1])
        if page == 2:
            time.sleep(60)
        return episode(page)
    return MediaSource("https://example.test/video.mp4?token=private", "Resolved title")


def episode(page):
    return MediaSource("video", "P" + str(page), "audio", {
        "bvid": "BV1mfay6pEti", "pages": [(1, "P1"), (2, "P2"), (3, "P3")],
        "page": page, "current_qn": 80, "quality_map": {"80": "1080P"}})


def run(folder):
    import os
    from app.runtime import configure_runtime
    configure_runtime()
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from app.ui.main_window import MainWindow
    import app.config as config
    config.CONFIG_PATH = str(Path(folder) / "config.json")
    app = QApplication([])
    window = MainWindow()
    task = window._media.task
    ticks, errors = [], []
    task.failed.connect(lambda msg, _: errors.append(msg))

    def wait(check, seconds=8):
        deadline = time.monotonic() + seconds
        while not check():
            app.processEvents()
            assert time.monotonic() < deadline, ("Timed out", errors, task.busy)
            time.sleep(.005)

    old_cwd = os.getcwd()
    os.chdir(folder)
    try:
        with patch("app.ui.media_session.MediaResolver") as resolver, \
                patch.object(window._network, "send") as send, \
                patch.object(window._player, "load") as load, \
                patch.object(window._player, "load_dash") as dash:
            resolver.return_value.resolve = resolve
            window._room_code, window._room_ready = "1234", True
            window._on_load_url("https://example.test/blocked")
            QTimer.singleShot(0, lambda: ticks.append(True))
            wait(lambda: ticks and Path("started").exists())
            assert task.busy
            task.deadline.start(50)
            wait(lambda: errors)
            assert not task.busy and "超时" in errors[0]
            window._on_load_url("https://example.test/new")
            wait(lambda: load.call_count == 1)
            load.assert_called_with("https://example.test/video.mp4?token=private", resume_play=True)
            Path("started").unlink()
            window._on_load_url("https://example.test/blocked")
            wait(lambda: Path("started").exists())
            window._on_load_file("private/new-local.mp4")
            wait(lambda: task._process is None)
            assert not task.busy and load.call_count == 2
            load.assert_called_with("private/new-local.mp4", resume_play=True)
            media = window._media
            window._on_load_url("https://www.bilibili.com/video/BV1mfay6pEti?p=3")
            wait(lambda: dash.call_count == 1)
            assert window._controls._page_combo.currentData() == 3
            media.change_page(2)
            media.change_page(999)
            assert task.busy
            media.change_page(1)
            wait(lambda: dash.call_count == 2)
            assert media.bili["page"] == 1 and window._controls._page_combo.currentData() == 1
            media.change_page(2)
            window._controls._page_combo.setCurrentIndex(1)
            wait(lambda: task.deadline.isActive())
            task.deadline.start(50)
            wait(lambda: len(errors) == 2)
            assert window._controls._page_combo.currentData() == 1
            assert window._controls._quality_combo.isEnabled()
            assert len(send.call_args_list) == 4 and all(
                args[0] == ({"type": "load"},) for args in send.call_args_list)
            assert dash.call_count == 2
        print("PASS: timeout recovery, cancellation, rapid page changes, restored selection and path-free loads")
    finally:
        window.close()
        wait(lambda: task._process is None)
        app.processEvents()
        os.chdir(old_cwd)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        run(directory)
