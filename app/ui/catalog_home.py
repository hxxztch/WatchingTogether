"""Home shelf data is local to this device and loaded only when the user enters the library."""
from collections import OrderedDict
from dataclasses import replace
from datetime import date
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from app.sources.catalog import recommendations
from app.sources.search import Jobs

BATCH = 6
CACHE_SECONDS = 15 * 60


class CatalogHome(QObject):
    received = Signal(object)

    def __init__(self, catalog):
        super().__init__(catalog)
        self.catalog, self.panel = catalog, catalog.panel
        self.jobs = Jobs(3)
        self.received.connect(self._received, Qt.QueuedConnection)
        self.entries = {}
        self.known = OrderedDict()
        self.checked = 0
        self.day = self.scope = None
        self.offset = self.remaining = self.failures = 0
        self.redraw = QTimer(self, singleShot=True, interval=90)
        self.redraw.timeout.connect(self.render)
        self.panel.refresh.clicked.connect(lambda: self.discover(refresh=True))
        self.panel.scope.activated.connect(self._scope_changed)
        hero = self.panel.hero
        hero.cta.clicked.connect(self._feature)
        hero.like.clicked.connect(lambda: catalog.star_film(hero.film))
        hero.prev.clicked.connect(self._like)
        hero.next.clicked.connect(self._like)
        for shelf in self.panel.daily, self.panel.high, self.panel.recent:
            shelf.itemClicked.connect(catalog._selected)
            shelf.itemActivated.connect(catalog._selected)

    def _feature(self):
        hero = self.panel.hero
        if not hero.film:
            if self.panel.scope.count() <= 1:
                self.catalog.manage()
            else:
                self.discover(refresh=True)
        elif (hero.record and self.catalog.playback.loaded and self.catalog.playback.active
              and hero.record.episode_id == self.catalog.playback.active.identity):
            self.catalog.owner._switch_page(1)
            if not self.catalog.owner._player.is_playing:
                self.catalog.owner._on_toggle_play()
        else:
            self.catalog.open_film(hero.film, hero.record, resume=bool(hero.record))

    def _like(self):
        hero = self.panel.hero
        hero.like.setText("已收藏" if hero.film and self.catalog.records.starred(hero.film) else "收藏")

    def remember(self, film):
        key = film.site.key, film.vod_id
        self.known[key] = replace(film, lines=())
        self.known.move_to_end(key)
        while len(self.known) > 120:
            self.known.popitem(last=False)

    def _scope_changed(self):
        if self.panel.home_scroll.isVisible():
            self.discover()

    def cancel(self):
        if self.remaining:
            self.checked = 0
        self.jobs.cancel()
        self.redraw.stop()
        self.remaining = 0
        self.panel.refresh.setEnabled(self.panel.scope.count() > 1)

    def reset(self):
        self.cancel()
        self.checked = self.offset = self.failures = 0
        self.known.clear()
        self.entries.clear()
        self.catalog.art.suspend(clear=True)
        self.catalog.art.active = self.panel.isVisible()

    def discover(self, refresh=False):
        if not self.panel.isVisible() or not self.panel.home_scroll.isVisible():
            return
        scope = self.panel.scope.currentData()
        if scope != self.scope:
            self.cancel()
            self.scope = scope
            self.entries.clear()
            self.checked = self.offset = self.failures = 0
        if not refresh and (self.remaining or (time.monotonic() - self.checked < CACHE_SECONDS
                                               and self.day == date.today())):
            self.render()
            return
        self.cancel()
        self.failures = 0
        sites = [s for s in self.catalog.store.sites if s.allows() and (not scope or s.key == scope)]
        if sites:
            if refresh:
                self.offset = (self.offset + BATCH) % len(sites)
                self.catalog.art.errors.clear()
            sites = (sites[self.offset:] + sites[:self.offset])[:BATCH]
            self.panel.refresh.setEnabled(False)
            self.remaining = self.jobs.submit(sites, lambda s, token: self.catalog.provider.discover(s, 1, token),
                                             self.received.emit)
        self.render()

    def _received(self, result):
        if result.token is not self.jobs.token:
            return
        self.remaining -= 1
        if result.error:
            self.failures += 1
        else:
            self.entries[result.item] = result.value[:60]
            while len(self.entries) > BATCH:
                self.entries.pop(next(iter(self.entries)))
        if not self.remaining:
            self.jobs.cancel()
            self.checked = time.monotonic()
            self.day = date.today()
            self.panel.refresh.setEnabled(True)
        if not self.redraw.isActive():
            self.redraw.start()

    def resume_rows(self):
        sites = {s.key: s for s in self.catalog.store.sites if s.enabled}
        rows = []
        for rec in self.catalog.records.recent:
            if rec.completed or not rec.episode or rec.key not in sites:
                continue
            film = self.known.get(rec.identity)
            if film is None or film.title != rec.title:
                film = rec.film(sites[rec.key])
            rows.append((film, rec))
            if len(rows) == 12:
                break
        return rows

    def render(self):
        p = self.panel
        if p.body.currentWidget() is not p.home_scroll:
            return
        recent = self.resume_rows()
        daily, high = recommendations(film for films in self.entries.values() for film in films)
        featured = recent[:1]
        for film in daily:
            if not any(f.title == film.title and f.year == film.year for f, _ in featured):
                featured.append((film, None))
            if len(featured) == 3:
                break
        p.hero.display(featured, p.scope.count() > 1, bool(self.remaining))
        self._like()
        for shelf, rows in ((p.recent, recent), (p.daily, [(f, None) for f in daily]),
                            (p.high, [(f, None) for f in high])):
            offset = shelf.horizontalScrollBar().value()
            shelf.clear()
            for film, record in rows:
                shelf.add(film, record=record)
            shelf.parentWidget().setVisible(bool(rows))
            shelf.horizontalScrollBar().setValue(offset)
        if self.remaining:
            p.message("正在读取推荐…")
        elif self.failures:
            p.message("%d 个站点未响应，可在片源管理中检测" % self.failures)
        elif p.scope.count() <= 1:
            p.message("请先导入或启用片源")
        elif not daily:
            p.message("站点暂无推荐，可直接搜索片名")
        else:
            p.message("")
        self.catalog._busy()

    def close(self):
        self.cancel()
        self.jobs.close()
