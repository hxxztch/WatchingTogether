"""Offline render/interaction checks for the layered 2D rig and Qt chat panel."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFontDatabase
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
    with patch('app.ui.ai_pet.time.monotonic') as clock:
        clock.return_value = 100.0
        pet = AIPetWidget()
        pet.resize(420, 660)
        pet.show()
        app.processEvents()
        assert pet.canvas.timer.isActive()
        assert pet.grab().save(str(output / 'yachiyo-2d-idle.png'))
        idle = pet.canvas.grab().toImage()
        clock.return_value = 103.7
        assert pet.canvas.motion.sample(3.7).blink == 1.
        blink = pet.canvas.grab().toImage()
        assert idle != blink
        assert pet.grab().save(str(output / 'yachiyo-2d-blink.png'))
        pet.set_state('speaking', '我想看电影呀。')
        clock.return_value = 103.79
        assert pet.canvas.motion.sample(3.79).mouth > .5
        assert pet.canvas.motion.sample(4.1).offer > .9
        assert pet.canvas.grab().toImage() != blink
        assert pet.grab().save(str(output / 'yachiyo-2d-speaking.png'))
        clock.return_value = 108.0
        QTest.qWait(60)
        assert pet._state == 'idle', 'Speech reaction must finish'
        pet.set_state('thinking')
        clock.return_value = 108.6
        assert pet.canvas.motion.sample(8.6).chin == 1.
        assert pet.grab().save(str(output / 'yachiyo-2d-thinking.png'))
        pet.greet_button.click()
        clock.return_value = 109.1
        assert pet.canvas.motion.sample(9.1).joy == 1.
        assert pet.canvas.motion.sample(9.1).wave == 1.
        assert pet.grab().save(str(output / 'yachiyo-2d-happy.png'))
        clock.return_value = 111.0
        QTest.qWait(60)
        assert pet._state == 'thinking', 'Greeting must preserve waiting state'
        assert pet.canvas.motion.sample(11.).chin == 1.
        pet.pause_button.click()
        still = pet.canvas.grab().toImage()
        clock.return_value = 113.0
        QTest.qWait(60)
        assert not pet.canvas.timer.isActive()
        assert still == pet.canvas.grab().toImage(), 'Pause must produce a static frame'
        pet.zoom_button.click()
        assert pet.canvas.close_up and still != pet.canvas.grab().toImage()
        assert pet.grab().save(str(output / 'yachiyo-2d-close.png'))
        pet.zoom_button.click()
        pet.pause_button.click()
        assert pet.canvas.timer.isActive()
        QTest.mouseMove(pet.canvas, QPoint(15, 100))
        clock.return_value = 113.4
        assert pet.canvas.motion.sample(pet.canvas._now()).gaze_x < -.65
        pet.hide()
        app.processEvents()
        assert not pet.canvas.timer.isActive(), 'Hidden views must stop repainting'
        pet.show()
        app.processEvents()
        assert pet.canvas.timer.isActive()
        pet.set_state('error')
        clock.return_value = 114.4
        assert pet.canvas.motion.sample(pet.canvas._now()).cry == 1.
        QTest.mouseClick(pet.canvas, Qt.LeftButton)
        assert pet._state == 'error'
        assert pet.canvas.motion.sample(pet.canvas._now()).cry == 0.
        pet.set_state('thinking')
        pet.cry_button.click()
        clock.return_value = 115.3
        crying = pet.canvas.motion.sample(pet.canvas._now())
        assert crying.cry == crying.blink == 1. and crying.joy == 0.
        assert crying.hug > .7 and crying.tilt < -12.
        pet.zoom_button.click()
        assert pet.grab().save(str(output / 'yachiyo-2d-cry.png'))
        clock.return_value = 117.6
        assert pet.canvas.motion.sample(pet.canvas._now()).cry == 0.
        assert pet._state == 'thinking', 'Tears must preserve the underlying request'
        pet.set_state('idle')
        clock.return_value = 127.
        assert pet.canvas.motion.sample(pet.canvas._now()).stretch == 1.
        assert pet.grab().save(str(output / 'yachiyo-2d-stretch.png'))
        pet.set_state('thinking')
        assert pet.canvas.motion.sample(pet.canvas._now()).stretch == 1.
        clock.return_value = 127.6
        assert pet.canvas.motion.sample(pet.canvas._now()).chin == 1.
        pet.close()
    with tempfile.TemporaryDirectory() as directory, patch.object(config, 'CONFIG_PATH', str(Path(directory) / 'config.json')):
        dialog = AIAssistantDialog()
        dialog.show()
        app.processEvents()
        assert dialog.grab().save(str(output / 'yachiyo-2d-chat.png'))
        dialog.close()
    assert not errors, 'Qt event callback raised an exception'
    print('PET-2D-001 PASS: gaze, close-up, rendered expressions, finite speech reaction.')
    print('PET-2D-002 PASS: greeting preserves request state, pause/resume and hidden timer.')
    print('PET-2D-003 PASS: real chat window renders without WebEngine.')
    print('Preview:', output)


if __name__ == '__main__':
    main()
