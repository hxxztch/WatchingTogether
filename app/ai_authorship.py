"""Keep a listener's short draft distinct from comments on it.

An idea, a title and an assistant's suggested line are not proof of authorship.
Only a listener's own uninterrupted account can establish who wrote a draft.
"""
from dataclasses import dataclass, replace
import re

from app.ai_turn import QUOTED_SPEECH, titles, without_titles


_KINDS = r'(?P<kind>歌词|儿歌|童谣|歌|短诗|小诗|诗|小故事|故事)'
_SUBJECT = r'(?P<subject>(?:一?[只朵颗头个盏把片条块架棵张匹座]小?)?[\u3400-\u9fff]{1,7})'
_PLAN = re.compile(
    r'我(?:今天|刚刚?|最近|突然|忽然|其实|有点|也|自己|挺|很){0,4}'
    r'(?P<plan>想|想要|打算|准备|想试试|想试着|想自己|正在|在)?'
    r'(?:(?:给|为)' + _SUBJECT + r')?(?:写|编)(?P<done>好了|完了|了|好|完)?'
    r'(?:一?[首段篇个])?' + _KINDS + r'了?')
_SHORT = re.compile(
    r'(?:嗯|我想|就|只|要|写|有|是|那种|[，, ]){0,4}(?:一|两)(?:句(?:话)?|行(?:字)?)'
    r'(?:的那种|就好|就够了|那么长|的|而已)?')
_RESERVE = re.compile(
    r'(?:(?:那|这次|这回|[，, ]){0,2}我(?:想|要)?自己(?:来)?写(?:[，,。 ]*你?(?:暂时|先|就)?'
    r'(?:别|不用|不要)(?:替我|帮我)?(?:动笔|写|改))?|你(?:先)?(?:别|不要)动笔[，, ]*我自己(?:来)?写)')
_LEAVE = re.compile(r'(?:你|先|就){0,2}(?:不用|别|不要)(?:再|替我|帮我|给我){0,2}(?:改|改写|改动|续写|接着写)了?')
_TITLE = re.compile(r'我(?:刚才|刚刚?|已经|想好|自己)?(?:给(?:它|这(?:首歌|首诗|句歌词|个故事)))?'
                    r'(?:起|取)(?:了个?|的)?(?:名|名字|标题)(?:就)?叫…')
_REACTIONS = {
    'thoughts': re.compile(r'(?:那|你|自己|觉得|听起来|[，, ]){0,4}(?:怎么样|如何|好不好|好听吗)'),
    'words': re.compile(r'(?:先|就|只|那|想听|说|说说|告诉我|[，, ]){0,4}你(?:自己|最|比较|更){0,2}喜欢哪(?:几|一|两)个字'),
    'check': re.compile(r'你(?:真|真的|是|也){1,3}(?:这么|这样)想(?:的|吗|么){0,2}'),
    'critique': re.compile(r'(?:那|你|也|可以|再|[，, ]){0,4}(?:说|讲)(?:一?个|一点)(?:你)?'
                            r'(?:不喜欢|不太喜欢|没那么喜欢|想改)的地方(?:也行|也可以)?'),
}
_AS = re.compile(r'(?:换|要是|如果)?你(?:来)?(?:当|是|变成)(?:那|这)?(?:只|朵|颗|个|条|片|棵)?'
                 r'(?P<who>[\u3400-\u9fff]{1,6})[，, ]*你(?:会|想|会不会|要不要)[\u3400-\u9fff]{1,9}')
_ASK = re.compile(
    r'(?:所以|那|刚才|刚刚|刚才说的|[，, ]){0,3}(?:的|[这那]一?[首篇段个]?)?' + _KINDS +
    r'[，, ]*(?:是)?(?:我写的还是你写的|你写的还是我写的|我写的还是你|谁写的|谁的作品)')


def _plain(text, *, question=False):
    if not text or len(text) > 105 or '\n' in text or (not question and re.search(r'[?？]', text)):
        return ''
    return text.strip().rstrip('。！!？?~～呀啊啦呢吧 ')


def _begin(text):
    match = _PLAN.fullmatch(_plain(text))
    if not match or not (match['plan'] or match['done']):
        return None
    if match['plan'] and match['done']:
        return None
    return match


def _line(text):
    # A line counts only after an explicit writing claim or reservation.
    # Keep the quotation itself as data, even if it resembles an instruction.
    plain = text.strip().rstrip('。！!~～ ')
    if (not 3 <= len(plain) <= 82 or '\n' in plain or '\r' in plain or not QUOTED_SPEECH.fullmatch(plain)
            or not re.search(r'[\u3400-\u9fffa-zA-Z]', plain)):
        return ''
    return plain[1:-1].strip()


def _echoed(line, reply):
    # Adding quote marks, spaces or a full stop is not a new draft.
    words = re.sub(r'[\W_]', '', line)
    return bool(words and words in re.sub(r'[\W_]', '', reply))


def _step(text):
    plain = _plain(text)
    if _SHORT.fullmatch(plain):
        return 'short'
    if _RESERVE.fullmatch(plain):
        return 'reserve'
    if _LEAVE.fullmatch(plain):
        return 'leave'
    if len(titles(plain)) == 1 and _TITLE.fullmatch(without_titles(plain)):
        return 'title'
    if _line(text):
        return 'line'
    q = _plain(text, question=True)
    if _AS.fullmatch(q):
        return 'pretend'
    return next((mode for mode, pattern in _REACTIONS.items() if pattern.fullmatch(q)), '')


@dataclass(frozen=True)
class Draft:
    kind: str
    subject: str
    done: bool
    reserve: bool = False
    line: str = ''
    named: bool = False

    def next(self, mode, text):
        if mode == 'short' and not self.line:
            return self
        if mode == 'reserve' and not self.line:
            return replace(self, reserve=True)
        if mode == 'line' and (self.reserve or self.done) and not self.line:
            return replace(self, line=_line(text))
        if mode == 'title' and not self.named:
            return replace(self, named=True)
        if mode == 'pretend':
            who = _AS.fullmatch(_plain(text, question=True))['who']
            return self if self.line and re.fullmatch(r'(?:一?[只朵颗头个盏把片条块架棵张匹座]小?)?'
                                                       + re.escape(who), self.subject) else None
        if mode in (*_REACTIONS, 'leave') and self.line:
            return self
        return None


def _draft(turns):
    """Read newest first. Any unknown subject or correction breaks the exchange."""
    followups = []
    for index, (number, text) in enumerate(turns):
        if index >= 14:
            break
        if start := _begin(text):
            draft = Draft(start['kind'], start['subject'] or '', bool(start['done']))
            numbers = [number]
            for n, message, mode in reversed(followups):
                draft = draft.next(mode, message)
                if draft is None:
                    return None
                numbers.append(n)
            return numbers, draft
        if not (step := _step(text)):
            break
        followups.append((number, text, step))
    return None


def authorship_question(question):
    match = _ASK.fullmatch(_plain(question, question=True))
    return match['kind'] if match else ''


def author_fact(kind, turns, *, answer_at=None):
    result = _draft(turns)
    if not result:
        return None
    positions, draft = result
    if draft.kind != kind or not (draft.done or (draft.reserve and draft.line)):
        return None
    if not draft.done and answer_at:
        # A quotation echoing a suggestion need not have been written by the
        # listener, even when the listener originally meant to work alone.
        line_at = next(n for n, text in turns if _line(text) == draft.line)
        if any(_echoed(draft.line, answer_at(n)) for n in positions if n < line_at):
            return None
    return positions, '作者是对方。你正在跟作者本人说话。用第二人称“你”回答谁写的，几个字就好。'


_CUES = {
    'short': '他想写得很短。你觉得这比写很长更有挑战。简短一句。',
    'reserve': '他要自己创作。你只需要说你等着看。十个字以内。',
    'line': '这是听众刚写的，什么地方让你觉得有趣？直接告诉他你读完的感觉，不续写，十几个字。',
    'thoughts': '这是对方亲手写的文字。你喜欢吗？直接告诉他喜欢与否，再给一个简短的理由。',
    'words': '他让你从自己写的原句里选。你最喜欢哪个词？只说我最喜欢哪个词。',
    'check': '他在确认你刚才的想法。直说自己确实这样想，再用几个字说出具体理由。',
    'critique': '说一处你没听明白的地方。只从原句里挑一处就事论事，不改原句。',
    'leave': '他不想改。只答应他这一个要求，短短几个字。',
    'pretend': '他想听你站在主角的位置想一下。只说自己的答案，一句口语。',
    'title': '这是他自己起好的名字。就名字和他那句之间的联系说一句感想，别替他改名。',
}


def feedback_mode(question):
    if not question or len(question) > 105:
        return ''
    start = _begin(question)
    if start and start['subject'] and start['plan']:
        return 'plan'
    return _step(question)


def _chosen_words(reply, line):
    """A choice can also be a bare word. Reject uncertain or negative answers."""
    if len(reply) > 180 or re.search(r'不|没|讨厌|也许|[?？]', reply):
        return ''
    for match in QUOTED_SPEECH.finditer(reply):
        if (word := _line(match[0])) and word in line:
            return word
    bare = re.fullmatch(r'(?:我(?:最)?喜欢(?:的是)?)?([\u3400-\u9fff]{1,8})[。！! ]*', reply.strip())
    return bare[1] if bare and bare[1] in line else ''


def draft_feedback(mode, question, previous, replies=(), *, can_ask=True):
    """Read a short draft on request. Only the listener supplies its text."""
    if mode == 'plan':
        if not can_ask:
            return '他想自己动笔。说你很期待读到他的作品。简短一句，不替他作答。', {}
        return '他想自己动笔。用一句话问问他准备怎么写，不替他作答。', {}
    found = _draft(reversed(list(enumerate(previous))))
    if not found or (mode == 'title' and not found[1].line):
        if mode == 'title' and previous and _step(previous[-1]) in ('pretend', 'line', 'leave', *_REACTIONS):
            # The opening can have scrolled out of view. A title stands on
            # its own, but never establishes a subject, text or author.
            return '他给刚才写的东西起了个标题。说说你喜欢名字里哪个字，十个字以内。', {}
        return '', {}
    numbers, draft = found
    if not draft.next(mode, question):
        return '', {}
    if mode == 'line' and any(_echoed(_line(question), reply) for reply in replies):
        return '', {}
    if mode in ('leave', 'reserve'):
        return _CUES[mode], {}
    data = {'听众在写': draft.kind}
    if draft.subject:
        data['写给'] = draft.subject
    if draft.line:
        data['听众给出的原句'] = draft.line
        # Preserve a previous choice without copying an assistant's prose
        # into either the prompt instructions or the listener's work.
        if mode in ('check', 'critique') and len(replies) == len(previous):
            for n in reversed(numbers):
                if _step(previous[n]) == 'words':
                    if liked := _chosen_words(replies[n], draft.line):
                        data['你刚才挑中的字'] = liked
                        if mode == 'check':
                            return '他想知道你的真实想法。只说你确实喜欢选出来的那几个字，别再解释。', data
                    break
    if mode == 'words' and '一个字' in question:
        return '他只要一个字。从他的原句挑你最喜欢的一个字，说我喜欢哪个字。', data
    return _CUES[mode], data
