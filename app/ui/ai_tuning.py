"""Try an author's reaction as a bounded habit before deciding whether to keep a candidate."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QPushButton, QVBoxLayout)

from app import ai_baseline
from app.ai_author import AuthorLibrary, trial_order
from app.ai_edition import Preview, checked_base, current_writing
from app.ai_habit_context import SCOPES
from app.ai_memory_store import StoreError
from app.ai_tuning import HabitDraft, MODES, TUNABLE_FOCUS, suggested_tuning
from app.ai_voice import HABIT_NAMES, habit_label, scoped_key, split_key
from app.ui.ai_trial import TrialDialog, label
from app.ui.ai_trial_context import TRIAL_STYLE


class HabitTuningDialog(QDialog):
    def __init__(self, parent, *, sample=None, seed=None, group=None, archived=()):
        super().__init__(parent)
        self.notes, self.revision = current_writing()
        self.sample = sample
        self.group = group
        self.archived = archived
        self.candidate = None
        self.draft = HabitDraft(ai_baseline.baseline(), seed)
        self.check_sources()
        self.suggestions = suggested_tuning(sample, self.draft) if sample else {}
        if group:
            if not sample or (sample.uid, sample.revision()) not in group.members:
                raise StoreError('这条评价中没有对应的习惯，请重新选择。')
            self.suggestions = {k: v for k, v in self.suggestions.items() if k == group.key}
        self.setWindowTitle('八千代 · 从评价试调习惯' if sample else '八千代 · 试调交流习惯')
        self.setStyleSheet(TRIAL_STYLE)
        self.resize(820, 560 if sample else 510)
        layout = QVBoxLayout(self)
        layout.addWidget(label('这里沿用已定稿的文稿，只对比交流习惯。调整只在本窗口试用，另存候选也不会改变日常聊天。'))
        if sample:
            self.setup_review(layout)
        body = QHBoxLayout()
        left = QVBoxLayout()
        self.scope = QComboBox()
        self.scope.setAccessibleName('选择习惯适用场合')
        for key, title in {'': '平时通用', **SCOPES}.items():
            self.scope.addItem(title, key)
        left.addWidget(self.scope)
        self.items = QListWidget()
        self.items.setAccessibleName('试调交流习惯')
        self.items.setStyleSheet('QListWidget::item { padding: 6px; }')
        for key, title in HABIT_NAMES.items():
            item = QListWidgetItem(title)
            item.setData(Qt.UserRole, key)
            self.items.addItem(item)
        self.items.setCurrentRow(0)
        left.addWidget(self.items, 1)
        body.addLayout(left, 2)
        right = QVBoxLayout()
        self.title = label()
        self.title.setStyleSheet('font-weight: 600; font-size: 15px; color: #784c2b;')
        right.addWidget(self.title)
        self.live = label()
        right.addWidget(self.live)
        row = QHBoxLayout()
        row.addWidget(label('试用方式'))
        self.mode = QComboBox()
        self.mode.setAccessibleName('试用方式')
        row.addWidget(self.mode, 1)
        right.addLayout(row)
        self.hint = QPlainTextEdit(readOnly=True)
        self.hint.setAccessibleName('试用提醒')
        self.hint.setMaximumHeight(87)
        right.addWidget(self.hint)
        changes = QHBoxLayout()
        changes.addWidget(label('相对现用版的全部习惯变化'), 1)
        self.practice = QPushButton('换题验证')
        self.practice.setToolTip('用其他问题在本机检查哪些场合会受影响。不会发送请求或带入旧回复。')
        self.practice.clicked.connect(lambda: self.compare_openings(practice=True))
        changes.addWidget(self.practice)
        right.addLayout(changes)
        self.summary = QPlainTextEdit(readOnly=True)
        self.summary.setAccessibleName('试调习惯变化')
        right.addWidget(self.summary, 1)
        body.addLayout(right, 3)
        layout.addLayout(body, 1)
        self.status = label('另存文件只含版本和习惯代号。之后可以在“试聊与定稿”里审阅。')
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.reset = QPushButton('撤销本次调整')
        self.reset.clicked.connect(self.undo)
        actions.addWidget(self.reset)
        self.simulate = QPushButton('模拟用户反馈')
        self.simulate.setToolTip('本机检查个人反馈会怎样影响当前版和试调版，不使用实际记录。')
        self.simulate.clicked.connect(self.simulate_feedback)
        actions.addWidget(self.simulate)
        self.batch = QPushButton('批量预览')
        self.batch.setToolTip('可先核对本组筛出的提问，重复提问只试一次。' if group else
                              '在本机核对更多问题，查看这次习惯调整会影响哪些开场白。')
        self.batch.clicked.connect(self.compare_openings)
        actions.addWidget(self.batch)
        actions.addStretch()
        close = QPushButton('返回')
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        self.trial = QPushButton('填入原问题试聊' if sample else '对照试聊')
        self.trial.clicked.connect(self.compare)
        actions.addWidget(self.trial)
        self.save = QPushButton('另存习惯候选')
        self.save.setObjectName('primary')
        self.save.clicked.connect(self.keep)
        actions.addWidget(self.save)
        layout.addLayout(actions)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.scope.currentIndexChanged.connect(self.refresh)
        self.items.currentRowChanged.connect(self.refresh)
        self.mode.currentIndexChanged.connect(self.adjust)
        if group:
            self.focus_habit(group.key)
        elif self.suggestions:
            self.focus_suggestion()
        self.refresh()

    def check_sources(self):
        if self.archived:
            from app.ai_archive_replies import check_pair
            if self.sample or self.group:
                raise StoreError('请从旧回答试读或已存评价中选择一种来源。')
            check_pair(AuthorLibrary(), self.archived)
        if self.sample:
            if self.sample.focus not in TUNABLE_FOCUS:
                raise StoreError('请从说话语气、相处习惯或整体印象的评价进入。')
            AuthorLibrary().check_sample(self.sample)
            if self.group:
                self.group.openings(AuthorLibrary())
        live, revision = checked_base()
        if self.draft.current != live.habits or self.notes != live.notes or revision != self.revision:
            raise StoreError('基础版有变化，请重新打开后核对。')

    def setup_review(self, layout):
        review = QPlainTextEdit(readOnly=True)
        review.setAccessibleName('你的评价')
        review.setPlainText('你的评价　' + (self.sample.comment or '没有文字评价，请手动选择想试的调整。'))
        review.setMaximumHeight(62)
        review.setTabChangesFocus(True)
        row = QHBoxLayout()
        row.addWidget(review, 1)
        if self.sample.rewrite.strip():
            self.compare_words = QPushButton('对照我的改写')
            self.compare_words.clicked.connect(self.compare_rewrite)
            row.addWidget(self.compare_words)
        layout.addLayout(row)
        layout.addWidget(label('点“填入原问题试聊”只会把当时的问题填入输入框。原回复和评价留在本机，发送前可以修改。'))
        if not self.suggestions:
            layout.addWidget(label('这项习惯已经符合评语的方向，仍可手动试调。' if self.group else
                                   '没有足够明确的建议，可手动选择下方的习惯。'))
            return
        row = QHBoxLayout()
        row.addWidget(label('根据评价可试'))
        self.suggest = QComboBox()
        self.suggest.setAccessibleName('评价对应的习惯建议')
        for key, state in self.suggestions.items():
            self.suggest.addItem(habit_label(key) + '　·　' + MODES[state], key)
        self.suggest.currentIndexChanged.connect(self.focus_suggestion)
        row.addWidget(self.suggest, 1)
        self.use = QPushButton('试用这项')
        self.use.clicked.connect(self.use_suggestion)
        row.addWidget(self.use)
        layout.addLayout(row)

    def focus_suggestion(self, *_):
        self.focus_habit(self.suggest.currentData())

    def compare_rewrite(self):
        from app.ui.ai_voice_contrast import VoiceContrastDialog
        try:
            self.check_sources()
            sample = self.sample
            if sample.alternative:
                choices = {'current': ('当前版', sample.answer, False),
                           'candidate': ('候选版', sample.alternative, False)}
                left = tuple(choices[k] for k in trial_order(sample.blind_first))
            else:
                left = (('原回复', sample.answer, False),)
                if sample.retry:
                    left += (('纠正后的重答', sample.retry, True),)
            panel = VoiceContrastDialog(self, sample.question, left, ('我的改写', sample.rewrite, False))
            try:
                if panel.exec() == QDialog.Accepted and panel.selected_key:
                    self.check_sources()
                    self.locate_habit(panel.selected_key)
            finally:
                panel.deleteLater()
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
        except OSError:
            self.status.setText('无法核对原评价，请重新打开。')

    def locate_habit(self, key):
        self.focus_habit(key)
        self.status.setText('已定位到所选习惯，提醒方式未变。可手动选择试用方式，再点“换题验证”。')

    def focus_habit(self, key):
        scope, name = split_key(key)
        self.scope.setCurrentIndex(self.scope.findData(scope))
        self.items.setCurrentRow(list(HABIT_NAMES).index(name))
        self.refresh()

    def use_suggestion(self):
        self.focus_suggestion()
        self.mode.setCurrentIndex(self.mode.findData(self.suggestions[self.key()]))

    def key(self):
        return scoped_key(self.scope.currentData(), self.items.currentItem().data(Qt.UserRole))

    def refresh(self, *_):
        key = self.key()
        current = HabitDraft(self.draft.current)
        self.title.setText(habit_label(key))
        self.live.setText('现用版　' + MODES[current.state(key)] +
                          ('（' + MODES[current.effective(key)] + '）' if current.state(key) == 'inherit' else ''))
        self.mode.blockSignals(True)
        self.mode.clear()
        for state, title in MODES.items():
            if state == 'inherit' and key in HABIT_NAMES:
                continue
            if state == 'off' and key.endswith('/brief'):
                title = '可以多说几句'
            self.mode.addItem(title, state)
        self.mode.setCurrentIndex(self.mode.findData(self.draft.state(key)))
        self.mode.blockSignals(False)
        self.update_detail()

    def adjust(self, *_):
        self.draft.set(self.key(), self.mode.currentData())
        self.update_detail()
        self.status.setText(f'只在这里试用。可点“换题验证”核对适用范围，点“{self.trial.text()}”看实际说法。'
                            if self.batch.isEnabled() else '已恢复现用版的全部习惯。')

    def update_detail(self):
        self.hint.setPlainText(self.draft.hint(self.key()))
        changes = self.draft.changes()
        self.summary.setPlainText('\n'.join(changes) or '与现用版一致。')
        changed = self.draft.profile() != self.draft.seed
        self.save.setEnabled(bool(changes) and changed)
        self.trial.setEnabled(bool(changes))
        self.batch.setEnabled(bool(changes))
        self.practice.setEnabled(bool(changes))
        self.reset.setEnabled(changed)
        if self.suggestions:
            key = self.suggest.currentData()
            self.use.setEnabled(self.draft.state(key) != self.suggestions[key])

    def undo(self):
        self.draft.reset()
        self.refresh()
        self.status.setText('已撤销本次调整。')

    def simulate_feedback(self):
        from app.ui.ai_memory_preview import HabitExampleDialog
        try:
            self.check_sources()
            dialog = HabitExampleDialog(self, self.draft.current, self.draft.profile())
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
        except OSError:
            self.status.setText('无法核对当前基础版，请检查本机文件。')

    def candidate_preview(self):
        self.check_sources()
        return Preview(self.draft.profile(), self.notes)

    def compare_openings(self, *, practice=False):
        from app.ui.ai_openings import OpeningDialog
        if not self.batch.isEnabled():
            return
        try:
            panel = OpeningDialog(self, self.candidate_preview, saved=bool(self.sample) and not practice,
                                  group=None if practice else self.group)
            try:
                if practice:
                    from app.ai_voice_contrast import practice_questions
                    excluded = [item.question for item in self.archived]
                    if self.group:
                        excluded.extend(row.question for row in self.group.openings(AuthorLibrary()))
                    elif self.sample:
                        excluded.append(self.sample.question)
                    prompts = practice_questions(self.draft.current, self.draft.profile(), exclude=excluded)
                    if not prompts:
                        self.status.setText('这次没有可换的新题，可点“批量预览”自己写几道。')
                        return
                    panel.setWindowTitle('八千代 · 换题验证')
                    panel.questions.setPlainText('\n'.join(prompts))
                    panel.start()
                panel.exec()
            finally:
                panel.deleteLater()
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
        except OSError:
            self.status.setText('无法核对当前基础版，请检查本机文件。')

    def compare(self):
        if not self.trial.isEnabled():
            return
        try:
            dialog = TrialDialog(self, self.candidate_preview())
            try:
                if self.sample:
                    dialog.message.setPlainText(self.sample.question)
                    dialog.status.setText('已填入原问题，尚未发送。核对后再分别发送给两版。')
                dialog.exec()
            finally:
                dialog.deleteLater()
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
        except OSError:
            self.status.setText('无法核对当前基础版，请检查本机文件。')

    def keep(self):
        if not self.save.isEnabled():
            return
        try:
            self.check_sources()
            self.candidate = ai_baseline.write_candidate(self.draft.profile())
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        except OSError:
            self.status.setText('未能另存候选，请检查本机文件。')
            return
        self.accept()
