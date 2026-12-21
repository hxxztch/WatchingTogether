"""Exercise the actual ChatWorker and UI in isolation without using a saved key or the network."""
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from tools.yachiyo_experience import ROOT, STYLE, Window, Rate, ReviewList, StudyDialog
from tools.yachiyo_feedback import Feedback
from app.ai_providers import profile


def mock_service(request, **kwargs):
    messages = json.loads(request.data)['messages']
    assert all('测试评语' not in m['content'] for m in messages)
    return BytesIO(json.dumps({'choices': [{'message': {'content': '最后那声换气呀，我也拿不准。'}}]}).encode())


def run():
    ui = QApplication([])
    ui.setStyleSheet(STYLE)
    deck = {x['id']: x for x in json.loads((ROOT / 'evaluations/yachiyo/cases.json').read_text('utf-8'))}
    meta = dict(slot='20261221-1302', commit='b'*40, focus='聊歌', topics=[('X47', '换气'), ('X46', '写歌')])
    w = Window(meta, deck, {'X47': ['最后那一声呀？']}, dict(profile({}), api_key='test-transport'))
    w.show()
    ui.processEvents()
    with patch('app.ai_assistant._open_chat', side_effect=AssertionError('Demo must be offline')):
        w.demo.click()
        assert w.waiting and w.demonstrating and len(w.pane.speech) == 3
        w.pane.show_part()
        assert '对不起' in w.pane.transcript.toPlainText() and 'fuju' not in w.pane.transcript.toPlainText()
        w.input.setPlainText('只写草稿')
        QTest.keyClick(w.input, Qt.Key_Return)
        assert w.waiting and w.input.toPlainText() == '只写草稿' and not w.pane.send_button.isEnabled()
        w.stop.click()
        assert not w.pane.history and not w.pane.reply_timer.isActive() and not w.waiting
        assert w.input.toPlainText() == '只写草稿' and not w.rate.isEnabled()
        w.input.clear()
        w.demo.click()
        for i in range(3):
            assert w.waiting and w.pane.reply_timer.isActive()
            w.pane.show_part()
        assert not w.pane.history and not w.waiting and not w.last and not w.rate.isEnabled()
    w.setup()
    assert len(w.pane.history) == 2 and not w.worker and not Feedback().path.exists()
    assert w.read.isEnabled() and not w.rate.isEnabled()
    QTimer.singleShot(100, lambda: QApplication.activeModalWidget().reject())
    w.read_sample()
    assert len(w.pane.history) == 2 and not w.worker and not Feedback().path.exists()
    w.offline = {'X47': ['本版第一句。', '本版第二句。'], 'X46': ['换个话题。']}
    w.comparisons = {'X47': ['对照第一句。', '对照第二句。']}
    with patch('tools.yachiyo_experience.randbelow', side_effect=[1, 0]):
        dlg = StudyDialog(w)
        assert not dlg.save.isEnabled() and dlg.column == 1
        assert dlg.texts[0].toPlainText() == '对照第一句。'
        assert dlg.captions[0].text() == '回答 A'
        dlg.identify()
        assert dlg.save.isEnabled() and dlg.captions[1].text() == '本版提示'
        with patch('tools.yachiyo_experience.Rate') as rate:
            rate.return_value.exec.return_value = 0
            dlg.rate()
            assert rate.call_args.args[3] == '本版第一句。'
            dlg.next_pair()
            assert not dlg.save.isEnabled() and dlg.column == 0
            dlg.rate()
            assert rate.call_count == 1
            dlg.identify()
            dlg.rate()
            assert rate.call_args.args[3] == '本版第二句。'
            dlg.next_pair()
            assert dlg.key == 'X46' and dlg.save.isEnabled() and dlg.texts[1].isHidden()
        dlg.reject()
    assert not Feedback().path.exists() and w.pane.history[0]['content'] == deck['X47']['prior'][0][0]
    with patch('app.ai_assistant._open_chat', side_effect=mock_service) as service:
        w.send()
        worker = w.worker
        assert worker and not w.read.isEnabled()
        worker.join(7)
        assert not worker.is_alive() and not worker.error, worker.error
        w.collect()
        assert w.waiting and w.pane.speech and w.pane.transcript.dots.isVisible()
        assert w.pane.history[-1]['content'] == '' and not w.pane.send_button.isEnabled()
        w.input.setPlainText('下一条草稿')
        QTest.keyClick(w.input, Qt.Key_Return)
        w.pane.send_button.click()
        w.send()
        assert service.call_count == 1 and w.input.toPlainText() == '下一条草稿'
        w.pane.show_part()
        assert not w.waiting and not w.pane.transcript.dots.isVisible() and w.pane.send_button.isEnabled()
        assert w.last[0] == 'X47' and w.rate.isEnabled() and not Feedback().path.exists()
        assert service.call_count == 1 and len(w.pane.history) == 4
        if os.name == 'nt':
            rate = Rate(w, *w.last)
            rate.save()
            assert not Feedback().path.exists()
            next(b for b in rate.kind.buttons() if b.property('rating') == 'miss').click()
            rate.comment.setText('测试评语')
            rate.rewrite.setText('你说最后那一声呀？')
            rate.save()
            reviews, skipped = Feedback().read()
            assert len(reviews) == 1 and not skipped, rate.status.text()
            assert reviews[0].sample.kind == 'miss' and reviews[0].case == 'X47'
            assert all(part.encode() not in Feedback().path.read_bytes()
                       for part in ('测试评语', '换气', 'test-transport'))
            offline = Rate(w, 'X47', deck['X47']['ask'], '最后那一声呀？', '')
            offline.kind.buttons()[0].click()
            offline.save()
            assert [r.origin for r in Feedback().read()[0]] == ['offline', 'live']
            viewer = ReviewList(w)
            assert viewer.items.count() == 2
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
                viewer.delete()
                viewer.delete()
            assert Feedback().read() == ([], 0)
        w.input.setPlainText('今天有些困。')
        w.send()
        pending = w.worker
        w.cancel()
        assert w.worker is None and len(w.pane.history) == 4
        pending.join(7)
        w.collect()
        assert w.input.toPlainText() == '今天有些困。'
        assert not w.worker and len(w.pane.history) == 4
        w.input.setPlainText('帮我创建房间')
        w.send()
        assert not w.worker
        w.input.setPlainText('test-transport')
        w.send()
        assert not w.worker
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            w.clear()
        assert not w.pane.history and not w.rate.isEnabled()
    w.reject()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCALAPPDATA=temp, APPDATA=temp), \
            patch('socket.socket.connect', side_effect=AssertionError('Unexpected network')), \
            patch('app.ai_author.AuthorLibrary.connect', side_effect=AssertionError('Unexpected author access')):
        run()
    print('Experience smoke passed.')
