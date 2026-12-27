"""Bounded background work with independent search, detail and playback lifetimes."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import socket

from app.sources.provider import Provider
from app.sources.matching import title_matches
from app.sources.transport import Cancellation, Cancelled, SourceError


@dataclass(frozen=True)
class Result:
    token: Cancellation
    item: object
    value: object = None
    error: str = ""


class Jobs:
    """Callbacks run in a worker and must be queued to Qt, then checked again."""
    def __init__(self, workers=1):
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="catalog")
        self.token = None
        self.futures = []

    def cancel(self):
        if self.token:
            self.token.cancel()
            self.token = None
        for future in self.futures:
            future.cancel()
        self.futures.clear()

    def submit(self, items, operation, deliver):
        self.cancel()
        token = self.token = Cancellation()

        def run(item):
            try:
                token.check()
                result = Result(token, item, operation(item, token))
            except Cancelled:
                return
            except SourceError as exc:
                result = Result(token, item, error=str(exc))
            except (socket.timeout, TimeoutError):
                result = Result(token, item, error="请求超时")
            except Exception:
                result = Result(token, item, error="处理失败，请检查站点或稍后重试")
            if not token.event.is_set():
                deliver(result)

        self.futures = [self.pool.submit(run, item) for item in items]
        return len(self.futures)

    def close(self):
        self.cancel()
        self.pool.shutdown(wait=False)


class Search(Jobs):
    def __init__(self, provider=None):
        super().__init__(4)
        self.provider = provider or Provider()

    def start(self, sites, keyword, page, deliver, *, quick=False, automatic=False, match=None):
        targets = [site for site in sites if site.allows(quick=quick, automatic=automatic)]

        def query(site, cancel):
            films = list(self.provider.search(site, keyword, page, cancel))
            if match:
                # Only an explicit request to match an episode may issue extra detail queries.
                budget = 3
                for i, film in enumerate(films):
                    if budget and not film.lines and title_matches(match, film):
                        budget -= 1
                        try:
                            films[i] = self.provider.detail(film, cancel)
                        except SourceError:
                            cancel.check()
            return tuple(films)

        return self.submit(targets, query, deliver)
