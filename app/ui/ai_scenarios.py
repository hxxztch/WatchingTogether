"""Private, reusable prompts written by the author. This window cannot send messages."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
                               QPlainTextEdit, QPushButton, QVBoxLayout)

from app.ai_memory_store import StoreError
from app.ai_scenarios import MAX_TURNS, Scenario, ScenarioStore, context_examples
from app.ai_trial import TrialInputError, compare_contexts
from app.ui.ai_trial_context import ManualTurns, TRIAL_STYLE


def _label(text=''):
    result = QLabel(text)
    result.setWordWrap(True)
    result.setTextFormat(Qt.PlainText)
    return result


def preview_text(item):
    lines = []
    for i, (question, answer) in enumerate(item.pairs, 1):
        lines.extend((f'第 {i} 轮　我　{question}', '八千代　' + answer, ''))
    lines.append('追问　' + item.question)
    return '\n'.join(lines)


class ContextExamplesDialog(QDialog):
    """One released character, one question, two fictional histories. No saved profile or provider."""
    def __init__(self, parent):
        super().__init__(parent)
        self.selected = None
        cases = context_examples()
        self.groups = tuple(zip(cases[::2], cases[1::2]))
        self.setWindowTitle('八千代 · 同句换前文')
        self.setStyleSheet(TRIAL_STYLE)
        self.resize(890, 560)
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(_label('两边最后都说'))
        self.question = QComboBox()
        self.question.setAccessibleName('两段对话共用的最后一句')
        self.question.addItems([left.question for left, _ in self.groups])
        top.addWidget(self.question, 1)
        self.prev = QPushButton('上一组')
        self.next_group = QPushButton('下一组')
        self.prev.clicked.connect(lambda: self.question.setCurrentIndex(self.question.currentIndex() - 1))
        self.next_group.clicked.connect(lambda: self.question.setCurrentIndex(self.question.currentIndex() + 1))
        self.position = _label()
        top.addWidget(self.prev)
        top.addWidget(self.position)
        top.addWidget(self.next_group)
        layout.addLayout(top)
        layout.addWidget(_label('对照当前基础版会参考的资料和习惯。前文均为虚构，查看时不调用模型，也不保存。'))
        self.columns = []
        body = QHBoxLayout()
        for i, side in enumerate('AB'):
            column = QVBoxLayout()
            heading = _label()
            heading.setStyleSheet('font-weight: 600; color: #784c2b;')
            column.addWidget(heading)
            history = QPlainTextEdit(readOnly=True)
            history.setAccessibleName(f'{side} 组示例对话')
            history.setMaximumHeight(132)
            column.addWidget(history)
            column.addWidget(_label('本轮参考'))
            report = QPlainTextEdit(readOnly=True)
            report.setAccessibleName(f'{side} 组基础版参考')
            column.addWidget(report, 1)
            use = QPushButton(f'用 {side} 新建情境')
            use.clicked.connect(lambda checked=False, index=i: self.choose(index))
            column.addWidget(use)
            self.columns.append((heading, history, report, use))
            body.addLayout(column, 1)
        layout.addLayout(body, 1)
        bottom = QHBoxLayout()
        self.status = _label()
        bottom.addWidget(self.status, 1)
        back = QPushButton('返回')
        back.clicked.connect(self.reject)
        bottom.addWidget(back)
        layout.addLayout(bottom)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.question.currentIndexChanged.connect(self.compare)
        self.compare(0)

    def compare(self, index):
        if not 0 <= index < len(self.groups):
            return
        self.prev.setEnabled(index > 0)
        self.next_group.setEnabled(index + 1 < len(self.groups))
        self.position.setText(f' {index + 1} / {len(self.groups)} ')
        cases = self.groups[index]
        try:
            changed, reports = compare_contexts(*cases)
            summary = '、'.join(changed) + '有差异，已排在前面。' if changed else '两边显示的参考项目相同。'
            self.status.setText(summary + '新建情境后还可以修改，点保存才会留存。')
        except (OSError, StoreError, ValueError):
            self.status.setText('暂时无法核对基础版，仍可用示例新建情境。')
            reports = ('', '')
        for case, (heading, history, view, _), report in zip(cases, self.columns, reports):
            heading.setText(case.title)
            history.setPlainText(preview_text(case).replace('\n\n', '\n'))
            view.setPlainText(report)

    def choose(self, side):
        self.selected = self.groups[self.question.currentIndex()][side]
        self.accept()


class ScenarioEditor(QDialog):
    """Seed only a question and, optionally, other manually written test turns."""
    def __init__(self, parent, library, *, original=None, question='', pairs=(), title='', key=''):
        super().__init__(parent)
        self.store = ScenarioStore(library)
        self.key, self.original, self.saved = key, original, None
        self.setWindowTitle('八千代 · ' + ('修改试聊情境' if original else '新建试聊情境'))
        self.resize(620, 590)
        self.setStyleSheet(TRIAL_STYLE)
        layout = QVBoxLayout(self)
        layout.addWidget(_label(f'手写 1 到 {MAX_TURNS} 轮前文，再留一句想听她怎么答的追问。只保存在本机作者库。'
                                '试聊时点发送，前文和问题会交给所选接口。请勿填写私人对话。'))
        self.title = QLineEdit()
        self.title.setAccessibleName('情境标题')
        self.title.setPlaceholderText('情境标题，最多 48 字。标题不会发给模型')
        self.title.setText(original.title if original else title)
        layout.addWidget(self.title)
        self.manual = ManualTurns(original.pairs if original else pairs)
        layout.addWidget(self.manual, 1)
        layout.addWidget(_label('留给两版八千代的追问'))
        self.question = QPlainTextEdit()
        self.question.setAccessibleName('情境的追问')
        self.question.setPlaceholderText('如“那她是什么时候写的？”　最多 600 字')
        self.question.setPlainText(original.question if original else question)
        self.question.setTabChangesFocus(True)
        self.question.setMaximumHeight(74)
        layout.addWidget(self.question)
        self.initial = self.values()
        self.status = _label('修改前文或追问后，新评价会单独分组。以往的评价仍可回看。' if original else
                             '保存不联网。不会写入角色设定、交流习惯或成长记录。')
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        actions.addStretch()
        cancel = QPushButton('取消')
        cancel.clicked.connect(self.reject)
        self.save = QPushButton('保存到作者库')
        self.save.setObjectName('primary')
        self.save.clicked.connect(self.commit)
        for button in (cancel, self.save):
            button.setAutoDefault(False)
            actions.addWidget(button)
        layout.addLayout(actions)

    def values(self):
        return self.title.text().strip(), self.manual.values(), self.question.toPlainText().strip()

    def commit(self):
        try:
            self.saved = self.store.save(Scenario(*self.values()), original=self.original, key=self.key)
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
            if isinstance(exc, TrialInputError):
                if exc.field == 'title':
                    self.title.setFocus()
                elif exc.field == 'question':
                    self.question.setFocus()
                else:
                    self.manual.locate(exc.index, exc.field)
            return
        self.accept()

    def reject(self):
        if self.initial and self.values() != self.initial and QMessageBox.question(
                self, '放弃修改', '放弃刚才对情境的修改？',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        super().reject()

    def done(self, result):
        self.original, self.initial, self.key = None, None, ''
        self.title.clear()
        self.question.clear()
        self.manual.clear()
        super().done(result)


class ScenarioView(QDialog):
    """Look up just the linked, still-current text on explicit request."""
    def __init__(self, parent, library, sample):
        super().__init__(parent)
        library.check_sample(sample)
        with library.connect() as db:
            item = ScenarioStore(library).lookup(db, sample.scenario_id)
        self.setWindowTitle('八千代 · 评价时的试聊情境')
        self.resize(610, 440)
        self.setStyleSheet(TRIAL_STYLE)
        layout = QVBoxLayout(self)
        heading = _label(item.title)
        heading.setStyleSheet('font-size: 16px; font-weight: 600;')
        layout.addWidget(heading)
        self.view = QPlainTextEdit(readOnly=True)
        self.view.setAccessibleName('评价关联的手写前文和追问')
        self.view.setPlainText(preview_text(item))
        layout.addWidget(self.view, 1)
        close = QPushButton('返回评价')
        close.clicked.connect(self.accept)
        layout.addWidget(close, 0, Qt.AlignRight)

    def done(self, result):
        self.view.clear()
        super().done(result)


class ScenarioDialog(QDialog):
    """Choose from test scenarios without showing answers, reviews, or model labels."""
    def __init__(self, parent, library, *, pick=False, key=''):
        super().__init__(parent)
        self.store = ScenarioStore(library)
        self.key, self.selected, self.pick = key, None, pick
        self.setWindowTitle('八千代 · 试聊情境')
        self.resize(790, 480)
        self.setStyleSheet(TRIAL_STYLE)
        layout = QVBoxLayout(self)
        layout.addWidget(_label('把同一句追问放回不同的场景，听听她会怎么接。这里只有手写的测试对话。'
                                '保存和查看不联网，试聊时点发送才会把前文和问题交给所选接口。'))
        body = QHBoxLayout()
        left = QVBoxLayout()
        self.find = QLineEdit()
        self.find.setPlaceholderText('搜索标题、前文或追问')
        self.find.setClearButtonEnabled(True)
        left.addWidget(self.find)
        self.items = QListWidget()
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items.setTextElideMode(Qt.ElideRight)
        self.items.setStyleSheet('QListWidget::item { padding: 7px; }')
        self.items.setAccessibleName('手写的试聊情境')
        left.addWidget(self.items, 1)
        body.addLayout(left, 2)
        self.view = QPlainTextEdit(readOnly=True)
        self.view.setAccessibleName('所选情境的全部前文和追问')
        self.view.setPlaceholderText('新建一个情境，给两版八千代同样的前文和追问。')
        body.addWidget(self.view, 3)
        layout.addLayout(body, 1)
        self.status = _label()
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.new = QPushButton('新建情境')
        self.new.clicked.connect(lambda: self.edit())
        self.examples = QPushButton('同句换前文')
        self.examples.clicked.connect(self.browse_examples)
        self.change = QPushButton('修改')
        self.change.clicked.connect(lambda: self.edit(self.current()))
        self.remove = QPushButton('删除')
        self.remove.clicked.connect(self.delete)
        for button in (self.new, self.examples, self.change, self.remove):
            actions.addWidget(button)
        actions.addStretch()
        close = QPushButton('返回')
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        self.use = QPushButton('带入对照试聊')
        self.use.setObjectName('primary')
        self.use.setVisible(pick)
        self.use.clicked.connect(self.choose)
        actions.addWidget(self.use)
        layout.addLayout(actions)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.items.currentRowChanged.connect(self.select)
        self.find.textChanged.connect(self.filter)
        self.refresh()

    def refresh(self, uid=''):
        self.all_rows = self.store.all()
        self.find.clear()
        self.filter()
        if uid:
            self.items.setCurrentRow(next((i for i, row in enumerate(self.rows) if row.uid == uid), -1))

    def filter(self, *_):
        query = self.find.text().strip().casefold()
        self.rows = [s for s in self.all_rows if not query or query in s.title.casefold()
                     or query in preview_text(s).casefold()]
        self.items.clear()
        for row in self.rows:
            self.items.addItem(row.title + f'\n{len(row.pairs)} 轮前文　·　' + ' '.join(row.question.split()))
        self.items.setCurrentRow(0 if self.rows else -1)
        self.select()

    def current(self):
        index = self.items.currentRow()
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def select(self, *_):
        current = self.current()
        for button in (self.use, self.change, self.remove):
            button.setEnabled(current is not None)
        self.view.setPlainText(preview_text(current) if current else '')
        self.status.setText(f'显示 {len(self.rows)} / {len(self.all_rows)} 份　·　标题和分组留在本机。' if self.all_rows
                            else '还没有保存过情境。这里不会自动收集你的日常聊天。')

    def browse_examples(self):
        dialog = ContextExamplesDialog(self)
        try:
            if dialog.exec() == QDialog.Accepted and dialog.selected:
                self.edit(example=dialog.selected)
        finally:
            dialog.deleteLater()

    def edit(self, original=None, *, example=None):
        try:
            if original:
                self.store.check(original)
            dialog = ScenarioEditor(self, self.store.library, original=original, key=self.key,
                                    title=example.title if example else '', question=example.question if example else '',
                                    pairs=example.pairs if example else ())
            try:
                if dialog.exec() == QDialog.Accepted and dialog.saved:
                    self.refresh(dialog.saved.uid)
            finally:
                dialog.deleteLater()
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))

    def delete(self):
        row = self.current()
        if not row or QMessageBox.question(
                self, '删除试聊情境', '删除这份手写的前文和追问？已保存的评价仍包含当轮问题和回复。',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.store.remove(row)
            self.refresh()
        except StoreError as exc:
            self.status.setText(str(exc))

    def choose(self):
        row = self.current()
        if not self.pick or not row:
            return
        try:
            self.store.check(row)
            row.validate(self.key)
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        self.selected = row
        self.accept()

    def done(self, result):
        self.key = ''
        self.items.clear()
        self.all_rows = self.rows = []
        self.find.clear()
        self.view.clear()
        super().done(result)
