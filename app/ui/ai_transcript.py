"""Selectable chat text. Only the application assigns speakers and formatting."""
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QTextBlockFormat, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QTextEdit

from app.ai_persona import CHARACTER_NAME


class ChatTranscript(QTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setAcceptRichText(False)
        self.setUndoRedoEnabled(False)
        self.setAccessibleName('与八千代的聊天记录')
        self.setStyleSheet('QTextEdit { background: #fffefd; color: #403935; font-size: 14px;'
                           'border: 1px solid #e5dcd4; border-radius: 10px; }')
        self.document().setDocumentMargin(14)
        self._speaker = ''
        self.forget_turns()

    def forget_turns(self):
        # A provider change leaves old text visible, but its turn numbers no
        # longer belong to the active conversation. No copy of the text here.
        self._turns = {}
        # Local operations, one-off trials and cancelled requests leave no pair
        # in model history. Keep only the turn numbers they interrupted.
        self.turn_gaps = set()
        # Local turn number and character offset only. The complete delivered
        # reply remains a single message in history and in author review.
        self.question_position = None
        self._latest_turn = 0
        self._trials = {}
        self._pending_trial = None
        self._last_user = None
        self.last_trial = None
        self.session = object()

    def clear(self):
        self.forget_turns()
        self._speaker = ''
        super().clear()

    def turn_at(self, position):
        if not self.viewport().rect().contains(position):
            return None
        # cursorForPosition snaps blank margins to a nearby sentence. Only give
        # the review menu to a hit on the displayed text itself, even after scrolling.
        point = QPointF(position.x() + self.horizontalScrollBar().value(),
                        position.y() + self.verticalScrollBar().value())
        document = self.document()
        index = document.documentLayout().hitTest(point, Qt.ExactHit)
        return self._turns.get(document.findBlock(index).blockNumber()) if index >= 0 else None

    def appendPlainText(self, text):
        """Status, source checks and local actions always start their own block."""
        if self._latest_turn:
            self.turn_gaps.add(self._latest_turn)
        self._append('', text.rstrip(), '#75675c')

    def user(self, text):
        self._last_user = self._append('你', text, '#965431')
        self.last_trial = None

    def assistant(self, text, *, turn=None):
        span = self._append(CHARACTER_NAME, text, '#3d598f', turn)
        if turn and turn > 0:
            self._latest_turn = turn
        elif self._latest_turn:
            self.turn_gaps.add(self._latest_turn)
        if self._pending_trial and turn == self._pending_trial[0]:
            self._pending_trial[3].append(span)

    def begin_trial(self, version):
        """Negative numbers point to visible text only, outside the model's conversation."""
        if not self._last_user:
            return None
        number = -self.document().blockCount()
        self._pending_trial = (number, version, self._last_user, [])
        return number

    def finish_trial(self, *, complete):
        if not self._pending_trial:
            return
        number, version, question, parts = self._pending_trial
        if complete and parts:
            self._trials[number] = version, question, parts
            self.last_trial = number
        self._pending_trial = None

    def trial(self, number):
        if number not in self._trials:
            return None
        cursor = QTextCursor(self.document())

        def read(span):
            cursor.setPosition(span[0])
            cursor.setPosition(span[1], QTextCursor.KeepAnchor)
            return cursor.selectedText().replace('\u2029', '\n')

        version, question, parts = self._trials[number]
        return version, read(question), '\n'.join(read(part) for part in parts)

    def _append(self, speaker, text, color, turn=None):
        document = self.document()
        empty = document.isEmpty()
        following = speaker == CHARACTER_NAME and self._speaker == speaker and not empty
        bar = self.verticalScrollBar()
        old_scroll = bar.value()
        at_end = bar.maximum() - old_scroll <= 2
        selected = self.textCursor()
        # Qt extends a selection ending at the document boundary on insert.
        # New speech must not silently become part of a pending copy.
        keep = selected.hasSelection() and selected.selectionEnd() == document.characterCount() - 1
        anchor, position = selected.anchor(), selected.position()
        cursor = QTextCursor(document)
        cursor.movePosition(QTextCursor.End)
        cursor.beginEditBlock()

        label = speaker + '：' if speaker else ''
        indent = self.fontMetrics().horizontalAdvance(label)
        block = QTextBlockFormat()
        block.setLeftMargin(indent)
        block.setTopMargin(0 if empty else 6 if following else 16)
        if label and not following:
            block.setTextIndent(-indent)
        if empty:
            cursor.setBlockFormat(block)
        else:
            cursor.insertBlock(block)
        start = cursor.blockNumber()
        if label and not following:
            name = QTextCharFormat()
            name.setFontWeight(QFont.DemiBold)
            name.setForeground(QColor(color))
            cursor.insertText(label, name)

        body = QTextCharFormat()
        body_start = cursor.position()
        body.setForeground(QColor('#403935' if speaker else color))
        # A plain-text cursor prevents HTML-looking answers, URLs and markdown
        # from loading content or overriding the speaker's style.
        block.setTextIndent(0)
        block.setTopMargin(2)
        for index, line in enumerate(text.split('\n')):
            if index:
                cursor.insertBlock(block)
            cursor.insertText(line, body)
        cursor.endEditBlock()
        if turn is not None:
            for number in range(start, cursor.blockNumber() + 1):
                self._turns[number] = turn
        self._speaker = speaker
        if keep:
            selected.setPosition(anchor)
            selected.setPosition(position, QTextCursor.KeepAnchor)
            self.setTextCursor(selected)
            bar.setValue(old_scroll)
        if (at_end and not selected.hasSelection()) or speaker == '你':
            bar.setValue(bar.maximum())
        return body_start, cursor.position()

    def resizeEvent(self, event):
        bar = self.verticalScrollBar()
        at_end = bar.maximum() - bar.value() <= 2
        super().resizeEvent(event)
        if at_end:
            bar.setValue(bar.maximum())
