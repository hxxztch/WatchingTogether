"""Review a local request to withdraw or erase selected personal records."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)

from app.ai_learning import plan_date, record_label
from app.ai_memory_store import MemoryStore, StoreError, disputed_versions
from app.ai_voice import habit_label


def _line(text):
    widget = QLabel()
    widget.setWordWrap(True)
    widget.setTextFormat(Qt.PlainText)
    widget.setText(text)
    return widget


def _summary(row):
    if row.kind == 'habit':
        return ('跟随默认 · ' + habit_label(row.key) if row.origin == 'reset'
                else '交流习惯 · ' + habit_label(row.key, row.enabled))
    if row.kind == 'preference':
        return '偏好 · ' + row.text
    day = plan_date(row)
    return record_label(row) + (' · 约在 ' + day if day else '') + ' · ' + row.text


class MemoryRemovalDialog(QDialog):
    """Matching narrows the list only. The owner selects each exact version."""
    def __init__(self, request, parent=None, *, store=None, handwritten=False):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 整理成长记录')
        self.resize(610, 470)
        self.store = store
        self.records = []
        self.handwritten = False
        self.notice = ''
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        heading = _line('哪些记录以后不再用？' if request.withdraw else '选择要处理的记录')
        heading.setStyleSheet('font-size: 17px; font-weight: 600; color: #784c2b;')
        layout.addWidget(heading)
        layout.addWidget(_line('只在本机查找。撤下后可在“成长记录 → 已替换”中恢复。'
                               '删除只影响勾选的版本，其他版本和角色基础版都会保留。'))
        filters = QHBoxLayout()
        self.book = QComboBox()
        self.book.setAccessibleName('成长记录类别')
        for code, label in (('', '全部成长记录'), ('memories', '偏好与经历'), ('habits', '交流习惯')):
            self.book.addItem(label, code)
        self.book.setCurrentIndex(max(0, self.book.findData(request.book)))
        filters.addWidget(self.book)
        self.query = QLineEdit(request.query)
        self.query.setClearButtonEnabled(True)
        self.query.setAccessibleName('查找成长记录')
        self.query.setPlaceholderText('查找片名、偏好或说话习惯')
        filters.addWidget(self.query, 1)
        self.reload_button = QPushButton('刷新')
        self.reload_button.clicked.connect(self.refresh)
        filters.addWidget(self.reload_button)
        layout.addLayout(filters)
        self.items = QListWidget()
        self.items.setAccessibleName('逐条勾选要撤下或删除的记录')
        self.items.setWordWrap(True)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items.setStyleSheet('QListWidget::item { padding: 7px 5px; }')
        layout.addWidget(self.items, 1)
        self.info = _line('')
        layout.addWidget(self.info)
        layout.addWidget(_line('处理成功后，当前窗口的旧对话仍可见，后续不会再发送。已经发出的内容无法撤回。'))
        actions = QHBoxLayout()
        self.manual = QPushButton('查手写记忆…')
        self.manual.setVisible(handwritten)
        self.manual.clicked.connect(self.open_manual)
        actions.addWidget(self.manual)
        actions.addStretch()
        self.back = QPushButton('返回')
        self.back.clicked.connect(self.reject)
        actions.addWidget(self.back)
        self.erase = QPushButton('删除选中…')
        self.erase.clicked.connect(lambda: self.apply(True))
        actions.addWidget(self.erase)
        self.withdraw = QPushButton('撤下选中')
        self.withdraw.setObjectName('primary')
        self.withdraw.clicked.connect(lambda: self.apply(False))
        actions.addWidget(self.withdraw)
        layout.addLayout(actions)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.query.textChanged.connect(self.populate)
        self.book.currentIndexChanged.connect(self.populate)
        self.items.itemChanged.connect(self.update_count)
        self.refresh()
        self.query.setFocus()

    def refresh(self):
        self.error = ''
        try:
            self.store = self.store or MemoryStore()
            self.records = self.store.records()
        except StoreError as exc:
            self.records = []
            self.error = str(exc)
        self.populate()

    def populate(self):
        self.items.blockSignals(True)
        self.items.clear()
        self.rows = []
        query = self.query.text().strip().casefold()
        book = self.book.currentData()
        paused = disputed_versions(self.records)
        for row in self.records:
            # Erasing a dispute would silently resume use of the contested fact.
            if row.origin in ('dispute', 'choose_event', 'reschedule') or (book and row.book != book):
                continue
            summary = _summary(row)
            if query not in '\n'.join((summary, row.text, row.evidence)).casefold():
                continue
            state = {'active': '当前', 'replaced': '已替换', 'pending': '待确认'}[row.state]
            if row.version in paused:
                state = '待核对'
            text = ((row.first_recorded[:10] + ' 记下' if row.kind == 'event' else row.changed[:10])
                    + '  ·  ' + state + '    ' + summary)
            if row.evidence and row.evidence != row.text:
                text += '\n原话  ' + row.evidence
            item = QListWidgetItem(text)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            self.items.addItem(item)
            self.rows.append(row)
        self.items.blockSignals(False)
        self.update_count()

    def selected(self):
        return [r for i, r in enumerate(self.rows) if self.items.item(i).checkState() == Qt.Checked]

    def update_count(self):
        chosen = self.selected()
        active = bool(chosen) and all(r.state == 'active' for r in chosen)
        self.erase.setEnabled(bool(chosen))
        self.withdraw.setEnabled(active)
        if not self.rows:
            self.info.setText(self.error or ('没有匹配的记录。可改用更短的关键词或切换分类。'
                                             if self.records else '本机还没有成长记录。'))
        else:
            self.info.setText(f'找到 {len(self.rows)} 条，已勾选 {len(chosen)} 条。' +
                              ('待确认和已替换的记录没有生效，无需撤下。' if chosen and not active else ''))

    def open_manual(self):
        self.handwritten = True
        self.reject()

    def apply(self, permanent):
        chosen = self.selected()
        if not chosen:
            return
        if permanent and QMessageBox.question(
                self, '永久删除记录', f'永久删除勾选的 {len(chosen)} 条记录？此操作无法撤销。'
                '未勾选的版本不会自动恢复。', QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.store.remove_selected(chosen, permanent=permanent)
        except StoreError as exc:
            self.refresh()
            self.info.setText(str(exc))
            return
        self.notice = ('已删除' if permanent else '已撤下') + f' {len(chosen)} 条成长记录。'
        self.accept()
