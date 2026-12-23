"""Offline end-to-end author review. Every writable target belongs to a temporary profile."""
from contextlib import ExitStack
from dataclasses import replace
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
from PySide6.QtWidgets import QApplication, QMessageBox
from app import ai_baseline, ai_edition, config
from app.ai_assistant import save_preferences
from app.ai_author import AuthorLibrary, CharacterNote
from app.ai_baseline import baseline, draft_baseline
from app.ai_edition import released_notes
from app.ai_knowledge import load_knowledge
from app.ai_learning import habit_record, proposals_for
from app.ai_memory_store import MemoryStore, StoreError
from app.ai_search import SearchReply
from app.ai_trial import shared_history
from app.ai_tuning import HabitDraft, suggested_tuning
from app.ai_voice import voice_hint
from app.ui import ai_edition as editor
from app.ui.ai_assistant import AIAssistantDialog
from app.ui.ai_author import AuthorDialog
from app.ui.ai_edition_reviews import SettingReviewsDialog
from app.ui.ai_growth import GrowthDialog
from app.ui.ai_memory_preview import MemoryExampleDialog
from app.ui.ai_samples import SampleDialog, latest_pair
from app.ui.ai_trial import TrialDialog, TrialInspectionDialog
from app.ui.ai_trial_context import TrialContextDialog
from app.ui.shell import WARM_STYLE
from tools.yachiyo_studio import register


def reply(text):
    return io.BytesIO(json.dumps({'choices': [{'message': {'content': text}}]}).encode())


def main():
    app = QApplication([])
    app.setStyleSheet(WARM_STYLE)
    failures = []
    sys.excepthook = lambda *exc: failures.append(exc[1])
    sentinel = '不应随试聊发送的私人文字'
    title = '在雨天'
    content = '她对落在窗台上的雨声特别敏感。'
    question = '又下雨了'

    def wait(panel):
        end = time.monotonic() + 5
        while panel.worker is not None:
            app.processEvents()
            if time.monotonic() > end:
                raise AssertionError('The offline transport timed out')
            time.sleep(.01)
        while getattr(panel, 'destination', None) and panel.destination.speech:
            panel.destination.show_part()
        while getattr(panel, 'pending_parts', None):
            panel._show_part()
        if failures:
            raise failures[0]

    def modal(button, expected, work):
        def call():
            panel = app.activeModalWidget()
            try:
                assert isinstance(panel, expected)
                work(panel)
            except Exception as exc:
                failures.append(exc)
            finally:
                if panel and panel.isVisible():
                    panel.reject()
        QTimer.singleShot(0, call)
        (button.click if hasattr(button, 'click') else button.trigger)()
        if failures:
            raise failures[0]

    def retrospective():
        old = w.history[:]
        pairs = [('我非常喜欢你的《Remember》，能给我讲一讲这首歌吗？', '等哪天你想说的时候，八千代再听你说。'),
                 ('为什么是听我说，我又不是彩叶', '这回我来讲。'),
                 ('今晚想看什么？', '你想看什么呀？'),
                 ('我讨厌吃香菜，也不喜欢你老反问我', '我想看电影。'),
                 ('别存这句', '好。'), ('查一下电影', '搜索结果'), ('我要看原句', '书里的对话')]
        w.history[:] = shared_history(pairs)
        w.history[-3]['web_search'] = True
        w.history[-1]['local_reference'] = True
        w.later_batches.append(['未说完'])
        w._feedback_choices()
        assert not w.feedback_menu.actions()[0].isEnabled()
        w.later_batches.clear()
        w._feedback_choices()
        action = w.feedback_menu.actions()[0]
        assert '更早' in action.text() and action.isEnabled()

        def choose(panel, save):
            select = panel.turn_picker
            assert panel.keep_provider.isChecked() and panel.provider_code == w._active[0]
            assert select.count() == 4 and '第 4 轮' in select.currentText()
            assert panel.question.toPlainText() == pairs[3][0] and not panel.use_feedback.isVisible()
            assert '反馈' in select.itemText(3) and not panel.comment.toPlainText()
            select.setCurrentIndex(3)
            app.processEvents()
            assert panel.answer.width() >= panel.question.width() - 10
            assert panel.question.toPlainText() == pairs[0][0] and panel.answer.toPlainText() == pairs[0][1]
            assert panel.use_feedback.isVisible() and panel.use_feedback.isEnabled()
            panel.use_feedback.click()
            assert panel.comment.toPlainText() == pairs[1][0] and not panel.use_feedback.isEnabled()
            assert panel.rating.currentData() == 'unsure' and panel.focus.currentData() == 'general'
            panel.comment.setPlainText('自己写的评语')
            panel.use_feedback.click()
            assert panel.comment.toPlainText() == '自己写的评语'
            panel.focus.setCurrentIndex(panel.focus.findData('persona'))
            panel.rating.setCurrentIndex(panel.rating.findData('miss'))
            panel.question.setPlainText('没选中的修改')
            panel.rewrite.setPlainText('没选中的改写')
            select.setCurrentIndex(1)
            assert not panel.rewrite.toPlainText() and not panel.comment.toPlainText()
            assert panel.rating.currentData() == 'unsure'
            assert panel.focus.currentData() == 'general' and panel.use_feedback.isEnabled()
            panel.use_feedback.click()
            assert panel.comment.toPlainText() == '也不喜欢你老反问我'
            panel.comment.clear()
            assert panel.use_feedback.isEnabled()
            panel.use_feedback.click()
            panel.rating.setCurrentIndex(panel.rating.findData('miss'))
            panel.focus.setCurrentIndex(panel.focus.findData('interaction'))
            panel.question.setPlainText('想看什么？')
            panel.answer.setPlainText('你想看什么？')
            panel.rewrite.setPlainText('我想看看海。')
            select.setCurrentIndex(3)
            assert panel.rewrite.toPlainText() == '没选中的改写'
            assert panel.question.toPlainText() == '没选中的修改' and panel.comment.toPlainText() == '自己写的评语'
            assert panel.focus.currentData() == 'persona' and panel.rating.currentData() == 'miss'
            select.setCurrentIndex(1)
            assert panel.rewrite.toPlainText() == '我想看看海。'
            assert panel.comment.toPlainText() == '也不喜欢你老反问我' and panel.question.toPlainText() == '想看什么？'
            assert not library.samples() and store.records() == before
            (panel.submit.click if save else panel.reject)()
            assert not panel.rewrite.toPlainText()
            assert not panel.turns and not panel._edits and not select.count() and not panel.answer.toPlainText()

        modal(action, SampleDialog, lambda panel: choose(panel, False))
        assert not library.samples()
        modal(action, SampleDialog, lambda panel: choose(panel, True))
        sample, = library.samples()
        assert sample.provider == w._active[0]
        assert (sample.question, sample.answer, sample.kind, sample.focus, sample.comment) == (
            '想看什么？', '你想看什么？', 'miss', 'interaction', '也不喜欢你老反问我')
        assert not sample.turn and not sample.comparison and not sample.common_turns
        assert sample.rewrite == '我想看看海。'
        assert suggested_tuning(sample, HabitDraft(baseline())) == {'no_questions': 'on'}
        assert store.records() == before and w.history[4]['content'] == pairs[2][0]
        library.delete_sample(sample)
        w.history[:] = old

    def evaluate(panel):
        assert panel.question.toPlainText() == sentinel
        assert panel.answer.toPlainText() == '好。'
        panel.rating.setCurrentIndex(panel.rating.findData('miss'))
        panel.focus.setCurrentIndex(panel.focus.findData('voice'))
        panel.comment.setPlainText('密码')
        panel.submit.click()
        assert panel.status.text() and not library.samples()
        panel.question.setPlainText(question)
        panel.comment.setPlainText(sentinel)
        panel.submit.click()
        assert library.samples()[0].kind == 'miss'
        assert library.samples()[0].focus == 'voice'

    def select_question(panel):
        assert panel.items.count() == 1 and panel.comment.toPlainText() == sentinel
        assert panel.answer.isReadOnly() and panel.question.toPlainText() == question
        assert panel.focus.currentData() == 'voice' and not panel.alternative.isVisible()
        panel.submit.click()

    def remove_question(panel):
        assert panel.items.count() == 2
        panel.source.setCurrentIndex(panel.source.findData('same'))
        assert panel.items.count() == 1 and '两边都像' in panel.summary.text()
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            panel.remove_button.click()
            assert panel.items.count() == 0 and len(library.samples()) == 1
            panel.source.setCurrentIndex(panel.source.findData('chat'))
            assert panel.items.count() == 1 and not panel.alternative.isVisible()
            panel.remove_button.click()
        assert not panel.submit.isEnabled() and not library.samples() and not panel.answer.toPlainText()

    def compare_answers(panel):
        assert panel.alternative.isVisible() and panel.question.toPlainText() == question
        assert panel.answer.toPlainText() == '带伞了吗？'
        assert panel.alternative.toPlainText() == '窗台听着可热闹了。'
        panel.focus.setCurrentIndex(panel.focus.findData('persona'))
        panel.rating.setCurrentIndex(panel.rating.findData('candidate'))
        panel.comment.setPlainText(sentinel)
        panel.submit.click()
        saved = library.samples()[0]
        assert saved.provider == panel.provider_code and saved.provider
        assert saved.turn == 1 and saved.kind == 'candidate' and saved.focus == 'persona'
        assert saved.inputs == 'setting'
        assert saved.current_setting and saved.candidate_setting and saved.current_setting != saved.candidate_setting

    def edit_review(panel):
        assert panel.alternative.isVisible() and panel.rating.currentData() == 'candidate'
        panel.rating.setCurrentIndex(panel.rating.findData('both'))
        panel.submit.click()

    def select_trial(panel):
        panel.category.setCurrentIndex(panel.category.findData('persona'))
        assert panel.items.count() == 1 and '候选版更像她' in panel.summary.text()
        panel.source.setCurrentIndex(panel.source.findData('equal'))
        assert not panel.rows
        panel.source.setCurrentIndex(panel.source.findData('same_setting'))
        assert len(panel.rows) == 1 and '前文相同' in panel.status.text()
        panel.find.setText('没有这些字')
        assert not panel.submit.isEnabled() and not panel.alternative.toPlainText()
        panel.find.setText('窗台听着')
        assert panel.alternative.isVisible() and panel.alternative.isReadOnly()
        modal(panel.edit_button, SampleDialog, edit_review)
        assert '两边都像' in panel.summary.text() and library.samples()[0].kind == 'both'
        panel.submit.click()

    def compare(panel):
        assert panel.right is not None and panel.left.transcript.y() == panel.right.transcript.y()
        assert not panel.repeat.isEnabled()
        assert panel.evaluate.isVisible() and not panel.evaluate.isEnabled()
        with patch('app.ai_assistant._open_chat') as api:
            modal(panel.pick, SampleDialog, select_question)
            assert not api.called and panel.message.toPlainText() == question and not panel.pick.isEnabled()
            assert not panel.left.history and not panel.right.history
        with patch('app.ai_assistant._open_chat', return_value=reply('带伞了吗？')) as api:
            panel.left.send_button.click()
            wait(panel)
            assert api.call_count == 1
            first = json.loads(api.call_args.args[0].data)['messages']
        assert content not in str(first) and sentinel not in str(first)
        assert voice_hint({'brief'}) not in str(first)
        assert not panel.right.history and len(panel.left.history) == 2
        assert not panel.evaluate.isEnabled()
        panel.repeat.click()
        assert panel.message.toPlainText() == question
        with patch('app.ai_assistant._open_chat', return_value=reply('窗台听着可热闹了。')) as api:
            panel.right.send_button.click()
            wait(panel)
            assert api.call_count == 1
            second = json.loads(api.call_args.args[0].data)['messages']
        assert content in str(second) and voice_hint({'brief'}) in str(second)
        assert sentinel not in str(second) and '带伞了吗' not in str(second)
        assert title in panel.right.info.text()
        assert panel.evaluate.isEnabled()
        assert panel.input_basis() == 'setting' and '前文相同' in panel.status.text()
        assert panel.left.last_input != panel.right.last_input
        assert not any('last_input' in row for pane in panel.panes for row in pane.history)
        with patch('app.ai_assistant._open_chat') as api:
            modal(panel.evaluate, SampleDialog, lambda dlg: dlg.reject())
            assert panel.evaluate.isEnabled() and len(library.samples()) == 1
            modal(panel.evaluate, SampleDialog, compare_answers)
            assert not panel.evaluate.isEnabled() and len(library.samples()) == 2
            assert library.samples()[0].comparison == panel.comparison
            modal(panel.pick, SampleDialog, select_trial)
            assert panel.message.toPlainText() == question and not api.called
        panel.message.setPlainText('入夜了')
        with patch('app.ai_assistant._open_chat', return_value=reply('晚安。')) as api:
            panel.left.send_button.click()
            wait(panel)
            third = json.loads(api.call_args.args[0].data)['messages']
        assert '带伞了吗' in str(third) and '窗台听着' not in str(third)
        assert sentinel not in str(third) and not panel.evaluate.isEnabled()
        panel.repeat.click()
        with patch('app.ai_assistant._open_chat', return_value=reply('好梦。')):
            panel.right.send_button.click()
            wait(panel)
        assert panel.input_basis() == 'history' and '前文' in panel.evaluate.toolTip()
        count = len(panel.left.history)
        with patch('app.ai_assistant._open_chat') as api:
            for text in ('创建房间', '加入房间 1234', '记住：我喜欢电影', '播放本地视频'):
                panel.message.setPlainText(text)
                panel.left.send_button.click()
                assert panel.worker is None and len(panel.left.history) == count
            panel.message.setPlainText('小说里八千代说的原话是什么？')
            panel.left.send_button.click()
            assert '没有可核对' in panel.left.history[-1]['content']
            api.assert_not_called()
        with patch('app.ui.ai_assistant.search', return_value=SearchReply('查到了。', ())) as api:
            panel.message.setPlainText('联网搜索 晚上的天气')
            panel.right.send_button.click()
            wait(panel)
            assert api.call_count == 1
            assert set(api.call_args.args[1]) == {'model', 'endpoint', 'api_key', 'style'}
        panel.reset.click()
        assert not panel.left.history and not panel.right.history and not panel.repeat.isEnabled()
        assert not panel.left.last_input and not panel.right.last_input
        modal(panel.pick, SampleDialog, remove_question)
        reply_text = '我想看这部。你看主角的帽子！还有最后那盏灯。'
        for pane in (panel.left, panel.right):
            panel.message.setPlainText('哪部感兴趣？')
            with patch('app.ai_assistant._open_chat', return_value=reply(reply_text)) as api:
                pane.send_button.click()
                wait(panel)
                assert api.call_count == 1
        assert not panel.left.pending and panel.left.history[-1]['content'] == reply_text
        assert panel.right.pending and panel.right.history[-1]['content'] == '我想看这部。'
        assert not panel.evaluate.isEnabled() and panel.right.more.isVisible()
        with patch('app.ai_assistant._open_chat') as api:
            panel.message.setPlainText('继续')
            panel.right.send_button.click()
            wait(panel)
            assert '帽子' in panel.right.history[-1]['content'] and '那盏灯' not in panel.right.transcript.toPlainText()
            panel.right.reveal.click()
            assert panel.right.history[-1]['content'] == reply_text and panel.evaluate.isEnabled()
            api.assert_not_called()
        panel.reset.click()
        with patch('app.ai_assistant._open_chat', return_value=reply(reply_text)):
            panel.message.setPlainText('想看什么')
            panel.right.send_button.click()
            wait(panel)
        with patch('app.ai_assistant._open_chat', return_value=reply('嗯。换一部吧。')) as api:
            panel.message.setPlainText('我已经看过了。')
            panel.right.send_button.click()
            wait(panel)
            follow = json.loads(api.call_args.args[0].data)['messages']
            assert '我想看这部。' in str(follow) and '那盏灯' not in str(follow) and '帽子' not in str(follow)
        assert panel.right.pending and not panel.left.history
        panel.reset.click()
        assert not panel.right.pending and not panel.right.reveal.isVisible()
        started, finish = Event(), Event()

        def late(*args, **kwargs):
            started.set()
            finish.wait(3)
            return reply('迟到的答复。')

        with patch('app.ai_assistant._open_chat', side_effect=late):
            panel.message.setPlainText('我喜欢动画片')
            panel.left.send_button.click()
            old = panel.worker
            assert started.wait(2)
            panel.stop.click()
            assert not panel.worker and not panel.left.history
            finish.set()
            old.join(4)
            app.processEvents()
            assert not panel.left.history and not panel.right.history
        panel.reject()
        assert not panel.transport and not panel.message.toPlainText()

    def confirm(panel):
        assert not panel.apply_button.isEnabled()
        assert sentinel not in str([v.toPlainText() for v in panel.views])
        panel.confirm.click()
        assert panel.apply_button.isEnabled()
        panel.apply_button.click()

    def inspect_history(panel):
        assert len(panel.rows) == 2 and panel.test.isEnabled()
        assert content in panel.detail.toPlainText() and sentinel not in panel.detail.toPlainText()
        panel.capture.click()
        panel.capture.click()
        assert len(panel.rows) == 3 and not panel.test.isEnabled()
        panel.items.setCurrentRow(2)
        assert content not in panel.detail.toPlainText()

        def old_trial(trial):
            assert trial.right and not trial.right.preview.notes and 'brief' not in trial.right.preview.habits['habits']
            assert trial.left.preview.notes[0].text == content and 'brief' in trial.left.preview.habits['habits']
            assert not trial.left.history and not trial.right.history

        with patch('app.ai_assistant._open_chat') as transport:
            modal(panel.test, TrialDialog, old_trial)
            transport.assert_not_called()
        panel.habits.click()

    def old_notes(panel):
        panel.items.setCurrentRow(2)
        assert panel.writing.isEnabled()
        panel.writing.click()

    def inspect_evidence(panel):
        current, candidate = panel.review_versions('')
        base, target = ai_edition.trial_settings(current, candidate)
        assert not library.samples()

        def record(trial):
            with patch('app.ui.ai_trial.choice', return_value='candidate'):
                trial.blind.click()
            for pane, answer in ((trial.left, '雨敲窗户的声音真好听。'), (trial.right, '记得带把伞。')):
                trial.message.setPlainText(question)
                with patch('app.ai_assistant._open_chat', return_value=reply(answer)):
                    pane.send_button.click()
                    wait(trial)
            assert trial.input_basis() == 'setting' and trial.masked

            def approve(review):
                assert review.masked and review.rating.itemText(0) == 'A 更像她'
                assert not review.status.text() and review.first_caption.text() == 'A 的回复'
                review.rating.setCurrentIndex(0)
                review.comment.setPlainText(sentinel)
                review.rewrite.setPlainText('这个节拍，拿来写歌刚刚好。')
                review.submit.click()

            modal(trial.evaluate, SampleDialog, approve)

        modal(panel.test_button, TrialDialog, record)
        saved, = library.samples()
        assert (saved.current_setting, saved.candidate_setting) == (base, target)
        assert saved.blind_first == saved.kind == 'candidate' and saved.inputs == 'setting'
        equal = replace(saved, uid='e' * 32, inputs='equal', kind='current', blind_first='', question='一样的输入')
        prior = replace(saved, uid='b' * 32, inputs='history', kind='neither', blind_first='', question='不同的前文')
        other = replace(saved, uid='d' * 32, provider='qwen', current_setting='a' * 64, question='和另一版比较')
        legacy = replace(saved, uid='c' * 32, current_setting='', candidate_setting='', question='没有双方标记')
        for row in (equal, prior, other, legacy):
            library.save_sample(row)

        def check(browser):
            assert browser.option.count() == 4 and browser.option.currentData() == target
            assert browser.direct.isChecked() and browser.direct.isVisible()
            assert browser.items.count() == 1 and '所选更像她 1 条' in browser.summary.text()
            assert [x.toPlainText() for x in browser.replies] == [saved.alternative, saved.answer]
            assert all(x.isReadOnly() for x in [browser.question, browser.notes, *browser.replies])
            assert 'A · 当时的候选版' in browser.captions[0].text() and 'B · 当时的定稿' in browser.captions[1].text()
            assert saved.rewrite in browser.notes.toPlainText() and sentinel in browser.notes.toPlainText()
            browser.condition.setCurrentIndex(browser.condition.findData('all'))
            assert len(browser.rows) == 3 and '所选更像她 1 条' in browser.summary.text()
            assert '两边都偏离' not in browser.summary.text() and '对照更像她' not in browser.summary.text()
            browser.direct.click()
            assert len(browser.rows) == 4
            browser.provider.setCurrentIndex(browser.provider.findData('qwen'))
            assert [r.sample for r in browser.rows] == [other]
            browser.provider.setCurrentIndex(0)
            browser.direct.click()
            browser.blind.click()
            assert [r.sample for r in browser.rows] == [saved]
            for i in (1, 2):
                browser.option.setCurrentIndex(i)
                assert not browser.rows and not browser.again.isEnabled() and not browser.notes.toPlainText()
                assert browser.pages.currentIndex() == 1 and browser.start.isVisible() and not browser.show_all.isVisible()
                assert '还没有保存' in browser.empty_title.text()
                plan = browser.plan.toPlainText()
                assert browser.plan.isReadOnly() and (title in plan) == (i == 1)
                assert (content in plan) == (i == 1)
                assert ('平常一次只说一句' in plan) == (i == 2) and sentinel not in plan

                def blank(trial):
                    assert not trial.message.toPlainText() and not trial.worker and not trial.common
                    assert not trial.left.history and not trial.right.history
                    assert trial.right.preview.notes == (candidate if i == 1 else current).notes
                    assert trial.right.preview.habits == (candidate if i == 2 else current).habits

                modal(browser.start, TrialDialog, blank)
            browser.option.setCurrentIndex(3)
            assert browser.option.currentData() == base and not browser.direct.isVisible()
            assert browser.replies[0].toPlainText() == saved.answer and '对照更像她 1 条' in browser.summary.text()
            browser.option.setCurrentIndex(0)
            browser.search.setText('从来没有的字')
            assert not browser.rows and not browser.question.toPlainText()
            assert '筛选' in browser.empty_title.text() and browser.show_all.isVisible()
            browser.show_all.click()
            assert len(browser.rows) == 4 and not browser.direct.isChecked() and not browser.blind.isChecked()
            assert not browser.search.text() and browser.pages.currentIndex() == 0
            browser.direct.click()
            browser.blind.click()

            def again(trial):
                assert trial.message.toPlainText() == saved.question and trial.right.preview == candidate
                assert not trial.left.history and not trial.right.history
                assert not trial.worker and not trial.common
                assert saved.comment not in str(trial.right.preview) and saved.rewrite not in str(trial.right.preview)

            modal(browser.again, TrialDialog, again)
            with patch.object(browser, 'versions', return_value=(current, current)), \
                    patch('app.ui.ai_edition_reviews.TrialDialog') as opened:
                browser.again.click()
                opened.assert_not_called()
                assert '已变化' in browser.status.text()
                browser.reload.click()
                assert not browser.rows and not browser.start.isVisible() and not browser.plan.toPlainText()
                assert '重新打开' in browser.empty_help.text()
            with patch.object(browser.library, 'samples', side_effect=OSError()):
                browser.reload.click()
                assert '无法读取' in browser.empty_help.text() and not browser.start.isVisible()
            browser.reload.click()
            assert [row.sample for row in browser.rows] == [saved] and browser.again.isVisible()
            library.delete_sample(saved)
            browser.again.click()
            assert '已变化' in browser.status.text()
            browser.reload.click()
            assert not browser.rows and not browser.again.isEnabled()
            library.save_sample(saved)

        with patch('app.ai_assistant._open_chat') as service:
            modal(panel.evidence_button, SettingReviewsDialog, check)
            service.assert_not_called()
        for row in (equal, prior, other, legacy):
            library.delete_sample(row)
        return saved

    def edits(panel):
        assert panel.choice.count() == 2
        panel.choice.setCurrentIndex(1)
        assert 'brief' in panel.habits['habits']
        assert '平常一次只说一句' in panel.choice_info.text()
        panel.title.setText(title)
        panel.text.setPlainText(content)
        initial_kind = panel.kind.currentIndex()
        panel.kind.setCurrentIndex(panel.kind.findData('persona'))
        panel.topics.setPlainText('我不太会讲、我不知道从哪说起')
        assert '近义说法' in panel.count.text() and '难以开口' in panel.count.text()
        panel.kind.setCurrentIndex(panel.kind.findData('knowledge'))
        assert '近义说法' not in panel.count.text()
        panel.kind.setCurrentIndex(initial_kind)
        panel.topics.setPlainText('雨' * 121)
        assert not panel.save_button.isEnabled() and '超出字数' in panel.count.text()
        panel.topics.setPlainText('下雨\n雨天')
        assert '近义说法' not in panel.count.text()
        assert not panel.test_button.isEnabled()
        assert not panel.evidence_button.isEnabled()
        panel.save_button.click()
        assert panel.notes[0].keywords() == ('下雨', '雨天')
        assert panel.test_button.isEnabled() and not released_notes()
        with patch('app.ai_growth.MemoryStore', side_effect=AssertionError('notebook accessed')), \
                patch('app.ai_assistant.trial_notes', side_effect=AssertionError('private note accessed')):
            modal(panel.test_button, TrialDialog, compare)
        assert not released_notes()
        saved = inspect_evidence(panel)

        def partial(dialog):
            def selected(browser):
                assert browser.option.count() == 1 and '文稿' in browser.option.currentText()
                assert not browser.rows and not browser.again.isEnabled()
            modal(dialog.evidence_button, SettingReviewsDialog, selected)
            assert not dialog.confirm.isChecked() and not dialog.apply_button.isEnabled()
            dialog.reject()

        modal(panel.writing_button, editor.ReviewDialog, partial)
        assert not released_notes()
        modal(panel.writing_button, editor.ReviewDialog, confirm)
        assert released_notes()[0].text == content
        def final_part(dialog):
            assert not hasattr(dialog, 'overlap_button')
            def selected(browser):
                assert browser.option.count() == 1 and '习惯' in browser.option.currentText()
                assert browser.option.currentData() == saved.candidate_setting and not browser.rows
                assert '只和其他版本' in browser.empty_title.text() and '1 条旧评价' in browser.empty_help.text()
                browser.direct.click()
                assert [r.sample for r in browser.rows] == [saved]
            modal(dialog.evidence_button, SettingReviewsDialog, selected)
            confirm(dialog)

        modal(panel.habit_button, editor.ReviewDialog, final_part)
        assert 'brief' in baseline()['habits']
        assert not panel.writing_button.isEnabled() and not panel.habit_button.isEnabled()
        assert panel.updated
        def released(browser):
            assert browser.option.count() == 1 and browser.option.currentText() == '当前定稿'
            assert not browser.direct.isVisible() and [r.sample for r in browser.rows] == [saved]
            assert browser.replies[0].toPlainText() == saved.alternative
            assert '所选更像她 1 条' in browser.summary.text()
            browser.search.setText('没有这句话')

            def blank(trial):
                assert trial.right is None and not trial.worker and not trial.message.toPlainText()

            modal(browser.start, TrialDialog, blank)
        modal(panel.evidence_button, SettingReviewsDialog, released)
        library.delete_sample(saved)
        current = habits.read_bytes(), knowledge.read_bytes()
        modal(panel.history_button, editor.CheckpointDialog, inspect_history)
        assert panel.habit_button.isEnabled() and 'brief' not in panel.habits['habits']
        assert panel.habits['version'] == baseline()['version'] + 1
        modal(panel.history_button, editor.CheckpointDialog, old_notes)
        assert not panel.notes and panel.writing_button.isEnabled()
        assert (habits.read_bytes(), knowledge.read_bytes()) == current
        assert released_notes()[0].text == content

    def partial_review():
        panel = editor.EditionDialog()
        panel.show()
        published = released_notes()
        chosen = ai_edition.PublicNote('persona', '雨后的玻璃', '她想听听雨停后的声音。', '下雨')
        pending = ai_edition.PublicNote('persona', '暂不采用', '她还数过屋檐落下的水珠。', '下雨')
        draft = (chosen, pending)  # Also proposes removing the published note.
        panel.save_list(draft, 0)
        assert len(panel.changes) == 3 and panel.pick_button.isEnabled()

        def choose(picker):
            assert content in picker.views[0].toPlainText()
            assert '没有此条目' in picker.views[1].toPlainText()
            picker.clear_all.click()
            assert not picker.selection()
            picker.check_all.click()
            assert len(picker.selection()) == 3
            picker.clear_all.click()
            picker.items.setCurrentRow(1)
            assert chosen.text in picker.views[1].toPlainText()
            picker.items.item(1).setCheckState(Qt.Checked)
            assert picker.selection() == {chosen.title}
            picker.use.click()

        def try_selection(dialog):
            assert dialog.left.preview.notes == published
            assert dialog.right.preview.notes == (*published, chosen)
            assert not dialog.inspect.isEnabled()
            dialog.message.setPlainText(question)
            def previews(check):
                assert '前文相同' in check.result.text()
                assert chosen.title in check.views[1].toPlainText() and chosen.title not in check.views[0].toPlainText()
                for v in check.views:
                    assert v.isReadOnly() and title in v.toPlainText()
                    assert pending.title not in v.toPlainText() and sentinel not in v.toPlainText()
            with patch('app.ai_assistant._open_chat', side_effect=AssertionError('sent while previewing')):
                modal(dialog.inspect, TrialInspectionDialog, previews)
            assert not dialog.left.history and not dialog.right.history and not dialog.worker
            assert dialog.message.toPlainText() == question and not dialog.evaluate.isEnabled()
            with patch('app.ai_assistant._open_chat', return_value=reply('我也听到了。')) as api:
                dialog.right.send_button.click()
                assert not dialog.inspect.isEnabled()
                wait(dialog)
                request = str(json.loads(api.call_args.args[0].data))
                assert chosen.text in request and content in request
                assert pending.text not in request and sentinel not in request
            dialog.reset.click()
            for pane, answer in ((dialog.left, '好呀。'), (dialog.right, '嗯。')):
                dialog.message.setPlainText('你开个头吧。')
                with patch('app.ai_assistant._open_chat', return_value=reply(answer)):
                    pane.send_button.click()
                    wait(dialog)
            assert dialog.input_basis() == 'equal' and '无法归因' in dialog.status.text()
            assert dialog.left.last_input == dialog.right.last_input and dialog.evaluate.isEnabled()
            def identical(dlg):
                assert dlg.draft.inputs == 'equal'
                dlg.reject()
            modal(dialog.evaluate, SampleDialog, identical)

        def check_proposal(dialog):
            assert chosen.text not in dialog.views[0].toPlainText()
            text = dialog.views[1].toPlainText()
            assert content in text and chosen.text in text and pending.text not in text
            assert dialog.writing == (*published, chosen)
            with patch('app.ai_growth.MemoryStore', side_effect=AssertionError('personal records')), \
                    patch('app.ai_assistant._open_chat', side_effect=AssertionError('request')):
                dialog.overlap_button.click()
                assert dialog.check_result.isVisible() and not dialog.apply_button.isEnabled()
                assert text == dialog.views[1].toPlainText() and sentinel not in dialog.check_result.text()
            confirm(dialog)

        def simulate(dialog):
            assert dialog.versions == (published, (*published, chosen))
            assert not dialog.check.isEnabled() and not dialog.example.toPlainText()
            dialog.example.setPlainText('我们上次一起看了《雨夜》')
            dialog.question.setPlainText(question)
            dialog.check.click()
            left, right = [v.toPlainText() for v in dialog.views]
            assert chosen.title in right and chosen.title not in left
            for view in dialog.views:
                assert view.isReadOnly() and pending.title not in view.toPlainText()
                assert sentinel not in view.toPlainText() and chosen.text not in view.toPlainText()
            dialog.question.setPlainText('联网搜索下雨')
            assert not any(v.toPlainText() for v in dialog.views)
            dialog.check.click()
            assert '联网查询' in dialog.status.text()
            dialog.kind.setCurrentIndex(1)
            dialog.example.setPlainText('我喜欢吃松饼')
            dialog.question.setPlainText('还记得我喜欢吃什么吗？')
            dialog.check.click()
            assert '两版都能找到' in dialog.status.text()

        modal(panel.pick_button, editor.WritingSelectionDialog, lambda picker: picker.clear_all.click())
        assert panel.picked is None
        def two_changes(picker):
            picker.items.item(0).setCheckState(Qt.Unchecked)
            picker.use.click()
        modal(panel.pick_button, editor.WritingSelectionDialog, two_changes)
        panel.reject()
        panel = editor.EditionDialog()
        panel.show()
        assert panel.picked == {chosen.title, pending.title}
        assert ai_edition.select_writing(panel.initial, panel.notes, panel.picked) == (*published, *draft)
        modal(panel.pick_button, editor.WritingSelectionDialog, choose)
        assert panel.picked == {chosen.title}
        panel.reject()
        panel = editor.EditionDialog()
        panel.show()
        assert panel.picked == {chosen.title}
        with patch('app.ai_growth.MemoryStore', side_effect=AssertionError('personal records')), \
                patch('app.ai_assistant._open_chat', side_effect=AssertionError('network')):
            modal(panel.example_button, MemoryExampleDialog, simulate)
        modal(panel.test_button, TrialDialog, try_selection)
        assert released_notes() == published
        modal(panel.writing_button, editor.ReviewDialog, check_proposal)
        assert released_notes() == (*published, chosen)
        assert not panel.picked and not panel.writing_button.isEnabled() and not panel.example_button.isEnabled()
        assert len(panel.changes) == 2 and panel.notes == draft
        assert pending.text not in knowledge.read_text(encoding='utf-8')
        assert ai_edition.load_writing() == (draft, ai_edition.current_writing()[1])
        panel.reject()
        reopened = editor.EditionDialog()
        assert reopened.notes == draft and reopened.picked == frozenset()
        assert reopened.pick_button.isEnabled() and not reopened.writing_button.isEnabled()
        reopened.reject()

    def blind_reviews():
        draft = ai_edition.PublicNote('persona', '候选的参考标题', '她喜欢靠着窗户听雨。', '下雨')
        trial = TrialDialog(None, ai_edition.Preview(baseline(), (draft,)))
        trial.show()
        versions = trial.comparison
        assert trial.blind.isEnabled() and not trial.masked
        answers = {'candidate': '雨敲在窗上。', 'current': '风吹过来了。'}
        for first, reveal in (('candidate', False), ('current', False), ('candidate', True)):
            other = 'current' if first == 'candidate' else 'candidate'
            with patch('app.ui.ai_trial.choice', return_value=first):
                (trial.reset if trial.blind.isChecked() else trial.blind).click()
            assert trial.comparison == versions and trial.masked and trial.left.title == 'A' and trial.right.title == 'B'
            for pane, version in zip(trial.panes, (first, other)):
                assert not pane.history and not pane.info.isVisible()
                assert not pane.summary.text() and not pane.summary.toolTip()
                if pane is trial.left:
                    trial.message.setPlainText(question)
                else:
                    trial.repeat.click()
                assert not trial.inspect.isEnabled() and trial.message.toPlainText() == question
                with patch('app.ai_assistant._open_chat', return_value=reply(answers[version])) as api:
                    pane.send_button.click()
                    assert not trial.blind.isEnabled() and not trial.unmask.isEnabled()
                    wait(trial)
                    assert api.call_count == 1
                    assert (draft.text in str(json.loads(api.call_args.args[0].data))) == (version == 'candidate')
            assert trial.evaluate.isEnabled() and trial.input_basis() == 'setting'
            modal(trial.evaluate, SampleDialog, lambda panel: panel.reject())
            assert trial.masked and not library.samples()
            if reveal:
                trial.unmask.click()
                assert not trial.masked

            def rating(panel):
                assert panel.answer.toPlainText() == answers[first] and panel.alternative.toPlainText() == answers[other]
                if reveal:
                    assert '候选版' in panel.first_caption.text()
                    panel.rating.setCurrentIndex(panel.rating.findData(first))
                else:
                    assert panel.first_caption.text() == panel.answer.accessibleName() == 'A 的回复'
                    assert panel.other_caption.text() == panel.alternative.accessibleName() == 'B 的回复'
                    assert panel.rating.itemText(0) == 'A 更像她' and panel.rating.itemText(1) == 'B 更像她'
                    panel.rating.setCurrentIndex(0)
                panel.answer.setPlainText('保留的片段')
                panel.submit.click()

            modal(trial.evaluate, SampleDialog, rating)
            saved, = library.samples()
            assert not trial.masked and not trial.evaluate.isEnabled() and trial.left.info.isVisible()
            assert ('候选版' in trial.left.title) == (first == 'candidate')
            assert saved.comparison == versions and saved.kind == first
            assert saved.blind_first == ('' if reveal else first)
            assert saved.answer == ('保留的片段' if first == 'current' else answers['current'])
            assert saved.alternative == ('保留的片段' if first == 'candidate' else answers['candidate'])
            browser = SampleDialog(trial, comparison=versions)
            browser.source.setCurrentIndex(browser.source.findData('same_blind'))
            assert len(browser.rows) == int(not reveal)
            browser.source.setCurrentIndex(browser.source.findData('same_blind_setting'))
            assert len(browser.rows) == int(not reveal)
            if not reveal:
                assert browser.answer.toPlainText() == '保留的片段'
                assert ('候选版' in browser.first_caption.text()) == (first == 'candidate')
                assert browser.rating.currentData() == first
                modal(browser.edit_button, SampleDialog, lambda panel: panel.submit.click())
                assert library.samples() == [saved]
            browser.reject()
            library.delete_sample(saved)
        trial.reset.click()
        trial.blind.click()
        assert trial.left.title == '当前版' and trial.right.preview.notes == (draft,)
        trial.reject()

    def common_context():
        draft = ai_edition.PublicNote('persona', '雨落下来', '她尤其喜欢听雨落在屋檐上。', '下雨')
        candidate = ai_edition.Preview(baseline(), (draft,))
        parent = TrialDialog(None, candidate)
        parent.show()
        parent.blind.click()
        text = ('那天看完电影我还特意坐着等了好久，想听完那段钢琴。'
                '旁边的人收拾东西都要走了，没想到最后还有个彩蛋。')
        ending = '也不知道她等的人最后有没有来。'
        for pane, expand in ((parent.left, False), (parent.right, True)):
            pane.add('电影好看吗？', text + ending, more_room=expand)
            assert pane.history[-1]['content'] == (text + ending if expand else text)
            assert bool(pane.pending) != expand
            assert 'more_room' not in pane.history[-1]
            if not expand:
                pane.more.click()
                wait(parent)
                assert pane.history[-1]['content'] == text + ending and not pane.pending
            pane.clear()
        for pane in parent.panes:
            pane.add('好看吗？', text + ending, one_sentence=True)
            assert len(pane.pending) == 2
        with patch('app.ui.ai_assistant.ChatWorker', side_effect=AssertionError('unexpected chat')):
            parent.message.setPlainText('剩下的一次发完吧')
            parent.send(parent.left)
            assert not parent.message.toPlainText() and not parent.left.pending
            assert parent.left.history[-1]['content'] == text + ending and len(parent.left.history) == 2
            assert len(parent.right.pending) == 2 and ending not in str(parent.right.history)
        for pane in parent.panes:
            pane.clear()
        origin = '耳机放在窗台边。'
        parent.left.add('早上好。', '这么早！')
        parent.left.add('窗台上是什么？', origin)
        parent.right.add('早上好。', '早。还有一句没显示。', one_sentence=True)
        parent.message.setPlainText(question)
        assert parent.right.pending
        old = [json.dumps(p.history, ensure_ascii=False) for p in parent.panes]

        def manual(picker):
            assert picker.source.count() == 2 and picker.source.itemText(1) == '沿用A的对话'
            assert not picker.start.isEnabled() and not picker.pairs
            picker.question.setPlainText('你愿意讲讲《Remember》吗？')
            picker.answer.setPlainText('你想听哪一段？')
            assert picker.start.isEnabled() and len(picker.pairs) == 1
            picker.question.setPlainText('联网搜索松饼怎么做')
            assert not picker.start.isEnabled() and not picker.pairs
            picker.reject()
            assert not picker.sources and not picker.key and not picker.question.toPlainText()
            assert not picker.answer.toPlainText() and not picker.pairs

        def child():
            panel = app.activeModalWidget()
            try:
                assert isinstance(panel, TrialDialog) and panel.context_button is None
                assert panel.masked and not panel.started() and panel.blind.isEnabled()
                assert not panel.unmask.isEnabled() and not panel.evaluate.isEnabled()
                assert panel.message.toPlainText() == question and panel.comparison == parent.comparison
                assert len(panel.common) == 1 and panel.left.history == panel.right.history
                assert panel.left.history[0] is not panel.right.history[0]
                for pane in panel.panes:
                    assert not pane.last_input and not pane.pending and origin in pane.transcript.toPlainText()
                    assert '早上好' not in pane.transcript.toPlainText()
                for pane, text in zip(panel.panes, ('这场雨下了好久啊。', '窗户关上了吗？')):
                    if pane is panel.right:
                        panel.repeat.click()
                    with patch('app.ai_assistant._open_chat', return_value=reply(text)) as api:
                        pane.send_button.click()
                        wait(panel)
                    assert api.call_count == 1
                    outgoing = json.loads(api.call_args.args[0].data)['messages']
                    assert [m['content'] for m in outgoing if m['role'] == 'assistant'] == [origin]
                    assert sentinel not in str(outgoing) and '早上好' not in str(outgoing)
                    assert (draft.text in str(outgoing)) == (pane.preview == candidate)
                assert panel.input_basis() == 'setting' and panel.evaluate.isEnabled()
                modal(panel.evaluate, SampleDialog, lambda dlg: dlg.submit.click())
                item, = library.samples()
                assert item.common_turns == 1 and item.turn == 2 and item.blind_first
                assert origin not in str(item) and '窗台上是什么' not in str(item)
                browser = SampleDialog(panel, comparison=panel.comparison)
                assert '起始共用 1 轮' in browser.status.text()
                for scope in ('common', 'same_common_setting', 'same_blind_setting'):
                    browser.source.setCurrentIndex(browser.source.findData(scope))
                    assert browser.rows == [item]
                browser.reject()
                library.delete_sample(item)
                panel.reset.click()
                assert not panel.started() and panel.masked and not panel.evaluate.isEnabled()
                assert panel.left.history == panel.right.history and len(panel.left.history) == 2
                assert all(not p.last_input and not p.pending for p in panel.panes)
            except Exception as exc:
                failures.append(exc)
            finally:
                if panel:
                    panel.reject()
                    if isinstance(panel, TrialDialog):
                        assert not panel.common and not panel.left.history and not panel.right.history

        def choose(picker):
            picker.source.setCurrentIndex(1)
            assert picker.count.value() == 2 and '早上好' in picker.preview.toPlainText()
            picker.count.setValue(1)
            assert '早上好' not in picker.preview.toPlainText() and origin in picker.preview.toPlainText()
            assert picker.start.isEnabled()
            QTimer.singleShot(0, child)
            picker.start.click()

        with patch('app.ai_assistant._open_chat', side_effect=AssertionError('unexpected automatic request')):
            modal(parent.context_button, TrialContextDialog, manual)
            modal(parent.context_button, TrialContextDialog, choose)
        assert old == [json.dumps(p.history, ensure_ascii=False) for p in parent.panes]
        assert parent.masked and parent.right.pending and parent.message.toPlainText() == question
        parent.reject()

    def write_from_private():
        note = CharacterNote('knowledge', '本机限定标题', '原件上的个人批注。', '私有检索词')
        library.update(None, note)
        secrets = (note.title, note.text, note.topics, note.uid, note.revision(), sentinel)
        public = ai_edition.PublicNote('knowledge', '排练前的准备', '她习惯先把琴弦调准。', '调音')
        drafts = ai_edition.writing_session()
        published = released_notes()

        def close_reference(panel):
            assert panel.reference.isVisible() and panel.reference.isReadOnly()
            assert panel.reference.toPlainText() == note.title + '\n\n' + note.text
            assert panel.current == -1 and not panel.dirty and panel.kind.currentData() == note.kind
            assert not panel.title.text() and not panel.text.toPlainText() and not panel.topics.toPlainText()
            assert not panel.save_button.isEnabled()
            panel.hide_reference.click()
            assert not panel.reference.toPlainText() and panel.items.isVisible()

        def select_new(picker):
            assert not picker.selection()
            picker.items.item(len(picker.changes) - 1).setCheckState(Qt.Checked)
            assert picker.selection() == {public.title}
            picker.use.click()

        def check_trial(dialog):
            dialog.message.setPlainText('你是怎么调音的？')
            with patch('app.ai_assistant._open_chat', return_value=reply('嗯。')) as request:
                dialog.right.send_button.click()
                wait(dialog)
                prompt = str(json.loads(request.call_args.args[0].data))
                assert public.text in prompt and not any(word in prompt for word in secrets)

        def draft(panel):
            assert panel.reference.isVisible()
            panel.title.setText(public.title)
            panel.text.setPlainText(public.text)
            panel.save_button.click()
            assert panel.dirty and panel.reference.isVisible() and ai_edition.writing_session() == drafts
            panel.topics.setPlainText(public.topics)
            panel.save_button.click()
            assert not panel.dirty and panel.items.isVisible() and not panel.reference.toPlainText()
            assert ai_edition.writing_session() == ((*drafts[0], public), *drafts[1:])
            assert released_notes() == published and not panel.updated
            modal(panel.pick_button, editor.WritingSelectionDialog, select_new)
            modal(panel.test_button, TrialDialog, check_trial)
            modal(panel.writing_button, editor.ReviewDialog, confirm)
            assert panel.updated and released_notes() == (*published, public)

        def edit(author):
            author.tabs.setCurrentIndex(1)
            author.refresh(note.uid)
            assert author.current == note
            author.title.setText('尚未保存')
            with patch.object(editor, 'EditionDialog', side_effect=AssertionError('unsaved note')):
                author.write_button.click()
            assert '先保存' in author.notice.text()
            author.refresh(note.uid)
            modal(author.write_button, editor.EditionDialog, close_reference)
            assert ai_edition.writing_session() == drafts and not author.edition_updated
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
                modal(author.write_button, editor.EditionDialog, draft)
            assert author.edition_updated and author.current == note and not author.dirty

        growth = GrowthDialog('off')
        growth.show()
        modal(growth.library, AuthorDialog, edit)
        assert growth.edition_updated and library.notes()[0] == note
        assert not any(word in knowledge.read_text(encoding='utf-8') for word in secrets)
        library.update(note, None)
        reopened = editor.EditionDialog()
        assert not reopened.reference.toPlainText() and public in reopened.notes
        reopened.reject()
        growth.reject()

    def enter(panel):
        assert panel.author
        def browse(samples):
            assert not samples.submit.isVisible() and samples.items.count() == 1
            assert samples.comment.toPlainText() == sentinel
        modal(panel.library, AuthorDialog, lambda author: modal(author.samples, SampleDialog, browse))
        modal(panel.edition, editor.EditionDialog, edits)
        assert panel.edition_updated

    def compare_one(panel):
        assert panel.blind is None and panel.context_button is None
        assert panel.setting_pair == ('', '')
        assert panel.body.toPlainText() == single.text and panel.body.isReadOnly()
        assert not panel.allow_note.isChecked() and not panel.right.send_button.isEnabled()
        panel.message.setPlainText(question)
        def blocked(dialog):
            assert '尚未允许' in dialog.views[1].toPlainText()
        with patch('app.ai_assistant.trial_notes', side_effect=AssertionError('private note read')):
            modal(panel.inspect, TrialInspectionDialog, blocked)
        assert not panel.used_note and not panel.allow_note.isChecked()
        with patch('app.ai_assistant._open_chat') as api:
            panel.send(panel.right)
            assert not api.called and panel.worker is None
        panel.allow_note.click()
        assert panel.right.send_button.isEnabled()
        def allowed(dialog):
            assert '会附上正文' in dialog.views[1].toPlainText()
            assert single.text not in dialog.views[1].toPlainText()
        modal(panel.inspect, TrialInspectionDialog, allowed)
        assert not panel.used_note and not panel.evaluate.isEnabled()
        for value in ('早上好。', question):
            for pane in (panel.left, panel.right):
                panel.message.setPlainText(value)
                with patch('app.ai_assistant._open_chat', return_value=reply('嗯，听到了。')) as api:
                    pane.send_button.click()
                    assert not panel.allow_note.isEnabled()
                    wait(panel)
                    assert api.call_count == 1
                    request = str(json.loads(api.call_args.args[0].data))
                    assert (single.text in request) == (pane is panel.right and value == question)
                    assert single.title not in request and single.uid not in request and sentinel not in request
                    assert panel.allow_note.isEnabled()
            assert panel.evaluate.isEnabled() == (value == question)
            if value != question:
                # An unseen answer using a note must never qualify the previous
                # unrelated pair for evaluation, even after it reached the timer.
                old_inputs = [p.last_input for p in panel.panes]
                old_histories = [list(p.history) for p in panel.panes]
                prior_info, basis = panel.right.info.text(), panel.input_basis()
                marker = '本条提问不带入后续对话'
                assert all(old_inputs) and not panel.used_note and basis
                for stage in ('waiting', 'failure', 'first', 'draft'):
                    draft = '我想先改一下这个问题。'
                    panel.message.setPlainText(question)
                    with patch('app.ai_assistant._open_chat', return_value=reply('这句还没显示。')) as api:
                        if stage == 'failure':
                            api.side_effect = ValueError('synthetic error')
                        panel.right.send_button.click()
                        panel.worker.join(6)
                        assert not panel.worker.is_alive()
                        if stage != 'waiting':
                            panel.collect()
                        if stage in ('draft', 'first'):
                            assert panel.destination is panel.right and panel.right.speech
                            assert not panel.used_note and not panel.evaluate.isEnabled()
                            if stage == 'draft':
                                panel.message.setPlainText(draft)
                        if stage != 'failure':
                            panel.stop.click()
                        assert api.call_count == 1
                    assert old_histories == [p.history for p in panel.panes]
                    assert old_inputs == [p.last_input for p in panel.panes] and panel.input_basis() == basis
                    assert not panel.used_note and not panel.evaluate.isEnabled()
                    assert panel.message.toPlainText() == (draft if stage == 'draft' else question)
                    assert panel.last == value and panel.right.info.text() == prior_info
                    assert marker in panel.right.transcript.toPlainText() and marker not in panel.left.transcript.toPlainText()
                    assert '这句还没显示' not in panel.right.transcript.toPlainText()
                    assert not panel.right.reply_timer.isActive() and not panel.right.speech
        assert '已附这条笔记' in panel.right.info.text() and not panel.left.preview.notes
        # The first visible line commits the metadata even if a later one
        # is stopped. A cancelled retry leaves the rated pair available.
        ready_info = panel.right.info.text()
        previous = panel.right.last_input
        for partial in (False, True):
            follow = '那你刚刚听到了什么？'
            panel.message.setPlainText(follow)
            with patch('app.ai_assistant._open_chat', return_value=reply('咦，你也听见啦？\n我还以为只有小八听见了呢。')) as api:
                panel.right.send_button.click()
                panel.worker.join(5)
                panel.collect()
                assert api.call_count == 1 and panel.right.speech
                assert panel.right.last_input == previous and panel.right.info.text() == ready_info
                assert panel.last == question and not panel.evaluate.isEnabled()
                if partial:
                    panel.right.show_part()
                    assert panel.last == follow and panel.right.last_input != previous and panel.right.speech
                panel.stop.click()
            assert panel.used_note and panel.evaluate.isEnabled() != partial
            if partial:
                assert panel.right.history[-1]['content'].strip() == '咦，你也听见啦？'
                assert '只有小八听见' not in panel.right.transcript.toPlainText()
                assert not panel.message.toPlainText()
            else:
                assert panel.right.last_input == previous and panel.right.info.text() == ready_info
                assert panel.last == question and panel.message.toPlainText() == follow
        panel.allow_note.click()
        assert not panel.left.history and not panel.right.history and not panel.used_note
        assert not panel.right.send_button.isEnabled() and not panel.evaluate.isEnabled()
        panel.allow_note.click()
        panel.message.setPlainText(question)
        library.update(single, None)
        with patch('app.ai_assistant._open_chat') as api:
            panel.right.send_button.click()
            wait(panel)
            assert not api.called and '修改或删除' in panel.status.text() and not panel.right.history
        panel.reject()

    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        root = Path(folder)
        knowledge = root / 'assets/ai/yachiyo_knowledge.json'
        knowledge.parent.mkdir(parents=True)
        knowledge.write_bytes(ai_edition.KNOWLEDGE.read_bytes())
        habits = knowledge.with_name('yachiyo_baseline.json')
        habits.write_bytes(ai_baseline.BASELINE.read_bytes())
        for stub in (patch.dict(os.environ, LOCALAPPDATA=folder), patch.object(config, 'CONFIG_PATH', str(root / 'config.json')),
                     patch('sys._MEIPASS', folder, create=True), patch.object(ai_edition, 'KNOWLEDGE', knowledge),
                     patch.object(ai_baseline, 'BASELINE', habits), patch.object(editor, 'BASELINE', habits)):
            stack.enter_context(stub)
        baseline.cache_clear()
        load_knowledge.cache_clear()
        register()
        store = MemoryStore()
        store.add(proposals_for('我喜欢' + sentinel) + [habit_record('brief')])
        before = store.records()
        draft_baseline(before, ['brief'])
        library = AuthorLibrary()
        library.update(None, CharacterNote('persona', '私人笔记', sentinel, enabled=True))
        # Highlight only the proposed public text, with offsets after a non-BMP character.
        shared = '我小时候总趴在窗台边听楼下卖花的声音'
        topic = '夏天听得到电车驶过河边的声音'
        manual = ai_edition.PublicNote('persona', '窗台', '🌙 她说，' + shared + '。', '雨夜、' + topic)
        published = ai_edition.PublicNote('persona', '夏天', '窗外有蝉鸣。')
        manuscript = (published, manual)
        with patch.object(editor, 'load_dialogue_examples') as index, \
                patch.object(AuthorLibrary, 'notes') as originals, \
                patch.object(editor.ScenarioStore, 'all', return_value=[]) as scenarios:
            originals.return_value = [CharacterNote('persona', '仅供私下核对', sentinel + shared)]
            index.return_value = {'scenes': [{'turns': [{'speaker': '辉夜', 'quote': topic}]}]}
            panel = editor.ReviewDialog(None, '补充文稿', editor._writing((published,)),
                                        editor._writing(manuscript), writing=manuscript)
            panel.show()
            app.processEvents()
            index.assert_not_called()
            originals.assert_not_called()
            scenarios.assert_not_called()
            panel.overlap_button.click()
            scenarios.assert_called_once()
            assert panel.positions.count() == 2 and '私有笔记' in panel.positions.currentText()
            selected = panel.views[1].extraSelections()
            assert selected[0].cursor.selectedText() == shared and not panel.views[0].extraSelections()
            panel.positions.setCurrentIndex(1)
            selected = panel.views[1].extraSelections()
            assert selected[0].cursor.selectedText() == topic and '关键词' in panel.positions.currentText()
            assert sentinel not in panel.check_result.text() + panel.views[1].toPlainText()
            assert not panel.confirm.isChecked() and not panel.apply_button.isEnabled()
            from app.ai_scenarios import Scenario
            originals.return_value = []
            scenarios.return_value = [Scenario('不进入提示的标题', (('示例追问', sentinel + topic),), '后来呢？')]
            index.return_value = {'scenes': [{'turns': [{'speaker': '八千代', 'quote': shared[:7]}]}]}
            panel.overlap_button.click()
            assert panel.positions.count() == 2 and '小说索引' in panel.positions.currentText()
            selected = panel.views[1].extraSelections()
            assert selected[0].cursor.selectedText() == shared[:7]
            panel.positions.setCurrentIndex(1)
            assert '试聊情境回复' in panel.positions.currentText()
            selected = panel.views[1].extraSelections()
            assert selected[0].cursor.selectedText() == topic
            assert sentinel not in panel.positions.currentText() + panel.check_result.text()
            scenarios.return_value = []
            index.return_value = {'scenes': []}
            originals.return_value = []
            panel.overlap_button.click()
            assert not panel.views[1].extraSelections() and '已跳过' in panel.check_result.text()
            originals.side_effect = StoreError('private error')
            panel.overlap_button.click()
            assert '未能核对' in panel.check_result.text() and 'private error' not in panel.check_result.text()
            assert not panel.positions.isVisible() and not panel.apply_button.isEnabled()
            panel.reject()
        assert save_preferences(provider='deepseek', api_key='test-only', persona=sentinel, memory=sentinel, user_name=sentinel)
        single = CharacterNote('persona', '孤立试用的标题', '她喜欢等雨把玻璃打湿。', '下雨、雨天')
        library.update(None, single)
        author = AuthorDialog()
        author.show()
        author.refresh(single.uid)
        modal(author.compare_button, TrialDialog, compare_one)
        author.reject()
        assert store.records() == before and not library.samples()
        blind_reviews()
        common_context()
        assert store.records() == before and not library.samples()
        assert single.text not in knowledge.read_text(encoding='utf-8')
        w = AIAssistantDialog()
        w.show()
        w.history.extend([{'role': 'user', 'content': sentinel}, {'role': 'assistant', 'content': '好。'}])
        app.processEvents()
        for field in ('web_search', 'local_reference'):
            assert latest_pair([w.history[0], dict(w.history[1], **{field: True})]) is None
        retrospective()
        w._feedback_choices()
        review = w.feedback_menu.actions()[0]
        assert '评价上一轮' in review.text() and review.isEnabled()
        modal(review, SampleDialog, lambda panel: panel.reject())
        assert not library.samples()
        modal(review, SampleDialog, evaluate)
        assert len(library.samples()) == 1 and store.records() == before
        modal(w.growth_button, GrowthDialog, enter)
        assert content in w.knowledge.toPlainText()
        assert len(w.history) == 2 and w.history[0]['content'] == sentinel
        assert store.records() == before
        assert sentinel not in knowledge.read_text(encoding='utf-8') + habits.read_text(encoding='utf-8')
        assert library.notes()[0].text == sentinel
        w.close()
        partial_review()
        write_from_private()
        assert store.records() == before
        with patch('sys.frozen', True, create=True):
            w._feedback_choices()
            assert all('评价上一轮' not in action.text() for action in w.feedback_menu.actions())
            release = GrowthDialog('off')
            assert not hasattr(release, 'edition')
            release.reject()
        assert not failures
    print('Edition Qt smoke passed: first contact, separate transcripts, real request isolation, '
          'restart, cancellation, local tools, archived quotes, search, author review and local-only adoption.')


if __name__ == '__main__':
    try:
        main()
    finally:
        sys.excepthook = sys.__excepthook__
