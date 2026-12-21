"""Local editorial workbench. Private research and dialogue never populate the public copy."""
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QTextCursor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QTextEdit, QVBoxLayout)

from app.ai_author import AuthorLibrary
from app.ai_baseline import BASELINE, baseline, local_root, write_candidate
from app.ai_dialogue_examples import load_dialogue_examples
from app.ai_edition import (PUBLIC_KINDS, Preview, PublicNote, adopt_habits, adopt_writing, checked_base, checkpoints,
                            current_writing, historical_preview, public_text, read_candidate,
                            save_checkpoint, save_writing, select_writing, validate_notes, writing_changes,
                            writing_session)
from app.ai_knowledge import load_knowledge
from app.ai_memory_store import StoreError
from app.ai_overlap import OVERLAP_LENGTH, WHOLE_LINE, writing_overlaps
from app.ai_scenarios import ScenarioStore
from app.ai_voice import setting_changes, setting_lines
from app.ui.ai_trial import TrialDialog, label


def _habits(data):
    return '\n'.join(setting_lines(data)) or '没有附加习惯。'


def _writing(notes):
    return public_text(notes, reader=True).strip() or '没有额外的公开文稿。基础人格和原有角色资料保留。'


def _public_positions(notes, visible):
    """Locate the three authored fields in exactly the public copy being reviewed."""
    offsets = {}
    start = 0
    for index, note in enumerate(notes):
        prefix = PUBLIC_KINDS[note.kind] + ' · '
        start = visible.index(prefix + note.title + '\n' + note.text + '\n相关话题　', start)
        offsets[index, 'title'] = start + len(prefix)
        offsets[index, 'text'] = offsets[index, 'title'] + len(note.title) + 1
        offsets[index, 'topics'] = offsets[index, 'text'] + len(note.text) + len('\n相关话题　')
        start = offsets[index, 'topics'] + len(note.topics)
    return offsets


class WritingSelectionDialog(QDialog):
    """Choose a subset without changing the text of the saved draft."""
    def __init__(self, parent, changes, picked):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 挑选文稿')
        self.resize(820, 500)
        self.changes = changes
        layout = QVBoxLayout(self)
        layout.addWidget(label('勾选试聊和审阅要用的变化。未选的条目沿用当前版。选择和完整草稿一起加密保存在本机。'))
        body = QHBoxLayout()
        self.items = QListWidget()
        self.items.setAccessibleName('勾选文稿变化')
        self.items.setStyleSheet('QListWidget::item { padding: 6px; }')
        for change in changes:
            item = QListWidgetItem(change.label)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if picked is None or change.key in picked else Qt.Unchecked)
            self.items.addItem(item)
        body.addWidget(self.items, 2)
        detail = QVBoxLayout()
        self.views = []
        for name in ('当前版', '勾选后'):
            detail.addWidget(label(name))
            view = QPlainTextEdit(readOnly=True)
            view.setAccessibleName(name + '条目')
            self.views.append(view)
            detail.addWidget(view, 1)
        body.addLayout(detail, 3)
        layout.addLayout(body, 1)
        layout.addWidget(label('改名会显示为移除旧标题和新增新标题。需要替换时，请同时勾选两项。'))
        bottom = QHBoxLayout()
        self.check_all = QPushButton('全选')
        self.check_all.clicked.connect(lambda: self.mark(Qt.Checked))
        bottom.addWidget(self.check_all)
        self.clear_all = QPushButton('清空选择')
        self.clear_all.clicked.connect(lambda: self.mark(Qt.Unchecked))
        bottom.addWidget(self.clear_all)
        self.count = label()
        bottom.addWidget(self.count, 1)
        close = QPushButton('取消')
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        self.use = QPushButton('使用所选')
        self.use.setObjectName('primary')
        self.use.clicked.connect(self.accept)
        bottom.addWidget(self.use)
        layout.addLayout(bottom)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.items.currentRowChanged.connect(self.describe)
        self.items.itemChanged.connect(self.update_count)
        self.items.setCurrentRow(0)
        self.update_count()

    def describe(self, row):
        if row < 0:
            return
        change = self.changes[row]
        for view, note in zip(self.views, (change.before, change.after)):
            view.setPlainText('%s · %s\n\n%s\n\n相关话题　%s' % (
                PUBLIC_KINDS[note.kind], note.title, note.text, note.topics or '普通聊天')
                if note else '没有此条目。')

    def mark(self, state):
        self.items.blockSignals(True)
        for index in range(self.items.count()):
            self.items.item(index).setCheckState(state)
        self.items.blockSignals(False)
        self.update_count()

    def selection(self):
        return frozenset(change.key for i, change in enumerate(self.changes)
                         if self.items.item(i).checkState() == Qt.Checked)

    def update_count(self, *_):
        self.count.setText('已选 %d / %d 项' % (len(self.selection()), len(self.changes)))


class ReviewDialog(QDialog):
    def __init__(self, parent, title, current, proposed, *, evidence=None, writing=()):
        super().__init__(parent)
        self.setWindowTitle('审阅' + title)
        self.resize(800, 530)
        layout = QVBoxLayout(self)
        layout.addWidget(label('右侧是将写入本地项目的完整' + title + '。本次只更新这一项，另一项沿用当前定稿。'))
        row = QHBoxLayout()
        self.views = []
        for name, text in (('当前版', current), ('采用后', proposed)):
            col = QVBoxLayout()
            col.addWidget(label(name))
            view = QPlainTextEdit(readOnly=True)
            view.setPlainText(text)
            view.setAccessibleName(name + title)
            self.views.append(view)
            col.addWidget(view, 1)
            row.addLayout(col, 1)
        layout.addLayout(row, 1)
        self.confirm = QCheckBox('我已核对全部变化，确认右侧内容可以提供给其他用户')
        bottom = QHBoxLayout()
        bottom.addWidget(label('只更新本地项目。不会提交、推送或打包。'), 1)
        self.writing = tuple(writing)
        if self.writing:
            self.check_result = label('')
            self.check_result.hide()
            layout.addWidget(self.check_result)
            self.positions = QComboBox()
            self.positions.setAccessibleName('与私有资料重合的公开文稿位置')
            self.positions.currentIndexChanged.connect(self.locate_overlap)
            self.positions.hide()
            layout.addWidget(self.positions)
            self.overlap_button = QPushButton('核对原话')
            self.overlap_button.setToolTip('仅在本机核对私有笔记、已存评价与试聊情境、小说索引。只标出右侧公开文稿中的位置。')
            self.overlap_button.clicked.connect(self.check_overlap)
            bottom.addWidget(self.overlap_button)
        layout.addWidget(self.confirm)
        if evidence:
            self.evidence_button = QPushButton('核对这版试聊')
            self.evidence_button.setToolTip('只查看采用右侧内容后的设定所对应的作者评价。')
            self.evidence_button.clicked.connect(lambda: evidence(self))
            bottom.addWidget(self.evidence_button)
        close = QPushButton('返回')
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        self.apply_button = QPushButton('采用到本地项目')
        self.apply_button.setObjectName('primary')
        self.apply_button.setEnabled(False)
        self.confirm.toggled.connect(self.apply_button.setEnabled)
        self.apply_button.clicked.connect(self.accept)
        bottom.addWidget(self.apply_button)
        layout.addLayout(bottom)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)

    def check_overlap(self):
        self.positions.clear()
        self.positions.hide()
        self.views[1].setExtraSelections([])
        self.check_result.show()
        visible = self.views[1].toPlainText()
        try:
            offsets = _public_positions(self.writing, visible)
            library = AuthorLibrary()
            notes, samples = library.notes(), library.samples()
            scenarios = ScenarioStore(library).all()
            scenes = load_dialogue_examples()['scenes']
            hits = writing_overlaps(self.writing, notes, samples, scenes, scenarios=scenarios, whole_lines=True)
        except (ValueError, OSError, StoreError):
            self.check_result.setText('未能核对右侧文稿。请检查作者资料库或重新打开审阅窗口。')
            return
        scope = f'{len(notes)} 条私有笔记、{len(samples)} 条对话评价、{len(scenarios)} 份已存情境'
        scope += f'、{len(scenes)} 个小说场景' if scenes else '。本机小说索引不可用，已跳过'
        result = f'右侧有 {len(hits)} 处重合，请逐项核对' if hits else '右侧未找到重合片段'
        self.check_result.setText(f'已核对 {scope}。{result}。检查连续 {OVERLAP_LENGTH} 字的片段'
                                  f'和至少 {WHOLE_LINE} 字的完整小说原句。')
        names = {'title': '标题', 'text': '正文', 'topics': '关键词'}
        for number, hit in enumerate(hits, 1):
            start = offsets[hit.note, hit.field]
            item = f'{number}/{len(hits)}　文稿 {hit.note + 1} · {names[hit.field]}　与' + '、'.join(hit.sources) + '重合'
            self.positions.addItem(item, (start + hit.start, start + hit.end))
        self.positions.setVisible(bool(hits))

    def locate_overlap(self, index):
        if index < 0:
            return
        view = self.views[1]
        text = view.toPlainText()
        start, end = self.positions.itemData(index)
        # QTextCursor positions count UTF-16 code units, including surrogate pairs.
        cursor = view.textCursor()
        cursor.setPosition(len(text[:start].encode('utf-16-le')) // 2)
        cursor.setPosition(len(text[:end].encode('utf-16-le')) // 2, QTextCursor.KeepAnchor)
        selection = QTextEdit.ExtraSelection()
        selection.cursor = cursor
        selection.format.setBackground(QColor('#ffe1a8'))
        view.setExtraSelections([selection])
        cursor.clearSelection()
        view.setTextCursor(cursor)
        view.ensureCursorVisible()


class CheckpointDialog(QDialog):
    """Only the two author-editable parts can be returned for a new review."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 基础版留档')
        self.resize(800, 525)
        self.action = ''
        self.selected = None
        layout = QVBoxLayout(self)
        layout.addWidget(label('留档只含已采用的公开补充文稿和基础习惯。试聊和取回时沿用当前核心人格与原作资料。'
                               '取回后仍要分别审阅，才能改变基础版。'))
        body = QHBoxLayout()
        self.items = QListWidget()
        self.items.setAccessibleName('本机基础版留档')
        self.items.setStyleSheet('QListWidget::item { padding: 8px; }')
        self.items.currentRowChanged.connect(self.select)
        body.addWidget(self.items, 2)
        self.detail = QPlainTextEdit(readOnly=True)
        self.detail.setAccessibleName('已留档的文稿与习惯')
        body.addWidget(self.detail, 3)
        layout.addLayout(body, 1)
        self.status = label()
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.capture = QPushButton('留存当前版')
        self.capture.clicked.connect(self.keep)
        actions.addWidget(self.capture)
        actions.addStretch()
        self.writing = QPushButton('取回文稿作草稿')
        self.writing.clicked.connect(lambda: self.choose('writing'))
        actions.addWidget(self.writing)
        self.habits = QPushButton('取回习惯作候选')
        self.habits.clicked.connect(lambda: self.choose('habits'))
        actions.addWidget(self.habits)
        self.test = QPushButton('与当前版试聊')
        self.test.setObjectName('primary')
        self.test.clicked.connect(self.trial)
        actions.addWidget(self.test)
        close = QPushButton('返回')
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        layout.addLayout(actions)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.load_items()

    def load_items(self):
        self.rows = checkpoints()
        self.items.clear()
        for row in self.rows:
            self.items.addItem(row.created[:16].replace('T', ' ') + '\n' + Path(row.name).stem)
        if self.rows:
            self.items.setCurrentRow(0)
        else:
            self.select(-1)

    def select(self, index):
        self.selected = None
        self.detail.clear()
        for button in (self.writing, self.habits, self.test):
            button.setEnabled(False)
        if not 0 <= index < len(self.rows):
            self.status.setText('还没有留档。可以先留存当前版，采用新内容之前也会自动留存。')
            return
        try:
            saved = historical_preview(self.rows[index])
            current = Preview.current()
        except (StoreError, ValueError, OSError):
            self.status.setText('这份留档无法核对，请选择其他版本。')
            return
        self.selected = saved
        self.detail.setPlainText('基础习惯\n' + _habits(saved.habits) + '\n\n公开补充文稿\n' + _writing(saved.notes))
        self.test.setEnabled(saved != current)
        self.writing.setEnabled(saved.notes != self.parent().notes)
        self.habits.setEnabled(saved.habits != self.parent().habits)
        changes = [name for name, changed in (('文稿', saved.notes != current.notes),
                                               ('习惯', saved.habits != current.habits)) if changed]
        self.status.setText('与当前版不同的部分　' + '、'.join(changes) if changes else '这两项与当前版相同。')

    def keep(self):
        try:
            added = save_checkpoint()
            self.load_items()
            self.status.setText('已留存在作者资料库。' if added else '当前版本已有留档。')
        except (StoreError, OSError, ValueError):
            self.status.setText('未能留存当前版，请核对资料库及本地文件。')

    def trial(self):
        if self.selected:
            dialog = TrialDialog(self, self.selected)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()

    def choose(self, part):
        if not self.selected:
            return
        if part == 'writing' and self.parent().notes != self.parent().initial:
            if QMessageBox.question(self, '取回文稿', '用留档内容替换现有的本地文稿草稿？已采用的基础版不会改变。',
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        self.action = part
        self.accept()


class EditionDialog(QDialog):
    def __init__(self, parent=None, *, candidate=None, source_note=None):
        super().__init__(parent)
        if source_note is not None:
            source_note = AuthorLibrary().saved_note(source_note.uid, source_note.revision())
        self.setWindowTitle('八千代 · 基础版试聊与定稿')
        self.resize(850, 595)
        self.notes, self.revision, self.picked = writing_session()
        self.initial, live_revision = current_writing()
        self.habits = baseline()
        self.current = -1
        self.dirty = False
        self.updated = False
        layout = QVBoxLayout(self)
        self.heading = label()
        self.heading.setStyleSheet('font-size: 16px; font-weight: 600;')
        layout.addWidget(self.heading)
        layout.addWidget(label('右侧写给所有用户。采用后，标题、正文和关键词都会进入公共文件。原有角色资料继续保留。'))
        body = QHBoxLayout()
        left = QVBoxLayout()
        self.items = QListWidget()
        self.items.setAccessibleName('公开文稿候选')
        self.items.setStyleSheet('QListWidget::item { padding: 7px; }')
        self.items.currentRowChanged.connect(self.select)
        left.addWidget(self.items, 1)
        self.create_button = QPushButton('新增公开文稿')
        self.create_button.clicked.connect(self.new)
        left.addWidget(self.create_button)
        self.reference_title = label('私有笔记  ·  仅本机对照')
        self.reference_title.setStyleSheet('font-weight: 600; color: #784c2b;')
        left.addWidget(self.reference_title)
        self.reference = QPlainTextEdit()
        self.reference.setReadOnly(True)
        self.reference.setAccessibleName('私有笔记，仅供本机对照')
        left.addWidget(self.reference, 1)
        self.hide_reference = QPushButton('收起笔记，查看文稿列表')
        self.hide_reference.clicked.connect(self.clear_reference)
        left.addWidget(self.hide_reference)
        body.addLayout(left, 2)
        fields = QVBoxLayout()
        name = QHBoxLayout()
        self.kind = QComboBox()
        for code, title in PUBLIC_KINDS.items():
            self.kind.addItem(title, code)
        name.addWidget(self.kind)
        self.title = QLineEdit()
        self.title.setMaxLength(48)
        self.title.setPlaceholderText('公开标题')
        name.addWidget(self.title, 1)
        fields.addLayout(name)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText('用自己的话写下希望用户感受到的人物特点，或与原作相符的事实。'
                                     '不要放入聊天原句、个人信息或未公开的资料。')
        fields.addWidget(self.text, 1)
        self.topics = QPlainTextEdit()
        self.topics.setAccessibleName('文稿关键词')
        self.topics.setFixedHeight(79)
        self.topics.setTabChangesFocus(True)
        self.topics.setPlaceholderText('关键词用顿号或换行分开，最多 120 字。人物理解可留空。')
        self.topics.setToolTip('每轮每类最多选两条，优先匹配更具体的关键词。'
                               '人物理解有多个关键词指向同一场景时，可识别部分近义说法。'
                               '回忆往事时，同一条角色知识里的关键词也能帮助查找个人记录。')
        fields.addWidget(self.topics)
        buttons = QHBoxLayout()
        self.delete_button = QPushButton('从候选移除')
        self.delete_button.clicked.connect(self.remove)
        buttons.addWidget(self.delete_button)
        self.count = label()
        buttons.addWidget(self.count, 1)
        self.save_button = QPushButton('保存本地草稿')
        self.save_button.clicked.connect(self.save)
        buttons.addWidget(self.save_button)
        fields.addLayout(buttons)
        body.addLayout(fields, 3)
        layout.addLayout(body, 1)
        choices = QHBoxLayout()
        choices.addWidget(label('候选版的交流习惯'))
        self.choice = QComboBox()
        self.choice.setMinimumContentsLength(12)
        self.choice.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        choices.addWidget(self.choice, 1)
        self.tune_button = QPushButton('试调习惯')
        self.tune_button.clicked.connect(self.tune_habits)
        choices.addWidget(self.tune_button)
        self.habit_button = QPushButton('审阅习惯')
        self.habit_button.clicked.connect(self.review_habits)
        choices.addWidget(self.habit_button)
        self.writing_button = QPushButton('审阅文稿')
        self.writing_button.clicked.connect(self.review_writing)
        choices.addWidget(self.writing_button)
        layout.addLayout(choices)
        self.choice_info = label()
        self.choice_info.setAccessibleName('候选版交流习惯与当前版的差异')
        self.choice_info.setStyleSheet('color: #784c2b;')
        layout.addWidget(self.choice_info)
        self.status = label('草稿只在本机加密保存。先用新用户视角试聊，满意后再分别审阅文稿和习惯。')
        if live_revision != self.revision:
            self.status.setText('起草后公共知识已有更新。请对照当前版重新挑选文稿。')
        elif self.picked == frozenset():
            self.status.setText('上次留下的草稿还在。点“挑选文稿”勾选这次试聊和审阅要用的变化。')
        layout.addWidget(self.status)
        bottom = QHBoxLayout()
        self.history_button = QPushButton('基础版留档')
        self.history_button.clicked.connect(self.history)
        bottom.addWidget(self.history_button)
        self.pick_button = QPushButton('挑选文稿')
        self.pick_button.clicked.connect(self.pick_writing)
        bottom.addWidget(self.pick_button)
        self.example_button = QPushButton('比较记忆关联')
        self.example_button.setToolTip('模拟一条已确认的个人记录，比较选中的文稿对回忆的影响。')
        self.example_button.clicked.connect(self.compare_memory)
        bottom.addWidget(self.example_button)
        self.batch_button = QPushButton('批量预览')
        self.batch_button.setToolTip('用临时问题或评价中的问题，在本机看文稿和习惯分别影响哪些开场白。')
        self.batch_button.clicked.connect(self.batch)
        bottom.addWidget(self.batch_button)
        self.evidence_button = QPushButton('核对试聊')
        self.evidence_button.setToolTip('分开回看文稿、习惯以及两者一起采用时的对应评价。')
        self.evidence_button.clicked.connect(lambda: self.open_evidence(self))
        bottom.addWidget(self.evidence_button)
        bottom.addStretch()
        close = QPushButton('完成')
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        self.test_button = QPushButton('新用户试聊')
        self.test_button.setObjectName('primary')
        self.test_button.clicked.connect(self.trial)
        bottom.addWidget(self.test_button)
        layout.addLayout(bottom)
        self.choice.currentIndexChanged.connect(self.choose_habits)
        for signal in (self.title.textChanged, self.text.textChanged, self.kind.currentIndexChanged, self.topics.textChanged):
            signal.connect(self.changed)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.list_candidates(candidate)
        self.refresh(0 if self.notes and source_note is None else -1)
        if source_note is not None:
            # Only the category is shared. Never populate editable fields or draft
            # metadata with a private title, body, keywords or source identifier.
            self.kind.setCurrentIndex(self.kind.findData(source_note.kind))
            self.dirty = False
            self.update_controls()
            self.reference.setPlainText(source_note.title + '\n\n' + source_note.text)
            self.set_reference_visible(True)
            self.title.setFocus()

    def set_reference_visible(self, visible):
        for widget in (self.reference_title, self.reference, self.hide_reference):
            widget.setVisible(visible)
        self.items.setVisible(not visible)
        self.create_button.setVisible(not visible)

    def clear_reference(self):
        self.reference.clear()
        self.set_reference_visible(False)

    def list_candidates(self, selected=None):
        self.choice.blockSignals(True)
        self.choice.clear()
        self.choice.addItem('沿用当前基础习惯', '')
        for file in sorted((local_root() / 'author').glob('yachiyo-baseline-v*.json'), reverse=True):
            if not file.name.startswith('yachiyo-baseline-v%d-' % (baseline()['version'] + 1)):
                continue
            try:
                date = datetime.strptime(file.stem.split('-', 3)[3], '%Y%m%d-%H%M%S-%f')
            except (ValueError, IndexError):
                continue
            self.choice.addItem('习惯候选 v%d　%s' % (baseline()['version'] + 1, date.strftime('%m 月 %d 日 %H:%M:%S')), str(file))
        self.choice.setCurrentIndex(max(self.choice.findData(str(selected)), 0))
        self.choice.blockSignals(False)
        self.choose_habits()

    def choose_habits(self):
        path = self.choice.currentData()
        try:
            self.habits = read_candidate(path) if path else baseline()
        except (OSError, ValueError, StoreError) as exc:
            self.status.setText('无法选用这份候选。' + ('' if isinstance(exc, OSError) else str(exc)))
            self.choice.setCurrentIndex(0)
            return
        self.habit_button.setEnabled(bool(path))
        self.choice.setToolTip(_habits(self.habits))
        changes = setting_changes(baseline(), self.habits)
        self.choice_info.setVisible(bool(changes))
        self.choice_info.setText('本次习惯变化　' + '、'.join(changes[:3])
                                 + (' 等 %d 项' % len(changes) if len(changes) > 3 else ''))
        self.choice_info.setToolTip('\n'.join(changes))
        if hasattr(self, 'changes'):
            self.update_controls()

    def changed(self, *_):
        self.dirty = True
        self.update_controls()

    def tune_habits(self):
        from app.ui.ai_tuning import HabitTuningDialog
        try:
            panel = HabitTuningDialog(self, seed=self.habits)
            try:
                if panel.exec() == QDialog.Accepted and panel.candidate:
                    self.list_candidates(panel.candidate)
                    self.status.setText('已选中另存的习惯候选。可搭配挑选的文稿试聊，现用版未改变。')
            finally:
                panel.deleteLater()
        except (OSError, ValueError, StoreError) as exc:
            self.status.setText('无法核对基础版，请检查本机文件。' if isinstance(exc, OSError) else str(exc))

    def update_controls(self):
        self.heading.setText('基础版    知识 v%d  ·  习惯 v%d    /    候选文稿 %d 条' %
                             (load_knowledge().get('version', 0), baseline()['version'], len(self.notes)))
        self.test_button.setEnabled(not self.dirty)
        self.evidence_button.setEnabled(not self.dirty)
        self.history_button.setEnabled(not self.dirty)
        total = len(self.changes)
        count = total if self.picked is None else len(self.picked)
        self.pick_button.setText('挑选文稿  %d/%d' % (count, total) if total else '挑选文稿')
        self.pick_button.setEnabled(not self.dirty and bool(total))
        changed = not self.dirty and self.notes != self.initial and (self.picked is None or bool(count))
        self.writing_button.setEnabled(changed)
        self.example_button.setEnabled(changed)
        self.batch_button.setEnabled(not self.dirty and (changed or self.habits != baseline()))
        self.delete_button.setEnabled(self.current >= 0)
        body, terms = self.text.toPlainText().strip(), self.topics.toPlainText().strip()
        over = len(body) > 420 or len(terms) > 120
        self.save_button.setEnabled(self.dirty and bool(self.title.text().strip() and body) and not over)
        state = ' · 超出字数' if over else (' · 未保存' if self.dirty else '')
        if not over and terms:
            scenes = PublicNote(self.kind.currentData(), '', '', terms).situations()
            if scenes:
                state += ' · 近义说法　' + '、'.join(scenes)
        self.count.setText('正文 %d/420　关键词 %d/120' % (len(body), len(terms)) + state)
        self.count.setStyleSheet('color: #af302a;' if over else '')

    def discard(self):
        return not self.dirty or QMessageBox.question(
            self, '尚未保存', '放弃这次文稿修改？', QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def reject(self):
        if self.discard():
            self.clear_reference()
            super().reject()

    def new(self):
        if self.discard():
            self.refresh(-1)
            self.title.setFocus()

    def select(self, row):
        if not self.discard():
            self.items.blockSignals(True)
            self.items.setCurrentRow(self.current)
            self.items.blockSignals(False)
            return
        self.show_note(row)

    def show_note(self, row):
        self.clear_reference()
        self.current = row
        note = self.notes[row] if row >= 0 else PublicNote('persona', '', '')
        self.kind.setCurrentIndex(self.kind.findData(note.kind))
        self.title.setText(note.title)
        self.text.setPlainText(note.text)
        self.topics.setPlainText(note.topics)
        self.dirty = False
        self.update_controls()

    def refresh(self, row):
        self.changes = writing_changes(self.initial, self.notes)
        if self.picked is not None:
            self.picked = self.picked.intersection(change.key for change in self.changes) if self.changes else None
        self.items.blockSignals(True)
        self.items.clear()
        for note in self.notes:
            self.items.addItem(PUBLIC_KINDS[note.kind] + ' · ' + note.title)
        self.items.setCurrentRow(row)
        self.items.blockSignals(False)
        self.show_note(row)

    def save_list(self, rows, index):
        try:
            notes = validate_notes(rows)
            picked = self.picked
            if picked is not None:
                picked = picked.intersection(change.key for change in writing_changes(self.initial, notes))
            save_writing(notes, self.revision, expected=self.notes, selected=picked, expected_selection=self.picked)
        except (ValueError, StoreError) as exc:
            self.status.setText(str(exc))
            return
        except OSError:
            self.status.setText('未能保存草稿，请检查本机可用空间。')
            return
        self.notes = notes
        self.refresh(index)
        self.status.setText('已保存本地草稿。当前版没有变化。')

    def save(self):
        note = PublicNote(self.kind.currentData(), self.title.text().strip(), self.text.toPlainText().strip(),
                          self.topics.toPlainText().strip())
        rows = list(self.notes)
        index = self.current
        if index < 0:
            rows.append(note)
            index = len(rows) - 1
        else:
            rows[index] = note
        self.save_list(rows, index)

    def remove(self):
        if self.current < 0 or QMessageBox.question(
                self, '从候选移除', '仅从候选中移除此条。当前版保持不变，直到你审阅并采用新文稿。',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        rows = list(self.notes)
        rows.pop(self.current)
        self.save_list(rows, min(self.current, len(rows) - 1))

    def pick_writing(self):
        if self.dirty or not self.changes:
            return
        dialog = WritingSelectionDialog(self, self.changes, self.picked)
        try:
            if dialog.exec() == QDialog.Accepted:
                picked = dialog.selection()
                current, live = current_writing()
                if current != self.initial:
                    raise StoreError('当前版文稿已有变化，请重新打开窗口核对后再选择。')
                save_writing(self.notes, self.revision, expected=self.notes, selected=picked,
                             expected_selection=self.picked, reviewed_revision=live)
                self.revision = live
                self.picked = picked
                self.update_controls()
                self.status.setText('试聊和审阅只使用勾选的 %d 项变化。选择与完整草稿已保存在本机。' % len(self.picked))
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
        except OSError:
            self.status.setText('未能保存选择，请检查本机文件。')
        finally:
            dialog.deleteLater()

    def selected_writing(self):
        if current_writing()[0] != self.initial or writing_session() != (self.notes, self.revision, self.picked):
            raise StoreError('文稿已有变化，请重新打开窗口核对。')
        return select_writing(self.initial, self.notes, self.picked)

    def compare_memory(self):
        from app.ui.ai_memory_preview import MemoryExampleDialog
        if not self.example_button.isEnabled():
            return
        try:
            dialog = MemoryExampleDialog(self, self.initial, self.selected_writing())
        except (OSError, StoreError, ValueError):
            self.status.setText('无法核对当前版和草稿，请重新打开窗口。')
            return
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def candidate_preview(self):
        path = self.choice.currentData()
        if self.dirty or self.habits != (read_candidate(path) if path else baseline()):
            raise StoreError('候选已有变化，请重新核对。')
        return Preview(self.habits, self.selected_writing())

    def batch(self):
        from app.ui.ai_openings import OpeningDialog
        if not self.batch_button.isEnabled():
            return
        try:
            dialog = OpeningDialog(self, self.candidate_preview)
        except (OSError, StoreError, ValueError):
            self.status.setText('无法核对当前版和候选，请重新打开窗口。')
            return
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def trial(self):
        if self.dirty:
            return
        try:
            candidate = self.candidate_preview()
        except (OSError, StoreError, ValueError):
            self.status.setText('无法核对当前版和草稿，请重新打开窗口核对后再试聊。')
            return
        dialog = TrialDialog(self, candidate if candidate != Preview.current() else None)
        dialog.exec()
        dialog.deleteLater()

    def history(self):
        if self.dirty:
            return
        try:
            dialog = CheckpointDialog(self)
            try:
                if dialog.exec() != QDialog.Accepted:
                    return
                old = dialog.selected
                if dialog.action == 'writing':
                    self.save_list(old.notes, 0 if old.notes else -1)
                elif dialog.action == 'habits':
                    path = write_candidate(old.habits) if old.habits != baseline() else None
                    self.list_candidates(path)
                    self.status.setText('已选用留档中的习惯。可以先试聊，当前基础版没有改变。')
            finally:
                dialog.deleteLater()
        except (StoreError, OSError, ValueError):
            self.status.setText('未能取回留档，请核对本地文件。')

    def review_versions(self, part):
        current, _ = checked_base()
        if part == 'writing':
            target = Preview(current.habits, self.selected_writing())
        elif part == 'habits':
            path = self.choice.currentData()
            if not path or read_candidate(path) != self.habits:
                raise StoreError('习惯候选已有变化，请重新核对。')
            target = Preview(self.habits, current.notes)
        else:
            target = self.candidate_preview()
        return current, target

    def open_evidence(self, parent, part=''):
        from app.ui.ai_edition_reviews import SettingReviewsDialog
        try:
            dialog = SettingReviewsDialog(parent, lambda: self.review_versions(part), fixed=bool(part))
        except (OSError, ValueError, StoreError):
            message = '无法核对设定与评价。请检查本地资料或重新打开窗口。'
            if parent is self:
                self.status.setText(message)
            else:
                QMessageBox.warning(parent, '核对试聊', message)
            return
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def reviewed(self, title, before, after, part):
        checked = self.review_versions(part)
        panel = ReviewDialog(self, title, before, after, evidence=lambda parent: self.open_evidence(parent, part),
                             writing=checked[1].notes if part == 'writing' else ())
        try:
            if panel.exec() != QDialog.Accepted or not panel.confirm.isChecked():
                return False
            if self.review_versions(part) != checked:
                raise StoreError('审阅期间公开设定已有变化，请重新核对后再采用。')
            return True
        finally:
            panel.deleteLater()

    def review_habits(self):
        path = self.choice.currentData()
        try:
            if not path or not self.reviewed('交流习惯', _habits(baseline()), _habits(self.habits), 'habits'):
                return
            version = adopt_habits(Path(path), self.habits, target=BASELINE)
            self.list_candidates()
            self.update_controls()
            self.updated = True
            self.status.setText('本地基础习惯已更新到 v%d。未发布。' % version)
        except (ValueError, StoreError) as error:
            self.status.setText(str(error))
        except OSError:
            self.status.setText('未能采用这份习惯，请检查本机文件。')

    def review_writing(self):
        if self.dirty or self.notes == self.initial:
            return
        try:
            existing, live = current_writing()
            if existing != self.initial:
                raise StoreError('当前版文稿已有变化，请重新打开窗口核对后再采用。')
            proposed = select_writing(existing, self.notes, self.picked)
            if proposed == existing:
                return
            title = '补充文稿' if live == self.revision else '补充文稿（公共知识已有更新）'
            if not self.reviewed(title, _writing(existing), _writing(proposed), 'writing'):
                return
            if writing_session() != (self.notes, self.revision, self.picked):
                raise StoreError('审阅期间文稿或选择有变化，请重新打开核对。')
            version = adopt_writing(self.notes, self.revision, reviewed_revision=live, selected=self.picked)
            self.updated = True
            self.initial, _ = current_writing()
            self.notes, self.revision, self.picked = writing_session()
            self.refresh(min(self.current, len(self.notes) - 1))
            remaining = '还有 %d 项变化留在本机草稿中。' % len(self.changes) if self.changes else ''
            self.status.setText('本地公共知识已更新到 v%d。未发布。%s' % (version, remaining))
        except (ValueError, StoreError) as error:
            self.status.setText(str(error))
        except OSError:
            self.status.setText('未能写入公共知识文件，请检查本机文件。')
