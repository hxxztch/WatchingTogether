"""Fill only a public question and its supplied context. All review data here is disposable."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from app.ai_providers import profile
from app.ai_trial import shared_history
from tools.yachiyo_draft_practice import PAIRS
from tools.yachiyo_draft_editor import DraftEditor, PracticeDialog
from tools.yachiyo_drafts import BOOKS, RewriteBook
from tools.yachiyo_experience import ROOT, STYLE, Window


TOPICS = {c: '试聊 ' + c for rows in PAIRS.values() for item in rows.values() for c in item[1:3]}


def run():
    app = QApplication([])
    app.setStyleSheet(STYLE)
    deck = {r['id']: r for r in json.loads((ROOT / 'evaluations/yachiyo/cases.json').read_text('utf-8'))}
    meta = dict(slot='20261224-0102', commit='a' * 40, focus='试填', topics=list(TOPICS.items()))
    editor = DraftEditor(deck=deck, topics=meta['topics'])
    editor.show()
    checked = 0
    for tab in range(editor.sets.count()):
        editor.sets.setCurrentIndex(tab)
        for index, scene in enumerate(editor.book.scenes):
            editor.list.setCurrentRow(index)
            app.processEvents()
            options = editor.practice_choices()
            assert editor.practice.isVisible() == bool(options)
            if not options:
                continue
            checked += 1
            picker = PracticeDialog(editor, options)
            picker.resize(600, 338)
            picker.show()
            app.processEvents()
            assert not picker.selected and picker.width() == 600
            for (code, title, ask, prior), field in zip(options, picker.fields):
                content = field.toPlainText()
                assert content.endswith('这次问　' + ask) and all(q in content and a in content for q, a in prior)
                expected = f'带 {len(prior)} 轮公开前文' if prior else '直接提问，不带前文'
                assert field.accessibleDescription() == expected
                assert picker.buttons[code].accessibleName().endswith(expected)
                assert field.textCursor().atEnd()
                assert field.viewport().rect().intersects(field.cursorRect())
                assert picker.width() == 600 and picker.height() == 338
                assert field.isReadOnly() and deck[code]['read'] not in content
                assert code in picker.buttons and title == TOPICS[code]
            picker.reject()
            picker.deleteLater()
    assert not editor.book.path.exists() and checked > 0
    editor.reject()

    w = Window(meta, deck, {}, dict(profile({}), api_key='test-transport'))
    w.show()
    app.processEvents()
    private = '这句话只在改稿里出现，不能带给模型。'
    code = 'X153'

    def select(picker):
        assert private not in ''.join(field.toPlainText() for field in picker.fields)
        picker.buttons[code].click()
        return picker.result()

    def use(editor):
        editor.sets.setCurrentIndex(1)
        editor.list.setCurrentRow(7)
        if not editor.book.saved:
            editor.fields[0].setPlainText(private)
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.Cancel) as ask:
                editor.try_related()
            assert ask.call_args.args[-1] == QMessageBox.Cancel
            assert not editor.topic and not editor.book.path.exists()
            assert editor.fields[0].toPlainText() == private
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Save):
            editor.try_related()
        assert editor.topic == code and editor.result() == QDialog.Accepted
        return editor.result()

    # A checkpoint with a smaller topic list must not silently substitute its first exercise.
    subset = DraftEditor(book=RewriteBook(BOOKS['01']), deck=deck, topics=[('X151', TOPICS['X151'])])
    subset.list.setCurrentRow(7)
    assert not subset.practice_choices() and subset.practice.isHidden()
    subset.try_related()
    assert not subset.topic and not subset.book.path.exists()
    subset.reject()
    if os.name == 'nt':
        with patch.object(DraftEditor, 'exec', use), patch.object(PracticeDialog, 'exec', select):
            w.edit_drafts()
            assert w.input.toPlainText() == deck[code]['ask'] and w.active == code
            assert w.pane.history == shared_history(deck[code]['prior'])
            assert private not in repr(w.pane.history) + w.pane.transcript.toPlainText() + w.input.toPlainText()
            assert RewriteBook(BOOKS['01']).saved['22'] == private
            assert not w.worker and not w.waiting
            w.input.setPlainText('这一句没有发送。')
            before = w.active, repr(w.pane.history), w.pane.transcript.toPlainText(), w.input.toPlainText()
            code = 'X151'
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
                w.edit_drafts()
            assert before == (w.active, repr(w.pane.history), w.pane.transcript.toPlainText(), w.input.toPlainText())
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
                w.edit_drafts()
            assert w.active == code and w.input.toPlainText() == deck[code]['ask']
            assert w.pane.history == shared_history(deck[code]['prior']) and not w.worker and not w.waiting
    w.reject()
    print('Public practice panels checked', checked)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp, APPDATA=tmp), \
            patch('app.ai_assistant._open_chat', side_effect=AssertionError('No model requests')) as api, \
            patch('socket.socket.connect', side_effect=AssertionError('Offline only')):
        run()
        api.assert_not_called()
