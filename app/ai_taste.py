"""Recognise a personal taste without swallowing an adjacent request."""
from dataclasses import dataclass, replace
import re

from app.ai_calls import NAME
from app.ai_experiences import clauses, prose
from app.ai_turn import addressed_question, titles, without_titles


REMEMBER_NAMES = frozenset(('remember', 'リメンバー'))
REMEMBER_KEYS = frozenset('taste/' + name for name in REMEMBER_NAMES)


# An open question can identify a category. Its actual wording, choices or
# examples must never supply the object of the user's preference.
_QUESTION_LEAD = re.compile(r'^(?:好[呀啊吧哇]?|行[呀啊吧]?|嗯嗯?|那我(?:就)?先(?:来|问)|换我啦)[，,。！!~～\s]+')
_TASTE_QUESTION = re.compile(
    r'(?:那|所以|对了)?[，, ]*(?:你)?(?:平时|平常|一般|一直)?(?:最)?(?:喜欢|爱)'
    r'(?:的|的是)?(?:(?:看(?:的|的是)?)?(?P<watch>哪一?部(?:电影|片子)|(?:什么|哪种|哪类|啥)(?:类型的?)?(?:电影|片子)|'
    r'(?:那?一?部)?电影(?:是(?:什么|哪一?部)|叫什么(?:名字)?))|'
    r'(?:听(?:的|的是)?)?(?P<listen>哪一?首(?:歌曲?|音乐)|(?:些什么|什么|哪种|哪类|啥)(?:类型的?)?(?:音乐|歌曲?)|'
    r'(?:那?一?首)?歌曲?(?:是(?:什么|哪一?首)|叫什么(?:名字)?)|(?<=听)(?:什么|啥))|'
    r'(?:玩(?:的|的是)?)?(?P<play>哪一?款游戏|(?:什么|哪种|哪类|啥)(?:类型的?)?游戏|'
    r'(?:那?一?款)?游戏(?:是(?:什么|哪一?款)|叫什么(?:名字)?))|'
    r'(?P<eat>吃(?:什么|啥)|吃?(?:什么|哪种|啥)(?:食物|甜品|甜点|点心|美食)|(?:吃的)?(?:食物|甜品|甜点|点心|美食)是什么)|'
    r'(?P<drink>喝(?:什么|啥)|喝?(?:什么|哪种|啥)(?:饮料|饮品)|(?:喝的)?(?:饮料|饮品)是什么))'
    r'[呢呀啊哇嘛？? ]*')
_TASTE_VERB = {'watch': ('看', 'film'), 'listen': ('听', 'music'), 'play': ('玩', 'game'),
               'eat': ('吃', 'food'), 'drink': ('喝', 'food')}
_YOU = rf'(?:你|{NAME})'
_ASK_SAME_TASTE = (rf'(?:(?:那|换)?{_YOU}(?:自己|最喜欢的?)?[呢呐]|(?:那)?(?:换|轮到|该){_YOU}(?:来)?[了啦])'
                   r'[？?。！!呀啊~～ ]*')
_BACK_TO_YOU = re.compile(r'[，,。.！!\s]*' + _ASK_SAME_TASTE + '$')
_NO_PICK = re.compile(r'(?:我)?(?:还|也|先)?(?:不知道|没想好|没想过|不确定|想不起来|不说|保密|选不出来)[呀啊呢啦了]*')
_SONG_DETAIL = re.compile(
    r'(?P<song>《[^《》\r\n]{1,40}》|remember|リメンバー)[，,。 ]+'
    r'(?:我)?(?:尤其|特别|很|最|挺|真|就|真的|尤其是|我最){0,2}(?:喜欢|爱听|爱)'
    r'(?:它的|那段|那个|那句|里面的|开头的|最后的|的){0,2}(?:副歌|前奏|间奏|尾奏|转音|高音|结尾|和声|歌词|旋律|那句)', re.I)
FILM_GENRE = r'(?:喜剧|爱情|悬疑|科幻|动画|推理|动作|恐怖|惊悚|奇幻|冒险|剧情|纪录|文艺|战争|历史)(?:片|电影)?'
_SHORT_ANSWER = {
    'watch': re.compile(FILM_GENRE),
    'listen': re.compile(r'民谣|摇滚乐?|爵士乐?|古典(?:音乐|乐)|轻音乐|流行(?:音乐|乐|歌曲?)|纯音乐|钢琴曲|电子乐|说唱|蓝调|交响乐'),
    'play': re.compile(r'(?:解谜|益智|策略|角色扮演|模拟经营|动作|冒险|竞速|休闲|合作|独立)游戏'),
    'eat': re.compile(r'(?:原味|蓝莓|草莓|枫糖|蜂蜜|巧克力|奶油|抹茶|香草|芒果)?'
                      r'(?:松饼|蛋糕|布丁|饼干|面包|冰淇淋)|寿司|披萨|拉面|火锅|饺子|炸鸡|巧克力|咖喱饭'),
    'drink': re.compile(r'(?:冰|热|无糖|少糖)?(?:咖啡|拿铁|美式|奶茶|红茶|绿茶|乌龙茶|白茶|花茶|可乐|汽水|'
                        r'柠檬水|柠檬茶|气泡水|果汁|牛奶|豆浆|可可|白开水|水)'),
}


# An order made today and a usual preference often occur in reverse order.
# Only the closed food/drink vocabulary above can supply a value here. A
# question, a friend's words, or a correction we cannot parse ends the scan.
_MEAL_RECALL = re.compile(
    r'(?:对了|那|所以)?[，, ]*(?:你(?:还)?(?:记得|记不记得))?(?P<before>刚才|刚刚|之前)?我'
    r'(?P<said>(?:刚才|刚刚|刚|之前)?说过?)?(?P<when>今天|这次|这回|刚才|刚刚|平时|平常|一般)?'
    r'(?:说过?)?(?:最?想|更?爱|更?喜欢|要|会|决定)?(?:选|挑|点|买)?(?:了|的)?'
    r'(?P<verb>[吃喝])?(?:的|的是|了|是)?(?P<thing>什么|啥|哪一?[种杯块份]|哪种饮料|哪种甜点)'
    r'(?:来着|呢|呀|吗|啊)?[？?。！! ]*')
_USUAL_MEAL = re.compile(
    r'(?:我)?(?:平时|平常|一般)(?:更|比较|一直|还是|也)?(?:爱|喜欢|习惯|都)?(?P<verb>[喝吃])(?:的是)?(?P<value>.+)')
_MEAL_PICK = re.compile(
    r'(?:(?:我(?:的话)?)(?:今天|这次|这回|刚才|刚刚)?|(?:今天|这次|这回|刚才|刚刚)我?)'
    r'(?:就|还是|会|决定|想|要)?(?:选|挑|点|买|改成|换成|来|(?=[喝吃]))(?:了|的是)?'
    r'(?P<verb>[吃喝])?(?:一[杯块份])?(?P<value>.+)')
_CHANGE_TASTE = re.compile(r'(?:我)?(?:今天|这次|这回)我?(?:是|只|就是)?(?:想|要)?换(?:一?个口味|换口味|换味道)')
_ON_WAY = r'(?:在)?(?:(?:回家|放学|下班|回去|回来|上学|上班)的?)?路上'
_CUP = re.compile(r'(?:(?:' + _ON_WAY + r'[，, ]*)?我|我' + _ON_WAY + r')'
                  r'(?:刚刚?|刚才|还|顺便|顺手)?(?:买|点)了一?杯(?P<drink>' + _SHORT_ANSWER['drink'].pattern + r')')
_TOPPING = re.compile(r'(?:那|来|[，, ]){0,3}(?:你(?:来)?猜(?:猜|一猜)?|猜猜)(?:看)?'
                      r'我(?:还|又|自己)?(?:在里面|往里面|往里)?加了(?:点|些)?(?:什么|啥)(?:东西|料)?[呢呀啊？?！!。~～ ]*')
_REPORTED_MEAL = re.compile(
    r'(?P<who>同桌|朋友|室友|同事|同学)(?:刚刚?|刚才)?(?:说|告诉我)[，,：: ]*'
    r'[“「"]我?(?:今天|这次|这回)(?:想|要|决定)?(?P<verb>[吃喝])(?P<value>[^“”「」"\n]+?)[。！!]?[”」"][。！! ]*')


def _cup(text):
    return _CUP.fullmatch(text.strip().rstrip('。！!~～呢啊啦 '))


def topping_guess(question, previous):
    """The listener actually bought the drink and is inviting one guess."""
    if previous and _TOPPING.fullmatch(question) and (cup := _cup(previous[-1])):
        return '你刚才在聊' + cup['drink'] + '。他请你猜加了什么。只用“我猜”说出一种配料。'
    return ''


def _meal_clauses(text):
    # A missing comma can directly join a habit and “今天想换个口味”.
    text = text.strip('。！! ')
    parts = re.split(r'[，,。.！!\s]+', text)
    if len(parts) == 1:
        for split in re.finditer(r'今天|这次|这回', text):
            if split.start() and _CHANGE_TASTE.fullmatch(text[split.start():]):
                return [text[:split.start()], text[split.start():]]
    return parts


def _meal_subject(text):
    return re.sub(r'^(?:不过|但是|可是|但|那|其实)', '', text)


def recent_meal_choice(question, neighbours):
    """Resolve only the speaker's explicit choice, without learning it."""
    ask = _MEAL_RECALL.fullmatch(question.strip())
    if not ask or not neighbours or not (ask['when'] or ask['before']):
        return ''
    usual = ask['when'] in ('平时', '平常', '一般')
    if not usual and not (ask['said'] or any(w in question for w in (
            '记得', '刚', '选', '点了', '挑', '买了', '来着'))):
        return ''  # “我今天想吃什么？” may be an invitation to guess.
    verb = ask['verb']
    if not verb:
        verb = ('喝' if '杯' in ask['thing'] or '饮料' in ask['thing'] else
                '吃' if '块' in ask['thing'] or '甜点' in ask['thing'] else '')
    if not verb:
        return ''
    allowed = _SHORT_ANSWER['drink' if verb == '喝' else 'eat']
    # Resolve a single attributed quote without treating the quoted “我”
    # as the speaker. Do not generalise beyond this exchange.
    neighbours = neighbours[-2:]
    quote = _REPORTED_MEAL.fullmatch(neighbours[-1].strip())
    reported = quote['who'] if quote and quote['verb'] == verb and allowed.fullmatch(quote['value']) else ''
    if reported:
        neighbours = neighbours[:-1]
    choices = {}
    changed = False
    for text in reversed(neighbours):
        if len(text) > 96:
            break
        parts = _meal_clauses(text)
        found = []
        change = False
        for part in parts:
            part = _meal_subject(part)
            if _CHANGE_TASTE.fullmatch(part):
                change = True
                continue
            habit = _USUAL_MEAL.fullmatch(part)
            item = habit or _MEAL_PICK.fullmatch(part)
            if (not item or item['verb'] not in (verb, None) or not allowed.fullmatch(item['value'])):
                break
            found.append((bool(habit), item['value']))
        else:
            changed |= change
            for habitual, value in reversed(found):
                choices.setdefault(habitual, value)
            continue
        break
    if usual in choices:
        fact = ('他问的是平时的口味。他自己说过平时喜欢' + verb if usual else '他问的是这一次的选择。这次他选了')
        return fact + choices[usual] + '。你是回答他的人。只告诉他那样东西的名字，不说别的。'
    if not usual and changed and choices.get(True):
        return '他今天想换口味，还没说最后选了什么。只用一句陈述句告诉他你记得他想换个口味。说完就停。'
    if not usual and reported:
        return ('上一句他转述了' + reported + '的选择。那是他的' + reported + '想' + verb +
                '的。只解释那是他' + reported + '的选择，不猜他自己怎么选。用“你”称呼听众。')
    return ''


_DRINK_NOW = re.compile(
    r'(?:那|要是|如果|让你|请你|你|现在|此刻|今天|这次|就|来|[，, ]){0,7}'
    r'(?:(?:选|挑|点|买)一?杯?(?:饮料|喝的)[，, ]*)?你(?:自己)?(?:今天|现在|此刻)?'
    r'(?:会|最|更|比较|就){0,2}(?:想喝|要喝|想点|想来一杯)(?:点|杯|一杯)?(?:什么|哪一种|哪一杯|哪种)(?:饮料|喝的)?')
_OWN_DRINK = re.compile(
    r'(?:那|这次|现在|我|就|只|[，, ]){0,5}(?:想听听?|问的是|想知道)你自己的(?:看法|选择|意见|口味|想法)')
_HER_DRINK = re.compile(r'我(?:啊|呢|其实|就|现在|今天|这会儿|还是|更|[，, ]){0,5}'
                        r'(?:会选|选|想喝|想来|会挑|挑|要|来|点)(?:一?杯)?'
                        r'((?:冰|热|冰镇|加冰的|黑糖|珍珠|焦糖|海盐|燕麦|茉莉|柠檬|蜂蜜|桃子|香草){0,3}'
                        + _SHORT_ANSWER['drink'].pattern + r')(?=[。，！!啊呀吧呢, ]|$)')


def drink_exchange(question, previous, reply):
    """Take turns choosing a drink. Today's order does not overwrite a preference."""
    def plain(text):
        return text.strip('。！？!?~～呀啊呢吧 ')

    def chosen(text):
        item = _MEAL_PICK.fullmatch(plain(text))
        if item and item['verb'] != '吃' and _SHORT_ANSWER['drink'].fullmatch(item['value']):
            return item['value']
        return ''

    current = plain(question)
    if not current or len(current) > 96:
        return ''
    if _DRINK_NOW.fullmatch(current):
        return '这次轮到你自己点饮料。只选一杯你现在想喝的，说出名字和你喜欢的味道。不讲往事，不替听众选。'
    if _cup(question) and '路上' in question:
        return '他在路上买到了喝的。你也有一点馋。只说你自己的口味。'
    if not previous:
        return ''
    last = plain(previous[-1])
    if _OWN_DRINK.fullmatch(current) and _DRINK_NOW.fullmatch(last):
        pick = _HER_DRINK.match(reply.strip())
        if pick and not re.search(r'[？?]|不选|改成|改点', reply):
            return '他在确认你自己喜欢喝什么。你刚才选了' + pick[1] + '。只说你喜欢它的哪点味道，不编经历。'
        return '他想听你自己会选什么饮料。选一种，直接说出口味，不讲往事。'
    if chosen(current) and (_DRINK_NOW.fullmatch(last) or (
            len(previous) >= 2 and _OWN_DRINK.fullmatch(last) and _DRINK_NOW.fullmatch(plain(previous[-2])))):
        return '他也挑好了自己想喝的那杯。只聊聊你觉得这杯饮料什么味道，一句口语，不用比喻。'
    parts = _meal_clauses(current)
    if len(parts) == 2 and _CHANGE_TASTE.fullmatch(parts[1]):
        usual = _USUAL_MEAL.fullmatch(_meal_subject(parts[0]))
        today = chosen(last)
        if (usual and today and usual['value'] != today and usual['verb'] == '喝'
                and _SHORT_ANSWER['drink'].fullmatch(usual['value'])):
            return ('今天他想换换口味，选了' + today + '。平时爱喝' + usual['value'] +
                    '。你支持他偶尔换口味。用十个字以内的一句陈述句，赞成他换着喝。')
    return ''


@dataclass(frozen=True)
class TasteAnswer:
    verb: str
    scope: str
    value: str
    evidence: str
    back: bool
    detail: bool = False

    @property
    def preference(self):
        return '我喜欢' + self.verb + self.value


def short_taste_answer(question, answer):
    """Only suggest a mild preference. No ranking, negative inference or yes/no completion."""
    if len(question) > 72 or len(answer) > 64:
        return None
    ask = _TASTE_QUESTION.fullmatch(_QUESTION_LEAD.sub('', question.strip()))
    if not ask:
        return None
    # A title may itself ask “那你呢”. Only a complete suffix outside it
    # hands the question back. Keep the exact prefix for a possible review.
    typed = answer.strip()
    handoff = _BACK_TO_YOU.search(prose(typed))
    evidence = typed[:handoff.start()] if handoff else typed
    back = bool(handoff)
    value = evidence.rstrip('。！!~～').strip()
    category = ask.lastgroup
    verb, scope = _TASTE_VERB[category]
    if back and (not value or _NO_PICK.fullmatch(value)):
        return TasteAnswer(verb, scope, '', '', True)
    # A complete statement goes through normal learning. A more specific
    # compliment must not be flattened into a preference for the whole work.
    detail = _SONG_DETAIL.fullmatch(value) if category == 'listen' else None
    if detail:
        value, evidence = detail['song'], ''
    else:
        stated = re.fullmatch(rf'我(?:很|最|特别|挺|平时)?(?:喜欢{verb}?|爱{verb})(?:的是)?(.+)', value)
        if stated:
            value, evidence = stated[1], ''
    if back and value.endswith(('吧', '呀', '啊', '呢', '啦')) and _SHORT_ANSWER[category].fullmatch(value[:-1]):
        # The speaker might just be considering an option. Return the
        # question without proposing that the tentative answer be saved.
        return TasteAnswer(verb, scope, '', '', True)
    if category in ('watch', 'listen', 'play') and re.fullmatch(r'《[^《》\r\n]{1,56}》', value):
        if ('类型' in question or any(w in question for w in ('哪类', '哪种'))
                or not any(c.isalnum() for c in value)
                or category != 'listen' and value[1:-1].casefold() in REMEMBER_NAMES):
            return None
    elif category == 'listen' and value.casefold() in REMEMBER_NAMES:
        value = '《' + value + '》'
    elif (not _SHORT_ANSWER[category].fullmatch(value)
          or category in ('watch', 'listen', 'play') and re.search(r'部|首|款|叫什么', ask[category])):
        return None
    return TasteAnswer(verb, scope, value, evidence, back, bool(detail))


def returning_taste(question, answer, reaction, current):
    """Carry the open question across a single reaction. A follow-up is never new evidence."""
    if (not re.fullmatch(_ASK_SAME_TASTE, current.strip()) or not reaction.strip() or len(reaction) > 96
            or re.search(r'问你|换个话题|说起来|对了[，,]|[？?]|(?:吗|么|你呢|谁呢|哪.{0,8}呢|怎么.{0,6}呢)[。！! ]*$',
                         without_titles(reaction))):
        return None
    prior = short_taste_answer(question, answer)
    if not prior or prior.back or titles(reaction) - titles(answer):
        return None
    return replace(prior, back=True, evidence='')


_WORK_KINDS = {'电影': ('watch', '部'), '影片': ('watch', '部'), '片子': ('watch', '部'),
               '歌': ('listen', '首'), '歌曲': ('listen', '首'), '游戏': ('play', '款')}
_WORK_SOURCE = (r'(?:(?P<like>我(?:平时|最|以前|一直)?(?:喜欢|爱)(?P<taste>[看听玩])?)|'
                r'(?:我们俩?|咱们|咱俩|我俩|我和你|你和我)(?:之前|以前|上次)?(?:一起)?(?P<shared>[看听玩])(?:过|了)?)'
                r'的(?P<noun>电影|影片|片子|歌曲?|游戏)')
_ASK_ABOUT_WORK = re.compile(
    r'(?:从|根据|围绕|就|拿|按|关于)' + _WORK_SOURCE +
    r'(?:里|中|里面)?[，, ]*(?:挑|选)?(?:一(?P<unit>部|首|款))?[，, ]*(?:来|再|随便)?'
    r'问我(?:一?个)?(?:问题)?')
_ASK_ABOUT_WORK_FIRST = re.compile(r'问我(?:一?个)?关于' + _WORK_SOURCE + r'的问题')


@dataclass(frozen=True)
class WorkInvitation:
    kind: str
    activity: str
    lookup: str


def work_invitation(message):
    """Derive a narrow lookup from an explicit invitation, never from her answer."""
    if len(message) > 80:
        return None
    text = re.sub(r'^(?:八千代[，, ]*)?(?:这次|换你|请你?|你|可以|来){0,3}', '', message.strip())
    text = text.rstrip('吧呀啊吗呢嘛。！？?!～~ ')
    match = _ASK_ABOUT_WORK.fullmatch(text) or _ASK_ABOUT_WORK_FIRST.fullmatch(text)
    if not match:
        return None
    activity, unit = _WORK_KINDS[match['noun']]
    verb = _TASTE_VERB[activity][0]
    if (match['taste'] or match['shared'] or verb) != verb or (match.groupdict().get('unit') or unit) != unit:
        return None
    if match['like']:
        return WorkInvitation('preference', activity, '我喜欢' + verb + '哪' + unit + match['noun'] + '？')
    return WorkInvitation('event', activity, '我们一起' + verb + '过什么' + match['noun'] + '？')


def ungrounded_question(message):
    """Don't turn a declined or unclear interview into a general taste lookup."""
    plain = without_titles(message)
    return bool(re.search(r'(?<!反)(?<!追)问我(?:一?个)?(?:关于|(?:最|平时)?喜欢|什么|哪|问题)|'
                          r'(?:从|按|根据|围绕|关于)(?:我|咱).{1,32}问我', plain))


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

# The speaker can qualify one preference without putting the other clauses
# in doubt. Keep the words of the possible preference exactly as typed.
_WALK_BACK = re.compile(r'才怪|并不|(?:其实)?(?:连)?我(?:自己)?(?:都|也|才)?不信|'
                        r'(?:其实)?我(?:一点儿?(?:也|都)|根本|压根|完全)不(?:想|喜欢|愿意)|'
                        r'我(?:在)?说反话|骗你的|开玩笑的?')
_DOUBT = re.compile(r'你(?:真|真的|不)?信(?:不信|吗)|你说是吧|谁(?:会)?信|呵{2,6}|狗头(?:保命)?|手动狗头|加个狗头|🙃')
_ASIDE_END = re.compile(r'(?:(?<=了)|(?<=啦)|(?<=》)|(?=[（(【\[\s])|(?=你(?:真|真的|不)?信|你说是吧|谁信)|'
                        r'(?<![吃喝听看玩])(?=呵{2}|才怪))'
                        r'[\s（(【\[]*(?P<word>[^（）()【】\[\]\s]{1,15})[\s）)】\]]*$')
_RHETORICAL = re.compile(r'谁(?:会)?不(?:喜欢|爱|想)(?:吃|喝|看|听|玩)?(.{1,24})')


def _stance(word, obj):
    word = word.strip(' ！!？?~～啊呀哇啦呢哦嘛呗（）()【】[]')
    if word in ('我是认真的', '我认真的', '认真的'):
        return 'confirmed'
    if _WALK_BACK.fullmatch(word):
        return 'withdrawn'
    if _DOUBT.fullmatch(word):
        return 'uncertain'
    question = _RHETORICAL.fullmatch(word)
    if question and '《' not in word and question[1] == obj.lstrip('吃喝看听玩').rstrip('了啦啊呀哦呢'):
        return 'uncertain'
    return ''


def qualify_taste(parts, index):
    """Return the literal clause and an optional reservation. Titles are opaque."""
    raw = parts[index][0]
    plain = prose(raw)
    match = TASTE.fullmatch(plain)
    if not match:
        return raw, ''
    suffix = _ASIDE_END.search(plain)
    if suffix:
        lead = raw[:suffix.start()].rstrip()
        clean = TASTE.fullmatch(prose(lead))
        if clean:
            mode = _stance(suffix['word'], clean['object'])
            if mode:
                return lead, mode
    # A speaker can go straight on to a different remark, leaving no
    # punctuation at all. Never turn the whole run-on line into a taste.
    aside = re.search(r'(?<=了)(?:呵{2,6}|[（(【\[]狗头[）)】\]])(?=我|但|不过|其实)', plain)
    if aside and TASTE.fullmatch(raw[:aside.start()]):
        return raw[:aside.start()], 'uncertain'
    following = [prose(s) for s, _ in parts[index + 1:index + 4] if s]
    if following and following[0] in ('真的', '真的啊', '真的啦'):
        following.pop(0)
    if following:
        mode = _stance(following[0], match['object'])
        if mode:
            return raw, mode
    if (index and parts[index-1][1] in ('，', ',') and re.fullmatch(r'呵{2,6}|🙃', parts[index-1][0])
            and (index < 2 or not TASTE.fullmatch(parts[index-2][0]))):
        return raw, 'uncertain'
    return raw, ''


# Only a clear reference to one's own immediately preceding words. A laugh,
# a bare "just kidding" or a question may be about the other speaker's reply.
_LAST_JOKE = re.compile(
    r'(?:我?(?:刚才|刚刚|刚)(?:说的)?(?:那一?句(?:话)?)?|我?上一?句(?:话)?)'
    r'[，, ]*(?:是?我)?(?:说的)?(?:只是|就是|是)?在?(?:说的?反话|反话|开了?个?玩笑的?|个玩笑|逗你玩的?)'
    r'[啦啊呀哦哟呢哈~～！!。.… ]*')


def taste_statement(line):
    """Leave the full claim intact, apart from an opening call and final stops."""
    text = line.strip()
    if text.startswith(('小八', '八千代', '月见八千代')):
        text = addressed_question(text)
    return text.rstrip(' 。.！!~～…')


def takes_back_taste(message, previous):
    """A conversational cue. Changing recall also needs a matching freshly saved version."""
    if not previous or len(message) > 72 or not _LAST_JOKE.fullmatch(addressed_question(message)):
        return False
    claim = taste_statement(previous)
    if len(claim) > 96 or not TASTE.fullmatch(claim) or asks_instead_of_tells(claim):
        return False
    words = without_titles(claim)
    return (not any(mark in words for mark in '“”‘’「」『』"') and not _SECOND_TASTE.search(words, 1)
            and separate_requests(claim) == claim and reported_taste(claim) is None)


_RECALL_TASTE = r'(?:你|八千代)?还?(?:记得|记不记得)'
_PAST_TASTE = re.compile(r'(' + _RECALL_TASTE + r')[，, ]*(我.+)')
_PAST_TASTE_LAST = re.compile(r'(我.+?)[，,。 ]*' + _RECALL_TASTE + r'[吗嘛么]?[呀啊呢哦？? ]*')
_NAMED_ITEM = re.compile(r'([吃喝听看玩]?)(《[^《》\r\n]{1,64}》|[\w·]{1,24})')


def _named_item(claim):
    match = TASTE.fullmatch(claim)
    if not match or asks_instead_of_tells(claim) or reported_taste(claim) is not None:
        return None
    name = focus_object(match['object']).rstrip('了啦啊呀哦呢吧')
    item = _NAMED_ITEM.fullmatch(name)
    if not item:
        return None
    verb, label = item.groups()
    if not label.startswith('《') and re.search(r'你|我|她|他|哪个|什么|那种|这种|那个|这个|的话|才怪|吗|嘛|谁', label):
        return None
    # In 爱吃 or 不喝 the verb belongs to the predicate. In 喜欢吃 it is part of the object.
    before = claim[match.start('object') - 1]
    if not verb and before in '吃喝听看玩':
        verb = before
    return verb, label.casefold()


def past_taste_claim(question):
    """Strip only the framing of a recall question, never a ‘记住…’ instruction."""
    line = taste_statement(question)
    if '记' not in line or len(line) > 240:
        return ''
    match = _PAST_TASTE.fullmatch(line)
    if match:
        if match[1] == '记得' and not re.search(r'[吗嘛么？?][啊呀呢哦？? ]*$', line):
            return ''
        claim = re.sub(r'(?<!什)[吗嘛么][啊呀呢哦]*$', '', match[2].rstrip('？? '))
        return re.sub(r'^我(?:说过|提过)我?', '我', claim)
    tail = _PAST_TASTE_LAST.fullmatch(line)
    return tail[1] if tail else ''


def taste_target(question):
    """Only an explicit question about a particular first-person preference."""
    return _named_item(past_taste_claim(question))


def stance_for_taste(text, target):
    """None for no match, an empty string for an unqualified statement about this item."""
    claim = taste_statement(text)
    if '我' not in claim or len(claim) > 240:
        return None
    parts = list(clauses(separate_requests(claim)))
    result = None
    for i, (part, stop) in enumerate(parts):
        line, stance = qualify_taste(parts, i)
        if stop and confirms_previous(parts[i + 1][0]):
            break  # A suggested answer in an earlier question isn't evidence.
        if stop in ('?', '？') and not (stance and line != part):
            break
        item = _named_item(line)
        if not item:
            if i and _stance(part, ''):
                continue
            break
        if target[1] == item[1] and (not target[0] or not item[0] or target[0] == item[0]):
            result = stance
    return result


def taste_reservation(text):
    """Check a possible joke without deciding what the person actually likes."""
    if '我' not in text:
        return ''
    parts = list(clauses(separate_requests(text)))
    for i in range(len(parts)):
        _, stance = qualify_taste(parts, i)
        if stance in ('withdrawn', 'uncertain'):
            return stance
    return ''


# Keep the original clause boundaries in the evidence. Only insert a separator
# for parsing, never in the message shown to the user or sent to the model.
_FOLLOWING = re.compile(
    r'(?:但是|但|可是|不过|另外|还有|然后|所以)?'
    r'(?:(?:请|麻烦|能不能)?你?(?:帮我|给我|替我)(?:选|挑|推荐|找|查|播放|讲|说|放(?=一首|一部|歌|电影))'
    r'(?!(?:过|来|出来|到|好)?的)|'
    r'你?(?:以后|平时|尽量)?(?:不要|不用|不必|别|少)(?:再|总是?|老是?|每次都?|主动|先|跟我|给我|向我|替我|对我){0,4}'
    r'(?=问|说|讲|写|提|反问|追问|猜|报|念|背|套用|复述|重复|介绍|输出|聊|分析|附和|替我|撒娇)|'
    r'我?也(?:很|挺|特别|非常|不太|不)?(?:喜欢|讨厌|受不了)(?=你)|' + _ASK_SAME_TASTE + r'$|(?:那)?你(?:自己)?呢)|'
    r'(?:但是|但|可是|不过)(?:我(?:更|也|不|喜欢|讨厌|爱)|今天|今晚|这会儿)')
_BOUND = re.compile(r'[^。！？!?；;，,\n]+')

# A question need not end in a question mark in chat. Ignore the spelling of a
# work's title, which can itself be a complete question.
_ASK = re.compile(r'什么|哪|啥|怎么|为何|谁|几种|来着|对不对|是不是|有没有|记不记得|还记得|[吗么嘛][，,]|'
                  r'喜不喜欢|爱不爱|讨不讨厌|吃不吃|喝不喝|看不看|听不听|玩不玩|'
                  r'(?:喜欢|爱[吃喝听看玩]|讨厌).+还是|'
                  r'(?:吗|么|嘛|对吧|对吗|是吧|是吗|没错吧|的呢|[吃喝听看玩]呢)[啊呀哦。！!~～ ]*$')
_CHECK = re.compile(r'^(?:对吧|对吗|是吧|不是吗|是吗|没错吧|对不对|是不是|' + _RECALL_TASTE + r'[吗嘛么]?)[啊呀呢哦 ]*$')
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


_SECOND_TASTE = re.compile(r'我(?:最|也|很|更|特别|非常|真的|不太|不){0,3}(?:喜欢|讨厌|偏爱)(?!的)')


def _taste_restarts(text, part):
    """Split two self-contained first-person statements, never a title or a reported line."""
    start, end = part.span()
    for point in _SECOND_TASTE.finditer(text, start + 1, end):
        left = TASTE.fullmatch(text[start:point.start()].strip())
        right = TASTE.fullmatch(text[point.start():end].strip())
        if not left or not right:
            continue
        obj = left['object']
        if (obj[0] in '的把让' or obj.endswith(('说', '问', '叫', '写', '唱', '里', '是', '把', '那句', '这句', '句话'))
                or re.search(r'我|你|他|她|朋友|同事|台词|歌词|对话|怎么|什么|谁|哪|(?:告诉|听说|说过|以为)', obj)):
            continue
        yield point.start()
        start = point.start()


def separate_requests(message):
    if '我' not in message or any(c in message for c in '“「『"‘'):
        return message
    masked = prose(message)
    points = []
    for part in _BOUND.finditer(masked):
        points.extend(_taste_restarts(masked, part))
        start = part.start()
        for match in _FOLLOWING.finditer(masked, start, part.end()):
            taste = TASTE.fullmatch(message[start:match.start()].strip())
            if not taste:
                continue
            obj = focus_object(taste['object'])
            if obj in ('吃', '喝', '听', '看', '玩'):
                # “我喜欢听小八呢” has no separate object before the name.
                continue
            if obj.startswith(('你', '听你', '的')) and not (NAMED_SONG.match(obj) and obj.endswith('》')):
                continue
            points.append(match.start())
            start = match.start()
    if not points:
        return message
    points = sorted(set(points))
    return '，'.join(message[left:right] for left, right in zip([0] + points, points + [len(message)]))
