"""Version controls for the active GitHub update source."""
import json
import logging
import os
from pathlib import Path
import sys

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import (QNetworkAccessManager, QNetworkProxyFactory,
                               QNetworkReply, QNetworkRequest)
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox,
                               QHBoxLayout, QPlainTextEdit, QPushButton, QTextEdit,
                               QVBoxLayout, QWidget, QMessageBox)

from app.updates import (SOURCES, DEFAULT_SOURCE, CHANNELS, channel_for_version,
                         decode_release_feed, find_update, valid_download_url)
from app.config import load, save
from app.version import CLIENT_VERSION
from app.diagnostics import record_action, recent_actions
from app.runtime import configure_qt_tls
from app.update_download import UpdateDownload, response_header
from app.update_workers import FullUpdateWorker, DeltaCheckWorker
from app.update_recovery import launch_helper
from app.ui.update_recovery import RecoveryPanel
from app.ui.shell import card, label


class SettingsPage(QWidget):
    update_available = Signal(str)
    exit_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tls_ready = configure_qt_tls()
        QNetworkProxyFactory.setUseSystemConfiguration(True)
        self._network = QNetworkAccessManager(self)
        self._check_reply = None
        self._check_source = ""
        self._manifest_reply = None
        self.download = UpdateDownload(self._network, self._request, self._redirect_target, self)
        self.download.finished.connect(self._download_finished)
        self._target = None
        self._release = None
        self._download_is_delta = False
        self._force_full = False
        self._expected_digest = ""
        self._manifest_redirects = 0
        self._automatic = False
        self._closing = False
        self._prepare_worker = None
        self._channel = load().get('update_channel', channel_for_version(CLIENT_VERSION))
        if not isinstance(self._channel, str) or self._channel not in CHANNELS:
            self._channel = channel_for_version(CLIENT_VERSION)
        self._source = DEFAULT_SOURCE

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 26, 32, 24)
        layout.setSpacing(22)
        layout.addWidget(label("设置", "heading"))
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
        version_layout.addWidget(label("更新来源：GitHub", "subtle"))
        self.status = label("尚未检查更新", "subtle", True)
        version_layout.addWidget(self.status)
        self.download.notice.connect(self.status.setText)
        self.recovery = RecoveryPanel(self)
        self.recovery.exit_requested.connect(self.exit_requested)
        self.recovery.resume_check.connect(self.check_updates)
        version_layout.addWidget(self.recovery)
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

    def show_changelog(self):
        root = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
                else Path(__file__).resolve().parents[2])
        try:
            notes = (root / "更新日志.txt").read_text(encoding="utf-8-sig")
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
        if self.download.active or self._prepare_worker or not save(update_channel=selected):
            self.channel_combo.blockSignals(True)
            self.channel_combo.setCurrentIndex(self.channel_combo.findData(self._channel))
            self.channel_combo.blockSignals(False)
            self.status.setText('更新通道未能保存，请稍后重试。')
            return
        self._channel = selected
        self._reset_selection()

    def _cancel_manifest(self):
        reply, self._manifest_reply = self._manifest_reply, None
        if reply is not None:
            reply.abort()
        self.diff_files.hide()

    def _reset_selection(self):
        reply, self._check_reply = self._check_reply, None
        if reply is not None:
            reply.abort()
        self._cancel_manifest()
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
        if self._closing or self._check_reply is not None or self.download.active or self._prepare_worker:
            return
        if self.recovery.refresh(check=automatic is True):
            self.status.clear()
            return
        if not self._tls_ready:
            self.status.setText('Windows 安全连接组件不可用，请重新解压完整客户端，或从发布页手动下载。')
            return
        self._cancel_manifest()
        self.check_button.setEnabled(False)
        self._automatic = automatic is True
        record_action("update.check", automatic=self._automatic)
        self.status.setText('正在从 ' + SOURCES[self._source].name + ' 检查更新…')
        self._start_check(SOURCES[self._source].feed_url, 'static_feed')

    def _start_check(self, url, source):
        self._check_source = source
        try:
            reply = self._network.get(self._request(url, 12000))
            self._check_reply = reply
            reply.finished.connect(lambda: self._finish_check(reply))
        except (OSError, RuntimeError, ValueError):
            self._check_reply = None
            self.check_button.setEnabled(True)
            self.status.setText("检查更新未能启动，请稍后重试。")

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
            release = find_update(releases, source=self._source, channel=self._channel)
            if self._release != release:
                self._set_target(None)
                self._force_full = False
            self._release = release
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
                downloaded = self._set_target(self._target)
                has_delta = bool(getattr(sys, "frozen", False) and self._release.delta_url and not self._force_full)
                self.release_label.setText("可用差异包：" + self._release.delta_name if has_delta else
                                           "完整便携包：" + self._release.asset_name)
                self.release_label.show()
                self.download_button.setText("下载差异更新" if has_delta else "下载完整便携包")
                self.download_button.show()
                self.update_available.emit(self._release.tag)
                if has_delta and self._release.manifest_url:
                    self._load_manifest()
                if has_delta and self._automatic and not switching and not downloaded:
                    self.download_update()
        except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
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
        self._manifest_redirects = 0
        try:
            reply = self._network.get(self._request(self._release.manifest_url, 12000))
            self._manifest_reply = reply
            reply.finished.connect(lambda: self._finish_manifest(reply))
        except (OSError, RuntimeError, ValueError):
            self._manifest_reply = None
            logging.warning("Could not load optional update file list")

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
            except (OSError, RuntimeError, ValueError) as exc:
                logging.warning("Invalid update manifest redirect: %s", exc)
                self._manifest_reply = None
                reply.deleteLater()
                return
        self._manifest_reply = None
        if not self._closing and self._release is not None and reply.error() == QNetworkReply.NoError:
            try:
                manifest = json.loads(bytes(reply.readAll()).decode("utf-8"))
                if (isinstance(manifest, dict) and manifest.get("from_version") == CLIENT_VERSION and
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
        if (self._closing or self.download.active or self._prepare_worker or
                self._check_reply is not None or self._release is None):
            return
        if self.recovery.refresh():
            return
        self._download_is_delta = bool(getattr(sys, "frozen", False) and self._release.delta_url and not self._force_full)
        record_action("update.download", version=self._release.tag,
                      kind="delta" if self._download_is_delta else "full")
        self.install_button.hide()
        asset_name = self._release.delta_name if self._download_is_delta else self._release.asset_name
        self._expected_digest = self._release.delta_digest if self._download_is_delta else self._release.digest
        self._set_update_busy(True)
        self.download.start(asset_name, self._expected_digest,
                            self._release.download_parts(self._download_is_delta), self._force_full)

    def _download_finished(self, target):
        if self._closing:
            return
        self._set_update_busy(False)
        # A failed second download leaves the previously verified archive intact.
        self._set_target(target or self._target)

    def _set_target(self, target):
        available = target is not None and target.is_file()
        self._target = target if available else None
        self.folder_button.setVisible(available)
        self.install_button.setVisible(available and bool(getattr(sys, "frozen", False)))
        return available

    def install_update(self):
        if (self._prepare_worker or self._release is None or self._target is None or
                not getattr(sys, 'frozen', False)):
            return
        if self._closing or self._check_reply is not None or self.download.active or self.recovery.refresh():
            return
        if not self._set_target(self._target):
            self.status.setText("找不到已下载的更新包，请重新下载。")
            return
        if self._channel != channel_for_version(CLIENT_VERSION):
            if QMessageBox.question(self, '切换版本通道',
                    '将从 {} 切换至 {}，并退出客户端安装。个人配置和收藏表情将保留，当前房间会退出。是否继续？'.format(
                        CLIENT_VERSION, self._release.tag)) != QMessageBox.Yes:
                return
        self._set_update_busy(True)
        try:
            args = (self._target, Path(sys.executable).resolve().parent, CLIENT_VERSION,
                    self._release.tag, self._expected_digest)
            if self._download_is_delta:
                self.status.setText("正在校验本机文件是否适用差异包…")
                self._prepare_worker = DeltaCheckWorker(args, self)
            else:
                self.status.setText("正在准备完整包安装，请稍候…")
                self._prepare_worker = FullUpdateWorker(*args, self)
            self._prepare_worker.finished.connect(self._prepared)
            self._prepare_worker.start()
        except Exception as exc:
            if self._prepare_worker is not None:
                self._prepare_worker.deleteLater()
                self._prepare_worker = None
            self._set_update_busy(False)
            self._preparation_failed(exc)

    def _set_update_busy(self, busy):
        for control in (self.recovery, self.channel_combo, self.check_button,
                        self.download_button, self.install_button):
            control.setEnabled(not busy)

    def _preparation_failed(self, error):
        logging.warning("Update preparation failed: %s", error)
        self.status.setText("安装准备失败，下载文件已保留。请检查临时目录权限和剩余空间后重试。")

    def _prepared(self):
        worker = self._prepare_worker
        if worker is None:
            return
        self._prepare_worker = None
        worker.deleteLater()
        if self._closing:
            if isinstance(worker, FullUpdateWorker):
                worker.cleanup()
            return
        self._set_update_busy(False)
        if worker.error and worker.invalid_package:
            self._set_target(None)
            self.status.setText("更新包校验未通过，请重新下载。现有程序未改动。")
        elif worker.error:
            self._preparation_failed(worker.error)
        elif isinstance(worker, FullUpdateWorker):
            if not self._launch_install(worker.output):
                worker.cleanup()
        elif worker.matches:
            self._launch_install(self._target)
        else:
            record_action("update.fallback_full", reason="baseline_mismatch")
            self._force_full = True
            self._set_target(None)
            self._cancel_manifest()
            self.release_label.setText("完整便携包：" + self._release.asset_name)
            self.download_button.setText("下载完整便携包")
            self.download_update()

    def _launch_install(self, package):
        record_action("update.install", from_version=CLIENT_VERSION, to_version=self._release.tag)
        try:
            launch_helper(Path(sys.executable).resolve().parent, [
                "-DeltaZip", str(package), "-FromVersion", CLIENT_VERSION,
                "-ToVersion", self._release.tag, "-TargetProcessId", str(os.getpid()),
                "-DownloadedZip", str(self._target), "-DownloadedDigest", self._expected_digest,
            ])
        except (OSError, RuntimeError) as exc:
            logging.warning("Could not start updater: %s", exc)
            self.status.setText("无法启动更新程序，下载文件已保留。请重试或运行根目录的更新修复助手。")
            return False
        self._set_update_busy(True)
        self.exit_requested.emit()
        return True

    def open_release(self):
        QDesktopServices.openUrl(QUrl(self._release.page_url if self._release else SOURCES[self._source].page_url))

    def open_download_folder(self):
        if self._target is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._target.parent)))

    def stop(self, wait=True):
        self._closing = True
        self.recovery.stop()
        if self._check_reply is not None:
            self._check_reply.abort()
        self._cancel_manifest()
        download_done = self.download.stop(wait=wait)
        worker = self._prepare_worker
        if worker:
            worker.requestInterruption()
            if not wait and worker.isRunning():
                return False
            worker.wait()
            if isinstance(worker, FullUpdateWorker):
                worker.cleanup()
        return download_done
