"""Windows trial launcher. The source checkpoint is immutable and contains no personal profiles."""
import json
import os
import sqlite3
import sys
import tempfile
from hashlib import sha256

from PySide6.QtCore import QIODevice, QLockFile, QSaveFile, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLineEdit, QMessageBox, QVBoxLayout

from app.ai_assistant import messages_for
from app.ai_baseline import ROOT
from app.ai_providers import PROVIDERS, profile, profile_changes
from app.ai_trial import trial_route
from tools.yachiyo_draft_editor import DraftEditor
from tools.yachiyo_experience import STYLE, Window, action, row, section
from tools.yachiyo_feedback import folder, version_key

RESOURCES = ('assets/ai/yachiyo_baseline.json', 'assets/ai/yachiyo_knowledge.json',
             'evaluations/yachiyo/cases.json', 'evaluations/yachiyo/dialogue_01.md')


EXTRA_RESOURCES = ('evaluations/yachiyo/dialogue_02.md',)


def load_edition(root):
    meta = json.loads((root / 'trial.json').read_text('utf-8'))
    version_key(meta['slot'], meta['commit'])
    for name in (*RESOURCES, *(p for p in EXTRA_RESOURCES if p in meta['files'])):
        if sha256((root / name).read_bytes()).hexdigest() != meta['files'][name]:
            raise ValueError('体验版资源与清单不符。')
    cases = json.loads((root / 'evaluations/yachiyo/cases.json').read_text('utf-8'))
    deck = {case['id']: case for case in cases}
    if not meta['topics'] or any(key not in deck for key, _ in meta['topics']):
        raise ValueError('话题清单不完整。')
    return meta, deck


class TrialProfiles:
    """Only read this trial's own slots. Never consult legacy keys or a nearby checkout."""
    def __init__(self, path=None):
        self.path = path or folder() / 'trial-profiles.json'

    def _data(self):
        try:
            data = json.loads(self.path.read_text('utf-8'))
        except FileNotFoundError:
            return {}
        if not isinstance(data, dict) or data.get('ai_provider') not in tuple(PROVIDERS):
            raise ValueError('无法读取体验版接口设置。')
        return data

    @staticmethod
    def _read(data, name):
        slot = 'ai_profile_' + name
        if slot in data:
            return profile({slot: data[slot]}, name)
        _, address, model = PROVIDERS[name]
        return dict(provider=name, endpoint=address, model=model, api_key='', key_error=False)

    def read(self, name=None):
        data = self._data()
        return self._read(data, name or data.get('ai_provider', 'deepseek'))

    def save(self, current, address, model, key):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(self.path) + '.lock')
        if not lock.tryLock(1000):
            raise OSError('Profile busy')
        try:
            data = self._data()
            if current != self._read(data, current['provider']):
                raise ValueError('另一个窗口已修改此接口，请重新打开体验版。')
            data.update(profile_changes(data, current, address, model, key))
            payload = json.dumps(data, ensure_ascii=False).encode('utf-8')
            output = QSaveFile(str(self.path))
            if (not output.open(QIODevice.WriteOnly) or output.write(payload) != len(payload)
                    or not output.commit()):
                raise OSError('Cannot save trial profile')
            return self._read(data, current['provider'])
        finally:
            lock.unlock()


class Settings(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.current = owner.transport
        name = self.current['provider']
        self.setWindowTitle('设置试聊接口')
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)
        section(layout, PROVIDERS[name][0] + '  /  在线试聊', 'cardTitle')
        section(layout, 'API Key 仅保存在当前 Windows 账户，发送消息时才会使用。')
        section(layout, 'API Key')
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText('已保存，留空沿用' if self.current['api_key'] else '粘贴此接口的 API Key')
        layout.addWidget(self.key)
        section(layout, '模型名称')
        self.model = QLineEdit(self.current['model'])
        self.model.setPlaceholderText('填写模型 ID')
        layout.addWidget(self.model)
        section(layout, '接口地址')
        self.address = QLineEdit(self.current['endpoint'])
        self.address.setReadOnly(name != 'custom')
        self.address.setPlaceholderText('https://…/v1/chat/completions')
        self.address.setCursorPosition(0)
        self.address.setToolTip(self.current['endpoint'])
        layout.addWidget(self.address)
        self.notice = section(layout, '仅填写你信任的兼容接口。' if name == 'custom' else '使用默认模型时，只需填写 API Key。')
        if self.current['key_error']:
            self.notice.setText('原密钥无法读取，请为当前 Windows 账户重新填写。')
        buttons = row(layout)
        self.forget = action('删除密钥', self.remove_key)
        self.forget.setVisible(bool(self.current['api_key'] or self.current['key_error']))
        buttons.addWidget(self.forget)
        buttons.addStretch()
        buttons.addWidget(action('取消', self.reject))
        save = action('保存', self.save)
        save.setObjectName('primary')
        save.setDefault(True)
        buttons.addWidget(save)
        self.key.setFocus()

    def remove_key(self):
        if QMessageBox.question(self, '删除密钥', '删除本机体验版为此接口保存的密钥吗？',
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.apply_values(self.current['endpoint'], self.current['model'], '')

    def save(self):
        key = self.key.text().strip()
        if (not key and not self.current['api_key']) or any(not 33 <= ord(c) <= 126 for c in key):
            self.notice.setText('请检查 API Key，不能包含空格、中文或换行。')
            self.key.setFocus()
            return
        self.apply_values(self.address.text().strip(), self.model.text().strip(), key or None)

    def apply_values(self, address, model, key):
        if self.current['endpoint'] and address != self.current['endpoint'] and self.owner.pane.history:
            self.notice.setText('更换地址前请先回到试聊窗口，点击「新对话」清除前文。')
            return
        try:
            self.owner.transport = self.owner.profiles.save(self.current, address, model, key)
        except (OSError, json.JSONDecodeError):
            self.notice.setText('未能保存，请检查当前账户的本地应用数据目录。')
            return
        except ValueError as exc:
            self.notice.setText(str(exc))
            return
        self.key.clear()
        self.accept()


class PortableWindow(Window):
    def __init__(self, meta, deck, profiles):
        self.profiles = profiles
        try:
            transport = profiles.read()
        except (ValueError, OSError, TypeError):
            # A broken settings file must not block offline demos or edits, or be overwritten.
            transport = dict(TrialProfiles._read({}, 'deepseek'), key_error=True)
        super().__init__(meta, deck, {}, transport)
        self.read.hide()
        # Leave space for the pet caption below the animation on small laptop displays.
        self.pet.canvas.setMinimumHeight(158)
        self.pet.setMinimumHeight(234)
        self.pet.layout().setSpacing(5)
        sidebar = self.layout().itemAt(0).layout()
        index = sidebar.indexOf(self.service)
        sidebar.removeWidget(self.service)
        line = QHBoxLayout()
        sidebar.insertLayout(index, line)
        line.addWidget(self.service, 1)
        self.settings = action('设置接口', self.configure)
        line.addWidget(self.settings)

    def update_service(self):
        if self.transport['api_key']:
            self.privacy.setText('发送时会将问题和试聊前文交给所选模型，可能计费。试聊不写入长期记忆。')
            self.status.setText('已就绪 · ' + self.transport['model'])
        else:
            self.privacy.setText('离线就能看演示、改对白。在线试聊请先选服务商，再点「设置接口」。')
            self.status.setText('接口设置无法读取，离线功能仍可使用。' if self.transport['key_error'] else '尚未配置在线试聊。')

    def change(self):
        name = self.service.currentData()
        if name == self.transport['provider']:
            return
        try:
            target = self.profiles.read(name)
        except (ValueError, OSError):
            self.status.setText('无法读取接口，请检查本机体验版设置。')
        else:
            if not self.waiting and (not self.pane.history or self.clear()):
                self.transport = target
                self.update_service()
                return
        self.service.setCurrentIndex(self.service.findData(self.transport['provider']))

    def configure(self):
        if self.waiting:
            return
        dialog = Settings(self)
        if dialog.exec() == QDialog.Accepted:
            self.update_service()
        dialog.deleteLater()
        self.input.setFocus()

    def busy(self, value):
        super().busy(value)
        self.settings.setEnabled(not value)

    def send(self):
        question = self.input.toPlainText().strip()
        if not self.waiting and question and not self.transport['api_key']:
            route = trial_route(question, self.pane.history, bool(self.pane.pending), '')
            if route.kind in ('chat', 'search'):
                self.configure()
                return  # Saving a key must never send a pending draft.
        super().send()


def self_check(app, window):
    """Exercise a real frozen GUI and Windows persistence without a provider or user profile."""
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    app.processEvents()
    window.setup()
    if not window.input.toPlainText() or window.worker:
        return 11
    for prefix in ('小八，', '八千代，', '月见八千代，'):
        for command in ('记住：我喜欢紫薯', '清空全部记忆', '请帮我创建房间'):
            if trial_route(prefix + command, [], False, '').kind != 'blocked':
                return 21
        if trial_route(prefix + '帮我联网查一下月球的直径', [], False, '').kind != 'search':
            return 22
    window.pane.clear()  # The selected topic may include a sample conversation.
    window.input.clear()
    window.demo.click()
    if not window.waiting or window.settings.isEnabled() or len(window.pane.speech) != 3:
        return 12
    while window.pane.speech:
        window.pane.show_part(immediate=True)
    if window.waiting or window.pane.history:
        return 13
    editor = DraftEditor(window)
    if not editor.book.original:
        return 14
    editor.fields[0].setPlainText('小八也想听听你的新歌呀。')
    if not editor.save() or not editor.book.saved or DraftEditor(window).book.saved != editor.book.saved:
        return 15
    if hasattr(editor, 'sets') and editor.sets.count() > 1:
        # The same turn code exists in each booklet. Never overwrite a different
        # booklet or lose the edit when switching back in a standalone build.
        saved = editor.book.saved
        editor.sets.setCurrentIndex(1)
        if editor.book.reviewed or editor.sets.currentIndex() != 1:
            return 19
        editor.sets.setCurrentIndex(0)
        if editor.book.saved != saved or editor.sets.currentIndex() != 0:
            return 20
    dialog = Settings(window)
    dialog.key.setText('local-check-only')
    dialog.save()
    if not dialog.result() or window.profiles.read()['api_key'] != 'local-check-only':
        return 16
    if b'local-check-only' in window.profiles.path.read_bytes():
        return 17
    history = [dict(role='user', content='你是谁呀？')]
    prompt = messages_for(history, window.pane.preview.preferences(window.transport))
    if not prompt or prompt[-1]['role'] != 'user' or 'local-check-only' in str(prompt):
        return 18
    return 0


def run(check):
    app = QApplication([])
    app.setStyleSheet(STYLE)
    app.setWindowIcon(QIcon(str(ROOT / 'assets/app_icon.ico')))
    try:
        meta, deck = load_edition(ROOT)
        if '--drafts' in sys.argv and not check:
            window = DraftEditor()
        else:
            window = PortableWindow(meta, deck, TrialProfiles())
        if check:
            return self_check(app, window)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        if not check:
            QMessageBox.warning(None, '八千代', '无法载入体验版，请检查程序和本机体验版设置。')
        return 1
    window.show()
    return app.exec()


def main():
    if '--check' not in sys.argv[1:]:
        return run(False)
    with tempfile.TemporaryDirectory(prefix='yachiyo-check-') as home:
        os.environ.update(LOCALAPPDATA=home, APPDATA=home)
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        return run(True)
