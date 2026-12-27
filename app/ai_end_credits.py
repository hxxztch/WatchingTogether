"""When the lights come on, a listener may want company, not a plot summary."""
from dataclasses import dataclass
import re
from typing import Optional

from app.ai_contacts import CONTACT, Contact, contact_name
from app.ai_sharing import short_statement


_FINISHED = re.compile(r'(?:我)?(?:刚刚?|刚才|才)?(?:看完(?:了)?(?:一[场部])?电影|从(?:电影院|影院)出来)了?')
_CREDITS = re.compile(r'(?:电影结束了[，,。 ]*)?我还?在等(?:片尾)?字幕(?:走完|放完|结束)')
_EXTRA = re.compile(r'我还?在等(?:片尾)?彩蛋')
_RESULT = re.compile(r'(?:结果|真的|果然|最后|居然)?(?P<result>没有|有|没)(?:片尾)?彩蛋了?')
_KNOW = re.compile(r'(?:那)?(?:你知道)?(?:这部(?:电影|片子)?|它)?(?:有没有|有|没有|没)(?:片尾)?彩蛋吗?')
_WORTH = re.compile(r'(?:那)?(?:换成|要是|如果是)?你会(?:不会)?觉得(?:亏|白等了?|浪费时间)吗?')
_FAVOURITE = re.compile(r'我?最喜欢的?(?:居然|竟然|反而)?是(?:片尾)?字幕')
_GUESS = re.compile(r'(?:那)?你猜(?:猜|一下)?(?:为什么|为啥)')
_FOUND = re.compile(r'我在(?:上面|字幕里|片尾|片尾字幕里)(?:找到|看到|看见)了' + rf'(?P<who>{CONTACT})的名字')
_WHO = re.compile(r'(?:那|刚才|你还记得|我看到的)?是?谁的名字')
_NAME = re.compile(r'(?:那|你知道)?(?P<who>[他她])?叫什么(?:名字)?吗?')
_TELL = re.compile(r'我(?:好)?想告诉(?P<who>[他她])我(?:看见|看到)了')
_WAIT = re.compile(r'(?:那|换成)?你(?:会不会|也会|会)(?:等到最后|等字幕走完|看完字幕)吗?')
_SONG = re.compile(r'(?:其实)?我(?:其实|只|就是|只是)?(?:是)?想听完(?:这首|那首)?片尾曲')
_HEAR = re.compile(r'你(?:现在|也|能|真的){0,3}听(?:得到|得见|见|到)(?:片尾曲)?了?吗?')
_SOURCE = re.compile(r'(?:那)?你怎么知道我(?:在|想)听(?:完)?片尾曲的?')
_TITLE = re.compile(r'(?:(?:那|[这那]首)?片尾曲|[这那]首歌)(?:叫|是)什么(?:名字|歌)?')
_LIGHTS = re.compile(r'灯(?:都)?亮了[，,。 ]*(?:大家|其他人)(?:都)?走了')
_SITTING = re.compile(r'我还(?:在|坐着|坐在那儿|坐在座位上)')
_STAY = re.compile(r'(?:其实|我|就是|是|只|还){0,4}不想(?:马上|这么快|立刻)?(?:走|回去|起身)')
_ALONG = re.compile(r'(?:那|你)?(?:能|可以|来)?陪我(?:再)?坐一会儿?吗?')
_BYE = re.compile(r'(?:好啦|好了|好|那|嗯|[，, ]){0,3}(?:我要走了?|我先走了?|我走了)')
_NEXT = re.compile(r'(?:那|好|[，, ]){0,3}(?:回头|下次|一会儿?)再?聊')
_RELEVANT = re.compile(r'字幕|片尾|电影|彩蛋|等到最后|看完|听|灯亮|灯都亮|坐|走|回去|起身|名字|亏|白等|'
                       r'等了个|为什么|为啥|叫什么|想告诉|再?聊|嗯')


def ending_followup(line):
    return len(line) <= 60 and bool(_RELEVANT.search(line))


def ending_start(text, can_ask):
    if _FINISHED.fullmatch(text):
        if can_ask:
            return '他刚看完电影。你很好奇他现在脑子里还留着哪个画面。只问“现在还记得哪个画面呀？”'
        return '他刚从电影里出来。你会想在座位上多坐一会儿。只说自己，不追问。'
    if _CREDITS.fullmatch(text):
        return '他在等字幕走完。你自己喜欢趁这时候听配乐。用“我喜欢”起头，十几个字，不追问。'
    if _EXTRA.fullmatch(text):
        return '他还在等彩蛋。你也想知道有没有，想跟他一起等一等。直接说“那我也等一等”，不追问。'
    return ''


@dataclass
class LastMinutes:
    extra: str = ''
    focus: str = ''
    name: Optional[Contact] = None
    song: bool = False
    staying: bool = False
    leaving: bool = False

    def follow(self, line, *, can_ask=False):
        text = short_statement(line).rstrip('.')
        q = line.strip().rstrip('？?。.!！呢啊呀吧啦~～ ')
        # The facts can last for the screening. Ellipsis only inherits a live subject.
        prior, self.focus = self.focus, ''
        if self.leaving:
            return '他要走了。只说“好，回头聊”。' if _NEXT.fullmatch(text) else ''
        if _BYE.fullmatch(text):
            self.leaving = True
            return '他准备起身离开。只说“好，慢慢走”。'
        if _WAIT.fullmatch(q):
            return '他问你会不会留到最后。用“我会”开头，只说等到最后一个音落下。'
        # 有彩蛋！ reports a result, while 有彩蛋？ asks about it.
        if m := _RESULT.fullmatch(text):
            self.extra = '有' if m['result'] == '有' else '没有'
            if self.extra == '没有':
                return '他没等到彩蛋。你也有一点落空。只说“啊，还真没等到呀”。'
            return '他等到彩蛋了。轻快地说“嘿，等到啦”。'
        if _KNOW.fullmatch(q):
            if self.extra:
                return f'这是他自己告诉你的。只说“你刚说{self.extra}彩蛋”。'
            return '还不知道是哪部电影。只说“我也不知道有没有彩蛋”。'
        if self.extra == '没有' and text in ('等了个寂寞', '白等了'):
            return '他说白等了。你也觉得可惜。只说“唉，白等一场”，不追问。'
        if _WORTH.fullmatch(q):
            return '他问你自己的感受。你能多坐一会儿也挺好。用“换成我”开头，只说这一点，不追问。'
        if _FAVOURITE.fullmatch(text):
            self.focus = 'credits'
            if can_ask:
                return '他最喜欢的是片尾字幕。你有点好奇。只问“咦，为什么是字幕呀？”'
            return '他最喜欢的是片尾字幕。你没想到是这一处。只说“咦，原来是字幕呀”，不追问。'
        if prior == 'credits' and _GUESS.fullmatch(q):
            return '他请你猜原因。只猜“我猜是看到熟人的名字了”，等他揭晓。'
        if m := _FOUND.fullmatch(text):
            self.name = Contact(contact_name(m['who']))
            self.focus = 'person'
            return f'他在片尾看到了{self.name.name}的名字。你也替他高兴。只说“换成我，肯定一下子坐直了”。'
        name = _NAME.fullmatch(q)
        if self.name:
            if _WHO.fullmatch(q):
                self.focus = 'person'
                return f'他刚说到片尾字幕。只说“{self.name.name}的名字”。'
            if (name and self.name.matches(name['who'])
                    and (prior == 'person' or (prior == 'song' and name['who']))):
                self.focus = 'person'
                return f'他在问他{self.name.name}的姓名。只对他说“你还没说你{self.name.name}叫什么呀”。'
            if (m := _TELL.fullmatch(text)) and self.name.matches(m['who']):
                self.focus = 'person'
                return f'他想让{self.name.name}知道这件事。你自己也想第一时间报喜。用“我也会”起头，只说想告诉对方，不代发。'
        if _SONG.fullmatch(text):
            self.song = True
            self.focus = 'song'
            return '他想听完片尾曲。留这点时间给他。只说“好，慢慢听”。'
        if self.song:
            if (prior == 'song' or '片尾曲' in q) and _HEAR.fullmatch(q):
                self.focus = 'song'
                return '你没听到他那边的片尾曲。只说“我没听到呀”。'
            if _SOURCE.fullmatch(q):
                self.focus = 'song'
                return '他刚提过想听完片尾曲。只说“是你刚才说的”。'
            if _TITLE.fullmatch(q) or (name and not name['who'] and prior == 'song'):
                self.focus = 'song'
                return '你不知道他听的是什么歌。只说“歌名我还不知道”，不追问。'
        if _LIGHTS.fullmatch(text):
            return '散场时灯突然亮了。你每次都得眯一下眼。用“我每次”起头，只说这个习惯，不追问。'
        if _SITTING.fullmatch(text):
            self.staying = True
            return '他还坐着。换成你也会想坐一会儿。只说这个感觉，不追问。'
        if self.staying and text in ('不为彩蛋', '不是为了彩蛋', '没在等彩蛋'):
            return '他澄清了自己没在等彩蛋。只答“嗯，你说”。'
        if _STAY.fullmatch(text):
            self.staying = True
            return '他说还不想走。把节奏放慢。只说“那就再坐一小会儿吧”，不追问。'
        if _ALONG.fullmatch(q):
            self.focus = 'company'
            return '他想你安静陪一会儿。只说“嗯，我在这儿陪你”，不追问。'
        if prior == 'company' and text in ('嗯', '嗯嗯', '好', '好吧'):
            return '他只应了一声。只说“在呢”，不追问。'
        return ''


def new_screening(text):
    return bool(_FINISHED.fullmatch(text))
