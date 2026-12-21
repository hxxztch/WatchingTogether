"""Recognise a personal taste without swallowing an adjacent request."""
import re

from app.ai_experiences import prose
from app.ai_turn import titles


REMEMBER_NAMES = frozenset(('remember', 'リメンバー'))
REMEMBER_KEYS = frozenset('taste/' + name for name in REMEMBER_NAMES)


def preference_works(text, key=''):
    """Normalize only the known song. Other bare words can name a food, person or activity."""
    named = titles(text)
    if not named and key in REMEMBER_KEYS:
        return {'remember'}
    return {'remember' if work in REMEMBER_NAMES else work for work in named}


PERSONAL_TASTE = (r'我(?:自己|个人|现在|一直|平时|平常|其实|向来|最近|一向|'
                  r'最|很|超|更|特别|非常|真的|挺|就|还是|也|不太|不再|不怎么|不|已经|从来|一点也|可能会?|大概|好像|也许){0,6}')
TASTE = re.compile(
    r'^(?:其实|不过|但是|但|可是|说起来|对了|最近|现在|以后|对我来说)?' + PERSONAL_TASTE +
    r'(?:喜欢|偏爱|爱吃|爱喝|爱看|爱听|爱玩|讨厌|不爱|不吃|不喝|不看|受不了|最怕|害怕|怕)'
    r'(?P<object>(?:《[^《》\r\n]{1,64}》|[^《》，。！？?!；;\n]){1,58})$')
NAMED_SONG = re.compile(r'^听?你(?:唱|演唱|翻唱|写)?的[ \t]*(?=《|(?:remember|リメンバー)[了啦啊呀哦呢吧]*$)', re.I)

# Keep the original clause boundaries in the evidence. Only insert a separator
# for parsing, never in the message shown to the user or sent to the model.
_FOLLOWING = re.compile(
    r'(?:但是|但|可是|不过|另外|还有|然后|所以)?'
    r'(?:(?:请|麻烦|能不能)?你?(?:帮我|给我|替我)(?:选|挑|推荐|找|查|播放|讲|说|放(?=一首|一部|歌|电影))'
    r'(?!(?:过|来|出来|到|好)?的)|'
    r'你?(?:以后|平时|尽量)?(?:不要|不用|不必|别|少)(?:再|总是?|老是?|每次都?|主动|先|跟我|给我|向我|替我|对我){0,4}'
    r'(?=问|说|讲|写|提|反问|追问|猜|报|念|背|套用|复述|重复|介绍|输出|聊|分析|附和|替我|撒娇)|'
    r'我?也(?:很|挺|特别|非常|不太|不)?(?:喜欢|讨厌|受不了)(?=你)|你呢|你自己呢)|'
    r'(?:但是|但|可是|不过)(?:我(?:更|也|不|喜欢|讨厌|爱)|今天|今晚|这会儿)')
_BOUND = re.compile(r'[^。！？!?；;，,\n]+')

# A question need not end in a question mark in chat. Ignore the spelling of a
# work's title, which can itself be a complete question.
_ASK = re.compile(r'什么|哪|啥|怎么|为何|谁|几种|来着|对不对|是不是|有没有|记不记得|还记得|[吗么嘛][，,]|'
                  r'喜不喜欢|爱不爱|讨不讨厌|吃不吃|喝不喝|看不看|听不听|玩不玩|'
                  r'(?:喜欢|爱[吃喝听看玩]|讨厌).+还是|'
                  r'(?:吗|么|嘛|对吧|对吗|是吧|是吗|没错吧|的呢|[吃喝听看玩]呢)[啊呀哦。！!~～ ]*$')
_CHECK = re.compile(r'^(?:对吧|对吗|是吧|是吗|没错吧|对不对|是不是|还记得吗|你还记得吗)[啊呀哦 ]*$')
_RETRACT = re.compile(r'(?:[说记写打弄搞]错了?|口误|记反了|说反了|说岔了|不是我喜欢|我.{0,10}(?:喜欢|偏爱|爱|讨厌).{0,6}(?<!是)不是)')
_VALUE = r'(?:《[^《》\r\n]{1,64}》|[\w·]{1,20}?)'
_DISPUTE = re.compile(
    r'^我(?:又|可|也|才|都|根本|明明|并|从来)?(?:没(?:有)?说过?|哪(?:里)?说过)'
    r'(?P<claim>我(?:最|更|很|特别|平时)?(?:不太|不)?(?:喜欢|偏爱|讨厌|爱[吃喝看听玩])'
    r'[吃喝看听玩]?(?:的是)?(?P<item>' + _VALUE + r'))[啊呀啦]*$')
_FIX = re.compile(
    r'^(?:(?:我)?(?:刚才|刚刚)?(?:可能|好像)?(?:[说记写打弄搞]错了?|口误)[，, ]*)?'
    r'(?P<prefix>我(?:最|更|特别|平时)?(?:不太|不)?(?:喜欢|偏爱|爱|讨厌)(?P<verb>[听看玩吃喝])?)的不是'
    rf'(?P<old>{_VALUE})[，, ]*(?:而是|是)(?P<new>{_VALUE})$')


def reconsidered(text):
    return bool(_RETRACT.search(prose(text)))


def disputed_taste(phrase):
    """Only identify the quoted claim. Never invert the speaker's liking or dislike."""
    match = _DISPUTE.fullmatch(phrase)
    if not match or asks_instead_of_tells(match['claim']):
        return ''
    obj = match['item']
    if not obj.startswith('《') and re.search(r'你|我|她|他|它|这个|那个|这种|那种|可能|其实|要是|别人|的话', obj):
        return ''
    return match['claim']


def corrected_taste(text):
    """A proposed alternative must name both things and the user's own attitude."""
    match = _FIX.fullmatch(text.strip(' 。！!~～'))
    if not match or asks_instead_of_tells(text) or '?' in prose(text) or '？' in prose(text):
        return None
    old, new = match['old'], match['new']
    if old.startswith('《') != new.startswith('《') or old.casefold() == new.casefold():
        return None
    if not old.startswith('《') and re.search(r'[你我他她它]|不是|不要|或者|可能|的话|这个|那个|而是|然后|但是', old + new):
        return None
    return match['prefix'] + old, match['prefix'] + new


def focus_object(value):
    """Treat ‘我喜欢喝的是红茶’ and ‘我喜欢喝红茶’ as the same subject."""
    work = _WORK.fullmatch(value)
    if work:
        return work['title']
    named = _NAMED_TASTE.fullmatch(value)
    if named:
        verb = _VERB[named['noun']]
        if not named['verb'] or named['verb'] == verb:
            item = named['item']
            if (verb in ('看', '听', '玩') and item.startswith('《')
                    or verb == '听' and item.casefold() in REMEMBER_NAMES
                    or verb in ('吃', '喝') and not item.startswith('《')):
                return verb + item
    return re.sub(r'^([吃喝听看玩]?)的是(?=.)', r'\1', value)


def asks_instead_of_tells(text):
    # A dangling phrase like “我最喜欢听的那首歌” names no preference.
    return bool(_ASK.search(prose(text)) or _CATEGORY.fullmatch(text.strip(' 。！？!?')))


def confirms_previous(text):
    return bool(_CHECK.fullmatch(text))


# Only inherit a topic from an explicit open question. Never expand the user's
# words in saved evidence or chat messages, only the in-memory lookup string.
_WHO = r'(?P<person>我|你|八千代)(?:自己|平时|平常|最|更|特别|比较|一直|一般|还|都|也){0,4}'
_ATTITUDE = r'(?P<attitude>不(?:太|怎么|再)?(?:喜欢|爱)|不(?=[吃喝看听玩])|讨厌|最怕|喜欢|偏爱|爱)'
_DOMAINS = {'吃': ('食物', '美食'), '喝': ('饮料', '饮品'), '听': ('歌', '歌曲', '音乐'),
            '看': ('电影', '影片', '片子'), '玩': ('游戏',)}
_VERB = {label: verb for verb, labels in _DOMAINS.items() for label in labels}
_NOUN = r'(?:' + '|'.join(_VERB) + ')'
_WORK = re.compile(r'(?P<title>[看听玩]?《[^《》\r\n]{1,64}》)[这那](?:首歌|部电影|款游戏)')
_NAMED_TASTE = re.compile(
    r'(?P<verb>[吃喝看听玩])?的(?P<noun>' + _NOUN + r')(?:就是|是|叫作?|叫做)'
    r'(?P<item>《[^《》\r\n]{1,64}》|[\w·]{1,16})')
_TOPIC = r'(?P<verb>[吃喝看听玩])?(?:的?(?P<noun>' + _NOUN + '))?'
_RECALL = r'^(?:那|所以)?(?:(?:你|八千代)?(?:还记得|记得|记不记得|知道|还知道)[，, ]*)?'
_CATEGORY = re.compile(
    _RECALL + _WHO + _ATTITUDE + r'(?P<verb>[吃喝看听玩])?(?P<performer>你(?:唱|演唱|翻唱))?的'
    r'(?P<unit>那一?[首部款])?(?P<noun>' + _NOUN + r')'
    r'(?P<name>叫(?:什么|啥)(?:名字|名)?|名字(?:是|叫)?(?:什么|啥))?(?:来着)?(?P<end>[吗么嘛呢呀啊哦]*)')
_WHEN = r'(?:上次|上回|上一次|之前|以前|前几天|刚才|那天|昨天)'
_SAID = r'(?:(?:跟|向|对|和)[你我])?(?:说过|说了|说|提过|提到过|讲过|告诉过?[你我])[，, ]*'
_REPORTED_TASTE = re.compile(
    _RECALL + r'(?:我(?:不记得|忘了|忘记了)了?[，, ]+)?'
    + rf'(?:(?:{_WHEN})?(?P<speaker>我|你|八千代)(?:{_WHEN})?|{_WHEN}(?={_SAID}我))'
    + _SAID + r'(?P<owner>我|你|八千代)?')
_MENTIONED_TASTE = re.compile(r'(?:说过|提到过|提过|告诉过|讲过|说了|上次|上回|之前).{0,18}'
                               r'(?:喜欢|爱[吃喝听看玩]|讨厌|偏爱|不[吃喝听看玩])')
_QUESTION = re.compile(
    _RECALL + _WHO + _ATTITUDE + _TOPIC +
    r'(?P<your_song>你(?:唱|演唱|翻唱)?的?(?=(?:哪一?首|哪些|什么|啥)歌))?'
    r'(?:的?是?|有|都有|的是些)(?:什么|啥|哪(?:些|一?[部首款种个样])?)(?:类型的?|样的?|种类的?)?(?P<after>' + _NOUN +
    r')?(?:来着)?[吗么呢呀啊哦]*$')
_NEXT = re.compile(r'^(?:那|所以|换成)?(?:' + _WHO + ')?(?:有|最)?(?:' + _ATTITUDE + ')?' + _TOPIC +
                   r'的?(?:呢|吗|嘛)[呀啊哦]*$')
_LOOKUP = {'吃': '吃什么', '喝': '喝什么', '听': '听什么歌', '看': '看什么电影', '玩': '玩什么游戏', '': '什么'}
_REPEATED = re.compile(r'^((?:(?:你)?(?:还记得|记得|记不记得|知道))?(?:我|你|八千代)(?:平时|平常|自己|一般|还|也){0,3})'
                       r'(喜不喜欢|爱不爱|讨不讨厌|吃不吃|喝不喝|看不看|听不听|玩不玩)(.+)$')
_ANSWER_FOR_ME = re.compile(r'(?:那|换)?我(?:自己)?呢[呀啊嘛呢。！？，、,.!?~～\s]*')
_FOODS = r'(?:吃的|食物|甜点|甜品|点心|美食|东西)'
_HER_FOOD = re.compile(
    r'(?:(?:对了|那|请问|说说|我想知道|我很好奇|我想问问|如果只能选一样|只能选一个)[，, ]*){0,2}'
    r'(?:八千代[呀啊，, ]*你?|你|(?=最(?:爱|喜欢)吃))'
    r'(?:平常|平时|一般|通常|自己|最|更|特别|一直|都|最最){0,4}'
    rf'(?:(?:爱吃|喜欢吃|偏爱吃)(?:的是|的都有|的有)?(?:什么|啥|哪一种|哪样|哪些)(?:样的)?{_FOODS}?|'
    rf'(?:爱|喜欢|偏爱)(?:的(?!东西)|吃的){_FOODS}(?:是什么|是啥|是哪种|有哪些)|'
    rf'(?:爱|喜欢)(?:什么|哪种|哪一种)(?:样的)?(?!东西){_FOODS}|'
    rf'(?:有没有|有)(?:最|特别|一直|很)?(?:爱|喜欢|偏爱)吃的{_FOODS}?吗?)'
    r'[呀啊嘛呢哦吧啦，,？?！!。…~～ ]*(?:八千代[呀啊呢？?！!。…~～ ]*)?')
_OTHER_FOOD = re.compile(r'我(?:最|更|特别|很|平时|平常|也|一直|不)*(?:爱吃|喜欢吃|偏爱吃).{1,24}')
_YOUR_TURN = re.compile(r'那?你(?:自己)?呢[呀啊嘛哦？?！!。…~～ ]*')
_BRIEF_WHY = re.compile(r'(?:那|是)?(?:为什么|为啥|为什么呢|怎么说)[呀啊嘛呢哦？?！!。…~～ ]*')


def her_food_question(question, previous=''):
    """The public character's food preference and the listener's tastes have different owners."""
    if not question or len(question) > 120:
        return False
    if _HER_FOOD.fullmatch(question.strip()):
        return True
    parts = re.split(r'[，,。！!；;]\s*', question.strip().rstrip('。！!'))
    before = parts[-2] if len(parts) > 1 else previous.strip()
    return bool(_YOUR_TURN.fullmatch(parts[-1]) and _OTHER_FOOD.fullmatch(before))


def her_food_turn(question, previous=()):
    pair = paired_tastes(question)
    if pair:
        return pair[1] == '你喜欢吃什么'
    return (her_food_question(question, previous[-1] if previous else '')
            or bool(previous and _YOUR_TURN.fullmatch(question) and taste_lookup(question, previous) == '你喜欢吃什么'))


def _category_question(text):
    """Recognize ‘记得我喜欢的歌吗’ without broadening ‘我喜欢那首歌吗’."""
    clean = text.strip(' \t\n。？！?!~～')
    match = _CATEGORY.fullmatch(clean)
    if not match or match['person'] != '我':
        return ''
    if not (match['name'] or match['end'] or text.rstrip().endswith(('?', '？'))
            or re.search('记得|知道', clean[:match.start('person')])):
        return ''
    verb = _VERB[match['noun']]
    if match['verb'] and match['verb'] != verb:
        return ''
    if match['unit'] and match['unit'][-1] != {'听': '首', '看': '部', '玩': '款'}.get(verb):
        return ''
    if match['performer'] and verb != '听':
        return ''
    item = '你唱的哪首歌' if match['performer'] else _LOOKUP[verb]
    return '我' + match['attitude'] + item


def asks_for_work_name(question):
    """If the listener explicitly asks for a name, a genre alone cannot supply it."""
    match = _CATEGORY.fullmatch(question.strip(' \t\n。？！?!~～'))
    return bool(match and (match['name'] or match['unit']) and _VERB[match['noun']] in ('看', '听', '玩'))


def direct_question(text):
    """Normalize only the lookup, including 喜不喜欢 and 喝不喝 without punctuation."""
    category = _category_question(text)
    if category:
        return category
    check = re.fullmatch(r'(?:你|八千代)?(?:又|是不是)?忘(?:记|了|掉)了?(我.+?)了(?:吗|么|没|没有|[?？])[呀啊呢？?。 ]*',
                         text.strip())
    if check and (_QUESTION.fullmatch(check[1]) or TASTE.fullmatch(check[1])):
        return check[1] + '吗'
    match = _REPEATED.fullmatch(text.strip())
    if not match:
        return text
    verb = match[2].split('不')[1]
    if verb in ('吃', '喝', '听', '看', '玩'):
        verb = '喜欢' + verb
    return match[1] + verb + match[3].rstrip('吗么？?。 ') + '吗'


def named_counterpart(question, previous):
    """‘你爱吃松饼吗？’ followed by ‘那我呢？’ keeps the same object."""
    if not previous or not _ANSWER_FOR_ME.fullmatch(question.strip()):
        return ''
    last = direct_question(previous[-1]).strip()
    if not last.endswith(('吗', '吗？', '?', '？', '么')):
        return ''
    target = re.sub('^(?:你|八千代)(?:自己)?', '我', last.rstrip('吗么？?。 '))
    if target == last.rstrip('吗么？?。 ') or not TASTE.fullmatch(target) or asks_instead_of_tells(target):
        return ''
    if re.search(r'[你他她我]|以前|一起|上次|假如|假装|朋友|还记得|[“”「」]', prose(target)[1:]):
        return ''
    return target + '吗'


def reported_taste(text):
    """Resolve a past statement only for lookup. Never infer a taste from a shared event.

    None means ordinary speech. An empty result marks ambiguous attribution.
    """
    if len(text) > 128 or not _MENTIONED_TASTE.search(prose(text)):
        return None
    clean = text.strip(' \t\n。？！?!~～')
    match = _REPORTED_TASTE.match(clean)
    if match:
        owner = match['owner'] or match['speaker']
        query = direct_question(owner + clean[match.end():])
        if _QUESTION.fullmatch(query):
            return query
        # For a named taste keep the title, qualifiers and polarity, and look
        # for evidence on either side of the yes/no question.
        choice = query.rstrip('吗么嘛呀啊呢 ')
        if ((query != choice or text.rstrip().endswith(('?', '？')))
                and TASTE.fullmatch(choice) and not asks_instead_of_tells(choice)
                and not re.search(r'[他她]|朋友|一起|上次|之前|说过|[“”「」]', prose(choice))):
            return choice + '吗'
        return ''
    if re.search(r'(?:说过|提到过|提过|告诉过|讲过|说了)', prose(text)):
        return ''
    return None


def _single_lookup(question, previous=()):
    """Resolve a change of speaker, direction or medium within two user turns."""
    prior = None
    for line in (*previous[-2:], question):
        text = line.strip(' \t\n。？！?!~～')
        if her_food_question(text):
            prior = '你', False, '吃', False
            continue
        if prior == ('你', False, '吃', False) and _BRIEF_WHY.fullmatch(text):
            continue
        reported = reported_taste(line)
        direct_text = (_category_question(line) or text) if reported is None else reported
        direct = _QUESTION.fullmatch(direct_text) if len(direct_text) <= 48 else None
        match = direct or (prior and _NEXT.fullmatch(text))
        if not match or not any(match.groups()):
            prior = None
            continue
        nouns = {match['noun'], direct and direct['after']} - {None}
        media = {verb for verb, labels in _DOMAINS.items() if nouns.intersection(labels)}
        if match['verb']:
            media.add(match['verb'])
        if len(media) > 1:
            prior = None
            continue
        person, negative, domain, your_song = prior or ('', False, '', False)
        if match['person']:
            person = '我' if match['person'] == '我' else '你'
        if match['attitude']:
            negative = match['attitude'].startswith(('不', '讨厌', '最怕'))
        if media or direct and not text.startswith('那'):
            domain = next(iter(media), '')
            your_song = bool(direct and direct['your_song'])
        prior = person, negative, domain, your_song
    if prior:
        person, negative, domain, your_song = prior
        item = '你唱的哪首歌' if your_song and person == '我' else _LOOKUP[domain]
        return person + ('不喜欢' if negative else '喜欢') + item
    return ''


def paired_tastes(question):
    """Return (listener, character) only for two explicit questions about different people."""
    if not 4 <= len(question) <= 120 or '我' not in question or not ('你' in question or '八千代' in question):
        return ()
    parts = re.split(r'[？?，,。；;\n]+\s*', question.strip(' \t\n。？！?!~～'))
    if len(parts) != 2:
        return ()
    first, second = parts
    # “我喜欢吃布丁，你呢？” is a statement followed by one question.
    # Never turn its first half into a request to recall private information.
    if not (_QUESTION.fullmatch(first) or _HER_FOOD.fullmatch(first) or _category_question(first)):
        return ()
    a = _single_lookup(first)
    b = _single_lookup(second, (first,))
    if not a or not b or {a[:1], b[:1]} != {'我', '你'}:
        return ()
    return (a, b) if a.startswith('我') else (b, a)


def taste_lookup(question, previous=()):
    pair = paired_tastes(question)
    if pair:
        return pair[0]
    return _single_lookup(direct_question(question), previous)


def separate_requests(message):
    if '我' not in message or any(c in message for c in '“「『"‘'):
        return message
    masked = prose(message)
    points = []
    for part in _BOUND.finditer(masked):
        start = part.start()
        for match in _FOLLOWING.finditer(masked, start, part.end()):
            taste = TASTE.fullmatch(message[start:match.start()].strip())
            if not taste:
                continue
            obj = focus_object(taste['object'])
            if obj.startswith(('你', '听你', '的')) and not (NAMED_SONG.match(obj) and obj.endswith('》')):
                continue
            points.append(match.start())
            start = match.start()
    if not points:
        return message
    return '，'.join(message[left:right] for left, right in zip([0] + points, points + [len(message)]))
