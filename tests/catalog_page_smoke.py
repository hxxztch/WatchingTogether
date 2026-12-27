"""Exercise the standalone catalog in the real Qt shell, including late network replies."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch
from urllib.parse import urlsplit

from catalog_smoke import (QApplication, MainWindow, config, episodes, mpv, null_player, setup_samples,
                           stations, wait, MemoryTransport)
from source_samples import ROOT
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QColor, QFontDatabase, QImage, QLinearGradient, QPainter
from PySide6.QtTest import QTest
from app.sources.config import preview
from app.ui.catalog_art import _decode


def picture(width=360):
    image = QImage(360, 500, QImage.Format_RGB32)
    painter = QPainter(image)
    grad = QLinearGradient(0, 0, 300, 500)
    grad.setColorAt(0, QColor("#183554"))
    grad.setColorAt(.6, QColor("#ed9564"))
    grad.setColorAt(1, QColor("#321a32"))
    painter.fillRect(image.rect(), grad)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#ffe8bd"))
    painter.drawEllipse(80, 135, 200, 200)
    for i, height in enumerate((160, 130, 100, 120, 210, 140, 80, 115, 90, 250, 110, 140)):
        painter.fillRect(i * 30, 500 - height, 31, height, QColor("#172033"))
    painter.end()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    assert image.scaledToWidth(width).save(buf, "PNG")
    return bytes(buf.data())


def listing():
    names = ["穿过冬夜的列车", "空港来信", "风与白昼", "最后的信标", "漫游星野", "往北的海",
             "午夜电台", "故乡的云", "青空", "橘色海岸", "天光之外", "明日回声"]
    items = []
    for i, name in enumerate(names):
        item = dict(episodes(i + 1), vod_name=name, vod_area="中国大陆",
                    vod_director="夏川", vod_actor="林然 / 顾遥 / 陈朔", vod_hits_day=1234 - i,
                    vod_content="<p>冬夜，列车驶入一座没有站名的小城。沿着灯火，旅人寻找一封寄自十年前的信。</p>",
                    vod_douban_score=[9.4, 8.9, 8.7, 8.2, 7.6, 0][i % 6], vod_score=9.9,
                    vod_pic=ROOT + ("cover.png?sig=private" if i == 0 else "bad.png" if i == 1 else ""))
        if i > 1:
            item.pop("vod_pic")
        items.append(item)
    return items


class Demo(MemoryTransport):
    def __init__(self, folder):
        super().__init__(setup_samples(folder))
        self.entries = listing()
        self.samples["api"] = json.dumps({"list": self.entries}).encode()
        self.samples["cover.png"] = picture()
        self.samples["bad.png"] = b"<html>not an image</html>"
        self.gate = threading.Event()
        self.entered = threading.Event()

    def get(self, url, timeout, cancel, limit):
        if "ac=detail" in urlsplit(url).query and "ids=2" in url:
            self.entered.set()
            self.gate.wait(5)
        return super().get(url, timeout, cancel, limit)


def capture(window, name):
    QApplication.processEvents()
    if os.environ.get("WT_EVIDENCE"):
        root = Path(os.environ["WT_EVIDENCE"]) / "WT-PAGE"
        assert window.grab().save(str(root / (name + ".png")))


def click(view, index):
    item = view.item(index)
    view.scrollToItem(item)
    QApplication.processEvents()
    QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=view.visualItemRect(item).center())


def run(folder):
    config.CONFIG_PATH = str(folder / "config.json")
    w = MainWindow()
    w.resize(1120, 720)
    w.show()
    c, p = w._catalog, w._catalog.panel
    origin = c.provider.transport = Demo(folder)
    try:
        assert w._shell.pages.indexOf(p) == 5, "No standalone catalog page"
        assert not origin.requests
        w._shell.nav_buttons[5].click()
        wait(p.isVisible)
        assert p.hero.cta.text() == "导入片源"
        capture(w, "00-empty")
        c.store.apply(preview(stations()))
        c._sites_changed()
        c.discover()
        wait(lambda: p.daily.count() == 12 and p.high.count() == 8)
        for expanded in (True, False):
            if w._shell.expanded != expanded:
                w._shell.toggle_sidebar()
            QTest.qWait(70)
            assert p.scope.geometry().right() < p.search.geometry().left(), "Scope overlaps search"
            assert p.search.geometry().right() < p.manage.geometry().left()
        assert p.high.item(0).data(Qt.UserRole).rating == 9.4
        assert all(p.high.item(j).data(Qt.UserRole).rating >= 8 for j in range(p.high.count()))
        assert not c.playback.loaded and not w._player.has_media
        p.home_scroll.verticalScrollBar().setValue(p.home_scroll.verticalScrollBar().maximum())
        wait(lambda: any("cover.png" in url for url in origin.requests))
        wait(lambda: len(c.art.images) > 0)
        p.home_scroll.verticalScrollBar().setValue(0)
        capture(w, "01-home-small")
        w.resize(1440, 900)
        QTest.qWait(100)
        capture(w, "02-home-wide")
        click(p.high, 0)
        wait(lambda: p.film and p.film.vod_id == "1")
        assert p.details.isVisible() and "十年前" in p.overview.text()
        assert "9.4" in p.rating.text() and "豆瓣" in p.rating.text()
        assert "14" in p.facts.text() and "导演" in p.credits.text()
        assert p.episode.count() == 2
        p.add_series.click()
        assert len(c.queue.items) == 2
        capture(w, "03-detail")
        p.queue_button.click()
        wait(p.queue_list.isVisible)
        assert p.queue_list.count() == 2
        p.queue_list.setCurrentRow(1)
        p.up.click()
        assert c.records.pending[0].episode == "第2集"
        p.down.click()
        capture(w, "04-queue")
        p.remove.click()
        assert len(c.records.pending) == 1
        c.queue.clear()
        p.view.setCurrentIndex(3)
        p.keyword.setText("夜")
        p.search.click()
        wait(lambda: p.results.count() == 12 and p.results.isVisible())
        capture(w, "05-search")
        click(p.results, 5)
        wait(lambda: p.film and p.film.vod_id == "6")
        assert "暂无" in p.rating.text() and "9.9" not in p.rating.text()
        p.detail_back.click()
        assert p.results.isVisible() and not p.details.isVisible()
        no_lines = list(origin.entries)
        no_lines[1] = dict(no_lines[1])
        no_lines[1].pop("vod_play_url")
        origin.samples["api"] = json.dumps({"list": no_lines}).encode()
        p.keyword.setText("风")
        p.search.click()
        wait(lambda: p.results.count() == 12)
        origin.samples["api"] = json.dumps({"list": origin.entries}).encode()
        click(p.results, 1)
        wait(origin.entered.is_set)
        w._switch_page(0)
        origin.gate.set()
        QTest.qWait(180)
        assert not p.isVisible() and not w._danmaku.isVisible()
        w._switch_page(5)
        assert p.results.isVisible() and "正在" not in p.notice.text(), "Cancelled detail still on screen"
        origin.entered.clear()
        origin.gate.clear()
        click(p.results, 1)
        wait(origin.entered.is_set)
        p.queue_button.click()
        origin.gate.set()
        wait(lambda: c.detail.token is None)
        assert p.queue_page.isVisible(), "A late response replaced the user's queue"
        assert "正在核对" not in p.notice.text()
        p.queue_button.click()
        assert p.details.isVisible() and p.play.isEnabled() and p.film.vod_id == "2"
        p.view.setCurrentIndex(3)
        assert p.home_scroll.isVisible() and not p.details.isVisible()
        w.resize(1120, 720)
        click(p.high, 0)
        wait(p.play.isEnabled)
        p.play.click()
        wait(lambda: w._shell.pages.currentIndex() == 1 and c.playback.loaded and w._player.position > .2)
        w._player.seek(4)
        wait(lambda: w._player.position >= 4)
        w._player.pause()
        w._switch_page(5)
        p.view.setCurrentIndex(3)
        wait(lambda: p.recent.count() == 1)
        assert p.hero.cta.text() == "继续观看"
        assert p.home_scroll.verticalScrollBar().value() == 0
        capture(w, "06-resume")
        p.hero.cta.click()
        wait(lambda: w._shell.pages.currentIndex() == 1 and w._player.is_playing)
        assert w._player.position >= 3.5
        assert "private" not in Path(config.CONFIG_PATH).read_text("utf-8")
        # A full shelf of high resolution covers must fit in the bounded image cache.
        cover = _decode(picture(1080))
        assert cover.width() <= 384 and cover.height() <= 560
        assert _decode(b"<html>sorry</html>") is None
        print("PASS WT-PAGE: navigation, discovery, posters, ratings, details, queue, stale reply and resume")
    finally:
        origin.gate.set()
        w.close()
        wait(lambda: w._shutdown_complete)


if __name__ == "__main__":
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    for font in ("msyh.ttc", "msyhbd.ttc"):
        QFontDatabase.addApplicationFont("C:/Windows/Fonts/" + font)
    errors, hook = [], sys.excepthook
    sys.excepthook = lambda *err: (errors.append(err[0]), hook(*err))
    with tempfile.TemporaryDirectory() as directory, patch.object(mpv.MPV, "__init__", null_player):
        run(Path(directory))
    assert not errors, errors
