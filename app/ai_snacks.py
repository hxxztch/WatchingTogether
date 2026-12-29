"""Keep Yachiyo's own choices separate from guesses about a listener's food."""
import re

from app.ai_calls import NAME
from app.ai_handoffs import in_script


DESSERT = r'(?:松饼|蛋糕|饼干|面包|甜甜圈|布丁|冰淇淋|蛋挞|泡芙|铜锣烧)'
TREAT = rf'(?:{DESSERT}|冰激凌|雪糕|奶茶|咖啡|柠檬茶|可可|热可可|果汁|酸奶|冰沙|巧克力|奶昔)'
_OPTIONS = re.compile(
    r'(?P<offer>(?:那|要是|如果|换成|你|想|更想|吃|喝|选|挑|会|来|自己|喜欢|更喜欢|[，, ]){0,7})'
    rf'(?P<a>{TREAT})(?:和|、|或者|还是|跟)(?P<b>{TREAT})'
    r'(?:[，,？? ]*(?P<pick>(?:只能|就|你|自己|想|比较|更|会|来|只|要|一定要){0,5}'
    r'(?:选|挑|想吃|想喝)(?:哪|哪一|一)[种个样份杯]?))?')
_CHOSE = re.compile(
    r'^(?:我|那|就|当然|这次|刚才|会|想|更想|更喜欢|还是|(?:选|挑)(?:了|的是)?|要|点|吃|喝|[，, ]){0,6}'
    rf'(?P<choice>{TREAT})(?=$|[。！!，,啊呀吧啦呢~～ ])')
_WHY = re.compile(
    r'(?:那|所以|[，, ]){0,3}(?:(?:你|刚才|当时){0,2}(?:为什么|为啥)(?:会|要|想)?'
    r'(?:(?:选|挑)(?:了|的)?(?:它|那个|这个)?)?|理由|说说理由|怎么想的)')
_YOUR_IDEA = re.compile(r'(?:那|可是|我|还|想|就是|只|再|听听?|[，, ]){1,7}(?:你|小八|八千代)(?:自己)?的(?:想法|看法|意见|理由)')
_ACCEPT = re.compile(r'(?:那|好|好啊|好呀|行|行吧|这次|这回|就|我|[，, ]){0,6}(?:听你的|按你说的(?:来|办)|照你说的办)了?')
FLAVOUR = r'(?:原味|红豆|绿豆|苹果|草莓|蓝莓|蜂蜜|枫糖|抹茶|香草|巧克力|咖啡|香蕉|柠檬|桃子|酸奶|芝士|奶油|芋泥|芒果|栗子|黑芝麻)'
_TWO = re.compile(
    rf'我(?:刚刚?|刚才|今天|路上|在路上|顺路|回家路上|下班路上|放学路上){{0,3}}买了(?:两|2)[个块份只杯](?P<food>{DESSERT})'
    r'[，,。.\s]*(?:想|准备|打算|要)?(?:把其中)?留一[个块份只杯](?:给|到)?(?P<when>明早|明天早上|明天|今晚|晚上)吃?')
_GUESS = re.compile(r'(?:那|来|你|猜猜看|猜猜|猜){1,4}我(?:买|挑|选|点)了?(?:的|的是)?哪两[种个](?:口味|味道)?')
_TOLD = re.compile(
    rf'(?:(?:是|我(?:买|挑|选|点)(?:了|的|的是))|一[个块]是?)?(?P<a>{FLAVOUR})味?(?:和|跟|、|[，, ]一[个块]是?)'
    rf'(?P<b>{FLAVOUR})味?(?:[。.!！,， ]*我(?:最|更|比较)?(?:喜欢|爱)(?:酸|甜|苦)?(?:一?点的)?(?P<fav>{FLAVOUR})味?)?')
_PICK = re.compile(
    rf'(?:那|换|要是|如果是)?(?:你|{NAME})(?:自己)?(?:呢|会?更?(?:想|喜欢|爱|想吃|想选|选|挑)(?:哪一?[个种块]|什么口味))')
_CLARIFY = re.compile(rf'我(?:说|问)的是(?P<food>{DESSERT})[，,。.\s]*(?P<ask>.+)')
_EATING = re.compile(
    rf'(?:我(?:刚才|刚刚|今天|之前)?买的|那[个块]|那[个块]我买的)(?P<taste>{FLAVOUR})味?(?P<food>{DESSERT})'
    r'[，,。.\s]*(?:被我|我)(?:(?:已经|刚刚?|提前|先|忍不住){0,3}吃(?:完|掉)?了|(?P<kept>(?:其实|还|一直|都)?没(?:有)?吃(?:掉)?))')
_LEFT = re.compile(
    r'(?:所以|那|那么|你还记得|[，, ]){0,3}(?P<when>明早|明天早上|明天|今晚|晚上)?'
    r'(?:我)?(?:还剩|剩下|留下|留着)(?:的|了|的是)?(?:哪一?[个种块]|什么)(?:口味|味道|味的)?')
_CHANGED = re.compile(r'吃[掉光完了]|又买|买错|卖完|没买|退[了掉]|换成|换掉|送[给了]|分[给了]|丢[了掉]|拿走|不剩|剩下|'
                      r'说错|记错|其实是|收回|口味.{0,5}(?:不对|错)|开玩笑|不是真的')


def _plain(text):
    return text.strip().rstrip('。！？?!~～呢啊呀吧啦 ')


def treat_options(text):
    if len(text) > 65:
        return ()
    match = _OPTIONS.fullmatch(_plain(text))
    if match and match['a'] != match['b'] and (match['pick'] or ('你' in match['offer'] and '还是' in text)):
        return match['a'], match['b']
    return ()


_UNCLEAR = re.compile(r'[？?《》“”]|不选|没选|改选|改挑|改成|换成|换掉|换个|选错|改主意|算了|都行|都想|都好|'
                      r'都可以|都喜欢|要不还是|也行|也可以|还没决定|还没想好|逗你|骗你|开玩笑|一个玩笑')

_MEAL = rf'(?:{TREAT}|水果|苹果|西瓜|葡萄|橘子|草莓|橙子|汤|米饭|馒头|薯条|鸡翅|炸鸡|牛奶|果冻|糖果)'
_SHARED = re.compile(r'我(?:刚才|还|就|已经)?把(?:那|这|一)?(?:些|份|碗|杯|块)?'
                     rf'(?P<food>{_MEAL})(?:分|送|让)给(?:了)?(?:我|我的)?(?:同桌|室友|朋友|同事|同学|哥哥|姐姐|弟弟|妹妹)了?')
_KEPT = re.compile(rf'(?:但是?|可是|不过|至于|[，, ]){{0,3}}(?P<food>{_MEAL})[，, ]*我?'
                   r'(?:一[点块口颗个根粒份]也?都?没(?:有)?分|没分给别人|自己留着|全留给自己)了?')
_GUESS_KEPT = re.compile(r'(?:那|来|你|[，, ]){0,3}猜(?:一?猜|猜看|一下)?我(?:自己|最|更|其实){0,3}'
                         r'想(?:留|留下|留给自己|吃|喝)的?(?:是)?(?:哪一?[个样种份]|什么)')


def shared_food(question, previous):
    """Sharing one of two things can suggest a guess, never a confirmed preference."""
    if not previous or len(question) > 64:
        return '', {}
    guessing = bool(_GUESS_KEPT.fullmatch(_plain(question)))
    if guessing and len(previous) < 2:
        return '', {}
    first, second = previous[-2:] if guessing else (previous[-1], question)
    if any(_UNCLEAR.search(text) for text in (first, second)):
        return '', {}
    shared, kept = _SHARED.fullmatch(_plain(first)), _KEPT.fullmatch(_plain(second))
    if not (shared and kept) or shared['food'] == kept['food']:
        return '', {}
    data = {'他分享给别人的': shared['food'], '他留给自己的': kept['food']}
    if guessing:
        return '用“我猜”开头。这次你选他刚才留下的那一种，直接说名字。', data
    return '只说你注意到他给自己留了什么。用“你”叫他。', data


_DISMISSED = re.compile(rf'[。！!，, ]+(?P<other>{TREAT})(?:太|有点|有些)(?:甜|酸|苦|腻)'
                        r'(?:了|啦)?(?:[，, ]+(?:齁人|齁得我头疼|吃一口就[齁腻]))?[。！! ]*')
_STAGE = re.compile(r'(?:演|排)(?:一场|一段|出|一出)?戏')


def pretend_choice(lines):
    return in_script(lines) or any(_STAGE.search(line) for line in lines)


def picked_treat(answer, options):
    if not options or len(answer) > 100 or _UNCLEAR.search(answer):
        return ''
    clean = answer.strip()
    pick = _CHOSE.match(clean)
    if not pick or pick['choice'] not in options:
        return ''
    if all(w == pick['choice'] for w in re.findall(TREAT, clean)):
        return pick['choice']
    # “我选甜甜圈，布丁太甜了” still has one unambiguous answer.
    aside = _DISMISSED.fullmatch(clean[pick.end():])
    if aside and aside['other'] in options and aside['other'] != pick['choice']:
        return pick['choice']
    return ''


# Two details she might like right now. Never treat either as a past meal.
# Only switch details after she has actually described one of them.
_DETAILS = {
    '布丁': ('勺子碰一下就晃', '底下那点焦糖', '晃|勺|抖|摇', '焦糖'),
    '甜甜圈': ('糖的脆和面包的松软', '沾在嘴角的那点糖霜', '松|软|脆|面包', '糖霜|嘴角'),
    '蛋挞': ('能咬出声音的酥皮', '中间那块滑嫩的蛋馅', '酥|皮|脆|渣', '中间|蛋馅|嫩'),
    '泡芙': ('凉凉的奶油', '外面那层薄薄的壳', '凉|奶油', '薄|壳'),
    '咖啡': ('微苦过后的回甘', '刚磨好时的香气', '微苦|甘|苦', '香|磨'),
    '柠檬茶': ('酸甜，喝起来清爽', '柠檬皮那一点清香', '酸|爽', '皮|香'),
    '热可可': ('暖乎乎的巧克力香', '绵绵的奶泡', '暖|巧克力|香', '泡|绵'),
    '奶茶': ('奶香里还尝得到茶味', '茶里那一点涩', '奶香|茶香', '涩'),
    '冰淇淋': ('凉凉的慢慢化开', '刚挖出来还带一点冰碴', '化|凉', '冰碴|冰渣'),
}


def other_detail(picked, answer):
    """Recognize a detail by a short, visible reply. Never copy the reply."""
    notes = _DETAILS.get(picked)
    if (not notes or len(answer) > 100 or _UNCLEAR.search(answer)
            or re.search(r'不喜欢|讨厌|没想好|不爱|不记得|忘了|没说|电影|镜头|[他她]说|你(?:刚|说|喜欢)', answer)):
        return ''
    first, second, a, b = notes
    seen, other = bool(re.search(a, answer)), bool(re.search(b, answer))
    return '' if seen == other else second if seen else first


def treat_reason(picked, alternative=''):
    hint = alternative or _DETAILS.get(picked, ('',))[0]
    detail = f'，比如{hint}' if hint else ''
    return f'你刚才选了{picked}。只说喜欢的口感{detail}。八个字左右。'


def accepts_treat(text):
    return _ACCEPT.fullmatch(_plain(text)) and not re.search(r'[？?]', text)


def snack_followup(text):
    """Only these turns can continue an explicit choice between two treats."""
    q = _plain(text)
    return bool(treat_options(text) or _WHY.fullmatch(q) or _YOUR_IDEA.fullmatch(q) or _ACCEPT.fullmatch(q))


def her_snack_choice(question, previous, replies, *, can_ask=True):
    """Her answer is evidence of her pick, never what the listener purchased."""
    if not question or len(question) > 65:
        return ''
    if treat_options(question):
        if not can_ask:
            return '从他给的两个里选一个。只说“我选”加上一个名字。六个字以内。'
        return '从他给的两个里选一个。说你选什么就行，名字说完就停。'
    q = _plain(question)
    accept = accepts_treat(question)
    if (not previous or len(replies) != len(previous)
            or not (accept or _WHY.fullmatch(q) or _YOUR_IDEA.fullmatch(q))):
        return ''
    # At most two related follow-ups. Stop at a new subject or change of mind.
    skip = 0
    for earlier in reversed(previous[-2:]):
        if not (_WHY.fullmatch(_plain(earlier)) or _YOUR_IDEA.fullmatch(_plain(earlier))):
            break
        skip += 1
    start = len(previous) - 1 - skip
    if start < 0 or pretend_choice(previous[max(0, start - 1):start]):
        return ''
    options = treat_options(previous[start])
    picked = picked_treat(replies[start], options)
    if not picked:
        return ''
    for answer in replies[len(replies) - skip:]:
        if (not answer or _UNCLEAR.search(answer)
                or any(other != picked for other in re.findall(TREAT, answer))):
            return ''
    if accept:
        return '他接受了你刚才的选择。你很高兴。你想说，那就这么定了。只有一句。'
    return '你刚才选了' + picked + '。他问你为什么选它。说你喜欢的口感，八个字左右。'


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
    if repeated and (chosen := re.match(rf'我(?:会|想|还是|就|更|最|最近){{0,3}}(?:选|挑|想吃|喜欢|爱的是)({FLAVOUR})'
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
