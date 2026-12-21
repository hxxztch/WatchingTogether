"""Edit three turns, replay one and reopen the encrypted result without a provider."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from tools.yachiyo_draft_editor import DraftEditor, LinePreview
from tools.yachiyo_drafts import RewriteBook
from tools.yachiyo_experience import STYLE


def run():
    app = QApplication([])
    app.setStyleSheet(STYLE)
    w = DraftEditor()
    w.show()
    app.processEvents()
    assert not w.book.path.exists() and not w.save_button.isEnabled()
    w.fields[0].setPlainText('诶，我还没想好呢！\n那小八可要好好想想。')
    w.keeps[1].click()
    w.fields[2].clear()
    assert w.save_button.isEnabled() and w.copy_button.isEnabled()
    assert not w.previews[2].isEnabled()
    w.forward.click()
    assert w.scene == w.book.scenes[1]
    w.search.setText('换气')
    assert w.scene.title.startswith('13')
    w.search.clear()
    w.list.setCurrentRow(0)
    assert '好好想想' in w.fields[0].toPlainText()
    assert w.keeps[1].isChecked() and not w.fields[2].toPlainText()
    preview = LinePreview(w, w.scene.turns[0], w.fields[0].toPlainText())
    preview.show()
    assert len(preview.pane.speech) == 2 and preview.pane.transcript.dots.isVisible()
    preview.pane.show_part()
    assert '好好想想' not in preview.pane.transcript.toPlainText()
    preview.pane.show_part()
    assert '好好想想' in preview.pane.transcript.toPlainText()
    preview.reject()
    assert not preview.pane.reply_timer.isActive()
    for i in range(w.list.count()):
        w.list.setCurrentRow(i)
        app.processEvents()
        assert w.scene == w.book.scenes[i]
        assert all(f.isVisible() and f.isEnabled() for f in w.fields)
    w.list.setCurrentRow(0)
    if os.name == 'nt':
        w.activateWindow()
        app.processEvents()
        QTest.keyClick(w.fields[0], Qt.Key_S, Qt.ControlModifier)
        app.processEvents()
        assert w.book.path.is_file() and not w.book.changed, w.notice.text()
        assert RewriteBook().lines == w.book.lines
    w.reset(0)
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.Cancel):
        w.reject()
        assert w.isVisible()
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.Discard):
        w.reject()
    assert not w.isVisible()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCALAPPDATA=temp, APPDATA=temp), \
            patch('socket.socket.connect', side_effect=AssertionError('Unexpected network')):
        run()
    print('Offline rewrite editor passed.')
