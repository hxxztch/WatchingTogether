"""Read-only clues for an author looking through deliberately saved answers."""
from collections import defaultdict
import re

from app.ai_dialogue_examples import original_dialogue_requested
from app.ai_knowledge import wants_sources
from app.ai_overlap import OVERLAP_LENGTH, WHOLE_LINE, compact, spans
from app.ai_reply import (AUTO_DELIVERY_LIMIT, CHAT_LENGTH, _sentences, _whole_reply, asks_for_approval,
                          gesture_note, multipart_question, question_groups)
from app.ai_turn import (QUOTED_SPEECH, active_request, assigned_pair, length_request, opening_key,
                         requests_verbatim, without_titles)
from app.ai_voice import floor_reply


FEATURES = {
    'opening': '重复开头',
    'long': f'闲聊超过 {AUTO_DELIVERY_LIMIT} 字',
    'several': f'超过 {CHAT_LENGTH} 字且至少三句',
    'question_run': '接连问了几件事',
    'handoff': '请她讲，她又问我',
    'approval': '重答后问说得怎么样',
    'credits': '主动提制作信息',
    'gesture': '夹有动作旁白',
    'pairing': '用短句安排分工',
    'dialogue': '与小说对白重合',
}
_ASKS_GESTURE = re.compile(r'动作|旁白|表演|演一下|舞台|画面|肢体|括号|描写|表情符号')
_ASKS_PAIRING = re.compile(r'分工|谁(?:选|挑|放|播放|负责)|(?:我|你)(?:负责|来放|来播放)|怎么安排|对仗|句式|这句话|这句台词')
_DECLINED = re.compile(r'别|不要|不用|不必|不喜欢|不想|去掉|省掉|省去|取消|能不能不')
_CREDITS = re.compile(r'作词|作曲|编曲|演唱者|制作人|声优|配音演员|词曲(?:作者|署名)|演职员|制作名单|制作团队|原唱')
_PRODUCTION = re.compile(r'现实(?:中|里|世界)|幕后|制作(?:人|团队|名单)|声优|配音演员|演职员|原唱|'
                         r'(?:作词|作曲|编曲|演唱者|词曲(?:作者)?)[：:]')


def _ordinary(question):
    return not (length_request(question) in ('detail', 'whole') or wants_sources(question)
                or original_dialogue_requested(question) or requests_verbatim(question))


def _answers(row):
    return (('current', row.answer), ('candidate', row.alternative), ('retry', row.retry))


def _windows(text):
    # Do not stitch words across a book or song title. Punctuation and spaces
    # within a spoken line do not distinguish it from the original wording.
    for part in re.split(r'《[^《》\n]*》', text):
        for piece, _, _ in spans(part):
            yield piece


def _short_utterances(text):
    """A complete short line can itself contain a question mark or an exclamation."""
    endings = []
    text = re.sub(r'《[^《》\n]*》', '《》', text)
    for sentence in re.split(r'[。？！?!；;\n]+', text):
        part = compact(sentence)
        if '《' in sentence or '》' in sentence or len(part) >= OVERLAP_LENGTH:
            endings.clear()
        elif part:
            endings = [s + part for s in endings if len(s) + len(part) < OVERLAP_LENGTH] + [part]
            yield from (s for s in endings if len(s) >= WHOLE_LINE)


def dialogue_overlaps(rows, scenes):
    """Local review on request. Return sides only, never text or an archive reference."""
    quotes = [turn['quote'] for scene in scenes if scene.get('form', '对白') == '对白'
              for turn in scene['turns'] if turn['speaker'] in ('八千代', '辉夜')]
    lines = {window for quote in quotes for window in _windows(quote)}
    short = {line for line in (compact(q) for q in quotes if '《' not in q)
             if WHOLE_LINE <= len(line) < OVERLAP_LENGTH}
    if not (lines or short):
        return None
    result = {}
    for row in rows:
        question = active_request(row.question)
        if not question or not _ordinary(question):
            continue
        supplied = set(_windows(row.question))
        question_text = compact(row.question)
        for side, answer in _answers(row):
            # Common turns of phrase inside a longer sentence are weak evidence.
            # Only flag short lines between complete sentence boundaries.
            if (any(piece in lines and piece not in supplied for piece in _windows(answer))
                    or (short and any(s in short and s not in question_text for s in _short_utterances(answer)))):
                result.setdefault(row.uid, []).append(side)
    return result


def reply_clues(question, answer, *, retry=False):
    """The same local wording checks for a saved answer or an explicitly requested comparison."""
    text = active_request(question)
    if not answer.strip() or not text or not _ordinary(text):
        return ()
    plain = QUOTED_SPEECH.sub('', without_titles(answer))
    text = QUOTED_SPEECH.sub('', without_titles(text))
    requested = ' '.join(clause for clause in re.split(r'[，,。！!？?；;\n]', text)
                         if not _DECLINED.search(clause))
    clues = []
    if len(answer.strip()) > AUTO_DELIVERY_LIMIT:
        clues.append('long')
    # Count the saved answer, independently of how much a client shows at
    # once. A list, a quote or a requested multi-part reply is not a monologue.
    whole = _whole_reply(answer, question)
    if (len(answer.strip()) > CHAT_LENGTH and not whole
            and not multipart_question(question) and len(_sentences(answer.strip(), minimum=1)) >= 3):
        clues.append('several')
    if not whole and question_groups(answer, question):
        clues.append('question_run')
    if floor_reply(question, answer) in ('pick', 'question', 'story'):
        clues.append('handoff')
    if asks_for_approval(question, answer, retry=retry):
        clues.append('approval')
    if not (_CREDITS.search(requested) or '谁写' in requested) and _CREDITS.search(plain) and _PRODUCTION.search(plain):
        clues.append('credits')
    if not _ASKS_GESTURE.search(requested) and gesture_note(plain):
        clues.append('gesture')
    if not (_ASKS_PAIRING.search(requested) or assigned_pair(requested)) and assigned_pair(plain):
        clues.append('pairing')
    return tuple(clues)


def review_features(rows):
    """Return review IDs and matching sides only. A clue is never a judgement or habit."""
    result = {}
    starts = defaultdict(list)
    for row in rows:
        question = active_request(row.question)
        if not question or not _ordinary(question):
            continue
        for side, answer in _answers(row):
            if not answer.strip():
                continue
            key = opening_key(answer)
            # Archived answers may come from different versions of a prompt,
            # even within a single source file. They have no common version stamp.
            if key and row.source != 'archive':
                group = row.source, row.base_version or row.comparison, row.provider, side, key
                starts[group].append(row.uid)
            for clue in reply_clues(row.question, answer, retry=side == 'retry'):
                result.setdefault(row.uid, {}).setdefault(clue, []).append(side)
    # The two sides of a single trial must not count as a repeated opener.
    for (_, _, _, side, _), ids in starts.items():
        if len(set(ids)) >= 2:
            for uid in ids:
                result.setdefault(uid, {}).setdefault('opening', []).append(side)
    return result
