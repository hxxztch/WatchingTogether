"""Bounded in-memory reads, scoped to one approved playback and its cancellation token."""
from collections import OrderedDict
from concurrent.futures import CancelledError, ThreadPoolExecutor
from threading import RLock

from app.sources.transport import Cancelled

MAX_CACHED_BYTES = 32 * 1024 * 1024
MAX_ENTRIES = 16


class ReadAhead:
    """Share concurrent reads. A speculative failure never fails a different request."""
    def __init__(self, load, cancel):
        self.load = load
        self.cancel = cancel
        self.lock = RLock()
        self.pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="catalog-reader")
        self.cached = OrderedDict()
        self.size = 0
        self.inflight = {}

    def _completed(self, key, task):
        with self.lock:
            self.inflight.pop(key, None)
            if self.cancel.event.is_set() or task.cancelled() or task.exception() is not None:
                return
            data = task.result()
            if not data or len(data) > MAX_CACHED_BYTES:
                return
            self.cached[key] = data
            self.size += len(data)
            while self.size > MAX_CACHED_BYTES or len(self.cached) > MAX_ENTRIES:
                self.size -= len(self.cached.popitem(last=False)[1])

    def _schedule(self, key):
        task = self.inflight.get(key)
        if task is None:
            self.cancel.check()
            task = self.pool.submit(self.load, key, self.cancel)
            self.inflight[key] = task
            task.add_done_callback(lambda result: self._completed(key, result))
        return task

    def read(self, key, following=()):
        with self.lock:
            self.cancel.check()
            if key in self.cached:
                self.cached.move_to_end(key)
                data = self.cached[key]
                task = None
            else:
                task = self._schedule(key)
            # Only look ahead from a real read. Background requests never cascade.
            for candidate in following:
                if len(self.inflight) >= 3:
                    break
                if candidate not in self.cached:
                    self._schedule(candidate)
        if task:
            try:
                data = task.result()
            except CancelledError:
                raise Cancelled() from None
        self.cancel.check()
        return data

    def close(self):
        self.cancel.cancel()
        with self.lock:
            for task in list(self.inflight.values()):
                task.cancel()
            self.cached.clear()
            self.size = 0
        self.pool.shutdown(wait=False)
