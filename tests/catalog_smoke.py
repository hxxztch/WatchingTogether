"""Offscreen end-to-end VOD playback with a self-generated MP4 and VOD HLS."""
import http.client
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.runtime import configure_runtime
configure_runtime()
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from app import config
from app.player import mpv
from app.sources.stream import CHUNK
from app.ui.main_window import MainWindow
from app.ui.source_dialog import ImportPreview, SourceDialog
from source_samples import MemoryTransport, ROOT, make_samples


def stations():
    return json.dumps({"sites": [{"key": "one", "name": "片库", "type": 1,
                                  "api": ROOT + "api"}]}).encode()


def row(ident=1):
    return {"vod_id": ident, "vod_name": "样片", "vod_year": "2026", "type_name": "剧集",
            "vod_version": "正式版", "vod_season": "1", "vod_lang": "中文",
            "duration_seconds": 14}


def episodes(ident=1):
    first, second = ROOT + "sample.mp4?sig=$private", ROOT + "sample.m3u8?sig=$private"
    return dict(row(ident), vod_play_from="主线$$$备用",
                vod_play_url="第1集$%s#第2集$%s$$$第1集$%s#第2集$%s" % (first, second, second, first))


def setup_samples(root):
    samples = make_samples(root)
    listing = episodes()
    listing["vod_play_from"] += "$$$分片"
    listing["vod_play_url"] += "$$$EP01$" + ROOT + "fragmented.m3u8"
    samples["api"] = json.dumps({"list": [listing]}).encode()
    return samples


def wait(predicate, timeout=12):
    end = time.monotonic() + timeout
    while not predicate():
        QApplication.processEvents()
        assert time.monotonic() < end, "Qt operation timed out"
        time.sleep(.015)
    QApplication.processEvents()


def expire_range(gateway):
    """Make an uncached range request against the test station after revocation."""
    wait(lambda: not gateway.reader.inflight)
    with gateway.reader.lock:
        gateway.reader.cached.clear()
        gateway.reader.size = 0
    conn = http.client.HTTPConnection(gateway.authority, timeout=2)
    try:
        conn.request("GET", gateway.prefix + gateway.plan.name, headers={"Range": "bytes=%d-" % CHUNK})
        try:
            conn.getresponse().read()
        except http.client.IncompleteRead:
            pass
        assert gateway.failed.is_set()
    finally:
        conn.close()


def load_fonts():
    from PySide6.QtGui import QFontDatabase
    for font in ("msyh.ttc", "msyhbd.ttc"):
        QFontDatabase.addApplicationFont("C:/Windows/Fonts/" + font)


original = mpv.MPV.__init__


def null_player(self, *args, **kwargs):
    kwargs.pop("wid", None)
    kwargs.update(vo="null", ao="null", hwdec="no")
    original(self, *args, **kwargs)


def run(root, samples):
    config.CONFIG_PATH = str(root / "config.json")
    window = MainWindow()
    window.resize(1120, 720)
    window.show()
    window._switch_page(1)
    catalog = window._catalog
    panel = catalog.panel
    transport = MemoryTransport(samples)
    catalog.provider.transport = transport
    playback = catalog.playback
    player = window._player
    release = threading.Event()
    try:
        window._empty_catalog.click()
        assert panel.isVisible() and not window._right_content.isVisible()
        dialog = SourceDialog(catalog.store, catalog.provider, window)
        dialog.sites_changed.connect(catalog._sites_changed)
        with patch.object(ImportPreview, "exec", return_value=QDialog.Rejected):
            dialog._preview(stations())
            assert not catalog.store.sites
        with patch.object(ImportPreview, "exec", return_value=QDialog.Accepted):
            dialog._preview(stations())
            assert len(catalog.store.sites) == 1
        assert hasattr(dialog, "probe_all"), "Missing site health controls"
        dialog.show()
        dialog.table.selectRow(0)
        dialog.probe_all.click()
        wait(lambda: dialog.table.item(0, 4).text() == "样片可读")
        assert dialog.table.item(0, 5).text().endswith("ms")
        assert dialog.table.item(0, 6).text().endswith("/s")
        measured = catalog.provider.health.snapshot(catalog.store.sites[0])
        assert measured.probe_bytes == min(256 * 1024, len(samples["sample.mp4"]))
        assert measured.payload_bytes >= measured.probe_bytes + len(samples["api"])
        assert "KiB" in dialog.table.item(0, 7).text() or "MiB" in dialog.table.item(0, 7).text()
        assert "private" not in dialog.metric_info.text()
        if os.environ.get("WT_EVIDENCE"):
            assert dialog.grab().save(str(Path(os.environ["WT_EVIDENCE"]) / "WT-METRIC" / "sources.png"))
        print("PASS WT-METRIC: explicit per-site check, API time, sample speed and traffic in source manager")
        dialog.reject()
        assert panel.scope.count() == 2
        panel.keyword.setText("样片")
        panel.search.click()
        wait(lambda: panel.results.count() == 1)
        panel.results.setCurrentRow(0)
        assert panel.line.count() == 3 and panel.episode.count() == 2
        assert panel.play.isEnabled() and not panel.together.isEnabled()
        panel.select_episode("第3集")
        assert not panel.play.isEnabled() and panel.choice() is None
        panel.select_episode("EP01")
        assert panel.play.isEnabled() and panel.choice().episode.label == "第1集"
        panel.star.click()
        assert len(catalog.records.favorites) == 1
        panel.play.click()
        wait(lambda: playback.loaded and player.position > .2)
        assert player.duration == 14 and player.seekable
        player.pause()
        player.seek(8)
        wait(lambda: abs(player.position - 8) < .25)
        old = window._media.gateway
        panel.line.setCurrentIndex(1)
        panel.play.click()
        wait(lambda: playback.loaded and window._media.gateway is not old and not player.is_loading)
        assert old.cancel.event.is_set() and not player.is_playing
        wait(lambda: abs(player.position - 8) < .3)
        assert window._media.gateway.plan.format == "hls"
        player.seek(3)
        wait(lambda: abs(player.position - 3) < .3)
        print("PASS: import preview, local MP4, HLS, line switch preserves pause/position, exact seek")
        panel.line.setCurrentIndex(2)
        assert panel.episode.currentText() == "EP01"
        panel.play.click()
        wait(lambda: playback.loaded and playback.active.line.name == "分片")
        wait(lambda: abs(player.position - 3) < .3)
        assert not player.is_playing and window._media.gateway.plan.format == "hls"
        assert any(url.endswith(".m4s") for url in transport.requests)
        player.seek(9)
        wait(lambda: abs(player.position - 9) < .3)
        panel.line.setCurrentIndex(1)
        print("PASS: TS to fragmented MP4 HLS, equivalent episode labels, paused seek")
        panel.episode.setCurrentIndex(1)
        panel.play.click()
        panel.episode.setCurrentIndex(0)
        panel.play.click()
        panel.episode.setCurrentIndex(1)
        panel.play.click()
        wait(lambda: playback.loaded and not playback.busy and playback.active.episode.label == "第2集")
        assert player.position < 2 and window._media.gateway.plan.format == "mov"
        accepted = window._media.gateway
        entered = threading.Event()
        real = transport.get

        def slow(*args):
            entered.set()
            release.wait(3)
            return real(*args)

        with patch.object(transport, "get", side_effect=slow):
            panel.episode.setCurrentIndex(0)
            panel.play.click()
            wait(entered.is_set)
            panel.cancel.click()
            release.set()
            wait(lambda: not playback.busy)
        assert window._media.gateway is accepted
        assert "private" not in Path(config.CONFIG_PATH).read_text("utf-8")
        panel.episode.setCurrentIndex(1)
        panel.line.setCurrentIndex(2)
        assert panel.episode.currentIndex() == -1 and not panel.play.isEnabled()
        panel.line.setCurrentIndex(1)
        assert panel.episode.currentText() == "第2集" and panel.play.isEnabled()
        panel.view.setCurrentIndex(1)
        assert panel.results.count() == 1
        panel.results.setCurrentRow(0)
        wait(lambda: panel.episode.count() == 2)
        assert panel.episode.currentText() == "第2集"
        panel.view.setCurrentIndex(2)
        assert panel.results.count() == 1
        panel.view.setCurrentIndex(1)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            panel.clear_records.click()
        assert not catalog.records.recent and len(catalog.records.favorites) == 1
        panel.collapse.click()
        assert window._right_content.isVisible()
        manager = SourceDialog(catalog.store, catalog.provider, window)
        manager.sites_changed.connect(catalog._sites_changed)
        manager.table.selectRow(0)
        manager.toggle.click()
        assert accepted.cancel.event.is_set() and not player.has_media
        assert window._media.gateway is None and not catalog.store.sites[0].enabled
        assert not catalog.records.recent and not config.load()["catalog_recent"]
        manager.table.selectRow(0)
        manager.toggle.click()
        assert catalog.store.sites[0].enabled and panel.scope.count() == 2
        manager.reject()
        print("PASS: rapid episode changes, cancellation, favorites, local history and stream cleanup")
        print("PASS: explicit episode choice, immediate source revocation and clear history while playing")
    finally:
        release.set()
        window.close()
        wait(lambda: window._shutdown_complete)
        assert window._pip.parentWidget() is window
        assert window._danmaku.parentWidget() is window


if __name__ == "__main__":
    app = QApplication([])
    load_fonts()
    app.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory() as directory, patch.object(mpv.MPV, "__init__", null_player):
        folder = Path(directory)
        run(folder, setup_samples(folder))
