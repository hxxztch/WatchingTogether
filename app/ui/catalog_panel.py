"""A full page for discovery, watch history, details and the two playback queues."""
from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLineEdit, QListWidget,
                               QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

from app.sources.catalog import Choice
from app.sources.matching import episode_on
from app.timecode import format_timecode
from app.ui.catalog_art import BASE, Posters, draw_cover
from app.ui.elided_title import ElidedTitle
from app.ui.shell import label


STYLE = """
#catalogPanel, #catalogPanel QScrollArea, #catalogPanel #canvas, #catalogPanel #body {
    background: #0b0e14; border: none;
}
#catalogPanel QWidget { color: #f6f8fb; font-size: 13px; }
#catalogPanel QLabel { background: transparent; }
#catalogPanel QLabel#subtle { color: #b7c2d1; }
#catalogPanel QLabel#score { color: #ffda8c; font-weight: bold; font-size: 15px; }
#catalogPanel QLabel#section { font-size: 19px; font-weight: 600; }
#catalogPanel QLabel#brand { font-size: 23px; font-weight: 600; }
#catalogPanel QLabel#synopsis { font-size: 15px; color: #d5dae4; }
#catalogPanel QPushButton, #catalogPanel QLineEdit, #catalogPanel QComboBox {
    background: #1b2230; border: 1px solid #30394a; border-radius: 8px;
    padding: 8px 13px; color: #e7edf7;
}
#catalogPanel QComboBox { padding-right: 21px; }
#catalogPanel QComboBox::drop-down { border: none; }
#catalogPanel QComboBox QAbstractItemView {
    background: #1b2230; color: #eff4ff; selection-background-color: #41536c;
}
#catalogPanel QLineEdit { border-radius: 17px; background: #151b26; padding-left: 15px; }
#catalogPanel QPushButton:hover, #catalogPanel QComboBox:hover { background: #2a364b; }
#catalogPanel QPushButton#ghost { padding: 6px 10px; color: #c3cede; background: transparent; border: none; }
#catalogPanel QPushButton#ghost:hover { color: white; background: #242d3e; }
#catalogPanel QPushButton#tab {
    font-size: 14px; font-weight: 600; border: none; background: transparent;
    border-radius: 0; border-bottom: 2px solid transparent; padding: 6px 3px; color: #a3b0c6;
}
#catalogPanel QPushButton#tab:checked { color: #fafcff; border-bottom: 2px solid #fafcff; }
#catalogPanel QPushButton#tab:hover { color: #ffffff; }
#catalogPanel QPushButton#primary, #catalogPanel QPushButton#playCatalog {
    background: #f6f8fb; color: #101522; border: none; font-weight: 600; padding: 9px 20px;
}
#catalogPanel QPushButton#playCatalog { font-size: 15px; padding: 10px 24px; border-radius: 20px; }
#catalogPanel QPushButton#primary:hover, #catalogPanel QPushButton#playCatalog:hover {
    background: #d4e6ff;
}
#catalogPanel QPushButton:disabled, #catalogPanel QPushButton#primary:disabled,
#catalogPanel QPushButton#playCatalog:disabled { background: #181d28; color: #788599; }
#catalogPanel QLineEdit:focus, #catalogPanel QComboBox:focus, #catalogPanel QPushButton:focus {
    border: 1px solid #9dd6ff;
}
#catalogPanel #selection { background: #192334; border-radius: 10px; }
#catalogPanel QListWidget { background: transparent; border: none; padding: 0; outline: 0; }
#catalogPanel QListWidget::item { padding: 0; background: transparent; }
#catalogPanel #waiting::item { padding: 13px 16px; border-bottom: 1px solid #242b38; }
#catalogPanel #waiting::item:selected { background: #23334c; color: #f4f8ff; border-radius: 8px; }
#catalogPanel QScrollBar:vertical { background: #0b0e14; width: 7px; }
#catalogPanel QScrollBar::handle:vertical { background: #39445a; border-radius: 3px; }
"""


def _button(text, role="", tip=""):
    b = QPushButton(text)
    b.setObjectName(role)
    b.setCursor(Qt.PointingHandCursor)
    if role == "playCatalog":
        b.setFixedHeight(44)
    if tip:
        b.setAccessibleName(tip)
        b.setToolTip(tip)
    return b


def _row(spacing=8):
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(spacing)
    return row


def _scroll():
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    canvas = QWidget()
    canvas.setObjectName("canvas")
    canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    layout = QVBoxLayout(canvas)
    layout.setContentsMargins(0, 0, 0, 20)
    layout.setSpacing(0)
    scroll.setWidget(canvas)
    return scroll, layout


def _facts(film):
    duration = int(film.duration)
    if duration >= 60 and duration % 60 == 0:
        length = "%d 分钟" % (duration // 60)
    else:
        length = format_timecode(duration) if duration else "时长待播放确认"
    return "   /   ".join(filter(None, (film.year, film.area, film.kind, film.language,
                                       film.version, length)))


def _rating(film):
    return "豆瓣  %.1f" % film.rating if film.rating else "暂无豆瓣评分"


class _ChoiceBox(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#b7c2d1"), 1.4, Qt.SolidLine, Qt.RoundCap))
        x, y = self.width() - 14, self.height() / 2
        painter.drawLine(QPointF(x - 3, y - 1), QPointF(x, y + 2))
        painter.drawLine(QPointF(x, y + 2), QPointF(x + 3, y - 1))
        painter.end()


def _combo(hint):
    box = _ChoiceBox()
    box.setAccessibleName(hint)
    box.setToolTip(hint)
    box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    box.setMaxVisibleItems(13)
    return box


class Tabs(QWidget):
    currentIndexChanged = Signal(int)
    reselected = Signal()

    def __init__(self):
        super().__init__()
        row = _row(22)
        self.setLayout(row)
        self.buttons = {}
        self.index = 3
        for i, name in ((3, "精选"), (1, "观看历史"), (2, "我的收藏"), (0, "搜索结果")):
            btn = _button(name, "tab")
            btn.setCheckable(True)
            btn.setChecked(self.index == i)
            btn.clicked.connect(lambda _, n=i: self.setCurrentIndex(n))
            row.addWidget(btn)
            self.buttons[i] = btn

    def currentIndex(self):
        return self.index

    def setCurrentIndex(self, index):
        previous, self.index = self.index, index
        for n, btn in self.buttons.items():
            btn.setChecked(n == index)
        if self.isVisible():
            self.buttons[index].setFocus(Qt.OtherFocusReason)
        if index != previous:
            self.currentIndexChanged.emit(index)
        else:
            self.reselected.emit()


class FeatureTitle(ElidedTitle):
    def _update_height(self):
        metrics = self.fontMetrics()
        lines = 1 if metrics.horizontalAdvance(self.text()) <= self.contentsRect().width() - 3 else 2
        self.setFixedHeight(metrics.lineSpacing() * lines + 7)

    def setText(self, text):
        super().setText(text)
        self._update_height()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self._update_height()


class Backdrop(QWidget):
    def __init__(self, art):
        super().__init__()
        self.art = art
        self.film = None
        art.changed.connect(self.update)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def paintEvent(self, event):
        p = QPainter(self)
        r = QRectF(self.rect())
        p.fillRect(r, BASE)
        image = self.art.image(self.film, True)
        if image is not None and image.width() < 1.1 * image.height():
            # Preserve the focus of a vertical poster on wide displays.
            wing = QRectF(r.width() * .54, 0, r.width() * .46, r.height())
            draw_cover(p, wing, image, "", True)
            fade = QLinearGradient(wing.left(), 0, wing.right(), 0)
            fade.setColorAt(0, BASE)
            fade.setColorAt(.46, QColor(11, 14, 20, 10))
            p.fillRect(wing, fade)
        else:
            draw_cover(p, r, image, self.film.title if self.film else "会夜机", True)
        side = QLinearGradient(0, 0, r.width(), 0)
        side.setColorAt(0, QColor(11, 14, 20, 245))
        side.setColorAt(.39, QColor(11, 14, 20, 187))
        side.setColorAt(.8, QColor(11, 14, 20, 8))
        p.fillRect(r, side)
        bottom = QLinearGradient(0, 0, 0, r.height())
        bottom.setColorAt(0, QColor(11, 14, 20, 85))
        bottom.setColorAt(.49, QColor(11, 14, 20, 0))
        bottom.setColorAt(1, BASE)
        p.fillRect(r, bottom)
        p.end()


class Feature(Backdrop):
    def __init__(self, art):
        super().__init__(art)
        self.setFixedHeight(266)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 14, 30, 18)
        layout.setSpacing(7)
        layout.addStretch()
        self.tag = label("", "score")
        self.title = FeatureTitle()
        self.title.setStyleSheet("font-weight:bold; font-size:34px; color:white;")
        self.meta = label("", "subtle")
        self.meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.tag)
        layout.addWidget(self.title)
        layout.addWidget(self.meta)
        layout.addSpacing(12)
        row = _row(10)
        self.cta = _button("导入片源", "playCatalog")
        self.like = _button("收藏")
        self.prev = _button("‹", "", "上一部")
        self.next = _button("›", "", "下一部")
        for b in (self.prev, self.next):
            b.setStyleSheet("font-size:22px; border-radius:17px; padding:0; background:rgba(20,26,40,170);")
            b.setFixedSize(34, 34)
        self.indicator = label("")
        self.prev.clicked.connect(lambda: self.turn(-1))
        self.next.clicked.connect(lambda: self.turn(1))
        row.addWidget(self.cta)
        row.addWidget(self.like)
        row.addStretch()
        row.addWidget(self.indicator)
        row.addWidget(self.prev)
        row.addWidget(self.next)
        layout.addLayout(row)
        layout.addStretch()
        self.entries, self.index, self.record = [], 0, None
        self.display([], False)

    def display(self, entries, sites, busy=False):
        self.entries = entries
        if entries:
            self.index = 0
            self.turn(0)
            return
        self.film, self.record = None, None
        self.tag.setText("")
        self.title.setText("正在寻找影片…" if busy else "今天想看什么？")
        self.meta.setText("正在读取已启用站点的目录" if busy else
                          "搜索片名，或重新获取推荐。" if sites else "导入你有权访问的片源，浏览影片并与朋友一起看。")
        self.cta.setText("刷新推荐" if sites else "导入片源")
        self.cta.setEnabled(not busy)
        for widget in self.like, self.prev, self.next, self.indicator:
            widget.hide()
        self.update()

    def turn(self, delta):
        if not self.entries:
            return
        self.index = (self.index + delta) % len(self.entries)
        self.film, self.record = self.entries[self.index]
        self.title.setText(self.film.title)
        self.title.setToolTip(self.film.title)
        self.tag.setText(_rating(self.film) if self.film.rating else self.film.site.name)
        self.meta.setText(self.record.episode + "    已看到 " + format_timecode(self.record.position)
                          if self.record else _facts(self.film))
        self.cta.setText("继续观看" if self.record else "查看详情")
        self.cta.setEnabled(True)
        self.like.show()
        self.indicator.setText("%d  /  %d" % (self.index + 1, len(self.entries)))
        for widget in self.prev, self.next, self.indicator:
            widget.setVisible(len(self.entries) > 1)
        self.update()


class CatalogPanel(QWidget):
    queue_returned = Signal()

    def __init__(self, art):
        super().__init__()
        self.setObjectName("catalogPanel")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.art = art
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 15, 0, 0)
        root.setSpacing(10)
        title = _row(10)
        title.setContentsMargins(28, 0, 28, 0)
        title.addWidget(label("影视库", "brand"))
        title.addSpacing(12)
        self.keyword = QLineEdit()
        self.keyword.setPlaceholderText("搜索片名")
        self.keyword.setClearButtonEnabled(True)
        self.keyword.setMaxLength(120)
        self.scope = _combo("选择站点")
        self.scope.setFixedWidth(145)
        self.search = _button("搜索", "primary")
        self.cancel = _button("取消")
        self.cancel.hide()
        self.manage = _button("片源管理", "ghost")
        self.queue_button = _button("待播放  0")
        self.collapse = _button("回影厅", "ghost")
        title.addWidget(self.keyword, 1)
        for w in self.scope, self.search, self.cancel, self.manage, self.queue_button, self.collapse:
            title.addWidget(w)
        root.addLayout(title)

        self.view = Tabs()
        self.clear_records = _button("清空历史", "ghost")
        self.clear_records.hide()
        self.refresh = _button("刷新推荐", "ghost")
        self.back, self.forward = _button("‹", "", "上一页"), _button("›", "", "下一页")
        for b in self.back, self.forward:
            b.setFixedSize(32, 31)
            b.setEnabled(False)
            b.hide()
        self.notice = label("", "subtle")
        self._pending_notice = None
        self.notice.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.notice.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row = _row()
        row.setContentsMargins(28, 0, 28, 0)
        row.addWidget(self.view)
        row.addWidget(self.notice, 1)
        for w in self.refresh, self.clear_records, self.back, self.forward:
            row.addWidget(w)
        root.addLayout(row)

        self.selection = QFrame()
        self.selection.setObjectName("selection")
        self.selection_box = QHBoxLayout(self.selection)
        self.selection_box.setContentsMargins(15, 10, 15, 10)
        self.selection_box.setSpacing(10)
        banner = _row()
        banner.setContentsMargins(28, 0, 28, 0)
        banner.addWidget(self.selection)
        root.addLayout(banner)
        self.selection.hide()

        self.body = QStackedWidget()
        self.body.setObjectName("body")
        self.body.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        root.addWidget(self.body, 1)
        self.home_scroll, layout = _scroll()
        self.hero = Feature(art)
        layout.addWidget(self.hero)
        self.recent = self._shelf(layout, "继续观看")
        self.daily = self._shelf(layout, "每日推荐")
        self.high = self._shelf(layout, "豆瓣高分")
        self.high.ranked = True
        layout.addStretch()
        self.body.addWidget(self.home_scroll)

        self.search_page = QWidget()
        results_layout = QVBoxLayout(self.search_page)
        results_layout.setContentsMargins(27, 3, 15, 12)
        self.results = Posters(art, grid=True)
        self.results.setAccessibleName("影片与候选版本")
        results_layout.addWidget(self.results)
        self.body.addWidget(self.search_page)
        self._details()
        self._queue()
        self.set_film(None)

    def _shelf(self, layout, title):
        section = QWidget()
        box = QVBoxLayout(section)
        box.setContentsMargins(27, 3, 14, 14)
        box.setSpacing(10)
        row = _row()
        row.addWidget(label(title, "section"))
        row.addStretch()
        posters = Posters(self.art)
        posters.setAccessibleName(title)
        for delta, glyph in ((-1, "‹"), (1, "›")):
            btn = _button(glyph, "ghost", title + ("向左滚动" if delta < 0 else "向右滚动"))
            btn.setFixedSize(32, 30)
            btn.setStyleSheet("padding:0; font-size:22px;")
            btn.clicked.connect(lambda _, d=delta: self._slide(posters, d))
            row.addWidget(btn)
        row.addSpacing(9)
        box.addLayout(row)
        box.addWidget(posters)
        layout.addWidget(section)
        section.hide()
        return posters

    @staticmethod
    def _slide(posters, delta):
        bar = posters.horizontalScrollBar()
        bar.setValue(bar.value() + delta * max(1, posters.width() // posters.gridSize().width() - 1)
                     * posters.gridSize().width())

    def _details(self):
        self.details, outer = _scroll()
        self.detail_hero = Backdrop(self.art)
        self.detail_hero.setFixedHeight(206)
        box = QVBoxLayout(self.detail_hero)
        box.setContentsMargins(28, 8, 28, 14)
        box.setSpacing(5)
        self.detail_back = _button("‹  返回")
        box.addWidget(self.detail_back, 0, Qt.AlignLeft)
        box.addStretch()
        self.rating = label("", "score")
        box.addWidget(self.rating)
        self.title = FeatureTitle()
        self.title.setStyleSheet("font-weight:bold; font-size:30px;")
        box.addWidget(self.title)
        self.facts = label("", "subtle")
        self.facts.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        box.addWidget(self.facts)
        outer.addWidget(self.detail_hero)
        content = QVBoxLayout()
        content.setContentsMargins(28, 4, 28, 12)
        content.setSpacing(14)
        self.line, self.episode = _combo("选择播放线路"), _combo("选择剧集")
        self.episode.setPlaceholderText("请手动选集")
        self.line.currentIndexChanged.connect(self._episodes)
        self.episode.currentIndexChanged.connect(self._episode_changed)
        self.play = _button("本机播放", "playCatalog")
        self.star = _button("收藏")
        self.together = _button("一起观看")
        self.together.setEnabled(False)
        self.site = label("", "subtle")
        self.site.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row = _row(12)
        row.addWidget(self.site, 1)
        row.addWidget(self.line, 2)
        row.addWidget(self.episode, 2)
        row.addWidget(self.star)
        content.addLayout(row)
        row = _row(10)
        self.add_one = _button("加入待播放")
        self.add_series = _button("从此集加入", "", "按当前线路把本集及后续剧集加入列表")
        self.destination = _combo("待播放列表位置")
        self.destination.addItems(["本机列表", "房间列表"])
        self.destination.setFixedWidth(125)
        row.addWidget(self.play)
        row.addWidget(self.together)
        row.addStretch()
        row.addWidget(self.destination)
        row.addWidget(self.add_one)
        row.addWidget(self.add_series)
        content.addLayout(row)
        content.addSpacing(10)
        content.addWidget(label("剧情简介", "section"))
        self.overview = label("", "synopsis", True)
        self.credits = label("", "subtle", True)
        for w in self.overview, self.credits:
            w.setTextInteractionFlags(Qt.TextSelectableByMouse)
            content.addWidget(w)
        outer.addLayout(content)
        outer.addStretch()
        self.body.addWidget(self.details)

    def _queue(self):
        self.queue_page = QWidget()
        box = QVBoxLayout(self.queue_page)
        box.setContentsMargins(28, 10, 28, 28)
        box.setSpacing(16)
        row = _row()
        self.queue_back = _button("‹  返回", "ghost")
        self.queue_back.clicked.connect(self._from_queue)
        self.queue_title = label("待播放", "section")
        self.queue_scope = _combo("待播放列表位置")
        self.queue_scope.addItems(["本机列表", "房间列表"])
        self.queue_scope.setFixedWidth(130)
        row.addWidget(self.queue_back)
        row.addWidget(self.queue_title)
        row.addStretch()
        row.addWidget(self.queue_scope)
        box.addLayout(row)
        self.now = label("", "subtle", True)
        box.addWidget(self.now)
        self.queue_list = QListWidget()
        self.queue_list.setObjectName("waiting")
        self.queue_list.setAccessibleName("待播放顺序")
        self.queue_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.queue_list.setTextElideMode(Qt.ElideRight)
        self.queue_list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        box.addWidget(self.queue_list, 1)
        self.queue_hint = label("", "subtle", True)
        box.addWidget(self.queue_hint)
        row = _row()
        self.next_item = _button("播放下一项", "primary")
        self.up, self.down = _button("上移"), _button("下移")
        self.remove, self.clear_queue = _button("移除"), _button("清空列表")
        row.addWidget(self.next_item)
        row.addStretch()
        for w in self.up, self.down, self.remove, self.clear_queue:
            row.addWidget(w)
        box.addLayout(row)
        self.body.addWidget(self.queue_page)
        self.queue_button.clicked.connect(self.show_queue)

    def _focus_content(self):
        self.refresh.hide()
        self.clear_records.hide()
        self.back.hide()
        self.forward.hide()

    def show_queue(self):
        if self.body.currentWidget() is self.queue_page:
            self._from_queue()
        else:
            self._queue_return = self.body.currentWidget()
            self._focus_content()
            self.body.setCurrentWidget(self.queue_page)
            self.message("")

    def _from_queue(self):
        if self._queue_return is self.details and self.film:
            self.body.setCurrentWidget(self.details)
        else:
            self.show_view()
        self.queue_returned.emit()

    def show_view(self):
        index = self.view.currentIndex()
        self.body.setCurrentWidget(self.home_scroll if index == 3 else self.search_page)
        self.refresh.setVisible(index == 3)
        self.clear_records.setVisible(index == 1)
        self.back.setVisible(index == 0)
        self.forward.setVisible(index == 0)

    def set_sites(self, sites):
        self.scope.clear()
        available = [site for site in sites if site.allows()]
        self.scope.addItem("全部站点 · %d" % len(available), "")
        for site in available:
            self.scope.addItem(site.name, site.key)
        self.refresh.setEnabled(bool(available))
        if not available:
            self.message("请导入或启用片源")
        else:
            self.message("")

    def message(self, message, details="", *, pending=None):
        self._pending_notice = pending
        self.notice.setText(message)
        self.notice.setToolTip(details or message)

    def dismiss(self, pending):
        # A newer error or a search result may already have replaced the hint.
        if pending == self._pending_notice:
            self.message("")

    def add_film(self, film, extra="", record=None):
        self.results.add(film, extra or (film.year + "  " + film.site.name).strip(), record)

    def show_info(self, film):
        self.film = film
        self.detail_hero.film = film
        self.detail_hero.update()
        self.title.setText(film.title)
        self.title.setToolTip(film.title + "\n" + film.description)
        self.rating.setText(_rating(film))
        self.facts.setText(_facts(film))
        self.facts.setToolTip(film.description)
        self.overview.setText(film.overview or "暂无简介")
        self.credits.setText("导演    " + (film.director or "暂无") + "\n主演    " + (film.cast or "暂无"))
        self.site.setText(film.site.name)
        self.site.setToolTip(film.site.name)

    def set_film(self, film, *, reveal=True):
        self.film = film
        self._wanted_episode = ""
        self.line.clear()
        self.episode.clear()
        self.play.setEnabled(False)
        self.add_one.setEnabled(False)
        self.add_series.setEnabled(False)
        if film:
            self._focus_content()
            self.show_info(film)
            for line in film.lines:
                self.line.addItem(line.name)
            if reveal:
                self.body.setCurrentWidget(self.details)
                self.details.verticalScrollBar().setValue(0)
        else:
            self.detail_hero.film = None
            if self.body.currentWidget() is self.details:
                self.show_view()

    def _episodes(self, index):
        previous = self._wanted_episode
        self.episode.clear()
        if self.film and 0 <= index < len(self.film.lines):
            self.episode.addItems([ep.label for ep in self.film.lines[index].episodes])
            if previous:
                self.select_episode(previous)
            else:
                self.episode.setCurrentIndex(0)

    def _episode_changed(self, index):
        self.play.setEnabled(index >= 0)
        if index >= 0:
            self._wanted_episode = self.episode.currentText()

    def select_episode(self, label):
        self._wanted_episode = label
        if not self.film or not 0 <= self.line.currentIndex() < len(self.film.lines):
            return
        line = self.film.lines[self.line.currentIndex()]
        target = episode_on(line, label)
        if not target and len(line.episodes) == 1 and line.episodes[0].label == label:
            target = line.episodes[0]
        self.episode.setCurrentIndex(line.episodes.index(target) if target else -1)

    def choice(self):
        i, j = self.line.currentIndex(), self.episode.currentIndex()
        if self.film and 0 <= i < len(self.film.lines) and 0 <= j < len(self.film.lines[i].episodes):
            line = self.film.lines[i]
            return Choice(self.film, line, line.episodes[j])

    def choose(self, choice):
        self.set_film(choice.film)
        self.line.setCurrentIndex(choice.film.lines.index(choice.line))
        self.episode.setCurrentIndex(choice.line.episodes.index(choice.episode))
