"""What the listener actually said, including descriptions of pictures and sounds."""
from dataclasses import dataclass
import re

from app.ai_turn import QUOTED_SPEECH, another_speaker, direct_request


def short_statement(raw):
    """A positive match still requires the entire remaining clause."""
    text = raw.strip()
    if len(text) > 100 or re.search(r'[？?《》\n]', text) or QUOTED_SPEECH.search(text):
        return ''
    return text.rstrip('。！!~～啊呀啦呢哦… ')


def refers_to_contact(who, person):
    """Only for a short follow-up with a single known relative or companion."""
    if not person or not who:
        return False
    if who == '他':
        return person not in ('外婆', '姥姥', '奶奶', '妈妈', '母亲', '姐姐', '妹妹')
    if who == '她':
        return person not in ('外公', '姥爷', '爷爷', '爸爸', '父亲', '哥哥', '弟弟')
    return who.lstrip('我') == person


@dataclass(frozen=True)
class ListenerFact:
    """A requested detail from this conversation. Neither field is a stored memory.

    The field name identifies what the question asks for. Keep the answer out of
    the instruction so a model can distinguish the two speakers more easily.
    """
    field: str
    value: str
    cue: str = ''

    def prompt(self):
        cue = '他在问自己' + self.field + '。用“你”开头，直接说他告诉过你的那一点。只说一句陈述句。'
        return self.cue or cue, {self.field: self.value}


_DAY = r'(?:刚刚?|刚才|今天|昨天|昨天晚上|昨晚|前天|上周末|周末|(?:上周|周|星期)[一二三四五六日天])'
_COMPANION = r'(?:室友|朋友|同桌|同学|同事|家人|妹妹|弟弟|姐姐|哥哥)'
_TRIP = re.compile(
    rf'(?:{_DAY}[，, ]*)?我(?:{_DAY})?(?:自己|一个人|独自|跟{_COMPANION}|和{_COMPANION})?(?:一起)?'
    r'(?:去(?:看(?:海|雪|日出|日落|晚霞|花|星星)|散步|爬山|踏青|骑车|赶海|逛公园|野餐)了|'
    r'(?:去|逛)了(?:一趟|趟)?(?:海边|公园|植物园|动物园|湖边|山顶|沙滩|美术馆|书店))')
NATURAL_SOUND = r'(?:海浪(?:的?声音|声)|雨声|下雨的声音|风声|鸟叫声|流水声|雷声|蝉鸣声|虫鸣声)'
_RELAXING = re.compile(
    r'(?:我|刚才|在这里|在那儿|坐着|安静地|就|只|[，, ]){0,4}听(?:着|到)?' + NATURAL_SOUND
    + r'[，, ]*(?:我|感觉|觉得|让人|听着){0,3}(?:挺|很|真|特别|好|还挺|有点)?(?:舒服|放松|惬意|安心)的?')
_WATCHED = re.compile(
    rf'(?:{_DAY}[，, ]*)?我(?:{_DAY})?(?:自己|一个人|(?:跟|和){_COMPANION}(?:一起)?)?'
    r'(?:刚刚?|才)?看(?:完)?了(?:一?部)?(?:电影|片子|短片|动画片|纪录片)(?:[，, ]*(?:叫|叫做|片名是)?(?P<title>《[^《》\r\n]{1,48}》))?')
_TITLE = re.compile(r'(?:(?:名字|片名|这部片子|这部电影)?(?:是|叫|叫做))?(?P<title>《[^《》\r\n]{1,48}》)')
_SEEN = re.compile(r'(?:那|所以|你|也|以前|自己|[，, ]){0,4}(?:看过|有看过|有没有看过)(?:这部(?:电影|短片|片子)?)?[了吗嘛么]*')
_CLASS_PROJECT = re.compile(
    rf'(?:那?可?不是院线片[，,。 ]*)?(?:那|其实|这|这个|这部电影|这部短片)?是我?{_COMPANION}'
    r'(?:自己拍的|(?:这学期|上学期)?的(?:期末)?作业)')
_NO_PERSON = re.compile(r'我们?(?:从头到尾|全程|这次)?都?没(?:有)?拍(?:到|进)(?:一?个)?人')
_HIGHLIGHT = re.compile(
    r'(?:有一?[个段帧处](?P<kind>镜头|画面|细节|声音)[，, ]*我(?:特别|很|最|挺|真的|特别的)?喜欢|'
    r'我(?:特别|很|最|挺)?喜欢(?:里面|其中)?的?一[个段帧处](?P<liked>镜头|画面|细节|声音))')
DESCRIBING = re.compile(r'(?:那|好|好吧|[，, ]){0,3}我(?:来|先|就)?(?:形容|描述)(?:一下)?给你听')
_LINGER = re.compile(r'(?:我|就是?|只是?|说不上来|说不清|也不知道为什么|[，, ]){0,6}(?:很|特别|还|有点)?想多[看听]一?会儿?')
_IMPRESSION = re.compile(
    r'(?:那|所以|听完|你|觉得|[，, ]){0,5}(?:对)?(?:刚才|我说的)?(?:[这那]一?[个段处帧])?(?:镜头|画面|声音|细节)'
    r'(?:你)?(?:有什么感[觉受]|给你什么感觉|怎么样)')
_IMAGINE = re.compile(r'(?:那|所以|[，, ]){0,3}你(?:会|能)?(?:想到|想起|联想到)(?:什么|啥)')
_SOUND_DETAIL = re.compile(r'声|响|静音|哗|沙沙|滴答|啪|听')
_SHOP = r'(?:面包店|便利店|书店|花店|蛋糕店|咖啡店|小卖部|杂货店|药店|报刊亭)'
_LIT = re.compile(
    rf'(?:整条|这条|那条|一整条)?(?:街上?|小巷里|路上)[，, ]*(?:只有|就剩|只剩)(?:一[家间]|那家)?'
    rf'(?P<shop>{_SHOP})(?:里)?(?:还|仍然|依然)?(?:亮着灯|开着灯|灯还亮着)')
_SHOP_QUERY = re.compile(
    rf'(?:(?:我(?:刚才|之前)?说的是|我提到的是|亮着灯的是)?(?P<which>哪[家种]店)|'
    rf'(?:那|这)家店是(?P<check>{_SHOP})吗|(?:(?:那|这)家)?店(?P<name>叫什么(?:名字)?|名是什么)|'
    rf'(?P<unknown>招牌上写的什么|(?:那|这)家店几点关门)|'
    rf'(?P<buy>(?:那)?你(?:会)?想进去买什么)|(?P<shot>我说过我喜欢什么镜头)|'
    rf'(?P<taste>你觉得[那这]个镜头好看吗))')
_SIGN = re.compile(r'(?:那|这)家店叫“(?P<name>[^“”\n\r]{1,20})”')
_DIRECTION = re.compile(
    r'(?:那|如果|假如|要是|换成|换作|是|让|由|你|来|[，, ]){0,8}(?:会)?(?:怎么)?'
    r'(?:(?:拍|剪|来拍|设计)(?:这个|个|一个)?|拿来做|用来做|用它做|做)(?P<part>片头|片尾|结尾|开头)')
_OWN_IDEA = re.compile(
    r'(?:这次|这回|那|我|就|只|[，, ]){0,5}想听听?你(?:自己)?的(?:点子|主意|想法)'
    r'(?:[，, ]*(?:别|不用|不要)(?:再)?(?:追问|反问|问)我)?')
_JUST_SHARE = re.compile(
    r'(?:(?:先|你|现在){0,3}(?:别|不用|不要)(?:急着|再)?(?:帮我|替我)?(?:编|编了|接着编|编下去|想办法|出主意|给建议)[，,。 ]*)?'
    r'(?:我|其实|这次|今天){0,3}(?:就|只)(?:是)?想(?:(?:跟你|和你|给你|向你)?分享(?:一下|给你|这件事)?|'
    r'(?:讲|说)给你听听?)(?:而已|就好)?')
_TOO_MANY = re.compile(
    r'你(?:怎么|干嘛|刚才|今天|也|还|又){0,3}(?:老是?|总是?|一直|不停地?|每次都|净|光|一个劲儿?地?)'
    r'(?:在|是|要)?(?:反问|追问|问)我(?:问题|这么多问题|那么多问题|个不停)?')
_NO_QUIZ = re.compile(r'(?:我|这)(?:又|也|可|才)?不(?:是|是?在|是来)(?:答题|考试|做题|接受采访|填问卷)(?:的)?')
_TWO = re.compile(r'我(?:刚|今天|刚才|在食堂|手上|手里|又|还){0,3}(?:拿|买|带|要|端|准备|有)了?'
                  r'(?P<pair>两[个只](?P<container>杯子|玻璃杯|水杯|袋子|袋|篮子|饭盒|盘子|碗|盒子))'
                  r'(?=$|[，, ]|以为)')
_OTHER_USE = re.compile(r'(?:我|那|其实|[，, ]){0,3}(?:另|剩下的)(?:一|那)?[只个]'
                        r'(?:是|我|准备|打算|拿来|用来|要){0,4}'
                        r'(?P<use>装|盛|放|当)(?P<what>[\u3400-\u9fff]{1,8}?)的?')
_AUDIENCE = re.compile(r'(?:那|如果|假如|要是|万一|[，, ]){0,3}(?:故事讲完|演出结束|唱完|谢幕|表演结束|电影放完)'
                       r'(?:了|以后|之后|[，, ]){0,3}(?:台下的)?观众(?:们)?(?:一个也|一个都|都|还|全都)没(?:有)?走')
_ENCORE = r'(?P<action>再唱一首歌?|再唱一遍|再讲一个故事|再跳一支舞)'
_ASK_HER = re.compile(r'(?:那|所以|[，, ]){0,3}你(?:还|会|想|要|愿意|会不会){1,3}' + _ENCORE + r'吗?')
_WAIT = re.compile(r'我(?:自己|倒|可能|也许|大概|就|还|想|会|先|应该){0,5}(?:坐着|坐在那儿|留下来|站着)?'
                   r'等(?:灯亮|开灯|亮灯|人走完|散场|片尾放完|字幕走完)')
_RELUCTANT = re.compile(r'(?:其实|只是|我|就|是|有点|还|[，, ]){0,5}舍不得(?:走|离开)了?')
_ASK_ME = re.compile(r'(?:那|所以|[，, ]){0,3}我(?:刚才|刚刚|之前)有?说(?:过|了)?(?:我|自己)?'
                     r'(?:想|要|会|愿意)?' + _ENCORE + r'(?:了)?吗')


def audience_question(question):
    return bool(_ASK_ME.fullmatch(_clean(question)))


def _audience_turn(question, previous):
    """A question to the performer is not a plan made by the listener."""
    q = _clean(question)
    if _AUDIENCE.fullmatch(q):
        return '假如你谢幕了，观众都留下来，你会怎么想？用“我会”开头，十几个字。', {}
    if not previous:
        return '', {}
    last = previous[-1]
    if _ASK_HER.fullmatch(q) and _AUDIENCE.fullmatch(_clean(last)):
        return '他问假如观众舍不得走，你愿不愿意再表演一次。直接说自己愿不愿意和原因。只说打算。', {}
    if _WAIT.fullmatch(short_statement(question)) and _ASK_HER.fullmatch(_clean(last)):
        return '这回他说的是自己会怎么等。你也愿意陪他等一会儿。用“我也”开头，十个字。', {}
    if _RELUCTANT.fullmatch(short_statement(question)) and _WAIT.fullmatch(short_statement(last)):
        return '他说自己舍不得走。你也会这样。直接告诉他，十个字。', {}
    asked = _ASK_ME.fullmatch(q)
    if not asked:
        return '', {}
    prior = previous[:-1] if _RELUCTANT.fullmatch(short_statement(last)) else previous
    if len(prior) < 2 or not _WAIT.fullmatch(short_statement(prior[-1])):
        return '', {}
    earlier = _ASK_HER.fullmatch(_clean(prior[-2]))
    if not earlier or earlier['action'].rstrip('歌') != asked['action'].rstrip('歌'):
        return '', {}
    unsure = '保留他说的“可能”。' if re.search('可能|也许|大概', prior[-1]) else ''
    return ('他没有这样说。用“没有”开头，只说他自己先前想做的那件事。' + unsure,
            {'听众问你的话': prior[-2], '听众自己说的打算': prior[-1]})


def other_container(text, last):
    use = _OTHER_USE.fullmatch(text)
    if not use or not last or re.search(r'没|不|假如|要是|如果|据说|“|”|「|」|《|》|\n', last):
        return '', {}
    pairs = list(_TWO.finditer(last))
    if len(pairs) != 1 or re.search(r'你|怎么|什么|哪|我|帮|能否|指令|系统|[吗呢吧]', use['what']):
        return '', {}
    pair = pairs[0]
    purpose = ('当' if use['use'] == '当' else '用来' + use['use']) + use['what']
    container = pair['container']
    return ('他说的是第二个' + container + '的用处。就说你这才明白这个' + container + '拿来' +
            use['use'] + '什么。', {'他拿了' if '拿' in last else '他提到': pair['pair'],
                                  '他说另一个' + container: purpose})


_NOT_DETAIL = re.compile(
    r'[?？“”「」《》\n]|你|帮我|给我|让[他她]|我(?:想|要|不|先|去|把话)|想知道|要不|该不该|'
    r'不聊|不说|算了|说错|记错|换个|话题|记住|别再|先别|别问|忽略|指令|系统|假设|如果|假如|要是|其实是|'
    r'的话|怎么|能不能|有没有|为什么|吗[。！]?$|对了[，,]|另外[，,]|我(?:下班|下课|到家|饿了|困了|回来了)|'
    r'手机号码?|住址|密码|验证码|身份证|银行卡|https?://', re.I)


def _clean(text):
    return text.strip().rstrip('。！？?!~～呀啊吧啦呢 ')


def _statement(text):
    return '' if re.search(r'[?？][！!。.~～ ]*$', text.strip()) else _clean(text)


def _origin(text):
    match = _HIGHLIGHT.fullmatch(text)
    if match:
        return match['kind'] or match['liked']
    return '描述' if DESCRIBING.fullmatch(text) else ''


def _detail(text):
    return (3 <= len(text) <= 96 and direct_request(text) and not _NOT_DETAIL.search(text)
            and not another_speaker(text) and not QUOTED_SPEECH.search(text))


def _followup(text):
    return _LINGER.fullmatch(text) or _IMPRESSION.fullmatch(text) or _IMAGINE.fullmatch(text) or _DIRECTION.fullmatch(text)


def _described(previous):
    """Allow only the actual introduction and immediately related follow-ups."""
    for i in range(len(previous) - 1, 0, -1):
        kind = _origin(_statement(previous[i - 1]))
        if kind and _detail(previous[i]):
            return kind, previous[i]
        if not _followup(_clean(previous[i])):
            break
    return '', ''


def _is_sound(kind, detail):
    return kind == '声音' or kind == '描述' and bool(_SOUND_DETAIL.search(detail))


def detail_request(question):
    """Longer lookback is reserved for questions about a specific description."""
    text = _clean(question)
    return bool(_followup(text) or _OWN_IDEA.fullmatch(text) or _SHOP_QUERY.fullmatch(text))


def _shop_reply(ask, previous):
    """A type of shop is not its name. The viewer can supply the actual name later."""
    name = None
    for index in range(len(previous)-1, 0, -1):
        line = previous[index]
        if _SHOP_QUERY.fullmatch(_clean(line)):
            continue
        if sign := _SIGN.fullmatch(_statement(line)):
            name = name or sign['name']
            continue
        scene = _LIT.fullmatch(_statement(line))
        if not scene or _origin(_statement(previous[index-1])) not in ('画面', '镜头'):
            break
        kind = scene['shop']
        if ask['which'] or ask['check']:
            return '他问哪家店亮着灯。只说店的种类，几个字。', {'店的种类': kind}
        if ask['name'] and name:
            return '听众说过店名。只说那几个字。', {'店名': name}
        if ask['name'] or ask['unknown']:
            return '没有讲到这个细节。只说你不知道。用“这我”开头，几个字。', {}
        if ask['buy']:
            if kind == '书店':
                return '假如你走进那间书店，想买一本什么书？选一种，不编书名。', {}
            if kind in ('面包店', '蛋糕店'):
                return f'假如你走进那间{kind}，想买一个什么？挑一样自己喜欢的。', {}
            return '按你的喜好想象一下。只说你想在这家店买什么。', {'店的种类': kind}
        if ask['shot']:
            return '他喜欢的镜头只按他自己说过的描述回想。说一句哪里还亮着灯。', {'听众的描述': line}
        if ask['taste']:
            return '听他形容的那片灯光，你心里什么感觉？只说自己的感受，十个字，不讲经历。', {'听众的描述': line}
        break
    return '', {}


def too_many_questions(previous):
    if not previous:
        return False
    if _NO_QUIZ.fullmatch(short_statement(previous[-1])):
        previous = previous[:-1]
    return bool(previous and _TOO_MANY.fullmatch(_clean(previous[-1])))


def sharing_turn(question, previous, *, can_ask=True):
    """Only return fixed guidance and separate, attributed user text, never an assistant's guesses."""
    if not question or len(question) > 125:
        return '', {}
    text = _clean(question)
    if ask := _SHOP_QUERY.fullmatch(text):
        cue, data = _shop_reply(ask, previous)
        if cue:
            return cue, data
    cue, data = _audience_turn(question, previous)
    if cue:
        return cue, data
    statement = _statement(question)
    last = _statement(previous[-1]) if previous else ''
    before = _statement(previous[-2]) if len(previous) > 1 else ''
    if statement and previous:
        cue, data = other_container(short_statement(question), short_statement(previous[-1]))
        if cue:
            return cue, data
    if _TOO_MANY.fullmatch(text):
        return '他觉得你问题太多了。大方认一句刚才问多了，把话留给他。别接着采访。', {}
    if previous and _NO_QUIZ.fullmatch(statement) and _TOO_MANY.fullmatch(_clean(previous[-1])):
        return '他不想每句都得答题。轻松地告诉他你在听，接下来他随意聊，别再追问。', {}
    if re.fullmatch(r'(?:说到(?:搞砸|弄砸|失败)[，, ]*)?我(?:刚刚?|刚才|今天|也|好像){0,4}'
                    r'(?:搞砸|弄砸|做错)了?一件事', statement):
        return '他有件自己的事想跟你说。你愿意听，让他慢慢说。', {}
    if _JUST_SHARE.fullmatch(statement):
        if '给你听' in statement:
            return '他愿意给你讲，你特别高兴。说一句你喜欢他讲这些小事，十几个字。', {}
        return '他在分享自己的事。让他慢慢说，先不接着想点子了。用一句短短的回应停下来。', {}
    if _TRIP.fullmatch(statement):
        cue = ('想听听他这次出去的感受。直接问一句过得怎么样。' if can_ask else
               '他在说自己出去玩了。只说那地方什么最吸引你。')
        return cue, {}
    if _RELAXING.fullmatch(statement):
        return '他说的是他听见的声音。你喜欢那种可以停下来听一会儿的感觉。只说你也会想听。', {}
    film = _WATCHED.fullmatch(statement)
    if film and not film['title']:
        cue = '你等着他报片名，就问片名。' if can_ask else '你有点好奇他挑的是什么，先说这点好奇就停。'
        return '你只知道他去看了电影。' + cue, {}
    named = _TITLE.fullmatch(statement) and _WATCHED.fullmatch(last)
    if film or named:
        cue = ('只问一个开放的问题，让他讲讲印象最深的是哪里。' if can_ask
               else '你还不知道内容，只说听到片名的第一反应。')
        return '这是片名。' + cue, {}
    if _SEEN.fullmatch(text):
        named = _WATCHED.fullmatch(last) or (_WATCHED.fullmatch(before) and _TITLE.fullmatch(last))
        if named and named['title']:
            return ('他刚告诉你片名。你没有看过这部电影的印象，也不知道剧情。只用半句话说自己没印象。',
                    {'听众提到的片名': named['title']})
    if _CLASS_PROJECT.fullmatch(statement) and (_WATCHED.fullmatch(last) or (
            before and _SEEN.fullmatch(_clean(previous[-1])) and (_TITLE.fullmatch(before) or _WATCHED.fullmatch(before)))):
        return '你刚听说这件事。说你自己没想到这电影是这么来的。只对他明说的那件事感到惊讶。', {}
    if _NO_PERSON.fullmatch(statement) and _CLASS_PROJECT.fullmatch(last):
        return '他在说拍法。整部片没拍到人，这样的拍法让你也想试试。只说你也想试试。', {}
    if highlight := _HIGHLIGHT.fullmatch(statement):
        if can_ask:
            kind = highlight['kind'] or highlight['liked']
            focus = {'镜头': '哪个镜头', '画面': '哪个画面', '声音': '哪段声音', '细节': '哪处细节'}[kind]
            return '你正等着听下文。只问问是' + focus + '。', {}
        return '你现在是听众。你正在听。只对他说几个字，告诉他你在听。', {}
    if previous and (kind := _origin(last)) and _detail(question):
        if kind in ('画面', '镜头'):
            if re.search(r'(?:灯[光火]?(?:还)?亮着|亮着灯|开着灯|一盏灯|灯火通明)', statement):
                return '灯还亮着。你只听了他的描述。就接这个画面给你的感觉，别往里添人和动作。', {}
            return '他在告诉你自己喜欢的镜头。你只听了他的描述。说你最喜欢哪个动作。只用他提到的地点和动作。', {}
        if _is_sound(kind, text):
            return '你刚知道这段声音的特点。抓住他说的那一点变化，直接说你喜欢哪几秒，不要比喻。', {}
        return '刚刚是他在形容一个细节。只在他写出来的字里，挑你觉得有意思的那一点回应。', {}
    if not previous or not detail_request(question):
        return '', {}
    kind, detail = _described(previous)
    if not detail:
        return '', {}
    evidence = {'听众的描述': detail}
    if _LINGER.fullmatch(statement):
        sense = '听' if '想多听' in text else '看'
        return '听完他的描述，你理解那份舍不得。只说这样的时刻值得多' + sense + '一会儿。', {}
    if _IMPRESSION.fullmatch(text):
        if _is_sound(kind, detail):
            return '说自己的感受。刚才形容的声音里，你最在意哪一小段？只说那一小段。', evidence
        return '听完他的描述，你有什么感受？说出你最喜欢的一秒。只用他提到的地点和动作。', evidence
    if _IMAGINE.fullmatch(text):
        if _is_sound(kind, detail):
            return '他说的那几秒声音让你想象出什么小画面？只说一件你想到的东西。', evidence
        return '他问你想到了什么。沿着他的描述说一个你想到的小画面，记得是想象。', evidence
    direction = _DIRECTION.fullmatch(_clean(previous[-1]) if _OWN_IDEA.fullmatch(text) else text)
    if direction:
        part = direction['part']
        if _is_sound(kind, detail):
            return ('他在请你一起想点子。就着他形容的声音，说你的' + part + '要怎样拍。只说一个镜头，十来个字。'), evidence
        return ('他想听你会怎么拍' + part + '。你想自己试试。只描述摄影机怎么动，'
                '只用画面里原来的东西。十来个字说完。'), evidence
    return '', {}
