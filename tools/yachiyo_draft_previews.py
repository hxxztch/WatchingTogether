"""Play locally provided drafts and reviews. No generation or storage."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout

from app.ai_edition import Preview
from app.ui.ai_trial import TrialPane, label
from tools.yachiyo_drafts import Reading, message_changes, review_gap, review_runs


def button(title, action):
    widget = QPushButton(title)
    widget.setAutoDefault(False)
    widget.clicked.connect(action)
    return widget


class LinePreview(QDialog):
    def __init__(self, parent, turn, text):
        super().__init__(parent)
        self.setWindowTitle('第 ' + turn.code + ' 轮 · 看逐句节奏')
        self.resize(520, 376)
        layout = QVBoxLayout(self)
        grid = QGridLayout()
        layout.addLayout(grid, 1)
        self.pane = pane = TrialPane('八千代', Preview.current(), grid, 0)
        for widget in (pane.heading, pane.summary, pane.info, pane.send_button):
            widget.hide()
        grid.setRowStretch(2, 1)
        self.info = label('离线预览，停顿和发送方式与日常聊天一致。')
        layout.addWidget(self.info)
        layout.addWidget(button('回去改稿', self.reject))
        pane.more.clicked.connect(lambda: pane.advance(on_done=self.finished_batch))
        pane.reveal.clicked.connect(lambda: pane.advance(all_parts=True, on_done=self.finished_batch))
        pane.add(turn.question, text, on_done=self.finished_batch)

    def finished_batch(self):
        self.info.setText('还有下文，可以接着看。' if self.pane.pending else '这轮说完啦。')

    def done(self, result):
        self.pane.clear()
        super().done(result)


class ScenePreview(QDialog):
    """Read a scene or a single review, starting each question together."""
    STATES = {'edited': '改写', 'kept': '保留', 'pending': '待评，沿用原答',
              'unsuitable': '换题，跳过此轮', 'removed': '删答'}

    @classmethod
    def review(cls, parent, question, answer, rewrite):
        row = Reading('', 'edited', question, answer, rewrite)
        return cls(parent, '原答与我的改写', (row,), single=True)

    def __init__(self, parent, title, rows, *, single=False):
        super().__init__(parent)
        self.single = single
        self.setWindowTitle(title if single else '连读本段  ·  ' + title)
        self.resize(878, 535)
        self.setMinimumSize(720, 410)
        self.rows = rows
        self.target = None
        self.gap = QTimer(self)
        self.gap.setSingleShot(True)
        self.gap.timeout.connect(self.next_question)
        self.stopped = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 14)
        layout.setSpacing(9)
        self.info = label()
        self.info.setObjectName('status')
        layout.addWidget(self.info)
        grid = QGridLayout()
        layout.addLayout(grid, 1)
        self.panes = []
        names = ('原答', '我的改写') if single else ('原稿', '当前稿')
        for index, name in enumerate(names):
            pane = TrialPane(name, Preview.current(), grid, index)
            pane.heading.setText(name)
            for widget in (pane.summary, pane.info, pane.send_button):
                widget.hide()
            if not single:
                pane.transcript.setPlaceholderText('本段从第一轮开始。')
            self.panes.append(pane)
        grid.setRowStretch(2, 1)
        if single:
            note = '按日常试聊的分句和停顿重放这两段文字。仅在本机预览。'
        else:
            note = ' '.join(review_gap(run) for run in review_runs(rows) if run.preceding)
            note = note or '离线逐句试读，等两边说完再读下一轮。待评不计作保留，换题不显示原问和回答。'
        self.note = label(note)
        layout.addWidget(self.note)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.pause = button('暂停', self.pause_reading)
        self.again = button('从头读', self.start)
        self.full = button('立即看完' if single else '看完整段', lambda: self.start(full=True))
        for widget in (self.pause, self.again, self.full):
            controls.addWidget(widget)
        controls.addStretch(1)
        self.jumps = []
        for i, row in enumerate(() if single else rows):
            jump = button('改 ' + row.code, lambda checked=False, n=i: self.visit(n))
            jump.setAccessibleName(f'回到第 {row.code} 轮改稿')
            self.jumps.append(jump)
            controls.addWidget(jump)
        controls.addWidget(button('返回', self.reject))
        self.start()

    def reset(self):
        self.gap.stop()
        self.stopped.clear()
        for pane in self.panes:
            pane.clear()

    def start(self, *, full=False):
        self.reset()
        self.index = -1
        self.pause.setText('暂停')
        self.pause.setEnabled(not full)
        self.full.setEnabled(not full)
        if not full:
            self.next_question()
            return
        for self.index, row in enumerate(self.rows):
            self.display(row, timed=False)
        for pane in self.panes:
            pane.transcript.verticalScrollBar().setValue(0)
        self.finished_reading()

    def next_question(self):
        self.gap.stop()
        self.index += 1
        row = self.rows[self.index]
        self.info.setText('逐句对照' if self.single else
                          f'正在读第 {row.code} 轮   ·   {self.index + 1} / {len(self.rows)}')
        self.display(row, timed=True)
        self.check_delivery()

    def display(self, row, *, timed):
        for pane, answer in zip(self.panes, (row.original, row.current)):
            if row.state == 'unsuitable':
                pane.transcript.appendPlainText(f'第 {row.code} 轮  ·  换题，跳过此轮')
                continue
            pane.transcript.user(row.question, sample_turn=None if self.single else int(row.code))
            if answer:
                pane.add(row.question, answer, user_visible=True, on_done=self.check_delivery if timed else None)
                if not timed:
                    pane.advance(all_parts=True)
            else:
                pane.transcript.appendPlainText('本轮删答')
        if self.single:
            return
        if row.state not in ('unsuitable', 'removed'):
            self.panes[1].heading.setText('当前稿  ·  ' + self.STATES[row.state])
        else:
            self.panes[1].heading.setText('当前稿')

    def check_delivery(self):
        # Keep the same pauses within each reply as the one-line preview.
        # In a local read-through the next batch can follow without a send.
        for pane in self.panes:
            if pane.pending and not pane.speech:
                pane.advance(on_done=self.check_delivery)
        if any(pane.speech for pane in self.panes):
            return
        if self.index + 1 < len(self.rows):
            self.gap.start(1000)
        else:
            self.finished_reading()

    def finished_reading(self):
        self.pause.setEnabled(False)
        self.full.setEnabled(False)
        if self.single:
            _, old, new = message_changes(self.rows)[0]
            self.info.setText(f'原答 {old} 条消息    ·    我的改写 {new} 条消息')
            return
        self.panes[1].heading.setText('当前稿')
        summary = '     '.join(f'{row.code}  {self.STATES[row.state]}' for row in self.rows)
        self.info.setText('全段已显示   ·   ' + summary)

    def pause_reading(self):
        if self.stopped:
            for timer, remaining in self.stopped.items():
                timer.start(remaining)
            self.stopped.clear()
            for pane in self.panes:
                pane.transcript.set_waiting(bool(pane.speech))
            self.pause.setText('暂停')
            return
        for timer in (self.gap, *(pane.reply_timer for pane in self.panes)):
            if timer.isActive():
                self.stopped[timer] = max(1, timer.remainingTime())
                timer.stop()
        for pane in self.panes:
            pane.transcript.set_waiting(False)
        self.pause.setText('继续读')

    def visit(self, row):
        self.target = row
        self.accept()

    def done(self, result):
        self.reset()
        super().done(result)
