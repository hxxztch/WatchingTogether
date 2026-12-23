"""New-user trial with separate, ephemeral transcripts and explicit per-side sends."""
from collections import deque
from random import choice
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from app import config
from app.ai_author import AuthorLibrary, ConversationSample, NOTE_KINDS, TRIAL_INPUTS, trial_order
from app.ai_baseline import author_workspace
from app.ai_edition import NoteTrial, Preview, comparable_turn, comparison_id, trial_settings
from app.ai_memory_store import StoreError
from app.ai_providers import PROVIDERS, profile
from app.ai_reply import delivery_batches, display_part, pause_ms
from app.ai_scenarios import Scenario, ScenarioStore
from app.ai_search import validate_query
from app.ai_trial import inspect_trial, needs_trial_context, shared_history, shared_turns, trial_route
from app.ai_voice import setting_lines
from app.ui.ai_transcript import ChatTranscript


def label(text=''):
    result = QLabel(text)
    result.setWordWrap(True)
    result.setTextFormat(Qt.PlainText)
    return result


def settings_summary(preview):
    names = setting_lines(preview.habits)
    extra = f'等 {len(names)} 项。' if len(names) > 4 else ''
    heading = '基础习惯 v%d' % preview.habits['version']
    if preview.notes:
        heading += '　·　补充文稿 %d 条' % len(preview.notes)
    return heading + '\n' + ('、'.join(names[:4]) + extra if names else '没有附加习惯。')


class TrialPane:
    def __init__(self, title, preview, layout, column):
        self.history = []
        self.last_input = b''
        self.on_first = None
        self.pending = deque()
        self.heading = label()
        self.heading.setStyleSheet('font-weight: 600; font-size: 16px;')
        layout.addWidget(self.heading, 0, column)
        self.summary = label()
        layout.addWidget(self.summary, 1, column, Qt.AlignTop)
        self.transcript = ChatTranscript()
        self.speech = deque()
        self.reply_timer = QTimer(self.transcript)
        self.reply_timer.setSingleShot(True)
        self.reply_timer.setTimerType(Qt.PreciseTimer)
        self.reply_timer.timeout.connect(self.show_part)
        self.on_done = self.on_speech = None
        self.transcript.setPlaceholderText('独立的新用户对话')
        layout.addWidget(self.transcript, 2, column)
        self.info = label()
        layout.addWidget(self.info, 3, column, Qt.AlignTop)
        actions = QHBoxLayout()
        self.more = QPushButton('接着说')
        self.reveal = QPushButton('立即看完')
        for button in (self.more, self.reveal):
            button.hide()
            actions.addWidget(button)
        self.send_button = QPushButton()
        self.send_button.setObjectName('primary')
        actions.addWidget(self.send_button, 1)
        layout.addLayout(actions, 4, column)
        layout.setColumnStretch(column, 1)
        self.identify(title, preview)

    def identify(self, title, preview, *, hidden=False):
        self.preview, self.title = preview, title
        self.heading.setText(title)
        self.summary.setText('' if hidden else settings_summary(preview))
        self.summary.setToolTip('' if hidden else '\n'.join(setting_lines(preview.habits)))
        self.summary.setVisible(not hidden)
        self.info.setVisible(not hidden)
        self.transcript.setAccessibleName(title + '试聊')
        for button in (self.more, self.reveal):
            button.setAccessibleName(title + button.text())
        self.send_button.setText('发给' + title)

    def add(self, question, answer, *, one_sentence=False, more_room=False, trial_input=b'',
            user_visible=False, on_done=None, on_speech=None, on_first=None, **tags):
        # Keep the previous comparison intact until the first line is visible.
        def started():
            self.last_input = trial_input
            if on_first:
                on_first()

        self.on_first = started
        self.pending = deque([[answer]] if tags else delivery_batches(
            answer, question, one_sentence=one_sentence, more_room=more_room))
        self.history.extend([{'role': 'user', 'content': question}, {'role': 'assistant', 'content': '', **tags}])
        if not user_visible:
            self.transcript.user(question)
        self.advance(on_done=on_done, on_speech=on_speech)

    def advance(self, *, all_parts=False, on_done=None, on_speech=None):
        """An explicit reveal or a static review can show a batch without a timer."""
        if not self.pending or self.speech:
            return
        self.speech.extend(self.pending.popleft())
        if all_parts:
            while self.pending:
                self.speech.extend(self.pending.popleft())
        self.more.hide()
        self.reveal.hide()
        self.on_done, self.on_speech = on_done, on_speech
        if on_done and not all_parts:
            self.transcript.set_waiting(True)
            self.reply_timer.start(pause_ms(self.speech[0]))
        else:
            while self.speech:
                self.show_part(immediate=True)

    def show_part(self, *, immediate=False):
        self.reply_timer.stop()
        if not self.speech:
            return
        part = self.speech.popleft()
        self.history[-1]['content'] += part
        text = (part.strip() if self.history[-1].get('web_search') or self.history[-1].get('local_reference')
                else display_part(part, self.history[-2]['content']))
        self.transcript.assistant(text)
        first, self.on_first = self.on_first, None
        if first:
            first()
        if self.on_speech:
            self.on_speech(text)
        if self.speech:
            if not immediate:
                self.reply_timer.start(pause_ms(self.speech[0]))
            return
        self.transcript.set_waiting(False)
        for button in (self.more, self.reveal):
            button.setVisible(bool(self.pending))
        done = self.on_done
        self.on_done = self.on_speech = None
        if done:
            done()

    def discard_tail(self):
        self.reply_timer.stop()
        if self.speech and self.history and not self.history[-1]['content']:
            del self.history[-2:]
        self.on_first = None
        self.speech.clear()
        self.on_done = self.on_speech = None
        self.transcript.set_waiting(False)
        self.pending.clear()
        self.more.hide()
        self.reveal.hide()

    def clear(self):
        self.discard_tail()
        self.last_input = b''
        self.history.clear()
        self.transcript.clear()
        self.info.clear()

    def restore_prompt(self, reason, editor, question):
        # Leave a visible gap, never a fake answer in the request history.
        self.transcript.appendPlainText(reason + '，本条提问不带入后续对话。')
        if not editor.toPlainText().strip():
            editor.setPlainText(question)

    def start_from(self, pairs):
        """Display the agreed setup in full, without treating it as a reply from this version."""
        self.history.extend(shared_history(pairs))
        self.transcript.appendPlainText('共同前文')
        for question, answer in pairs:
            self.transcript.user(question)
            self.transcript.assistant(answer)
        self.transcript.appendPlainText('从这里开始对照试聊')


class TrialInspectionDialog(QDialog):
    def __init__(self, parent, result, reports):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 本轮参考预览')
        self.resize(810 if len(reports) == 2 else 490, 345)
        layout = QVBoxLayout(self)
        self.result = label(result)
        self.result.setStyleSheet('font-weight: 600; font-size: 15px; color: #804829;')
        layout.addWidget(self.result)
        row = QHBoxLayout()
        self.views = []
        for pane, report in zip(parent.panes, reports):
            column = QVBoxLayout()
            column.addWidget(label(pane.title))
            view = QPlainTextEdit(readOnly=True)
            view.setAccessibleName(pane.title + '本轮参考预览')
            view.setPlainText(report)
            self.views.append(view)
            column.addWidget(view, 1)
            row.addLayout(column, 1)
        layout.addLayout(row, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(label('仅在本机核对，未发送、未联网、未保存。模型如何回答要以实际试聊为准。'), 1)
        close = QPushButton('返回试聊')
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        layout.addLayout(bottom)


class TrialDialog(QDialog):
    def __init__(self, parent, candidate=None, *, private_note=None, common=(), scenario=None):
        super().__init__(parent)
        if not author_workspace():
            raise StoreError('当前工作区不能试用作者候选。')
        if isinstance(candidate, NoteTrial) or (candidate and private_note):
            raise StoreError('单条试聊只能从作者笔记单独打开。')
        if common and (private_note or not candidate):
            raise StoreError('只能在两个公开版本的对照试聊中使用共同前文。')
        current = Preview.current()
        self.scenario = scenario
        if scenario is not None:
            if (type(scenario) is not Scenario or common or private_note or type(candidate) is not Preview
                    or not trial_settings(current, candidate)[0]):
                raise StoreError('已存情境只能单独用于两份不同的公开设定。')
            ScenarioStore(AuthorLibrary()).check(scenario)
            common = scenario.pairs
        self.allow_note = None
        self.used_note = False
        if private_note:
            candidate = NoteTrial.for_note(current, private_note)
        self.setWindowTitle('八千代 · 单条对照试聊' if private_note else '八千代 · 新用户试聊')
        self.resize(910 if candidate else 570, 695 if private_note else 610)
        self.setStyleSheet('QPushButton:disabled, QPushButton#primary:disabled { background: #f3efeb;'
                           'border-color: #e6dfda; color: #948880; }'
                           'QPlainTextEdit { background: #fff; border: 1px solid #e3d9cf;'
                           'border-radius: 7px; padding: 5px; }'
                           'QPlainTextEdit:focus { border-color: #c78258; }')
        self.worker = self.destination = None
        self.last = ''
        self.transport = profile(config.load())
        if scenario:
            scenario.validate(self.transport['api_key'])
        self.common = shared_turns(shared_history(common), self.transport['api_key']) if common else ()
        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self.collect)
        layout = QVBoxLayout(self)
        name = PROVIDERS[self.transport['provider']][0]
        if self.transport['provider'] == 'custom':
            try:
                host = urlsplit(self.transport['endpoint']).hostname
            except ValueError:
                host = None
            name += ' · ' + (host or '未设置服务地址')
        layout.addWidget(label('使用已保存的 ' + name + ' · ' + self.transport['model'] +
                               '。每次点击只请求所选版本，按服务商规则计费。'))
        if private_note:
            title = label(NOTE_KINDS[private_note.kind] + '　·　' + private_note.title)
            title.setStyleSheet('font-weight: 600; font-size: 15px; color: #804829;')
            layout.addWidget(title)
            self.body = QPlainTextEdit()
            self.body.setReadOnly(True)
            self.body.setPlainText(private_note.text)
            self.body.setMaximumHeight(76)
            self.body.setAccessibleName('仅限本窗口试用的正文')
            layout.addWidget(self.body)
            layout.addWidget(label('匹配词　' + (private_note.topics or '通用')))
            self.allow_note = QCheckBox('仅在本窗口，允许将上面的正文随右侧相关提问发给所选接口')
            layout.addWidget(self.allow_note)
            layout.addWidget(label('两边都不带日常聊天、成长记录或其他笔记。标题、匹配词和出处留在本机。'
                                   '试聊不会改变日常开关或公开文稿。'))
        elif scenario:
            self.setWindowTitle('八千代 · 情境对照试聊')
            layout.addWidget(label(f'两版共用 {len(self.common)} 轮手写前文。点发送才会把前文和问题发给当前接口。'
                                   '原题的首轮评价会关联这份情境，改问别的或继续聊会单独记录。'))
        elif self.common:
            self.setWindowTitle('八千代 · 同一前文对照试聊')
            layout.addWidget(label(f'两边共用开头 {len(self.common)} 轮，之后各自继续。重新试聊会回到共同前文。'
                                   '关闭后回到原窗口，不保存这段前文。'))
        else:
            layout.addWidget(label('不带日常聊天、私人资料、成长记录或作者试用条目。' +
                                   ('两边各自保留上下文，只有主动保存的评价会留下。' if candidate else '试聊内容在关闭后清空。')))
        comparison = QGridLayout()
        comparison.setRowStretch(2, 1)
        self.left = TrialPane('当前版', current, comparison, 0)
        self.right = TrialPane('候选版', candidate, comparison, 1) if candidate else None
        self.comparison = comparison_id(self.left.preview, candidate, self.transport['provider'], self.transport['model'])
        self.setting_pair = trial_settings(current, candidate)
        self.blind = None
        self.context_button = None
        self.scenario_button = None
        self.blind_first = ''
        self.masked = False
        if self.comparison and not private_note:
            self.versions = {'current': current, 'candidate': candidate}
            options = QHBoxLayout()
            self.blind = QCheckBox('盲评')
            self.blind.setToolTip('发第一句之前可切换。每次重新试聊会重新随机分配 A 和 B。')
            self.blind.toggled.connect(self.set_order)
            options.addWidget(self.blind)
            self.blind_help = label('开始前勾选，随机安排 A、B 两版，隐藏设定和参考资料。')
            options.addWidget(self.blind_help, 1)
            self.unmask = QPushButton('揭晓版本')
            self.unmask.clicked.connect(self.reveal_versions)
            self.unmask.hide()
            options.addWidget(self.unmask)
            if not self.common:
                self.scenario_button = QPushButton('选用情境')
                self.scenario_button.clicked.connect(self.choose_scenario)
                options.addWidget(self.scenario_button)
                self.context_button = QPushButton('共同前文')
                self.context_button.setToolTip('手写前文或选用一边已显示的对话，在新窗口从同一处接着聊。')
                self.context_button.clicked.connect(self.compare_from_context)
                options.addWidget(self.context_button)
            layout.addLayout(options)
        self.reviewed = None
        self.panes = [self.left] + ([self.right] if self.right else [])
        for pane in self.panes:
            if self.common:
                pane.start_from(self.common)
            pane.send_button.clicked.connect(lambda checked=False, p=pane: self.send(p))
            pane.more.clicked.connect(lambda checked=False, p=pane: self.advance(p))
            pane.reveal.clicked.connect(lambda checked=False, p=pane: self.advance(p, all_parts=True))
        layout.addLayout(comparison, 1)
        self.message = QPlainTextEdit()
        self.message.setMaximumHeight(84)
        self.message.setPlaceholderText('输入试聊内容。只发送你愿意交给所选服务的文字。')
        compose = QHBoxLayout()
        compose.addWidget(self.message, 1)
        self.inspect = QPushButton('预览本轮')
        self.inspect.setToolTip('本机检查这句话会带上哪些资料和习惯，不请求模型。')
        self.inspect.clicked.connect(self.inspect_message)
        review = QVBoxLayout()
        review.addWidget(self.inspect)
        self.compare_rewrite = QPushButton('对照改写')
        self.compare_rewrite.clicked.connect(self.view_rewrites)
        review.addWidget(self.compare_rewrite)
        compose.addLayout(review)
        layout.addLayout(compose)
        controls = QHBoxLayout()
        self.status = label('按各自的聊天习惯分段。接着说或立即看完不再请求模型。')
        controls.addWidget(self.status, 1)
        self.stop = QPushButton('停止等待')
        self.stop.clicked.connect(self.cancel)
        self.stop.hide()
        controls.addWidget(self.stop)
        self.pick = QPushButton('从评价选题')
        self.pick.clicked.connect(self.pick_sample)
        controls.addWidget(self.pick)
        self.evaluate = QPushButton('评价本轮')
        self.evaluate.setVisible(bool(self.comparison))
        self.evaluate.clicked.connect(self.review_trial)
        controls.addWidget(self.evaluate)
        self.repeat = QPushButton('填入上一句')
        self.repeat.setEnabled(False)
        self.repeat.clicked.connect(lambda: self.message.setPlainText(self.last))
        controls.addWidget(self.repeat)
        self.reset = QPushButton('重新试聊')
        self.reset.clicked.connect(self.restart)
        controls.addWidget(self.reset)
        close = QPushButton('完成')
        close.clicked.connect(self.reject)
        controls.addWidget(close)
        layout.addLayout(controls)
        self.message.textChanged.connect(self.update_repeat)
        if self.allow_note is not None:
            self.right.send_button.setText('发给候选版 · 单条试用')
            self.right.send_button.setToolTip('勾选上方的临时试用后才可以发送。')
            self.right.send_button.setEnabled(False)
            self.allow_note.toggled.connect(self.allow_changed)
            self.status.setText('请先审阅正文。取消勾选会清空两边的试聊。')
        self.update_repeat()
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        if scenario:
            self.message.setPlainText(scenario.question)
            self.status.setText('已填入追问，尚未发送。请先核对前文。')
        self.message.setFocus()

    def started(self):
        return any(len(p.history) > len(self.common) * 2 for p in self.panes)

    def set_order(self, hidden):
        if self.destination or self.started():
            return
        self.blind_first = choice(('current', 'candidate')) if hidden else ''
        self.masked = hidden
        self.identify_sides()
        self.update_repeat()
        self.status.setText('本轮只显示 A 和 B。可以用“填入上一句”问两边同一个问题。' if hidden
                            else '每次手动发送一边，两边分别保留对话。')

    def identify_sides(self):
        names = {'current': '当前版', 'candidate': '候选版'}
        for pane, letter, version in zip(self.panes, 'AB', trial_order(self.blind_first)):
            title = names[version]
            if self.blind_first:
                title = letter if self.masked else letter + ' · ' + title
            pane.identify(title, self.versions[version], hidden=self.masked)
        if self.masked:
            self.blind_help.setText('保存本轮评价后揭晓。提前揭晓后，后续评价按普通对照记录。')
        elif self.blind_first:
            self.blind_help.setText('版本已揭晓。点“重新试聊”再次随机分配，或在新一轮开始前取消盲评。')
        else:
            self.blind_help.setText('开始前勾选，随机安排 A、B 两版，隐藏设定和参考资料。')
        self.unmask.setVisible(self.masked)
        self.inspect.setToolTip('揭晓版本后可以预览本轮参考。' if self.masked else
                                '本机检查这句话会带上哪些资料和习惯，不请求模型。')

    def reveal_versions(self):
        if self.destination or not self.masked:
            return
        self.masked = False
        self.identify_sides()
        self.update_repeat()
        self.status.setText('版本已揭晓。继续对话会保留左右顺序，重新试聊会重新随机分配。')

    def allow_changed(self, checked):
        if not checked:
            self.cancel()
            self.restart()
            self.status.setText('已停止试用并清空两边的对话。已发送的内容无法撤回。')
        else:
            self.status.setText('可用同一句话分别试聊。右侧回复下方会显示有没有用到笔记。')
        self.right.send_button.setEnabled(checked and self.destination is None)
        self.update_repeat()

    def update_repeat(self):
        available = not self.message.toPlainText() and self.destination is None
        if self.context_button is not None:
            self.context_button.setEnabled(not self.destination)
            self.scenario_button.setEnabled(not self.destination)
        if self.blind is not None:
            started = self.started()
            self.blind.setEnabled(not self.destination and not started)
            self.unmask.setEnabled(not self.destination and started)
        self.inspect.setEnabled(not self.masked and not self.destination and bool(self.message.toPlainText().strip()))
        self.pick.setEnabled(available)
        self.repeat.setEnabled(bool(self.last) and available)
        ready = self.ready_turn()
        saved = self.reviewed and self.reviewed[0] == len(self.left.history) // 2
        pending = any(p.pending for p in self.panes)
        relevant = self.allow_note is None or self.used_note
        self.compare_rewrite.setEnabled(bool(ready and not self.masked))
        self.compare_rewrite.setToolTip('揭晓版本后才可核对改写。' if self.masked else
                                       '看完回复后，可在本机查看同一问题的改写。对照试聊需每轮提问相同。')
        self.evaluate.setEnabled(bool(self.comparison and ready and not saved))
        if not relevant:
            self.evaluate.setToolTip('右侧至少有一轮用到这条笔记后才能评价。')
        elif pending:
            self.evaluate.setToolTip('先看完两边的回复，再评价本轮。')
        elif saved and ready:
            self.evaluate.setToolTip('已记录这轮对比，可从评价选题里修改。')
        elif ready and self.input_basis():
            self.evaluate.setToolTip(TRIAL_INPUTS[self.input_basis()])
        else:
            self.evaluate.setToolTip('两边每轮提问相同时，可以私存本轮评价。含联网或原句核对的试聊请先重新开始。')

    def choose_scenario(self):
        if self.destination or self.scenario_button is None:
            return
        from app.ui.ai_scenarios import ScenarioDialog
        try:
            picker = ScenarioDialog(self, AuthorLibrary(), pick=True, key=self.transport['api_key'])
            try:
                if picker.exec() != QDialog.Accepted or not picker.selected:
                    return
                self.open_comparison(scenario=picker.selected)
            finally:
                picker.deleteLater()
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))

    def compare_from_context(self):
        if self.destination or self.context_button is None:
            return
        from app.ui.ai_trial_context import TrialContextDialog
        sources = [(p.title, p.history) for p in self.panes if p.history and not p.pending]
        picker = TrialContextDialog(self, sources, self.transport['api_key'])
        try:
            if picker.exec() != QDialog.Accepted or not picker.pairs:
                return
            common = picker.pairs
        finally:
            picker.deleteLater()
        self.open_comparison(common=common)

    def open_comparison(self, *, common=(), scenario=None):
        try:
            dialog = TrialDialog(self, self.versions['candidate'], common=common, scenario=scenario)
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        try:
            if self.masked and dialog.blind is not None:
                dialog.blind.setChecked(True)
            if not scenario:
                dialog.message.setPlainText(self.message.toPlainText())
            dialog.exec()
        finally:
            dialog.deleteLater()

    def inspect_message(self):
        question = self.message.toPlainText().strip()
        if self.destination or self.masked or not question:
            return
        sides = []
        for pane in self.panes:
            allowed = pane is self.left or self.allow_note is None or self.allow_note.isChecked()
            sides.append((pane.preview if allowed else None, pane.history, bool(pane.pending)))
        try:
            if self.scenario:
                ScenarioStore(AuthorLibrary()).check(self.scenario)
            result, reports = inspect_trial(sides, question, self.transport)
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        except OSError:
            self.status.setText('未能读取本机资料，请检查后再预览。')
            return
        dialog = TrialInspectionDialog(self, result, reports)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def advance(self, pane, *, all_parts=False):
        if self.destination or not pane.pending:
            return
        self.destination = pane
        self.begin_wait(pane)
        pane.advance(all_parts=all_parts, on_done=self.delivered)

    def input_basis(self):
        """Only a categorical result goes into the optional review."""
        left, right = self.left, self.right
        if not right or not left.last_input or not right.last_input or not comparable_turn(left.history, right.history):
            return ''
        if left.last_input == right.last_input:
            return 'equal'
        return 'setting' if left.history[:-2] == right.history[:-2] else 'history'

    def ready_turn(self):
        if (self.destination or not self.started() or any(p.pending for p in self.panes)
                or (self.allow_note is not None and not self.used_note)):
            return False
        return comparable_turn(self.left.history, self.panes[-1].history)

    def scenario_id(self):
        if (self.scenario and self.input_basis() in ('setting', 'equal') and self.setting_pair[0]
                and all(self.scenario.matches_turn(p.history[:-2], p.history[-2]['content']) for p in self.panes)):
            return self.scenario.uid
        return ''

    def view_rewrites(self):
        if self.masked or not self.ready_turn():
            return
        from app.ai_tuning import latest_pair
        from app.ui.ai_replay import RewriteDialog
        if not all(latest_pair(pane.history) for pane in self.panes):
            self.status.setText('这轮内容不适合在作者库里对照。')
            return
        question = self.left.history[-2]['content']
        try:
            rewrites = AuthorLibrary().matching_rewrites(question, scenario_id=self.scenario_id())
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        if not rewrites:
            self.status.setText('这份情境还没有改写。可以在对话评价里补写。' if self.scenario_id()
                                else '作者库里还没有这句提问的改写。可以在对话评价里补写。')
            return
        replies = [(p.title, p.history[-1]['content']) for p in self.panes]
        dialog = RewriteDialog(self, question, replies, rewrites)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def review_trial(self):
        if not self.evaluate.isEnabled() or not self.comparison:
            return
        from app.ui.ai_samples import SampleDialog
        left, right = self.left.history, self.right.history
        if not comparable_turn(left, right):
            return
        if self.setting_pair[0] and self.setting_pair != trial_settings(self.versions['current'], self.versions['candidate']):
            self.status.setText('试聊期间公开设定已有变化，请重新打开试聊后再评价。')
            return
        # Store results in version order, even when the left column is the candidate.
        answers = dict(zip(trial_order(self.blind_first), (left[-1]['content'], right[-1]['content'])))
        draft = ConversationSample(left[-2]['content'], answers['current'], alternative=answers['candidate'],
                                   comparison=self.comparison, turn=len(left) // 2, inputs=self.input_basis(),
                                   scenario_id=self.scenario_id(),
                                   current_setting=self.setting_pair[0], candidate_setting=self.setting_pair[1],
                                   blind_first=self.blind_first if self.masked else '', common_turns=len(self.common),
                                   provider=self.transport['provider'])
        try:
            dialog = SampleDialog(self, draft=draft, presented_first=self.blind_first)
        except StoreError as exc:
            self.status.setText(str(exc))
            return
        try:
            if dialog.exec() == QDialog.Accepted:
                self.reviewed = (draft.turn, draft.uid)
                if self.masked:
                    self.reveal_versions()
                self.update_repeat()
                self.status.setText('盲评已保存。版本已揭晓，左右顺序保持不变。' if draft.blind_first
                                    else '本轮评价已保存在作者资料库。')
        finally:
            dialog.deleteLater()

    def pick_sample(self):
        if self.destination or self.message.toPlainText():
            return
        from app.ui.ai_samples import SampleDialog
        from app.ui.ai_replay import BlindQuestionDialog
        try:
            dialog = BlindQuestionDialog(self) if self.masked else SampleDialog(self, comparison=self.comparison)
        except (StoreError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        try:
            if dialog.exec() == QDialog.Accepted:
                self.message.setPlainText(dialog.selected_question)
                context = (self.context_button is not None and not self.started()
                           and needs_trial_context(dialog.selected_question))
                self.status.setText('只填入了追问。可以点“共同前文”手填之前的对话。' if context else
                                    '已填入问题，未发送。请确认已删去私人信息。')
                self.message.setFocus()
            if self.reviewed and not self.masked and not any(row.uid == self.reviewed[1] for row in dialog.all_rows):
                self.reviewed = None
                self.update_repeat()
        finally:
            dialog.deleteLater()

    def restart(self, *, closing=False):
        if self.destination:
            return
        if closing:
            self.common = ()
            self.scenario = None
        for pane in self.panes:
            pane.clear()
            if self.common:
                pane.start_from(self.common)
        self.last = ''
        self.used_note = False
        self.reviewed = None
        if not closing and self.blind is not None and self.blind.isChecked():
            self.set_order(True)
        if self.scenario and not self.message.toPlainText():
            self.message.setPlainText(self.scenario.question)
        self.update_repeat()
        self.status.setText('已回到共同前文。' if self.common else '已清空这次试聊。')

    def send(self, pane):
        from app.ui.ai_assistant import ChatWorker
        question = self.message.toPlainText().strip()
        if self.destination or not question:
            return
        if pane is self.right and self.allow_note is not None and not self.allow_note.isChecked():
            self.status.setText('请先审阅正文，勾选本次试用后再发送。')
            return
        route = trial_route(question, pane.history, bool(pane.pending), self.transport['api_key'])
        if route.kind in ('continue', 'finish'):
            self.message.clear()
            self.advance(pane, all_parts=route.kind == 'finish')
            return
        if route.kind == 'stop':
            pane.discard_tail()
            self.message.clear()
            self.status.setText('已停止。未显示的部分不会进入后续对话。')
            return
        if route.kind == 'blocked':
            self.status.setText('这条消息未发送。请在日常对话页处理本机操作和私人记忆。')
            return
        if route.kind == 'local':
            pane.add(question, route.value, local_reference=True)
            pane.info.setText('普通客户端不含开发版原句库。')
            self.last = question
            self.message.clear()
            self.status.setText('本地核对，未发给模型。')
            return
        query = route.value if route.kind == 'search' else None
        if not self.transport['api_key']:
            self.status.setText('请先在日常对话页保存 API 配置。')
            return
        try:
            if self.scenario:
                ScenarioStore(AuthorLibrary()).check(self.scenario)
            prefs = pane.preview.preferences(self.transport)
        except StoreError as exc:
            self.status.setText(str(exc))
            return
        if query is not None:
            try:
                validate_query(query, prefs)
            except ValueError as error:
                self.status.setText(str(error))
                return
        history = pane.history + [{'role': 'user', 'content': question}]
        self.worker = ChatWorker(history, prefs, query=query)
        self.question, self.destination = question, pane
        try:
            self.worker.start()
        except RuntimeError:
            self.worker = self.destination = None
            self.status.setText('请求未能启动。')
            return
        self.message.clear()
        pane.transcript.user(question)
        self.begin_wait(pane)
        self.timer.start()

    def begin_wait(self, pane):
        pane.transcript.set_waiting(True)
        if self.allow_note is not None:
            self.allow_note.setEnabled(False)
        for item in self.panes:
            item.send_button.setEnabled(False)
            item.more.setEnabled(False)
            item.reveal.setEnabled(False)
        self.reset.setEnabled(False)
        self.stop.show()
        self.status.setText(pane.title + '正在回复…')
        self.update_repeat()

    def finish(self):
        self.timer.stop()
        if self.destination:
            self.destination.transcript.set_waiting(False)
        self.worker = self.destination = None
        self.stop.hide()
        for item in self.panes:
            item.send_button.setEnabled(True)
            item.more.setEnabled(True)
            item.reveal.setEnabled(True)
        if self.allow_note is not None:
            self.allow_note.setEnabled(True)
            self.right.send_button.setEnabled(self.allow_note.isChecked())
        self.reset.setEnabled(True)
        self.update_repeat()

    def cancel(self):
        if self.worker:
            self.worker.control.cancel()
            self.destination.restore_prompt('已停止等待', self.message, self.question)
            self.finish()
            self.status.setText('已停止等待。本轮未加入试聊，已发送的请求仍可能计费。')
        elif self.destination:
            pane = self.destination
            if pane.on_first:
                pane.restore_prompt('第一句显示前已停止', self.message, self.question)
                self.status.setText('已停止。已发送的请求仍可能计费。')
            else:
                self.status.setText('已停止。只保留已经显示的内容。')
            pane.discard_tail()
            self.finish()

    def collect(self):
        worker, pane = self.worker, self.destination
        if worker is None or worker.is_alive():
            return
        self.timer.stop()
        self.worker = None
        try:
            if not worker.result or worker.error:
                pane.restore_prompt('未收到回复', self.message, self.question)
                self.status.setText(worker.error or '没有收到回复。')
                return
            if worker.query is not None:
                pane.add(self.question, worker.result.text, user_visible=True, web_search=True)
                for src in worker.result.sources:
                    pane.transcript.appendPlainText(f'[{src.number}] {src.title} {src.url}')
                pane.info.setText('联网只使用查询和公开的搜索提示。')
                self.last = self.question
            else:
                refs = worker.growth.references
                used = False
                details = list(refs.edition_labels()) + list(refs.knowledge)
                if self.allow_note is not None and pane is self.right:
                    used = bool(refs.author_notes)
                    details.insert(0, '已附这条笔记' if used else '本轮未附笔记')
                if refs.outlook:
                    details.append(refs.outlook)

                def heard():
                    self.last = self.question
                    self.used_note = self.used_note or used
                    pane.info.setText('本轮参考　' + ('、'.join(details) or '基础设定'))

                pane.add(self.question, worker.result, one_sentence=worker.growth.one_sentence,
                         more_room=worker.growth.more_room, trial_input=worker.growth.trial_input,
                         user_visible=True, on_done=self.delivered, on_first=heard)
            if not pane.speech:
                self.delivered()
        finally:
            if self.destination and not pane.speech:
                self.finish()

    def delivered(self):
        pane = self.destination
        self.finish()
        if pane.pending:
            self.status.setText(pane.title + '还有下文。可以直接接话，未显示的部分不会带入下一轮。')
        elif self.comparison and self.input_basis():
            self.status.setText(TRIAL_INPUTS[self.input_basis()])
        else:
            self.status.setText('已回复。可点“填入上一句”在另一边比较。' if self.right else '已回复。')

    def done(self, result):
        self.cancel()
        self.restart(closing=True)
        self.message.clear()
        self.question = ''
        if self.allow_note is not None:
            self.body.clear()
        self.transport.clear()
        super().done(result)
