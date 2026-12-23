"""Small standalone AI chat and preference dialog."""
from collections import deque
from concurrent.futures import CancelledError
from threading import Thread

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QTextCursor, QDesktopServices
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QTabWidget,
                               QWidget, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QMessageBox, QComboBox, QMenu, QCheckBox)

from app.ai_assistant import (PUBLIC_RULES, CURRENT_TOOL_CAPABILITIES,
                              complete, preferences, private_preferences, save_preferences, transport_preferences)
from app.ai_private import FIELDS, merge_edits
from app.ai_personal_context import private_field
from app.ai_plans import local_plan_turn
from app.ai_providers import PROVIDERS
from app.ai_baseline import MODES, author_workspace, combined_habits, personal_settings
from app.ai_habit_context import SCOPES
from app.ai_edition import PUBLIC_HEADING, Preview, base_signature
from app.ai_growth import GrowthTurn
from app.ai_learning import current_nickname, habit_note, habit_record, mixed_note, plan_date, record_label
from app.ai_memory_requests import memory_request, temporary_scope
from app.ai_memory_store import MemoryStore, NotebookSnapshot, StoreError, review_rows
from app.ai_voice import HABIT_NAMES, habit_label, scoped_key
from app.ai_http import RequestControl
from app.ai_persona import persona_prompt, STYLE_OPTIONS
from app.ui.ai_pet import AIPetWidget
from app.ui.ai_forget import MemoryRemovalDialog
from app.ui.ai_growth import GrowthDialog
from app.ui.ai_reference import ReferencePage
from app.ui.ai_transcript import ChatTranscript
from app.ai_knowledge import knowledge_text, OUTLOOK_HEADING, SOURCES_HEADING
from app.ai_memory import (MEMORY_LIMIT, MEMORY_SCOPES, memory_for_chat, memory_scope,
                           requested_note, scoped_line, with_note)
from app.ai_dialogue_examples import load_dialogue_examples, local_quote_reply
from app.ai_reply import (continue_reply, delivery_batches, display_part, finish_reply, next_question, pause_ms,
                          question_waiting, reply_interruption)
from app.ai_actions import parse_action
from app.ai_search import search, search_query, validate_query, safe_link
from app.ui.ai_actions import AssistantActions


class MemoryScopePicker(QComboBox):
    """Edit the text itself so that undo, cancel and both editors stay in sync."""
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.addItem('所有普通对话', '')
        for scope in MEMORY_SCOPES:
            self.addItem(scope, scope)
        self.setToolTip('每条记忆写一行。请把光标放在要设置的那一行。')
        self.activated.connect(self.apply_scope)
        editor.cursorPositionChanged.connect(self.sync)
        editor.selectionChanged.connect(self.sync)
        editor.textChanged.connect(self.sync)
        self.sync()

    def sync(self):
        cursor = self.editor.textCursor()
        block = cursor.block()
        self.setEnabled(not self.editor.isReadOnly() and block.position() <= cursor.selectionStart() and
                        cursor.selectionEnd() < block.position() + block.length())
        self.setCurrentIndex(self.findData(memory_scope(block.text())))

    def apply_scope(self, index):
        if not self.isEnabled():
            return
        cursor = self.editor.textCursor()
        line = cursor.block().text()
        changed = scoped_line(line, self.itemData(index))
        if changed != line:
            cursor.movePosition(QTextCursor.StartOfBlock)
            cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
            cursor.insertText(changed)
            self.editor.setTextCursor(cursor)
        self.editor.setFocus()


def memory_scope_row(layout, editor):
    row = QHBoxLayout()
    row.addWidget(QLabel('当前行用于'))
    picker = MemoryScopePicker(editor)
    row.addWidget(picker)
    row.addWidget(QLabel('每条一行，按聊天关键词匹配'), 1)
    layout.addLayout(row)
    return picker


class PrivateNotice(QWidget):
    """Point to a skipped line without rewriting, copying or saving the user's draft."""
    def __init__(self, **editors):
        super().__init__(next(iter(editors.values())).parentWidget())
        self.editors = editors
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.reason = QLabel()
        self.reason.setWordWrap(True)
        self.reason.setTextFormat(Qt.PlainText)
        self.reason.setStyleSheet('color: #9a4b19;')
        layout.addWidget(self.reason, 1)
        self.locate = QPushButton('定位')
        self.locate.setAutoDefault(False)
        self.locate.clicked.connect(self.select_line)
        layout.addWidget(self.locate)
        for editor in editors.values():
            editor.textChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.issues = []
        for field, editor in self.editors.items():
            value = editor.text() if field == 'user_name' else editor.toPlainText()
            private_field(field, value, skipped=self.issues)
        self.setVisible(bool(self.issues))
        self.index = 0
        self.focused = False
        self.show_reason()

    def show_reason(self):
        if not self.issues:
            self.reason.clear()
            return
        issue = self.issues[self.index]
        count = len(self.issues)
        position = f'（{self.index + 1}/{count}）' if count > 1 else ''
        self.reason.setText(f'{issue.label()}可能{issue.reason}。保存时保留原文，聊天时跳过。{position}')
        self.locate.setText('定位下一处' if count > 1 and self.focused else '定位')

    def select_line(self):
        if not self.issues:
            return
        if self.focused:
            self.index = (self.index + 1) % len(self.issues)
        issue = self.issues[self.index]
        editor = self.editors[issue.field]
        editor.setFocus()
        if issue.field == 'user_name':
            editor.selectAll()
        else:
            block = editor.document().findBlockByNumber(issue.number - 1)
            if block.isValid():
                cursor = QTextCursor(block)
                cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                editor.setTextCursor(cursor)
                editor.ensureCursorVisible()
        self.focused = True
        self.show_reason()


class MixedNoteDialog(QDialog):
    """An explicit local review. Only the separate save action writes to the two growth books."""
    def __init__(self, proposals, parent=None):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 分开记住')
        self.resize(560, 424)
        self.handwritten = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(9)
        heading = QLabel('分开记住')
        heading.setStyleSheet('font-weight: 600; font-size: 17px;')
        layout.addWidget(heading)
        intro = QLabel('保存到本机成长记录，各接口共享。聊天时只发送用得上的记忆和交流提示。'
                       + ('\n标有“待确认”的内容会等你核对后再用。' if any(
                           r.state == 'pending' for r in proposals) else ''))
        intro.setWordWrap(True)
        intro.setStyleSheet('color: #735e51;')
        layout.addWidget(intro)
        self.sections = {}
        for book, title in (('memories', '偏好与经历'), ('habits', '交流习惯')):
            lines = []
            for r in proposals:
                if r.book != book:
                    continue
                state = '待确认　' if r.state == 'pending' else ''
                if book == 'habits':
                    text = habit_label(r.key, r.enabled) + '\n原话　' + r.evidence
                else:
                    kind = record_label(r) if r.kind == 'event' else '称呼' if r.key == 'name' else '偏好'
                    day = plan_date(r)
                    text = kind + ('　约在 ' + day if day else '') + '　' + r.text
                lines.append(state + text)
            label = QLabel(title + '   ·   ' + str(len(lines)) + ' 条')
            label.setStyleSheet('color: #784c2b; font-weight: 600;')
            layout.addWidget(label)
            section = QPlainTextEdit(readOnly=True)
            section.setAccessibleName(title)
            section.setStyleSheet('QPlainTextEdit { background: #fffefd; border: 1px solid #e0d7cf;'
                                  ' border-radius: 7px; padding: 8px; font-size: 14px; }')
            section.setPlainText('\n\n'.join(lines))
            layout.addWidget(section, 1)
            self.sections[book] = section
        row = QHBoxLayout()
        self.manual = QPushButton('改用手写记忆')
        self.manual.clicked.connect(self.edit_instead)
        row.addWidget(self.manual)
        row.addStretch()
        self.back = QPushButton('返回修改')
        self.back.clicked.connect(self.reject)
        row.addWidget(self.back)
        self.save_button = QPushButton('分开保存')
        self.save_button.setObjectName('primary')
        self.save_button.clicked.connect(self.accept)
        row.addWidget(self.save_button)
        layout.addLayout(row)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.back.setFocus()

    def edit_instead(self):
        self.handwritten = True
        self.reject()


class PrivateConflictDialog(QDialog):
    """Only the conflicting field is shown. This decision never triggers a provider call."""
    _LABELS = {'user_name': '称呼', 'persona': '相处偏好', 'memory': '手写记忆', 'style': '聊天风格'}

    def __init__(self, field, local, current, parent=None):
        super().__init__(parent)
        self.setWindowTitle('核对' + self._LABELS[field])
        self.resize(630, 340 if field in ('memory', 'persona') else 215)
        self.choice = None
        layout = QVBoxLayout(self)
        info = QLabel('两处都改过' + self._LABELS[field] + '。请选一份继续保存，或取消后再编辑。')
        info.setWordWrap(True)
        layout.addWidget(info)
        columns = QHBoxLayout()
        layout.addLayout(columns, 1)
        for title, text in (('本窗口的修改', local), ('最新保存的内容', current)):
            column = QVBoxLayout()
            columns.addLayout(column, 1)
            column.addWidget(QLabel(title))
            value = QPlainTextEdit(readOnly=True)
            value.setAccessibleName(title)
            value.setPlainText(STYLE_OPTIONS[text][0] if field == 'style' else text)
            value.setPlaceholderText('已清空')
            column.addWidget(value)
        row = QHBoxLayout()
        self.cancel = QPushButton('取消')
        self.local = QPushButton('保留本窗口的修改')
        self.latest = QPushButton('采用最新保存的内容')
        self.cancel.clicked.connect(self.reject)
        self.local.clicked.connect(lambda: self.choose(local))
        self.latest.clicked.connect(lambda: self.choose(current))
        row.addWidget(self.cancel)
        row.addStretch()
        row.addWidget(self.local)
        row.addWidget(self.latest)
        for button in (self.cancel, self.local, self.latest):
            button.setAutoDefault(False)
        layout.addLayout(row)

    def choose(self, value):
        self.choice = value
        self.accept()


class MemoryDialog(QDialog):
    """Review the actual local notes before committing an edit."""
    def __init__(self, current, *, suggestion='', last_message='', removing=False, parent=None):
        super().__init__(parent)
        self.setWindowTitle('私人记忆')
        self.resize(570, 540)
        layout = QVBoxLayout(self)
        explanation = QLabel('普通聊天会把适用的记忆发给所选服务。未标记的行默认用于所有话题。\n' +
                             ('请手动改好后保存。更改后，当前窗口的旧对话仍可见，后续不会再发送。'
                              if removing else '删除记忆后，旧消息中可能还有原话。点“新对话”可清空当前聊天。'))
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        search = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText('查找已写下的记忆')
        self.query.returnPressed.connect(self.find_next)
        search.addWidget(self.query)
        find = QPushButton('查找下一处')
        find.clicked.connect(self.find_next)
        search.addWidget(find)
        layout.addLayout(search)
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText('写下希望八千代以后还记得的事，每件事一行。')
        self.editor.setPlainText(current)
        self.scope = memory_scope_row(layout, self.editor)
        layout.addWidget(self.editor, 2)
        self.private_notice = PrivateNotice(memory=self.editor)
        layout.addWidget(self.private_notice)
        layout.addWidget(QLabel('手写记忆预览 · 以新对话第一句为例，不含成长记录，不会发送'))
        self.example = QLineEdit()
        self.example.setClearButtonEnabled(True)
        self.example.setPlaceholderText('试着输入“今晚看什么电影？”或“想听首歌”')
        layout.addWidget(self.example)
        self.preview = QPlainTextEdit(readOnly=True)
        self.preview.setPlaceholderText('这里会显示这句话匹配的私人记忆')
        self.preview.setMaximumHeight(84)
        layout.addWidget(self.preview, 1)
        self.example.textChanged.connect(self.update_preview)
        self.editor.textChanged.connect(self.update_preview)
        row = QHBoxLayout()
        if last_message and not suggestion:
            self.add_last = QPushButton('加入我上一句')
            self.add_last.clicked.connect(lambda: self.append_note(last_message))
            row.addWidget(self.add_last)
        self.count = QLabel()
        row.addWidget(self.count, 1)
        cancel = QPushButton('取消')
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        self.save_button = QPushButton('保存记忆')
        self.save_button.clicked.connect(self.accept)
        row.addWidget(self.save_button)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        layout.addLayout(row)
        self.editor.textChanged.connect(self.update_count)
        if suggestion:
            self.append_note(suggestion)
        self.update_count()
        self.editor.setFocus()

    def update_preview(self):
        question = self.example.text().strip()
        if not question:
            self.preview.clear()
        elif (memory_request(question) or temporary_scope(question)
              or search_query(question) is not None or parse_action(question) is not None
              or requested_note(question) is not None or local_quote_reply(question) is not None):
            self.preview.setPlainText('此操作不附带私人记忆。')
        else:
            notes = memory_for_chat(self.editor.toPlainText(), question)
            self.preview.setPlainText(notes if notes.strip() else '这句话没有匹配的私人记忆。')

    def find_next(self):
        query = self.query.text().strip()
        if not query:
            return
        self.update_count()
        if not self.editor.find(query):
            self.editor.moveCursor(QTextCursor.Start)
            if not self.editor.find(query):
                self.count.setText('没有找到')
                return
        self.editor.setFocus()

    def append_note(self, text):
        current = self.editor.toPlainText()
        extra = with_note(current, text)[len(current):]
        self.editor.moveCursor(QTextCursor.End)
        if extra:
            self.editor.insertPlainText(extra)
        self.editor.ensureCursorVisible()

    def update_count(self):
        size = len(self.editor.toPlainText())
        self.count.setText(f'{size} / {MEMORY_LIMIT} 字' if size <= MEMORY_LIMIT else f'超出 {size - MEMORY_LIMIT} 字')
        self.save_button.setEnabled(size <= MEMORY_LIMIT)


class ChatWorker(Thread):
    """Own one network request, with no references or callbacks to Qt objects."""

    def __init__(self, history, prefs, *, query=None, base_once=False, history_stamp=None, previous_adjacent=True,
                 previous_feedback='', previous_taste=''):
        super().__init__(daemon=True, name='YachiyoRequest')
        self.control = RequestControl()
        self.query = query
        self.base_once = base_once
        self.previous_adjacent = previous_adjacent
        self.previous_feedback = previous_feedback if query is None and not base_once else ''
        self.previous_taste = previous_taste if query is None and not base_once else ''
        self.base_version = ''
        self.history_stamp = history_stamp
        self.history_notice = ''
        self.result = None
        self.growth = None
        self.error = None
        if query is None:
            self.history = list(history[-1:] if base_once else history)
            self.prefs = dict(prefs)
        else:
            self.history = []
            self.prefs = {key: prefs[key] for key in ('api_key', 'model', 'endpoint', 'style')}

    def _check_history(self):
        """Use the same read as recall, even if another client removed a memory mid-chat."""
        if self.base_once or self.growth.omit:
            return
        previous = self.history_stamp
        if self.growth.snapshot is not None:
            self.history_stamp = self.growth.snapshot.clears
        elif previous is not None and self.growth.mode == 'off':
            # Only a conversation that already used the notebooks can have
            # an old stamp. Pausing must not decrypt either notebook.
            try:
                self.history_stamp = MemoryStore().history_stamp()
            except StoreError:
                self.history_stamp = None
        else:
            self.history_stamp = None
        if previous is not None and previous != self.history_stamp and len(self.history) > 1:
            self.history = self.history[-1:]
            reason = '其他窗口整理了成长记录' if self.history_stamp is not None else '暂时无法核对旧记录'
            self.history_notice = reason + '，本条起不再发送之前的对话。'

    def run(self):
        try:
            self.control.check()
            if self.query is not None:
                self.result = search(self.query, self.prefs, control=self.control)
            else:
                self.growth = GrowthTurn(self.history[-1]['content'], self.prefs, base_once=self.base_once,
                                         previous_adjacent=self.previous_adjacent, previous_feedback=self.previous_feedback,
                                         previous_taste=self.previous_taste)
                self._check_history()
                self.prefs['_growth'] = self.growth
                self.control.check()
                self.result = complete(self.history, self.prefs, control=self.control)
        except CancelledError:
            return
        except (RuntimeError, ValueError, OSError) as exc:
            self.error = str(exc)
        except Exception:
            self.error = '本次请求未完成，请稍后再试。'


class AIAssistantDialog(QDialog):
    def __init__(self, parent=None, *, owner=None):
        super().__init__(parent)
        self.setWindowTitle('八千代 · AI 助手')
        self.resize(1040, 720)
        self.history = []
        self._history_stamp = None
        self.growth_notice = ''
        self.last_references = None
        self.local_actions = AssistantActions(owner, self) if owner is not None else None
        if self.local_actions:
            self.local_actions.finished.connect(self._action_result)
        self.worker = None
        # Only the current request can be collected. A cancelled request may
        # still be resolving a hostname when the user sends another message.
        self.request_timer = QTimer(self)
        self.request_timer.setInterval(30)
        self.request_timer.timeout.connect(self._collect_request)
        self.pending_parts = []
        self.later_batches = deque()
        self.long_reply = False
        self.standalone_reply = False
        self.trial_number = None
        self.reply_timer = QTimer(self)
        self.reply_timer.setSingleShot(True)
        self.reply_timer.setTimerType(Qt.PreciseTimer)
        self.reply_timer.timeout.connect(self._show_part)
        tabs = QTabWidget(self)
        root = QVBoxLayout(self)
        root.addWidget(tabs)

        chat = QWidget()
        chat_layout = QVBoxLayout(chat)
        intro = QLabel('月见八千代 · 陪你聊电影，也聊今晚的心情。')
        intro.setWordWrap(True)
        header = QHBoxLayout()
        header.addWidget(intro, 1)
        self.provider_badge = QLabel()
        header.addWidget(self.provider_badge)
        self.base_once = QCheckBox('仅本条用基础版')
        self.base_once.setToolTip('同一接口只接收本条消息和已定稿的八千代。跳过旧对话和个人调整，本次问答只留在屏幕上。')
        self.base_once.toggled.connect(self._base_mode)
        header.addWidget(self.base_once)
        self.search_once = QCheckBox('仅本条联网搜索')
        self.search_once.setToolTip('请写明片名或搜索对象。只搜索这次输入的问题，不附聊天记录和私人记忆。服务商可能另收搜索费用。')
        self.search_once.toggled.connect(self._search_mode)
        header.addWidget(self.search_once)
        chat_layout.addLayout(header)
        self.transcript = ChatTranscript()
        if author_workspace():
            self.transcript.setContextMenuPolicy(Qt.CustomContextMenu)
            self.transcript.customContextMenuRequested.connect(self._show_transcript_menu)
        self.transcript.setPlaceholderText('配置 API Key 后，在下方和八千代打个招呼吧。')
        if self.local_actions:
            self.transcript.setPlaceholderText('试试“创建房间”“加入房间 1234”或“暂停视频”。本机操作无需 API Key。')
        conversation = QHBoxLayout()
        self.pet = AIPetWidget(self)
        self.pet.setMaximumWidth(360)
        conversation.addWidget(self.pet, 2)
        dialogue = QVBoxLayout()
        dialogue.addWidget(self.transcript, 1)
        delivery = QHBoxLayout()
        self.growth_button = QPushButton('成长记录')
        self.growth_button.setAutoDefault(False)
        self.growth_button.clicked.connect(self.review_growth)
        delivery.addWidget(self.growth_button)
        self.feedback_button = QPushButton('交流反馈')
        self.feedback_button.setAutoDefault(False)
        self.feedback_button.setToolTip('直接调整以后怎么聊，只改本机交流习惯。')
        self.feedback_menu = QMenu(self.feedback_button)
        self._scope_menus = []
        self.feedback_menu.aboutToShow.connect(self._feedback_choices)
        self.feedback_button.setMenu(self.feedback_menu)
        delivery.addWidget(self.feedback_button)
        delivery.addStretch()
        dialogue.addLayout(delivery)
        conversation.addLayout(dialogue, 3)
        chat_layout.addLayout(conversation, 1)
        self.source_bar = QWidget()
        source_row = QHBoxLayout(self.source_bar)
        source_row.setContentsMargins(0, 0, 0, 0)
        source_row.addWidget(QLabel('联网来源'))
        self.sources = QComboBox()
        self.sources.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.sources.setMinimumContentsLength(20)
        source_row.addWidget(self.sources, 1)
        self.open_source = QPushButton('浏览器打开')
        self.open_source.clicked.connect(self._open_source)
        source_row.addWidget(self.open_source)
        self.source_bar.hide()
        self.search_number = 0
        chat_layout.addWidget(self.source_bar)
        self.message = QPlainTextEdit()
        self.message.setAccessibleName('给八千代发消息')
        self.message.setStyleSheet('QPlainTextEdit { background: #fffefd; font-size: 14px; padding: 6px;'
                                   'border: 1px solid #e5dcd4; border-radius: 9px; }'
                                   'QPlainTextEdit:focus { border: 1px solid #c78258; }')
        self.message.setPlaceholderText('输入消息，或输入“记住：我喜欢科幻电影”添加私人记忆')
        self.message.setMaximumHeight(90)
        chat_layout.addWidget(self.message)
        row = QHBoxLayout()
        self.status = QLabel('普通聊天会把对话、私人设定和适用的记忆发给所选 API 服务。')
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        self.cancel_button = QPushButton('停止等待')
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.setToolTip('尝试断开本次请求，不再接收回复。已发送的请求仍可能计费。')
        self.cancel_button.clicked.connect(self._cancel_request)
        self.cancel_button.hide()
        delivery.addWidget(self.cancel_button)
        self.more_button = QPushButton('接着说')
        self.more_button.setObjectName('primary')
        self.more_button.setAutoDefault(False)
        self.more_button.setToolTip('接着听已收到的下一段，不会再请求模型。')
        self.more_button.clicked.connect(self._continue_reply)
        self.more_button.hide()
        delivery.addWidget(self.more_button)
        self.reveal_button = QPushButton('立即看完')
        self.reveal_button.setAutoDefault(False)
        self.reveal_button.clicked.connect(self._reveal_all)
        self.reveal_button.hide()
        delivery.addWidget(self.reveal_button)
        self.stop_reply_button = QPushButton('先说到这')
        self.stop_reply_button.setAutoDefault(False)
        self.stop_reply_button.setToolTip('停止显示剩余的话。下一轮只会记得你已经看到的部分。')
        self.stop_reply_button.clicked.connect(self._stop_reply)
        self.stop_reply_button.hide()
        delivery.addWidget(self.stop_reply_button)
        if self.local_actions:
            self.actions_button = QPushButton('本机操作')
            menu = QMenu(self.actions_button)
            for command in ('创建房间', '加入房间 ', '查看房间号', '离开房间', '播放本地视频',
                            '播放视频链接 ', '继续播放', '暂停播放', '播放进度'):
                menu.addAction(command.strip(), lambda checked=False, cmd=command: self._fill_action(cmd))
            self.actions_button.setMenu(menu)
            row.addWidget(self.actions_button)
        self.memory_button = QPushButton('私人记忆')
        self.memory_button.clicked.connect(lambda: self.review_memory())
        row.addWidget(self.memory_button)
        self.clear_button = QPushButton('新对话')
        self.clear_button.setToolTip('清空本窗口的对话，保留手写记忆和成长记录。')
        self.clear_button.clicked.connect(self.new_conversation)
        row.addWidget(self.clear_button)
        self.send_button = QPushButton('发送')
        self.send_button.setObjectName('primary')
        self.send_button.clicked.connect(self.send_message)
        row.addWidget(self.send_button)
        chat_layout.addLayout(row)
        tabs.addTab(chat, '对话')

        self.api_page = QWidget()
        form = QVBoxLayout(self.api_page)
        form.addWidget(QLabel('服务商'))
        self.provider = QComboBox()
        for name, (title, _, _) in PROVIDERS.items():
            self.provider.addItem(title, name)
        form.addWidget(self.provider)
        form.addWidget(QLabel('接口地址'))
        self.endpoint = QLineEdit()
        self.endpoint.setPlaceholderText('填写兼容 Chat Completions 的完整 HTTPS 地址')
        form.addWidget(self.endpoint)
        form.addWidget(QLabel('模型'))
        self.model = QLineEdit()
        self.model.setPlaceholderText('填写服务商提供的模型名称')
        form.addWidget(self.model)
        form.addWidget(QLabel('API Key'))
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        form.addWidget(self.key)
        self.profile_info = QLabel()
        self.profile_info.setStyleSheet('color: #80583b; padding: 6px 0;')
        self.profile_info.setWordWrap(True)
        form.addWidget(self.profile_info)
        note = QLabel('换服务或地址会开始新对话。所有接口共享本机私人设定、记忆和交流习惯。\n'
                      '普通聊天会发送私人设定、适用的记忆、习惯和近期消息。重提旧话题时，可能再附本次对话中相关的一问一答。\n'
                      '联网搜索只附本条问题和公开角色设定，可能另行计费。\n'
                      'DeepSeek 和千问国内官方接口支持联网。自定义接口仅用于普通聊天。')
        note.setWordWrap(True)
        form.addWidget(note)
        form.addStretch()
        save_api = QPushButton('保存配置')
        save_api.clicked.connect(self.save_settings)
        form.addWidget(save_api)
        tabs.addTab(self.api_page, 'API 配置')

        private = QWidget()
        form = QVBoxLayout(private)
        self.private_info = QLabel()
        self.private_info.setWordWrap(True)
        form.addWidget(self.private_info)
        form.addWidget(QLabel('八千代怎么称呼你'))
        self.user_name = QLineEdit()
        self.user_name.setMaxLength(80)
        self.user_name.setPlaceholderText('留空时可用成长记录里的称呼，默认称呼“你”')
        form.addWidget(self.user_name)
        self.address_info = QLabel()
        self.address_info.setTextFormat(Qt.PlainText)
        self.address_info.setWordWrap(True)
        self.address_info.hide()
        self.user_name.textChanged.connect(self.address_info.hide)
        form.addWidget(self.address_info)
        form.addWidget(QLabel('交流风格'))
        self.style = QComboBox()
        for key, (title, _) in STYLE_OPTIONS.items():
            self.style.addItem(title, key)
        form.addWidget(self.style)
        form.addWidget(QLabel('相处偏好（最多 4000 字，不改变八千代的核心身份）'))
        self.persona = QPlainTextEdit()
        self.persona.setPlaceholderText('每条一行。例如“回复短一些”或“聊电影时多谈配乐”。')
        form.addWidget(self.persona)
        form.addWidget(QLabel(f'手写私人记忆（也可从对话页编辑，最多 {MEMORY_LIMIT} 字）'))
        self.memory = QPlainTextEdit()
        self.memory.setPlaceholderText('例如：我喜欢科幻电影，周末常和朋友一起看片。')
        self.memory_scope = memory_scope_row(form, self.memory)
        form.addWidget(self.memory)
        self.private_notice = PrivateNotice(user_name=self.user_name, persona=self.persona, memory=self.memory)
        form.addWidget(self.private_notice)
        self.review_button = QPushButton('管理成长记录与交流习惯')
        self.review_button.clicked.connect(self.review_growth)
        form.addWidget(self.review_button)
        self.private_save = QPushButton('保存配置')
        self.private_save.clicked.connect(lambda: self.save_settings(private_only=True))
        form.addWidget(self.private_save)
        tabs.addTab(private, '私人设定与记忆')

        sections = [('人物性格', ''), ('相处方式', '【你和眼前这个人】'), ('人物关系', '【一直记得的人和事】'),
                    ('交流偏好', '【当前交流偏好】')]
        has_quotes = bool(load_dialogue_examples()['scenes'])
        if has_quotes:
            sections.append(('小说原句', '【小说实际对话示例】'))
        sections += [('聊天方式', '【眼前这一轮】'), ('应用规则', '【应用规则】'), ('工具能力', '【本轮工具能力】')]
        self.rules_page = ReferencePage(sections, '查找性格和设定' + ('或小说原句' if has_quotes else ''),
            '这里展示基础设定。聊天时按话题选取资料。' + (
                '只有你要求核对原话时才会用到小说节选。' if has_quotes else '本版不含小说原文。'))
        self.rules = self.rules_page.reader
        tabs.addTab(self.rules_page, '八千代设定（只读）')
        text = knowledge_text({})
        sections = [('人物与经历', '')]
        if OUTLOOK_HEADING in text:
            sections.append(('日常偏好', OUTLOOK_HEADING))
        if PUBLIC_HEADING in text:
            sections.append(('作者定稿', PUBLIC_HEADING))
        if SOURCES_HEADING in text:
            sections.append(('资料来源', SOURCES_HEADING))
        library = ReferencePage(sections, '查找人物、经历或参考条目')
        self.knowledge = library.reader
        self.knowledge_section = library.section
        self.knowledge_query = library.query
        self.find_knowledge = library.find_button
        self.knowledge.setPlainText(text)
        tabs.addTab(library, '公共角色资料（只读）')
        self.style.currentIndexChanged.connect(self._refresh_knowledge)
        self.reload_settings()
        self.provider.currentIndexChanged.connect(self._switch_profile)
        self.endpoint.textChanged.connect(self._address_changed)
        self._refresh_knowledge()

    def _refresh_knowledge(self):
        prefs = {'style': self.style.currentData()}
        self.rules.setPlainText(persona_prompt(prefs) + '\n\n【应用规则】\n' + PUBLIC_RULES
                                + '\n\n' + CURRENT_TOOL_CAPABILITIES)

    def reload_settings(self):
        prefs = preferences()
        self._drafts = {}
        self._active = (prefs['provider'], prefs['endpoint'])
        self.provider.blockSignals(True)
        self.provider.setCurrentIndex(self.provider.findData(prefs['provider']))
        self.provider.blockSignals(False)
        self._load_profile(prefs)
        self.persona.setPlainText(prefs['persona'])
        self.memory.setPlainText(prefs['memory'])
        self.user_name.setText(prefs['user_name'])
        self.style.setCurrentIndex(self.style.findData(prefs['style']))
        self._private_owner = prefs['author_notes']
        self._private_base = self._private_fields()
        self._private_locked = prefs.get('private_error', False)
        self._sync_growth(prefs['learning_mode'])
        for field in (self.user_name, self.persona, self.memory):
            field.setReadOnly(self._private_locked)
        for control in (self.memory_button, self.private_save, self.style):
            control.setEnabled(not self._private_locked)
        self.memory_scope.sync()
        if self._private_locked:
            notice = '无法读取加密的私人设定。原数据已保留，本次聊天将跳过这些内容。请在原 Windows 账户中重新打开。'
            self.status.setText(notice)
        else:
            notice = '保存或发送聊天时，会用当前 Windows 账户加密称呼、相处偏好和手写记忆。各接口共用，相关内容会随普通聊天发出。'
        self.private_info.setText(notice)

    def _switch_profile(self):
        self._drafts[self._editing] = (self.endpoint.text(), self.model.text(), self.key.text())
        self._load_profile(preferences(self.provider.currentData()))

    def _load_profile(self, prefs):
        self._editing = prefs['provider']
        self._saved_endpoint = prefs['endpoint']
        self._has_key = bool(prefs['api_key'])
        self._key_error = prefs['key_error']
        address, model, draft = self._drafts.get(self._editing, (prefs['endpoint'], prefs['model'], ''))
        self.endpoint.setReadOnly(self._editing != 'custom')
        self.endpoint.setText(address)
        self.model.setText(model)
        self._address_changed()
        self.key.setText(draft)

    def _address_changed(self):
        self.key.clear()
        address = self.endpoint.text().strip()
        changed = address != self._saved_endpoint
        saved = self._has_key and not changed
        self.key.setPlaceholderText('已有密钥，留空沿用' if saved else '填写此接口的 API Key')
        label = self.provider.currentText()
        self.provider_badge.setText(label if (self._editing, address) == self._active else '下次发送 · ' + label)
        if self._key_error:
            self.profile_info.setText('无法读取原来的密钥。请重新填写，或切回原 Windows 账户。')
        elif changed and self._has_key:
            self.profile_info.setText('地址已变更。请重新填写密钥，保存后将替换原来的自定义配置。')
        elif saved:
            self.profile_info.setText('已有密钥，填写新密钥会替换当前服务的配置。')
        else:
            self.profile_info.setText('请确认地址后再填写密钥。' if self._editing == 'custom' else '只需填写 API Key 即可开始聊天。')

    def _private_fields(self):
        return {'persona': self.persona.toPlainText(), 'memory': self.memory.toPlainText(),
                'user_name': self.user_name.text().strip(), 'style': self.style.currentData()}

    def _save_reviewed(self, values, parent):
        """Save edited fields, preserving unrelated changes from other windows."""
        if not any(k in values for k in (*FIELDS, 'style')):
            return save_preferences(**values)
        current = private_preferences()
        if current['private_error'] or current['author_notes'] != self._private_owner:
            self.status.setText('无法核对当前私人设定。没有保存，请核对工作区并重新打开对话页。')
            return None
        merged, conflicts = merge_edits(self._private_base, values, current)
        for field in conflicts:
            dialog = PrivateConflictDialog(field, values[field], current[field], parent)
            try:
                if dialog.exec() != QDialog.Accepted or dialog.choice is None:
                    self.status.setText('没有保存，已保留本窗口的修改。')
                    return None
                merged[field] = dialog.choice
            finally:
                dialog.deleteLater()
        if not save_preferences(_private_seen=current, **{**values, **merged}):
            return False
        if self.history and any(k in merged and self._private_base[k] != current[k] for k in FIELDS):
            self._detach_history()
            self.transcript.appendPlainText('其他窗口改过私人设定，之前的对话不再发送。')
        widgets = {'user_name': self.user_name.setText, 'persona': self.persona.setPlainText,
                   'memory': self.memory.setPlainText, 'style': lambda k: self.style.setCurrentIndex(self.style.findData(k))}
        displayed = self._private_fields()
        for key, value in merged.items():
            if value != displayed[key]:
                widgets[key](value)
        name_changed = 'user_name' in merged and self._private_base['user_name'] != merged['user_name']
        self._private_base.update(merged)
        if name_changed:
            self._sync_growth(self.growth_mode)
        return True

    def save_settings(self, *, private_only=False, transport_only=False):
        if self.worker is not None:
            self.status.setText('请等待当前回复完成后再保存。')
            return False
        if self._private_locked and private_only:
            self.status.setText(self.private_info.text())
            return False
        values = {} if transport_only else self._private_fields()
        if len(values.get('persona', '')) > 4000 or len(values.get('memory', '')) > MEMORY_LIMIT:
            QMessageBox.warning(self, '内容过长', '相处偏好和记忆各最多 4000 字，请缩短后再保存。')
            return False
        if not private_only:
            if self._private_locked:
                # Allow service changes without overwriting an unreadable private profile.
                values.clear()
            values.update(provider=self._editing, endpoint=self.endpoint.text().strip(),
                          model=self.model.text().strip(), api_key=self.key.text().strip() or None)
        try:
            success = self._save_reviewed(values, self)
        except ValueError as exc:
            QMessageBox.warning(self, '配置错误', str(exc))
            return False
        if success is None:
            return False
        if not success:
            QMessageBox.warning(self, '保存失败', '配置已变化或暂时无法保存。修改仍在，请重试。')
            return False
        if not private_only:
            selected = (self._editing, values['endpoint'])
            if selected != self._active:
                self._detach_history()
                if self.transcript.toPlainText():
                    self.transcript.appendPlainText('已切换到' + self.provider.currentText() +
                                                    '，上方对话不再发送。各接口共享私人设定和启用的成长记录。\n')
                self._active = selected
            self._drafts.pop(self._editing, None)
            self._load_profile(transport_preferences(self._editing) if transport_only else preferences(self._editing))
            self.profile_info.setText('已保存并启用' + self.provider.currentText() + '。' +
                                      ('密钥已保存在本机。' if self._has_key else '请填写 API Key。'))
        self.status.setText('配置已保存。')
        return True

    def _show_address(self, records):
        if self._private_locked or not any(row.key == 'name' for row in records):
            return
        profile = private_preferences()
        if (profile['private_error'] or profile['author_notes'] != self._private_owner
                or self.user_name.text().strip() != profile['user_name']):
            return
        manual = private_field('user_name', profile['user_name'])
        value, row = current_nickname(records, manual, profile['_name_revision'])
        if not row or manual == value:
            return
        text = f'当前按成长记录称呼你为“{value}”。' if value else '已按你在聊天里的要求停用手写称呼。'
        self.address_info.setText(text + '修改上面的称呼并保存后，以新设置为准。')
        self.address_info.show()

    def _sync_growth(self, mode, records=None):
        self.growth_mode = mode
        self.address_info.hide()
        self.address_info.clear()
        self.growth_button.setToolTip('普通聊天时，各接口共享启用的成长记录。当前为“' + MODES[mode] + '”。')
        self.feedback_button.setVisible(mode != 'off')
        self.transcript.setToolTip('右键点击八千代已说完的回复，可以私存评价和自己的改写。'
                                   if mode != 'off' and author_workspace() else '')
        if mode == 'off':
            self.growth_button.setText('成长记录 · 暂停')
            return
        if records is None:
            try:
                records = MemoryStore().records()
            except StoreError:
                self.growth_button.setText('成长记录 · 读取失败')
                return
        self._show_address(records)
        pending = sum(r.state == 'pending' for r in review_rows(records))
        suffix = str(pending) + ' 待确认' if pending else ('自动' if mode == 'auto' else '先确认')
        self.growth_button.setText('成长记录 · ' + suffix)

    def review_growth(self):
        if self.worker is not None:
            return
        dialog = GrowthDialog(self.growth_mode, self, references=self.last_references)
        try:
            dialog.exec()
            self._sync_growth(dialog.saved_mode, dialog.records)
            if dialog.removal_notice:
                self._after_removal(dialog.removal_notice, command=False)
            if dialog.edition_updated:
                self.knowledge.setPlainText(knowledge_text({}))
                index = self.knowledge_section.findData(PUBLIC_HEADING)
                if PUBLIC_HEADING in self.knowledge.toPlainText() and index < 0:
                    self.knowledge_section.insertItem(self.knowledge_section.count() - 1, '作者定稿', PUBLIC_HEADING)
                elif PUBLIC_HEADING not in self.knowledge.toPlainText() and index >= 0:
                    self.knowledge_section.removeItem(index)
                self.knowledge_section.setCurrentIndex(-1)
                self.status.setText('已采用本地基础版。开始新对话即可排除之前聊天的影响。')
                return
            if not dialog.removal_notice:
                self.status.setText('成长记录当前为“' + MODES[self.growth_mode] + '”。私人设定和当前聊天仍保留。')
        finally:
            dialog.deleteLater()

    def _feedback_choices(self):
        self.feedback_menu.clear()
        for menu in self._scope_menus:
            menu.deleteLater()
        self._scope_menus.clear()
        if author_workspace() and self.growth_mode != 'off':
            from app.ai_tuning import reviewable_pairs
            ready = not (self.worker or self.pending_parts or self.later_batches)
            pairs = reviewable_pairs(self.history)
            recent = next(pairs, None) if ready else None
            caption = '评价上一轮对话…'
            last_was_trial = self.last_references and self.last_references.omit == 'base'
            if last_was_trial:
                caption = '评价之前的普通对话…'
                number = self.transcript.last_trial
                if ready and number and self._base_sample(number):
                    session = self.transcript.session
                    action = self.feedback_menu.addAction('评价这次基础版试聊…')
                    action.triggered.connect(lambda checked=False: self.review_pair(number=number, session=session))
            elif recent and recent[0] * 2 != len(self.history):
                caption = '评价更早的对话…'
            elif recent and next(pairs, None):
                caption = '评价上一轮或更早的对话…'
            action = self.feedback_menu.addAction(caption)
            action.setEnabled(bool(recent))
            action.triggered.connect(self.review_pair)
            if (recent and recent[0] * 2 == len(self.history) and not last_was_trial
                    and recent[0] not in self.transcript.turn_gaps):
                self._retry_action(self.feedback_menu, recent[0])
            self.feedback_menu.addSeparator()
        try:
            seen = MemoryStore().snapshot()
        except StoreError as exc:
            self.status.setText(str(exc))
            return
        # Keep the choices that were actually shown. Do not capture personal
        # memories in the callbacks of a menu that may stay open across edits.
        habits = NotebookSnapshot(tuple(r for r in seen.rows if r.book == 'habits'), seen.clears)
        self._habit_actions(self.feedback_menu, habits)
        self.feedback_menu.addSeparator()
        subjects = QMenu('分场合调整', self.feedback_menu)
        self.feedback_menu.addMenu(subjects)
        self._scope_menus.append(subjects)
        for scope, label in SCOPES.items():
            submenu = QMenu(label, subjects)
            subjects.addMenu(submenu)
            self._scope_menus.append(submenu)
            self._habit_actions(submenu, habits, scope)

    def _habit_actions(self, menu, seen, scope=''):
        enabled = combined_habits(seen.rows, scopes=(scope,) if scope else ())
        personal = personal_settings(seen.rows)
        for name, title in HABIT_NAMES.items():
            key = scoped_key(scope, name)
            if scope:
                title = habit_label(key).split(' · ', 1)[1]
                if key in personal:
                    title += '（已调整）'
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(name in enabled)
            action.triggered.connect(lambda checked=False, k=key, a=action: self.adjust_habit(k, a.isChecked(), seen))
        if scope:
            menu.addSeparator()
            restore = menu.addAction('恢复该场合的默认设置')
            restore.setEnabled(any(k.startswith(scope + '/') for k in personal))
            restore.triggered.connect(lambda checked=False, s=scope: self.reset_scope(s, seen))

    def reset_scope(self, scope, seen):
        if self.worker is not None or self.growth_mode == 'off' or scope not in SCOPES:
            return
        try:
            keys = [k for k in personal_settings(seen.rows) if k.startswith(scope + '/')]
            MemoryStore().add([habit_record(k, False, origin='reset') for k in keys], snapshot=seen)
        except StoreError as exc:
            self.status.setText(str(exc))
            return
        self._sync_growth(self.growth_mode)
        self.status.setText('已恢复“' + SCOPES[scope] + '”的默认设置。平时的调整仍保留。')

    def _transcript_menu(self, position):
        menu = self.transcript.createStandardContextMenu()
        number = self.transcript.turn_at(position)
        if (not number or self.worker or self.pending_parts or self.later_batches
                or self.growth_mode == 'off' or not author_workspace()):
            return menu
        from app.ai_tuning import latest_pair
        if number < 0:
            if not self._base_sample(number):
                return menu
        elif not latest_pair(self.history[number * 2 - 2:number * 2]):
            return menu
        session = self.transcript.session
        menu.addSeparator()
        for kind, title in (('like', '这句像她，留作参考…'), ('miss', '这句不太像她，写个改法…')):
            action = menu.addAction(title)
            action.triggered.connect(lambda checked=False, k=kind: self.review_pair(
                number=number, rating=k, session=session))
        if number > 0:
            self._retry_action(menu, number)
        return menu

    def _retry_action(self, menu, number):
        from app.ai_tuning import retry_span
        span = retry_span(self.history, number, gaps=self.transcript.turn_gaps)
        if span:
            session = self.transcript.session
            action = menu.addAction(f'对照纠正前后 · 第 {span[0]} 轮和第 {span[1]} 轮…')
            action.triggered.connect(lambda checked=False: self.review_pair(
                number=number, session=session, retry=span))

    def _show_transcript_menu(self, position):
        menu = self._transcript_menu(position)
        try:
            menu.exec(self.transcript.viewport().mapToGlobal(position))
        finally:
            menu.deleteLater()

    def _base_sample(self, number):
        from app.ai_author import ConversationSample
        from app.ai_learning import safe_to_keep
        visible = self.transcript.trial(number)
        if not visible:
            return None
        version, question, answer = visible
        if all(text.strip() and safe_to_keep(text, limit=len(text)) for text in (question, answer)):
            return ConversationSample(question, answer, provider=self._active[0], base_version=version)
        return None

    def review_pair(self, *, number=None, rating='unsure', session=None, retry=None):
        if (self.worker or self.pending_parts or self.later_batches
                or self.growth_mode == 'off' or not author_workspace()
                or (number is not None and session is not self.transcript.session)):
            return
        from app.ai_tuning import latest_pair, retry_span, review_turns
        from app.ui.ai_samples import SampleDialog
        standalone = number is not None and number < 0
        draft = self._base_sample(number) if standalone else None
        gaps = self.transcript.turn_gaps
        feedback = ''
        if retry is not None:
            if retry != retry_span(self.history, number, gaps=gaps):
                return
            from app.ai_author import ConversationSample
            first, last = retry
            pair = latest_pair(self.history[first * 2 - 2:first * 2])
            answer = latest_pair(self.history[last * 2 - 2:last * 2])[1]
            draft = ConversationSample(*pair, provider=self._active[0], retry=answer, retry_kind='unsure')
            feedback = review_turns(self.history, number=last - 1, gaps=gaps)[0].feedback
        turns = [] if standalone or retry else review_turns(self.history, number=number, gaps=gaps)
        if not (turns or draft):
            self.status.setText('本次聊天还没有可评价的普通问答。')
            return
        try:
            # Saving a new service clears the transcript. An unsaved selection
            # in settings must not change the attribution of earlier replies.
            dialog = SampleDialog(self, draft=draft, turns=turns, chat_provider=self._active[0], retry_feedback=feedback)
        except StoreError as exc:
            self.status.setText(str(exc))
            return
        try:
            if number is not None:
                dialog.rating.setCurrentIndex(dialog.rating.findData(rating))
                if rating == 'miss':
                    dialog.rewrite.setFocus()
            if dialog.exec() == QDialog.Accepted:
                self.status.setText('已私存这条评价。可在“成长记录 → 试聊与定稿”中选它复测。')
        finally:
            dialog.deleteLater()

    def adjust_habit(self, key, enabled, seen):
        if self.worker is not None or self.growth_mode == 'off':
            return
        try:
            MemoryStore().add([habit_record(key, enabled, origin='manual')], snapshot=seen)
        except StoreError as exc:
            self.status.setText(str(exc))
            return
        self._sync_growth(self.growth_mode)
        self.status.setText('已更新“' + habit_label(key, enabled) + '”。可在成长记录中调整。')

    def _detach_history(self):
        self._stop_reply()
        self.history.clear()
        self._history_stamp = None
        self.transcript.forget_turns()
        self.last_references = None
        self.sources.clear()
        self.source_bar.hide()

    def _after_removal(self, notice, *, command=True):
        self._detach_history()
        if command:
            self.message.clear()
            self._sync_growth(self.growth_mode)
        self.transcript.appendPlainText(notice + '上方对话不再发送。\n')
        self.status.setText(notice + '下一条将开始新对话。')

    def _review_forget(self, request):
        if request.book == 'hand':
            self.review_memory(find=request.query)
            return
        dialog = MemoryRemovalDialog(request, self, handwritten=bool(self.memory.toPlainText().strip()))
        try:
            dialog.exec()
            if dialog.handwritten:
                self.review_memory(find=dialog.query.text().strip())
            elif dialog.notice:
                self._after_removal(dialog.notice)
        finally:
            dialog.deleteLater()

    def review_memory(self, suggestion=None, *, find=None):
        if self.worker is not None or self.pending_parts:
            return
        if not self.long_reply:
            self._reveal_all()
        if suggestion and self.growth_mode != 'off' and habit_note(suggestion):
            self._review_habit_note(suggestion)
            return
        if self._private_locked:
            self.status.setText(self.private_info.text())
            return
        if suggestion and self.growth_mode != 'off':
            profile = private_preferences()
            turn = GrowthTurn(suggestion, {'learning_mode': 'auto', 'api_key': self.key.text().strip(),
                                           'user_name': profile['user_name'], '_name_revision': profile['_name_revision']})
            if mixed_note(suggestion, turn.proposals) and self._review_mixed_note(turn):
                return
        last = next((m['content'] for m in reversed(self.history) if m['role'] == 'user'), '')
        original = self.memory.toPlainText()
        dialog = MemoryDialog(original, suggestion=suggestion, last_message=last if find is None else '',
                              removing=find is not None, parent=self)
        if find:
            dialog.query.setText(find)
            dialog.find_next()
        try:
            while dialog.exec() == QDialog.Accepted:
                notes = dialog.editor.toPlainText()
                if find is not None and notes == original:
                    self.status.setText('手写记忆没有改动。')
                    break
                success = self._save_reviewed({'memory': notes}, dialog)
                if success is None:
                    continue
                if not success:
                    QMessageBox.warning(self, '保存失败', '私人记忆已变化或暂时无法保存。请重试或取消。')
                    continue
                if find is not None:
                    self._after_removal('已更新手写记忆。')
                    break
                if suggestion is not None:
                    self.message.clear()
                self.status.setText('私人记忆已更新。当前聊天记录仍保留，点“新对话”可清空。')
                break
        finally:
            dialog.deleteLater()

    def _review_mixed_note(self, turn):
        dialog = MixedNoteDialog(turn.proposals, self)
        try:
            if dialog.exec() != QDialog.Accepted:
                return not dialog.handwritten
            saved = turn.commit(require_all=True)
            if turn.warning:
                if turn.conflicted:
                    self._sync_growth(self.growth_mode)
                self.status.setText(turn.warning)
                return True
            self.message.clear()
            self._sync_growth(self.growth_mode)
            if not saved:
                self.status.setText('已有这些记录，手写记忆保持不变。')
            elif any(p.state == 'pending' for p in turn.proposals):
                self.status.setText('已分开记录。拿不准的内容请到“成长记录 → 待确认”核对。')
            else:
                self.status.setText('已分开保存到“偏好与经历”和“交流习惯”。手写记忆保持不变。')
            return True
        finally:
            dialog.deleteLater()

    def _review_habit_note(self, suggestion):
        turn = GrowthTurn(suggestion, {'learning_mode': 'auto', 'api_key': self.key.text().strip()})
        if not turn.proposals:
            self.status.setText(turn.warning or '没有需要更新的交流习惯。')
            return
        lines = [('恢复默认 · ' + habit_label(row.key) if row.origin == 'reset' else habit_label(row.key, row.enabled))
                 for row in turn.proposals]
        if QMessageBox.question(self, '保存交流习惯', '将以下调整单独存入交流习惯？\n\n' + '\n'.join(lines),
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        turn.commit(require_all=True)
        if turn.warning:
            if turn.conflicted:
                self._sync_growth(self.growth_mode)
            self.status.setText(turn.warning)
            return
        self.message.clear()
        self._sync_growth(self.growth_mode)
        if any(p.state == 'pending' for p in turn.proposals):
            self.status.setText('有习惯需要选择适用场合，请到“成长记录 → 待确认”查看。')
        else:
            self.status.setText('已保存到交流习惯。手写记忆保持不变。')

    def new_conversation(self):
        if self.worker is not None:
            return
        if self.local_actions:
            self.local_actions.stop_observing()
        self._clear_delivery()
        self.history.clear()
        self._history_stamp = None
        self.last_references = None
        self.base_once.setChecked(False)
        self.search_once.setChecked(False)
        self.sources.clear()
        self.source_bar.hide()
        self.search_number = 0
        self.transcript.clear()
        self.pet.set_state('idle')
        self.status.setText('已开始新对话，私人设定、手写记忆和成长记录仍会保留。')

    def _fill_action(self, command):
        if self.message.toPlainText().strip():
            self.status.setText('输入框里还有内容，请先发送或清空。')
            return
        self.search_once.setChecked(False)
        self.base_once.setChecked(False)
        self.message.setPlainText(command)
        self.message.moveCursor(QTextCursor.End)
        self.message.setFocus()

    def _action_result(self, text):
        self.transcript.appendPlainText('本机操作　' + text + '\n')
        self.status.setText(text)

    def _search_mode(self, enabled):
        if enabled:
            self.base_once.setChecked(False)
        self.send_button.setText('搜索' if enabled else '发送')
        self.status.setText('请写明搜索对象，不附聊天历史或私人记忆。服务商可能另收搜索费用。'
                            if enabled else '普通聊天不会自动联网。')

    def _base_mode(self, enabled):
        if enabled:
            self.search_once.setChecked(False)
        self.send_button.setText('试聊' if enabled else '发送')
        self.status.setText('只发送当前这句话和已定稿的基础版。不会带入旧对话或影响下一轮。'
                            if enabled else '已回到普通聊天。')

    def _open_source(self):
        url = self.sources.currentData()
        if not safe_link(url) or not QDesktopServices.openUrl(QUrl(url)):
            self.status.setText('无法打开这条来源。')

    def _search_answer(self, result):
        self.search_number += 1
        self.history.append({'role': 'assistant', 'content': result.text, 'web_search': True})
        self.transcript.assistant(result.text)
        self.transcript.appendPlainText(f'联网查询 {self.search_number} · {len(result.sources)} 个来源')
        start = self.sources.count()
        for source in result.sources:
            host = QUrl(source.url).host()
            self.sources.addItem(f'查询 {self.search_number} · [{source.number}] {host} ｜ {source.title}', source.url)
        self.sources.setCurrentIndex(start)
        self.source_bar.show()
        self.pet.set_state('speaking', result.text)
        self.status.setText('可以在“联网来源”中查看网页。本次搜索已结束。')

    def send_message(self):
        message = self.message.toPlainText().strip()
        if not message or self.worker is not None or self.pending_parts:
            return
        once = self.base_once.isChecked()
        local_reply = (self.pending_parts or self.later_batches) and not (self.search_once.isChecked() or once)
        if local_reply and finish_reply(message):
            self.message.clear()
            self._reveal_all()
            return
        if local_reply and self.long_reply and (continue_reply(message) or self._question_waiting(message)):
            self.message.clear()
            self._continue_reply()
            return
        interruption = ''
        if local_reply:
            previous = ()
            if not self.standalone_reply and len(self.history) >= 2:
                previous = self.history[-2]['content'], self._spoken_so_far()
            interruption = reply_interruption(message, previous=previous)
        if interruption:
            self._stop_reply()
            if interruption == 'stop':
                self.message.clear()
                return
        elif not self.long_reply:
            self._reveal_all()
        if once:
            if (memory_request(message) or requested_note(message) is not None or parse_action(message) is not None
                    or search_query(message) is not None):
                self.status.setText('本条只试聊基础版。要操作、调整记忆或联网，请先取消勾选。')
                return
            reference = local_quote_reply(message, public_only=True)
            if reference is not None:
                self.status.setText(reference)
                return
            self._start_chat(message, base_once=True)
            return
        removal = memory_request(message)
        if removal:
            self.search_once.setChecked(False)
            self._review_forget(removal)
            return
        query = search_query(message)
        if query is not None:
            self._start_chat(message, query=query)
            return
        action = parse_action(message)
        if action is not None:
            if self.search_once.isChecked():
                self.status.setText('这是本机操作或房间邀请，未发送。请先取消联网搜索。')
                return
            if action.kind == 'private_link':
                self.status.setText('邀请链接不会发给模型。要加入，请在完整邀请前写“加入房间”。')
                return
            if action.kind == 'invalid_media':
                self.status.setText('本地文件请用“播放本地视频”选择。网页视频请粘贴完整的 HTTP 或 HTTPS 网址。')
                return
            if self.local_actions:
                self.message.clear()
                # Do not retain invitation tokens or file paths in chat or memory.
                try:
                    result = self.local_actions.run(action)
                except (ValueError, RuntimeError, OSError):
                    result = '本机操作未能完成，请查看房间或播放器状态。'
                self._action_result(result)
                return
            self.status.setText('请从客户端设置页打开八千代，才能执行本机操作。')
            return
        suggestion = requested_note(message)
        if suggestion is not None:
            self.search_once.setChecked(False)
            self.review_memory(suggestion)
            return
        if self.search_once.isChecked():
            self._start_chat(message, query=message)
            return
        omit = temporary_scope(message)
        reference = local_quote_reply(message, () if omit else self.history, public_only=bool(omit))
        if reference is not None:
            self._add_user_message(message)
            self.last_references = None
            self.history.append({'role': 'assistant', 'content': reference, 'local_reference': True})
            self.transcript.appendPlainText('小说核对　' + reference + '\n')
            self.pet.set_state('idle')
            self.status.setText('本次在本机核对中文译本节选。追问含义时，相关原句会随问题发送给模型。'
                                if load_dialogue_examples()['scenes'] else '本机无小说节选，本次没有请求模型。')
            return
        self._start_chat(message)

    def _start_chat(self, message, *, query=None, base_once=False):
        if self.worker is not None or self.pending_parts:
            return
        if not self._has_key and not self.key.text().strip():
            self.status.setText('请先在 API 配置中填写' + self.provider.currentText() + '的 API Key。')
            return
        if not self.save_settings(transport_only=base_once):
            return
        prefs = transport_preferences(self._editing) if base_once else preferences(self._editing)
        if (prefs['provider'], prefs['endpoint']) != self._active:
            self.status.setText('配置已变化，请重新确认 API 配置。')
            return
        if not prefs['api_key']:
            self.status.setText('请先在 API 配置中填写 API Key。')
            return
        version = ''
        if base_once:
            try:
                prefs = Preview.current().preferences(prefs)
                if self.growth_mode != 'off' and author_workspace():
                    version = base_signature(prefs['_preview'])
            except (ValueError, StoreError):
                self.status.setText('基础版暂时无法读取，本条没有发送。')
                return
            self.base_once.setChecked(False)
            self.transcript.appendPlainText('本条试聊基础版 · 不带入后续对话')
        if query is not None:
            try:
                service = validate_query(query, prefs)
            except ValueError as exc:
                self.status.setText(str(exc))
                return
            self.search_once.setChecked(False)
            self.source_bar.hide()
        self._add_user_message(message)
        self._set_waiting(True)
        self.status.setText(f'八千代正在用{service}搜索…' if query is not None else '八千代正在回复…')
        self.pet.set_state('thinking')
        self.cancel_button.show()
        # Keep the ordinary chat intact after a one-off trial, while preventing
        # “it” or “keep doing that” from being attached to a non-adjacent turn.
        previous = len(self.history) // 2
        if self.transcript.turn_gaps and query is None and not base_once:
            prefs['_turn_gaps'] = frozenset(self.transcript.turn_gaps)
        if self.transcript.question_position and query is None and not base_once:
            prefs['_question_position'] = self.transcript.question_position
        feedback = self.last_references.feedback_version if self.last_references else ''
        taste = self.last_references.taste_version if self.last_references else ''
        if self.last_references:
            # Consume once, even if the new request is cancelled or fails.
            self.last_references.feedback_version = ''
            self.last_references.taste_version = ''
        self.worker = ChatWorker(self.history, prefs, query=query, base_once=base_once,
                                 history_stamp=self._history_stamp if query is None and not base_once else None,
                                 previous_adjacent=previous not in self.transcript.turn_gaps,
                                 previous_feedback=feedback, previous_taste=taste)
        self.worker.base_version = version
        try:
            self.worker.start()
        except RuntimeError:
            self._fail('无法启动请求。')
            self._finished()
            return
        self.request_timer.start()

    def _collect_request(self):
        worker = self.worker
        if worker is None or worker.is_alive():
            return
        try:
            if worker.error is not None or not worker.result:
                self._fail(worker.error or '本次请求没有返回结果。')
            elif worker.query is not None:
                self.last_references = None
                self._search_answer(worker.result)
            else:
                if worker.history_notice:
                    current = self.history[-1]
                    self._detach_history()
                    self.history.append(current)
                    self.transcript.appendPlainText(worker.history_notice)
                if not worker.base_once:
                    self._history_stamp = worker.history_stamp
                self.last_references = worker.growth.references
                standalone = ''
                if worker.base_once:
                    standalone = self.history.pop()['content']
                    if worker.base_version:
                        self.trial_number = self.transcript.begin_trial(worker.base_version)
                saved = worker.growth.commit()
                if saved or worker.growth.conflicted:
                    self._sync_growth(worker.growth.mode)
                self.growth_notice = worker.growth.warning or self.last_references.omission_note()
                if saved and (not self.growth_notice or worker.growth.conflicted):
                    active = sum(r.state == 'active' for r in saved)
                    checks = [r for r in saved if r.origin == 'dispute'
                              or (r.origin == 'reschedule' and len(r.targets.split()) == 1)]
                    pending = len(saved) - active - len(checks)
                    self.growth_notice += (f'已更新 {active} 条成长记录。' if active else '') + (
                        f'有 {pending} 条新建议待确认。' if pending else '')
                    if checks:
                        labels = {record_label(r, short=True) for r in checks}
                        label = '记录' if len(labels) > 1 else next(iter(labels))
                        self.growth_notice += f'已暂停引用 {len(checks)} 条{label}，请到成长记录核对。'
                self._answer(worker.result, one_sentence=worker.growth.one_sentence,
                             more_room=worker.growth.more_room, standalone=standalone)
        finally:
            self._finished()

    def _cancel_request(self):
        worker = self.worker
        if worker is None:
            return
        worker.control.cancel()
        # Only the unpaired user turn belongs to this request. Keep previous
        # turns, any new draft, and the visible question in the transcript.
        self.history.pop()
        self._finished()
        if worker.query is not None:
            self.source_bar.setVisible(self.sources.count() > 0)
        self.transcript.appendPlainText('已停止等待，本条消息不带入后续对话。\n')
        self.status.setText('已停止等待。已发送的请求仍可能计费。')
        self.pet.set_state('idle')
        self.message.setFocus()

    def _add_user_message(self, message):
        # Only a successfully accepted new turn replaces a paused answer.
        # Failed validation and local actions leave the rest available.
        if self.long_reply:
            self._stop_reply()
        self.history.append(local_plan_turn(message))
        self.transcript.user(message)
        self.message.clear()

    def _answer(self, answer, *, one_sentence=False, more_room=False, standalone=''):
        self.standalone_reply = bool(standalone)
        question = standalone or (self.history[-1]['content'] if self.history else '')
        batches = delivery_batches(answer, question, one_sentence=one_sentence, more_room=more_room)
        if standalone:
            # This turn stays out of chat history. Apply the same display rules
            # while its own question is still available, including verbatim requests.
            batches = [[display_part(part, question) for part in batch] for batch in batches]
        self.later_batches = deque(batches)
        self.long_reply = len(self.later_batches) > 1
        # Keep one history item. In a paused reply only the part actually
        # delivered belongs to the conversation, even between button clicks.
        if not self.standalone_reply:
            self.history.append({'role': 'assistant', 'content': ''})
        self._continue_reply()

    def _question_waiting(self, message=None):
        if not self.long_reply or self.standalone_reply or self.pending_parts or not self.later_batches or not self.history:
            return False
        shown, next_part = self.history[-1]['content'], ''.join(self.later_batches[0])
        return (question_waiting(shown, next_part) if message is None else
                next_question(message, shown, next_part))

    def _continue_reply(self):
        if not self.pending_parts and self.later_batches:
            if self._question_waiting():
                self.transcript.question_position = len(self.history) // 2, len(self.history[-1]['content'])
            self.pending_parts = self.later_batches.popleft()
            self._wait_part()

    def _wait_part(self):
        self._set_waiting(True)
        self.more_button.hide()
        self.reveal_button.hide()
        self.stop_reply_button.show()
        self.status.setText('八千代正在回复…')
        self.reply_timer.start(pause_ms(self.pending_parts[0]))

    def _show_part(self, *, immediate=False):
        self.reply_timer.stop()
        if not self.pending_parts:
            return
        raw = self.pending_parts.pop(0)
        if not self.standalone_reply:
            self.history[-1]['content'] += raw
        part = display_part(raw, self.history[-2]['content']) if not self.standalone_reply else raw.strip()
        self.transcript.assistant(part, turn=self.trial_number if self.standalone_reply else len(self.history) // 2)
        self.pet.set_state('speaking', part)
        remaining = bool(self.pending_parts or self.later_batches)
        self.reveal_button.setVisible(remaining)
        self.stop_reply_button.setVisible(remaining)
        self.more_button.setVisible(remaining and not self.pending_parts)
        if self.pending_parts:
            if not immediate:
                self._wait_part()
            return
        self._set_waiting(self.worker is not None)
        if self.later_batches:
            waiting = self._question_waiting()
            self.more_button.setText('下一个问题' if waiting else '接着说')
            self.more_button.setToolTip('跳过这一问，听已经收到的下一问。' if waiting else '接着听已收到的下一段，不会再请求模型。')
            self.status.setText(self.growth_notice + ('可以直接回答，或跳到下一问。' if waiting else
                                                       '还有下文。可以接着听，也可以直接回她。'))
        else:
            if self.trial_number is not None:
                self.transcript.finish_trial(complete=True)
                self.trial_number = None
            self.long_reply = False
            self.status.setText(self.growth_notice or '回复完成。')

    def _clear_delivery(self):
        self.transcript.finish_trial(complete=False)
        self.trial_number = None
        self.reply_timer.stop()
        self.pending_parts.clear()
        self.later_batches.clear()
        self.long_reply = False
        self.standalone_reply = False
        self.more_button.hide()
        self.reveal_button.hide()
        self.stop_reply_button.hide()
        self._set_waiting(self.worker is not None)

    def _spoken_so_far(self):
        return self.history[-1]['content'].rstrip()

    def _stop_reply(self):
        if not self.pending_parts and not self.later_batches:
            return
        if not self.standalone_reply:
            delivered = self._spoken_so_far()
            if delivered:
                self.history[-1]['content'] = delivered
            else:
                del self.history[-2:]
                if self.history:
                    self.transcript.turn_gaps.add(len(self.history) // 2)
                self.last_references = None
        self._clear_delivery()
        self.pet.set_state('idle')
        self.status.setText('已停止，未显示的内容不会带入后续对话。')

    def _reveal_all(self):
        if self.pending_parts or self.later_batches:
            self.reply_timer.stop()
            for batch in self.later_batches:
                self.pending_parts.extend(batch)
            self.later_batches.clear()
            while self.pending_parts:
                self._show_part(immediate=True)

    def _fail(self, error):
        failed = self.history.pop()['content']
        # A failed turn must not be replayed as history. Let the user decide
        # whether to resend it, and never overwrite a newer draft.
        if not self.message.toPlainText():
            self.message.setPlainText(failed)
            self.message.moveCursor(QTextCursor.End)
            if self.worker.query is not None and search_query(failed) is None:
                self.search_once.setChecked(True)
            elif self.worker.base_once:
                self.base_once.setChecked(True)
            status = error + ' 已放回输入框，未自动重试。'
        else:
            status = error + ' 已保留新草稿。'
        self.transcript.appendPlainText('错误：' + error + '\n')
        self.status.setText(status)
        self.pet.set_state('error')

    def _finished(self):
        self.request_timer.stop()
        self.worker = None
        self.cancel_button.hide()
        self._set_waiting(bool(self.pending_parts))

    def _set_waiting(self, waiting):
        # The HTTP request and the pauses between sentences form a single turn.
        self.transcript.set_waiting(waiting)
        for widget in (self.send_button, self.api_page, self.base_once, self.search_once,
                       self.growth_button, self.feedback_button, self.review_button, self.clear_button):
            widget.setEnabled(not waiting)
        self.memory_button.setEnabled(not waiting and not self._private_locked)

    def closeEvent(self, event):
        if self.worker is not None:
            self.status.setText('请先点“停止等待”，或等回复完成后再关闭。')
            event.ignore()
        else:
            self._stop_reply()
            super().closeEvent(event)

    def reject(self):
        if self.worker is not None:
            self.status.setText('请先点“停止等待”，或等回复完成后再关闭。')
            return
        self._stop_reply()
        super().reject()
