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
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from tools.yachiyo_experience import ROOT, STYLE, Window, Rate, ReviewList, StudyDialog, TopicPicker
from tools.yachiyo_feedback import Feedback
from tools.yachiyo_draft_previews import ScenePreview
from app.ui.ai_plan_preview import PlanPreview
from app.ui.ai_trial import TrialInspectionDialog
from app.ai_providers import profile


def mock_service(request, **kwargs):
    messages = json.loads(request.data)['messages']
    assert all('测试评语' not in m['content'] for m in messages)
    return BytesIO(json.dumps({'choices': [{'message': {'content': '最后那声换气呀，我也拿不准。'}}]}).encode())


def inspect_calendar(ui, w):
    w.input.setPlainText('没有发送的草稿')
    found = []

    def inspect(dialog):
        dialog.show()
        ui.processEvents()
        expected = [[[], [3], [], [1]], [[3], [4], [2], [1]], [[4], [], [], [1]]]
        for day, results in enumerate(expected):
            dialog.days.button(day).click()
            for button, rows in zip(dialog.examples, results):
                button.click()
                used = [i for i, (frame, _, _) in enumerate(dialog.rows) if frame.property('match') == 'yes']
                assert used == rows, (day, button.text(), used)
        dialog.days.button(1).click()
        dialog.question.clear()
        assert not dialog.check.isEnabled()
        dialog.question.setText('我们今晚看啥来着？')
        assert not any(hit.text() for _, _, hit in dialog.rows)
        QTest.keyClick(dialog.question, Qt.Key_Return)
        assert dialog.rows[3][2].text() and '今天' in dialog.rows[3][1].text()
        assert dialog.isVisible()
        dialog.question.setText('我们说好明天晚上看哪一部？')
        dialog.check.click()
        assert dialog.rows[-1][2].text() and '明天' in dialog.rows[-1][1].text()
        dialog.examples[0].click()
        for keep in (True, False):
            dialog.try_move.click()
            assert dialog.pending and '正在核对' in dialog.summary.text()
            assert dialog.rows[3][2].text() == '待核对' and not dialog.days.button(0).isEnabled()
            if keep:
                dialog.keep.click()
                assert not dialog.pending and dialog.rows[3][2].text() == '本轮用到'
                assert dialog.days.button(0).isEnabled() and dialog.records == dialog.original
            else:
                dialog.days.button(2).click()
                dialog.accept_move.click()
                assert not dialog.pending and dialog.changed
                dialog.examples[2].click()
                assert '明天早上十点' in dialog.labels[3][1].text()
                assert '01/01' in dialog.labels[3][0].text()
                assert dialog.rows[3][2].text() == '本轮用到'
                assert '2027-01-02（今天' in dialog.rows[3][1].text()
                assert '今天早上' in dialog.question.text()
                dialog.try_move.click()
                assert not dialog.changed and dialog.records == dialog.original
                assert not any(hit.text() for _, _, hit in dialog.rows)
                assert '12/31' in dialog.labels[3][0].text()
        dialog.reject()
        found.append(True)

    with patch('app.ai_memory_store.MemoryStore._open', side_effect=AssertionError('No private notebook')), \
            patch('app.ai_author.AuthorLibrary.connect', side_effect=AssertionError('No library')), \
            patch('socket.socket.connect', side_effect=AssertionError('No network')), \
            patch.object(PlanPreview, 'exec', inspect):
        w.calendar.click()
        w.busy(True)
        assert not w.calendar.isEnabled()
        w.show_calendar()
        w.busy(False)
        assert w.calendar.isEnabled()
    assert found == [True] and w.input.toPlainText() == '没有发送的草稿' and not w.pane.history
    w.input.clear()


def check_review_rewrite(ui, w):
    before = repr(w.pane.history), w.input.toPlainText(), w.last, w.saved
    # A first-time user can try rewriting even on an empty account.
    empty = ReviewList(w)
    checks = []

    def try_sample(panel):
        panel.show()
        ui.processEvents()
        panel.use_answer.click()
        panel.rewrite.insertPlainText('这次想和你一起看。')
        panel.kind.buttons()[0].click()
        panel.save()
        checks.append((panel.practice, panel.submit.isVisible(), panel.compare.isEnabled()))
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Discard):
            panel.reject()
        return panel.result()

    with patch.object(Rate, 'exec', try_sample):
        empty.practice.click()
    assert checks == [(True, False, True)] and not Feedback().path.exists()
    assert not empty.compare.isEnabled() and not empty.remove.isEnabled()
    rate = Rate(w, *w.last)
    rate.show()
    ui.processEvents()
    rate.save()
    assert not Feedback().path.exists() and not rate.submit.isEnabled()
    next(b for b in rate.kind.buttons() if b.property('rating') == 'miss').click()
    rate.comment.setText('测试评语')
    rate.use_answer.click()
    assert rate.rewrite.toPlainText() == rate.answer and not rate.proposed()
    assert not rate.compare.isEnabled() and rate.submit.isEnabled()
    long = '雨' * 599 + '\n嗯'
    rate.rewrite.setPlainText(long)
    assert rate.rewrite.toPlainText() == long and not rate.submit.isEnabled() and not rate.compare.isEnabled()
    assert '601' in rate.count.text()
    rate.save()
    assert not Feedback().path.exists()
    rate.rewrite.setPlainText('第一句。\ntest-transport')
    with patch.object(ScenePreview, 'exec', side_effect=AssertionError('private draft')):
        rate.compare.click()
        rate.submit.click()
    assert '敏感' in rate.status.text() and not Feedback().path.exists()
    first, last = '你说最后那一声呀？', '我还以为只有我自己听见了呢。'
    rewrite = first + '\n' + last
    rate.rewrite.setPlainText(first)
    rate.rewrite.moveCursor(QTextCursor.End)
    QTest.keyClick(rate.rewrite, Qt.Key_Return)
    rate.rewrite.insertPlainText(last)
    assert rate.proposed() == rewrite and not rate.use_answer.isEnabled()
    assert rate.compare.isEnabled() and not Feedback().path.exists()
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.Cancel) as ask:
        rate.reject()
    assert ask.call_args.args[-1] == QMessageBox.Cancel and rate.isVisible()
    assert rate.proposed() == rewrite
    snapshots = []

    def inspect(panel):
        panel.show()
        ui.processEvents()
        left, right = panel.panes
        started = [pane.reply_timer.isActive() and 1000 <= pane.reply_timer.interval() <= 5000
                   for pane in panel.panes]
        panel.pause.click()
        paused = all(not pane.reply_timer.isActive() for pane in panel.panes)
        panel.pause.click()
        right.show_part()
        one = right.history[-1]['content'].strip()
        panel.full.click()
        complete = [pane.history[-1]['content'] for pane in panel.panes]
        headings = [pane.heading.text() for pane in panel.panes]
        panel.again.click()
        panel.reject()
        cleared = not panel.gap.isActive() and all(not p.reply_timer.isActive() and not p.history for p in panel.panes)
        snapshots.append((started, paused, one, complete, headings, cleared))
        return panel.result()

    with patch.object(ScenePreview, 'exec', inspect):
        rate.compare.click()
        assert snapshots == [([True, True], True, first, [rate.answer, rewrite], ['原答', '我的改写'], True)]
        assert not Feedback().path.exists() and rate.proposed() == rewrite
        rate.submit.click()
        reviews, skipped = Feedback().read()
        assert len(reviews) == 1 and not skipped, rate.status.text()
        review = reviews[0]
        assert review.sample.kind == 'miss' and review.case == 'X47'
        assert review.sample.rewrite == rewrite and review.sample.answer == w.last[2]
        assert all(part.encode() not in Feedback().path.read_bytes()
                   for part in ('测试评语', '换气', 'test-transport', first, last))
        offline = Rate(w, 'X47', w.deck['X47']['ask'], '最后那一声呀？', '')
        offline.kind.buttons()[0].click()
        offline.use_answer.click()
        offline.save()
        saved, skipped = Feedback().read()
        assert not skipped and [r.origin for r in saved] == ['offline', 'live']
        assert not saved[0].sample.rewrite
        viewer = ReviewList(w)
        assert viewer.items.count() == 2 and not viewer.compare.isEnabled()
        viewer.items.setCurrentIndex(1)
        assert viewer.compare.isEnabled() and rewrite in viewer.detail.toPlainText()
        viewer.compare.click()
        assert len(snapshots) == 2 and snapshots[0] == snapshots[1]
        assert Feedback().read() == (saved, 0)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            viewer.delete()
            assert not viewer.compare.isEnabled()
            viewer.delete()
        assert Feedback().read() == ([], 0)
    assert before == (repr(w.pane.history), w.input.toPlainText(), w.last, w.saved)


def check_trial_interruption(ui, meta, deck):
    """Exercise each boundary between the worker, the timer and a displayed line."""
    first, second = '咦，连那一拍你也听见啦？', '我当时可能正想偷偷换一口气呢。'
    key = 'X47'
    q = deck[key]['ask']
    marker = '本条提问不带入后续对话'
    draft = '我还没有写完呢。'

    def result(*args, **kwargs):
        return BytesIO(json.dumps({'choices': [{'message': {'content': first + '\n' + second}}]}).encode())

    def start(window):
        window.send()
        assert window.worker and window.waiting
        worker = window.worker
        worker.join(7)
        assert not worker.is_alive()
        return worker

    for stage in ('waiting', 'failure', 'first', 'draft', 'partial'):
        w = Window(meta, deck, {}, dict(profile({}), api_key='test-transport'))
        w.show()
        ui.processEvents()
        w.setup(key)
        prior = list(map(dict, w.pane.history))
        with patch('app.ai_assistant._open_chat', side_effect=result) as service:
            if stage == 'failure':
                service.side_effect = ValueError('synthetic test error')
            worker = start(w)
            if stage == 'waiting':
                w.cancel()
                w.collect()
            elif stage == 'failure':
                assert worker.error
                w.collect()
                assert 'synthetic test error' not in w.pane.transcript.toPlainText()
                service.side_effect = result
            else:
                w.collect()
                assert w.pane.speech and w.pane.reply_timer.isActive()
                if stage == 'draft':
                    w.input.setPlainText(draft)
                if stage == 'partial':
                    w.pane.show_part()
                w.stop.click()
            assert not w.waiting and not w.pane.reply_timer.isActive() and not w.pane.speech
            visible = w.pane.transcript.toPlainText()
            assert second not in visible and q in visible and not w.pane.transcript.dots.isVisible()
            if stage == 'partial':
                assert first in visible and marker not in visible
                assert w.last[:2] == (key, q) and w.last[2].strip() == first
                assert w.pane.history[-1]['content'].strip() == first and not w.input.toPlainText()
                w.input.setPlainText(draft)
            else:
                assert w.pane.history == prior and not w.last and not w.rate.isEnabled()
                assert first not in visible and marker in visible and w.active == key, stage
                assert w.input.toPlainText() == (draft if stage == 'draft' else q), stage
            assert service.call_count == 1
            start(w)
            outgoing = json.loads(service.call_args.args[0].data)['messages']
            assert marker not in str(outgoing) and second not in str(outgoing)
            assert (first in str(outgoing)) == (stage == 'partial')
            w.collect()
            while w.pane.speech:
                w.pane.show_part()
            changed = stage in ('draft', 'partial')
            assert w.last[:2] == (('', draft) if changed else (key, q))
            assert len(w.pane.history) == len(prior) + (4 if stage == 'partial' else 2)
            assert service.call_count == 2 and not Feedback().path.exists()
            if stage == 'first':
                acknowledged = w.last
                for saved in (False, True):
                    if saved:
                        w.saved = acknowledged
                    w.input.setPlainText(draft)
                    start(w)
                    w.collect()
                    assert not w.rate.isEnabled()
                    w.stop.click()
                    assert w.last == acknowledged and w.rate.isEnabled() != saved
                    assert w.input.toPlainText() == draft and w.pane.history[-1]['role'] == 'assistant'
                    if not saved:
                        with patch('tools.yachiyo_experience.Rate') as review:
                            review.return_value.exec.return_value = 0
                            w.rate.click()
                            assert review.call_args.args[1:] == acknowledged
                assert service.call_count == 4 and not Feedback().path.exists()
            if stage == 'partial':
                # Resuming a paused answer is local. Cancelling it before a
                # new line appears must not make a saved answer rateable again.
                w.pane.add('还有呢？', '先是一场雨。\n后来才听见了鼓声。', one_sentence=True)
                w.record('')
                assert w.pane.pending
                w.saved = w.last
                w.rate.setEnabled(False)
                snapshot = w.last
                w.advance(False)
                assert w.waiting and w.pane.speech
                w.stop.click()
                assert w.last == w.saved == snapshot and not w.rate.isEnabled()
                assert not w.pane.pending and not w.waiting and service.call_count == 2
        w.reject()


def run():
    ui = QApplication([])
    ui.setStyleSheet(STYLE)
    deck = {x['id']: x for x in json.loads((ROOT / 'evaluations/yachiyo/cases.json').read_text('utf-8'))}
    meta = dict(slot='20261221-1302', commit='b'*40, focus='聊歌', topics=[('X47', '换气'), ('X46', '写歌')])
    check_trial_interruption(ui, meta, deck)
    w = Window(meta, deck, {'X47': ['最后那一声呀？']}, dict(profile({}), api_key='test-transport'))
    w.show()
    ui.processEvents()
    with patch('app.ai_assistant._open_chat', side_effect=AssertionError('Demo must be offline')):
        inspect_calendar(ui, w)
        w.demo.click()
        assert w.waiting and w.demonstrating and len(w.pane.speech) == 3
        assert not w.find_topic.isEnabled()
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
            check_review_rewrite(ui, w)
            assert service.call_count == 1
        w.input.setPlainText('今天有些困。')
        w.send()
        pending = w.worker
        w.cancel()
        assert w.worker is None and len(w.pane.history) == 4
        pending.join(7)
        w.collect()
        assert w.input.toPlainText() == '今天有些困。'
        assert not w.worker and len(w.pane.history) == 4
        for local in ('帮我创建房间', '小八，帮我创建房间', '小八，记住：我喜欢紫薯。', '月见八千代，清空全部记忆'):
            w.input.setPlainText(local)
            w.send()
            assert not w.worker and '未发送' in w.status.text()
            assert len(w.pane.history) == 4 and w.input.toPlainText() == local
        w.input.setPlainText('test-transport')
        w.send()
        assert not w.worker
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            w.clear()
        assert not w.pane.history and not w.rate.isEnabled()
    w.reject()

    # Inspect a real long fixture in either direction, without sending 49 turns
    # or writing any history. The worker below is intercepted at its transport.
    meta.update(focus='试试「第 50 轮」', topics=[('X130', '第 50 轮'), ('X47', '换气'), ('X158', '舍不得换了')])
    w = Window(meta, deck, {}, dict(profile({}), api_key='test-transport'))
    w.show()
    ui.processEvents()
    assert w.beginning.isHidden()
    with patch('app.ai_assistant._open_chat', side_effect=AssertionError('Topic search must stay offline')):
        w.input.setPlainText('还没发的草稿')
        picker = TopicPicker(w)
        picker.show()
        ui.processEvents()
        picker.featured.click()
        assert picker.matches.count() == 1 and picker.key == 'X130'
        assert deck['X130']['prior'][-1][0] in picker.context.toPlainText()
        picker.search.setText('还没发的草稿')
        assert not picker.matches.count() and not picker.choose.isEnabled()
        picker.featured.click()
        picker.search.setText('五个音 舍不得')
        assert picker.key == 'X158' and picker.question.text() == deck['X158']['ask']
        assert deck['X158']['read'] not in picker.context.toPlainText()
        picker.reject()

        def pick(dialog):
            dialog.search.setText('x158')
            assert dialog.key == 'X158'
            return TopicPicker.Accepted

        with patch.object(TopicPicker, 'exec', pick), patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
            w.find_topic.click()
            assert w.input.toPlainText() == '还没发的草稿' and w.menu.currentData() == 'X130'
            assert not w.worker and not w.pane.history
        w.input.clear()
        with patch.object(TopicPicker, 'exec', pick):
            w.find_topic.click()
        assert w.active == 'X158' and w.input.toPlainText() == deck['X158']['ask'] and not w.worker
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            w.clear()
        w.menu.setCurrentIndex(w.menu.findData('X130'))
    with patch('app.ai_assistant._open_chat', side_effect=mock_service) as backend:
        w.load_case.click()
        ui.processEvents()
        bar = w.pane.transcript.verticalScrollBar()
        assert len(w.pane.history) == 98 and bar.maximum() > 0 and bar.value() == bar.maximum()
        screen = w.pane.transcript.toPlainText()
        assert '01 · 你' in screen and '49 · 你' in screen and '01 · 你' not in str(w.pane.history)
        draft = deck['X130']['ask']
        assert w.input.toPlainText() == draft and w.beginning.isVisible()
        assert w.beginning.text() == '看开头' and '49 轮' in w.status.text()
        w.beginning.click()
        assert w.beginning.text() == '回到末尾' and bar.value() == 0
        w.beginning.click()
        assert w.beginning.text() == '看开头' and bar.value() == bar.maximum()
        assert w.input.toPlainText() == draft and backend.call_count == 0
        previews = []

        def inspect():
            dlg = QApplication.activeModalWidget()
            if isinstance(dlg, TrialInspectionDialog):
                previews.append(dlg.views[0].toPlainText())
            dlg.reject()

        for line in (draft, '我想约你一起听《Remember》呀。', '帮我创建房间', 'test-transport', '帮我搜索月球的直径'):
            w.input.setPlainText(line)
            assert w.inspect.isEnabled()
            QTimer.singleShot(20, inspect)
            w.inspect.click()
            assert w.input.toPlainText() == line and len(w.pane.history) == 98
        assert '最近对话' in previews[0] and '第 1 轮　双方的对话' in previews[0]
        assert '第 2 轮　你说的话' in previews[0] and '第 3 轮　双方的对话' in previews[0]
        assert '这回是你先来找我' in previews[1] and '另外回看' not in previews[1]
        assert '不会发送' in previews[2] and '不会发送' in previews[3] and '联网查询' in previews[4]
        assert all(s not in str(previews) for s in ('test-transport', '纸船邮局', '对方刚发来的消息', 'api_key'))
        assert backend.call_count == 0
        w.input.setPlainText(draft)
        w.send()
        w.input.setPlainText('下一题')
        assert not w.inspect.isEnabled()
        worker = w.worker
        worker.join(7)
        assert not worker.is_alive() and not worker.error, worker.error
        assert backend.call_count == 1
        payload = json.loads(backend.call_args.args[0].data)['messages']
        assert len(payload) < len(w.pane.history) and '01 · 你' not in str(payload) and '49 · 你' not in str(payload)
        for s in deck['X130']['check']['contains']:
            assert s in str(payload), s
        for s in deck['X130']['check']['avoid']:
            assert s not in str(payload), s
        w.collect()
        while w.pane.speech:
            w.pane.show_part()
        assert not w.waiting and w.rate.isEnabled()
        w.menu.setCurrentIndex(1)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            w.load_case.click()
            assert len(w.pane.history) == 2 and w.beginning.isHidden()
            w.clear()
        w.reject()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCALAPPDATA=temp, APPDATA=temp), \
            patch('socket.socket.connect', side_effect=AssertionError('Unexpected network')), \
            patch('app.ai_author.AuthorLibrary.connect', side_effect=AssertionError('Unexpected author access')):
        run()
    print('Experience smoke passed.')
