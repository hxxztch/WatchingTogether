"""Small standalone AI chat and preference dialog."""
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QTabWidget,
                               QWidget, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QMessageBox, QComboBox)

from app.ai_assistant import (DEFAULT_ENDPOINT, DEFAULT_MODEL, PUBLIC_RULES, CURRENT_TOOL_CAPABILITIES,
                              complete, preferences, save_preferences)
from app.ai_persona import CHARACTER_NAME, persona_prompt, STYLE_OPTIONS
from app.ui.ai_pet import AIPetWidget
from app.ai_knowledge import knowledge_text


class ChatWorker(QThread):
    answered = Signal(str)
    failed = Signal(str)

    def __init__(self, history, prefs, parent=None):
        super().__init__(parent)
        self.history = list(history)
        self.prefs = dict(prefs)

    def run(self):
        try:
            self.answered.emit(complete(self.history, self.prefs))
        except (RuntimeError, ValueError, OSError) as exc:
            self.failed.emit(str(exc))


class AIAssistantDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('八千代 · AI 助手')
        self.resize(1040, 720)
        self.history = []
        self.worker = None
        tabs = QTabWidget(self)
        root = QVBoxLayout(self)
        root.addWidget(tabs)

        chat = QWidget()
        chat_layout = QVBoxLayout(chat)
        intro = QLabel('月见八千代 · 陪你聊电影，也聊今晚的心情。')
        intro.setWordWrap(True)
        chat_layout.addWidget(intro)
        self.transcript = QPlainTextEdit(readOnly=True)
        self.transcript.setPlaceholderText('配置 API Key 后，在下方和八千代打个招呼吧。')
        conversation = QHBoxLayout()
        self.pet = AIPetWidget(self)
        self.pet.setMaximumWidth(360)
        conversation.addWidget(self.pet, 2)
        conversation.addWidget(self.transcript, 3)
        chat_layout.addLayout(conversation, 1)
        self.message = QPlainTextEdit()
        self.message.setPlaceholderText('输入消息')
        self.message.setMaximumHeight(90)
        chat_layout.addWidget(self.message)
        row = QHBoxLayout()
        self.status = QLabel('仅将当前对话和设定发送给所填 API 服务。')
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        self.clear_button = QPushButton('新对话')
        self.clear_button.clicked.connect(self.new_conversation)
        row.addWidget(self.clear_button)
        self.send_button = QPushButton('发送')
        self.send_button.clicked.connect(self.send_message)
        row.addWidget(self.send_button)
        chat_layout.addLayout(row)
        tabs.addTab(chat, '对话')

        settings = QWidget()
        form = QVBoxLayout(settings)
        form.addWidget(QLabel('API Key（保存在本机 config.json）'))
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        form.addWidget(self.key)
        form.addWidget(QLabel('接口地址（默认 DeepSeek，支持兼容 Chat Completions 的服务）'))
        self.endpoint = QLineEdit()
        form.addWidget(self.endpoint)
        form.addWidget(QLabel('模型'))
        self.model = QLineEdit()
        form.addWidget(self.model)
        note = QLabel('消息、私人设定和记忆会发送到所填写的 API 服务。Key 保存在本机，请妥善保管配置文件。')
        note.setWordWrap(True)
        form.addWidget(note)
        form.addStretch()
        save_api = QPushButton('保存配置')
        save_api.clicked.connect(self.save_settings)
        form.addWidget(save_api)
        tabs.addTab(settings, 'API 配置')

        private = QWidget()
        form = QVBoxLayout(private)
        form.addWidget(QLabel('八千代怎么称呼你'))
        self.user_name = QLineEdit()
        self.user_name.setMaxLength(80)
        self.user_name.setPlaceholderText('留空时自然称呼“你”')
        form.addWidget(self.user_name)
        form.addWidget(QLabel('交流风格'))
        self.style = QComboBox()
        for key, (title, _) in STYLE_OPTIONS.items():
            self.style.addItem(title, key)
        form.addWidget(self.style)
        form.addWidget(QLabel('相处偏好（最多 4000 字，不改变八千代的核心身份）'))
        self.persona = QPlainTextEdit()
        self.persona.setPlaceholderText('例如：回复短一些；聊电影时可以多谈配乐。')
        form.addWidget(self.persona)
        form.addWidget(QLabel('记忆（手动维护，最多 4000 字）'))
        self.memory = QPlainTextEdit()
        self.memory.setPlaceholderText('例如：我喜欢科幻电影，周末常和朋友一起看片。')
        form.addWidget(self.memory)
        save_button = QPushButton('保存配置')
        save_button.clicked.connect(self.save_settings)
        form.addWidget(save_button)
        tabs.addTab(private, '私人设定与记忆')

        self.rules = QPlainTextEdit()
        self.rules.setReadOnly(True)
        tabs.addTab(self.rules, '八千代设定（只读）')
        self.knowledge = QPlainTextEdit()
        self.knowledge.setReadOnly(True)
        tabs.addTab(self.knowledge, '公共角色资料（只读）')
        self.style.currentIndexChanged.connect(self._refresh_knowledge)
        self.reload_settings()
        self._refresh_knowledge()

    def _refresh_knowledge(self):
        prefs = {'style': self.style.currentData()}
        self.knowledge.setPlainText(knowledge_text(prefs))
        self.rules.setPlainText(PUBLIC_RULES + '\n\n' + CURRENT_TOOL_CAPABILITIES + '\n\n' + persona_prompt(prefs))

    def reload_settings(self):
        prefs = preferences()
        self.key.setText(prefs['api_key'])
        self.endpoint.setText(prefs['endpoint'])
        self.model.setText(prefs['model'])
        self.persona.setPlainText(prefs['persona'])
        self.memory.setPlainText(prefs['memory'])
        self.user_name.setText(prefs['user_name'])
        self.style.setCurrentIndex(self.style.findData(prefs['style']))

    def save_settings(self):
        values = {'api_key': self.key.text().strip(),
                  'endpoint': self.endpoint.text().strip() or DEFAULT_ENDPOINT,
                  'model': self.model.text().strip() or DEFAULT_MODEL,
                  'persona': self.persona.toPlainText(),
                  'memory': self.memory.toPlainText(),
                  'user_name': self.user_name.text().strip(),
                  'style': self.style.currentData()}
        if len(values['persona']) > 4000 or len(values['memory']) > 4000:
            QMessageBox.warning(self, '内容过长', '相处偏好和记忆各最多 4000 字，请缩短后再保存。')
            return False
        if not values['endpoint'].startswith('https://'):
            QMessageBox.warning(self, '配置错误', '接口地址必须使用 HTTPS。')
            return False
        if not save_preferences(**values):
            QMessageBox.warning(self, '保存失败', '无法保存 AI 配置。')
            return False
        self.status.setText('配置已保存。')
        return True

    def new_conversation(self):
        if self.worker is not None:
            return
        self.history.clear()
        self.transcript.clear()
        self.pet.set_state('idle')
        self.status.setText('已开始新对话，私人设定和保存的记忆仍会保留。')

    def send_message(self):
        message = self.message.toPlainText().strip()
        if not message or self.worker is not None:
            return
        if not self.save_settings():
            return
        prefs = preferences()
        if not prefs['api_key']:
            self.status.setText('请先在 API 配置中填写 API Key。')
            return
        self.history.append({'role': 'user', 'content': message})
        self.transcript.appendPlainText('你：' + message + '\n')
        self.message.clear()
        self.send_button.setEnabled(False)
        self.clear_button.setEnabled(False)
        self.status.setText('八千代正在回复…')
        self.pet.set_state('thinking')
        self.worker = ChatWorker(self.history, prefs, self)
        self.worker.answered.connect(self._answer)
        self.worker.failed.connect(self._fail)
        self.worker.finished.connect(self._finished)
        self.worker.start()

    def _answer(self, answer):
        self.history.append({'role': 'assistant', 'content': answer})
        self.transcript.appendPlainText(CHARACTER_NAME + '：' + answer + '\n')
        self.status.setText('回复完成。')
        self.pet.set_state('speaking')

    def _fail(self, error):
        self.history.pop()
        self.transcript.appendPlainText('错误：' + error + '\n')
        self.status.setText(error)
        self.pet.set_state('error')

    def _finished(self):
        self.send_button.setEnabled(True)
        self.clear_button.setEnabled(True)
        self.worker.deleteLater()
        self.worker = None

    def closeEvent(self, event):
        if self.worker is not None:
            self.status.setText('请等待当前回复完成后再关闭。')
            event.ignore()
        else:
            super().closeEvent(event)

    def reject(self):
        if self.worker is not None:
            self.status.setText('请等待当前回复完成后再关闭。')
            return
        super().reject()
