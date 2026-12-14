"""Regression checks for background resolution and voice capability UI."""
import threading
import time
import unittest

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from app.media_task import MediaTask
from app.ui.voice import RoomVoice


class ReviewFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def wait(self, predicate):
        end = time.monotonic() + 3
        while not predicate():
            self.app.processEvents()
            self.assertLess(time.monotonic(), end)
            time.sleep(.005)

    def test_resolution_does_not_block_qt_or_apply_obsolete_result(self):
        task = MediaTask()
        release = threading.Event()
        started = threading.Event()
        results, ticks = [], []
        task.completed.connect(lambda url, result: results.append((url, result)))
        def slow(url):
            started.set()
            release.wait(2)
            return 'old'
        task.start('old', slow)
        self.assertTrue(started.wait(1))
        QTimer.singleShot(0, lambda: ticks.append(True))
        self.wait(lambda: ticks)
        task.start('new', lambda url: 'new result')
        release.set()
        self.wait(lambda: results)
        self.assertEqual(results, [('new', 'new result')])

    def test_timeout_discards_late_result(self):
        task = MediaTask(timeout_ms=20)
        release = threading.Event()
        results, failures = [], []
        task.completed.connect(lambda *args: results.append(args))
        task.failed.connect(failures.append)
        task.start('slow', lambda url: release.wait(2))
        self.wait(lambda: failures)
        release.set()
        self.wait(lambda: not task.busy)
        self.assertFalse(results)

    def test_cancel_discards_result(self):
        task = MediaTask()
        results = []
        task.completed.connect(lambda *args: results.append(args))
        task.start('old', lambda url: 'result')
        task.cancel()
        self.wait(lambda: not task.busy)
        self.assertFalse(results)

    def test_voice_capability_and_pcm_conversion(self):
        from PySide6.QtMultimedia import QAudioFormat
        voice = RoomVoice()
        voice.set_room('ws://localhost', '')
        self.assertFalse(voice.isHidden())
        self.assertFalse(voice.join.isEnabled())
        self.assertIn('不支持语音', voice.status.text())
        voice.set_room('ws://localhost', 'ticket')
        self.assertTrue(voice.join.isEnabled())
        fmt = QAudioFormat()
        fmt.setSampleFormat(QAudioFormat.Int16)
        self.assertEqual(voice.device_to_pcm16(b'\x01\x00', fmt), b'\x01\x00')
        voice.set_room()
        self.assertTrue(voice.isHidden())
        voice.deleteLater()

    def test_device_failure_stops_microphone_and_limits_speaker_retries(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from PySide6.QtMultimedia import QAudio
        voice = RoomVoice()
        voice.ready = True
        source = SimpleNamespace(error=lambda: QAudio.IOError, state=lambda: QAudio.StoppedState,
                                 stop=Mock(), deleteLater=Mock())
        voice.source = source
        voice.check_devices()
        self.assertIsNone(voice.source)
        source.stop.assert_called_once()
        voice.output_attempts = 3
        with patch.object(voice, 'change_output') as reopen:
            voice.check_devices()
            reopen.assert_not_called()
        voice.stop()
        voice.deleteLater()

    def test_host_reference_is_kept_until_thread_finishes(self):
        from PySide6.QtCore import QThread
        from app.room_controller import RoomController
        class SlowHost(QThread):
            def run(self):
                time.sleep(.1)
            def stop(self, timeout_ms=0):
                return self.wait(timeout_ms)
        # Exercise the lifecycle callback independently of playback/network widgets.
        controller = RoomController.__new__(RoomController)
        host = SlowHost()
        controller.stopping_hosts = {host}
        host.finished.connect(lambda: controller._host_stopped(host))
        host.start()
        self.assertFalse(host.stop())
        self.assertIn(host, controller.stopping_hosts)
        self.wait(lambda: not controller.stopping_hosts)
