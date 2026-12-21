"""Check several independent opening questions locally before choosing one to try."""
from collections import Counter, deque

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QListWidget, QPlainTextEdit, QPushButton, QVBoxLayout

from app.ai_author import AuthorLibrary, COMPARISON_KINDS, SAMPLE_FOCUS, SAMPLE_KINDS
from app.ai_edition import Preview, checked_base, writing_changes
from app.ai_memory_store import StoreError
from app.ai_prompt_suite import DATA, lesson_cases, read_suite
from app.ai_research import SERIES, research_openings
from app.ai_scenarios import ScenarioStore, context_examples
from app.ai_trial import Opening, OpeningCheck, inspect_opening
from app.ai_voice import habit_label
from app.ui.ai_trial import TrialDialog, label
from app.ui.ai_scenarios import ScenarioDialog, ScenarioEditor, preview_text


_STATES = {'changed': '有变化', 'equal': '相同', 'context': '需补充', 'skipped': '已跳过'}
_EXAMPLES = ('完了，我把松饼煎糊了。\n《Remember》唱了那么多遍，你不腻吗？\n'
             '我明明到家了，又兜了一圈才跟她说晚安。\n今晚想看哪部电影呀？')


class OpeningDialog(QDialog):
    def __init__(self, parent, preview, *, saved=False, group=None):
        super().__init__(parent)
        self.library = AuthorLibrary()
        self.group = group
        self.preview = preview
        self.current, self.version = checked_base()
        self.candidate = preview()
        if type(self.candidate) is not Preview or self.current == self.candidate:
            raise StoreError('请先挑选文稿或调整交流习惯，再比较两个版本。')
        self.changes = writing_changes(self.current.notes, self.candidate.notes)
        self.title_counts = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.step)
        self.pending = deque()
        self.results = []
        self.visible_rows = []
        self.common = ()
        self.scenarios = {}
        self.setWindowTitle('八千代 · 批量预览')
        self.resize(890, 590)
        self.setStyleSheet('QPlainTextEdit { background: #fff; border: 1px solid #e3d9cf;'
                           'border-radius: 7px; padding: 5px; }'
                           'QPlainTextEdit:focus { border-color: #c78258; }'
                           'QPushButton:disabled { color: #948880; background: #f3efeb; }')
        layout = QVBoxLayout(self)
        self.intro = label()
        layout.addWidget(self.intro)
        source = QHBoxLayout()
        self.source = QComboBox()
        self.source.setAccessibleName('预览题目来源')
        self.source.addItem('临时问题', '')
        self.source.addItem('已存评价', 'reviews')
        self.source.addItem('调研题', 'research')
        self.source.addItem('试聊情境', 'scenarios')
        self.source.addItem('同句换前文', 'contexts')
        if (DATA / 'lessons.json').is_file() and (DATA / 'cases.json').is_file():
            self.source.addItem('按经验复测', 'lab')
        if group:
            self.source.addItem('本组评价', 'group')
        self.source.setCurrentIndex(self.source.findData('group') if group else int(saved))
        source.addWidget(self.source)
        self.series = QComboBox()
        self.series.setAccessibleName('选择调研题组')
        for key, (name, _) in SERIES.items():
            self.series.addItem(name, key)
        source.addWidget(self.series)
        self.lesson = QComboBox()
        self.lesson.setAccessibleName('选择回归经验')
        self.lesson.setMaximumWidth(276)
        source.addWidget(self.lesson)
        self.examples = QPushButton('填入示例问题')
        self.examples.clicked.connect(self.use_examples)
        source.addWidget(self.examples)
        self.focus = QComboBox()
        self.rating = QComboBox()
        for box, title, choices in ((self.focus, '全部方面', SAMPLE_FOCUS),
                                    (self.rating, '全部旧评价', {**SAMPLE_KINDS, **COMPARISON_KINDS})):
            box.setAccessibleName(title)
            box.addItem(title, '')
            for key, name in choices.items():
                box.addItem(name, key)
            source.addWidget(box)
        source.addStretch()
        self.manage = QPushButton('管理情境')
        self.manage.clicked.connect(self.manage_scenarios)
        source.addWidget(self.manage)
        self.context = QPushButton('共同前文')
        self.context.clicked.connect(self.edit_context)
        source.addWidget(self.context)
        self.remove_context = QPushButton('清除前文')
        self.remove_context.clicked.connect(self.clear_context)
        source.addWidget(self.remove_context)
        self.run = QPushButton('本机预览')
        self.run.setObjectName('primary')
        self.run.clicked.connect(self.start)
        source.addWidget(self.run)
        layout.addLayout(source)
        self.questions = QPlainTextEdit()
        self.questions.setAccessibleName('临时问题，每行一句')
        self.questions.setPlaceholderText('每行一个问题，每句最多 600 字。临时内容关窗即清空。')
        self.questions.setMaximumHeight(108)
        self.questions.setTabChangesFocus(True)
        layout.addWidget(self.questions)
        self.caption = label()
        layout.addWidget(self.caption)
        summary = QHBoxLayout()
        self.filter = QComboBox()
        self.filter.setAccessibleName('按输入变化筛选')
        self.filter.addItem('全部结果', '')
        for code, name in _STATES.items():
            self.filter.addItem(name, code)
        if self.changes and self.current.habits != self.candidate.habits:
            self.filter.addItem('文稿有影响', '文稿')
            self.filter.addItem('习惯有影响', '习惯')
        summary.addWidget(self.filter)
        self.writing = QComboBox()
        self.writing.setAccessibleName('按改动过的文稿筛选')
        self.writing.setMinimumContentsLength(13)
        self.writing.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.writing.setToolTip('统计当前评价范围内，任一版用到这条文稿的问题数。两边都用到也只计一次。')
        summary.addWidget(self.writing)
        self.count = label()
        self.count.setStyleSheet('font-weight: 600; color: #784c2b;')
        summary.addWidget(self.count, 1)
        layout.addLayout(summary)
        body = QHBoxLayout()
        self.items = QListWidget()
        self.items.setWordWrap(True)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items.setAccessibleName('开场问题预览结果')
        self.items.setStyleSheet('QListWidget::item { padding: 6px; }')
        body.addWidget(self.items, 2)
        right = QVBoxLayout()
        self.prompt = QPlainTextEdit(readOnly=True)
        self.prompt.setAccessibleName('选中的原问题')
        self.prompt.setMaximumHeight(75)
        right.addWidget(self.prompt)
        self.detail = label()
        self.detail.setStyleSheet('color: #784c2b; font-weight: 600;')
        right.addWidget(self.detail)
        comparison = QHBoxLayout()
        self.views = []
        for title in ('当前版', '候选版'):
            side = QVBoxLayout()
            side.addWidget(label(title))
            view = QPlainTextEdit(readOnly=True)
            view.setAccessibleName(title + '的本轮参考')
            side.addWidget(view, 1)
            self.views.append(view)
            comparison.addLayout(side, 1)
        right.addLayout(comparison, 1)
        body.addLayout(right, 4)
        layout.addLayout(body, 1)
        actions = QHBoxLayout()
        self.status = label()
        actions.addWidget(self.status, 1)
        self.other = QPushButton('看另一种前文')
        self.other.clicked.connect(self.switch_context)
        actions.addWidget(self.other)
        self.save_case = QPushButton('另存情境')
        self.save_case.setToolTip('只填入选中问题和对应的前文。请核对、修改后再保存。')
        self.save_case.clicked.connect(self.create_scenario)
        actions.addWidget(self.save_case)
        close = QPushButton('返回')
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        self.fill = QPushButton('填入问题试聊')
        self.fill.clicked.connect(self.trial)
        actions.addWidget(self.fill)
        layout.addLayout(actions)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.items.currentRowChanged.connect(self.select)
        self.source.currentIndexChanged.connect(self.change_source)
        self.lesson.currentIndexChanged.connect(self.reset)
        self.series.currentIndexChanged.connect(self.reset)
        self.questions.textChanged.connect(self.reset)
        self.filter.currentIndexChanged.connect(self.show_results)
        self.writing.currentIndexChanged.connect(self.show_results)
        self.focus.currentIndexChanged.connect(self.show_results)
        self.rating.currentIndexChanged.connect(self.show_results)
        self.reset()

    def use_examples(self):
        if not self.questions.toPlainText().strip():
            self.questions.setPlainText(_EXAMPLES)

    def change_source(self, *_):
        if self.source.currentData() == 'lab':
            self.lesson.blockSignals(True)
            try:
                self.lesson.clear()
                _, lessons = read_suite()
                for key, row in lessons.items():
                    self.lesson.addItem(key + ' · ' + row['title'], key)
            except (OSError, ValueError) as exc:
                self.failure(exc)
                return
            finally:
                self.lesson.blockSignals(False)
        self.reset()

    def manage_scenarios(self):
        try:
            panel = ScenarioDialog(self, self.library)
            try:
                panel.exec()
            finally:
                panel.deleteLater()
            self.start()
        except (StoreError, ValueError) as exc:
            self.failure(exc)

    def create_scenario(self):
        index = self.items.currentRow()
        if index < 0 or not self.save_case.isEnabled():
            return
        item, _ = self.visible_rows[index]
        try:
            self.check_source(item)
            example = self.scenarios.get(item.scenario_id)
            panel = ScenarioEditor(self, self.library, question=item.question,
                                   title=example.title if example else '',
                                   pairs=example.pairs if example else self.common)
            try:
                if panel.exec() == QDialog.Accepted and panel.saved:
                    self.status.setText('情境已保存。来源选“试聊情境”可逐题预览。')
            finally:
                panel.deleteLater()
        except (StoreError, ValueError) as exc:
            self.failure(exc)

    def edit_context(self):
        from app.ui.ai_trial_context import TrialContextDialog
        panel = TrialContextDialog(self, (), '', batch=True, initial=self.common)
        try:
            if panel.exec() == QDialog.Accepted and panel.pairs:
                self.common = panel.pairs
                self.reset()
        finally:
            panel.deleteLater()

    def clear_context(self):
        self.common = ()
        self.reset()

    def other_row(self, index):
        if self.source.currentData() != 'contexts' or not 0 <= index < len(self.visible_rows):
            return -1
        current, _ = self.visible_rows[index]
        return next((i for i, (item, _) in enumerate(self.visible_rows)
                     if i != index and item.question == current.question), -1)

    def switch_context(self):
        other = self.other_row(self.items.currentRow())
        if other >= 0:
            self.items.setCurrentRow(other)

    def reset(self, *_):
        self.timer.stop()
        self.pending.clear()
        self.results.clear()
        self.scenarios.clear()
        mode = self.source.currentData()
        saved = mode == 'scenarios'
        examples = mode == 'contexts'
        lab = mode == 'lab'
        fixed = saved or examples or lab
        self.intro.setText(('按经验一起复测原题、变体和反例。' if lab else
                            '每组 A、B 的最后一句相同，前面的对话不同。' if examples else
                            '每句都接在各自的手写前文之后。' if saved else
                            f'每句都接在同样的 {len(self.common)} 轮手写前文之后，问题之间互不影响。' if self.common else
                            '把每句当作新用户的第一句话。') + '只核对模型会收到什么，不发请求，不评价回答。')
        self.manage.setVisible(saved)
        self.context.setVisible(not fixed)
        self.context.setText('查看或修改前文' if self.common else '共同前文')
        self.remove_context.setVisible(not fixed and bool(self.common))
        self.other.setVisible(examples)
        self.prompt.setMaximumHeight(142 if examples or lab else 118 if saved else 75)
        self.prompt.setAccessibleName('示例前文和追问' if examples or lab else '手写前文和追问' if saved else '选中的原问题')
        self.series.setVisible(mode == 'research')
        self.lesson.setVisible(lab)
        self.caption.setVisible(bool(mode))
        self.caption.setText('只取作者资料库里指定的调研问题，不带旧答案、评分或原对话。调研题不计入作者评价。'
                             if mode == 'research' else
                             '只提取问题。旧评价对应当时的版本。不会带入旧回复、评语、原前文或成长记录。')
        if saved:
            self.caption.setText('只用你保存在作者库的测试对话。不会带入旧评价、改写或日常聊天。')
        if examples:
            self.caption.setText('示例均为虚构。点“看另一种前文”在 A、B 之间切换。“有变化”和“相同”比较当前版与候选版。')
        if lab:
            self.caption.setText('使用项目题库的合成对话。试读要点只给你看。需要测试记忆、工具或长脚本的题请用离线重放。')
        if mode == 'group':
            self.caption.setText(habit_label(self.group.key) + f'　·　已选 {len(self.group.members)} 条评价。'
                                 '同一问题只预览一次，旧回复、改写、评分和评语都不带入。')
        for widget in (self.focus, self.rating):
            widget.setVisible(mode == 'reviews')
        self.questions.setVisible(not mode)
        self.examples.setVisible(not mode)
        empty = not self.questions.toPlainText().strip()
        self.examples.setEnabled(empty)
        self.run.setEnabled(bool(self.lesson.count()) if lab else bool(mode) or not empty)
        self.run.setText('本机预览')
        self.filter.setCurrentIndex(0)
        self.title_counts = None
        self.writing.clear()
        self.show_results()
        self.status.setText('选一条经验，点“本机预览”检查整组。' if lab else
                            '点“本机预览”读取已存情境，或点“管理情境”手填一份。' if saved else
                            '点“本机预览”查看示例。想修改或长期留用，可以另存情境。' if examples else
                            '点“本机预览”读取选中的调研题组。' if mode == 'research' else
                            '点“本机预览”读取已存评价中的问题。' if mode else
                            '可以先试几句日常聊天，再看和这次调整有关的问题。')

    def verify(self):
        if self.preview() != self.candidate or checked_base() != (self.current, self.version):
            raise StoreError('基础版或候选已有变化，请重新打开核对。')

    def failure(self, error):
        self.reset()
        self.status.setText('无法读取本机资料，请重新打开核对。' if isinstance(error, OSError) else str(error))

    def start(self):
        if self.timer.isActive():
            self.reset()
            self.status.setText('预览已停止。')
            return
        self.reset()
        try:
            self.verify()
            mode = self.source.currentData()
            if mode in ('scenarios', 'contexts', 'lab'):
                if mode == 'lab':
                    self.scenarios = lesson_cases(self.lesson.currentData())
                else:
                    cases = context_examples() if mode == 'contexts' else ScenarioStore(self.library).all()
                    self.scenarios = {s.uid: s for s in cases}
                self.pending.extend(Opening(s.question, scenario_id=s.uid) for s in self.scenarios.values())
            elif mode == 'research':
                self.pending.extend(research_openings(self.library, self.series.currentData()))
            elif mode == 'group':
                self.pending.extend(self.group.openings(self.library))
            elif mode == 'reviews':
                self.pending.extend(Opening.from_sample(row) for row in self.library.samples())
            else:
                self.pending.extend(Opening(q.strip()) for q in self.questions.toPlainText().splitlines() if q.strip())
        except (OSError, StoreError, ValueError) as exc:
            self.failure(exc)
            return
        if not self.pending:
            self.status.setText('还没有情境。点“管理情境”新建，或在其他题目下点“另存情境”。' if mode == 'scenarios' else
                                '作者库中没有这组调研题。可以选其他题组或使用临时问题。' if mode == 'research' else
                                '还没有评价。可以先用临时问题，或到“交流反馈”评价一次对话。')
            return
        self.run.setText('停止预览')
        self.timer.start(1)
        self.step()

    def step(self):
        try:
            for _ in range(min(len(self.pending), 5)):
                item = self.pending.popleft()
                scenario = self.scenarios.get(item.scenario_id)
                if self.source.currentData() == 'lab' and scenario.skip:
                    self.results.append((item, OpeningCheck('skipped', scenario.skip + '请离线复测这道题。')))
                    continue
                common = scenario.pairs if scenario else self.common
                self.results.append((item, inspect_opening(self.current, self.candidate, item, common=common)))
            if self.pending:
                self.status.setText('正在预览，还剩 %d 个问题。' % len(self.pending))
                return
            self.verify()
        except (OSError, StoreError, ValueError) as exc:
            self.failure(exc)
            return
        self.timer.stop()
        self.run.setText('本机预览')
        self.show_results()
        self.status.setText('试聊只带入问题和合成前文，点发送才会请求接口。已跳过的题可在本机离线复测。'
                            if self.source.currentData() == 'lab' else
                            '示例未保存。带入试聊后，点发送才会请求接口。' if self.source.currentData() == 'contexts' else
                            '试聊将带入所选问题和手写前文，点发送前请核对。' if self.common or self.scenarios else
                            '只比较开场，不还原旧对话。填入试聊后可改写，点击发送才会请求接口。')

    def filter_writing(self, rows):
        """A title may still be used even if changing it did not change the prompt."""
        if not self.changes:
            return rows
        counts = Counter(key for _, report in rows for key in report.titles)
        if counts != self.title_counts:
            self.update_titles(counts)
        key = self.writing.currentData()
        return [(q, r) for q, r in rows if not key or key in r.titles]

    def update_titles(self, counts):
        self.title_counts = counts
        total = sum(change.key in counts for change in self.changes)
        selected = self.writing.currentData()
        self.writing.blockSignals(True)
        self.writing.clear()
        self.writing.addItem('用到文稿 %d/%d 条' % (total, len(self.changes)), '')
        for change in sorted(self.changes, key=lambda entry: counts[entry.key]):
            self.writing.addItem('%d 题 · %s' % (counts[change.key], change.label), change.key)
        self.writing.setCurrentIndex(max(0, self.writing.findData(selected)))
        self.writing.blockSignals(False)

    def show_results(self, *_):
        self.items.clear()
        self.visible_rows.clear()
        self.select(-1)
        self.count.clear()
        self.writing.setVisible(bool(self.changes and self.results) and not self.timer.isActive())
        self.filter.setEnabled(bool(self.results) and not self.timer.isActive())
        if self.timer.isActive() or not self.results:
            return
        focus, rating = self.focus.currentData(), self.rating.currentData()
        rows = [(q, r) for q, r in self.results if not q.uid or (
            (not focus or focus == q.focus) and (not rating or rating == q.rating))]
        counts = Counter()
        state = self.filter.currentData()
        for item, report in self.filter_writing(rows):
            counts[report.state] += 1
            if state and state != report.state and state not in report.changes:
                continue
            title = _STATES[report.state]
            if item.uid:
                # Archived follow-ups also have a turn, but only one rated answer.
                ratings = SAMPLE_KINDS if item.rating in SAMPLE_KINDS else COMPARISON_KINDS
                title += ' · ' + ratings[item.rating] + ' · ' + SAMPLE_FOCUS[item.focus]
            elif report.changes:
                title += ' · ' + '、'.join(report.changes)
            self.visible_rows.append((item, report))
            show_question = report.state != 'skipped' or self.source.currentData() == 'lab'
            prompt = ' '.join(item.question.split()) if show_question else report.detail
            if item.scenario_id:
                prompt = self.scenarios[item.scenario_id].title + '　·　' + prompt
            preview = self.items.fontMetrics().elidedText(prompt, Qt.ElideRight, 230)
            self.items.addItem(title + '\n' + preview)
        self.count.setText('显示 %d / %d　' % (len(self.visible_rows), sum(counts.values())) +
                           '　'.join('%s %d' % (title, counts[k]) for k, title in _STATES.items()))
        if self.visible_rows:
            self.items.setCurrentRow(0)
        elif not counts and self.writing.currentData():
            self.detail.setText('这组问题没有用到所选文稿。可以检查关键词，或换一句更贴近这个话题的提问。')
        else:
            self.detail.setText('没有符合筛选条件的问题。')

    def select(self, index):
        self.fill.setEnabled(False)
        other = self.other_row(index)
        self.other.setEnabled(other >= 0)
        self.other.setToolTip('切换到 ' + self.scenarios[self.visible_rows[other][0].scenario_id].title
                              if other >= 0 else '清除筛选后可以查看同组的另一条示例。')
        self.save_case.setVisible(False)
        self.save_case.setEnabled(False)
        self.fill.setText('带前文试聊' if self.common or self.scenarios else '填入问题试聊')
        self.prompt.clear()
        self.detail.clear()
        for view in self.views:
            view.clear()
        if 0 <= index < len(self.visible_rows):
            item, report = self.visible_rows[index]
            case = self.scenarios.get(item.scenario_id)
            lab = case if self.source.currentData() == 'lab' else None
            if lab and not lab.pairs:
                self.fill.setText('填入问题试聊')
            if lab and lab.skip:
                self.fill.setText('仅离线复测')
                self.prompt.setPlainText('合成问题　' + lab.question +
                                         '\n\n两版都跳过这道题。在项目目录运行\n'
                                         'python -X utf8 tools/yachiyo_prompt_lab.py --lesson ' + self.lesson.currentData())
            if report.state != 'skipped':
                text = preview_text(case) if case and case.pairs else item.question
                if self.source.currentData() == 'contexts':
                    text = text.replace('\n\n', '\n')
                self.prompt.setPlainText(text)
                self.fill.setEnabled(item.focus != 'memory')
                available = (not item.scenario_id or self.source.currentData() in ('contexts', 'lab')) and self.fill.isEnabled()
                self.save_case.setVisible(available)
                self.save_case.setEnabled(available)
                if self.fill.isEnabled() and report.state == 'context':
                    self.fill.setText('填入追问试聊')
            self.detail.setText((lab.title + '　' + report.detail + '\n试读要点　' + lab.read) if lab else report.detail)
            for view, text in zip(self.views, report.reports):
                view.setPlainText(text)

    def check_source(self, item):
        self.verify()
        if item.uid and Opening.from_sample(self.library.saved_sample(item.uid)) != item:
            raise StoreError('原问题或评价已有变化，请重新预览。')
        if self.source.currentData() == 'group' and item not in self.group.openings(self.library):
            raise StoreError('本组评价已有变化，请重新选择。')
        if (self.source.currentData() == 'research'
                and item not in research_openings(self.library, self.series.currentData())):
            raise StoreError('调研资料已有变化，请重新预览。')
        if item.scenario_id and self.source.currentData() == 'scenarios':
            ScenarioStore(self.library).check(self.scenarios[item.scenario_id])
        if self.source.currentData() == 'lab' and self.scenarios != lesson_cases(self.lesson.currentData()):
            raise StoreError('回归题组已有变化，请重新预览。')

    def trial(self):
        index = self.items.currentRow()
        if not self.fill.isEnabled() or index < 0:
            return
        item, report = self.visible_rows[index]
        try:
            self.check_source(item)
            grouped = self.source.currentData() == 'group'
            scenario = self.scenarios.get(item.scenario_id)
            example = self.source.currentData() in ('contexts', 'lab')
            # Unsaved examples are manual context. Only a library row may
            # supply a persistent review group or be checked for revisions.
            panel = (TrialDialog(self, self.candidate, common=scenario.pairs) if example else
                     TrialDialog(self, self.candidate, scenario=scenario) if scenario else
                     TrialDialog(self, self.candidate, common=self.common))
            try:
                panel.message.setPlainText(item.question)
                panel.status.setText('已填入本题，尚未发送。试读要点不会发送。' if example and not scenario.pairs else
                                     '已带入示例前文和问题，尚未发送。要按情境留存评价，请先另存情境。' if example else
                                     '已带入手填的前文和选中的问题，尚未发送。请核对并去掉私人信息。' if self.common or scenario else
                                     '只填入了问题，尚未发送。' + ('请先补充共同前文。' if report.state == 'context'
                                     else '请核对并去掉私人信息。'))
                panel.exec()
            finally:
                panel.deleteLater()
            # The trial can edit or remove saved reviews. Never reuse a stale selection.
            if grouped:
                self.group.openings(self.library)
            elif item.uid:
                rows = [Opening.from_sample(row) for row in self.library.samples()]
                if rows != [original for original, _ in self.results]:
                    self.start()
        except (OSError, StoreError, ValueError) as exc:
            self.failure(exc)

    def done(self, result):
        self.common = ()
        self.questions.clear()
        self.reset()
        super().done(result)
