"""Author-only reading room for previously archived replies. No generation or import."""
from random import SystemRandom

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QPlainTextEdit, QPushButton, QVBoxLayout)

from app.ai_archive_replies import check_pair, read_archive
from app.ai_author import SAMPLE_KINDS
from app.ai_dialogue_examples import load_dialogue_examples
from app.ai_memory_store import StoreError
from app.ai_review_patterns import FEATURES, dialogue_overlaps, review_features


def _label(text='', style=''):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.PlainText)
    if style:
        label.setStyleSheet(style)
    return label


def _text(name):
    area = QPlainTextEdit(readOnly=True)
    area.setAccessibleName(name)
    area.setTabChangesFocus(True)
    return area


class ArchiveContext(QDialog):
    """Never invent conversational turns from other records with a similar question."""
    def __init__(self, parent, entry, *, show_origin=False):
        super().__init__(parent)
        self.setWindowTitle('八千代 · ' + ('核对出处' if show_origin else '当时的前文'))
        self.resize(650, 465)
        layout = QVBoxLayout(self)
        header = entry.context_label
        if show_origin:
            header = entry.origin + '\n' + header
        layout.addWidget(_label(header))
        self.text = _text('试读原题和原件中附带的问答')
        parts = []
        for i, (question, reply) in enumerate(entry.context or (), 1):
            parts.append(f'第 {i} 轮\n问　{question}\n八千代　{reply}')
        parts.append('当时的提问\n' + entry.sample.question + '\n\n当时的回复\n' + entry.sample.answer)
        self.text.setPlainText('\n\n'.join(parts))
        layout.addWidget(self.text, 1)
        close = QPushButton('关闭')
        close.clicked.connect(self.reject)
        layout.addWidget(close, 0, Qt.AlignRight)


class AnswerPanel(QFrame):
    """One stable position in a shuffled group. A score belongs to a reply, never a column."""
    def __init__(self, dialog, index):
        super().__init__(dialog)
        self.dialog, self.index = dialog, index
        self.entry = None
        self.setObjectName('answerPanel')
        self.setStyleSheet('QFrame#answerPanel { background: #fffefd; border: 1px solid #e2d9cf; border-radius: 10px; }')
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 13, 14, 13)
        top = QHBoxLayout()
        self.title = _label('', 'color: #86542e; font-size: 15px; font-weight: 600;')
        top.addWidget(self.title, 1)
        self.pick = QComboBox()
        self.pick.setAccessibleName(('左' if index == 0 else '右') + '侧选择另一条说法')
        self.pick.currentIndexChanged.connect(lambda n: dialog.choose(index, n))
        top.addWidget(self.pick)
        box.addLayout(top)
        self.context = _label('', 'color: #775e50;')
        box.addWidget(self.context)
        self.answer = _text(('左' if index == 0 else '右') + '侧旧回答')
        self.answer.setStyleSheet('QPlainTextEdit { background: #fffefd; border: none; font-size: 16px; padding: 2px; }')
        box.addWidget(self.answer, 1)
        self.source = _label('', 'color: #72523a;')
        self.source.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.source)
        bottom = QHBoxLayout()
        self.previous = QPushButton('看前文')
        self.previous.clicked.connect(self.show_context)
        bottom.addWidget(self.previous)
        self.pace = QPushButton('试读节奏')
        self.pace.setAccessibleName(('左' if not index else '右') + '侧回答试读节奏')
        self.pace.clicked.connect(self.read_pace)
        bottom.addWidget(self.pace)
        bottom.addStretch()
        self.rate = QPushButton('评价这句')
        self.rate.setObjectName('primary')
        self.rate.clicked.connect(lambda: dialog.rate(self.entry))
        bottom.addWidget(self.rate)
        box.addLayout(bottom)

    def display(self, choices, position):
        self.entry = choices[position] if position < len(choices) else None
        self.setVisible(bool(self.entry))
        self.pick.blockSignals(True)
        if self.pick.count() != len(choices):
            self.pick.clear()
            self.pick.addItems([f'第 {n + 1} 条' for n in range(len(choices))])
        self.pick.setCurrentIndex(position if self.entry else -1)
        self.pick.blockSignals(False)
        self.pick.setVisible(len(choices) > 2)
        self.source.clear()
        self.source.hide()
        if not self.entry:
            self.answer.clear()
            self.context.clear()
            return
        self.title.setText('当时的回答' if len(choices) == 1 else ('说法 A' if not self.index else '说法 B'))
        entry = self.entry
        if self.answer.toPlainText() != entry.sample.answer:
            self.answer.setPlainText(entry.sample.answer)
        self.context.setText(entry.context_label)
        self.previous.setVisible(bool(entry.context))
        saved = self.dialog.reviews.get(entry.reference)
        self.rate.setText('查看或改评价' if saved else '评价这句')
        if self.dialog.reveal.isChecked():
            origin = entry.origin + '\n' + (SAMPLE_KINDS[saved.kind] if saved else '未评价')
            cue = self.dialog.feature.currentData()
            if cue in self.dialog.features.get(entry.sample.uid, {}):
                origin += ' · ' + FEATURES[cue]
            self.source.setText(origin)
            self.source.show()

    def read_pace(self):
        if not self.entry:
            return
        from app.ui.ai_voice_contrast import PaceDialog
        sample = self.entry.sample
        viewer = PaceDialog(self, sample.question, (('当时的回复', sample.answer, False),))
        try:
            viewer.exec()
        finally:
            viewer.deleteLater()

    def show_context(self):
        if self.entry and self.entry.context:
            viewer = ArchiveContext(self, self.entry, show_origin=self.dialog.reveal.isChecked())
            try:
                viewer.exec()
            finally:
                viewer.deleteLater()


class ArchiveRepliesDialog(QDialog):
    def __init__(self, parent, library, *, studies=False):
        super().__init__(parent)
        self.library = library
        self.selected_review = ''
        self.current_question = ''
        self.positions = [0, 1]
        self.studies = studies
        title = '提示词试读' if studies else '旧回答试读'
        self.setWindowTitle('八千代 · ' + title)
        self.resize(990, 618)
        self.reading = read_archive(library, studies=studies)
        self.starters = self.reading.starters()
        self.groups = {}
        for entry in self.reading.replies:
            # A correction can be word-for-word identical for two different
            # conversations. The reading unit is a single original pair.
            key = entry.reference[:-1] if studies else entry.sample.question
            self.groups.setdefault(key, []).append(entry)
            if studies and entry.study.repeat == 1:
                self.starters[key] = entry.study.case + ' · ' + entry.sample.question
        random = SystemRandom()
        for choices in self.groups.values():
            random.shuffle(choices)
        self.reviews = self.saved_reviews()
        self.samples = tuple(entry.sample for entry in self.reading.replies)
        self.features = review_features(self.samples)
        self.dialogue = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(19, 16, 19, 15)
        layout.setSpacing(10)
        header = QHBoxLayout()
        header.addWidget(_label(title, 'font-size: 18px; font-weight: 600;'), 1)
        self.reveal = QCheckBox('显示出处和评价')
        self.reveal.toggled.connect(self.render)
        header.addWidget(self.reveal)
        layout.addLayout(header)
        description = ('两边是同一情境的模拟回答，左右顺序随机。请按自己的感受分别评价。'
                       '只读本机资料，不请求模型，不改变日常聊天。' if studies else
                       '只读本机资料，不请求模型。每次打开打乱同题回答的顺序。'
                       '各条的前文和设定可能不同，请按说法逐条评价。')
        layout.addWidget(_label(description))
        filters = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setAccessibleName('在原问题中搜索')
        self.query.setPlaceholderText('搜索题号、前文或原问题' if studies else '搜索原问题，例如 Remember')
        self.query.setClearButtonEnabled(True)
        self.series = None
        if studies:
            batches = dict.fromkeys(entry.study.series for entry in self.reading.replies)
            if len(batches) > 1:
                # Newest batch first. A series names a pair of inputs, never a
                # side, so choosing it does not give away the displayed order.
                self.series = QComboBox()
                self.series.setAccessibleName('按提示词试读批次筛选')
                self.series.setMaximumWidth(185)
                self.series.addItem('全部批次', '')
                for batch in batches:
                    self.series.addItem(batch, batch)
                self.series.setCurrentIndex(1)
                self.series.currentIndexChanged.connect(self.refresh)
        self.scope = QComboBox()
        self.scope.setAccessibleName('按选题、同题回答数量和评价进度筛选')
        for key, name in (('all', '全部问题'), ('multiple', '同题多种说法'), ('unread', '还有回答未评'),
                          ('rated', '已有评价'), ('context', '有原始前文')):
            self.scope.addItem(name, key)
        if self.starters:
            subtitle = '每题先读一对' if studies else f'先读这 {len(self.starters)} 题'
            self.scope.insertItem(1, subtitle, 'starter')
            self.scope.setToolTip('每道题先读第一次采样。' if studies else '先读几题按话题选取，和旧回答的评价无关。')
            if studies:
                self.scope.setCurrentIndex(1)
        self.feature = QComboBox()
        self.feature.setAccessibleName('按旧回答特点找问题')
        self.feature.addItem('不限回复特点', '')
        for code, name in FEATURES.items():
            if code != 'opening':
                self.feature.addItem(name, code)
        self.feature.setToolTip('只查本机。命中一条就保留同题的其他回答，显示出处时会标出命中项。'
                                '选择对白重合时才读取已归档的小说对白索引。')
        filters.addWidget(self.query, 1)
        if self.series is not None:
            filters.addWidget(self.series)
        filters.addWidget(self.scope)
        filters.addWidget(self.feature)
        layout.addLayout(filters)
        center = QHBoxLayout()
        self.questions = QListWidget()
        self.questions.setAccessibleName('历史问题和逐条评价进度')
        self.questions.setMinimumWidth(206)
        self.questions.setMaximumWidth(260)
        self.questions.setTextElideMode(Qt.ElideRight)
        self.questions.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.questions.setStyleSheet('QListWidget::item { padding: 8px; }')
        center.addWidget(self.questions)
        detail = QVBoxLayout()
        self.question = _text('试读原问题')
        self.question.setStyleSheet('QPlainTextEdit { background: #f9f2e9; color: #5b3825; border: none;'
                                    'padding: 8px; font-size: 15px; border-radius: 7px; }')
        self.question.setMaximumHeight(125 if studies else 91)
        detail.addWidget(self.question)
        both = QHBoxLayout()
        self.panels = tuple(AnswerPanel(self, i) for i in range(2))
        for panel in self.panels:
            both.addWidget(panel, 1)
        detail.addLayout(both, 1)
        self.notice = _label('', 'color: #75563d;')
        detail.addWidget(self.notice)
        center.addLayout(detail, 1)
        layout.addLayout(center, 1)
        controls = QHBoxLayout()
        self.count = _label()
        controls.addWidget(self.count, 1)
        self.contrast = QPushButton('对照语气')
        self.contrast.setToolTip('在本机逐段试读两种说法，再决定想调整的习惯。不会替你评价。')
        self.contrast.clicked.connect(self.compare_words)
        controls.addWidget(self.contrast)
        self.next_unrated = QPushButton('下一条未评')
        self.next_unrated.clicked.connect(self.next_answer)
        controls.addWidget(self.next_unrated)
        self.organize = QPushButton('整理已存评价')
        self.organize.clicked.connect(self.visit_reviews)
        controls.addWidget(self.organize)
        close = QPushButton('关闭')
        close.clicked.connect(self.reject)
        controls.addWidget(close)
        layout.addLayout(controls)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.questions.currentRowChanged.connect(self.select)
        self.query.textChanged.connect(self.refresh)
        self.scope.currentIndexChanged.connect(self.refresh)
        self.feature.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def saved_reviews(self):
        refs = {e.reference for e in self.reading.replies} if self.studies else None
        return {sample.archive_ref: sample for sample in self.library.samples() if sample.archive_ref
                and (refs is None or sample.archive_ref in refs)}

    def refresh(self, *_):
        query = self.query.text().strip().casefold()
        scope, feature = self.scope.currentData(), self.feature.currentData()
        series = self.series.currentData() if self.series is not None else ''
        if feature == 'dialogue' and self.dialogue is None:
            matches = dialogue_overlaps(self.samples, load_dialogue_examples()['scenes'])
            self.dialogue = matches is not None
            for uid, sides in (matches or {}).items():
                self.features.setdefault(uid, {})['dialogue'] = sides
        previous = self.current_question
        self.questions.blockSignals(True)
        self.questions.clear()
        self.visible = []
        self.matches = {}
        rated = matched = total = 0
        for question in (self.starters if scope == 'starter' else self.groups):
            choices = self.groups[question]
            entry = choices[0]
            label = searchable = question
            if self.studies:
                if series and entry.study.series != series:
                    continue
                # Two requests can end in the same "I was asking you".
                topic = entry.context[-1][0] if entry.context else entry.sample.question
                label = f'{entry.study.case} · {topic}'
                searchable = ' '.join([entry.study.case, entry.sample.question,
                                        *(s for pair in entry.context for s in pair)])
            if query not in searchable.casefold() or (scope == 'multiple' and len(choices) < 2):
                continue
            indices = [i for i, entry in enumerate(choices)
                       if (scope != 'rated' or entry.reference in self.reviews)
                       and (scope != 'unread' or entry.reference not in self.reviews)
                       and (scope != 'context' or entry.context)
                       and (not feature or feature in self.features.get(entry.sample.uid, {}))]
            if not indices:
                continue
            self.matches[question] = indices
            self.visible.append(question)
            done = sum(choices[i].reference in self.reviews for i in indices)
            rated += done
            matched += len(indices)
            total += len(choices)
            title = (self.starters[question] if scope == 'starter' and not self.studies else
                     self.questions.fontMetrics().elidedText(' '.join(label.split()), Qt.ElideRight, 204))
            info = (f'{len(choices)} 条说法' if len(indices) == len(choices)
                    else f'匹配 {len(indices)} / {len(choices)} 条')
            if self.studies:
                info = f'第 {entry.study.repeat} 次 · {len(choices)} 条'
            self.questions.addItem(f'{title}\n{info}　已评 {done}')
        index = self.visible.index(previous) if previous in self.visible else (0 if self.visible else -1)
        self.questions.setCurrentRow(index)
        self.questions.blockSignals(False)
        self.select(index)
        size = f'{total} 条回答' if matched == total else f'匹配 {matched} 条 · 含同题共 {total} 条'
        self.count.setText(f'{len(self.visible)} 题 · {size} · 已评 {rated}')
        self.next_unrated.setEnabled(matched > rated)
        self.organize.setEnabled(bool(self.reviews))
        if not self.visible:
            if feature == 'dialogue' and self.dialogue is False:
                self.notice.setText('本机没有可核对的小说对白索引。')
            elif self.groups:
                self.notice.setText('没有符合这些条件的题目。可以换个关键词或取消筛选。')
            elif self.studies:
                self.notice.setText('本机暂无可核对的提示词对照。')
            else:
                self.notice.setText('本机没有可试读的旧回答。可先在作者资料库归档已有的研究资料。')
        if self.reading.skipped or self.reading.unreadable:
            self.count.setToolTip(f'已跳过 {self.reading.skipped} 条空白、格式不符或不宜保存的记录，'
                                  f'{self.reading.unreadable} 份原件未能读取。')

    def select(self, index):
        question = self.visible[index] if 0 <= index < len(self.visible) else ''
        if question and (self.current_question != question or self.positions[0] not in self.matches[question]):
            # Keep the shuffled order. Lead with an actual hit and offer a
            # contrasting reply to the same question, when one exists.
            matches = self.matches[question]
            first = matches[0]
            other = next((i for i in range(len(self.groups[question])) if i not in matches), 0 if first else 1)
            self.positions = [first, other]
        self.current_question = question
        self.render()

    def render(self, *_):
        choices = self.groups.get(self.current_question, ())
        prompt = self.current_question
        if self.studies and choices:
            first = choices[0]
            prior = ''.join(f'你　{q}\n八千代　{a}\n' for q, a in first.context)
            prompt = prior + '你　' + first.sample.question
        if self.question.toPlainText() != prompt:
            self.question.setPlainText(prompt)
            if self.studies:
                self.question.verticalScrollBar().setValue(self.question.verticalScrollBar().maximum())
        for panel, n in zip(self.panels, self.positions):
            panel.display(choices, n)
        self.contrast.setEnabled(len({p.entry.sample.answer for p in self.panels if p.entry}) == 2)
        if not choices:
            return
        selected = [p.entry.context for p in self.panels if p.entry]
        if self.studies:
            study = choices[0].study
            note = f'题号 {study.case} · 第 {study.repeat} 次模拟。评价会单独留在历史试读中。'
        elif len(selected) == 1:
            note = '这题只有一种说法。'
        elif None in selected:
            note = '前文不齐，无法判断两次对话是否从相同的情境开始。'
        elif selected[0] == selected[1]:
            note = '两条的原问题和所附前文相同。' if selected[0] else '两条原件都是同一句单轮提问。'
        else:
            note = '这两条的前文不同，读完前文再判断她有没有接住话。'
        self.notice.setText(note)

    def compare_words(self):
        if not self.contrast.isEnabled():
            return
        from app.ui.ai_tuning import HabitTuningDialog
        from app.ui.ai_voice_contrast import VoiceContrastDialog
        pair = tuple(p.entry.sample for p in self.panels)
        try:
            check_pair(self.library, pair)
            self.render()
            panel = VoiceContrastDialog(self, pair[0].question, (('说法 A', pair[0].answer, False),),
                                        ('说法 B', pair[1].answer, False), note=self.notice.text())
            try:
                if panel.exec() != QDialog.Accepted or not panel.selected_key:
                    return
                key = panel.selected_key
            finally:
                panel.deleteLater()
            tuning = HabitTuningDialog(self, archived=pair)
            try:
                tuning.locate_habit(key)
                tuning.exec()
                if tuning.candidate:
                    self.notice.setText('已另存习惯候选。日常聊天未改变，旧回答也没有自动评价。')
            finally:
                tuning.deleteLater()
        except (StoreError, ValueError) as exc:
            self.notice.setText(str(exc))
        except OSError:
            self.notice.setText('无法核对本机原件，请重新打开旧回答试读。')

    def choose(self, side, index):
        if not 0 <= index < len(self.groups.get(self.current_question, ())):
            return
        if self.positions[1 - side] == index:
            self.positions[1 - side] = self.positions[side]
        self.positions[side] = index
        self.render()

    def next_answer(self):
        pairs = [(q, i) for q in self.visible for i in self.matches[q]]
        current = self.current_question, self.positions[0]
        start = pairs.index(current) + 1 if current in pairs else 0
        for q, i in pairs[start:] + pairs[:start]:
            if self.groups[q][i].reference not in self.reviews:
                self.questions.setCurrentRow(self.visible.index(q))
                self.choose(0, i)
                self.panels[0].rate.setFocus()
                break

    def rate(self, entry):
        if not entry:
            return
        from app.ui.ai_samples import SampleDialog
        try:
            self.reviews = self.saved_reviews()
            old = self.reviews.get(entry.reference)
            dialog = SampleDialog(self, draft=old or entry.sample, editing=bool(old))
            try:
                saved = dialog.exec() == QDialog.Accepted
            finally:
                dialog.deleteLater()
            self.reviews = self.saved_reviews()
            self.refresh()
            if saved and entry.reference in self.reviews:
                self.selected_review = self.reviews[entry.reference].uid
                self.notice.setText('已保存到作者资料库的“历史试读”。可以接着读，也可以整理已存评价。')
        except StoreError as exc:
            self.notice.setText(str(exc))

    def visit_reviews(self):
        try:
            self.reviews = self.saved_reviews()
            if self.reviews:
                if not any(r.uid == self.selected_review for r in self.reviews.values()):
                    self.selected_review = next(iter(self.reviews.values())).uid
                self.accept()
            else:
                self.refresh()
                self.notice.setText('评价已经移除，可以重新试读。')
        except StoreError as exc:
            self.notice.setText(str(exc))

    def done(self, result):
        self.questions.blockSignals(True)
        self.query.blockSignals(True)
        self.groups.clear()
        self.starters.clear()
        self.matches.clear()
        self.reviews.clear()
        self.reading = None
        self.samples = ()
        self.visible = []
        self.current_question = ''
        self.contrast.setEnabled(False)
        self.questions.clear()
        self.question.clear()
        self.query.clear()
        for panel in self.panels:
            panel.display((), 0)
        super().done(result)
