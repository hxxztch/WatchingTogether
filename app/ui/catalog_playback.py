"""Prepare a selection in the background, then hand it to the existing MediaSession."""
import math
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from app.sources.search import Jobs
from app.sources.recovery import Attempts
from app.sources.matching import different_duration
from app.sources.transport import SourceError


class CatalogPlayback(QObject):
    prepared = Signal(object)
    changed = Signal()
    ready = Signal(object)
    finished = Signal(object)
    failed = Signal(str)
    recovering = Signal()
    indicator_changed = Signal(str)
    stall_changed = Signal(bool)

    def __init__(self, owner, provider, records, store):
        super().__init__(owner)
        self.media, self.player = owner._media, owner._player
        self.provider, self.records, self.store = provider, records, store
        self.jobs = Jobs()
        self.prepared.connect(self._prepared, Qt.QueuedConnection)
        self.active = self.pending = None
        self.attempts = None
        self.loading = False
        self.resolving = False
        self.loaded = False
        self.stalled = False
        self.completed = False
        self._buffer_text = ""
        self._waiting_since = None
        self._last_movement = 0
        self.position = 0
        self.playing = True
        self.player.media_ready.connect(self._ready)
        self.player.playback_ended.connect(self.finish)
        self.player.media_load_failed.connect(self._failed)
        self.media.manual_requested.connect(self.reset)
        self.timer = QTimer(self, interval=180)
        self.timer.timeout.connect(self._check)
        self.timeout = QTimer(self, singleShot=True)
        self.timeout.timeout.connect(self._failed)

    @property
    def busy(self):
        return self.pending is not None or self.loading or self.resolving

    def resolving_next(self):
        self.cancel()
        self.resolving = True
        self._waiting_since = time.monotonic()
        self.timer.start()
        self.changed.emit()

    def _save(self):
        if self.loaded and self.active and self.media.gateway and self.attempts.record_history:
            try:
                position = self.player.position
                if math.isfinite(position):
                    self.records.remember(self.active, position, self.attempts.expected, self.completed)
            except SourceError as exc:
                self.media.status(str(exc), "#b36b4a")

    def suppress_history(self):
        # Closing a video after explicitly clearing history must not recreate it.
        for attempts in (self.attempts, self.pending):
            if attempts:
                attempts.record_history = False

    def start(self, choice, *, position=0, playing=True, keep=False):
        # A dialog or delayed room confirmation can outlive the site grant.
        # Check before even an initial manifest/range request is submitted.
        if not choice.film.site.enabled or choice.film.site not in self.store.sites:
            self.cancel()
            self.failed.emit("片源已变更，请重新选择。")
            return
        if self.resolving:
            # The queued detail and decoder load are one visible transition.
            # Keep covering the old surface until media_ready or a failure.
            self.resolving = False
        else:
            self.cancel()
        self.media.cancel()
        self.position, self.playing = position, playing
        self.keep = keep and self.loaded
        self._submit(Attempts(self.provider, self.store.sites, choice))

    def _submit(self, attempts):
        self.pending = attempts
        if self._waiting_since is None:
            self._waiting_since = time.monotonic()
        self.timer.start()
        self.jobs.submit([attempts], Attempts.prepare_next, self.prepared.emit)
        self.changed.emit()

    def _prepared(self, result):
        if result.token is not self.jobs.token:
            return
        self.jobs.cancel()
        attempts, self.pending = self.pending, None
        if result.error:
            self._indicator()
            self.failed.emit(result.error)
            self.changed.emit()
            return
        choice, source = result.value
        if choice.film.site not in self.store.sites:
            self._indicator()
            self.failed.emit("片源已变更，请重新选择。")
            self.changed.emit()
            return
        if self.keep and self.loaded:
            self.position, self.playing = self.player.position, self.player.is_playing
        self._save()
        self.attempts = attempts
        self.completed = False
        self.active, self.loading, self.loaded = choice, True, False
        try:
            accepted = self.media.open_catalog(source, choice.title, self.position, self.playing)
        except (OSError, ValueError, RuntimeError):
            accepted = False
        if not accepted:
            self._failed()
            return
        self.timeout.start(1000 * max(15, choice.film.site.timeout * 2))
        self.timer.start()
        self.changed.emit()

    def _ready(self):
        if (not self.loading or not self.media.gateway or self.player.is_loading
                or not self.player.has_media):
            return
        duration = self.player.duration
        if not self.player.seekable or not math.isfinite(duration) or duration <= 0:
            self._failed()
            return
        if self.attempts.count > 1 and different_duration(self.attempts.expected, duration):
            self.reset()
            self.failed.emit("备用线路时长与原片不符，请手动核对版本。")
            return
        self.attempts.expected = duration
        self.loading, self.loaded = False, True
        self._last_movement = time.monotonic()
        self._history_at = self._last_movement
        self._indicator()
        self.timeout.stop()
        self.ready.emit(self.active)
        self._save()
        self.changed.emit()

    def _indicator(self, text="", stalled=False):
        if self.stalled != stalled:
            self.stalled = stalled
            if stalled and self.active:
                self.provider.health.stalled(self.active.film.site)
            self.stall_changed.emit(stalled)
        if text != self._buffer_text:
            self._buffer_text = text
            self.indicator_changed.emit(text)
        if not text:
            self._waiting_since = None
            if not self.loaded and not self.busy:
                self.timer.stop()

    def finish(self, *, clock_ended=False):
        if (not self.loaded or self.busy or self.completed or (self.player.seek_to_end and not clock_ended)
                or not self.active or not self.media.gateway
                or self.media.gateway.failed.is_set()):
            return
        self.completed = True
        self.playing = False
        self._indicator()
        self._save()
        self.finished.emit(self.active)

    def _check(self):
        now = time.monotonic()
        if (not self.resolving and not self.pending and self.active
                and self.media.gateway and self.media.gateway.failed.is_set()):
            self._failed()
            return
        if self.busy:
            if self._waiting_since is None:
                self._waiting_since = now
            if now - self._waiting_since > .3:
                self._indicator("正在准备下一集…" if self.resolving else "正在载入影片…")
        elif self.loaded and self.player.has_media and not self.pending:
            position, playing = self.player.position, self.player.is_playing
            if self.player.at_end:
                if self.playing:
                    self.finish()
                if not self.busy:
                    self._indicator()
                return
            if self.completed and playing and position < self.player.duration - .25:
                self.completed = False
            if not playing or abs(position - self.position) > .01:
                self._last_movement = now
            if (self.playing and not playing) or (playing and now - self._history_at >= 15):
                self._save()
                self._history_at = now
            self.position, self.playing = position, playing
            if playing and (self.player.buffering or now - self._last_movement > 1.1):
                percent = self.player.buffer_percent
                self._indicator("正在缓冲" + ("  %d%%" % percent if 0 < percent < 100 else "…"), True)
            else:
                self._indicator()
        else:
            self._indicator()

    def _failed(self):
        if self.active:
            if self.resolving or self.pending:
                # The decoder still belongs to the previous selection. Let the
                # new request own the cover and jobs. If it is cancelled, the
                # next tick can recover the old stream, provided it is still open.
                if self.media.gateway:
                    self.media.gateway.failed.set()
                return
            attempts = self.attempts
            self.timer.stop()
            self.timeout.stop()
            self.loading = self.loaded = False
            self.active = self.attempts = None
            self._indicator()
            self.media.stop()
            self.keep = False
            self.recovering.emit()
            self._submit(attempts)

    def cancel(self):
        self.jobs.cancel()
        self.resolving = False
        self.pending = None
        if self.loading:
            self.timeout.stop()
            self.timer.stop()
            self.active, self.attempts, self.loading = None, None, False
            self.media.stop()
        self._indicator()
        self.changed.emit()

    def reset(self):
        self._save()
        self.cancel()
        self.timer.stop()
        self.timeout.stop()
        self.active, self.attempts, self.loaded = None, None, False
        self.completed = False

    def close(self):
        self.reset()
        self.jobs.close()
