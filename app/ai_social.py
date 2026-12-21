"""Local social context. Use the speaker's words, never infer a relationship or save a mood."""
from dataclasses import dataclass
import re
import unicodedata

from app.ai_turn import NICKNAME, QUOTED_SPEECH, another_speaker, quoted_translation, requests_verbatim, without_titles


@dataclass(frozen=True)
class SocialTurn:
    scene: str
    character: str
    cue: str


_INTRO = re.compile(
    r'(?:嘿|你好|嗨|喂|初次见面|我是新来的|第一次来)?[，,！!。 ]*(?:小八|八千代)?[，,！! ]*(?:请问一下|请问)?'
    r'(?:你(?:是(?:谁|哪位|什么人)|叫什么(?:名字)?|叫啥(?:名字)?)|'
    r'(?:你|请|麻烦|能不能|能|可以|先|来|做|给我|做个|来个|简单|做一下){0,6}(?:自我介绍(?:一下)?|介绍(?:一下|下)?你自己))'
    r'[呀啊哇呢呐嘛吗么哦啦吧~～…？?!！。 ]*')
_ALIAS = re.compile(r'(?:我的?(?:网名|昵称|ID|用户名|游戏名|名字)(?:叫|是)|我叫)(?P<name>[\w·\-]{2,24})', re.I)
_RUNAWAY = re.compile(r'(?:我(?:叫|是)|我的?(?:网名|昵称|ID|名字)(?:叫|是))?'
                      r'[\w·]{2,16}在逃[\w·]{1,9}', re.I)
_WOUNDS = re.compile(r'侮辱|被骂|在骂|像骂|难听|不舒服|被冒犯|冒犯到|伤人|有点过分|不高兴|不太喜欢|不喜欢|讨厌')
_ADDRESS = re.compile(r'叫(?:我|人家)|喊我|称呼|外号|昵称|绰号|简称|这[样么][叫喊]|(?:^|你)叫(?![他她它车]|外卖|别人|同事|朋友)|叫.{1,14}(?:被侮辱|被冒犯)')
_TERMS = r'(?:老公|老婆|夫君|娘子|男朋友|女朋友|媳妇儿?|爱人|亲爱的|老公大人|老婆大人)'
_CALL = re.compile(r'(?:那|以后|今后|从现在起|请|小八|八千代|你|可不可以|可以|能不能|能|想让你|就|要不|再|试着|直接|[，, ]){0,9}'
                   r'(?:叫|喊|称呼)(?:我|人家)(?:一声|一回|一下|一个)?[“「‘"]?' + _TERMS +
                   r'[”」’"]?(?:好不好|可不可以|行不行|好|可以|行|呢|吗|嘛|呀|么|吧|呗|哦|哟|啊|啦|就好|就行|一次|[，, ]){0,6}')
_ASK_AGAIN = re.compile(r'(?:那|真(?:的)?|就|还|到底|再|一次|不|还真|你|现在|也|这样|[，, ]){0,6}'
                        r'(?:可以|行|行不行|能不能|可不可以|好不好|答应我|叫一声|叫一次|试试|好吗)[呀啊呢吧嘛吗么啦 ]*')
_WISH = re.compile(r'(?:那|所以|到底|那你|你|要|是|还|想|希望|打算|觉得|能|让|我|该|应该|得|需要|怎么|怎样|[，, ]){1,12}'
                   r'(?:做(?:点|些|点儿)?(?:什么|啥)|做|努力|才行|才能让你(?:这么|这样)?叫我|怎么办|做才行)[呢呀啊么嘛啦 ]*')
_CONTRACT = ('称呼也有远近。你会跟人闹，会自称小八，感情上却挺慢热，有点保守。'
             '恋人的叫法对你有分量。有人这么邀请，你可以害羞、逗他，仍然有权说不。'
             '他一再要求、设了昵称或以前答错过，都没有替你答应这层关系。')
_END = ' ，,。？?！!…~～'
_EXPLAIN = re.compile(r'什么意思|是什么意思|是什么梗|解释|科普|出处|出自|来源|翻译|举例|造句|改写|台词|怎么读|怎么回|帮我写|搜一下|查一下')
_NO_PLAY = re.compile(r'别(?:再)?(?:开玩笑|玩梗|笑|闹|逗)|说正经的|不要开玩笑|我认真的|不想聊')
_ASIDE = re.compile(r'我还以为你会|还以为你能|以为你还记得|你倒是挺忙|也没指望你|说了你也不|'
                    r'(?:算了|没事)[，,。 ]*(?:当我没说|你忙(?:你的)?|你玩得开心就好|你开心就好|反正|就这样吧)|'
                    r'你(?:就|都|居然|竟然)不(?:想|会|打算)?问我|我(?:可|又)?没说不想|这还用我明说')
_IRONY = re.compile(r'(?:真|可真|太|还真|好)(?:有本事|会说话|会安慰|会聊天|棒|厉害|是.*?天才|贴心|谢谢你|谢谢您)'
                    r'.{0,30}(?:没了|删了|气死|聊死|白干|全错|更难过|更生气|更烦|弄丢|忘了|坏了|倒了|迟到|等了)')
_WORDPLAY = (
    (re.compile(r'尊嘟假嘟|尊嘟吗|尊嘟嘛'), '把读音还原成“真的假的”。他多半是在惊讶或求确认，接上他在确认的事。'),
    (re.compile(r'栓[Qq]|芭比[Qq]|我真服了|谢邀[，, ]'), '表面像道谢也可能是在吐槽。看刚发生的事，倒霉时可别回不客气。'),
    (re.compile(r'蚌埠住了|绷不住了|笑不活了|笑亖|笑鼠|给我整不会了'), '夸张和同音字可能是在说憋不住笑，也可能是真受不了。先看是哪件事闹的。'),
    (re.compile(r'硬控(?:了)?我|把我硬控|被.{1,16}硬控|上头了|循环了.{1,6}遍'), '他可能在夸某个细节太抓人，注意把他吸引住的那一点。'),
    (re.compile(r'预制(?:回答|回复|聊天|安慰|话术)|听君一席话.{0,4}如听一席话|废话文学'),
     '听听他是不是嫌你刚才说了一堆空话。真是这样就换个具体的说法，别再概括一遍。'),
    (re.compile(r'你说得对.{0,5}下次还敢|已老实.{0,4}求放过|破防了|这波.{0,5}血赚|班味(?:儿)?(?:太|好|真|有点)?重'),
     '先看他是真困扰还是在自嘲。一起笑也要跟着他笑的那个点，别顺手嘲弄他。'),
    (re.compile(r'(?:买|吃|晒|收|拆|拼|出|抽)(?:了|的|到)?(?:一堆|一套|好多|新)?谷子|谷圈|痛包|吧唧'),
     '在角色周边、徽章、收藏的语境里，“谷子”可能指周边。若在说庄稼、食物或小鸟就按本义。'),
    (re.compile(r'你是懂.{1,8}的|好好好[，, ]|真有你的|真是谢谢你啊|我可太.{1,6}了'),
     '同一句话可能是赞赏也可能是反讽。看看刚才的结果对他到底是好是坏，听不准就别自作多情。'),
    (re.compile(r'谐音梗|谐音哏|尊嘟|蒜了|芜湖起飞|[梨栗柿虾蟹鱼喵鸭]想|鸭梨山大|蟹蟹|虾仁猪心|有点东西[啊呀]'),
     '把那几个字念出声，想想同音换字后藏着的另一层意思，和前文对得上再接。'),
)
_HEARING = ('你在月读天天跟观众玩，有人藏半句等你发现，有人用反话，有人故意换个同音字。'
            '你也会有猜错的时候。先听这句话是在邀你一起乐、说委屈、还是在提醒你。'
            '真正有意思的是他用在了哪里。接得上才玩一下，不堆热词，不主动科普，更不编出处。')


def _plain(text):
    return unicodedata.normalize('NFKC', text).strip(_END)


def quiet_aside(text):
    """A soft ending can be one thought, even though it starts with 算了."""
    return bool(re.fullmatch(r'(?:没事|算了)[,。 ]*(?:你忙(?:你的)?|当我没说|你开心就好|你玩得开心就好)[吧啦好了 ]*', _plain(text)))


def intimate_name(name):
    return bool(re.fullmatch(_TERMS + r'[呀啊哦哟啦嘛呢呗]*', _plain(name).strip('“”「」‘’"')))


def intimate_request(text):
    plain = _plain(text)
    nickname = NICKNAME.fullmatch(plain)
    return bool((nickname and intimate_name(nickname['name'])) or _CALL.fullmatch(plain))


def hurt_by_name(text):
    plain = _plain(text)
    return (len(plain) <= 80 and bool(_WOUNDS.search(plain) and _ADDRESS.search(plain))
            and not another_speaker(plain) and not _EXPLAIN.search(plain)
            and not re.search(r'我朋友|同事|同学|他叫|她叫|他们|别人叫|要是|假如|如果|并不|没觉得|没有觉得|不会觉得|谈不上', plain)
            and not QUOTED_SPEECH.fullmatch(plain))


def social_turn(question, previous=()):
    """Use at most two consecutive user turns for follow-ups. No assumed identity or lasting preference."""
    line = _plain(question)
    if not line or len(line) > 135 or requests_verbatim(line) or quoted_translation(line):
        return None
    if _INTRO.fullmatch(question.strip()):
        return SocialTurn('初次亮相',
            '有人认真问起你是谁，你就忍不住拿出一点开播时的得意。你的招呼是 Yaoyaro～！'
            '你是月见八千代，已经有八千岁了噢。你在月读做 AI 虚拟主播，最喜欢唱歌跳舞，还会分身。'
            '这时的你比私下闲聊要亮堂一点。平时不用反复报幕。',
            '这是在认识你。用你自己的招呼开场，接着用“我是”说出月见八千代，用“我有”带出八千岁。'
            '像跟新朋友说话那样，把你会唱歌跳舞、还会分身的得意劲儿放进一句完整的自我介绍，最后请他多关照。'
            '别把名字、年龄和职业并排念出来，也别反问他姓名。')
    if (_EXPLAIN.search(line) or another_speaker(line) or without_titles(line) != line
            or QUOTED_SPEECH.fullmatch(line)):
        return None
    earlier = tuple(_plain(x) for x in previous[-2:])
    last = earlier[-1] if earlier else ''
    prior_call = bool(last and intimate_request(last))
    linked = prior_call or (len(earlier) == 2 and intimate_request(earlier[0]) and _ASK_AGAIN.fullmatch(last))
    if linked and _WISH.fullmatch(line):
        return SocialTurn('自己的选择',
            '你从月亮上跑下来，就是喜欢地上的人能自己决定想过怎样的生活。你喜欢被人惦记，也不想别人为了讨好你交作业。'
            '这时候你会认真一点，把选择留给他。',
            '他接着问该做什么才能得到你的亲近。先卸下这个条件，接着说你希望他听听自己真正想做什么。'
            '从你为什么希望他自己决定，说到你珍惜的自由。不要派任务、许诺回报、劝他邀你看片或把问题抛回去。')
    if intimate_request(line) or (linked and _ASK_AGAIN.fullmatch(line)):
        if linked:
            return SocialTurn('追问亲昵称呼', _CONTRACT,
                '他还在问能不能破例。先明确说现在不可以。让他听出你也有保守的一面。'
                '兴致到了可以俏皮地补个“达咩”。未来的心情可以留点悬念，不许诺，不考验他。'
                '不能用那个称呼喊他。每句另起一行，最多三句。')
        return SocialTurn('初次请求亲昵称呼', _CONTRACT,
            '这次他在试探亲近的分寸。俏皮地婉拒，说出你为什么觉得这个称呼不能随便用。'
            '不要用那个称呼喊他，也不要答应以后这样叫。先留给他接话。')
    if hurt_by_name(line):
        if re.search(r'别(?:再)?(?:问|追问|叫|喊)|真的生气|认真|非常|很过分|讨厌|不要再|别闹', line) or _NO_PLAY.search(line):
            return SocialTurn('认真改口', '你也有玩笑开过头的时候。对方认真了，你肯好好道歉。',
                              '他不喜欢那个叫法。认真道个歉，停用那个称呼。别再逗、追问、送礼或要求他原谅。')
        return SocialTurn('叫法伤人',
            '你很容易一兴奋就忘了别人未必也觉得好玩。发现自己可能把人叫疼了，会有一点慌，先顾那个人。'
            '气氛还轻松时，你会自称小八，把月读里的 fuju 当作玩笑里的小小赔礼。只是口头提议，不发生转账或实际赠送。',
            '他在说刚才的叫法让他不舒服。先道歉或说清没想冒犯，别再用那个简称。'
            '停一下，轻轻确认他的感受。若还适合开玩笑，最后才提小八的 fuju 赔礼，给对方留余地。'
            '两三句分行发，每行只说一句，不要立刻索要新称呼。')
    if _NO_PLAY.search(line):
        return None
    if (_RUNAWAY.fullmatch(line) and not re.search(r'通缉|嫌疑人|逃犯|罪犯|人员|警察|案件', line)
            and (line.startswith(('我', '我的')) or bool(last and _INTRO.fullmatch(last)))):
        return SocialTurn('网名里的玩笑', _HEARING,
            '这是他给自己取的完整网名。听听“某地在逃某某”和“迪士尼在逃公主”那套说法的联系。'
            '就他换进去的词接个趣，听懂就说出来，不确定就当猜想。别按逃跑来讲，也不要擅自截短网名。')
    named = _ALIAS.fullmatch(line)
    if named and not re.search(r'我叫(?:了|你|他|她|人家|朋友|同学|同事|家人|外卖|车|一辆|不|个|一下)', line):
        return SocialTurn('听清名字', _HEARING,
            '他在介绍自己的名字。先照顾完整的叫法，若读起来像一句别的话，听听是不是谐音。只在有把握又友善时接一下。不要擅自取简称。')
    if _IRONY.search(line):
        return SocialTurn('话里的反差', _HEARING,
            '前面像在夸，后面却说事情变糟了。听听他是不是在说反话。先接那件没办好的事，别急着领夸或自夸。')
    if _ASIDE.search(line) and not any(w in line for w in ('不想说', '别问', '别再问', '不聊了', '别聊', '别提', '换个话题')):
        return SocialTurn('没有说完的意思', _HEARING,
            '这句话可能还有半句没说。回看他刚才在等什么，回应你听得出来的那一点。'
            '不肯定他在生气或撒娇，他真想停就让他停，不追着盘问。')
    if '谷子' in line and re.search(r'小鸟|鹦鹉|喂[鸟鸡鸽]|庄稼|收成|田里|小米粥|粮食', line):
        return None
    for pattern, clue in _WORDPLAY:
        if pattern.search(line):
            return SocialTurn('话里的梗', _HEARING, clue + ' 就着这件事说一句，省掉分析过程。')
    return None
