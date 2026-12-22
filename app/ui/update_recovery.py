"""Update recovery UI kept separate from checking and downloading releases."""
import os
from pathlib import Path
import sys

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QPushButton, QVBoxLayout, QWidget

from app.update_recovery import Recovery, inspect_recovery, launch_helper
from app.ui.shell import label
from app.version import CLIENT_VERSION


class RecoveryPanel(QWidget):
    exit_requested = Signal()
    resume_check = Signal(bool)

    def __init__(self, parent):
        super().__init__(parent)
        self._process = None
        self._deferred = None
        self._timer = QTimer(self, interval=500)
        self._timer.timeout.connect(self._poll)
        self.message = label("", "subtle", True)
        self.restore = QPushButton("恢复上次更新前的版本")
        self.keep = QPushButton("确认保留当前版本")
        self.restore.clicked.connect(lambda: self._resolve(False))
        self.keep.clicked.connect(lambda: self._resolve(True))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.message)
        buttons = QHBoxLayout()
        buttons.addWidget(self.restore)
        buttons.addWidget(self.keep)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self, check=None):
        if self._process is not None:
            return True
        state = Recovery()
        if getattr(sys, "frozen", False):
            state = inspect_recovery(Path(sys.executable).resolve().parent, CLIENT_VERSION)
        self.setVisible(state.blocked)
        self.message.setText(state.message)
        self.restore.setText("清理未安装的临时文件" if state.kind == "prepared" else "恢复上次更新前的版本")
        self._state = state
        self.restore.setVisible(state.restore)
        self.keep.setVisible(state.keep)
        if state.kind == "active":
            if check is not None:
                self._deferred = check
            self._timer.start()
        else:
            self._timer.stop()
        return state.blocked

    def _resolve(self, keep):
        if self._process is not None or not self.isEnabled():
            return
        selected = self._state
        question = ("确认当前版本可正常使用，并删除旧版恢复备份？" if keep else
                    "将退出客户端并清理上次未完成的更新准备文件，是否继续？" if selected.kind == "prepared" else
                    "将关闭客户端并恢复更新前的程序，个人配置和收藏表情保留。是否继续？")
        if QMessageBox.question(self, "更新恢复", question) != QMessageBox.Yes:
            return
        self.refresh()
        if self._state != selected or (self.keep if keep else self.restore).isHidden():
            return
        args = (["-AcceptCurrent", "-ToVersion", CLIENT_VERSION, "-NoRestart"] if keep else
                ["-Recover", "-TargetProcessId", str(os.getpid())])
        try:
            self._process = launch_helper(Path(sys.executable).resolve().parent, args, recovery=True)
        except (OSError, RuntimeError):
            self.message.setText("无法启动恢复程序。请关闭客户端，运行根目录中的更新修复助手。")
            return
        self.setEnabled(False)
        if keep:
            self.message.setText("正在确认保留当前版本…")
            self._timer.start()
        else:
            self.exit_requested.emit()

    def _poll(self):
        if self._process is not None:
            result = self._process.poll()
            if result is None:
                return
            self._process = None
            self.setEnabled(True)
            if result != 0:
                self.refresh()
                self.message.setText("恢复文件暂无法清理，请稍后重试并查看 crash.log。")
                return
            self._deferred = False
        if not self.refresh() and self._deferred is not None:
            check, self._deferred = self._deferred, None
            self.resume_check.emit(check)

    def stop(self):
        self._timer.stop()
        self._deferred = None
