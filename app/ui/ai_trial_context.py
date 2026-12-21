"""Select an ephemeral common conversation before comparing two public versions."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
                               QPushButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from app.ai_scenarios import MAX_TURNS
from app.ai_trial import TrialInputError, shared_history, shared_turns
from app.ui.ai_transcript import ChatTranscript


TRIAL_STYLE = ('QPlainTextEdit, QLineEdit { background: #fff; border: 1px solid #e3d9cf;'
               'border-radius: 7px; padding: 5px; }'
               'QPlainTextEdit:focus, QLineEdit:focus { border-color: #c78258; }'
               'QPushButton:disabled, QPushButton#primary:disabled { color: #93867b;'
               'background: #f0ece7; border-color: #e6dfd7; }')


class ManualTurns(QWidget):
    """Only explicit text entry. Switching turns retains each unfinished pair."""
    changed = Signal()

    def __init__(self, initial=()):
        super().__init__()
        self.rows = list(initial or (('', ''),))
        self.index = 0
        fields = QVBoxLayout(self)
        fields.setContentsMargins(0, 0, 0, 0)
        controls = QHBoxLayout()
        self.picker = QComboBox()
        self.picker.setAccessibleName('编辑第几轮前文')
        controls.addWidget(self.picker, 1)
        self.add = QPushButton('追加一轮')
        self.remove = QPushButton('删除本轮')
        for button in (self.add, self.remove):
            button.setAutoDefault(False)
            controls.addWidget(button)
        fields.addLayout(controls)
        self.question, self.answer = QPlainTextEdit(), QPlainTextEdit()
        for caption, field, hint in (
                ('我的话', self.question, '这一轮你会怎么说，最多 600 字'),
                ('八千代的回复', self.answer, '手写一条两边都要接着聊的回复，最多 1200 字')):
            fields.addWidget(QLabel(caption))
            field.setAccessibleName(caption)
            field.setPlaceholderText(hint)
            field.setTabChangesFocus(True)
            fields.addWidget(field, 2 if field is self.answer else 1)
            field.textChanged.connect(self.record)
        self.picker.currentIndexChanged.connect(self.select)
        self.add.clicked.connect(self.append)
        self.remove.clicked.connect(self.delete)
        self.rebuild(0)

    def rebuild(self, index):
        self.picker.blockSignals(True)
        self.picker.clear()
        for i in range(len(self.rows)):
            self.picker.addItem('前文第 %d 轮　/　共 %d 轮' % (i + 1, len(self.rows)))
        self.picker.setCurrentIndex(index)
        self.picker.blockSignals(False)
        self.remove.setEnabled(len(self.rows) > 1)
        self.add.setEnabled(len(self.rows) < MAX_TURNS)
        self.select(index)
        self.changed.emit()

    def select(self, index):
        self.index = index
        for field, text in zip((self.question, self.answer), self.rows[index]):
            field.blockSignals(True)
            field.setPlainText(text)
            field.blockSignals(False)

    def record(self):
        self.rows[self.index] = (self.question.toPlainText(), self.answer.toPlainText())
        self.changed.emit()

    def append(self):
        if len(self.rows) < MAX_TURNS:
            self.rows.append(('', ''))
            self.rebuild(len(self.rows) - 1)
            self.question.setFocus()

    def delete(self):
        if len(self.rows) <= 1:
            return
        if any(self.rows[self.index]) and QMessageBox.question(
                self, '删除本轮', '删除前文中第 %d 轮问答？' % (self.index + 1),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.rows.pop(self.index)
        self.rebuild(min(len(self.rows) - 1, self.index))

    def values(self):
        return tuple((q.strip(), a.strip()) for q, a in self.rows)

    def locate(self, index, field):
        if index is not None and 0 <= index < len(self.rows):
            self.picker.setCurrentIndex(index)
            (self.answer if field == 'assistant' else self.question).setFocus()

    def clear(self):
        self.rows.clear()
        for field in (self.question, self.answer):
            field.blockSignals(True)
            field.clear()


class TrialContextDialog(QDialog):
    def __init__(self, parent, sources, key, *, batch=False, initial=()):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 选择共同前文')
        self.setStyleSheet(TRIAL_STYLE)
        self.resize(570, 510)
        self.pairs = ()
        self.sources = sources
        self.key = key
        self.batch = batch
        layout = QVBoxLayout(self)
        heading = QLabel('让两版从同一段对话接着聊')
        heading.setStyleSheet('font-size: 16px; font-weight: 600;')
        layout.addWidget(heading)
        info = QLabel('给每个问题加上同一段前文，分别在本机预览。只有选题进入试聊并点发送后，'
                      '这段前文才会随问题发给所选接口。' if batch else
                      '另开试聊，原对话保留。这里不发请求。到新窗口点发送后，所选前文会按普通聊天规则发给当前接口。'
                      '关闭试聊即清空，保存评价也只记前文轮数。')
        info.setWordWrap(True)
        layout.addWidget(info)

        controls = QHBoxLayout()
        self.source = QComboBox()
        self.source.setAccessibleName('共同前文的来源')
        self.source.addItem('手动填写前文')
        for title, _ in sources:
            self.source.addItem('沿用' + title + '的对话')
        controls.addWidget(self.source, 1)
        self.count = QSpinBox()
        self.count.setAccessibleName('沿用最近几轮')
        self.count.setPrefix('最近 ')
        self.count.setSuffix(' 轮')
        controls.addWidget(self.count)
        layout.addLayout(controls)
        self.source.setVisible(bool(sources))
        self.stack = QStackedWidget()
        self.manual = ManualTurns(initial if batch else ())
        self.question, self.answer = self.manual.question, self.manual.answer
        self.manual.changed.connect(self.refresh)
        self.stack.addWidget(self.manual)
        self.preview = ChatTranscript()
        self.preview.setAccessibleName('两版将共用的前文')
        self.stack.addWidget(self.preview)
        layout.addWidget(self.stack, 1)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.issue = ()
        self.locate = QPushButton('定位到这一轮')
        self.locate.setAutoDefault(False)
        self.locate.clicked.connect(self.show_issue)
        actions.addWidget(self.locate)
        actions.addStretch()
        cancel = QPushButton('返回')
        cancel.clicked.connect(self.reject)
        self.start = QPushButton('用于批量预览' if batch else '新开对照试聊')
        self.start.setObjectName('primary')
        self.start.clicked.connect(self.accept)
        for button in (cancel, self.start):
            button.setAutoDefault(False)
            actions.addWidget(button)
        layout.addLayout(actions)
        self.source.currentIndexChanged.connect(self.choose)
        self.count.valueChanged.connect(self.refresh)
        self.manual.picker.currentIndexChanged.connect(self.refresh)
        self.choose()

    def show_issue(self):
        if self.issue:
            self.manual.locate(*self.issue)

    def choose(self):
        source = self.source.currentIndex()
        self.stack.setCurrentIndex(int(bool(source)))
        self.count.setVisible(bool(source))
        if source:
            last = min(MAX_TURNS, len(self.sources[source - 1][1]) // 2)
            self.count.setRange(1, last)
            self.count.setValue(last)
        self.refresh()

    def refresh(self):
        self.pairs = ()
        self.issue = ()
        self.locate.hide()
        self.start.setEnabled(False)
        source = self.source.currentIndex()
        if not source:
            history = shared_history(self.manual.values())
        else:
            history = self.sources[source - 1][1][-2 * self.count.value():]
            self.preview.clear()
            for turn in history:
                if turn['role'] == 'user':
                    self.preview.user(turn['content'])
                else:
                    self.preview.assistant(turn['content'])
        try:
            self.pairs = shared_turns(history, self.key)
        except ValueError as exc:
            self.status.setText(str(exc))
            # Editing a later turn must not move the caret until the author chooses to jump.
            if not source and isinstance(exc, TrialInputError) and exc.index != self.manual.index:
                self.issue = (exc.index, exc.field)
                self.locate.show()
            return
        self.status.setText(f'每个问题都接在这 {len(self.pairs)} 轮之后。临时前文关窗即清空。' if self.batch else
                            f'两版将共用以上 {len(self.pairs)} 轮。请先核对内容，确认愿意随问题发送。')
        self.start.setEnabled(True)

    def done(self, result):
        # Only the accepted pairs are needed by the following window.
        if result != QDialog.Accepted:
            self.pairs = ()
        self.sources = ()
        self.issue = ()
        self.key = ''
        self.manual.clear()
        self.preview.clear()
        super().done(result)
