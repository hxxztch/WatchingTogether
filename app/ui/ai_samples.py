"""Private reviews of real replies and author trials. Only a question can be reused."""
from collections import Counter
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)

from app.ai_author import (AuthorLibrary, COMPARISON_KINDS, ConversationSample, NOTE_KINDS, SAMPLE_FOCUS, SAMPLE_KINDS,
                           TRIAL_INPUTS, trial_order)
from app.ai_dialogue_examples import load_dialogue_examples
from app.ai_edition import Preview, base_signature
from app.ai_memory_store import StoreError
from app.ai_overlap import OVERLAP_LENGTH, WHOLE_LINE
from app.ai_providers import PROVIDERS
from app.ai_review_patterns import FEATURES, dialogue_overlaps, review_features
from app.ai_tuning import latest_pair as latest_pair, provider_reviews, review_evidence
from app.ai_voice import habit_label

_PROFILES = {code: item[0] for code, item in PROVIDERS.items()}
_SOURCES = {'chat': '日常聊天', 'base': '基础版单次试聊', 'trial': '双版本试聊', 'archive': '历史试读'}


def _label(text=''):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.PlainText)
    return label


def _options(name, items):
    combo = QComboBox()
    combo.setAccessibleName(name)
    for code, text in items.items():
        combo.addItem(text, code)
    return combo


class ProviderReviewDialog(QDialog):
    """Read two saved replies side by side. Neither side generates a new answer."""
    def __init__(self, parent, library, original, others):
        super().__init__(parent)
        self.library, self.original, self.others = library, original, others
        self.setWindowTitle('八千代 · 同题回复对照')
        self.resize(830, 510)
        layout = QVBoxLayout(self)
        self.notice = _label('只读本机评价。两边的前文、设定和实际模型可能不同。')
        layout.addWidget(self.notice)
        self.question = self.reader('共同提问')
        self.question.setPlainText(original.question.strip())
        self.question.setMaximumHeight(76)
        layout.addWidget(self.question)
        headings = QHBoxLayout()
        headings.addWidget(_label(self.heading(original)), 1)
        self.picker = QComboBox()
        self.picker.setAccessibleName('选择另一个接口的同题评价')
        for i, sample in enumerate(others, 1):
            self.picker.addItem(f'{i}. ' + self.heading(sample))
        headings.addWidget(self.picker, 1)
        layout.addLayout(headings)
        body = QHBoxLayout()
        self.views = [self.reader('左侧评价中的回复'), self.reader('右侧评价中的回复')]
        for view in self.views:
            body.addWidget(view, 1)
        layout.addLayout(body, 1)
        actions = QHBoxLayout()
        self.reveal = QCheckBox('显示原评分、评语和改写')
        actions.addWidget(self.reveal)
        actions.addStretch()
        close = QPushButton('关闭')
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        layout.addLayout(actions)
        self.picker.currentIndexChanged.connect(self.refresh)
        self.reveal.toggled.connect(self.refresh)
        self.refresh()

    @staticmethod
    def reader(name):
        view = QPlainTextEdit()
        view.setAccessibleName(name)
        view.setReadOnly(True)
        view.setTabChangesFocus(True)
        return view

    @staticmethod
    def heading(sample):
        kind = f'试聊第 {sample.turn} 轮' if sample.comparison else _SOURCES[sample.source]
        if sample.base_version:
            kind += ' · ' + sample.base_version[:8]
        elif sample.retry:
            kind = '日常 · 纠正前后'
        return ' · '.join((_PROFILES[sample.provider], kind, sample.created[:16].replace('T', ' ')))

    def refresh(self, *_):
        pair = [self.original, self.others[self.picker.currentIndex()]]
        try:
            if pair[0].same_question_key != pair[1].same_question_key:
                raise StoreError('两条评价对应的提问或情境不同，请重新选择。')
            if self.library.saved_samples([s.uid for s in pair]) != pair:
                raise StoreError('这条评价已改变，请重新打开后再试。')
        except StoreError as exc:
            self.notice.setText(str(exc))
            self.question.clear()
            for view in self.views:
                view.clear()
            self.picker.setEnabled(False)
            self.reveal.setEnabled(False)
            return
        if self.original.scenario_id:
            same = ((pair[0].current_setting, pair[0].candidate_setting)
                    == (pair[1].current_setting, pair[1].candidate_setting))
            self.notice.setText('两边用的是同一份手写前文和追问。' +
                                ('两版公开设定也相同。' if same else '公开设定有变化。') + '实际模型可能不同。')
        for view, sample in zip(self.views, pair):
            text = sample.answer
            if sample.comparison:
                text = '当时的当前版\n' + text + '\n\n当时的候选版\n' + sample.alternative
            elif sample.retry:
                text = '原回复\n' + text + '\n\n纠正后的重答\n' + sample.retry
            if self.reveal.isChecked():
                kinds = COMPARISON_KINDS if sample.comparison else SAMPLE_KINDS
                verdict = kinds[sample.kind]
                if sample.retry:
                    verdict = '原回复 ' + verdict + '　重答 ' + kinds[sample.retry_kind]
                text += '\n\n' + SAMPLE_FOCUS[sample.focus] + ' · ' + verdict
                if sample.comment:
                    text += '\n' + sample.comment
                if sample.rewrite:
                    text += '\n\n我的改写\n' + sample.rewrite
            view.setPlainText(text)


class SampleDialog(QDialog):
    def __init__(self, parent, pair=None, *, draft=None, editing=False, comparison='', browse=False,
                 presented_first='', turns=(), chat_provider='', retry_feedback=''):
        super().__init__(parent)
        self.library = AuthorLibrary()
        self.turns = tuple(turns)
        if self.turns:
            if pair or draft or editing or comparison or browse or presented_first:
                raise ValueError('日常对话和试聊评价须分开。')
            self.turn_index = 0
            self._edits = {}
            pair = self.turns[0].question, self.turns[0].answer
        self.selected_question = ''
        self.note_review = None
        self.memory_review = None
        self.original = draft if editing else None
        self.draft = ConversationSample(*pair) if pair else draft
        self.creating = self.draft is not None
        self.provider_code = chat_provider if self.turns else self.draft.provider if self.creating else ''
        self.comparison = comparison
        self.browse = browse
        comparing = self.creating and bool(self.draft.comparison)
        archived = self.creating and bool(self.draft.archive_ref)
        retry = self.creating and bool(self.draft.retry)
        self.retry_feedback = retry_feedback if retry and not editing else ''
        self.masked = bool(comparing and self.draft.blind_first and not editing)
        self.presented_first = presented_first if comparing else ''
        title = '评价本次对话' if self.turns else '评价这一轮试聊' if comparing else '评价上一轮'
        if self.creating and self.draft.base_version:
            title = '评价基础版单次试聊'
        if archived:
            title = '评价旧回答'
        if retry:
            title = '对照纠正前后'
        if len(self.turns) == 1:
            title = f'评价第 {self.turns[0].number} 轮对话'
        self.setWindowTitle('八千代 · ' + (title if self.creating else '私人对话评价'))
        self.resize(624 if self.creating and not (comparing or retry) else 860, 640)
        self.setStyleSheet('QPlainTextEdit { background: #fff; border: 1px solid #e3d9cf;'
                           'border-radius: 7px; padding: 5px; }'
                           'QPlainTextEdit:focus { border-color: #c78258; }'
                           'QPushButton:disabled { color: #948880; background: #f3efeb; }')
        layout = QVBoxLayout(self)
        if self.creating:
            info = '只保存你在这里确认的片段。'
            if self.draft.base_version:
                info = '基础版 ' + self.draft.base_version[:8] + '，只保存这次单独试聊的片段。'
            if retry:
                info = '分别评价原回复和重答。只保存下方内容，纠正的话可手动带入。\n'
            if comparing:
                basis = TRIAL_INPUTS.get(self.draft.inputs, '两边提问相同，未记录输入差异。')
                info = f'第 {self.draft.turn} 轮。' + basis + '只保留下面这一轮。'
                if self.draft.scenario_id:
                    info += '保留情境编号，不复制前文。改写提问会移除关联。'
                elif self.draft.common_turns:
                    info += f'开头共用的 {self.draft.common_turns} 轮只记轮数。'
                if self.draft.current_setting:
                    info += '另存两边的公开设定标记，供定稿时核对。'
                if self.masked:
                    info += '保存后揭晓 A、B 的版本。'
            info += '可先删去私人信息。评价只保存在作者库，不会自动改变人物或公开给其他用户。'
            if archived:
                info = ('保存下方原题、原回答、出处标记及你的评价。前文仍留在原件里。'
                        '可以在改写栏写下你希望她怎么说。仅供本机整理，不计入当前版本评测。')
            if len(self.turns) > 1:
                info = ('只保存选中的一轮，可先删改内容。其他轮的修改会在关闭时清空。\n'
                        '评价只存入本机作者库，不会自动改变八千代或公开给其他用户。')
        elif browse:
            info = '按回复特点找句子，按交流习惯看评语。只有你选定的习惯会写入候选。'
        else:
            info = '只把选中的问题填进输入框，发送前还能修改。原回复和评价留在本机。'
        layout.addWidget(_label(info))
        if self.creating and self.provider_code in _PROFILES:
            self.keep_provider = QCheckBox('保留接口类别 · ' + _PROFILES[self.provider_code])
            self.keep_provider.setChecked(True)
            self.keep_provider.setToolTip('只保存接口类别，方便以后对照相同问题。不会保存地址、模型名称或密钥。'
                                          '去掉类别后无法补填。')
            layout.addWidget(self.keep_provider)
        if self.turns:
            self.turn_picker = QComboBox()
            self.turn_picker.setAccessibleName('选择本次聊天要评价的问答')
            self.turn_picker.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.turn_picker.setMinimumContentsLength(14)
            for turn in self.turns:
                preview = ' '.join(turn.question.split())
                tag = ' · 可带入反馈' if turn.feedback else ''
                excerpt = preview[:20] + ('…' if len(preview) > 20 else '')
                self.turn_picker.addItem(f'第 {turn.number} 轮{tag}　{excerpt}')
            layout.addWidget(self.turn_picker)
            self.turn_picker.setVisible(len(self.turns) > 1)
            self.turn_picker.currentIndexChanged.connect(self.switch_turn)
        if not self.creating:
            self.setup_filters(layout)
        body = QHBoxLayout()
        if not self.creating:
            self.items = QListWidget()
            self.items.setAccessibleName('本机对话评价')
            self.items.setMinimumWidth(196)
            self.items.setMaximumWidth(250)
            self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.items.setTextElideMode(Qt.ElideRight)
            self.items.setStyleSheet('QListWidget::item { padding: 6px; }')
            self.items.currentRowChanged.connect(self.select)
            body.addWidget(self.items)
        detail = QVBoxLayout()
        controls = QHBoxLayout()
        self.focus = _options('评价方面', SAMPLE_FOCUS)
        self.rating = _options('评价结果', {})
        self.rating_label = QLabel('评价')
        self.retry_label = QLabel('重答')
        self.retry_rating = _options('重答的评价结果', SAMPLE_KINDS)
        for label, field in ((QLabel('关注'), self.focus), (self.rating_label, self.rating),
                             (self.retry_label, self.retry_rating)):
            field.setEnabled(self.creating)
            controls.addWidget(label)
            controls.addWidget(field, 1)
        detail.addLayout(controls)
        self.question, self.answer, self.alternative, self.comment = (QPlainTextEdit() for _ in range(4))
        hint = '试调习惯时只参考这栏的评语。两次评分和个人改写仅供回看。' if retry else '哪里像她，或者你希望她怎样接这句话？'
        self.comment.setPlaceholderText(hint if self.creating else '没有补充评价')
        self.question_caption = QLabel('我的话')
        detail.addWidget(self.question_caption)
        detail.addWidget(self.question, 2)
        self.question.setAccessibleName('我的话')
        self.answers = QHBoxLayout()
        self.first_caption = QLabel()
        self.other_caption = QLabel('候选版的回复')
        for caption, editor in ((self.first_caption, self.answer), (self.other_caption, self.alternative)):
            column = QVBoxLayout()
            column.addWidget(caption)
            column.addWidget(editor)
            self.answers.addLayout(column, 1)
        detail.addLayout(self.answers, 3)
        self.alternative.setAccessibleName('候选版的回复')
        rewrite_head = QHBoxLayout()
        self.rewrite_label = QLabel('我心里的八千代会怎么回（可选）')
        self.rewrite_label.setStyleSheet('font-weight: 600; color: #784c2b;')
        rewrite_head.addWidget(self.rewrite_label)
        rewrite_head.addStretch()
        self.copy_reply = QPushButton('从原回复改写')
        self.copy_reply.setToolTip('在下面另起一份。上方回复保持原样。')
        self.copy_reply.clicked.connect(self.start_rewrite)
        rewrite_head.addWidget(self.copy_reply)
        detail.addLayout(rewrite_head)
        self.rewrite = QPlainTextEdit()
        self.rewrite.setAccessibleName('我的改写，仅在作者库内对照')
        self.rewrite.setPlaceholderText('可以只写一句。改写留在本机，不会发给模型或进入公开文稿。')
        detail.addWidget(self.rewrite, 2)
        self.rewrite.textChanged.connect(self.update_rewrite)
        self.answer.textChanged.connect(self.update_rewrite)
        comment_head = QHBoxLayout()
        self.comment_label = QLabel()
        comment_head.addWidget(self.comment_label)
        comment_head.addStretch()
        if self.turns or self.retry_feedback:
            self.use_feedback = QPushButton('带入重答前的反馈' if retry else '带入下一句反馈')
            self.use_feedback.setToolTip('只填入识别到的反馈片段，可删改。已有评语时不会覆盖。')
            self.use_feedback.clicked.connect(self.fill_feedback)
            self.comment.textChanged.connect(self.update_feedback)
            comment_head.addWidget(self.use_feedback)
        detail.addLayout(comment_head)
        detail.addWidget(self.comment, 2)
        for field in (self.question, self.answer, self.alternative, self.comment, self.rewrite):
            field.setReadOnly(not self.creating or archived and field in (self.question, self.answer))
            field.setTabChangesFocus(True)
        body.addLayout(detail, 1)
        layout.addLayout(body, 1)
        self.status = _label()
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        if not self.creating:
            self.remove_button = QPushButton('删除这条评价')
            self.remove_button.clicked.connect(self.remove)
            actions.addWidget(self.remove_button)
            self.edit_button = QPushButton('修改评价')
            self.edit_button.clicked.connect(self.edit)
            actions.addWidget(self.edit_button)
            if browse:
                self.scene = QPushButton('查看情境')
                self.scene.clicked.connect(self.view_scenario)
                actions.addWidget(self.scene)
                self.compare = QPushButton('并排看同题')
                self.compare.clicked.connect(self.compare_answers)
                actions.addWidget(self.compare)
                self.pace = QPushButton('试读节奏')
                self.pace.clicked.connect(self.read_pace)
                actions.addWidget(self.pace)
                self.follow = QPushButton('试调习惯')
                self.follow.clicked.connect(self.follow_up)
                actions.addWidget(self.follow)
        actions.addStretch()
        cancel = QPushButton('取消' if self.creating else '关闭')
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        self.submit = QPushButton(('保存修改' if editing else '保存到作者资料库') if self.creating else '仅填入提问')
        self.submit.setVisible(not browse)
        self.submit.setObjectName('primary')
        self.submit.clicked.connect(self.apply)
        actions.addWidget(self.submit)
        layout.addLayout(actions)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        if self.creating:
            self.show_sample(self.draft)
            self.update_feedback()
            self.comment.setFocus()
        else:
            self.populate()

    def update_rewrite(self):
        self.copy_reply.setEnabled(bool(self.answer.toPlainText().strip()) and not self.rewrite.toPlainText())

    def start_rewrite(self):
        if self.creating and self.draft and not self.draft.comparison and not self.rewrite.toPlainText():
            self.rewrite.setPlainText(self.answer.toPlainText())
            self.rewrite.setFocus()

    def update_feedback(self):
        if self.turns or self.retry_feedback:
            available = bool(self.retry_feedback or self.turns[self.turn_index].feedback)
            self.use_feedback.setVisible(available)
            self.use_feedback.setEnabled(available and not self.comment.toPlainText())

    def fill_feedback(self):
        if (self.turns or self.retry_feedback) and not self.comment.toPlainText():
            self.comment.setPlainText(self.retry_feedback or self.turns[self.turn_index].feedback)
            self.comment.setFocus()

    def switch_turn(self, index):
        if not 0 <= index < len(self.turns) or index == self.turn_index:
            return
        self._edits[self.turn_index] = self.edited_sample()
        self.turn_index = index
        turn = self.turns[index]
        self.draft = self._edits.get(index) or ConversationSample(turn.question, turn.answer)
        self.show_sample(self.draft)
        self.update_feedback()

    def done(self, result):
        single = self.draft and (self.draft.base_version or self.draft.retry or self.draft.archive_ref) and self.original is None
        if self.turns:
            self.turns = ()
            self._edits.clear()
            self.draft = None
            self.turn_picker.clear()
        if single:
            self.draft = None
            self.retry_feedback = ''
        if self.creating and self.draft is None:
            for editor in (self.question, self.answer, self.alternative, self.comment, self.rewrite):
                editor.clear()
        super().done(result)

    def setup_filters(self, layout):
        filters = QHBoxLayout()
        sources = {'all': '全部来源', **_SOURCES, 'released': '基础版 · 当前定稿'}
        sources.update(retry='日常 · 纠正前后', improved='日常 · 重答后更像她', still_miss='日常 · 两次都偏离')
        if self.comparison:
            sources['same'] = '本组版本与模型'
            sources['same_setting'] = '本组 · 同前文且输入不同'
            sources['same_blind'] = '本组 · 盲评'
            sources['same_blind_setting'] = '本组 · 同前文且输入不同的盲评'
            sources['same_common_setting'] = '本组 · 共用开头，只有设定不同'
        sources['blind'] = '试聊 · 盲评'
        sources['common'] = '试聊 · 共用开头'
        sources['scenario'] = '试聊 · 已存情境'
        sources.update(setting='试聊 · 同前文且输入不同', equal='试聊 · 输入相同', history='试聊 · 前文不同')
        self.source = _options('评价来源', sources)
        self.category = _options('筛选方面', {'': '全部方面', **SAMPLE_FOCUS})
        self.provider_filter = _options('筛选接口类别', {'all': '全部接口', 'cross': '跨接口同题',
                                                        **_PROFILES, '': '未记录接口'})
        self.provider_filter.setToolTip('跨接口同题只列同一来源中，至少两类接口答过的相同问题。'
                                        '基础版单次试聊要求同一版本。情境试聊要求同一份手写前文和追问。')
        self.find = QLineEdit()
        self.find.setPlaceholderText('搜索提问、回复、改写和评价')
        self.find.setClearButtonEnabled(True)
        self.rewritten = QCheckBox('有改写')
        filters.addWidget(self.source)
        filters.addWidget(self.category)
        filters.addWidget(self.provider_filter)
        filters.addWidget(self.find, 1)
        filters.addWidget(self.rewritten)
        layout.addLayout(filters)
        self.summary = _label()
        if self.browse:
            by_habit = QHBoxLayout()
            self.feature = _options('根据回复特点查看已保存的评价', {'': '按回复特点查看', **FEATURES})
            self.feature.setToolTip('只在本机找线索，不打分，不改评语或设定。跳过明确要求详细、查证或引用的提问。\n'
                                    '重复开头在全部已保存评价中，按来源、版本、接口类别和试聊一侧分别统计。\n'
                                    f'选“与小说对白重合”时才核对本机索引，检查连续 {OVERLAP_LENGTH} 字和完整短句。\n'
                                    '选“跨接口同题”时，其他接口的同题回复保留作对照。')
            self.feature.currentIndexChanged.connect(self.filter_rows)
            by_habit.addWidget(self.feature)
            self.habit = QComboBox()
            self.habit.setAccessibleName('按评语中的交流习惯查看')
            self.habit.setToolTip('只整理语气、相处习惯和整体印象里的明确评语。待观察的评价留在原处。'
                                  '不同场合分别列出，同一评价可以涉及多项习惯。')
            self.habit.currentIndexChanged.connect(self.filter_rows)
            by_habit.addWidget(self.habit)
            by_habit.addWidget(self.summary, 1)
            layout.addLayout(by_habit)
        else:
            layout.addWidget(self.summary)
        self.category.currentIndexChanged.connect(self.filter_rows)
        self.provider_filter.currentIndexChanged.connect(self.filter_rows)
        self.source.currentIndexChanged.connect(self.filter_rows)
        self.find.textChanged.connect(self.filter_rows)
        self.rewritten.toggled.connect(self.filter_rows)

    def populate(self, selected=''):
        self.all_rows = self.library.samples()
        self.released = ''
        if any(r.base_version for r in self.all_rows):
            try:
                self.released = base_signature(Preview.current())
            except (ValueError, StoreError):
                # An unreadable public file must not prevent access to private reviews.
                pass
        if self.browse:
            self.evidence = review_evidence(self.all_rows)
            self.features = review_features(self.all_rows)
            self.dialogue_checked = False
        self.filter_rows()
        for i, sample in enumerate(self.rows):
            if sample.uid == selected:
                self.items.setCurrentRow(i)
                break

    def filter_habit(self, rows):
        # Keep the selected habit visible even if another filter temporarily hides its reviews.
        key = self.habit.currentData() or ''
        options = []
        for habit, entries in self.evidence.items():
            hits = provider_reviews([s for s in rows if s.uid in entries], self.provider_filter.currentData())
            if not hits and habit != key:
                continue
            questions = len({s.question.strip() for s in hits})
            conflict = len({entries[s.uid] for s in hits}) > 1
            mark = ' · 有分歧' if conflict else ''
            options.append((-questions, -len(hits), habit_label(habit) + f' · {len(hits)} 条' + mark, habit))
        self.habit.blockSignals(True)
        self.habit.clear()
        self.habit.addItem('按习惯查看评语' if self.evidence else '暂无可归类的习惯评语', '')
        for _, _, title, habit in sorted(options):
            self.habit.addItem(title, habit)
        self.habit.setCurrentIndex(max(0, self.habit.findData(key)))
        self.habit.setEnabled(self.habit.count() > 1)
        self.habit.blockSignals(False)
        return self.evidence.get(self.habit.currentData(), {})

    def filter_rows(self, *_):
        self.items.clear()
        source = self.source.currentData()
        category = self.category.currentData()
        query = self.find.text().strip().casefold()
        selected = []
        for sample in self.all_rows:
            if ((source in _SOURCES and sample.source != source)
                    or (source == 'retry' and not sample.retry)
                    or (source == 'improved' and (sample.kind, sample.retry_kind) != ('miss', 'like'))
                    or (source == 'still_miss' and (sample.kind, sample.retry_kind) != ('miss', 'miss'))
                    or (source == 'released' and (not self.released or sample.base_version != self.released))
                    or (source.startswith('same') and self.comparison != sample.comparison)
                    or (source.endswith('_setting') and sample.inputs != 'setting')
                    or ('blind' in source and not sample.blind_first)
                    or ('common' in source and not sample.common_turns)
                    or (source == 'scenario' and not sample.scenario_id)
                    or (source in TRIAL_INPUTS and source != sample.inputs)
                    or (self.rewritten.isChecked() and not sample.rewrite)
                    or (category and sample.focus != category)):
                continue
            if query and not any(query in t.casefold() for t in (sample.question, sample.answer, sample.retry,
                                                                  sample.alternative, sample.comment, sample.rewrite)):
                continue
            selected.append(sample)
        profile = self.provider_filter.currentData()
        selected = provider_reviews(selected, profile)
        directions = self.filter_habit(selected) if self.browse else {}
        self.rows = provider_reviews([s for s in selected if s.uid in directions], profile) if directions else selected
        feature = self.feature.currentData() if self.browse else ''
        if feature == 'dialogue':
            if not self.dialogue_checked:
                matches = dialogue_overlaps(self.all_rows, load_dialogue_examples()['scenes'])
                self.dialogue_available = matches is not None
                for uid, sides in (matches or {}).items():
                    self.features.setdefault(uid, {})[feature] = sides
                self.dialogue_checked = True
        elif self.browse and self.dialogue_checked:
            for features in self.features.values():
                features.pop('dialogue', None)
            self.dialogue_checked = False
        if feature:
            matched = [s for s in self.rows if feature in self.features.get(s.uid, {})]
            if profile == 'cross':
                keys = {s.same_question_key for s in matched}
                self.rows = [s for s in self.rows if s.same_question_key in keys]
            else:
                self.rows = matched
        counts, transitions = Counter(), Counter()
        for sample in self.rows:
            result = (COMPARISON_KINDS if sample.comparison else SAMPLE_KINDS)[sample.kind]
            if sample.retry:
                transitions[sample.kind, sample.retry_kind] += 1
                result += ' → ' + SAMPLE_KINDS[sample.retry_kind]
            else:
                counts[result] += 1
            mark = ' · 有改写' if sample.rewrite else ''
            direction = '基础版 · ' + sample.base_version[:8] + '\n' if sample.base_version else ''
            source_label = {'base': '基础版', 'trial': '试聊', 'chat': '日常', 'archive': '历史试读'}[sample.source]
            if sample.archive_ref:
                direction = source_label + '\n'
            if directions:
                direction = ('希望这样' if directions[sample.uid] else '可以放宽')
                direction += ' · ' + source_label + '\n'
            if profile == 'cross':
                direction = _PROFILES[sample.provider] + ' · ' + (direction or source_label + '\n')
                if feature:
                    direction = ('匹配' if feature in self.features.get(sample.uid, {}) else '对照') + ' · ' + direction
            excerpt = self.items.fontMetrics().elidedText(' '.join(sample.question.split()), Qt.ElideRight, 201)
            self.items.addItem(direction + result + '  ·  ' + SAMPLE_FOCUS[sample.focus] + mark + '\n' + excerpt)
        if directions:
            questions = len({s.question.strip() for s in self.rows})
            keep = sum(directions[s.uid] for s in self.rows)
            self.summary.setText(f'涉及 {questions} 个问题　希望这样 {keep} 条　可以放宽 {len(self.rows) - keep} 条')
        else:
            self.summary.setText(f'共 {len(self.rows)} 条　' + '　'.join(f'{k} {v}' for k, v in counts.items()))
        if profile == 'cross' and self.rows:
            self.summary.setText(self.summary.text() + '\n同题按来源分组。单次试聊需同一基础版，已存情境需同一段前文。')
        if transitions:
            paired = sum(transitions.values())
            improved = transitions['miss', 'like']
            missed = transitions['miss', 'miss']
            summary = f'\n原回复 → 重答 {paired} 组　偏离 → 像她 {improved}　两次都偏离 {missed}'
            self.summary.setText(self.summary.text() + summary)
        if feature and self.rows:
            self.summary.setText(self.summary.text() + f'\n本机找到 {len(matched)} 条线索，仅供核对。')
            if feature == 'dialogue':
                self.summary.setText(self.summary.text() + f'\n与八千代或辉夜的对白连续重合 {OVERLAP_LENGTH} 字，'
                                     f'或完整重复至少 {WHOLE_LINE} 字的短句。')
        for button in (self.submit, self.remove_button, self.edit_button):
            button.setEnabled(bool(self.rows))
        if self.rows:
            self.items.setCurrentRow(0)
        else:
            self.show_sample(ConversationSample('', ''))
            if source == 'released' and not self.released:
                self.status.setText('暂无可对照的当前定稿。可选择“基础版单次试聊”查看全部版本。')
            elif feature == 'dialogue' and not self.dialogue_available:
                self.status.setText('本机没有可核对的小说对白索引。请在作者资料库检查原件。')
            elif feature:
                self.status.setText('当前范围内没有符合这项特点的回复。可切回“按回复特点查看”取消这项筛选。')
            elif profile == 'cross':
                self.status.setText('当前范围内没有跨接口的同题评价。两条提问需逐字相同，首尾空白除外。')
            else:
                self.status.setText('没有符合筛选条件的评价。' if self.all_rows else '还没有评价。在“交流反馈”里可以选一轮日常对话来评价。')

    def select(self, index):
        if 0 <= index < len(self.rows):
            self.show_sample(self.rows[index])

    def show_sample(self, sample):
        comparing = bool(sample.comparison)
        caption = '当时的提问' if sample.archive_ref else '我的话'
        self.question_caption.setText(caption)
        self.question.setAccessibleName(caption)
        if self.browse and not self.creating:
            self.scene.setText('查看出处' if sample.archive_ref else '查看情境')
            self.scene.setVisible(bool(sample.scenario_id or sample.archive_ref))
            self.compare.setVisible(bool(self.similar_reviews(sample)))
            self.pace.setEnabled(bool(self.rows))
            note = NOTE_KINDS.get(sample.focus)
            action = '新建' + note + '草稿' if note else '试调习惯'
            self.follow.setText('核对记忆' if sample.focus == 'memory' else action)
            self.follow.setEnabled(bool(self.rows))
            self.follow.setToolTip('只带入原问题，按当前成长记录在本机试查。' if sample.focus == 'memory' else '')
        self.rating.clear()
        options = COMPARISON_KINDS if comparing else SAMPLE_KINDS
        answers = {'current': sample.answer, 'candidate': sample.alternative}
        order = sample.blind_first or self.presented_first
        first, second = trial_order(order)
        captions = ('当前版的回复' if comparing else '八千代的回复', '候选版的回复')
        if sample.archive_ref:
            captions = ('当时的回复', '')
        if self.masked:
            options = {first: 'A 更像她', second: 'B 更像她',
                       **{k: v for k, v in options.items() if k not in answers}}
            captions = ('A 的回复', 'B 的回复')
        elif order:
            names = {'current': '当前版', 'candidate': '候选版'}
            captions = (f'A · {names[first]}的回复', f'B · {names[second]}的回复')
        for code, name in options.items():
            self.rating.addItem(name, code)
        self.rating.setCurrentIndex(self.rating.findData(sample.kind))
        retry = bool(sample.retry)
        self.retry_label.setVisible(retry)
        self.retry_rating.setVisible(retry)
        self.retry_rating.setCurrentIndex(self.retry_rating.findData(sample.retry_kind))
        self.rating_label.setText('原回复' if retry else '评价')
        self.rating.setAccessibleName('原回复的评价结果' if retry else '评价结果')
        label = '对原回复的评价' if retry else '我的评价'
        self.comment_label.setText(label + ('（可选）' if self.creating else ''))
        self.comment.setAccessibleName(label)
        if retry:
            captions = ('原回复', '纠正后的重答')
            answers['retry'] = sample.retry
            second = 'retry'
        self.focus.setCurrentIndex(self.focus.findData(sample.focus))
        self.first_caption.setText(captions[0])
        self.other_caption.setText(captions[1])
        self.answer.setAccessibleName(self.first_caption.text())
        self.alternative.setAccessibleName(self.other_caption.text())
        self.other_caption.setVisible(comparing or retry)
        self.alternative.setVisible(comparing or retry)
        self.answers.setStretch(1, 1 if comparing or retry else 0)
        self.question.setPlainText(sample.question)
        self.answer.setPlainText(answers[first])
        self.alternative.setPlainText(answers[second])
        self.rewrite_label.setVisible(self.creating or bool(sample.rewrite))
        self.rewrite_label.setText('我心里的八千代会怎么回（可选）' if self.creating else '我的改写 · 仅供对照')
        self.rewrite.setVisible(self.creating or bool(sample.rewrite))
        self.copy_reply.setVisible(self.creating and not comparing)
        self.rewrite.setPlainText(sample.rewrite)
        self.update_rewrite()
        self.comment.setPlainText(sample.comment)
        meta = sample.created[:16].replace('T', ' ')
        meta += '　·　' + _PROFILES.get(sample.provider, '未记录接口')
        if sample.base_version:
            current = sample.base_version == getattr(self, 'released', '')
            meta += ('　·　当前基础版 ' if current else '　·　基础版单次试聊 ') + sample.base_version[:8]
        if sample.archive_ref:
            meta = sample.created[:16].replace('T', ' ') + '　·　历史试读，不计入当前版本评测。'
        if comparing:
            meta += f'　·　试聊第 {sample.turn} 轮　·　' + ('本组版本与模型' if sample.comparison == self.comparison else '已保存的版本对比')
            if sample.blind_first:
                meta += '　·　盲评'
            if sample.common_turns:
                meta += f'　·　起始共用 {sample.common_turns} 轮'
            if sample.scenario_id:
                meta += '　·　情境 ' + sample.scenario_id[:8]
            if sample.current_setting and not self.masked:
                meta += '\n当时的当前版 ' + sample.current_setting[:8] + '　·　当时的候选版 ' + sample.candidate_setting[:8]
            meta += '\n' + TRIAL_INPUTS.get(sample.inputs, '未记录当时的输入差异。')
        if self.browse and self.feature.currentData():
            key = self.feature.currentData()
            sides = self.features.get(sample.uid, {}).get(key, ())
            if sides:
                names = {'current': '当前版' if comparing else '原回复' if retry else '这条回复',
                         'candidate': '候选版', 'retry': '重答'}
                count = key in ('long', 'several')
                detail = '、'.join(names[k] + (f' {len(answers[k].strip())} 字' if count else '') for k in sides)
                meta += '\n' + FEATURES[key] + ' · ' + detail
            else:
                meta += '\n同题对照 · 这条回复没有匹配所选特点。'
        self.status.setText('' if self.creating else meta)
        if self.browse and sample.focus == 'memory':
            self.status.setText(meta + '　核对时只带入原问题。')

    def view_scenario(self):
        index = self.items.currentRow()
        if index < 0:
            return
        sample = self.rows[index]
        try:
            if sample.archive_ref:
                from app.ai_archive_replies import revisit
                from app.ui.ai_archive_replies import ArchiveContext
                viewer = ArchiveContext(self, revisit(self.library, sample), show_origin=True)
            elif sample.scenario_id:
                from app.ui.ai_scenarios import ScenarioView
                viewer = ScenarioView(self, self.library, sample)
            else:
                return
            try:
                viewer.exec()
            finally:
                viewer.deleteLater()
        except StoreError as exc:
            self.status.setText(str(exc))

    def similar_reviews(self, sample):
        if not sample.provider:
            return []
        return [s for s in self.rows if s.provider and s.provider != sample.provider
                and s.same_question_key == sample.same_question_key]

    def read_pace(self):
        index = self.items.currentRow()
        if not 0 <= index < len(self.rows):
            return
        from app.ui.ai_voice_contrast import PaceDialog
        sample = self.rows[index]
        try:
            self.library.check_sample(sample)
        except StoreError as exc:
            self.status.setText(str(exc))
            return
        except OSError:
            self.status.setText('暂时读不到这条评价。请重新打开后再试。')
            return
        # Keep the displayed A/B order. Don't introduce a version or provider
        # name that isn't already visible in the review.
        first, second = trial_order(sample.blind_first or self.presented_first)
        if sample.retry:
            second = 'retry'
        answers = {'current': sample.answer, 'candidate': sample.alternative, 'retry': sample.retry}
        choices = [(self.first_caption.text(), answers[first], False)]
        if answers[second]:
            choices.append((self.other_caption.text(), answers[second], bool(sample.retry)))
        if sample.rewrite:
            choices.append(('我的改写', sample.rewrite, False))
        hits = self.features.get(sample.uid, {}).get(self.feature.currentData(), ())
        selected = int(second in hits and first not in hits and bool(answers[second]))
        viewer = PaceDialog(self, sample.question, choices, selected=selected)
        try:
            viewer.exec()
        finally:
            viewer.deleteLater()

    def compare_answers(self):
        index = self.items.currentRow()
        if index < 0:
            return
        sample = self.rows[index]
        others = self.similar_reviews(sample)
        if not others:
            return
        dialog = ProviderReviewDialog(self, self.library, sample, others)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def follow_up(self):
        if not self.browse or self.items.currentRow() < 0:
            return
        sample = self.rows[self.items.currentRow()]
        try:
            if sample.focus == 'memory' or sample.focus in NOTE_KINDS:
                self.library.check_sample(sample)
                if sample.focus == 'memory':
                    self.memory_review = sample
                else:
                    self.note_review = sample
                self.accept()
                return
            from app.ui.ai_tuning import HabitTuningDialog
            from app.ai_trial import HabitReviewGroup
            key = self.habit.currentData()
            group = HabitReviewGroup.from_samples(key, self.rows) if key else None
            panel = HabitTuningDialog(self, sample=sample, group=group)
            try:
                saved = panel.exec() == QDialog.Accepted and panel.candidate
                self.populate(sample.uid)
                if saved:
                    stamp = panel.candidate.stem.split('-')[-2]
                    self.status.setText('已另存习惯候选。到“试聊与定稿”选择 %s:%s:%s 的候选。' %
                                        (stamp[:2], stamp[2:4], stamp[4:6]))
            finally:
                panel.deleteLater()
        except (StoreError, ValueError, OSError) as exc:
            self.status.setText('无法核对基础版，请检查本机文件。' if isinstance(exc, OSError) else str(exc))

    def edit(self):
        index = self.items.currentRow()
        if index < 0:
            return
        sample = self.rows[index]
        try:
            dialog = SampleDialog(self, draft=sample, editing=True)
            try:
                if dialog.exec() == QDialog.Accepted:
                    self.populate(sample.uid)
            finally:
                dialog.deleteLater()
        except StoreError as exc:
            self.status.setText(str(exc))

    def remove(self):
        index = self.items.currentRow()
        if index < 0 or QMessageBox.question(self, '删除对话评价', '删除这条评价和一同保存的对话片段？',
                                             QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.library.delete_sample(self.rows[index])
            self.populate()
        except StoreError as exc:
            self.status.setText(str(exc))

    def edited_sample(self):
        first, second = trial_order(self.draft.blind_first or self.presented_first)
        retry = bool(self.draft.retry)
        other = self.alternative.toPlainText()
        answers = {first: self.answer.toPlainText(), second: '' if retry else other}
        question = self.question.toPlainText()
        return replace(self.draft, question=question,
                       scenario_id=self.draft.scenario_id if question.strip() == self.draft.question.strip() else '',
                       answer=answers['current'], alternative=answers['candidate'],
                       retry=other if retry else '', retry_kind=self.retry_rating.currentData() if retry else '',
                       kind=self.rating.currentData(), focus=self.focus.currentData(),
                       comment=self.comment.toPlainText(), rewrite=self.rewrite.toPlainText())

    def apply(self):
        try:
            if self.creating:
                edited = self.edited_sample()
                recorded = self.provider_code in _PROFILES and self.keep_provider.isChecked()
                sample = replace(edited, question=edited.question.strip(), answer=edited.answer.strip(),
                                 alternative=edited.alternative.strip(), retry=edited.retry.strip(), comment=edited.comment.strip(),
                                 rewrite=edited.rewrite.strip(), provider=self.provider_code if recorded else '')
                if self.original:
                    self.library.revise_sample(self.original, sample)
                else:
                    self.library.save_sample(sample)
            else:
                index = self.items.currentRow()
                if index < 0 or self.browse:
                    return
                self.selected_question = self.rows[index].question
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        self.accept()
