"""Local review of adjacent dialogue turns, with optional timed preview."""
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)

from app.ui.ai_trial import TrialPane, label
from app.ai_edition import Preview
from tools.yachiyo_drafts import RewriteBook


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


class DraftEditor(QDialog):
    def __init__(self, parent=None, *, book=None):
        super().__init__(parent)
        self.book = book or RewriteBook()
        self.setWindowTitle('月见八千代 · 我来改对白')
        self.resize(970, 744)
        self.setMinimumSize(810, 625)
        self.setStyleSheet("""
            QListWidget { color:#4c433d; background:#fffefd; border:1px solid #e5dcd4;
                          border-radius:10px; padding:5px; outline:none; }
            QListWidget::item { padding:8px 6px; border-radius:5px; }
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
        title = QLabel('八千代  /  对白试写 01')
        title.setObjectName('eyebrow')
        side.addWidget(title)
        self.count = QLabel()
        self.count.setObjectName('cardTitle')
        side.addWidget(self.count)
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜情境、原话或轮次')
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
        body.addWidget(label('直接改八千代的话，每行一条消息。想删掉整轮就清空，原话合适可点“保留”。'))
        self.fields, self.questions, self.states, self.keeps, self.previews = [], [], [], [], []
        for row in range(3):
            card = QFrame()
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
            for item in (play, keep, button('还原', lambda checked=False, i=row: self.reset(i))):
                controls.addWidget(item)
            stack.addLayout(controls)
            body.addWidget(card, 1)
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
        self.refresh()

    def filter_items(self, query):
        query = query.strip().casefold()
        visible = []
        for i, scene in enumerate(self.book.scenes):
            match = query in scene.title.casefold() or any(
                query in (t.code + ' ' + t.question + ' ' + t.answer).casefold() for t in scene.turns)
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

    def reset(self, row):
        turn = self.scene.turns[row]
        self.fields[row].setPlainText(turn.answer)
        self.book.lines.pop(turn.code, None)
        self.refresh()

    def refresh(self):
        book = self.book
        self.count.setText(f'已评 {len(book.lines)} / {len(book.original)} 轮')
        self.back.setEnabled(self.next_row(-1) is not None)
        self.forward.setEnabled(self.next_row(1) is not None)
        for i, scene in enumerate(book.scenes):
            n = sum(t.code in book.lines for t in scene.turns)
            self.list.item(i).setText(scene.title + (f'  {n}/3' if n else ''))
        for i, turn in enumerate(self.scene.turns):
            value = book.lines.get(turn.code)
            same = value == turn.answer
            self.keeps[i].setChecked(same)
            self.keeps[i].setEnabled(value is None or same)
            self.previews[i].setEnabled(bool(self.fields[i].toPlainText().strip()))
            state = '试写' if value is None else '保留原句' if same else '已改写' if value else '删掉回复'
            self.states[i].setText('八千代  ·  ' + state)
        self.copy_button.setEnabled(bool(book.excerpt(self.scene)))
        self.save_button.setEnabled(book.changed)
        self.notice.setText('有改动还没保存。切换情境会保留草稿。' if book.changed else
                            f'已保存 {len(book.revised())} 轮改写。' if book.lines else '这些是预先写好的对话，改稿不调用接口。')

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
        if self.book.changed:
            choice = QMessageBox.question(self, '还有未保存的改动', '关闭前保存全部改稿吗？',
                                          QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
            if choice == QMessageBox.Cancel or (choice == QMessageBox.Save and not self.save()):
                return
        super().reject()
