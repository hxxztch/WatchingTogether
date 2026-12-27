"""Real Qt clients, loopback hosted room, libmpv and independent synthetic stations."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch

from catalog_smoke import (QApplication, MainWindow, QMessageBox, config, episodes, expire_range, mpv, null_player,
                           setup_samples, stations, wait, MemoryTransport, load_fonts)
from catalog_buffer_smoke import Throttled
from app.hosting import EmbeddedHost
from app.sources.config import preview
from app.sources.stream import CHUNK


def select_sample(host):
    h = host._catalog
    host._switch_page(5)
    h.panel.keyword.setText("样片")
    h.panel.search.click()
    wait(lambda: h.panel.results.count() == 1)
    h.panel.results.setCurrentRow(0)
    wait(lambda: h.panel.choice() is not None)
    return h


def withdraw_offer(host, action):
    h = select_sample(host)
    h.panel.play.click()
    wait(lambda: h.playback.loaded and host._player.position > .15)
    host._switch_page(5)
    h.panel.episode.setCurrentIndex(1)
    delayed = []
    with patch.object(h.room, "update", side_effect=delayed.append):
        h.panel.together.click()
        wait(lambda: any(m["catalog"]["selection_id"] for m in delayed))
        assert h.room.number == 0
        assert not h.panel.cancel.isHidden() and not h.panel.together.isEnabled()
        if action == "stop":
            host._switch_page(1)
            host._on_stop()
        elif action == "disable":
            h.store.enable("one", False)
            h._sites_changed()
        elif action == "cancel":
            h.panel.cancel.click()
        elif action == "error":
            host._on_message({"type": "error", "catalog": True, "message": "选片未完成"})
            assert h.panel.together.isEnabled() and not h.room.offer_timer.isActive()
        elif action == "timeout":
            h.room.offer_timer.setInterval(5)
            wait(lambda: h.room.offered is None, .5)
            assert h.panel.together.isEnabled()
        else:
            h.panel.episode.setCurrentIndex(0)
            h.panel.play.click()
            wait(lambda: h.playback.loaded and not h.playback.busy)
    local = action in ("cancel", "local", "timeout", "error")
    assert host._player.has_media == local
    # A fresh transport counts only requests started after the user's decision.
    fresh = h.provider.transport = MemoryTransport(h.provider.transport.samples)
    for msg in delayed:
        h.room.update(msg)
    end = time.monotonic() + .55
    wait(lambda: time.monotonic() > end)
    print("WT-SYNC: delayed confirmation", action, "new requests", len(fresh.requests),
          "bound", h.room.bound, "media", host._player.has_media)
    assert h.room.number == 1 and not h.room.offered
    assert not fresh.requests and not h.room.following and not h.playback.busy
    assert host._player.has_media == local
    assert "等待房间确认" not in h.panel.notice.text() and h.panel.cancel.isHidden()
    if local:
        assert h.playback.active.episode.label == "第1集"
    print("PASS WT-SYNC: withdrawn offer preserves public state without starting a stream", action)


def stalled_owner(host, queued):
    h = select_sample(host)
    origin = h.provider.transport = Throttled(h.provider.transport.samples)
    origin.manifest.set()
    try:
        h.panel.episode.setCurrentIndex(1)
        h.panel.together.click()
        wait(lambda: h.room.bound and h.room.number == 1)
        if queued:
            h.panel.episode.setCurrentIndex(0)
            h.queue.add([h.panel.choice()])
            wait(lambda: len(h.queue.items) == 1 and h.queue.editable)
        h.room.action.click()
        wait(lambda: host._player.is_playing and h.room.started)
        start = time.monotonic()
        wait(lambda: h.playback.stalled and host._danmaku.indicator.isVisible(), 10)
        version = h.room.state["version"]
        wait(lambda: time.monotonic() - start > 15, 16)
        assert host._player.position < 9 and h.playback.stalled and h.room.number == 1
        assert h.room.state["version"] == version and not host._player.seek_to_end
        origin.tail.set()
        wait(lambda: not h.playback.stalled)
        if queued:
            wait(lambda: h.room.number == 2 and h.room.bound and h.room.started, 7)
            assert h.playback.active.episode.label == "第1集" and not h.queue.items
            assert not host._danmaku.indicator.isVisible()
            # A deliberate drag to the end must never count as clock progression.
            h.panel.episode.setCurrentIndex(1)
            h.queue.add([h.panel.choice()])
            wait(lambda: len(h.queue.items) == 1)
            before = h.room.state["version"]
            host._on_seek(host._player.duration)
            wait(lambda: h.room.state["version"] > before)
            end = time.monotonic() + 2.4
            wait(lambda: time.monotonic() > end)
            assert h.room.number == 2 and len(h.queue.items) == 1 and not h.playback.completed
        else:
            wait(lambda: h.playback.completed and not h.room.state["playing"], 7)
            assert h.room.number == 1 and not h.queue.items
            assert h.room.state["version"] == version + 1 and not host._danmaku.indicator.isVisible()
        print("PASS WT-STALL: host starvation across EOF, exactly one advance or pause, queued", queued)
    finally:
        origin.tail.set()


def exercise(root, samples, scenario=None):
    clients = []
    errors = []
    original_hook = sys.excepthook

    def hook(kind, exc, traceback):
        errors.append(kind.__name__)
        original_hook(kind, exc, traceback)

    sys.excepthook = hook
    service = EmbeddedHost()
    service.start()
    wait(lambda: service.port)
    address = "ws://127.0.0.1:%d" % service.port

    def client(name, code=None, source=True):
        config.CONFIG_PATH = str(root / (name + ".json"))
        w = MainWindow()
        clients.append(w)
        w.show()
        w._switch_page(1)
        c = w._catalog
        if source:
            c.store.apply(preview(stations()))
            c.panel.set_sites(c.store.sites)
        local = dict(samples, api=json.dumps({"list": [episodes(len(clients))]}).encode())
        c.provider.transport = MemoryTransport(local)
        w._rooms.integrated = True
        if code:
            w._rooms.connect(address + service.guest_path, dict(type="join_room", room=code, name=name))
        else:
            w._rooms.connect(address + service.host_path, dict(type="create_room", name=name))
        wait(lambda: w._room_ready and c.room.supported)
        return w

    try:
        host = client("owner")
        if scenario:
            scenario(host)
            assert not errors, errors
            return
        guest = client("guest", host._room_code)
        h, g = host._catalog, guest._catalog
        assert h.room.owner and not g.room.owner
        host._catalog_button.setChecked(True)
        h.panel.keyword.setText("样片")
        h.panel.search.click()
        wait(lambda: h.panel.results.count() == 1)
        h.panel.results.setCurrentRow(0)
        h.panel.episode.setCurrentIndex(1)
        h.panel.play.click()
        wait(lambda: h.playback.loaded and host._player.is_playing)
        host._on_toggle_play()
        host._on_seek(4)
        wait(lambda: abs(host._player.position - 4) < .3)
        host._on_message(dict(type="sync_state", room=host._room_code,
                              state=dict(version=9, position=0, playing=True)))
        assert not host._player.is_playing and abs(host._player.position - 4) < .3
        assert not guest._player.has_media and not g.room.number
        print("PASS: explicit local playback stays independent inside a room")
        h.panel.together.click()
        wait(lambda: h.room.bound and g.room.number == 1)
        assert not h.room.started and not host._player.is_playing
        assert not g.provider.transport.requests and not g.room.following
        assert not g.panel.together.isEnabled()
        slow = g.provider.transport = Throttled(g.provider.transport.samples)
        slow.manifest.set()
        g.room.action.click()
        wait(lambda: g.room.bound and "2/2" in h.room.counts)
        assert h.playback.active.film.vod_id != g.playback.active.film.vod_id
        assert g.playback.active.episode.label == "第2集"
        assert not guest._player.is_playing
        h.room.action.click()
        wait(lambda: host._player.is_playing and guest._player.is_playing)
        try:
            network = guest._network
            wait(lambda: g.playback.stalled and guest._danmaku.indicator.isVisible(), 10)
            assert network.buffering_at == (g.room.number, g.room.state["version"])
            with patch.object(network, "_handle_message", wraps=network._handle_message) as messages, \
                    patch.object(guest._player, "seek", wraps=guest._player.seek) as seek:
                network._loop.call_soon_threadsafe(network._request_state)
                wait(lambda: any(msg.args[0]["type"] == "sync_receipt" for msg in messages.call_args_list), 2)
                assert not seek.called and host._player.is_playing
            host._on_toggle_play()
            wait(lambda: not guest._player.is_playing and network.buffering_at is None)
            wait(lambda: not guest._danmaku.indicator.isVisible())
        finally:
            slow.tail.set()
        wait(lambda: abs(guest._player.position - host._player.position) < .35)
        print("PASS WT-STALL: real guest starvation, receipt without forced seek, host pause still applied")
        host._on_seek(6)
        wait(lambda: abs(guest._player.position - 6) < .3)
        print("PASS: consent, different site IDs, host confirmation, synchronized playback and seek")
        before = g.room.state["version"]
        for offset in (1, -1, 0):
            with patch("app.ui.catalog_room.QInputDialog.getDouble", return_value=(offset, True)):
                g.room._calibrate()
            wait(lambda: abs(guest._player.position - 6 - offset) < .3)
            assert g.room.state["version"] == before and abs(host._player.position - 6) < .3
        print("PASS: positive and negative local calibration preserve the room clock")
        g.panel.line.setCurrentIndex(1)
        g.panel.play.click()
        wait(lambda: g.room.bound and g.playback.active.line.name == "备用"
             and abs(guest._player.position - 6) < .3)
        assert h.room.number == g.room.number == 1
        assert abs(host._player.position - 6) < .3 and not host._player.is_playing
        stale = dict(g.room.state, server_time=0, position=0, playing=True)
        guest._on_message(dict(type="sync_state", room=guest._room_code, state=stale))
        assert g.room.state["position"] == 6 and not guest._player.is_playing
        # Simulate an expired range mid-stream, after the player became ready.
        old = guest._media.gateway
        before = h.room.state["version"]
        media = g.provider.transport.samples.pop("sample.mp4")
        assert len(media) > CHUNK
        expire_range(old)
        wait(lambda: g.room.bound and g.playback.active.line.name == "主线"
             and abs(guest._player.position - 6) < .3)
        g.provider.transport.samples["sample.mp4"] = media
        assert h.room.number == g.room.number == 1 and h.room.state["version"] == before
        assert not guest._player.is_playing and abs(host._player.position - 6) < .3
        assert old.cancel.event.is_set()
        print("PASS: range expiry after readiness recovers to HLS without modifying the room timeline")
        late = client("late", host._room_code, source=False)
        newcomer = late._catalog
        wait(lambda: newcomer.room.number == 1)
        assert not newcomer.provider.transport.requests
        newcomer.room.action.click()
        wait(lambda: "未匹配" in h.room.counts)
        assert not newcomer.room.following and not newcomer.provider.transport.requests
        newcomer.store.apply(preview(stations()))
        newcomer.panel.set_sites(newcomer.store.sites)
        # A listing can match yet silently point to a shorter cut. Check the
        # measured duration before accepting it or adding it to local history.
        media = newcomer.provider.transport.samples
        full = media["sample.m3u8"]
        media["sample.m3u8"] = full.rsplit(b"#EXTINF:", 2)[0] + b"#EXT-X-ENDLIST\n"
        newcomer.room.action.click()
        wait(lambda: "时长" in newcomer.panel.notice.text())
        assert not newcomer.room.following and not late._player.has_media
        assert not newcomer.records.recent and abs(host._player.position - 6) < .3
        media["sample.m3u8"] = full
        newcomer.room.action.click()
        wait(lambda: newcomer.room.bound and abs(late._player.position - 6) < .3)
        print("PASS: measured edit mismatch rejected before history, corrected version follows at current time")
        wait(lambda: "3/3" in h.room.counts)
        count = guest._network._generation
        guest._network._loop.call_soon_threadsafe(guest._network._ws.transport.abort)
        wait(lambda: guest._network._generation > count and guest._room_ready)
        assert g.room.bound and g.room.number == 1 and abs(guest._player.position - 6) < .3
        print("PASS: same-episode line change, late join without a source, retry, reconnection")
        previous = len(g.provider.transport.requests)
        h.panel.episode.setCurrentIndex(0)
        h.panel.together.click()
        wait(lambda: h.room.number == g.room.number == 2 and h.room.bound)
        assert not g.room.bound and not guest._player.has_media
        assert not g.panel.keyword.text() and not g.hits
        assert len(g.provider.transport.requests) == previous
        assert not g.room.started
        h.room.action.click()
        wait(lambda: host._player.is_playing and g.room.started)
        assert host._player.position < 2
        guest._on_message(dict(type="sync_state", room=guest._room_code,
                               state=dict(version=999, selection_id=1, position=11, playing=False)))
        guest._on_message(dict(type="catalog_state", room=guest._room_code,
                               catalog=dict(selection_id=0, revision=1, media=None, started=False)))
        assert g.room.state["selection_id"] == 2
        g.room.action.click()
        wait(lambda: g.room.bound and guest._player.is_playing)
        wait(lambda: abs(guest._player.position - host._player.position) < .35)
        g.room.detach()
        guest._on_seek(10)
        wait(lambda: abs(guest._player.position - 10) < .3)
        assert host._player.position < 6
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            g.room._use_open_file()
        wait(lambda: g.room.bound and abs(guest._player.position - host._player.position) < .35)
        assert h.queue.shared and g.queue.shared
        host.resize(1120, 720)
        host._switch_page(5)
        if not host._shell.expanded:
            host._shell.toggle_sidebar()
        h.panel.episode.setCurrentIndex(1)
        h.queue.add([h.panel.choice()])
        wait(lambda: len(g.queue.items) == len(newcomer.queue.items) == 1)
        assert not g.queue.editable and h.queue.editable
        assert "private" not in repr(g.queue.items)
        assert "vod_id" not in repr(g.queue.items)
        if os.environ.get("WT_EVIDENCE"):
            root = Path(os.environ["WT_EVIDENCE"]) / "WT-SYNC"
            assert host.grab().save(str(root / "host-selection.png"))
            guest._switch_page(5, queue=True)
            QApplication.processEvents()
            assert guest.grab().save(str(root / "viewer-queue.png"))
            guest._switch_page(1)
        host._switch_page(1)
        g.room.continue_box.setChecked(True)
        assert not newcomer.room.following
        prior_calls = len(newcomer.provider.transport.requests)
        lookup, resume = threading.Event(), threading.Event()
        read = g.provider.transport.get
        slow.tail.clear()

        def delayed_search(url, *args):
            if "ac=videolist" in url:
                lookup.set()
                resume.wait(5)
            return read(url, *args)

        with patch.object(g.provider.transport, "get", side_effect=delayed_search):
            try:
                host._on_seek(12.6)
                wait(lookup.is_set, 4)
                wait(guest._danmaku.indicator.isVisible, 1.5)
                assert not guest._empty_stage.isVisible()
                assert g.room.number == 3 and not g.room.bound
            finally:
                resume.set()
        wait(lambda: h.room.number == g.room.number == 3 and g.room.bound and h.room.started)
        wait(lambda: host._player.is_playing and guest._player.is_playing)
        assert not guest._danmaku.indicator.isVisible()
        print("PASS WT-STALL: next-episode cover spans a delayed guest station lookup")
        assert h.playback.active.episode.label == g.playback.active.episode.label == "第2集"
        assert not h.queue.items and not g.queue.items and not newcomer.queue.items
        assert not newcomer.room.following and len(newcomer.provider.transport.requests) == prior_calls
        wait(lambda: abs(guest._player.position - host._player.position) < .35)
        print("PASS WT-SYNC: shared queue, natural advance, consent continuity, no fetch by detached viewer")
        g.room.continue_box.setChecked(False)
        h.panel.episode.setCurrentIndex(0)
        h.queue.add([h.panel.choice()])
        wait(lambda: len(g.queue.items) == 1)
        # The previous HLS reader may still be prefetching. Keep its traffic
        # separate from any search or stream created after consent was withdrawn.
        old_reader, previous_origin = guest._media.gateway, g.provider.transport
        before_opt_out = len(previous_origin.requests)
        g.provider.transport = MemoryTransport(previous_origin.samples)
        requests = len(g.provider.transport.requests)
        slow.tail.set()
        wait(lambda: len(previous_origin.requests) > before_opt_out, 3)
        h.queue.advance()
        wait(lambda: h.room.number == g.room.number == 4 and h.room.started)
        assert not g.room.bound and not g.room.following
        assert len(g.provider.transport.requests) == requests
        assert old_reader.cancel.event.is_set() and not guest._media.gateway and not guest._player.has_media
        old_parts = previous_origin.requests[before_opt_out:]
        assert all(url.endswith(".ts") for url in old_parts)
        print("WT-SYNC: outstanding previous TS parts", len(old_parts), "new station requests", requests)
        print("PASS WT-SYNC: disabling auto-follow leaves the viewer idle on the next selection")
        # Hold a final queue edit in transit until after EOF. The old empty
        # snapshot must not cause the room to pause or lose the first item.
        h.panel.episode.setCurrentIndex(1)
        held, send = [], host._network.send

        def delayed(message):
            if message["type"] == "catalog_queue":
                held.append(message)
                return
            send(message)

        with patch.object(host._network, "send", side_effect=delayed):
            h.queue.add([h.panel.choice()])
            assert len(held) == 1 and not h.queue.editable
            host._on_seek(12.6)
            wait(lambda: h.playback.completed)
            assert h.room.number == 4 and not g.queue.items and h.room.state["playing"]
        send(held[0])
        wait(lambda: h.room.number == g.room.number == 5 and h.room.started)
        wait(lambda: host._player.is_playing and h.queue.editable)
        assert not h.queue.items and len(g.provider.transport.requests) == requests
        print("PASS WT-SYNC: a late queue edit is accepted before advancing exactly once")
        host._on_seek(12.6)
        wait(lambda: h.playback.completed and not h.room.state["playing"])
        wait(lambda: not g.room.state["playing"])
        assert h.room.number == g.room.number == 5 and not h.queue.items
        assert len(g.provider.transport.requests) == requests
        print("PASS WT-SYNC: natural end of empty room queue pauses the timeline once")
        host._on_leave_room()
        wait(lambda: not guest._room_code and not late._room_code)
        assert all(not w._catalog.room.number for w in clients)
        assert not g.panel.keyword.text() and not g.hits
        assert not errors, errors
        print("PASS: new selection, stale state rejection, manual detachment and room cleanup")
    finally:
        for w in clients:
            w.close()
        wait(lambda: all(w._shutdown_complete for w in clients))
        assert service.stop()
        sys.excepthook = original_hook
    assert not errors, errors


if __name__ == "__main__":
    app = QApplication([])
    load_fonts()
    app.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory() as directory, patch.object(mpv.MPV, "__init__", null_player):
        folder = Path(directory)
        samples = setup_samples(folder)
        exercise(folder, samples)
        for action in ("stop", "disable", "cancel", "local", "error", "timeout"):
            (folder / action).mkdir()
            exercise(folder / action, samples, lambda host: withdraw_offer(host, action))
        for queued in (True, False):
            sandbox = folder / ("next" if queued else "empty")
            sandbox.mkdir()
            exercise(sandbox, samples, lambda host: stalled_owner(host, queued))
