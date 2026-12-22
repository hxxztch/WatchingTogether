"""Local review of adjacent dialogue turns, with optional timed preview."""
import sqlite3

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QMessageBox, QPlainTextEdit, QPushButton, QTabBar, QVBoxLayout)

from app.ui.ai_trial import TrialPane, label
from app.ai_edition import Preview
from tools.yachiyo_drafts import BOOKS, RewriteBook


def button(title, action):
    widget = QPushButton(title)
    widget.setAutoDefault(False)
    widget.clicked.connect(action)
    return widget


class LinePreview(QDialog):
    def __init__(self, parent, turn, text):
        super().__init__(parent)
        self.setWindowTitle('第 ' + turn.code + ' 轮 · 看逐句节奏')
        self.resize(520, 376)
        layout = QVBoxLayout(self)
        grid = QGridLayout()
        layout.addLayout(grid, 1)
        self.pane = pane = TrialPane('八千代', Preview.current(), grid, 0)
        for widget in (pane.heading, pane.summary, pane.info, pane.send_button):
            widget.hide()
        grid.setRowStretch(2, 1)
        self.info = label('离线预览，停顿和发送方式与日常聊天一致。')
        layout.addWidget(self.info)
        layout.addWidget(button('回去改稿', self.reject))
        pane.more.clicked.connect(lambda: pane.advance(on_done=self.finished_batch))
        pane.reveal.clicked.connect(lambda: pane.advance(all_parts=True, on_done=self.finished_batch))
        pane.add(turn.question, text, on_done=self.finished_batch)

    def finished_batch(self):
        self.info.setText('还有下文，可以接着看。' if self.pane.pending else '这轮说完啦。')

    def done(self, result):
        self.pane.clear()
        super().done(result)


class TurnCard(QFrame):
    def hasHeightForWidth(self):
        # Let the outer layout divide space by the number of dialogue lines.
        # Word-wrapped questions otherwise force three full-sized text edits.
        return False


class DraftEditor(QDialog):
    def __init__(self, parent=None, *, book=None):
        super().__init__(parent)
        self.book = book or RewriteBook(next(iter(BOOKS.values())))
        self.positions = {}
        self.sets = QTabBar()
        self.sets.setAccessibleName('切换对白试写')
        self.sets.setDrawBase(False)
        self.sets.setExpanding(True)
        for edition, source in BOOKS.items():
            tab = self.sets.addTab(f'试写 {edition}')
            self.sets.setTabData(tab, edition)
            if self.book.source == source:
                self.sets.setCurrentIndex(tab)
        self.sets.setVisible(book is None)
        self.active_set = self.sets.currentIndex()
        self.setWindowTitle('月见八千代 · 我来改对白')
        self.resize(970, 744)
        self.setMinimumSize(810, 625)
        self.setStyleSheet("""
            QListWidget { color:#4c433d; background:#fffefd; border:1px solid #e5dcd4;
                          border-radius:10px; padding:5px; outline:none; }
            QListWidget::item { padding:8px 6px; border-radius:5px; }
            QTabBar::tab { border:1px solid #dfd6ce; padding:7px 11px; background:#fffefd; color:#76695d; }
            QTabBar::tab:selected { font-weight:600; color:#8e4627; background:#f6e3d3; border-color:#dfb493; }
            QPushButton#skip:checked { background:#fff1da; color:#91521f; border-color:#d9b378; }
            QPlainTextEdit:read-only { background:#f7f2ec; color:#807469; }
            QListWidget::item:selected { background:#f5e3d5; color:#814022; }
            QPlainTextEdit { background:white; color:#37312f; border:1px solid #dfd6ce;
                             font-size:15px; border-radius:8px; padding:6px; }
            QPlainTextEdit:focus { border:1px solid #b86d44; }
            QLabel#ask { color:#453c36; font-weight:600; font-size:14px; }
            QLabel#status { color:#8d4b29; }
            QPushButton:checked { color:#29664a; background:#e1f1e7; border-color:#96b89d; }
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 17, 18, 16)
        layout.setSpacing(16)
        side = QVBoxLayout()
        layout.addLayout(side)
        title = QLabel('八千代  /  我来改对白')
        title.setObjectName('eyebrow')
        side.addWidget(title)
        side.addWidget(self.sets)
        self.count = QLabel()
        self.count.setObjectName('cardTitle')
        side.addWidget(self.count)
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜情境、原话、改稿或轮次')
        self.search.setClearButtonEnabled(True)
        side.addWidget(self.search)
        self.list = QListWidget()
        self.list.setFixedWidth(262)
        self.list.addItems([scene.title for scene in self.book.scenes])
        side.addWidget(self.list, 1)
        self.copy_button = button('复制本段已评内容', self.copy_review)
        side.addWidget(self.copy_button)
        side.addWidget(label('只保存到本机，改稿不会发给模型。'))
        body = QVBoxLayout()
        self.body = body
        body.setSpacing(9)
        layout.addLayout(body, 1)
        head = QHBoxLayout()
        self.heading = QLabel()
        self.heading.setObjectName('cardTitle')
        head.addWidget(self.heading, 1)
        self.back = button('上一段', lambda: self.move_scene(-1))
        self.forward = button('下一段', lambda: self.move_scene(1))
        head.addWidget(self.back)
        head.addWidget(self.forward)
        body.addLayout(head)
        body.addWidget(label('每行一条消息。清空表示删掉回答。题目本身不合适就点「换题」，不评价这轮回答。'))
        self.skips, self.cards = [], []
        self.fields, self.questions, self.states, self.keeps, self.previews = [], [], [], [], []
        for row in range(3):
            card = TurnCard()
            card.setObjectName('card')
            stack = QVBoxLayout(card)
            stack.setContentsMargins(13, 10, 13, 9)
            stack.setSpacing(6)
            ask = label()
            ask.setObjectName('ask')
            stack.addWidget(ask)
            edit = QPlainTextEdit()
            edit.setMinimumHeight(61)
            edit.setTabChangesFocus(True)
            edit.setPlaceholderText('这一轮将不回复。点“还原”可以找回试写。')
            stack.addWidget(edit, 1)
            controls = QHBoxLayout()
            state = QLabel()
            state.setObjectName('status')
            controls.addWidget(state, 1)
            play = button('看节奏', lambda checked=False, i=row: self.preview(i))
            keep = button('保留', lambda checked=False, i=row: self.mark(i))
            keep.setCheckable(True)
            skip = button('换题', lambda checked=False, i=row: self.skip(i, checked))
            skip.setCheckable(True)
            skip.setObjectName('skip')
            skip.setToolTip('标记这个问题不合适。再点一次撤回。已评价的回答需先点「还原」。')
            self.skips.append(skip)
            for item in (play, keep, skip, button('还原', lambda checked=False, i=row: self.reset(i))):
                controls.addWidget(item)
            stack.addLayout(controls)
            body.addWidget(card, 1)
            self.cards.append(card)
            edit.textChanged.connect(lambda i=row: self.edit(i))
            self.fields.append(edit)
            self.questions.append(ask)
            self.keeps.append(keep)
            self.states.append(state)
            self.previews.append(play)
        foot = QHBoxLayout()
        self.notice = label()
        foot.addWidget(self.notice, 1)
        self.save_button = button('保存改稿   Ctrl+S', self.save)
        self.save_button.setObjectName('primary')
        foot.addWidget(self.save_button)
        body.addLayout(foot)
        QShortcut(QKeySequence.Save, self, activated=self.save)
        self.list.currentRowChanged.connect(self.select)
        self.search.textChanged.connect(self.filter_items)
        self.list.setCurrentRow(0)
        self.list.setFocus()
        self.sets.currentChanged.connect(self.switch_book)

    def can_leave(self):
        if not self.book.changed:
            return True
        choice = QMessageBox.question(self, '还有未保存的改动', '先保存这一组的改稿和换题标记吗？',
                                      QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        return choice == QMessageBox.Discard or (choice == QMessageBox.Save and self.save())

    def switch_book(self, index):
        if index == self.active_set or index < 0:
            return
        try:
            target = RewriteBook(BOOKS[self.sets.tabData(index)])
        except (ValueError, OSError, sqlite3.Error):
            target = None
            self.notice.setText('这组试写暂时无法读取，已留在原来的页面。')
        if target is None or not self.can_leave():
            with QSignalBlocker(self.sets):
                self.sets.setCurrentIndex(self.active_set)
            return
        self.positions[self.active_set] = self.list.currentRow()
        self.active_set, self.book = index, target
        with QSignalBlocker(self.search):
            self.search.clear()
        with QSignalBlocker(self.list):
            self.list.clear()
            self.list.addItems([s.title for s in target.scenes])
        self.list.setCurrentRow(self.positions.get(index, 0))

    def select(self, index):
        if index < 0:
            return
        self.scene = self.book.scenes[index]
        self.heading.setText(self.scene.title)
        for row, turn in enumerate(self.scene.turns):
            self.questions[row].setText(turn.code + '　你　' + turn.question)
            field = self.fields[row]
            field.blockSignals(True)
            field.setPlainText(self.book.lines.get(turn.code, turn.answer))
            field.setAccessibleName('第 ' + turn.code + ' 轮八千代的对白')
            field.blockSignals(False)
        # Use the six visible lines where they are needed, keeping the same
        # total minimum height even on short displays and long custom rewrites.
        wanted = [field.blockCount() for field in self.fields]
        lines = [1] * len(wanted)
        for _ in range(len(wanted)):
            i = max(range(len(wanted)), key=lambda j: wanted[j] - lines[j])
            if wanted[i] <= lines[i]:
                break
            lines[i] += 1
        for card, field, count in zip(self.cards, self.fields, lines):
            field.setMinimumHeight(24 + count * 19)
            self.body.setStretchFactor(card, 109 + count * 19)
        self.refresh()

    def filter_items(self, query):
        query = query.strip().casefold()
        visible = []
        for i, scene in enumerate(self.book.scenes):
            match = query in scene.title.casefold() or any(
                query in ' '.join((t.code, t.question, t.answer, self.book.lines.get(t.code, ''))).casefold() for t in scene.turns)
            self.list.item(i).setHidden(not match)
            if match:
                visible.append(i)
        if visible and self.list.currentRow() not in visible:
            self.list.setCurrentRow(visible[0])
        self.refresh()
        if not visible:
            self.notice.setText('没有匹配的对白。清空搜索可以回到全部情境。')

    def next_row(self, step):
        i = self.list.currentRow() + step
        while 0 <= i < self.list.count():
            if not self.list.item(i).isHidden():
                return i
            i += step
        return None

    def move_scene(self, step):
        i = self.next_row(step)
        if i is not None:
            self.list.setCurrentRow(i)

    def edit(self, row):
        turn = self.scene.turns[row]
        text = self.fields[row].toPlainText().strip()
        if text == turn.answer:
            self.book.lines.pop(turn.code, None)
        else:
            self.book.lines[turn.code] = text
        self.refresh()

    def mark(self, row):
        turn = self.scene.turns[row]
        if self.keeps[row].isChecked():
            self.book.lines[turn.code] = turn.answer
        else:
            self.book.lines.pop(turn.code, None)
        self.refresh()

    def skip(self, row, checked):
        self.book.mark_unsuitable(self.scene.turns[row].code, checked)
        self.refresh()

    def reset(self, row):
        turn = self.scene.turns[row]
        self.book.mark_unsuitable(turn.code, False)
        self.fields[row].setPlainText(turn.answer)
        self.book.lines.pop(turn.code, None)
        self.refresh()

    def refresh(self):
        book = self.book
        reviewed = book.reviewed
        self.count.setText(f'已看 {len(reviewed)} / {len(book.original)} 轮   ·   换题 {len(book.unsuitable)}')
        self.back.setEnabled(self.next_row(-1) is not None)
        self.forward.setEnabled(self.next_row(1) is not None)
        for i, scene in enumerate(book.scenes):
            n = sum(t.code in reviewed for t in scene.turns)
            self.list.item(i).setText(scene.title + (f'  {n}/3' if n else ''))
        for i, turn in enumerate(self.scene.turns):
            value = book.lines.get(turn.code)
            same = value == turn.answer
            self.keeps[i].setChecked(same)
            skip = turn.code in book.unsuitable
            self.keeps[i].setEnabled(not skip and (value is None or same))
            self.skips[i].setChecked(skip)
            self.skips[i].setEnabled(value is None)
            self.fields[i].setReadOnly(skip)
            self.previews[i].setEnabled(bool(self.fields[i].toPlainText().strip()))
            state = '试写' if value is None else '保留原句' if same else '已改写' if value else '删掉回复'
            self.states[i].setText('八千代  ·  ' + ('题目待换' if skip else state))
        self.copy_button.setEnabled(bool(book.excerpt(self.scene)))
        self.save_button.setEnabled(book.changed)
        counts = book.counts()
        self.notice.setText('有未保存的改动。切换情境会保留草稿。' if book.changed else
                            f"保留 {counts['kept']}   改写 {counts['edited']}   删答 {counts['removed']}   待评 {counts['pending']}"
                            if reviewed else '这些是预先写好的对话，改稿不调用接口。')

    def preview(self, row):
        dialog = LinePreview(self, self.scene.turns[row], self.fields[row].toPlainText().strip())
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def copy_review(self):
        text = self.book.excerpt(self.scene)
        if text:
            QApplication.clipboard().setText(text)
            self.notice.setText('已复制本段已评内容，可以粘贴到聊天里。')

    def save(self):
        try:
            self.book.save()
        except ValueError as exc:
            self.notice.setText(str(exc))
            return False
        except (OSError, sqlite3.Error):
            self.notice.setText('本机加密保存失败。改稿仍在窗口中。')
            return False
        self.refresh()
        self.notice.setText('已在本机加密保存。')
        return True

    def reject(self):
        if self.can_leave():
            super().reject()
