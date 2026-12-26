"""Two flavours in one purchase. A guess is never evidence of what was bought."""
import re

from app.ai_calls import NAME


_FOOD = r'(?:松饼|蛋糕|饼干|面包|甜甜圈|布丁|冰淇淋|蛋挞|泡芙|铜锣烧)'
_TASTE = r'(?:原味|红豆|绿豆|苹果|草莓|蓝莓|蜂蜜|枫糖|抹茶|香草|巧克力|咖啡|香蕉|柠檬|桃子|酸奶|芝士|奶油|芋泥|芒果|栗子|黑芝麻)'
_TWO = re.compile(
    rf'我(?:刚刚?|刚才|今天|路上|在路上|顺路|回家路上|下班路上|放学路上){{0,3}}买了(?:两|2)[个块份只杯](?P<food>{_FOOD})'
    r'[，,。.\s]*(?:想|准备|打算|要)?(?:把其中)?留一[个块份只杯](?:给|到)?(?P<when>明早|明天早上|明天|今晚|晚上)吃?')
_GUESS = re.compile(r'(?:那|来|你|猜猜看|猜猜|猜){1,4}我(?:买|挑|选|点)了?(?:的|的是)?哪两[种个](?:口味|味道)?')
_TOLD = re.compile(
    rf'(?:(?:是|我(?:买|挑|选|点)(?:了|的|的是))|一[个块]是?)?(?P<a>{_TASTE})味?(?:和|跟|、|[，, ]一[个块]是?)'
    rf'(?P<b>{_TASTE})味?(?:[。.!！,， ]*我(?:最|更|比较)?(?:喜欢|爱)(?:酸|甜|苦)?(?:一?点的)?(?P<fav>{_TASTE})味?)?')
_PICK = re.compile(
    rf'(?:那|换|要是|如果是)?(?:你|{NAME})(?:自己)?(?:呢|会?更?(?:想|喜欢|爱|想吃|想选|选|挑)(?:哪一?[个种块]|什么口味))')
_CLARIFY = re.compile(rf'我(?:说|问)的是(?P<food>{_FOOD})[，,。.\s]*(?P<ask>.+)')
_EATING = re.compile(
    rf'(?:我(?:刚才|刚刚|今天|之前)?买的|那[个块]|那[个块]我买的)(?P<taste>{_TASTE})味?(?P<food>{_FOOD})'
    r'[，,。.\s]*(?:被我|我)(?:(?:已经|刚刚?|提前|先|忍不住){0,3}吃(?:完|掉)?了|(?P<kept>(?:其实|还|一直|都)?没(?:有)?吃(?:掉)?))')
_LEFT = re.compile(
    r'(?:所以|那|那么|你还记得|[，, ]){0,3}(?P<when>明早|明天早上|明天|今晚|晚上)?'
    r'(?:我)?(?:还剩|剩下|留下|留着)(?:的|了|的是)?(?:哪一?[个种块]|什么)(?:口味|味道|味的)?')
_CHANGED = re.compile(r'吃[掉光完了]|又买|买错|卖完|没买|退[了掉]|换成|换掉|送[给了]|分[给了]|丢[了掉]|拿走|不剩|剩下|'
                      r'说错|记错|其实是|收回|口味.{0,5}(?:不对|错)|开玩笑|不是真的')


def _plain(text):
    return text.strip().rstrip('。！？?!~～呢啊呀吧啦 ')


def _pair(turns):
    """Purchase, optionally a guess invitation, then a reveal by the listener."""
    if len(turns) not in (2, 3):
        return None
    buy, told = _TWO.fullmatch(_plain(turns[0])), _TOLD.fullmatch(_plain(turns[-1]))
    if len(turns) == 3 and not _GUESS.fullmatch(_plain(turns[1])):
        return None
    if buy and told and told['a'] != told['b'] and told['fav'] in (None, told['a'], told['b']):
        return buy, told
    return None


def flavour_reveal(question, previous):
    if len(previous) < 2 or not _GUESS.fullmatch(_plain(previous[-1])):
        return ''
    pair = _pair([previous[-2], previous[-1], question])
    if pair:
        buy, told = pair
        return ('他在揭晓' + buy['food'] + '的两种口味。他买了' + told['a'] + '和' + told['b'] +
                '。只说你听到这两个味道的第一反应，别从口味猜他的性格。')
    return ''


def snack_turn(question, previous, reply=''):
    """Only explicit details of the current snack. No story or inferred preference."""
    q = _plain(question)
    if match := _TWO.fullmatch(q):
        return ('他买的是自己吃的' + match['food'] + '。他给' + match['when'] +
                '的自己留了一份。说说你觉得这件事哪里可爱，别帮忙安排、提醒或讲你的往事。')
    eaten = _EATING.fullmatch(q)
    if eaten and not eaten['kept']:
        return '他刚吃掉了自己买的点心。你也很难把爱吃的留到第二天。只说一句你懂这种心情，不评价食物的味道。'
    ask = question.strip().rstrip('。！？?!~～啊呀吧啦 ')
    corrected = _CLARIFY.fullmatch(ask)
    if not previous or not _PICK.fullmatch(corrected['ask'] if corrected else ask):
        return ''
    history = list(previous)
    repeated = corrected and _PICK.fullmatch(history[-1].strip().rstrip('。！？?!~～啊呀吧啦 '))
    if repeated:
        history.pop()
    pair = _pair(history[-3:]) or _pair(history[-2:])
    if not pair:
        return ''
    buy, told = pair
    if corrected and corrected['food'] != buy['food']:
        return ''
    if repeated and (chosen := re.match(rf'我(?:会|想|还是|就|更|最|最近){{0,3}}(?:选|挑|想吃|喜欢|爱的是)({_TASTE})'
                                        r'(?:[味的。！!，, ]|$)', reply.strip())):
        if chosen[1] in (told['a'], told['b']) and not re.search(r'[？?]|改选|改挑|不选', reply):
            return '他确认你自己挑的' + buy['food'] + '口味。你上一句挑了' + chosen[1] + '，只说你自己的选择。'
    return ('他问你自己会挑哪种' + buy['food'] + '。只从' + told['a'] + '和' + told['b'] +
            '里选一种。用第一人称说你现在想吃哪种口味。只说味道，不回忆。')


def remaining_question(question, previous):
    """An explicit completed action is required on the immediately preceding turn."""
    if not previous or not (ask := _LEFT.fullmatch(_plain(question))):
        return None
    ate = _EATING.fullmatch(_plain(previous[-1]))
    if ate:
        return ask, ate
    return None


def _when(word):
    return {'明天早上': '明早', '晚上': '今晚'}.get(word, word)


def remaining_flavour(matches, turns):
    """Read newest first. Repeated purchases or other changes defeat the inference."""
    ask, ate = matches
    if not turns or _plain(turns[0][1]) != ate[0]:
        return None
    if ate['kept']:
        return (turns[0][0],), ('听众没吃掉' + ate['taste'] + '味的' + ate['food'] +
                               '。你还不能确认他只剩下一块，只答你知道' + ate['taste'] + '味还在。只说口味。')
    known = _deduce_flavour(ask, ate, turns)
    if known:
        return known
    # A changed order or an unconfirmed guess is not a forgotten answer.
    # Even the name of the snack needs a verified statement from the listener.
    return (turns[0][0],), ('还不确定剩下的口味。你拿不准剩下的' + ate['food'] +
                           '是哪一种。只用一句陈述句说你还不知道。')


def _deduce_flavour(ask, ate, turns):
    for i, (number, text) in enumerate(turns[1:], 1):
        if _TWO.fullmatch(_plain(text)):
            for distance in (1, 2):
                if i <= distance:
                    continue
                pair = _pair([line for _, line in reversed(turns[i-distance:i+1])])
                if not pair:
                    continue
                buy, told = pair
                if buy['food'] != ate['food'] or (ask['when'] and _when(ask['when']) != _when(buy['when'])):
                    return None
                if ate['taste'] in (told['a'], told['b']):
                    left = told['b'] if ate['taste'] == told['a'] else told['a']
                    return (number, turns[i-distance][0], turns[0][0]), (
                        '他只剩下' + left + '味的' + buy['food'] + '。只回答这个口味，不补充别的。')
            return None
        if _CHANGED.search(text) or (ate['food'] in text and re.search(r'买|没有|没了|送|分给|被|其实|不对|不是', text)):
            return None
    return None
