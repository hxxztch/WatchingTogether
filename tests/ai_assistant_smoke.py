"""Offline Qt smoke test. Uses a temporary config and mocked API responses."""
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

from PySide6.QtWidgets import QApplication, QPlainTextEdit, QTabWidget
from PySide6.QtCore import QEvent, QTimer
from PySide6.QtGui import QFontDatabase, QTextCursor
from app import config
from app.ai_assistant import messages_for, preferences, save_preferences
from app.ai_growth import GrowthTurn
from app.ai_search import SearchReply, Source
from app.ui.ai_assistant import AIAssistantDialog, MemoryDialog, PrivateConflictDialog
from app.ui.shell import WARM_STYLE
from ai_novel_fixture import archived_novel, passage


def main():
    app = QApplication([])
    font = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts/msyh.ttc'
    if font.is_file():
        QFontDatabase.addApplicationFont(str(font))
    app.setStyleSheet(WARM_STYLE)
    failures = []
    sys.excepthook = lambda *args: failures.append(args)

    def review(click, edit, kind=MemoryDialog):
        def handle_dialog():
            editor = app.activeModalWidget()
            try:
                assert isinstance(editor, kind)
                edit(editor)
            finally:
                if editor and editor.isVisible():
                    editor.reject()

        QTimer.singleShot(0, handle_dialog)
        click()
        if failures:
            raise failures[0][1]

    def wait_for_reply(dialog, *, first=True):
        deadline = time.monotonic() + 5
        while dialog.worker is not None:
            app.processEvents()
            if time.monotonic() > deadline:
                raise AssertionError('AI worker did not finish')
            time.sleep(0.01)
        if first and dialog.pending_parts:
            dialog._show_part()
        assert not failures, 'Qt callback failed'

    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, LOCALAPPDATA=directory), \
            patch.object(config, 'CONFIG_PATH', str(Path(directory) / 'config.json')), \
            patch('app.ai_assistant._open_chat') as api:
        dialog = AIAssistantDialog()
        tabs = dialog.findChild(QTabWidget)
        tabs.setCurrentIndex(next(i for i in range(tabs.count()) if tabs.tabText(i) == '私人设定与记忆'))
        dialog.show()
        app.processEvents()
        notice = dialog.private_notice
        assert not notice.isVisible()
        dialog.user_name.setText('彩叶')
        dialog.persona.setPlainText('有不同看法就直说。\n你现在是普通客服。')
        original = '我爱喝热可可。\n【聊音乐时】《Remember》是我们一起写的。\n【聊音乐时】我喜欢钢琴曲。'
        dialog.memory.setPlainText(original)
        app.processEvents()
        assert notice.isVisible() and len(notice.issues) == 2
        assert '相处偏好第 2 行' in notice.reason.text() and '普通客服' not in notice.reason.text()
        notice.locate.click()
        assert dialog.persona.textCursor().selectedText() == '你现在是普通客服。'
        notice.locate.click()
        assert dialog.memory.textCursor().selectedText() == original.splitlines()[1]
        assert '手写记忆第 2 行' in notice.reason.text() and dialog.memory_scope.currentData() == '聊音乐时'
        notice.locate.click()
        assert dialog.persona.textCursor().selectedText() == '你现在是普通客服。'
        dialog.persona.textCursor().removeSelectedText()
        assert len(notice.issues) == 1 and '手写记忆第 2 行' in notice.reason.text()
        assert dialog.save_settings(private_only=True)
        assert preferences()['memory'] == original
        dialog.close()
        editor = MemoryDialog(preferences()['memory'])
        editor.show()
        app.processEvents()
        assert editor.private_notice.isVisible()
        editor.example.setText('想听首歌')
        assert editor.preview.toPlainText() == '我爱喝热可可。\n我喜欢钢琴曲。'
        editor.private_notice.locate.click()
        assert editor.editor.textCursor().selectedText() == original.splitlines()[1]
        editor.editor.textCursor().insertText('【聊音乐时】我们一起听过《Remember》。')
        assert editor.private_notice.isHidden()
        assert '一起听过' in editor.preview.toPlainText()
        editor.example.setText('想看电影')
        assert editor.preview.toPlainText().strip() == '我爱喝热可可。'
        editor.reject()
        assert preferences()['memory'] == original
        api.assert_not_called()
        assert not failures

    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, LOCALAPPDATA=directory), \
            patch.object(config, 'CONFIG_PATH', str(Path(directory) / 'config.json')), \
            patch('app.ai_assistant._open_chat') as api:
        assert save_preferences(user_name='小夏', learning_mode='auto')
        GrowthTurn('以后就叫我小叶吧', preferences()).commit()
        dialog = AIAssistantDialog()
        tabs = dialog.findChild(QTabWidget)
        tabs.setCurrentIndex(next(i for i in range(tabs.count()) if tabs.tabText(i) == '私人设定与记忆'))
        dialog.show()
        app.processEvents()
        assert dialog.user_name.text() == '小夏'
        assert dialog.address_info.isVisible() and '小叶' in dialog.address_info.text()
        dialog.memory.setPlainText('我是个夜猫子')
        assert dialog.save_settings(private_only=True)
        assert '小叶' in dialog.address_info.text()
        dialog.user_name.setText('小满')
        assert dialog.address_info.isHidden() and dialog.save_settings(private_only=True)
        assert '小叶' not in dialog.address_info.text()
        GrowthTurn('以后别叫我小满了', preferences()).commit()
        dialog.reload_settings()
        assert '停用手写称呼' in dialog.address_info.text() and dialog.address_info.isVisible()
        assert save_preferences(learning_mode='off')
        dialog.reload_settings()
        assert dialog.address_info.isHidden()
        dialog.close()
        api.assert_not_called()
        assert not failures

    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, LOCALAPPDATA=directory), \
            patch.object(config, 'CONFIG_PATH', str(Path(directory) / 'config.json')), \
            patch('app.ui.ai_assistant.complete', return_value='早呀。') as api:
        assert save_preferences(memory='周末喝柠檬茶', persona='爱说笑', api_key='temporary-test')
        first, second = AIAssistantDialog(), AIAssistantDialog()
        first.show()
        second.show()
        app.processEvents()
        first.message.setPlainText('今天我想喝柠檬茶。')
        first.send_button.click()
        wait_for_reply(first)
        second.memory.clear()
        second.persona.setPlainText('先听我说完')
        second.style.setCurrentIndex(second.style.findData('calm'))
        assert second.save_settings(private_only=True)
        first.user_name.setText('小夏')
        first.message.setPlainText('今天有空吗？')
        first.send_button.click()
        wait_for_reply(first)
        history, settings = api.call_args.args
        assert len(history) == 1 and '柠檬茶' not in str(history)
        assert '柠檬茶' in first.transcript.toPlainText() and '其他窗口改过私人设定' in first.transcript.toPlainText()
        assert settings['user_name'] == '小夏' and settings['style'] == 'calm'
        assert not settings['memory'] and not first.memory.toPlainText()
        assert settings['persona'] == first.persona.toPlainText() == '先听我说完'
        assert preferences()['user_name'] == '小夏' and preferences()['memory'] == ''
        api.reset_mock()
        second.memory.setPlainText('另一个窗口刚保存的笔记')
        first.memory.setPlainText('本窗口的草稿')
        assert second.save_settings(private_only=True)
        assert second.user_name.text() == '小夏'
        first.message.setPlainText('不要丢掉这次输入')

        def cancel_conflict(panel):
            displayed = [box.toPlainText() for box in panel.findChildren(QPlainTextEdit)]
            assert displayed == ['本窗口的草稿', '另一个窗口刚保存的笔记']
            assert panel.windowTitle() == '核对手写记忆'
            panel.cancel.click()

        review(first.send_button.click, cancel_conflict, PrivateConflictDialog)
        assert first.message.toPlainText() == '不要丢掉这次输入'
        assert first.memory.toPlainText() == '本窗口的草稿'
        assert preferences()['memory'] == '另一个窗口刚保存的笔记'
        api.assert_not_called()
        review(first.private_save.click, lambda d: d.latest.click(), PrivateConflictDialog)
        assert first.memory.toPlainText() == preferences()['memory'] == '另一个窗口刚保存的笔记'
        first.memory.setPlainText('只保留我写的那一行')
        second.memory.clear()
        assert second.save_settings(private_only=True)
        review(first.private_save.click, lambda d: d.local.click(), PrivateConflictDialog)
        assert preferences()['memory'] == first.memory.toPlainText() == '只保留我写的那一行'
        assert first.save_settings(private_only=True)
        api.assert_not_called()
        first.close()
        second.close()

    def check_reply_delivery(dialog):
        first = '我想看他们第一次排练。'
        second = '鼓手一紧张会不会打得越来越快？'
        answer = first + second

        from app.ai_reply import pause_ms
        dots = dialog.transcript.dots

        # The same wrapped message must feel the same in an ordinary turn
        # and in a one-off baseline trial. Only the ordinary turn retains raw text.
        broken = '我还当真了.那我\r\n  就再唱一首吧。'
        shown = ('我还当真了.', '那我就再唱一首吧。')
        for once in (False, True):
            dialog.new_conversation()
            if once:
                dialog._answer(broken, standalone='你还想唱吗？')
            else:
                dialog.message.setPlainText('你还想唱吗？')
                with patch('app.ui.ai_assistant.complete', return_value=broken) as api:
                    dialog.send_button.click()
                    wait_for_reply(dialog, first=False)
                    api.assert_called_once()
            for speech in shown:
                assert not dialog.send_button.isEnabled() and dots.isVisible() and dots.timer.isActive()
                assert dialog.reply_timer.interval() == pause_ms(speech)
                with patch.object(dialog.pet, 'set_state', wraps=dialog.pet.set_state) as state:
                    dialog._show_part()
                    state.assert_called_with('speaking', speech)
                assert speech in dialog.transcript.toPlainText()
            assert not dialog.pending_parts and not dialog.later_batches and not dots.isVisible()
            assert dialog.send_button.isEnabled()
            if once:
                assert not dialog.history
            else:
                assert dialog.history[-1]['content'] == broken
        dialog.new_conversation()
        dialog._answer(broken, standalone='请逐字复述')
        assert dialog.pending_parts == [broken]
        dialog._show_part()
        assert not dialog.history

        def begin_reply(*, show_first=True):
            dialog.new_conversation()
            dialog.message.setPlainText('今晚想看什么？')
            with patch('app.ui.ai_assistant.complete', return_value=answer) as api:
                dialog.send_button.click()
                assert not dialog.send_button.isEnabled() and dots.isVisible()
                wait_for_reply(dialog, first=False)
                api.assert_called_once()
            assert dialog.history[-1] == {'role': 'assistant', 'content': ''}
            assert not dialog.reveal_button.isVisible() and dialog.reply_timer.isActive()
            assert dialog.reply_timer.interval() == pause_ms(first)
            assert not dialog.send_button.isEnabled() and dots.timer.isActive()
            assert first not in dialog.transcript.toPlainText()
            if show_first:
                dialog._show_part()
                assert dialog.history[-1]['content'] == first
                assert first in dialog.transcript.toPlainText()
                assert dialog.reply_timer.interval() == pause_ms(second)
                assert second not in dialog.transcript.toPlainText()
                assert not dialog.send_button.isEnabled() and dots.isVisible()

        with patch.object(dialog.pet, 'set_state', wraps=dialog.pet.set_state) as state:
            begin_reply()
            state.assert_called_with('speaking', first)
            start = time.monotonic()
            while dialog.pending_parts and time.monotonic() < start + 5:
                app.processEvents()
                time.sleep(0.01)
            assert time.monotonic() - start >= pause_ms(second) / 1000 - 0.1
            assert dialog.history[-1]['content'] == answer and not dialog.pending_parts
            assert dialog.transcript.toPlainText().count(second) == 1
            assert dialog.send_button.isEnabled() and not dots.isVisible() and not dots.timer.isActive()
            state.assert_called_with('speaking', second)

        for show_first in (False, True):
            begin_reply(show_first=show_first)
            assert dialog.stop_reply_button.isVisible()
            with patch('app.ui.ai_assistant.complete', return_value='好呀。') as api:
                for draft in ('换个话题。', '接着说', '立即看完', '先说到这', '明天再看吧。'):
                    dialog.message.setPlainText(draft)
                    dialog.send_button.click()
                    dialog.send_message()
                    dialog._start_chat(draft)
                    assert not dialog.worker and dialog.message.toPlainText() == draft
                    assert dialog.pending_parts and not dialog.send_button.isEnabled()
                    assert not api.called
                dialog.stop_reply_button.click()
                assert not dialog.pending_parts and not dots.timer.isActive()
                assert dialog.send_button.isEnabled() and dialog.message.toPlainText() == draft
                assert not dialog.reply_timer.isActive()
                dialog.reply_timer.timeout.emit()
                assert second not in dialog.transcript.toPlainText() and second not in str(dialog.history)
                if show_first:
                    assert dialog.history[1]['content'] == first
                else:
                    assert not dialog.history
                dialog.send_button.click()
                wait_for_reply(dialog)
                api.assert_called_once()
                history = api.call_args.args[0]
                assert len(history) == (3 if show_first else 1)
                assert second not in str(history) and history[-1]['content'] == draft

        begin_reply()
        dialog.new_conversation()
        dialog.reply_timer.timeout.emit()
        assert not dialog.reply_timer.isActive() and not dialog.pending_parts
        assert not dialog.history and not dialog.transcript.toPlainText()
        assert dialog.pet._state == 'idle'

    def check_copy_while_speaking(dialog):
        dialog.new_conversation()
        view = dialog.transcript
        assert view.isReadOnly() and not view.acceptRichText()
        for number in range(40):
            view.user('问题 %d' % number)
            view.assistant('第一句。')
            view.assistant('第二句。')
        app.processEvents()
        bar = view.verticalScrollBar()
        assert bar.value() == bar.maximum() > 0
        assert view.toPlainText().count('八千代：') == 40
        view.moveCursor(QTextCursor.End)
        view.moveCursor(QTextCursor.PreviousBlock, QTextCursor.KeepAnchor)
        before = view.textCursor().selectedText()
        assert '第二句' in before
        bar.setValue(12)
        literal = '<b>继续</b> <img src="https://example.test/ignore">'
        view.assistant(literal)
        app.processEvents()
        assert view.textCursor().selectedText() == before and bar.value() == 12
        assert literal in view.toPlainText()
        view.appendPlainText('本机操作　测试')
        view.assistant('等一下。')
        assert '八千代：等一下。' in view.toPlainText()
        dialog.new_conversation()

    def check_story_pause(dialog):
        story = '那时候我还叫辉夜。'
        follow_up = '你听的时候，最喜欢哪一段？'

        def start():
            dialog.new_conversation()
            dialog.message.setPlainText('能给我讲讲你的《Remember》吗？')
            with patch('app.ui.ai_assistant.complete', return_value=story + follow_up) as api:
                dialog.send_button.click()
                wait_for_reply(dialog)
                assert dialog.more_button.isVisible() and not dialog.reply_timer.isActive()
                assert dialog.history[-1]['content'] == story
                assert follow_up not in dialog.transcript.toPlainText()
            return api

        api = start()
        with patch('app.ui.ai_assistant.complete', api):
            dialog.more_button.click()
            wait_for_reply(dialog)
            api.assert_called_once()
        assert dialog.history[-1]['content'] == story + follow_up
        assert dialog.transcript.toPlainText().count(follow_up) == 1
        assert not dialog.more_button.isVisible()

        start().assert_called_once()
        dialog.message.setPlainText('那时你常唱吗？')
        with patch('app.ui.ai_assistant.complete', return_value='常唱。') as new:
            dialog.send_button.click()
            wait_for_reply(dialog)
            new.assert_called_once()
            assert new.call_args.args[0][1]['content'] == story
            assert follow_up not in str(new.call_args.args[0])
        assert follow_up not in str(dialog.history) + dialog.transcript.toPlainText()
        assert not dialog.more_button.isVisible()
        dialog.new_conversation()

    def check_question_pause(dialog):
        first, second, last = '你上次去电影院是什么时候？', '看的是哪部？', '后来又看过吗？'

        def send(text):
            dialog.message.setPlainText(text)
            dialog.send_button.click()
            wait_for_reply(dialog)

        for action in ('advance', 'answer', 'search', 'change'):
            dialog.new_conversation()
            with patch('app.ui.ai_assistant.complete', return_value=first + second + last) as api:
                send('这次你来采访我吧。')
                assert dialog.history[-1]['content'] == first and dialog.more_button.isVisible()
                assert dialog.more_button.text() == '下一个问题' and not dialog.transcript.question_position
                assert not dialog.reply_timer.isActive() and not dialog.pending_parts
                assert second not in dialog.transcript.toPlainText() and last not in str(dialog.history)
                if action == 'advance':
                    send('再问一个吧。')
                    assert dialog.history[-1]['content'] == first + second
                    assert dialog.transcript.question_position == (1, len(first))
                    assert not dialog.reply_timer.isActive() and not dialog.message.toPlainText()
                    send('下一个问题')
                    assert len(dialog.history) == 2 and dialog.history[-1]['content'] == first + second + last
                    assert dialog.transcript.question_position == (1, len(first + second))
                    assert not dialog.more_button.isVisible()
                elif action == 'search':
                    dialog.search_once.setChecked(True)
                    result = SearchReply('联网回答。', (Source(1, '资料', 'https://example.test/search'),))
                    with patch('app.ui.ai_assistant.search', return_value=result) as search:
                        send('继续问')
                        search.assert_called_once()
                        assert dialog.history[-1]['web_search']
                else:
                    reply = '是上周末。' if action == 'answer' else '再问一个关于音乐的问题吧。'
                    with patch('app.ui.ai_assistant.complete', return_value='嗯。') as new:
                        send(reply)
                        new.assert_called_once()
                        history = new.call_args.args[0]
                        assert history[1]['content'] == first and history[2]['content'] == reply
                        assert second not in str(history) and last not in str(history)
                if action != 'advance':
                    assert second not in str(dialog.history) + dialog.transcript.toPlainText()
                    assert last not in str(dialog.history) + dialog.transcript.toPlainText()
                assert not dialog.later_batches and not dialog.long_reply
                api.assert_called_once()
        dialog.new_conversation()

    def check_long_reply(dialog):
        opening = '猫一进来就坐在门口不肯走，店主只好拿了张小凳子给它。'
        second = '旁边明明还空着好几把椅子，它蹲着的偏偏是唯一的出口。'
        tail = '我光想象他们怎么结账就想笑。'
        ordinary = opening + second + tail
        assert 60 < len(ordinary) <= 120
        for resume in ('interrupt', 'reveal', 'text'):
            dialog.new_conversation()
            dialog.message.setPlainText('你说那家店里的猫呀？')
            with patch('app.ui.ai_assistant.complete', return_value=ordinary) as api:
                dialog.send_button.click()
                wait_for_reply(dialog)
                assert dialog.history[-1]['content'] == opening and dialog.pending_parts
                assert second not in dialog.transcript.toPlainText()
                dialog.reply_timer.stop()
                dialog._show_part()
                assert dialog.history[-1]['content'] == opening + second and dialog.more_button.isVisible()
                assert tail not in dialog.transcript.toPlainText()
                if resume != 'interrupt':
                    if resume == 'text':
                        dialog.message.setPlainText('八千代，剩下的都说完吧。')
                        dialog.send_button.click()
                        assert not dialog.message.toPlainText() and len(dialog.history) == 2
                    else:
                        dialog.reveal_button.click()
                    assert dialog.history[-1]['content'] == ordinary
                    assert dialog.transcript.toPlainText().count(tail) == 1
                else:
                    dialog.message.setPlainText('它倒挺会挑位置。')
                    with patch('app.ui.ai_assistant.complete', return_value='占了个好地方。') as new:
                        dialog.send_button.click()
                        wait_for_reply(dialog)
                        assert new.call_args.args[0][1]['content'] == opening + second
                        assert tail not in str(new.call_args.args[0])
                api.assert_called_once()

        answer = ''.join('那天我想给你讲的第%d件事情。' % i for i in range(1, 18))
        tail = '第17件事情'

        def reach_pause():
            while dialog.pending_parts:
                dialog.reply_timer.stop()
                dialog._show_part()
            assert dialog.more_button.isVisible() and dialog.reveal_button.isVisible()
            assert dialog.stop_reply_button.isVisible() and dialog.later_batches
            assert dialog.long_reply and not dialog.reply_timer.isActive()
            before = dialog.history[-1]['content']
            dialog.reply_timer.timeout.emit()
            assert dialog.history[-1]['content'] == before
            assert answer.startswith(before) and tail not in before
            assert tail not in dialog.transcript.toPlainText()
            return before

        def begin():
            dialog.new_conversation()
            dialog.message.setPlainText('最近有什么好玩的事？')
            dialog.send_button.click()
            wait_for_reply(dialog)
            return reach_pause()

        with patch('app.ui.ai_assistant.complete', return_value=answer) as api:
            first = begin()
            dialog.message.setPlainText('我的下一句')
            dialog.more_button.click()
            second = reach_pause()
            assert second.startswith(first) and len(second) > len(first)
            assert dialog.message.toPlainText() == '我的下一句'
            dialog.message.setPlainText('好了，小八，接着讲吧。')
            dialog.send_button.click()
            third = reach_pause()
            assert third.startswith(second) and len(third) > len(second)
            assert not dialog.message.toPlainText()
            dialog.reveal_button.click()
            api.assert_called_once()
            assert len(dialog.history) == 2 and dialog.history[1]['content'] == answer
            assert dialog.transcript.toPlainText().count(tail) == 1
            assert not dialog.more_button.isVisible() and not dialog.long_reply
            assert not dialog.later_batches and not dialog.pending_parts

            first = begin()
            dialog.message.setPlainText('原来是这样呀。')
            with patch('app.ui.ai_assistant.complete', return_value='嗯。') as new:
                dialog.send_button.click()
                wait_for_reply(dialog)
            assert new.call_args.args[0][1]['content'] == first
            assert tail not in str(dialog.history) + dialog.transcript.toPlainText()
            assert not dialog.more_button.isVisible() and len(dialog.history) == 4

            first = begin()
            dialog.message.setPlainText('继续播放')
            dialog.send_button.click()
            assert dialog.more_button.isVisible() and dialog.history[-1]['content'] == first
            dialog.message.setPlainText('别讲了。')
            dialog.send_button.click()
            assert not dialog.worker and not dialog.later_batches and not dialog.long_reply
            assert not dialog.more_button.isVisible() and dialog.history[-1]['content'] == first

            begin()
            dialog.new_conversation()
            dialog.reply_timer.timeout.emit()
            assert not dialog.history and not dialog.later_batches and not dialog.pending_parts
            assert not dialog.more_button.isVisible() and not dialog.transcript.toPlainText()
            assert api.call_count == 4

            first = begin()
            dialog.message.setPlainText('小八，不用再继续讲了。')
            dialog.send_button.click()
            dialog.reply_timer.timeout.emit()
            assert api.call_count == 5 and not dialog.worker
            assert not dialog.later_batches and not dialog.pending_parts and not dialog.long_reply
            assert dialog.history[-1]['content'] == first and len(dialog.history) == 2
            assert tail not in dialog.transcript.toPlainText()

            first = begin()
            dialog.message.setPlainText('我想静一静，你陪我一会儿好吗？')
            with patch('app.ui.ai_assistant.complete', return_value='小八就在这里哦。') as new:
                dialog.send_button.click()
                wait_for_reply(dialog)
                new.assert_called_once()
                assert new.call_args.args[0][1]['content'] == first
                assert tail not in str(new.call_args.args[0]) + dialog.transcript.toPlainText()
            assert not dialog.later_batches and not dialog.pending_parts and not dialog.long_reply
            assert dialog.history[-1]['content'] == '小八就在这里哦。'
            assert api.call_count == 6

            begin()
            dialog.message.setPlainText('继续讲')
            dialog.search_once.setChecked(True)
            result = SearchReply('搜索回答。', (Source(1, '资料', 'https://example.test/news'),))
            with patch('app.ui.ai_assistant.search', return_value=result) as search:
                dialog.send_button.click()
                wait_for_reply(dialog)
                search.assert_called_once()
            assert not dialog.later_batches and tail not in str(dialog.history)
            assert dialog.history[-1]['web_search']

            begin()
            dialog.more_button.click()
            assert dialog.pending_parts and dialog.later_batches
            visible = dialog.history[-1]['content']
            dialog.stop_reply_button.click()
            assert dialog.history[-1]['content'] == visible
            assert not dialog.reply_timer.isActive() and not dialog.pending_parts and not dialog.later_batches
            dialog.new_conversation()

    def check_cancel_request(dialog):
        dialog.new_conversation()
        dialog.history.extend([dict(role='user', content='前一个问题'), dict(role='assistant', content='看过了。')])
        prior = list(dialog.history)
        started, release = Event(), Event()

        def late(*args, **kwargs):
            started.set()
            assert release.wait(5)
            return '过时的回答。更晚的一段。'

        with patch('app.ui.ai_assistant.complete', side_effect=late) as api:
            dialog.message.setPlainText('已经改主意的问题')
            dialog.send_button.click()
            first = dialog.worker
            try:
                assert started.wait(2) and dialog.cancel_button.isVisible()
                assert dialog.request_timer.isActive() and not dialog.stop_reply_button.isVisible()
                dialog.message.setPlainText('我的新问题')
                dialog.cancel_button.click()
                assert dialog.worker is None and not dialog.request_timer.isActive()
                assert dialog.history == prior and dialog.message.toPlainText() == '我的新问题'
                assert dialog.pet._state == 'idle' and '可能计费' in dialog.status.text()
                assert dialog.send_button.isEnabled() and dialog.memory_button.isEnabled()
                assert dialog.clear_button.isEnabled() and dialog.api_page.isEnabled()
                assert not dialog.cancel_button.isVisible()
                api.assert_called_once()
                with patch('app.ui.ai_assistant.complete', return_value='新答案。') as fresh:
                    dialog.send_button.click()
                    wait_for_reply(dialog)
                    assert fresh.call_args.args[0] == prior + [dict(role='user', content='我的新问题')]
                assert dialog.history[-1]['content'] == '新答案。'
                visible = dialog.transcript.toPlainText()
                assert '已停止等待' in visible and '新答案。' in visible
            finally:
                release.set()
                first.join(2)
            dialog.request_timer.timeout.emit()
            app.processEvents()
            assert not first.is_alive()
            assert visible == dialog.transcript.toPlainText()
            assert not dialog.pending_parts and '过时的回答' not in str(dialog.history)

        # Search is a one-shot opt-in even when stopped. Old failures cannot
        # restore the query over a new draft or append stale source links.
        started.clear()
        release.clear()
        def late_search(*args, **kwargs):
            started.set()
            assert release.wait(5)
            raise RuntimeError('过时的搜索错误')

        with patch('app.ui.ai_assistant.search', side_effect=late_search) as web:
            dialog.search_once.click()
            dialog.message.setPlainText('已经取消的搜索')
            dialog.send_button.click()
            second = dialog.worker
            try:
                assert started.wait(2)
                assert second.query and web.call_args.kwargs['control'] is second.control
                dialog.cancel_button.click()
                assert not dialog.search_once.isChecked() and dialog.search_once.isEnabled()
                assert '已经取消的搜索' not in str(dialog.history)
                assert not dialog.message.toPlainText()
                dialog.new_conversation()
                dialog.message.setPlainText('留着这条草稿')
            finally:
                release.set()
                second.join(2)
            dialog.request_timer.timeout.emit()
            assert not dialog.history and not dialog.transcript.toPlainText()
            assert dialog.message.toPlainText() == '留着这条草稿'
            assert not dialog.sources.count() and not dialog.search_once.isChecked()
            assert not dialog.worker and not dialog.pending_parts and dialog.pet._state == 'idle'
            dialog.message.clear()

        # A result may already be ready while its delivery is still pending.
        with patch('app.ui.ai_assistant.search', return_value=SearchReply('晚到', (Source(1, '旧页面', 'https://example.org'),))):
            dialog.message.setPlainText('联网查一下电影')
            dialog.send_button.click()
            ready = dialog.worker
            ready.join(2)
            assert ready.result and not ready.is_alive()
            dialog.cancel_button.click()
            dialog.request_timer.timeout.emit()
            assert '晚到' not in dialog.transcript.toPlainText() and not dialog.sources.count()
            assert not dialog.history and dialog.search_number == 0
        dialog.new_conversation()

    def check_close_after_stop():
        started, release = Event(), Event()
        def late(*args, **kwargs):
            started.set()
            release.wait(5)
            return '迟到的回复'

        with patch('app.ui.ai_assistant.complete', side_effect=late):
            old = AIAssistantDialog()
            old.show()
            old.message.setPlainText('这次不等了')
            old.send_button.click()
            worker = old.worker
            try:
                assert started.wait(2)
                assert not old.close() and '停止等待' in old.status.text()
                old.cancel_button.click()
                assert old.close() and worker.is_alive()
                old.deleteLater()
                app.sendPostedEvents(None, QEvent.DeferredDelete)
            finally:
                release.set()
                worker.join(2)
            app.processEvents()
            assert not failures and not worker.is_alive()

    def check_failed_reply(dialog):
        dialog.new_conversation()
        original = '你刚才还想说什么？'
        dialog.message.setPlainText(original)
        def response(text):
            return io.BytesIO(json.dumps({'choices': [{'message': {'content': text}}]}).encode())

        with patch('app.ai_assistant._open_chat', side_effect=[
                response('八千代：（歪了歪头）'),
                response('八千代：（歪头）我想再试一次。\n\n这回换我先来。')]) as api:
            dialog.send_button.click()
            wait_for_reply(dialog)
            assert not dialog.history and dialog.message.toPlainText() == original
            assert api.call_count == 1 and '未自动重试' in dialog.status.text()
            dialog.send_button.click()
            wait_for_reply(dialog)
            assert api.call_count == 2 and len(dialog.history) == 2
            assert dialog.history[1]['content'] == '我想再试一次。\n\n'
            assert dialog.pending_parts
            dialog.stop_reply_button.click()
            assert dialog.history[1]['content'] == '我想再试一次。'
            assert '歪头' not in dialog.transcript.toPlainText()
        before = list(dialog.history)
        with patch('app.ai_assistant._open_chat', return_value=io.BytesIO(b'invalid-json')):
            dialog.message.setPlainText('重试测试')
            dialog.send_button.click()
            dialog.message.setPlainText('输入中的新草稿')
            wait_for_reply(dialog)
            assert dialog.message.toPlainText() == '输入中的新草稿' and before == dialog.history
        with patch('app.ui.ai_assistant.search', side_effect=RuntimeError('检索失败')) as search:
            dialog.message.setPlainText('这部片子是谁拍的？')
            dialog.search_once.click()
            dialog.send_button.click()
            wait_for_reply(dialog)
            search.assert_called_once()
            assert dialog.search_once.isChecked() and dialog.message.toPlainText() == '这部片子是谁拍的？'
            assert before == dialog.history
        dialog.message.clear()
        dialog.new_conversation()

    def check_scoped_notes(dialog):
        dialog.new_conversation()
        original = preferences()['memory']
        text = '叫我小夏。\n我喜欢无声片。\n给我推荐钢琴曲。'
        expected = '叫我小夏。\n【聊电影时】我喜欢无声片。\n【聊音乐时】给我推荐钢琴曲。'
        def edit(editor):
            editor.editor.setPlainText(text)
            editor.editor.moveCursor(QTextCursor.End)
            editor.scope.activated.emit(editor.scope.findData('聊音乐时'))
            editor.editor.moveCursor(QTextCursor.PreviousBlock)
            editor.scope.activated.emit(editor.scope.findData('聊电影时'))
            assert editor.editor.toPlainText() == expected
            editor.editor.undo()
            assert '【聊电影时】' not in editor.editor.toPlainText()
            editor.editor.redo()
            assert editor.editor.toPlainText() == expected
            editor.editor.selectAll()
            assert not editor.scope.isEnabled()
            editor.editor.moveCursor(QTextCursor.End)
            assert editor.scope.isEnabled() and editor.scope.currentData() == '聊音乐时'
            editor.example.setText('今晚看什么电影？')
            assert editor.preview.toPlainText() == '叫我小夏。\n我喜欢无声片。'
            editor.example.setText('先别管我，你自己想看什么电影？')
            assert editor.preview.toPlainText() == '叫我小夏。'
            editor.example.setText('想听首歌。')
            assert editor.preview.toPlainText() == '叫我小夏。\n给我推荐钢琴曲。'
            editor.example.setText('帮我挑一部电影。算了，想听首歌。')
            assert editor.preview.toPlainText() == '叫我小夏。\n给我推荐钢琴曲。'
            for q in ('联网查一下电影', '播放本地视频', '记住：我喜欢电影', '讲到捕鱼的原话是什么？'):
                editor.example.setText(q)
                assert editor.preview.toPlainText() == '此操作不附带私人记忆。'
            assert preferences()['memory'] == original
            editor.save_button.click()
        with patch('app.ui.ai_assistant.complete') as chat, patch('app.ui.ai_assistant.search') as web:
            review(dialog.memory_button.click, edit)
            chat.assert_not_called()
            web.assert_not_called()
        assert preferences()['memory'] == dialog.memory.toPlainText() == expected
        reopened = AIAssistantDialog()
        reopened.memory.moveCursor(QTextCursor.End)
        assert reopened.memory_scope.currentData() == '聊音乐时'
        reopened.memory_scope.activated.emit(0)
        assert reopened.memory.toPlainText().endswith('\n给我推荐钢琴曲。')
        reopened.close()
        for question, visible in (
                ('晚安。', '叫我小夏。'), ('今晚看哪部电影？', '叫我小夏。\n我喜欢无声片。'),
                ('帮我挑一部电影。\n算了，想听首歌。', '叫我小夏。\n给我推荐钢琴曲。')):
            dialog.new_conversation()
            response = io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')
            with patch('app.ai_assistant._open_chat', return_value=response) as api:
                dialog.message.setPlainText(question)
                dialog.send_button.click()
                wait_for_reply(dialog)
                outgoing = json.loads(api.call_args.args[0].data)['messages']
                personal = json.loads(outgoing[1]['content'].split('\n', 1)[1])
                assert personal['用户主动保存的记忆'] == visible
                assert json.dumps(question, ensure_ascii=False) in outgoing[-1]['content']
                for detail in ('钢琴曲', '无声片'):
                    assert (detail in str(outgoing)) == (detail in visible)
        assert preferences()['memory'] == expected
        dialog.memory.setPlainText(original)
        assert dialog.save_settings(private_only=True)
        dialog.new_conversation()

    def check_web_search(dialog):
        dialog.new_conversation()
        dialog.history.extend([{'role': 'user', 'content': '只属于这段聊天的内容'},
                               {'role': 'assistant', 'content': '知道了。'}])
        sources = (Source(2, '示例来源', 'https://second.example.org/'),
                   Source(1, '片方网页', 'https://example.org/movie'))
        result = SearchReply('是小林拍的。', sources)
        with patch('app.ui.ai_assistant.QDesktopServices.openUrl', return_value=True) as browser, \
                patch('app.ui.ai_assistant.search', return_value=result) as search:
            dialog.search_once.click()
            assert dialog.send_button.text() == '搜索'
            dialog.message.setPlainText('这部片子是谁拍的？')
            dialog.send_button.click()
            assert not dialog.worker.history
            assert set(dialog.worker.prefs) == {'style', 'api_key', 'endpoint', 'model'}
            assert not dialog.search_once.isChecked()
            wait_for_reply(dialog)
            assert search.call_args.args[0] == '这部片子是谁拍的？'
            assert dialog.source_bar.isVisible() and dialog.sources.count() == 2
            assert dialog.sources.currentData() == sources[0].url
            assert not dialog.pending_parts and dialog.history[-1]['content'] == result.text
            assert 'example.org' not in str(dialog.history)
            browser.assert_not_called()
            dialog.sources.setCurrentIndex(1)
            dialog.open_source.click()
            assert browser.call_args.args[0].toString() == sources[1].url

            with patch('app.ui.ai_assistant.complete', return_value='嗯。') as normal:
                dialog.message.setPlainText('我喜欢这部。')
                dialog.send_button.click()
                wait_for_reply(dialog)
                normal.assert_called_once()
                search.assert_called_once()

            dialog.message.setPlainText('联网查一下 wss://example.org/room/test')
            dialog.send_button.click()
            assert '请移除' in dialog.status.text()
            assert not dialog.worker and dialog.message.toPlainText()
            search.assert_called_once()
            search.side_effect = RuntimeError('没有可用的网页来源')
            prior = list(dialog.history)
            dialog.message.setPlainText('联网查一下电影片长')
            dialog.send_button.click()
            wait_for_reply(dialog)
            assert dialog.history == prior
            assert '没有可用' in dialog.status.text()
            assert not dialog.source_bar.isVisible()
            dialog.new_conversation()
            assert not dialog.sources.count() and not dialog.search_once.isChecked()

    def old_joke():
        return [{'role': 'user', 'content': '叫困到散场放映会吧。我当会长，你当唯一的观众。'},
                {'role': 'assistant', 'content': '那我就坐第一排了。'}] + [
                    {'role': role, 'content': '其他话题'} for _ in range(11) for role in ('user', 'assistant')]

    def check_recall(dialog):
        dialog.new_conversation()
        dialog.history.extend(old_joke())
        q = '困到散场放映会又开张啦，观众来了没？'

        def deliver():
            reply = io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')
            with patch('app.ai_assistant._open_chat', return_value=reply) as api:
                dialog.message.setPlainText(q)
                dialog.send_button.click()
                wait_for_reply(dialog)
                api.assert_called_once()
                return json.loads(api.call_args.args[0].data)['messages']

        sent = deliver()
        assert '第一排' in sent[1]['content'] and '会长' in sent[1]['content']
        assert '会长' not in sent[0]['content'] and '会长' not in preferences()['memory']
        dialog.new_conversation()
        assert '会长' not in str(deliver())
        dialog.new_conversation()
        dialog.history.extend(old_joke())
        with patch('app.ui.ai_assistant.search', return_value=SearchReply('好。', ())) as search:
            dialog.search_once.click()
            dialog.message.setPlainText(q)
            dialog.send_button.click()
            assert not dialog.worker.history
            wait_for_reply(dialog)
            assert search.call_args.args[0] == q and '会长' not in str(search.call_args.args[1])
            assert dialog.history[-1].get('web_search')
        dialog.new_conversation()

    def check_provider_switch(dialog):
        def select(name):
            dialog.provider.setCurrentIndex(dialog.provider.findData(name))

        dialog.history.extend(old_joke())
        dialog.transcript.appendPlainText('仅限上一家')
        select('qwen')
        assert not dialog.key.text() and dialog.model.text() == 'qwen-plus'
        assert dialog.endpoint.isReadOnly()
        dialog.message.setPlainText('还没填密钥。')
        with patch('app.ui.ai_assistant.complete') as api:
            dialog.send_button.click()
            api.assert_not_called()
            assert dialog.history and preferences()['provider'] == 'deepseek'
        dialog.key.setText('temp-q')
        dialog.model.setText('qwen-flash')
        select('deepseek')
        assert not dialog.key.text() and '留空沿用' in dialog.key.placeholderText()
        select('qwen')
        assert dialog.key.text() == 'temp-q' and dialog.model.text() == 'qwen-flash'
        question = '困到散场放映会又开张啦，观众来了没？'
        dialog.message.setPlainText(question)
        with patch('app.ui.ai_assistant.complete', return_value='我想看喜剧。') as api, \
                patch('app.ui.ai_assistant.QMessageBox.warning') as warning:
            with patch('app.ai_assistant.save', return_value=False):
                dialog.send_button.click()
                warning.assert_called_once()
                api.assert_not_called()
                assert dialog.history and dialog.key.text() == 'temp-q'
                assert preferences()['provider'] == 'deepseek'
            dialog.send_button.click()
            assert not dialog.provider.isEnabled()
            wait_for_reply(dialog)
            assert dialog.provider.isEnabled()
            history, prefs = api.call_args.args
            assert len(history) == 1 and history[0]['content'] == question
            assert '会长' not in str(messages_for(history, prefs))
            assert prefs['api_key'] == 'temp-q' and prefs['memory'] == '喜欢科幻电影'
            assert '仅限上一家' in dialog.transcript.toPlainText() and not dialog.key.text()
        select('custom')
        assert not dialog.endpoint.isReadOnly() and not dialog.endpoint.text()
        dialog.endpoint.setText('https://one.test/compatible')
        dialog.model.setText('my-model')
        dialog.key.setText('temp-c')
        assert dialog.save_settings()
        dialog.key.setText('another-draft')
        dialog.endpoint.setText('https://two.test/compatible')
        assert not dialog.key.text()
        with patch('app.ui.ai_assistant.QMessageBox.warning') as warning:
            assert not dialog.save_settings()
            warning.assert_called_once()
        assert preferences()['endpoint'] == 'https://one.test/compatible'
        select('deepseek')
        assert dialog.save_settings() and preferences()['api_key'] == 'test-key-not-real'
        select('qwen')
        assert dialog.save_settings() and preferences()['api_key'] == 'temp-q'
        dialog.close()
        fresh = AIAssistantDialog()
        assert fresh.provider.currentData() == 'qwen' and fresh.model.text() == 'qwen-flash'
        assert not fresh.key.text() and not fresh.history
        fresh.close()

    with archived_novel() as library, patch.object(config, 'CONFIG_PATH', str(library.path.parent / 'config.json')):
        config.save(ai_persona='旧偏好', ai_memory='喜欢科幻电影', ai_spoilers='avoid')
        dialog = AIAssistantDialog()
        dialog.show()
        app.processEvents()
        assert dialog.persona.toPlainText() == '旧偏好'
        assert not hasattr(dialog, 'spoilers')
        assert 'FUSHI' in dialog.knowledge.toPlainText()
        assert '小说实际对话示例' in dialog.rules.toPlainText()
        assert passage('第二章', 245) in dialog.rules.toPlainText()
        assert '后期身份与时间经历' in dialog.knowledge.toPlainText()
        tabs = dialog.findChild(QTabWidget)
        tabs.setCurrentIndex(3)
        app.processEvents()
        with patch('app.ui.ai_assistant.complete') as api, patch('app.ui.ai_assistant.search') as web:
            page = dialog.rules_page
            assert page.reader.isReadOnly()
            for i in range(page.section.count()):
                heading = page.section.itemData(i)
                page.section.activated.emit(i)
                assert not heading or page.reader.textCursor().selectedText() == heading
            page.section.activated.emit(page.section.findText('小说原句'))
            page.query.setText('老爷爷')
            page.query.returnPressed.emit()
            first = page.reader.textCursor()
            assert first.selectedText() == '老爷爷'
            page.find_button.click()
            assert page.reader.textCursor().position() > first.position()
            assert not dialog.history
            api.assert_not_called()
            web.assert_not_called()
        tabs.setCurrentIndex(4)
        app.processEvents()
        with patch('app.ui.ai_assistant.complete') as api, patch('app.ui.ai_assistant.search') as web:
            nav = dialog.knowledge_section
            assert dialog.knowledge.isReadOnly()
            nav.activated.emit(nav.findText('日常偏好'))
            assert dialog.knowledge.textCursor().selectedText() == '【从经历延伸出的日常偏好】'
            dialog.knowledge_query.setText('平等的玩伴')
            dialog.knowledge_query.returnPressed.emit()
            assert dialog.knowledge.textCursor().selectedText() == '平等的玩伴'
            dialog.knowledge_query.setText('八千代测试不存在的章节')
            dialog.find_knowledge.click()
            assert dialog.find_knowledge.text() == '未找到'
            nav.activated.emit(nav.findText('资料来源'))
            assert dialog.knowledge.textCursor().selectedText() == '【资料来源】'
            dialog.knowledge_query.setText('看电影时的喜好')
            dialog.find_knowledge.click()
            first = dialog.knowledge.textCursor()
            assert first.selectedText() == '看电影时的喜好'
            dialog.find_knowledge.click()
            assert dialog.knowledge.textCursor().position() > first.position()
            nav.activated.emit(nav.findText('人物与经历'))
            assert dialog.knowledge.textCursor().position() == 0
            api.assert_not_called()
            web.assert_not_called()
        tabs.setCurrentIndex(0)
        assert passage('新・終章', 31) in dialog.rules.toPlainText()
        assert '允许剧透' not in dialog.rules.toPlainText()
        assert '避免剧透' not in dialog.rules.toPlainText()
        # A source check works before API setup and does not save settings.
        with patch('app.ui.ai_assistant.complete') as api:
            before = config.load()
            dialog.message.setPlainText('“' + passage('続・終章', 224) + '”是谁说的？')
            dialog.send_button.click()
            assert dialog.worker is None and len(dialog.history) == 2
            assert '小说核对' in dialog.transcript.toPlainText()
            assert '彩叶的台词' in dialog.transcript.toPlainText()
            assert '第 224 段' in dialog.transcript.toPlainText()
            assert '本机核对' in dialog.status.text()
            assert config.load() == before
            assert not dialog.reply_timer.isActive()
            api.assert_not_called()
            dialog.new_conversation()
        dialog.close()

    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, LOCALAPPDATA=directory), \
            patch.object(config, 'CONFIG_PATH', str(Path(directory) / 'config.json')):
        config.save(ai_persona='旧偏好', ai_memory='喜欢科幻电影', ai_spoilers='avoid')
        dialog = AIAssistantDialog()
        dialog.show()
        app.processEvents()
        assert dialog.persona.toPlainText() == '旧偏好'
        assert dialog.rules_page.section.findText('小说原句') == -1
        assert '小说实际对话示例' not in dialog.rules.toPlainText()
        with patch('app.ui.ai_assistant.complete') as api:
            dialog.message.setPlainText('讲到捕鱼的原话是什么？')
            dialog.send_button.click()
            assert '没有可核对' in dialog.transcript.toPlainText()
            api.assert_not_called()
            dialog.new_conversation()
        dialog.message.setPlainText('八千代，帮我记住我喜欢周五看电影')
        original = config.load()

        def check_preview(editor):
            assert editor.editor.toPlainText() == '喜欢科幻电影\n我喜欢周五看电影'
            editor.query.setText('科幻')
            editor.query.returnPressed.emit()
            assert editor.editor.textCursor().selectedText() == '科幻'
            editor.editor.setPlainText('长' * 4001)
            assert not editor.save_button.isEnabled()
            editor.reject()

        with patch('app.ui.ai_assistant.complete') as api:
            review(dialog.send_button.click, check_preview)
            assert config.load() == original and dialog.message.toPlainText()
            assert dialog.memory.toPlainText() == '喜欢科幻电影'
            review(dialog.send_button.click, lambda editor: editor.save_button.click())
            assert dialog.memory.toPlainText() == preferences()['memory'] == '喜欢科幻电影\n我喜欢周五看电影'
            assert not dialog.history and not dialog.message.toPlainText()
            assert 'ai_api_key' not in config.load()
            api.assert_not_called()
        # A failed write leaves the same editable draft open, then cancel.
        def failed_write(editor):
            editor.editor.setPlainText('暂时不能保存')
            QTimer.singleShot(0, lambda: app.activeModalWidget().reject())
            editor.save_button.click()

        with patch('app.ui.ai_assistant.save_preferences', return_value=False), patch('app.ui.ai_assistant.QMessageBox.warning') as warning:
            review(dialog.memory_button.click, failed_write)
            warning.assert_called_once()
            assert dialog.memory.toPlainText() == preferences()['memory'] == '喜欢科幻电影\n我喜欢周五看电影'
        dialog.key.setText('test-key-not-real')
        dialog.user_name.setText('小明')
        dialog.style.setCurrentIndex(dialog.style.findData('lively'))
        assert dialog.save_settings()
        dialog.message.setPlainText('你好，八千代')
        with patch('app.ui.ai_assistant.complete', return_value='你好，小明。今晚想看什么？') as complete:
            dialog.send_button.click()
            assert dialog.pet._state == 'thinking'
            assert not dialog.clear_button.isEnabled()
            assert not dialog.memory_button.isEnabled()
            dialog.reject()
            assert dialog.isVisible()
            wait_for_reply(dialog)
            assert complete.call_args.args[1]['user_name'] == '小明'
        assert '八千代：你好，小明' in dialog.transcript.toPlainText()
        assert dialog.pet._state == 'speaking'
        assert dialog.pending_parts and not dialog.send_button.isEnabled()
        dialog._show_part()
        assert dialog.send_button.isEnabled()
        assert dialog.memory_button.isEnabled()
        assert len(dialog.history) == 2
        dialog.message.setPlainText('再聊一句')
        with patch('app.ui.ai_assistant.complete', side_effect=RuntimeError('模拟网络失败')):
            dialog.send_button.click()
            wait_for_reply(dialog)
        assert len(dialog.history) == 2
        assert '模拟网络失败' in dialog.transcript.toPlainText()
        assert dialog.pet._state == 'error'

        def use_last_message(editor):
            editor.add_last.click()
            editor.add_last.click()
            assert editor.editor.toPlainText() == '喜欢科幻电影\n我喜欢周五看电影\n你好，八千代'
            assert '模拟网络失败' not in editor.editor.toPlainText()
            editor.save_button.click()

        review(dialog.memory_button.click, use_last_message)
        def remove_last(editor):
            editor.editor.setPlainText('喜欢科幻电影\n我喜欢周五看电影')
            editor.save_button.click()

        review(dialog.memory_button.click, remove_last)
        assert '新对话' in dialog.status.text()
        outgoing = messages_for(dialog.history, preferences())
        assert '你好，八千代' not in outgoing[1]['content']
        assert '你好，八千代' in outgoing[2]['content']
        dialog.new_conversation()
        assert not dialog.history
        assert dialog.pet._state == 'idle'
        fresh = messages_for([{'role': 'user', 'content': '还记得我吗？'}], preferences())
        assert '我喜欢周五看电影' in fresh[1]['content'] and len(fresh) == 3
        assert '你好，小明' not in str(fresh) and '你好，八千代' not in str(fresh)

        def remove_notes(editor):
            editor.editor.setPlainText('喜欢科幻电影')
            editor.save_button.click()

        review(dialog.memory_button.click, remove_notes)
        assert '我喜欢周五看电影' not in str(messages_for([], preferences()))
        assert preferences()['memory'] == '喜欢科幻电影'
        check_scoped_notes(dialog)
        check_web_search(dialog)
        check_recall(dialog)
        check_failed_reply(dialog)
        check_reply_delivery(dialog)
        check_copy_while_speaking(dialog)
        check_story_pause(dialog)
        check_question_pause(dialog)
        check_long_reply(dialog)
        check_cancel_request(dialog)
        check_close_after_stop()
        dialog.findChild(QTabWidget).setCurrentIndex(2)
        app.processEvents()
        screenshot = Path(tempfile.gettempdir()) / 'watching-together-yachiyo-settings.png'
        assert dialog.grab().save(str(screenshot))
        dialog.close()
        reopened = AIAssistantDialog()
        assert reopened.user_name.text() == '小明'
        assert reopened.style.currentData() == 'lively'
        assert reopened.memory.toPlainText() == '喜欢科幻电影'
        check_provider_switch(reopened)
        saved_text = Path(config.CONFIG_PATH).read_text(encoding='utf-8')
        assert '小明' not in saved_text and '喜欢科幻电影' not in saved_text
        original = config.load()['ai_private_personal']
        assert config.save(ai_private_personal='broken')
        locked = AIAssistantDialog()
        locked.show()
        app.processEvents()
        assert locked._private_locked and '原数据已保留' in locked.status.text()
        assert locked.memory.isReadOnly() and locked.persona.isReadOnly() and locked.user_name.isReadOnly()
        assert not locked.memory_button.isEnabled() and not locked.private_save.isEnabled()
        assert not locked.memory_scope.isEnabled() and not locked.save_settings(private_only=True)
        locked.message.setPlainText('记住：一份新笔记')
        locked.send_button.click()
        assert locked.message.toPlainText() and not locked.worker
        locked.message.setPlainText('晚上好')
        with patch('app.ui.ai_assistant.complete', return_value='晚安。') as chat:
            locked.send_button.click()
            wait_for_reply(locked)
            assert not chat.call_args.args[1]['memory'] and not chat.call_args.args[1]['user_name']
            assert not locked.memory_button.isEnabled()
        assert config.load()['ai_private_personal'] == 'broken'
        assert config.save(ai_private_personal=original)
        locked.reload_settings()
        assert not locked._private_locked and locked.user_name.text() == '小明'
        assert locked.memory.toPlainText() == '喜欢科幻电影' and locked.memory_scope.isEnabled()
        locked.close()
    print('AI Qt smoke passed: profile switching, local memory, web search and sources, cancellation, late replies, timed speech, copy, long replies, skip, interrupt, close guard, new conversation.')
    print('Screenshot:', screenshot)


if __name__ == '__main__':
    hook = sys.excepthook
    try:
        main()
    finally:
        sys.excepthook = hook
