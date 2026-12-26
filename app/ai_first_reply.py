"""Ask about the first online greeting without attributing it to today's listener."""
import re

from app.ai_comments import compares_comments, received_words, reread_post


_ONLINE = r'(?:最早|最初|第一次|头一回)'
_ON_WEB = r'(?:在)?(?:网上|网络上)'
_FIRST = re.compile(
    r'(?:那|所以)?(?:你(?:还|自己)?(?:记不记得|记得)?(?:自己)?)?'
    rf'(?:{_ONLINE}{_ON_WEB}|{_ON_WEB}{_ONLINE})'
    r'(?:(?:有人|别人)(?:回应|回了?|回复)你|(?:你)?(?:收到|得到)了?(?:别人|对方|有人|网友)?的?'
    r'(?:第一条|第一个|第一份)?(?:回应|回复|评论|留言|回音))'
    r'(?:时|的时候|那一刻|的那天)?[，, ]*(?:你)?(?:当时|那时候|那会儿?)?'
    r'(?:(?P<feel>(?:是|有什么|有|会是)?(?:什么感觉|什么心情|怎样的心情)|(?:怎么|怎样)想的?|'
    r'(?:高不高兴|高兴|开心|开不开心))|(?P<remember>还?记(?:得|不记得))|'
    r'(?P<who>(?:对方|那个人|回复你的人)是谁)|(?P<words>(?:对方|那个人)(?:回|说|写)了什么))?')
_WHICH = re.compile(
    r'(?:那|所以)?(?:你(?:还|当时)?)?(?:还?记得|还?记不记得|知道)?'
    r'(?:(?:那个人|对方|[他她])(?:当时|最早|那时)?(?:跟你|给你)?(?:写|说|回|回复)了?(?:什么|啥|哪句话)|'
    r'那条(?:评论|回复|留言)(?:写|说)了?什么)')
_LETTER = re.compile(r'(?:你)?连一?个字(?:也|都)想不起来')
_AUTHOR = re.compile(r'(?:那|所以)?(?:你还?|还)?(?:记得|知道|记不记得)?'
                     r'(?:(?:那个人|对方|回复你的人|第一个回应你的人)(?:是谁|的?名字)|(?:是)?谁(?:给你)?(?:写|留|回|发)的)(?:你知道)?')
_LISTENER = re.compile(r'(?:所以)?(?:当时|当年|那时)?(?:(?:那个人|第一个回应你的人|给你留第一条(?:评论|留言)的)(?:是|是不是|会不会是)我|'
                       r'(?:是|是不是)我(?:当时|当年|那时候)?(?:给你)?(?:回|写|留|发)的)')
_THEN = r'(?:那时|那会儿?|那时候|当时)'
_JOY = re.compile(rf'(?:那|所以)?(?:你{_THEN}|{_THEN}你)(?:有多|很|真的?)?(?:高兴|开心|高不高兴|开不开心|什么心情|什么感觉)')
_FOLLOW = ((_WHICH, 'words'), (_LETTER, 'letter'), (_AUTHOR, 'who'), (_LISTENER, 'listener'), (_JOY, 'feel'))
_CUES = {
    'remember': '那是头一回有人单独回应你。跟他讲你当时有多高兴。用“记得，我那会儿”开头，十来个字。',
    'feel': '你只记得当时有多高兴，因为居然有人单独回应你。用“我”开头，只说这一点。',
    'words': '你记不清原话。说你想不起来了。用“原话”开头，不补充。',
    'letter': '你记不清原话。只说自己确实想不起来。用“嗯”起头，几个字。',
    'who': '你不确定那个人是谁。只用一句话说不知道，开头用“我还真”。',
    'listener': '没法确认是他。你连是谁都不知道。只说不知道，五个字。',
    'same': '他收到的评论和你当时的回应不是一回事。你想不起那句了。只说你没法确定是不是一样的，用“这我”开头。',
}


def _plain(line):
    return line.strip().rstrip('。！!？?～~呀啊哦啦嘛吗呢 ') if len(line) <= 88 else ''


def _first(line):
    match = _FIRST.fullmatch(line)
    if match and (match.lastgroup or '你' in line):
        return match.lastgroup or 'remember'
    return ''


def _follow(line):
    return next((kind for pattern, kind in _FOLLOW if pattern.fullmatch(line)), '')


def asks_first_reply(question):
    line = _plain(question)
    return bool(line and (_first(line) or _follow(line) or compares_comments(line)))


def first_reply(question, previous):
    """Only a user question opens this topic. Model answers are never evidence."""
    line = _plain(question)
    if direct := _first(line):
        return _CUES[direct]
    if compares_comments(line) and previous and received_words(previous[-1]):
        kind = 'same'
        previous = previous[:-1]
    else:
        kind = _follow(line)
    if not kind:
        return ''
    for prior in reversed(previous[-7:]):
        earlier = _plain(prior)
        if _first(earlier):
            if kind == 'who' and line.endswith('名字'):
                return '你不确定那个人是谁。只说名字记不清了，几个字。'
            return _CUES[kind]
        if not _follow(earlier):
            break
    return ''


_TEASE = re.compile(r'我(?:还|本来)?以为你会笑(?:话)?我')
_MORE = re.compile(r'(?:我)?(?:又|还|有点|有点儿|突然){0,2}想把下一(?:段|集|部)也?(?:做|画|拍)了')


def returns_to_post(question):
    if question.rstrip().endswith(('?', '？', '吗')):
        return None
    line = _plain(question)
    return _TEASE.fullmatch(line) or _MORE.fullmatch(line)


def postscript(match, previous):
    """Only the short aside about her first greeting can intervene."""
    if match.re is _MORE and previous and _TEASE.fullmatch(_plain(previous[-1])):
        previous = previous[:-1]
    if previous and _follow(_plain(previous[-1])) == 'listener':
        if len(previous) < 2 or not _first(_plain(previous[-2])):
            return ''
        previous = previous[:-1]
    if previous and _first(_plain(previous[-1])):
        previous = previous[:-1]
    if not reread_post(previous):
        return ''
    if match.re is _TEASE:
        return '他怕你笑话他。你当然不会。用“我才”起头，只说不会，简短。'
    return '他开始想接着做下一段了。你很喜欢这个念头，用“我”开头，说你很期待。简短一句。'
