"""Independent local and room queues. Only the room creator advances a shared list."""
from PySide6.QtCore import QObject, Qt, QTimer, Signal

from app.catalog_protocol import QUEUE_LIMIT, queue_items, revision, same_work
from app.sources.catalog import Choice
from app.sources.matching import episode_on, metadata
from app.sources.records import Record
from app.sources.search import Jobs
from app.sources.transport import SourceError


class CatalogQueue(QObject):
    changed = Signal()
    resolved = Signal(object)

    def __init__(self, catalog):
        super().__init__(catalog)
        self.catalog, self.records, self.playback = catalog, catalog.records, catalog.playback
        self.available = self.shared = self.local_play = False
        self.revision = 0
        self.remote = []
        self.owned = []
        self.request = None
        self.saving = False
        self.after_edit = None
        self.deadline = QTimer(self, singleShot=True, interval=12000)
        self.deadline.timeout.connect(self._timed_out)
        self.target = None
        self.jobs = Jobs()
        self.resolved.connect(self._resolved, Qt.QueuedConnection)
        self.playback.ready.connect(self._ready)
        self.playback.finished.connect(self._finished)
        self.playback.failed.connect(self._failed)
        self.playback.media.manual_requested.connect(self.stop)

    @property
    def room(self):
        return self.catalog.room

    @property
    def items(self):
        return self.remote if self.shared else self.records.pending

    @property
    def editable(self):
        if self.shared:
            return (self.available and self.room.owner and self.catalog.owner._room_ready
                    and not self.saving and not self.request)
        return not self.target

    def set_shared(self, shared):
        self.shared = self.available and shared
        self.changed.emit()

    def configure(self, available, resumed=False):
        if not available or not resumed:
            self.remote = []
            self.revision = 0
            self.owned.clear()
            self.clear_command()
            self.shared = available
        self.available = available
        self.changed.emit()

    def clear_command(self):
        self.deadline.stop()
        self.saving = False
        self.after_edit = None
        self.request = None

    def _timed_out(self):
        self.clear_command()
        self.changed.emit()
        self.catalog._error("房间尚未确认列表操作，请核对最新顺序后重试。")

    def snapshot(self, data):
        if not self.available:
            return
        rev = data.get("queue_revision")
        if not revision(rev) or rev < self.revision or "queue" not in data:
            return
        try:
            items = queue_items(data["queue"])
        except ValueError:
            return
        confirmed = self.saving and rev > self.revision
        self.remote, self.revision = items, rev
        media = self.room.media
        self.owned = [(info, choice) for info, choice in self.owned
                      if (media and same_work(info, media)) or any(same_work(info, i) for i in items)]
        if confirmed:
            end = self.after_edit
            self.clear_command()
            state = self.room.state or {}
            if (end == (self.room.number, state.get("version")) and self.playback.completed
                    and self.room.bound and self.room.started and state.get("playing")):
                self._next_shared(True)
        self.changed.emit()

    def requested_choice(self, media):
        # Never treat a server snapshot as user consent to open a new stream.
        if not self.request:
            return None
        expected, choice = self.request
        self.clear_command()
        return choice if media and same_work(expected, media) else None

    def _save(self, items):
        if self.shared:
            self.saving = True
            self.deadline.start()
            self.room.send("catalog_queue", items=items, queue_revision=self.revision)
            self.changed.emit()
            return
        try:
            self.records.replace_pending(items)
            self.changed.emit()
        except SourceError as error:
            self.catalog._error(str(error))
            return False
        return True

    def add(self, choices):
        if not self.editable:
            return
        items = list(self.items)
        previous = len(items)
        bindings = []
        try:
            for choice in choices:
                if len(items) >= QUEUE_LIMIT:
                    break
                if self.shared:
                    info = metadata(choice)
                    if ((self.room.media and same_work(self.room.media, info))
                            or any(same_work(info, item) for item in items)):
                        continue
                    bindings.append((info, choice))
                    items.append(info)
                else:
                    if ((self.local_play and self.playback.active and self.playback.active.identity == choice.identity)
                            or any(item.episode_id == choice.identity for item in items)):
                        continue
                    items.append(Record.from_choice(choice))
        except ValueError as error:
            self.catalog._error(str(error))
            return
        if len(items) > previous:
            if self.shared:
                self.owned = [(i, c) for i, c in self.owned if not any(same_work(i, b) for b, _ in bindings)]
                self.owned = (self.owned + bindings)[-QUEUE_LIMIT:]
            if self._save(items) is not False:
                self.catalog.panel.message("已提交到房间列表" if self.shared else
                                           "已加入本机待播放，共 %d 项" % len(items))
        elif len(items) == QUEUE_LIMIT:
            self.catalog.panel.message("待播放列表已满，最多 %d 项。" % QUEUE_LIMIT)
        else:
            self.catalog.panel.message("该剧集正在播放或已在列表。")

    def move(self, index, delta):
        items = list(self.items)
        target = index + delta
        if self.editable and 0 <= index < len(items) and 0 <= target < len(items):
            items.insert(target, items.pop(index))
            self._save(items)

    def remove(self, index):
        items = list(self.items)
        if self.editable and 0 <= index < len(items):
            items.pop(index)
            self._save(items)

    def clear(self):
        if self.editable and self.items:
            self._save([])

    def advance(self):
        if not self.editable or not self.items:
            return
        if self.shared:
            self._next_shared(False)
        else:
            if self.room.following:
                self.room.detach()
            self._next_local()

    def _next_shared(self, completed):
        if self.request or not (self.available and self.room.owner and self.catalog.owner._room_ready):
            return
        if self.saving:
            if completed:
                self.after_edit = self.room.number, (self.room.state or {}).get("version")
            return
        if self.remote:
            expected = self.remote[0]
            choice = next((choice for info, choice in self.owned if same_work(info, expected)), None)
            self.request = expected, choice
            self.deadline.start()
        self.room.send("catalog_next", completed=completed, queue_revision=self.revision,
                       version=(self.room.state or {}).get("version", 0))
        self.changed.emit()

    def _next_local(self):
        if self.target or not self.records.pending:
            return
        self.room.withdraw_offer()
        target = self.records.pending[0]
        site = next((s for s in self.catalog.store.sites if s.key == target.key and s.enabled), None)
        if not site:
            self.catalog._error("请启用对应片源，或从待播放列表移除此集。")
            return
        self.playback.resolving_next()
        self.target = target
        self.catalog.panel.message("正在检查下一集…", pending="next")
        self.jobs.submit([target.film(site)], self.catalog.provider.detail, self.resolved.emit)
        self.changed.emit()

    def _resolved(self, result):
        if result.token is not self.jobs.token:
            return
        self.jobs.cancel()
        target = self.target
        if not target or not self.records.pending or target != self.records.pending[0]:
            self.cancel()
            return
        if not result.error and result.value.site in self.catalog.store.sites:
            film = result.value
            for line in film.lines:
                if line.name != target.line:
                    continue
                ep = episode_on(line, target.episode)
                if not ep and len(line.episodes) == 1 and line.episodes[0].label == target.episode:
                    ep = line.episodes[0]
                if ep:
                    self.local_play = True
                    self.playback.start(Choice(film, line, ep))
                    return
        self._failed()
        self.catalog._error(result.error or "剧集或线路已变化，请重新选集。")

    def begin_local(self):
        self.cancel()
        self.local_play = True

    def stop(self):
        self.cancel()
        self.local_play = False

    def cancel(self):
        self.jobs.cancel()
        if self.target and self.playback.resolving:
            self.playback.cancel()
        self.target = None
        self.after_edit = None
        self.request = None
        if not self.saving:
            self.deadline.stop()
        self.changed.emit()

    def _failed(self, message=""):
        if self.target:
            self.cancel()

    def _ready(self, choice):
        if not self.local_play or self.room.following:
            return
        # Recovery may change the site or line. Only the original request
        # identifies the queue item whose decoder actually became ready.
        attempts = self.playback.attempts
        if not attempts or self.playback.resolving or self.playback.active != choice:
            return
        target = self.target or Record.from_choice(attempts.original)
        if target.episode_id != attempts.original.identity:
            return
        self.target = None
        items = [old for old in self.records.pending if old.episode_id != target.episode_id]
        if items != self.records.pending:
            try:
                self.records.replace_pending(items)
            except SourceError as exc:
                self.local_play = False
                self.catalog._error(str(exc))
        self.changed.emit()

    def _finished(self, choice):
        if self.room.following:
            if (self.room.owner and self.room.started and self.room.bound and self.room.state
                    and self.room.state.get("playing")):
                self._next_shared(True)
        elif self.local_play and self.records.pending:
            self._next_local()
        self.changed.emit()

    def close(self):
        self.clear_command()
        self.stop()
        self.jobs.close()
