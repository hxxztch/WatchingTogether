"""Read-only views for choosing a question blind and comparing a reply after reveal."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QPlainTextEdit, QPushButton, QVBoxLayout)

from app.ai_author import AuthorLibrary


def _text(title, value=''):
    box = QPlainTextEdit()
    box.setAccessibleName(title)
    box.setReadOnly(True)
    box.setTabChangesFocus(True)
    box.setPlainText(value)
    return box


class BlindQuestionDialog(QDialog):
    """Even the search field is restricted to the exact questions."""
    def __init__(self, parent):
        super().__init__(parent)
        self.questions = AuthorLibrary().review_questions()
        self.selected_question = ''
        self.setWindowTitle('八千代 · 盲评选题')
        self.resize(500, 420)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('只显示提问，相同的问题合并。填入后可修改，发送前请删去私人信息。'))
        self.find = QLineEdit()
        self.find.setPlaceholderText('搜索已存的提问')
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self.filter_questions)
        layout.addWidget(self.find)
        self.items = QListWidget()
        self.items.setAccessibleName('已存的提问')
        self.items.currentRowChanged.connect(self.show_question)
        layout.addWidget(self.items, 2)
        self.preview = _text('完整提问')
        layout.addWidget(self.preview, 1)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton('取消')
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.submit = QPushButton('仅填入提问')
        self.submit.setObjectName('primary')
        self.submit.clicked.connect(self.choose)
        buttons.addWidget(self.submit)
        layout.addLayout(buttons)
        self.filter_questions('')

    def filter_questions(self, query):
        self.items.clear()
        self.rows = tuple(q for q in self.questions if query.strip().casefold() in q.casefold())
        for question in self.rows:
            self.items.addItem(' '.join(question.split()))
        self.submit.setEnabled(bool(self.rows))
        self.preview.setPlaceholderText('没有匹配的问题。' if self.questions else '作者库里还没有评价。')
        self.items.setCurrentRow(0 if self.rows else -1)
        self.show_question(self.items.currentRow())

    def show_question(self, index):
        self.preview.setPlainText(self.rows[index] if index >= 0 else '')

    def choose(self):
        index = self.items.currentRow()
        if index >= 0:
            self.selected_question = self.rows[index]
            self.accept()


class RewriteDialog(QDialog):
    """Only the current visible replies and the author’s rewrites of this exact question."""
    def __init__(self, parent, question, replies, rewrites):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 和我的改写对照')
        self.resize(750 if len(replies) > 1 else 550, 486)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('本轮提问'))
        self.question = _text('本轮提问', question)
        layout.addWidget(self.question, 2)
        answers = QHBoxLayout()
        self.answers = []
        for name, text in replies:
            side = QVBoxLayout()
            heading = QLabel(name)
            heading.setTextFormat(Qt.PlainText)
            side.addWidget(heading)
            box = _text(name, text)
            self.answers.append(box)
            side.addWidget(box)
            answers.addLayout(side, 1)
        layout.addLayout(answers, 4)
        selection = QHBoxLayout()
        title = QLabel('我的改写')
        title.setStyleSheet('font-weight: 600; color: #784c2b;')
        selection.addWidget(title)
        self.choices = QComboBox()
        self.choices.setAccessibleName('同一提问的本机改写')
        for index, (created, rewrite) in enumerate(rewrites, 1):
            self.choices.addItem(f'{index} / {len(rewrites)}　·　{created}', rewrite)
        selection.addWidget(self.choices)
        selection.addStretch()
        layout.addLayout(selection)
        self.rewrite = _text('我的改写', self.choices.currentData())
        self.choices.currentIndexChanged.connect(self.select)
        layout.addWidget(self.rewrite, 3)
        bottom = QHBoxLayout()
        note = QLabel('提问相同，前文可能不同。改写仅在这里对照，不发给模型，也不会自动评分。')
        note.setWordWrap(True)
        bottom.addWidget(note, 1)
        close = QPushButton('返回试聊')
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        layout.addLayout(bottom)

    def select(self, index):
        self.rewrite.setPlainText(self.choices.itemData(index) or '')

    def done(self, result):
        self.choices.clear()
        for box in (self.question, self.rewrite, *self.answers):
            box.clear()
        super().done(result)
