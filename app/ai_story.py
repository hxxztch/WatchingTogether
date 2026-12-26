"""Narrow down a character name to a particular moment in the novel."""
import re

from app.ai_calls import NAME
from app.ai_taste import REMEMBER_NAMES
from app.ai_turn import QUOTED_SPEECH, another_speaker, titles, without_titles

# A common detail (e.g. a birthday or a hand) is insufficient on its own.
# The first group names a person or occasion. The second identifies a detail.
_PAIR = ('彩叶', '彩葉', '辉夜', '輝夜')
_LAB = _PAIR + ('研究所', '试作一号机', '义体', '启动实验')
_NAMING = ('名字', '取名', '起名', '命名', '谁取的', '谁起的')
_PAST_NICKNAME = re.compile(
    r'你(?:小时候|当时|以前|当年|刚来地球时)?给彩[叶葉](?:起|取)(?:了|过|的)?(?:个|一个|什么|那个)?(?:外号|绰号)')
_FIRST_EXPERIMENT = re.compile(
    r'(?:能不能|可以|能)?(?:给我|跟我)?(?:讲讲|说说|聊聊)(?:你们?的?)?第一次启动实验(?:的事|的故事)?[吧吗呀？?。！! ]*')
_STAGE_NERVES = re.compile(
    r'(?:那|你呢|[，,？? ]){0,4}(?:你(?:自己|也|会|有过|有没有|有没有过|真的|在){0,5}'
    r'(?:(?:登台|上台|演出)前(?:也|会|有点|觉得){0,3}(?:紧张|怯场)|怯场)|'
    r'(?:登台|上台|演出)前[，, ]*你(?:自己|也|会|有没有|有过|觉得|有点){0,4}(?:紧张|怯场))'
    r'(?:过|的时候|过的时候)?(?:吗|么|嘛)?')
_STAGE_TURN = r'(?:那|所以|[，, ]){0,3}(?:你(?:当时|那时|那时候|后来)?|(?:当时|那时|那时候|后来)你?)?'
_STAGE_TOLD = re.compile(
    _STAGE_TURN + r'(?:是)?'
    r'(?:(?:跟|和|对)谁(?:说|讲)(?:了|过|的|过的)?|告诉(?:了|过)?谁(?:了|的)?)')
_STAGE_WORRY = re.compile(
    _STAGE_TURN + r'(?:为什么(?:会)?(?:紧张|怕)|(?:是|最|在|到底){0,3}担心什么)')
_SHORE_TELL = re.compile(
    r'(?:(?:能不能|能|可以)?(?:给我|跟我)?(?:说说|讲讲|聊聊)|我想听你?(?:说说|讲讲|聊聊)?)'
    r'(?:你在|在)?海边(?:碰见的|遇到的|见到的|认识的|的)?那(?:个|位)?(?:小?孩子|小朋友)(?:的事|的故事)?')
_SHORE_ASK = re.compile(
    r'(?:所以|那|当时|后来|可是|到底|[，, ]){0,3}(?:'
    r'(?:你们(?:俩)?|你(?:和|跟)他)(?:那时(?:候)?|当时)?(?:能|可以|怎么|是怎么|会)(?:说话|聊天|交流|沟通)(?:吗|的)?|'
    r'(?:是?谁|你|他|那孩子)(?:才是|当时|那时(?:候)?|能|是)?'
    r'(?:听不懂|听得懂|说不出话|不能说话|发不出声音)(?:他|对方|那孩子)?(?:的话)?(?:的|吗|来)?)')
_NICKNAME_ASK = re.compile(
    r'(?:小时候|当时|以前|当年)?你(?:小时候|当时|以前|当年)?给彩[叶葉](?:起|取)(?:过|了|的)?'
    r'(?:什么|哪个|怎样的)(?:外号|绰号)')
_NAME_ASK = re.compile(
    r'(?:反过来呢?[，, ]*)?(?:那|所以)?[辉輝]夜(?:这个|这|那)?名字(?:是)?谁(?:给你|替你|帮你)?(?:取|起|想)的')
_MIXED_NAMES = re.compile(
    rf'(?:{NAME}[，, ]+)?(?:(?:这|那)(?:两个|俩)(?:名字|称呼)?[，, ]*)?我(?:总是?|老是?|有点|又|容易|还是)?'
    r'(?:分不清|搞混|弄混|记反|弄反|搞反)(?:这两个|了)?')
_AFTER_SINGING = re.compile(
    r'(?:说起来|那|所以|后来|[，, ]){0,3}彩[叶葉](?:把|将)(?:那首歌|这首歌|歌)唱给你听?'
    r'了?(?:以后|之后|然后)(?:怎么样了|发生了什么|你怎么了|你做了什么)?')
_FOREIGN_SONG = re.compile(r'朋友|同学|同桌|同事|翻唱|假如|如果|同名|我(?:自己)?(?:也|刚|刚刚|刚才)?[写做编唱]|我的歌|另一首|别的歌')
_NEXT_BEAT = ('后来', '然后', '再后来', '接下来')


def _which_song(before):
    for turn in before[-2:]:
        if (('歌' in turn and _FOREIGN_SONG.search(turn))
                or (titles(turn) - REMEMBER_NAMES and re.search(r'歌|唱|听|曲', turn))):
            return 'unclear_song'
    return 'remember_story'


def close_story_question(message, previous):
    """Short questions with an unambiguous listener-supplied subject only."""
    def plain(text):
        return text.strip().rstrip('呢啊呀啦吧。!?！？~～ ')

    q = plain(message)
    if not q or len(q) > 80:
        return ''
    recent = [plain(text) for text in previous[-2:]]
    if _STAGE_NERVES.fullmatch(q):
        return 'stage_nerves'
    # A question about her own stage fright establishes this memory.
    # A listener who has simply mentioned their first show does not.
    if _STAGE_TOLD.fullmatch(q) or _STAGE_WORRY.fullmatch(q):
        if len(recent) == 2 and (_STAGE_WORRY.fullmatch(recent[-1]) or _STAGE_TOLD.fullmatch(recent[-1])):
            recent.pop()
        if recent and _STAGE_NERVES.fullmatch(recent[-1]):
            return 'stage_listener' if _STAGE_TOLD.fullmatch(q) else 'stage_worry'
    if _SHORE_TELL.fullmatch(q):
        return 'shore_child'
    if _SHORE_ASK.fullmatch(q):
        for turn in reversed(recent):
            if _SHORE_TELL.fullmatch(turn):
                return 'shore_child'
            if re.search(r'我(?:的)?(?:朋友|同学|同桌|同事|家人).{0,10}(?:遇到|认识|碰到).{0,6}孩子', turn):
                return 'unclear_speaker'
            if not _SHORE_ASK.fullmatch(turn):
                break
    if _NICKNAME_ASK.fullmatch(q):
        return 'old_nickname'
    if _NAME_ASK.fullmatch(q):
        return 'cafe_name'
    if _MIXED_NAMES.fullmatch(q) and len(recent) == 2 and (
            (_NICKNAME_ASK.fullmatch(recent[0]) and _NAME_ASK.fullmatch(recent[1]))
            or (_NAME_ASK.fullmatch(recent[0]) and _NICKNAME_ASK.fullmatch(recent[1]))):
        return 'naming_pair'
    if _AFTER_SINGING.fullmatch(q):
        return _which_song(previous)
    if q in _NEXT_BEAT:
        for offset, turn in enumerate(reversed(recent), 1):
            if _AFTER_SINGING.fullmatch(turn):
                return _which_song(previous[:-offset])
            if turn not in _NEXT_BEAT:
                break
    return ''


_MOMENTS = (
    ('cafe_name', ('辉夜', '輝夜'), _NAMING + ('咖啡馆', '咖啡店', '三层', '表妹')),
    ('cafe_name', ('你小时候', '你小时候的', '你当初', '你最早', '你原来'), _NAMING),
    ('cafe_name', ('彩叶', '彩葉', '芦花', '松饼'), ('取名', '起名', '第一份礼物', '咖啡馆', '咖啡店',
                                                   '三层', '最上面', '偷吃', '抢了', '抢走')),
    ('plaza_name', ('八千代',), ('八千代这个名字', '八千代的名字', '八千代这名字', '谁给八千代取',
                                 '谁给八千代起', '为什么叫八千代', '为什么叫月见八千代')),
    ('plaza_name', ('月读', '虚拟广场'), _NAMING),
    ('plaza_name', ('成为八千代', '变成八千代', '就是八千代', '自己是八千代', '自己会是八千代'),
     ('发现', '意识到', '知道', '明白', '想到', '想起', '时候', '当初', '讲讲')),
    ('old_nickname', _PAIR + ('你叫她', '你喊她', '你把她', '你管她', '竹取物语'), ('老爷爷', '老翁')),
    ('friendship_signal', _PAIR + ('你们俩', '你们两个'), ('暗号', '手势', '狐狸之吻', '剪刀手')),
    ('friendship_signal', ('辉夜', '輝夜', '彩p', '布偶装'), ('初次登台', '初次舞台', '第一次上台',
                                                           '第一次登台', '第一次演唱会', '第一场演唱会')),
    ('time_accident', ('时间回溯', '回地球', '回到地球', '陨石', '飞船', '时间旅行', '时间航行', '八千年前'),
     ('谁', '算法', '容错', '怎么', '故障', '事故', '撞', '搞砸', '出错', '失败', '没了身体', '造船')),
    ('time_accident', ('你', '辉夜', '公主', '那次', '八千代'), ('撞上陨石', '撞到陨石', '那次陨石', '回溯装置', '造的船', '复制体')),
    ('hands_reunited', _PAIR + ('重逢', '互相喜欢', '唱着歌'), ('握住', '牵手', '手心', '碰到她',
                         '碰到你', '碰到彩叶', '触碰', '体温', '温暖', '流泪', '哭了', '哭出来', '落泪')),
    ('first_start', _LAB + ('十年后', '等了十年', '八千年', '实验室', '八千代'),
     ('启动', '试作', '一号机', '实验室', '所长', '义体', '等了十年', '一眨眼', '十年后', '新身体')),
    ('first_birthday', ('辉夜', '輝夜', '义体', '试作一号机'), ('生日',)),
    ('first_birthday', _LAB + ('十年后',), ('第一个生日', '门铃', '出资人', '大家都来了', '谁来了',
                          '哪些人', '邀请谁', '邀请了谁', '洗杯子', '咖啡杯', '洗洁精', '哼歌')),
)
MOMENT_IDS = frozenset(topic for topic, _, _ in _MOMENTS) | {'lab_teasing'}
REGRET_SCENES = frozenset(('time_accident', 'emotional_reveal'))
REUNION_SCENES = frozenset(('emotional_reveal', 'reunion_care', 'hands_reunited'))
IROHA_SCENES = frozenset(('taking_care', 'offered_to_forget'))
STORY_SCENES = MOMENT_IDS | REUNION_SCENES | IROHA_SCENES | {'moon_curiosity'}
_FLIGHT = ('陨石', '飞船', '回溯', '撞上', '回程', '返航', '事故', '算法', '独白', '心里想', '内心', '刚醒来')
_FACE_TO_FACE = ('重逢', '再见到彩', '再见到她', '又见到', '又见面', '身份揭晓', '公寓', '对彩', '跟彩', '向彩',
                 '对她', '向她', '当面', '道歉', '抱歉', '老太婆', 'happy end', '快乐的结局', '没能兑现')
_REGRET = ('道歉', '自责', '后悔', '遗憾', '发抖', '颤抖', '手抖', '在抖', '没兑现', '没能兑现', '老太婆', 'happy end')
_OTHER_TIME = re.compile(r'^(?:那|还有|说说|讲讲|再|[，, ])*另外?一?(?:次|处|回|段)'
                         r'(?:是|呢|呀|吗|什么|时候|怎么说的|的|原话|原句|原文|[?？。 ]|在哪里?)*$')
_MISHAP_NOW = re.compile(r'我(?!想听|想知道|想问|想核对|说的是|讲讲|说说)[^，,。！？!?你她彩]{0,12}(?:搞砸|听累|累坏|重逢|道歉|发抖|哭|流泪)|'
                          r'你(?:把|又把|刚|又|总是?|每次)|咱们|我们|我的|我和|朋友|同学|同事|工作|考试|项目|游戏|房间')
_REACTION = re.compile(r'(?:她|彩[叶葉])(?:当时|听(?:完|了)(?:以后|之后)?|到底|又|后来|是|当场|接着|都|有)*'
                       r'(?:怎么(?:回|说|答)|说了|什么反应|的反应|想听|要听|还要听|让你讲|让你说|的原话|的原句)'
                       r'|(?:全部|全都|都)说给她听|全部说给|全都要听|全部都要听|不会睡|怎么这么吃惊')
_HER_ANSWER = re.compile(r'你(?:后来|接着|当时|又|是|怎么)*(?:回答她|回她|回了什么|回什么|怎么回答)')
_CARE = ('她醒', '彩叶醒', '听累', '身体受得了', '担心她', '她没事', '病倒', '累坏', '累壞', '承受回忆', '承受回憶', '听完回忆')
_STORY_CONTEXT = ('彩叶', '彩葉', '辉夜', '輝夜', '八千年', 'fushi', '公寓里', '她的身体', '重逢那次')


def reunion_reaction(text):
    return bool(_REACTION.search(text))


def after_reaction(text):
    return bool(_HER_ANSWER.search(text))


def reunion_topics(text, previous, last_question):
    """Resolve the two uses of the same expression by occasion, not by keyword alone."""
    prior = previous & REGRET_SCENES
    plain = QUOTED_SPEECH.sub('', without_titles(text))
    if any(w in plain for w in ('别提', '不聊', '换个', '我说过', '我也说', '我最近', '这部电影', '那部片', '选片')):
        return set()
    if len(prior) == 1 and '搞砸' in last_question and _OTHER_TIME.fullmatch(plain):
        return REGRET_SCENES - prior
    flight = any(w in text for w in _FLIGHT)
    face = any(w in text for w in _FACE_TO_FACE)
    if prior and '我说的是' in plain and (flight or face):
        return {'time_accident' if flight else 'emotional_reveal'}
    if _MISHAP_NOW.search(plain):
        return set()
    if '搞砸' in text:
        if any(w in text for w in ('两次', '两处', '分别', '几次', '几处')) or (flight and '重逢' in text):
            return REGRET_SCENES
        if flight or face:
            return {'time_accident' if flight else 'emotional_reveal'}
        if prior:
            return prior
        return REGRET_SCENES if any(w in text for w in (
            '八千代', '辉夜', '小说', '你说', '你会说', '你为什么', '说自己', '原句', '原话', '原文')) else set()
    named = any(w in text for w in _STORY_CONTEXT)
    # Exhaustion, regret or a reunion on the listener's own day shouldn't
    # import the events of the apartment. Look for a person or a specific memory.
    linked = bool(previous & REUNION_SCENES and '她' in text)
    memory = '回忆' in text or '回憶' in text
    if (named or linked or (memory and '我' not in text)) and (
            any(w in text for w in _CARE) or (memory and '心疼' in text)
            or re.search(r'(?:进入|看到|看了|经历).{0,6}(?:回忆|记忆)', text)):
        return {'reunion_care'}
    if previous & REUNION_SCENES and any(w in text for w in (
            '才哭', '真哭', '哭了', '流泪', '牵手', '握住', '握手', '手心', '碰到她')) and '握手会' not in text:
        return {'hands_reunited'}
    if ((named or face or 'emotional_reveal' in previous) and any(w in text for w in _REGRET)
            or (face or 'emotional_reveal' in previous or '八千年' in text) and reunion_reaction(text)):
        return {'emotional_reveal'}
    if ('重逢' in text and (named or '你们' in text or '和她' in text or '跟她' in text)
            and not any(w in text for w in ('演唱会', '观众席', '台下', 'remember', '哭', '握住', '牵手'))):
        return {'emotional_reveal'}
    if 'emotional_reveal' in previous and (any(w in text for w in ('什么约定', '约好', '答应', '什么承诺'))
                                          or after_reaction(text)):
        return {'emotional_reveal'}
    return set()


_NICKNAME_LATER = ('十年后', '后来还', '实验室', '所长', '装的', '装忘', '真忘', '真的忘', '假装', '装糊涂', '还记得吗')

_EARLY_HOME = re.compile(
    r'(?:你(?!们)|八千代|[辉輝]夜)(?:当时|当初|以前|原来|小时候|还|最初|那时|最早|为什么|怎么|为啥|想|要|会|[，, ]){0,5}'
    r'(?:在月(?:亮上|球上?)|离开月(?:亮|球)|(?:刚刚?|第一次|头一回)?(?:来到?|到|去)地球)')
_EARLY_INTEREST = re.compile(
    r'开心|快乐|高兴|无聊|孤单|寂寞|自由|新鲜|有意思|好玩|喜欢|好奇|向往|有趣|陪你|一起玩|模仿游戏|'
    r'为什么|为啥|怎么样|什么感觉|怎么想|觉得|过得|想来|想去|什么样|在做什么|做些什么')
_ORIGIN_FOLLOWUP = re.compile(
    r'(?:那|所以|你|那时(?:候)?|当时|后来|真的|还|有没|就|也|[，, ]){0,6}'
    r'(?:有(?:没有)?人陪你(?:玩)?|没人陪你(?:玩)?|谁陪你(?:玩)?|为什么想来|无聊|孤单|开心|寂寞|自由)'
    r'(?:呢|呀|啊|吗|么|的|吧|[？?。！! ])*')
_FREE_ON_EARTH = re.compile(
    r'(?:那|所以|可|真的|后来|到了地球|来(?:了|到地球)以后|你|觉得|发现|[，, ]){0,6}'
    r'(?:大家|人类|地球上?的?人|这里的人)?(?:都|真|真的|那么|很|有|就|是|还|更|这么){0,5}'
    r'自由(?:了|吗|么|呢|呀|啊|的|吧|[？?。！! ])+')
_OTHER_VOYAGE = re.compile(r'假如|假设|如果|要是|别(?:再)?[提聊讲说]|不聊|不想听|不想聊|电影|宇航员|航天员|'
                            r'火星|空间站|宇宙飞船模型|我朋友|我的朋友|我同学|我同事')
_WANT_BACK = re.compile(
    r'(?:你(?!们)|[辉輝]夜|八千代)(?:在月球上?|在月亮上|从月球|后来|当时|那时(?:候)?|到底|决定|突然|马上|'
    r'为什么|为啥|怎么|想起|是|又|还|就|才|会|这么|那么|想要?|非要|要|再|急着|[，, ]){0,9}回(?:到)?地球')
_RESTORED = re.compile(
    r'(?:想起(?:来|了)?|记起了?|恢复了?|找回了?)(?:在|关于|那些|所有|原来|以前|在那时){0,3}地球'
    r'|地球上?的(?:所有|那些|全部)?(?:记忆|事情?).{0,8}(?:想起|记起|找回|恢复)')
_IROHA_SINGING = re.compile(r'听(?:见|到)了?(?:彩[叶葉]|她)(?:的|唱的?|唱起的?|唱给你的|那首){0,3}歌')
_RETURN_SONG = re.compile(
    r'(?:那|所以|[，, ]){0,3}(?:你还记得)?(?:彩[叶葉]|她|你|当时|那时(?:候)?|唱的|听到的|听见的|给你唱的){0,5}'
    r'(?:[那这]首歌|歌)(?:的名字|叫什么(?:名字)?|叫啥|是哪一?首|是什么歌)'
    r'|(?:那|所以)?(?:她|彩[叶葉])(?:当时|那时(?:候)?)?(?:唱的|给你唱的)是(?:什么歌|哪一?首歌?)')
_HOW_BACK = re.compile(
    r'(?:那|所以|你|后来|当时|又|是|从月球|从月亮上|[，, ]){0,7}(?:怎么|怎样|如何)(?:才|又|能)?'
    r'回(?:去|来|到地球|地球)(?:的|了|呢|呀|啊|[？?。 ])*')


def unrelated_voyage(text):
    """A conversational prefix like 那你后来 can also introduce a different trip."""
    return bool(_OTHER_VOYAGE.search(text) and any(w in text for w in (
        '地球', '月球', '月亮', '飞船', '回程', '返航', '陨石', '回溯装置')))


def return_motive(text):
    """The song brought her memories back, before anything went wrong with the ship."""
    plain = QUOTED_SPEECH.sub('', without_titles(text))
    if _OTHER_VOYAGE.search(plain) or any(w in plain for w in _FLIGHT + ('造船', '造的船', '复制体', '搞砸')):
        return False
    intent = _WANT_BACK.search(plain)
    if intent and ('想' in intent.group() or any(w in plain for w in ('为什么', '为啥', '决定', '急着', '理由', '原因'))):
        return True
    if _RESTORED.search(plain) and re.search(r'你(?!们)|[辉輝]夜|八千代', plain):
        return True
    return bool(_IROHA_SINGING.search(plain) and '你' in plain and any(
        w in plain for w in ('月球', '月亮上', '回地球', '回到地球', '手镯', '分别后')))


def before_departure(text):
    return return_motive(text) and not any(w in text for w in (
        '完整', '详细', '时间线', '后来发生', '还有后来', '后来的事'))


def return_song(text):
    """Only resolve an unnamed song once a return journey is established."""
    return bool(_RETURN_SONG.fullmatch(text.strip('了吗呢啊呀？?。！! ')))


def journey_followup(text):
    return return_song(text) or bool(_HOW_BACK.fullmatch(text))


def origin_memory(text):
    """Her first interest in Earth, distinct from the return voyage and real astronomy."""
    plain = QUOTED_SPEECH.sub('', without_titles(text))
    if _OTHER_VOYAGE.search(plain) or _IROHA_SINGING.search(plain) or any(w in plain for w in (
                                '飞船', '陨石', '返航', '回地球', '回到地球', '八千年', '8000年', '听到歌',
                                '距离', '引力', '重力', '温度', '大气', '表面', '环形山')):
        return False
    if re.fullmatch(r'(?:月(?:亮|球)上(?:的)?)?模仿游戏[呢呀啊？?。 ]*', plain):
        return True
    return bool(_EARLY_HOME.search(plain) and _EARLY_INTEREST.search(plain))


def origin_followup(text):
    return bool(_ORIGIN_FOLLOWUP.fullmatch(text) or _FREE_ON_EARTH.fullmatch(text))


_THE_TWO = re.compile(
    r'(?:你(?!们)|[辉輝]夜|八千代)(?:以前|小时候|当时|那时候|那时|曾经|有没有|也|还|会|有|没|跟|和|让|惹过?|把|害){1,6}彩[叶葉]'
    r'|彩[叶葉](?:以前|当时|也|还|会|有没有|生过|生了|生|跟|和|对|跟着|被){1,5}(?:你|[辉輝]夜|八千代)')
_FRICTION = re.compile(r'吵(?:过|了|过几次|过一回)?架|吵起来|拌过?嘴|闹过?别扭|闹矛盾|意见不合|有过分歧|'
                       r'生(?:过|了)?你?的?气|惹.{0,4}生气|说(?:得|过|了)?重话|话说重')
_CARE_DETAIL = re.compile(r'照顾彩[叶葉]|彩[叶葉](?:发烧|生病|病倒)|煮了?粥|说重了|说了?重话|加了两个蛋')
_MISSPOKE = re.compile(r'(?:那|所以)?你(?:自己|以前|也|有时|偶尔){0,2}(?:会不会|有没有|有过|会|有)?(?:也|有|过){0,2}'
                       r'(?:说错过?话|说过?重话|(?:把)?话说重了?)(?:的时候|的经历|的事)?'
                       r'(?:吗|呢|啊|呀)?[。！？?.! ]*')
_LATER_APOLOGY = re.compile(
    r'(?:那|所以)?(?:你|后来|当时|当场|就|才|有没有){0,4}(?:(?:是)?(?P<reason>为什么)|(?:是)?什么时候)?'
    r'(?:(?:跟|向)(?:她|彩叶))?道(?:过|了)?歉(?:了|的)?(?:吗|呢|呀)?[。！？?.! ]*')
_FORGET = re.compile(r'(?:让|帮|叫|劝)(?:彩[叶葉]|她)(?:可以|能|把这件事|把你|都)?忘(?:记|掉)?')
_IROHA_DETAIL = re.compile(
    r'(?:那|所以|后来|就|是|又|你们?|她|彩[叶葉]|当时|那时(?:候)?|当场|真的|已经|有没|有|没|也|还|才|跟她|向她|[，, ]){0,7}'
    r'(?:(?P<care>道(?:过|了)?歉|什么时候道歉|为什么道歉|加了几[个颗]蛋|为什么(?:要)?(?:放|加)两个蛋|煮了什么粥|'
    r'怎么照顾她|说了什么重话|说什么了|和好了?)|(?P<later>又?惹她生气|重逢(?:的)?时候|重逢那次|真的忘了|'
    r'(?:为什么|怎么|为啥)?(?:要|想|会)?让她忘(?:记|掉)?(?:一切|你)?)'
    r'|(?P<shared>什么反应|怎么(?:回|答|说)的?|生气了?|为什么生气|为什么这么做|为什么这么说|怎么办|怎么做的))'
    r'(?:了|过|呢|呀|啊|吗|么|的|吧|[？?。！! ])*')


def asks_about_mistake(text):
    # A correction such as "你把话说重了" concerns this exchange, not her past.
    return (any(word in text for word in ('会不会', '有没有', '吗', '？', '?'))
            and bool(_MISSPOKE.fullmatch(text.strip())))


def mistake_guidance(question, previous):
    if asks_about_mistake(question):
        return '你也有过自己说重话的时候。用“我也有”开头，提一下彩叶病了你着急的那次。只答一句，十五个字。'
    if not (previous and (follow := _LATER_APOLOGY.fullmatch(question.strip()))
            and asks_about_mistake(previous[-1])):
        return ''
    if follow['reason']:
        return '他问你道歉的原因。你说话太重了。用“因为”开头，只讲这一个原因。'
    return '只讲你自己道歉的时间。到看花火时才道歉。用“后来”开头，简短一句，不补原话。'


def iroha_followup(text):
    return _IROHA_DETAIL.fullmatch(text)


def iroha_scene(text, previous=frozenset()):
    """A disagreement while living together and a later misunderstanding have distinct outcomes."""
    if asks_about_mistake(text):
        return 'taking_care'
    plain = QUOTED_SPEECH.sub('', without_titles(text))
    if any(w in plain for w in ('如果', '假设', '要是', '比如说', '别提', '别聊', '不想听', '我妈', '我家',
                                '我跟她', '我和她', '跟妈妈吵', '和妈妈吵', '跟她妈吵', '和她妈吵')):
        return ''
    earlier = previous & IROHA_SCENES
    follow = iroha_followup(plain) if len(earlier) == 1 else None
    if follow:
        if follow['shared']:
            return next(iter(earlier))
        if follow['later']:
            if '重逢' in plain or '惹她' in plain or '让她忘' in plain or 'offered_to_forget' in earlier:
                return 'offered_to_forget'
        elif 'taking_care' in earlier:
            return 'taking_care'
    named = '彩叶' in plain or '彩葉' in plain
    if named and _CARE_DETAIL.search(plain):
        return 'taking_care'
    related = previous & (IROHA_SCENES | REUNION_SCENES | {'iroha', 'iroha_affection', 'cafe_name',
                                                           'old_nickname', 'invitation'})
    if ((named or related or '重逢' in plain) and _FORGET.search(plain)) or re.search(r'惹过?彩[叶葉]生气', plain):
        return 'offered_to_forget'
    if not _FRICTION.search(plain) or not (_THE_TWO.search(plain) or (related and '你们' in plain)):
        return ''
    if any(w in plain for w in ('发烧', '生病', '她妈妈', '她母亲', '小时候', '一起住', '病倒', '说重')):
        return 'taking_care'
    if any(w in plain for w in ('重逢', '忘', '惹', '生气', '生过你', '生你的气', '生了你的气')):
        return 'offered_to_forget'
    return 'taking_care'


# Each transition needs a previously established scene. A pronoun or detail
# like "the hand" cannot bring that scene into a new conversation by itself.
_LINKS = (
    (('old_nickname', 'lab_teasing'), 'lab_teasing', _NICKNAME_LATER),
    (('old_nickname',), 'old_nickname', ('老爷爷', '老翁', '这样叫', '那么叫', '这么叫')),
    (('lab_teasing',), 'first_start', ('后来聊', '接着聊', '做什么实验', '然后说', '启动', '紧张吗')),
    (('cafe_name',), 'cafe_name', ('哪个地方', '什么地方', '谁起', '谁取', '念了', '叫了几次', '吃了几')),
    (('cafe_name',), 'plaza_name', ('现在的名字', '现在这个名字', '后来的名字', '另外一个名字', '另一个名字')),
    (('friendship_signal',), 'friendship_signal', ('怎么比', '怎么做的', '什么手势', '剪刀手', '谁想的', '谁发明')),
    (('friendship_signal', 'hands_reunited'), 'hands_reunited',
     ('又用', '再用', '还用', '还会比', '还记得', '同时举', '碰到', '触到', '握住', '牵手', '温度', '再见')),
    (('first_start', 'first_birthday', 'lab_teasing'), 'first_birthday',
     ('门铃', '谁来了', '哪些人', '叫大家', '出资', '生日', '洗洁精', '杯子', '哼歌', '洗那么久', '洗这么久')),
    (('first_start', 'first_birthday', 'lab_teasing'), 'first_start',
     ('成功', '结果', '启动', '成了吗', '等了多久', '紧张吗', '最后呢', '结局')),
    (('novel_meeting',), 'novel_meeting', ('变小', '迷你', '什么样子', '隧道', '海蛞蝓', '超能力', '分身')),
    (('time_accident',), 'time_accident', ('算法', '负责人', '容错', '身体', '声音', '说话', '飞船', '造船')),
    (('time_accident',), 'shore_child', ('认识的人', '第一个朋友', '谁陪你', '孩子')),
    (('first_show', 'concert_wait', 'remember_memory'), 'hands_reunited', ('后来哭', '后来真的哭', '什么时候才哭', '流泪')),
    (('first_show', 'concert_wait', 'remember_memory'), 'concert_wait', ('想哭', '哭了吗', '哭了没', '笑了吗', '什么时候来的')),
)


def linked_moment(text, previous):
    if 'moon_curiosity' in previous and origin_followup(text):
        return {'moon_curiosity'}
    if 'time_accident' in previous and _HOW_BACK.fullmatch(text):
        return {'time_accident'}
    for anchors, target, clues in _LINKS:
        if not previous.isdisjoint(anchors) and any(w in text for w in clues):
            return {target}
    return set()


def story_moments(text):
    """A term like 义体 mustn't count twice."""
    found = {topic for topic, anchors, details in _MOMENTS
             if any(a in text and any(d not in a and d in text for d in details) for a in anchors)}
    if '启动实验' in text and _FIRST_EXPERIMENT.fullmatch(text):
        found.add('first_start')
    if '外号' in text or '绰号' in text:
        plain = QUOTED_SPEECH.sub('', without_titles(text))
        if (_PAST_NICKNAME.search(plain) and not another_speaker(plain)
                and not re.search(r'假如|如果|假设|要是|替我|帮我|我想让|翻译|编[一个]', plain)
                and re.search(r'小时候|当时|以前|当年|最早|起过|取过|(?:外号|绰号)的事', plain)):
            found.add('old_nickname')
    if return_motive(text):
        found.add('time_accident')
    elif 'time_accident' in found:
        plain = QUOTED_SPEECH.sub('', without_titles(text))
        if _OTHER_VOYAGE.search(plain) or not any(
                w in plain for w in _FLIGHT + ('回地球', '回到地球', '造的船', '复制体', '时间旅行', '时间航行', '八千年前')):
            found.discard('time_accident')
    # The prototype and the girl in the café share a name.
    if 'first_start' in found and not any(w in text for w in ('小时候', '后来又', '咖啡', '以前', '当年')):
        found.discard('cafe_name')
    if found.intersection(('old_nickname', 'first_birthday')) and not any(
            w in text for w in ('启动', '实验', '等了十年', '一眨眼', '义体')):
        found.discard('first_start')
    if ('old_nickname' in found and any(w in text for w in _NICKNAME_LATER)
            and not any(w in text for w in ('第一次', '最早', '一开始', '怎么来的'))):
        found.remove('old_nickname')
        found.add('lab_teasing')
    return found


def focused_topics(topics):
    """Don't prime a full biography on a question about one small incident."""
    if not topics.intersection(MOMENT_IDS):
        return topics
    result = topics.difference({'iroha', 'iroha_affection', 'kaguya', 'identity_reveal', 'future_individuality'})
    if 'friendship_signal' in result:
        result.discard('first_show')
    if result.intersection(('time_accident', 'hands_reunited')):
        result.discard('emotional_reveal')
    if 'cafe_name' in result:
        result.difference_update(('novel_pancakes', 'pancake_memory'))
    if 'plaza_name' in result:
        result.difference_update(('first_site', 'novel_connection'))
    return result


# These questions have no song title of their own. The caller must first
# establish the subject from a user turn, never from the assistant's claim.
_SONG_REF = r'(?:它|[这那]首?歌)'
_PERSONAL = r'(?:对你(?:自己)?(?:来说|而言)?|在你心里)'
_MEANING = (r'[，, ]*(?:究竟|到底|又|真的)?(?:意味着什么|意味著什麼|有什么意义|什么意义|有多重要|'
            r'多重要|重要吗|是什么(?:样的歌|样的存在)?|特别吗|有多特别)')
_SONG_FRAGMENT = re.compile(
    r'(?:那|所以|然后|后来|当时|最后|可是|嗯嗯?|[，, ]){0,5}'
    r'(?:(?P<sender>(?:是|最初是)?(?:她|彩[叶葉])(?:当时|特意|专门)?给(?:你|辉夜)写的?)'
    r'|(?P<recipient>(?:她|彩[叶葉])?(?:是|最初|特意|本来){0,2}(?:写给|送给)谁(?:的|写的)?)'
    r'|(?P<lyrics>(?:(?:这首歌|这段|那些|这几句)的?)?(?:歌词|词)(?:也|都|也是|也是她|是她|是你|也是你|也有你)?'
    r'(?:(?:帮忙|帮她|一起|参与)?(?:写|填)(?:了|过|的)?)?)'
    r'|(?P<melody>(?:(?:这首歌|这段|那段|最初)的?)?(?:曲子|曲|旋律)(?:也|都|也是|也是她|是她|是你|也是你)?'
    r'(?:(?:是谁|谁|和她爸爸|跟她爸爸|自己|一起){0,2}(?:写|作|谱)(?:了|过|的)?)?)'
    r'|(?P<family>(?:她爸爸|她父亲|她的爸爸|她的父亲)(?:也|有|和她|跟她|一起|参与){0,4}'
    r'(?:写|谱|作|参与)(?:的|了|过|曲子|这首歌|这段旋律|曲){0,3})'
    r'|(?P<writing>(?:(?:[这那]首?歌)?是?(?:她|彩[叶葉])|[这那]首?歌)(?:是|又|最初|当时|从|在){0,3}(?:什么时候|哪天|哪一年|哪年)'
    r'(?:才|就|开始|动手|把这首歌|给你){0,3}(?:写|创作|作曲)(?:好|完|下|的|了|这首歌|它|曲子|歌词){0,3})'
    r'|(?P<finish>(?:你|你们|它|这首歌|那首歌)?(?:最后|后来|最终|到底|是){0,3}(?:怎么|怎样|如何)'
    r'(?:才|把它|把这首歌|慢慢|一步步){0,3}(?:完成|写完|写好|改好|改完)(?:这首歌|它)?)'
    r'|(?P<thinking>你(?:现在|后来|每次|再){0,3}唱(?:起|着)?(?:这首歌|那首歌|歌|它)?(?:的?时候|时)[，, ]*'
    r'(?:还|也|总|会不会|有没有|会|又|常常){0,4}(?:想起|想到|想念)(?:她|彩[叶葉]))'
    r'|(?P<bracelet>(?:你(?:刚才|刚刚|刚)?(?:说|提到)的)?(?:那只|那个|这个)?手镯'
    r'(?:是怎么回事|怎么传的|是干什么的|有什么用|传的|怎么了)?)'
    r'|(?P<duration>你(?:自己|当时|后来|一共|到底|总共){0,3}(?:改|变奏|改编)了?(?:多久|几次|多少次|多少年))'
    r'|(?P<heard>(?:她|彩[叶葉])(?:最后|后来|终于|真的|到底|也|有没有|能|有|早就){0,3}听(?:到|见|过)(?:了|过)?(?:它|这首歌)?)'
    r'|(?P<meaning>(?:我想知道|想知道|你说)?'
    rf'(?:(?:{_SONG_REF}[，, ]*{_PERSONAL}|{_PERSONAL}[，, ]*{_SONG_REF}){_MEANING}|'
    rf'{_SONG_REF}(?:为什么|怎么)(?:对你(?:来说)?)?(?:这么|那么|如此)?(?:特别|重要)))'
    rf'|(?P<creator>{_SONG_REF}?(?:最初|最早|原来|到底)?(?:是?谁(?:写|创作)的|'
    r'(?:是|是不是)?你(?:当时|自己|亲手|一个人)?(?:写|创作)的))'
    r'|(?P<motive>(?:你(?:当时|那时)?(?:为什么|怎么会)|为什么你(?:当时|那时)?)'
    rf'(?:想要?|要|会)?写(?:下|了)?{_SONG_REF})'
    r'|(?P<feeling>(?:我)?(?:想听|想听听|说说|讲讲)?(?:你(?:自己)?的(?:感受|心情)|它对你(?:来说)?的?意义))'
    r'|(?P<next>(?:我|还)?想听(?:你讲|下去)?|你?(?:接着|继续|往下)[说讲]?|你[讲说]就好|'
    r'再[说讲]点(?:别的)?细节|(?:这首歌)?(?:后来|然后)|还有(?:别的)?))'
    r'[的呢啊呀嘛吗吧啦了哦？?。！!～~… ]*')


_SONG_TITLE = re.compile(r'《\s*(?:remember|リメンバー)\s*》|'
                         r'(?<![a-z0-9])(?:remember|リメンバー)(?![a-z0-9]|\s+me(?![a-z0-9]))', re.I)
_ASK_SONG = re.compile(r'(?:那[，, ]*)?(?:我(?:其实|只是|只|就|还是|真正|是|更|本来){0,3}'
                       r'(?:想(?:问问?|知道)|好奇|问)(?:的是)?|问的是|想问问?|请问|你知道|告诉我|我想听你说)[，,：: ]*')
_USE_BEFORE_QUESTION = re.compile(
    r'(?:(?:我|我?没(?:有)?|我不是)(?:把|拿|用)(?:你的)?(?:[这那]首?歌|它)(?:的?(?:前奏|副歌))?'
    r'(?:当[成作]?|[做剪设换改]成|设置?[成为]|用[作来])了?(?:手机|来电)?(?:闹钟|铃声|闹铃|起床铃|提示音)|'
    r'不是(?:在)?(?:说|问)(?:我(?:的)?)?(?:闹钟|铃声|闹铃|起床铃|提示音))[了啦而已 ]*[，,。 ]+')


def names_remember(text):
    """Treat this as her song only when no other work is being named."""
    return not (titles(text) - REMEMBER_NAMES) and bool(_SONG_TITLE.search(QUOTED_SPEECH.sub(' ', text)))


def song_followup(text):
    text = _SONG_TITLE.sub('这首歌', text.strip())
    match = _SONG_FRAGMENT.fullmatch(text)
    if not match and len(text) <= 160 and not QUOTED_SPEECH.search(text) and '《' not in text:
        # The tail may switch from a use of the song to a question about it.
        # Parse only a complete, narrow question. Leave the user's text intact.
        before = _USE_BEFORE_QUESTION.match(text)
        tail = text[before.end():] if before else text
        ask = _ASK_SONG.match(tail)
        if before or ask:
            match = _SONG_FRAGMENT.fullmatch(tail[ask.end():] if ask else tail)
            if match and match.lastgroup not in ('creator', 'writing', 'lyrics', 'melody', 'recipient', 'finish'):
                return ''
    return match.lastgroup if match else ''
