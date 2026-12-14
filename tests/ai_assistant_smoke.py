"""Offline Qt smoke test. Uses a temporary config and mocked API responses."""
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication, QTabWidget
from PySide6.QtGui import QFontDatabase
from app import config
from app.ui.ai_assistant import AIAssistantDialog
from app.ui.shell import WARM_STYLE


def main():
    app = QApplication([])
    font = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts/msyh.ttc'
    if font.is_file():
        QFontDatabase.addApplicationFont(str(font))
    app.setStyleSheet(WARM_STYLE)
    failures = []
    sys.excepthook = lambda *args: failures.append(args)

    def wait_for_reply(dialog):
        deadline = time.monotonic() + 5
        while dialog.worker is not None:
            app.processEvents()
            if time.monotonic() > deadline:
                raise AssertionError('AI worker did not finish')
            time.sleep(0.01)
        assert not failures, 'Qt callback failed'

    with tempfile.TemporaryDirectory() as directory, patch.object(config, 'CONFIG_PATH', str(Path(directory) / 'config.json')):
        config.save(ai_persona='旧偏好', ai_memory='喜欢科幻电影', ai_spoilers='avoid')
        dialog = AIAssistantDialog()
        dialog.show()
        app.processEvents()
        assert dialog.persona.toPlainText() == '旧偏好'
        assert not hasattr(dialog, 'spoilers')
        assert 'FUSHI' in dialog.knowledge.toPlainText()
        assert '小说实际对话示例' in dialog.rules.toPlainText()
        assert '那是当～然。' in dialog.rules.toPlainText()
        assert '后期身份与时间经历' in dialog.knowledge.toPlainText()
        assert '谢谢你让辉夜诞生。' in dialog.rules.toPlainText()
        assert '允许剧透' not in dialog.rules.toPlainText()
        assert '避免剧透' not in dialog.rules.toPlainText()
        dialog.key.setText('test-key-not-real')
        dialog.user_name.setText('小明')
        dialog.style.setCurrentIndex(dialog.style.findData('lively'))
        assert dialog.save_settings()
        dialog.message.setPlainText('你好，八千代')
        with patch('app.ui.ai_assistant.complete', return_value='你好，小明。今晚想看什么？') as complete:
            dialog.send_button.click()
            assert dialog.pet._state == 'thinking'
            assert not dialog.clear_button.isEnabled()
            dialog.reject()
            assert dialog.isVisible()
            wait_for_reply(dialog)
            assert complete.call_args.args[1]['user_name'] == '小明'
        assert '八千代：你好，小明' in dialog.transcript.toPlainText()
        assert dialog.pet._state == 'speaking'
        assert dialog.send_button.isEnabled()
        assert len(dialog.history) == 2
        dialog.message.setPlainText('再聊一句')
        with patch('app.ui.ai_assistant.complete', side_effect=RuntimeError('模拟网络失败')):
            dialog.send_button.click()
            wait_for_reply(dialog)
        assert len(dialog.history) == 2
        assert '模拟网络失败' in dialog.transcript.toPlainText()
        assert dialog.pet._state == 'error'
        dialog.new_conversation()
        assert not dialog.history
        assert dialog.pet._state == 'idle'
        assert config.load()['ai_memory'] == '喜欢科幻电影'
        dialog.findChild(QTabWidget).setCurrentIndex(2)
        app.processEvents()
        screenshot = Path(tempfile.gettempdir()) / 'watching-together-yachiyo-settings.png'
        assert dialog.grab().save(str(screenshot))
        dialog.close()
        reopened = AIAssistantDialog()
        assert reopened.user_name.text() == '小明'
        assert reopened.style.currentData() == 'lively'
        assert reopened.memory.toPlainText() == '喜欢科幻电影'
        reopened.close()
    print('AI Qt smoke passed: preferences, worker success/failure, close guard, new conversation.')
    print('Screenshot:', screenshot)


if __name__ == '__main__':
    main()
