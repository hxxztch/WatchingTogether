"""Exercise local batch preview and the question-only handoff in a temporary author workspace."""
from contextlib import ExitStack
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app import config
from app.ai_author import AuthorLibrary, ConversationSample, archive
from app.ai_baseline import baseline, write_candidate
from app.ai_edition import Preview, PublicNote, checked_base, current_writing, save_writing, writing_changes, writing_session
from app.ai_knowledge import load_knowledge
from app.ai_memory_store import StoreError
from app.ui.ai_edition import EditionDialog
from app.ui.ai_openings import OpeningDialog
from app.ui.ai_trial import TrialDialog
from app.ui.ai_trial_context import TrialContextDialog
from app.ui.ai_tuning import HabitTuningDialog
from app.ui.shell import WARM_STYLE
from tools.yachiyo_studio import register


def main():
    app = QApplication([])
    app.setStyleSheet(WARM_STYLE)
    failures = []
    sys.excepthook = lambda *exc: failures.append(exc[1])

    def modal(button, kind, test):
        def check():
            panel = app.activeModalWidget()
            try:
                assert isinstance(panel, kind)
                test(panel)
            except Exception as exc:
                failures.append(exc)
            finally:
                if panel and panel.isVisible():
                    panel.reject()

        assert button.isEnabled()
        QTimer.singleShot(0, check)
        button.click()
        if failures:
            raise failures[0]

    rain = PublicNote('persona', '听见雨声', '她听得出屋檐落水的节拍。', '下雨')
    extra = PublicNote('knowledge', '暂时没选', '这是另一份未采用的文稿。', '下雨')
    voice = ConversationSample('下雨天最想听哪首歌？', '原回复留在本机。', 'miss', '她又报了作词作曲。', focus='voice')
    other = ConversationSample('你想看哪部电影？', '旧回答。', 'like', focus='interaction')
    context = ConversationSample('那后来呢？', '原回复甲。', 'neither', alternative='原回复乙。', turn=2,
                                 comparison='f' * 64, common_turns=1)
    memory = ConversationSample('上次一起看过哪部？', '一起看过的。', focus='memory')
    common = (('下雨天你想听哪首歌？', '还是听听你怎么说。'),)

    def add_context(panel):
        assert not panel.start.isEnabled() and not panel.source.isVisible()
        panel.question.setPlainText('联网查一下电影')
        panel.answer.setPlainText(common[0][1])
        assert not panel.start.isEnabled()
        panel.question.setPlainText(common[0][0])
        assert panel.start.isEnabled()
        panel.start.click()

    def reuse_context(panel):
        assert panel.question.toPlainText() == common[0][0] and panel.answer.toPlainText() == common[0][1]
        panel.question.setPlainText('我又改了主意。')
        panel.reject()

    def trial_with_context(panel):
        assert panel.common == common and panel.message.toPlainText() == context.question
        assert panel.left.history == panel.right.history and panel.left.history is not panel.right.history
        assert len(panel.left.history) == 2 and panel.left.history[-1]['content'] == common[0][1]
        assert not panel.worker and not panel.evaluate.isEnabled()

    def trial(panel):
        assert not panel.worker and not panel.left.history and not panel.right.history
        assert panel.message.toPlainText() == voice.question and panel.context_button.isEnabled()
        assert panel.left.preview == Preview.current() and 'music/no_credits' in panel.right.preview.habits['habits']
        assert panel.right.preview.notes == (rain,)
        assert not panel.evaluate.isEnabled() and panel.blind.isEnabled()
        assert not panel.transport['api_key'] and '未发送' in panel.status.text()

    def replay_cases(panel):
        panel.common = common
        panel.source.setCurrentIndex(panel.source.findData('lab'))
        assert panel.lesson.isVisible() and panel.lesson.count() >= 8 and not panel.context.isVisible()

        def preview(code):
            panel.lesson.setCurrentIndex(panel.lesson.findData(code))
            with patch('app.config.load', side_effect=AssertionError('provider settings')), \
                    patch.object(AuthorLibrary, 'samples', side_effect=AssertionError('private samples')):
                panel.run.click()
                while panel.timer.isActive():
                    panel.step()
            assert panel.results and not panel.other.isVisible()

        preview('L01')
        assert panel.items.count() == 7 and 'Y07' in panel.detail.text()
        assert '试读要点' in panel.detail.text() and '八千代再听你说' in panel.prompt.toPlainText()
        assert '下雨天' not in panel.prompt.toPlainText()

        def selected(trial):
            assert trial.common == panel.scenarios['Y07'].pairs
            assert trial.message.toPlainText() == panel.scenarios['Y07'].question
            assert '试读要点' not in str(trial.left.history) and not trial.worker
            assert trial.left.history == trial.right.history and trial.scenario is None

        modal(panel.fill, TrialDialog, selected)
        panel.items.setCurrentRow(next(i for i, (q, _) in enumerate(panel.visible_rows) if q.scenario_id == 'Y05'))

        def without_history(trial):
            assert not trial.common and not trial.left.history and not trial.right.history
            assert trial.message.toPlainText() == panel.scenarios['Y05'].question

        modal(panel.fill, TrialDialog, without_history)
        preview('L04')
        panel.items.setCurrentRow(next(i for i, (q, _) in enumerate(panel.visible_rows) if q.scenario_id == 'X02'))
        assert not panel.fill.isEnabled() and not panel.save_case.isEnabled()
        assert '--lesson L04' in panel.prompt.toPlainText() and '第二部简答' not in panel.prompt.toPlainText()
        preview('L05')
        assert '隔离' in panel.detail.text() and '灯光师' not in panel.prompt.toPlainText()
        assert not panel.fill.isEnabled()
        preview('L01')
        with patch('app.ui.ai_openings.lesson_cases', return_value={}), \
                patch('app.ui.ai_openings.TrialDialog', side_effect=AssertionError('stale cases')):
            panel.fill.click()
        assert not panel.results and not panel.fill.isEnabled() and '变化' in panel.status.text()
        assert not library.samples()

    def temporary(panel):
        assert not panel.source.currentData() and not panel.run.isEnabled()
        assert panel.examples.isEnabled() and not panel.fill.isEnabled()
        panel.examples.click()
        assert panel.questions.toPlainText() and not panel.examples.isEnabled()
        panel.questions.setPlainText('\n'.join((voice.question, '今天吃什么？', '帮我创建房间', '那后来呢？')))
        with patch('app.config.load', side_effect=AssertionError('provider settings')), \
                patch.object(AuthorLibrary, 'samples', side_effect=AssertionError('private samples')):
            panel.run.click()
        assert [r.state for _, r in panel.results] == ['changed', 'equal', 'skipped', 'context']
        assert panel.results[0][1].changes == ('文稿', '习惯')
        assert rain.title in panel.views[1].toPlainText() and extra.title not in panel.views[1].toPlainText()
        assert panel.writing.count() == 2 and '1/1' in panel.writing.currentText()
        panel.writing.setCurrentIndex(1)
        assert panel.items.count() == 1 and panel.prompt.toPlainText() == voice.question
        panel.writing.setCurrentIndex(0)
        for name in ('文稿', '习惯'):
            panel.filter.setCurrentIndex(panel.filter.findData(name))
            assert panel.items.count() == 1 and panel.prompt.toPlainText() == voice.question
        panel.filter.setCurrentIndex(panel.filter.findData('skipped'))
        assert panel.items.count() == 1 and not panel.fill.isEnabled() and not panel.prompt.toPlainText()
        panel.filter.setCurrentIndex(panel.filter.findData('context'))
        assert panel.fill.isEnabled() and '共同前文' in panel.detail.text()
        panel.questions.insertPlainText('先改一个字')
        assert not panel.results and not panel.fill.isEnabled() and not panel.items.count()
        panel.questions.setPlainText('普通问题\n' * 16)
        panel.run.click()
        assert panel.timer.isActive() and not panel.items.count()
        panel.run.click()
        assert not panel.timer.isActive() and not panel.results and not panel.pending
        panel.source.setCurrentIndex(1)
        panel.run.click()
        assert not panel.items.count() and '还没有评价' in panel.status.text()

    def saved(panel):
        panel.source.setCurrentIndex(1)
        with patch('app.config.load', side_effect=AssertionError('provider settings')):
            panel.run.click()
        assert panel.items.count() == 4
        assert voice.answer not in str(panel.results) and voice.comment not in str(panel.results)
        panel.rating.setCurrentIndex(panel.rating.findData('like'))
        assert panel.items.count() == 1 and panel.prompt.toPlainText() == other.question
        assert panel.visible_rows[0][1].state == 'equal'
        assert '0/1' in panel.writing.currentText()
        panel.writing.setCurrentIndex(1)
        assert not panel.fill.isEnabled() and '没有用到' in panel.detail.text()
        panel.writing.setCurrentIndex(0)
        panel.rating.setCurrentIndex(0)
        panel.rating.setCurrentIndex(panel.rating.findData('neither'))
        assert panel.visible_rows[0][1].state == 'context'
        with patch('app.config.load', side_effect=AssertionError('provider settings')):
            modal(panel.context, TrialContextDialog, add_context)
            assert not panel.results and panel.common == common
            panel.run.click()
            assert panel.visible_rows[0][1].changes == ('文稿', '习惯')
            modal(panel.context, TrialContextDialog, reuse_context)
            assert panel.common == common and panel.fill.isEnabled()
        modal(panel.fill, TrialDialog, trial_with_context)
        panel.remove_context.click()
        assert not panel.common and not panel.results and not panel.fill.isEnabled()
        panel.rating.setCurrentIndex(0)
        panel.run.click()
        panel.focus.setCurrentIndex(panel.focus.findData('memory'))
        assert not panel.fill.isEnabled() and '核对记忆' in panel.detail.text()
        panel.focus.setCurrentIndex(panel.focus.findData('voice'))
        assert panel.items.count() == 1 and panel.prompt.toPlainText() == voice.question
        modal(panel.fill, TrialDialog, trial)
        assert panel.visible_rows[0][0].uid == voice.uid and panel.focus.currentData() == 'voice'
        library.revise_sample(voice, replace(voice, question='原问题已有改动'))
        with patch('app.ui.ai_openings.TrialDialog', side_effect=AssertionError('stale preview')):
            panel.fill.click()
        assert not panel.results and not panel.fill.isEnabled() and '变化' in panel.status.text()

    def habits(panel):
        assert panel.source.currentData() and not panel.results
        panel.run.click()
        panel.focus.setCurrentIndex(panel.focus.findData('voice'))
        assert panel.visible_rows[0][1].changes == ('习惯',)
        assert not panel.writing.isVisible()
        assert rain.title not in panel.views[1].toPlainText()
        library.delete_sample(voice)
        panel.fill.click()
        assert not panel.fill.isEnabled() and '修改或删除' in panel.status.text()

    def research(panel):
        panel.source.setCurrentIndex(panel.source.findData('research'))
        assert not panel.results and not panel.rating.isVisible() and panel.series.isVisible()
        panel.run.click()
        assert not panel.results and '没有这组' in panel.status.text()
        name = 'app-blind-input.json'
        raw = json.dumps([dict(question=voice.question, A=voice.answer, B=voice.comment)]).encode('utf-8')
        archive(library, io.BytesIO(raw), name, '人格盲评')
        with patch.object(AuthorLibrary, 'samples', side_effect=AssertionError('unrelated reviews')):
            panel.run.click()
            assert panel.prompt.toPlainText() == voice.question and panel.items.count() == 1
            assert voice.answer not in str(panel.results) and voice.comment not in str(panel.results)
            assert not panel.visible_rows[0][0].rating
            modal(panel.fill, TrialDialog, trial)
        archive(library, io.BytesIO(b'[]'), name, '人格盲评')
        with patch('app.ui.ai_openings.TrialDialog', side_effect=AssertionError('stale research source')):
            panel.fill.click()
        assert not panel.results and '变化' in panel.status.text()
        panel.series.setCurrentIndex(panel.series.findData('story'))
        assert not panel.results and not panel.fill.isEnabled()
        assert not library.samples()

    with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
        for change in (patch.dict(os.environ, LOCALAPPDATA=directory),
                       patch.object(config, 'CONFIG_PATH', str(Path(directory) / 'config.json')),
                       patch('app.ai_growth.MemoryStore', side_effect=AssertionError('personal memory')),
                       patch('app.ai_assistant.trial_notes', side_effect=AssertionError('author notes')),
                       patch('app.ai_assistant._open_chat', side_effect=AssertionError('network'))):
            stack.enter_context(change)
        register()
        library = AuthorLibrary()
        current = Preview.current()
        assert checked_base()[0] == current
        changed_file = Path(directory) / 'only-in-test.json'
        for target, contents in (('app.ai_baseline.BASELINE', dict(baseline(), version=900)),
                                 ('app.ai_edition.KNOWLEDGE', dict(load_knowledge(), version=900))):
            changed_file.write_text(json.dumps(contents), encoding='utf-8')
            with patch(target, changed_file):
                try:
                    checked_base()
                except StoreError:
                    pass
                else:
                    raise AssertionError('stale public file was not detected')
        editor = EditionDialog()
        assert not editor.batch_button.isEnabled()
        editor.reject()
        seed = dict(version=baseline()['version'] + 1, habits=baseline()['habits'] + ['music/no_credits'])
        file = write_candidate(seed)
        notes, revision = current_writing()
        assert not notes
        draft = (rain, extra)
        selected = [change.key for change in writing_changes(notes, draft) if change.key == rain.title.casefold()]
        assert len(selected) == 1
        save_writing(draft, revision, selected=selected)
        before = writing_session()
        editor = EditionDialog(candidate=file)
        editor.show()
        modal(editor.batch_button, OpeningDialog, temporary)
        modal(editor.batch_button, OpeningDialog, replay_cases)
        modal(editor.batch_button, OpeningDialog, research)
        for sample in (voice, other, context, memory):
            library.save_sample(sample)
        modal(editor.batch_button, OpeningDialog, saved)
        updated = library.saved_sample(voice.uid)
        library.revise_sample(updated, voice)
        panel = HabitTuningDialog(None, sample=voice, seed=seed)
        panel.show()
        modal(panel.batch, OpeningDialog, habits)
        panel.reject()
        batch = OpeningDialog(None, editor.candidate_preview)
        batch.questions.setPlainText('下雨了。')
        batch.run.click()
        assert batch.fill.isEnabled()
        file.write_text('{}', encoding='utf-8')
        batch.fill.click()
        assert not batch.fill.isEnabled() and not batch.results
        batch.reject()
        assert not batch.questions.toPlainText() and not batch.pending
        editor.reject()
        with patch('sys.frozen', True, create=True):
            try:
                OpeningDialog(None, lambda: current)
            except StoreError:
                pass
            else:
                raise AssertionError('frozen client was able to open author batch')
        assert current == Preview.current() and before == writing_session()
        assert library.samples() == [memory, context, other] and not failures
        assert not list(Path(directory).rglob('yachiyo-memory.db'))
    print('Opening preview Qt smoke passed: private question selection, separate changes, stale rows, no sends.')


if __name__ == '__main__':
    main()
