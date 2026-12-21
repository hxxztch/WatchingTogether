"""Read-only comparison of saved author judgements for an exact public setting."""
from collections import Counter

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QPlainTextEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from app.ai_author import AuthorLibrary, SAMPLE_FOCUS, TRIAL_INPUTS
from app.ai_edition import review_options, setting_reviews, setting_signature, writing_changes
from app.ai_memory_store import StoreError
from app.ai_providers import PROVIDERS
from app.ai_voice import setting_changes, setting_lines
from app.ui.ai_trial import TrialDialog, label


_OUTCOME = {'selected': '所选更像她', 'other': '对照更像她', 'both': '两边都像',
            'neither': '两边都偏离', 'unsure': '待观察'}
_SERVICES = {key: item[0] for key, item in PROVIDERS.items()}


class SettingReviewsDialog(QDialog):
    def __init__(self, parent, versions, *, fixed=False):
        super().__init__(parent)
        self.versions = versions
        self.current, candidate = versions()
        self.released = setting_signature(self.current)
        self.proposed = setting_signature(candidate)
        self.unavailable = ''
        self.library = AuthorLibrary()
        self.samples = self.library.samples()
        self.setWindowTitle('八千代 · 核对试聊')
        self.resize(890, 615)
        self.setStyleSheet('QPlainTextEdit { background: white; border: 1px solid #e3d9cf;'
                           'border-radius: 7px; padding: 5px; } QListWidget::item { padding: 7px; }')
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel('核对的公开设定'))
        self.option = QComboBox()
        self.option.setAccessibleName('核对哪一种定稿结果')
        self.targets = {}
        for name, preview in review_options(self.current, candidate):
            signature = setting_signature(preview)
            self.targets[signature] = preview
            self.option.addItem(name, signature)
            if fixed:
                break
        self.option.setEnabled(self.option.count() > 1)
        top.addWidget(self.option)
        self.direct = QCheckBox('只看与当前定稿的对照')
        self.direct.setChecked(True)
        top.addWidget(self.direct)
        top.addStretch()
        self.description = label()
        self.description.setWordWrap(False)
        self.description.setStyleSheet('color: #784c2b; font-weight: 600;')
        top.addWidget(self.description)
        layout.addLayout(top)
        layout.addWidget(label('只查作者库中保留了双方公开设定标记的评价。旧评价和单条私有笔记试聊不参与。'
                               '接口、模型或前文可能不同，条数只供回看。'))

        filters = QHBoxLayout()
        self.condition = QComboBox()
        self.condition.setAccessibleName('试聊对照条件')
        for key, text in (('setting', '同前文且输入不同'), ('history', '前文不同'),
                          ('equal', '输入相同'), ('all', '全部对照条件')):
            self.condition.addItem(text, key)
        self.provider = QComboBox()
        self.provider.setAccessibleName('接口类别')
        for key, text in {'all': '全部接口', **_SERVICES, '': '未记录接口'}.items():
            self.provider.addItem(text, key)
        self.blind = QCheckBox('仅盲评')
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜索提问和评语')
        self.search.setClearButtonEnabled(True)
        for field in (self.condition, self.provider, self.blind, self.search):
            filters.addWidget(field, 1 if field is self.search else 0)
        layout.addLayout(filters)
        self.summary = label()
        self.summary.setAccessibleName('本次筛选的评价概况')
        layout.addWidget(self.summary)

        self.pages = QStackedWidget()
        results = QWidget()
        body = QHBoxLayout(results)
        body.setContentsMargins(0, 0, 0, 0)
        self.items = QListWidget()
        self.items.setMinimumWidth(208)
        self.items.setMaximumWidth(240)
        self.items.setAccessibleName('选中设定的试聊评价')
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(self.items)
        detail = QVBoxLayout()
        self.question = self.reader('已保存的问题')
        self.question.setMaximumHeight(72)
        detail.addWidget(self.question)
        answers = QHBoxLayout()
        self.replies, self.captions = [], []
        for name in ('所选设定', '当时的对照'):
            column = QVBoxLayout()
            caption = label(name)
            self.captions.append(caption)
            column.addWidget(caption)
            editor = self.reader(name + '的回复')
            self.replies.append(editor)
            column.addWidget(editor)
            answers.addLayout(column, 1)
        detail.addLayout(answers, 2)
        self.verdict = label()
        detail.addWidget(self.verdict)
        self.notes = self.reader('当时的评语与个人改写')
        detail.addWidget(self.notes, 1)
        body.addLayout(detail, 1)
        self.pages.addWidget(results)
        empty = QWidget()
        preview = QVBoxLayout(empty)
        preview.setContentsMargins(0, 0, 0, 0)
        self.empty_title = label()
        self.empty_title.setStyleSheet('font-size: 16px; font-weight: 600; color: #784c2b;')
        preview.addWidget(self.empty_title)
        self.empty_help = label()
        preview.addWidget(self.empty_help)
        self.plan = self.reader('所选公开设定的文稿与习惯')
        self.plan.setStyleSheet('padding: 12px;')
        preview.addWidget(self.plan, 1)
        self.pages.addWidget(empty)
        layout.addWidget(self.pages, 1)
        self.status = label()
        layout.addWidget(self.status)
        bottom = QHBoxLayout()
        self.help = label()
        bottom.addWidget(self.help, 1)
        self.show_all = QPushButton('查看这版全部评价')
        self.show_all.clicked.connect(self.show_all_reviews)
        bottom.addWidget(self.show_all)
        self.reload = QPushButton('刷新评价')
        self.reload.clicked.connect(self.refresh)
        bottom.addWidget(self.reload)
        close = QPushButton('返回')
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        self.again = QPushButton('打开同题试聊')
        self.again.setObjectName('primary')
        self.again.clicked.connect(self.retest)
        bottom.addWidget(self.again)
        self.start = QPushButton('试聊所选设定')
        self.start.setObjectName('primary')
        self.start.clicked.connect(lambda: self.open_trial())
        bottom.addWidget(self.start)
        layout.addLayout(bottom)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.items.currentRowChanged.connect(self.show_row)
        self.option.currentIndexChanged.connect(self.filter_rows)
        self.condition.currentIndexChanged.connect(self.filter_rows)
        self.provider.currentIndexChanged.connect(self.filter_rows)
        self.search.textChanged.connect(self.filter_rows)
        self.blind.toggled.connect(self.filter_rows)
        self.direct.toggled.connect(self.filter_rows)
        self.filter_rows()

    @staticmethod
    def reader(name):
        box = QPlainTextEdit(readOnly=True)
        box.setTabChangesFocus(True)
        box.setAccessibleName(name)
        return box

    def filter_rows(self, *_):
        self.items.clear()
        key = self.option.currentData()
        active = key == self.released
        self.direct.setVisible(not active)
        chosen = self.targets[key]
        changes = setting_changes(self.current.habits, chosen.habits)
        self.description.setText(f'设定 {key[:8]}　文稿 {len(chosen.notes)} 条　习惯调整 {len(changes)} 项')
        self.description.setToolTip('\n'.join([note.title for note in chosen.notes] + list(changes)))
        only = self.released if not active and self.direct.isChecked() else ''
        provider = self.provider.currentData()
        term = self.search.text().strip().casefold()
        condition = self.condition.currentData()
        self.rows = []
        outcomes = Counter()
        matching = list(setting_reviews(self.samples, key))
        for row in matching:
            if only and row.other != only:
                continue
            sample = row.sample
            if ((condition != 'all' and sample.inputs != condition)
                    or (provider != 'all' and sample.provider != provider)
                    or (self.blind.isChecked() and not sample.blind_first)
                    or (term and not any(term in value.casefold() for value in (sample.question, sample.comment)))):
                continue
            self.rows.append(row)
            if sample.inputs == 'setting':
                outcomes[row.outcome] += 1
            excerpt = self.items.fontMetrics().elidedText(' '.join(sample.question.split()), Qt.ElideRight, 191)
            self.items.addItem(_OUTCOME[row.outcome] + '　·　' + SAMPLE_FOCUS[sample.focus] + '\n' + excerpt)
        self.pages.setCurrentIndex(0 if self.rows else 1)
        self.summary.setVisible(bool(self.rows))
        self.show_all.setVisible(bool(matching) and not self.rows)
        self.start.setVisible(not self.rows and not self.unavailable)
        self.again.setVisible(bool(self.rows))
        self.again.setEnabled(bool(self.rows))
        if self.rows:
            questions = len({row.sample.question.strip() for row in self.rows})
            self.summary.setText(f'{len(self.rows)} 条评价，{questions} 个问题。' + (
                '同前文且输入不同　' + '，'.join(f'{_OUTCOME[k]} {v} 条' for k, v in outcomes.items()) + '。'
                if outcomes else '当前范围没有同前文且输入不同的评价。'))
            self.help.setText('同题试聊只填入问题，不带入原回复、前文、评语或改写。发送前可以修改。')
            self.items.setCurrentRow(0)
        else:
            self.summary.clear()
            self.show_row(-1)
            self.show_plan(chosen, active, changes, matching, only)

    def show_plan(self, chosen, active, changes, matching, only):
        if self.unavailable:
            self.empty_title.setText('暂时无法核对这版试聊')
            self.empty_help.setText(self.unavailable)
            self.plan.clear()
            self.help.clear()
            return
        if only and matching and all(row.other != only for row in matching):
            self.empty_title.setText('这版只和其他版本比较过')
            self.empty_help.setText(f'有 {len(matching)} 条旧评价。取消“只看与当前定稿的对照”可按上方条件回看。')
        elif matching:
            self.empty_title.setText('当前筛选条件下没有匹配的评价')
            self.empty_help.setText(f'这版共保留了 {len(matching)} 条对照评价。可以调整筛选条件或查看全部。')
        else:
            self.empty_title.setText('这版还没有保存过对照评价')
            self.empty_help.setText('当前定稿会单独打开。想要两版对照，可以先选一条文稿或一项习惯调整。' if active else
                                    '点击“试聊所选设定”，给两边发同一个问题，读完后就能点“评价本轮”。')
        writing = [change.label + ('\n      ' + change.after.text if change.after else '')
                   for change in writing_changes(self.current.notes, chosen.notes)]
        if self.current.notes != chosen.notes and not writing:
            writing.append('调整了文稿顺序')
        lines = [('文稿调整', writing) if writing else ('定稿文稿', [note.title + '\n      ' + note.text for note in chosen.notes]),
                 ('习惯调整', changes) if changes else ('定稿习惯', setting_lines(chosen.habits))]
        sections = []
        for title, entries in lines:
            content = '\n'.join('  ·  ' + item for item in entries) or '  暂无额外条目'
            sections.append(title + '\n' + content)
        self.plan.setPlainText('\n\n'.join(sections))
        self.help.setText('打开空白试聊，点击发送才会调用接口。')

    def show_all_reviews(self):
        self.condition.setCurrentIndex(self.condition.findData('all'))
        self.provider.setCurrentIndex(0)
        self.blind.setChecked(False)
        self.search.clear()
        if self.option.currentData() != self.released:
            self.direct.setChecked(False)

    def show_row(self, index):
        if index < 0:
            for box in [self.question, *self.replies, self.notes, *self.captions, self.verdict]:
                box.clear()
            self.status.clear()
            return
        row = self.rows[index]
        sample = row.sample
        self.question.setPlainText(sample.question)
        for i, (caption, box, text) in enumerate(zip(self.captions, self.replies, row.replies)):
            was_current = (row.side == 'current') == (i == 0)
            side = 'current' if was_current else 'candidate'
            letter = ('A · ' if sample.blind_first == side else 'B · ') if sample.blind_first else ''
            label_text = '所选设定' if i == 0 else '对照 ' + row.other[:8]
            caption.setText(label_text + '　·　' + letter + ('当时的定稿' if was_current else '当时的候选版'))
            box.setPlainText(text)
        when = sample.created[:16].replace('T', ' ')
        service = _SERVICES.get(sample.provider, '未记录接口')
        mode = '盲评' if sample.blind_first else '普通对照'
        self.verdict.setText(f'{_OUTCOME[row.outcome]}　·　{mode} 第 {sample.turn} 轮　·　{service}　·　{when}')
        self.notes.setPlainText('\n\n'.join(title + '\n' + text for title, text in (
            ('当时的评语', sample.comment), ('我的改写', sample.rewrite)) if text) or '没有补充评语或改写。')
        hint = TRIAL_INPUTS.get(sample.inputs, '没有记录当时两边的输入差异。')
        if sample.turn > 1:
            hint += '这句可能依赖前文，同题试聊会从第一轮开始。'
        self.status.setText(hint)

    def live_options(self):
        current, candidate = self.versions()
        if setting_signature(current) != self.released or setting_signature(candidate) != self.proposed:
            raise StoreError('公开设定或所选变化已有修改，请重新打开核对。')
        return {setting_signature(p): p for _, p in review_options(current, candidate)}

    def refresh(self):
        self.samples = []
        self.unavailable = ''
        try:
            self.live_options()
        except (OSError, ValueError, StoreError):
            self.unavailable = '无法确认当前定稿或候选是否有变化，请重新打开核对。'
        else:
            try:
                self.samples = self.library.samples()
            except (OSError, ValueError, StoreError):
                self.unavailable = '无法读取评价，请检查作者资料库后刷新。'
        self.filter_rows()

    def retest(self):
        index = self.items.currentRow()
        if index >= 0:
            self.open_trial(self.rows[index].sample)

    def open_trial(self, sample=None):
        key = self.option.currentData()
        try:
            if sample is not None:
                self.library.check_sample(sample)
            options = self.live_options()
            if key not in options:
                raise StoreError('公开设定或所选变化已有修改，请重新打开核对。')
            trial = TrialDialog(self, options[key] if key != self.released else None)
        except (OSError, ValueError, StoreError):
            self.status.setText('评价或设定已变化，请刷新评价或重新打开核对。')
            return
        try:
            if sample is not None:
                trial.message.setPlainText(sample.question)
            trial.exec()
        finally:
            trial.deleteLater()
        self.refresh()
