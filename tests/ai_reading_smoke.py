"""Exercise the source reader with local synthetic files and no provider."""
import io
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QTimer, Qt
from PySide6.QtGui import QImage, QMovie, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication, QDialog

from app.ai_author import archive, trial_notes
from app.ui.ai_author import AuthorDialog
from app.ui.ai_note_preview import NotePreviewDialog
from app.ui.ai_reading import ReadingDialog
from app.ui.shell import WARM_STYLE
from test_ai_reading import sample_epub
from tools.yachiyo_studio import register, verify


def pdf():
    output = QBuffer()
    output.open(QIODevice.WriteOnly)
    writer = QPdfWriter(output)
    painter = QPainter(writer)
    painter.drawText(100, 300, 'First synthetic page')
    writer.newPage()
    painter.drawText(100, 300, 'Second synthetic page')
    painter.end()
    del writer
    return io.BytesIO(output.data().data())


def image():
    output = QBuffer()
    output.open(QIODevice.WriteOnly)
    picture = QImage(320, 160, QImage.Format_RGB32)
    picture.fill(Qt.darkRed)
    assert picture.save(output, 'PNG')
    return io.BytesIO(output.data().data())


def animated_gif():
    # Three 1x1 frames alternating black and white. No on-disk fixtures or extra codecs.
    frames = ''.join('21f90400320000002c0000000001000100000202' + pixel + '0100'
                     for pixel in ('44', '4c', '44'))
    return io.BytesIO(bytes.fromhex('47494638396101000100800000000000ffffff' + frames + '3b'))


def main():
    app = QApplication([])
    app.setStyleSheet(WARM_STYLE)
    errors = []
    sys.excepthook = lambda *exc: errors.append(exc[1])

    def pump():
        app.processEvents()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        if errors:
            raise errors[0]

    def modal(launcher, operate, expected=ReadingDialog):
        def entered():
            window = app.activeModalWidget()
            try:
                assert isinstance(window, expected)
                if getattr(window, 'worker', None):
                    assert window.worker.wait(5000)
                pump()
                pump()
                assert getattr(window, 'worker', None) is None
                operate(window)
            except BaseException as exc:
                errors.append(exc)
            finally:
                if window and window.isVisible():
                    window.reject()
        QTimer.singleShot(0, entered)
        launcher.click()
        pump()

    def preview(d):
        assert not d.selected and not d.open_note.isEnabled()
        d.query.setText('为什么？')
        d.previous.setText('想聊一处记号')
        assert d.results.topLevelItemCount() == 2
        assert '可取用 0 条' in d.status.text()
        row = d.results.topLevelItem(1)
        assert row.text(2) == '一处记号' and row.text(3) == '草稿 · 未启用'
        d.results.setCurrentItem(row)
        assert d.detail.toPlainText() == '另写的文字'
        d.query.setText('换个话题')
        assert d.results.topLevelItemCount() == 1
        assert d.selected.title == '私人测试笔记'
        d.query.clear()
        assert not d.selected and not d.detail.toPlainText() and not d.open_note.isEnabled()
        d.query.setText('一处记号')
        d.results.setCurrentItem(d.results.topLevelItem(1))
        d.open_note.click()

    def find(d):
        assert d.links['knowledge'].isVisible() and d.links['persona'].isVisible()
        assert not d.picture.isVisible()
        d.query.setText('松饼')
        d.next_hit.click()
        assert d.location == (1, 2) and d.text.textCursor().selectedText() == '松饼'
        d.next_hit.click()
        assert d.location == (2, 1) and d.chapters.currentText().endswith('第二章')
        d.find_next(-1)
        assert d.location == (1, 2)
        d.find_next(-1)
        assert d.location == (2, 2) and d.results.text() == '4 / 4'
        d.links['persona'].click()

    def relink(d):
        assert d.location == (2, 2)
        assert d.text.textCursor().block().text() == '松饼松饼'
        d.chapters.setCurrentIndex(0)
        d.move_to(1)
        d.links['link'].click()

    def pages(d):
        assert d.pdf and d.page.maximum() == 2 and d.page.value() == 1
        assert not d.back.isEnabled() and d.forward.isEnabled()
        assert not d.query.isVisible()
        d.render_page()
        width = d.canvas.width()
        assert width > 200 and not d.canvas.pixmap().isNull()
        d.scale(1.25)
        d.render_page()
        assert d.canvas.width() > width
        d.forward.click()
        d.render_page()
        assert d.location == (2, 0)
        assert d.back.isEnabled() and not d.forward.isEnabled()
        d.links['knowledge'].click()

    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCALAPPDATA=temp), \
            patch('app.ai_assistant._open_chat', side_effect=AssertionError('Network request')):
        register()
        parent = AuthorDialog()
        library = parent.library
        for name, data in [('picture.png', image()), ('source.pdf', pdf()), ('chapter.epub', sample_epub())]:
            assert archive(library, data, name, 'test')
        parent.deleteLater()
        pump()
        parent = AuthorDialog()
        parent.show()
        parent.tabs.setCurrentIndex(2)
        pump()
        assert parent.current.name == 'chapter.epub'
        modal(parent.open_source, find)
        assert parent.tabs.currentIndex() == 0 and parent.location == (2, 2)
        assert not parent.text.toPlainText() and not parent.title.text() and not parent.topics.text()
        assert not parent.enabled.isChecked() and not library.notes()
        parent.title.setText('私人测试笔记')
        parent.text.setPlainText('手写的想法')
        parent.save_button.click()
        assert library.notes()[0].paragraph == 2 and not trial_notes('松饼')
        modal(parent.locate, relink)
        assert parent.dirty and parent.location == (1, 2) and library.notes()[0].section == 2
        parent.save_button.click()
        assert not parent.dirty and library.notes()[0].section == 1
        assert '第 1 节' in parent.locate.text()
        parent.tabs.setCurrentIndex(2)
        parent.items.setCurrentRow(1)
        assert parent.current.name == 'source.pdf'
        modal(parent.open_source, pages)
        assert parent.tabs.currentIndex() == 1 and parent.location == (2, 0)
        assert not parent.text.toPlainText() and not parent.enabled.isChecked()
        parent.title.setText('另一份知识')
        parent.text.setPlainText('另写的文字')
        parent.topics.setText('一处记号')
        parent.save_button.click()
        assert library.notes()[0].section == 2
        before = library.notes()
        parent.tabs.setCurrentIndex(0)
        parent.filter.setText('想法')
        assert parent.current and parent.current.title == '私人测试笔记'
        parent.filter.setText('找不到的内容')
        assert parent.current is None and not parent.delete_button.isEnabled()
        parent.filter.clear()
        assert parent.current and not parent.dirty
        modal(parent.preview_button, preview, NotePreviewDialog)
        assert parent.tabs.currentIndex() == 1 and parent.location == (2, 0)
        assert parent.current.title == '另一份知识' and not parent.dirty
        assert library.notes() == before and not trial_notes('一处记号')
        summary = {}
        assert verify(library, summary=summary)[0] == 3
        assert summary == {'notes': 2, 'linked': 2, 'reviews': 0}
        assert archive(library, io.BytesIO(b'one'), 'voice.md', '人物研究')
        assert archive(library, io.BytesIO(b'two'), 'voice.md', '独立试读一稿')
        assert archive(library, io.BytesIO(b'three'), 'voice.md', '独立试读一稿')
        grouped = AuthorDialog()
        choices = [grouped.source.itemText(i) for i in range(grouped.source.count())
                   if 'voice.md' in grouped.source.itemText(i)]
        assert len(choices) == 3 and any('人物研究 · voice.md' in s for s in choices)
        for version in ('第 1 版', '第 2 版'):
            assert any('独立试读一稿 · ' + version + ' · voice.md' in s for s in choices)
        grouped.reject()
        grouped.deleteLater()
        parent.source.setCurrentIndex(0)
        assert parent.location == (0, 0) and not parent.locate.isEnabled()
        parent.save_button.click()
        assert not library.notes()[0].source and library.notes()[0].section == 0
        picture = next(x for x in library.materials() if x.name.endswith('.png'))
        window = ReadingDialog(parent, library, picture, 'image')
        window.show()
        assert window.worker.wait(5000)
        pump()
        window.render_page()
        assert not window.canvas.pixmap().isNull() and not window.page.isVisible()
        assert not window.play.isVisible() and window.movie is None
        window.reject()
        window.deleteLater()
        pump()

        assert archive(library, animated_gif(), 'sample.gif', 'test')
        picture = next(x for x in library.materials() if x.name.endswith('.gif'))
        window = ReadingDialog(parent, library, picture, 'motion')
        window.show()
        assert window.worker.wait(5000)
        pump()
        assert window.play.isVisible() and window.movie.currentFrameNumber() == 0
        assert window.movie.frameCount() == 3 and window.movie.cacheMode() == QMovie.CacheNone
        window.step.click()
        assert window.movie.currentFrameNumber() == 1 and window.image.pixelColor(0, 0).name() == '#ffffff'
        window.step.click()
        assert window.movie.currentFrameNumber() == 2
        window.step.click()
        assert window.movie.currentFrameNumber() == 0 and window.location == (0, 0)
        window.play.click()
        assert window.movie.state() == QMovie.Running
        window.play.click()
        assert window.movie.state() == QMovie.Paused
        window.rewind.click()
        assert window.movie.state() == QMovie.NotRunning and window.movie.currentFrameNumber() == 0
        window.play.click()
        window.reject()
        assert window.movie is None and not window.buffer.isOpen() and not window.redraw.isActive()
        window.deleteLater()
        pump()
        assert archive(library, io.BytesIO(b'synthetic video'), 'demo.mp4', '形象演示')
        media = AuthorDialog()
        media.show()
        media.tabs.setCurrentIndex(2)
        assert media.current.name == 'demo.mp4'
        assert not media.open_source.isEnabled() and media.restore.isEnabled()
        assert '另存原件' in media.archive.toPlainText()
        media.from_material('persona')
        assert not media.locate.isEnabled() and media.source.currentData()
        with patch.object(media, 'discard', return_value=True):
            media.reject()
        media.deleteLater()
        pump()
        assert not list(Path(temp).rglob('*.gif')) and not list(Path(temp).rglob('*.mp4'))

        # Closing during decryption waits for the worker; never close a running thread.
        def slower(*args, **kwargs):
            deadline = time.monotonic() + 2
            while not kwargs['cancelled']() and time.monotonic() < deadline:
                time.sleep(.01)
            return None
        with patch('app.ui.ai_reading.read_material', side_effect=slower):
            window = ReadingDialog(parent, library, picture, 'cancel')
            window.show()
            window.reject()
            assert window.stopping and window.worker.wait(3000)
            pump()
            assert not window.isVisible() and window.result() == QDialog.Rejected
            window.deleteLater()
        parent.close()
        pump()
        assert not list(Path(temp).rglob('*.epub')) and not list(Path(temp).rglob('*.pdf'))
    print('Reading Qt smoke passed: in-memory EPUB, PDF, image and GIF, video archive, private links and cancellation.')


if __name__ == '__main__':
    try:
        main()
    finally:
        sys.excepthook = sys.__excepthook__
