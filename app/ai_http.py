"""Request-local interruption for chat and search, including a blocked read."""
from concurrent.futures import CancelledError
from functools import partial
from http.client import HTTPSConnection, HTTPResponse
from io import BufferedReader, RawIOBase
from socket import timeout as SocketTimeout
from threading import Event
from time import monotonic
from urllib import request

from app.ai_providers import NoRedirect


class RequestControl:
    """One per user request. Both phases of a search share the same control."""

    def __init__(self):
        self._stopped = Event()

    def check(self):
        if self._stopped.is_set():
            raise CancelledError()

    def cancel(self):
        self._stopped.set()


class _Reader(RawIOBase):
    """Check the stop flag between short reads, retaining the normal idle timeout."""

    def __init__(self, sock, stream, control):
        # The original makefile keeps the socket alive when http.client hands
        # it off to the response. Reading that file after a timeout is invalid,
        # so poll recv_into directly and keep the buffering above this layer.
        self.stream = stream
        self.sock = sock
        self.control = control
        self.timeout = sock.gettimeout()
        sock.settimeout(min(0.25, self.timeout or 0.25))

    def readable(self):
        return True

    def readinto(self, buf):
        deadline = monotonic() + self.timeout if self.timeout is not None else None
        while True:
            self.control.check()
            try:
                return self.sock.recv_into(buf)
            except SocketTimeout:
                if deadline is not None and monotonic() >= deadline:
                    raise

    def close(self):
        self.stream.close()
        super().close()


class _Response(HTTPResponse):
    def __init__(self, sock, *args, control, **kwargs):
        super().__init__(sock, *args, **kwargs)
        self.fp = BufferedReader(_Reader(sock, self.fp, control))


class _Connection(HTTPSConnection):
    def __init__(self, *args, control, **kwargs):
        super().__init__(*args, **kwargs)
        self.control = control

    def connect(self):
        self.control.check()
        super().connect()
        # Check again after DNS, proxy setup and TLS, before sending a body.
        self.control.check()
        self.response_class = partial(_Response, control=self.control)


class _Handler(request.HTTPSHandler):
    def __init__(self, control):
        super().__init__()
        self.control = control

    def https_open(self, req):
        return self.do_open(partial(_Connection, control=self.control), req)


def open_api_request(req, timeout, *, control=None):
    handlers = [NoRedirect()]
    if control is not None:
        control.check()
        handlers.append(_Handler(control))
    return request.build_opener(*handlers).open(req, timeout=timeout)
