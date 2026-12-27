"""Consent, local playback binding and readiness for the catalog_v1 extension."""
import math

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QInputDialog, QMenu, QMessageBox,
                               QPushButton, QVBoxLayout)

from app.catalog_protocol import CAPABILITY, QUEUE_CAPABILITY, same_work, selection
from app.sources.matching import different_duration, metadata, rank, unique_match
from app.ui.elided_title import ElidedTitle
from app.ui.shell import label


class CatalogRoom(QObject):
    def __init__(self, owner, catalog):
        super().__init__(owner)
        self.window, self.catalog, self.panel = owner, catalog, catalog.panel
        self.playback = catalog.playback
        self.playback.ready.connect(self._ready)
        self.playback.failed.connect(self._failed)
        self.playback.recovering.connect(self._recovering)
        self.playback.stall_changed.connect(self._stall)
        self.queue = catalog.queue
        self.auto_start = 0
        self.offer_timer = QTimer(self, singleShot=True, interval=12000)
        self.offer_timer.timeout.connect(self._offer_timeout)
        self.panel.together.clicked.connect(self.offer)
        self._build_banner()
        self.supported = self.owner = self.started = False
        self.number = self.highest = 0
        self.media = self.offered = self.state = None
        self.following = self.bound = self.automatic = False
        self.offset = 0
        self.counts = ""
        self.panel.episode.currentIndexChanged.connect(self._render)
        self._render()

    def _build_banner(self):
        layout = self.panel.selection_box
        self.heading = ElidedTitle()
        self.heading.setStyleSheet("font-weight:600; color:#f6f8fb;")
        info = QVBoxLayout()
        info.setSpacing(2)
        info.addWidget(self.heading)
        self.summary = label("", "subtle")
        info.addWidget(self.summary)
        layout.addLayout(info, 1)
        consent = QVBoxLayout()
        consent.setSpacing(4)
        self.consent = label("仅搜索本机片源，唯一匹配时载入视频。", "subtle", True)
        self.consent.setMaximumWidth(224)
        consent.addWidget(self.consent)
        self.continue_box = QCheckBox("同意后自动跟随房间列表连播")
        self.continue_box.setChecked(True)
        consent.addWidget(self.continue_box)
        layout.addLayout(consent)
        row = QHBoxLayout()
        self.action = QPushButton()
        self.action.setObjectName("primary")
        self.action.clicked.connect(self._action)
        self.manual = QPushButton("手选此集")
        self.manual.clicked.connect(self._use_selected)
        self.more = QPushButton("更多")
        menu = QMenu(self.more)
        self.attach = menu.addAction("用已打开的视频跟随")
        self.attach.triggered.connect(self._use_open_file)
        self.calibrate = menu.addAction("校准本机时间…")
        self.calibrate.triggered.connect(self._calibrate)
        self.decline = menu.addAction("退出跟随")
        self.decline.triggered.connect(self.detach)
        self.clear = menu.addAction("结束共同选片")
        self.clear.triggered.connect(lambda: self.send("catalog_clear"))
        self.more.setMenu(menu)
        row.addWidget(self.action, 1)
        row.addWidget(self.manual)
        row.addWidget(self.more)
        layout.addLayout(row)

    def _render(self):
        connected = self.supported and self.window._room_ready
        self.panel.together.setEnabled(connected and self.owner and not self.offered
                                       and self.panel.choice() is not None)
        self.panel.together.setToolTip("提交选片，影片就绪后再确认开始" if self.owner else
                                      "仅支持共同选片的房间房主可以发起")
        self.panel.selection.setVisible(bool(self.media))
        self.continue_box.setVisible(self.queue.available and not self.owner)
        if hasattr(self.window, "_catalog_button"):
            pending = self.media and (not self.following or (self.owner and self.bound and not self.started))
            self.window._catalog_button.setText("查看选片" if pending else "影视库")
            self.window._shell.library_button.setText("影视库  ·" if pending else "影视库")
        if not self.media:
            return
        info = " · ".join(str(self.media[key]) for key in (
            "title", "year", "season", "episode", "version", "language", "source_hint")
            if self.media[key])
        self.heading.setText(info)
        self.heading.setToolTip("房间选片 · " + info)
        self.summary.setText(self.counts if connected else "正在恢复房间…")
        self.clear.setVisible(self.owner)
        self.calibrate.setEnabled(self.bound and self.started)
        self.decline.setText("退出跟随" if self.following else "暂不跟随")
        self.panel.selection.setEnabled(connected)
        self.consent.setVisible(not self.following)
        self.manual.setVisible(not self.owner or not self.bound)
        if self.owner and not self.started and self.bound:
            self.action.setText("确认开始")
        elif self.bound:
            self.action.setText("正在跟随" if self.started else "等待房主开始")
        elif self.following:
            self.action.setText("正在匹配…")
        else:
            self.action.setText("同意并跟随" if not self.owner else "查找本机片源")
        self.action.setEnabled(not self.following or (self.owner and self.bound and not self.started))
        self.action.setToolTip("在本机允许快速检索的站点查找，同一版本唯一匹配时载入。"
                               if not self.following else "只同步播放进度，媒体由各自的片源提供。")

    def send(self, kind, **fields):
        if self.supported and self.window._room_ready:
            self.window._network.send(dict(type=kind, room=self.window._room_code,
                                           selection_id=self.number, **fields))

    def offer(self):
        choice = self.panel.choice()
        if not choice or not self.owner or not self.window._room_ready or self.offered:
            return
        try:
            duration = (self.window._player.duration if self.playback.loaded
                        and self.playback.active == choice else 0)
            data = metadata(choice, duration)
        except ValueError as exc:
            self.panel.message(str(exc))
            return
        if self.media and same_work(data, self.media):
            self._bind(choice)
            return
        self.offered = data, choice
        self.offer_timer.start()
        self.catalog._busy()
        self._render()
        self.send("catalog_select", media=data)
        self.panel.message("等待房间确认选片…", pending="offer")

    def withdraw_offer(self):
        # The server can still confirm a public selection after a local stop.
        # Revoke only the intent to open the corresponding private stream.
        if self.offered:
            self.offer_timer.stop()
            self.offered = None
            self.catalog._busy()
            self._render()

    def _offer_timeout(self):
        if self.offered:
            self.withdraw_offer()
            self.catalog._error("房间尚未确认选片，请核对最新选片后重试。")

    def _action(self, *, queued=False):
        if self.bound and self.owner and not self.started:
            self.send("catalog_start")
        elif not self.following and self.media:
            self.following = True
            if queued:
                self.playback.resolving_next()
            self.send("catalog_status", status="loading")
            self.panel.keyword.setText(self.media["title"])
            self.panel.scope.setCurrentIndex(0)
            self.catalog.find(quick=True)
            self._render()

    def candidates(self, films, incomplete=False):
        if not self.media or not self.following:
            return
        films.sort(key=lambda film: rank(self.media, film), reverse=True)
        self.panel.results.clear()
        for film in films:
            self.panel.add_film(film)
        match = None if incomplete else unique_match(self.media, films)
        if match:
            self.panel.results.setCurrentRow(films.index(match.film))
            self.panel.choose(match)
            self._bind(match, automatic=True)
        else:
            self._failed("无唯一匹配，请手选影片和剧集。" if films else
                         "未找到片源。可导入片源、手动搜索或打开本地视频。")

    def _use_selected(self):
        choice = self.panel.choice()
        if not self.media or not choice:
            self.panel.message("请先选择本机的影片、线路和剧集。")
            return
        number = self.number
        prompt = "请核对片名、版本和集数。\n用当前所选剧集跟随房间进度？"
        if QMessageBox.question(self.window, "确认跟随", prompt) == QMessageBox.Yes and self.number == number:
            self._bind(choice)

    def _use_open_file(self):
        player = self.window._player
        if (not player.has_media or player.is_loading or not player.seekable
                or not math.isfinite(player.duration) or player.duration <= 0):
            self.panel.message("请先手动打开可定位进度的视频。")
            return
        number = self.number
        prompt = "已核对当前视频和房间选片，开始跟随？"
        if QMessageBox.question(self.window, "确认跟随", prompt) != QMessageBox.Yes or self.number != number:
            return
        self.catalog._stop_search()
        self.playback.cancel()
        self.following, self.automatic = True, False
        self._ready(None)

    def _bind(self, choice, automatic=False):
        self.queue.stop()
        self.catalog._stop_search()
        self.following, self.bound, self.automatic = True, False, automatic
        self.window._playback.reset()
        self.send("catalog_status", status="loading")
        self.playback.start(choice, playing=False)
        self._render()

    def _ready(self, choice):
        if not self.following or not self.media:
            return
        if self.automatic and different_duration(self.media["duration"], self.window._player.duration):
            self.playback.suppress_history()
            self.playback.reset()
            self.window._media.stop()
            self._failed("实际时长相差较大，请核对版本后手选。")
            return
        self.bound = True
        self._report_ready()
        if self.owner and self.auto_start == self.number and not self.started:
            self.auto_start = 0
            self.send("catalog_start")
        if self.started:
            self.window._apply_room_state(self.state, force=True)
            self.window._network.send({"type": "load"})
            if self.panel.isVisible():
                self.window._switch_page(1)
        else:
            self.window._player.pause()
        self._render()

    def _report_ready(self):
        duration = self.window._player.duration
        details = {"duration": duration} if self.owner and 0 < duration <= 86400 else {}
        self.send("catalog_status", status="ready", **details)

    def _stall(self, stalled):
        network = self.window._network
        was_waiting = bool(network.buffering_at)
        network.buffering_at = None
        if (not self.queue.available or not self.bound or not self.started
                or not self.window._room_ready or self.window._closing):
            return
        if stalled and self.state:
            network.buffering_at = (self.number, self.state["version"])
        elif was_waiting and self.playback.loaded and not self.playback.completed:
            network.send({"type": "load"})

    def _failed(self, message):
        if self.following:
            self.following = self.bound = self.automatic = False
            if self.playback.resolving:
                self.playback.cancel()
            self.send("catalog_status", status="failed")
            self.window._playback.reset()
            self.panel.message(message)
            self.window._room_panel.set_status(message, "#b36b4a")
            self._render()

    def _recovering(self):
        self.panel.message("线路中断，正在重试…", pending="playback")
        if self.following:
            self.bound = False
            self.window._playback.reset()
            self.send("catalog_status", status="loading")
            self._render()

    def _calibrate(self):
        number = self.number
        offset, ok = QInputDialog.getDouble(self.window, "本机校准", "本机比房间提前的秒数（负值表示延后）",
                                            self.offset, -300, 300, 2)
        if ok and number == self.number and self.bound:
            self.offset = offset
            self.window._apply_room_state(self.state, force=True)

    def detach(self):
        self.withdraw_offer()
        if not self.number:
            return
        self._release(stop=False)
        self.send("catalog_status", status="declined")
        self._render()

    def _release(self, *, stop):
        self.window._network.buffering_at = None
        self.auto_start = 0
        if stop:
            self.catalog.discard_room_results()
        if self.catalog.match_id:
            self.catalog._stop_search()
        if self.following:
            self.following = self.bound = self.automatic = False
            if stop:
                self.playback.reset()
                self.window._media.stop()
            else:
                self.playback.cancel()
            self.window._playback.reset()
        self.offset = 0

    def reset(self):
        self.withdraw_offer()
        self._release(stop=True)
        self.supported = self.owner = self.started = False
        self.number = self.highest = 0
        self.media = self.offered = self.state = None
        self.queue.configure(False)
        self.continue_box.setChecked(True)
        self._render()

    def disconnected(self):
        self.withdraw_offer()
        self.queue.clear_command()
        self.window._network.buffering_at = None
        self.queue.changed.emit()
        if self.following and not self.bound:
            self._release(stop=False)
        self._render()

    def joined(self, msg):
        self.supported = (isinstance(msg.get("capabilities"), list)
                          and CAPABILITY in msg["capabilities"] and isinstance(msg.get("catalog"), dict))
        if not self.supported:
            self.reset()
            return
        self.queue.configure(QUEUE_CAPABILITY in msg["capabilities"], msg.get("resumed"))
        self.update(msg)
        if msg.get("resumed") and self.bound:
            self._report_ready()

    def update(self, msg):
        if not self.supported or msg.get("room") != self.window._room_code:
            return
        snapshot = msg.get("catalog")
        if not isinstance(snapshot, dict):
            return
        number = snapshot.get("selection_id")
        revision = snapshot.get("revision", number)
        if (type(number) is not int or not 0 <= number < 2**53 or
                type(revision) is not int or not self.highest <= revision < 2**53 or
                (number and number != revision) or
                (number and number != self.number and number <= self.highest) or
                (number == self.number and self.started and snapshot.get("started") is not True)):
            return
        try:
            media = selection(snapshot.get("media")) if number else None
        except ValueError:
            return
        if number == self.number and self.media != media:
            # A host can replace the listing's estimate with mpv's measured duration.
            if not number or dict(self.media, duration=media["duration"]) != media:
                return
            self.media = media
            if (self.automatic and self.bound
                    and different_duration(media["duration"], self.window._player.duration)):
                self.playback.suppress_history()
                self.playback.reset()
                self.window._media.stop()
                self._failed("与房主实测时长相差较大，请核对版本后手选。")
        self.owner = snapshot.get("owner") is True
        counts = [value if type(value) is int and 0 <= value <= 9999 else 0
                  for value in (snapshot.get(key) for key in ("ready", "total", "legacy", "failed"))]
        ready, total, legacy, failed = counts
        self.counts = "%d/%d 已就绪" % (ready, total)
        if legacy:
            self.counts += " · %d 人需手选" % legacy
        if failed:
            self.counts += " · %d 人未匹配" % failed
        changed = number != self.number
        through_queue = bool(changed and number and self.queue.available and snapshot.get("from_queue") is True)
        continuing = (through_queue and self.following and self.bound and self.started and
                      self.continue_box.isChecked() and self.number == snapshot.get("continues_from"))
        if changed:
            self._release(stop=True)
            self.window._playback.reset()
            self.number = number
            self.media, self.state = media, None
            if number:
                self.window._room_panel.set_status("收到房间选片，请到影视库查看。")
        self.highest = revision
        was_started = self.started and not changed
        self.started = bool(number and snapshot.get("started") is True)
        self.queue.snapshot(snapshot)
        offered = self.offered
        if changed:
            self.withdraw_offer()
        if changed and not through_queue and self.owner and offered and offered[0] == self.media:
            self._bind(offered[1])
        elif through_queue and self.owner and self.queue.request:
            expected = self.queue.request[0]
            choice = self.queue.requested_choice(media)
            if same_work(expected, media):
                self.auto_start = number
                if choice and choice.film.site in self.catalog.store.sites:
                    self._bind(choice)
                else:
                    self._action(queued=True)
        elif continuing and not self.owner:
            self._action(queued=True)
        if changed:
            self.queue.clear_command()
            self.queue.changed.emit()
        self._render()
        if msg.get("type") == "catalog_state" and self.number:
            self.window._apply_room_state(msg.get("state"))
        if self.started and not was_started and self.bound and self.panel.isVisible():
            self.window._switch_page(1)

    def filter_state(self, state):
        if (not isinstance(state, dict) or type(state.get("selection_id", 0)) is not int
                or state.get("selection_id", 0) != self.number):
            return None
        if not self.number:
            return state
        if (type(state.get("version")) is not int or type(state.get("position")) not in (float, int)
                or type(state.get("server_time", 0)) not in (float, int)
                or not 0 <= state["position"] < 2**53 or not 0 <= state.get("server_time", 0) < 2**53):
            return None
        if self.state and (state["version"], state.get("server_time", 0)) < (
                self.state["version"], self.state.get("server_time", 0)):
            return None
        self.state = state
        if self.playback.stalled and self.bound:
            self._stall(True)
        if not self.started or not self.bound:
            return None
        position = state["position"] + self.offset
        # A post-buffer correction to the final frame is not a manual scrub.
        # Only the bound host can advance, using this accepted clock version.
        if (self.owner and self.queue.available and not self.playback.stalled
                and state.get("clock_ended") is True and state.get("playing") is True
                and 0 < self.window._player.duration <= position):
            self.playback.finish(clock_ended=True)
        return dict(state, position=position)

    def send_control(self, message):
        if self.number:
            if not self.bound or not self.started:
                return
            message = dict(message, selection_id=self.number)
            if "position" in message:
                message["position"] = max(0, message["position"] - self.offset)
        self.window._network.send(message)
