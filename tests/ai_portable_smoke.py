"""Run with Python on Windows. Uses a temporary account folder and no network."""
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication, QMessageBox
from tools.yachiyo_experience import Rate
from tools.yachiyo_feedback import Feedback
from tools.yachiyo_portable import ROOT, STYLE, PortableWindow, Settings, TrialProfiles, self_check


def choose(window, name):
    window.service.setCurrentIndex(window.service.findData(name))
    window.change()


def run():
    app = QApplication([])
    app.setStyleSheet(STYLE)
    deck = {c['id']: c for c in json.loads((ROOT / 'evaluations/yachiyo/cases.json').read_text('utf-8'))}
    meta = dict(slot='20261221-1708', commit='d'*40, focus='试聊', topics=[('X47', '换气')])
    store = TrialProfiles()
    with patch('app.ai_providers._external_qwen', side_effect=AssertionError('legacy profile accessed')), \
            patch('tools.yachiyo_experience.current_transport', side_effect=AssertionError('checkout accessed')):
        window = PortableWindow(meta, deck, store)
        assert self_check(app, window) == 0
        first = store.read()
        assert first['provider'] == 'deepseek'
        choose(window, 'qwen')
        assert not window.transport['api_key']
        window.input.setPlainText('小八，你今天想听什么歌呀？')
        with patch.object(window, 'configure') as configure:
            window.send()
            configure.assert_called_once()
            assert window.input.toPlainText() and not window.worker
        dialog = Settings(window)
        dialog.key.setText('second-local')
        dialog.save()
        assert dialog.result() and window.input.toPlainText() and not window.worker
        assert TrialProfiles().read()['provider'] == 'qwen'
        assert store.read('deepseek') == first
        assert b'second-local' not in store.path.read_bytes()
        stale = Settings(window)
        current = Settings(window)
        current.model.setText('trial-model')
        current.save()
        stale.save()
        assert not stale.result() and '另一个窗口' in stale.notice.text()

        response = {'choices': [{'message': {'content': '今天呀，我想听你最喜欢的那首歌。'}}]}
        with patch('app.ai_assistant._open_chat', return_value=BytesIO(json.dumps(response).encode())) as sent:
            window.send()
            assert window.waiting and not window.settings.isEnabled()
            window.worker.join(15)
            window.collect()
            assert sent.call_count == 1
            req = sent.call_args.args[0]
            assert req.full_url == window.transport['endpoint']
            assert json.loads(req.data)['model'] == 'trial-model'
            assert b'second-local' not in req.data and req.get_header('Authorization').endswith('second-local')
            while window.pane.speech:
                window.pane.show_part(immediate=True)
            assert window.last and window.settings.isEnabled()
            rate = Rate(window, *window.last)
            rate.kind.buttons()[0].click()
            rate.save()
            saved, skipped = Feedback().read()
            assert not skipped and len(saved) == 1 and saved[0].sample.provider == 'qwen'
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
            choose(window, 'deepseek')
            assert window.service.currentData() == 'qwen' and window.pane.history
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            Settings(window).remove_key()
            assert not store.read('qwen')['api_key'] and store.read('deepseek') == first
            choose(window, 'custom')
            assert not window.pane.history
        custom = Settings(window)
        custom.address.setText('http://example.invalid/chat')
        custom.model.setText('local')
        custom.key.setText('third-local')
        custom.save()
        assert not custom.result() and 'HTTPS' in custom.notice.text()
        custom.address.setText('https://example.invalid/chat')
        custom.save()
        assert custom.result() and store.read()['provider'] == 'custom'
        rebound = Settings(window)
        rebound.address.setText('https://other.invalid/chat')
        rebound.save()
        assert not rebound.result() and '重新填写' in rebound.notice.text()
        assert store.read()['endpoint'] == 'https://example.invalid/chat'
        store.path.write_text('invalid', 'utf-8')
        fresh = PortableWindow(meta, deck, store)
        fresh.demo.click()
        assert fresh.waiting and fresh.demonstrating and not fresh.transport['api_key']
        fresh.cancel()
        assert store.path.read_text('utf-8') == 'invalid'


if __name__ == '__main__' and os.name == 'nt':
    with tempfile.TemporaryDirectory() as directory:
        os.environ.update(LOCALAPPDATA=directory, APPDATA=directory)
        run()
