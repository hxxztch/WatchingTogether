"""Offline Qt flow from a review to a scenario, two blind trials and local comparison."""
from contextlib import ExitStack
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from app import config
from app.ai_assistant import save_preferences
from app.ai_author import AuthorLibrary, ConversationSample
from app.ai_edition import Preview
from app.ai_scenarios import MAX_TURNS, ScenarioStore
from app.ai_trial import shared_history
from app.ui.ai_author import AuthorDialog
from app.ui.ai_openings import OpeningDialog
from app.ui.ai_samples import ProviderReviewDialog, SampleDialog
from app.ui.ai_scenarios import ContextExamplesDialog, ScenarioDialog, ScenarioEditor, ScenarioView
from app.ui.ai_trial import TrialDialog
from app.ui.ai_trial_context import TrialContextDialog
from app.ui.shell import WARM_STYLE
from tools.yachiyo_studio import register


def main():
    app = QApplication([])
    app.setStyleSheet(WARM_STYLE)
    errors = []
    sys.excepthook = lambda *exc: errors.append(exc[1])

    def modal(button, kind, work):
        def run():
            panel = app.activeModalWidget()
            try:
                assert isinstance(panel, kind)
                work(panel)
            except Exception as exc:
                errors.append(exc)
            finally:
                if panel and panel.isVisible():
                    with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
                        panel.reject()
        assert button.isEnabled() and not button.isHidden()
        QTimer.singleShot(0, run)
        button.click()
        if errors:
            raise errors[0]

    def send(panel, side, response):
        raw = io.BytesIO(json.dumps({'choices': [{'message': {'content': response}}]}).encode())
        with patch('app.ai_assistant._open_chat', return_value=raw) as api:
            side.send_button.click()
            end = time.monotonic() + 5
            while panel.worker is not None:
                app.processEvents()
                assert time.monotonic() < end
                time.sleep(.01)
            while side.speech:
                side.show_part()
            assert api.call_count == 1, panel.status.text()
            return json.loads(api.call_args.args[0].data)['messages']

    pairs = (('《Remember》最初的旋律是你写的吗？', '最早是彩叶和她爸爸一起写的。'), ('词也是吗？', '我也帮忙填过词呀。'))
    question = '那她是什么时候写的？'
    title = '留在本地的情境名'
    old = ConversationSample(question, '旧回答不要发。', comment='作者评语不要发。', rewrite='私人改写不要发。',
                             retry='重答也不要发。', retry_kind='like')
    secret = '隔离的个人昵称'

    def add_pair(panel):
        assert not panel.start.isEnabled()
        panel.question.setPlainText(pairs[0][0])
        panel.answer.setPlainText(pairs[0][1])
        panel.manual.add.click()
        assert not panel.start.isEnabled()
        panel.question.setPlainText(pairs[1][0])
        panel.answer.setPlainText(pairs[1][1])
        panel.manual.add.click()
        panel.manual.remove.click()
        panel.manual.picker.setCurrentIndex(0)
        assert panel.pairs == pairs and panel.question.toPlainText() == pairs[0][0]
        panel.answer.setPlainText('那次我还问她要不要忘掉。')
        panel.manual.picker.setCurrentIndex(1)
        assert '遗忘' in panel.status.text() and '第 1 轮' in panel.status.text()
        assert not panel.start.isEnabled() and not panel.locate.isHidden()
        assert panel.manual.index == 1 and panel.question.toPlainText() == pairs[1][0]
        panel.locate.click()
        assert panel.manual.index == 0 and panel.focusWidget() == panel.answer
        panel.answer.setPlainText(pairs[0][1])
        assert panel.locate.isHidden() and panel.pairs == pairs
        panel.start.click()
        assert not panel.manual.rows and panel.pairs == pairs

    def save_scenario(panel):
        assert panel.values() == ('', pairs, question)
        panel.save.click()
        assert panel.focusWidget() == panel.title and '情境标题' in panel.status.text()
        panel.title.setText(title)
        panel.question.setPlainText('不想保存，请保密')
        panel.save.click()
        assert panel.focusWidget() == panel.question and '保密' in panel.status.text()
        panel.question.setPlainText(question)
        panel.manual.picker.setCurrentIndex(1)
        panel.manual.question.setPlainText('联网查一下天气')
        panel.manual.picker.setCurrentIndex(0)
        panel.save.click()
        assert not panel.saved and not store.all()
        assert panel.manual.index == 1 and panel.focusWidget() == panel.manual.question
        panel.manual.question.setPlainText(pairs[1][0])
        panel.manual.answer.setPlainText('不要记下来')
        panel.manual.picker.setCurrentIndex(0)
        panel.save.click()
        assert panel.manual.index == 1 and panel.focusWidget() == panel.manual.answer
        assert not panel.saved and not store.all()
        panel.manual.answer.setPlainText(pairs[1][1])
        panel.save.click()
        assert panel.saved and not panel.manual.rows and not panel.initial
        assert panel.saved.pairs == pairs

    def review(dialog):
        assert dialog.draft.scenario_id == item.uid and dialog.draft.blind_first
        assert dialog.draft.common_turns == 2 and dialog.draft.turn == 3
        assert dialog.keep_provider.isChecked()
        dialog.comment.setPlainText('仅本机评价')
        dialog.rewrite.setPlainText('仅本机情境改写')
        dialog.submit.click()
        assert dialog.result() == QDialog.Accepted

    def trial(panel):
        if not panel.masked:
            panel.blind.click()
        assert panel.masked and not panel.started() and not panel.evaluate.isEnabled()
        assert panel.scenario == item and panel.message.toPlainText() == question
        assert panel.left.history == panel.right.history == shared_history(pairs)
        assert all(a is not b for a, b in zip(panel.left.history, panel.right.history))
        assert panel.scenario_button is None and panel.context_button is None
        for side in panel.panes:
            if side is panel.right:
                panel.repeat.click()
            packet = send(panel, side, '是那时候。')
            assert [r['content'] for r in packet if r['role'] == 'assistant'] == [a for _, a in pairs]
            for q, _ in pairs:
                assert q in str(packet)
            assert question in str(packet) and '分别后' in str(packet)
            for private in (title, item.uid, old.answer, old.retry, old.rewrite, old.comment, secret,
                            '仅本机评价', '仅本机情境改写'):
                assert private not in str(packet)
        assert panel.input_basis() == 'setting' and panel.scenario_id() == item.uid
        modal(panel.evaluate, SampleDialog, review)
        assert not panel.masked and not panel.evaluate.isEnabled()
        panel.reset.click()
        assert not panel.started() and panel.masked and panel.message.toPlainText() == question
        panel.message.setPlainText('换个问题。')
        send(panel, panel.left, '好呀。')
        panel.repeat.click()
        send(panel, panel.right, '嗯。')
        assert panel.evaluate.isEnabled() and not panel.scenario_id()
        panel.reject()
        assert not panel.scenario and not panel.common and not panel.left.history and not panel.transport

    def check_provider(panel):
        assert '同一份' in panel.notice.text() and '公开设定也相同' in panel.notice.text()
        assert not panel.reveal.isChecked() and '仅本机评价' not in panel.views[0].toPlainText()
        panel.reveal.click()
        assert '仅本机评价' in panel.views[1].toPlainText()
        panel.reject()

    def view_scenario(panel):
        assert question in panel.view.toPlainText() and pairs[0][0] in panel.view.toPlainText()
        assert old.answer not in panel.view.toPlainText()
        panel.reject()
        assert not panel.view.toPlainText()

    def open_saved(panel):
        panel.find.setText('填过词')
        assert panel.rows == [item] and title not in panel.view.toPlainText()
        assert question in panel.view.toPlainText() and old.answer not in panel.view.toPlainText()
        panel.use.click()
        assert panel.selected == item and not panel.key and not panel.rows

    def example_trial(panel):
        assert not panel.started() and panel.scenario is None and not panel.scenario_id()
        assert panel.left.history == panel.right.history == shared_history(example.pairs)
        assert panel.message.toPlainText() == example.question and '尚未发送' in panel.status.text()
        packet = send(panel, panel.left, '嗯，记得。')
        assert example.pairs[0][0] in str(packet)
        for value in (example.title, example.uid, old.answer, old.comment, old.rewrite, pairs[0][0], secret):
            assert value not in str(packet)

    def duplicate_example(panel):
        assert not panel.original and panel.values() == panel.initial == (example.title, example.pairs, example.question)
        panel.title.setText('我另存的一题')
        panel.save.click()
        assert panel.saved and panel.saved.uid != example.uid and panel.saved.pairs == example.pairs

    with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
        for change in (patch.dict(os.environ, LOCALAPPDATA=directory),
                       patch.object(config, 'CONFIG_PATH', str(Path(directory) / 'config.json')),
                       patch('app.ai_growth.MemoryStore', side_effect=AssertionError('personal memory')),
                       patch('app.ai_assistant.trial_notes', side_effect=AssertionError('author notes')),
                       patch('app.ai_assistant._open_chat', side_effect=AssertionError('unexpected send'))):
            stack.enter_context(change)
        register()
        library = AuthorLibrary()
        store = ScenarioStore(library)
        library.save_sample(old)
        assert save_preferences(provider='deepseek', api_key='test-only', persona=secret, memory=secret, user_name=secret)
        candidate = Preview({'version': 2, 'habits': ['natural', 'own_opinion', 'music/no_credits']}, ())
        batch = OpeningDialog(None, lambda: candidate, saved=True)
        batch.show()
        batch.run.click()
        assert batch.visible_rows[0][1].state == 'context'
        modal(batch.context, TrialContextDialog, add_pair)
        batch.run.click()
        assert batch.visible_rows[0][1].state == 'changed'
        modal(batch.save_case, ScenarioEditor, save_scenario)
        item, = store.all()
        batch.source.setCurrentIndex(batch.source.findData('contexts'))
        assert batch.context.isHidden() and batch.remove_context.isHidden() and not batch.manage.isVisible()
        with patch.object(ScenarioStore, 'all', side_effect=AssertionError('read private cases')), \
                patch.object(AuthorLibrary, 'samples', side_effect=AssertionError('read reviews')):
            batch.run.click()
            batch.run.click()
            assert not batch.results and not batch.timer.isActive()
            batch.run.click()
            while batch.timer.isActive():
                batch.step()
            assert len(batch.visible_rows) == 16 and batch.other.isEnabled()
            assert '彩叶' in batch.prompt.toPlainText() and '朋友寄了封信' not in batch.prompt.toPlainText()
            batch.other.click()
            assert batch.items.currentRow() == 1
            assert '朋友寄了封信' in batch.prompt.toPlainText() and '彩叶' not in batch.prompt.toPlainText()
            assert 'Remember' not in batch.views[0].toPlainText()
            example = batch.scenarios[batch.visible_rows[1][0].scenario_id]
            assert batch.fill.isEnabled() and batch.save_case.isVisible()
            modal(batch.fill, TrialDialog, example_trial)
            modal(batch.save_case, ScenarioEditor, duplicate_example)
            batch.other.click()
            assert batch.items.currentRow() == 0 and 'Remember' in batch.views[0].toPlainText()
            batch.filter.setCurrentIndex(batch.filter.findData('changed'))
            assert not batch.other.isEnabled()
            batch.filter.setCurrentIndex(0)
            assert batch.other.isEnabled()
        copied, original = store.all()
        assert original == item and copied.title == '我另存的一题'
        store.remove(copied)
        assert batch.common == pairs
        another = store.save(replace(item, title='读信', pairs=(('收到朋友的信了。', '手写的吗？'),)))
        batch.source.setCurrentIndex(batch.source.findData('scenarios'))
        assert batch.other.isHidden() and not batch.scenarios
        batch.run.click()
        assert [report.state for _, report in batch.visible_rows] == ['equal', 'changed']
        assert '朋友的信' in batch.prompt.toPlainText() and title not in batch.prompt.toPlainText()
        assert batch.context.isHidden() and batch.save_case.isHidden()
        batch.items.setCurrentRow(1)
        assert '彩叶' in batch.prompt.toPlainText() and '朋友的信' not in batch.prompt.toPlainText()
        modal(batch.fill, TrialDialog, trial)
        assert save_preferences(provider='qwen', api_key='test-only', persona=secret, memory=secret, user_name=secret)
        outer = TrialDialog(None, candidate)
        outer.show()
        outer.blind.click()
        outer.message.setPlainText('保留没有发送的内容')
        original = TrialDialog.exec

        def enter(panel):
            def run():
                try:
                    trial(panel)
                except Exception as exc:
                    errors.append(exc)
                finally:
                    if panel.isVisible():
                        panel.reject()

            QTimer.singleShot(0, run)
            return original(panel)

        with patch.object(TrialDialog, 'exec', enter):
            modal(outer.scenario_button, ScenarioDialog, open_saved)
        assert outer.masked and not outer.started() and outer.message.toPlainText() == '保留没有发送的内容'
        outer.reject()
        second, first, unchanged = library.samples()
        assert unchanged == old and (first.provider, second.provider) == ('deepseek', 'qwen')
        assert first.scenario_id == second.scenario_id == item.uid
        assert all(text not in str(first) for p in pairs for text in p)
        browser = SampleDialog(None, browse=True)
        browser.show()
        browser.source.setCurrentIndex(browser.source.findData('scenario'))
        browser.provider_filter.setCurrentIndex(browser.provider_filter.findData('cross'))
        assert browser.rows == [second, first]
        modal(browser.scene, ScenarioView, view_scenario)
        modal(browser.compare, ProviderReviewDialog, check_provider)
        browser.reject()
        changed = SampleDialog(None, draft=second, editing=True)
        changed.question.setPlainText('修改后的问题')
        changed.submit.click()
        assert not library.saved_sample(second.uid).scenario_id

        # No silent reuse of deleted/edited shared turns from a stale preview or transport.
        stale = TrialDialog(None, candidate, scenario=item)
        stale.show()
        store.remove(item)
        stale.left.send_button.click()
        assert not stale.worker and '修改或删除' in stale.status.text()
        stale.reject()
        batch.fill.click()
        assert not batch.results and '修改或删除' in batch.status.text()
        batch.reject()
        assert not batch.scenarios and not batch.common
        with patch('app.ui.ai_trial.profile', return_value={'api_key': '朋友的信'}):
            try:
                TrialDialog(None, candidate, scenario=another)
            except ValueError:
                pass
            else:
                raise AssertionError('key in shared context was not checked')

        def manage(panel):
            assert panel.rows == [another] and panel.use.isHidden()
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
                panel.remove.click()
            assert not panel.rows and not store.all()

            def preview(dialog):
                assert dialog.question.count() == 8
                left, right = dialog.columns
                assert left[2].toPlainText().startswith('相关资料　Remember')
                assert right[2].toPlainText().startswith('相关资料　沿用基础设定')
                assert not dialog.prev.isEnabled() and dialog.next_group.isEnabled()
                for i in range(dialog.question.count()):
                    if i:
                        dialog.next_group.click()
                    assert dialog.question.currentIndex() == i
                    assert '有差异' in dialog.status.text()
                    for _, history, info, _ in dialog.columns:
                        assert dialog.question.currentText() in history.toPlainText()
                        assert old.answer not in history.toPlainText() and secret not in info.toPlainText()
                        assert not history.verticalScrollBar().value() and not info.verticalScrollBar().value()
                assert not dialog.next_group.isEnabled()
                dialog.prev.click()
                assert dialog.question.currentIndex() == 6
                dialog.question.setCurrentIndex(2)
                assert all(col[2].toPlainText().startswith('日常反应') for col in dialog.columns)
                dialog.reject()

            with patch.object(config, 'load', side_effect=AssertionError('read account')):
                modal(panel.examples, ContextExamplesDialog, preview)
            assert not store.all()

            def save_template():
                dialog = app.activeModalWidget()
                if not isinstance(dialog, ScenarioEditor):
                    errors.append(AssertionError('expected a new scenario'))
                    if dialog:
                        dialog.reject()
                    return
                try:
                    assert not dialog.original and dialog.values() == dialog.initial
                    assert dialog.question.toPlainText() == question
                    assert '朋友寄了封信' in dialog.manual.question.toPlainText()
                    dialog.save.click()
                except Exception as exc:
                    errors.append(exc)
                    dialog.reject()

            def select_second(dialog):
                QTimer.singleShot(0, save_template)
                dialog.columns[1][3].click()

            modal(panel.examples, ContextExamplesDialog, select_second)
            one, = store.all()
            assert panel.current() == one and one.title.startswith('1B')
            store.remove(one)
            panel.reject()

        author = AuthorDialog()
        author.show()
        modal(author.scenarios, ScenarioDialog, manage)
        author.reject()
        editor = ScenarioEditor(None, library)
        for _ in range(MAX_TURNS + 2):
            editor.manual.add.click()
        assert len(editor.manual.rows) == MAX_TURNS and not editor.manual.add.isEnabled()
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            editor.reject()
        assert not editor.manual.rows and not store.all()
        if errors:
            raise errors[0]
    print('Author scenario Qt smoke passed: manual context, encrypted save, explicit sends, blind reviews, '
          'two provider profiles, stale removal and isolated prompts.')


if __name__ == '__main__':
    try:
        main()
    finally:
        sys.excepthook = sys.__excepthook__
