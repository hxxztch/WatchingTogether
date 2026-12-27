"""Coordinate the local library page, independent viewing and shared playback."""
from dataclasses import replace

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QMessageBox

from app.catalog_protocol import episode_key
from app.sources.config import SourceStore
from app.sources.provider import Provider
from app.sources.records import Records
from app.sources.search import Jobs, Search
from app.sources.transport import SourceError
from app.ui.catalog_art import Artwork
from app.ui.catalog_home import CatalogHome
from app.ui.catalog_panel import CatalogPanel
from app.ui.catalog_playback import CatalogPlayback
from app.ui.catalog_queue import CatalogQueue
from app.ui.catalog_queue_view import QueueView
from app.ui.catalog_room import CatalogRoom
from app.ui.source_dialog import SourceDialog

MAX_HITS = 1000


class CatalogController(QObject):
    batch = Signal(object)
    detailed = Signal(object)

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.store, self.provider, self.records = SourceStore(), Provider(), Records()
        self.search = Search(self.provider)
        self.detail = Jobs()
        self.playback = CatalogPlayback(owner, self.provider, self.records, self.store)
        self.batch.connect(self._batch, Qt.QueuedConnection)
        self.detailed.connect(self._detailed, Qt.QueuedConnection)
        self.remaining = self.page = self.match_id = 0
        self.hits, self.errors = [], []
        self.room_results = self.truncated = False
        self.query, self.scope = "", ""
        self.record = None
        self.resume = False
        self._detail_hint = ""
        self.art = Artwork(self, self.provider)
        self.panel = panel = CatalogPanel(self.art)
        self.home = CatalogHome(self)
        panel.set_sites(self.store.sites)
        panel.manage.clicked.connect(self.manage)
        panel.keyword.returnPressed.connect(self.find)
        panel.search.clicked.connect(self.find)
        panel.cancel.clicked.connect(self.cancel)
        panel.back.clicked.connect(lambda: self.find(page=self.page - 1))
        panel.forward.clicked.connect(lambda: self.find(page=self.page + 1))
        panel.results.currentItemChanged.connect(self._selected)
        panel.results.itemClicked.connect(self._reselect)
        panel.results.itemActivated.connect(self._reselect)
        panel.detail_back.clicked.connect(self._back)
        panel.body.currentChanged.connect(self._pane_changed)
        panel.queue_returned.connect(self._restore_notice)
        panel.play.clicked.connect(self.play)
        panel.star.clicked.connect(self._star)
        panel.view.currentIndexChanged.connect(self._view)
        panel.view.reselected.connect(lambda: self._back(top=True))
        panel.clear_records.clicked.connect(self._clear_records)
        self.playback.changed.connect(self._busy)
        self.playback.ready.connect(self._playing)
        self.playback.failed.connect(self._error)
        self.queue = CatalogQueue(self)
        self.room = CatalogRoom(owner, self)
        self.queue_view = QueueView(self)
        self.queue.changed.connect(self._busy)
        owner._media.manual_requested.connect(self.room.detach)
        owner._media.manual_requested.connect(self.cancel)

    def _busy(self):
        if not self.playback.busy:
            self.panel.dismiss("playback")
        if not self.queue.target:
            self.panel.dismiss("next")
        if not self.room.offered:
            self.panel.dismiss("offer")
        self.panel.cancel.setVisible(bool(self.remaining or self.detail.token or self.room.offered
                                          or self.playback.busy or self.queue.target or self.home.remaining))

    def discover(self):
        self.home.discover()

    def enter(self, queue=False):
        self.art.active = True
        if self.playback.loaded:
            self.playback._save()
        if queue:
            if self.panel.body.currentWidget() is not self.panel.queue_page:
                self.panel.show_queue()
            self.queue_view.render()
        elif self.panel.home_scroll.isVisible():
            self.discover()
        self.art.changed.emit()

    def leave(self):
        self.art.suspend()
        self.home.cancel()
        if not self.match_id:
            unfinished = self.remaining or (self.detail.token and self.panel.film and not self.panel.film.lines)
            self._stop_search()
            if unfinished:
                if self.panel.view.currentIndex() == 0:
                    self._summary()
                else:
                    self.panel.message("")
            self._pages()
        self.resume = False

    def _pane_changed(self):
        if self.panel.body.currentWidget() is not self.panel.details:
            self.resume = False

    def _back(self, *, top=False):
        self.detail.cancel()
        self.resume = False
        self.panel.set_film(None)
        self.panel.show_view()
        self._restore_notice()
        if top and self.panel.view.currentIndex() == 3:
            self.panel.home_scroll.verticalScrollBar().setValue(0)
        self._busy()

    def _restore_notice(self):
        if self.panel.body.currentWidget() is self.panel.details:
            self.panel.message(self._detail_hint)
        elif self.panel.view.currentIndex() == 3:
            self.discover()
        elif self.panel.view.currentIndex() == 0:
            if self.page:
                self._summary()
            else:
                self.panel.message("输入片名，按回车搜索。")
        else:
            self.panel.message("本机记录 · %d 条" % self.panel.results.count())

    def _error(self, message):
        self.panel.message(message)
        self.owner._room_panel.set_status(message, "#b36b4a")

    def _stop_search(self):
        self.search.cancel()
        if self.detail.token and self.panel.film and not self.panel.film.lines:
            self.panel.set_film(None)
        self.detail.cancel()
        self.resume = False
        self.remaining = self.match_id = 0
        self._busy()

    def cancel(self):
        self.room.withdraw_offer()
        self.queue.cancel()
        self.home.cancel()
        if self.match_id or (self.room.following and self.playback.busy):
            self.room.detach()
        self._stop_search()
        self.playback.cancel()
        self.panel.message("已取消")
        self._pages()

    def discard_room_results(self):
        if not self.room_results:
            return
        self.room_results = False
        self._stop_search()
        if self.panel.keyword.text() == self.query:
            self.panel.keyword.clear()
        self.hits, self.errors, self.query, self.page = [], [], "", 0
        if self.panel.view.currentIndex() == 0:
            self.panel.results.clear()
            self.panel.set_film(None)
            self.panel.message("输入片名，按回车搜索。")
            self._pages()

    def manage(self):
        dialog = SourceDialog(self.store, self.provider, self.owner)
        dialog.sites_changed.connect(self._sites_changed)
        dialog.exec()
        dialog.deleteLater()
        self.discover()

    def _sites_changed(self):
        # The modal dialog runs a nested event loop. Revoke access immediately.
        self.provider.health.forget(self.store.sites)
        self.home.reset()
        self.cancel()
        if self.playback.active and self.playback.active.film.site not in self.store.sites:
            self.owner._on_stop()
        elif self.playback.attempts:
            self.playback.attempts.sites = self.store.sites
        self.hits.clear()
        self.page = 0
        self.panel.set_sites(self.store.sites)
        self._view()

    def _pages(self):
        panel = self.panel
        panel.back.setEnabled(self.page > 1 and not self.remaining)
        panel.forward.setEnabled(bool(self.hits) and self.page < 9999 and not self.remaining)

    def find(self, *, page=None, quick=False):
        panel = self.panel
        if not quick and self.match_id:
            self.room.detach()
        if page is None:
            page = 1
            self.query = panel.keyword.text().strip()
            self.scope = panel.scope.currentData()
        if not self.query:
            panel.message("请输入片名。")
            return
        self._stop_search()
        self.home.cancel()
        self.hits, self.errors = [], []
        self.room_results, self.truncated = quick, False
        self.page = page
        panel.view.setCurrentIndex(0)
        panel.show_view()
        panel.results.clear()
        panel.set_film(None)
        self.record = None
        targets = [site for site in self.store.sites if not self.scope or site.key == self.scope]
        self.match_id = self.room.number if quick else 0
        self.remaining = self.search.start(targets, self.query, page, self.batch.emit,
                                           quick=quick, match=self.room.media if quick else None)
        panel.message("正在搜索 %d 个站点…" % self.remaining if self.remaining
                      else "没有可用站点，请先导入或启用片源。")
        self._busy()
        self._pages()
        if quick and not self.remaining:
            self.match_id = 0
            self.room.candidates([])

    def _batch(self, result):
        if result.token is not self.search.token:
            return
        self.remaining -= 1
        if result.error:
            self.errors.append(result.item.name + " · " + result.error)
        else:
            for film in result.value:
                if len(self.hits) >= MAX_HITS:
                    self.truncated = True
                    break
                self.hits.append(film)
                self.panel.add_film(film)
        if not self.detail.token and self.panel.body.currentWidget() is self.panel.search_page:
            self._summary()
        self._busy()
        self._pages()
        if not self.remaining and self.match_id and self.match_id == self.room.number:
            self.match_id = 0
            self.room.candidates(self.hits, incomplete=self.truncated or bool(self.errors))

    def _summary(self):
        summary = "第 %d 页 · %d 条" % (self.page, len(self.hits))
        if self.remaining:
            summary += " · 还剩 %d 站" % self.remaining
        elif self.errors:
            summary += " · %d 站失败" % len(self.errors)
        elif self.truncated:
            summary = "结果较多，仅显示前 %d 条，请缩小范围。" % MAX_HITS
        elif not self.hits:
            summary = "本页未找到影片，试试其他片名。"
        self.panel.message(summary, "\n".join(self.errors))

    def _reselect(self, item):
        if self.panel.body.currentWidget() is self.panel.search_page and not self.detail.token:
            self._selected(item)

    def _selected(self, item, previous=None):
        if item is not None:
            self.open_film(item.data(Qt.UserRole), item.data(Qt.UserRole + 1))

    def open_film(self, film, record=None, resume=False):
        if self.match_id:
            self.room.detach()
        self.detail.cancel()
        self.record, self.resume = record, resume
        if film is None or film.site not in self.store.sites or not film.site.enabled:
            self.panel.message("请先启用对应站点，或搜索其他版本。")
            return
        self._show_film(film)
        if not film.lines or (not self.room_results and (not film.overview or not film.duration or not film.rating)):
            if not film.lines:
                self._detail_message("正在核对影片和线路…")
            self.detail.submit([film], lambda f, token: self.provider.detail(
                f, token, refresh=True, information=True), self.detailed.emit)
        self._busy()

    def _detailed(self, result):
        if result.token is not self.detail.token:
            return
        self.detail.cancel()
        self._busy()
        if self.panel.film != result.item:
            return
        if result.error:
            self.resume = False
            if not result.item.lines:
                self._detail_message(result.error)
        elif result.item.lines:
            # An optional metadata fetch must not change the user's line or episode.
            film = replace(result.value, lines=result.item.lines, invalid=result.item.invalid)
            self.home.remember(film)
            self.panel.show_info(film)
        else:
            foreground = self.panel.body.currentWidget() is self.panel.details
            self._show_film(result.value, reveal=foreground)
            resume, self.resume = self.resume, False
            if foreground and resume and self.panel.choice():
                self.play()

    def _show_film(self, film, *, reveal=True):
        panel = self.panel
        self.home.remember(film)
        panel.set_film(film, reveal=reveal)
        if self.record and self.record.episode:
            panel.line.setCurrentText(self.record.line)
            panel.select_episode(self.record.episode)
        panel.star.setText("已收藏" if self.records.starred(film) else "收藏")
        hint = "%d 条线路" % len(film.lines)
        if film.invalid:
            hint += " · 跳过 %d 个无效地址" % film.invalid
        if not film.lines:
            hint = "暂无可用线路，可尝试其他片源"
        self._detail_message(hint)

    def _detail_message(self, hint):
        self._detail_hint = hint
        if self.panel.body.currentWidget() is self.panel.details:
            self.panel.message(hint)

    def play(self):
        choice = self.panel.choice()
        if choice is None:
            return
        self.room.withdraw_offer()
        previous = self.playback.active
        keep = previous and previous.identity == choice.identity
        if self.room.following:
            if keep:
                self.room._bind(choice)
                return
            self.room.detach()
        position = 0
        if self.record and episode_key(self.record.episode) == episode_key(choice.episode.label):
            position = self.record.position
        self.queue.begin_local()
        self.playback.start(choice, position=position, keep=keep)
        if self.playback.busy:
            self.panel.message("正在验证播放地址…", pending="playback")
        self.owner._switch_page(1)

    def _playing(self, choice):
        self.home.remember(replace(choice.film, duration=self.owner._player.duration))
        reason = self.playback.attempts.reason
        current = self.panel.choice()
        if (current and current.identity == self.playback.attempts.original.identity
                and self.panel.body.currentWidget() is self.panel.details):
            if reason:
                self.panel.choose(choice)
                self.panel.star.setText("已收藏" if self.records.starred(choice.film) else "收藏")
            self.panel.message((reason or "正在播放") + " · " + choice.line.name)
        self.owner._empty_stage.hide()
        self.queue_view.render()

    def _view(self):
        panel = self.panel
        if self.match_id:
            self.room.detach()
        index = panel.view.currentIndex()
        self.home.cancel()
        self._stop_search()
        panel.results.clear()
        panel.set_film(None)
        panel.show_view()
        self.record = None
        if index == 3:
            self.home.render()
            panel.home_scroll.verticalScrollBar().setValue(0)
            if panel.isVisible() and not self.owner.isHidden():
                self.discover()
            return
        if not index:
            for film in self.hits:
                panel.add_film(film)
            if self.page:
                self._summary()
            self._pages()
            return
        records = self.records.recent if index == 1 else self.records.favorites
        by_key = {site.key: site for site in self.store.sites}
        for record in records:
            site = by_key.get(record.key)
            if site:
                extra = record.episode
                if record.position:
                    extra += "  %02d:%02d" % divmod(record.position, 60)
                panel.add_film(self.home.known.get(record.identity, record.film(site)), extra, record)
        panel.message("本机记录 · %d 条" % panel.results.count() if panel.results.count()
                      else "这里还没有可用记录。")

    def _star(self):
        self.star_film(self.panel.film)

    def star_film(self, film):
        if not film:
            return
        try:
            self.records.toggle(film)
            self.home._like()
            if self.panel.view.currentIndex() == 2:
                self._view()
            elif self.panel.film:
                self.panel.star.setText("已收藏" if self.records.starred(self.panel.film) else "收藏")
        except SourceError as exc:
            self._error(str(exc))

    def _clear_records(self):
        if QMessageBox.question(self.owner, "清空历史", "清空本机的影视库观看历史？") == QMessageBox.Yes:
            try:
                self.records.clear()
                self.playback.suppress_history()
                self._view()
            except SourceError as exc:
                self._error(str(exc))

    def close(self):
        self.home.close()
        self.art.close()
        self.queue.close()
        self.search.close()
        self.detail.close()
        self.playback.close()
