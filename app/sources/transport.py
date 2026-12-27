"""Small, redirect-aware HTTPS transport for untrusted catalog and media URLs."""
import errno
import http.client
import ipaddress
import re
import select
import socket
import ssl
import threading
import time
from contextlib import contextmanager
from functools import lru_cache
from urllib.parse import quote, urljoin, urlsplit, urlunsplit


class SourceError(ValueError):
    """Only fixed, user-facing messages may leave the provider boundary."""


class RetryableError(SourceError):
    """A transient interruption of an idempotent read, never an access denial."""


class Cancelled(SourceError):
    def __init__(self):
        super().__init__("操作已取消")


class Cancellation:
    """A group of requests can be abandoned without waiting on network I/O."""
    def __init__(self):
        self.event = threading.Event()

    def cancel(self):
        self.event.set()

    def check(self):
        if self.event.is_set():
            raise Cancelled()


def read_media(operation, timeout, cancel):
    """Retry a transient interruption once within the original request deadline."""
    deadline = time.monotonic() + timeout
    cancel.check()
    try:
        return operation(timeout)
    except RetryableError:
        cancel.check()
        if deadline - time.monotonic() < .5:
            raise
        cancel.event.wait(.12)
        cancel.check()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise
        return operation(remaining)


# Older Python versions classify some special-purpose networks as global.
_EXCLUDED = tuple(map(ipaddress.ip_network, (
    "192.0.0.0/24", "192.88.99.0/24", "64:ff9b::/96", "64:ff9b:1::/48",
    "2001::/23", "2002::/16", "3fff::/20", "fec0::/10",
)))


def public_ip(value):
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    return (ip.is_global and not ip.is_multicast and not ip.is_reserved
            and not ip.is_loopback and not ip.is_link_local and not ip.is_unspecified
            and not getattr(ip, "ipv4_mapped", None)
            and not any(ip in network for network in _EXCLUDED))


def https_url(value):
    """Canonicalize the authority, preserving path, trailing slash and signed query."""
    invalid = SourceError("仅支持有效的公网 HTTPS 地址")
    if (not isinstance(value, str) or not 1 <= len(value) <= 8192
            or re.search(r"[\x00-\x20\x7f\\#\s]", value)):
        raise invalid
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        port = parts.port
        if (parts.scheme != "https" or not host or parts.username is not None
                or "%" in host or port == 0 or parts.netloc.endswith(":")):
            raise invalid
        if ":" in host or re.fullmatch(r"[0-9.]+", host):
            if not public_ip(host):
                raise invalid
            host = ipaddress.ip_address(host).compressed
            if ":" in host:
                host = "[" + host + "]"
        elif (len(host) > 253 or "." not in host or host.endswith((".local", ".localhost", ".internal"))
              or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                         for part in host.split("."))):
            raise invalid
        if port not in (None, 443):
            host += ":" + str(port)
        safe = "/:@!$&'()*+,;=-._~%"
        path = quote(parts.path or "/", safe=safe)
        query = quote(parts.query, safe=safe + "?")
        result = urlunsplit(("https", host, path, query, ""))
        if len(result) > 8192:
            raise invalid
        return result
    except (ValueError, UnicodeError):
        raise invalid from None


def _remaining(deadline, cancel):
    cancel.check()
    left = deadline - time.monotonic()
    if left <= 0:
        raise socket.timeout("catalog request timed out")
    return left


_dns_slots = threading.BoundedSemaphore(4)


def _addresses(host, port, deadline, cancel):
    # getaddrinfo has no portable timeout. Bound both DNS workers and wait time.
    entries = []
    done = threading.Event()

    def resolve():
        try:
            entries.extend(socket.getaddrinfo(host, port, type=socket.SOCK_STREAM))
        except OSError:
            pass
        finally:
            _dns_slots.release()
            done.set()

    while not _dns_slots.acquire(timeout=min(.1, _remaining(deadline, cancel))):
        pass
    threading.Thread(target=resolve, daemon=True, name="catalog-dns").start()
    while not done.wait(min(.1, _remaining(deadline, cancel))):
        pass
    if not entries:
        raise SourceError("域名解析失败")
    if any(not public_ip(entry[4][0]) for entry in entries):
        raise SourceError("已拦截非公网目标")
    return entries


def _wait(sock, write, deadline, cancel):
    # shutdown() from another thread doesn't wake all Windows SSL reads.
    # Keep ownership with the worker and poll only while the socket would block.
    while True:
        delay = min(.1, _remaining(deadline, cancel))
        readable, writable, errors = select.select(
            [] if write else [sock], [sock] if write else [], [sock], delay)
        if errors:
            raise OSError(errno.ECONNABORTED, "catalog connection closed")
        if readable or writable:
            return


class _TimedSocket(ssl.SSLSocket):
    def _io(self, operation, *args):
        while True:
            _remaining(self.deadline, self.cancel)
            try:
                return operation(*args)
            except ssl.SSLWantReadError:
                _wait(self, False, self.deadline, self.cancel)
            except ssl.SSLWantWriteError:
                _wait(self, True, self.deadline, self.cancel)

    def do_handshake(self, block=False):
        return self._io(super().do_handshake, block)

    def read(self, size=1024, buffer=None):
        return self._io(super().read, size, buffer)

    def send(self, data, flags=0):
        return self._io(super().send, data, flags)


@lru_cache(maxsize=1)
def _tls():
    context = ssl.create_default_context()
    context.sslsocket_class = _TimedSocket
    return context


class _PinnedConnection(http.client.HTTPSConnection):
    """Connect only to an approved DNS answer. Keep SNI and certificate checks."""
    def __init__(self, host, port, deadline, cancel):
        super().__init__(host, port, timeout=_remaining(deadline, cancel), context=_tls())
        self.deadline, self.cancel = deadline, cancel

    def connect(self):
        for family, kind, proto, _, address in _addresses(
                self.host, self.port, self.deadline, self.cancel):
            raw = socket.socket(family, kind, proto)
            try:
                self.cancel.check()
                raw.setblocking(False)
                code = raw.connect_ex(address)
                if code in (errno.EINPROGRESS, errno.EWOULDBLOCK, errno.EINTR, 10035):
                    _wait(raw, True, self.deadline, self.cancel)
                    code = raw.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
                if code:
                    raise OSError(code, "catalog connection failed")
            except OSError:
                raw.close()
                continue
            except Exception:
                raw.close()
                raise
            self.sock = self._context.wrap_socket(
                raw, server_hostname=self.host, do_handshake_on_connect=False)
            self.sock.deadline, self.sock.cancel = self.deadline, self.cancel
            self.sock.do_handshake()
            return
        raise OSError


class Transport:
    @contextmanager
    def open(self, url, timeout, cancel, byte_range=None):
        """Every hop gets fresh DNS validation. Never forward credentials or cookies."""
        deadline = time.monotonic() + timeout
        headers = {"User-Agent": "WatchingTogether/1", "Accept-Encoding": "identity"}
        if byte_range:
            if not re.fullmatch(r"bytes=\d{1,16}-\d{0,16}", byte_range):
                raise SourceError("无效的播放范围")
            headers["Range"] = byte_range
        try:
            for _ in range(4):
                url = https_url(url)
                parts = urlsplit(url)
                connection = _PinnedConnection(parts.hostname, parts.port, deadline, cancel)
                try:
                    connection.connect()
                    target = urlunsplit(("", "", parts.path, parts.query, ""))
                    connection.request("GET", target, headers=headers)
                    with connection.getresponse() as response:
                        if response.status in (301, 302, 303, 307, 308):
                            location = response.getheader("Location")
                            if not location or re.search(r"[\x00-\x20\\]", location):
                                raise SourceError("跳转地址无效")
                            url = urljoin(url, location)
                            continue
                        if response.status in (408, 502, 503, 504) and not response.getheader("Retry-After"):
                            raise RetryableError("请求中断（HTTP %d）" % response.status)
                        if response.status not in (200, 206):
                            raise SourceError("请求失败（HTTP %d）" % response.status)
                        if response.getheader("Content-Encoding", "identity").lower() != "identity":
                            raise SourceError("暂不支持压缩响应")
                        yield response, url
                        _remaining(deadline, cancel)
                        return
                finally:
                    connection.close()
            raise SourceError("跳转次数过多")
        except SourceError:
            raise
        except (OSError, http.client.HTTPException, ValueError, OverflowError) as exc:
            cancel.check()
            if isinstance(exc, (socket.timeout, TimeoutError)) or time.monotonic() >= deadline:
                raise SourceError("请求超时") from None
            if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, http.client.IncompleteRead,
                                http.client.RemoteDisconnected, BrokenPipeError)):
                raise RetryableError("连接中断") from None
            raise SourceError("网络连接或证书验证失败") from None

    def get(self, url, timeout, cancel, limit):
        with self.open(url, timeout, cancel) as (response, final_url):
            if response.status != 200 or (response.length is not None and response.length > limit):
                raise SourceError("响应过大或内容不完整")
            data = response.read(limit + 1)
            if len(data) > limit:
                raise SourceError("响应过大")
            if response.length:
                raise RetryableError("响应不完整")
            return data, final_url
