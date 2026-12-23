"""Edit three turns, replay one and reopen the encrypted result without a provider."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from tools.yachiyo_draft_editor import BookReviewDialog, DraftEditor, LinePreview
from tools.yachiyo_drafts import BOOKS, RewriteBook
from tools.yachiyo_draft_previews import ScenePreview
from tools.yachiyo_experience import STYLE


def check_sequence(w, app):
    w.fields[0].setPlainText('第一句。\n第二句。\n第三句。\n第四句。\n第五句。')
    w.skips[1].click()
    w.fields[2].clear()
    before = (dict(w.book.lines), set(w.book.unsuitable))
    rows = w.book.reading(w.scene)
    view = ScenePreview(w, w.scene.title, rows)
    view.resize(720, 410)
    view.show()
    app.processEvents()
    left, right = view.panes
    assert all(p.reply_timer.isActive() and p.transcript.dots.isVisible() for p in view.panes)
    assert all(1000 <= p.reply_timer.interval() <= 5000 for p in view.panes)
    view.pause.click()
    assert len(view.stopped) == 2
    assert not any(p.reply_timer.isActive() or p.transcript.dots.isVisible() for p in view.panes)
    view.pause.click()
    assert all(p.reply_timer.isActive() for p in view.panes)
    assert view.index == 0 and right.pending
    while left.speech:
        left.show_part()
    assert not view.gap.isActive() and '第五句' not in right.transcript.toPlainText()
    while right.speech:
        assert 1 <= right.reply_timer.interval() <= 5000  # The resumed sentence keeps only its remaining time.
        right.show_part()
    assert '第五句' in right.transcript.toPlainText() and view.gap.isActive()
    view.pause.click()
    assert not view.gap.isActive()
    view.pause.click()
    assert view.gap.isActive()
    view.next_question()
    assert view.gap.isActive() and view.index == 1
    for p in view.panes:
        text = p.transcript.toPlainText()
        assert '跳过此轮' in text and w.scene.turns[1].question not in text and w.scene.turns[1].answer not in text
    view.next_question()
    assert view.index == 2 and '本轮删答' in right.transcript.toPlainText()
    assert not right.reply_timer.isActive() and left.reply_timer.isActive()
    while left.speech:
        left.show_part()
    assert not view.gap.isActive() and not view.pause.isEnabled()
    timed = [p.transcript.toPlainText() for p in view.panes]
    view.again.click()
    assert view.index == 0 and '第五句' not in right.transcript.toPlainText()
    view.pause.click()
    view.full.click()
    assert timed == [p.transcript.toPlainText() for p in view.panes]
    assert not view.stopped and not view.gap.isActive()
    view.again.click()
    view.reject()
    assert not any(p.reply_timer.isActive() or p.speech or p.pending or p.history for p in view.panes)
    assert not view.gap.isActive() and not view.stopped

    # Removing a question cannot turn two separated answers into one observed exchange.
    w.reset(2)
    w.keeps[2].click()
    separated = ScenePreview(w, w.scene.title, w.book.reading(w.scene))
    assert '02 换题' in separated.note.text() and '03 轮单独' in separated.note.text()
    separated.full.click()
    assert '03 轮单独' in separated.note.text()
    separated.reject()
    w.keeps[2].click()
    w.fields[2].clear()
    assert (w.book.lines, w.book.unsuitable) == before

    def jump(dialog):
        dialog.jumps[2].click()
        return dialog.result()

    with patch.object(ScenePreview, 'exec', jump):
        w.read_segment.click()
    assert w.focusWidget() == w.fields[2]
    assert (w.book.lines, w.book.unsuitable) == before and not w.book.path.exists()
    for i in range(3):
        w.reset(i)
    assert not w.book.changed


def check_book_review(w, app):
    w.fields[0].setPlainText('按作者的意思改过。\n<原样显示>')
    w.keeps[1].click()
    w.fields[2].clear()
    w.forward.click()
    w.skips[0].click()
    lines = dict(w.book.lines)
    view = BookReviewDialog(w)
    view.resize(710, 470)
    view.show()
    app.processEvents()
    assert not view.checked_codes() and not view.apply.isEnabled()
    assert all(not view.items[c].flags() & Qt.ItemIsUserCheckable for c in ('01', '02', '03', '04'))
    view.pick.click()
    assert len(view.checked_codes()) == 44
    view.tabs.setCurrentIndex(1)
    view.search.setText('按作者的意思')
    assert view.current.toPlainText() == lines['01']
    assert '44 题不在当前列表' in view.status.text()
    view.search.setText('没有匹配的轮次')
    assert not view.jump.isEnabled() and not view.current.toPlainText()
    view.unpick.click()
    assert not view.checked_codes() and not view.apply.isEnabled()
    view.search.clear()
    view.tabs.setCurrentIndex(0)
    view.search.setText('08')
    view.pick.click()
    assert view.checked_codes() == ('08',)
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.Cancel) as ask:
        view.apply.click()
    assert ask.call_args.args[-1] == QMessageBox.Cancel and '08' in ask.call_args.args[2]
    assert view.isVisible() and not view.requested
    view.reject()
    assert w.book.lines == lines and w.book.unsuitable == {'04'} and not w.book.path.exists()

    def jump(panel):
        panel.list.setCurrentItem(panel.items['05'])
        panel.jump.click()
        return panel.result()

    w.search.setText('没有这一句')
    with patch.object(BookReviewDialog, 'exec', jump):
        w.review.click()
    assert not w.search.text() and w.scene == w.book.scenes[1] and w.focusWidget() == w.fields[1]
    assert w.book.lines == lines and w.book.unsuitable == {'04'}

    def stage(panel):
        for code in chosen:
            panel.items[code].setCheckState(Qt.Checked)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Ok):
            panel.apply.click()
        return panel.result()

    with patch.object(BookReviewDialog, 'exec', stage):
        for chosen in (('05', '06'), ('07', '08')):
            w.review.click()
        assert w.book.unsuitable == {'04', '05', '06', '07', '08'} and w.undo.isVisible()
        assert w.fields[1].isReadOnly() and w.fields[2].isReadOnly()
        w.skips[1].click()
        w.fields[1].setPlainText('我单独改了这题。')
        w.undo.click()
        assert w.book.unsuitable == {'04', '06'} and w.undo.isVisible()
        w.undo.click()
        assert w.book.unsuitable == {'04'} and not w.undo.isVisible()
        assert w.book.lines['05'] == '我单独改了这题。'
        chosen = ('06',)
        w.review.click()
    assert not w.book.path.exists()
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.Discard):
        w.sets.setCurrentIndex(1)
    assert not w.batches and not w.undo.isVisible() and not w.book.reviewed
    w.sets.setCurrentIndex(0)
    assert not w.book.reviewed and not w.book.path.exists()
    w.list.setCurrentRow(0)


def run():
    app = QApplication([])
    app.setStyleSheet(STYLE)
    w = DraftEditor()
    w.show()
    app.processEvents()
    assert not w.book.path.exists() and not w.save_button.isEnabled()
    assert w.sets.count() == 2 and w.book.source == BOOKS['02']
    check_sequence(w, app)
    check_book_review(w, app)
    # Check every scene at the smallest supported window and at the usual size.
    for width, height in ((810, 625), (970, 744)):
        w.resize(width, height)
        for edition in range(2):
            w.sets.setCurrentIndex(edition)
            for i, scene in enumerate(w.book.scenes):
                w.list.setCurrentRow(i)
                app.processEvents()
                assert w.scene == scene
                for card, field, title, keep in zip(w.cards, w.fields, w.questions, w.keeps):
                    top = keep.mapTo(card, QPoint(0, 0)).y()
                    assert field.y() > title.geometry().bottom()
                    assert field.geometry().bottom() < top <= card.height() - keep.height()
                assert all(left.geometry().bottom() < right.y() for left, right in zip(w.cards, w.cards[1:]))
            w.list.setCurrentRow(0)
    w.sets.setCurrentIndex(0)
    lines = ['那可是我第一次上台呀。', '可是我还没有想好唱什么。', '而且大家都在等我。', '所以我干脆就唱起了自己的歌。']
    dialog = LinePreview(w, w.scene.turns[0], '\n'.join(lines))
    dialog.show()
    pane = dialog.pane
    assert len(pane.speech) == 4 and not pane.pending
    for i, line in enumerate(lines):
        assert line not in pane.transcript.toPlainText() and pane.transcript.dots.isVisible()
        assert pane.reply_timer.isActive() and 1000 <= pane.reply_timer.interval() <= 5000
        pane.show_part()
        assert pane.history[-1]['content'].strip() == '\n'.join(lines[:i+1])
    assert not pane.transcript.dots.isVisible() and not pane.pending
    dialog.reject()
    assert w.skips[2].isEnabled()
    w.skips[2].click()
    assert w.fields[2].isReadOnly() and not w.keeps[2].isEnabled() and w.skips[2].isChecked()
    assert w.book.unsuitable == {'03'} and not w.book.revised()
    w.fields[0].setPlainText('这一轮有改稿。')
    assert not w.skips[0].isEnabled()
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.Cancel):
        w.sets.setCurrentIndex(1)
    assert w.sets.currentIndex() == 0 and w.book.unsuitable == {'03'}
    if os.name == 'nt':
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Save):
            w.sets.setCurrentIndex(1)
        assert w.book.source == BOOKS['01'] and not w.book.reviewed
        w.sets.setCurrentIndex(0)
        assert w.book.unsuitable == {'03'} and w.fields[0].toPlainText() == '这一轮有改稿。'
        w.search.setText('这一轮有改稿')
        assert w.list.currentRow() == 0 and not w.list.item(0).isHidden()
        w.search.clear()
        w.reset(2)
        assert not w.fields[2].isReadOnly() and w.keeps[2].isEnabled()
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.Discard):
        w.sets.setCurrentIndex(1)
    assert w.book.source == BOOKS['01'] and not w.book.reviewed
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
