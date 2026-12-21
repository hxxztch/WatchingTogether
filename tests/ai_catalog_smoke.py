"""Round-trip a disposable project from the author window. Never use the real library."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from app.ai_author import CATALOG
from app.ui.ai_author import AuthorDialog
from app.ui.shell import WARM_STYLE
from tools.yachiyo_studio import register


def main():
    app = QApplication([])
    app.setStyleSheet(WARM_STYLE)
    failures = []
    sys.excepthook = lambda *exc: failures.append(exc[1])

    def finish(button):
        button.click()
        assert window.worker and not window.isEnabled()
        window.reject()
        assert window.isVisible()
        assert window.worker.wait(10000)
        app.processEvents()
        if failures:
            raise failures[0]
        assert window.worker is None and window.isEnabled()

    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, LOCALAPPDATA=folder):
        root = Path(folder) / 'project'
        register()
        for name in ('assets/ai/yachiyo_knowledge.json', 'assets/ai/yachiyo_baseline.json',
                     'assets/ai/yachiyo_dialogue_examples.json', 'docs/prototypes/yachiyo-3d/viewer.html',
                     'docs/prototypes/yachiyo-3d/vendor/LICENSE-three.txt', 'docs/nuwa-yachiyo/references/voice.md'):
            file = root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b'synthetic original')
        voice = root / 'docs/nuwa-yachiyo/references/voice.md'
        window = AuthorDialog()
        window.show()
        assert not window.project_buttons.isVisible()
        window.tabs.setCurrentIndex(2)
        assert window.project_buttons.isVisible() and not window.catalogs_button.isEnabled()
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
            window.snapshot_button.click()
            assert window.worker is None and not window.library.materials()
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes), \
                patch('tools.yachiyo_studio.ROOT', root), patch('tools.yachiyo_studio.archive_base_sources', return_value=0):
            finish(window.snapshot_button)
            first = window.current
            assert (first.name, first.category) == CATALOG
            assert '5 份' in window.notice.text() and '跳过小说原句' in window.notice.text()
            assert window.source.findData(first.uid) == -1
            assert not window.derive.isEnabled() and not window.open_source.isEnabled()
            assert '还原整套' in window.restore.text() and window.restore.isEnabled()
            assert 'vendor/LICENSE-three.txt' in window.archive.toPlainText()
            assert 'synthetic original' not in window.archive.toPlainText()
            voice.write_bytes(b'replacement')
            finish(window.snapshot_button)
            second = window.current
            assert second.uid != first.uid
            voice.write_bytes(b'synthetic original')
            finish(window.snapshot_button)
            assert window.current.uid == first.uid and '相同版本' in window.notice.text()
        window.filter.setText('viewer.html')
        assert not window.open_source.isEnabled() and '早期模型' in window.archive.toPlainText()
        window.catalogs_button.click()
        assert sum(not window.items.item(i).isHidden() for i in range(window.items.count())) == 2
        assert window.catalogs_button.text() == '全部原件' and not window.open_source.isVisible()
        window.catalogs_button.click()
        assert window.catalogs_button.text() == '历次目录' and not window.filter.text()
        assert all(not window.items.item(i).isHidden() for i in range(window.items.count()))
        window.catalogs_button.click()
        window.items.setCurrentRow(window.rows.index(first))
        with patch.object(QFileDialog, 'getExistingDirectory', return_value=''):
            window.restore.click()
            assert not window.worker
        with patch.object(QFileDialog, 'getExistingDirectory', return_value=folder):
            finish(window.restore)
            assert '已还原 5 份' in window.notice.text()
            recovered = next(Path(folder).glob('八千代项目资料-*/docs/nuwa-yachiyo/references/voice.md'))
            assert recovered.read_bytes() == b'synthetic original'
            recovered.write_bytes(b'local edit')
            finish(window.restore)
            assert '新目录' in window.notice.text() and recovered.read_bytes() == b'local edit'
            window.items.setCurrentRow(window.rows.index(second))
            finish(window.restore)
            assert {file.read_bytes() for file in Path(folder).glob(
                '八千代项目资料-*/docs/nuwa-yachiyo/references/voice.md')} == {b'local edit', b'replacement'}
        assert not window.library.notes() and not window.library.samples()
        window.close()
        assert not failures
    print('Author project window passed. Cancel, preserve original, recover version and refuse overwrite.')


if __name__ == '__main__':
    try:
        main()
    finally:
        sys.excepthook = sys.__excepthook__
