"""Run the evaluation-to-trial loop against an isolated Windows account data directory."""
from contextlib import ExitStack
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from app import ai_baseline, ai_edition, config
from app.ai_author import AuthorLibrary, ConversationSample
from app.ai_baseline import baseline, local_root
from app.ai_edition import Preview, read_candidate
from app.ai_knowledge import load_knowledge
from app.ai_learning import personal_record, proposals_for
from app.ai_memory_store import MemoryStore, StoreError
from app.ui.ai_author import AuthorDialog
from app.ui.ai_edition import EditionDialog
from app.ui.ai_growth import GrowthDialog
from app.ui.ai_memory_preview import HabitExampleDialog, MemoryPreviewDialog
from app.ui.ai_samples import ProviderReviewDialog, SampleDialog
from app.ui.ai_trial import TrialDialog, TrialInspectionDialog
from app.ui.ai_tuning import HabitTuningDialog
from app.ui.shell import WARM_STYLE
from tools.yachiyo_studio import register


def main():
    app = QApplication([])
    app.setStyleSheet(WARM_STYLE)
    failures = []
    sys.excepthook = lambda *exc: failures.append(exc[1])

    def schedule(expected, work):
        def call():
            panel = app.activeModalWidget()
            try:
                assert isinstance(panel, expected), panel
                work(panel)
            except Exception as exc:
                failures.append(exc)
            finally:
                if panel and panel.isVisible():
                    panel.reject()
        QTimer.singleShot(0, call)

    def modal(button, expected, work):
        assert button.isEnabled(), button.text()
        schedule(expected, work)
        button.click()
        if failures:
            raise failures[0]

    voice = ConversationSample('你那首歌唱了几千年，还愿意再唱吗？', '这是不该被自动重用的旧回复。', 'miss',
                               '聊音乐时，她又报了作词作曲。她又替我做决定了。', focus='voice')
    note = ConversationSample('她那天听懂了吗？', '这是另一句旧回复', 'unsure', '还得回去查原作。', focus='persona')
    fact = replace(ConversationSample('最初的演出是哪一次？', '待核对的回复'), focus='knowledge')
    memory = ConversationSample('还记得我喜欢吃什么吗？', '不确定。', comment='旧评价仅供本人回顾。', focus='memory')
    saved = []

    def preview(dialog):
        assert '前文相同' in dialog.result.text()
        left, right = [view.toPlainText() for view in dialog.views]
        assert '少主动报署名' in right and '少主动报署名' not in left
        assert voice.answer not in right and voice.comment not in right

    def trial(dialog):
        assert dialog.left.preview == Preview.current()
        assert dialog.message.toPlainText() == voice.question
        assert not dialog.left.history and not dialog.right.history
        assert not dialog.evaluate.isEnabled()
        assert 'music/no_credits' in dialog.right.preview.habits['habits']
        assert not dialog.right.preview.habits.get('refined')
        assert not dialog.worker
        modal(dialog.inspect, TrialInspectionDialog, preview)
        assert not dialog.worker and dialog.message.toPlainText() == voice.question

    def simulate_current(panel):
        assert not panel.comparing and panel.example.isEnabled() and not panel.check.isEnabled()
        assert not panel.previous.text() and not panel.question.toPlainText() and not panel.feedback.toPlainText()
        panel.example.click()
        left, right = [view.toPlainText() for view in panel.views]
        assert '可以多说几句' in right and '可以多说几句' not in left and not panel.example.isEnabled()
        assert '不同' in panel.result.text()
        panel.question.setPlainText('你喜欢哪首歌？')
        assert not any(view.toPlainText() for view in panel.views)
        panel.check.click()
        assert '优先一次一句' in panel.views[1].toPlainText()
        panel.feedback.setPlainText('你刚才没反问我，这样挺好。')
        panel.check.click()
        assert '待确认' in panel.status.text() and '相同' in panel.result.text()
        assert panel.views[0].toPlainText() == panel.views[1].toPlainText()
        panel.feedback.setPlainText('别总反问我')
        panel.clarification.setText('我刚才说的只限聊歌的时候')
        panel.check.click()
        assert '确认前' in panel.headings[0].text() and '确认后' in panel.headings[1].text()
        assert '聊音乐时' in panel.views[1].toPlainText() and '相同' in panel.result.text()
        panel.question.setPlainText('你喜欢哪部电影？')
        panel.check.click()
        assert '不同' in panel.result.text() and '少用反问' not in panel.views[1].toPlainText()
        panel.clarification.clear()
        assert '反馈前' in panel.headings[0].text() and not any(view.toPlainText() for view in panel.views)
        panel.previous.setText('联网查一部电影')
        assert not any(view.toPlainText() for view in panel.views)
        panel.check.click()
        assert '联网' in panel.status.text() and not any(view.toPlainText() for view in panel.views)

    def simulate_candidate(panel):
        assert panel.comparing and not panel.feedback.toPlainText()
        panel.feedback.setPlainText('我喜欢悬疑片，我不喜欢你说“你挑，我放”')
        panel.question.setPlainText('你喜欢哪首歌？')
        panel.check.click()
        left, right = [view.toPlainText() for view in panel.views]
        assert '少主动报署名' in right and '少主动报署名' not in left
        assert all('反馈前' in t and '反馈后' in t and '加强' in t for t in (left, right))
        assert not any(word in left + right for word in ('我喜欢悬疑片', '你挑', voice.answer, voice.comment))
        panel.clarification.setText('我刚才说的只限聊电影时')
        panel.check.click()
        assert '只写一条' in panel.status.text() and not any(view.toPlainText() for view in panel.views)
        panel.feedback.setPlainText('别总反问我')
        panel.check.click()
        assert all('确认前' in v.toPlainText() and '确认后' in v.toPlainText() for v in panel.views)
        assert '聊电影时' in panel.status.text()
        panel.clarification.clear()
        panel.feedback.setPlainText('我喜欢松饼')
        panel.check.click()
        assert '没找到' in panel.status.text() and not any(view.toPlainText() for view in panel.views)

    def suggestions(panel):
        assert panel.suggest.count() == 2
        assert not panel.save.isEnabled() and not panel.trial.isEnabled()
        assert panel.draft.profile() == baseline()
        modal(panel.simulate, HabitExampleDialog, simulate_current)
        assert panel.draft.profile() == baseline() and not panel.save.isEnabled()
        panel.suggest.setCurrentIndex(panel.suggest.findData('music/no_credits'))
        panel.use.click()
        assert panel.draft.changes() and panel.key() == 'music/no_credits'
        assert not panel.use.isEnabled()
        before = panel.draft.profile()
        modal(panel.simulate, HabitExampleDialog, simulate_candidate)
        assert before == panel.draft.profile() and not panel.candidate
        modal(panel.trial, TrialDialog, trial)
        assert not library.notes()
        panel.reset.click()
        assert not panel.save.isEnabled()
        panel.suggest.setCurrentIndex(panel.suggest.findData('natural'))
        panel.use.click()
        assert '加强' in panel.summary.toPlainText() and not panel.draft.state('natural') == 'on'
        panel.save.click()
        saved.append(panel.candidate)

    def browse(dialog):
        dialog.populate(voice.uid)
        assert dialog.follow.text() == '试调习惯'
        modal(dialog.follow, HabitTuningDialog, suggestions)
        assert '已另存' in dialog.status.text()
        dialog.populate(memory.uid)
        assert dialog.follow.isEnabled() and dialog.follow.text() == '核对记忆'
        dialog.populate(note.uid)
        assert '人物理解' in dialog.follow.text()
        dialog.follow.click()

    def choose_knowledge(dialog):
        dialog.populate(fact.uid)
        assert '角色知识' in dialog.follow.text()
        dialog.follow.click()

    def check_memory(panel):
        assert panel.question.toPlainText() == memory.question and not panel.previous.text()
        assert not panel.matches and not panel.locate.isEnabled()
        panel.check.click()
        assert panel.detail.toPlainText() == taste.text and panel.matches == ((taste.uid, taste.changed),)
        panel.previous.setText('我说过喜欢什么？')
        assert not panel.matches and not panel.detail.toPlainText() and not panel.locate.isEnabled()
        panel.previous.clear()
        panel.check.click()
        panel.locate.click()

    def from_review(dialog):
        def select(panel):
            panel.populate(memory.uid)
            panel.follow.click()
        modal(dialog.samples, SampleDialog, select)
        assert dialog.memory_question == memory.question
        schedule(MemoryPreviewDialog, check_memory)

    def ordinary_memory(panel):
        assert not panel.question.toPlainText() and not panel.check.isEnabled()
        panel.question.setPlainText(memory.question)
        check_memory(panel)

    def revise(panel):
        assert panel.draft.state('natural') == 'refined'
        assert not panel.save.isEnabled()
        panel.scope.setCurrentIndex(panel.scope.findData('film'))
        names = [panel.items.item(i).text() for i in range(panel.items.count())]
        panel.items.setCurrentRow(next(i for i, text in enumerate(names) if '一次只说一句' in text))
        panel.mode.setCurrentIndex(panel.mode.findData('off'))
        assert '多说几句' in panel.hint.toPlainText()
        panel.save.click()
        saved.append(panel.candidate)

    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        root = Path(folder)
        habits = root / 'assets/ai/yachiyo_baseline.json'
        knowledge = root / 'assets/ai/yachiyo_knowledge.json'
        habits.parent.mkdir(parents=True)
        habits.write_bytes(ai_baseline.BASELINE.read_bytes())
        knowledge.write_bytes(ai_edition.KNOWLEDGE.read_bytes())
        initial = habits.read_bytes(), knowledge.read_bytes()
        for change in (patch.dict(os.environ, LOCALAPPDATA=folder), patch('sys._MEIPASS', folder, create=True),
                       patch.object(config, 'CONFIG_PATH', str(root / 'config.json')),
                       patch.object(ai_baseline, 'BASELINE', habits), patch.object(ai_edition, 'KNOWLEDGE', knowledge),
                       patch('app.ai_growth.MemoryStore', side_effect=AssertionError('personal memory accessed'))):
            stack.enter_context(change)
        api = stack.enter_context(patch('app.ai_assistant._open_chat', side_effect=AssertionError('network')))
        baseline.cache_clear()
        load_knowledge.cache_clear()
        register()
        library = AuthorLibrary()
        question = '你更喜欢哪个季节？'
        a = ConversationSample(question, '千问的回复', 'miss', '她又反问了', provider='qwen', rewrite='我的私人改写')
        b = ConversationSample(question, '另一侧回复', 'like', '可以反问了', provider='deepseek')
        c = ConversationSample(question, '自定义回复', 'unsure', provider='custom')
        unknown = ConversationSample(question, '旧记录')
        for row in (unknown, b, c, a):
            library.save_sample(row)
        browser = SampleDialog(None, browse=True)
        browser.show()
        browser.provider_filter.setCurrentIndex(browser.provider_filter.findData('cross'))
        assert browser.rows == [a, c, b] and browser.compare.isVisible()

        def compare(dialog):
            left, right = dialog.views
            assert left.isReadOnly() and right.isReadOnly()
            assert left.toPlainText() == a.answer and right.toPlainText() == c.answer
            assert not dialog.reveal.isChecked() and dialog.question.toPlainText() == question
            dialog.picker.setCurrentIndex(1)
            assert right.toPlainText() == b.answer
            dialog.reveal.click()
            assert a.rewrite in left.toPlainText() and b.comment in right.toPlainText()
            dialog.reveal.click()
            assert left.toPlainText() == a.answer
            library.delete_sample(b)
            dialog.reveal.click()
            assert not left.toPlainText() and not right.toPlainText() and not dialog.question.toPlainText()
            assert '删除' in dialog.notice.text() and not dialog.picker.isEnabled()

        def remove_label(dialog):
            assert dialog.keep_provider.isChecked() and '千问' in dialog.keep_provider.text()
            dialog.keep_provider.click()
            dialog.submit.click()

        modal(browser.compare, ProviderReviewDialog, compare)
        browser.populate()
        browser.rewritten.click()
        assert not browser.rows and not browser.compare.isVisible()
        browser.rewritten.click()
        assert browser.rows == [a, c]
        modal(browser.edit_button, SampleDialog, remove_label)
        assert not browser.rows
        browser.provider_filter.setCurrentIndex(browser.provider_filter.findData(''))
        assert browser.rows == [replace(a, provider=''), unknown]
        browser.provider_filter.setCurrentIndex(browser.provider_filter.findData('custom'))
        assert browser.rows == [c] and not browser.compare.isVisible()
        browser.close()
        for row in library.samples():
            library.delete_sample(row)
        assert not api.called
        for row in (voice, note, fact, memory):
            library.save_sample(row)
        before = library.samples()
        author = AuthorDialog()
        author.show()
        modal(author.samples, SampleDialog, browse)
        assert author.visible_kind == 0 and author.current is None
        assert author.review_context.isVisible() and author.review_context.isReadOnly()
        assert note.question in author.review_context.toPlainText()
        assert note.answer not in author.review_context.toPlainText()
        assert not author.enabled.isChecked() and not author.dirty
        assert not author.title.text() and not author.text.toPlainText() and not author.topics.text()
        assert not author.source.currentData() and not library.notes()
        modal(author.samples, SampleDialog, choose_knowledge)
        assert author.visible_kind == 1 and author.current is None
        assert fact.question in author.review_context.toPlainText()
        assert note.question not in author.review_context.toPlainText()
        author.title.setText('演出核对')
        author.text.setPlainText('仅供本地整理的独立笔记。')
        author.topics.setText('演出')
        author.save_button.click()
        assert not author.review_context.isVisible() and not author.review_context.toPlainText()
        created, = library.notes()
        assert created.kind == 'knowledge' and not created.enabled
        assert fact.question not in str(created) and fact.answer not in str(created)
        author.reject()
        store = MemoryStore(root / 'isolated-records.db')
        taste, event = store.add([personal_record('preference', '我喜欢吃草莓松饼'),
                                  personal_record('event', '我们上次一起看了《雨夜》')])
        recorded = store.records()
        growth = GrowthDialog('auto', store=store)
        growth.show()
        growth.query.setText('雨夜')
        assert growth.selected() == event
        modal(growth.library, AuthorDialog, from_review)
        assert not growth.query.text() and growth.selected() == taste
        assert growth.editor.toPlainText() == taste.text and store.records() == recorded
        growth.reject()
        with patch('sys.frozen', True, create=True):
            growth = GrowthDialog('off', store=store)
            growth.show()
            assert not growth.author
            growth.tabs.setCurrentIndex(1)
            modal(growth.preview_memory, MemoryPreviewDialog, ordinary_memory)
            assert growth.tabs.currentIndex() == 0 and growth.selected() == taste
            growth.editor.setPlainText('本地尚未保存的文字')
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.No) as ask:
                growth.focus_memory((event.uid, event.changed))
                ask.assert_called_once()
                assert growth.selected() == taste and growth.editor.toPlainText() == '本地尚未保存的文字'
            growth.editor.setPlainText(taste.text)
            store.change(taste, 'delete')
            growth.focus_memory((taste.uid, taste.changed))
            assert growth.selected() is None and '移除' in growth.detail.text()
            assert not growth.apply_button.isVisible() and store.records() == [event]
            watched, guess = store.add(proposals_for('我跟你刚刚看完了《夏日》，我不喜欢它的结局'))
            growth.refresh()
            growth.tabs.setCurrentIndex(2)
            assert growth.selected() == guess and '作品名待核对' in growth.detail.text()
            assert '我不喜欢它的结局' in growth.detail.text()
            assert growth.editor.toPlainText() == '我不喜欢《夏日》的结局'
            growth.editor.setPlainText('我不喜欢《夏日》的最后一句台词')
            growth.apply_button.click()
            active = store.records()
            assert watched in active and event in active and guess not in active
            assert any(r.text == '我不喜欢《夏日》的最后一句台词' and r.state == 'active' for r in active)
            growth.reject()
        first = saved[0].read_bytes()
        editor = EditionDialog(candidate=saved[0])
        editor.show()
        assert '加强' in editor.choice_info.text()
        modal(editor.tune_button, HabitTuningDialog, revise)
        assert Path(editor.choice.currentData()) == saved[1] and 'film/brief' in editor.habits['disabled']
        assert not editor.updated and first == saved[0].read_bytes()
        editor.reject()
        assert library.samples() == before
        assert saved[0] != saved[1] and len(list((local_root() / 'author').glob('yachiyo-baseline-v*.json'))) == 2
        for path in saved:
            data = read_candidate(path)
            assert data == json.loads(path.read_bytes())
            assert not any(x in str(data) for x in (voice.uid, voice.question, voice.answer, voice.comment))
        panel = HabitTuningDialog(None, sample=voice)
        panel.use.click()
        library.delete_sample(voice)
        panel.save.click()
        assert not panel.candidate and '修改或删除' in panel.status.text()
        panel.reject()
        assert (habits.read_bytes(), knowledge.read_bytes()) == initial
        assert not ai_edition._draft_path().exists()
        assert not list(root.rglob('yachiyo-memory.db'))
        with patch('sys.frozen', True, create=True):
            try:
                HabitTuningDialog(None)
            except StoreError:
                pass
            else:
                raise AssertionError('editor accessible from released app')
        api.assert_not_called()
        assert not failures, failures
    print('Review tuning Qt smoke passed: optional changes, independent drafts, original question only, no live writes.')


if __name__ == '__main__':
    try:
        main()
    finally:
        sys.excepthook = sys.__excepthook__
