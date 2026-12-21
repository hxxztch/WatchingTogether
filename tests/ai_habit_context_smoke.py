"""Temporary application profile. No network request or changes to project assets."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QEvent, QPoint
from PySide6.QtWidgets import QApplication, QMenu
from shiboken6 import isValid

from app import config
from app.ai_assistant import messages_for
from app.ai_baseline import baseline, combined_habits, local_root
from app.ai_edition import Preview
from app.ai_growth import GrowthTurn
from app.ai_learning import habit_record, personal_record
from app.ai_memory_store import MemoryStore
from app.ai_voice import voice_hint
from app.ui.ai_assistant import AIAssistantDialog
from app.ui.ai_edition import EditionDialog
from app.ui.ai_growth import BaselineDraftDialog, GrowthDialog
from app.ui.ai_trial import TrialDialog
from app.ui.shell import WARM_STYLE
from tools.yachiyo_studio import register


def main():
    app = QApplication([])
    app.setStyleSheet(WARM_STYLE)
    errors = []
    sys.excepthook = lambda *exc: errors.append(exc[1])

    def pump():
        app.processEvents()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        if errors:
            raise errors[0]

    def choose(menu, text):
        return next(action for action in menu.actions() if text in action.text())

    def options():
        chat.feedback_menu.popup(QPoint(10, 10))
        pump()
        sub = choose(chat.feedback_menu, '分场合调整').menu()
        assert isValid(sub)
        film = choose(sub, '聊电影').menu()
        assert isValid(film)
        assert len(chat.feedback_menu.findChildren(QMenu)) == 7
        return film

    def click_and_close(action):
        action.trigger()
        chat.feedback_menu.hide()
        pump()

    def effects(key):
        return combined_habits(store.records(), scopes=(key,))

    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCALAPPDATA=temp), \
            patch.object(config, 'CONFIG_PATH', str(Path(temp) / 'config.json')), \
            patch('app.ai_assistant._open_chat', side_effect=AssertionError('Unexpected provider call')):
        register()
        store = MemoryStore()
        prefs = {'learning_mode': 'auto'}
        before = baseline()
        probe = MemoryStore(Path(temp) / 'review.db')
        original = '上班时别老反问我。'
        limit = '我刚才说的只限聊电影时。'
        first = GrowthTurn(original, prefs, store=probe)
        prior, = first.commit()
        follow = GrowthTurn(limit, prefs, store=probe, previous_feedback=first.references.feedback_version)
        messages_for([dict(role='user', content=original), dict(role='assistant', content='嗯。'),
                      dict(role='user', content=limit)], dict(prefs, _growth=follow))
        move, = follow.commit()
        panel = GrowthDialog('auto', store=probe)
        panel.show()
        pump()
        assert len(panel.records) == 2 and panel.rows == [move] and panel.tabs.tabText(2).endswith('1')
        assert '场合待确认 → 聊电影时' in panel.detail.text() and '尚未采用' in panel.detail.text()
        panel.remove.click()
        pump()
        assert panel.rows == [prior] and panel.habit_row.isVisible() and not panel.apply_button.isEnabled()
        panel.remove.click()
        pump()
        assert not probe.records()
        panel.close()
        panel.deleteLater()
        pending, = probe.add([habit_record('music/direct', pending=True)])
        probe.add([habit_record('music/direct', False)])
        panel = GrowthDialog('auto', store=probe)
        panel.show()
        pump()
        assert panel.selected() == pending
        assert panel.affected.isVisible() and '将替换' in panel.affected.text() and '聊音乐' in panel.affected.text()
        panel.scope.setCurrentIndex(panel.scope.findData('film'))
        assert not panel.affected.isVisible()
        panel.scope.setCurrentIndex(panel.scope.findData('music'))
        assert panel.affected.isVisible()
        other = MemoryStore(probe.path)
        last, = other.add([habit_record('music/direct', False)])
        panel.apply_button.click()
        pump()
        assert '已经变化' in panel.info.text() and panel.selected() == pending
        assert set(probe.records()) == {pending, last}
        panel.apply_button.click()
        pump()
        assert 'direct' in combined_habits(probe.records(), scopes=('music',))
        panel.tabs.setCurrentIndex(3)
        assert panel.affected.isVisible() and '采用' in panel.affected.text()
        panel.close()
        panel.deleteLater()
        probe.add([personal_record('preference', '我不喜欢吃松饼')])
        GrowthTurn('我喜欢吃松饼', {'learning_mode': 'review'}, store=probe).commit()
        panel = GrowthDialog('auto', store=probe)
        panel.show()
        pump()
        assert panel.affected.isVisible() and '我不喜欢吃松饼' in panel.affected.text()
        panel.editor.setPlainText('我喜欢喝咖啡')
        assert not panel.affected.isVisible()
        old = panel.selected()
        other.add([personal_record('preference', '我不喝咖啡')])
        other.add([habit_record('game/brief', pending=True)])
        panel.apply_button.click()
        pump()
        assert panel.selected() == old and panel.editor.toPlainText() == '我喜欢喝咖啡'
        assert '已经变化' in panel.info.text() and '我不喝咖啡' in panel.affected.text()
        assert len([r for r in other.records() if r.state == 'pending']) == 2
        panel.apply_button.click()
        pump()
        assert any(r.state == 'active' and r.text == '我喜欢喝咖啡' for r in other.records())
        assert any(r.state == 'pending' and r.key == 'game/brief' for r in other.records())
        panel.close()
        panel.deleteLater()
        pump()
        GrowthTurn('平时一次只说一句', prefs).commit()
        chat = AIAssistantDialog()
        chat.show()
        pump()
        outdated = choose(options(), '少用反问')
        latest, = store.add([habit_record('film/no_questions', False)])
        click_and_close(outdated)
        assert '本次没有保存' in chat.status.text() and latest in store.records()
        reset = choose(options(), '恢复该场合')
        latest, = store.add([habit_record('film/no_questions', True)])
        click_and_close(reset)
        assert '本次没有保存' in chat.status.text() and latest in store.records()
        click_and_close(choose(options(), '恢复该场合'))
        for i in range(6):
            film = options()
            brief = choose(film, '一次只说一句')
            assert brief.isChecked() == (i % 2 == 0)
            click_and_close(brief)
            assert ('brief' in effects('film')) == (i % 2 != 0)
            assert 'brief' in effects('music')
        click_and_close(choose(options(), '一次只说一句'))
        click_and_close(choose(options(), '少用反问'))
        assert 'no_questions' in effects('film') and 'brief' not in effects('film')
        assert 'no_questions' not in effects('music')
        click_and_close(choose(options(), '恢复该场合'))
        assert 'no_questions' not in effects('film') and 'brief' in effects('film')
        assert 'brief' in effects('music')
        click_and_close(choose(options(), '一次只说一句'))
        GrowthTurn('工作的时候，别总反问我', prefs).commit()
        panel = GrowthDialog('auto', chat)
        panel.show()
        pump()
        assert panel.tabs.currentIndex() == 2 and panel.scope.currentIndex() == -1
        assert not panel.apply_button.isEnabled() and '工作的时候' in panel.detail.text()
        assert 'no_questions' not in effects('music')
        panel.scope.setCurrentIndex(panel.scope.findData('music'))
        assert panel.apply_button.isEnabled()
        panel.habit.setCurrentIndex(panel.habit.findData('brief'))
        assert panel.effect.itemText(1) == '放宽'
        panel.habit.setCurrentIndex(panel.habit.findData('no_questions'))
        assert panel.effect.itemText(1) == '取消'
        panel.apply_button.click()
        pump()
        assert 'no_questions' in effects('music') and 'no_questions' not in effects('film')
        panel.tabs.setCurrentIndex(1)
        panel.query.setText('聊音乐时')
        assert len(panel.rows) == 1
        panel.scope.setCurrentIndex(panel.scope.findData('game'))
        panel.apply_button.click()
        pump()
        assert 'no_questions' in effects('game') and 'no_questions' not in effects('music')
        draft = BaselineDraftDialog(store.records(), panel)
        draft.show()
        pump()
        assert {'game/no_questions', 'film/brief', 'brief'} <= set(draft.checks)
        for key in ('brief', 'film/brief'):
            draft.checks[key].click()
        draft.save_button.click()
        filename = draft.candidate
        assert filename.parent == local_root() / 'author'
        data = json.loads(filename.read_text(encoding='utf-8'))
        assert data['disabled'] == ['film/brief'] and 'brief' in data['habits']
        assert 'game/no_questions' not in str(data) and '工作的时候' not in str(data)
        draft.reject()
        editor = EditionDialog(panel, candidate=filename)
        editor.show()
        pump()
        assert '聊电影时 · 可以多说几句' in editor.choice.toolTip()
        trial = TrialDialog(editor, Preview(editor.habits, editor.notes))
        trial.show()
        pump()
        assert trial.right is not None
        for question, expected in [('今晚看什么电影', '多听几句'), ('想吃点心了', voice_hint({'brief'}))]:
            recent = [{'role': 'user', 'content': question}]
            left = messages_for(recent, trial.left.preview.preferences(trial.transport))
            right = messages_for(recent, trial.right.preview.preferences(trial.transport))
            assert expected not in left[-1]['content'] and expected in right[-1]['content']
            assert '工作的时候' not in str(left) + str(right)
        assert baseline() == before
        trial.reject()
        editor.reject()
        panel.reject()
        chat.close()
        pump()
    print('Scoped habits Qt smoke passed: menus, local reset, required scope selection, reassignment, '
          'author draft, exceptions and isolated trials.')


if __name__ == '__main__':
    try:
        main()
    finally:
        sys.excepthook = sys.__excepthook__
