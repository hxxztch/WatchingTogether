"""A small guessing game about the owner of an object that changed hands."""
import re


_ITEM = r'(?:雨伞|伞|围巾|手套|钥匙|帽子|卡片|笔记本|本子|水杯|杯子|铅笔|钢笔|书包|书|钱包)'
_UNIT = r'(?:那|这|一)?(?:把|条|只|个|张|本|支|顶|串|双)?'
_THING = rf'{_UNIT}(?P<thing>{_ITEM})'
_COLOR = r'(?:(?P<color>(?:深|浅|淡|天|墨|粉)?[红橙黄绿青蓝紫白黑灰粉棕]色?)的?)?'
_PERSON = r'(?:小朋友|小孩|小学生|同学|同桌|朋友|室友|姐姐|妹妹|哥哥|弟弟|老师|同事)'
_GAVE = re.compile(
    rf'(?:然后|突然|这时|这时候|后来|[，, ]){{0,3}}(?:一?个|有一?个|我)?(?P<who>{_PERSON})'
    rf'(?:走过来|跑过来|过来)?[，, ]*把{_UNIT}{_COLOR}(?P<thing>{_ITEM})(?:塞|递|交|还)给了?我')
_NEXT = re.compile(r'(?:我)?(?:都|还)?没来得及说(?:谢谢|话)|(?:他|她|小朋友|小孩)(?:就|却|已经|又)?(?:跑|走|跑开|走开)了')
_GUESS = re.compile(rf'(?:那|来|你|再|先|[，, ]){{0,4}}猜(?:猜|一猜|一下)?[，, ]*{_THING}(?:原来|到底|本来)?是谁的')
_TOLD = re.compile(
    rf'(?:其实|对|不对|不是|猜对了|猜错了|原来|[，, ]){{0,3}}(?:{_THING})?(?:本来|原来|就)?是'
    rf'(?P<owner>我(?:自己)?|(?:我的?)?{_PERSON})的')
_LEFT = re.compile(
    rf'我(?:今早|早上|上午|昨天|刚才|出门时|放学时|上学时)?(?:把|刚把)(?:它|{_THING})'
    r'(?:落|丢|忘)在了?(?P<where>公交车上?|公共汽车上?|车上|车站|校门口|门口|教室里?|操场上?|学校|图书馆里?|地铁上?)')
_REASON = re.compile(
    rf'(?:这下|现在|那|所以|你|就|知道|明白|该|总|也|[，, ]){{0,8}}(?P<who>他|她|{_PERSON})为什么'
    rf'(?:把{_THING}(?:递|塞|还|交)?给我|还给我)(?:了)?')
_ASK = re.compile(
    rf'(?:诶|哎|这下|那|所以|刚才|现在|到底|原来|[，, ]){{0,4}}(?:'
    rf'(?:你还记得|你记得)?{_THING}(?:原来|本来|到底)?(?:是(?P<asked>谁的)|(?P<color>是什么颜?色的?(?:来着)?))|'
    r'(?P<where>(?:之前|先前)?我(?:把它(?:落|忘|丢)在了?哪(?:儿|里)了?|是?在哪(?:儿|里)(?:落下|弄丢)它的)(?:来着)?)|'
    r'(?P<found>是[他她]捡到的|[他她]是在哪(?:儿|里)捡到的|你知道[他她]在哪(?:儿|里)捡到的)|'
    rf'(?P<finder>捡到它的人(?:一定|肯定|真的?)?就?是(?:他|她|{_PERSON})(?:[，, ]*(?:对|是))?)|'
    r'(?P<right>你(?:刚才|刚刚|一开始|最开始|起初)?(?:算是?)?猜(?:对|中)(?:了|没有|了吗|了没有)?))')
# Read only an unqualified, single guess. A quotation, alternative or
# another person's answer cannot be scored as a guess by the assistant.
_PICK = re.compile(
    rf'(?:嗯|唔|哎|那|让我猜猜|[，,。… ]){{0,4}}(?:我猜|我猜猜|我想|我觉得|可能|大概|会不会|应该|说不定)'
    rf'[，, ]*(?:是|可能是|会是|应该是|会不会是)?(?P<owner>你(?:自己)?|(?:你|你的|那[个位])?{_PERSON})'
    rf'(?:自己)?的(?P<thing>{_ITEM})?[了哦啦呀啊呢吧吗~～。!！?？… ]*')


def _match(raw):
    if not raw or len(raw) > 72:
        return None
    line = raw.strip().rstrip('。！？?!呀啊哦啦吗吧呢~～ ')
    for pattern in (_GUESS, _ASK, _REASON):
        if item := pattern.fullmatch(line):
            # A statement naming the finder is new evidence, not a request to guess.
            if pattern is _ASK and item['finder'] and not re.search(r'[?？吗吧][。！？?! ]*$', raw):
                return None
            return item
    if re.search(r'[?？\n]|吗[。 !！]*$', raw):
        return None
    for pattern in (_GAVE, _NEXT, _TOLD, _LEFT):
        if item := pattern.fullmatch(line):
            return item
    return None


def handed_to_listener(text):
    return bool(_GAVE.fullmatch(text))


def item_opening(text, *, can_ask):
    event = _match(text)
    if not event or event.re is not _GAVE:
        return ''
    if not can_ask:
        return '听众刚说有人递给他一样东西。轻声应一句，用“嗯”开头，等他继续。'
    return f'听众刚说{event["who"]}递给他一样东西。你有点好奇。只轻声念一次“{event["thing"]}”，等他说下去。'


def item_question(text):
    item = _match(text)
    return bool(item and item.re not in (_GAVE, _NEXT))


def _owner(person):
    if person in ('我', '我自己', '你', '你自己'):
        return '听众'
    return re.sub(r'^(?:[我你]的?|那[个位])', '', person)


def _owner_answer(owner):
    if owner == '听众':
        return '东西本来是听众自己的。只答是他的，用“你的”开头。'
    if owner in ('小朋友', '小孩', '小学生'):
        return '物主是' + owner + '。只答是那个' + owner + '的，不补经过。'
    return f'物主是{owner}。只说“你{owner}的”，不加别的。'


def _guess_result(raw, owner, thing):
    match = _PICK.fullmatch(raw.strip()) if len(raw) <= 60 else None
    if not match or match['thing'] not in (None, thing):
        return '你自己的猜测说得不够明确。只承认自己没说清楚。用“我没说”起头，几个字。'
    if _owner(match['owner']) == owner:
        return '你刚才猜中了物主。小小地得意一下，只说猜对了，用“我”开头。'
    return '你刚才猜错了物主。你笑着认输，用“我猜错”起头，四个字。'


def item_turn(question, previous, replies):
    """Bind the guess to the actual paired reply, never a new or interrupted game."""
    ask = _match(question)
    if not ask or not previous or len(replies) != len(previous):
        return ''
    # Only the latest handover can start this game, even for the same item.
    for i in reversed(range(len(previous))):
        start = _match(previous[i])
        if start and start.re is _GAVE:
            giver, thing = start['who'], start['thing']
            break
    else:
        return ''
    owner = place = guess = ''
    for raw, reply in zip(previous[i + 1:], replies[i + 1:]):
        event = _match(raw)
        if not event or event.groupdict().get('thing') not in (None, thing):
            return ''
        if event.re is _NEXT and not guess:
            continue
        if event.re is _GUESS and not guess:
            guess = reply
        elif event.re is _TOLD and guess and not owner:
            owner = _owner(event['owner'])
        elif event.re is _LEFT and owner == '听众' and not place:
            place = event['where']
        elif event.re is _REASON and owner == '听众' and place and event['who'] in (giver, '他', '她'):
            continue
        elif event.re is _ASK and owner:
            continue
        else:
            return ''
    if ask.groupdict().get('thing') not in (None, thing):
        return ''
    if ask.re is _GUESS and not guess:
        return (f'{giver}递给听众的是{thing}。听众邀你猜物主。只猜是哪个人的。'
                f'是{giver}的还是听众的？用“我猜是”开头，只说一个。')
    if ask.re is _TOLD and guess and not owner:
        owner = _owner(ask['owner'])
        if owner == '听众':
            return '他揭晓了，原来是听众自己的' + thing + '。你有点意外。只说原来是他的，用“原来是你的”开头。'
        return _owner_answer(owner)
    if not owner:
        return ''
    if ask.re is _LEFT and owner == '听众' and not place:
        return '原来听众把自己的' + thing + '落在了' + ask['where'] + '。现在已经回到他手里了。只说找回来真好，用“还好”开头。'
    if ask.re is _REASON and place and owner == '听众' and ask['who'] in (giver, '他', '她'):
        return '原来是听众丢的' + thing + '。你猜对方是在物归原主。用“应该是”开头，只说还给他，不编捡到的经过。'
    if ask.re is _ASK:
        if ask['right']:
            return _guess_result(guess, owner, thing)
        if ask['asked']:
            return _owner_answer(owner)
        if ask['color']:
            if start['color']:
                return f'颜色是{start["color"]}。只答听众说过的“{start["color"]}”。'
            return '听众没有提到颜色。只答你还不知道，四个字。'
        if ask['where'] and place:
            return f'遗落地点是{place}。照着说出地点。只说“{place}”。'
        if ask['where'] and owner == '听众':
            return '他还没说过落在哪儿。你不知道。只说还不知道，四个字。'
        if ask['found'] or ask['finder']:
            return '怎么找到的还不清楚。听众还没告诉你。只说还不知道，四个字。'
    return ''
