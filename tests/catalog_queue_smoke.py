"""Real mpv EOF is distinct from stop, cancelled queue resolution and a stale event."""
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch

from catalog_smoke import (QApplication, MainWindow, config, expire_range, mpv, null_player, setup_samples,
                           stations, wait, MemoryTransport)
from app.sources.config import preview
from app.sources.records import Records


def delayed_next(w, first, second):
    """A failed read of the old film must not take over the new lookup."""
    c = w._catalog
    q, playback = c.queue, c.playback
    q.add([first, second])
    q.advance()
    wait(lambda: playback.loaded and w._player.position > .2 and len(q.items) == 1)
    old = w._media.gateway
    detail = c.provider.detail
    gate, pending = threading.Event(), threading.Event()
    messages = []

    def hold(film, cancel, **options):
        if not options.get("refresh"):
            pending.set()
            while not gate.wait(.02):
                cancel.check()
        return detail(film, cancel, **options)

    def note(message):
        messages.append(message)

    playback.indicator_changed.connect(note)
    try:
        with patch.object(c.provider, "detail", side_effect=hold):
            q.advance()
            wait(pending.is_set)
            wait(w._danmaku.indicator.isVisible)
            samples = c.provider.transport.samples
            media = samples.pop("sample.mp4")
            try:
                expire_range(old)
            finally:
                samples["sample.mp4"] = media
            deadline = time.monotonic() + .8
            wait(lambda: time.monotonic() > deadline)
            assert q.target and len(q.items) == 1, "Old reader consumed the unresolved episode"
            assert q.target.episode_id == second.identity and playback.resolving
            assert w._danmaku.isVisible() and w._danmaku._cover and all(messages), messages
            gate.set()
            wait(lambda: playback.loaded and playback.active.identity == second.identity)
            assert not playback.busy and not q.target and not q.items and not Records().pending
            assert old.cancel.event.is_set() and not w._danmaku.indicator.isVisible()
            assert "正在检查下一集" not in c.panel.notice.text(), c.panel.notice.text()
            assert messages[-1] == "" and all(messages[:-1]), messages
    finally:
        gate.set()
        playback.indicator_changed.disconnect(note)
    w._on_stop()
    print("PASS WT-QUEUE: a failing old reader cannot restart, consume the next item or leave a stale cover")


def run(root):
    samples = setup_samples(root)
    config.CONFIG_PATH = str(root / "queue.json")
    w = MainWindow()
    w.show()
    w._switch_page(1)
    c = w._catalog
    p, player = c.panel, w._player
    release = threading.Event()
    try:
        c.store.apply(preview(stations()))
        c.provider.transport = MemoryTransport(samples)
        p.set_sites(c.store.sites)
        p.keyword.setText("样片")
        p.search.click()
        wait(lambda: p.results.count() == 1)
        p.results.setCurrentRow(0)
        wait(lambda: p.choice() is not None)
        assert hasattr(c, "queue"), "Missing persistent catalog queue"
        q = c.queue
        first = p.choice()
        p.episode.setCurrentIndex(1)
        second = p.choice()
        q.add([first, second, first])
        assert len(q.items) == len(Records().pending) == 2
        assert "sig=" not in Path(config.CONFIG_PATH).read_text("utf-8")
        q.move(1, -1)
        assert Records().pending[0].episode == second.episode.label
        q.move(0, 1)
        q.advance()
        wait(lambda: c.playback.loaded and player.position > .3 and len(q.items) == 1)
        assert c.playback.active.identity == first.identity
        assert c.records.recent[0].duration == 14
        first_id = player._entry_id
        w._on_seek(player.duration)
        end = time.monotonic() + .5
        wait(lambda: time.monotonic() > end)
        assert c.playback.active.identity == first.identity and len(q.items) == 1, "Seek advanced the queue"
        player.pause()
        wait(lambda: not player.is_playing)
        player.seek(13.15)
        wait(lambda: player.position >= 13)
        assert len(q.items) == 1
        player.play()
        wait(lambda: c.playback.loaded and c.playback.active.identity == second.identity and player.position > .1)
        assert not q.items and not Records().pending
        assert 0 < player.position < 3
        q.add([first])
        player._accept_end(first_id, 0)
        wait(lambda: player.position > .4)
        assert len(q.items) == 1
        w._on_stop()
        assert len(q.items) == 1 and not player.has_media
        print("PASS WT-QUEUE: persisted order, duplicate rejection, one natural EOF, stale EOF and stop")

        original = c.provider.transport.get
        started = threading.Event()

        def delayed(*args):
            started.set()
            release.wait(3)
            return original(*args)

        with patch.object(c.provider.transport, "get", side_effect=delayed):
            q.advance()
            wait(started.is_set)
            wait(w._danmaku.indicator.isVisible, 1)
            w._on_stop()
            release.set()
            end = time.monotonic() + .5
            wait(lambda: time.monotonic() > end)
            assert not player.has_media and not c.playback.busy and len(q.items) == 1
            assert "正在检查下一集" not in p.notice.text(), p.notice.text()
        started.clear()
        release.clear()
        timeline = []
        c.playback.indicator_changed.connect(lambda message: timeline.append((message, c.playback.loaded)))
        with patch.object(c.provider.transport, "get", side_effect=delayed):
            q.advance()
            wait(started.is_set)
            wait(w._danmaku.indicator.isVisible, 1)
            release.set()
            wait(lambda: c.playback.loaded and not w._danmaku.indicator.isVisible())
            assert timeline[-1] == ("", True) and all(msg for msg, _ in timeline[:-1]), timeline
            assert not q.items
        w._on_stop()
        print("PASS WT-QUEUE: the loading cover spans lookup and stream startup without exposing the old frame")
        delayed_next(w, first, second)
        q.add([first])
        c.store.enable("one", False)
        c._sites_changed()
        fresh = c.provider.transport = MemoryTransport(samples)
        c.playback.start(first)
        assert not c.playback.busy and not fresh.requests, "A stale choice reached a disabled station"
        q.advance()
        wait(lambda: "启用" in p.notice.text())
        assert len(q.items) == 1 and not player.has_media
        q.remove(0)
        assert not Records().pending
        print("PASS WT-QUEUE: late detail after stop, disabled source retained, removal")
    finally:
        release.set()
        w.close()
        wait(lambda: w._shutdown_complete)


if __name__ == "__main__":
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    errors = []
    hook = sys.excepthook
    sys.excepthook = lambda *err: (errors.append(err[0]), hook(*err))
    with tempfile.TemporaryDirectory() as directory, patch.object(mpv.MPV, "__init__", null_player):
        run(Path(directory))
    assert not errors, errors
