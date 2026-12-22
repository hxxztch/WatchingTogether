"""Background file checks and preparation for the portable updater."""
from pathlib import Path
import shutil
import tempfile
import zipfile

from PySide6.QtCore import QThread


class ResumeWorker(QThread):
    def __init__(self, path, parts, parent):
        super().__init__(parent)
        self.path, self.parts = path, parts
        self.result = None
        self.error = ''

    def run(self):
        try:
            from app.download_resume import resume_state
            self.result = resume_state(self.path, self.parts, self.isInterruptionRequested)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


class FullUpdateWorker(QThread):
    def __init__(self, package, install, current, target, digest, parent=None):
        super().__init__(parent)
        self.arguments = package, install, current, target, digest
        self.directory = self.output = None
        self.invalid_package = False
        self.error = ''

    def run(self):
        try:
            from app.full_update import prepare_full_update
            self.directory = Path(tempfile.mkdtemp(prefix='wt-full-update-'))
            self.output = self.directory / 'portable.delta.zip'
            prepare_full_update(*self.arguments, self.output, cancelled=self.isInterruptionRequested)
        except Exception as exc:
            self.invalid_package = isinstance(exc, (ValueError, zipfile.BadZipFile))
            self.error = str(exc) or type(exc).__name__
            self.cleanup()

    def cleanup(self):
        if self.directory is not None:
            shutil.rmtree(str(self.directory), ignore_errors=True)
            self.directory = None


class DeltaCheckWorker(QThread):
    def __init__(self, arguments, parent):
        super().__init__(parent)
        self.arguments = arguments
        self.matches = False
        self.invalid_package = False
        self.error = ''

    def run(self):
        try:
            from app.full_update import delta_matches_install
            self.matches = delta_matches_install(*self.arguments, cancelled=self.isInterruptionRequested)
        except Exception as exc:
            self.invalid_package = isinstance(exc, (ValueError, zipfile.BadZipFile))
            self.error = str(exc) or type(exc).__name__
