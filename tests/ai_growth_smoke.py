"""Exercise the real Qt worker, prompt and notebooks offline, using synthetic input only."""
from dataclasses import replace
from datetime import date, timedelta
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Event
import time
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPlainTextEdit, QPushButton
from app import config
from app.ai_assistant import preferences
from app.ai_baseline import ROOT, local_root
from app.ai_author import AuthorLibrary
from app.ai_learning import habit_record, personal_record
from app.ai_memory_store import MemoryStore, StoreError
from app.ai_providers import _dpapi
from app.ai_prompt_suite import read_suite
from app.ai_search import SearchReply
from app.ai_voice import voice_hint
from app.ui.ai_assistant import AIAssistantDialog, MemoryDialog, MixedNoteDialog
from app.ui.ai_author import AuthorDialog
from app.ui.ai_forget import MemoryRemovalDialog
from app.ui.ai_growth import GrowthDialog, BaselineDraftDialog
from app.ui.ai_memory_preview import MemoryPreviewDialog
from app.ui.shell import WARM_STYLE
from tools.yachiyo_studio import archive


def response(text):
    return io.BytesIO(json.dumps({'choices': [{'message': {'content': text}}]}).encode())


def main():
    app = QApplication([])
    app.setStyleSheet(WARM_STYLE)
    failures = []
    sys.excepthook = lambda *exc: failures.append(exc[1])

    def wait():
        end = time.monotonic() + 5
        while w.worker is not None:
            app.processEvents()
            if time.monotonic() > end:
                raise AssertionError('No response from the mock transport.')
            time.sleep(0.01)
        while w.pending_parts:
            w._show_part()
        if failures:
            raise failures[0]

    def send(text, answer='好呀。'):
        w.message.setPlainText(text)
        with patch('app.ai_assistant._open_chat', return_value=response(answer)) as transport:
            w.send_button.click()
            assert not w.growth_button.isEnabled() and not w.review_button.isEnabled()
            wait()
            assert transport.call_count == 1
            return json.loads(transport.call_args.args[0].data.decode())['messages']

    def modal(click, target, operate):
        def edit():
            dialog = app.activeModalWidget()
            try:
                assert isinstance(dialog, target), type(dialog)
                operate(dialog)
            finally:
                if dialog and dialog.isVisible():
                    dialog.accept()
        QTimer.singleShot(0, edit)
        click()
        if failures:
            raise failures[0]

    def approve(panel):
        assert panel.tabs.currentIndex() == 2
        assert len(panel.rows) == 2 and panel.author
        panel.query.setText('咖啡')
        assert len(panel.rows) == 1
        assert panel.selected().origin == 'model'
        panel.editor.setPlainText('我喜欢喝咖啡加奶')
        panel.apply_button.click()
        panel.query.clear()
        assert len(panel.rows) == 1
        panel.remove.click()
        panel.tabs.setCurrentIndex(1)
        assert panel.draft.isEnabled()

        def draft(dialog):
            assert 'brief' in dialog.checks and not any(c.isChecked() for c in dialog.checks.values())
            dialog.checks['brief'].click()
            dialog.save_button.click()
            assert not dialog.save_button.isEnabled()
            files = list((local_root() / 'author').glob('yachiyo-baseline-*.json'))
            assert len(files) == 1
            saved = json.loads(files[0].read_text(encoding='utf-8'))
            assert 'brief' in saved['habits'] and 'no_questions' not in saved['habits']
            assert set(saved) == {'version', 'habits'}
            assert dialog.trial_button.isVisible()
            dialog.reject()

        with patch.object(panel, 'open_edition') as trial:
            modal(panel.draft.click, BaselineDraftDialog, draft)
            trial.assert_not_called()

            def continue_review(dialog):
                dialog.checks['brief'].click()
                dialog.save_button.click()
                dialog.trial_button.click()
                assert dialog.candidate.is_file()

            modal(panel.draft.click, BaselineDraftDialog, continue_review)
            trial.assert_called_once()
            assert trial.call_args.args[0].is_file()

        def write_note(dialog):
            dialog.tabs.setCurrentIndex(2)
            dialog.filter.setText('虚构')
            assert dialog.items.currentRow() == -1 and not dialog.derive.isEnabled()
            dialog.filter.setText('笔记')
            assert '只做本机参考' in dialog.archive.toPlainText()
            target = Path(folder) / 'recovered.md'
            with patch('app.ui.ai_author.QFileDialog.getSaveFileName', return_value=(str(target), '')):
                dialog.restore.click()
                assert dialog.worker is not None and not dialog.restore.isEnabled()
                assert dialog.worker.wait(5000)
                app.processEvents()
                assert dialog.worker is None and dialog.restore.isEnabled()
                assert target.read_text(encoding='utf-8') == '只做本机参考'
            assert dialog.import_button.isVisible()
            new_file = Path(folder) / '第二份.md'
            new_file.write_text('只用于本地核对的补充资料', encoding='utf-8')
            files = [str(new_file), str(Path(folder) / '不存在的原件.epub'), str(new_file)]
            with patch('app.ui.ai_author.QFileDialog.getOpenFileNames', return_value=(files, '')):
                dialog.import_button.click()
                assert dialog.worker is not None and not dialog.restore.isEnabled() and not dialog.import_button.isEnabled()
                assert dialog.worker.wait(5000)
                app.processEvents()
                assert dialog.worker is None and dialog.import_button.isEnabled()
                assert len(dialog.materials) == 2 and '跳过 1 份' in dialog.notice.text() and '1 份未导入' in dialog.notice.text()
                assert '只用于本地核对的补充资料' in dialog.archive.toPlainText() and new_file.is_file()
                new_file.write_text('第二次更新', encoding='utf-8')
                dialog.import_button.click()
                assert dialog.worker.wait(5000)
                app.processEvents()
                assert len(dialog.materials) == 3 and '第二次更新' in dialog.archive.toPlainText()
                assert dialog.library.preview(dialog.materials[1]) == '只用于本地核对的补充资料'
                assert '第 2 版' in dialog.items.item(0).text() and '第 1 版' in dialog.items.item(1).text()
                uid = dialog.materials[0].uid
            dialog.derive.click()
            assert dialog.visible_kind == 1 and dialog.source.currentData() == uid
            assert '第 2 版' in dialog.source.currentText()
            assert not dialog.import_button.isVisible()
            assert not dialog.text.toPlainText() and not dialog.enabled.isChecked()
            dialog.title.setText('作者测试条目')
            dialog.text.setPlainText('喜欢用青柠配红茶。')
            dialog.topics.setText('红茶、青柠')
            dialog.save_button.click()
            assert not dialog.current.enabled and not dialog.dirty
            dialog.enabled.click()
            dialog.save_button.click()
            assert dialog.current.enabled and not dialog.dirty

        modal(panel.library.click, AuthorDialog, write_note)

    def mode(value):
        def modify(panel):
            panel.mode.setCurrentIndex(panel.mode.findData(value))
        modal(w.review_button.click, GrowthDialog, modify)
        assert preferences()['learning_mode'] == value

    def clear(panel):
        panel.tabs.setCurrentIndex(1)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            panel.clear_button.click()
        assert all(r.book == 'memories' for r in panel.records)
        assert any(r.state == 'pending' for r in panel.records)
        assert not panel.draft.isEnabled()
        panel.tabs.setCurrentIndex(2)
        panel.apply_button.click()
        panel.tabs.setCurrentIndex(0)
        panel.query.setText('悬疑')
        assert len(panel.rows) == 1
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            panel.remove.click()
        assert len(panel.rows) == 0

    # Screen-only turns do not enter model history. A deictic approval or
    # preference must still refer only to the immediately preceding exchange.
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, LOCALAPPDATA=folder), \
            patch.object(config, 'CONFIG_PATH', str(Path(folder) / 'config.json')):
        owner = local_root() / 'author'
        owner.mkdir(parents=True)
        (owner / 'workspace.dat').write_bytes(_dpapi(bytes(ROOT.resolve()), encrypt=True))
        w = AIAssistantDialog()
        w.show()
        w.key.setText('mock-approval')
        db = MemoryStore()

        def separate(kind):
            if kind == 'base':
                w.base_once.click()
                send('单次试聊的另一部电影', '只在试聊里说的。')
            elif kind == 'action':
                w._action_result('暂停播放')
            elif kind == 'failed':
                with patch('app.ai_assistant._open_chat', side_effect=OSError('offline')):
                    w.message.setPlainText('没有收到回答的消息')
                    w.send_button.click()
                    wait()
            elif kind == 'cancelled':
                with patch('app.ui.ai_assistant.ChatWorker.start'):
                    w.message.setPlainText('这一句临时反悔')
                    w.send_button.click()
                    assert w.worker
                    w.cancel_button.click()
                    assert not w.worker

        for kind in ('base', 'action', 'failed', 'cancelled', 'ordinary'):
            w.new_conversation()
            db.clear('habits')
            db.clear('memories')
            send('别总反问我。')
            initial, = db.records()
            assert w.last_references.feedback_version == initial.version
            separate(kind)
            packet = send('我刚才说的只限聊歌的时候。')
            assert initial.version not in str(packet)
            if kind == 'ordinary':
                move, source = db.records()
                assert source == initial and move.targets == source.version and move.origin == 'rescope'
                assert move.evidence.encode() not in db.path.read_bytes()
                db.add([habit_record('music/no_questions', False)])

                def check_move(panel):
                    assert panel.selected() == move and panel.original_row.isHidden() and panel.habit_row.isHidden()
                    assert panel.editor.isHidden() and '只限聊歌' in panel.detail.text()
                    assert '平时聊天 → 聊音乐时' in panel.detail.text()
                    assert panel.apply_button.text() == '确认更改场合'
                    assert '将替换' in panel.affected.text() and '取消' in panel.affected.text()
                    db.add([habit_record('music/no_questions', False)])
                    panel.apply_button.click()
                    assert '已经变化' in panel.info.text() and panel.selected() == move and source in db.records()
                    panel.apply_button.click()
                    assert [(r.key, r.enabled) for r in db.records() if r.state == 'active'] == [('music/no_questions', True)]
                    panel.tabs.setCurrentIndex(1)
                    assert not panel.habit_row.isHidden() and not panel.apply_button.isHidden()
                    assert panel.apply_button.text() == '保存修改'

                modal(w.growth_button.click, GrowthDialog, check_move)
                assert not w.history
            else:
                assert db.records() == [initial]
            w.new_conversation()
            db.clear('habits')
            db.clear('memories')
            send('我很喜欢吃芥末。', '小八还以为你会选甜的呢。')
            original, = db.records()
            assert w.last_references.taste_version == original.version
            separate(kind)
            packet = send('我刚才说的是反话。')
            assert original.version not in str(packet)
            if kind == 'ordinary':
                dispute, live = db.records()
                assert live == original and dispute.targets == original.version and dispute.origin == 'dispute'
                assert dispute.text.encode() not in db.path.read_bytes()
                w.new_conversation()
                assert original.text not in str(send('我喜欢吃什么？'))

                def check_joke(panel):
                    panel.tabs.setCurrentIndex(2)
                    assert panel.selected() == dispute and panel.editor.toPlainText() == original.text
                    assert '我刚才说的是反话。' in panel.detail.text() and '暂停引用' in panel.detail.text()
                    assert panel.apply_button.text() == '撤下原偏好' and panel.remove.text() == '保留原偏好'
                    panel.remove.click()
                    assert '已保留' in panel.info.text()

                modal(w.growth_button.click, GrowthDialog, check_joke)
                w.new_conversation()
                assert original.text in str(send('我喜欢吃什么？'))
            else:
                assert db.records() == [original]
            w.new_conversation()
            db.clear('habits')
            db.clear('memories')
            send('这次只说一句', '想吃松饼。')
            separate(kind)
            packet = send('以后就这样说吧')
            assert '想吃松饼' in str(packet)
            assert all(phrase not in str(packet) for phrase in ('单次试聊的另一部', '只在试聊里说的', '没有收到回答', '临时反悔'))
            assert [(x.key, x.origin, x.state) for x in db.records()] == (
                [('brief', 'approval', 'pending')] if kind == 'ordinary' else [])
            # After a break, a new pair can establish adjacency again.
            send('这次别用括号写动作', '想去逛夜市。')
            send('这才像你嘛，以后就这样说吧')
            assert db.records()[0].key == 'natural' and db.records()[0].state == 'pending'
            w.new_conversation()
            db.clear('habits')
            send('我们昨晚一起看了《下雨天》', '最后那场雨好大。')
            separate(kind)
            send('我喜欢它')
            taste, event = db.records()
            assert event.kind == 'event' and taste.kind == 'preference' and taste.state == 'pending'
            if kind == 'ordinary':
                assert taste.reference == event.uid and taste.text == '我喜欢《下雨天》'
            else:
                assert not taste.reference and taste.text == '我喜欢它'

            w.new_conversation()
            db.clear('memories')
            send('这次你问我一个问题。', '你平时喜欢听哪首歌？')
            assert not w.transcript.question_position
            separate(kind)
            request = send('《海边车站》。')
            assert '我喜欢听《海边车站》' not in str(request)
            if kind != 'ordinary':
                assert not db.records()
            else:
                row, = db.records()
                assert row.origin == 'answer' and row.state == 'pending'
                assert '待确认' in w.growth_button.text()
                assert '海边车站'.encode() not in db.path.read_bytes()

        def confirm_answer(panel):
            panel.tabs.setCurrentIndex(2)
            assert '根据上一问补全的偏好' in panel.detail.text()
            assert '你的回答　《海边车站》。' in panel.detail.text()
            assert '聊音乐时' in panel.detail.text().splitlines()[0] and not panel.detail.toolTip()
            assert '你平时喜欢听哪首歌' not in panel.detail.text()
            assert panel.editor.toPlainText() == '我喜欢听《海边车站》'
            panel.editor.setPlainText('我喜欢听《海边月台》')
            panel.apply_button.click()
            assert not panel.rows

        w.new_conversation()
        assert '海边车站' not in str(send('我喜欢哪首歌？'))
        modal(w.growth_button.click, GrowthDialog, confirm_answer)
        w.new_conversation()
        recall = str(send('我喜欢哪首歌？'))
        assert '我喜欢听《海边月台》' in recall and '海边车站' not in recall
        assert not db.records()[0].evidence
        db.clear('memories')

        def check_tone(panel):
            panel.tabs.setCurrentIndex(2)
            assert len(panel.rows) == 1 and panel.selected().origin == 'tone'
            assert '开玩笑' in panel.detail.text() and '确认后' in panel.detail.text()
            assert panel.editor.toPlainText() == '我最喜欢吃芥末了'
            panel.remove.click()
            assert not panel.rows

        w.new_conversation()
        send('我最喜欢吃芥末了，你信吗？')
        assert '待确认' in w.growth_button.text()
        modal(w.growth_button.click, GrowthDialog, check_tone)
        assert not db.records()
        w.new_conversation()
        for advance in ('button', 'text', 'all'):
            w.new_conversation()
            assert not w.transcript.question_position
            first, second, tail = '你最喜欢哪部电影？', '你最喜欢哪首歌？', '你喜欢喝什么？'
            send('换你问我吧。', first + second + tail)
            assert w.more_button.text() == '下一个问题'
            with patch('app.ai_assistant._open_chat', side_effect=AssertionError('already received')):
                if advance == 'button':
                    w.more_button.click()
                elif advance == 'text':
                    w.message.setPlainText('下一问')
                    w.send_button.click()
                else:
                    w.reveal_button.click()
                wait()
            request = send('《第一站》。', '这名字真好听。')
            assert set(w.history[1]) == {'role', 'content'}
            assert '_question_position' not in str(request)
            if advance == 'all':
                assert not w.transcript.question_position and not db.records()
                continue
            assert request[-2] == {'role': 'assistant', 'content': first + second}
            assert tail not in str(request)
            row, = db.records()
            assert row.text == '我喜欢听《第一站》' and row.state == 'pending'
            assert row.evidence == '《第一站》。'
            assert '曲风' in send('那你呢？')[-1]['content']
            assert db.records() == [row]
            db.clear('memories')
        w.new_conversation()
        statement = '我喜欢你聊音乐时不主动报词曲作者'
        send(statement)
        record, = db.records()
        assert (record.key, record.origin, record.state) == ('music/no_credits', 'approval', 'active')
        assert statement.encode() not in db.path.read_bytes()
        w.provider.setCurrentIndex(w.provider.findData('qwen'))
        w.key.setText('mock-approval-q')
        assert w.save_settings() and not w.history
        song = '能讲讲你的《Remember》吗？'
        personal = send(song)
        assert voice_hint({'no_credits'}) in personal[-1]['content'] and statement not in str(personal)
        w.base_once.click()
        public = send(song)
        assert voice_hint({'no_credits'}) not in public[-1]['content'] and statement not in str(public)
        assert db.records() == [record] and not AuthorLibrary().samples()
        w.close()
        app.processEvents()
        assert not failures, failures

    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, LOCALAPPDATA=folder), \
            patch.object(config, 'CONFIG_PATH', str(Path(folder) / 'config.json')):
        owner = local_root() / 'author'
        owner.mkdir(parents=True)
        (owner / 'workspace.dat').write_bytes(_dpapi(bytes(ROOT.resolve()), encrypt=True))
        archive(AuthorLibrary(), io.BytesIO('只做本机参考'.encode()), '笔记.md', '素材')
        db = MemoryStore()
        w = AIAssistantDialog()
        w.show()
        w.key.setText('unit-d')
        app.processEvents()
        assert '自动' in w.growth_button.text()
        # A second application can erase a record while the first one is waiting.
        # Interleave the operation deterministically between transport and delivery.
        other = MemoryStore()
        send('我喜欢吃蓝莓麦片', '那碗麦片还有吗？')
        session = w.transcript.session

        def while_in_flight(*args, **kwargs):
            other.clear('memories')
            return response('我知道了。')

        with patch('app.ai_assistant._open_chat', side_effect=while_in_flight):
            w.message.setPlainText('我喜欢吃蓝莓麦片，以后聊电影时别总反问我')
            w.send_button.click()
            wait()
        kept, = db.records()
        assert kept.key == 'film/no_questions' and '跳过 1 条' in w.status.text()
        assert '已更新 1 条' in w.status.text() and session is w.transcript.session
        w.base_once.setChecked(True)
        send('你在听什么？')
        assert session is w.transcript.session
        packet = send('早上好。', '早呀。')
        assert len(packet) == 3 and '麦片' not in str(packet)
        assert '麦片' in w.transcript.toPlainText() and '其他窗口整理了成长记录' in w.transcript.toPlainText()
        assert session is not w.transcript.session and len(w.history) == 2
        assert '麦片' not in str(w.history)
        session = w.transcript.session
        other.add([habit_record('film/direct')])
        assert '早上好' in str(send('吃过早饭了。')) and session is w.transcript.session
        other.remove_selected([kept])
        assert '早上好' not in str(send('午安。')) and session is not w.transcript.session
        assert len(w.history) == 2 and not w.sources.count()
        other.clear('habits')
        w.clear_button.click()
        send('我最喜欢悬疑片')
        send('昨天我们一起看完了《夏日大作战》')
        send('以后别总反问我')
        w._feedback_choices()
        action = next(a for a in w.feedback_menu.actions() if '一次只说一句' in a.text())
        assert not action.isChecked()
        action.trigger()
        assert len(db.records()) == 4, ([r.key for r in db.records()], failures)
        send('要出门吗？', '好呀。等一下！我还没拿伞。')
        assert w.history[-1]['content'] == '好呀。' and w.more_button.isVisible()
        assert not w.pending_parts and not w.reply_timer.isActive()
        assert '没拿伞' not in w.transcript.toPlainText()
        with patch('app.ai_assistant._open_chat', side_effect=AssertionError('Should be local')):
            w.message.setPlainText('接着说')
            w.send_button.click()
            wait()
            assert not w.worker and w.history[-1]['content'] == '好呀。等一下！'
            assert w.more_button.isVisible()
        following = send('外面是晴天。')
        assert '等一下！' in str(following) and '没拿伞' not in str(following)
        assert '没拿伞' not in str(w.history) and not w.more_button.isVisible()
        send('这次详细说说。', '好呀。等一下！我还没拿伞。')
        assert w.history[-1]['content'].endswith('没拿伞。') and not w.later_batches
        send('明天呢？', '等等。我要先看看日历。')
        assert w.history[-1]['content'] == '等等。'
        w.reveal_button.click()
        assert w.history[-1]['content'] == '等等。我要先看看日历。'
        send('我好像喜欢听摇滚', '听起来挺带劲的。想选一首吗？')
        assert w.more_button.isVisible() and '待确认' in w.status.text() and '还有下文' in w.status.text()
        coffee = '我每次点咖啡偏偏就认准燕麦奶'
        send(coffee, '嗯。\n<yachiyo_note>{"kind":"preference","quote":"' + coffee + '"}</yachiyo_note>')
        assert '2 待确认' in w.growth_button.text()
        assert 'yachiyo_note' not in str(w.history) + w.transcript.toPlainText()
        modal(w.growth_button.click, GrowthDialog, approve)
        assert '待确认' not in w.growth_button.text()
        w.clear_button.click()
        tea = send('今天想喝红茶')
        assert '喜欢用青柠配红茶' in tea[1]['content']
        assert all(word not in str(tea) for word in ('作者测试条目', '只做本机参考', '笔记.md'))

        def trace_note(panel):
            def edit_note(dialog):
                assert dialog.current.title == '作者测试条目' and dialog.locate.isEnabled()
                assert dialog.source.currentData() == dialog.current.source
                dialog.title.setText('试用条目已更改')
                dialog.save_button.click()
            def navigate(dialog):
                link = next(b for b in dialog.findChildren(QPushButton) if b.text() == '查看试用条目')
                assert '作者测试条目' in dialog.findChild(QPlainTextEdit).toPlainText()
                QTimer.singleShot(0, lambda: on_editor(edit_note))
                link.click()
            def on_editor(operate):
                editor = app.activeModalWidget()
                try:
                    assert isinstance(editor, AuthorDialog)
                    operate(editor)
                except BaseException as exc:
                    failures.append(exc)
                finally:
                    if editor:
                        editor.accept()
            def stale(dialog):
                assert '条目已变更或移除' in dialog.findChild(QPlainTextEdit).toPlainText()
                assert not any(b.text() == '查看试用条目' for b in dialog.findChildren(QPushButton))
            modal(panel.previous.click, QDialog, navigate)
            modal(panel.previous.click, QDialog, stale)
        modal(w.growth_button.click, GrowthDialog, trace_note)
        # One isolated glimpse of the released character during the author's
        # own chat. Neither side can see the other exchange, even on retry.
        w.memory.setPlainText('未保存的手写口味')
        w.user_name.setText('未保存的称呼')
        w.persona.setPlainText('未保存的语气设定')
        stored = db.records()
        history = [row.copy() for row in w.history]
        saved_private = preferences()['memory']
        w.search_once.click()
        w.base_once.click()
        assert not w.search_once.isChecked() and w.send_button.text() == '试聊'
        with patch('app.ui.ai_assistant.complete') as local:
            for cmd in ('记住：我喜欢喝冰茶', '把我们看过《雨夜》的记忆删掉', '播放视频', '联网查一下红茶',
                        '小八，帮我记住我喜欢喝冰茶', '月见八千代，清空全部记忆', '小八，播放视频', '小八，联网查一下红茶'):
                w.message.setPlainText(cmd)
                w.send_button.click()
                assert not w.worker and w.base_once.isChecked() and w.history == history
            local.assert_not_called()
        question = '我爱喝桂花红茶，来聊聊红茶吧。'
        w.message.setPlainText(question)
        with patch('app.ai_assistant._open_chat', side_effect=OSError('offline')):
            w.send_button.click()
            assert w.worker.base_once and not w.base_once.isEnabled()
            assert w.worker.history == [dict(role='user', content=question)]
            assert not {'memory', 'persona', 'user_name', '_name_revision'}.intersection(w.worker.prefs)
            wait()
        assert w.history == history and w.message.toPlainText() == question and w.base_once.isChecked()
        answer = ''.join('只在单次试聊中显示的第%d句话。' % i for i in range(1, 18))
        with patch('app.ai_assistant.trial_notes', side_effect=AssertionError('private note')), \
                patch('app.ai_assistant.read_profile', side_effect=AssertionError('private profile')), \
                patch('app.ai_private.read_profile', side_effect=AssertionError('private profile update')), \
                patch('app.ai_growth.MemoryStore', side_effect=AssertionError('private memories')):
            pure = send(question, answer)
        assert len(pure) == 3 and question in pure[-1]['content']
        assert all(word not in str(pure) for word in ('未保存的', '今天想喝红茶', '喜欢用青柠配红茶',
                                                       voice_hint({'no_questions'})))
        assert w.last_references.omit == 'base' and not w.last_references.memories
        assert not w.base_once.isChecked() and w.base_once.isEnabled()
        assert w.history == history and w.long_reply
        w.stop_reply_button.click()
        assert w.history == history and not w.pending_parts and not w.later_batches
        assert '第17句话' not in w.transcript.toPlainText()
        assert db.records() == stored and preferences()['memory'] == saved_private
        assert w.user_name.text() == '未保存的称呼' and w.memory.toPlainText() == '未保存的手写口味'
        ordinary = send('再聊聊红茶吧')
        assert all(word in str(ordinary) for word in ('未保存的称呼', '今天想喝红茶', '喜欢用青柠配红茶'))
        assert '桂花红茶' not in str(ordinary) and '单次试聊' not in str(ordinary)
        w.base_once.click()
        w.search_once.click()
        assert not w.base_once.isChecked() and w.send_button.text() == '搜索'
        w.user_name.clear()
        w.memory.clear()
        w.persona.clear()
        w.clear_button.click()
        w.provider.setCurrentIndex(w.provider.findData('qwen'))
        w.key.setText('unit-q')
        messages = send('你还记得我们上次一起看的电影吗')
        assert len(messages) == 3 and '夏日大作战' in messages[1]['content']
        assert '悬疑' not in str(messages) and '咖啡' not in str(messages)
        assert voice_hint({'no_questions'}) in messages[-1]['content']
        assert '夏日大作战' not in str(w.last_references)

        def check_reference(panel):
            assert panel.previous.isEnabled()
            def inspect(dialog):
                text = dialog.findChild(QPlainTextEdit).toPlainText()
                assert '夏日大作战' in text and '悬疑' not in text and '少用反问' in text
                assert '基础版　' in text and '本轮含个人调整' in text and '以后别总反问我' not in text
            modal(panel.previous.click, QDialog, inspect)
            def compare(dialog):
                dialog.question.setPlainText('这次详细讲讲《Remember》的来历吧。')
                dialog.check.click()
                lines = dialog.summary.toPlainText().splitlines()
                assert '基础版　' in lines[-3] and '个人调整后' in lines[-2] and '本轮按对话调整' in lines[-1]
                assert '一次只说一句' in lines[-2] and '一次只说一句' not in lines[-1]
                dialog.question.setPlainText('早上好')
                assert not dialog.summary.toPlainText()
            modal(panel.preview_memory.click, MemoryPreviewDialog, compare)

        modal(w.growth_button.click, GrowthDialog, check_reference)
        w.provider.setCurrentIndex(w.provider.findData('custom'))
        w.endpoint.setText('https://example.test/chat')
        w.model.setText('unit')
        w.key.setText('unit-c')
        messages = send('今晚看什么电影？')
        assert len(messages) == 3 and '悬疑' in messages[1]['content'] and '夏日大作战' not in str(messages)
        assert voice_hint({'brief'}) in messages[-1]['content']
        w.clear_button.click()
        assert w.last_references is None
        assert '加奶' in send('我早上喝咖啡一般加什么？')[1]['content']
        original = db.records()
        started, finish = Event(), Event()

        def late(*args, **kwargs):
            started.set()
            finish.wait(3)
            return response('知道啦。')

        with patch('app.ai_assistant._open_chat', side_effect=late):
            w.message.setPlainText('我最喜欢动画片')
            w.send_button.click()
            job = w.worker
            assert started.wait(2)
            w.cancel_button.click()
            finish.set()
            job.join(4)
            app.processEvents()
            assert db.records() == original
        mode('off')
        w.clear_button.click()
        assert '悬疑' not in str(send('今晚看什么电影？'))
        send('我喜欢动作片')
        assert db.records() == original and w.feedback_button.isHidden()
        mode('review')
        send('我喜欢科幻片')
        assert db.records()[0].state == 'pending'
        modal(w.growth_button.click, GrowthDialog, clear)
        w.clear_button.click()
        messages = send('今晚看什么电影？')
        assert '科幻' in str(messages) and '悬疑' not in str(messages)
        assert voice_hint({'brief'}) not in str(messages)
        w.message.setPlainText('记住：以后少反问')
        with patch('app.ui.ai_assistant.complete') as call:
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
                w.send_button.click()
                assert w.message.toPlainText() and not any(r.kind == 'habit' for r in db.records())
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
                w.send_button.click()
                assert not w.message.toPlainText()
                assert any(r.key == 'no_questions' and r.state == 'active' for r in db.records())
            assert not w.memory.toPlainText()
            call.assert_not_called()
        w.provider.setCurrentIndex(w.provider.findData('deepseek'))
        w.search_once.setChecked(True)
        old = db.records()
        with patch('app.ui.ai_assistant.search', return_value=SearchReply('查到了。', ())) as search:
            w.message.setPlainText('电影上映时间')
            w.send_button.click()
            wait()
            assert set(search.call_args.args[1]) == {'model', 'api_key', 'endpoint', 'style'}
        assert db.records() == old and '科幻片' not in str(config.load()) and w.last_references is None
        w.close()
        w = AIAssistantDialog()
        w.show()
        assert '科幻片' in send('今晚看什么电影？')[1]['content']
        mode('auto')
        w.clear_button.click()
        picks = '上次你选了《雨夜》，我选了《鲸落》'
        send(picks)
        w.clear_button.click()
        assert picks in send('上次你挑的是哪部？')[1]['content']
        assert picks in send('那我呢？')[1]['content']
        w.clear_button.click()
        assert picks not in send('我们看过《雨夜》吗')[1]['content']
        send('昨天我们一起看完了《雨夜》')
        send('上周咱俩看了《雨夜》')
        fix = '我记错了，上次我们一起看的不是《雨夜》，是《晴天》。'
        assert picks not in send(fix)[1]['content']

        def choose_event(panel):
            panel.tabs.setCurrentIndex(2)
            panel.query.setText('更正经历')
            assert len(panel.rows) == 1 and fix in panel.detail.text()
            assert panel.original.isVisible() and panel.original.count() == 2
            assert not panel.apply_button.isEnabled() and panel.editor.isReadOnly()
            for index in range(panel.original.count()):
                panel.original.setCurrentIndex(index)
                assert '晴天' in panel.editor.toPlainText()
                if '昨天' in panel.original.itemText(index):
                    break
            assert panel.editor.toPlainText() == '昨天我们一起看完了《晴天》'
            panel.apply_button.click()
            assert not panel.rows and not panel.original.isVisible()
            panel.query.clear()
            panel.tabs.setCurrentIndex(3)
            panel.query.setText('雨夜')
            assert len(panel.rows) == 1 and panel.selected().text == '昨天我们一起看完了《雨夜》'

        modal(w.growth_button.click, GrowthDialog, choose_event)
        w.clear_button.click()
        request = send('昨天我们一起看过《晴天》吗')
        assert '昨天我们一起看完了《晴天》' in request[1]['content']
        assert '雨夜' not in str(request)
        assert '上周咱俩看了《雨夜》' in send('我们一起看过《雨夜》吗')[1]['content']

        def undo_event(panel):
            panel.tabs.setCurrentIndex(3)
            panel.query.setText('雨夜')
            panel.apply_button.click()
            assert not panel.rows

        modal(w.growth_button.click, GrowthDialog, undo_event)
        w.clear_button.click()
        assert '晴天' not in send('我们一起看过《晴天》吗')[1]['content']
        assert '昨天我们一起看完了《雨夜》' in send('我们一起看过《雨夜》吗')[1]['content']
        send('我们刚才一起看完了《无声》')
        send('我不喜欢它的结局')

        def check_title(panel):
            panel.tabs.setCurrentIndex(2)
            panel.query.setText('无声')
            assert len(panel.rows) == 1 and '我们刚才一起看完了《无声》' in panel.detail.text()
            assert '原话　我不喜欢它的结局' in panel.detail.text()
            assert panel.editor.toPlainText() == '我不喜欢《无声》的结局'
            panel.apply_button.click()
            assert not panel.rows

        modal(w.growth_button.click, GrowthDialog, check_title)
        w.clear_button.click()
        assert '我不喜欢《无声》的结局' in send('我喜欢《无声》的结局吗？')[1]['content']
        send('我喜欢听《雨声》')
        correct = '我喜欢听的不是《雨声》，是《海风》'
        send(correct)

        def correct_song(panel):
            panel.tabs.setCurrentIndex(2)
            panel.query.setText('更正偏好')
            assert len(panel.rows) == 1 and correct in panel.detail.text()
            assert panel.original.isVisible() and '《雨声》' in panel.original.currentText()
            assert not panel.editor.isReadOnly() and panel.editor.toPlainText() == '我喜欢听《海风》'
            panel.apply_button.click()
            assert not panel.rows

        modal(w.growth_button.click, GrowthDialog, correct_song)
        w.clear_button.click()
        assert '我喜欢听《海风》' in send('我喜欢听啥歌')[1]['content']
        assert '雨声' not in send('我喜欢听《雨声》吗？')[1]['content']
        denial = '我又没说我喜欢听《海风》'
        ask_song = '我喜欢听《海风》吗？'
        song = '我喜欢听《海风》'

        def confirm_preference(panel, *, keep):
            assert panel.tabs.currentIndex() == 2
            panel.query.setText('核对偏好')
            assert len(panel.rows) == 1 and denial in panel.detail.text()
            assert panel.editor.toPlainText() == song and panel.editor.isReadOnly()
            assert not panel.original_row.isVisible() and not panel.revision_label.isVisible()
            assert panel.remove.text() == '保留原偏好' and panel.apply_button.text() == '撤下原偏好'

            def preview(check):
                check.question.setPlainText(ask_song)
                check.check.click()
                assert not check.matches and song not in check.detail.toPlainText()

            modal(panel.preview_memory.click, MemoryPreviewDialog, preview)
            panel.query.setText('海风')
            panel.tabs.setCurrentIndex(0)
            assert '暂停引用' in panel.detail.text() and '待核对' in panel.items.item(0).text()
            panel.tabs.setCurrentIndex(2)
            (panel.remove if keep else panel.apply_button).click()
            assert not panel.rows and not any(r.origin == 'dispute' for r in panel.records)
            assert '已保留' in panel.info.text() if keep else '已撤下' in panel.info.text()

        for keep in (True, False):
            assert song not in send(denial)[1]['content']
            assert '待确认' in w.growth_button.text()
            w.clear_button.click()
            assert song not in send(ask_song)[1]['content']
            modal(w.growth_button.click, GrowthDialog, lambda panel: confirm_preference(panel, keep=keep))
            w.clear_button.click()
            assert (song in send(ask_song)[1]['content']) == keep

        def restore_preference(panel):
            panel.tabs.setCurrentIndex(3)
            panel.query.setText('海风')
            assert len(panel.rows) == 1 and panel.editor.toPlainText() == song
            panel.apply_button.click()
            assert not panel.rows

        modal(w.growth_button.click, GrowthDialog, restore_preference)
        w.clear_button.click()
        assert song in send(ask_song)[1]['content']

        viewing = '我和你昨晚一起看完了《森林来信》'
        hearing = '上次我们一起听过《森林来信》'
        rejection = '我们其实没看完《森林来信》'
        ask_viewing = '我们上次一起看过《森林来信》吗'
        send(viewing)
        send(hearing)

        def check_viewing(panel, keep):
            panel.tabs.setCurrentIndex(2)
            panel.query.setText('核对经历')
            assert len(panel.rows) == 1 and rejection in panel.detail.text() and '记录于' in panel.detail.text()
            assert panel.editor.isReadOnly() and panel.editor.toPlainText() == viewing
            assert panel.remove.text() == '保留原经历' and panel.apply_button.text() == '撤下原经历'
            assert not panel.original_row.isVisible() and not panel.revision_label.isVisible()
            (panel.remove if keep else panel.apply_button).click()
            assert not panel.rows
            if not keep:
                panel.query.setText('森林来信')
                panel.tabs.setCurrentIndex(3)
                assert len(panel.rows) == 1 and panel.editor.toPlainText() == viewing
                panel.apply_button.click()

        for keep in (True, False):
            w.clear_button.click()
            assert viewing in send(ask_viewing)[1]['content']
            assert viewing not in send(rejection)[1]['content']
            assert '暂停引用 1 条经历' in w.growth_notice
            w.clear_button.click()
            assert viewing not in send(ask_viewing)[1]['content']
            assert hearing in send('我们听过《森林来信》吗')[1]['content']
            modal(w.growth_button.click, GrowthDialog, lambda panel: check_viewing(panel, keep))
            w.clear_button.click()
            assert viewing in send(ask_viewing)[1]['content']

        other_viewing = '上周我们一起看完了《森林来信》'
        send(other_viewing)

        def choose_viewing(panel, keep):
            panel.tabs.setCurrentIndex(2)
            panel.query.setText('选择经历')
            assert len(panel.rows) == 1 and panel.original.isVisible()
            assert panel.original.count() == 2 and panel.original.currentIndex() == -1
            assert not panel.revision_label.isVisible() and not panel.apply_button.isEnabled()
            assert panel.remove.text() == '全部保留' and '尚未撤下' in panel.detail.text()
            panel.original.setCurrentIndex(next(i for i in range(2) if viewing in panel.original.itemText(i)))
            assert panel.editor.isReadOnly() and panel.editor.toPlainText() == viewing
            assert panel.apply_button.isEnabled() and panel.apply_button.text() == '撤下这次经历'
            (panel.remove if keep else panel.apply_button).click()
            assert not panel.rows

        for keep in (True, False):
            send('我和你昨晚没看完《森林来信》')
            assert '待确认' in w.growth_button.text() and '暂停引用' not in w.growth_notice
            modal(w.growth_button.click, GrowthDialog, lambda panel: choose_viewing(panel, keep))
            w.clear_button.click()
            content = send(ask_viewing)[1]['content']
            assert (viewing in content) == keep and other_viewing in content

        # A pact may share its title with an actual viewing and another day.
        # Neither becomes the target just because a proposal was cancelled.
        saturday = '我们约好周六一起看《钟表店》'
        sunday = '我们约好周日一起看《钟表店》'
        finished = '昨晚我们一起看完了《钟表店》'
        ask_plan = '我们约好看《钟表店》是星期几？'
        ask_finished = '昨晚我们一起看完了《钟表店》吗？'
        for event in (saturday, sunday, finished):
            send(event)
        w.clear_button.click()
        assert saturday in send(ask_plan)[1]['content']
        send('我们约好周六一起看《钟表店》的事取消了。')
        assert '暂停引用 1 条约定' in w.growth_notice
        w.clear_button.click()
        content = send(ask_plan)[1]['content']
        assert saturday not in content and sunday in content and finished not in content
        assert finished in send(ask_finished)[1]['content']

        def keep_plan(panel):
            panel.tabs.setCurrentIndex(2)
            panel.query.setText('核对约定')
            assert len(panel.rows) == 1 and panel.editor.toPlainText() == saturday
            assert panel.remove.text() == '保留原约定' and panel.apply_button.text() == '撤下原约定'
            panel.remove.click()
            assert not panel.rows

        modal(w.growth_button.click, GrowthDialog, keep_plan)
        w.clear_button.click()
        assert saturday in send(ask_plan)[1]['content']
        send('我们约好一起看《钟表店》的事取消了。')
        assert '待确认' in w.growth_button.text() and '暂停引用' not in w.growth_notice

        def choose_plan(panel):
            panel.tabs.setCurrentIndex(2)
            panel.query.setText('选择约定')
            assert len(panel.rows) == 1 and panel.original.count() == 2
            assert panel.original.currentIndex() == -1 and not panel.apply_button.isEnabled()
            panel.original.setCurrentIndex(next(i for i in range(2) if sunday in panel.original.itemText(i)))
            assert panel.editor.toPlainText() == sunday and panel.apply_button.text() == '撤下这次约定'
            panel.apply_button.click()
            assert not panel.rows

        modal(w.growth_button.click, GrowthDialog, choose_plan)
        w.clear_button.click()
        content = send(ask_plan)[1]['content']
        assert saturday in content and sunday not in content
        assert finished in send(ask_finished)[1]['content']
        # Simulate asking one day after saving a promise. The literal text must
        # remain editable, including the word "明晚", whatever today's date is.
        w.clear_button.click()
        promise = '我们约好明晚八点一起看《纸船邮局》'
        send(promise)
        target = next(r for r in MemoryStore().records() if r.text == promise)
        today = date.fromisoformat(target.first_recorded[:10]) + timedelta(days=1)
        w.clear_button.click()
        with patch('app.ai_learning.local_today', return_value=today):
            q = '我们今晚看什么来着？'
            packet = send(q)
            assert promise in packet[1]['content'] and '约好活动的日期' in packet[1]['content']
            assert today.isoformat() in packet[1]['content'] and '今天' in packet[1]['content']

            def inspect_dates(panel):
                panel.query.setText('纸船邮局')
                panel.tabs.setCurrentIndex(0)
                assert panel.editor.toPlainText() == promise
                assert '约在 ' + today.isoformat() in panel.detail.text()
                panel.query.setText('约在 ' + today.isoformat())
                assert panel.editor.toPlainText() == promise
                assert panel.items.item(0).text().startswith('约在 ' + today.isoformat())

                def preview_dates(dialog):
                    dialog.question.setPlainText(q)
                    dialog.check.click()
                    assert len(dialog.matches) == 1 and dialog.detail.toPlainText() == promise
                    assert '约在 ' + today.isoformat() in dialog.items.item(0).text()
                    assert '约定' in dialog.items.item(0).text()

                modal(panel.preview_memory.click, MemoryPreviewDialog, preview_dates)

            modal(w.growth_button.click, GrowthDialog, inspect_dates)
            w.clear_button.click()
            assert promise not in send('咱们说好明晚看什么来着？')[1]['content']
        # Identical words at different dates are separate occurrences, also in
        # the review dialog where selecting the wrong one would hide it.
        duplicate = replace(personal_record('event', promise),
                            recorded=today.isoformat() + 'T18:30:00+08:00')
        MemoryStore().add([duplicate])
        with patch('app.ai_learning.local_today', return_value=today):
            tomorrow = (today + timedelta(days=1)).isoformat()

            def select_screening(dialog):
                dialog.query.setText('纸船邮局')
                assert len(dialog.rows) == 2
                dialog.query.setText('约在 ' + tomorrow)
                assert len(dialog.rows) == 1 and dialog.rows[0].uid == duplicate.uid
                assert '约定' in dialog.items.item(0).text() and '明天' in dialog.items.item(0).text()
                assert not dialog.selected()
                dialog.items.item(0).setCheckState(Qt.Checked)
                assert len(dialog.selected()) == 1

            def withdraw_tomorrow(dialog):
                select_screening(dialog)
                dialog.withdraw.click()

            def erase_tomorrow(dialog):
                select_screening(dialog)
                assert not dialog.withdraw.isEnabled()
                with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
                    dialog.erase.click()

            def inspect_day(panel):
                modal(panel.organize.click, MemoryRemovalDialog, withdraw_tomorrow)
                modal(panel.organize.click, MemoryRemovalDialog, erase_tomorrow)

            modal(w.growth_button.click, GrowthDialog, inspect_day)
            assert [r for r in MemoryStore().records() if r.text == promise] == [target]

        # Moving a pact never updates the calendar. Check both the original
        # and the exact text the owner can keep or replace in the notebook.
        w.clear_button.click()
        initial = '我们约好今晚一起看《雪糕小队》，只看一集'
        send(initial)
        moved = '我们约好明晚八点一起看《雪糕小队》，只看一集'
        ask_when = '你还记得我们看《雪糕小队》改到哪天了吗？'
        change_report = '我们原定今晚一起看《雪糕小队》，现在已经改到明晚八点了。'

        def review_reschedule(panel, keep):
            panel.tabs.setCurrentIndex(2)
            panel.query.setText('核对改期')
            assert len(panel.rows) == 1 and panel.selected().text == moved
            assert '核对前暂停引用' in panel.detail.text()
            assert panel.original.count() == 1 and initial in panel.original.currentText()
            assert panel.revision_label.text() == '改期后'
            assert moved in panel.editor.toPlainText() and panel.editor.isReadOnly()
            assert panel.remove.text() == '保留原约定' and panel.apply_button.text() == '确认改期'
            (panel.remove if keep else panel.apply_button).click()
            assert not panel.rows

        for keep in (True, False):
            send(change_report)
            assert '暂停引用 1 条约定' in w.growth_notice
            w.clear_button.click()
            assert initial not in send(ask_when)[1]['content']
            modal(w.growth_button.click, GrowthDialog, lambda panel: review_reschedule(panel, keep))
            w.clear_button.click()
            content = send('我们约好什么时候看《雪糕小队》来着？' if keep else ask_when)[1]['content']
            assert (initial in content) == keep and (moved in content) != keep

        morning = '我们约好明天早上一起看《车站邮票》'
        night = '我们约好明天晚上一起看《车站邮票》'
        for text in (morning, night, '我们约好明天晚上一起听《车站邮票》'):
            send(text)
        send('我们看《车站邮票》的约定已经改到后天晚上了。')
        assert '暂停引用' not in w.growth_notice

        def choose_booking(panel):
            panel.tabs.setCurrentIndex(2)
            panel.query.setText('核对改期')
            assert panel.original.count() == 2 and panel.original.currentIndex() == -1
            assert not panel.apply_button.isEnabled() and '都还在' in panel.detail.text()
            panel.original.setCurrentIndex(panel.original.findText(night, Qt.MatchContains))
            assert panel.apply_button.isEnabled() and panel.apply_button.text() == '确认改期'
            assert '后天晚上' in panel.editor.toPlainText()
            panel.apply_button.click()

        modal(w.growth_button.click, GrowthDialog, choose_booking)
        active = {r.text for r in MemoryStore().records() if r.state == 'active'}
        assert morning in active and night not in active and '我们约好后天晚上一起看《车站邮票》' in active
        assert '我们约好明天晚上一起听《车站邮票》' in active
        w.close()
        assert not failures, failures

    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, LOCALAPPDATA=folder), \
            patch.object(config, 'CONFIG_PATH', str(Path(folder) / 'config.json')), \
            patch('app.ui.ai_assistant.complete') as request, patch('app.ui.ai_assistant.search') as web:
        w = AIAssistantDialog()
        w.show()
        db = MemoryStore()
        message = '记住：我喜欢科幻片，聊电影时别老反问我'
        w.message.setPlainText(message)
        w.memory.setPlainText('已有的手写内容')

        def manual(dialog):
            assert w.message.toPlainText().split('：', 1)[1] in dialog.editor.toPlainText()
            assert '已有的手写内容' in dialog.editor.toPlainText()
            dialog.reject()

        # A paused notebook cannot be activated by an explicit local note.
        assert w.growth_mode == 'off'
        for prefix in ('小八，', '月见八千代，', ''):
            w.message.setPlainText(prefix + message)
            w.search_once.setChecked(True)
            modal(w.send_button.click, MemoryDialog, manual)
            assert w.message.toPlainText() == prefix + message and not db.records()
            assert not w.history and not w.worker and not w.search_once.isChecked()
            assert w.memory.toPlainText() == '已有的手写内容'
            request.assert_not_called()
            web.assert_not_called()
        mode('review')

        def check_sections(dialog):
            memory, habit = (dialog.sections[k].toPlainText() for k in ('memories', 'habits'))
            assert '我喜欢科幻片' in memory and '反问' not in memory
            assert '聊电影时别老反问我' in habit and '科幻片' not in habit
            assert all(s.isReadOnly() for s in dialog.sections.values())
            dialog.back.click()

        modal(w.send_button.click, MixedNoteDialog, check_sections)
        assert w.message.toPlainText() == message and not db.records()

        def switch_to_editor(dialog):
            dialog.manual.click()
            QTimer.singleShot(0, lambda: manual(app.activeModalWidget()))

        modal(w.send_button.click, MixedNoteDialog, switch_to_editor)
        assert w.message.toPlainText() == message and not db.records()
        with patch.object(MemoryStore, 'add', side_effect=StoreError('offline test')):
            modal(w.send_button.click, MixedNoteDialog, lambda d: d.save_button.click())
        assert w.message.toPlainText() == message and not db.records()
        assert '未能保存' in w.status.text()

        def newer_feedback(dialog):
            MemoryStore().add([habit_record('film/no_questions', False)])
            dialog.save_button.click()

        modal(w.send_button.click, MixedNoteDialog, newer_feedback)
        assert w.message.toPlainText() == message and '本次没有保存' in w.status.text()
        fresh, = db.records()
        assert fresh.key == 'film/no_questions' and not fresh.enabled
        db.change(fresh, 'delete')
        modal(w.send_button.click, MixedNoteDialog, lambda d: d.save_button.click())
        assert not w.message.toPlainText()
        assert {(r.key, r.book, r.state) for r in db.records()} == {
            ('film/no_questions', 'habits', 'active'), ('taste/科幻片', 'memories', 'active')}
        w.message.setPlainText('记住：我喜欢它。以后少用语气词。')

        def uncertain(dialog):
            assert '待确认' in dialog.sections['memories'].toPlainText()
            dialog.save_button.click()

        modal(w.send_button.click, MixedNoteDialog, uncertain)
        assert any(r.state == 'pending' and r.text == '我喜欢它' for r in db.records())
        assert any(r.key == 'plain' and r.state == 'active' for r in db.records())
        assert '待确认' in w.status.text()
        w.message.setPlainText('记住：我喜欢科幻片，家里还有一只猫，以后少反问我')
        modal(w.send_button.click, MemoryDialog, manual)
        assert len(db.records()) == 4 and w.memory.toPlainText() == '已有的手写内容'
        assert not w.history
        original = db.records()
        w.history.extend([dict(role='user', content='我喜欢科幻片'), dict(role='assistant', content='刚才那部呢？')])
        w.transcript.appendPlainText('我喜欢科幻片')
        w.sources.addItem('先前的来源')
        w.last_references = object()
        previous_session = w.transcript.session
        cmd = '请忘掉我喜欢科幻片这件事。'
        w.message.setPlainText(cmd)
        w.search_once.setChecked(True)

        def review_match(dialog):
            assert dialog.query.text() == '科幻片' and dialog.book.currentData() == 'memories'
            assert len(dialog.rows) == 1 and not dialog.selected()
            assert not dialog.erase.isEnabled() and not dialog.withdraw.isEnabled()
            dialog.items.item(0).setCheckState(Qt.Checked)
            assert dialog.erase.isEnabled() and dialog.withdraw.isEnabled()

        def cancel_match(dialog):
            review_match(dialog)
            dialog.query.setText('不存在的记录')
            assert not dialog.selected() and not dialog.rows and not dialog.withdraw.isEnabled()
            dialog.query.setText('科幻片')
            assert not dialog.selected()
            dialog.back.click()

        for prefix in ('小八，', '月见八千代，', ''):
            w.message.setPlainText(prefix + cmd)
            w.search_once.setChecked(True)
            modal(w.send_button.click, MemoryRemovalDialog, cancel_match)
            assert w.message.toPlainText() == prefix + cmd and not w.search_once.isChecked()
            assert db.records() == original and len(w.history) == 2 and w.transcript.session is previous_session
            request.assert_not_called()
            web.assert_not_called()

        def withdraw(dialog):
            review_match(dialog)
            dialog.withdraw.click()

        modal(w.send_button.click, MemoryRemovalDialog, withdraw)
        assert not w.message.toPlainText() and not w.history and not w.sources.count()
        assert not w.last_references and w.transcript.session is not previous_session
        assert '我喜欢科幻片' in w.transcript.toPlainText() and '上方对话不再发送' in w.transcript.toPlainText()
        assert cmd not in w.transcript.toPlainText() and w.memory.toPlainText() == '已有的手写内容'
        assert [r.key for r in db.records() if r.state == 'replaced'] == ['taste/科幻片']
        w.message.setPlainText('保留这个草稿')

        def delete_old(d):
            d.query.setText('科幻片')
            assert len(d.rows) == 1 and d.rows[0].state == 'replaced'
            d.items.item(0).setCheckState(Qt.Checked)
            assert not d.withdraw.isEnabled()
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.No) as confirm:
                d.erase.click()
                assert confirm.call_args.args[-1] == QMessageBox.No and not d.notice and d.isVisible()
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
                d.erase.click()

        def organize(g):
            modal(g.organize.click, MemoryRemovalDialog, delete_old)
            assert not g.previous.isEnabled() and not any(r.key == 'taste/科幻片' for r in g.records)

        modal(w.growth_button.click, GrowthDialog, organize)
        assert w.message.toPlainText() == '保留这个草稿'
        assert db.records() == [r for r in original if r.key != 'taste/科幻片']
        w.history.extend([dict(role='user', content='旧内容'), dict(role='assistant', content='嗯。')])
        w.message.setPlainText('删掉我的手写记忆里关于手写内容的那条')

        def manual_delete(d):
            assert d.query.text() == '手写内容' and d.editor.textCursor().selectedText() == '手写内容'
            d.editor.clear()
            d.save_button.click()

        modal(w.send_button.click, MemoryDialog, manual_delete)
        assert not w.memory.toPlainText() and not w.message.toPlainText() and not w.history
        assert db.records() == [r for r in original if r.key != 'taste/科幻片']
        request.assert_not_called()
        web.assert_not_called()
        w.close()
        assert not failures, failures
    # Enter every ordinary turn through the main dialogue too. This catches
    # gaps, altered speech or side effects that simply loading a fixture misses.
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, LOCALAPPDATA=folder, APPDATA=folder), \
            patch.object(config, 'CONFIG_PATH', str(Path(folder) / 'config.json')), \
            patch('socket.socket.connect', side_effect=AssertionError('Unexpected network')), \
            patch('app.ai_author.AuthorLibrary.connect', side_effect=AssertionError('Unexpected author access')), \
            patch('app.ui.ai_assistant.search', side_effect=AssertionError('Unexpected search')):
        deck = read_suite()[0]
        w = AIAssistantDialog()
        w.show()
        db = MemoryStore()
        for code, provider, earlier in (('X130', 'deepseek', [(1, True), (2, False), (3, True)]),
                                        ('X144', 'qwen', [(1, True), (2, True)]), ('X151', 'qwen', [])):
            case = deck[code]
            w.provider.setCurrentIndex(w.provider.findData(provider))
            w.key.setText('test-transport')
            for i, (question, answer) in enumerate(case['prior'], 1):
                send(question, answer)
                assert len(w.history) == i * 2 and w.history[-1]['content'].strip() == answer
                assert not db.records() and w.send_button.isEnabled()
            messages = send(case['ask'])
            assert w.last_references.earlier_turns == earlier
            assert case['check']['cue'] in messages[-1]['content']
            assert all(s in str(messages) for s in case['check'].get('contains', ()))
            assert not any(s in str(messages) for s in case['check'].get('avoid', ()))
            assert not db.records()
            w.clear_button.click()
            assert not w.history
        w.close()
        assert not failures, failures
    print('Growth Qt smoke passed: review, correction, rejection, draft, cross-service recall, '
          'late reply, pause, reset, search isolation and restart.')


if __name__ == '__main__':
    try:
        main()
    finally:
        sys.excepthook = sys.__excepthook__
