"""Windows only. Exercise mpv's real child window without displaying or capturing the desktop."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from catalog_smoke import (QApplication, MainWindow, config, mpv, setup_samples, stations, wait, load_fonts)
from catalog_buffer_smoke import Throttled
from app.sources.catalog import Choice, parse_response
from app.sources.config import preview
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest


def check_overlay(window, owner):
    # Both surfaces are hidden from the desktop. Check their real Win32
    # ownership and z-order band, not just QWidget.isVisible().
    user = ctypes.WinDLL("user32", use_last_error=True)
    get_owner = user.GetWindow
    get_owner.argtypes = [wintypes.HWND, wintypes.UINT]
    get_owner.restype = wintypes.HWND
    get_long = user.GetWindowLongW
    get_long.argtypes = [wintypes.HWND, ctypes.c_int]
    get_long.restype = wintypes.LONG
    overlay_id, owner_id = int(window._danmaku.winId()), int(owner.winId())
    owner_hwnd = get_owner(overlay_id, 4)  # GW_OWNER
    topmost = [bool(get_long(win_id, -20) & 0x0008) for win_id in (overlay_id, owner_id)]
    assert owner_hwnd == owner_id and topmost[0] == topmost[1], (
        "Overlay must stay above its current host", owner_hwnd == owner_id, topmost)


def test_native(folder):
    config.CONFIG_PATH = str(folder / "isolated.json")
    w = MainWindow()
    for top in (w, w._controls, w._danmaku, w._pip, w._controls._vol_popup):
        top.setAttribute(Qt.WA_DontShowOnScreen)
    w.resize(1120, 720)
    w.show()
    w._switch_page(1)
    c, player = w._catalog, w._player
    c.store.apply(preview(stations()))
    sample = c.provider.transport = Throttled(setup_samples(folder))
    film = parse_response(c.store.sites[0], sample.samples["api"])[0]
    video = Choice(film, film.lines[0], film.lines[0].episodes[1])
    try:
        sample.manifest.set()
        c.playback.start(video)
        wait(lambda: c.playback.loaded and player.position > .12, 16)
        backend = player._player
        assert backend.current_vo and backend.current_vo != "null"
        print("native platform", QApplication.platformName(), "video output", backend.current_vo)
        initial = int(player.winId())
        player.set_speed(2)
        wait(lambda: c.playback.stalled and w._danmaku.indicator.isVisible(), 10)
        for step in range(4):
            w._switch_page(0)
            wait(lambda: w._pip.isVisible() and w._danmaku.isVisible())
            check_overlay(w, w._pip)
            assert int(player.winId()) == initial and backend.vo_configured
            w._switch_page(1)
            wait(lambda: w._danmaku.isVisible() and not w._pip.isVisible())
            check_overlay(w, w)
            assert int(player.winId()) == initial and player.updatesEnabled()
            w.resize(1120 + 24 * step, 720 + 14 * step)
            QTest.qWait(70)
        w.showMinimized()
        wait(lambda: w.isMinimized() and w._pip.isVisible() and w._danmaku.indicator.isVisible(), 3)
        check_overlay(w, w._pip)
        w.showNormal()
        wait(lambda: not w._pip.isVisible() and w._danmaku.indicator.isVisible(), 3)
        check_overlay(w, w)
        assert int(player.winId()) == initial and backend.vo_configured
        before = player.position
        sample.tail.set()
        wait(lambda: player.position > before + .25 and not c.playback.stalled)
        assert backend.vo_configured and backend.current_vo and not w._danmaku.isVisible()
        w._switch_page(0)
        w._on_stop()
        assert not w._pip.isVisible() and not w._danmaku.isVisible()
        print("PASS WT-STALL: native mpv, Win32 owner and topmost band, four cycles, minimize, restore, recovery and stop")
    finally:
        sample.manifest.set()
        sample.tail.set()
        w.close()
        wait(lambda: w._shutdown_complete)


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("Requires Windows and an available graphics device")
    os.environ["QT_QPA_PLATFORM"] = "windows"
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    load_fonts()
    original = mpv.MPV.__init__

    def quiet(self, *args, **kwargs):
        kwargs.update(ao="null", hwdec="no")
        original(self, *args, **kwargs)

    with tempfile.TemporaryDirectory() as target, patch.object(mpv.MPV, "__init__", quiet):
        test_native(Path(target))
