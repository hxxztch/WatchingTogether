"""Starve a real libmpv HLS decoder. No connection to the public Internet."""
from pathlib import Path
import os
import tempfile
import threading
from unittest.mock import patch
from urllib.parse import urlsplit

from catalog_smoke import (QApplication, MainWindow, config, mpv, null_player, setup_samples,
                           stations, wait, MemoryTransport, load_fonts)
from app.sources.catalog import Choice, parse_response
from app.sources.config import preview
from PySide6.QtCore import QPoint, QTimer
from PySide6.QtWidgets import QDialog


class Throttled(MemoryTransport):
    def __init__(self, samples):
        super().__init__(samples)
        self.manifest = threading.Event()
        self.tail = threading.Event()

    def get(self, url, timeout, cancel, limit):
        part = urlsplit(url).path.rsplit("/", 1)[-1]
        gate = None
        if part.endswith(".m3u8"):
            gate = self.manifest
        elif part.endswith(".ts") and part not in ("sample0.ts", "sample1.ts", "sample2.ts"):
            gate = self.tail
        while gate and not gate.wait(.02):
            cancel.check()
        return super().get(url, timeout, cancel, limit)


def exercise(folder):
    config.CONFIG_PATH = str(folder / "config.json")
    origin = Throttled(setup_samples(folder))
    window = MainWindow()
    window.show()
    window._switch_page(1)
    c, player = window._catalog, window._player
    c.store.apply(preview(stations()))
    c.provider.transport = origin
    film = parse_response(c.store.sites[0], origin.samples["api"])[0]
    video = Choice(film, film.lines[0], film.lines[0].episodes[1])
    overlay = window._danmaku
    overlay.set_enabled(False)
    try:
        c.playback.start(video)
        wait(lambda: c.playback.busy)
        assert hasattr(overlay, "indicator"), "No buffering overlay on catalog load"
        wait(overlay.indicator.isVisible, 2)
        assert overlay.grab().toImage().pixelColor(4, 4).alpha() == 255
        assert not window._empty_stage.isVisible(), "Empty-state controls visible during startup"
        window._switch_page(0)
        assert not overlay.isVisible() and not window._pip.isVisible()
        window._switch_page(1)
        wait(overlay.indicator.isVisible, 1)
        initial = overlay.indicator.angle
        wait(lambda: overlay.indicator.angle != initial, 1)
        origin.manifest.set()
        wait(lambda: c.playback.loaded and player.position > .2)
        player.pause()
        wait(lambda: not overlay.indicator.isVisible())
        assert not c.playback.stalled
        player.set_speed(2)
        player.play()
        wait(lambda: player._player._get_property("paused-for-cache"), 8)
        wait(lambda: c.playback.stalled and overlay.indicator.isVisible(), 2)
        assert "缓冲" in overlay.indicator.text
        assert overlay.grab().toImage().pixelColor(4, 4).alpha() == 0
        if os.environ.get("WT_EVIDENCE"):
            assert overlay.grab().save(str(Path(os.environ["WT_EVIDENCE"]) / "WT-STALL" / "overlay.png"))
        beats = []
        timer = QTimer(window, interval=25)
        timer.timeout.connect(lambda: beats.append(overlay.indicator.angle))
        timer.start()
        for _ in range(3):
            window._switch_page(0)
            wait(lambda: window._pip.isVisible() and overlay.isVisible())
            assert overlay.pos() == player.mapToGlobal(QPoint(0, 0))
            assert overlay.size() == player.size()
            window._switch_page(1)
            wait(lambda: not window._pip.isVisible() and overlay.isVisible())
        window.resize(1024, 640)
        wait(lambda: overlay.size() == player.size() and len(set(beats)) >= 4, 2)
        timer.stop()
        popup = QDialog(window)
        popup.setModal(True)
        popup.show()
        wait(lambda: not overlay.isVisible(), .7)
        popup.reject()
        wait(overlay.indicator.isVisible, 1)
        paused_at = player.position
        player.pause()
        wait(lambda: not overlay.indicator.isVisible(), 1)
        player.play()
        wait(overlay.indicator.isVisible, 2)
        origin.tail.set()
        wait(lambda: player.position > paused_at + .25 and not overlay.indicator.isVisible())
        assert not c.playback.stalled and player.is_playing
        overlay.set_enabled(True)
        controls = window._controls
        wait(lambda: controls._seek_bar.value() > 0)
        with patch.object(controls, "set_position", wraps=controls.set_position) as paint:
            for i in range(100):
                window._on_position(5 + i * .01)
            assert paint.call_count <= 1, "Position callbacks triggered a backlog of repaints"
            wait(lambda: paint.call_count >= 1)
        overlay.show_danmaku("示例", "上一集")
        controls._time_stack.setCurrentWidget(controls._time_editor)
        controls._show_vol_popup()
        window._switch_page(0)
        wait(window._pip.isVisible)
        assert not controls._vol_popup.isVisible()
        window._on_stop()
        wait(lambda: not window._pip.isVisible() and not overlay.isVisible(), 1)
        assert window._shell.pages.currentIndex() == 0
        window._switch_page(1)
        assert window._empty_stage.isVisible() and not overlay.isVisible()
        assert not overlay.indicator.isVisible() and not c.playback.busy
        assert not overlay._labels
        assert controls._seek_bar.value() == 0 and controls._duration == 0 and not controls.is_editing_time
        print("PASS WT-STALL: progress update coalescing, clean slider, editor, volume popup and comments")
        print("PASS WT-STALL: page switches, PiP, resize, modal, timer responsiveness and no orphan overlay")
        print("PASS WT-STALL: loading animation, real cache starvation, pause, resume, stop and danmaku independence")
    finally:
        origin.manifest.set()
        origin.tail.set()
        window.close()
        wait(lambda: window._shutdown_complete)


if __name__ == "__main__":
    app = QApplication([])
    load_fonts()
    app.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory() as directory, patch.object(mpv.MPV, "__init__", null_player):
        exercise(Path(directory))
