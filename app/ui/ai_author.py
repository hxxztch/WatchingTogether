"""Review private source metadata and manually try a distilled character note."""
from collections import Counter
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QMessageBox, QPlainTextEdit, QPushButton, QTabBar,
                               QVBoxLayout, QWidget)

from app.ai_author import AuthorLibrary, CATALOG, CharacterNote, NOTE_KINDS, SOURCE_TYPES, archive_file
from app.ai_archive_replies import STUDY_CATEGORY
from app.ai_memory_store import StoreError


def _catalog(item):
    return bool(item and (item.name, item.category) == CATALOG)


def _external(item):
    return bool(item and Path(item.name).suffix.casefold() in ('.mp4', '.glb', '.js', '.html'))


class ProjectWorker(QThread):
    """The project tools are only needed when explicitly used in a registered checkout."""
    progress = Signal(str)

    def __init__(self, library, parent, *, uid='', output=None):
        super().__init__(parent)
        self.library, self.uid, self.output = library, uid, output
        self.selection = ''
        self.result = '项目资料操作未完成，请检查文件和可用空间。'

    def run(self):
        try:
            if self.output is not None:
                from tools.yachiyo_catalog import restore_sources
                count = restore_sources(self.library, self.uid, self.output, progress=self.progress.emit)
                self.result = f'已还原 {count} 份明文资料，请妥善保管。\n{self.output}'
                return
            from tools.yachiyo_studio import snapshot
            details = {}
            snapshot(self.library, (), summary=details, progress=self.progress.emit)
            self.selection = details['catalog']
            status = '已生成新目录' if details['created'] else '已选中相同版本的目录'
            self.result = f'已核对 {details["files"]} 份项目资料，{status}。'
            if details.get('skipped_novel'):
                self.result += '缺少对应的 EPUB，已跳过小说原句索引。'
        except StoreError as exc:
            self.result = str(exc)
        except ImportError:
            self.result = '当前源码目录缺少作者工具。'
        except (OSError, ValueError):
            pass


class RestoreWorker(QThread):
    def __init__(self, library, uid, path, parent):
        super().__init__(parent)
        self.library, self.uid, self.path = library, uid, path
        self.result = '另存未完成，请检查文件位置和可用空间。'

    def run(self):
        try:
            self.library.restore(self.uid, self.path)
            self.result = '已校验并另存原件。原件副本为明文，请妥善保管。'
        except StoreError as exc:
            self.result = str(exc)
        except (OSError, ValueError):
            pass


class ImportWorker(QThread):
    def __init__(self, library, paths, parent):
        super().__init__(parent)
        self.library, self.paths = library, paths
        self.result = '导入中断，已归档的资料仍会保留。'

    def run(self):
        added = repeated = 0
        failures = []
        for path in self.paths:
            try:
                if archive_file(self.library, path):
                    added += 1
                else:
                    repeated += 1
            except (StoreError, OSError, ValueError):
                failures.append(Path(path).name)
        self.result = f'已加密并核对 {added} 份新资料，跳过 {repeated} 份已有资料。'
        if failures:
            self.result += f'有 {len(failures)} 份未导入，请检查文件和可用空间。' + '、'.join(failures[:3])[:100]


class AuthorDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('八千代 · 作者资料库')
        self.resize(800, 560)
        self.library = AuthorLibrary()
        self.memory_question = ''
        self.edition_updated = False
        self.worker = None
        self.materials = self.library.materials()
        self.notes = self.library.notes()
        self.current = None
        self.location = (0, 0)
        self.dirty = False
        self.visible_kind = 0
        layout = QVBoxLayout(self)
        title = QLabel('作者资料库')
        title.setStyleSheet('font-weight: 600; font-size: 17px')
        heading = QHBoxLayout()
        heading.addWidget(title, 1)
        self.preview_button = QPushButton('预览资料匹配')
        self.preview_button.clicked.connect(self.preview_matches)
        heading.addWidget(self.preview_button)
        self.scenarios = QPushButton('试聊情境')
        self.scenarios.clicked.connect(self.manage_scenarios)
        heading.addWidget(self.scenarios)
        self.read_answers = QPushButton('旧回答试读')
        self.read_answers.clicked.connect(self.read_old_answers)
        heading.addWidget(self.read_answers)
        self.read_studies = QPushButton('提示词试读')
        self.read_studies.setToolTip('隐藏版本，读同一段前文下的一对模拟回答。不调用模型。')
        self.read_studies.clicked.connect(lambda: self.read_old_answers(studies=True))
        self.read_studies.setVisible(any(m.category == STUDY_CATEGORY for m in self.materials))
        heading.addWidget(self.read_studies)
        self.samples = QPushButton('对话评价')
        self.samples.clicked.connect(self.review_samples)
        heading.addWidget(self.samples)
        layout.addLayout(heading)
        tip = QLabel('原件和草稿留在本机。只有勾选试用并保存的正文会随相关普通聊天发给所选接口。'
                     '原件、标题、关联出处和关键词不会随条目发出。')
        tip.setWordWrap(True)
        layout.addWidget(tip)
        self.tabs = QTabBar()
        self.tabs.setExpanding(True)
        self.tabs.setStyleSheet('QTabBar::tab { padding: 8px; border-bottom: 2px solid #e9e1db; }'
                                'QTabBar::tab:selected { color: #924724; border-color: #bc7046; }')
        layout.addWidget(self.tabs)
        for name in list(NOTE_KINDS.values()) + ['资料原件']:
            self.tabs.addTab(name)
        self.tabs.currentChanged.connect(self.switch)
        row = QHBoxLayout()
        listing = QVBoxLayout()
        self.filter = QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self.filter_items)
        listing.addWidget(self.filter)
        self.items = QListWidget()
        self.items.setAccessibleName('作者资料列表')
        self.items.currentRowChanged.connect(self.select)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items.setTextElideMode(Qt.ElideMiddle)
        self.items.setStyleSheet('QListWidget::item { padding: 7px; }')
        listing.addWidget(self.items)
        self.add_button = QPushButton('新建条目')
        self.add_button.clicked.connect(self.create)
        listing.addWidget(self.add_button)
        self.import_button = QPushButton('导入本机资料…')
        self.import_button.clicked.connect(self.import_sources)
        self.import_button.setToolTip('只加密归档选中的文件，不移动原件。同名资料有改动时保留两个版本。')
        listing.addWidget(self.import_button)
        self.project_buttons = QWidget()
        actions = QHBoxLayout(self.project_buttons)
        actions.setContentsMargins(0, 0, 0, 0)
        self.snapshot_button = QPushButton('归档项目资料…')
        self.snapshot_button.clicked.connect(self.snapshot_sources)
        self.catalogs_button = QPushButton('历次目录')
        self.catalogs_button.clicked.connect(self.toggle_catalogs)
        actions.addWidget(self.snapshot_button)
        actions.addWidget(self.catalogs_button)
        listing.addWidget(self.project_buttons)
        self.open_source = QPushButton('阅读原件…')
        self.open_source.clicked.connect(self.read_source)
        listing.addWidget(self.open_source)
        self.derive = QPushButton('关联原件并新建知识草稿')
        self.derive.clicked.connect(lambda: self.from_material())
        listing.addWidget(self.derive)
        self.restore = QPushButton('另存原件…')
        self.restore.clicked.connect(self.restore_copy)
        listing.addWidget(self.restore)
        row.addLayout(listing, 2)
        self.panel = QWidget()
        fields = QVBoxLayout(self.panel)
        fields.setContentsMargins(8, 0, 0, 0)
        self.review_context = QPlainTextEdit(readOnly=True)
        self.review_context.setAccessibleName('仅本次整理参考的私人评价')
        self.review_context.setMaximumHeight(80)
        self.review_context.hide()
        fields.addWidget(self.review_context)
        self.title = QLineEdit()
        self.title.setPlaceholderText('标题，仅自己可见')
        self.title.setMaxLength(48)
        fields.addWidget(self.title)
        self.text = QPlainTextEdit()
        self.text.setStyleSheet('QPlainTextEdit { background: #fff; padding: 7px; border-radius: 7px;'
                                'border: 1px solid #e3d9cf; font-size: 14px; }'
                                'QPlainTextEdit:focus { border-color: #c78258; }')
        self.text.setPlaceholderText('用自己的话整理她的动机、在意的细节，或某件事的来龙去脉。最多 420 字。')
        fields.addWidget(self.text, 1)
        self.triggers = QLabel()
        self.triggers.setWordWrap(True)
        fields.addWidget(self.triggers)
        self.topics = QLineEdit()
        self.topics.setPlaceholderText('多个词用顿号分开')
        self.topics.setMaxLength(120)
        fields.addWidget(self.topics)
        self.source = QComboBox()
        self.source.setAccessibleName('关联原件')
        self.source.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.source.setMinimumContentsLength(10)
        self.list_sources()
        self.source.currentIndexChanged.connect(lambda: self.set_location((0, 0)))
        source_line = QHBoxLayout()
        source_line.addWidget(self.source, 1)
        self.locate = QPushButton('查看出处')
        self.locate.clicked.connect(self.read_source)
        source_line.addWidget(self.locate)
        fields.addLayout(source_line)
        self.enabled = QCheckBox('只在当前作者工作区试用正文')
        fields.addWidget(self.enabled)
        actions = QHBoxLayout()
        self.delete_button = QPushButton('删除条目')
        self.delete_button.clicked.connect(self.delete)
        actions.addWidget(self.delete_button)
        actions.addStretch()
        self.write_button = QPushButton('另写公开文稿')
        self.write_button.setToolTip('对照本机笔记，从空白开始起草。无需启用笔记。')
        self.write_button.clicked.connect(self.write_public_note)
        actions.addWidget(self.write_button)
        self.compare_button = QPushButton('单条对照试聊')
        self.compare_button.setToolTip('先保存笔记。可以单独比较这条笔记的效果，不改变日常聊天设置。')
        self.compare_button.clicked.connect(self.compare_note)
        actions.addWidget(self.compare_button)
        self.save_button = QPushButton('保存条目')
        self.save_button.setObjectName('primary')
        self.save_button.clicked.connect(self.save)
        actions.addWidget(self.save_button)
        fields.addLayout(actions)
        row.addWidget(self.panel, 3)
        self.archive = QPlainTextEdit()
        self.archive.setReadOnly(True)
        self.archive.setAccessibleName('本地原件详情')
        self.archive.setStyleSheet('QPlainTextEdit { background: #fffefd; padding: 9px; font-size: 13px;'
                                   ' border-radius: 7px; border: 1px solid #e0d7cf; }')
        row.addWidget(self.archive, 3)
        layout.addLayout(row, 1)
        bottom = QHBoxLayout()
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.notice.setTextFormat(Qt.PlainText)
        bottom.addWidget(self.notice, 1)
        close = QPushButton('完成')
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        layout.addLayout(bottom)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        for signal in (self.title.textChanged, self.topics.textChanged, self.source.currentIndexChanged,
                       self.text.textChanged, self.enabled.toggled):
            signal.connect(self.mark_dirty)
        self.refresh()

    def write_public_note(self):
        if self.worker is not None or self.visible_kind == 2 or not self.current:
            return
        if self.dirty:
            self.notice.setText('请先保存笔记，再对照已保存的内容起草公开文稿。')
            return
        from app.ui.ai_edition import EditionDialog
        try:
            dialog = EditionDialog(self, source_note=self.current)
            try:
                dialog.exec()
                if dialog.updated:
                    self.edition_updated = True
                    self.materials = self.library.materials()
                    self.list_sources()
                    self.refresh(self.current.uid)
                    self.notice.setText('本地基础版已更新，私有笔记保持原样。')
            finally:
                dialog.deleteLater()
        except (ValueError, StoreError) as exc:
            self.notice.setText(str(exc))
        except OSError:
            self.notice.setText('暂时无法读取本地资料，请检查文件。')

    def compare_note(self):
        if self.worker is not None or self.visible_kind == 2 or not self.current:
            return
        if self.dirty:
            self.notice.setText('请先保存改动。试聊可以使用未启用的草稿，不需要勾选日常试用。')
            return
        from app.ui.ai_trial import TrialDialog
        try:
            dialog = TrialDialog(self, private_note=self.current)
        except (StoreError, ValueError) as exc:
            self.notice.setText(str(exc))
            return
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def preview_matches(self):
        if self.worker is not None:
            return
        from app.ui.ai_note_preview import NotePreviewDialog
        try:
            dialog = NotePreviewDialog(self, self.library.notes())
        except StoreError as exc:
            self.notice.setText(str(exc))
            return
        try:
            if dialog.exec() != QDialog.Accepted or not dialog.selected:
                return
            item = dialog.selected
            if not self.discard():
                return
            self.dirty = False
            self.tabs.setCurrentIndex(list(NOTE_KINDS).index(item.kind))
            self.refresh(item.uid)
            if self.current != item:
                self.notice.setText('这条笔记已修改或移除，请重新预览。')
        except StoreError as exc:
            self.notice.setText(str(exc))
        finally:
            dialog.deleteLater()

    def manage_scenarios(self):
        from app.ui.ai_scenarios import ScenarioDialog
        try:
            dialog = ScenarioDialog(self, self.library)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()
        except StoreError as exc:
            QMessageBox.warning(self, '试聊情境', str(exc))

    def read_old_answers(self, *, studies=False):
        from app.ui.ai_archive_replies import ArchiveRepliesDialog
        try:
            dialog = ArchiveRepliesDialog(self, self.library, studies=studies)
            try:
                if dialog.exec() == QDialog.Accepted:
                    self.review_samples(archive_review=dialog.selected_review)
            finally:
                dialog.deleteLater()
        except StoreError as exc:
            QMessageBox.warning(self, '提示词试读' if studies else '旧回答试读', str(exc))

    def review_samples(self, *, archive_review=''):
        from app.ui.ai_samples import SampleDialog
        try:
            dialog = SampleDialog(self, browse=True)
        except StoreError as exc:
            self.notice.setText(str(exc))
            return
        try:
            if archive_review:
                dialog.source.setCurrentIndex(dialog.source.findData('archive'))
                dialog.populate(archive_review)
            # A review may be changed or deleted in the browser. Drop any earlier reference.
            self.review_context.clear()
            self.review_context.hide()
            if dialog.exec() != QDialog.Accepted:
                return
            sample = dialog.note_review or dialog.memory_review
            if not sample or not self.discard():
                return
            self.library.check_sample(sample)
            self.dirty = False
            if sample.focus == 'memory':
                self.memory_question = sample.question
                self.accept()
                return
            self.tabs.setCurrentIndex(list(NOTE_KINDS).index(sample.focus))
            self.create()
            self.review_context.setPlainText('当时的提问　' + sample.question + '\n我的评价　' + (sample.comment or '未填写'))
            self.review_context.show()
            self.notice.setText('上方评价仅供本次整理。请自行核对原件，用自己的话写一条新笔记。')
        except StoreError as exc:
            self.notice.setText(str(exc))
        finally:
            dialog.deleteLater()

    def mark_dirty(self, *_):
        self.dirty = True

    def focus_trial(self, reference):
        """Open a still-current trial note from the previous turn's references."""
        item = next((n for n in self.notes if n.enabled and (n.uid, n.changed) == reference), None)
        if not item:
            raise StoreError('这条试用笔记已变更或移除。')
        self.tabs.setCurrentIndex(list(NOTE_KINDS).index(item.kind))
        self.refresh(item.uid)
        if not self.current or self.current != item:
            raise StoreError('这条试用笔记已变更或移除。')

    def list_sources(self):
        self.source.blockSignals(True)
        self.source.clear()
        self.source.addItem('未关联原件', '')
        self.material_labels = {}
        totals = Counter((m.category, m.name) for m in self.materials)
        remaining = totals.copy()
        for item in self.materials:
            key = item.category, item.name
            version = f'第 {remaining[key]} 版 · ' if totals[key] > 1 else ''
            remaining[key] -= 1
            self.material_labels[item.uid] = version + item.name
            if _catalog(item):
                self.material_labels[item.uid] = version.rstrip(' ·') or '第 1 版'
                continue
            self.source.addItem(item.category + ' · ' + self.material_labels[item.uid] + ' · '
                                + item.created[:19].replace('T', ' '), item.uid)
        self.source.blockSignals(False)

    def discard(self):
        return not self.dirty or QMessageBox.question(
            self, '尚未保存', '放弃当前条目的修改？', QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def reject(self):
        if self.worker is not None:
            return
        if self.discard():
            self.dirty = False
            self.review_context.clear()
            super().reject()

    def switch(self, index):
        if not self.discard():
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(self.visible_kind)
            self.tabs.blockSignals(False)
            return
        self.visible_kind = index
        self.dirty = False
        self.refresh()

    def refresh(self, select_id=''):
        self.notes = self.library.notes()
        for i, (code, name) in enumerate(NOTE_KINDS.items()):
            self.tabs.setTabText(i, name + '  ' + str(sum(n.kind == code for n in self.notes)))
        self.tabs.setTabText(2, '资料原件  ' + str(len(self.materials)))
        archive = self.visible_kind == 2
        self.import_button.setVisible(archive)
        self.project_buttons.setVisible(archive)
        self.catalogs_button.setText('历次目录')
        self.catalogs_button.setEnabled(any(_catalog(m) for m in self.materials))
        self.filter.setPlaceholderText('查找原件或类别' if archive else '查标题、正文或关键词')
        self.derive.setVisible(archive)
        self.open_source.setVisible(archive)
        self.restore.setVisible(archive)
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.blockSignals(False)
        self.archive.setVisible(archive)
        self.panel.setVisible(not archive)
        self.add_button.setVisible(not archive)
        self.items.blockSignals(True)
        self.items.clear()
        if archive:
            self.rows = self.materials
            for item in self.rows:
                date = item.created[:19].replace('T', ' ') if _catalog(item) else item.created[:10]
                self.items.addItem(item.category + ' · ' + self.material_labels[item.uid] + ' · ' + date)
                self.items.item(self.items.count() - 1).setToolTip(self.material_labels[item.uid])
            self.notice.setText('原件在本机阅读。另存原件或还原整套资料时，会在仓库外创建明文副本。')
        else:
            code = list(NOTE_KINDS)[self.visible_kind]
            self.rows = [n for n in self.notes if n.kind == code]
            for item in self.rows:
                self.items.addItem(('试用中' if item.enabled else '草稿') + ' · ' + item.title)
            self.triggers.setText('触发关键词。留空时可用于所有普通聊天。' if code == 'persona' else
                                  '触发关键词。当前消息提到其中一个时才取用。')
            self.notice.setText('每类最多取两条，具体关键词优先。用“预览资料匹配”在本机试一句。')
        index = next((i for i, item in enumerate(self.rows) if item.uid == select_id), 0 if self.rows else -1)
        self.items.setCurrentRow(index)
        self.items.blockSignals(False)
        self.dirty = False
        self.select(index)

    def toggle_catalogs(self):
        self.filter.setText('' if self.filter.text().strip() == CATALOG[1] else CATALOG[1])

    def filter_items(self, value):
        first, current = -1, self.items.currentRow()
        query = value.strip().casefold()
        self.catalogs_button.setText('全部原件' if query == CATALOG[1] else '历次目录')
        for index in range(self.items.count()):
            item = self.items.item(index)
            haystack = item.text()
            if self.visible_kind != 2:
                row = self.rows[index]
                haystack += '\n' + row.topics + '\n' + row.text
            hidden = (not _catalog(self.rows[index]) if self.visible_kind == 2 and query == CATALOG[1]
                      else query not in haystack.casefold())
            item.setHidden(hidden)
            if not hidden and first < 0:
                first = index
        if not self.dirty and (current < 0 or self.items.item(current).isHidden()):
            self.items.setCurrentRow(first)
        if not self.dirty and self.visible_kind != 2:
            self.notice.setText('没有匹配的条目。' if first < 0 and query else '查找只在当前分类内进行。')

    def set_location(self, location):
        self.location = location
        selected = next((m for m in self.materials if m.uid == self.source.currentData()), None)
        self.locate.setEnabled(bool(selected) and not _external(selected))
        self.locate.setToolTip('请到资料原件中另存后查看。' if _external(selected) else '')
        section, paragraph = location
        if paragraph:
            name = self.source.currentText().casefold()
            position = f'第 {section} 节 · 第 {paragraph} 段' if '.epub' in name else f'第 {paragraph} 行'
        else:
            position = f'第 {section} 页' if section else ''
        self.locate.setText('回到' + position if position else '查看出处')

    def read_source(self):
        if self.worker is not None:
            return
        from app.ui.ai_reading import ReadingDialog
        editing = self.visible_kind != 2
        item = (next((m for m in self.materials if m.uid == self.source.currentData()), None)
                if editing else self.current)
        if not item or _external(item) or _catalog(item):
            return
        viewer = ReadingDialog(self, self.library, item, self.material_labels[item.uid],
                               location=self.location if editing else (0, 0), editing=editing)
        try:
            if viewer.exec() != QDialog.Accepted:
                return
            if editing:
                if self.location != viewer.location:
                    self.set_location(viewer.location)
                    self.dirty = True
                    self.notice.setText('已选择新的出处位置，保存条目后生效。')
            elif viewer.target in NOTE_KINDS:
                self.from_material(viewer.target, viewer.location)
        finally:
            viewer.deleteLater()

    def from_material(self, kind='knowledge', location=(0, 0)):
        if not self.current or self.visible_kind != 2 or _catalog(self.current):
            return
        source = self.current.uid
        self.tabs.setCurrentIndex(list(NOTE_KINDS).index(kind))
        self.create()
        self.source.setCurrentIndex(self.source.findData(source))
        self.set_location(location)
        self.notice.setText('原件已关联。请自己提炼内容，保存后默认留在草稿。')

    def import_sources(self):
        if self.visible_kind != 2 or self.worker is not None:
            return
        types = ' '.join('*' + ext for ext in SOURCE_TYPES)
        paths, _ = QFileDialog.getOpenFileNames(
            self, '加密导入作者资料，保留原文件', QStandardPaths.writableLocation(QStandardPaths.DownloadLocation),
            f'人物资料 ({types})')
        if not paths:
            return
        self.notice.setText(f'正在本机加密并核对 {len(paths)} 份资料，请稍候…')
        self.setEnabled(False)
        self.worker = ImportWorker(self.library, paths, self)
        self.worker.finished.connect(self.import_finished)
        self.worker.start()

    def snapshot_sources(self):
        if self.visible_kind != 2 or self.worker is not None:
            return
        if QMessageBox.question(
                self, '归档当前项目资料',
                '把本机清单中的角色知识、研究稿、历史评测、形象素材和应用说明加密归档？\n\n'
                '保留原文件和已有版本。个人聊天、成长记录、评价和接口配置不会加入目录。'
                '归档不会改变试用或定稿状态。',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.notice.setText('正在本机归档项目资料并逐份校验，请稍候…')
        self.setEnabled(False)
        self.worker = ProjectWorker(self.library, self)
        self.worker.progress.connect(self.notice.setText)
        self.worker.finished.connect(self.import_finished)
        self.worker.start()

    def import_finished(self):
        try:
            self.materials = self.library.materials()
            self.list_sources()
            self.refresh(getattr(self.worker, 'selection', ''))
            self.notice.setText(self.worker.result)
        except StoreError as exc:
            self.notice.setText(str(exc))
        finally:
            self.worker.deleteLater()
            self.worker = None
            self.setEnabled(True)

    def restore_copy(self):
        if not self.current or self.visible_kind != 2 or self.worker is not None:
            return
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation))
        if _catalog(self.current):
            stamp = ''.join(c for c in self.current.created[:19] if c.isdigit())
            subfolder = '八千代项目资料-' + stamp[:8] + '-' + stamp[8:] + '-' + self.current.sha256[:8]
            parent = QFileDialog.getExistingDirectory(
                self, '选择仓库外的保存位置，将新建明文目录 ' + subfolder, str(folder))
            if not parent:
                return
            self.notice.setText('正在核对本次目录中的原件并还原明文资料，请稍候…')
            self.setEnabled(False)
            self.worker = ProjectWorker(self.library, self, uid=self.current.uid, output=Path(parent) / subfolder)
            self.worker.progress.connect(self.notice.setText)
            self.worker.finished.connect(self.restore_finished)
            self.worker.start()
            return
        name = Path(self.current.name).name
        path, _ = QFileDialog.getSaveFileName(self, '另存原件为明文副本', str(folder / name),
                                             '原件 (*' + Path(name).suffix + ')',
                                             options=QFileDialog.DontConfirmOverwrite)
        if not path:
            return
        self.notice.setText('正在本机核对并另存原件，请稍候…')
        self.setEnabled(False)
        self.worker = RestoreWorker(self.library, self.current.uid, path, self)
        self.worker.finished.connect(self.restore_finished)
        self.worker.start()

    def restore_finished(self):
        self.notice.setText(self.worker.result)
        self.worker.deleteLater()
        self.worker = None
        self.setEnabled(True)

    def create(self):
        if not self.discard():
            return
        self.dirty = False
        self.items.blockSignals(True)
        self.items.setCurrentRow(-1)
        self.items.blockSignals(False)
        self.select(-1)
        self.title.setFocus()

    def _show_catalog(self, item):
        self.restore.setEnabled(False)
        try:
            from tools.yachiyo_catalog import read_catalog
            with self.library.connect() as db:
                plan = read_catalog(self.library, db, item, self.materials)
        except (StoreError, ImportError, ValueError, OSError):
            self.archive.setPlainText('无法核对这版项目资料目录，请检查本机原件和作者工具。')
            return
        stamp = item.created[:19].replace('T', ' ')
        size = sum(m.size for m in plan.values()) / (1024 * 1024)
        lines = [f'项目资料目录  ·  {self.material_labels[item.uid]}', f'{stamp}    {len(plan)} 份    {size:.1f} MB',
                 '', '还原时会在选定位置新建明文文件夹，按下列目录保存。'
                 '单独导入的书籍和参考图请选中相应原件另存。']
        groups = {}
        for path, m in plan.items():
            groups.setdefault(m.category, []).append(path.as_posix())
        for category, paths in groups.items():
            lines.extend(['', f'{category}  ·  {len(paths)} 份', *paths])
        lines.extend(['', '目录编号', item.uid])
        self.archive.setPlainText('\n'.join(lines))
        self.restore.setEnabled(True)

    def select(self, index):
        if not self.discard():
            self.items.blockSignals(True)
            self.items.setCurrentRow(self.rows.index(self.current) if self.current else -1)
            self.items.blockSignals(False)
            return
        self.review_context.clear()
        self.review_context.hide()
        item = self.rows[index] if 0 <= index < len(self.rows) else None
        self.current = item
        if self.visible_kind == 2:
            catalog = _catalog(item)
            self.derive.setVisible(not catalog)
            self.open_source.setVisible(not catalog)
            self.derive.setEnabled(item is not None and not catalog)
            self.open_source.setEnabled(item is not None and not _external(item) and not catalog)
            self.restore.setText('还原整套资料…' if catalog else '另存原件…')
            self.restore.setEnabled(item is not None)
            if item is None:
                self.archive.setPlainText('没有匹配的原件。')
                return
            if catalog:
                self._show_catalog(item)
                return
            try:
                if item.name.lower().endswith('.mp4'):
                    preview = '视频已加密归档。需要播放时，可点“另存原件”取回明文副本。'
                elif _external(item):
                    preview = '早期模型文件仅供另存。需要配套的查看器和依赖时，可在“历次目录”里还原整套资料。'
                else:
                    preview = self.library.preview(item)
            except StoreError as error:
                preview = str(error)
            self.archive.setPlainText(
                f'{self.material_labels[item.uid]}\n{item.category}　·　{item.created[:19].replace("T", " ")}　·　{item.size:,} 字节\n\n'
                + (preview + '\n\n' if preview else '') + f'资料编号\n{item.uid}\n\nSHA-256\n{item.sha256}')
        else:
            self.title.setText(item.title if item else '')
            self.text.setPlainText(item.text if item else '')
            self.topics.setText(item.topics if item else '')
            self.topics.setCursorPosition(0)
            self.source.setCurrentIndex(self.source.findData(item.source if item else ''))
            self.set_location((item.section, item.paragraph) if item else (0, 0))
            self.enabled.setChecked(bool(item and item.enabled))
            self.delete_button.setEnabled(item is not None)
            self.write_button.setEnabled(item is not None)
            self.compare_button.setEnabled(item is not None)
        self.dirty = False

    def save(self):
        note = CharacterNote(list(NOTE_KINDS)[self.visible_kind], self.title.text().strip(),
                             self.text.toPlainText().strip(), self.topics.text().strip(),
                             self.source.currentData() or '', self.enabled.isChecked(),
                             section=self.location[0], paragraph=self.location[1])
        if self.current:
            note = replace(note, uid=self.current.uid)
        try:
            self.library.update(self.current, note)
            self.refresh(note.uid)
            self.notice.setText('已保存。从下一次相关普通聊天开始试用。' if note.enabled else '已保存为本机草稿。')
        except (ValueError, StoreError) as error:
            self.notice.setText(str(error))

    def delete(self):
        if not self.current or QMessageBox.question(
                self, '删除条目', '删除这个条目？已归档的原件仍会保留。', QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.library.update(self.current, None)
            self.refresh()
        except StoreError as error:
            self.notice.setText(str(error))
