"""Author-only Qt exercise. Uses only a temporary database and invented examples."""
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
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox

from app import config
from app.ai_archive_replies import STUDY_CATEGORY, study_content
from app.ai_author import AuthorLibrary, ConversationSample, archive
from app.ai_edition import Preview
from app.ai_memory_store import MemoryStore
from app.ui.ai_archive_replies import ArchiveContext, ArchiveRepliesDialog
from app.ui.ai_author import AuthorDialog
from app.ui.ai_openings import OpeningDialog
from app.ui.ai_samples import SampleDialog
from app.ui.ai_trial import TrialDialog
from app.ui.ai_tuning import HabitTuningDialog
from app.ui.ai_voice_contrast import PaceDialog, VoiceContrastDialog
from app.ui.shell import WARM_STYLE
from tools.yachiyo_studio import register


def main():
    app = QApplication([])
    app.setStyleSheet(WARM_STYLE)
    failures = []
    sys.excepthook = lambda *args: failures.append(args[1])

    def expect(kind, callback):
        def run():
            panel = app.activeModalWidget()
            try:
                assert isinstance(panel, kind), (kind, type(panel))
                callback(panel)
            except Exception as exc:
                failures.append(exc)
            finally:
                if panel and panel.isVisible():
                    panel.reject()
        QTimer.singleShot(0, run)

    def modal(button, kind, callback):
        assert button.isEnabled() and not button.isHidden(), button.text()
        expect(kind, callback)
        button.click()
        if failures:
            raise failures[0]

    question = '能给我讲讲《Remember》吗？'
    reply = '那时候我还叫辉夜。你想听哪一段？'
    context = '我昨晚听了一个旧录音。'
    history = [{'role': 'user', 'content': context}, {'role': 'assistant', 'content': '你从哪儿找到的呀？'},
               {'role': 'user', 'content': question}]
    author_text = '试读时写下的个人改法'
    other = '当时的第一句我都记得。'
    note = '她又反问了'

    def save(panel):
        assert panel.question.isReadOnly() and panel.answer.isReadOnly()
        assert panel.question.toPlainText() == question and panel.answer.toPlainText() == reply
        assert panel.rating.currentData() == 'unsure' and panel.focus.currentData() == 'general'
        assert not panel.alternative.isVisible() and not panel.retry_rating.isVisible()
        assert panel.rewrite.toPlainText() == panel.comment.toPlainText() == ''
        panel.copy_reply.click()
        assert panel.rewrite.toPlainText() == reply
        panel.rewrite.setPlainText(author_text)
        panel.rating.setCurrentIndex(panel.rating.findData('miss'))
        panel.focus.setCurrentIndex(panel.focus.findData('voice'))
        panel.comment.setPlainText(note)
        panel.submit.click()
        assert panel.result() == QDialog.Accepted, panel.status.text()

    def edit(panel):
        assert panel.original and panel.original.archive_ref
        assert panel.rating.currentData() == 'miss'
        assert panel.comment.toPlainText() == note and panel.rewrite.toPlainText() == author_text
        panel.rewrite.setPlainText(author_text + '。')
        panel.submit.click()
        assert panel.result() == QDialog.Accepted, panel.status.text()

    def check_context(panel, reveal):
        text = panel.text.toPlainText()
        assert context in text and reply in text and question in text
        assert ('comparison.json' in ' '.join(l.text() for l in panel.findChildren(QLabel))) == reveal

    def check_playback(reader, *, rewrite=False):
        left, right = reader.sides
        assert reader.question.toPlainText() == question and left.text.toPlainText() == reply
        assert left.text.isReadOnly() and right.text.isReadOnly()
        assert right.text.toPlainText() == (author_text + '。' if rewrite else other)
        assert not reader.selected_key and not reader.locate.isEnabled()
        assert reader.source.isHidden()
        labels = ' '.join(label.text() for label in reader.findChildren(QLabel))
        assert 'comparison.json' not in labels and '调整前' not in labels and '调整后' not in labels
        if not rewrite:
            assert '前文不同' in labels and left.title.text() == '说法 A'
        assert '问句收尾' in left.stats.text() and '2 句' in left.stats.text()
        reader.mode.setCurrentIndex(reader.mode.findData('ordinary'))
        assert left.text.toPlainText() == '那时候我还叫辉夜。'
        left.next.click()
        assert left.text.toPlainText() == '你想听哪一段？'
        assert not left.next.isEnabled() and left.back.isEnabled()
        left.back.click()
        assert not left.back.isEnabled()
        reader.mode.setCurrentIndex(reader.mode.findData('sentence'))
        assert left.text.toPlainText() == '那时候我还叫辉夜。'
        reader.mode.setCurrentIndex(0)
        assert left.text.toPlainText() == reply
        reader.habit.setCurrentIndex(reader.habit.findData('no_questions'))
        assert not reader.locate.isEnabled()
        reader.scope.setCurrentIndex(reader.scope.findData('music'))
        assert reader.locate.isEnabled()
        if not rewrite:
            expect(HabitTuningDialog, from_archive)
        reader.locate.click()
        assert reader.selected_key == 'music/no_questions'
        assert not reader.rows and not left.parts and not right.text.toPlainText() and not reader.question.toPlainText()

    def new_questions(panel):
        while panel.pending:
            panel.step()
        assert panel.source.currentData() == '' and not panel.common
        assert len(panel.results) == 8, panel.status.text()
        assert sum(result.state == 'changed' for _, result in panel.results) == 2
        assert sum(result.state == 'equal' for _, result in panel.results) == 6
        assert not any(x in str(panel.results) for x in (question, reply, author_text, note, context))
        panel.filter.setCurrentIndex(panel.filter.findData('changed'))
        panel.items.setCurrentRow(0)
        chosen = panel.visible_rows[0][0].question

        def inspect(panel):
            assert panel.message.toPlainText() == chosen
            assert not panel.left.history and not panel.right.history and not panel.worker
            assert 'music/no_questions' in panel.right.preview.habits['habits']
            assert not any(x in str(panel.right.preview) for x in (question, reply, author_text, note, context))

        modal(panel.fill, TrialDialog, inspect)

    def adjust(panel):
        assert panel.key() == 'music/no_questions' and not panel.draft.changes()
        assert not panel.practice.isEnabled() and not panel.save.isEnabled()
        panel.mode.setCurrentIndex(panel.mode.findData('on'))
        assert panel.practice.isEnabled() and panel.save.isEnabled()
        modal(panel.practice, OpeningDialog, new_questions)
        panel.reset.click()
        assert not panel.practice.isEnabled() and not panel.draft.changes()

    def from_archive(panel):
        assert panel.sample is None and len(panel.archived) == 2 and not panel.suggestions
        adjust(panel)

    def check_tuning(panel):
        assert panel.sample.answer == reply and panel.sample.comment == note
        assert panel.candidate is None and not panel.trial.isEnabled()
        modal(panel.compare_words, VoiceContrastDialog, lambda p: check_playback(p, rewrite=True))
        adjust(panel)

    def check_switching(panel, retry):
        assert panel.source.count() == 2 and panel.source.isVisible()
        assert panel.sides[0].text.toPlainText() == (reply if retry else other)
        panel.habit.setCurrentIndex(panel.habit.findData('natural'))
        panel.scope.setCurrentIndex(panel.scope.findData(''))
        assert panel.locate.isEnabled()
        panel.source.setCurrentIndex(1)
        assert not panel.locate.isEnabled() and not panel.habit.currentData()
        assert panel.sides[1].text.toPlainText() == author_text
        if retry:
            assert '征求评价' in panel.sides[0].stats.text()
            panel.mode.setCurrentIndex(1)
            assert panel.sides[0].text.toPlainText() == other
        else:
            assert panel.sides[0].text.toPlainText() == reply
        panel.reject()

    def organized(panel):
        assert panel.browse and panel.source.currentData() == 'archive'
        assert len(panel.rows) == 1 and '历史试读' in panel.status.text()
        assert panel.scene.isVisible() and panel.scene.text() == '查看出处'
        modal(panel.scene, ArchiveContext, lambda v: check_context(v, True))
        assert panel.habit.findData('no_questions') > 0
        panel.habit.setCurrentIndex(panel.habit.findData('no_questions'))
        modal(panel.follow, HabitTuningDialog, check_tuning)
        panel.habit.setCurrentIndex(0)
        for key in ('chat', 'base', 'trial', 'released', 'retry', 'blind', 'history'):
            panel.source.setCurrentIndex(panel.source.findData(key))
            assert not panel.rows, key
        panel.source.setCurrentIndex(panel.source.findData('archive'))
        assert panel.rows[0].rewrite == author_text + '。'
        panel.reject()

    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp), \
            patch.object(config, 'CONFIG_PATH', str(Path(tmp) / 'config.json')), \
            patch('app.ai_assistant._open_chat', side_effect=AssertionError('unexpected API')) as http, \
            patch('app.ai_assistant.search', side_effect=AssertionError('unexpected search')) as search:
        register()
        original = Preview.current()
        lib = AuthorLibrary()
        empty = ArchiveRepliesDialog(None, lib)
        assert '没有可试读' in empty.notice.text() and not empty.next_unrated.isEnabled()
        assert not empty.contrast.isEnabled()
        assert empty.scope.findData('starter') < 0
        empty.reject()
        rows = [{'history': history, 'answer': reply, 'arm': 'before'},
                {'history': history[-1:], 'answer': other, 'arm': 'after'},
                {'history': history[-1:], 'answer': '我还没唱够呢。'},
                {'history': [dict(role='user', content='只说一句好不好？')], 'answer': '可以啊。'}]
        archive(lib, io.BytesIO(json.dumps(rows).encode()), 'comparison.json', '人物关系评测')
        item = dict(history=history[-1:], id='care', answer='你听了多久？')
        archive(lib, io.BytesIO(json.dumps([item]).encode()), 'source-boundary-check.json', '人物关系评测')
        founder = AuthorDialog()
        founder.show()
        app.processEvents()

        def try_read(reader):
            assert len(reader.visible) == 2 and '5 条回答' in reader.count.text()
            reader.scope.setCurrentIndex(reader.scope.findData('starter'))
            assert reader.visible == [question] and '关心对方' in reader.questions.item(0).text()
            assert '4 条回答' in reader.count.text()
            reader.scope.setCurrentIndex(0)
            reader.query.setText('remember')
            assert reader.visible == [question]
            left, right = reader.panels
            assert left.entry != right.entry and left.pick.isVisible()
            a, b = left.entry, right.entry
            left.pick.setCurrentIndex(right.pick.currentIndex())
            assert left.entry == b and right.entry == a
            reader.feature.setCurrentIndex(reader.feature.findData('handoff'))
            assert '匹配 1 条' in reader.count.text() and '共 4 条' in reader.count.text()
            assert left.answer.toPlainText() == reply and right.entry.sample.answer != reply
            assert left.previous.isVisible() and not right.previous.isVisible()
            assert not left.source.isVisible() and not left.source.text() and not reader.reveal.isChecked()
            reader.choose(1, next(i for i, e in enumerate(reader.groups[question]) if e.sample.answer == other))
            modal(reader.contrast, VoiceContrastDialog, check_playback)
            assert not lib.samples() and not reader.reveal.isChecked()
            modal(left.previous, ArchiveContext, lambda p: check_context(p, False))
            modal(left.rate, SampleDialog, lambda d: d.reject())
            assert not lib.samples()
            reader.reveal.click()
            assert 'comparison.json' in left.source.text() and '调整前' in left.source.text()
            assert '她又问我' in left.source.text()
            reader.reveal.click()
            assert not left.source.text()
            modal(left.rate, SampleDialog, save)
            assert not reader.next_unrated.isEnabled() and '已评 1' in reader.count.text()
            saved, = lib.samples()
            assert saved.archive_ref == left.entry.reference and saved.source == 'archive'
            assert saved.kind == 'miss' and saved.rewrite == author_text and saved.turn == 2
            modal(left.rate, SampleDialog, edit)
            assert len(lib.samples()) == 1
            reader.scope.setCurrentIndex(reader.scope.findData('unread'))
            assert not reader.visible and not left.answer.toPlainText() and not right.isVisible()
            reader.feature.setCurrentIndex(0)
            assert left.entry.reference != saved.archive_ref and reader.next_unrated.isEnabled()
            reader.next_unrated.click()
            assert left.entry.reference != saved.archive_ref
            reader.scope.setCurrentIndex(reader.scope.findData('context'))
            assert left.entry.reference == saved.archive_ref
            reader.query.setText('只说一句')
            assert not reader.visible and not reader.question.toPlainText()
            reader.scope.setCurrentIndex(0)
            assert len(reader.visible) == 1 and left.isVisible() and not right.isVisible()
            assert not reader.contrast.isEnabled()
            def read_single(panel):
                assert panel.source.isHidden() and '位置相同' in panel.info.text()
                assert panel.question.toPlainText() == '只说一句好不好？'
                assert all(s.text.toPlainText() == '可以啊。' and s.text.isReadOnly() for s in panel.sides)
                assert 'comparison.json' not in ' '.join(x.text() for x in panel.findChildren(QLabel))
                panel.reject()
                assert not panel.choices and not panel.question.toPlainText()
                assert all(not s.groups and not s.parts and not s.text.toPlainText() for s in panel.sides)
            modal(left.pace, PaceDialog, read_single)
            assert not reader.reveal.isChecked() and len(lib.samples()) == 1
            reader.query.setText('remember')
            expect(SampleDialog, organized)
            reader.organize.click()
            assert not reader.groups and not reader.starters and not reader.query.text()
            assert not reader.question.toPlainText()

        modal(founder.read_answers, ArchiveRepliesDialog, try_read)
        assert not failures and not founder.memory_question
        candidate = replace(original, habits=dict(original.habits, habits=['brief']))
        compare = OpeningDialog(founder, lambda: candidate, saved=True)
        compare.show()
        compare.run.click()
        assert len(compare.visible_rows) == 1, compare.status.text()
        item, result = compare.visible_rows[0]
        assert result.state == 'context' and item.question == question
        assert reply not in str(item) and author_text not in str(item) and note not in str(item)
        assert '偏离' in compare.items.item(0).text()
        compare.reject()
        again = ArchiveRepliesDialog(founder, lib)
        again.scope.setCurrentIndex(again.scope.findData('rated'))
        assert len(again.visible) == 1 and again.panels[0].entry.sample.answer == reply
        again.reject()
        day = SampleDialog(founder, browse=True)
        day.source.setCurrentIndex(day.source.findData('archive'))
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            day.remove_button.click()
        assert not day.rows and not lib.samples()
        day.reject()
        for retry in (False, True):
            case = ConversationSample(question, reply, rewrite=author_text)
            if retry:
                case = replace(case, retry=other + '这样说自然点了吗？', retry_kind='miss')
            else:
                case = replace(case, comparison='c' * 64, alternative=other, blind_first='candidate', turn=1)
            lib.save_sample(case)
            tune = HabitTuningDialog(founder, sample=case)
            tune.show()
            modal(tune.compare_words, VoiceContrastDialog, lambda p: check_switching(p, retry))
            assert not tune.draft.changes()
            lib.delete_sample(case)
            tune.compare_words.click()
            assert not tune.save.isEnabled() and '评价' in tune.status.text(), tune.status.text()
            tune.reject()
        assert not lib.samples()
        assert len(lib.materials()) == 2 and not lib.notes()
        assert founder.read_studies.isHidden()
        rows = [dict(case=code, repeat=n, history=[dict(history[0], content=topic), *history[1:]],
                     inputs={'A': 'a' * 64, 'B': 'b' * 64}, A=reply, B=other)
                for n in (1, 2) for code, topic in (('Y07', context), ('X28', '我想知道松饼的事。'))]
        archive(lib, io.BytesIO(study_content('P1-demo', rows)), 'P1-demo.json', STUDY_CATEGORY)
        second = AuthorDialog()
        second.show()
        app.processEvents()

        def read_pairs(reader):
            assert reader.studies and reader.scope.currentData() == 'starter'
            assert len(reader.visible) == 2 and len(reader.groups) == 4
            assert '松饼' in reader.questions.item(1).text()
            assert context in reader.question.toPlainText() and question in reader.question.toPlainText()
            assert all(p.source.isHidden() and not p.source.text() for p in reader.panels)
            for choices in reader.groups.values():
                assert len(choices) == 2 and choices[0].context == choices[1].context
                assert choices[0].reference[:-1] == choices[1].reference[:-1]
            reader.scope.setCurrentIndex(reader.scope.findData('all'))
            assert len(reader.visible) == 4
            reader.query.setText('松饼')
            assert len(reader.visible) == 2
            assert '松饼' in reader.question.toPlainText() and context not in reader.question.toPlainText()
            left = next(p for p in reader.panels if p.entry.sample.answer == reply)
            expected = left.entry.reference
            modal(left.rate, SampleDialog, save)
            rated = lib.samples()
            assert len(rated) == 1 and rated[0].archive_ref == expected and rated[0].kind == 'miss'
            assert not reader.reveal.isChecked()
            reader.reveal.click()
            assert all('内部模拟' in p.source.text() for p in reader.panels)
            assert {t for t in ('原版', '候选') if any(t in p.source.text() for p in reader.panels)} == {'原版', '候选'}
            reader.reveal.click()
            assert all(p.source.isHidden() and not p.source.text() for p in reader.panels)
            reader.scope.setCurrentIndex(reader.scope.findData('rated'))
            assert len(reader.visible) == 1
            assert reader.panels[0].entry.reference == expected
            lib.delete_sample(rated[0])

        modal(second.read_studies, ArchiveRepliesDialog, read_pairs)
        more = [dict(row, case='X40') for row in rows if row['case'] == 'X28']
        archive(lib, io.BytesIO(study_content('P1-song', more)), 'P1-song.json', STUDY_CATEGORY)
        batches = ArchiveRepliesDialog(second, lib, studies=True)
        batches.show()
        app.processEvents()
        assert batches.series.currentData() == 'P1-song'
        assert batches.scope.currentData() == 'starter' and len(batches.visible) == 1
        assert all(p.entry.study.case == 'X40' and p.source.isHidden() for p in batches.panels)
        batches.series.setCurrentIndex(batches.series.findData('P1-demo'))
        assert len(batches.visible) == 2
        assert all(p.entry.study.series == 'P1-demo' and p.source.isHidden() for p in batches.panels)
        batches.scope.setCurrentIndex(batches.scope.findData('all'))
        batches.query.setText('X40')
        assert not batches.visible and all(not p.entry for p in batches.panels)
        batches.series.setCurrentIndex(0)
        assert len(batches.visible) == 2
        batches.query.clear()
        assert len(batches.visible) == 6
        batches.reject()
        second.reject()
        assert not lib.samples() and not lib.notes()
        assert not MemoryStore().records() and Preview.current() == original
        http.assert_not_called()
        search.assert_not_called()
        founder.reject()
        assert not failures, failures
    print('Archived replies Qt passed: hidden origins, playback, rewrites, retry, independent ratings, tuning and fresh questions. No API.')


if __name__ == '__main__':
    try:
        main()
    finally:
        sys.excepthook = sys.__excepthook__
