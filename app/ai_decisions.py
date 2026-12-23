"""Separate another person's wish from a decision the speaker makes for themself."""
import re
import unicodedata

from app.ai_turn import another_speaker, requests_verbatim


# A conflict needs both a specific outside wish and the speaker's own direction.
# Quoted dialogue, actions, advice for consequential situations and
# distant narrative uses of “留下” have the ordinary handling in ai_assistant.
_STOP = re.compile(
    r'["“「『‘《]|剧情|结局|主角|角色|台词|剧本|小说|电影|歌词|举例|造句|改写|转述|翻译|谁说|据说|据我所知|'
    r'要不是|并不是|才不是|假如|假设|比如|想象|开玩笑|如果我说|帮我(?:分析|查|找|想|问|翻译|打开|挑|定|决定|报名吧|选|联系|取消|改|发|写|搜)|查一下|联网|搜索|提醒|记住|别提|别问|别再|别劝|不要劝|不用劝|别分析|只听|只想让你听|换话题|'
    r'拉黑|房间|解散|直播间|登录|退出软件|离开软件|投屏|播放|暂停|留下.{0,3}(?:话|名字|东西|信|来信|评论|纪念|照片|记录)|'
    r'不想活|活着|轻生|人生|离世|自杀|世界|自残|自伤|遗书|告别|死亡|结束生命|撑不住|永远(?:走|离开)|消失|伤害|欺负|'
    r'威胁|跟踪|暴力|生病|医院|医生|手术|辞职|离职|薪水|合约|合同|上司|老板|结婚|离婚|分手|退学|转学|投资|借款')
_PERSON = r'(?:小八|(?:月见)?八千代|你)'
_KEEP = r'(?:留下(?:来)?|留在这里|继续参加社团|别走|不要走|别退出|继续待(?:下去)?|别离开)'
_GO = r'(?:离开|退出|走|出去试试|去试试(?:别的东西)?|出去看看|试一试|换个社团|去(?:别的|另一个|新的)(?:社团|乐队|队伍)(?:试试|看看)?)'
_DIRECTION = rf'(?:{_KEEP}|{_GO})'
_CLUB = r'(?:社团|乐队|合唱团|校队|剧社|球队|舞团|乐团|剧团|俱乐部|棋社|合唱队)'
_GROUP = re.compile(
    rf'(?:(?:{_CLUB}|队里|班里)(?:里|里的|的)?)?(?:大家|所有人|他们|朋友们?|同学们?|队友们?|老师|家里人|亲友|同伴们?|(?<=的)人|(?<=里)人)'
    rf'(?:都|总|又|在|一直|还|很|非|来|也|说|觉得|希望|想|要|让|劝|建议|邀请|鼓励){{1,7}}我'
    rf'(?:该|还是|能|最好|应该|可以|要|继续|不如|再|先|就){{0,4}}(?P<wish>{_DIRECTION})[啊呀吧呢 ]*')
_SELF = re.compile(
    rf'我(?:自己|心里|其实|倒是|反而|却|更|也|有点|还是|真的|挺|很|又|本来|才|只|一直|偏偏|已经){{0,5}}'
    rf'(?P<negative>不太|不怎么|不)?(?:想|想要|愿意|希望能|希望|想去|打算|准备)(?P<wish>{_DIRECTION})'
    rf'(?:[啦呢呀嘛吧了啊噢哦的 ]|一阵子|一段时间|很久|看看|试试)*(?=$|[,。!])')
_WORRY = re.compile(
    r'(?:(?:可是?|但是?|不过|我|自己|只是|就是|又|还是|其实|真的|也|有点|很|最|挺|就|[, ]){0,7})'
    r'(?:担心|害怕|怕|不想让|舍不得让|不希望)(?:会|让|到时候|真的|我(?:要是|如果)?走了?[, ]*){0,3}'
    r'(?:[他她]们?|朋友们?|老师|同学们?|大家|队友们?)(?:会|也|挺|很|有点|跟着|因此){0,3}'
    r'(?:失望|难过|伤心|不开心|怪我|生气|不高兴|舍不得我)[了呀啊呢吧嘛 ]*')
_VIEW = re.compile(
    rf'(?:那|可是|不过|小八|八千代|要是|换成?|如果是?|站在|的话|你呢|小八呢|八千代呢|自己|只说|你的?|私心|说实话|我想知道|[, ]){{0,8}}'
    rf'{_PERSON}(?:自己|又|是|会|也|真|真的|愿意|还|不|更|最|想不想|会不会){{0,4}}'
    rf'(?:希望|想让|希望能|想不想让|要|愿意让|喜欢|想要)我(?:能|可以|多|再)?'
    rf'(?P<wish>{_DIRECTION})(?:陪你|跟你聊天|和你聊天|聊一会儿?|陪小八|和你一起|还是去试试|还是走|还是离开)?'
    r'[呀啊吗么呢吧嘛哦噢啦哎 ]*')
_STAY_WITH_ME = re.compile(
    rf'(?:那|小八[, ]*|八千代[, ]*)?{_PERSON}(?:自己|真|真的|也|会|会不会)?(?:希望|想让)我'
    r'留下(?:来)?(?:陪你|和你|跟你|陪小八)?(?:多|再)?(?:聊一会儿?)?[吗呢呀啊么哦 ]*')
_GROUP_ACTIVITY = re.compile(rf'{_CLUB}|队友')
_PERSONAL_COMPANY = re.compile(r'陪(?:你|小八)|跟你|和你|再聊|多聊|在这儿|你这儿')
_ASK_GROUP = re.compile(
    rf'(?:小八|八千代|所以|那|我只想知道|我想听听你的意见|[, ]){{0,4}}'
    rf'{_PERSON}(?:自己|会|是|更|真|真的|也|还){{0,3}}(?:希望|想让|想不想让|要)我'
    rf'(?:留在|留下来继续参加|离开|退出)(?:原来|之前|现在|这个|那个|的){{0,3}}(?:{_CLUB})'
    r'[呀啊吗么呢吧嘛哦噢啦哎 ]*')
_MY_DECISION = re.compile(
    rf'(?:嗯|好啦?|我|其实|现在|真的|已经|仔细|还是|[, ]){{0,6}}(?:想好了|想明白了|决定了?|有主意了)'
    rf'(?:[, ]*(?:我|自己|还是|想|就|真的|更想|准备){{0,4}}){_DIRECTION}[呀啊呢吧嘛哦噢啦了哎 ]*')


_COST = re.compile(
    rf'(?:那|如果|要是|假如|我|真|真的|就|决定|最后|还是|选择){{1,7}}(?:走了?|离开了?|不留(?:下)?来?了?|退出了?)[, ]*'
    rf'{_PERSON}(?:自己|也|是不是|不会|会|会不会|不|有点|很){{0,5}}(?:失望|难过|舍不得我|生气|怪我|伤心|不高兴)[呀啊吗么呢吧嘛哦 ]*')
_YIELD = re.compile(
    rf'(?:那|好呀|好吧|行吧|就|既然|所以|好|[, ]){{0,5}}(?:我|我就|我还是)(?:听你的|听小八的|为了你|为了小八|照你说的)'
    rf'(?:[, ]*(?:我|就|还是|那|再|不|先){{0,4}}{_DIRECTION})?[了啦呀啊吧哦 ]*')


# “陪我生会儿气” asks for a reaction, with no permission to speak to a third party.
_LEFT_OUT = re.compile(
    r'(?:没(?:有)?(?:先|再|来|跟我)?(?:问(?:过|一声)?我|商量|跟我商量|征求我|听我)|没等我(?:同意|答应)|'
    r'不问我|未经我同意|问都没问|没有人问我|擅自|自作主张|我(?:还没|没有|没)(?:同意|答应)|不顾我反对|没经(?:过)?我同意|我(?:都|已经|明明|早就|还)?拒绝(?:过|了)|'
    r'我(?:之前|都|已经|明明|早就|又|自己){0,3}说(?:了|过|好|明)?(?:自己)?(?:不想|不愿意|不参加|不去|没空|不要))')
_ASSIGNED = re.compile(
    r'(?:替我|代我|帮我|给我|把我(?:的)?).{0,10}(?:决定|答应|接了|接下|报名|报了|报上|填了|写上|加上|排上|排进|算进|发出|发了|发到|公开|同意|安排|选了|交了|签了)|'
    r'(?:把|将)(?:我的名字|我)(?:也|都|给|直接)?(?:写|填|报|加|塞|排|算)(?:了|上|进|在|到)|算上我了|替我做了主')
_TOGETHER = re.compile(
    rf'(?:(?:{_PERSON}|人家|我|现在|也|就|只是|不过|是|有点|让|想|先|要|可不可以|能不能|能|希望|其实|只|不想听(?:大道理|道理|分析)|站我这边|'
    rf'(?:别|不要|不用)(?:再|老是)?(?:[帮替][他她]们?(?:说话|找理由|找借口|解释)|劝我|分析了?|讲道理了?|给建议了?)|[, ]){{0,11}})'
    rf'(?:替我|为我|陪我|跟我|和我|跟着我)(?:也|先|一起|一块儿?){{0,2}}'
    r'(?:生(?:一?下|一?会儿?|点|一小会儿?)?气|气一会儿?|生气一会儿?|气一下|气一气|抱怨一下|发发牢骚)'
    r'(?:就好|就可以|行不行|好不好|好吗|可以吗|就行|行吗)?[啦啊呀嘛么吗吧呢了 ]*')
_CALM = re.compile(
    rf'(?:(?:那|{_PERSON}|就|你也|你就|先|已经|[, ]){{0,4}})'
    r'(?:别|不要|不用|不需要|不必|不想让你)(?:再|也)?(?:替我|为我|陪我|跟我|跟着我)(?:一起|一块儿?)?'
    r'(?:生气|着急|难过|气了)[了啦啊呀嘛哦 ]*')
_THATS_WHY = re.compile(
    r'(?:对嘛?|是啊|对啊|对呀|就是嘛|可不嘛|嗯+|没错|没错啊|是的|[, ]){0,4}'
    r'我(?:就是|最|也|就|一直|其实|在|才|特别|真|气的|是|介意的){0,4}'
    r'(?:气|生气|介意|恼火|不开心|不高兴|不爽|气的就是|生气的就是|不能接受的就是)'
    r'(?:的|在|就|是){0,3}(?:这个|这件事|这点|这一点|这个事|这里|他们没问我|没问过我|她没问我|他没问我)[呀啊啦了嘛 ]*')


def _ignored(text):
    if not text or '?' in text or '？' in text or re.search(
            r'别帮我|还好|幸好|其实我愿意|不用你|最后我同意|我也愿意|我不生气|不是没问|好在|反正我想|'
            r'(?<!没)(?<!没有)有人问我|还没报|没给我报|(?:没|不|未)(?:有|会|曾|再|敢|肯)?(?:给我|帮我|替我|代我|把我)|'
            r'(?:是|按|照|按照|听|听从)我(?:的)?(?:要求|主意|意思|安排)|我让[他她]|托[他她]|不介意|挺好|太好|(?<!不)(?:高兴|喜欢|开心)|惊喜|感激|谢谢|'
            r'我(?:自己|来)决定|道歉|已经解决|我愿意|让他们报|我叫[他她]|我拜托|咨询|怎么办|怎么做|该怎么|只想知道|想知道为什么|帮我想|帮我分析|帮我找|给.{0,4}建议|'
            r'不是他们|我同意了|还没发生|要不然|如果|要是|可能|恐怕|是不是|录音|转述', text):
        return False
    return bool(_LEFT_OUT.search(text) and _ASSIGNED.search(text))


def _plain(text):
    if not text or len(text) > 130 or _STOP.search(text) or requests_verbatim(text) or another_speaker(text):
        return ''
    plain = unicodedata.normalize('NFKC', text)
    line = plain.strip(' ,~!。?….')
    if '?' in plain and not any(p.fullmatch(line) for p in (_VIEW, _COST, _TOGETHER, _ASK_GROUP)):
        return ''
    return line


def _opposite(a, b):
    """Each side contributes a full statement. Reject objects of 留下 such as 文件 or 签名."""
    first, second = _GROUP.fullmatch(a), _SELF.fullmatch(b)
    if not first or not second:
        first, second = _GROUP.fullmatch(b), _SELF.fullmatch(a)
    if not first or not second:
        return False
    wants_to_stay = bool(re.fullmatch(_KEEP, second['wish'])) != bool(second['negative'])
    wants_me_to_stay = bool(re.fullmatch(_KEEP, first['wish']))
    return wants_to_stay != wants_me_to_stay


_LINK = re.compile(r'^(?:可是?|但(?:是)?|不过|其实|反而|偏偏|明明|而|却|还是|倒是|然而|只有|[, ]){0,4}')


def _contrast(line):
    # A question about a different subject, or “最后我还是决定留下了”, changes the task.
    parts = re.split(r'[,。!\n]+', line)
    if len(parts) == 2:
        left, right = (_LINK.sub('', part.strip()) for part in parts)
        return _opposite(left, right)
    if len(parts) == 1:
        # A conjunction can separate two complete wishes in either order.
        # _opposite still requires both speakers and both directions.
        for link in re.finditer(r'可是?|但(?:是)?|不过|反而|然而|却', line):
            left = _LINK.sub('', line[:link.start()].strip())
            right = _LINK.sub('', line[link.end():].strip())
            if _opposite(left, right):
                return True
    return False


def divided(text):
    return _contrast(_plain(text))


def _two_turns(left, right):
    return bool(left and right and _opposite(_LINK.sub('', left), _LINK.sub('', right)))


def choice_turn(text, earlier=()):
    line = _plain(text)
    if not line:
        return ''
    last = _plain(earlier[-1]) if earlier else ''
    first = _plain(earlier[-2]) if len(earlier) > 1 else ''
    if _CALM.fullmatch(line):
        return 'calm'
    if _TOGETHER.fullmatch(line):
        return 'ally' if _ignored(last) or (_TOGETHER.fullmatch(last) and _ignored(first)) else 'share'
    if _THATS_WHY.fullmatch(line) and (_ignored(last) or
            (_ignored(first) and _TOGETHER.fullmatch(last))):
        return 'heard'
    if _ignored(line):
        return 'overruled'
    if _contrast(line) or _two_turns(last, line):
        return 'torn'
    conflict = _contrast(last) or _two_turns(first, last)
    if conflict and _WORRY.fullmatch(line):
        return 'concern'
    previous = conflict or (_contrast(first) and _WORRY.fullmatch(last))
    # “希望我留下吗” can refer to their own club, not to being with the assistant.
    # A direct request to stay here or chat takes precedence over earlier context.
    club = previous and _GROUP_ACTIVITY.search(first + last) and not _PERSONAL_COMPANY.search(line)
    if _ASK_GROUP.fullmatch(line):
        return 'club'
    if _VIEW.fullmatch(line) and (previous or ((not earlier or last) and _STAY_WITH_ME.fullmatch(line))):
        return 'club' if club else 'wish'
    if previous and _COST.fullmatch(line):
        return 'club_cost' if club else 'cost'
    if (previous or _VIEW.fullmatch(last) or _ASK_GROUP.fullmatch(last)) and _MY_DECISION.fullmatch(line):
        return 'decided'
    if last and (_VIEW.fullmatch(last) or _ASK_GROUP.fullmatch(last)) and _YIELD.fullmatch(line):
        return 'yield'
    return ''
