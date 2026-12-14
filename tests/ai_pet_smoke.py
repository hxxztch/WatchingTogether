"""Offline render/interaction checks for the actual 2D sprite and Qt chat panel."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from app import config
from app.ui.ai_assistant import AIAssistantDialog
from app.ui.ai_pet import AIPetWidget
from app.ui.shell import WARM_STYLE


def main():
    app = QApplication([])
    font = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts/msyh.ttc'
    if font.is_file():
        QFontDatabase.addApplicationFont(str(font))
    app.setStyleSheet(WARM_STYLE)
    errors = []
    sys.excepthook = lambda *args: errors.append(args)
    output = Path(tempfile.gettempdir()) / 'watching-together-yachiyo-2d'
    output.mkdir(exist_ok=True)
    sheet = QImage(str(root / 'assets/yachiyo_pet/yachiyo-2d-sprites.png'))
    assert not sheet.isNull() and sheet.hasAlphaChannel()
    assert sheet.pixelColor(0, 0).alpha() == 0
    with patch('app.ui.ai_pet.time.monotonic') as clock:
        clock.return_value = 100.0
        pet = AIPetWidget()
        pet.resize(420, 660)
        pet.show()
        app.processEvents()
        assert len(pet.canvas.frames) == 4
        assert pet.canvas.timer.isActive()
        assert pet.grab().save(str(output / 'yachiyo-2d-idle.png'))
        idle = pet.canvas.grab().toImage()
        clock.return_value = 103.7
        blink = pet.canvas.grab().toImage()
        assert idle != blink
        assert pet.grab().save(str(output / 'yachiyo-2d-blink.png'))
        pet.set_state('speaking')
        assert pet.canvas.grab().toImage() != blink
        assert pet.grab().save(str(output / 'yachiyo-2d-speaking.png'))
        clock.return_value = 108.0
        QTest.qWait(60)
        assert pet._state == 'idle', 'Speech reaction must finish'
        pet.set_state('thinking')
        pet.greet_button.click()
        assert pet.grab().save(str(output / 'yachiyo-2d-happy.png'))
        clock.return_value = 111.0
        QTest.qWait(60)
        assert pet._state == 'thinking', 'Greeting must preserve waiting state'
        pet.pause_button.click()
        still = pet.canvas.grab().toImage()
        clock.return_value = 113.0
        QTest.qWait(60)
        assert not pet.canvas.timer.isActive()
        assert still == pet.canvas.grab().toImage(), 'Pause must produce a static frame'
        pet.pause_button.click()
        assert pet.canvas.timer.isActive()
        pet.hide()
        app.processEvents()
        assert not pet.canvas.timer.isActive(), 'Hidden views must stop repainting'
        pet.show()
        app.processEvents()
        assert pet.canvas.timer.isActive()
        pet.set_state('error')
        QTest.mouseClick(pet.canvas, Qt.LeftButton)
        assert pet._state == 'error'
        pet.close()
    with tempfile.TemporaryDirectory() as directory, patch.object(config, 'CONFIG_PATH', str(Path(directory) / 'config.json')):
        dialog = AIAssistantDialog()
        dialog.show()
        app.processEvents()
        assert dialog.grab().save(str(output / 'yachiyo-2d-chat.png'))
        dialog.close()
    assert not errors, 'Qt event callback raised an exception'
    print('PET-2D-001 PASS: transparent asset, rendered expressions, finite speech reaction.')
    print('PET-2D-002 PASS: greeting preserves request state, pause/resume and hidden timer.')
    print('PET-2D-003 PASS: real chat window renders without WebEngine.')
    print('Preview:', output)


if __name__ == '__main__':
    main()
