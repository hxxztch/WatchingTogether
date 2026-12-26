"""Local review of adjacent dialogue turns, with optional timed preview."""
import sqlite3

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QTabBar, QVBoxLayout)

from app.ui.ai_trial import label
from tools.yachiyo_draft_previews import LinePreview, ScenePreview, button
from tools.yachiyo_drafts import BOOKS, RewriteBook
from tools.yachiyo_draft_practice import practice_pair


class PracticeDialog(QDialog):
    """Choose between public exercises without copying the source dialogue into a request."""
    def __init__(self, parent, choices):
        super().__init__(parent)
        self.selected = ''
        self.fields = []
        self.buttons = {}
        self.setWindowTitle('同类试聊  ·  ' + parent.scene.title)
        self.resize(790, 428)
        self.setMinimumSize(600, 338)
        self.setStyleSheet('QPlainTextEdit:read-only { color:#483d35; background:#fffefd; }')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(12)
        layout.addWidget(label('换个场景听一听。只会填入选中的公开问题和示例前文，不会带入改稿或自动发送。'))
        cards = QHBoxLayout()
        cards.setSpacing(14)
        layout.addLayout(cards, 1)
        for code, name, question, history in choices:
            stack = QVBoxLayout()
            cards.addLayout(stack, 1)
            head = label(code + '   ' + name)
            head.setObjectName('cardTitle')
            stack.addWidget(head)
            turns = [f'你　{q}\n八千代　{a}' for q, a in history]
            context = f'带 {len(turns)} 轮公开前文' if turns else '直接提问，不带前文'
            stack.addWidget(label(context))
            field = QPlainTextEdit('\n\n'.join(turns + ['这次问　' + question]))
            field.setAccessibleDescription(context)
            # The question is the actionable part. Long histories can scroll up.
            field.moveCursor(QTextCursor.MoveOperation.End)
            field.setAccessibleName(name + '的公开前文和问题')
            field.setTabChangesFocus(True)
            field.setReadOnly(True)
            self.fields.append(field)
            stack.addWidget(field, 1)
            choose = button('填入 ' + code, lambda checked=False, key=code: self.use(key))
            choose.setAccessibleName('把「' + name + '」填入试聊，' + context)
            self.buttons[code] = choose
            stack.addWidget(choose)
        layout.addWidget(button('回去改稿', self.reject))

    def showEvent(self, event):
        super().showEvent(event)
        # Wrapping isn't final until the fields have a viewport.
        for field in self.fields:
            field.ensureCursorVisible()

    def use(self, code):
        self.selected = code
        self.accept()


class BookReviewDialog(QDialog):
    """Explore just this book's draft. Checking items never changes a review."""
    FILTERS = {'pending': '待评', 'edited': '改写', 'kept': '保留',
               'removed': '删答', 'unsuitable': '换题', 'all': '全部'}

    def __init__(self, parent):
        super().__init__(parent)
        book = self.book = parent.book
        self.setWindowTitle('核对本册  ·  ' + parent.sets.tabText(parent.active_set))
        self.setStyleSheet('QPlainTextEdit:read-only { color:#52483f; background:#fffefd; }')
        self.resize(800, 568)
        self.setMinimumSize(710, 478)
        self.target = None
        self.requested = ()
        self.rows = {t.code: (i, j, scene, t) for i, scene in enumerate(book.scenes)
                     for j, t in enumerate(scene.turns)}
        available = book.available_to_replace
        counts = book.counts()
        counts['all'] = len(self.rows)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 13)
        layout.setSpacing(10)
        self.tabs = QTabBar()
        self.tabs.setAccessibleName('按本册评价筛选')
        self.tabs.setDrawBase(False)
        for key, title in self.FILTERS.items():
            self.tabs.setTabData(self.tabs.addTab(f'{title}  {counts[key]}'), key)
        if not counts['pending']:
            self.tabs.setCurrentIndex(self.tabs.count() - 1)
        layout.addWidget(self.tabs)
        self.search = QLineEdit()
        self.search.setPlaceholderText('输入数字定位轮次，或搜情境、问题、原答和改稿')
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        QShortcut(QKeySequence.Find, self, activated=self.search.setFocus)
        middle = QHBoxLayout()
        layout.addLayout(middle, 1)
        left = QVBoxLayout()
        middle.addLayout(left)
        self.list = QListWidget()
        self.list.setFixedWidth(298)
        self.list.setAccessibleName('符合筛选的轮次，按空格勾选待评题')
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        left.addWidget(self.list, 1)
        self.items = {}
        for code, (_, _, scene, turn) in self.rows.items():
            item = QListWidgetItem(f'{code}   {turn.question}', self.list)
            item.setData(Qt.UserRole, code)
            if code in available:
                item.setCheckState(Qt.Unchecked)
            else:
                item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
            self.items[code] = item
        actions = QHBoxLayout()
        left.addLayout(actions)
        self.pick = button('勾选显示的待评题', lambda: self.check_items(True))
        self.unpick = button('清空勾选', lambda: self.check_items(False))
        actions.addWidget(self.pick)
        actions.addWidget(self.unpick)
        right = QVBoxLayout()
        right.setContentsMargins(6, 0, 0, 0)
        middle.addLayout(right, 1)
        self.caption = label()
        self.caption.setObjectName('status')
        self.question = label()
        self.question.setObjectName('ask')
        right.addWidget(self.caption)
        right.addWidget(self.question)
        self.original = self.readout(right, '原答')
        self.current = self.readout(right, '当前评价或改稿')
        self.jump = button('回到这轮', self.visit)
        right.addWidget(self.jump)
        layout.addWidget(label('只有未评过的题可以勾选。换题只表示问题不合适，不评价回答。'))
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        self.status = label()
        self.status.setObjectName('status')
        bottom.addWidget(self.status, 1)
        bottom.addWidget(button('返回', self.reject))
        self.apply = button('将勾选题标为换题…', self.confirm)
        self.apply.setObjectName('primary')
        bottom.addWidget(self.apply)
        self.list.currentItemChanged.connect(self.describe)
        self.list.itemChanged.connect(self.refresh_selection)
        self.tabs.currentChanged.connect(self.filter_items)
        self.search.textChanged.connect(self.filter_items)
        self.filter_items()

    @staticmethod
    def readout(layout, title):
        field = QPlainTextEdit()
        field.setAccessibleName(title)
        field.setReadOnly(True)
        field.setTabChangesFocus(True)
        layout.addWidget(label(title))
        layout.addWidget(field, 1)
        return field

    def filter_items(self):
        tab = self.tabs.tabData(self.tabs.currentIndex())
        query = self.search.text().strip().casefold()
        number = f'{int(query):02d}' if query.isdecimal() and len(query) <= 2 else None
        visible = []
        with QSignalBlocker(self.list):
            for code, item in self.items.items():
                _, _, scene, turn = self.rows[code]
                found = code == number if number else query in ' '.join((
                    scene.title, turn.question, turn.answer, self.book.lines.get(code, ''))).casefold()
                match = (tab == 'all' or tab == self.book.status(code)) and found
                item.setHidden(not match)
                if match:
                    visible.append(item)
            if not visible:
                self.list.setCurrentRow(-1)
            elif self.list.currentItem() not in visible:
                self.list.setCurrentItem(visible[0])
        self.describe(self.list.currentItem())
        self.refresh_selection()

    def describe(self, item):
        self.jump.setEnabled(item is not None)
        if item is None:
            self.caption.setText('当前筛选没有匹配的对白。')
            self.question.clear()
            self.original.clear()
            self.current.clear()
            return
        code = item.data(Qt.UserRole)
        _, _, scene, turn = self.rows[code]
        state = self.book.status(code)
        self.caption.setText(f'{scene.title}   /   {self.FILTERS[state]}')
        self.question.setText(f'{code}   你　{turn.question}')
        self.original.setPlainText(turn.answer)
        note = {'pending': '尚未评价。', 'kept': '保留原答。', 'removed': '删掉回答，保留这个问题。',
                'unsuitable': '换题，不评价这一轮的回答。'}
        if state == 'pending' and code not in self.book.available_to_replace:
            note[state] = '正在撤回已保存的评价。请回到这轮单独处理。'
        self.current.setPlainText(note.get(state, self.book.lines.get(code, '')))

    def check_items(self, checked):
        with QSignalBlocker(self.list):
            for code in self.book.available_to_replace:
                item = self.items[code]
                if not checked or not item.isHidden():
                    item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.refresh_selection()

    def checked_codes(self):
        return tuple(code for code, item in self.items.items() if item.checkState() == Qt.Checked)

    def refresh_selection(self):
        selected = self.checked_codes()
        hidden = sum(self.items[code].isHidden() for code in selected)
        count = sum(not item.isHidden() for item in self.items.values())
        other = f'，其中 {hidden} 题不在当前列表' if hidden else ''
        self.status.setText(f'显示 {count} 轮   ·   已勾选 {len(selected)} 题{other}')
        self.apply.setEnabled(bool(selected))
        self.unpick.setEnabled(bool(selected))
        self.pick.setEnabled(any(not self.items[code].isHidden() and code not in selected
                                 for code in self.book.available_to_replace))

    def visit(self):
        item = self.list.currentItem()
        if item is not None:
            self.target = self.rows[item.data(Qt.UserRole)][:2]
            self.accept()

    def confirm(self):
        codes = self.checked_codes()
        if not codes:
            return
        numbers = '\n'.join('、'.join(codes[i:i + 10]) for i in range(0, len(codes), 10))
        message = (f'将本册以下 {len(codes)} 轮标为换题？\n\n{numbers}'
                   + '\n\n仅加入草稿，保存前可以撤销。')
        if QMessageBox.question(self, '确认换题轮次', message, QMessageBox.Ok | QMessageBox.Cancel,
                                QMessageBox.Cancel) == QMessageBox.Ok:
            self.requested = codes
            self.accept()


class TurnCard(QFrame):
    def hasHeightForWidth(self):
        # Let the outer layout divide space by the number of dialogue lines.
        # Word-wrapped questions otherwise force three full-sized text edits.
        return False


class DraftEditor(QDialog):
    def __init__(self, parent=None, *, book=None, deck=None, topics=()):
        super().__init__(parent)
        self.deck, self.topics = deck or {}, dict(topics)
        self.topic = ''
        self.book = book or RewriteBook(next(iter(BOOKS.values())))
        self.positions = {}
        self.batches = []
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
        self.review = button('核对本册', self.review_book)
        self.undo = button('撤销批量换题', self.undo_batch)
        self.practice = button('同类试聊', self.try_related)
        self.practice.setToolTip('看看与本段相关的两道公开题')
        controls = QHBoxLayout()
        controls.addWidget(self.review)
        controls.addWidget(self.practice)
        side.addLayout(controls)
        side.addWidget(self.undo)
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
        self.read_segment = button('连读本段', self.preview_scene)
        head.addWidget(self.read_segment)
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
            skip = button('换题', lambda checked=False, i=row: self.skip(i))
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

    def practice_choices(self):
        pair = practice_pair(self.book.key, self.scene.turns[0].code, self.deck)
        if not pair or any(code not in self.topics for code in pair[1:]):
            return ()
        return tuple((code, self.topics[code], self.deck[code]['ask'], self.deck[code].get('prior', ()))
                     for code in pair[1:])

    def try_related(self):
        choices = self.practice_choices()
        if not choices:
            return
        panel = PracticeDialog(self, choices)
        try:
            if panel.exec() != QDialog.Accepted or panel.selected not in {row[0] for row in choices}:
                return
            if self.book.changed:
                reply = QMessageBox.question(self, '改稿还没保存', '先把本册改动保存在本机，再回到试聊？',
                                             QMessageBox.Save | QMessageBox.Cancel, QMessageBox.Cancel)
                if reply != QMessageBox.Save or not self.save():
                    return
            self.topic = panel.selected
            self.accept()
        finally:
            panel.deleteLater()

    def review_book(self):
        panel = BookReviewDialog(self)
        try:
            if panel.exec() != QDialog.Accepted:
                return
            if panel.target is not None:
                index, row = panel.target
                self.search.clear()
                self.list.setCurrentRow(index)
                self.list.scrollToItem(self.list.item(index))
                self.fields[row].setFocus()
            elif panel.requested:
                try:
                    self.batches.append(self.book.mark_pending(panel.requested))
                except ValueError as exc:
                    self.notice.setText(str(exc))
                    return
                self.refresh()
                self.notice.setText(f'已将 {len(panel.requested)} 题放进换题草稿，保存前可撤销。')
        finally:
            panel.deleteLater()

    def undo_batch(self):
        if self.batches:
            for code in self.batches.pop():
                self.book.mark_unsuitable(code, False)
            self.refresh()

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
        self.batches.clear()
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
        self.practice.setVisible(bool(self.practice_choices()))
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

    def skip(self, row):
        self.book.mark_unsuitable(self.scene.turns[row].code, self.skips[row].isChecked())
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
        # If a row is individually reopened, later decisions belong to the author.
        self.batches = [left for batch in self.batches if (left := batch & book.unsuitable)]
        self.undo.setVisible(bool(self.batches))
        if self.batches:
            self.undo.setText(f'撤销上次批量换题  ·  {len(self.batches[-1])} 题')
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

    def preview_scene(self):
        dialog = ScenePreview(self, self.scene.title, self.book.reading(self.scene))
        try:
            if dialog.exec() == QDialog.Accepted and dialog.target is not None:
                self.fields[dialog.target].setFocus()
        finally:
            dialog.deleteLater()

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
        self.batches.clear()
        self.refresh()
        self.notice.setText('已在本机加密保存。')
        return True

    def reject(self):
        if self.can_leave():
            super().reject()
