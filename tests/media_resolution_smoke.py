"""Exercise resolution cancellation through the actual Qt window."""
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.runtime import configure_runtime
configure_runtime()
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from app.ui.main_window import MainWindow
import app.config as config


def run():
    app = QApplication([])
    window = MainWindow()
    release = threading.Event()
    ticks = []
    def wait(check):
        deadline = time.monotonic() + 3
        while not check():
            app.processEvents()
            assert time.monotonic() < deadline, 'Timed out'
            time.sleep(.005)
    def resolve(url):
        release.wait(2)
        return None, 'https://example.com/video.mp4', None, 'Resolved title'
    try:
        with patch('app.media_resolver.MediaResolver.resolve', side_effect=resolve), \
                patch.object(window._player, 'load') as load, \
                patch.object(window._player, 'play'):
            window._on_load_url('https://example.com/old')
            QTimer.singleShot(0, lambda: ticks.append(True))
            wait(lambda: ticks)
            window._on_load_file('new-local.mp4')
            release.set()
            wait(lambda: not window._media_task.busy)
            load.assert_called_once_with('new-local.mp4', resume_play=True)
            window._on_load_url('https://example.com/new')
            wait(lambda: load.call_count == 2)
            load.assert_called_with('https://example.com/video.mp4', resume_play=True)
        print('PASS: responsive window, obsolete result discarded, new result loaded')
    finally:
        release.set()
        window.close()
        app.processEvents()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        config.CONFIG_PATH = str(Path(folder) / 'config.json')
        run()
