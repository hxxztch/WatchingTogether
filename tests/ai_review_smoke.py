"""Offline transcript, author annotations and local comparison in a disposable Windows account folder."""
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

from PySide6.QtCore import QPoint, QTimer, Qt
from PySide6.QtWidgets import QApplication, QMessageBox
from app import config
from app.ai_author import AuthorLibrary, ConversationSample
from app.ai_baseline import baseline
from app.ai_edition import Preview, base_signature
from app.ai_memory_store import MemoryStore
from app.ai_trial import Opening, inspect_opening
from app.ui.ai_assistant import AIAssistantDialog
from app.ui.ai_openings import OpeningDialog
from app.ui.ai_replay import BlindQuestionDialog, RewriteDialog
from app.ui.ai_samples import ProviderReviewDialog, SampleDialog
from app.ui.ai_trial import TrialDialog
from app.ui.ai_tuning import HabitTuningDialog
from app.ui.ai_voice_contrast import PaceDialog
from app.ui.shell import WARM_STYLE
from tools.yachiyo_studio import register


def main():
    app = QApplication([])
    app.setStyleSheet(WARM_STYLE)
    failures = []
    def report(*exc):
        failures.append(exc[1])
        sys.__excepthook__(*exc)
    sys.excepthook = report

    def modal(action, check, expected=SampleDialog):
        def opened():
            panel = app.activeModalWidget()
            try:
                assert isinstance(panel, expected), type(panel)
                check(panel)
            except BaseException as exc:
                failures.append(exc)
            finally:
                if panel and panel.isVisible():
                    panel.reject()
        QTimer.singleShot(0, opened)
        (action.trigger if hasattr(action, 'trigger') else action.click)()
        if failures:
            raise failures[0]

    def actions(needle, label='像她'):
        app.processEvents()
        text = w.transcript
        cursor = text.document().find(needle)
        assert not cursor.isNull(), needle
        position = text.cursorRect(cursor).center() - QPoint(6, 0)
        menu = w._transcript_menu(position)
        menus.append(menu)
        return [a for a in menu.actions() if label in a.text()]

    def answer(question, result):
        w._add_user_message(question)
        w._answer(result)
        w._reveal_all()

    menus = []
    with ExitStack() as stack:
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=str(tmp)))
        stack.enter_context(patch.object(config, 'CONFIG_PATH', str(tmp / 'config.json')))
        for name in ('app.ai_assistant._open_chat', 'app.ai_assistant.search', 'app.ai_memory_store.MemoryStore.add'):
            stack.enter_context(patch(name, side_effect=AssertionError(name)))
        w = AIAssistantDialog()
        w.show()
        assert w.transcript.contextMenuPolicy() != Qt.CustomContextMenu
        answer('今天怎么样？', '我挺开心。')
        assert not actions('我挺开心')
        answer('你能换个说法吗', '今天很高兴。')
        assert not actions('今天很高兴', '对照纠正前后')
        for menu in menus:
            menu.deleteLater()
        menus.clear()
        w.close()
        w.deleteLater()
        register()
        lib = AuthorLibrary()
        w = AIAssistantDialog()
        w.show()
        app.processEvents()
        assert w.transcript.contextMenuPolicy() == Qt.CustomContextMenu
        question = '今晚有两部片子，你自己想看哪个？'
        original = '我都行呀。你更喜欢哪一部？'
        rewrite = '选海边那部。我连那架旧钢琴都想再听一遍。'
        w._add_user_message(question)
        w._answer(original)
        w._show_part()
        assert w.pending_parts and not actions('我都行')
        w._reveal_all()
        answer('以后别总问回来了。', '嗯。')
        assert not actions('今晚有两部') and not actions('以后别总')
        assert len(actions('我都行')) == len(actions('你更喜欢')) == 2
        text = w.transcript
        y = text.cursorRect(text.document().find('我都行')).center().y()
        for x in (2, text.viewport().width() - 10):
            assert text.turn_at(QPoint(x, y)) is None
        empty = w._transcript_menu(QPoint(20, w.transcript.viewport().height() - 4))
        assert not any('像她' in item.text() for item in empty.actions())
        empty.deleteLater()
        before = [dict(m) for m in w.history]

        def positive(panel):
            assert panel.rating.currentData() == 'like' and panel.answer.toPlainText() == original
            assert panel.question.toPlainText() == question
            panel.rewrite.setPlainText('未保存。')
            panel.reject()
            assert not panel.rewrite.toPlainText()

        modal(actions('我都行')[0], positive)
        assert not lib.samples()

        def revise(panel):
            assert panel.rating.currentData() == 'miss'
            assert '第 1 轮' in panel.windowTitle() and not panel.turn_picker.isVisible()
            assert panel.answer.toPlainText() == original and not panel.rewrite.toPlainText()
            assert not panel.comment.toPlainText()
            panel.copy_reply.click()
            assert panel.rewrite.toPlainText() == original
            panel.rewrite.setPlainText('密码')
            panel.submit.click()
            assert panel.status.text() and not lib.samples()
            panel.rewrite.setPlainText(rewrite)
            assert not panel.copy_reply.isEnabled() and panel.answer.toPlainText() == original
            panel.comment.setPlainText('她又反问了')
            panel.submit.click()
            assert not panel.rewrite.toPlainText()

        modal(actions('你更喜欢')[1], revise)
        saved, = lib.samples()
        assert (saved.question, saved.answer, saved.rewrite, saved.kind) == (question, original, rewrite, 'miss')
        assert w.history == before and rewrite not in w.transcript.toPlainText()
        assert not MemoryStore().records() and not lib.notes()
        assert rewrite.encode() not in lib.path.read_bytes()

        extra = ConversationSample('其他问题', '另一条回答')
        lib.save_sample(extra)
        panel = SampleDialog(w, browse=True)
        panel.show()
        app.processEvents()
        assert len(panel.rows) == 2
        panel.rewritten.click()
        assert panel.rows == [saved] and panel.rewrite.toPlainText() == rewrite
        panel.find.setText('旧钢琴')
        assert panel.rows == [saved]
        panel.find.setText('其他问题')
        assert not panel.rows and not panel.rewrite.toPlainText()
        panel.rewritten.click()
        assert panel.rows == [extra] and not panel.rewrite.isVisible()
        panel.reject()

        # Optional, read-only screening keeps a matching answer and its cross-provider peer.
        clue = '能给我讲讲《Remember》吗？'
        match = ConversationSample(clue, '谢谢你喜欢它。你想听哪段？', provider='qwen')
        peer = ConversationSample(clue, '我还想把它唱给彩叶听。', provider='deepseek')
        other = ConversationSample('我刚听完第一首。', '谢谢你喜欢它呀！', provider='qwen')
        sides = ConversationSample(clue, '我当时就想见她。', alternative='长' * 121,
                                   comparison='1' * 64, turn=1, blind_first='candidate')
        multi = ConversationSample('你猜它去哪儿了？', '我昨天傍晚路过书店时好像看见它趴在窗台上。' * 3)
        for row in (match, peer, other, sides, multi):
            lib.save_sample(row)
        prior = lib.samples()
        panel = SampleDialog(w, browse=True)
        panel.show()
        app.processEvents()
        panel.feature.setCurrentIndex(panel.feature.findData('opening'))
        assert panel.rows == [other, match]
        panel.feature.setCurrentIndex(panel.feature.findData('long'))
        assert panel.rows == [sides] and '候选版 121 字' in panel.status.text()
        assert '候选版' in panel.first_caption.text() and panel.answer.toPlainText() == '长' * 121
        panel.feature.setCurrentIndex(panel.feature.findData('several'))
        assert panel.rows == [multi] and f'这条回复 {len(multi.answer)} 字' in panel.status.text()
        def read_groups(reader):
            one, normal, expanded = reader.sides
            assert [len(s.groups) for s in reader.sides] == [3, 2, 1]
            assert [len(s.groups[0]) for s in reader.sides] == [1, 2, 3]
            assert all(''.join(x for g in s.groups for x in g) == multi.answer for s in reader.sides)
            normal.next.click()
            assert normal.position == 1 and one.position == expanded.position == 0
            assert not normal.next.isEnabled() and expanded.back.isHidden()
            assert '1 条消息' in normal.stats.text() and '3 条消息' in expanded.stats.text()
            normal.back.click()
            reader.reject()
            assert not any(s.parts or s.groups or s.text.toPlainText() for s in reader.sides)
        modal(panel.pace, read_groups, PaceDialog)
        assert lib.samples() == prior
        panel.feature.setCurrentIndex(panel.feature.findData('handoff'))
        assert panel.rows == [match]
        panel.provider_filter.setCurrentIndex(panel.provider_filter.findData('cross'))
        assert panel.rows == [peer, match] and panel.compare.isVisible()
        assert '同题对照' in panel.status.text() and '1 条线索' in panel.summary.text()
        panel.items.setCurrentRow(1)
        assert '请她讲' in panel.status.text() and '匹配' in panel.items.currentItem().text()
        panel.feature.setCurrentIndex(panel.feature.findData('credits'))
        assert not panel.rows and not panel.answer.toPlainText() and '当前范围' in panel.status.text()
        assert not panel.edit_button.isEnabled() and not panel.remove_button.isEnabled()
        assert lib.samples() == prior and not lib.notes() and not MemoryStore().records()
        lib.delete_sample(other)
        panel.populate()
        panel.provider_filter.setCurrentIndex(0)
        panel.feature.setCurrentIndex(panel.feature.findData('opening'))
        assert not panel.rows
        panel.reject()
        for row in (match, peer, sides, multi):
            lib.delete_sample(row)

        # The dialogue index is consulted only when this filter is selected.
        words = '我们可以去那条以前从没走过的巷子看看'
        example = ConversationSample('我该选什么？', '（歪头）你挑，我放。', alternative=words,
                                     comparison='3' * 64, turn=1)
        lib.save_sample(example)
        prior = lib.samples()
        with patch('app.ui.ai_samples.load_dialogue_examples') as lookup:
            lookup.return_value = {'scenes': [{'turns': [{'speaker': '八千代', 'quote': words}]}]}
            panel = SampleDialog(w, browse=True)
            panel.show()
            app.processEvents()
            for feature in ('gesture', 'pairing'):
                panel.feature.setCurrentIndex(panel.feature.findData(feature))
                assert panel.rows == [example] and '当前版' in panel.status.text()
            lookup.assert_not_called()
            panel.feature.setCurrentIndex(panel.feature.findData('dialogue'))
            assert panel.rows == [example] and '候选版' in panel.status.text() and '12 字' in panel.summary.text()
            panel.find.setText('我该选')
            lookup.assert_called_once_with()
            assert words not in panel.status.text() + panel.summary.text()
            panel.feature.setCurrentIndex(0)
            lookup.return_value = {'scenes': []}
            panel.feature.setCurrentIndex(panel.feature.findData('dialogue'))
            assert not panel.rows and '没有可核对' in panel.status.text()
            assert not panel.answer.toPlainText() and not panel.remove_button.isEnabled()
            panel.reject()
        assert lib.samples() == prior and not lib.notes() and not MemoryStore().records()
        lib.delete_sample(example)

        allow = ConversationSample(question, '喜欢海。', 'like', '可以反问了。')
        scoped = ConversationSample('你喜欢什么样的电影？', '你喜欢什么？', 'miss',
                                    '聊电影时别总反问我', focus='interaction')
        group = ConversationSample('你先说。', '你呢？', 'neither', '她太啰嗦了。她又反问了。',
                                    comparison='a' * 64, turn=1, alternative='你怎么看？')
        for row in (allow, scoped, group):
            lib.save_sample(row)
        panel = SampleDialog(w, browse=True)
        panel.show()
        app.processEvents()
        assert panel.habit.count() == 4
        panel.habit.setCurrentIndex(panel.habit.findData('no_questions'))
        assert panel.rows == [group, allow, saved] and '有分歧' in panel.habit.currentText()
        assert '2 个问题' in panel.summary.text() and '可以放宽 1' in panel.summary.text()
        assert '试聊' in panel.items.item(0).text() and '可以放宽' in panel.items.item(1).text()

        def grouped_preview(preview):
            assert preview.source.currentData() == 'group' and not preview.results
            assert '已选 3 条评价' in preview.caption.text()
            with patch.object(AuthorLibrary, 'samples', side_effect=AssertionError('unselected reviews')):
                preview.run.click()
                assert [q.question for q, _ in preview.results] == [group.question, question]
                assert all(not q.uid and not q.rating for q, _ in preview.results)
                assert all(x not in str(preview.results) for x in (
                    original, rewrite, group.comment, allow.comment, extra.question, scoped.question))
                assert not preview.rating.isVisible() and preview.fill.isEnabled()
                preview.items.setCurrentRow(1)
                def loaded(child):
                    assert child.message.toPlainText() == question and not child.worker
                    assert not child.left.history and not child.right.history
                modal(preview.fill, loaded, TrialDialog)
                changed = replace(allow, comment='别总反问我')
                lib.revise_sample(allow, changed)
                with patch.object(TrialDialog, 'exec', side_effect=AssertionError('stale group')):
                    preview.fill.click()
                assert not preview.results and '改动' in preview.status.text()
                lib.revise_sample(changed, allow)
            preview.reject()

        def from_group(editor):
            assert editor.sample == group and editor.key() == 'no_questions'
            assert editor.suggestions == {'no_questions': 'on'} and not editor.draft.changes()
            editor.use.click()
            assert editor.draft.effective('no_questions') == 'on' and editor.draft.effective('brief') == 'off'
            modal(editor.batch, grouped_preview, OpeningDialog)
            editor.reject()

        modal(panel.follow, from_group, HabitTuningDialog)
        assert '有分歧' in panel.habit.currentText()
        panel.source.setCurrentIndex(panel.source.findData('chat'))
        assert panel.rows == [allow, saved] and '1 个问题' in panel.summary.text()

        def already_off(editor):
            assert editor.key() == 'no_questions' and not editor.suggestions
            assert not editor.candidate and not editor.draft.changes()

        modal(panel.follow, already_off, HabitTuningDialog)
        panel.rewritten.click()
        assert panel.rows == [saved] and '有分歧' not in panel.habit.currentText()
        panel.find.setText('其他问题')
        assert not panel.rows and not panel.follow.isEnabled() and panel.habit.currentData() == 'no_questions'
        panel.find.clear()
        panel.rewritten.click()
        panel.habit.setCurrentIndex(panel.habit.findData('film/no_questions'))
        assert panel.rows == [scoped] and panel.summary.text().startswith('涉及 1 个问题')
        for row in (allow, scoped, group):
            lib.delete_sample(row)
        panel.populate()
        assert panel.habit.currentData() == '' and panel.rows == [extra, saved]
        panel.reject()

        draft = replace(saved, comparison='f' * 64, alternative='候选回复', turn=1,
                        blind_first='candidate', kind='unsure', rewrite='')
        blind = SampleDialog(w, draft=draft)
        blind.show()
        app.processEvents()
        assert blind.answer.toPlainText() == draft.alternative and not blind.copy_reply.isVisible()
        blind.rewrite.setPlainText(rewrite)
        assert blind.edited_sample() == replace(draft, rewrite=rewrite)
        blind.reject()
        opening = Opening.from_sample(saved)
        comparison = inspect_opening(Preview.current(), Preview(dict(baseline(), habits=['brief']), ()), opening)
        assert rewrite not in str((opening, comparison)) and original not in str((opening, comparison))

        another = ConversationSample(question, '旧回答', rewrite='我想看看海。', comment='不公开的评语')
        nearby = ConversationSample(question[:-1], '差别很小', rewrite='标点不同的改写。')
        for row in (another, nearby):
            lib.save_sample(row)
        assert lib.review_questions() == (nearby.question, question, extra.question)
        assert [r for _, r in lib.matching_rewrites(' ' + question)] == [another.rewrite, rewrite]
        trial = TrialDialog(w, Preview(dict(baseline(), habits=['brief']), ()))
        trial.show()
        trial.blind.click()
        app.processEvents()
        assert trial.masked and not trial.compare_rewrite.isEnabled()

        def pick(panel):
            assert panel.items.count() == 3
            for private in (rewrite, saved.comment, another.comment, original, another.rewrite):
                panel.find.setText(private)
                assert not panel.rows and not panel.preview.toPlainText()
            panel.find.setText(question)
            assert panel.rows == (question,) and panel.preview.toPlainText() == question
            panel.submit.click()

        modal(trial.pick, pick, BlindQuestionDialog)
        assert trial.message.toPlainText() == question
        trial.message.clear()
        replies = ['海边那部。我看中它的配乐啦。', '两部都不错哦。']
        with patch.object(AuthorLibrary, 'samples', side_effect=AssertionError('premature lookup')):
            for pane, reply in zip(trial.panes, replies):
                pane.add(question, reply)
                pane.advance(all_parts=True)
                trial.update_repeat()
                assert not trial.compare_rewrite.isEnabled()
                trial.view_rewrites()
            assert trial.evaluate.isEnabled()
            trial.unmask.click()
            assert trial.compare_rewrite.isEnabled()

        def view(panel):
            assert panel.question.toPlainText() == question
            assert panel.choices.count() == 2 and panel.rewrite.toPlainText() == another.rewrite
            assert [b.toPlainText() for b in panel.answers] == replies
            assert [b.accessibleName() for b in panel.answers] == [p.title for p in trial.panes]
            assert panel.rewrite.isReadOnly() and all(b.isReadOnly() for b in panel.answers)
            panel.choices.setCurrentIndex(1)
            assert panel.rewrite.toPlainText() == rewrite
            panel.reject()
            assert not panel.rewrite.toPlainText() and not panel.choices.count()

        modal(trial.compare_rewrite, view, RewriteDialog)
        assert not trial.message.toPlainText() and not trial.reviewed and trial.evaluate.isEnabled()
        assert rewrite not in str([p.history for p in trial.panes])
        trial.reset.click()
        trial.blind.click()
        trial.left.add(question, '嗯。')
        trial.right.add(nearby.question, '好。')
        trial.update_repeat()
        assert not trial.compare_rewrite.isEnabled()
        trial.reject()
        lib.delete_sample(another)
        lib.delete_sample(nearby)
        single = TrialDialog(w)
        single.show()
        single.left.add(question, replies[0], one_sentence=True)
        single.update_repeat()
        assert single.left.pending and not single.compare_rewrite.isEnabled()
        single.left.reveal.click()
        assert single.compare_rewrite.isEnabled()

        def only(panel):
            assert panel.choices.count() == 1 and panel.rewrite.toPlainText() == rewrite
            assert len(panel.answers) == 1 and panel.answers[0].toPlainText() == replies[0]

        modal(single.compare_rewrite, only, RewriteDialog)
        single.left.add(extra.question, '没有。')
        single.update_repeat()
        single.compare_rewrite.click()
        assert '还没有' in single.status.text()
        single.left.add(question, '来自网页', web_search=True)
        single.update_repeat()
        assert not single.compare_rewrite.isEnabled()
        single.reset.click()
        assert not single.compare_rewrite.isEnabled()
        single.reject()

        w._sync_growth('off')
        assert not actions('我都行')
        w._sync_growth('auto')
        stale = actions('我都行')[0]
        w.provider.setCurrentIndex(w.provider.findData('qwen'))
        assert w.save_settings() and not w.history
        answer('新问题', '新回复。今天好呀！')
        assert '新回复。\n今天好呀！' in w.transcript.toPlainText()
        assert not actions('我都行') and len(actions('新回复')) == 2
        with patch.object(SampleDialog, 'exec', side_effect=AssertionError('stale selection')):
            stale.trigger()
        w.new_conversation()
        answer('别存这句', '不能评价这条。')
        assert not actions('不能评价')
        w._add_user_message('分两次说吧')
        w._answer('只显示这里。没说完的那句！')
        w._show_part()
        w._stop_reply()
        assert '没说完的那句' not in w.transcript.toPlainText()
        def stopped(panel):
            assert panel.answer.toPlainText() == '只显示这里。'
            panel.reject()
        modal(actions('只显示这里')[0], stopped)
        w._add_user_message('网络问题')
        w.history.append({'role': 'assistant', 'content': '来自网页', 'web_search': True})
        w.transcript.assistant('来自网页')
        w.transcript.appendPlainText('本机操作结果')
        assert not actions('来自网页') and not actions('本机操作结果')
        for i in range(24):
            answer(f'第 {i} 个滚动问题', f'第 {i} 条滚动回复。')
        app.processEvents()
        assert text.verticalScrollBar().value() > 0 and len(actions('第 23 条滚动回复')) == 2
        def scrolled(panel):
            assert panel.question.toPlainText() == '第 23 个滚动问题'
            assert panel.answer.toPlainText() == '第 23 条滚动回复。'
        modal(actions('第 23 条滚动回复')[0], scrolled)
        text.verticalScrollBar().setValue(0)
        assert not actions('第 23 条滚动回复') and len(actions('只显示这里')) == 2
        assert not MemoryStore().records() and lib.samples() == [extra, saved]
        w.new_conversation()
        w.key.setText('offline-author')
        answer('仅属于日常的问题', '仅属于日常的回答。')
        ordinary = [row.copy() for row in w.history]
        prompt = '今天想去哪儿？\n可以自己挑。'

        def trial(reply):
            w.base_once.click()
            w.message.setPlainText(prompt)
            response = io.BytesIO(json.dumps({'choices': [{'message': {'content': reply}}]}).encode())
            with patch('app.ai_assistant._open_chat', return_value=response):
                w.send_button.click()
                w.worker.join(5)
                w._collect_request()
                w._show_part()
            assert not w.worker and w.history == ordinary

        trial('等我说完呀。这里还有没说的下半句。')
        w.stop_reply_button.click()
        assert not actions('等我说完呀') and w.transcript.last_trial is None
        trial('我想去唱歌。上次的那首还想唱一遍。')
        w._reveal_all()
        assert len(actions('我想去唱歌')) == 2 and len(actions('上次的那首')) == 2
        w._feedback_choices()
        base_action = next(a for a in w.feedback_menu.actions() if a.text() == '评价这次基础版试聊…')
        assert any('之前的普通对话' in a.text() for a in w.feedback_menu.actions())

        def inspect_single(panel):
            assert '基础版单次试聊' in panel.windowTitle() and panel.draft.source == 'base'
            assert panel.question.toPlainText() == prompt
            assert panel.answer.toPlainText().replace('\n', '') == '我想去唱歌。上次的那首还想唱一遍。'
            assert panel.draft.base_version == base_signature(Preview.current())
            assert panel.keep_provider.isChecked() and panel.provider_code == 'qwen'

        modal(base_action, inspect_single)
        assert lib.samples() == [extra, saved]
        stale_trial = actions('我想去唱歌')[1]

        def save_single(panel):
            inspect_single(panel)
            assert panel.rating.currentData() == 'miss'
            panel.keep_provider.click()
            panel.comment.setPlainText('希望只说眼下的事')
            panel.submit.click()

        modal(stale_trial, save_single)
        latest = lib.samples()[0]
        assert latest.question == prompt and not latest.provider and latest.source == 'base'
        assert latest.base_version == base_signature(Preview.current()) and latest.kind == 'miss'
        assert not MemoryStore().records() and w.history == ordinary
        listing = SampleDialog(w, browse=True)
        listing.source.setCurrentIndex(listing.source.findData('base'))
        assert listing.rows == [latest]
        listing.source.setCurrentIndex(listing.source.findData('released'))
        assert listing.rows == [latest] and '当前基础版' in listing.status.text()
        with patch('app.ui.ai_samples.base_signature', return_value='e' * 64):
            listing.populate()
            assert not listing.rows
            listing.source.setCurrentIndex(listing.source.findData('base'))
            assert listing.rows == [latest] and '当前基础版' not in listing.status.text()
        listing.source.setCurrentIndex(listing.source.findData('chat'))
        assert latest not in listing.rows
        listing.reject()
        answer('你怎么又在背台词', '接着日常聊天。')
        assert not actions('接着日常聊天', '对照纠正前后')
        w.new_conversation()
        with patch.object(SampleDialog, 'exec', side_effect=AssertionError('stale base selection')):
            stale_trial.trigger()

        # An observed retry is private evidence, separate from a rewrite or a version comparison.
        label = '对照纠正前后'
        assert not w.transcript.turn_gaps
        answer('刚才你说什么？', '第一段话。')
        w._action_result('暂停播放')
        answer('换个说法', '后一句话。')
        assert not actions('后一句话', label)
        w.new_conversation()
        w.resize(860, 840)
        question = '能给我讲讲《Remember》吗？'
        first = '你想听哪一段？'
        middle = '中途回复不保存。'
        last = '是我一直惦记着她写给我的那首曲子。'
        comment = '你说的还是有很浓的 AI 味'
        wording = '我自己写的另一种说法。'
        answer(question, first)
        answer('为什么是听我说，我又不是彩叶', middle)
        answer(comment, last)
        history = [row.copy() for row in w.history]
        prior = lib.samples()
        left, = actions('你想听哪一段', label)
        partial, = actions('中途回复', label)
        right, = actions('一直惦记着', label)
        assert left.text() == right.text() and '第 3 轮' in right.text() and '第 2 轮' in partial.text()
        assert not actions('为什么是听我说', label)
        w._feedback_choices()
        recent, = [a for a in w.feedback_menu.actions() if label in a.text()]

        def inspect_retry(panel):
            assert label in panel.windowTitle() and not panel.turns and not panel.masked
            assert panel.question.toPlainText() == question
            assert panel.answer.toPlainText() == first and panel.alternative.toPlainText() == last
            assert panel.retry_rating.isVisible() and panel.retry_rating.isEnabled()
            assert '对原回复' in panel.comment_label.text()
            assert panel.rating.currentData() == panel.retry_rating.currentData() == 'unsure'
            assert not panel.rewrite.toPlainText() and not panel.comment.toPlainText()
            assert panel.use_feedback.isEnabled() and panel.retry_feedback == comment
            panel.use_feedback.click()
            assert panel.comment.toPlainText() == comment
            panel.comment.setPlainText('自己的看法')
            assert not panel.use_feedback.isEnabled()
            panel.reject()
            assert panel.draft is None and not panel.retry_feedback
            assert not panel.comment.toPlainText() and not panel.alternative.toPlainText()

        modal(recent, inspect_retry)
        modal(left, inspect_retry)
        assert lib.samples() == prior

        def save_retry(panel):
            panel.rating.setCurrentIndex(panel.rating.findData('miss'))
            panel.retry_rating.setCurrentIndex(panel.retry_rating.findData('like'))
            panel.copy_reply.click()
            assert panel.rewrite.toPlainText() == first
            panel.rewrite.setPlainText(wording)
            panel.alternative.setPlainText('别存这句话')
            panel.submit.click()
            assert panel.isVisible() and panel.status.text() and lib.samples() == prior
            panel.alternative.setPlainText(last)
            panel.submit.click()

        modal(right, save_retry)
        paired = lib.samples()[0]
        assert paired.source == 'chat' and (paired.kind, paired.retry_kind) == ('miss', 'like')
        assert (paired.question, paired.answer, paired.retry, paired.rewrite) == (question, first, last, wording)
        assert not paired.comment and not paired.alternative and not paired.comparison
        assert middle not in repr(paired) and comment not in repr(paired) and paired.provider == 'qwen'
        assert w.history == history and not MemoryStore().records() and not lib.notes()
        assert lib.matching_rewrites(question)[0][1] == wording
        listing = SampleDialog(w, browse=True)
        listing.show()
        app.processEvents()
        listing.source.setCurrentIndex(listing.source.findData('improved'))
        assert listing.rows == [paired] and '偏离 → 像她 1' in listing.summary.text()
        assert listing.retry_rating.isVisible() and not listing.retry_rating.isEnabled()
        listing.find.setText('一直惦记')
        assert listing.rows == [paired] and listing.alternative.toPlainText() == last
        listing.feature.setCurrentIndex(listing.feature.findData('handoff'))
        assert '原回复' in listing.status.text() and '重答' not in listing.status.text()
        def read_retry(reader):
            assert reader.source.count() == 3 and reader.source.currentIndex() == 0
            for n, expected in enumerate((first, last, wording)):
                reader.source.setCurrentIndex(n)
                assert reader.choices[n][2] == (n == 1)
                assert all(s.position == 0 and ''.join(x for group in s.groups for x in group) == expected
                           for s in reader.sides)
            reader.reject()
        modal(listing.pace, read_retry, PaceDialog)
        listing.feature.setCurrentIndex(0)

        def change(panel):
            assert not panel.retry_feedback
            panel.retry_rating.setCurrentIndex(panel.retry_rating.findData('miss'))
            panel.comment.setPlainText('她说话太生硬')
            panel.submit.click()

        modal(listing.edit_button, change)
        assert not listing.rows and not listing.alternative.toPlainText()
        listing.source.setCurrentIndex(listing.source.findData('still_miss'))
        changed, = listing.rows
        assert changed.retry_kind == 'miss' and changed.retry == last and changed.rewrite == wording
        cross = ConversationSample(question, '从头说起吧。', provider='deepseek')
        lib.save_sample(cross)
        side_by_side = ProviderReviewDialog(w, lib, changed, [cross])
        left_text = side_by_side.views[0].toPlainText()
        assert first in left_text and last in left_text and '重答' in left_text
        assert all(hidden not in left_text for hidden in ('偏离', wording, changed.comment))
        side_by_side.reveal.click()
        left_text = side_by_side.views[0].toPlainText()
        assert all(revealed in left_text for revealed in ('原回复 偏离', '重答 偏离', wording, changed.comment))
        lib.delete_sample(cross)
        side_by_side.reveal.click()
        assert not any(v.toPlainText() for v in side_by_side.views)
        side_by_side.reject()
        choose = SampleDialog(w)
        choose.source.setCurrentIndex(choose.source.findData('retry'))
        assert choose.rows == [changed]
        choose.submit.click()
        assert choose.selected_question == question
        with patch('app.ui.ai_samples.QMessageBox.question', return_value=QMessageBox.Yes):
            listing.remove_button.click()
        assert not listing.rows and lib.samples() == prior
        listing.reject()
        w._sync_growth('off')
        assert not actions('一直惦记着', label)
        with patch.object(SampleDialog, 'exec', side_effect=AssertionError('inactive pairing')):
            right.trigger()
            w._sync_growth('auto')
            w.new_conversation()
            answer(question, first)
            answer('为什么是听我说，我又不是彩叶', middle)
            answer(comment, last)
            right.trigger()
        assert not failures, failures
        for menu in menus:
            menu.deleteLater()
        w.close()
        app.processEvents()
    print('Author review passed: exact reply, retry, rewrite, privacy, interruption, service change, stale selection.')


if __name__ == '__main__':
    main()
