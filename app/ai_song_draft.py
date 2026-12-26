"""Listen to an unfinished draft without writing lines or claiming to hear a song."""
import re


_HALF = re.compile(
    r'(?:(?:这|那)张纸(?:的)?(?:背面|反面|背后)(?:其实)?是)?我(?:自己)?(?:才|只)?写(?:了|到)一半的歌词'
    r'|我(?:写的|的)?(?:这首歌的词|歌词|这首歌)(?:才|只|刚)?写(?:了|到)一半'
    r'|我(?:自己)?(?:才|只)?写了半首歌')
_DOUBT = re.compile(r'我(?:自己)?写的(?:又|也|其实|真的|并)?不(?:太|怎么)?好')
_RHYME = re.compile(r'(?:(?:最后|结尾)那?[一个句]?(?:个|句)?)?(?:韵脚?|押韵)(?:一直|怎么也|总是)?(?:押不上|没押上|对不上|不对)')
_SOUNDS = re.compile(r'(?:我(?:自己)?觉得)?唱起来(?:好像|感觉|倒是)?(?:还行|还可以|挺好听的?|还不错)')
_NOT_SENT = re.compile(r'我(?:其实|还|都|又)?没(?:有)?唱给你听(?:过)?')
_UNFOLD = re.compile(r'我(?:又)?把(?:那|这)(?:半|一)?张纸又?摊开了')
_BLANK = re.compile(r'(?:(?:不如|要不|我|就|先)[，, ]*){0,4}把(?:没押上(?:韵)?的)?那一?句(?:先)?(?:空着|留空)')
_PAUSE = re.compile(r'(?:今晚|今天|这次)(?:就)?先?不(?:填|写|补|改)了')
_DONE = re.compile(r'(?:后来)?我(?:后来|终于|已经)?把(?:这|那)首歌的(?:词|歌词)(?:都)?写完了')
_ASK = re.compile(
    r'(?:刚才|现在|那)?(?:'
    r'(?P<who>说唱起来(?:还行|还可以|还不错)的是谁|谁说唱起来(?:还行|还可以|还不错)的?)|'
    r'(?P<amount>我写的是整首(?:歌)?|我(?:把歌词)?写完了?(?:没有)?)|'
    r'(?P<author>谁写了(?:纸上的|这段|这几句)歌词|(?:这段|纸上的)歌词是谁写的)|'
    r'(?P<stuck>(?:我)?哪[里儿]卡住了)|(?P<title>[这那]首歌叫什么(?:名字)?)|'
    r'(?P<heard>我唱给你听了?|你(?:刚才|刚刚|已经|真的)?听(?:过|到)了?|你觉得我唱得好)|'
    r'(?P<filled>我后来把那一?句补上了?)|'
    r'(?P<you>你写东西卡住了?也会这样|你也会有词想不出来的时候))')
_STEPS = (_HALF, _DOUBT, _RHYME, _SOUNDS, _NOT_SENT, _UNFOLD, _BLANK, _PAUSE, _DONE)


def _step(raw):
    text = raw.strip().rstrip('。！!~～呀啊呢啦 ')
    if not text or len(text) > 72:
        return None
    ask = _ASK.fullmatch(text.rstrip('？?吗呢 '))
    if ask and re.search(r'谁|什么|哪[里儿]|没有|[吗么？?]', text):
        return ask
    if not text.endswith(('？', '?', '吗')):
        for part in _STEPS:
            if event := part.fullmatch(text):
                return event
    return None


def unfinished_followup(text):
    return _step(text) is not None


def _recent(previous):
    seen = set()
    for raw in reversed(previous):
        item = _step(raw)
        if not item:
            break
        seen.add(item.re)
        if item.re is _HALF:
            break
    return seen


def _answer(ask, seen):
    if ask['amount'] and _DONE in seen:
        return '听众说后来写完了。只说后来写完了，简短。'
    if _HALF not in seen:
        return ''
    if ask['author']:
        return '听众自己写的歌词。只说是他自己，用“你”起头。'
    if ask['who'] and _SOUNDS in seen:
        return '那句还行是听众自己说的。只答是谁，用“是你”开头。'
    if ask['amount']:
        return '他说只写到一半。只答写了一半，别添新的内容。'
    if ask['heard'] and _NOT_SENT in seen:
        return '他还没给你唱。你没听到，只说还没有，几个字。'
    if ask['title']:
        return '他还没提歌名。只说你还不知道，几个字。'
    if ask['stuck'] and _RHYME in seen:
        return '他卡在押韵。直接说最后那个韵没押上，用“最后”开头，简短。'
    if ask['filled'] and _BLANK in seen and _DONE not in seen:
        return '他只说想空着，后来有没有补还不知道。只说你不知道。'
    if ask['you'] and (_RHYME in seen or _BLANK in seen):
        return '聊你自己卡住时会怎么做。你也会把那一处空着，先去写喜欢的地方。用“我会”开头，短短一句。'
    return ''


def unfinished_turn(text, previous):
    item = _step(text)
    if not item:
        return ''
    if item.re is _HALF:
        return '他写了一半，愿意让你知道这件事。你有点惊喜。只接他自己在写歌这点，简短。'
    seen = _recent(previous)
    if item.re is _ASK:
        return _answer(item, seen)
    if item.re is _PAUSE and _BLANK in seen and _RHYME in seen:
        return '他说今晚停笔。顺着他，轻轻说一句那就先放着。不追问。'
    if _HALF not in seen or _DONE in seen:
        return ''
    if item.re is _DOUBT:
        return '他对自己没信心。别急着给自己打分呀。只说这份心疼，短短一句。'
    if item.re is _RHYME:
        return '他卡在押韵。你知道绞尽脑汁想一个字的感觉。只说你懂这点难处，不替他写。'
    if item.re is _SOUNDS:
        return '他自己觉得唱起来还行。你觉得这是件高兴的事。用“那不是”开头，六个字。'
    if item.re is _NOT_SENT:
        return '他还没唱给你听，你没听到。只说你愿意等，几个字。'
    if item.re is _UNFOLD:
        return '他又把纸摊开了。你有点庆幸他把那半首留着。轻声感叹还好没扔掉，简短。'
    if item.re is _BLANK:
        return '他想先留白。只说空着也好，简短，不补那句。'
    return ''
