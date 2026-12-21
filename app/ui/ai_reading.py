"""In-memory source viewer for the registered author workspace only."""
from importlib import import_module

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QImageReader, QMovie, QPixmap, QTextCursor
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from app.ai_author import NOTE_KINDS
from app.ai_memory_store import StoreError
from app.ai_reading import matches, read_material


class ReadingWorker(QThread):
    progress = Signal(int)

    def __init__(self, library, item, parent):
        super().__init__(parent)
        self.library, self.item = library, item
        self.result = None
        self.error = '无法在这里打开这份原件。可以另存后用本机软件查看。'

    def run(self):
        try:
            self.result = read_material(self.library, self.item, progress=self.progress.emit,
                                        cancelled=self.isInterruptionRequested)
        except StoreError as exc:
            self.error = str(exc)
        except (MemoryError, OSError, ValueError, RuntimeError):
            pass


def button(text, action):
    item = QPushButton(text)
    item.setAutoDefault(False)
    item.clicked.connect(action)
    return item


def label(text):
    item = QLabel(text)
    item.setTextFormat(Qt.PlainText)
    item.setWordWrap(True)
    return item


class ReadingDialog(QDialog):
    """Only a source link and two numbers may be returned to the note editor."""
    def __init__(self, parent, library, item, title, *, location=(0, 0), editing=False):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 阅读原件')
        self.resize(875, 680)
        self.setMinimumSize(610, 442)
        self.location = location
        self.target = ''
        self.stopping = False
        self.pdf = self.buffer = self.image = self.movie = None
        self.zoom = 1.0
        self.sections = ()
        self.hits = []
        self.hit = -1
        self.redraw = QTimer(self)
        self.redraw.setSingleShot(True)
        self.redraw.timeout.connect(self.render_page)
        layout = QVBoxLayout(self)
        self.name = label(title)
        self.name.setStyleSheet('font-weight: 600; font-size: 16px')
        layout.addWidget(self.name)
        layout.addWidget(label('仅在本机查看。关联后只记住原件版本和位置，正文由你自己写。'))
        self.progress = QProgressBar()
        layout.addWidget(self.progress)
        self.words = QWidget()
        line = QHBoxLayout(self.words)
        line.setContentsMargins(0, 0, 0, 0)
        self.chapters = QComboBox()
        self.chapters.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.chapters.setMinimumContentsLength(8)
        self.chapters.setAccessibleName('章节')
        self.chapters.currentIndexChanged.connect(self.show_section)
        line.addWidget(self.chapters, 2)
        self.query = QLineEdit()
        self.query.setMaxLength(100)
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText('在全文查找，按回车跳转')
        self.query.setAccessibleName('查找原件全文')
        self.query.textChanged.connect(self.clear_hits)
        self.query.returnPressed.connect(self.find_next)
        line.addWidget(self.query, 3)
        self.results = label('')
        line.addWidget(self.results)
        line.addWidget(button('上一处', lambda: self.find_next(-1)))
        self.next_hit = button('下一处', lambda: self.find_next())
        line.addWidget(self.next_hit)
        layout.addWidget(self.words)
        self.text = QPlainTextEdit(readOnly=True)
        self.text.setAccessibleName('本机原件文字')
        self.text.setTabChangesFocus(True)
        self.text.document().setDocumentMargin(14)
        self.text.setStyleSheet('font-size: 16px')
        self.text.cursorPositionChanged.connect(self.show_position)
        layout.addWidget(self.text, 1)
        self.pages = QWidget()
        line = QHBoxLayout(self.pages)
        line.setContentsMargins(0, 0, 0, 0)
        self.back = button('上一页', lambda: self.page.stepDown())
        self.page = QSpinBox()
        self.page.setAccessibleName('PDF 页码')
        self.page.setKeyboardTracking(False)
        self.page.valueChanged.connect(self.change_page)
        self.forward = button('下一页', lambda: self.page.stepUp())
        for control in (self.back, self.page, self.forward):
            line.addWidget(control)
        self.play = button('播放动图', self.toggle_motion)
        self.rewind = button('首帧', self.first_frame)
        self.step = button('下一帧', self.next_frame)
        for control in (self.play, self.rewind, self.step):
            line.addWidget(control)
            control.hide()
        line.addStretch()
        line.addWidget(button('缩小', lambda: self.scale(0.8)))
        self.fit = button('适合宽度', lambda: self.scale(0))
        line.addWidget(self.fit)
        line.addWidget(button('放大', lambda: self.scale(1.25)))
        layout.addWidget(self.pages)
        self.picture = QScrollArea()
        self.canvas = QLabel()
        self.picture.setWidget(self.canvas)
        self.picture.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        layout.addWidget(self.picture, 1)
        self.info = label('正在本机读取并核对原件…')
        layout.addWidget(self.info)
        actions = QHBoxLayout()
        self.links = {}
        options = {'link': '关联当前位置'} if editing else {
            kind: '据此新建' + name for kind, name in NOTE_KINDS.items()}
        for key, caption in options.items():
            action = button(caption, lambda checked=False, k=key: self.choose(k))
            actions.addWidget(action)
            self.links[key] = action
        actions.addStretch()
        self.exit_button = button('停止读取', self.reject)
        actions.addWidget(self.exit_button)
        layout.addLayout(actions)
        for widget in (self.pages, self.picture, self.words, self.text, *self.links.values()):
            widget.hide()
        self.worker = ReadingWorker(library, item, self)
        self.worker.progress.connect(self.progress.setValue)
        self.worker.finished.connect(self.loaded)
        self.worker.start()

    def loaded(self):
        worker, self.worker = self.worker, None
        worker.deleteLater()
        self.progress.hide()
        self.exit_button.setText('关闭')
        if self.stopping:
            self.reject()
            return
        document, worker.result = worker.result, None
        if document is None:
            self.info.setText(worker.error)
            return
        try:
            if document.sections:
                self.show_text(document)
            else:
                self.show_image(document)
        except (StoreError, MemoryError, ImportError, RuntimeError, ValueError) as error:
            self.info.setText(str(error) if isinstance(error, StoreError) else worker.error)
            return
        for action in self.links.values():
            action.show()

    def show_text(self, document):
        self.sections = document.sections
        self.ebook = document.kind == 'epub'
        self.words.show()
        self.text.show()
        self.chapters.setVisible(self.ebook)
        self.chapters.blockSignals(True)
        for index, chapter in enumerate(self.sections):
            self.chapters.addItem(f'{index + 1}　{chapter.title}')
        self.chapters.setCurrentIndex(-1)
        self.chapters.blockSignals(False)
        section, paragraph = self.location
        self.chapters.setCurrentIndex(min(len(self.sections), max(1, section)) - 1)
        self.move_to(max(0, paragraph - 1))
        self.query.setFocus()

    def show_section(self, index):
        if 0 <= index < len(self.sections):
            self.text.setPlainText('\n'.join(self.sections[index].lines))
            self.show_position()

    def move_to(self, line, offset=0, length=0):
        block = self.text.document().findBlockByNumber(line)
        if block.isValid():
            cursor = QTextCursor(block)
            cursor.setPosition(block.position() + offset)
            if length:
                cursor.setPosition(cursor.position() + length, QTextCursor.KeepAnchor)
            self.text.setTextCursor(cursor)
            self.text.centerCursor()
            self.show_position()

    def show_position(self):
        if not self.sections:
            return
        section = self.chapters.currentIndex()
        line = self.text.textCursor().blockNumber() + 1
        self.location = section + 1, line
        desc = '段' if self.ebook else '行'
        self.info.setText(f'第 {line} {desc}，共 {len(self.sections[section].lines)} {desc}。点选文字即可定位。')

    def clear_hits(self):
        self.hits.clear()
        self.hit = -1
        self.results.clear()

    def find_next(self, direction=1):
        if not self.query.text().strip():
            self.query.setFocus()
            return
        if not self.hits:
            self.hits = list(matches(self.sections, self.query.text()))
            if not self.hits:
                self.results.setText('未找到')
                return
            self.hit = 0 if direction >= 0 else len(self.hits) - 1
        else:
            self.hit = (self.hit + direction) % len(self.hits)
        section, line, offset, length = self.hits[self.hit]
        self.chapters.setCurrentIndex(section)
        self.move_to(line, offset, length)
        total = len(self.hits)
        self.results.setText(f'{self.hit + 1} / {total}' + ('+' if total == 2000 else ''))

    def show_image(self, document):
        self.buffer = QBuffer(self)
        self.buffer.setData(QByteArray(document.data))
        self.buffer.open(QIODevice.ReadOnly)
        if document.kind == 'pdf':
            pdf = import_module('PySide6.QtPdf').QPdfDocument
            self.pdf = pdf(self)
            self.pdf.load(self.buffer)
            if self.pdf.status() != pdf.Status.Ready or self.pdf.pageCount() < 1:
                raise StoreError('PDF 无法直接阅读。请检查文件是否需要密码。')
            pages = self.pdf.pageCount()
            self.page.blockSignals(True)
            self.page.setRange(1, pages)
            self.page.setValue(min(pages, max(self.location[0], 1)))
            self.page.setSuffix(' / ' + str(pages))
            self.page.blockSignals(False)
            self.info.setText('按 PDF 页码定位，可能与书内页码不同。扫描页可放大查看。')
        else:
            for control in (self.page, self.back, self.forward):
                control.hide()
            reader = QImageReader(self.buffer)
            reader.setAutoTransform(True)
            fmt = reader.format()
            motion = reader.supportsAnimation() and reader.imageCount() > 1
            self.image = reader.read()
            if self.image.isNull():
                raise StoreError('无法显示这张图片。')
            del reader
            self.info.setText('单帧参考图。' if not motion else '仅显示首帧，无法播放这张动图。')
            if motion and fmt in QMovie.supportedFormats() and self.buffer.seek(0):
                self.prepare_motion(fmt)
        self.pages.show()
        self.picture.show()
        self.change_page()

    def prepare_motion(self, fmt):
        movie = QMovie(self.buffer, fmt, self)
        movie.setCacheMode(QMovie.CacheNone)
        if not movie.isValid() or not movie.jumpToFrame(0):
            movie.setDevice(None)
            movie.deleteLater()
            return
        self.movie = movie
        for control in (self.play, self.rewind, self.step):
            control.show()
        self.fit.setText('适合窗口')
        movie.frameChanged.connect(self.show_frame)
        movie.stateChanged.connect(self.motion_state)
        movie.error.connect(self.motion_error)
        self.show_frame(0)

    def show_frame(self, index):
        if self.movie is None:
            return
        self.image = self.movie.currentImage()
        self.info.setText(f'第 {index + 1} / {self.movie.frameCount()} 帧　·　关联出处时保留整张动图。')
        self.redraw.start(0)

    def motion_state(self, state):
        self.play.setText('暂停动图' if state == QMovie.Running else '播放动图')

    def motion_error(self, *_):
        self.info.setText('动图无法继续播放。可以另存原件后查看。')
        for control in (self.play, self.rewind, self.step):
            control.setEnabled(False)

    def toggle_motion(self):
        if self.movie.state() == QMovie.NotRunning:
            if self.movie.currentFrameNumber() + 1 == self.movie.frameCount():
                self.first_frame()
            self.movie.start()
        else:
            self.movie.setPaused(self.movie.state() == QMovie.Running)

    def first_frame(self):
        self.movie.stop()
        # Qt's uncached GIF decoder can signal a read error when asked to seek
        # backward, even on a seekable buffer. Restart its reader at byte zero.
        self.movie.setDevice(None)
        self.buffer.seek(0)
        self.movie.setDevice(self.buffer)
        if not self.movie.jumpToFrame(0):
            self.motion_error()

    def next_frame(self):
        if self.movie.state() == QMovie.Running:
            self.movie.setPaused(True)
        if self.movie.currentFrameNumber() + 1 == self.movie.frameCount():
            self.first_frame()
        else:
            self.movie.jumpToNextFrame()

    def change_page(self):
        if self.pdf:
            self.location = self.page.value(), 0
            self.back.setEnabled(self.page.value() > 1)
            self.forward.setEnabled(self.page.value() < self.page.maximum())
        self.picture.verticalScrollBar().setValue(0)
        self.redraw.start(0)

    def scale(self, factor):
        self.zoom = min(4.0, max(0.3, self.zoom * factor)) if factor else 1.0
        self.redraw.start(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, 'buffer', None) is not None:
            self.redraw.start(75)

    def render_page(self):
        if not self.buffer or not self.picture.isVisible():
            return
        page = self.page.value() - 1
        size = self.pdf.pagePointSize(page) if self.pdf else self.image.size()
        if not size.isValid() or size.isEmpty():
            self.canvas.clear()
            self.info.setText('无法显示此页。')
            return
        fit = max(120, self.picture.width() - 24) / size.width()
        if self.movie:
            fit = min(fit, max(80, self.picture.height() - 12) / size.height())
        scale = min(fit * self.zoom, 4096 / max(size.width(), size.height()))
        target = QSize(max(1, round(size.width() * scale)), max(1, round(size.height() * scale)))
        image = (self.pdf.render(page, target) if self.pdf else
                 self.image.scaled(target, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.canvas.setPixmap(QPixmap.fromImage(image))
        self.canvas.resize(image.size())

    def choose(self, target):
        self.target = target
        self.accept()

    def done(self, result):
        if self.worker is not None:
            self.stopping = True
            self.worker.requestInterruption()
            self.info.setText('正在停止读取…')
            return
        if self.movie:
            self.movie.stop()
            self.movie.setDevice(None)
            self.movie = None
        self.redraw.stop()
        if self.pdf:
            self.pdf.close()
        if self.buffer:
            self.buffer.close()
        super().done(result)
