"""Local review of Yachiyo's two notebooks. Nothing in this dialog calls a model."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QMessageBox, QPlainTextEdit, QPushButton, QTabBar,
                               QScrollArea, QVBoxLayout, QWidget)

from app.ai_assistant import save_preferences
from app.ai_baseline import MODES, author_workspace, baseline, customizations, draft_baseline, refined_habits
from app.ai_experiences import corrected_text, event_correction
from app.ai_learning import personal_record, habit_record, plan_date, record_label
from app.ai_memory_requests import MemoryRequest
from app.ai_personal_context import omission_summary, personal_issue
from app.ai_memory_store import (MemoryStore, StoreConflict, StoreError, disputed_versions, replacement_for,
                                 review_rows, scope_source)
from app.ai_habit_context import SCOPES, UNASSIGNED
from app.ai_voice import HABIT_NAMES, habit_label, keep_style, scoped_key, setting_lines, split_key
from app.ui.ai_forget import MemoryRemovalDialog


_KINDS = {'preference': '偏好', 'event': '共同经历', 'habit': '交流习惯'}
_ORIGINS = {'chat': '对话中明确提到', 'feedback': '对话中的直接反馈', 'model': '模型建议', 'approval': '你喜欢的说法',
            'reschedule': '改期待核对', 'rescheduled': '已确认改期',
            'reference': '作品名待核对', 'answer': '根据上一问补全的偏好', 'tone': '语气拿不准',
            'confirmed': '手动确认', 'manual': '手动调整', 'reset': '恢复默认', 'correction': '对话中更正'}
_TABS = ('偏好与经历', '交流习惯', '待确认', '已替换')
_BOOKS = ('memories', 'habits')


def _label(text=''):
    widget = QLabel(text)
    widget.setWordWrap(True)
    widget.setTextFormat(Qt.PlainText)
    return widget


def _title(r):
    if r.origin == 'rescope':
        return '更改场合 · ' + habit_label(r.key, r.enabled)
    if r.origin == 'reschedule':
        return '核对改期 · ' + r.text
    if r.origin == 'choose_event':
        return '选择' + record_label(r, short=True) + ' · ' + r.text.replace('\n', ' ')
    if r.origin == 'dispute':
        return '核对' + record_label(r, short=True) + ' · ' + r.text.replace('\n', ' ')
    if r.kind == 'habit':
        if r.origin == 'reset':
            return '跟随默认 · ' + habit_label(r.key)
        if r.state == 'pending':
            return habit_label(r.key, r.enabled)
        return ('采用 · ' if r.enabled else '') + habit_label(r.key, r.enabled)
    if r.targets:
        return ('更正偏好' if r.kind == 'preference' else '更正经历') + ' · ' + r.evidence.replace('\n', ' ')
    return (record_label(r) if r.kind == 'event' else _KINDS[r.kind]) + ' · ' + r.text.replace('\n', ' ')


def _tab(row):
    if row.state == 'pending':
        return 2
    if row.state == 'replaced':
        return 3
    return _BOOKS.index(row.book)


class BaselineDraftDialog(QDialog):
    def __init__(self, records, parent):
        super().__init__(parent)
        self.setWindowTitle('选择下一版的交流习惯')
        self.resize(520, 340)
        layout = QVBoxLayout(self)
        layout.addWidget(_label('只写入勾选的变化和原有基础习惯。候选留在本机，'
                                '不会替换当前版，也不会包含对话、私人记忆或资料原文。'))
        self.checks = {}
        self.candidate = None
        self.records = records
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        choices = QWidget()
        listing = QVBoxLayout(choices)
        for r in customizations(records):
            check = QCheckBox(_title(r))
            if r.key in refined_habits([r]):
                check.setText(check.text() + '（加强提醒）')
            self.checks[r.key] = check
            listing.addWidget(check)
        listing.addStretch()
        scroll.setWidget(choices)
        layout.addWidget(scroll, 1)
        self.info = _label('生成后需要单独审阅，才可采用到项目中。')
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.info)
        row = QHBoxLayout()
        close = QPushButton('关闭')
        close.clicked.connect(self.reject)
        row.addWidget(close)
        self.trial_button = QPushButton('试聊与定稿')
        self.trial_button.setVisible(False)
        self.trial_button.clicked.connect(self.accept)
        row.addWidget(self.trial_button)
        self.save_button = QPushButton('生成本地候选')
        self.save_button.setObjectName('primary')
        self.save_button.clicked.connect(self.save)
        row.addWidget(self.save_button)
        layout.addLayout(row)

    def save(self):
        try:
            path = draft_baseline(self.records, [k for k, v in self.checks.items() if v.isChecked()])
        except ValueError as error:
            self.info.setText(str(error))
            return
        except OSError:
            self.info.setText('未能写入本地候选，请检查作者资料目录。')
            return
        self.candidate = path
        self.info.setText('候选已保存。可继续试聊或审阅。\n' + str(path))
        self.trial_button.show()
        self.save_button.setEnabled(False)
        for check in self.checks.values():
            check.setEnabled(False)


class GrowthDialog(QDialog):
    def __init__(self, mode, parent=None, *, store=None, references=None):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 成长记录')
        self.resize(690, 596)
        self.store = store
        self.references = references
        self.records = []
        self.rows = []
        self.saved_mode = mode
        self.author = author_workspace()
        self.edition_updated = False
        self.removal_notice = ''
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        base = baseline()
        title = ('作者私有库' if self.author else '我的私有库') + '   ·   基础版 v' + str(base['version'])
        self.title = _label(title)
        self.title.setStyleSheet('font-size: 16px; font-weight: 600;')
        header.addWidget(self.title, 1)
        self.previous = QPushButton('上轮参考')
        self.previous.setToolTip('查看最近一次普通聊天附带的资料。开启新对话后清除。')
        self.previous.setEnabled(references is not None)
        self.previous.clicked.connect(self.review_references)
        header.addWidget(self.previous)
        if self.author:
            self.library = QPushButton('作者资料库')
            self.library.clicked.connect(self.open_library)
            header.addWidget(self.library)
            self.edition = QPushButton('试聊与定稿')
            self.edition.clicked.connect(lambda: self.open_edition())
            header.addWidget(self.edition)
        self.mode = QComboBox()
        self.mode.setAccessibleName('成长记录读写方式')
        for code, name in MODES.items():
            self.mode.addItem(name, code)
        self.mode.setCurrentIndex(self.mode.findData(mode))
        self.mode.currentIndexChanged.connect(self.change_mode)
        header.addWidget(self.mode)
        layout.addLayout(header)
        self.explain = _label()
        layout.addWidget(self.explain)
        self.tabs = QTabBar()
        self.tabs.setExpanding(True)
        self.tabs.setStyleSheet('QTabBar::tab { padding: 8px; border-bottom: 2px solid #e9e1db; }'
                                'QTabBar::tab:selected { color: #924724; border-color: #bc7046; }')
        for label in _TABS:
            self.tabs.addTab(label)
        self.tabs.currentChanged.connect(self.populate)
        layout.addWidget(self.tabs)
        self.query = QLineEdit()
        self.query.setPlaceholderText('在当前分类里查找')
        self.query.setClearButtonEnabled(True)
        self.query.textChanged.connect(self.populate)
        search = QHBoxLayout()
        search.addWidget(self.query, 1)
        self.organize = QPushButton('撤下或删除…')
        self.organize.setToolTip('跨分类查找，可以同时处理多条记录。')
        self.organize.clicked.connect(self.review_removals)
        search.addWidget(self.organize)
        self.preview_memory = QPushButton('试查记忆')
        self.preview_memory.setToolTip('输入一句话，查看当前会带入哪些已确认的偏好和共同经历。')
        self.preview_memory.clicked.connect(self.inspect_memory)
        search.addWidget(self.preview_memory)
        layout.addLayout(search)
        self.items = QListWidget()
        self.items.setAccessibleName('成长记录列表')
        self.items.setStyleSheet('QListWidget::item { padding: 7px; }')
        self.items.currentRowChanged.connect(self.show_row)
        layout.addWidget(self.items, 1)
        self.detail = _label()
        layout.addWidget(self.detail)
        self.affected = _label()
        self.affected.setAccessibleName('确认前核对当前记录')
        self.affected.setStyleSheet('background: #fff4e6; color: #764720; padding: 6px; border-radius: 6px;')
        layout.addWidget(self.affected)
        self.original_row = QWidget()
        target_row = QHBoxLayout(self.original_row)
        target_row.setContentsMargins(0, 0, 0, 0)
        target_row.addWidget(_label('原记录'))
        self.original = QComboBox()
        self.original.setAccessibleName('要更正的经历')
        self.original.setPlaceholderText('有多次相似经历，请选择要更正的那一次')
        self.original.currentIndexChanged.connect(self.select_original)
        target_row.addWidget(self.original, 1)
        layout.addWidget(self.original_row)
        self.revision_label = _label('更正后（可编辑）')
        layout.addWidget(self.revision_label)
        self.editor = QPlainTextEdit()
        self.editor.setAccessibleName('偏好或共同经历的内容')
        self.editor.setMaximumHeight(82)
        layout.addWidget(self.editor)
        self.habit_row = QWidget()
        controls = QHBoxLayout(self.habit_row)
        controls.setContentsMargins(0, 0, 0, 0)
        self.scope = QComboBox()
        self.scope.setAccessibleName('交流习惯适用场合')
        self.scope.setPlaceholderText('选择适用场合')
        self.scope.addItem('平时通用', '')
        for scope, label in SCOPES.items():
            self.scope.addItem(label, scope)
        controls.addWidget(self.scope)
        self.effect = QComboBox()
        self.effect.addItem('采用', True)
        self.effect.addItem('取消', False)
        controls.addWidget(self.effect)
        self.habit = QComboBox()
        for key, name in HABIT_NAMES.items():
            self.habit.addItem(name, key)
        controls.addWidget(self.habit, 1)
        layout.addWidget(self.habit_row)
        actions = QHBoxLayout()
        self.clear_button = QPushButton()
        self.clear_button.clicked.connect(self.clear_book)
        actions.addWidget(self.clear_button)
        self.draft = QPushButton('选择基础版候选')
        self.draft.setToolTip('可选取与现有基础版不同的习惯和加强提醒。原始反馈始终保留在本机。')
        self.draft.clicked.connect(self.choose_baseline)
        actions.addWidget(self.draft)
        actions.addStretch()
        self.remove = QPushButton('删除')
        self.remove.clicked.connect(self.delete)
        actions.addWidget(self.remove)
        self.apply_button = QPushButton('保存修改')
        self.scope.currentIndexChanged.connect(self.scope_changed)
        self.habit.currentIndexChanged.connect(lambda _: self.scope_changed(self.scope.currentIndex()))
        self.editor.textChanged.connect(self.update_affected)
        self.effect.currentIndexChanged.connect(self.update_affected)
        self.apply_button.setObjectName('primary')
        self.apply_button.clicked.connect(self.apply)
        actions.addWidget(self.apply_button)
        layout.addLayout(actions)
        foot = QHBoxLayout()
        self.info = _label()
        foot.addWidget(self.info, 1)
        close = QPushButton('完成')
        close.clicked.connect(self.accept)
        foot.addWidget(close)
        layout.addLayout(foot)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.refresh()
        if any(r.state == 'pending' for r in self.records):
            self.tabs.setCurrentIndex(2)

    def _explanation(self):
        text = {'off': '暂停时不读取或新增成长记录。手写资料和当前窗口的对话仍可使用。',
                'auto': '明确的偏好、共同经历和直接反馈会自动记录。其余建议先等你确认。',
                'review': '新记录都先等你确认。明确质疑的偏好或共同经历会暂停引用，其他记录继续生效。'}[self.saved_mode]
        self.explain.setText(text + '\n同一用户的接口共享记录。普通聊天会把相关内容发给当前服务，联网搜索不附带这些记录。')

    def change_mode(self):
        mode = self.mode.currentData()
        if not save_preferences(learning_mode=mode):
            self.mode.blockSignals(True)
            self.mode.setCurrentIndex(self.mode.findData(self.saved_mode))
            self.mode.blockSignals(False)
            self.info.setText('未能保存读写方式，仍使用原设置。')
            return
        self.saved_mode = mode
        self._explanation()
        self.info.setText('已保存。下次普通聊天开始生效。')

    def refresh(self, notice=''):
        self._explanation()
        try:
            self.store = self.store or MemoryStore()
            self.records = self.store.records()
        except StoreError as error:
            self.records = []
            notice = str(error)
        self.show_records(notice)

    def show_records(self, notice):
        self.paused_records = disputed_versions(self.records)
        self.visible_records = review_rows(self.records)
        for index, name in enumerate(_TABS):
            self.tabs.setTabText(index, name + '  ' + str(sum(_tab(r) == index for r in self.visible_records)))
        self.populate()
        self.info.setText(notice or '只在本机管理。撤下或删除后，旧对话仍可见，后续不会再发送。')

    def review_removals(self):
        dialog = MemoryRemovalDialog(MemoryRequest(self.query.text().strip(), withdraw=True), self, store=self.store)
        try:
            dialog.exec()
            if dialog.notice:
                self.removed(dialog.notice)
        finally:
            dialog.deleteLater()

    def removed(self, notice):
        self.removal_notice = '已整理成长记录。'
        self.references = None
        self.previous.setEnabled(False)
        self.refresh(notice)

    def populate(self, *_):
        index = self.tabs.currentIndex()
        query = self.query.text().strip().casefold()
        self.rows = []
        self.items.blockSignals(True)
        self.items.clear()
        for r in self.visible_records:
            if _tab(r) != index:
                continue
            day = plan_date(r)
            stamp = '约在 ' + day if day else r.changed[:10]
            state = '待核对 · ' if r.version in self.paused_records else ''
            name = stamp + '    ' + state + _title(r)
            if query in name.casefold():
                self.rows.append(r)
                self.items.addItem(name)
        self.items.blockSignals(False)
        if self.rows:
            self.items.setCurrentRow(0)
        self.clear_button.setVisible(index < 2)
        if index < 2:
            self.clear_button.setEnabled(any(r.book == _BOOKS[index] for r in self.records))
            self.clear_button.setText('清空' + _TABS[index])
        self.draft.setVisible(index == 1 and self.author)
        self.draft.setEnabled(bool(customizations(self.records)))
        self.show_row(self.items.currentRow())

    def show_row(self, index):
        r = self.rows[index] if 0 <= index < len(self.rows) else None
        self.affected.clear()
        self.affected.hide()
        dispute = r and r.origin == 'dispute'
        move = r and r.origin == 'reschedule'
        self.revision_label.setText('改期后' if move else '更正后（可编辑）')
        self.remove.setVisible(bool(r))
        self.apply_button.setVisible(bool(r))
        self.editor.setVisible(bool(r and r.kind != 'habit'))
        self.original_row.setVisible(bool(r and r.targets and not dispute))
        self.revision_label.setVisible(bool(r and r.targets and not dispute and r.origin != 'choose_event'))
        if r and r.origin == 'rescope':
            self.show_scope_change(r)
            return
        if dispute:
            source = next((row for row in self.records if row.version == r.targets and row.state == 'active'), None)
            original = '原' + record_label(r, short=True)
            when = '（记录于 ' + source.first_recorded[:10] + '）' if source and r.kind == 'event' else ''
            self.habit_row.hide()
            self.detail.setToolTip('')
            quote = r.text
            if source and r.kind == 'preference' and quote.startswith(source.text + '\n'):
                quote = quote[len(source.text) + 1:]
            self.detail.setText(f'你说过　{quote}\n下面这条{original}{when}已暂停引用。保留后恢复使用，撤下后可在“已替换”中恢复。')
            self.editor.setAccessibleName('暂停引用的' + original)
            self.editor.setReadOnly(True)
            self.editor.setPlaceholderText(original + '已变化。')
            self.editor.setPlainText(source.text if source else '')
            self.apply_button.setText('撤下' + original)
            self.apply_button.setEnabled(bool(source))
            self.remove.setText('保留' + original if source else '关闭核对')
            self.original_values = self.edit_values()
            return
        if r and r.targets:
            self.original.setAccessibleName('要更正的' + _KINDS[r.kind])
            self.original.setPlaceholderText('请核对原偏好' if r.kind == 'preference' else '有多次相似经历，请选择要更正的那一次')
        self.editor.setAccessibleName('更正后的' + _KINDS[r.kind] if r and r.targets else '偏好或共同经历的内容')
        self.editor.setPlaceholderText('选择原记录后，可在这里检查和修改。' if r and r.targets else '')
        self.habit_row.setVisible(bool(r and r.kind == 'habit'))
        defaults = setting_lines(baseline())
        base = '基础习惯　' + ('、'.join(defaults[:4]) or '暂无')
        if len(defaults) > 4:
            base += f'等 {len(defaults)} 项。'
        self.detail.setToolTip('\n'.join(defaults))
        if not r:
            self.editor.clear()
            self.detail.setText('没有匹配的记录。' if self.query.text() else
                                ('还没有记录。说清自己的偏好，或告诉她你们一起做过什么。', base + '\n还没有个人调整。',
                                 '没有待确认的建议。只有确认后才会用于后续聊天。', '被新记录替换的内容会留在这里，方便恢复。')
                                [self.tabs.currentIndex()])
            return
        meta = _ORIGINS.get(r.origin, '本机记录') + '   ·   ' + str(r.count) + ' 次   ·   ' + r.changed[:16].replace('T', ' ')
        if r.key in refined_habits([r]):
            meta += '   ·   已加强提醒'
        if r.recorded and r.recorded[:10] != r.changed[:10] and not r.targets:
            meta += '   ·   最初记录于 ' + r.recorded[:10]
        day = plan_date(r)
        if day:
            meta += '   ·   约在 ' + day
        if r.kind != 'habit':
            self.detail.setToolTip('')
            if r.topic:
                meta += '   ·   ' + r.topic
        evidence = '\n当时的反馈　' + r.evidence if r.kind == 'habit' and r.evidence else ''
        if r.kind != 'habit' and not r.targets:
            reason = personal_issue(r.text)
            if reason:
                evidence = f'\n这条内容可能{reason}，聊天时会跳过。'
        if r.version in self.paused_records:
            evidence = '\n这条' + record_label(r, short=True) + '已暂停引用。请到“待确认”核对，也可以在这里修改。'
        if r.origin == 'approval' and r.state == 'pending' and keep_style(r.evidence):
            evidence += '\n根据上一轮的临时要求提出，确认后才会长期使用。'
        if r.origin == 'tone' and r.state == 'pending':
            evidence += '\n这句也可能是在开玩笑。确认后才会作为偏好使用，随口说的可以忽略。'
        if r.origin == 'answer' and r.state == 'pending':
            evidence += '\n你的回答　' + r.evidence + '\n请核对下方的完整说法，确认后才会用于回忆。'
        if r.origin == 'reference' and r.state == 'pending':
            source = next((event.text for event in self.records if event.uid == r.reference), '')
            evidence = ('\n前一句　' + source if source else '') + '\n原话　' + r.evidence
            evidence += '\n作品名取自前一句，请核对或修改后再确认。'
        self.detail.setText(meta + evidence + ('\n' + base if r.kind == 'habit' else ''))
        self.editor.setPlainText(r.text if r.kind != 'habit' else '')
        self.editor.setReadOnly(r.state == 'replaced')
        scope, name = split_key(r.key)
        if scope == UNASSIGNED and r.kind == 'habit':
            self.detail.setText(self.detail.text() + '\n原话限定了场合。请选择适用范围，或忽略这条建议。')
        self.scope.setCurrentIndex(self.scope.findData(scope) if r.kind == 'habit' else 0)
        self.scope.setEnabled(r.state != 'replaced' and r.origin != 'reset')
        self.habit.setCurrentIndex(self.habit.findData(name))
        self.habit.setEnabled(r.state == 'pending')
        self.effect.setCurrentIndex(0 if r.enabled else 1)
        self.effect.setEnabled(r.state != 'replaced')
        self.apply_button.setText({'pending': '确认采用', 'active': '保存修改', 'replaced': '恢复这条'}[r.state])
        self.remove.setText('忽略' if r.state == 'pending' else '删除')
        self.scope_changed(self.scope.currentIndex())
        if r.targets:
            choose = r.origin == 'choose_event'
            if move:
                one = len(r.targets.split()) == 1
                note = ('核对前暂停引用原约定。' if one else '原约定都还在。请先选要改期的那一场。')
                self.detail.setText(f'你说过　{r.evidence}\n{note}这里只更新记忆。')
                self.original.setAccessibleName('要改期的原约定')
                self.original.setPlaceholderText('选择要改期的那一场')
                self.editor.setAccessibleName('改期后的约定')
                self.remove.setText('保留原约定')
            elif choose:
                label = record_label(r, short=True)
                self.detail.setText(f'你说过　{r.text}\n有几次{label}很相似，尚未撤下任何一条。请选中要撤下的那次，或全部保留。')
                self.original.setAccessibleName('选择要撤下的' + label)
                self.original.setPlaceholderText('选择要撤下的那次' + label)
                self.editor.setAccessibleName('选中的原' + label)
                self.editor.setPlaceholderText('选择后可在这里查看原话。')
                self.remove.setText('全部保留')
            else:
                self.detail.setText(meta + '\n更正时的原话　' + r.evidence)
            self.original.blockSignals(True)
            self.original.clear()
            targets = r.targets.split()
            for row in self.records:
                if (row.state == 'active' and row.version in targets
                        and not (choose and row.version in self.paused_records)):
                    stamp = row.first_recorded[:16].replace('T', ' ') if choose else row.first_recorded[:10]
                    day = plan_date(row)
                    if day:
                        stamp = '约在 ' + day + '　记录于 ' + stamp
                    self.original.addItem(stamp + '　' + row.text, row.version)
            index = 0 if len(targets) == self.original.count() == 1 else -1
            self.original.setCurrentIndex(index)
            self.original.blockSignals(False)
            self.select_original(index)
            if self.original.count() < len(targets):
                self.detail.setText(self.detail.text() + '\n部分原记录已变化。只能选择仍有效的记录，也可以忽略这条建议。')
        self.original_values = self.edit_values()
        self.update_affected()

    def show_scope_change(self, row):
        self.original_row.hide()
        self.revision_label.hide()
        self.habit_row.hide()
        self.detail.setToolTip('')
        source = scope_source(self.records, row)
        current = replacement_for(self.records, row)
        if source:
            old_scope = split_key(source.key)[0]
            before = SCOPES.get(old_scope, '场合待确认' if old_scope == UNASSIGNED else '平时聊天')
            after = SCOPES[split_key(row.key)[0]]
            note = ('确认前沿用原设置。更改后原场合跟随其他个人设置和基础习惯。'
                    if source.state == 'active' else '原建议尚未采用。确认后只在新场合生效。')
            self.detail.setText(f'原反馈　{source.evidence}\n补充　{row.evidence}\n'
                                f'适用场合　{before} → {after}\n{habit_label(row.key, row.enabled)}\n{note}')
        else:
            self.detail.setText('原习惯已变化，请忽略这条建议。')
        if current:
            same = current.enabled == row.enabled and current.origin != 'reset'
            action = '新场合已有相同设置，保留原有次数' if same else '确认后将替换新场合的记录'
            self.affected.setText(f'{action}\n{_title(current)}')
            self.affected.show()
        self.apply_button.setEnabled(bool(source))
        self.apply_button.setText('确认更改场合')
        self.remove.setText('保留原记录' if source else '忽略')
        self.original_values = self.edit_values()

    def edit_values(self):
        return (self.editor.toPlainText(), self.original.currentData(), self.scope.currentIndex(),
                self.habit.currentIndex(), self.effect.currentIndex())

    def select_original(self, index):
        r = self.selected()
        if not r or not r.targets:
            return
        chosen = self.original.currentData()
        source = next((row for row in self.records if row.version == chosen), None)
        if r.origin == 'reschedule':
            self.editor.setPlainText('　'.join(filter(None, [plan_date(r), r.text])))
            self.editor.setReadOnly(True)
            self.original.setToolTip(source.text if source else '')
            self.apply_button.setEnabled(bool(source))
            self.apply_button.setText('确认改期' if source else '先选原约定')
            return
        if r.origin == 'choose_event':
            self.editor.setPlainText(source.text if source else '')
            self.editor.setReadOnly(True)
            self.original.setToolTip(source.text if source else '')
            self.apply_button.setEnabled(bool(source))
            self.apply_button.setText('撤下这次' + record_label(r, short=True) if source else '先选原记录')
            return
        if r.kind == 'preference':
            value = r.text if source else ''
        else:
            fix = event_correction(r.evidence)
            value = corrected_text(source, fix) if source and fix else ''
        self.editor.setPlainText(value)
        self.editor.setReadOnly(not value)
        self.original.setToolTip(source.text if source else '')
        self.apply_button.setEnabled(bool(value))
        self.apply_button.setText('确认更正' if value else '先选原记录')

    def scope_changed(self, index):
        r = self.selected()
        needs_scope = bool(r and r.kind == 'habit' and index < 0)
        self.apply_button.setEnabled(not needs_scope)
        if r and r.state == 'pending':
            self.apply_button.setText('先选场合' if needs_scope else '确认采用')
        scoped = self.scope.currentData()
        self.effect.setItemText(1, '放宽' if scoped and self.habit.currentData() == 'brief' else '取消')
        for i in range(self.habit.count()):
            self.habit.setItemText(i, habit_label(scoped_key(scoped, self.habit.itemData(i))).split(' · ')[-1])
        self.update_affected()

    def edited_record(self, row):
        if row.state == 'replaced' or row.origin == 'reschedule':
            return None
        if row.kind != 'habit':
            return personal_record(row.kind, self.editor.toPlainText())
        if self.scope.currentIndex() < 0 or self.habit.currentIndex() < 0:
            raise ValueError('请先选择适用场合。')
        key = scoped_key(self.scope.currentData(), self.habit.currentData())
        return habit_record(key, self.effect.currentIndex() == 0)

    def update_affected(self, *_):
        self.affected.clear()
        self.affected.hide()
        row = self.selected()
        if not row or row.targets:
            return
        try:
            edited = self.edited_record(row)
        except ValueError:
            return
        current = replacement_for(self.records, row, edited)
        if current is None:
            return
        candidate = edited or row
        same = (current.subject == candidate.subject and current.enabled == candidate.enabled
                and (candidate.kind == 'habit' or candidate.text == current.text)
                and (current.origin == 'reset') == (row.origin == 'reset'))
        action = '当前已有相同记录' if same else '确认后将替换当前记录'
        when = current.changed[:16].replace('T', ' ')
        self.affected.setText(f'{action}　{when}\n{_title(current)}')
        self.affected.show()

    def selected(self):
        i = self.items.currentRow()
        return self.rows[i] if 0 <= i < len(self.rows) else None

    def apply(self):
        r = self.selected()
        if not r:
            return
        try:
            if r.origin == 'rescope':
                source = scope_source(self.records, r)
                self.store.change(r, 'accept', reviewed=self.records)
                note = '已更改适用场合。' if self.saved_mode != 'off' else '已更改适用场合，恢复读写后生效。'
                self.removed(note + ('原习惯可在“已替换”中恢复。' if source and source.state == 'active' else ''))
                return
            if r.origin == 'choose_event':
                self.store.change(r, 'retire', target=self.original.currentData())
                self.removed('已撤下选中的' + record_label(r, short=True) + '，其他记录不变。可在“已替换”中恢复。')
                return
            if r.origin == 'dispute':
                self.store.change(r, 'retire')
                self.removed('已撤下原' + record_label(r, short=True) + '，可在“已替换”中恢复。')
                return
            edited = self.edited_record(r)
            action = {'pending': 'accept', 'active': 'edit', 'replaced': 'restore'}[r.state]
            self.store.change(r, action, edited=edited, target=self.original.currentData() if r.targets else '',
                              reviewed=self.records)
        except ValueError as error:
            self.info.setText(str(error))
            return
        except StoreConflict as error:
            # Another pending item may now sort first. Keep the reviewed item
            # and the user's edits only if its own version is still identical.
            draft, _, scope, habit, effect = self.edit_values()
            self.refresh(str(error))
            if r not in self.rows:
                self.items.setCurrentRow(-1)
                return
            self.items.setCurrentRow(self.rows.index(r))
            if r.origin == 'rescope':
                self.show_scope_change(r)
                return
            if r.kind == 'habit':
                self.scope.setCurrentIndex(scope)
                self.habit.setCurrentIndex(habit)
                self.effect.setCurrentIndex(effect)
            elif r.state != 'replaced':
                self.editor.setPlainText(draft)
            self.update_affected()
            return
        except StoreError as error:
            self.refresh(str(error))
            if r not in self.rows:
                self.items.setCurrentRow(-1)
            return
        if r.origin == 'reschedule':
            self.removed('已更新约定的时间。可以在“已替换”中恢复原约定。')
            return
        self.refresh('已更新本机记录。' if self.saved_mode != 'off' else '已保存，恢复读写后生效。')

    def delete(self):
        r = self.selected()
        if not r:
            return
        if r.state != 'pending' and QMessageBox.question(
                self, '删除记录', '删除这一条记录？已替换的旧记录不会自动恢复。', QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.store.change(r, 'delete')
            if r.origin == 'rescope':
                self.refresh('已保留原记录，适用场合没有改变。')
            elif r.origin == 'reschedule':
                self.refresh('已保留原约定。')
            elif r.origin == 'choose_event':
                self.refresh('已保留全部原' + record_label(r, short=True) + '。')
            elif r.origin == 'dispute':
                self.refresh('已保留原' + record_label(r, short=True) + '。')
            elif r.state == 'pending':
                self.refresh('已忽略。')
            else:
                self.removed('已删除。旧对话仍可见，后续不会再发送。')
        except StoreError as error:
            self.refresh(str(error))

    def clear_book(self):
        index = self.tabs.currentIndex()
        if not 0 <= index < 2:
            return
        if QMessageBox.question(self, '清空' + _TABS[index], '清空全部' + _TABS[index] +
                '，包括此类待确认和已替换的记录？手写资料、基础版和另一类记录都会保留。',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.store.clear(_BOOKS[index])
            self.removed('已清空' + _TABS[index] + '。旧对话仍可见，后续不会再发送。')
        except StoreError as error:
            self.refresh(str(error))

    def choose_baseline(self):
        dialog = BaselineDraftDialog(self.records, self)
        if dialog.exec() == QDialog.Accepted and dialog.candidate:
            self.open_edition(dialog.candidate)
        dialog.deleteLater()

    def edition_changed(self):
        self.edition_updated = True
        self.title.setText('作者私有库   ·   基础版 v' + str(baseline()['version']))
        self.refresh('已采用本地基础版。可开始新对话体验这次调整。')

    def open_edition(self, candidate=None):
        from app.ui.ai_edition import EditionDialog
        try:
            dialog = EditionDialog(self, candidate=candidate)
            dialog.exec()
            if dialog.updated:
                self.edition_changed()
            dialog.deleteLater()
        except (ValueError, StoreError, OSError):
            self.info.setText('暂时无法读取基础版或本地文稿，原文件未更改。')

    def review_references(self):
        refs = self.references
        if refs is None:
            return
        # Resolve pointers against live rows so that a deletion or correction
        # never leaves a copy of old private text in this preview.
        memory, notes = {}, {}
        try:
            if refs.memories and self.store:
                memory = {(r.uid, r.changed): r.text for r in self.store.records() if r.state == 'active'}
            if refs.author_notes and self.author:
                from app.ai_author import AuthorLibrary
                notes = {(n.uid, n.changed): n.title for n in AuthorLibrary().notes() if n.enabled}
        except StoreError as error:
            self.info.setText(str(error))
            return
        unavailable = '条目已变更或移除'
        lines = ['公共资料', '基础身份与人物关系', *refs.knowledge]
        if refs.edition:
            lines.extend(['', '作者定稿', *refs.edition_labels()])
        if refs.outlook:
            lines.extend(['', '人物偏好', refs.outlook])
        if refs.author_notes:
            lines.extend(['', '作者试用条目', *(notes.get(item, unavailable) for item in refs.author_notes)])
        lines.extend(['', '交流习惯', *refs.habit_lines()])
        lines.extend(['', '偏好与共同经历'])
        if refs.address_info:
            lines.append(refs.address_info)
        lines.extend([memory.get(item, unavailable) for item in refs.memories] or ['本轮没有取用长期记录'])
        lines.extend(['', f'另附手写记忆 {refs.hand_lines} 行。' +
                      ('还补充了窗口里的一段较早问答。' if refs.earlier else '')])
        if refs.earlier_search:
            lines.append('按你的提问回看了本窗口较早的一条查询简答，没有重新联网。')
        if refs.skipped_private:
            lines.append(omission_summary(refs.skipped_private))
        panel = QDialog(self)
        panel.setWindowTitle('八千代 · 上轮参考')
        panel.resize(530, 480)
        layout = QVBoxLayout(panel)
        layout.addWidget(_label(refs.omission_note() or '这里列出上一轮普通聊天选取的资料和习惯。实际回复还受当前消息、'
                                '近期对话、私人设定和所选模型影响。'))
        reader = QPlainTextEdit(readOnly=True)
        reader.setPlainText('\n'.join(lines))
        layout.addWidget(reader)
        available = [item for item in refs.author_notes if item in notes]
        if available:
            actions = QHBoxLayout()
            selected = QComboBox()
            selected.setAccessibleName('上轮参考的试用条目')
            selected.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            for item in available:
                selected.addItem(notes[item])
            actions.addWidget(selected, 1)
            inspect = QPushButton('查看试用条目')
            inspect.clicked.connect(panel.accept)
            actions.addWidget(inspect)
            layout.addLayout(actions)
        close = QPushButton('完成')
        close.clicked.connect(panel.reject)
        layout.addWidget(close)
        if panel.exec() == QDialog.Accepted and available:
            self.open_library(reference=available[selected.currentIndex()])
        panel.deleteLater()

    def inspect_memory(self, *, question=''):
        from app.ui.ai_memory_preview import MemoryPreviewDialog
        try:
            self.store = self.store or MemoryStore()
            records = self.store.records()
        except StoreError as error:
            self.info.setText(str(error))
            return
        panel = MemoryPreviewDialog(self, records, question=question, paused=self.saved_mode == 'off')
        try:
            if panel.exec() == QDialog.Accepted and panel.target:
                self.focus_memory(panel.target)
        finally:
            panel.deleteLater()

    def focus_memory(self, pointer):
        """Resolve the exact version again before offering to edit a private record."""
        if (self.selected() and self.edit_values() != self.original_values and QMessageBox.question(
                self, '尚未保存', '放弃当前修改并定位到试查的记录？',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes):
            return
        try:
            self.records = self.store.records()
        except StoreError as error:
            self.info.setText(str(error))
            return
        self.query.blockSignals(True)
        self.query.clear()
        self.query.blockSignals(False)
        self.tabs.blockSignals(True)
        self.tabs.setCurrentIndex(0)
        self.tabs.blockSignals(False)
        self.show_records('已定位到原记录。修改后点“保存修改”才会生效。')
        index = next((i for i, r in enumerate(self.rows) if (r.uid, r.changed) == pointer), -1)
        self.items.setCurrentRow(index)
        if index < 0:
            self.detail.setText('这条记录已经更改或移除。')
            self.info.setText('请重新试查。')

    def open_library(self, *, reference=None):
        from app.ui.ai_author import AuthorDialog
        try:
            dialog = AuthorDialog(self)
            try:
                if reference:
                    dialog.focus_trial(reference)
                result = dialog.exec()
                if dialog.edition_updated:
                    self.edition_changed()
                if result == QDialog.Accepted and dialog.memory_question:
                    self.inspect_memory(question=dialog.memory_question)
            finally:
                dialog.deleteLater()
        except StoreError as error:
            self.info.setText(str(error))
