"""A short exchange about a listener's comment, kept apart from her own inbox."""
from dataclasses import dataclass
import re

from app.ai_calls import NAME
from app.ai_sharing import refers_to_contact
from app.ai_turn import QUOTED_SPEECH


_PEER = r'(?:同桌|同学|朋友|室友|同事|姐姐|哥哥|妹妹|弟弟|搭档|队友)'
_MEDIA = r'(?:小?动画|短片|视频|画作?|插画|漫画|歌|作品|照片)'
_TIME = r'(?:(?:今天|昨晚|昨天|刚才|刚刚|后来|晚上打开看)[，, ]*)?'
_ADDRESSED = re.compile(
    rf'{_TIME}(?:我(?:刚|也|还)?给(?:我的)?(?P<to>{_PEER})|(?:我的?)?(?P<by>{_PEER})(?:也|刚)?给我)'
    rf'(?:(?:画|拍|做|唱|写)?的(?:第一[部张幅首个条]|那[部张幅首个条]|新)?(?P<work>{_MEDIA})(?:下|下面)?'
    r'(?:留了(?:一?句(?:话|评论)|言)|写了句话)|'
    r'(?:留|发|写)了(?:一?条)?(?:留言|评论))')
_INBOX = re.compile(
    rf'{_TIME}(?:我(?:也|刚|今天|以前){{0,2}})?收到(?:了|过)?(?:第一|一)?条'
    r'(?:(?:只)?写(?:着|了)(?P<words>.+)的)?(?:评论|回复|留言)')
# Only everyday reactions. Nothing the listener types is pasted into a cue.
_PRAISE = (r'(?:(?:太|真|好|很|特别|真的|超级)){0,2}(?:好看|好听|可爱|有趣|有意思|棒|精彩|喜欢|厉害|好玩)'
           r'(?:了|啊|呀|啦|呢|哦|哇)?')
_QUIP = re.compile(
    r'(?:哇+|哇哦|哇塞|啊+|哈哈+|加油|再来点(?:儿)?|再来一个|还有吗|等更新|期待下一(?:部|集|篇|期|个)|'
    rf'{_PRAISE})[!！。]?')
_NUM = r'[一二两三四五六七八九1-9]'
_COUNT = re.compile(rf'(?P<who>我|他|她|{_PEER})(?:只|就|才)?(?:写|留|发)了(?P<num>{_NUM})个字')
_TEXT = re.compile(rf'(?:(?P<who>我|他|她|{_PEER})(?:写|留|回)(?:了|的是|的)?|(?:就)?是(?:个|这几个字)?)?'
                   r'[,，：: ]*(?P<words>[“「『"‘].+)')
_LAUGH = re.compile(rf'(?P<who>他|她|{_PEER})(?:说|告诉我)(?P=who)?(?:盯着|看着|看到)那条(?:留言|评论)'
                    r'(?:傻|直)?笑了(?:好久|半天|一会儿?)')
_GUESS = re.compile(rf'(?:那)?你(?:来)?猜猜?(?P<who>她|他|{_PEER})(?:为什么|怎么|为啥)(?:会)?笑(?:的)?')
_ONLY_GUESS = re.compile(r'(?P<who>[她他])没说[。.！!，, ]*我(?:刚才|只是|只|就是){1,2}想听你猜猜?')
_AUTHOR = re.compile(r'(?:那|所以)?(?:到底|刚才)?(?:那条(?:留言|评论))?(?:是)?谁给谁(?:留的言|写的|留了言)(?:来着)?')
# The general vocative parser keeps "小八，那两个字" in case the name itself
# is being discussed. Only a matching quotation and a sender can disambiguate it.
_CONFIRM = re.compile(rf'(?:{NAME}[，, ]+)?那(?P<num>{_NUM})个字(?:是|是不是)'
                      r'(?:(?P<by>[他她])(?:留|写)给我|我(?:留|写)给(?P<to>[他她]))的')
_MINE = re.compile(rf'是我写的那(?P<num>{_NUM})个字')
_READ = re.compile(r'(?:刚才我说|刚才|那)?我(?:刚才)?(?P<verb>收到|写|留)的(?:那条|这条|那句)?'
                   r'(?:评论|回复|留言)(?:里|上)?(?:写了|写的?是|说了|是)什么(?:来着)?')
_THEIR_WORDS = re.compile(rf'(?P<who>他|她|{_PEER})(?:写|留)(?:的|了)什么(?:来着)?')
_SAME = re.compile(r'(?:那|所以)?你(?:刚才|当时)?(?:说|收到|讲|提到)的(?:也|就)?是这(?:个字|两个字|几个字|句话)')
_OWN = re.compile(r'(?:我知道了?|我知道啦|知道了|对|嗯)?[，, ]*那是我(?:收到)?的')
_IF = re.compile(r'(?:如果|假如|换成|要是)你也?(?:看到|收到)(?:(?:这种|这条|这样的)(?:留言|评论)|这样一句)(?:怎么办|会怎样|会怎么想)?')
_ALSO = re.compile(r'你也会这样')
_REPLY = re.compile(rf'(?:那)?我(?:要不要|该不该)再?给(?P<who>她|他|{_PEER})(?:回|留)一?句')
_WRITE = re.compile(rf'我想(?:再|再去|又)?给(?P<who>他|她|{_PEER})(?:再)?留(?:一?句|言|条留言)')
_NEXT = re.compile(r'(?:就|只)(?:想)?说(?:我)?(?:还)?想看(?P<who>她|他)的下一(?P<unit>部|集|个作品)'
                   r'[，, ]*(?:好不好|可以|行不行)?')
_STOP = re.compile(r'(?:先)?(?:别|不用)(?:帮我|替我)写了?[，, ]*我(?:想|要|还是)?自己(?:试试|写|来)')
_LONGER = re.compile(r'(?:那)?下次我(?:给你)?写(?:长|多)一?点(?:给你)?')
_POST = re.compile(rf'{_TIME}我(?:第一次|刚|今天|昨天)?(?:在网上)?(?:发了一?[个张幅首部]|(?P<held>把))'
                   rf'(?:自己(?:做|画|唱|写|拍)的)?(?P<work>{_MEDIA})(?(held)发(?:了出去|到网上了?))')
_SPAN = r'(?P<span>[一二两三四五六七八九十0-9]{1,3}(?:秒钟?|分钟))'
_DURATION = re.compile(rf'(?:其实|总共|加起来|一共)?(?:就|才|只有|是|也就)?{_SPAN}')
_EFFORT = re.compile(rf'(?:为了这{_SPAN}[，, ]*)?'
                     r'(?:我|整整|却|可是|但是|[，, ]){0,3}(?:做|画|写|拍|剪|录|用|花)了我?(?:整整)?'
                     r'(?P<took>一晚上?|一整晚|一整天|半天|[一二两三四五六七八九十0-9]{1,2}(?:个小时|个晚上|天|周))')
_REREAD = re.compile(rf'(?:就?为了这(?P<num>{_NUM})?个字[，, ]*)?我(?:又|反复|来回|一共)?'
                     r'(?:点进去|点开|打开)?看了(?P<times>[一二两三四五六七八九十0-9]{1,3}(?:次|遍))')
_TIMES = re.compile(r'(?:那|刚才)?我(?:来回|一共|反复)?(?:点开|点进去)?看了(?:几|多少)(?:次|遍)(?:来着|了)?')
_CELEBRATE = re.compile(r'(?:这次|这回|今天)?(?:先)?(?:别|不用|不)(?:提|给|给我提|给我)(?:建议|意见)[，, ]*'
                        r'(?:就|只)?(?:为|替)我(?:高兴|开心)(?:一下|一会儿?)?(?:就好|就行|就够了)?')
_SHARE = (_COUNT, _TEXT, _LAUGH, _ONLY_GUESS, _MINE, _OWN, _POST, _DURATION, _EFFORT, _REREAD)
_ASK = (_AUTHOR, _CONFIRM, _READ, _THEIR_WORDS, _GUESS, _SAME, _IF, _TIMES, _ALSO, _REPLY)


def _plain(raw):
    if len(raw) > 84 or '\n' in raw or '\r' in raw:
        return ''
    return raw.strip().rstrip('。.！？!?啊呀吗呢哦啦~～ ')


def _telling(raw):
    text = raw.rstrip('。.！!~～… ')
    return '' if text.endswith(('?', '？', '吗', '么', '呢', '吧')) else _plain(text)


def _words(raw):
    if raw and QUOTED_SPEECH.fullmatch(raw) and _QUIP.fullmatch(raw[1:-1]):
        return raw[1:-1]
    return ''


def received_words(raw):
    inbox = _INBOX.fullmatch(_telling(raw))
    return _words(inbox['words']) if inbox else ''


def inbox_notice(raw):
    inbox = _INBOX.fullmatch(_telling(raw))
    return bool(inbox and not inbox['words'])


def compares_comments(line):
    return bool(_SAME.fullmatch(line))


def _number(value):
    return int(value) if value.isdigit() else '零一二三四五六七八九'.index(value.replace('两', '二'))


def _length(words):
    return len(words.rstrip('!！。'))


@dataclass
class _Comment:
    sent: bool
    peer: str = ''
    work: str = ''
    count: int = 0
    words: str = ''
    pronoun: str = ''
    smiled: str = ''
    times: str = ''
    span: str = ''
    last: object = None

    def roles(self):
        contact = '你的' + self.peer if self.peer else '对方'
        writer, reader = ('你', contact) if self.sent else (contact, '你')
        return {'留言人': writer, '收留言的人': reader}

    def contact(self, who):
        if self.peer and not refers_to_contact(who, self.peer):
            return False
        if who in ('他', '她'):
            if self.pronoun and self.pronoun != who:
                return False
            self.pronoun = who
            return True
        return who == self.peer

    def writer(self, who):
        return who == '我' if self.sent else self.contact(who)

    def praised(self):
        return bool(not self.sent and self.work and re.fullmatch(_PRAISE, self.words.rstrip('!！。')))


def _open(raw):
    text = _telling(raw)
    if pair := _ADDRESSED.fullmatch(text):
        return _Comment(bool(pair['to']), pair['to'] or pair['by'], pair['work'] or '')
    if inbox := _INBOX.fullmatch(text):
        words = _words(inbox['words'])
        if words or not inbox['words']:
            return _Comment(False, count=_length(words), words=words)


def _event(raw):
    line = _plain(raw)
    if line:
        for pattern in _ASK + (_SHARE if _telling(raw) else ()):
            if match := pattern.fullmatch(line):
                return match


def guessing_comment(question):
    return bool(_GUESS.fullmatch(_plain(question)))


def comment_followup(question):
    return bool(_event(question) or _LONGER.fullmatch(_telling(question)))


def _accept(note, event):
    """An unexplained intervening message closes the exchange, even a plausible guess."""
    kind = event.re
    if kind is _POST:
        if note.sent or note.work or note.words or note.count:
            return False
        note.work = event['work']
    elif kind is _DURATION:
        if note.work not in ('动画', '小动画', '短片', '视频', '歌') or note.last is not _POST:
            return False
        note.span = event['span']
    elif kind is _EFFORT:
        if note.last not in (_POST, _DURATION) or (event['span'] and event['span'] != note.span):
            return False
    elif kind is _REREAD:
        if note.sent or not note.words:
            return False
        if '为了' in event[0] and note.count != _number(event['num'] or '一'):
            return False
        note.times = event['times']
    elif kind is _TIMES:
        if not note.times:
            return False
    elif kind is _ALSO:
        if note.last not in (_TIMES, _REREAD):
            return False
    elif kind is _REPLY:
        if not note.praised() or not note.contact(event['who']):
            return False
    elif kind is _COUNT:
        if note.words or note.count or not note.writer(event['who']):
            return False
        note.count = _number(event['num'])
    elif kind is _TEXT:
        words = _words(event['words'])
        if (not words or note.words or (note.count and _length(words) != note.count)
                or (event['who'] and not note.writer(event['who']))):
            return False
        note.count, note.words = _length(words), words
    elif kind is _LAUGH:
        if not note.sent or not note.words or not note.contact(event['who']):
            return False
        note.smiled = event['who']
    elif kind is _GUESS or kind is _ONLY_GUESS:
        if not note.smiled or event['who'] != note.smiled or (kind is _ONLY_GUESS and note.last is not _GUESS):
            return False
    elif kind is _CONFIRM or kind is _MINE:
        if not note.words or note.count != _number(event['num']) or (kind is _MINE and not note.sent):
            return False
        if kind is _CONFIRM and not note.contact(event['by'] or event['to']):
            return False
    elif kind is _READ:
        if (event['verb'] == '收到') == note.sent:
            return False
    elif kind is _THEIR_WORDS:
        if not note.words or not note.writer(event['who']):
            return False
    elif kind in (_OWN, _SAME, _IF):
        if not note.words or note.sent or (kind is _OWN and note.last is not _SAME):
            return False
    note.last = kind
    return True


def _history(previous, note=None):
    for raw in previous:
        if start := _open(raw):
            note = start
        elif note:
            event = _event(raw)
            if not event or not _accept(note, event):
                note = None
    return note


def reread_post(previous):
    """A clip can still be visible when its introductory 'I got a comment' is not."""
    if not previous:
        return False
    clipped = _Comment(False) if _POST.fullmatch(_telling(previous[0])) else None
    note = _history(previous, clipped)
    return bool(note and note.last is _REREAD and note.work)


def _writing(question, previous):
    if _WRITE.fullmatch(_telling(question)):
        return '他想自己再留一句话。听他想写什么，只表示乐意听。'
    if not previous:
        return ''
    start = _WRITE.fullmatch(_telling(previous[-1]))
    if start and (draft := _NEXT.fullmatch(_plain(question))):
        peer = start['who']
        if (peer == draft['who'] if peer in ('他', '她') else refers_to_contact(draft['who'], peer)):
            return f'他请你代拟一句给朋友的留言。只写很想看下一{draft["unit"]}，开头用“好想”，简短。'
    if (_STOP.fullmatch(_telling(question)) and (start or
            (len(previous) > 1 and _NEXT.fullmatch(_plain(previous[-1])) and _WRITE.fullmatch(_telling(previous[-2]))))):
        return '他想自己写，交给他吧。轻轻答应一声就好，三四个字。'
    return ''


def _timing(event, previous):
    # A time statement may precede the first comment about the piece.
    if not previous:
        return '', {}
    last = _telling(previous[-1])
    span = _DURATION.fullmatch(last) if event.re is _EFFORT else None
    if span and len(previous) >= 2:
        last = _telling(previous[-2])
    if not (post := _POST.fullmatch(last)):
        return '', {}
    if (span or event.re is _DURATION) and post['work'] not in ('动画', '小动画', '短片', '视频', '歌'):
        return '', {}
    if event.re is _DURATION:
        return '他说的是作品的时长。你觉得这么短也很有意思，只说这一点。', {}
    if event['span'] and (not span or event['span'] != span['span']):
        return '', {}
    data = {'制作耗时': event['took']}
    if span:
        data['作品时长'] = span['span']
        if '秒' in span['span']:
            return '他花在作品上的时间比成片长得多。说你佩服他的用心，用“这么”起头，十来个字。', data
    return '他在补充花在作品上的时间。你很佩服他的耐心。用“你真”起头，只夸他有耐心，十个字。', data


def comment_turn(question, previous, *, can_ask):
    if _CELEBRATE.fullmatch(_telling(question)):
        return '他想让你只替他高兴。用“太”开头，欢呼一声就好。', {}
    if writing := _writing(question, previous):
        return writing, {}
    if note := _open(question):
        if note.words:
            cue = ('他刚跟你分享他收到的留言。你喜欢这条留言。用“你”开头，问他那时候高不高兴。' if can_ask else
                   '他分享的是他收到的留言。对他得到的这份肯定说一句替他开心的话。用“替你”开头，几个字。')
            return cue, {'留言内容': note.words}
        if note.sent:
            return ('他刚给别人留了言。你很好奇，问他写了什么。' if can_ask else '他给别人留了言。听他讲，简单应一声。'), {}
        return ('他收到了一条留言。你想知道上面写了什么，只问这一句。' if can_ask else '他收到了一条留言。简单应一声。'), {}
    event = _event(question)
    longer = _LONGER.fullmatch(_telling(question))
    if event and event.re is _POST:
        cue = ('他发了自己的作品。你还没见到作品。只问他发出去的时候紧不紧张，用“发”开头。' if can_ask else
               '他把自己的作品发出去了，没给你看。你只有分享的喜悦。用“替你”开头，几个字，说完就停。')
        return cue, {}
    if event and event.re in (_DURATION, _EFFORT):
        return _timing(event, previous)
    if not (event or longer) or not (note := _history(previous)):
        return '', {}
    if longer and note.last is _IF:
        return '他还想下次给你写留言。你很期待这条留言。用“那我就”开头，简短。', {}
    if not event or not _accept(note, event):
        return '', {}
    kind = event.re
    if kind is _REREAD:
        return ('他自己反复点开看别人给他的留言。这点开心你懂。说如果换成你也会这样。用“我也会”开头，简短。',
                {'回去看的次数': note.times, '留言内容': note.words})
    if kind is _TIMES:
        return '是他自己回去看了几次？按上面的次数，只说数字和量词。', {'回去看的次数': note.times}
    if kind is _ALSO:
        return '换成你也会忍不住反复点开看。说你看完也会偷偷再看一遍。用“我也会”开头，简短。', {}
    if kind is _REPLY:
        return '他在想要不要回一句谢谢。你赞成他自己回。只表示赞成，用“可以”起头，三四个字。', {}
    if kind is _COUNT:
        if note.count == 1 and can_ask:
            cue = ('他说收到的留言只有一个字。你很好奇，问哪个字，就一个短问句。' if not note.sent
                   else '他写的留言只有一个字。你很好奇，问哪个字，就一个短问句。')
            return cue, {}
        return ('你还没听他讲留言内容，只知道字数。用“哪”开头好奇地问几个字。' if can_ask else
                '他要讲留言内容。听他继续说，只说你在听。'), {}
    if kind is _TEXT:
        if note.praised():
            return '对方夸的是他的作品。用“听得我”开头，只说你也跟着开心。', {'留言内容': note.words}
        if not note.sent and note.count == 1:
            return '这是他收到的留言。你也被这个字逗乐了。用“一个”开头，讲你看着也想笑，十个字。', {'留言内容': note.words}
        if not note.sent and note.words.startswith(('等更新', '期待下一')):
            return '他收到很鼓舞人的留言。用“已经有人”开头，替他高兴，简短。', {'留言内容': note.words}
        cue = ('他写给朋友的留言很短。只说你很喜欢这句，用“我喜欢”开头。' if note.sent
               else '他刚告诉你自己收到的留言。用“替你”开头，替他高兴，只说你的反应。')
        return cue, {'留言内容': note.words}
    if kind is _LAUGH:
        return '听他说朋友看了留言傻笑。说你也跟着笑了。用“我都”开头，一句。', {}
    if kind is _GUESS:
        return '对方在看他写的留言。你猜对方也许是觉得作品有人喜欢，很高兴。用“我猜”开头，简短。', {'留言内容': note.words}
    if kind is _ONLY_GUESS:
        return '刚才只是猜的。你挺想知道答案。用“我也想知道”起头，只说答案还不知道。', {}
    if kind in (_AUTHOR, _CONFIRM):
        cue = '他问谁给谁留言。' if kind is _AUTHOR else '他在确认留言的方向。'
        # The peer is a role from _PEER, never a name taken from free text.
        if note.sent:
            cue += f'是听众本人给{note.peer}写的。用“你给”开头，答谁给谁留言。'
        elif not note.peer:
            cue += '他收到别人写的留言，没提对方的名字。只答有人给他留了言，用“有人”开头。'
        elif kind is _AUTHOR:
            cue += f'只说他{note.peer}给他留言这件事，用“你{note.peer}”起头。'
        else:
            cue += f'直接告诉他是{note.peer}写给他的，用“是你{note.peer}”起头，八个字。'
        return cue, note.roles()
    if kind is _MINE:
        return '写留言的人是他。只答“你”写的，几个字就好。', {}
    if kind in (_READ, _THEIR_WORDS):
        if note.words:
            return '他想听那条留言。只念上面留言内容里的字。', {'留言内容': note.words}
        return '他还没说留言写了什么。只说你还不知道。', {}
    if kind is _OWN:
        return '那条留言是他收到的。你已经明白了，只简短应一声。', {}
    if kind is _IF:
        return '假如你收到这样的留言，你会有多高兴？用“我会”开头，讲你自己。', {'留言内容': note.words}
    return '', {}
