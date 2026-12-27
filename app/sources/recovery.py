"""One finite attempt sequence per user action, shared by transport and mpv failures."""
from collections import deque
import queue
import time

from app.sources.catalog import Choice
from app.sources.matching import episode_on, matching_choice, metadata, safe_line, title_matches, unique_match
from app.sources.search import Search
from app.sources.stream import prepare
from app.sources.transport import Cancelled, SourceError

LOOKUP_SECONDS = 20
MAX_ATTEMPTS = 5


class Attempts:
    def __init__(self, provider, sites, choice):
        self.provider, self.sites, self.original = provider, tuple(sites), choice
        self.count = 0
        self.tried = set()
        self.alternates = deque()
        self.checked_sites = False
        self.expected = choice.film.duration
        self.reason = ""
        self.record_history = True
        try:
            self.media = metadata(choice)
        except ValueError:
            self.media = None

    def _refresh(self, cancel):
        """Refresh a signed URL once; never reinterpret a different episode as the retry."""
        selected = self.original
        film = selected.film
        try:
            film = self.provider.detail(film, cancel, refresh=True)
        except SourceError:
            cancel.check()
        retry = selected
        for line in film.lines:
            episode = episode_on(line, selected.episode.label)
            if line.name == selected.line.name:
                if (not selected.episode.explicit and len(line.episodes) == 1
                        and len(selected.line.episodes) == 1 and not line.episodes[0].explicit):
                    episode = line.episodes[0]
                if episode:
                    retry = Choice(film, line, episode)
            elif (episode and film.site.changeable and selected.episode.explicit
                  and safe_line(selected.line, film) and safe_line(line, film)
                  and len(self.alternates) < 2):
                self.alternates.append(Choice(film, line, episode))
        return retry

    def _other_site(self, cancel):
        self.checked_sites = True
        original = self.original.film
        if (not self.media or not original.site.changeable or not self.original.episode.explicit
                or not matching_choice(self.media, original)):
            return None
        sites = [site for site in self.sites if site.key != original.site.key]
        search = Search(self.provider)
        results = queue.Queue()
        candidates = []
        deadline = time.monotonic() + LOOKUP_SECONDS
        try:
            pending = search.start(sites, original.title, 1, results.put, quick=True,
                                   automatic=True, match=self.media)
            while pending:
                cancel.check()
                if time.monotonic() >= deadline:
                    return None
                try:
                    result = results.get(timeout=.1)
                except queue.Empty:
                    continue
                pending -= 1
                if result.error:
                    return None
                for film in result.value:
                    if title_matches(self.media, film):
                        candidates.append(film)
        finally:
            search.close()
        return unique_match(self.media, candidates)

    def _next(self, cancel):
        if self.count == 0:
            return self.original
        if self.count == 1:
            return self._refresh(cancel)
        while self.alternates:
            choice = self.alternates.popleft()
            if choice.episode.url not in self.tried:
                return choice
        if not self.checked_sites:
            choice = self._other_site(cancel)
            if choice and choice.episode.url not in self.tried:
                return choice
        return None

    def prepare_next(self, cancel):
        last = "线路播放失败"
        while self.count < MAX_ATTEMPTS:
            cancel.check()
            choice = self._next(cancel)
            if choice is None:
                break
            self.count += 1
            self.tried.add(choice.episode.url)
            if choice.film.site.key != self.original.film.site.key:
                self.reason = "已换至同版本片源"
            elif choice.line.name != self.original.line.name:
                self.reason = "已切换同集线路"
            elif self.count > 1:
                self.reason = "已重试当前线路"
            try:
                source = prepare(self.provider.for_site(choice.film.site), choice.episode.url,
                                 choice.film.site.timeout, cancel)
                return choice, source
            except Cancelled:
                raise
            except SourceError as exc:
                last = str(exc)
        raise SourceError(last + "，请手动选择其他线路。")
