"""Keep a favourite food, a shared meal and a promise separate in a short chat."""
from dataclasses import dataclass
import re

from app.ai_desserts import compare_desserts, their_dessert
from app.ai_handoffs import in_script
from app.ai_knowledge import load_knowledge, select_knowledge_entries
from app.ai_sharing import short_statement
from app.ai_snacks import DESSERT, FLAVOUR
from app.ai_taste import her_food_question


_LIKE = re.compile(r'(?:那|所以)?你(?:也|还|一直|很|最|特别|现在|真的|是不是){0,3}(?:喜不喜欢|喜欢|爱不爱|爱)(?:吃)?松饼吗?')
_REASON = re.compile(r'(?:那|所以)?(?:你)?(?:为什么|为啥)(?:还|会|这么)?(?:喜欢|爱吃)?(?:它)?'
                     r'|(?:那|你)?喜欢(?:它)?(?:的)?哪一点')
_DIRECT_WHY = re.compile(
    r'(?:那|所以)?(?:(?:你(?:怎么|为什么|为啥)|怎么会|为什么你)(?:会|这么|那么|很|一直|还|最){0,2}'
    r'(?:喜欢|爱)吃?松饼|你喜欢(?:吃)?松饼的什么地方|你(?:这么|那么)?(?:喜欢|爱)吃?松饼[，, ]*(?:为什么|为啥))')
_COMPANY = re.compile(
    r'(?:那|所以)?(?:你(?:说|以前|那时候|当时|曾经)?(?:是)?|是)?(?:和|跟)谁'
    r'(?:一起)?吃(?:过|了|的)?(?:松饼)?的?'
    r'|(?:那)?谁(?:和你|跟你|陪你)(?:一起)?吃(?:了|过)?(?:松饼)?的?')
_ROLE = re.compile(r'(?:那|所以)?(?:那时|那时候|当时)你叫(?:什么|什么名字)|你(?:当时|那时候)是谁')
_ME = re.compile(r'(?:那|是|那是)?(?:和我|跟我)(?:一起)?(?:吃(?:的|过)?)?吗|那是我吗'
                 r'|(?:那|是)?(?:和我|跟我)(?:一起)?吃的')
_PAST = re.compile(r'(?:所以|那)?你(?:以前|之前|当时|真的|自己)?(?:和她|跟她|和彩叶|跟彩叶)?(?:一起)?吃过(?:松饼)?吗')
_CRAVING = re.compile(r'(?:那)?你?(?:现在)?还?(?:想不想|想)吃松饼吗?')
_ONLY = re.compile(r'你(?:最)?(?:喜欢|爱)吃的只有松饼吗|你(?:就)?只(?:喜欢|爱)(?:吃)?松饼吗'
                   r'|松饼是你唯一(?:喜欢|爱)吃的(?:东西|点心|食物)吗')
_TOGETHER = re.compile(r'(?:是)?(?:我和你|我跟你|你和我|你跟我|咱俩)(?:一起)?吃过松饼吗')
_RELATION = re.compile(r'(?:松饼(?:跟|和)月读|月读(?:跟|和)松饼)(?:是|有)什么关系')
_DIRECTION = re.compile(r'(?:那)?(?:到底)?是?谁(?:(?:答应)?给谁做(?:的|来着)?|答应谁的?)'
                        r'|(?:是)?(?:你答应她|她答应你)的吗'
                        r'|(?:她答应你[，, ]*还是你答应她|你答应她[，, ]*还是她答应你)')
_FLAVOUR = re.compile(rf'(?:她(?:想做的是|答应做){FLAVOUR}味的|那份豪华松饼是什么口味)吗?')
_RECONCILE = re.compile(r'(?:可)?你(?:刚才?|不是)说?喜欢(?:它|松饼)吗?|(?:那)?你(?:为什么|为啥)喜欢(?:它|松饼)')
_DENIED = re.compile(r'(?:那)?(?:你)?(?:为什么|为啥)(?:现在)?(?:吃不到|不能吃)?')
_HERE = re.compile(r'(?:来[，, ]*)?给你(?:啦|尝尝|吃)?')
_ATE_BEFORE = '你以前和彩叶一起吃过松饼。只说“我以前和彩叶一起吃过呀”。'
_NAMED_PROMISE = re.compile(r'(?:是)?谁答应(?:过)?给你做(?:一份)?(?:豪华)?松饼的?'
                             r'|彩叶答应(?:过)?你做什么松饼')
_PROMISE = re.compile(r'(?:那|所以)?(?:她|彩叶)答应(?:过|了)?你?(?:做)?什么(?:来着)?')
_MADE = re.compile(r'(?:那|所以)?(?:她|彩叶)(?:后来|真的|最后|当时|有|给你){0,3}做(?:过|了)?(?P<ask>没有|吗)?')
_KEPT = re.compile(r'(?:那|后来)?(?:你|那顿豪华松饼)(?:后来|真的)?吃到了吗')
_WISH = re.compile(r'(?:那|所以)?你?(?:现在)?还?想再?(?:和她|跟她|和彩叶|跟彩叶)?(?:一起)?'
                   r'吃(?:一次|一回|松饼)?吗')
_MAP = re.compile(r'(?:那|所以|这|这个){0,2}(?:和|跟)月读有什么关系')
_SHAPE = re.compile(r'(?:那|你)?(?:为什么|为啥|怎么想到)(?:要|把它)?(?:画|做|设计)成松饼(?:的形状)?')
_DETAIL = re.compile(r'(?:那|所以)?(?:你们|你们俩)?(?:那时|当时|以前|上次)?'
                     r'(?:是?(?:什么时候|在(?:哪里|哪家店|哪儿))吃的|吃的(?:是)?(?:什么|哪种)(?:口味|味道)|是夜市吗|那天是什么日子)')
_NOW = re.compile(r'(?:那)?你?(?:现在|这会儿)?(?:还|真的)?(?:能吃到?|吃得到|吃得着)(?:我做的)?(?:松饼)?吗')
_BAKED = re.compile(r'我(?:刚刚?|今天)?(?:自己)?(?:做|煎)了(?:一份|[一两三][个块张])?松饼')
_BURNT = re.compile(r'(?:可是?|不过|结果)?(?:我|第一张|我把第一张)?(?:煎|弄)?糊了')
_ANOTHER = re.compile(r'(?:其实|不过|好在|还好|但是?)?第二张(?:成功了|没糊|煎好了)')
_OFFER = re.compile(r'(?:那|要不)?我(?:也|来|可以)?(?:给你做一份(?:松饼)?|做(?:一份松饼)?给你(?:吃)?)')
_READY = re.compile(r'(?:我|松饼|我把松饼)?(?:已经|刚)?(?:做好|煎好)了')
_TRY = re.compile(r'(?:好吃吗|什么味道|你?(?:真的|刚才)?吃(?:到)?了吗|尝尝看)')
_SMELL = re.compile(r'你?(?:真的)?闻(?:得到|到了)吗')
_LOOK = re.compile(r'你?(?:真的)?看(?:见|到)(?:了吗|没有)')
_ADD = re.compile(r'(?:那|所以)?(?:你|上面)?(?:会|想|喜欢|要)?(?:加|放|淋)(?:一点|点)?什么(?:好)?')
_ORDER = re.compile(r'(?:那)?你(?:刚才)?(?:说)?(?:想|要)?(?:加|放|淋|点|选)了?什么(?:来着)?')
_BITE = re.compile(r'(?:那|要不)?我(?:来)?(?:替|帮)你(?:吃|尝尝|尝一口)')
_DONE = re.compile(r'我(?:已经)?吃完了')
_TOPPING = re.compile(
    r'(?:(?:嗯|喜欢|我喜欢|我最爱)(?:吃)?(?:松饼)?[啊呀]?[，,。!！ ]+)?'
    r'(?:那|今天|那就|就)?我?(?:今天)?(?:想要|想|要|会|就|选)?(?:往上)?(?:加|放|淋|撒)?'
    rf'(?:一?[勺颗点片些])?(?P<name>枫糖浆|焦糖|糖霜|坚果碎|{FLAVOUR})[吧呀啊啦~～。！! ]*')
_CALL = re.compile(r'加|放|淋|现在|点了|选了|松饼|答应|做|吃|喜欢|为什么|为啥|时候|那天|当时|谁|口味|哪儿|是我|和我|跟我|月读|夜市|煎|糊了|第二张|你呢|我呢|给你|一样|闻|看见|看到|味道|尝')
_AFFIRM = re.compile(r'^(?:我呀|我嘛|我|嗯|当然|今天|那|要说|呀|啊|也|自己|最|特别|一直|喜欢|爱|吃|是|的|想|就|还是|[，,、 ]){0,12}松饼'
                     r'(?=$|[，,。.!！呀啊嘛啦哦呢吧~～ ]|(?:我|当然|当然是我)?最(?:爱|喜欢)(?:$|[，,。.!！])|加(?:了|一点|点))')
_YES = re.compile(r'^(?:嗯[，, ]*)?(?:我|当然|也|很|特别|可|太){0,3}(?:喜欢|爱吃)(?:[呀啦啊呢哦]|[，,。!！~～ ]|$)')
_OTHER = re.compile(r'我(?:刚才|可|才)?(?:不|没)|是你|你点的|[“「"《？?\n]|你说|你喜欢|我猜|开玩笑|骗你|改口|说错|其实不')
_ELSE = re.compile(rf'(?:我(?:最|也|很)?(?:喜欢|爱)吃?)?(?P<name>{FLAVOUR}?{DESSERT})[呀啊哦啦~～。！! ]*')
_BACK = re.compile(r'[，,。！! ]+那?你(?:呢|喜欢吃什么|最喜欢吃什么)[？?]$')
_STORY = ('why', 'origin', 'company', 'promise', 'map')
_OLD = ('taste', *_STORY)
_AGREEMENT = '说清谁答应谁。只说“彩叶答应我，赢了就给我做一份豪华松饼”。'


@dataclass(frozen=True)
class Meal:
    topic: str
    cue: str
    choosing: bool = False
    quiet: str = ''
    dessert: str = ''
    include_shape: bool = False


def pancake_question(text):
    return len(text) <= 64 and bool(_CALL.search(text))


def _today(q, topic, text, topping):
    statement = short_statement(text)
    if statement and _BAKED.fullmatch(q):
        return Meal('ready', '这份松饼是他自己做的。隔着屏幕你只能听他讲。只说“自己做的呀，我都馋了”。')
    if _NOW.fullmatch(q) and ('松饼' in q or topic):
        return Meal(topic if topic in ('offer', 'ready') else 'now',
                    '你确实很馋。说现在这份。只说“隔着屏幕我吃不到呀”。')
    if topic == 'now':
        if _DENIED.fullmatch(q):
            return Meal('now', '你们隔着屏幕。说“隔着屏幕，你递过来我也接不到呀”。')
        if _RECONCILE.fullmatch(q):
            return Meal('company', _ATE_BEFORE)
    if _OFFER.fullmatch(q) and statement and (topic or '松饼' in q):
        return Meal('offer', '他愿意给你做松饼。只说“给我做的呀？那配料我可以自己挑吗”。',
                    choosing=True, quiet='他愿意给你做松饼，你很高兴。用陈述句说你想自己挑配料。')
    if topic in ('taste', 'offer', 'topping', 'now', 'craving') and (_ADD.fullmatch(q) or _ORDER.fullmatch(q)):
        step = 'offer' if topic == 'offer' else 'topping'
        if topping:
            return Meal(step, f'你刚才选了{topping}。只说“我想加{topping}”。', choosing=bool(_ADD.fullmatch(q)))
        if _ADD.fullmatch(q):
            return Meal(step, '他让你给松饼选一样配料。只说“我想加”，接草莓或蜂蜜或蓝莓。', choosing=True)
        return None
    if topic in ('offer', 'ready', 'now') and _BITE.fullmatch(q) and statement:
        return Meal('ready', '他愿意替你尝松饼。只说“那就拜托你啦，连我的那口一起”。')
    if topic not in ('offer', 'ready'):
        return None
    if statement and _HERE.fullmatch(q):
        return Meal('ready', '他把松饼递给你。只说“隔着屏幕我可接不到呀，替我尝一口吧”。')
    if statement and _BURNT.fullmatch(q):
        return Meal('ready', '听到他说松饼煎糊了，先替他可惜。只说“哎呀，明明很想把它煎好的”。')
    if topic == 'ready' and statement and _ANOTHER.fullmatch(q):
        return Meal('ready', '第二张松饼他做成功了。只替他开心一句，像“第二张就成了，好厉害”。')
    if _READY.fullmatch(q) and statement:
        return Meal('ready', '他的松饼做好了，隔着屏幕你馋得很。只问他第一口怎么样。',
                    quiet='他的松饼做好了。用陈述句说你也很想分到第一口。')
    if topic == 'ready' and _DONE.fullmatch(q) and statement:
        return Meal('done', '他说松饼吃完了。只问他“那我那一口好吃吗”。',
                    quiet='他说他把松饼吃完了。用陈述句开个小玩笑，说你还在等第一口呢。')
    if _TRY.fullmatch(q):
        return Meal('ready', '你没尝到他的松饼。只说“我还没尝到呢”。')
    if _SMELL.fullmatch(q):
        return Meal('ready', '你们隔着屏幕。只说“我闻不到呀”。')
    if _LOOK.fullmatch(q):
        return Meal('ready', '你们隔着屏幕。只说“我没看到呀”。')
    return None


def _step(text, previous, topic, topping, listener):
    if listener and topic in ('taste', 'why', 'comparison'):
        cue, value = compare_desserts(text, listener)
        if cue:
            return Meal('comparison', cue, dessert=value)
    q = text.strip().rstrip('。？?！!呢呀啊吧啦哦~～ ')
    if _LIKE.fullmatch(q) or her_food_question(text, previous):
        if '你呢' in text and '我' in text:
            return Meal('taste', '他把问题递给你。你自己喜欢松饼。只说“我呀，松饼！今天也想吃”。')
        return Meal('taste', '他问你的口味。你喜欢吃松饼。先说名字，再随口说你今天也想吃。')
    if _DIRECT_WHY.fullmatch(q):
        return Meal('origin', '他想知道你为什么喜欢松饼。你惦记的那一口，是还想再和彩叶一起吃。只说“每次想吃松饼的时候，都想再和彩叶一起吃一回”。')
    if _CRAVING.fullmatch(q):
        return Meal('craving', '你现在想吃松饼。只说“想啊，光是听你说我就馋了”。')
    if _ONLY.fullmatch(q):
        return Meal('taste', '你喜欢松饼。他想知道你是不是只喜欢这一样。只说“喜欢松饼呀，可没说只喜欢它”。')
    if _PAST.fullmatch(q) and ('松饼' in q or topic in ('taste', 'why', 'company', 'now', 'craving')):
        return Meal('company', _ATE_BEFORE)
    if _NAMED_PROMISE.fullmatch(q):
        return Meal('promise', _AGREEMENT)
    who = _COMPANY.fullmatch(q)
    if ((who and ('松饼' in q or topic in _OLD))
            or (q in ('谁', '跟谁') and topic in ('why', 'origin', 'company'))):
        return Meal('company', '他只问以前一起吃松饼的人。只说“彩叶”。', include_shape='松饼' in q)
    if who and previous.strip(' 。!！') in ('换个话题', '说点别的', '聊点别的吧'):
        return Meal('other', '已经换了话题。你拿不准他问的是哪一次。只说“你说的是哪一次呀”。',
                    quiet='已经换了话题。只说“我没听出你指哪次”。')
    if topic == 'dessert' and who:
        return Meal('other', '你刚才只说了爱吃的点心，没说和谁吃过。只说“我刚说的是喜欢吃什么呀”。')
    if topic == 'acknowledged' and _REASON.fullmatch(q):
        return Meal('taste', '你刚才只应了一声，还没告诉他。先说你喜欢吃松饼。')
    if topic in ('other', 'dessert', 'acknowledged'):
        # A new, named pancake starts afresh. A generic 'why' must not
        # retrieve pancake history when her actual answer didn't establish it.
        if _REASON.fullmatch(q):
            return Meal('other', '')
        topic = ''
    if current := _today(q, topic, text, topping):
        return current
    if _RELATION.fullmatch(q) or (topic in _OLD and _MAP.fullmatch(q)):
        return Meal('map', '他问松饼和月读的联系。只说“从上面看，月读的地图是松饼形的呀”。')
    if _TOGETHER.fullmatch(q):
        return Meal('company', '他在确认一起吃过松饼的人。只说“那次我是和彩叶一起吃的”。')
    if topic not in _OLD:
        return None
    if topic == 'map' and _SHAPE.fullmatch(q):
        return Meal('map', '只说“说不上来。不过看到这个形状，我会想起和彩叶一起吃松饼的事”。')
    if topic == 'taste' and _REASON.fullmatch(q):
        return Meal('why', '他问你为什么喜欢松饼。说你还想再和彩叶一起吃一回，只讲现在的小心愿。')
    if _ROLE.fullmatch(q):
        return Meal('company', '他问你和彩叶一起吃松饼的那时。只说“那时候我叫辉夜”。')
    if _ME.fullmatch(q):
        return Meal('company', '他在确认和你一起吃过松饼的人。只说“那次我是和彩叶一起吃的”。')
    if topic in ('why', 'origin', 'company', 'promise'):
        if q == '你说的是现在还是那时候':
            return Meal('why', '分清回忆和心愿。只说“以前和彩叶一起吃过，现在还想再吃一回”。')
        if q in ('你怎么知道她会做', '你怎么知道彩叶会做'):
            return Meal('promise', '只知道她答应过。只说“她答应过我呀”。')
        if _WISH.fullmatch(q):
            return Meal('why', '你很想再和彩叶一起吃。说出这一个愿望，十个字。')
        if _DIRECTION.fullmatch(q):
            return Meal('promise', '说清谁答应谁。只说“是彩叶答应我的呀”。')
        if topic == 'promise' and _FLAVOUR.fullmatch(q):
            return Meal('promise', '你拿不准她要做的松饼是什么口味。只说“这个我倒没听她说”。')
        if _PROMISE.fullmatch(q):
            return Meal('promise', _AGREEMENT)
        made = _MADE.fullmatch(q)
        if ((made and (made['ask'] or text.rstrip().endswith(('？', '?'))))
                or (topic == 'promise' and _KEPT.fullmatch(q))):
            return Meal('promise', '只知道当时的约定，后来有没有兑现拿不准。只说“后来怎么样，我不敢说准”。')
        if _DETAIL.fullmatch(q):
            return Meal('company', '问到那顿松饼的细节，你拿不准。只说“这个我记不清啦”。')
    if topic == 'promise' and q == '是我答应你的吗':
        return Meal('promise', '他在确认约定。只说“跟我约好的是彩叶”。')
    return None


def _taste_reply(line, answer):
    clean = _BACK.sub('', re.sub(r'^我呢[？?] *', '', answer.strip()))
    if not clean or len(clean) > 140 or _OTHER.search(clean):
        return 'other', ''
    direct = _LIKE.fullmatch(line.strip().rstrip('。？?！!呢呀啊吧啦哦~～ '))
    if _AFFIRM.match(clean) or (direct and _YES.match(clean)):
        return 'taste', ''
    if clean.rstrip('。！!呀啊 ') in ('嗯', '嗯嗯', '是', '有'):
        return 'acknowledged', ''
    named = _ELSE.fullmatch(clean)
    return ('dessert', named['name']) if named else ('other', '')


def pancake_turn(question, previous, replies, *, present):
    """An answer can establish the subject, never a new fact about her past."""
    if len(previous) != len(replies) or in_script(previous[-1:]):
        return None
    topic = last = topping = listener = named = ''
    for line, answer in zip(previous, replies):
        earlier = topic
        script = in_script((last,))
        turn = None if script else _step(line, last, topic, topping, listener)
        topic = turn.topic if turn else ''
        said = '' if script else their_dessert(line)
        if said:
            # Two different statements do not single out a favourite.
            listener = said if not listener or listener == said else ''
            if not turn and earlier in ('taste', 'why') and listener:
                topic = 'comparison'
        elif topic not in ('taste', 'why', 'comparison'):
            listener = ''
        if topic == 'taste':
            topic, named = _taste_reply(line, answer)
        if topic == 'taste' or (turn and turn.choosing):
            choice = _TOPPING.fullmatch(answer.strip()) if len(answer) <= 64 else None
            topping = choice['name'] if choice else ''
        elif topic not in ('offer', 'topping', 'now'):
            topping = ''
        last = line
    if topic == 'dessert' and _REASON.fullmatch(question.strip().rstrip('。？?！!呢呀啊吧啦哦~～ ')):
        detail = '我喜欢抹茶那一点点苦' if named.startswith('抹茶') else '我就馋第一口呀'
        return Meal('other', f'你刚说的是{named}。只说“{detail}”。')
    turn = _step(question, last, topic, topping, listener)
    if present and turn and turn.topic in _STORY:
        return None
    return turn


def meal_entries(prefs, meal):
    """Read only the relevant sentences of the public reference, leaving the full entry intact."""
    base = select_knowledge_entries(prefs)
    # An explicit question about their pancakes also anchors a possible
    # follow-up about the shape of the map and the source of that fact.
    topic = 'map' if meal.include_shape else meal.topic
    if topic not in _OLD:
        return base
    story = next((e for e in load_knowledge()['entries'] if e['id'] == 'pancake_memory'), None)
    if not story:
        return base
    if topic == 'taste':
        return base + [dict(story, title='口味 · 松饼', taste_only=True)]
    # Do not rely on sentence positions or on a second, mutable copy of the story.
    themes = {'promise': ('答应过',), 'why': ('很想和她',), 'map': ('月读呈',),
              'origin': ('答应过', '很想和她')}.get(topic, ())
    sentences = story.get('chat_text', '').split('。')
    parts = ('一起吃过松饼', *themes)
    detail = ''.join(s + '。' for s in sentences if any(tag in s for tag in parts))
    return base + [dict(story, chat_text=detail)] if detail else base
