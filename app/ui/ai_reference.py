"""Local, read-only navigation shared by the character and source pages."""
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QVBoxLayout, QWidget)


class ReferencePage(QWidget):
    def __init__(self, sections, placeholder, notice=''):
        super().__init__()
        layout = QVBoxLayout(self)
        if notice:
            label = QLabel(notice)
            label.setWordWrap(True)
            layout.addWidget(label)
        navigation = QHBoxLayout()
        self.section = QComboBox()
        self.section.setAccessibleName('跳转到章节')
        self.section.setPlaceholderText('跳转到…')
        for title, marker in sections:
            self.section.addItem(title, marker)
        self.section.setCurrentIndex(-1)
        self.section.setEnabled(self.section.count() > 1)
        self.section.activated.connect(self._jump)
        navigation.addWidget(self.section)
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText(placeholder)
        self.query.setAccessibleName(placeholder)
        navigation.addWidget(self.query, 1)
        self.find_button = QPushButton('查找下一处')
        self.find_button.setAutoDefault(False)
        navigation.addWidget(self.find_button)
        layout.addLayout(navigation)
        self.reader = QPlainTextEdit(readOnly=True)
        self.reader.setTabChangesFocus(True)
        self.reader.document().setDocumentMargin(10)
        layout.addWidget(self.reader)
        self.query.returnPressed.connect(self._find)
        self.find_button.clicked.connect(self._find)
        self.query.textChanged.connect(lambda: self.find_button.setText('查找下一处'))

    def _jump(self, index):
        self.reader.moveCursor(QTextCursor.Start)
        heading = self.section.itemData(index)
        if heading and self.reader.find(heading):
            self.reader.verticalScrollBar().setValue(self.reader.textCursor().block().firstLineNumber())
        self.section.setCurrentIndex(-1)

    def _find(self):
        term = self.query.text().strip()
        if not term:
            return
        doc = self.reader.document()
        found = doc.find(term, self.reader.textCursor().selectionEnd())
        if found.isNull():
            found = doc.find(term)
        if found.isNull():
            self.find_button.setText('未找到')
            return
        self.reader.setTextCursor(found)
        self.reader.centerCursor()
