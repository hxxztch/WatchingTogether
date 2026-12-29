"""Find the active part of an ordinary chat turn, without rewriting the message."""
import re

from app.ai_calls import NAME


RECENT_MESSAGES = 20
PAIRS = {'“': '”', '‘': '’', '「': '」', '『': '』', '《': '》',
         '（': '）', '(': ')', '【': '】', '[': ']', '"': '"'}
VERBATIM = ('逐字', '照抄', '原样', '复述', '翻译', '剧本', '台本', '写一段对话', '改写',
            '保留格式', '一字不差', '代码', '正则', '逐句分析', '角色扮演')
_REPEAT_OBJECTION = re.compile(
    r'(?:别|不要|不用|少|不喜欢你|你怎么(?:老是?|总是?|又)|我不(?:太|怎么)?喜欢(?:你)?|'
    r'(?:你)?(?:每次|总是?|老是?)都?是?(?=.{1,28}(?:生硬|别扭|不喜欢|很怪|奇怪|烦|像客服|像机器人)))'
    r'(?:每次都?|再|总|老|先|要先|聊天|都|直接){0,4}(?:原样|逐字)?复述(?:一遍|一次)?'
    r'(?:我的(?:原话|话|问题)|我(?:刚才)?说的话)')
_BOUNDARY = '，,。！？!?；;…\r\n'
_CHANGE = re.compile(
    r'(?:八千代[、 ]*)?(?:算了(?:吧)?|不对|算啦|我改主意了|我换个问题|'
    r'(?:那就?|再|咱们|我们)?(?:换个话题|聊[点些]轻松的|聊[点些]别的)|'
    r'刚才那句算了|当我没说|先放一放|(?:先)?(?:别讲了|别说了|打住|不聊了|不说了|不讲了|不聊这个)|'
    r'(?:先)?(?:不聊|不说|别聊|不讲|别讲|别说(?!太|这[么种]|那[么种]|得|原文|原话|台词))[^“”「」『』\n]{1,16}了)[吧啦呀]*')
_INLINE = re.compile(r'(?:算了|不对|我改主意了)[ \t　]*(?=还是|我还是|换个话题|你先|先别|反正)')
SELF_CORRECTION = r'(?:我|刚才|刚刚|又){0,3}[说讲记弄搞][反错]了'
_REPEAT_GUESS = re.compile(r'你?再猜(?:一次|一回|一个|猜)?[呀啊啦。！!~～ ]*')
_INITIAL_CORRECTION = re.compile(SELF_CORRECTION + r'(?=$|[，,。.！! ]|(?:其实|应该)?是[我他她])')
_PAIR_REVERSAL = re.compile(
    r'(?:(?:不对|我说错了)[，,。 ]*)?(?:我(?:刚才|刚刚?)?|(?:刚才|刚刚?)我?)?(?:把(?:我俩|我们俩|两个人))?'
    r'说(?:反|颠倒)[了啦](?P<ask>[吗么吧])?')
# Closing the subject is stronger than correcting one detail or changing
# the instructions in the same message. Only a complete clause can do it.
LIGHT_TOPIC = re.compile(r'(?:轻松|开心|高兴|有趣|好玩)')
_NEXT_TOPIC = re.compile(
    r'(?:八千代[、 ]*)?(?:那就?|咱们|我们|咱|我想|要不|能不能|能|可以|先|再|来|今天|还是|你来|你|这次){0,4}'
    r'(?:换一?个(?:新的?)?话题|下一?个话题|[聊说](?:点|些|个)别的(?:东西|事)?|'
    rf'[聊说]一?[点些件]{LIGHT_TOPIC.pattern}的(?:事儿?)?|想?换一?[个件]{LIGHT_TOPIC.pattern}(?:点|些)?的(?:话题|事儿?))'
    r'(?:好不好)?[吧啊呀嘛吗呢啦~～ ]*')
_SUBJECT = (r'(?:[这那](?:个话题|个故事|件事[情儿]?|个事儿?|事儿?|一?个|些|一?段|首歌(?:的故事)?)|'
            r'刚才(?:(?:说的|聊的|的)(?:那件事|事|话题)|那件事)|《[^《》\n]{1,64}》)')
# Ask to wind up a conversation. A pause, a media command or “说到这里，我想起来了”
# leaves the conversation available if the speaker goes on.
_END_TALK = re.compile(
    r'(?:(?:八千代|小八)[、 ]*)?(?:那|好|你|咱们|我们|今天|这个话题|这件事|这个故事|请|麻烦你|可以|能不能|先|就){0,5}'
    r'(?:(?:不用|不必|别|不要)再?(?:[讲说]|继续[讲说]?)(?:下去)?了|(?:不[说聊讲]|别[说讲])了|'
    r'[说聊讲]到这[里儿]?(?:就[好行]|吧|了)|我不想再?听了|到此为止)'
    r'(?:好不好|好吗|可以吗|行吗)?[了吧啊呀啦吗哦~～ ]*')
_DECLINE_TOPIC = r'(?:别再?|不要再?|不(?:太|怎么)?想(?:再|继续)?|不再?)'
_CLOSE_TOPIC = re.compile(
    r'(?:八千代[、 ]*)?(?:(?:好[了吧啦]|那就)[ \t　]*)?(?:(?:我们|咱们|今天|我|现在|先|暂时|也){0,3}'
    rf'(?:{_DECLINE_TOPIC}[说聊提讲谈听]{_SUBJECT}|'
    rf'{_DECLINE_TOPIC}[说聊提讲谈](?:[他她]们?|[他她]俩|这两个人|这位朋友|我朋友)了|'
    rf'{_DECLINE_TOPIC}[聊谈](?:电影|音乐|演出|照片|短片|视频|录音)了|'
    + _SUBJECT + r'(?:我们|咱们|先|今天|暂时|就|我|现在){0,3}'
    rf'(?:{_DECLINE_TOPIC}[说聊提讲谈]|(?:到此为止|到这[里儿]?|先放一放)))'
    r'|(?:我|今天|现在|咱们|我们|先|暂时){0,4}(?:不想再?聊天?|不聊天?|不说|别聊|不讲)了'
    r'|你?先?(?:打住|别说了|别讲了)|(?:刚才那句)?当我没说)[了吧啦啊呀哦呢~～ ]*')
_SHORT_END = re.compile(r'(?:今天|今晚|那|好|咱们|我们|先|就){1,4}到这'
                        r'(?:[里儿](?:就好|就行)?|就好|就行|[吧啦了])[了吧啦啊呀哦呢~～ ]*')
_NEW_QUESTION = re.compile(r'(?:咱们|我们|先)?换一?个话题[ \t　]*'
                           r'((?:今晚|今天|现在|接下来|这回|这次)?(?:换|轮到)?你(?:来|先|先来)?'
                           r'问我一?个问题[吧呀啊。！!？? ]*)')
_TITLE = re.compile(r'《([^《》\r\n]{1,64})》')
QUOTED_SPEECH = re.compile(r'“[^”]*”|「[^」]*」|『[^』]*』|"[^"]*"|‘[^’]*’')
_PICK = r'(?:来|负责)?(?:选|挑|点|定)(?:片子?|歌曲?|电影|视频)?'
_PLAY = r'(?:来|负责)?(?:播放?|放)(?:片子?|歌曲?|电影|视频)?'
_PAIR_EXAMPLE = re.compile(rf'(?:你{_PICK}\s*[,，、]?\s*我{_PLAY}|我{_PLAY}\s*[,，、]?\s*你{_PICK})'
                           r'(?=$|[，,。！!？?；;了的呀吧哦啊呢\s]|这[种样句]|那[种样句])')
_DETAIL = (r'(?:(?:详细|完整)(?:的?(?:时间线|沿革|步骤|来龙去脉|清单|全文))?|来龙去脉|时间线|沿革|'
           r'从头(?:到尾|开始)?[讲说]|[讲说]得?细一?点|把整件事[讲说]给我听)')
_EXPAND_PREVIOUS = re.compile(
    r'(?:那就?|所以|这次|现在|还是|你|请|能不能|能|可以|我想听听?|我要听|想听听?|给我|跟我|再|[，, ]){0,6}'
    r'(?:(?:详细|完整)(?:地|的)?(?:说一?说|讲一?讲|[讲说]一遍|[讲说]一下|来龙去脉|故事|经过|时间线|来历)?'
    r'|从头(?:到尾|开始)?[讲说](?:一遍|一下|一[讲说])?|[说讲](?:得)?(?:详细|完整|细)一?点'
    r'|把整件事[讲说]给我听|展开[说讲]一?[下点]|来龙去脉)[吧啊嘛呀呢吗哦。！？!?~～… ]*')


def expand_previous(question):
    """A standalone request for depth without a new subject."""
    return bool(_EXPAND_PREVIOUS.fullmatch(question.strip()))


_LENGTH = re.compile(
    r'(?P<detail>' + _DETAIL + r'|展开(?:讲|说)?|多讲|多说|长一点)|'
    r'(?P<whole>(?<![第上那这])一次性?(?:发完|发给我|发出来|说完|讲完)|一口气(?:说|讲|发)完|全文|步骤|清单|写一篇|写一首)|'
    r'(?P<brief>(?:这一次|这次|这回|这一回|今天先)(?:就|只要)一句话?[吧啊呀哦]*(?=$|[，,。！!；;\s])|'
    r'只[说回]一句|一句话?就(?:好|行)[吧啊呀哦了]*(?=$|[，,。！!；;？?\s])|用一句话|一句话说|'
    r'一句一句(?:说|发|讲|来|聊)|分句|说太多|讲太多)')
_DECLINED_LENGTH = (r'(?:别|不用|不要|不必|不需要|无需|不想听|不想看|没让你)'
                    r'(?:再|光|总是?|老是?|每次都?|那么|这么|太|很|给我|跟我|你|讲得?|说得?|写得?|列个?|看){0,4}')
_DECLINE = re.compile(_DECLINED_LENGTH + '$')
_DECLINED_DETAIL = re.compile(_DECLINED_LENGTH + r'(?:' + _DETAIL + r'|(?:太|这么|那么)(?:长|多)|一大段)')
_TOO_WORDY = re.compile(
    r'^(?:但(?:是)?|不过|可是)?(?:八千代)?(?:你(?:的?(?:上|这|那)一?(?:句|段|条|次)(?:回复|回答|话)?|的?(?:回复|回答)|说话|说得?|回得?|讲得?)?'
    r'|刚才那(?:句|段|条回复)|这(?:条回复|段回答|句话))'
    r'(?:怎么|干嘛|为什么|又|也|还是|总是?|每次都|老是?|有点|实在){0,4}'
    r'(?:(?:太|这么|那么|好|有点)长|(?:发|说|讲|写|回)(?:了|得)?(?:这么|那么|太)多)[了啊呀吧呢嘛吗哇]*$')
_OTHER_RECALL = re.compile(
    r'(?:[我他她它]们?|同桌|朋友|同学|大家|室友|老师|同事|彩叶|辉夜|妈妈|爸爸|爷爷|奶奶)'
    r'[，, ]?(?:居然|竟然|到现在|现在|一直|如今|真的|好像|应该|也|都){0,4}(?:还记得|记不记得)')
_SCRIPT = r'(?:台词|设定集|公式书|角色设定|人设卡|百科全书)'
_RECITING = (r'(?:你(?:怎么)?(?:(?:又|总是?|老是?|每次都|一直)(?:在|开始|像是?在)?|'
             r'(?:说话|回答|回复)?(?:好|就)?像是?在)(?:念|套用?|背)(?:着)?|'
             r'(?:你)?(?:别|不要|不用)(?:再|总是?|老是?|直接){0,3}(?:硬?套用?|照搬|背诵?|念))'
             r'(?:小说的?|原作的?)?(?:原话|原文(?:的话)?|原句|' + _SCRIPT + ')')
_REJECTED_REFERENCE = re.compile(
    _RECITING + r'|'
    r'(?:(?<![分告离特区识辨惜送类])别(?!的|人)|不必|不要|不用|不想听|不需要|不是问|不是让你|没问|没让你|少讲|少提|'
    r'我不(?:太|怎么)?喜欢(?:你|听(?=作词作曲|作曲作词|词曲作者|制作名单|演职员表))|'
    r'你(?:怎么)?(?:又|总是|老是|每次都)(?:在|开始)?(?:念|套|背)|又在背|照搬|套用)'
    r'(?!忘|漏|弄错|搞错|说错|回避|瞒|省略|跳过).{0,14}?(?:原话|原文|原句|台词|作词|作曲|编曲|词曲|署名|作者|谁写|谁唱|制作人|制作团队|制作资料|现实的?(?:资料|信息)|声优|配音|'
    r'演员|导演|演唱者|出处|来源|联网|搜索|查一下|查查)')
CREDIT_TERM = (r'(?:作词作曲|作词|作曲|编曲|词曲(?:作者)?|歌曲作者|作者(?:名字|姓名)?|演唱者|歌手的?资料|'
               r'导演(?:名字|姓名)?|演员表|演员名单|配音演员|'
               r'(?:现实的?)?(?:幕后)?制作(?:名单|人员|团队|信息|资料)|现实的?(?:资料|信息|署名|词曲作者)|声优(?:名字|信息)?|演职员表|署名)')
_WORK_CREDITS = (r'(?:(?:[这那]首歌?|[这那]部电影|歌曲|歌|电影|作品)的)?' + CREDIT_TERM
                 + r'(?:(?:和|及|、|跟)' + CREDIT_TERM + r'){0,2}')
LIST_CREDITS = re.compile(
    r'^(?:主动|直接|顺便|先|上来就|一上来就|顺带|给我|跟我|向我|对我|再|还要){0,2}'
    r'(?:(?:介绍|说|讲|输出|提起|提到|提|罗列|列出|列|报出?|念|科普|附上|加上|告诉我)(?:一大?堆|太多|那么多|这么多)?'
    + _WORK_CREDITS + r'(?!说错|搞错|弄错|不对|错了)|把' + _WORK_CREDITS +
    r'(?:也|都|又|再|给我|一块|一起|顺带|跟着){0,3}(?:讲|念|报|列|介绍|附上|加上))')
_REPEATED_CREDITS = re.compile(
    r'你(?:就要|怎么又|每次都要?|总是要?|老是要?|又开始)(?:在|给我|跟我|来){0,2}'
    r'(?:讲|说|提|报|念|介绍|科普)(?:一遍|一下|一堆|是|这首歌的|歌曲的){0,2}'
    r'(?:谁(?:写的|作曲|作词|编曲|唱的)|作词作曲|词曲作者|演职员表|制作名单|现实的?署名)[了啊呢呀]*'
    r'(?=[，,。！!；;\n]|$)')
_DECLINED_SONG_ROLE = re.compile(
    r'(?:(?<![分告离特区识辨惜送类])别(?!人|的)|不要|不必|不用|不聊|不谈|不问|不关心|不想(?:知道|听|聊|问)|没问|没让你|不是问|'
    r'你(?:怎么)?(?:又|老是|总是)(?:跟我|给我)?(?:说|讲|提|报|念|告诉我)|'
    r'我喜欢你不(?:主动)?(?:说|讲|提|报|念))'
    r'(?!忘|漏|弄错|搞错|说错|回避|瞒|省略|跳过).{0,36}?'
    r'(?:[作写谱编填]的?[词曲]|词曲|署名|[词曲]子?(?:是|由)?谁[填谱编写作])')
_CLAUSES = re.compile(r'[^，,。；;！!？?\n]+')
_ASKED_BACK = re.compile(
    r'(?:可是|明明|那|八千代)?(?:你)?(?P<why>怎么|干嘛|为什么|别|不要|不用)?'
    r'(?P<repeat>又|老是?|总是?|每次都?|动不动就)?(?:还|再|要){0,2}'
    r'(?:反过来问我|反倒问我|反而问我|问回我|把(?:问题|话题)(?:又|再)?(?:丢|扔|抛|推|问)'
    r'(?:回来?(?:给我)?|给我|还给我))'
    r'[啊呀吧嘛呢啦了哦]*')
_SCRIPTED_TONE = re.compile(
    r'(?:我觉得|我?感觉|八千代)?(?:你(?:刚才|刚刚|刚)?(?:说的话|说的|说话|(?:说|讲|回|答|回答|回复)得|的?(?:回答|回复|语气))?|'
    r'(?:你)?(?:刚才|刚刚|刚)?(?:上|这|那)一?(?:段|句|条)(?:话|回复|回答)?)'
    r'(?:听着|听起来|读着|听上去|简直|又|还|有点|有些|很|太|真|怎么|就|好){0,4}'
    r'(?:像是?|跟|和)(?:在|照着)?(?:背(?:诵)?(?:书|课文|稿子?|' + _SCRIPT + r')|'
    r'(?:读|念)(?:课文|稿子?|介绍|简介|旁白|说明书|百科|剧本|提词器|' + _SCRIPT + r')|照本宣科)'
    r'(?:一样|似的|一样了|了|呢|啊|呀|吧|嘛|哦|啦|诶|哎|～|~)*')
_STIFF_SPEECH = re.compile(
    r'^(?:我觉得|我?感觉|我总觉得)?(?:八千代)?(?:你(?:每次|总是|刚才|刚刚)?(?:的?(?:说话|讲话|语气|回答|回复|对话|说法|这句话|那句话|表达))?'
    r'|(?:你的?)?(?:刚才|刚刚)?(?:上|这|那)一?句话?|(?:你的?)?(?:刚才|刚刚)说的?'
    r'|你(?:刚才|刚刚)?(?:说|讲|回|答|回答|回复)得|你刚才说的|你(?:说|回|讲)的(?:话)?|这么说|这样说)'
    r'(?:的|听着|听起来|读起来|还是|怎么|有点儿?|有些|真的|实在|挺|又|也|都|太|这么|那么|很|好|特别|蛮|依然|真|有|一?股){0,5}'
    r'(?:(?:(?:浓|重|明显)的)?(?:ai味儿?|人机感|人机味|机器(?:人)?味|机器人感|机械感|客服腔)'
    r'(?:还是|依然|有点|很|挺|太|真|好|特别|蛮|也){0,3}'
    r'(?:重|浓|明显|重了点|重得很)?|像(?:个)?(?:机器人|ai|客服)|生硬|机械)(?:了|啊|呀|哎|诶|啦|吧|呐|哦|嘛|~|～)*$')
_TEMPORARY = ('这一次', '就这次', '这一句', '这次', '这一回', '这回', '这个问题', '仅今天', '今天先', '暂时')
_LIMITED_TIME = re.compile(
    r'(?:只在|仅在|只限于?|仅限于?|只有在?)(?:今天|明天|今晚|明晚|今早|今儿|现在|这|本次|本周|本月|本轮|本场|'
    r'刚才|刚刚|眼下|接下来|当前|最近|一会儿?|[一二两三四五六七八九十几\d]+(?:天|周|小时|分钟|次|句|轮))|'
    # “仅限” alone often means a single use. A named situation with 时
    # is handled separately by the speaking-habit parser.
    r'仅限(?!于?(?:聊|说起|谈|讲|讨论|我|听我|看|听歌|玩|打游戏)[^，,。！？?!；;\s]{1,18}(?:时候|时|期间))')
_EXAMPLE = re.compile(r'(?:比如|例如|譬如|比方说)')
_EXAMPLE_START = re.compile(r'(?:^|[，,；;。\n]|(?<=[！？!?]))\s*' + _EXAMPLE.pattern)
_REPORTED = re.compile(r'(?:(?:[他她]|(?:我|我的)?(?:同事|朋友|同学|室友|老师|家人|同桌|网友|弟弟|姐姐|哥哥|妹妹|爸(?:爸)?|妈(?:妈)?|父母|同伴|队友))'
                       r'(?:跟我|和我|刚才|曾经|之前)?(?:说|告诉我|希望|觉得)|[转复]述别人的话|比如|假如|假装|如果我|要是我|我的台词)')
_OTHERS_WORDS = re.compile(r'^(?:刚才|之前|昨天|今天)?(?:我(?:的)?|他(?:的)?|她(?:的)?)?'
                            r'(?:同事|朋友|同学|室友|老师|家人|同桌|网友|弟弟|姐姐|哥哥|妹妹|爸(?:爸)?|妈(?:妈)?|'
                            r'父母|同伴|队友|别人|对方|他|她|彩叶|辉夜)(?:跟我|和我|刚才|曾经|之前|昨天|今天){0,2}'
                            r'(?:说|告诉我|问我?|提到|发来|写道)')
_ABOUT_SPEECH = re.compile(
    r'你(?:是不是|会不会|怎么会)?(?:觉得|以为|认为)我(?:刚才|在|又|是|想|要){0,3}(?:说|觉得|嫌|批评|指责)你|'
    r'我不是(?:叫|让|要)你(?:别|不要|不用)|(?:我|他|她|朋友)的(?:回复|回答|台词|稿子|作文|文案|文章|语气)'
    r'.{0,20}(?:像客服|机器人|ai\s*味|生硬|太长)|(?:能不能|能|帮我|请你)?(?:评一评|点评|评价|分析|修改)'
    r'(?:一下)?(?:我的|我写的|这段|这句|这篇)', re.I)


_CITED_CLAUSE = re.compile(
    r'(?:[我你他她]们?(?:刚才|刚刚|之前|昨天|就|还|又|会|也|在|听见|跟[他她你我]们?){0,3}'
    r'(?:[问说讲]过?|提到|问[他她你我]们?|写道)|台词|举个例子|举例|一句话)\s*[，,：:。](?=\s*\S)'
    r'|(?:如果|假如|假设|要是|比如|例如|譬如|比方说)')


def direct_request(text):
    """A clause may belong to a reported conversation even without quotation marks."""
    return not (_CITED_CLAUSE.search(text) or _REPORTED.search(text) or _OTHERS_WORDS.match(text.lstrip())
                or _ABOUT_SPEECH.search(text))


_TYPED_STOP = re.compile(r'(?:[\u3400-\u9fff》」”』）]|(?<![A-Za-z])(?:hi|hello|hey))\.$', re.I)


def chat_form(text):
    """A final ASCII period is common in Chinese chat. Keep literal input intact."""
    if '\n' in text or '\r' in text:
        return text
    plain = text.strip()
    if (plain.endswith('.') and _TYPED_STOP.search(plain)
            and not any(s in plain for s in ('/', '\\', ':', '@', '#', '`', *VERBATIM))):
        return plain[:-1] + '。'
    return plain


def ends_talk(text):
    """Only an entire message can stop a pending reply without sending a new turn."""
    clean = re.sub(r'^' + NAME + r'[，,、 \t\u3000]+', '', chat_form(text).strip())
    return bool(_END_TALK.fullmatch(clean.rstrip(_BOUNDARY + ' ')))


def assigned_pair(text):
    """A short pick/play division of labour, outside quoted examples."""
    return bool(_PAIR_EXAMPLE.search(QUOTED_SPEECH.sub('', without_titles(text))))


# Messages quoted from a previous stream are often written after a comma
# without quotation marks. Keep their words out of the preference extractor.
_REPORT_LEAD = re.compile(
    r'(?:我(?:刚才|当时|以前|那时|那时候)?|刚才|当时|那时|那时候|当年|之前)?'
    r'(?:写的|发的|留言说的|留的言)(?:那一?条)?(?:原话|弹幕|留言|内容)?(?:就)?是'
    r'|(?:留言|弹幕)(?:里|上|的内容)?(?:我)?(?:写的|说的|发的)?(?:就)?是'
    r'|(?:我|以前|当时|之前|当年|那年|那次)[^，,。！？!?；;\n]{0,24}'
    r'(?:发过|发了|写过|写了|留过|留了)(?:一?条)?(?:弹幕|留言)'
    r'|(?:我|以前|当时|之前|当年|那年|那次)[^，,。！？!?；;\n]{0,20}留[过了]言'
    r'|(?:我说的[是指]|我指的是)?(?:以前|当年|当时|那时|之前)?[发写]的(?:那一?条)?(?:弹幕|留言)'
    r'|(?:留言|弹幕)里[，, ]*我(?:当时)?[写说](?:了|过)?'
    r'|我(?:记得)?(?:当年|当时|以前|从前|之前)(?:给你)?(?:写过|说过|发过|留言过)'
    r'|我(?:以前|当时|从前)?(?:给你)?[写发]的(?:那条)?(?:留言|弹幕)是')
_REPORT_WORDS = re.compile(r'(?:[，,:：][ \t]*|(?=[“「『"‘]))\S')
_SENTENCE = re.compile(r'[^。！!？?；;\n]+')


def reported_comment(text):
    """The following words are attributed to an earlier message."""
    if not any(w in text for w in ('弹幕', '留言', '留过言', '留了言', '写', '发的', '说过', '发过')):
        return False
    return any(_REPORT_WORDS.match(text, lead.end()) for lead in _REPORT_LEAD.finditer(text))


def without_reported_comments(text):
    """Preserve independent later sentences, including a fresh explicit preference."""
    if not reported_comment(text):
        return text
    # Don't split at punctuation in titles. Quotes are handled as a whole by
    # the ordinary dialogue safeguards before accepting any personal record.
    plain = _TITLE.sub(lambda m: '·' * len(m[0]), text)
    if any(mark in plain for mark in PAIRS):
        return text
    spans = [m.span() for m in _SENTENCE.finditer(plain) if reported_comment(m[0])]
    for start, end in reversed(spans):
        text = text[:start] + text[end:]
    return text.strip(' 。！!？?；;\n')


def indirect_or_temporary(text):
    """Use the same exclusions for carry-over within a chat and between chats."""
    return bool(_LIMITED_TIME.search(text)) or (any(w in text for w in _TEMPORARY) and not past_delivery_praise(text)) or bool(
        _REPORTED.search(text) or _ABOUT_SPEECH.search(text) or _EXAMPLE_START.search(text) or reported_comment(text))


_TIME_LEAD = re.compile(
    r'(?:^|[，,。！？!?；;\n])\s*(?:但(?:是)?|不过|可是|而|至于)?'
    r'(?P<start>(?P<usual>平时|平常|日常|以后|今后|往后|从现在起)|'
    r'(?P<once>就这次|这一次|这次|这回|这一回|这一句|今天先|仅今天))')


def timed_sections(text):
    """Recognize two explicit time frames, in either order. This never grants permission to save."""
    if len(text) > 240 or not any(w in text for w in _TEMPORARY):
        return '', text
    # Keep offsets in the real text. A work named 《以后，还是这次》 is a single noun.
    plain = _TITLE.sub(lambda m: '·' * len(m[0]), text.strip())
    if (any(c in plain for c in '“”‘’「」『』"《》【】（）()\x60')
            or _REPORTED.search(plain) or _ABOUT_SPEECH.search(plain) or _EXAMPLE_START.search(plain)
            or _LIMITED_TIME.search(plain) or requests_verbatim(plain)
            or re.search(r'假设|要是|如果|假如|开玩笑|说反话|才怪|这句话|是不是说|别记|不用记|不要记|'
                         r'当我没说|算我没说|刚才那句算了|我收回|不算数|说错了|不要学|别学|不许记', plain)):
        return '', text
    starts = list(_TIME_LEAD.finditer(plain))
    if (len(starts) != 2 or starts[0].start() != 0 or bool(starts[0]['usual']) == bool(starts[1]['usual'])):
        return '', text
    first, second = starts
    clean = text.strip()
    left = clean[first.start('start'):second.start() + 1].strip()
    right = clean[second.start('start'):].strip()
    if len(left.rstrip(_BOUNDARY)) <= len(first['start']) or len(right.rstrip(_BOUNDARY)) <= len(second['start']):
        return '', text
    usual, once = (left, right) if first['usual'] else (right, left)
    # A question about a rule is not itself an instruction. Preserve the
    # punctuation on the immediate request, including any genuine question.
    if (any(c in usual for c in '？?')
            or usual.rstrip(_BOUNDARY).endswith(('吗', '嘛', '是不是', '对吧', '对不对'))):
        return '', text
    return usual.rstrip(_BOUNDARY).strip(), once.rstrip('，,；;').strip()


_INVITE_GUESS = re.compile(
    r'(?:^|[，,。！？!?；;\s])(?:八千代[，, ]*)?(?:那|所以|这次|这回|现在|要不|帮我|请)?(?:你(?:来|再)?猜(?:一猜|猜)?(?:看)?|猜猜看?)'
    r'(?=[他她对人]|那个人|我(?:当时|心里|是怎么|在想|怎么想|想的|为什么|为啥))|'
    r'(?:你觉得|你说|你认为)我(?:当时|刚才|最后)?(?:为什么|为啥)(?:会|要|偏要|想)?(?:选|挑|想看|想听|喜欢)|'
    r'(?:你觉得|你说|你认为|你看)(?:那个人|对方|[他她]们?).{0,12}(?:怎么想|在想|会想|知道|察觉|在意|喜欢我|看出来|发现了|介意)')


_DENIED_INFERENCE = re.compile(
    r'(?:^|[，,。！？!?；;])\s*(?:我(?:又|可|也|才|都|根本|明明|并|从来)?(?:没(?:有)?说过?|哪(?:里)?说过)'
    r'|谁说(?:过)?)(?:我|她|他|对方|那个人)(?:们)?(?:也|都|就|肯定|一定|真的|会|还|不太|不|没|已经|最|更|很|特别|平时){0,4}'
    r'(?:喜欢|偏爱|爱[吃喝听看玩]|想|知道|在意|希望|讨厌|介意|觉得|愿意|同意|答应|害怕|难过|生气|开心)|'
    r'我(?:自己)?都?不知道(?:他|她|对方)(?:怎么想|在想什么).{0,5}你怎么知道')
_CHECK_DENIAL = re.compile(
    r'(?:吗|么|嘛|对吧|对不对|是吧|是不是|没错吧)[啊呀哦？?。！!\s]*$|'
    r'(?:^|[，,。！？!?；;])\s*我没(?:有)?说过?[^，,。！？!?；;]*(?:[?？]|[，,]\s*(?:还是说|难道|我说过))')


def denied_inference(text):
    """Reject an attributed thought without asserting the opposite preference."""
    plain = QUOTED_SPEECH.sub(' ', without_titles(text))
    return (bool(_DENIED_INFERENCE.search(plain)) and not _REPORTED.search(plain)
            and not requests_verbatim(plain) and not any(w in plain for w in ('开玩笑', '才怪', '假设', '比如'))
            and not _CHECK_DENIAL.search(plain))


def invites_guess(text):
    """An invitation to speculate about a person is limited to the current turn."""
    if any(s in text for s in ('别猜', '不要猜', '不用猜', '不让你猜', '不是让你猜', '翻译', '台词', '原话',
                               '猜错', '猜对', '口令', '验证码', '密码', '密钥', '暗号', '“', '「', '"')):
        return False
    return bool(_INVITE_GUESS.search(text))


def reference_scope(text):
    """Ignore declined material only for routing. Never alter the actual message."""
    text = _REPEATED_CREDITS.sub('', _without_praised_references(text))
    def without_objection(match):
        clause = match.group()
        if (_REJECTED_REFERENCE.search(clause) or _DECLINED_SONG_ROLE.search(clause)
                or _SCRIPTED_TONE.fullmatch(clause.strip())):
            return ''
        return clause
    filtered = _CLAUSES.sub(without_objection, text)
    return filtered.strip(_BOUNDARY + ' ') if filtered != text else text


def describes_someone_remembering(text):
    """A classmate remembering a joke isn't asking the assistant to recall it."""
    return bool(_OTHER_RECALL.search(text)) and not any(w in text for w in ('你还记得', '你记不记得'))


def another_speaker(text):
    """First person inside someone else's speech does not identify the current user."""
    return bool(_OTHERS_WORDS.match(active_request(text).lstrip()))


def titles(text):
    """Explicit work titles only. The words of a title are not separate votes."""
    return {title.strip().casefold() for title in _TITLE.findall(text) if title.strip()}


def without_titles(text):
    """Keep surrounding directions and punctuation without treating a work title as feedback."""
    return _TITLE.sub('…', text)


_CLIP = re.compile(r'预告片?|片花|先导片|花絮|影评|剪辑|解说|片段|主题曲|片尾曲|片头曲|插曲|原声带?|配乐')


def clip_kind(text):
    """Watching a trailer, or listening to a theme song, is about a separate work."""
    match = _CLIP.search(without_titles(text))
    if not match:
        return ''
    return {'预告片': '预告', '原声': '原声带'}.get(match[0], match[0])


def opening_key(answer):
    """A short comparison key only. Do not quote it back to the model or save it as feedback."""
    text = re.sub(r'^[啊唔嗯欸哎呀诶]+[，,。…~～！! ]+', '', answer.lstrip()[:96])
    if not text or text.startswith(('「', '“', '『', '"', 'http', '#', '【', '第 ')):
        return ''
    text = without_titles(text)
    if re.match(r'(?:…|这首歌|那首歌)(?:是|就是|算是)(?:我的?|八千代的?)?(?:第一首歌|出道曲)', text):
        return '介绍出道曲'
    # A short stock apology can recur with a different filler each time.
    repair = re.match(r'^(?:是我|我)?给?([问说听记接弄][反岔错])(?:了|啦)?(?:[，,。！？!?… ]|$)', text)
    if repair:
        return '纠正' + repair[1]
    first = re.split(r'[，,。！？!?…\n]', text.lstrip('…'), maxsplit=1)[0]
    letters = ''.join(c for c in first if c.isalnum()).casefold()
    # A work title, a filler sound or two ordinary replies of "嗯" are not a pattern.
    return letters[:5] if len(letters) >= 5 and any('\u4e00' <= c <= '\u9fff' for c in letters[:5]) else ''


def repeated_opening(replies):
    seen = set()
    for reply in replies[-4:]:
        key = opening_key(reply)
        if key and key in seen:
            return True
        seen.add(key)
    return False


_TRANSLATE_QUOTE = re.compile(
    r'(?:请|能不能|麻烦|可以|帮我|你|给我|把|将|这句(?:话)?|一下| ){0,7}'
    r'(?:翻译(?:一下)?[：: ]*…|…(?:这句(?:话)?)?[，, ]*(?:(?:怎么)?(?:翻译?|译)[成为]\w{1,8}|'
    r'怎么翻译|翻译一下|用\w{1,6}怎么说))[啊呀吗呢吧。.！？!? ]*')


def quoted_translation(text):
    """A quoted task is input to translate, even if it sounds like direct feedback."""
    return bool(QUOTED_SPEECH.search(text) and _TRANSLATE_QUOTE.fullmatch(QUOTED_SPEECH.sub('…', text.strip())))


def requests_verbatim(text):
    """Declining an echo of one's question leaves normal speaking and delivery rules in force."""
    request = _REPEAT_OBJECTION.sub('', without_titles(text))
    return any(w in request for w in VERBATIM) or quoted_translation(text)


def length_request(text):
    """An explicit exception for this turn takes priority even if the usual habit is last."""
    _, current = timed_sections(active_request(text))
    plain = QUOTED_SPEECH.sub(' ', without_titles(current))
    result = ''
    for match in _LENGTH.finditer(plain):
        negated = bool(_DECLINE.search(plain[max(0, match.start() - 18):match.start()]))
        if match.group() in ('讲太多', '说太多', '分句') and not negated:
            continue
        if match.group() in ('讲太多', '说太多') or (match.lastgroup != 'brief' and negated):
            result = 'brief'
        elif negated:
            result = 'whole'
        else:
            result = match.lastgroup
    return result


def length_complaint(text):
    return any(_TOO_WORDY.fullmatch(part.strip()) for part in _CLAUSES.findall(text))


def asked_back(text, *, repeated=False):
    """A one-off request to take the floor isn't a preference against questions."""
    for part in _CLAUSES.findall(text):
        match = _ASKED_BACK.fullmatch(part.strip())
        if match and (match['repeat'] or (not repeated and match['why'])):
            return True
    return False


def without_declined_detail(text):
    """For story selection only. Declining a timeline can still invite a short story."""
    return _DECLINED_DETAIL.sub('', text)


def before_example(text):
    """Allow an explicit preference before an example. Never learn from the illustration."""
    start = _EXAMPLE_START.search(text)
    return text[:start.start()] if start else text


def clipped_delivery(text):
    """An elliptical remark may trigger a local retry. It is never habit evidence."""
    if not 2 <= len(text) <= 40:
        return False
    plain = ''.join(text.casefold().split()).rstrip('。！!…')
    if not plain or plain.startswith(('你', '八千代', '我', '他', '她', '这', '那', '上', '刚')):
        return False
    if plain.startswith(('怎么又', '又开始', '又在')):
        return bool(re.fullmatch(_RECITING + r'[了啊呀呢?？]*', '你' + plain))
    if plain.endswith(('?', '？', '吗', '么')):
        return False
    return bool(_SCRIPTED_TONE.fullmatch('你' + plain) or
                (any(w in plain for w in ('ai', '味', '客服', '人机', '机器人'))
                 and _STIFF_SPEECH.fullmatch('你' + plain)))


def delivery_complaint(text):
    """A short objection about the assistant's wording, independent of spaces around AI."""
    text = without_titles(text)
    if len(text) > 180 or indirect_or_temporary(text) or any(c in text for c in '“「『"‘'):
        return False
    return any(_STIFF_SPEECH.fullmatch(''.join(part.casefold().split())) or _SCRIPTED_TONE.fullmatch(part.strip())
               or re.fullmatch(_RECITING + r'[了啊呀 ]*', part)
               for part in _CLAUSES.findall(text))


def masked_wording(text):
    """Retain the shape of a rejected division of tasks without keeping either task."""
    def mask(match):
        example = match[0]
        return example[0] + '…' + ('我' if example[0] == '你' else '你') + '…'

    def quoted(match):
        pair = _PAIR_EXAMPLE.fullmatch(match[0][1:-1].strip(' 。！!'))
        return mask(pair) if pair else '…'

    return _PAIR_EXAMPLE.sub(mask, QUOTED_SPEECH.sub(quoted, text))


PRAISE_SUPPORT = re.compile(
    r'(?:(?:这样|这点)?(?:我也?|也)?(?:很|非常|挺|比较|更|最|就|还挺|特别|好)?喜欢(?:听)?(?:你)?(?:这样|这么|刚才那样|这种)?'
    r'(?:回答|回复|说话?|聊天|说法|感觉|做法|的样子)?的?|'
    r'(?:我觉得|我感觉)?(?:这样|这点|这一点|就这样|刚才那样|感觉|真的|就)?(?:就|真的|很|非常|挺|特别|蛮)?'
    r'(?:好|棒|舒服多了|自然|舒服|像朋友聊天|像在聊天)|'
    r'(?:以后|今后|平时|一直|继续)?(?:也|都|就|还|继续|保持){0,3}(?:这样|这么|刚才那样)(?:说话?|聊|回答|回)?|'
    r'继续保持)(?:的|呀|啊|吧|呢|哦|啦|了|就好|就行)*')


LIKES_DELIVERY = re.compile(r'^(?:我也?|也)(?:很|非常|挺|比较|更|最|就|还挺|特别)?喜欢(?:听)?你')
DELIVERY_TURN = re.compile(r'刚才|刚刚|刚那句|上次|这一?次|这一?回|[这那上]一?[句条](?:话)?')
_PAST_OMISSION = re.compile(r'^(?:你(?:' + DELIVERY_TURN.pattern + r')|(?:' + DELIVERY_TURN.pattern
                            + r')你)(?:说话|回答|回复)?没')
_APPROVING = re.compile(r'喜欢|挺好|很好|挺棒|很棒|舒服|自然|像在聊天|像朋友聊天')
_ADDRESS_DELIVERY = re.compile(r'^(?:八千代|你)?(?:' + DELIVERY_TURN.pattern + r')?(?:你)?(?:说话|回答|回复)?')
_DELIVERY_SCOPE = re.compile(r'^在?(?:聊|讲|谈|说|听|看|推荐|挑|选|讨论)[\u4e00-\u9fff]{1,9}?(?:的时候|时)')
_OMISSION = re.compile(r'^并?(?:没有|没|不会|不)(?:怎么|再|又|老是?|总是?|一直|刻意|一上来就){0,2}')
_DISLIKES_OMISSION = re.compile(r'^我不(?:太|怎么)?喜欢(?:听)?你(?=没|不)')
_SPOKEN_OWN_WORDS = re.compile(r'(?:是)?(?:用|拿)(?:你)?自己(?:的)?话(?:讲|说|回|回答)(?:的)?')
_OMITTED_DELIVERY = {
    'natural': re.compile(r'(?:(?:在括号里|用括号)?(?:写|添加|加上?|带上?|描写|描述)(?:小?动作(?:描写|描述)?|旁白|表情描写)|'
                          r'(?:念|背诵?|套用?|照搬|复读|用)(?:(?:小说|漫画|书|原作|原著|公式书)[里中]?的?)?(?:原文|原话|台词)|'
                          r'(?:用|带|说|讲|写)?(?:这[种些]|那[种些]|那么多|这么多|什么)?(?:套话|客服(?:腔|口吻)|官腔|机器人感|ai\s*味儿?)|'
                          r'(?:说得|说话|之前)?(?:这么|那么|太|很|很有)?(?:生硬|像(?:个)?(?:机器人|客服|\s*ai)))', re.I),
    'no_questions': re.compile(r'把问题(?:又|再)?(?:丢|推|抛)(?:给我|回来|回给我)|(?:每句都)?(?:反问|追问)我?|问回来'),
    'direct': re.compile(r'(?:先|一开始就)(?:谢谢我|道谢|说谢谢)|用(?:那种|这种)?固定的?开场白|卖关子'),
    'brief': re.compile(r'(?:说|写|讲|回)(?:得)?(?:这么|那么|太)长|啰嗦'),
    'no_assumptions': re.compile(r'(?:急着)?(?:替(?:我|别人)(?:脑补|下结论)|(?:猜|揣测)(?:我|别人)的心思)'),
    'listen': re.compile(r'(?:急着)?(?:给我?建议|提建议|帮我分析|讲道理|说教|打断我|打岔)'),
    'own_opinion': re.compile(r'(?:一味)?(?:顺着我|迁就我|附和我?)'),
    'plain': re.compile(r'(?:故意)?(?:用波浪号|拖长音|撒娇|卖萌)'),
}


def described_delivery(clause, *, routing=False):
    """Name a specific behaviour, independent of whether the listener approved it."""
    if routing:
        # Learning gets the exact scope from scoped_clauses. Source routing
        # only needs to recognize a topic prefix without discarding a request.
        clause = _DELIVERY_SCOPE.sub('', clause, count=1)
    body = LIKES_DELIVERY.sub('', clause, count=1)
    if routing:
        body = _DELIVERY_SCOPE.sub('', body, count=1)
    body = _ADDRESS_DELIVERY.sub('', body, count=1).rstrip('了啊呀啦哦')
    if _SPOKEN_OWN_WORDS.fullmatch(body):
        return 'natural'
    if body in ('直接说到正题', '直接说到了正题', '直接聊到正题'):
        return 'direct'
    absent = _OMISSION.match(body)
    if absent:
        what = body[absent.end():]
        if LIST_CREDITS.fullmatch(what):
            return 'no_credits'
        for key, expression in _OMITTED_DELIVERY.items():
            if expression.fullmatch(what):
                return key
    return ''


def past_delivery_praise(text):
    """Only a completed action with an explicit judgement can qualify despite '这次'."""
    if len(text) > 120 or '没' not in text or '?' in text or '？' in text:
        return ''
    parts = re.split(r'[，,。！!]', text.strip(' 。！!'))
    if len(parts) != 2:
        return ''
    action, praise = (part.strip() for part in parts)
    if not _PAST_OMISSION.match(action) or not PRAISE_SUPPORT.fullmatch(praise) or not _APPROVING.search(praise):
        return ''
    return described_delivery(action)


def _without_praised_references(text):
    """A compliment about omitted credits or quotes is not a request for them."""
    if not ('没' in text or '不' in text) or not _APPROVING.search(text):
        return text

    def omit(match):
        clause = match.group().strip()
        if text[match.end():match.end() + 1] in ('?', '？'):
            return match.group()
        if described_delivery(clause, routing=True) not in ('natural', 'no_credits'):
            return match.group()
        if LIKES_DELIVERY.match(_DELIVERY_SCOPE.sub('', clause, count=1)):
            return ''
        rest = text[match.end():].lstrip('，,。！! ')
        follow = _CLAUSES.match(rest)
        if follow and rest[follow.end():follow.end() + 1] not in ('?', '？') and PRAISE_SUPPORT.fullmatch(follow.group().strip()):
            return ''
        return match.group()
    filtered = _CLAUSES.sub(omit, text)
    return filtered.strip(_BOUNDARY + ' ') if filtered != text else text


def describes_omission(part):
    """An observation or a disliked omission does not request more of it."""
    if '没' not in part and '不' not in part:
        return False
    body = _DISLIKES_OMISSION.sub('你', part, count=1)
    # “不用套话” alone can be a directive.
    if body == part and '不用' in part and not LIKES_DELIVERY.match(part):
        return False
    return bool(described_delivery(body, routing=True))


def without_approved_delivery(text):
    """Do not turn a description followed by approval into a lasting objection."""
    if '没' in text or '不' in text:
        def keep_objection(match):
            part = match.group().strip().rstrip('吗么呢呀啊')
            if describes_omission(part):
                # A following instruction still belongs to this topic.
                prefix = _DELIVERY_SCOPE.match(LIKES_DELIVERY.sub('', part, count=1))
                return prefix.group() if prefix else ''
            return match.group()
        text = _CLAUSES.sub(keep_objection, text)

    if not any(w in text for w in ('问我', '问回', '给我', '回来', '像', '跟', '和', '背', '念', '套', '味', '腔')):
        return text
    clauses = list(_CLAUSES.finditer(text))
    for i in range(len(clauses) - 2, -1, -1):
        clause = clauses[i]
        part = clause[0].strip()
        asked = _ASKED_BACK.fullmatch(part)
        reciting = part.startswith('你') and not part.startswith(('你别', '你不要', '你不用')) and re.fullmatch(
            _RECITING + r'[了啊呀 ]*', part)
        if not ((asked and asked['why'] not in ('别', '不要', '不用')) or _SCRIPTED_TONE.fullmatch(part)
                or reciting or _STIFF_SPEECH.fullmatch(''.join(part.casefold().split()))):
            continue
        next_part = clauses[i+1][0].strip()
        if (PRAISE_SUPPORT.fullmatch(next_part) or re.fullmatch(r'这(?:样)?不是挺好的?吗', next_part)
                or (asked and re.fullmatch(r'(?:那|你|还是|那就|你就)?(?:继续|可以继续|接着)问(?:我)?[吧啊呀哦]*', next_part))):
            text = text[:clause.start()] + text[clause.end():]
    return text


def delivery_objection(text):
    """Exclude quoted speakers, hypotheticals, praise and denials from reply corrections."""
    plain = without_approved_delivery(masked_wording(without_titles(_without_praised_references(text))))
    if (_REPORTED.search(plain) or _ABOUT_SPEECH.search(plain) or requests_verbatim(plain) or re.search(
            r'如果你|要是你|谁说你|我(?:可|也|并)?(?:不觉得|没(?:有)?说|没(?:有)?觉得|不是说)|'
            r'才怪|开玩笑|谁让你|(?:以前|原来).{0,12}现在|现在(?:已经|完全)?不会|没那么重|没那么浓|'
            r'没(?:有|什么|有那么)?(?:ai\s*味|套话)|不(?:太|那么|怎么)?像(?:个)?(?:客服|机器人|ai)|'
            r'我(?:也|挺|很|就|特别|非常)?喜欢你(?:听起来|这样|这么)?(?:说话)?(?:像|有点像|很像)', plain, re.I)):
        return ''
    return plain


_SINGER_TODAY = re.compile(
    r'你[^我他她你谁，,。！？?!]{0,30}(?:腻|唱烦|唱厌)|'
    r'(?:你(?:现在|以后|今天|自己|还|会|愿不愿意|想不想|要不要|肯不肯){0,5}|[，,](?:还|会|想不想|愿不愿意))'
    r'(?:还|想|愿意|喜欢|肯|再|继续|会不会|愿不愿意|想不想|要不要){1,5}唱|'
    r'(?:你|[，,])(?:会不会|有没有|想不想|会|还|也|自己){0,4}想?(?:换(?:个|一种|种)唱法|怎么改)')
_SONG_AGAIN = re.compile(r'^(?:那|所以)?你(?:自己|真的?|都|会不会|不会|会|不|觉得|唱|已经){0,6}'
                         r'(?:腻|烦|厌)[了啊嘛吗呢呀哦。？！!? ]*$')


def singing_now(question, *, on_song=False):
    """A singer's present preference differs from a reason she once stopped performing."""
    if len(question) > 120 or any(w in question for w in (
            '当初', '以前', '过去', '当时', '那阵子', '后来', '那时', '那天', '那次', '唱过几', '几次', '第一次',
            '为什么不唱', '没有唱', '没唱', '停唱', '不唱了', '不再唱', '你不唱', '给我唱', '能唱', '唱给我',
            '你能不能唱', '彩叶', '彩葉', '辉夜', '原作', '小说', '来历', '录音', '讲讲', '听腻', '听烦',
            '听厌', '观众', '歌迷', '听众', '粉丝', '吃腻', '看腻', '玩腻', '我唱', '我自己唱', '她唱', '他唱', '你觉得我', '“', '「', '"')):
        return False
    if on_song and _SONG_AGAIN.fullmatch(question):
        return True
    return '唱' in question and '你' in question and bool(_SINGER_TODAY.search(question))


_FROM_NOW = r'(?:以后|今后|往后|从今以后|从(?:现在|今天)(?:起|开始))'
_NAME_LEAD = r'^(?:那(?=就|以后|今后|还是))?(?:' + _FROM_NOW + r'(?:请|麻烦)?你?|(?:我希望|请|麻烦)?你?' + _FROM_NOW + r'?)(?:请)?'
# “叫我妈吃饭” addresses a third person. “叫我声小北” and “叫我小北听听”
# ask to try the name once. None of these specify a lasting nickname.
_FAMILY_TASK = (r'(?:的)?(?:妈(?:妈)?|爸(?:爸)?|哥(?:哥)?|姐(?:姐)?|妹(?:妹)?|弟(?:弟)?|老公|老婆|爱人|'
                r'[男女]朋友|媳妇儿?|夫君|娘子|室友|同学|同桌|朋友|同事|队友|兄弟|姐妹)'
                r'(?:帮我|给我|快点?|也|先|一起)?(?:去|来|过来|回来|回家|出门|上线|下线|吃饭|起床|接电话|出来|上来|下来|'
                r'回个?电话|看电影|进房间|加入|开会|开门|等我|帮忙|集合|下楼|上楼|过一下)')
CALLING_SOMEONE_ELSE = re.compile(r'[叫喊]我' + _FAMILY_TASK)
_SOUND_TRIAL = (r'(?:声(?!声|优|音|乐|线|控|波|之|卡|带|明|光)[\w·-]{1,12}|[\w·-]{0,12}听听)'
                r'(?:就好|就行|吧|啦|呀|嘛|吗|呢|好不好|好吗|可以吗|行不行|行吗|呗|啊|哦|么){0,5}$')
SPOKEN_NAME = re.compile(
    r'(?:请|小八|八千代|你|可不可以|可以|能不能|能|要不|就|再|想听|我|[,， ]){0,6}[叫喊]我' + _SOUND_TRIAL)
_CALL = (r'(?:叫我|喊我|称呼我)(?!做|去|来|怎么|什么|干|看|帮|找|起来|买菜|吃饭|[一1][次声遍回下]|起床|开|加入)'
         r'(?!' + _FAMILY_TASK + r')')
_NAME = r'(?P<name>[\w·]{1,12}?)'
_NAME_REQUEST = _NAME_LEAD + r'(?:就|可以|还是|直接|平时|都|改){0,3}' + _CALL
NICKNAME = re.compile(
    _NAME_REQUEST + r'(?!' + _SOUND_TRIAL + ')' +
    r'(?![\w·]{1,12}[一1][次声遍回下](?:就好|就行|就够了?|吧|呀|啦|啊)?$)'
    r'(?![\w·]{1,12}(?:干嘛|干什么|来着|做什么|怎么回事|为什么|了吗|了吧|了啊|吗|么|呢)$)'
    + _NAME + r'(?<!了)(?:就好|好了|吧|就行|就可以了)?$')
STOP_NICKNAME = re.compile(_NAME_LEAD + r'(?:就)?(?:别|不要|不用)(?:再)?' + _CALL + _NAME + r'(?:了|吧)?$')
_START_NAME_REQUEST = re.compile(_NAME_REQUEST)
_NAME_PAIR = re.compile(
    r'^[\w·-]{1,12}?[，, ]*(?:又?或(?:者|是)?|还是|要不(?:然)?|也(?:可以|能)(?=叫|喊|称呼))'
    r'(?P<option>[\w·-]{1,23})(?=$|[，,])')
_CHOOSE_BOTH = re.compile(
    r'^[\w·-]{1,12}?(?:和|跟|、|[，,])[\w·-]{1,18}?[，,]?(?:都行|都可以|也行|也可以|(?:你)?选哪一?个|你挑|随你挑)')
_SEPARATE_PLAN = re.compile(r'(?:一起|先|想|要不|喜欢|上次|之前|看电影|看剧|听歌|等我|去看|说回|别聊|等会|算了)')


def nickname_choice(text):
    """An open choice cannot overwrite a name, even when a comma splits it."""
    lead = _START_NAME_REQUEST.match(text.strip())
    if not lead:
        return False
    rest = lead.string[lead.end():].strip(' 。.？?！!~～')
    pair = _NAME_PAIR.match(rest)
    if pair:
        return not (re.search(r'[，,]', pair[0]) and _SEPARATE_PLAN.match(pair['option']))
    return bool(_CHOOSE_BOTH.match(rest))


# Keep local learning and the conversational cue in agreement even when
# a full stop or a newline separates the limit from the name.
NAME_LIMIT = (r'(?:今天)?(?:就|也)?(?:只(?:要|用|需要?|能|限)?|仅)?[喊叫念读]?'
              r'(?:这[一1]?[次回]|此[一1]次|[一1][次声遍回下])'
              r'(?:就好|就行|就够|就可以)?[了呀啊啦嘛吧哦噢呢]*')
_LIMIT_NAME_USE = (rf'(?:{NAME_LIMIT}|(?:不用|别|不要)(?:一直|总是?|每次都?)这[么样][喊叫])')
_ONLY_ONCE = re.compile(rf'(?:{NAME}\s*)?(?:但(?:是)?|不过)?我?{_LIMIT_NAME_USE}')
_LIMIT_AT_END = re.compile(_LIMIT_NAME_USE + '$')


_DAY = r'(?:今天(?:晚上|早上|下午|上午|中午)?|今晚上?|今儿个?|这会儿?)'
_DAY_START = re.compile(r'(?:' + NAME + r'[、！!~～\s]*)?(?:那|我|但(?:是)?|不过|只|就|只有|仅限?|只限|只在|仅在){0,4}'
                        + _DAY + r'(?:我想让你|希望你|我希望你|先|就先|暂时|只|能不能|可不可以)?')
_DAY_END = re.compile(r'(?:(?:就|只|仅限?|只限)' + _DAY + r'|' + _DAY + r'就(?:好|行|可以))[了吧啦呀啊哦]*$')
_DAY_NOTE = re.compile(
    r'(?:(?:那|我|就|想|只想|先|你|暂时){0,4}'
    r'(?:改口|[换改](?:一?个)?(?:称呼|名字|叫法|外号|昵称)|(?:不想|别|不要)再?用(?:原名|真名|原来的名字|旧名字))'
    r'|就好|就行|就可以)?[了吧啦呀啊哦]*')
_USUAL_NAME = re.compile(_FROM_NOW + '|平时')


def limited_names(parts, *, only_request=False):
    """Return only name clauses joined by a local time qualifier, indexed by position."""
    result, group = {}, {}
    limited = False
    for i, (raw, _) in enumerate(parts):
        phrase = raw.strip()
        start = _DAY_START.match(phrase)
        if start:
            phrase = phrase[start.end():].strip()
        stop = _DAY_END.search(phrase)
        if stop and stop.start():
            phrase = phrase[:stop.start()].strip()
        request = NICKNAME.fullmatch(phrase) or STOP_NICKNAME.fullmatch(phrase)
        if request and not _USUAL_NAME.search(phrase, 0, request.start('name')):
            group[i] = phrase
        elif not ((start and _DAY_NOTE.fullmatch(phrase)) or (stop and not stop.start())):
            # An unrelated clause or an explicit “以后” ends the scope.
            if only_request:
                return {}
            if limited:
                result.update(group)
            group, limited = {}, False
            continue
        limited = limited or bool(start or stop)
    if limited:
        result.update(group)
    return result


def name_options(parts):
    """Find candidate clauses before extracting a preference from any one of them."""
    blocked = set(limited_names(parts))
    for i, (phrase, _) in enumerate(parts):
        if ((i and _ONLY_ONCE.fullmatch(parts[i - 1][0]))
                or (i + 1 < len(parts) and _ONLY_ONCE.fullmatch(parts[i + 1][0]))):
            blocked.add(i)
        lead = _START_NAME_REQUEST.match(phrase)
        if not lead:
            continue
        if _LIMIT_AT_END.search(phrase, lead.end()):
            blocked.add(i)
        joined = phrase
        for j in range(i, min(len(parts), i + 3)):
            if j > i:
                if parts[j - 1][1] not in ('，', ',', '、'):
                    break
                joined += '，' + parts[j][0]
            if nickname_choice(joined):
                blocked.update(range(i, j + 1))
                break
    return blocked


_ADDRESS_MISTAKE = re.compile(
    r'(?:我(?:又|可|才|明明)?不是|(?:别|不要|不用|你|怎么|我?不喜欢你)(?:是不是|怎么|为什么|为啥|总是?|又|再|在|老是?){0,3}'
    r'(?:(?:把|拿)我当(?:成|作)?|认我[成为]|叫我))彩[叶葉](?!的)'
    r'|(?:^|[，,。!?！？])(?:又|是不是|怎么){0,2}把我当[成作]?彩[叶葉](?=了|啦|吗|呢|吧|啊|[。?？!！]|$)'
    r'|(?:^|[，,。!?！？])(?:你)?(?:别|不要|不用|怎么又|又|我不喜欢你(?:这样)?)(?:总是?|老是?|再){0,2}(?:把|拿)'
    r'(?:你和|你跟)?彩[叶葉]的?(?:故事|经历|回忆|事)(?:当成我的|往我身上套|套在我身上|安在我身上)')


def mistaken_listener(text):
    """Correct the addressee without adopting a name or suppressing the original character."""
    plain = delivery_objection(text)
    # A listener may actually use Iroha's name. “你叫我彩叶吧” requests
    # a nickname, whereas “你怎么又叫我彩叶” corrects a misunderstanding.
    if '叫我' in plain:
        plain = _CLAUSES.sub(lambda m: '' if NICKNAME.fullmatch(m[0].strip()) else m[0], plain)
    # Recalling her words or asking about a distinction is not itself a correction.
    plain = re.sub(r'你(?:曾经|之前|以前|刚才|上次)?(?:说过?|提到过?|也?知道|记得)我不是彩[叶葉]|'
                   r'(?:如何看待|怎么看待|怎么看|怎么理解)我不是彩[叶葉]', '', plain)
    return not any(c in plain for c in '“「『"‘') and bool(_ADDRESS_MISTAKE.search(plain))


def correction_subject(text):
    """Drop an address correction only for story lookup. Keep the actual message intact."""
    if not mistaken_listener(text):
        return text
    subject = _ADDRESS_MISTAKE.sub('', text, count=1).strip('啊呀啦嘛哦了，,。！？!? ')
    return re.sub(r'^我(?:是|只|就)?想(?:知道|问问?|了解)', '', subject).strip()


# In an unpunctuated message, require a separate, recognizable request.
# Leave descriptions like “说到这里我想起来了” and quoted words alone.
_AFTER_STOP = re.compile(
    r'(?:[讲说聊]一?[讲说聊].+|(?:你|能|可以|能不能|就|请){0,3}陪着?我(?:待|坐)?(?:一?会儿?|一下|就好)'
    r'|(?:今天|今晚|明天|明晚)(?:吃|看|听)(?:点|些)?什么|明天见|回头见|再见|晚安)[呀吧哦吗啦~～ ]*')


_NOT_READY = re.compile(r'(?:等等|等一下|等会儿?)?[，, ]*(?:这个(?:问题)?|这件事)?我(?:还|暂时)?'
                        r'(?:没想好|没想清楚)[，, ]*(?:就)?先不(?:说|聊|讲|回答|答)了(?:吧|呀)?[。.!！~～ ]*')


def defers_answer(text):
    return bool(_NOT_READY.fullmatch(text.strip()))


def _joined_stop(clause):
    stop = _END_TALK.match(clause) or _CLOSE_TOPIC.match(clause)
    if stop and stop.end() < len(clause):
        tail = clause[stop.end():].lstrip()
        if _AFTER_STOP.fullmatch(tail) or _NEXT_TOPIC.fullmatch(tail):
            return stop
    return None


def _redirect(text):
    """Resolve a change within a message and an optional break with previous turns.

    A bare newline, contrast or added condition is not a redirect. Quoted
    titles, dialogue, translation requests and examples retain their context.
    """
    if not text or any(w in text for w in VERBATIM) or '`' in text:
        return text, ''
    transition = ''
    direct = not (_REPORTED.search(text) or _OTHERS_WORDS.match(text.lstrip()) or _ABOUT_SPEECH.search(text)
                  or re.match(r'(?:如果|假设|要是)(?:对方|别人|他|她|有人|朋友|同事|同学)', text.lstrip()))
    stack = []
    start = cut = 0
    end = len(text.rstrip(_BOUNDARY + ' \t'))
    # With a preceding clause this can be the end of a game or a journey.
    # Only the stand-alone phrase is evidence of closing the conversation.
    if _SHORT_END.fullmatch(text[:end].strip()):
        return text, 'stop'
    if direct and defers_answer(text):
        # The hesitation explains the pause. Keep both parts as one request.
        return text, 'stop'
    if direct and (ask := _NEW_QUESTION.fullmatch(text.strip())):
        return ask[1], 'next'
    for i, char in enumerate(text + '\n'):
        if stack and char == stack[-1]:
            stack.pop()
        elif char in PAIRS:
            stack.append(PAIRS[char])
        elif not stack and char in _BOUNDARY:
            clause = text[start:i].lstrip()
            if _EXAMPLE.match(clause):
                # A topic change within an illustration belongs to the example.
                break
            offset = i - len(clause)
            clause = clause.rstrip()
            shift = ''
            if direct:
                if _NEXT_TOPIC.fullmatch(clause):
                    shift = 'next'
                elif (_CLOSE_TOPIC.fullmatch(clause) or _END_TALK.fullmatch(clause)) and direct_request(text):
                    shift = 'work' if _TITLE.search(clause) else 'stop'
            if shift:
                transition = shift
            inline = _INLINE.match(clause)
            stop = _joined_stop(clause) if direct and not shift else None
            if stop and direct_request(text):
                transition = 'work' if _TITLE.search(stop[0]) else 'stop'
                cut = offset + stop.end()
            elif direct and inline:
                cut = offset + inline.end()
                if _NEXT_TOPIC.fullmatch(clause[inline.end():].lstrip()) and direct_request(text):
                    transition = 'next'
            elif (direct and clause == '不对' and not text[:start].strip()
                  and (text[i + 1:].lstrip().startswith(('是', '我画的是', '我说的是'))
                       or _REPEAT_GUESS.fullmatch(text[i + 1:].lstrip())
                       or _INITIAL_CORRECTION.match(text[i + 1:].lstrip()) or pair_reversal(text))):
                # A listener correcting our guess or their own account
                # still needs the subject. A later redirect can still win.
                pass
            elif shift or (direct and _CHANGE.fullmatch(clause)):
                # A final "换个话题吧" is itself the request.
                if not (shift == 'stop' and i >= end and ends_talk(text)):
                    cut = i + 1 if i < end else start
            start = i + 1
    if cut:
        last = text[cut:].lstrip(_BOUNDARY + ' \t　')
        if last.strip():
            return last, transition
    return text, transition


# An initial name separated by a comma is often just a call for attention.
# Never remove an option the listener might be comparing or describing.
_CALLING = re.compile(r'^' + NAME + r'[ \t]*[，,][ \t]*([^\s，,。！？!?、：:][^\r\n]*)$')
_SPACED_CALL = re.compile(r'^' + NAME + r'[ \t\u3000]+([^\s，,。！？!?、：:][^\r\n]*)$')
# With no separator, require a direct speaker or listener. This is for
# chat cues only. Room controls and web searches still see the original.
_JOINED_CALL = re.compile(
    r'^' + NAME + r'((?:你|我(?!的?(?:名字|昵称|称呼)|说的是)|(?:今[天晚]|明[天晚]|这[次回把]|现在)(?=你|我|想听你)).+)$')
_NAME_ITSELF = re.compile(
    r'(?:(?:和|跟|与|或是?|还是)?(?:' + NAME + r'|辉夜|彩叶|かぐや)(?=[，,、。！？!?]|$|这[两三几]|比起来|相比)|'
    r'(?:这|那)?[两三四五]个字|这个(?:名字|称呼|词|说法|昵称|外号)|'
    r'[\u3400-\u9fffA-Za-z]{1,8}[，,、](?:这俩|这两个|哪个|选谁|二选一)|'
    r'(?:听|叫|喊|读|念)起来|这(?:两|三|几)个(?!人谁)|哪个(?:好听|名字|称呼)|你(?:更|最)?喜欢哪个(?:名字|称呼)|'
    r'那是(?:我|你)的(?:名字|称呼)|是(?:我|你)的(?:名字|称呼)|你觉得这个名字|你说这个名字|'
    r'[“「『《"][^”」』》"]{1,12}[”」』》"][、，,])')


_CLARIFY = re.compile(
    r'^(?:我(?:并|也|又|可)?没(?:有)?(?:拿|用|把|说)|不是(?:在)?(?:说|问))'
    r'[^，,。！？!?；;\s]{1,54}?(?=我(?:只是)?想(?:知道|问))')


def _after_clarification(text):
    """For topic matching keep a denied use separate from the actual question."""
    if not (text.startswith(('我', '不是')) and '想' in text):
        return text
    if QUOTED_SPEECH.search(text) or any(w in text for w in (*VERBATIM, '台词', '这句话', '什么意思', '`')):
        return text
    hidden = _TITLE.sub(lambda m: '…' * len(m[0]), text)
    split = _CLARIFY.match(hidden)
    if not split or not direct_request(text):
        return text
    return text[:split.end()] + '，' + text[split.end():]


def addressed_question(text):
    """Omit a direct address for conversational hints, keeping user content intact."""
    plain = chat_form(text)
    match = _CALLING.fullmatch(plain)
    if not match:
        match = _SPACED_CALL.fullmatch(plain) or _JOINED_CALL.fullmatch(plain)
        if not match:
            return _after_clarification(plain)
        if re.match(r'的|是|和|与|跟|还是|或者|以及|叫做|(?:' + NAME + r'|辉夜|彩叶)\s', match[1]):
            return plain
    if _NAME_ITSELF.match(match[1]):
        return plain
    return _after_clarification(match[1])


def pair_reversal(text):
    """A standalone correction, or a check of the two things just reported."""
    return _PAIR_REVERSAL.fullmatch(text.strip().rstrip('？?。.!！呀啊~～ '))


def active_request(text):
    """Use the last explicit redirect for hints only, never for command routing."""
    return _redirect(text)[0]


def topic_transition(text):
    """A direct request to move on, not a change of opinion or a quoted line."""
    return _redirect(addressed_question(text))[1]


def current_topic(history):
    """A topic break trims outgoing chat, not the transcript or session preferences."""
    for index in range(len(history) - 1, max(-1, len(history) - RECENT_MESSAGES - 1), -1):
        item = history[index]
        if item['role'] != 'user':
            continue
        if index + 1 < len(history):
            reply = history[index + 1]
            if reply.get('web_search') or reply.get('local_reference'):
                continue
        text = addressed_question(item['content'])
        tail, transition = _redirect(text)
        if transition == 'work':
            # A named opt-out applies to that work, not an unrelated exchange.
            declined = titles(text if tail == text else text[:-len(tail)])
            if not any(declined.intersection(titles(m['content'])) or any(
                    name in without_titles(m['content']).casefold() for name in declined)
                    for m in history[max(0, index - RECENT_MESSAGES):index]):
                continue
        if transition:
            return history[index:]
    return history
