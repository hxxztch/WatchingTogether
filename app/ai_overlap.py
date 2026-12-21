"""On-demand checks in the author's workspace. Results never carry a private excerpt."""
from collections import deque
from dataclasses import dataclass, replace
import re
import unicodedata


OVERLAP_LENGTH = 12
WHOLE_LINE = 6


def _letters(text):
    for index, char in enumerate(text):
        for c in unicodedata.normalize('NFKC', char).casefold():
            if c.isalnum():
                yield index, c


def compact(text):
    return ''.join(c for _, c in _letters(text))


def spans(text, width=OVERLAP_LENGTH):
    """Keep offsets in the original text even across punctuation and case folding."""
    window = deque(maxlen=width)
    for index, char in _letters(text):
        window.append((index, char))
        if len(window) == width:
            yield ''.join(c for _, c in window), window[0][0], index + 1


@dataclass(frozen=True)
class Overlap:
    note: int
    field: str
    start: int
    end: int
    sources: tuple


def _fields(note):
    yield 'title', 0, note.title
    yield 'text', 0, note.text
    for term in re.finditer(r'[^\n,，、;；]+', note.topics):
        yield 'topics', term.start(), term.group()


def _sources(notes, samples, scenes, scenarios):
    for note in notes:
        for _, _, text in _fields(note):
            yield '私有笔记', text
    for sample in samples:
        yield '已存提问', sample.question
        for reply in (sample.answer, sample.alternative, sample.retry):
            yield '已存回复', reply
        yield '作者评语', sample.comment
        yield '作者改写', sample.rewrite
    for scenario in scenarios:
        yield '试聊情境标题', scenario.title
        yield '试聊情境提问', scenario.question
        for question, answer in scenario.pairs:
            yield '试聊情境提问', question
            yield '试聊情境回复', answer
    for scene in scenes:
        for turn in scene['turns']:
            yield '小说索引', turn['quote']


def writing_overlaps(writing, notes, samples, scenes, *, scenarios=(), whole_lines=False):
    """Short complete lines are an extra publication check, never fragments of longer utterances."""
    fields = [(i, key, pos, text) for i, note in enumerate(writing) for key, pos, text in _fields(note)]
    widths = {OVERLAP_LENGTH}
    if whole_lines:
        widths.update(len(compact(t['quote'])) for scene in scenes for t in scene['turns'])
        widths = {n for n in widths if WHOLE_LINE <= n <= OVERLAP_LENGTH}
    public = {piece: set() for _, _, _, text in fields for width in widths for piece, _, _ in spans(text, width)}
    if not public:
        return ()
    for label, private in _sources(notes, samples, scenes, scenarios):
        if whole_lines and label == '小说索引':
            line = compact(private)
            if len(line) < OVERLAP_LENGTH and line in public:
                public[line].add(label)
        for piece, _, _ in spans(private):
            if piece in public:
                public[piece].add(label)
    found = []
    for i, key, pos, text in fields:
        ranges = ((start, end, piece) for width in widths for piece, start, end in spans(text, width) if public[piece])
        for start, end, piece in sorted(ranges):
            labels = public[piece]
            previous = found[-1] if found else None
            if previous and previous.note == i and previous.field == key and pos + start < previous.end:
                found[-1] = replace(previous, end=max(previous.end, pos + end),
                                    sources=tuple(sorted(labels.union(previous.sources))))
            else:
                found.append(Overlap(i, key, pos + start, pos + end, tuple(sorted(labels))))
    return tuple(found)
