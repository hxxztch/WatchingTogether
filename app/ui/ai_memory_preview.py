"""Read-only local question check. Navigation returns only a versioned pointer."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QTextCursor
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QPlainTextEdit, QPushButton, QTextEdit, QVBoxLayout)

from app.ai_learning import plan_date, record_label
from app.ai_memory_store import usable_records
from app.ai_trial import compare_habit_example, compare_memory_example, inspect_memory


def _reader(name, height):
    widget = QPlainTextEdit(readOnly=True)
    widget.setAccessibleName(name)
    widget.setMaximumHeight(height)
    widget.setMinimumHeight(52)
    widget.setTabChangesFocus(True)
    return widget


def _questions(form, question=''):
    previous = QLineEdit()
    previous.setAccessibleName('上一次提问')
    previous.setPlaceholderText('上一次提问（可选，方便检查“那你呢”这类追问）')
    previous.setClearButtonEnabled(True)
    form.addRow('上句', previous)
    current = _reader('想核对的问题', 78)
    current.setReadOnly(False)
    current.setPlaceholderText('想核对的问题，例如“我们上次一起看了什么？”')
    current.setPlainText(question)
    form.addRow('问题', current)
    return previous, current


class MemoryPreviewDialog(QDialog):
    def __init__(self, parent, records, *, question='', paused=False):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 试查记忆')
        self.resize(670, 540)
        self.setStyleSheet('QPlainTextEdit, QTextEdit { background: #fff; border: 1px solid #e3d9cf;'
                           'border-radius: 7px; padding: 6px; }'
                           'QPlainTextEdit:focus { border-color: #c78258; }'
                           'QPushButton:disabled { color: #948880; background: #f3efeb; }')
        self.records = {(r.uid, r.changed): r for r in usable_records(records)}
        self.matches = ()
        self.target = None
        layout = QVBoxLayout(self)
        guide = QLabel(('成长记录已暂停。这里模拟恢复后的匹配，当前聊天不会取用。\n' if paused else '') +
                       '比较基础版和你们平时的交流习惯，查看会想起哪些偏好或共同经历。仅在本机试查，不发送、不保存。'
                       '不带入聊天记录、手写资料和作者试用笔记。')
        guide.setWordWrap(True)
        layout.addWidget(guide)
        form = QFormLayout()
        self.previous, self.question = _questions(form, question)
        layout.addLayout(form)
        bar = QHBoxLayout()
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        bar.addWidget(self.status, 1)
        self.check = QPushButton('本机试查')
        self.check.setObjectName('primary')
        self.check.clicked.connect(self.inspect)
        bar.addWidget(self.check)
        layout.addLayout(bar)
        self.summary = QTextEdit(readOnly=True)
        self.summary.setAcceptRichText(False)
        self.summary.setAccessibleName('相关公开设定和交流习惯的来源')
        self.summary.setTabChangesFocus(True)
        layout.addWidget(self.summary, 2)
        matched = QHBoxLayout()
        self.items = QListWidget()
        self.items.setAccessibleName('按相关程度排序的偏好和共同经历')
        self.items.currentRowChanged.connect(self.show_match)
        self.items.setTextElideMode(Qt.ElideRight)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items.setMaximumHeight(128)
        matched.addWidget(self.items, 1)
        self.detail = _reader('选中记录的原文', 128)
        matched.addWidget(self.detail, 1)
        layout.addLayout(matched)
        actions = QHBoxLayout()
        actions.addStretch()
        back = QPushButton('返回')
        back.clicked.connect(self.reject)
        actions.addWidget(back)
        self.locate = QPushButton('定位到原记录')
        self.locate.clicked.connect(self.open_record)
        actions.addWidget(self.locate)
        layout.addLayout(actions)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.previous.textChanged.connect(self.reset)
        self.previous.returnPressed.connect(self.inspect)
        self.question.textChanged.connect(self.reset)
        self.reset()
        self.question.setFocus()

    def reset(self, *_):
        self.target = None
        self.matches = ()
        self.items.clear()
        self.detail.clear()
        self.items.hide()
        self.detail.hide()
        self.summary.clear()
        self.status.setText('待试查')
        self.detail.setPlaceholderText('选中记录可以查看原文。')
        self.summary.setPlaceholderText('试查后可以看到这次会用到的资料和习惯。个人调整和临时要求有影响时会单独列出。')
        self.check.setEnabled(bool(self.question.toPlainText().strip()))
        self.locate.setEnabled(False)

    def inspect(self):
        self.reset()
        try:
            report = inspect_memory(self.records.values(), self.question.toPlainText(), self.previous.text())
        except (OSError, ValueError):
            self.status.setText('无法读取当前定稿，请检查本机资料。')
            return
        self.show_summary(report.summary)
        self.matches = report.matches
        if not report.checked:
            self.status.setText('未试查')
            return
        if not self.matches:
            self.status.setText('这句话没有匹配到偏好或共同经历。')
            return
        self.status.setText(f'会带入 {len(self.matches)} 条记录')
        self.items.show()
        self.detail.show()
        for pointer in self.matches:
            row = self.records[pointer]
            label = record_label(row)
            stamp = row.first_recorded[:10]
            day = plan_date(row)
            if day:
                stamp = '约在 ' + day + '　记录于 ' + stamp
            self.items.addItem(stamp + '　' + label + '　' + row.text.replace('\n', ' '))
        self.items.setCurrentRow(0)

    def show_summary(self, text):
        # Keep titles and labels as plain text. Only format the heading of each row.
        self.summary.setPlainText(text)
        cursor = QTextCursor(self.summary.document())
        for index, line in enumerate(text.splitlines()):
            heading, separator, _ = line.partition('　')
            if not separator:
                continue
            cursor.setPosition(self.summary.document().findBlockByNumber(index).position())
            block = cursor.blockFormat()
            block.setTopMargin(10 if index else 0)
            cursor.setBlockFormat(block)
            cursor.movePosition(QTextCursor.NextCharacter, QTextCursor.KeepAnchor, len(heading))
            style = cursor.charFormat()
            style.setFontWeight(QFont.DemiBold)
            style.setForeground(QColor('#944d24' if heading.startswith('本轮') else '#70533c'))
            cursor.setCharFormat(style)

    def show_match(self, index):
        row = self.records[self.matches[index]] if 0 <= index < len(self.matches) else None
        self.detail.setPlainText(row.text if row else '')
        self.locate.setEnabled(bool(row))

    def open_record(self):
        index = self.items.currentRow()
        if 0 <= index < len(self.matches):
            self.target = self.matches[index]
            self.accept()


class HabitExampleDialog(QDialog):
    """Show how an opt-in user's own habits interact with both sets of defaults."""
    def __init__(self, parent, current, candidate):
        super().__init__(parent)
        self.versions = current, candidate
        self.comparing = current != candidate
        self.setWindowTitle('八千代 · 模拟用户反馈')
        self.resize(804, 608)
        layout = QVBoxLayout(self)
        guide = QLabel('假设新用户开启了“自动记明确内容”。先给一条反馈，再开新对话提问。'
                       '只模拟交流习惯，不读个人库、不联网、不保存。')
        guide.setWordWrap(True)
        layout.addWidget(guide)
        form = QFormLayout()
        self.feedback = _reader('模拟用户的交流反馈', 60)
        self.feedback.setReadOnly(False)
        self.feedback.setPlaceholderText('例如“平时别说这么长，聊起电影再多说点”')
        form.addRow('反馈', self.feedback)
        self.clarification = QLineEdit()
        self.clarification.setClearButtonEnabled(True)
        self.clarification.setAccessibleName('紧接反馈补充适用场合')
        self.clarification.setPlaceholderText('可选。上面只写“别总反问我”，这里补一句“刚才那条只限聊歌时”')
        form.addRow('补充场合', self.clarification)
        self.previous, self.question = _questions(form)
        self.question.setMaximumHeight(60)
        self.question.setPlaceholderText('例如“你喜欢哪部电影？”换成音乐再试一次，看看适用场合。')
        layout.addLayout(form)
        actions = QHBoxLayout()
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        actions.addWidget(self.status, 1)
        self.example = QPushButton('填入示例')
        self.example.clicked.connect(self.fill_example)
        actions.addWidget(self.example)
        self.check = QPushButton('本机比较')
        self.check.setObjectName('primary')
        self.check.clicked.connect(self.inspect)
        actions.addWidget(self.check)
        layout.addLayout(actions)
        results = QHBoxLayout()
        self.views, self.headings = [], []
        titles = ('当前基础版', '本次试调版') if self.comparing else ('当前基础版 · 反馈前', '当前基础版 · 反馈后')
        for title in titles:
            column = QVBoxLayout()
            self.headings.append(QLabel(title))
            column.addWidget(self.headings[-1])
            view = QPlainTextEdit(readOnly=True)
            view.setAccessibleName(title + '的交流习惯')
            view.setTabChangesFocus(True)
            self.views.append(view)
            column.addWidget(view, 1)
            results.addLayout(column, 1)
        layout.addLayout(results, 1)
        bottom = QHBoxLayout()
        self.result = QLabel()
        self.result.setWordWrap(True)
        bottom.addWidget(self.result, 1)
        close = QPushButton('完成')
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        layout.addLayout(bottom)
        for button in (self.example, self.check, close):
            button.setAutoDefault(False)
        for field in (self.feedback, self.clarification, self.previous, self.question):
            field.textChanged.connect(self.reset)
        self.previous.returnPressed.connect(self.inspect)
        self.clarification.returnPressed.connect(self.inspect)
        self.reset()
        self.feedback.setFocus()

    def fill_example(self):
        if self.example.isEnabled():
            self.feedback.setPlainText('平时别说这么长，聊起电影再多说点')
            self.question.setPlainText('你喜欢哪部电影？')
            self.inspect()

    def reset(self, *_):
        feedback = self.feedback.toPlainText().strip()
        question = self.question.toPlainText().strip()
        extra = self.clarification.text().strip()
        self.example.setEnabled(not (feedback or question or self.previous.text().strip() or extra))
        self.check.setEnabled(bool(feedback and question))
        self.status.setText('模拟更改场合前后，原记录在确认前保持不变。' if extra else '待确认的习惯、个人喜好和经历不参与模拟。')
        if not self.comparing:
            for label, view, stage in zip(self.headings, self.views, ('前', '后')):
                label.setText('当前基础版 · ' + ('确认' if extra else '反馈') + stage)
                view.setAccessibleName(label.text() + '的交流习惯')
        self.result.setText('只核对本轮提醒。实际回复仍由所选模型生成。')
        for view in self.views:
            view.clear()

    @staticmethod
    def describe(use):
        delivery = '优先一次一句' if use.one_sentence else ('可以多聊几句' if use.more_room else '按内容分段')
        return delivery + '\n' + ('、'.join(use.labels) or '没有附加习惯')

    def inspect(self):
        self.reset()
        if not self.check.isEnabled():
            return
        try:
            check = compare_habit_example(*self.versions, self.feedback.toPlainText(),
                                          self.question.toPlainText(), self.previous.text(),
                                          clarification=self.clarification.text())
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        except OSError:
            self.status.setText('暂时无法读取本机基础版。')
            return
        stage = '确认' if check.moved else '反馈'
        notice = ('确认前　' if check.moved else '模拟采用　') + ('、'.join(check.applied) or '无')
        if check.pending:
            notice += '\n待确认，未采用　' + '、'.join(check.pending)
        if check.moved:
            notice += '\n模拟确认后　' + check.moved
        self.status.setText(notice)
        if self.comparing:
            for view, before, after in zip(self.views, check.before, check.after):
                change = '提醒不变' if before.same_reminder(after) else '提醒有变化'
                view.setPlainText(stage + '前　' + self.describe(before) + '\n\n' + stage + '后　' + self.describe(after)
                                  + '\n\n' + change + '\n' + (after.hint or '没有额外提醒。'))
            left, right = check.after
            subject = stage + '后，两版'
        else:
            left, right = check.before[0], check.after[0]
            for view, use in zip(self.views, (left, right)):
                view.setPlainText(self.describe(use) + '\n\n' + (use.hint or '没有额外提醒。'))
            subject = '当前版在' + stage + '前后'
        self.result.setText(subject + '对这个问题的交流提醒' + ('相同。' if left.same_reminder(right) else '不同。'))


class MemoryExampleDialog(QDialog):
    """Test selected public writing against a disposable example, without opening either notebook."""
    def __init__(self, parent, current, candidate):
        super().__init__(parent)
        self.versions = current, candidate
        self.setWindowTitle('八千代 · 比较记忆关联')
        self.resize(720, 512)
        layout = QVBoxLayout(self)
        guide = QLabel('假设用户只确认过这一条记录。两边沿用当前基础习惯，只替换选中的文稿。'
                       '本机比较，不读个人库，不发送、不保存。')
        guide.setWordWrap(True)
        layout.addWidget(guide)
        form = QFormLayout()
        self.kind = QComboBox()
        self.kind.setAccessibleName('临时记录类别')
        self.kind.addItem('共同经历', 'event')
        self.kind.addItem('个人偏好', 'preference')
        self.example = _reader('假定已确认的一条记录', 68)
        self.example.setReadOnly(False)
        form.addRow(self.kind, self.example)
        self.previous, self.question = _questions(form)
        layout.addLayout(form)
        bar = QHBoxLayout()
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        bar.addWidget(self.status, 1)
        self.check = QPushButton('本机比较')
        self.check.setObjectName('primary')
        self.check.clicked.connect(self.inspect)
        bar.addWidget(self.check)
        layout.addLayout(bar)
        results = QHBoxLayout()
        self.views = []
        for title in ('当前文稿', '选中的候选文稿'):
            column = QVBoxLayout()
            column.addWidget(QLabel(title))
            view = QPlainTextEdit(readOnly=True)
            view.setAccessibleName(title + '的关联结果')
            column.addWidget(view, 1)
            self.views.append(view)
            results.addLayout(column, 1)
        layout.addLayout(results, 1)
        close = QPushButton('完成')
        close.clicked.connect(self.reject)
        layout.addWidget(close, 0, Qt.AlignRight)
        for button in (self.check, close):
            button.setAutoDefault(False)
        for signal in (self.kind.currentIndexChanged, self.example.textChanged, self.previous.textChanged,
                       self.question.textChanged):
            signal.connect(self.reset)
        self.previous.returnPressed.connect(self.inspect)
        self.reset()
        self.example.setFocus()

    def reset(self, *_):
        event = self.kind.currentData() == 'event'
        self.example.setPlaceholderText('例如“我们上周一起看完了彩排”' if event else '例如“我喜欢在彩排前喝水”')
        self.question.setPlaceholderText('例如“还记得上次试音吗？”' if event else '例如“还记得我的试音习惯吗？”')
        self.check.setEnabled(bool(self.example.toPlainText().strip() and self.question.toPlainText().strip()))
        self.status.setText('可用同一条角色知识中的两个关键词，分别写记录和提问。')
        for view in self.views:
            view.clear()

    def inspect(self):
        self.reset()
        if not self.check.isEnabled():
            return
        try:
            reports = compare_memory_example(*self.versions, self.kind.currentData(), self.example.toPlainText(),
                                             self.question.toPlainText(), self.previous.text())
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        except OSError:
            self.status.setText('暂时无法读取本机基础版。')
            return
        if not reports[0].checked:
            self.status.setText(reports[0].summary)
            return
        for view, report in zip(self.views, reports):
            view.setPlainText(('找到这条记录' if report.matches else '未找到这条记录') + '\n\n' + report.summary)
        old, new = (bool(report.matches) for report in reports)
        if old == new:
            self.status.setText('两版都能找到这条记录。' if old else '两版都没有找到这条记录。')
        else:
            self.status.setText('候选文稿让这条记录产生了新的关联。' if new else '改用候选文稿后，这条记录不再关联。')
