"""Resumable, verified release downloads. No dependency on widgets or settings state."""
import hashlib
import logging
import os
from pathlib import Path
import re

from PySide6.QtCore import QObject, QLockFile, QStandardPaths, QTimer, Signal
from PySide6.QtNetwork import QNetworkReply, QNetworkRequest

from app.update_workers import ResumeWorker


TRANSFER_IDLE_MS = 30000
RETRY_PROGRESS_BYTES = 8 * 1024 * 1024


def response_header(reply, name):
    try:
        return bytes(reply.rawHeader(name))
    except TypeError:
        return bytes(reply.rawHeader(name.encode('ascii')))


class UpdateDownload(QObject):
    notice = Signal(str)
    finished = Signal(object)  # Verified archive path, or None on failure/cancellation.

    def __init__(self, network, request, redirect_target, parent):
        super().__init__(parent)
        self._network = network
        self._request = request
        self._redirect_target = redirect_target
        self._download_retry = QTimer(self, singleShot=True)
        self._download_retry.timeout.connect(self._retry_download_part)
        self._download_reply = self._resume_worker = self._download_lock = None
        self._output = self.partial = None
        self._closing = self.active = False

    def start(self, name, digest, parts, fallback=False):
        if self.active or self._closing:
            return
        self.active = True
        self._retain_partial = True  # Never remove another instance's partial file.
        self.partial = None
        self._expected_digest = digest
        self._parts = parts
        if not parts or not re.fullmatch(r"sha256:[a-fA-F0-9]{64}", digest or ""):
            self.notice.emit("缺少更新包校验信息，请从 GitHub 发布页获取完整包。")
            self._cleanup_download()
            return
        try:
            folder = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
            directory = Path(folder or str(Path.home() / "Downloads")) / "WatchingTogether"
            directory.mkdir(parents=True, exist_ok=True)
            self._target = directory / name
            self.partial = directory / (name + ".part-" + digest[7:].lower())
            lock = QLockFile(str(self.partial) + ".lock")
            lock.setStaleLockTime(0)
            if not lock.tryLock(0):
                self.notice.emit("另一个客户端正在下载此版本，请稍后重试。")
                self._cleanup_download()
                return
            self._download_lock = lock
            self._output = self.partial.open("r+b" if self.partial.exists() else "w+b")
        except (OSError, RuntimeError) as exc:
            logging.warning("Update download could not start: %s", exc)
            self.notice.emit("无法创建下载文件，请检查下载目录。")
            self._cleanup_download()
            return
        self._retain_partial = False
        prefix = "本机文件与差异包不匹配，正在下载完整包：" if fallback else "正在下载 "
        self.notice.emit(prefix + name + "…")
        try:
            self._resume_worker = ResumeWorker(self.partial, parts, self)
            self._resume_worker.finished.connect(self._resume_ready)
            self._resume_worker.start()
        except Exception:
            if self._resume_worker is not None:
                self._resume_worker.deleteLater()
                self._resume_worker = None
            self._retain_partial = True
            self.notice.emit("未能启动文件校验，请稍后重试。")
            self._cleanup_download()

    def stop(self, wait=True):
        self._closing = True
        self._retain_partial = True
        if self._resume_worker:
            self._resume_worker.requestInterruption()
            if not wait and self._resume_worker.isRunning():
                return False
            self._resume_worker.wait()
            self._resume_worker.deleteLater()
            self._resume_worker = None
        if self._download_reply is not None:
            self._download_reply.abort()
        self._cleanup_download()
        return True

    def _resume_ready(self):
        worker, self._resume_worker = self._resume_worker, None
        if worker is None:
            return
        worker.deleteLater()
        if self._closing or worker.error:
            self._retain_partial = True
            self._cleanup_download()
            if not self._closing:
                self.notice.emit('无法读取已下载文件，请检查下载目录后重试。')
            return
        state = worker.result
        self._part_index, self._part_start = state['index'], state['start']
        self._hash_before_part, self._hash = state['before'], state['total']
        self._part_hash, self._part_bytes = state['digest'], state['count']
        self._download_attempt = 0
        self._retry_anchor = self._part_bytes
        try:
            self._output.seek(self._part_start + self._part_bytes)
            self._output.truncate()
        except OSError as exc:
            self._retain_partial = True
            self.notice.emit('无法恢复下载进度，请检查下载目录后重试。')
            logging.warning('Download resume failed: %s', exc)
            self._cleanup_download()
            return
        if state['complete'] and self._hash.hexdigest() == self._expected_digest[7:].lower():
            self._complete_download()
        else:
            self._retry_download_part()

    def _complete_download(self):
        target = None
        try:
            self._output.close()
            self._output = None
            os.replace(str(self.partial), str(self._target))
            target = self._target
            self.notice.emit("下载完成：" + target.name)
            logging.info("Update download verified: %s", target.name)
        except OSError as exc:
            self._retain_partial = True
            self.notice.emit("无法保存更新包，请检查下载目录后重试。")
            logging.warning("Update archive rename failed: %s", exc)
        finally:
            self._cleanup_download(target)

    def _start_part(self):
        self._part_start = self._output.tell()
        self._hash_before_part = self._hash.copy()
        self._download_attempt = self._retry_anchor = 0
        self._reset_part_bytes()
        self._retry_download_part()

    def _reset_part_bytes(self):
        self._output.seek(self._part_start)
        self._output.truncate()
        self._hash = self._hash_before_part.copy()
        self._part_hash = hashlib.sha256()
        self._part_bytes = 0

    def _retry_download_part(self):
        if self._closing or not self.active:
            return
        self._download_redirects = 0
        part = self._parts[self._part_index]
        try:
            if not part.size or self._part_bytes >= part.size:
                self._reset_part_bytes()
            self._start_download_request(part.url)
        except (OSError, ValueError, RuntimeError) as exc:
            self._retain_partial = True
            self.notice.emit('下载失败：' + str(exc))
            self._cleanup_download()

    def _start_download_request(self, url):
        request = self._request(url, TRANSFER_IDLE_MS)
        if self._download_attempt:
            # A stalled HTTP/2 connection can otherwise block both range retries.
            request.setAttribute(QNetworkRequest.Http2AllowedAttribute, False)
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
            if self._output.write(data) != len(data):
                raise OSError("下载文件写入不完整")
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
            self.notice.emit('正在下载：{}%（{}/{}）'.format(
                min(100, int((completed + self._part_bytes) * 100 / planned)),
                self._part_index + 1, len(self._parts)))
        elif total > 0:
            self.notice.emit('正在下载：{}%'.format(int(received * 100 / total)))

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
            except (OSError, ValueError, RuntimeError) as exc:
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
                # Renew the retry budget only after real forward progress. An
                # ignored Range header that repeats the same prefix never qualifies.
                if self._part_bytes >= self._retry_anchor + RETRY_PROGRESS_BYTES:
                    self._download_attempt = 0
                    self._retry_anchor = self._part_bytes
                if self._download_attempt < 2:
                    self._network.clearConnectionCache()
                    self._download_attempt += 1
                    self.notice.emit('下载连接中断，正在重试（{}/2）…'.format(self._download_attempt))
                    self._download_retry.start(1000 * self._download_attempt)
                    return
                self._retain_partial = True
                raise OSError('连接中断，已保留下载进度；再次下载将继续，也可从发布页获取完整包')
            if reply.error() != QNetworkReply.NoError:
                self._retain_partial = True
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
        except (OSError, ValueError, RuntimeError) as exc:
            logging.warning("Update download failed: %s", exc)
            self.notice.emit("下载失败：" + str(exc))
            self._cleanup_download()
        finally:
            reply.deleteLater()

    def _cleanup_download(self, target=None):
        if not self.active:
            return
        self._download_retry.stop()
        if self._output is not None:
            try:
                self._output.close()
            except OSError:
                logging.warning("Could not close the partial update file")
            self._output = None
        self.active = False
        if not self._retain_partial and self.partial:
            try:
                self.partial.unlink(missing_ok=True)
            except OSError:
                pass
        if self._download_lock:
            self._download_lock.unlock()
            self._download_lock = None
        self.finished.emit(target)
