"""Author-only side-by-side reading of existing words. No storage or generation."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDialog, QFrame, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout

from app.ai_habit_context import SCOPES
from app.ai_voice import HABIT_NAMES, scoped_key
from app.ai_voice_contrast import contrast_habits, describe_voice, playback, playback_groups
from app.ui.ai_trial import label
from app.ui.ai_trial_context import TRIAL_STYLE


class ReadingSide(QFrame):
    def __init__(self, parent, name):
        super().__init__(parent)
        self.parts = ()
        self.groups = ()
        self.position = 0
        self.setObjectName('readingSide')
        self.setStyleSheet('QFrame#readingSide { background: #fffefd; border: 1px solid #e2d9cf; border-radius: 9px; }')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 14, 15, 12)
        self.title = label()
        self.title.setStyleSheet('color: #85512b; font-size: 16px; font-weight: 600;')
        layout.addWidget(self.title)
        self.stats = label()
        self.stats.setStyleSheet('color: #795842;')
        layout.addWidget(self.stats)
        self.text = QPlainTextEdit(readOnly=True)
        self.text.setTabChangesFocus(True)
        self.text.setAccessibleName(name + '试读文字')
        self.text.setStyleSheet('QPlainTextEdit { background: #fffefd; border: none; font-size: 16px; padding: 2px; }')
        layout.addWidget(self.text, 1)
        line = QHBoxLayout()
        self.page = label()
        line.addWidget(self.page, 1)
        self.back = QPushButton('上一段')
        self.next = QPushButton('下一段')
        self.back.setAccessibleName(name + '上一段')
        self.next.setAccessibleName(name + '下一段')
        self.back.clicked.connect(lambda: self.show_part(self.position - 1))
        self.next.clicked.connect(lambda: self.show_part(self.position + 1))
        line.addWidget(self.back)
        line.addWidget(self.next)
        layout.addLayout(line)

    def display(self, question, title, answer, shape, mode, *, retry):
        self.title.setText(title)
        self.stats.setText('原文　' + shape.description())
        try:
            self.parts = playback(question, answer, mode, retry=retry)
        except RuntimeError:
            self.parts = ()
        self.start(mode)

    def show_groups(self, title, groups):
        self.title.setText(title)
        self.groups = groups
        self.parts = tuple('\n\n'.join(beat.strip() for beat in group) for group in groups)
        self.stats.clear()
        self.start('pace')

    def start(self, mode):
        self.show_part(0)
        self.back.setVisible(len(self.parts) > 1)
        self.next.setVisible(len(self.parts) > 1)
        if not self.parts:
            self.page.setText('去掉动作和角色标签后没有对白。')
        elif mode == 'original':
            self.page.setText('原文全文')
        elif len(self.parts) == 1:
            self.page.setText('一次显示完')

    def show_part(self, index):
        self.position = index
        self.text.setPlainText(self.parts[index] if self.parts else '')
        if self.groups:
            group = self.groups[index]
            self.stats.setText(f'这段共 {len(group)} 条消息 · {len("".join(group).strip())} 字')
        self.page.setText(f'第 {index + 1} / {len(self.parts)} 段')
        self.back.setEnabled(index > 0)
        self.next.setEnabled(index + 1 < len(self.parts))

    def clear(self):
        self.parts = self.groups = ()
        self.stats.clear()
        self.text.clear()


class PaceDialog(QDialog):
    """Compare delivery on one existing reply without recording a preference."""
    MODES = (('sentence', '一次一句'), ('ordinary', '日常聊天'), ('expanded', '可以多聊几句'))

    def __init__(self, parent, question, choices, *, selected=0):
        super().__init__(parent)
        self.choices = choices
        self.setWindowTitle('八千代 · 试读节奏')
        self.setStyleSheet(TRIAL_STYLE)
        self.resize(955, 488)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        top = QHBoxLayout()
        heading = label('同一条回复，三种节奏')
        heading.setStyleSheet('font-size: 18px; font-weight: 600; color: #59351e;')
        top.addWidget(heading, 1)
        self.source = QComboBox()
        self.source.setAccessibleName('选择要试读的回复')
        self.source.addItems([title for title, _, _ in choices])
        self.source.setVisible(len(choices) > 1)
        self.source.setCurrentIndex(selected)
        top.addWidget(self.source)
        self.summary = label()
        top.addWidget(self.summary)
        layout.addLayout(top)
        self.question = QPlainTextEdit(readOnly=True)
        self.question.setAccessibleName('当时的提问')
        self.question.setTabChangesFocus(True)
        self.question.setMaximumHeight(68)
        self.question.setStyleSheet('QPlainTextEdit { background: #f9f2e9; border: none; padding: 7px;'
                                    'color: #5b3825; font-size: 15px; border-radius: 7px; }')
        self.question.setPlainText(question)
        layout.addWidget(self.question)
        self.info = label()
        layout.addWidget(self.info)
        row = QHBoxLayout()
        self.sides = tuple(ReadingSide(self, name) for _, name in self.MODES)
        for side in self.sides:
            row.addWidget(side, 1)
        layout.addLayout(row, 1)
        footer = QHBoxLayout()
        footer.addWidget(label('只在本机试读。切换和翻页都不会改动原文、评价或交流习惯。'), 1)
        close = QPushButton('返回')
        close.clicked.connect(self.reject)
        footer.addWidget(close)
        layout.addLayout(footer)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.source.currentIndexChanged.connect(self.read)
        self.read()

    def read(self, *_):
        _, text, retry = self.choices[self.source.currentIndex()]
        question = self.question.toPlainText()
        shape = describe_voice(question, text, retry=retry)
        self.summary.setText(f'原文 {shape.length} 字' + ('' if shape.whole else f' · 约 {shape.sentences} 句'))
        try:
            groups = [playback_groups(question, text, mode, retry=retry) for mode, _ in self.MODES]
        except RuntimeError:
            groups = [()] * len(self.MODES)
        for side, (_, title), parts in zip(self.sides, self.MODES, groups):
            side.show_groups(title, parts)
        if shape.whole:
            self.info.setText('原问题要求完整回答，或回复含有需要整段保留的内容。三种节奏都会一次显示完。')
        elif not groups[0]:
            self.info.setText('原文没有可单独显示的对白。')
        elif groups[0] == groups[1] == groups[2]:
            self.info.setText('这条回复在三种节奏下的停顿位置相同。')
        else:
            self.info.setText('每栏先显示第一段。同一段里的消息会自动接着说，点各栏的“下一段”模拟继续听。')

    def done(self, result):
        self.source.blockSignals(True)
        self.choices = ()
        self.question.clear()
        for side in self.sides:
            side.clear()
        super().done(result)


class VoiceContrastDialog(QDialog):
    """A selection only navigates to a control. It never sets that control's value."""
    def __init__(self, parent, question, choices, right, *, note=''):
        super().__init__(parent)
        self.selected_key = ''
        self.choices = choices
        self.right = right
        self.setWindowTitle('八千代 · 对照语气')
        self.setStyleSheet(TRIAL_STYLE)
        self.resize(888, 530)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(19, 16, 19, 15)
        layout.setSpacing(10)
        header = QHBoxLayout()
        title = label('对照语气')
        title.setStyleSheet('font-size: 18px; font-weight: 600;')
        header.addWidget(title, 1)
        self.source = QComboBox()
        self.source.setAccessibleName('与我的改写对照的回答')
        self.source.addItems([title for title, _, _ in choices])
        self.source.setVisible(len(choices) > 1)
        header.addWidget(self.source)
        self.mode = QComboBox()
        self.mode.setAccessibleName('试读方式')
        for key, name in (('original', '保留原文'), ('ordinary', '按日常节奏'), ('sentence', '一次一句'),
                          ('expanded', '可以多聊几句')):
            self.mode.addItem(name, key)
        header.addWidget(self.mode)
        layout.addLayout(header)
        self.question = QPlainTextEdit(readOnly=True)
        self.question.setTabChangesFocus(True)
        self.question.setAccessibleName('对照语气的原问题')
        self.question.setMaximumHeight(72)
        self.question.setStyleSheet('QPlainTextEdit { background: #f9f2e9; color: #5b3825; border: none;'
                                   'padding: 7px; font-size: 15px; border-radius: 7px; }')
        self.question.setPlainText(question)
        layout.addWidget(self.question)
        if note:
            layout.addWidget(label(note))
        both = QHBoxLayout()
        self.sides = tuple(ReadingSide(self, name) for name in ('左侧', '右侧'))
        for side in self.sides:
            both.addWidget(side, 1)
        layout.addLayout(both, 1)
        self.info = label()
        layout.addWidget(self.info)
        layout.addWidget(label('只在本机试读已有文字。你可以选一个想试的习惯，进入试调后再决定怎么改。'))
        row = QHBoxLayout()
        self.habit = QComboBox()
        self.habit.setAccessibleName('从两种说法中选择要试调的习惯')
        row.addWidget(self.habit, 1)
        self.scope = QComboBox()
        self.scope.setAccessibleName('要试调的场合')
        self.scope.addItem('选择适用场合', None)
        for key, name in {'': '平时通用', **SCOPES}.items():
            self.scope.addItem(name, key)
        row.addWidget(self.scope)
        close = QPushButton('返回')
        close.clicked.connect(self.reject)
        row.addWidget(close)
        self.locate = QPushButton('定位到试调')
        self.locate.setObjectName('primary')
        self.locate.clicked.connect(self.navigate)
        row.addWidget(self.locate)
        layout.addLayout(row)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.habit.currentIndexChanged.connect(self.enable_navigation)
        self.scope.currentIndexChanged.connect(self.enable_navigation)
        self.mode.currentIndexChanged.connect(self.read)
        self.source.currentIndexChanged.connect(self.select_source)
        self.select_source()

    def select_source(self, *_):
        q = self.question.toPlainText()
        self.rows = (self.choices[self.source.currentIndex()], self.right)
        self.shapes = tuple(describe_voice(q, answer, retry=retry) for _, answer, retry in self.rows)
        related = contrast_habits(*self.shapes)
        self.habit.clear()
        self.habit.addItem('选择想试的习惯', None)
        for name in related:
            self.habit.addItem('相关　' + HABIT_NAMES[name], name)
        if related:
            self.habit.insertSeparator(self.habit.count())
        for key, name in HABIT_NAMES.items():
            if key not in related:
                self.habit.addItem(name, key)
        self.scope.setCurrentIndex(0)
        self.enable_navigation()
        self.read()

    def read(self, *_):
        mode = self.mode.currentData()
        for side, (title, answer, retry), shape in zip(self.sides, self.rows, self.shapes):
            side.display(self.question.toPlainText(), title, answer, shape, mode, retry=retry)
        self.info.setText('字数包含标点。标出的特点只供对照，哪一句更像她由你判断。' if mode == 'original' else
                          '根据原问题和当前显示规则模拟分段，字数和特点仍按原文统计。切回“保留原文”可看全文。')

    def enable_navigation(self, *_):
        self.locate.setEnabled(bool(self.habit.currentData()) and self.scope.currentData() is not None)

    def navigate(self):
        if self.locate.isEnabled():
            self.selected_key = scoped_key(self.scope.currentData(), self.habit.currentData())
            self.accept()

    def done(self, result):
        self.mode.blockSignals(True)
        self.source.blockSignals(True)
        self.choices = self.right = self.rows = self.shapes = ()
        self.question.clear()
        for side in self.sides:
            side.clear()
        super().done(result)
