"""Render separate local and shared playback lists without sending local identifiers."""
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QListWidgetItem, QMessageBox

from app.sources.catalog import Choice


class QueueView(QObject):
    def __init__(self, catalog):
        super().__init__(catalog)
        self.catalog = catalog
        self.queue = q = catalog.queue
        self.panel = p = catalog.panel
        self.focus_row = None
        p.add_one.clicked.connect(lambda: self._add(False))
        p.add_series.clicked.connect(lambda: self._add(True))
        p.next_item.clicked.connect(self._advance)
        p.up.clicked.connect(lambda: self._move(-1))
        p.down.clicked.connect(lambda: self._move(1))
        p.remove.clicked.connect(lambda: q.remove(p.queue_list.currentRow()))
        p.clear_queue.clicked.connect(self._clear)
        p.queue_list.currentRowChanged.connect(self.controls)
        p.episode.currentIndexChanged.connect(self.controls)
        p.destination.currentIndexChanged.connect(lambda i: q.set_shared(i == 1))
        p.queue_scope.currentIndexChanged.connect(lambda i: q.set_shared(i == 1))
        p.queue_button.clicked.connect(self.render)
        q.changed.connect(self.render)
        catalog.playback.changed.connect(self.controls)
        self.render()

    def _add(self, series):
        choice = self.panel.choice()
        if not choice:
            return
        if series:
            line = choice.line
            episodes = line.episodes[self.panel.episode.currentIndex():]
            self.queue.add(Choice(choice.film, line, ep) for ep in episodes)
        else:
            self.queue.add([choice])

    def _advance(self):
        self.queue.advance()
        if not self.queue.shared and self.queue.target:
            self.catalog.owner._switch_page(1)

    def _move(self, delta):
        row = self.panel.queue_list.currentRow()
        self.focus_row = row + delta
        self.queue.move(row, delta)

    def _clear(self):
        name = "房间" if self.queue.shared else "本机"
        if QMessageBox.question(self.panel, "清空待播放", "清空%s列表中的所有待播放影片？" % name) == QMessageBox.Yes:
            self.queue.clear()

    def controls(self):
        p, q = self.panel, self.queue
        row = p.queue_list.currentRow()
        count = len(q.items)
        p.up.setEnabled(q.editable and row > 0)
        p.down.setEnabled(q.editable and 0 <= row < count - 1)
        p.remove.setEnabled(q.editable and 0 <= row < count)
        p.clear_queue.setEnabled(q.editable and count > 0)
        p.next_item.setEnabled(q.editable and count > 0 and not self.catalog.playback.busy
                               and not q.request and not q.target)
        p.add_one.setEnabled(q.editable and p.choice() is not None)
        p.add_series.setEnabled(p.add_one.isEnabled() and p.episode.count() > 1)
        p.add_series.setVisible(p.episode.count() > 1)
        p.add_one.setText("加入房间列表" if q.shared else "加入待播放")
        p.add_one.setToolTip("只有房主可以修改房间列表" if q.shared and not q.room.owner else "")
        w = self.catalog.owner
        if hasattr(w, "_queue_button"):
            w._queue_button.setText(self.caption())

    def caption(self):
        q = self.queue
        return "待播放  %d" % len(q.items)

    def render(self):
        p, q = self.panel, self.queue
        for combo in (p.queue_scope, p.destination):
            combo.setVisible(q.available)
            combo.blockSignals(True)
            combo.setCurrentIndex(1 if q.shared else 0)
            combo.blockSignals(False)
        p.queue_button.setText(self.caption())
        p.queue_title.setText(("房间" if q.shared else "本机") + "待播放  %d" % len(q.items))
        row = p.queue_list.currentRow() if self.focus_row is None or q.saving else self.focus_row
        if not q.saving:
            self.focus_row = None
        p.queue_list.clear()
        for n, item in enumerate(q.items, 1):
            if q.shared:
                title, episode = item["title"], item["episode"]
                source = "   ".join(filter(None, (item["year"], item["version"], item["language"])))
            else:
                title, episode = item.title, item.episode
                source = "   ".join(filter(None, (item.year, item.line)))
            entry = QListWidgetItem("%02d      %s   ·   %s         %s" % (n, title, episode, source))
            entry.setToolTip(entry.text())
            p.queue_list.addItem(entry)
        if q.items:
            p.queue_list.setCurrentRow(max(0, min(row, len(q.items) - 1)))
        if q.shared:
            media = q.room.media
            current = media["title"] + " · " + media["episode"] if media else ""
            hint = ("房主调整顺序后，全房间同步。跟随的成员仍使用自己的片源。" if q.room.owner
                    else "房主可以调整顺序。加入跟随后，影片从本机片源载入。")
        else:
            current = q.playback.active.title if q.local_play and q.playback.active else ""
            hint = "列表保存在本机，影视库影片播放完毕后按顺序继续。"
        p.now.setText(("当前选片    " + current) if current else "尚未开始播放")
        p.queue_hint.setText(hint if q.items else
                             ("等待房主添加影片。" if q.shared and not q.room.owner else
                              "列表为空。打开影片详情，选择剧集后加入待播放。"))
        if q.shared and (q.saving or q.request):
            p.queue_hint.setText("正在同步房间列表…" if q.saving else "正在确认下一项…")
        self.controls()
