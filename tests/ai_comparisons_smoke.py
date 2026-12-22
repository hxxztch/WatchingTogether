"""Use the offline historical reader without a profile, network or prior votes."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from app.ai_prompt_suite import read_suite
from app.ai_providers import profile
from tools.yachiyo_comparisons import Comparisons
from tools.yachiyo_experience import PairReader, STYLE, Window
from tools.yachiyo_feedback import Feedback
from test_ai_comparisons import samples


def run():
    app = QApplication([])
    app.setStyleSheet(STYLE)
    deck, _ = read_suite()
    meta = dict(slot='20261222-1902', commit='1'*40, focus='测试历史试读', topics=[('X112', '名字')])
    w = Window(meta, deck, {}, profile({}))
    w.show()
    app.processEvents()
    assert w.compare.isHidden() and w.read.isHidden()
    w.close()
    if os.name != 'nt':
        return
    Comparisons.install('20261222-TEST', list(samples()))
    w = Window(meta, deck, {}, profile({}))
    w.show()
    app.processEvents()
    assert w.compare.isVisible() and not w.read.isVisible()
    w.busy(True)
    assert not w.compare.isEnabled()
    w.busy(False)
    assert w.compare.isEnabled()
    QTimer.singleShot(30, lambda: QApplication.activeModalWidget().reject())
    w.compare.click()
    assert not w.pane.history and not w.worker
    reader = PairReader(w, Comparisons())
    reader.resize(810, 607)
    reader.show()
    app.processEvents()
    assert not reader.context.isVisible() and not reader.show_source.isEnabled()
    assert reader.captions[0].text() == '回答 A' and reader.outputs[0].toPlainText() == '旧稿样本'
    reader.buttons['B'].click()
    reader.note.setPlainText('想让她多说一点。')
    assert reader.save.isEnabled() and not reader.undo.isEnabled()
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.Cancel):
        reader.forward.click()
    assert reader.index == 0 and not Comparisons().votes[0].choice
    reader.save.click()
    assert Comparisons().votes[0].choice == 'B'
    assert reader.show_source.isEnabled() and reader.undo.isEnabled()
    assert not reader.save.isEnabled()
    reader.show_source.click()
    assert '首轮调整' in reader.captions[1].text() and Comparisons().votes[0].blind
    reader.buttons['neither'].click()
    reader.save_next.click()
    assert reader.index == 1 and reader.context.isVisible()
    assert not Comparisons().votes[0].blind and not reader.note.toPlainText()
    assert reader.captions[1].text() == '回答 B' and not reader.show_source.isEnabled()
    reader.buttons['skip'].click()
    reader.save_next.click()
    assert reader.index == 2 and Comparisons().votes[1].choice == 'skip'
    reader.buttons['both'].click()
    reader.save_next.click()
    assert not reader.save_next.isEnabled() and '已经看完' in reader.status.text()
    reader.back.click()
    reader.back.click()
    assert '首轮调整' in reader.captions[1].text() and reader.note.toPlainText()
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
        reader.undo.click()
    assert not reader.choice() and Comparisons().votes[0].revealed
    assert not reader.note.toPlainText()
    reader.buttons['A'].click()
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.Discard):
        reader.reject()
    assert not Comparisons().votes[0].choice and not Feedback().path.exists()
    assert not w.pane.history and not w.worker
    w.close()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCALAPPDATA=temp, APPDATA=temp), \
            patch('socket.socket.connect', side_effect=AssertionError('Unexpected network')):
        run()
    print('Historical comparisons passed.')
