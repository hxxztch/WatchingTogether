"""Inspect private topic matches locally. Never read chat history or request a completion."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from app.ai_author import NOTE_KINDS, trial_matches


_STATE = {'active': '可取用', 'draft': '草稿 · 未启用', 'overflow': '超出两条'}


class NotePreviewDialog(QDialog):
    def __init__(self, parent, notes):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 预览资料匹配')
        self.resize(690, 515)
        self.notes = notes
        self.rows = []
        self.selected = None
        layout = QVBoxLayout(self)
        intro = QLabel('只在本机匹配已保存的作者笔记。不读取聊天，不发给模型。'
                       '每类最多取两条已启用的笔记。具体的词优先，连续英文按一个词算。同等匹配时优先最近修改的。')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.previous = QLineEdit()
        self.previous.setAccessibleName('上一句提问')
        self.previous.setPlaceholderText('可选 · 你上一句问了什么？用于检查“为什么”“那你呢”这样的追问')
        self.query = QLineEdit()
        self.query.setAccessibleName('预览提问')
        self.query.setPlaceholderText('输入想说的话，例如 月读的地图为什么像松饼？')
        for edit in (self.previous, self.query):
            edit.setMaxLength(600)
            edit.setClearButtonEnabled(True)
            layout.addWidget(edit)
        self.results = QTreeWidget()
        self.results.setAccessibleName('匹配的私人笔记')
        self.results.setRootIsDecorated(False)
        self.results.setHeaderLabels(['标题', '类别', '匹配词', '普通聊天'])
        self.results.header().setStretchLastSection(False)
        self.results.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for column, width in enumerate((92, 135, 120), 1):
            self.results.header().setSectionResizeMode(column, QHeaderView.Fixed)
            self.results.setColumnWidth(column, width)
        self.results.setStyleSheet('QTreeWidget { background: #fcfaf7; border: 1px solid #e3d9cf;'
                                   'border-radius: 7px; padding: 4px; }'
                                   'QTreeWidget::item { padding: 6px 4px; }'
                                   'QTreeWidget::item:selected { background: #eedbc9; color: #66462f; }'
                                   'QHeaderView::section { background: #f3ece6; color: #66462f;'
                                   'border: none; padding: 6px 4px; }')
        self.results.currentItemChanged.connect(self.show_note)
        layout.addWidget(self.results, 3)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setStyleSheet('QPlainTextEdit { background: #fff; padding: 7px; border-radius: 7px;'
                                  'border: 1px solid #e3d9cf; font-size: 14px; }')
        self.detail.setAccessibleName('本地预览正文')
        layout.addWidget(self.detail, 2)
        info = QLabel('这里仅检查关键词。闲聊时若选了少提往事，可能只用人物理解。实际发送范围可在聊天后查看“上轮参考”。')
        info.setWordWrap(True)
        layout.addWidget(info)
        bottom = QHBoxLayout()
        self.status = QLabel()
        self.status.setWordWrap(True)
        bottom.addWidget(self.status, 1)
        close = QPushButton('关闭')
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        self.open_note = QPushButton('查看条目')
        self.open_note.setObjectName('primary')
        self.open_note.setAutoDefault(False)
        self.open_note.clicked.connect(self.accept)
        bottom.addWidget(self.open_note)
        layout.addLayout(bottom)
        self.query.textChanged.connect(self.refresh)
        self.previous.textChanged.connect(self.refresh)
        self.refresh()
        self.query.setFocus()

    def refresh(self):
        question = self.query.text().strip()
        previous = self.previous.text().strip()
        self.results.clear()
        self.rows = list(trial_matches(self.notes, question, [previous] if previous else ()))
        for index, (note, cue, state) in enumerate(self.rows):
            original = next((s for s in note.terms() if s.casefold() == cue), cue)
            item = QTreeWidgetItem([note.title, NOTE_KINDS[note.kind], original or '通用', _STATE[state]])
            item.setData(0, Qt.UserRole, index)
            for column in (0, 2):
                item.setToolTip(column, item.text(column))
            self.results.addTopLevelItem(item)
        if self.rows:
            self.results.setCurrentItem(self.results.topLevelItem(0))
            active = sum(s == 'active' for _, _, s in self.rows)
            self.status.setText(f'匹配 {len(self.rows)} 条　可取用 {active} 条')
        else:
            self.show_note(None)
            self.status.setText('没有匹配的笔记，试试换个说法。' if question else '输入一句话查看匹配的资料。')

    def show_note(self, item, *_):
        self.selected = self.rows[item.data(0, Qt.UserRole)][0] if item is not None else None
        self.detail.setPlainText(self.selected.text if self.selected else '')
        self.open_note.setEnabled(bool(self.selected))
