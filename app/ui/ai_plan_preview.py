"""A self-contained example of the calendar used when recalling an agreement."""
from dataclasses import replace
from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QSizePolicy, QVBoxLayout)

from app.ai_learning import personal_record, plan_date, plan_updates, recall
from app.ai_memory_store import confirm_reschedule


_BASE = date(2026, 12, 31)
_EXAMPLES = (
    (-3, '我们约好明晚八点一起看《灯下小猫》。'),
    (-2, '昨晚我们一起看完了《窗边的风车》。'),
    (0, '我们约好明天早上一起看《风筝》。'),
    (0, '我们约好明晚八点一起看《纸船邮局》。'),
    (0, '咱们说好后天晚上一起看《青苔邮筒》。'),
)
_NOTE = '下面有五条虚构记录。切换提问日期，看看同一句「今晚」会想起哪一场。'
_MOVE = '我们原定今晚一起看《纸船邮局》，现在已经改到明天早上十点了。'
_QUESTIONS = (
    ('今晚', '我们今晚看什么来着？'),
    ('明晚', '咱们约好明晚一起看哪部？'),
    ('今天早上', '记得我们约好今天早上看什么吗？'),
    ('看完了哪部', '我们上次一起看完了哪一部？'),
)
_STYLE = """
QFrame#planRows { background: #fdfbf8; border: 1px solid #e7dfd5; border-radius: 12px; }
QFrame#planRow { background: transparent; border: 1px solid transparent; border-radius: 8px; }
QFrame#planRow[match="yes"] { background: #fae9da; border-color: #db9a6c; }
QLabel#stamp { color: #806453; font-size: 12px; }
QLabel#state { color: #964d27; font-weight: 600; }
QLabel#words { color: #483832; font-size: 14px; }
QLabel#local { color: #426853; padding: 4px 10px; background: #e4efe4; border-radius: 10px; }
QPushButton#date { padding: 8px 12px; }
QPushButton#date:checked { background: #7b4935; color: #ffffff; border-color: #7b4935; }
"""


def _example(day, words):
    stamp = (_BASE + timedelta(days=day)).isoformat() + 'T19:20:00+08:00'
    return replace(personal_record('event', words), recorded=stamp, changed=stamp)


def _text(layout, value, style, stretch=0):
    label = QLabel(value)
    label.setObjectName(style)
    label.setTextFormat(Qt.PlainText)
    layout.addWidget(label, stretch)
    return label


def _button(parent, text, fn):
    button = QPushButton(text)
    button.setAutoDefault(False)
    button.clicked.connect(fn)
    parent.addWidget(button)
    return button


class PlanPreview(QDialog):
    """Only five invented records in memory. No chat, profile or notebook handle."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('跨日约定 · 离线试查')
        self.setStyleSheet(_STYLE)
        self.setMinimumWidth(632)
        self.resize(742, 576)
        self.original = self.records = tuple(_example(*pair) for pair in _EXAMPLES)
        self.pending = None
        self.changed = False
        main = QVBoxLayout(self)
        main.setContentsMargins(20, 16, 20, 16)
        main.setSpacing(10)
        header = QHBoxLayout()
        main.addLayout(header)
        _text(header, '换一天问，小八还记得吗？', 'cardTitle', 1)
        _text(header, '离线试查', 'local')
        options = QHBoxLayout()
        main.addLayout(options)
        self.note = _text(options, _NOTE, 'subtle', 1)
        self.note.setWordWrap(True)
        self.try_move = _button(options, '试一次改期', self.propose_move)
        self.try_move.setToolTip('假设 1 月 1 日说好，把《纸船邮局》改到第二天早上十点。')
        self.accept_move = _button(options, '确认改期', self.apply_move)
        self.accept_move.setObjectName('primary')
        self.accept_move.hide()
        self.keep = _button(options, '保留原约定', self.restore)
        self.keep.hide()
        days = QHBoxLayout()
        main.addLayout(days)
        self.days = QButtonGroup(self)
        for offset, caption in enumerate(('12 月 31 日  ·  周四', '1 月 1 日  ·  周五', '1 月 2 日  ·  周六')):
            day = _button(days, caption, self.inspect)
            day.setCheckable(True)
            day.setObjectName('date')
            day.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            day.setAccessibleName('假如今天是 ' + caption)
            self.days.addButton(day, offset)
        self.days.button(1).setChecked(True)
        query = QHBoxLayout()
        main.addLayout(query)
        self.question = QLineEdit(_QUESTIONS[0][1])
        self.question.setAccessibleName('试查一句话')
        self.question.setPlaceholderText('试试问你们约好了哪天看《风筝》')
        self.question.setMaxLength(180)
        self.question.returnPressed.connect(self.inspect)
        self.question.textChanged.connect(self.reset)
        query.addWidget(self.question, 1)
        self.check = _button(query, '试查这句', self.inspect)
        self.check.setObjectName('primary')
        choices = QHBoxLayout()
        main.addLayout(choices)
        _text(choices, '换个问法', 'subtle')
        self.examples = []
        for caption, text in _QUESTIONS:
            button = _button(choices, caption, lambda checked=False, t=text: self.fill(t))
            button.setToolTip(text)
            self.examples.append(button)
        choices.addStretch()
        self.summary = _text(main, '', 'state')
        self.summary.setAccessibleName('试查结果')
        card = QFrame()
        card.setObjectName('planRows')
        main.addWidget(card, 1)
        rows = QVBoxLayout(card)
        rows.setContentsMargins(6, 6, 6, 6)
        rows.setSpacing(1)
        self.rows = []
        self.labels = []
        for record in self.records:
            line = QFrame()
            line.setObjectName('planRow')
            rows.addWidget(line, 1)
            base = QHBoxLayout(line)
            base.setContentsMargins(10, 5, 10, 5)
            stamp = _text(base, record.first_recorded[5:10].replace('-', '/') + '  记下', 'stamp')
            stamp.setMinimumWidth(75)
            words = QVBoxLayout()
            words.setSpacing(1)
            base.addLayout(words, 1)
            self.labels.append((stamp, _text(words, record.text, 'words')))
            when = _text(words, '', 'stamp')
            hit = _text(base, '', 'state')
            hit.setMinimumWidth(65)
            self.rows.append((line, when, hit))
        footer = QHBoxLayout()
        main.addLayout(footer)
        _text(footer, '只查这里的示例，不读取私人记忆。你输入的话不会发送或保存。', 'subtle', 1)
        _button(footer, '关闭', self.reject)
        self.inspect()

    def propose_move(self):
        if self.changed:
            self.restore()
            return
        # This is a fixed demonstration. Reuse the same proposal and review rules
        # as the notebook without opening a database or changing the system time.
        self.days.button(1).setChecked(True)
        self.days.button(0).setEnabled(False)
        row, = plan_updates(_MOVE, self.original, today=self.today)
        self.pending = replace(row, changed=self.today.isoformat() + 'T11:35:00+08:00')
        self.try_move.hide()
        self.keep.show()
        self.accept_move.show()
        self.note.setText('1 月 1 日说好把《纸船邮局》改到明早十点。确认前暂停引用原约定。')
        self.inspect()

    def apply_move(self):
        if not self.pending:
            return
        rows = confirm_reschedule(list(self.original), self.pending)
        moved = next(row for row in rows if row.uid == self.pending.uid)
        self.records = tuple(moved if row.version == self.pending.targets else row for row in self.original)
        self.changed = True
        self.note.setText('《纸船邮局》改到了 1 月 2 日早上十点。')
        self.try_move.setText('重置示例')
        self.end_review()

    def restore(self):
        self.records = self.original
        self.changed = False
        self.note.setText(_NOTE)
        self.days.button(0).setEnabled(True)
        self.try_move.setText('试一次改期')
        self.end_review()

    def end_review(self):
        self.pending = None
        self.keep.hide()
        self.accept_move.hide()
        self.try_move.show()
        self.inspect()

    def fill(self, text):
        self.question.setText(text)
        self.inspect()

    def reset(self):
        self.check.setEnabled(bool(self.question.text().strip()))
        self.show_matches([])
        self.summary.setText('按回车或点「试查这句」查看结果。')

    def inspect(self):
        question = self.question.text().strip()
        if not question:
            self.reset()
            return
        selected = []
        records = (*self.records, self.pending) if self.pending else self.records
        recall(records, question, today=self.today, selected=selected)
        self.show_matches(selected)
        if self.changed:
            self.note.setText('1 月 2 日早上十点，改期后的约定还在。' if self.today == _BASE + timedelta(days=2)
                              else '改到了 1 月 2 日早上十点。切到周六，点「今天早上」再问一次。')
        if selected:
            self.summary.setText(f'这句话会用到 {len(selected)} 条记录')
        elif self.pending and recall(self.original, question, today=self.today):
            self.summary.setText('原约定正在核对，这句话暂时不用它。')
        else:
            self.summary.setText('这五条里没有合适的记录。试试换一个日期或问法。')

    @property
    def today(self):
        return _BASE + timedelta(days=self.days.checkedId())

    def show_matches(self, selected):
        for record, (line, when, hit), (stamp, words) in zip(self.records, self.rows, self.labels):
            stamp.setText(record.first_recorded[5:10].replace('-', '/') + '  记下')
            words.setText(record.text)
            day = plan_date(record, today=self.today)
            when.setText('约在 ' + day if day else '共同经历  ·  已看完')
            match = (record.uid, record.changed) in selected
            paused = self.pending and record.version == self.pending.targets
            hit.setText('待核对' if paused else '本轮用到' if match else '')
            line.setProperty('match', 'yes' if match else 'no')
            line.style().unpolish(line)
            line.style().polish(line)
            line.update()
