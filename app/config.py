"""Simple JSON config persistence."""
import json
import os
import sys
import tempfile
import threading
import logging

_lock = threading.RLock()

# Frozen: config.json sits next to the EXE; Source: config.json is at project root
if getattr(sys, "frozen", False):
    CONFIG_PATH = os.path.join(os.path.dirname(sys.executable), "config.json")
else:
    CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.json")

_defaults = {"server": "ws://localhost:9877", "nickname": "", "bili_cookie": "", "bili_uid": "", "bili_uname": "", "update_source": "github"}


def _read_existing() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except FileNotFoundError:
        return dict(_defaults)
    if not isinstance(data, dict):
        raise ValueError('Invalid configuration')
    data = {key: value for key, value in data.items()
            if key not in _defaults or isinstance(value, str)}
    return {**_defaults, **data}


def load() -> dict:
    try:
        return _read_existing()
    except (OSError, ValueError, RecursionError):
        return dict(_defaults)


def save(*, _expected=None, **kwargs):
    # Replace only after a complete write: interruption must not truncate login data.
    with _lock:
        temporary = None
        guard = None
        try:
            # The desktop client can run in more than one process. Serialize
            # read/modify/replace as well as each process's own threads.
            if os.name == 'nt':
                from PySide6.QtCore import QLockFile
                guard = QLockFile(os.path.abspath(CONFIG_PATH) + '.lock')
                if not guard.tryLock(750):
                    return False
            # Display defaults are never the basis for rewriting an unreadable profile.
            data = _read_existing()
            if _expected is not None and any(data.get(k) != v for k, v in _expected.items()):
                return False
            data.update(kwargs)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                             dir=os.path.dirname(os.path.abspath(CONFIG_PATH)),
                                             prefix=".film-config-", suffix=".tmp") as f:
                temporary = f.name
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary, CONFIG_PATH)
            return True
        except (OSError, ValueError, RecursionError) as exc:
            logging.warning("Config could not be saved: %s", type(exc).__name__)
            return False
        finally:
            if temporary and os.path.exists(temporary):
                try:
                    os.unlink(temporary)
                except OSError:
                    logging.warning("Temporary config could not be removed")
            if guard is not None and guard.isLocked():
                guard.unlock()
