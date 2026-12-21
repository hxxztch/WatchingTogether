"""An independent, explicitly launched trial of frozen source files."""
import json
import os
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)

from app.ai_author import SAMPLE_FOCUS, SAMPLE_KINDS, ConversationSample
from app.ai_edition import Preview
from app.ai_providers import PROVIDERS, profile
from app.ai_search import sensitive_text, validate_query
from app.ai_trial import trial_route
from app.ui.ai_assistant import ChatWorker
from app.ui.ai_pet import AIPetWidget
from app.ui.ai_trial import TrialPane, label
from app.ui.shell import WARM_STYLE
from tools.yachiyo_feedback import Feedback, Review, read_offline, verify


def action(text, fn):
    button = QPushButton(text)
    button.setAutoDefault(False)
    button.clicked.connect(lambda: fn())
    return button


def box(row, mapping):
    control = QComboBox()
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


class Rate(QDialog):
    def __init__(self, parent, case, question, answer, provider):
        super().__init__(parent)
        self.meta, self.case = parent.meta, case
        self.question, self.answer, self.provider = question, answer, provider
        self.setWindowTitle('给这句留个评价')
        self.resize(490, 405)
        layout = QVBoxLayout(self)
        section(layout, title(self.meta) + '   ' + (PROVIDERS[provider][0] if provider else '离线模拟'))
        text = QPlainTextEdit('你　' + question + '\n\n八千代　' + answer)
        text.setReadOnly(True)
        layout.addWidget(text, 1)
        line = row(layout)
        self.kind = box(line, SAMPLE_KINDS)
        self.focus = box(line, SAMPLE_FOCUS)
        self.comment, self.rewrite = QLineEdit(), QLineEdit()
        for field, hint, size in [(self.comment, '可选 · 哪儿像她，哪儿让你出戏？', 300),
                                  (self.rewrite, '可选 · 换成她，你觉得会怎么说？', 600)]:
            field.setPlaceholderText(hint)
            field.setMaxLength(size)
            layout.addWidget(field)
        self.status = section(layout, '仅在本机加密保存上面这一问一答、版本、题号、接口类别和评价。不会发给模型。')
        buttons = row(layout)
        buttons.addWidget(action('取消', self.reject))
        save = action('保存评价', self.save)
        save.setObjectName('primary')
        buttons.addWidget(save)

    def save(self):
        sample = ConversationSample(self.question, self.answer, self.kind.currentData(),
                                    self.comment.text().strip(), focus=self.focus.currentData(),
                                    rewrite=self.rewrite.text().strip(), provider=self.provider)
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
        self.items = QComboBox()
        self.items.currentIndexChanged.connect(self.show_selected)
        layout.addWidget(self.items)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        layout.addWidget(self.detail)
        buttons = row(layout)
        self.remove = action('删除这条', self.delete)
        buttons.addWidget(self.remove)
        buttons.addWidget(action('返回', self.accept))
        self.refresh()

    def refresh(self):
        self.items.clear()
        self.detail.clear()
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
        self.remove.setEnabled(bool(self.reviews))
        self.status.setText(title(self.meta) + f'   本版 {len(self.reviews)} 条' +
                            (f'   本机另有 {bad} 条无法读取' if bad else ''))

    def show_selected(self, index):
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


class Window(QDialog):
    def __init__(self, meta, deck, offline, transport):
        super().__init__()
        self.meta, self.deck, self.offline, self.transport = meta, deck, offline, transport
        self.worker = self.last = None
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
        layout.addLayout(sidebar)
        section(sidebar, '八千代   /   固定体验版', 'eyebrow')
        section(sidebar, title(meta), 'cardTitle')
        section(sidebar, meta['focus']).setMaximumWidth(300)
        self.pet = AIPetWidget()
        self.pet.setMaximumWidth(315)
        sidebar.addWidget(self.pet, 1)
        self.service = box(sidebar, {key: v[0] for key, v in PROVIDERS.items()})
        self.service.setCurrentIndex(self.service.findData(transport['provider']))
        self.service.activated.connect(self.change)
        self.privacy = section(sidebar, '')
        self.privacy.setMaximumWidth(310)
        card = QFrame()
        card.setObjectName('card')
        layout.addWidget(card, 1)
        main = QVBoxLayout(card)
        main.setContentsMargins(18, 16, 18, 14)
        main.setSpacing(10)
        top = row(main)
        self.menu = box(top, dict(meta['topics']))
        top.setStretch(0, 1)
        self.load_case = action('填入话题', self.setup)
        self.read = action('离线试读', self.read_sample)
        self.read.setToolTip('查看预先保存的模拟回答。不会发送任何请求。')
        top.addWidget(self.load_case)
        top.addWidget(self.read)
        self.menu.currentIndexChanged.connect(self.selected)
        self.selected()
        grid = QGridLayout()
        main.addLayout(grid, 1)
        self.pane = p = TrialPane('八千代', Preview.current(), grid, 0)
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
        self.reset = action('新对话', self.clear)
        self.stop = action('停止', self.cancel)
        self.stop.hide()
        for widget in (self.rate, action('我的评价', lambda: ReviewList(self).exec()), self.reset):
            buttons.addWidget(widget)
        buttons.addStretch()
        buttons.addWidget(self.stop)
        buttons.addWidget(p.send_button)
        self.status = section(main, '')
        self.status.setMinimumHeight(36)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.update_service()
        self.input.setFocus()

    def selected(self):
        self.read.setEnabled(not self.worker and self.menu.currentData() in self.offline)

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
        if self.worker or not self.may_clear():
            return False
        self.pane.clear()
        self.input.clear()
        self.active = ''
        self.last = None
        self.rate.setEnabled(False)
        self.pet.set_state('idle')
        self.update_service()
        return True

    def setup(self):
        if not self.clear():
            return
        self.active = self.menu.currentData()
        case = self.deck[self.active]
        if case.get('prior'):
            from app.ai_trial import shared_history
            self.pane.history.extend(shared_history(case['prior']))
            self.pane.transcript.appendPlainText('示例前文')
            for question, answer in case['prior']:
                self.pane.transcript.user(question)
                self.pane.transcript.assistant(answer)
        self.input.setPlainText(case['ask'])
        self.input.setFocus()
        self.status.setText('已填入示例。你可以改写，点击发送才会把问题和可见前文交给所选模型。')

    def read_sample(self):
        key = self.menu.currentData()
        if self.worker or key not in self.offline:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle('离线试读 · 模拟回答')
        dialog.resize(570, 455)
        layout = QVBoxLayout(dialog)
        section(layout, '这是一条预存的模拟回答。试读不会改变当前对话。')
        text = QPlainTextEdit()
        text.setReadOnly(True)
        layout.addWidget(text)
        case = self.deck[key]
        question = case['ask']
        context = ''.join('你　' + q + '\n八千代　' + a + '\n\n' for q, a in case.get('prior', []))
        choices = self.offline[key]
        selector = box(layout, {n: f'第 {n+1} 条 / 共 {len(choices)} 条' for n in range(len(choices))})

        def show():
            text.setPlainText(context + f'你　{question}\n八千代　' + choices[selector.currentData()])

        def rate():
            if Rate(self, key, question, choices[selector.currentData()], '').exec() == QDialog.Accepted:
                self.status.setText('已保存离线试读评价。')
                dialog.accept()

        selector.currentIndexChanged.connect(show)
        show()
        buttons = row(layout)
        buttons.addWidget(action('评价这句', rate))
        buttons.addWidget(action('返回试聊', dialog.accept))
        dialog.exec()
        dialog.deleteLater()

    def review(self):
        if self.last and not self.worker and Rate(self, *self.last).exec() == QDialog.Accepted:
            self.saved = self.last
            self.status.setText('已保存在本机。点击“我的评价”可以回看或删除。')
            self.rate.setEnabled(False)

    def record(self, case):
        question, answer = self.pane.history[-2:]
        self.saved = None
        self.last = case, question['content'], answer['content'], self.transport['provider']
        self.rate.setEnabled(True)
        self.pet.set_state('speaking', answer['content'])

    def advance(self, all_parts):
        if not self.worker and self.pane.pending:
            self.pane.advance(all_parts=all_parts)
            self.record(self.last[0])

    def send(self):
        p = self.pane
        question = self.input.toPlainText().strip()
        if self.worker or not question:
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
        self.busy(True)
        self.status.setText('正在等八千代回答…')
        self.pet.set_state('thinking')
        self.timer.start()

    def busy(self, value):
        for button in (self.reset, self.pane.more, self.pane.reveal, self.pane.send_button,
                       self.load_case, self.menu, self.service):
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
            self.restore()
            self.finish()
            self.status.setText('已停止等待，发出的请求仍可能计费。')
            self.pet.set_state('idle')

    def restore(self):
        if not self.input.toPlainText().strip():
            self.input.setPlainText(self.question)

    def collect(self):
        w = self.worker
        if w is None or w.is_alive():
            return
        self.finish()
        if w.error or not w.result:
            self.restore()
            self.status.setText('本轮没有收到回复。请核对接口配置或稍后再试。')
            self.pet.set_state('error')
            return
        if w.query is not None:
            self.pane.add(self.question, w.result.text, web_search=True)
            for src in w.result.sources:
                self.pane.transcript.appendPlainText(f'[{src.number}] {src.title} {src.url}')
        else:
            self.pane.add(self.question, w.result, one_sentence=w.growth.one_sentence, more_room=w.growth.more_room)
        self.record(self.active if self.active and self.question == self.deck[self.active]['ask'] else '')
        self.active = ''
        self.status.setText('可以继续聊，或点“评价这句”留下感受。')

    def reject(self):
        self.cancel()
        super().reject()


def main():
    check = sys.argv[1:] == ['--check']
    if check:
        os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    app = QApplication([])
    app.setStyleSheet(WARM_STYLE)
    try:
        meta = verify(ROOT)
        deck = {case['id']: case for case in json.loads((ROOT / 'evaluations/yachiyo/cases.json').read_text('utf-8'))}
        try:
            offline = read_offline(meta)
        except (ValueError, OSError):
            if check:
                raise
            offline = {}
        w = Window(meta, deck, offline, profile({}) if check else current_transport())
        if not offline and meta.get('offline_hash'):
            w.status.setText('当前 Windows 账户无法读取这批离线样本，仍可试聊。')
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        if not check:
            QMessageBox.warning(None, '八千代', '固定版未能完整载入，请使用原文件夹或其他固定版。')
        return 1
    if check:
        w.setup()
        assert w.input.toPlainText() and w.worker is None
        assert w.pane.preview.habits['version'] > 0
        print('OK', meta['slot'], len(meta['files']), len(meta['topics']), sum(map(len, offline.values())))
        return 0
    w.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
