"""Version controls for the active GitHub update source."""
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from zipfile import BadZipFile

from PySide6.QtCore import QObject, QStandardPaths, QTimer, QUrl, Signal, QThread, QLockFile
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import (QNetworkAccessManager, QNetworkProxyFactory,
                               QNetworkReply, QNetworkRequest)
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox,
                               QHBoxLayout, QPlainTextEdit, QPushButton, QTextEdit,
                               QVBoxLayout, QWidget, QMessageBox)

from app.updates import (SOURCES, DEFAULT_SOURCE, GITEE_PAUSED_MESSAGE, CHANNELS, channel_for_version,
                         decode_release_feed, find_update, valid_download_url)
from app.config import load, save
from app.version import CLIENT_VERSION
from app.diagnostics import record_action, recent_actions
from app.runtime import configure_qt_tls, start_update_helper
from app.ui.shell import card, label


def response_header(reply, name):
    try:
        return bytes(reply.rawHeader(name))
    except TypeError:
        return bytes(reply.rawHeader(name.encode('ascii')))


class ResumeWorker(QThread):
    def __init__(self, path, parts, parent):
        super().__init__(parent)
        self.path, self.parts = path, parts
        self.result = None
        self.error = ''

    def run(self):
        from app.download_resume import resume_state
        try:
            self.result = resume_state(self.path, self.parts, self.isInterruptionRequested)
        except (OSError, ValueError) as exc:
            self.error = str(exc)


class FullUpdateWorker(QThread):
    def __init__(self, package, install, current, target, digest, parent=None):
        super().__init__(parent)
        self.arguments = package, install, current, target, digest
        self.directory = Path(tempfile.mkdtemp(prefix='wt-full-update-'))
        self.output = self.directory / 'portable.delta.zip'
        self.error = ''

    def run(self):
        try:
            from app.full_update import prepare_full_update
            prepare_full_update(*self.arguments, self.output, cancelled=self.isInterruptionRequested)
        except Exception as exc:
            self.error = str(exc)
            shutil.rmtree(str(self.directory), ignore_errors=True)


class DeltaCheckWorker(QThread):
    def __init__(self, arguments, parent):
        super().__init__(parent)
        self.arguments = arguments
        self.matches = False
        self.error = ''

    def run(self):
        try:
            from app.full_update import delta_matches_install
            self.matches = delta_matches_install(*self.arguments, cancelled=self.isInterruptionRequested)
        except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError, BadZipFile) as exc:
            self.error = str(exc)


class SettingsPage(QWidget):
    update_available = Signal(str)
    assistant_owner = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tls_ready = configure_qt_tls()
        QNetworkProxyFactory.setUseSystemConfiguration(True)
        self._network = QNetworkAccessManager(self)
        self._check_reply = None
        self._check_source = ""
        self._manifest_reply = None
        self._download_reply = None
        self._download_retry = QTimer(self, singleShot=True)
        self._download_retry.timeout.connect(self._retry_download_part)
        self._output = None
        self._partial = None
        self._download_lock = None
        self._resume_worker = None
        self._retain_partial = False
        self._target = None
        self._hash = None
        self._release = None
        self._download_is_delta = False
        self._force_full = False
        self._expected_digest = ""
        self._manifest_redirects = 0
        self._download_redirects = 0
        self._automatic = False
        self._closing = False
        self._downloading = False
        self._prepare_worker = None
        self._recovery_process = None
        self._recovery_timer = QTimer(self, interval=500)
        self._recovery_timer.timeout.connect(self._poll_recovery)
        self._channel = load().get('update_channel', channel_for_version(CLIENT_VERSION))
        if not isinstance(self._channel, str) or self._channel not in CHANNELS:
            self._channel = channel_for_version(CLIENT_VERSION)
        self._source = load().get('update_source', DEFAULT_SOURCE)
        if self._source not in SOURCES:
            self._source = DEFAULT_SOURCE

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 26, 32, 24)
        layout.setSpacing(22)
        layout.addWidget(label("设置", "heading"))
        ai_card, ai_layout = card('八千代 · AI 助手')
        ai_layout.addWidget(label('八千代可以帮你管理房间和播放视频。填好 API Key 就能聊天，可在“成长记录”里管理记忆和交流习惯。', 'subtle', True))
        self.ai_button = QPushButton('和八千代聊天')
        self.ai_button.clicked.connect(self._open_ai_assistant)
        ai_layout.addWidget(self.ai_button)
        layout.addWidget(ai_card)
        version_card, version_layout = card("版本更新")
        version_row = QHBoxLayout()
        version_row.addWidget(label("当前版本：" + CLIENT_VERSION, "cardTitle"))
        version_row.addStretch()
        self.changelog_button = QPushButton("更新日志")
        self.changelog_button.clicked.connect(self.show_changelog)
        version_row.addWidget(self.changelog_button)
        version_layout.addLayout(version_row)
        channel_row = QHBoxLayout()
        channel_row.addWidget(label('更新通道'))
        self.channel_combo = QComboBox()
        for key, title in CHANNELS.items():
            self.channel_combo.addItem(title, key)
        self.channel_combo.setCurrentIndex(self.channel_combo.findData(self._channel))
        self.channel_combo.currentIndexChanged.connect(self._change_channel)
        channel_row.addWidget(self.channel_combo)
        channel_row.addStretch()
        version_layout.addLayout(channel_row)
        version_layout.addWidget(label('切换版本通道时会保留配置和收藏表情。', 'subtle', True))
        source_row = QHBoxLayout()
        source_row.addWidget(label('更新源'))
        self.source_combo = QComboBox()
        for key, provider in SOURCES.items():
            self.source_combo.addItem(provider.name + ('（默认）' if key == DEFAULT_SOURCE else ''), key)
        self.source_combo.setCurrentIndex(self.source_combo.findData(self._source))
        self.source_combo.currentIndexChanged.connect(self._change_source)
        source_row.addWidget(self.source_combo)
        source_row.addStretch()
        version_layout.addLayout(source_row)
        self.status = label(GITEE_PAUSED_MESSAGE if self._source == 'gitee' else '尚未检查更新', "subtle", True)
        version_layout.addWidget(self.status)
        self.recovery_status = label('', 'subtle', True)
        version_layout.addWidget(self.recovery_status)
        recovery_row = QHBoxLayout()
        self.recover_button = QPushButton('恢复上次更新前的版本')
        self.keep_version_button = QPushButton('确认保留当前版本')
        self.recover_button.clicked.connect(lambda: self._resolve_recovery(False))
        self.keep_version_button.clicked.connect(lambda: self._resolve_recovery(True))
        recovery_row.addWidget(self.recover_button)
        recovery_row.addWidget(self.keep_version_button)
        recovery_row.addStretch()
        version_layout.addLayout(recovery_row)
        self._refresh_recovery()
        self.release_label = label("", "subtle", True)
        self.release_label.hide()
        version_layout.addWidget(self.release_label)
        self.diff_files = QTextEdit()
        self.diff_files.setReadOnly(True)
        self.diff_files.setMaximumHeight(220)
        self.diff_files.hide()
        version_layout.addWidget(self.diff_files)

        actions = QHBoxLayout()
        self.check_button = QPushButton("检查更新")
        self.check_button.clicked.connect(self.check_updates)
        actions.addWidget(self.check_button)
        self.download_button = QPushButton("下载更新")
        self.download_button.setObjectName("primary")
        self.download_button.hide()
        self.download_button.clicked.connect(self.download_update)
        actions.addWidget(self.download_button)
        self.install_button = QPushButton("安装更新并重启")
        self.install_button.setObjectName("primary")
        self.install_button.hide()
        self.install_button.clicked.connect(self.install_update)
        actions.addWidget(self.install_button)
        self.release_button = QPushButton('查看 ' + SOURCES[self._source].name + ' 发布页')
        self.release_button.clicked.connect(self.open_release)
        self.release_button.setVisible(self._source == 'github')
        actions.addWidget(self.release_button)
        actions.addStretch()
        version_layout.addLayout(actions)

        self.folder_button = QPushButton("打开下载文件夹")
        self.folder_button.hide()
        self.folder_button.clicked.connect(self.open_download_folder)
        version_layout.addWidget(self.folder_button)
        version_layout.addWidget(label(
            "便携版优先使用差异包；跨通道无对应差异包时使用完整包安装。源码运行时仅下载，不覆盖源码。",
            "subtle", True))
        layout.addWidget(version_card)
        layout.addStretch()

    def _open_ai_assistant(self):
        from app.ui.ai_assistant import AIAssistantDialog
        dialog = AIAssistantDialog(self, owner=self.assistant_owner)
        dialog.exec()
        dialog.deleteLater()

    def _refresh_recovery(self):
        root = Path(sys.executable).resolve().parent / '.wt-update'
        pending = bool(getattr(sys, 'frozen', False) and root.exists())
        state = {}
        if pending:
            try:
                state = json.loads((root / 'state.json').read_text(encoding='utf-8-sig'))
                if not isinstance(state, dict):
                    state = {}
            except (OSError, ValueError):
                pass
        self.recovery_status.setVisible(pending)
        self.recovery_status.setText('上次更新尚未确认。可恢复旧版；程序打不开时，请关闭客户端并运行安装目录 .wt-update 文件夹中的 recover.cmd。')
        self.recover_button.setVisible(pending)
        self.keep_version_button.setVisible(pending and state.get('phase') == 'installed'
                                           and state.get('to_version') == CLIENT_VERSION)
        return pending

    def _resolve_recovery(self, keep):
        if self._recovery_process or self._prepare_worker or self._downloading:
            return
        question = ('确认当前版本可正常使用，并删除旧版恢复备份？' if keep else
                    '将关闭当前客户端并恢复上次更新前的程序，个人配置和收藏表情保留。是否继续？')
        if QMessageBox.question(self, '更新恢复', question) != QMessageBox.Yes:
            return
        root = Path(sys.executable).resolve().parent
        try:
            helper_dir = Path(tempfile.mkdtemp(prefix='wt-recovery-helper-'))
            helper = helper_dir / 'apply_update.ps1'
            shutil.copyfile(root / '.wt-update/apply_update.ps1', helper)
            args = ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(helper),
                    '-InstallDir', str(root)]
            if keep:
                args += ['-AcceptCurrent', '-ToVersion', CLIENT_VERSION, '-NoRestart']
            else:
                args += ['-Recover', '-TargetProcessId', str(os.getpid())]
            self._recovery_process = start_update_helper(args, helper_dir)
        except OSError:
            self.status.setText('无法启动恢复程序，请使用安装目录中的恢复入口。')
            return
        if keep:
            self.recover_button.setEnabled(False)
            self.keep_version_button.setEnabled(False)
            self._recovery_timer.start()
        else:
            self.window().close()
            QApplication.quit()

    def _poll_recovery(self):
        result = self._recovery_process.poll()
        if result is None:
            return
        self._recovery_timer.stop()
        self._recovery_process = None
        self.recover_button.setEnabled(True)
        self.keep_version_button.setEnabled(True)
        self._refresh_recovery()
        self.status.setText('已保留当前版本。' if result == 0 else '恢复文件暂无法清理，请稍后重试并查看 crash.log。')

    def show_changelog(self):
        root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[2]))
        try:
            notes = (root / 'assets' / 'release_notes.txt').read_text(encoding='utf-8')
        except (OSError, UnicodeError):
            notes = '更新日志暂不可用。'
        dialog = QDialog(self)
        try:
            dialog.setWindowTitle('更新日志')
            dialog.resize(560, 360)
            layout = QVBoxLayout(dialog)
            entries = QPlainTextEdit(dialog)
            entries.setReadOnly(True)
            entries.setPlainText(notes)
            layout.addWidget(entries)
            buttons = QDialogButtonBox(dialog)
            close = buttons.addButton('关闭', QDialogButtonBox.RejectRole)
            close.setDefault(True)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _change_channel(self, *_):
        selected = self.channel_combo.currentData()
        if selected == self._channel:
            return
        if self._downloading or self._prepare_worker or not save(update_channel=selected):
            self.channel_combo.blockSignals(True)
            self.channel_combo.setCurrentIndex(self.channel_combo.findData(self._channel))
            self.channel_combo.blockSignals(False)
            self.status.setText('更新通道未能保存，请稍后重试。')
            return
        self._channel = selected
        self._reset_selection()

    def _change_source(self, *_):
        selected = self.source_combo.currentData()
        if selected == self._source:
            return
        if self._downloading or self._prepare_worker or not save(update_source=selected):
            self.source_combo.blockSignals(True)
            self.source_combo.setCurrentIndex(self.source_combo.findData(self._source))
            self.source_combo.blockSignals(False)
            self.status.setText('更新源未能保存，请检查配置目录权限。')
            return
        self._source = selected
        self.release_button.setText('查看 ' + SOURCES[selected].name + ' 发布页')
        self.release_button.setVisible(selected == 'github')
        self._reset_selection()

    def _reset_selection(self):
        for attr in ('_check_reply', '_manifest_reply'):
            reply = getattr(self, attr)
            setattr(self, attr, None)
            if reply is not None:
                reply.abort()
        self._release = self._target = None
        self._download_is_delta = False
        self._force_full = False
        for control in (self.release_label, self.diff_files, self.download_button,
                        self.install_button, self.folder_button):
            control.hide()
        self.update_available.emit('')
        self.check_updates()

    def _request(self, url, timeout):
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"User-Agent", b"WatchingTogether-Updater")
        request.setRawHeader(b"Accept", b"application/json")
        request.setAttribute(QNetworkRequest.RedirectPolicyAttribute,
                             QNetworkRequest.ManualRedirectPolicy)
        request.setTransferTimeout(timeout)
        return request

    def _redirect_target(self, reply, redirects):
        status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        if status not in (301, 302, 303, 307, 308):
            return None
        target = reply.attribute(QNetworkRequest.RedirectionTargetAttribute)
        if not isinstance(target, QUrl) or target.isEmpty():
            raise ValueError("更新源未提供下载跳转地址")
        url = reply.url().resolved(target)
        if redirects >= 5 or not valid_download_url(url.toString(), self._source, redirect=True):
            raise ValueError("更新源返回了不安全的下载跳转")
        return url

    def check_updates(self, automatic=False):
        if self._closing or self._check_reply is not None or self._downloading or self._prepare_worker:
            return
        if self._refresh_recovery():
            self.status.setText('请先处理上次未完成的更新，再检查新版本。')
            return
        if self._source == 'gitee':
            self.check_button.setEnabled(True)
            self.status.setText(GITEE_PAUSED_MESSAGE)
            return
        if not self._tls_ready:
            self.status.setText('Windows 安全连接组件不可用，请重新解压完整客户端，或从发布页手动下载。')
            return
        self.check_button.setEnabled(False)
        self._automatic = automatic is True
        record_action("update.check", automatic=self._automatic)
        self.status.setText('正在从 ' + SOURCES[self._source].name + ' 检查更新…')
        self._start_check(SOURCES[self._source].feed_url, 'static_feed')

    def _start_check(self, url, source):
        self._check_source = source
        reply = self._network.get(self._request(url, 12000))
        self._check_reply = reply
        reply.finished.connect(lambda: self._finish_check(reply))

    def _finish_check(self, reply):
        if reply is not self._check_reply:
            reply.deleteLater()
            return
        self._check_reply = None
        self.check_button.setEnabled(True)
        if self._closing:
            reply.deleteLater()
            return
        try:
            if reply.error() != QNetworkReply.NoError:
                raise OSError(reply.errorString())
            status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
            if status != 200:
                raise OSError("HTTP {}".format(status))
            releases = json.loads(bytes(reply.readAll()).decode("utf-8"))
            releases = decode_release_feed(releases, self._source, api=self._check_source == 'api')
            self._release = find_update(releases, source=self._source, channel=self._channel)
            logging.info("Update check success source=%s latest=%s", self._source + ':' + self._check_source,
                         self._release.tag if self._release else "current")
            if self._release is None:
                self.status.setText('已是当前通道的最新版本' if self._channel == channel_for_version(CLIENT_VERSION)
                                    else '所选通道暂未发布可用版本，请稍后重试。')
                self.release_label.hide()
                self.diff_files.hide()
                self.download_button.hide()
                self.install_button.hide()
                self.update_available.emit("")
            else:
                switching = self._channel != channel_for_version(CLIENT_VERSION)
                self.status.setText(('可切换至：' if switching else '发现新版本：') + self._release.tag)
                self.diff_files.hide()
                self.install_button.hide()
                has_delta = bool(getattr(sys, "frozen", False) and self._release.delta_url and not self._force_full)
                self.release_label.setText("可用差异包：" + self._release.delta_name if has_delta else
                                           "完整便携包：" + self._release.asset_name)
                self.release_label.show()
                self.download_button.setText("下载差异更新" if has_delta else "下载完整便携包")
                self.download_button.show()
                self.update_available.emit(self._release.tag)
                if self._release.manifest_url:
                    self._load_manifest()
                if has_delta and self._automatic and not switching:
                    self.download_update()
        except (OSError, ValueError, TypeError, KeyError) as exc:
            status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
            logging.warning("Update check failed source=%s http=%s error=%s recent_actions=%s",
                            self._check_source, status, exc, recent_actions())
            if self._check_source == "static_feed":
                record_action("update.check_fallback")
                self.check_button.setEnabled(False)
                self._start_check(SOURCES[self._source].api_url, 'api')
                return
            remaining = response_header(reply, 'X-RateLimit-Remaining')
            if status in (403, 429) and remaining == b"0":
                self.status.setText(SOURCES[self._source].name + ' 检查请求受限，请稍后再试。')
            elif status:
                self.status.setText("检查失败（HTTP {}），请稍后重试。".format(status))
            else:
                self.status.setText("检查失败，请确认网络连接后重试。")
        finally:
            reply.deleteLater()

    def _load_manifest(self):
        if self._manifest_reply is not None:
            self._manifest_reply.abort()
        self._manifest_redirects = 0
        reply = self._network.get(self._request(self._release.manifest_url, 12000))
        self._manifest_reply = reply
        reply.finished.connect(lambda: self._finish_manifest(reply))

    def _finish_manifest(self, reply):
        if reply is not self._manifest_reply:
            reply.deleteLater()
            return
        if not self._closing:
            try:
                target = self._redirect_target(reply, self._manifest_redirects)
                if target is not None:
                    self._manifest_redirects += 1
                    next_reply = self._network.get(self._request(target, 12000))
                    self._manifest_reply = next_reply
                    next_reply.finished.connect(lambda: self._finish_manifest(next_reply))
                    reply.deleteLater()
                    return
            except ValueError as exc:
                logging.warning("Invalid update manifest redirect: %s", exc)
                self._manifest_reply = None
                reply.deleteLater()
                return
        self._manifest_reply = None
        if not self._closing and reply.error() == QNetworkReply.NoError:
            try:
                manifest = json.loads(bytes(reply.readAll()).decode("utf-8"))
                if (manifest.get("from_version") == CLIENT_VERSION and
                        manifest.get("to_version") == self._release.tag):
                    changed = [item["path"] for item in manifest["files"]]
                    removed = [item["path"] for item in manifest["removed"]]
                    self.diff_files.setPlainText("更新文件（{}）：\n{}\n\n移除文件（{}）：\n{}".format(
                        len(changed), "\n".join(changed) or "无",
                        len(removed), "\n".join(removed) or "无"))
                    self.diff_files.show()
            except (ValueError, TypeError, KeyError):
                logging.warning("Invalid update manifest")
        reply.deleteLater()

    def download_update(self):
        if self._closing or self._downloading or self._prepare_worker or self._release is None:
            return
        if self._source == 'gitee':
            self.status.setText(GITEE_PAUSED_MESSAGE)
            return
        self._download_is_delta = bool(getattr(sys, "frozen", False) and self._release.delta_url and not self._force_full)
        record_action("update.download", version=self._release.tag,
                      kind="delta" if self._download_is_delta else "full")
        self.install_button.hide()
        asset_name = self._release.delta_name if self._download_is_delta else self._release.asset_name
        self._expected_digest = self._release.delta_digest if self._download_is_delta else self._release.digest
        if not re.fullmatch(r'sha256:[a-fA-F0-9]{64}', self._expected_digest):
            self.status.setText('更新包缺少 SHA256 校验值，请从所选更新源的发布页获取。')
            return
        folder = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        directory = Path(folder or str(Path.home() / "Downloads")) / "WatchingTogether"
        try:
            directory.mkdir(parents=True, exist_ok=True)
            self._target = directory / asset_name
            self._partial = directory / (asset_name + '.part-' + self._expected_digest[7:].lower())
            self._download_lock = QLockFile(str(self._partial) + '.lock')
            self._download_lock.setStaleLockTime(0)
            if not self._download_lock.tryLock(0):
                self.status.setText('另一个客户端正在下载此版本，请稍后重试。')
                self._download_lock = None
                return
            self._output = self._partial.open('r+b' if self._partial.exists() else 'w+b')
        except OSError as exc:
            logging.warning("Update download could not start: %s", exc)
            self.status.setText("无法创建下载文件，请检查下载目录。")
            if self._download_lock:
                self._download_lock.unlock()
                self._download_lock = None
            return
        self._hash = hashlib.sha256()
        self._parts = self._release.download_parts(self._download_is_delta)
        self._part_index = 0
        self._downloading = True
        self._retain_partial = False
        self.download_button.setEnabled(False)
        self.source_combo.setEnabled(False)
        self.channel_combo.setEnabled(False)
        self.check_button.setEnabled(False)
        prefix = '本机文件与差异包不匹配，正在下载完整包：' if self._force_full else '正在下载 '
        self.status.setText(prefix + asset_name + '…')
        self._resume_worker = ResumeWorker(self._partial, self._parts, self)
        self._resume_worker.finished.connect(self._resume_ready)
        self._resume_worker.start()

    def _resume_ready(self):
        worker, self._resume_worker = self._resume_worker, None
        worker.deleteLater()
        if self._closing or worker.error:
            self._retain_partial = True
            self._cleanup_download()
            if not self._closing:
                self.status.setText('无法读取已下载文件，请检查下载目录后重试。')
            return
        state = worker.result
        self._part_index, self._part_start = state['index'], state['start']
        self._hash_before_part, self._hash = state['before'], state['total']
        self._part_hash, self._part_bytes = state['digest'], state['count']
        self._download_attempt = 0
        try:
            self._output.seek(self._part_start + self._part_bytes)
            self._output.truncate()
        except OSError as exc:
            self._retain_partial = True
            self.status.setText('无法恢复下载进度，请检查下载目录后重试。')
            logging.warning('Download resume failed: %s', exc)
            self._cleanup_download()
            return
        if state['complete'] and self._hash.hexdigest() == self._expected_digest[7:].lower():
            self._complete_download()
        else:
            self._retry_download_part()

    def _complete_download(self):
        try:
            self._output.close()
            self._output = None
            os.replace(str(self._partial), str(self._target))
            self.status.setText('下载完成：' + self._target.name)
            self.folder_button.show()
            self.install_button.setVisible(bool(getattr(sys, 'frozen', False)))
        except OSError as exc:
            self._retain_partial = True
            self.status.setText('无法保存更新包，请检查下载目录后重试。')
            logging.warning('Update archive rename failed: %s', exc)
        finally:
            self._cleanup_download()

    def _start_part(self):
        self._part_start = self._output.tell()
        self._hash_before_part = self._hash.copy()
        self._download_attempt = 0
        self._reset_part_bytes()
        self._retry_download_part()

    def _reset_part_bytes(self):
        self._output.seek(self._part_start)
        self._output.truncate()
        self._hash = self._hash_before_part.copy()
        self._part_hash = hashlib.sha256()
        self._part_bytes = 0

    def _retry_download_part(self):
        if self._closing or not self._downloading:
            return
        self._download_redirects = 0
        part = self._parts[self._part_index]
        try:
            if not part.size or self._part_bytes >= part.size:
                self._reset_part_bytes()
            self._start_download_request(part.url)
        except OSError as exc:
            self.status.setText('下载失败：' + str(exc))
            self._cleanup_download()

    def _start_download_request(self, url):
        request = self._request(url, 120000)
        request.setRawHeader(b'Accept', b'application/octet-stream')
        request.setRawHeader(b'Accept-Encoding', b'identity')
        self._request_offset = self._part_bytes
        self._response_validated = False
        self._download_error = ''
        if self._request_offset:
            request.setRawHeader(b'Range', ('bytes={}-'.format(self._request_offset)).encode('ascii'))
        reply = self._network.get(request)
        self._download_reply = reply
        reply.readyRead.connect(lambda: self._read_download(reply))
        reply.downloadProgress.connect(lambda received, total: self._download_progress(reply, received, total))
        reply.finished.connect(lambda: self._finish_download(reply))

    def _read_download(self, reply):
        if reply is not self._download_reply or self._output is None:
            return
        status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        if status not in (200, 206) or self._download_error:
            reply.readAll()
            return
        try:
            expected_size = self._parts[self._part_index].size
            if not self._response_validated:
                if status == 206:
                    header = response_header(reply, 'Content-Range')
                    expected_range = 'bytes {}-{}/{}'.format(self._request_offset, expected_size - 1, expected_size)
                    if not self._request_offset or not expected_size or header != expected_range.encode('ascii'):
                        raise ValueError('更新源返回了不匹配的续传范围')
                elif self._request_offset:
                    # A server may ignore Range. Start this part over safely.
                    self._reset_part_bytes()
                    self._request_offset = 0
                self._response_validated = True
            data = bytes(reply.readAll())
            if ((expected_size and self._part_bytes + len(data) > expected_size) or
                    self._output.tell() + len(data) > 2 * 1024 ** 3):
                raise OSError('下载文件超过清单大小')
            self._output.write(data)
            self._hash.update(data)
            self._part_hash.update(data)
            self._part_bytes += len(data)
        except (OSError, ValueError) as exc:
            self._download_error = str(exc)
            logging.warning("Update download write failed: %s", exc)
            if reply.isRunning():
                reply.abort()

    def _download_progress(self, reply, received, total):
        if reply is not self._download_reply or not self._response_validated or self._download_error:
            return
        planned = sum(part.size for part in self._parts)
        completed = sum(part.size for part in self._parts[:self._part_index])
        if planned > 0:
            self.status.setText('正在下载：{}%（{}/{}）'.format(
                min(100, int((completed + self._part_bytes) * 100 / planned)),
                self._part_index + 1, len(self._parts)))
        elif total > 0:
            self.status.setText('正在下载：{}%'.format(int(received * 100 / total)))

    def _finish_download(self, reply):
        if reply is not self._download_reply:
            reply.deleteLater()
            return
        self._read_download(reply)
        redirect_error = None
        if not self._closing:
            try:
                target = self._redirect_target(reply, self._download_redirects)
                if target is not None:
                    self._download_redirects += 1
                    self._start_download_request(target)
                    reply.deleteLater()
                    return
            except (OSError, ValueError) as exc:
                redirect_error = exc
        self._download_reply = None
        try:
            if self._closing:
                self._retain_partial = True
                self._cleanup_download()
                return
            if redirect_error is not None:
                raise redirect_error
            if self._download_error:
                raise OSError(self._download_error)
            error = reply.error()
            status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
            transient = error in (QNetworkReply.OperationCanceledError, QNetworkReply.TimeoutError,
                                  QNetworkReply.RemoteHostClosedError, QNetworkReply.TemporaryNetworkFailureError,
                                  QNetworkReply.ConnectionRefusedError, QNetworkReply.HostNotFoundError,
                                  QNetworkReply.ProxyTimeoutError, QNetworkReply.ProxyConnectionClosedError)
            if transient or status in (502, 503, 504):
                logging.warning('Update transfer interrupted error=%s http=%s part=%d bytes=%d retry=%d',
                                getattr(error, 'name', '?'), status, self._part_index + 1,
                                self._part_bytes, self._download_attempt)
                if self._download_attempt < 2:
                    self._download_attempt += 1
                    self.status.setText('下载连接中断，正在重试（{}/2）…'.format(self._download_attempt))
                    self._download_retry.start(1000 * self._download_attempt)
                    return
                self._retain_partial = True
                raise OSError('连接中断，已保留下载进度；再次下载将继续，也可从发布页获取完整包')
            if reply.error() != QNetworkReply.NoError:
                raise OSError(reply.errorString())
            if status not in (200, 206) or not self._response_validated:
                raise OSError('更新源下载失败（HTTP {}）'.format(status))
            part = self._parts[self._part_index]
            if (part.size and self._part_bytes != part.size) or (
                    part.digest and self._part_hash.hexdigest() != part.digest[7:].lower()):
                raise ValueError('下载分段校验失败')
            if self._part_index + 1 < len(self._parts):
                self._part_index += 1
                self._start_part()
                return
            expected = self._expected_digest
            if self._hash.hexdigest() != expected[7:].lower():
                raise ValueError("下载文件校验失败")
            self._complete_download()
            logging.info("Update download verified version=%s kind=%s bytes=%s",
                         self._release.tag, "delta" if self._download_is_delta else "full",
                         self._target.stat().st_size)
        except (OSError, ValueError) as exc:
            logging.warning("Update download failed: %s", exc)
            self.status.setText("下载失败：" + str(exc))
            self._cleanup_download()
        finally:
            reply.deleteLater()

    def _cleanup_download(self):
        self._download_retry.stop()
        if self._output is not None:
            self._output.close()
            self._output = None
        self._downloading = False
        self.download_button.setEnabled(True)
        self.source_combo.setEnabled(True)
        self.channel_combo.setEnabled(True)
        self.check_button.setEnabled(True)
        if not self._retain_partial and self._partial and self._partial.exists():
            try:
                self._partial.unlink()
            except OSError:
                pass
        if self._download_lock:
            self._download_lock.unlock()
            self._download_lock = None

    def install_update(self):
        if (self._prepare_worker or self._release is None or self._target is None or
                not self._target.is_file() or not getattr(sys, 'frozen', False)):
            return
        if self._refresh_recovery():
            self.status.setText('请先恢复旧版或确认保留当前版本。')
            return
        if self._channel != channel_for_version(CLIENT_VERSION):
            if QMessageBox.question(self, '切换版本通道',
                    '将从 {} 切换至 {}，并退出客户端安装。个人配置和收藏表情将保留，当前房间会退出。是否继续？'.format(
                        CLIENT_VERSION, self._release.tag)) != QMessageBox.Yes:
                return
        for control in (self.source_combo, self.channel_combo, self.check_button,
                        self.download_button, self.install_button):
            control.setEnabled(False)
        args = (self._target, Path(sys.executable).resolve().parent, CLIENT_VERSION,
                self._release.tag, self._expected_digest)
        if self._download_is_delta:
            self.status.setText('正在校验本机文件是否适用差异包…')
            self._prepare_worker = DeltaCheckWorker(args, self)
            self._prepare_worker.finished.connect(self._delta_checked)
        else:
            self.status.setText('正在准备完整包安装，请稍候…')
            self._prepare_worker = FullUpdateWorker(*args, self)
            self._prepare_worker.finished.connect(self._full_update_prepared)
        self._prepare_worker.start()

    def _delta_checked(self):
        worker = self._prepare_worker
        self._prepare_worker = None
        worker.deleteLater()
        if self._closing:
            return
        for control in (self.source_combo, self.channel_combo, self.check_button,
                        self.download_button, self.install_button):
            control.setEnabled(True)
        if worker.error:
            logging.warning('Delta preflight failed: %s', worker.error)
            self.status.setText('无法验证差异包，请重新下载，或从发布页下载完整包。')
        elif worker.matches:
            self._launch_install(self._target)
        else:
            record_action('update.fallback_full', reason='baseline_mismatch')
            self._force_full = True
            self.release_label.setText('完整便携包：' + self._release.asset_name)
            self.download_button.setText('下载完整便携包')
            self.diff_files.hide()
            self.download_update()

    def _full_update_prepared(self):
        worker = self._prepare_worker
        self._prepare_worker = None
        if self._closing:
            shutil.rmtree(str(worker.directory), ignore_errors=True)
        elif worker.error:
            logging.warning('Full update preparation failed: %s', worker.error)
            self.status.setText('安装准备失败，下载文件已保留。请重试或从发布页下载完整包。')
        else:
            self._launch_install(worker.output)
        for control in (self.source_combo, self.channel_combo, self.check_button,
                        self.download_button, self.install_button):
            control.setEnabled(True)
        worker.deleteLater()

    def _launch_install(self, package):
        record_action("update.install", from_version=CLIENT_VERSION, to_version=self._release.tag)
        script = Path(getattr(sys, "_MEIPASS", "")) / "updater" / "apply_update.ps1"
        if not script.is_file():
            self.status.setText("更新程序缺失，请下载完整便携包。")
            return
        try:
            helper_dir = Path(tempfile.mkdtemp(prefix="wt-update-helper-"))
            helper = helper_dir / "apply_update.ps1"
            shutil.copyfile(str(script), str(helper))
            start_update_helper([
                "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                str(helper), "-InstallDir", str(Path(sys.executable).resolve().parent),
                "-DeltaZip", str(package), "-FromVersion", CLIENT_VERSION,
                "-ToVersion", self._release.tag, "-TargetProcessId", str(os.getpid()),
                "-DownloadedZip", str(self._target), "-DownloadedDigest", self._expected_digest,
            ], helper_dir)
        except OSError as exc:
            logging.warning("Could not start updater: %s", exc)
            self.status.setText("无法启动更新程序，请手动下载完整便携包。")
            return
        # MiniPlayer's close button returns to the theatre; closeAllWindows can
        # stop at that ignored close event and leave the updater waiting forever.
        self.window().close()
        QApplication.quit()

    def open_release(self):
        QDesktopServices.openUrl(QUrl(self._release.page_url if self._release else SOURCES[self._source].page_url))

    def open_download_folder(self):
        if self._target is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._target.parent)))

    def stop(self):
        self._closing = True
        self._retain_partial = True
        if self._resume_worker:
            self._resume_worker.requestInterruption()
            self._resume_worker.wait()
        if self._prepare_worker:
            self._prepare_worker.requestInterruption()
            self._prepare_worker.wait()
        if self._check_reply is not None:
            self._check_reply.abort()
        if self._manifest_reply is not None:
            self._manifest_reply.abort()
        if self._download_reply is not None:
            self._download_reply.abort()
        elif self._downloading:
            self._cleanup_download()
