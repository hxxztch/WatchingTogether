"""An independent, explicitly launched trial of frozen source files."""
import json
import os
from pathlib import Path
from secrets import randbelow
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QPushButton, QVBoxLayout)

from app.ai_author import SAMPLE_FOCUS, SAMPLE_KINDS, ConversationSample
from app.ai_edition import Preview
from app.ai_memory_store import StoreError
from app.ai_providers import PROVIDERS, profile
from app.ai_search import sensitive_text, validate_query
from app.ai_trial import inspect_trial, trial_route
from app.ai_turn import RECENT_MESSAGES
from app.ui.ai_assistant import ChatWorker
from app.ui.ai_pet import AIPetWidget
from app.ui.ai_plan_preview import PlanPreview
from app.ui.ai_trial import TrialInspectionDialog, TrialPane, label
from app.ui.shell import WARM_STYLE
from tools.yachiyo_feedback import Feedback, Review, read_study, verify
from tools.yachiyo_comparisons import CHOICES, RESULTS, Comparisons

STYLE = WARM_STYLE + """
QPlainTextEdit { background: white; border: 1px solid #e9dfd6; border-radius: 10px;
                 padding: 9px; font-size: 14px; line-height: 1.6; }
QPlainTextEdit:focus { border-color: #ca916b; }
QPlainTextEdit#context { background: #f3ebe3; border: none; }
QPlainTextEdit#selected { border: 1px solid #c8845e; background: #fffaf4; }
QFrame#card QPlainTextEdit { background: #fdfbf9; }
QPushButton#primary:enabled { color: #ffffff; background: #a85935; border-color: #a85935; }
QPushButton#primary:hover { background: #934523; }
QPushButton#primary:disabled, QPushButton:disabled { color: #968d86; border-color: #e3d9d1; background: #f0ebe7; }
QPushButton#rating:checked { color: #8c4521; background: #f7e1d1; border: 1px solid #ca8d65; font-weight: 600; }
QLabel#subtle { color: #71665e; }
QComboBox { padding-right: 24px; }
"""


class Choice(QComboBox):
    """Show that the warm shell's borderless combo boxes can be opened."""
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor('#987c68'), 1.5))
        x, y = self.width() - 16, self.height() // 2
        painter.drawLine(x-4, y-2, x, y+2)
        painter.drawLine(x, y+2, x+4, y-2)
        painter.end()


def action(text, fn):
    button = QPushButton(text)
    button.setAutoDefault(False)
    button.clicked.connect(lambda: fn())
    return button


def box(row, mapping):
    control = Choice()
    for value, title in mapping.items():
        control.addItem(title, value)
    row.addWidget(control)
    return control


def section(layout, text, style='subtle'):
    heading = label(text)
    heading.setObjectName(style)
    layout.addWidget(heading)
    return heading


def row(layout):
    line = QHBoxLayout()
    layout.addLayout(line)
    return line


def title(meta):
    slot = meta['slot']
    return f"{slot[4:6]}/{slot[6:8]}  {slot[9:11]}:{slot[11:13]}  ·  {meta['commit'][:7]}"


class Editor(QPlainTextEdit):
    submit = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() & Qt.ShiftModifier:
            self.submit.emit()
            return
        super().keyPressEvent(event)


def read_dialog(panel):
    """A closed review must not leave a hidden copy of an unsaved draft on its parent."""
    try:
        return panel.exec()
    finally:
        panel.deleteLater()


def compare_reply(parent, question, answer, rewrite):
    from tools.yachiyo_draft_previews import ScenePreview
    read_dialog(ScenePreview.review(parent, question, answer, rewrite))


class Rate(QDialog):
    def __init__(self, parent, case, question, answer, provider, *, practice=False):
        super().__init__(parent)
        self.meta, self.case, self.practice = parent.meta, case, practice
        self.question, self.answer, self.provider = question, answer, provider
        self.setWindowTitle('试改示例' if practice else '给这句留个评价')
        self.resize(596, 578)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 15, 16, 14)
        layout.setSpacing(9)
        section(layout, '试改示例  ·  预写对白，不调用接口，不保存' if practice else
                title(self.meta) + '   ' + (PROVIDERS[provider][0] if provider else '离线模拟'))
        text = QPlainTextEdit('你　' + question + '\n\n八千代　' + answer)
        text.setAccessibleName('本轮原问和原答')
        text.setReadOnly(True)
        text.setTabChangesFocus(True)
        text.setMinimumHeight(88)
        layout.addWidget(text, 1)
        line = row(layout)
        self.kind = QButtonGroup(self)
        for key in ('like', 'miss', 'unsure'):
            button = QPushButton(SAMPLE_KINDS[key])
            button.setObjectName('rating')
            button.setProperty('rating', key)
            button.setCheckable(True)
            button.setAutoDefault(False)
            self.kind.addButton(button)
            line.addWidget(button)
        self.focus = box(line, SAMPLE_FOCUS)
        self.focus.setAccessibleName('评价的方面')
        line.setStretch(3, 1)
        self.comment = QLineEdit()
        self.comment.setAccessibleName('评语')
        self.comment.setPlaceholderText('可选 · 哪儿像她，哪儿让你出戏？')
        self.comment.setMaxLength(300)
        layout.addWidget(self.comment)
        head = row(layout)
        head.addWidget(label('我的改写  ·  可选'))
        self.count = label()
        self.count.setObjectName('subtle')
        head.addWidget(self.count, 1)
        self.use_answer = action('从原答开始', self.prefill)
        self.compare = action('对照节奏', self.preview)
        head.addWidget(self.use_answer)
        head.addWidget(self.compare)
        self.rewrite = QPlainTextEdit()
        self.rewrite.setAccessibleName('我的改写，回车换行，最多 600 字')
        self.rewrite.setTabChangesFocus(True)
        self.rewrite.setMinimumHeight(96)
        self.rewrite.setPlaceholderText('换成她，你觉得会怎么说？\n按回车换行，点「对照节奏」看两边怎么分句。')
        layout.addWidget(self.rewrite, 1)
        self.status = section(layout, '')
        buttons = row(layout)
        buttons.addWidget(action('返回' if practice else '取消', self.reject))
        self.submit = action('保存评价', self.save)
        self.submit.setObjectName('primary')
        buttons.addWidget(self.submit)
        if practice:
            for part in (*self.kind.buttons(), self.focus, self.comment, self.submit):
                part.hide()
        self.rewrite.textChanged.connect(self.refresh)
        self.kind.buttonClicked.connect(self.refresh)
        self.refresh()

    def proposed(self):
        text = self.rewrite.toPlainText().strip()
        return '' if text == self.answer.strip() else text

    def refresh(self):
        text = self.rewrite.toPlainText().strip()
        self.count.setText(f'{len(text)} / 600')
        self.use_answer.setEnabled(not text)
        # Keep long drafts intact and let the author choose what to shorten.
        changed = bool(text) and text != self.answer.strip()
        over = changed and len(text) > 600
        self.submit.setEnabled(not self.practice and not over and self.kind.checkedButton() is not None)
        self.compare.setEnabled(not over and changed)
        if over:
            self.status.setText('改写超过 600 字。请先缩短一些，原文会保留在输入框里。')
        elif self.practice:
            self.status.setText('可以从原答开始，试试换个停顿。返回时会清空这次练习。')
        elif text and not changed:
            self.status.setText('和原答相同，保存时只记评价，不另存改写。')
        else:
            self.status.setText('仅在本机加密保存本轮问答、版本、题号、接口类别和评价。评语和改写不会发给模型。')

    def prefill(self):
        if not self.rewrite.toPlainText().strip():
            self.rewrite.setPlainText(self.answer)
        self.rewrite.setFocus()

    def preview(self):
        proposed = self.proposed()
        if not proposed or len(proposed) > 600:
            return
        if sensitive_text(proposed, '' if self.practice else self.parent().transport['api_key']):
            self.status.setText('请移除敏感信息。')
            return
        compare_reply(self, self.question, self.answer, proposed)
        self.rewrite.setFocus()

    def reject(self):
        if self.proposed() or self.comment.text().strip():
            prompt = '返回后练习里的改写会清空。确定返回吗？' if self.practice else '评语和改写还没保存。确定放弃吗？'
            if QMessageBox.question(self, self.windowTitle(), prompt,
                                    QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Discard:
                return
        super().reject()

    def save(self):
        if self.practice or self.kind.checkedButton() is None:
            return
        sample = ConversationSample(self.question, self.answer, self.kind.checkedButton().property('rating'),
                                    self.comment.text().strip(), focus=self.focus.currentData(),
                                    rewrite=self.proposed(), provider=self.provider)
        try:
            key = self.parent().transport['api_key']
            if any(sensitive_text(t, key) for t in (sample.question, sample.answer, sample.comment, sample.rewrite) if t):
                raise ValueError('请移除敏感信息。')
            Feedback().save(Review(self.meta['slot'], self.meta['commit'], self.case,
                                   'live' if self.provider else 'offline', sample))
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        except (OSError, sqlite3.Error):
            self.status.setText('本机加密保存失败。请检查当前 Windows 账户和可用空间。')
            return
        self.accept()


class ReviewList(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('我的评价 · 此体验版')
        self.resize(530, 365)
        self.meta = parent.meta
        layout = QVBoxLayout(self)
        self.status = section(layout, title(self.meta))
        self.items = Choice()
        self.items.currentIndexChanged.connect(self.show_selected)
        layout.addWidget(self.items)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText('试聊后点「评价这句」可以留下改写。也可以先用「试改示例」看看分句的效果。')
        layout.addWidget(self.detail)
        buttons = row(layout)
        self.practice = action('试改示例', self.practice_rewrite)
        buttons.addWidget(self.practice)
        self.remove = action('删除这条', self.delete)
        buttons.addWidget(self.remove)
        self.compare = action('对照节奏', self.preview)
        self.compare.setEnabled(False)
        buttons.addWidget(self.compare)
        buttons.addWidget(action('返回', self.accept))
        self.refresh()

    def refresh(self):
        self.items.clear()
        self.detail.clear()
        self.items.hide()
        self.remove.setEnabled(False)
        try:
            reviews, bad = Feedback().read()
        except (OSError, sqlite3.Error):
            self.status.setText('本机评价暂时无法打开。')
            return
        self.reviews = [r for r in reviews if r.slot == self.meta['slot'] and r.commit == self.meta['commit']]
        for item in self.reviews:
            s = item.sample
            source = PROVIDERS[s.provider][0] if s.provider else '离线模拟'
            self.items.addItem(' · '.join([source, SAMPLE_KINDS[s.kind], s.question[:24]]))
        self.items.setVisible(bool(self.reviews))
        self.remove.setEnabled(bool(self.reviews))
        self.status.setText(title(self.meta) + f'   本版 {len(self.reviews)} 条' +
                            (f'   本机另有 {bad} 条无法读取' if bad else ''))

    def practice_rewrite(self):
        dialog = Rate(self, '', '我抢到两张票，给小八留了一张。', '咦，我也有份呀？\n这回我可以和你一起坐在台下了！',
                      '', practice=True)
        read_dialog(dialog)

    def preview(self):
        index = self.items.currentIndex()
        if 0 <= index < len(self.reviews):
            sample = self.reviews[index].sample
            if sample.rewrite:
                compare_reply(self, sample.question, sample.answer, sample.rewrite)

    def show_selected(self, index):
        self.compare.setEnabled(index >= 0 and bool(self.reviews[index].sample.rewrite))
        if index >= 0:
            s = self.reviews[index].sample
            self.detail.setPlainText(f'你　{s.question}\n八千代　{s.answer}\n\n{SAMPLE_FOCUS[s.focus]}'
                                     f'\n{s.comment}\n\n你的改写　{s.rewrite or "未填写"}')

    def delete(self):
        index = self.items.currentIndex()
        if index < 0 or QMessageBox.question(self, '删除评价', '删除后无法恢复，确定删除这条评价吗？',
                                              QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            Feedback().delete(self.reviews[index])
        except (OSError, ValueError, sqlite3.Error):
            self.status.setText('删除未完成，请重新打开评价。')
            return
        self.refresh()


def current_transport(name=None):
    # Only read the checkout's transport profile. No config file in the checkpoint.
    config = ROOT.parent.parent / 'watching-together-test0.1.10' / 'config.json'
    try:
        data = json.loads(config.read_text(encoding='utf-8-sig'))
        if not isinstance(data, dict):
            raise ValueError()
        return profile(data, name)
    except (ValueError, OSError, RecursionError):
        return profile({}, name)


class StudyDialog(QDialog):
    """Look at the two original simulations in either order. Only the identified candidate can be rated."""
    def __init__(self, owner):
        super().__init__(owner)
        self.meta, self.transport = owner.meta, owner.transport
        self.owner = owner
        self.setWindowTitle('八千代 · 同题试读')
        self.resize(745, 480)
        page = QVBoxLayout(self)
        page.setContentsMargins(20, 16, 20, 16)
        page.setSpacing(10)
        section(page, '离线试读   /   ' + title(self.meta), 'eyebrow')
        top = row(page)
        self.topics = box(top, {key: text for key, text in owner.meta['topics'] if key in owner.offline})
        self.topics.setCurrentIndex(self.topics.findData(owner.menu.currentData()))
        self.selector = Choice()
        top.addWidget(self.selector)
        top.setStretch(0, 1)
        self.context = QPlainTextEdit()
        self.context.setObjectName('context')
        self.context.setReadOnly(True)
        self.context.setMinimumHeight(116)
        page.addWidget(self.context, 2)
        self.captions, self.texts = [], []
        halves = row(page)
        page.setStretch(page.count()-1, 2)
        for _ in range(2):
            side = QVBoxLayout()
            halves.addLayout(side)
            self.captions.append(section(side, '', 'cardTitle'))
            text = QPlainTextEdit()
            text.setReadOnly(True)
            text.setMinimumHeight(110)
            text.setAccessibleName('模拟回答')
            self.texts.append(text)
            side.addWidget(text)
        self.status = section(page, '')
        self.status.setMinimumHeight(34)
        buttons = row(page)
        self.reveal = action('看版本', self.identify)
        self.save = action('评价本版', self.rate)
        self.save.setObjectName('primary')
        buttons.addWidget(self.reveal)
        buttons.addWidget(self.save)
        buttons.addStretch()
        buttons.addWidget(action('下一组', self.next_pair))
        buttons.addWidget(action('返回试聊', self.accept))
        self.topics.currentIndexChanged.connect(self.load_topic)
        self.selector.currentIndexChanged.connect(self.present)
        self.load_topic()

    def load_topic(self):
        key = self.topics.currentData()
        case = self.owner.deck[key]
        context = ''.join('你　' + q + '\n八千代　' + a + '\n\n' for q, a in case.get('prior', []))
        self.context.setPlainText(context + '你　' + case['ask'])
        count = len(self.owner.offline[key])
        self.selector.blockSignals(True)
        self.selector.clear()
        self.selector.addItems([f'第 {i+1} 组 / 共 {count} 组' for i in range(count)])
        self.selector.blockSignals(False)
        self.present()

    def present(self):
        self.key = self.topics.currentData()
        draw = self.selector.currentIndex()
        self.current = self.owner.offline[self.key][draw]
        for text in self.texts:
            text.setObjectName('')
            text.style().polish(text)
        paired = self.key in self.owner.comparisons
        self.column = randbelow(2) if paired else 0
        self.texts[self.column].setPlainText(self.current)
        self.texts[1].setVisible(paired)
        self.captions[1].setVisible(paired)
        self.reveal.setVisible(paired)
        self.save.setEnabled(not paired)
        if paired:
            self.texts[1-self.column].setPlainText(self.owner.comparisons[self.key][draw])
            self.captions[0].setText('回答 A')
            self.captions[1].setText('回答 B')
            self.status.setText('两条都是预存的模拟回答，左右随机。先选一句你更愿意听的，再点“看版本”。')
        else:
            self.captions[0].setText('本版提示')
            self.status.setText('预存的模拟回答。试读不发请求，也不改变试聊。')

    def identify(self):
        self.texts[self.column].setObjectName('selected')
        self.texts[self.column].style().polish(self.texts[self.column])
        self.captions[self.column].setText('本版提示')
        self.captions[1-self.column].setText('对照提示')
        self.status.setText('对照来自同一轮实验，可能早于上个固定版。只给本版回答留评价。')
        self.reveal.hide()
        self.save.setEnabled(True)

    def rate(self):
        if not self.save.isEnabled():
            return
        question = self.owner.deck[self.key]['ask']
        if read_dialog(Rate(self, self.key, question, self.current, '')) == QDialog.Accepted:
            self.save.setEnabled(False)
            self.status.setText('已保存这条模拟回答的评价。回到试聊，点“我的评价”可回看或删除。')
            self.owner.status.setText('已保存离线试读评价。')

    def next_pair(self):
        if self.selector.currentIndex() + 1 < self.selector.count():
            self.selector.setCurrentIndex(self.selector.currentIndex() + 1)
        elif self.topics.count() > 1:
            self.topics.setCurrentIndex((self.topics.currentIndex() + 1) % self.topics.count())
        else:
            self.selector.setCurrentIndex(0)


class PairReader(QDialog):
    """Compare stored answers, outside the live chat and checkpoint reviews."""
    def __init__(self, parent, series):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 同题盲选')
        self.resize(890, 675)
        self.series = series
        self.index = next((i for i, v in enumerate(series.votes) if not v.choice), 0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        top = row(layout)
        self.progress = section(top, '', 'cardTitle')
        top.addStretch()
        self.back = action('上一组', lambda: self.move(-1))
        self.forward = action('下一组', lambda: self.move(1))
        top.addWidget(self.back)
        top.addWidget(self.forward)
        section(layout, f'历史实验  ·  {series.series}　同一模型、同一段前文，两版提示的真实回答。'
                        '和当前固定版分开评价，全程离线。')
        self.context = QPlainTextEdit()
        self.context.setObjectName('context')
        self.context.setReadOnly(True)
        self.context.setMaximumHeight(148)
        layout.addWidget(self.context)
        self.question = section(layout, '', 'cardTitle')
        sides = row(layout)
        self.captions, self.outputs = [], []
        for name in 'AB':
            column = QVBoxLayout()
            sides.addLayout(column, 1)
            self.captions.append(section(column, '回答 ' + name, 'eyebrow'))
            answer = QPlainTextEdit()
            answer.setReadOnly(True)
            column.addWidget(answer, 1)
            self.outputs.append(answer)
        layout.setStretchFactor(sides, 4)
        options = row(layout)
        self.options = QButtonGroup(self)
        self.buttons = {}
        for key, caption in CHOICES.items():
            button = action(caption, self.changed)
            button.setCheckable(True)
            button.setObjectName('rating')
            self.buttons[key] = button
            self.options.addButton(button)
            options.addWidget(button, 1)
        self.note = QPlainTextEdit()
        self.note.setMaximumHeight(84)
        self.note.setPlaceholderText('哪里像她，或者你想让她怎么说？可以留空。')
        self.note.textChanged.connect(self.changed)
        layout.addWidget(self.note)
        self.status = section(layout, '')
        controls = row(layout)
        self.show_source = action('查看来源', self.identify)
        self.undo = action('撤回评价', self.withdraw)
        self.save = action('保存', self.store)
        self.save_next = action('保存并继续', self.advance)
        self.save_next.setObjectName('primary')
        controls.addWidget(self.show_source)
        controls.addWidget(self.undo)
        controls.addStretch()
        controls.addWidget(self.save)
        controls.addWidget(self.save_next)
        controls.addWidget(action('返回', self.reject))
        self.load_group()

    def load_group(self):
        pair, vote = self.series.items[self.index], self.series.votes[self.index]
        self.context.setVisible(bool(pair.history))
        self.context.setPlainText('\n'.join('你　' + q + '\n八千代　' + a for q, a in pair.history))
        # Give adjacent turns enough space without shortchanging either answer.
        self.context.setFixedHeight(min(148, 36 + 2 * len(pair.history) * self.context.fontMetrics().lineSpacing()))
        self.context.verticalScrollBar().setValue(0)
        self.question.setText('你　' + pair.question)
        for widget, value in zip(self.outputs, pair.answers()):
            widget.setPlainText(value)
        self.options.setExclusive(False)
        for key, button in self.buttons.items():
            button.setChecked(key == vote.choice)
        self.options.setExclusive(True)
        self.note.setPlainText(vote.note)
        self.changed()

    def choice(self):
        return next((key for key, button in self.buttons.items() if button.isChecked()), '')

    def dirty(self):
        vote = self.series.votes[self.index]
        return self.choice() != vote.choice or self.note.toPlainText().strip() != vote.note

    def changed(self):
        votes = self.series.votes
        vote, pair = votes[self.index], self.series.items[self.index]
        picked, dirty = self.choice(), self.dirty()
        total = len(votes)
        self.progress.setText(f'第 {self.index+1} / {total} 组　·　已评 {sum(bool(v.choice) for v in votes)}')
        self.back.setEnabled(self.index > 0)
        self.forward.setEnabled(self.index + 1 < total)
        for side, caption in zip('AB', self.captions):
            caption.setText('回答 ' + side + ('　·　' + RESULTS[pair.source(side)] + '　' + pair.model if vote.revealed else ''))
        self.show_source.setEnabled(not dirty and bool(vote.choice) and not vote.revealed)
        self.undo.setEnabled(not dirty and bool(vote.choice))
        self.save.setEnabled(bool(picked) and dirty)
        self.save_next.setEnabled(bool(picked) and (dirty or any(not v.choice for v in votes)))
        self.save_next.setText('保存并继续' if dirty else '下一组待评')
        if vote.revealed:
            hint = '你已看过本组来源。再修改会单独记录。' if vote.blind and not dirty else '这组已看过来源，单独统计。'
        else:
            hint = '已在本机保存，可以查看本组来源。' if vote.choice else '选一句更像她的，或告诉小八问题出在哪里。'
        self.status.setText(('有未保存的改动。' if dirty else '') + (hint if not dirty or vote.revealed else '只在这台电脑保存。'))

    def update_vote(self, fn, *args):
        try:
            fn(self.index, *args)
        except ValueError as exc:
            self.status.setText(str(exc))
            return False
        except (OSError, sqlite3.Error):
            self.status.setText('无法在这台电脑保存，输入还在。')
            return False
        self.changed()
        return True

    def store(self):
        return self.update_vote(self.series.save, self.choice(), self.note.toPlainText())

    def advance(self):
        if self.dirty() and not self.store():
            return
        n = len(self.series.items)
        for delta in range(1, n):
            target = (self.index + delta) % n
            if not self.series.votes[target].choice:
                self.index = target
                self.load_group()
                break
        else:
            self.status.setText('这批已经看完了。随时可以回来改选或撤回。')

    def identify(self):
        if not self.dirty():
            self.update_vote(self.series.reveal)

    def withdraw(self):
        if not self.dirty() and QMessageBox.question(self, '撤回本组', '清除这一组的选择和评语吗？') == QMessageBox.Yes:
            if self.update_vote(self.series.withdraw):
                self.load_group()

    def can_leave(self):
        if not self.dirty():
            return True
        choice = QMessageBox.question(self, '同题盲选', '要先保存这组改动吗？',
                                      QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Cancel)
        return choice == QMessageBox.Discard or (choice == QMessageBox.Save and self.store())

    def move(self, delta):
        target = self.index + delta
        if 0 <= target < len(self.series.items) and self.can_leave():
            self.index = target
            self.load_group()

    def reject(self):
        if self.can_leave():
            super().reject()


class SideNote(QLabel):
    """Budget all wrapped lines at the companion's minimum width."""
    def __init__(self, layout, text=''):
        super().__init__(text)
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setObjectName('subtle')
        self.setMaximumWidth(300)
        layout.addWidget(self)

    def minimumSizeHint(self):
        result = super().minimumSizeHint()
        result.setHeight(max(result.height(), self.heightForWidth(250)))
        return result


class TopicPicker(QDialog):
    """Search only the public exercises. Do not reveal the review criteria or a saved answer."""
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle('找话题 · 八千代')
        self.resize(730, 490)
        self.deck = owner.deck
        self.rows = []
        self.key = owner.menu.currentData()
        for code, title_text in owner.meta['topics']:
            case = self.deck[code]
            turns = case.get('prior', ())
            script = ' '.join(part for turn in turns for part in turn)
            fields = f"{code} {title_text} {case['ask']} {script}".casefold()
            self.rows.append((code, title_text, f'「{title_text}」' in owner.meta['focus'], fields))

        panel = QVBoxLayout(self)
        panel.setContentsMargins(18, 16, 18, 14)
        panel.setSpacing(10)
        top = row(panel)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('输入题名、编号或对白片段，多个词用空格隔开')
        top.addWidget(self.search, 1)
        self.featured = action('只看本轮推荐', self.refresh)
        self.featured.setCheckable(True)
        self.featured.setObjectName('rating')
        self.featured.setVisible(any(s[2] for s in self.rows))
        top.addWidget(self.featured)
        body = row(panel)
        self.matches = QListWidget()
        self.matches.setMinimumWidth(202)
        body.addWidget(self.matches, 2)
        card = QFrame()
        card.setObjectName('card')
        body.addWidget(card, 3)
        preview = QVBoxLayout(card)
        preview.setContentsMargins(15, 15, 15, 15)
        self.caption = section(preview, '', 'eyebrow')
        self.question = section(preview, '', 'cardTitle')
        self.context = QPlainTextEdit()
        self.context.setReadOnly(True)
        self.context.setPlaceholderText('这一题可以直接开口。')
        preview.addWidget(self.context, 1)
        bar = row(panel)
        self.count = section(bar, '')
        self.count.setWordWrap(False)
        bar.addStretch()
        bar.addWidget(action('取消', self.reject))
        self.choose = action('填入这题', self.accept)
        self.choose.setObjectName('primary')
        self.choose.setDefault(True)
        bar.addWidget(self.choose)

        self.search.textChanged.connect(self.refresh)
        self.matches.currentRowChanged.connect(self.show_question)
        self.matches.itemActivated.connect(self.accept)
        self.refresh()
        self.search.setFocus()

    def refresh(self):
        terms = self.search.text().casefold().split()
        current = self.key
        self.matches.blockSignals(True)
        self.matches.clear()
        row_to_select = 0
        for code, title_text, featured, fields in self.rows:
            if (self.featured.isChecked() and not featured) or any(t not in fields for t in terms):
                continue
            if code == current:
                row_to_select = self.matches.count()
            item = QListWidgetItem(('★  ' if featured else '') + title_text)
            item.setData(Qt.UserRole, code)
            item.setToolTip(code + '   ' + title_text)
            self.matches.addItem(item)
        self.matches.setCurrentRow(row_to_select if self.matches.count() else -1)
        self.matches.blockSignals(False)
        self.show_question()
        self.count.setText(f'找到 {self.matches.count()} 题　·　本机查找，填入不发送。')

    def show_question(self):
        item = self.matches.currentItem()
        self.key = item.data(Qt.UserRole) if item else None
        self.choose.setEnabled(bool(self.key))
        if not self.key:
            self.caption.setText('没有匹配的话题')
            self.question.setText('试试更短的词，或取消只看推荐。' if self.featured.isChecked() else '试试更短的词。')
            self.context.clear()
            self.context.hide()
            return
        case = self.deck[self.key]
        turns = case.get('prior', ())
        self.caption.setText(f'{self.key}    /    ' + (f'{len(turns)} 轮示例前文' if turns else '新对话'))
        self.question.setText(case['ask'])
        self.context.show()
        self.context.setPlainText('\n\n'.join(
            f'{i}   你　{q}\n     八千代　{a}' for i, (q, a) in enumerate(turns, 1)))
        self.context.verticalScrollBar().setValue(0)


class Window(QDialog):
    def __init__(self, meta, deck, offline, transport, comparisons=None):
        super().__init__()
        self.meta, self.deck, self.offline, self.transport = meta, deck, offline, transport
        self.comparisons = comparisons or {}
        self.worker = self.last = None
        self.waiting = self.demonstrating = False
        self.active = ''
        self.timer = QTimer(self)
        self.timer.setInterval(65)
        self.timer.timeout.connect(self.collect)
        self.setWindowTitle('八千代 · 固定体验版   ' + title(meta))
        self.resize(912, 641)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(15)
        sidebar = QVBoxLayout()
        sidebar.setSpacing(8)
        layout.addLayout(sidebar)
        section(sidebar, '八千代   /   固定体验版', 'eyebrow')
        section(sidebar, title(meta), 'cardTitle')
        SideNote(sidebar, meta['focus'])
        self.pet = AIPetWidget()
        self.pet.setMaximumWidth(315)
        sidebar.addWidget(self.pet, 1)
        offline_actions = row(sidebar)
        self.demo = action('逐句演示', self.demonstrate)
        self.demo.setToolTip('播放三句预写对白，试试等待和停止。不会请求模型或写入聊天历史。')
        offline_actions.addWidget(self.demo)
        self.calendar = action('跨日约定', self.show_calendar)
        self.calendar.setToolTip('用五条虚构记录试查约定。只在本机运行，不动真实记忆。')
        offline_actions.addWidget(self.calendar)
        studies = row(sidebar)
        self.drafts = action('我来改对白', self.edit_drafts)
        studies.addWidget(self.drafts)
        self.compare = action('同题盲选', self.compare_experiment)
        self.compare.setToolTip('只读本机保存的历史实验，无需接口。')
        self.compare.setVisible(Comparisons.path().is_file())
        studies.addWidget(self.compare)
        self.service = box(sidebar, {key: v[0] for key, v in PROVIDERS.items()})
        self.service.setCurrentIndex(self.service.findData(transport['provider']))
        self.service.activated.connect(self.change)
        self.privacy = SideNote(sidebar)
        card = QFrame()
        card.setObjectName('card')
        layout.addWidget(card, 1)
        main = QVBoxLayout(card)
        main.setContentsMargins(18, 16, 18, 14)
        main.setSpacing(10)
        top = row(main)
        self.menu = box(top, dict(meta['topics']))
        top.setStretch(0, 1)
        self.find_topic = action('找话题', self.choose_topic)
        self.find_topic.setToolTip('在本版的公开题里查找和预览，不发送内容。Ctrl+K')
        self.find_topic.setShortcut('Ctrl+K')
        top.addWidget(self.find_topic)
        self.load_case = action('填入话题', self.setup)
        self.read = action('离线试读', self.read_sample)
        self.read.setToolTip('查看预先保存的模拟回答。不会发送任何请求。')
        top.addWidget(self.load_case)
        top.addWidget(self.read)
        self.read.setVisible(bool(self.offline))
        self.beginning = action('看开头', self.jump_history)
        self.beginning.hide()
        self.beginning.setToolTip('在这段试聊的第一轮和最后一轮之间切换，不发送消息。')
        top.addWidget(self.beginning)
        self.menu.currentIndexChanged.connect(self.selected)
        self.selected()
        grid = QGridLayout()
        main.addLayout(grid, 1)
        self.pane = p = TrialPane('八千代', Preview.current(), grid, 0)
        self.panes = (p,)
        bar = p.transcript.verticalScrollBar()
        bar.valueChanged.connect(self.history_position)
        bar.rangeChanged.connect(self.history_position)
        grid.setRowStretch(2, 1)
        grid.itemAtPosition(4, 0).layout().removeWidget(p.send_button)
        p.heading.hide()
        p.summary.hide()
        p.info.hide()
        p.transcript.setPlaceholderText('想聊什么都可以。也可以先选上面的话题。')
        p.more.clicked.connect(lambda: self.advance(False))
        p.reveal.clicked.connect(lambda: self.advance(True))
        p.send_button.clicked.connect(self.send)
        p.send_button.setAutoDefault(False)
        self.input = Editor()
        self.input.setFixedHeight(75)
        self.input.setPlaceholderText('和八千代说点什么…   Enter 发送，Shift + Enter 换行')
        self.input.submit.connect(self.send)
        main.addWidget(self.input)
        buttons = row(main)
        self.rate = action('评价这句', self.review)
        self.rate.setEnabled(False)
        self.inspect = action('看参考', self.inspect_message)
        self.inspect.setToolTip('在本机预览这句话会参考哪些资料和早先对话，无需配置接口。')
        self.inspect.setEnabled(False)
        self.input.textChanged.connect(self.inspection_available)
        self.reset = action('新对话', self.clear)
        self.stop = action('停止', self.cancel)
        self.stop.hide()
        for widget in (self.rate, action('我的评价', lambda: read_dialog(ReviewList(self))), self.reset):
            buttons.addWidget(widget)
        buttons.addStretch()
        buttons.addWidget(self.inspect)
        buttons.addWidget(self.stop)
        buttons.addWidget(p.send_button)
        self.status = section(main, '')
        self.status.setMinimumHeight(36)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.update_service()
        self.input.setFocus()

    def selected(self):
        self.read.setEnabled(not self.waiting and self.menu.currentData() in self.offline)

    def update_service(self):
        ready = bool(self.transport['api_key'])
        self.privacy.setText('按发送才会调用所选模型，可能计费。试聊不写入长期记忆。' if ready else
                             '当前接口未配置。可以切换接口，或先看离线试读。')
        self.status.setText('已就绪 · ' + self.transport['model'] if ready else '请先在主程序配置所选接口。')

    def may_clear(self):
        return not (self.pane.history or self.input.toPlainText().strip()) or QMessageBox.question(
            self, '另开一段对话', '清空当前试聊和输入框吗？已保存的评价会保留。',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def change(self):
        name = self.service.currentData()
        if name == self.transport['provider'] and self.transport['api_key']:
            return
        if not self.clear():
            self.service.setCurrentIndex(self.service.findData(self.transport['provider']))
            return
        self.transport = current_transport(name)
        self.update_service()

    def clear(self):
        if self.waiting or not self.may_clear():
            return False
        self.pane.clear()
        self.beginning.hide()
        self.input.clear()
        self.active = ''
        self.last = None
        self.rate.setEnabled(False)
        self.pet.set_state('idle')
        self.update_service()
        return True

    def history_position(self):
        bar = self.pane.transcript.verticalScrollBar()
        show_navigation = len(self.pane.history) >= RECENT_MESSAGES and bar.maximum() > 0
        self.beginning.setVisible(show_navigation)
        self.beginning.setText('看开头' if bar.value() > bar.maximum() // 2 else '回到末尾')

    def jump_history(self):
        bar = self.pane.transcript.verticalScrollBar()
        bar.setValue(0 if bar.value() > bar.maximum() // 2 else bar.maximum())

    def choose_topic(self):
        if self.waiting:
            return
        picker = TopicPicker(self)
        try:
            if picker.exec() == QDialog.Accepted and picker.key:
                self.setup(picker.key)
        finally:
            picker.deleteLater()

    def setup(self, key=None):
        if not self.clear():
            return
        if key:
            self.menu.setCurrentIndex(self.menu.findData(key))
        self.active = self.menu.currentData()
        case = self.deck[self.active]
        if case.get('prior'):
            from app.ai_trial import shared_history
            self.pane.history.extend(shared_history(case['prior']))
            self.pane.transcript.appendPlainText('示例前文')
            numbered = len(self.pane.history) >= RECENT_MESSAGES
            for i, (question, answer) in enumerate(case['prior'], 1):
                self.pane.transcript.user(question, sample_turn=i if numbered else None)
                self.pane.transcript.assistant(answer)
        self.input.setPlainText(case['ask'])
        self.input.setFocus()
        if len(self.pane.history) >= RECENT_MESSAGES:
            self.history_position()
            self.status.setText(f"已填入 {len(case['prior'])} 轮虚构前文。点「看参考」离线核对会回看哪几轮。")
        else:
            self.status.setText('已填入示例。你可以改写，点击发送才会把问题和可见前文交给所选模型。')

    def show_calendar(self):
        if self.waiting:
            return
        dialog = PlanPreview(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def compare_experiment(self):
        if self.waiting:
            return
        try:
            series = Comparisons()
        except (ValueError, OSError, sqlite3.Error, TypeError, KeyError):
            self.status.setText('无法读取本机的历史实验，请检查是否使用了原来的 Windows 账户。')
            return
        dialog = PairReader(self, series)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def read_sample(self):
        key = self.menu.currentData()
        if self.waiting or key not in self.offline:
            return
        dialog = StudyDialog(self)
        try:
            dialog.exec()
            self.menu.setCurrentIndex(self.menu.findData(dialog.topics.currentData()))
        finally:
            dialog.deleteLater()

    def review(self):
        if self.last and not self.waiting and read_dialog(Rate(self, *self.last)) == QDialog.Accepted:
            self.saved = self.last
            self.status.setText('已保存在本机。点击“我的评价”可以回看或删除。')
            self.rate.setEnabled(False)

    def record(self, case):
        question, answer = self.pane.history[-2:]
        self.saved = None
        self.last = case, question['content'], answer['content'], self.transport['provider']
        self.rate.setEnabled(True)

    def edit_drafts(self):
        from tools.yachiyo_draft_editor import DraftEditor
        if self.waiting:
            return
        try:
            dialog = DraftEditor(self, deck=self.deck, topics=self.meta['topics'])
        except (ValueError, OSError, sqlite3.Error):
            self.status.setText('无法打开本机的对白改稿，请核对试写文件和 Windows 账户。')
            return
        if read_dialog(dialog) == QDialog.Accepted and dialog.topic and not self.waiting:
            self.setup(dialog.topic)

    def demonstrate(self):
        if not self.clear():
            return
        self.demonstrating = True
        self.pane.transcript.appendPlainText('节奏演示 · 预写对白，不调用模型')
        self.busy(True)
        self.status.setText('试试写下一条草稿。三个点起伏时，回车和点击都不会发送。')
        self.pane.add('只叫甜筒我感觉被冒犯了。',
                      '哎呀，对不起！\n刚才那样叫，你不开心了呀？\n小八拿一点 fuju 跟你赔个不是，好不好？',
                      on_done=self.end_demo, on_speech=self.say)
        self.input.setFocus()

    def end_demo(self):
        # The demo starts with a new conversation. Its words never enter a real request or rating.
        self.pane.discard_tail()
        self.pane.history.clear()
        self.demonstrating = False
        self.finish()
        self.pet.set_state('idle')
        self.pane.transcript.appendPlainText('演示结束 · 接下来是新对话')
        self.status.setText('演示内容不会发给模型。' + ('发送草稿才会调用接口。' if self.transport['api_key'] else '当前接口未配置。'))

    def say(self, part):
        self.pet.set_state('speaking', part)

    def delivered(self):
        self.finish()
        self.record(self.playing_case)
        self.status.setText('还有下文。可以接着听，也可以直接回她。' if self.pane.pending else
                            '可以继续聊，或点“评价这句”留下感受。')

    def advance(self, all_parts):
        if not self.waiting and self.pane.pending:
            self.playing_case = self.last[0]
            self.busy(True)
            self.status.setText('八千代正在回复…')
            self.pane.advance(all_parts=all_parts, on_done=self.delivered, on_speech=self.say)

    def inspection_available(self):
        self.inspect.setEnabled(not self.waiting and bool(self.input.toPlainText().strip()))

    def inspect_message(self):
        question = self.input.toPlainText().strip()
        if self.waiting or not question:
            return
        p = self.pane
        try:
            _, reports = inspect_trial([(p.preview, p.history, bool(p.pending))], question, self.transport)
        except (StoreError, ValueError, OSError):
            self.status.setText('未能预览本轮参考。请检查本机文件。')
            return
        dialog = TrialInspectionDialog(self, '发出这句话时会参考什么？', reports)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def send(self):
        p = self.pane
        question = self.input.toPlainText().strip()
        if self.waiting or not question:
            return
        key = self.transport['api_key']
        route = trial_route(question, p.history, bool(p.pending), key)
        if route.kind in ('continue', 'finish', 'stop'):
            self.input.clear()
            if route.kind == 'stop':
                p.discard_tail()
                self.status.setText('已停止。')
            else:
                self.advance(route.kind == 'finish')
            return
        if route.kind == 'blocked':
            self.status.setText('未发送。请移除敏感信息，私人记忆和房间操作请回主程序处理。')
            return
        if route.kind == 'local':
            p.add(question, route.value, local_reference=True)
            self.input.clear()
            self.active = ''
            self.last = None
            self.rate.setEnabled(False)
            self.status.setText('本地核对，未发送给模型。')
            return
        if not key:
            self.status.setText('请切换接口，或先在主程序保存配置。')
            return
        query = route.value if route.kind == 'search' else None
        prefs = p.preview.preferences(self.transport)
        if query is not None:
            try:
                validate_query(query, prefs)
            except ValueError as exc:
                self.status.setText(str(exc))
                return
        self.worker = ChatWorker(p.history + [dict(role='user', content=question)], prefs, query=query)
        self.question = question
        try:
            self.worker.start()
        except RuntimeError:
            self.worker = None
            self.status.setText('请求未能启动，请再试一次。')
            return
        self.input.clear()
        p.transcript.user(question)
        self.busy(True)
        self.status.setText('正在等八千代回答…')
        self.pet.set_state('thinking')
        self.timer.start()

    def busy(self, value):
        self.waiting = value
        self.inspection_available()
        self.pane.transcript.set_waiting(value)
        for button in (self.demo, self.calendar, self.drafts, self.reset, self.pane.more, self.pane.reveal, self.pane.send_button,
                       self.load_case, self.find_topic, self.menu, self.service, self.compare):
            button.setEnabled(not value)
        self.stop.setVisible(value)
        self.rate.setEnabled(bool(self.last) and not value and self.last != getattr(self, 'saved', None))
        self.selected()

    def finish(self):
        self.timer.stop()
        self.worker = None
        self.busy(False)

    def cancel(self):
        if self.worker:
            self.worker.control.cancel()
            self.restore('已停止等待')
            self.finish()
            self.status.setText('已停止等待，发出的请求仍可能计费。')
            self.pet.set_state('idle')
        elif self.demonstrating:
            self.end_demo()
        elif self.pane.speech:
            visible = bool(self.pane.history[-1]['content'].strip())
            self.pane.discard_tail()
            self.finish()
            if visible:
                self.record(self.playing_case)
                self.status.setText('已停止。只保留已经显示的内容。')
            else:
                # Nothing reached the listener. A retry still belongs to the
                # original topic if its wording and example history are intact.
                self.active = self.playing_case
                self.restore('第一句显示前已停止')
                self.last = None
                self.rate.setEnabled(False)
                self.status.setText('已停止。发出的请求仍可能计费。')
            self.pet.set_state('idle')

    def restore(self, reason):
        # The submitted question remains visible. Mark the gap like the
        # main chat window, without inserting a fake answer into history.
        self.pane.transcript.appendPlainText(reason + '，本条提问不带入后续对话。')
        if not self.input.toPlainText().strip():
            self.input.setPlainText(self.question)

    def collect(self):
        w = self.worker
        if w is None or w.is_alive():
            return
        self.timer.stop()
        self.worker = None
        if w.error or not w.result:
            self.finish()
            self.restore('未收到回复')
            self.status.setText('本轮没有收到回复。请核对接口配置或稍后再试。')
            self.pet.set_state('error')
            return
        self.playing_case = self.active if self.active and self.question == self.deck[self.active]['ask'] else ''
        self.active = ''
        if w.query is not None:
            self.pane.add(self.question, w.result.text, user_visible=True, web_search=True)
            for src in w.result.sources:
                self.pane.transcript.appendPlainText(f'[{src.number}] {src.title} {src.url}')
            self.delivered()
        else:
            self.pane.add(self.question, w.result, one_sentence=w.growth.one_sentence, more_room=w.growth.more_room,
                          user_visible=True, on_done=self.delivered, on_speech=self.say)

    def reject(self):
        self.cancel()
        super().reject()


def main():
    check = '--check' in sys.argv[1:]
    if check:
        os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    app = QApplication([])
    app.setStyleSheet(STYLE)
    try:
        meta = verify(ROOT)
        deck = {case['id']: case for case in json.loads((ROOT / 'evaluations/yachiyo/cases.json').read_text('utf-8'))}
        requested = ''
        if '--drafts' in sys.argv[1:]:
            from tools.yachiyo_draft_editor import DraftEditor
            editor = DraftEditor(deck=deck, topics=meta['topics'])
            if check:
                print('OK', meta['slot'], 'drafts', len(editor.book.scenes), len(editor.book.original))
                editor.reject()
                return 0
            if read_dialog(editor) != QDialog.Accepted or not editor.topic:
                return 0
            requested = editor.topic
        try:
            offline, comparisons = read_study(meta)
        except (ValueError, OSError):
            if check:
                raise
            offline, comparisons = {}, {}
        w = Window(meta, deck, offline, profile({}) if check else current_transport(), comparisons)
        if requested:
            w.setup(requested)
        if not offline and meta.get('offline_hash'):
            if check:
                raise ValueError('缺少本机离线试读。')
            w.status.setText('当前 Windows 账户无法读取这批离线样本，仍可试聊。')
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        if not check:
            QMessageBox.warning(None, '八千代', '固定版未能完整载入，请使用原文件夹或其他固定版。')
        return 1
    if check:
        w.setup()
        assert w.input.toPlainText() and w.worker is None
        assert w.pane.preview.habits['version'] > 0
        if offline:
            w.menu.setCurrentIndex(w.menu.findData(next(iter(offline))))
            d = StudyDialog(w)
            if d.key in comparisons:
                assert not d.save.isEnabled()
                d.identify()
            assert d.save.isEnabled() and d.current == offline[d.key][0]
            d.reject()
        print('OK', meta['slot'], len(meta['files']), len(meta['topics']), sum(map(len, offline.values())))
        return 0
    w.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
