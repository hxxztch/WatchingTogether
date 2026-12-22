"""Inspect the portable install without modifying a backup or acquiring the update lock."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile

from app.full_update import baseline_entries
from app.runtime import start_update_helper


@dataclass(frozen=True)
class Recovery:
    kind: str = "clear"
    message: str = ""
    restore: bool = False
    keep: bool = False

    @property
    def blocked(self):
        return self.kind != "clear"


_INCOMPLETE = Recovery("incomplete", "恢复数据不完整，已保留原目录。请将完整便携包解压到新目录，"
                       "再复制原目录中的 config.json 和 stickers。")
_VERSION = re.compile(r"(?:beta|test|v)\d+\.\d+\.\d+")
_PREPARATION_FILES = {"state.json", "state.pending.json", "manifest.json", "apply_update.ps1",
                      "recover.cmd", "keep-current.cmd"}


def _linked(path):
    attrs = path.lstat()
    return stat.S_ISLNK(attrs.st_mode) or bool(
        getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _read_record(path):
    if not path.is_file() or _linked(path) or path.stat().st_size > 8 * 1024 ** 2:
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return data if isinstance(data, dict) else {}


def _valid_versions(record):
    return (record.get("schema") == 1 and
            all(_VERSION.fullmatch(str(record.get(key, ""))) for key in ("from_version", "to_version")))


def _probe_lock(path):
    if sys.platform != "win32":
        with path.open("rb"):
            return
    # Python's Windows CRT open() collapses sharing violations into EACCES.
    # Preserve the native code so a real permissions failure is not polled forever.
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_file = kernel.CreateFileW
    open_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                          wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    open_file.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    # GENERIC_READ, share read/write/delete, OPEN_EXISTING. This never creates a lock.
    handle = open_file(str(path), 0x80000000, 7, None, 3, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    close(handle)


def inspect_recovery(install, current):
    """An existing lock file is normal. Only an exclusive open indicates live work."""
    try:
        _probe_lock(install / ".wt-update.lock")
    except FileNotFoundError:
        pass
    except OSError as exc:
        if getattr(exc, "winerror", None) in (32, 33):
            return Recovery("active", "更新程序正在运行，正在等待启动确认和备份清理…")
        return Recovery("unavailable", "无法读取更新状态，请检查安装目录权限后重试。")
    root = install / ".wt-update"
    try:
        try:
            if _linked(root):
                return _INCOMPLETE
        except FileNotFoundError:
            return Recovery()
        entries = list(root.iterdir())
        if any(_linked(path) for path in entries):
            return _INCOMPLETE
        folders = [path for path in entries if path.is_dir()]
        files = {path.name for path in entries if path.is_file()}
        if any(path.name not in ("backup", "stage") for path in folders) or files - _PREPARATION_FILES:
            return _INCOMPLETE
        if not files and all(not any(path.iterdir()) for path in folders):
            return Recovery()  # The installer rechecks this under its exclusive lock.
        state = _read_record(root / "state.json")
        if not _valid_versions(state):
            return _INCOMPLETE
        phase = state.get("phase")
        if phase == "preparing" and state["from_version"] == current:
            if any(any(folder.iterdir()) for folder in folders):
                return Recovery("prepared", "上次更新停在准备阶段，可清理未安装的临时文件。", True)
            return Recovery()  # No application files have been changed yet.
        if phase not in ("installed", "installing"):
            return _INCOMPLETE
        manifest = _read_record(root / "manifest.json")
        if not _valid_versions(manifest) or any(
                state[key] != manifest[key] for key in ("from_version", "to_version")):
            return _INCOMPLETE
        backup = root / "backup"
        for name, digest in baseline_entries(manifest):
            saved = backup / name
            if digest is None:
                if saved.exists():
                    return _INCOMPLETE
            elif not saved.is_file() or _linked(saved):
                return _INCOMPLETE
        message = "上次更新尚未确认。可在这里恢复旧版。"
        if {"recover.cmd", "apply_update.ps1"} <= files:
            message += "客户端打不开时，可关闭程序后运行 .wt-update 文件夹中的 recover.cmd。"
        else:
            message += "也可关闭客户端后运行根目录中的更新修复助手。"
        return Recovery("pending", message, True, phase == "installed" and state["to_version"] == current)
    except (OSError, ValueError, TypeError):
        return _INCOMPLETE


def launch_helper(install, arguments, recovery=False):
    """Hand temporary files to PowerShell only after a successful launch."""
    script = Path(getattr(sys, "_MEIPASS", "")) / "updater" / "apply_update.ps1"
    if recovery and not script.is_file():
        script = install / ".wt-update" / "apply_update.ps1"
    if not script.is_file():
        raise FileNotFoundError("更新程序缺失")
    prefix = "wt-recovery-helper-" if recovery else "wt-update-helper-"
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        helper = folder / "apply_update.ps1"
        shutil.copyfile(script, helper)
        return start_update_helper(["-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                    str(helper), "-InstallDir", str(install), *arguments], folder)
    except Exception:
        shutil.rmtree(str(folder), ignore_errors=True)
        raise
