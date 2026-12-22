"""Distinguish choosing, watching and listening in the user's own account."""
from dataclasses import dataclass
import re

from app.ai_plans import plan_question
from app.ai_turn import active_request, clip_kind, indirect_or_temporary, titles


_TITLE = re.compile(r'《[^《》\n\r]{1,64}》')
_SEPARATORS = re.compile(r'[。！？!?；;，,\n]')
_TIME = r'(?:上次|上回|那次|那回|当时|那天|那晚|之前|昨天|昨日|昨晚|前天|前晚|刚才|刚刚|上周|上星期|前几天)'
_PAIR = r'(?:我们俩?|咱们|咱俩|我俩|我和你|你和我|我跟你|你跟我)'
_JOINT = rf'(?:{_PAIR}|我陪你|你陪我)'
_ACTOR = rf'(?:{_PAIR}|你陪我|我陪你|一起)'
_CHOICE = re.compile(
    rf'^{_TIME}?(?P<who>你|八千代|我|{_PAIR}){_TIME}?(?:最后|当时|最终|一起|都|也|则|其实|原来|分别){{0,3}}'
    r'(?:选|挑)(?:中|好|定)?(?:了|过|的是|的就是|的)(?:电影|歌曲|动画|片子)?《[^《》]{1,64}》[啊呀呢]?$')
_SHARED_ACTIONS = {
    'choice': r'(?:选|挑)(?:片|电影|歌|中|定|好|完|了|过|的|哪|什么|啥|《)|谁(?:选|挑)',
    'watch': r'看(?:了|过|完|到|的|哪|什么|啥|《)|(?:放|播)(?:映|放)?(?:了|过|完|的|哪|什么|啥)',
    'listen': r'听(?:了|过|完|到|的|哪|什么|啥|《)',
    'sing': rf'(?:{_JOINT}(?:{_TIME}|曾经|刚|又|还|也){{0,4}}|一起|一块儿?)合?唱(?:了|过|完|的|哪|什么|啥|《)',
    'eat': r'吃(?:了|过|完|的是|的?(?:哪|什么|啥))',
    'drink': r'喝(?:了|过|完|的是|的?(?:哪|什么|啥))',
    'pact': r'约(?:定|好|了|过)|说好|答应',
    'discuss': r'聊(?:完|了|过|的|哪|什么|啥)|谈过|讨论',
    'play': r'玩(?:完|了|过|的|哪|什么|啥)|通关|打完了',
}
_ACTIONS = {name: re.compile(pattern) for name, pattern in _SHARED_ACTIONS.items()}
_PAST = re.compile(rf'{_TIME}|以前|当初|先前|后来|上一次|来着|还记得|记不记得|选过|挑过|听过|看过|玩过|聊过|唱过')
_FOLLOW = re.compile(r'^(?:那|所以|换)?(?:我|你|八千代)(?:自己)?(?:选的|挑的)?呢[呀啊。！？，、,.!?~～\s]*$')
_TURNED_DOWN = re.compile(r'才怪|开玩笑|骗你的|逗你的|说反话|是反话|随口编|编出来|瞎编|撤回刚才|别当真')
_ASK = re.compile(r'[?？]|谁|什么|哪|怎么|为啥|几部|第几|多久|多长时间|多少|是不是|有没有|记得|来着|啥|(?:吗|么|呢|对吧)[。！!~～ ]*$')
_STORY = re.compile(r'彩[叶葉]|[輝辉]夜|月读|月讀|八千年|原作|小说|公式书|出道曲|作词|作曲|演唱者|剧情')
_FICTIONAL_FRAME = re.compile(
    r'(?:小说|原作|原著|剧本|同人文?|书|电影|故事|剧情|动画|漫画|梦)[里中]|八千年前|在月[读讀]|'
    r'梦见|梦到|幻想|想象|假设|假如|假装|如果|要是')
SPEAKER_PAIR = rf'(?:我{_TIME}?[跟和陪]你|你{_TIME}?[跟和陪]我)'
_PARTICIPANTS = re.compile(rf'{_JOINT}|{SPEAKER_PAIR}')
_REPORTED_EVENT = re.compile(rf'^(?:你|八千代)(?:{_TIME}|曾经|不是)?(?:说过?|提到过?|告诉过?我)[，, ]*{_JOINT}')
_BEFORE_FRAME = re.compile(r'(?:看|听|聊|说|谈|讲|讨论|读|提到|分享|玩)(?:起|到|过|完|了|的是)|一起(?:看|听|聊|讨论|读|玩)')
_FUTURE_ACTIVITY = re.compile(r'下次|明天|等会|以后|改天|打算|计划|准备|希望|想(?:和|跟|陪|一起|要)|还没|没有|从没|从未')
_PAST_RESULT = re.compile(r'了(?!解)|过(?!去|来|几天)|完|说好|约好|约定|通关|错过')
_OTHERS = re.compile(r'(?:你|我|我们俩?|咱们|咱俩|八千代)(?:当时|上次|昨天)?(?:跟|和|同|与|陪)(?!你|我|八千代)'
                      r'[^，。！？,?!]{1,8}(?:选|挑|听|看|玩|聊|约|吃|喝)|(?:他|她|别人|朋友|同桌|同事|同学)(?:上次|那天|当时)?(?:选|挑|看|听|玩|聊|吃|喝)')
_WORK_INFO = re.compile(r'故事|讲讲|介绍|讲一讲|说说|背后|来历|由来|创作|歌词|发行|上映|谁唱|唱给|第一次|什么地方|讲的什么|什么意思|'
                        r'想表达|怎么写|谁写|结局|影评|配音|演员|哪里拍|什么时候拍|原型|剧情|作词|作曲|编曲')
_GENERIC_HISTORY = re.compile(
    r'第几[集话分秒]|哪一?[集话]|多少[集话分秒]|多长时间|分钟|到哪[儿里]?|看到了?|听到了?|'
    rf'{_TIME}|{_ACTOR}|你还记得|记不记得|还记得|记得|来着|以前|第一[回次]|上一次|先前|后[来面]|实际|到底|'
    r'分别|各自|最[终后]|已经|还没|当初|选中|选好|挑好|看完|听完|选定|放映|播放|发给|告诉|电影|影片|动画|歌曲|片子|音乐|游戏|'
    r'有没有|是不是|名字|什么|怎么|几部|为啥|为什[么麼]|多少|哪个|叫啥|哪[一两二三四五]?|'
    r'[的过了看听接着选挑聊谈玩放播在说叫谁啥是你我咱有么吗嘛呢吧哦呀啊啦与和都部首个片歌]|\W')
# A delivery request can precede or follow a question. Only remove it at a
# clause boundary, never remove words from a title, person or place in the event.
_DELIVERY = (r'(?:这次|这回)?(?:请|麻烦)?(?:你)?(?:帮我|给我|跟我)?'
             r'(?:(?:详细|简单|仔细|好好|具体|再|用一句话|简短地?){0,2}'
             r'(?:告诉我|说说|讲讲|讲一讲|说一说|回忆一下|回想一下|提醒我|说一下|讲一下)'
             r'|(?:只说|只要|只告诉我)(?:一句话?|歌名|片名|名字)|一句话就好)[吧呀啊呢]?')
_PREFACE = re.compile(r'^(?:八千代[，, ]*)?(?:' + _DELIVERY +
                      r'|我(?:突然|一下|一时)?(?:想不起来|记不清|忘了|忘记了)(?:片名|歌名|名字)?了?)'
                      rf'(?:[，。！？、,!?\s]+|(?={_PAST.pattern}|{_PAIR}|你|我|谁|记得))')
_AFTERTHOUGHT = re.compile(r'[，。！？、,!?\s]+' + _DELIVERY + r'[。！？!?\s]*$')


def prose(text):
    """Hide title contents without moving the punctuation outside them."""
    return _TITLE.sub(lambda m: '《' + '·' * (len(m[0]) - 2) + '》', text)


def disowned(text):
    return bool(_TURNED_DOWN.search(prose(text)))


def fictional_experience(text):
    """A shared viewing of a story and a shared action inside it have different subjects."""
    for sentence in re.split(r'[。！？!?；;\n]', prose(text)):
        frame = _FICTIONAL_FRAME.search(sentence)
        if not frame or not (_PARTICIPANTS.search(sentence) or re.search(r'我.{1,10}[跟和陪]你|你.{1,10}[跟和陪]我', sentence)):
            continue
        if not _BEFORE_FRAME.search(sentence[:frame.start()]):
            return True
    return False


def reported_event(text):
    """An attribution to the assistant doesn't confirm her account of a shared event."""
    return bool(_REPORTED_EVENT.match(prose(text).strip()))


def possible_shared_event(text):
    """Require the two speakers and some evidence of a past event before asking for review."""
    plain = prose(text)
    pair = _PARTICIPANTS.search(plain)
    return bool(pair and not fictional_experience(text) and not reported_event(text) and not _FUTURE_ACTIVITY.search(plain)
                and not _ASK.search(plain) and not negated_claim(text)
                and _PAST_RESULT.search(plain, pair.end()))


def outside_experience(text, previous=()):
    """Do not answer a question about another person with a private shared event."""
    plain = prose(text)
    if previous and _FOLLOW.fullmatch(plain.strip()):
        last = prose(active_request(previous[-1]))
        if _STORY.search(last) or _OTHERS.search(last):
            return True
    if _OTHERS.search(plain) or fictional_experience(text):
        return True
    if (_WORK_INFO.search(plain) and (titles(text) or re.search(r'电影|歌曲|这首歌|那首歌|remember', plain, re.I))
            and not re.search(_ACTOR, plain)
            and not re.search(r'我.{0,5}(?:喜欢|讨厌|爱听|爱看|说过|告诉过|提过|选|挑|偏爱)', plain)):
        return True
    return (not re.search(_ACTOR, plain) and bool(re.search(
        rf'(?:你|八千代){_TIME}?(?:自己|小时候|以前|平时|曾经|有没有)?(?:看|听|玩|吃|喝)(?:过|完|了|到)', plain)))


def clauses(text):
    start = 0
    for match in _SEPARATORS.finditer(prose(text)):
        yield text[start:match.start()].strip(' .~～'), match[0]
        start = match.end()
    yield text[start:].strip(' .~～'), ''


def attributed_choices(text):
    """A pair stays in a single record. Never complete a missing half from model text."""
    if re.search(r'[？?]|假如|如果|假设|要是|比如|假装|以为|据说|听说|梦见|明天|打算|下次|是不是|对不对', prose(text)):
        return []
    results = []
    last = None
    for phrase, separator in clauses(text):
        match = _CHOICE.fullmatch(phrase)
        who = match and match['who']
        if who in ('我', '你', '八千代'):
            if last and (who == '我') != (last[0] == '我'):
                results.append(last[1] + phrase)
                last = None
                continue
            last = (who, phrase + separator) if separator in ('，', ',', '；', ';') else None
        else:
            last = None
            if who and (who != '我们' or '一起' in prose(phrase)):
                results.append(phrase)
    return results


def activities(text):
    plain = prose(text)
    result = {name for name, pattern in _ACTIONS.items() if pattern.search(plain)}
    # A promise to watch and a discussion about watching don't confirm playback.
    if 'pact' in result:
        return {'pact'}
    if 'discuss' in result and not re.search(r'然后|后来|之后|又一起', plain):
        return {'discuss'}
    return result


_MASK = r'《·{1,64}》'
_NUMBER = r'[零一二两三四五六七八九十百千\d]{1,5}'
_POSITION = (rf'(?:(?:前|第)?{_NUMBER}(?:集|话|章|段|首|小时|分钟?|秒钟?)(?:{_NUMBER}秒)?|'
             r'开头|一点点?|一小段|一半|前半段|半小时|中间|片头|副歌|第一段副歌)')
_SO_FAR = re.compile(rf'(?P<verb>[看听])(?:到了?|完?了)(?:{_MASK}的?)?{_POSITION}[了啦啊呢]?$')
_JOINT_PROGRESS = re.compile(
    rf'^(?:{_MASK})?{_TIME}?{_JOINT}(?:{_TIME}|一起|一块儿?|刚|又|才|只|已经|刚好|也|就|刚刚){{0,5}}'
    rf'(?:(?:把|看|听)?{_MASK}(?:只|才|已经|就)?)?$')
_PROGRESS_PREFIX = re.compile(r'^(?:但(?:是)?|不过|可(?:是)?|其实|也|就|才|只|目前|还|刚|刚刚|可能|好像|大概|似乎|也许){0,3}$')
_INCOMPLETE = re.compile(r'^(?:但(?:是)?|不过|可(?:是)?)?(?:还|都|也)?没(?:有|能)?([看听])完[啊呢]?$')
_PROGRESS_ASK = re.compile(
    rf'[看听](?:到|了|到了)(?:{_MASK}的?)?(?:哪[儿里]?|第?几[集话分秒]|多久|多少|多长时间)|'
    r'上次.{0,6}进度|进度.{0,4}(?:哪|多少)')
_AGREED = re.compile(
    rf'^{_TIME}?{_JOINT}{_TIME}?(?:已经|之前|只|一起|说过)?(?:约好|说好|约定好)了?'
    rf'下次(?:再|一起|一块儿?){{0,2}}[看听玩](?:电影|动画|歌曲|游戏)?{_MASK}[了啦啊]?$')


def agreed_plan(text):
    return bool(_AGREED.fullmatch(prose(text)))


def progress_question(text):
    return bool(_PROGRESS_ASK.search(prose(text)))


def position_known(text):
    return any(_SO_FAR.search(prose(part)) or _INCOMPLETE.fullmatch(part) or re.search(r'[看听]完', prose(part))
               for part, _ in clauses(text))


def shared_progress(text):
    """A concrete stopping point after a joint subject. '看到上映消息' is not playback."""
    plain = prose(text)
    position = _SO_FAR.search(plain)
    return bool(position and _JOINT_PROGRESS.fullmatch(plain[:position.start()]) and len(_TITLE.findall(text)) <= 1)


def progress_clauses(text):
    """Join up to two adjacent, same-activity qualifiers. Never take a taste or a request with them."""
    parts = list(clauses(text))
    i = 0
    while i < len(parts):
        phrase, sep = parts[i]
        i += 1
        plain = prose(phrase)
        action = activities(phrase)
        if (sep in ('，', ',') and action in ({'watch'}, {'listen'}) and re.search(_JOINT, plain)
                and not clip_kind(phrase) and not re.search(r'[看听]完', plain)):
            verb = '看' if 'watch' in action else '听'
            for _ in range(2):
                if sep not in ('，', ',') or i >= len(parts):
                    break
                tail, after = parts[i]
                if not tail or after in ('?', '？') or '《' in tail:
                    break
                position = _SO_FAR.search(tail)
                incomplete = _INCOMPLETE.fullmatch(tail)
                if not ((position and position['verb'] == verb and _PROGRESS_PREFIX.fullmatch(tail[:position.start()]))
                        or (incomplete and incomplete[1] == verb)):
                    break
                phrase, sep = phrase + sep + tail, after
                i += 1
        yield phrase, sep


def explicit_partial(text):
    """Even without a previous viewing, ‘没看完，只看到第三集’ names an actual stopping point."""
    denial = event_denial(text)
    if not denial or not denial.finished or denial.reported:
        return ''
    parts = list(clauses(text))
    for (before, sep), (after, end) in zip(parts, parts[1:]):
        if before != denial.phrase or sep not in ('，', ',') or end in ('？', '?') or '《' in after:
            continue
        pos = _SO_FAR.search(after)
        if pos and pos['verb'] == denial.verb and _PROGRESS_PREFIX.fullmatch(after[:pos.start()]):
            return before + sep + after
    return ''


def completed_agreement(plain):
    # “说好要看的《…》，最后看完了吗？” needs evidence of playback.
    return re.search(r'(?:约好|约定|说好).{0,50}([看听玩])(?:完|过|了)', plain)


def past_actions(text):
    """Return an action filter only when the question is about an earlier experience."""
    plain = prose(text)
    if plan_question(text):
        return {'pact'}
    done = completed_agreement(plain)
    if done and _ASK.search(plain) and _PARTICIPANTS.search(plain):
        action = {'看': 'watch', '听': 'listen', '玩': 'play'}[done[1]]
        return {action}
    # “约好下次看了吗” asks about an earlier agreement even with a future date.
    if (_PARTICIPANTS.search(plain) and _ACTIONS['pact'].search(plain) and _ASK.search(plain)
            and not re.search(r'要不要|能不能|可不可以|不如|如果|要是|想不想', plain)):
        return {'pact'}
    if (not (_PAST.search(plain) or progress_question(text)
             or re.search(rf'{_PAIR}.{{0,9}}(?:选|挑|听|唱|看|玩|聊|放|播)(?:了|的|完|好)', plain)
             or re.search(r'(?:你|我|谁|我(?:为什么|为啥|怎么)会?)(?:选|挑)(?:了|的)', plain))
            or re.search(r'推荐|想看|想听|下次|等会|明天|如果|要是|打算|准备|喜欢|爱看|爱听|爱吃|爱喝|讨厌', plain)):
        return set()
    result = activities(plain)
    # A past meal needs evidence of that event. "还记得我喝什么" alone
    # can instead be a question about the listener's usual order.
    if not (re.search(_TIME, plain) or re.search(r'[吃喝](?:过|完|了)', plain)):
        result.difference_update(('eat', 'drink'))
    return result


def named_details(text, actions):
    """An unquoted work or detail should constrain recall as well as a bracketed title."""
    if not actions or not actions.issubset({'choice', 'watch', 'listen'}) or titles(text):
        return set()
    subject = _AFTERTHOUGHT.sub('', _PREFACE.sub('', text.strip()))
    return {word for word in _GENERIC_HISTORY.split(subject.casefold()) if len(word) >= 2}


def choice_followup(question, previous):
    """Only a direct follow-up to an attributed choice may override the speaker guard."""
    if previous and _FOLLOW.fullmatch(question.strip()):
        prior = active_request(previous[-1])
        if 'choice' in past_actions(prior) and not disowned(prior) and not _STORY.search(prose(prior)):
            return prior
    return ''


def experience_question(question, previous=()):
    """An explicit question about us, not a question about the film's characters."""
    prior = choice_followup(question, previous)
    text = prior or question
    plain = prose(text)
    if (not prior and not _ASK.search(plain)) or _STORY.search(plain) or disowned(text) or outside_experience(text):
        return False
    actions = past_actions(text)
    return bool(actions and ('choice' in actions or re.search(_ACTOR, plain) or (titles(text) and progress_question(text))
                             or ('pact' in actions and plan_question(text))))


# Only a direct statement about one named work can pause an existing memory.
# A broader guard also stops a denial without a title becoming a positive event.
_NAY = r'(?:从来没有?|从没|从未|未曾|没(?:有)?(?:能)?)'
_WITH = r'(?:一起|一块儿?)'
_DENIAL = re.compile(
    rf'^(?:八千代)?(?:其实|可是|但|明明|{_TIME}){{0,2}}'
    rf'(?:(?P<reported>我(?:又|可|也|才|并|从来|根本|明明)?{_NAY}说过?){_TIME}?)?'
    rf'(?:{_JOINT}{_TIME}?(?:其实|确实|根本|压根儿?|并|都|真的|还|明明|也|可|{_WITH}){{0,3}}'
    rf'(?(reported)|{_NAY})|我(?:根本|并|还)?(?(reported)|{_NAY})(?:跟你|和你))'
    rf'{_WITH}?(?P<verb>[看听])(?P<done>完)?(?:过|了)?(?:电影|动画|片子|歌曲|歌)?[呀啊哦呢啦]?$')
_UNCLEAR_DENIAL = re.compile(
    r'[?？“「『"‘]|可能|或许|好像|应该|大概|也许|仿佛|记不清|不确定|说不定|拿不准|要是|假设|如果|假如|'
    r'比如|假装|据说|听说|以为|开玩笑|随口说|是吧|对吧|对不对|是不是|有没有|难道|还是说|吗|翻译|转述|台词')
_NEGATED_CLAIM = re.compile(
    rf'(?:{_NAY}(?:说过?|提过?|告诉|表示|承认)|哪(?:里)?说过|什么时候说过|谁说|别说|别把|并非|不是)'
    rf'.{{0,22}}(?:{_ACTOR}|跟你|和你)|(?:{_ACTOR}|我|你)[^，,。]{{0,14}}{_NAY}(?:再|跟你|和你|跟我|和我)?{_WITH}?[看听聊玩选挑约做打]')


def negated_claim(text):
    return bool(_NEGATED_CLAIM.search(prose(text)))


def denies_attribution(text):
    """A pause after “我没说过” must not turn the following clause into a fact."""
    return bool(re.search(rf'(?:{_NAY}说过?|哪(?:里)?说过|什么时候说过|谁说)[，,：:]\s*'
                          rf'(?:{_TIME})?{_ACTOR}', prose(text)))


def _actual_playback(text, action):
    """‘没看完’ can qualify an actual viewing. A standalone denial cannot establish it."""
    plain = prose(text)
    if (activities(text) != {action} or clip_kind(text)
            or re.search(r'不是|未曾|从未|不曾|想|打算|计划|准备|希望|下次|猜|假设|如果|以为|梦见', plain)):
        return False
    if '没' not in plain:
        return True
    first, _ = next(clauses(text))
    return (explicit_partial(text) == text
            or '没' not in prose(first) and next(progress_clauses(text))[0] == text)


@dataclass(frozen=True)
class EventDenial:
    phrase: str
    work: str
    verb: str
    finished: bool
    reported: bool

    @property
    def action(self):
        return 'watch' if self.verb == '看' else 'listen'

    def covers_all(self):
        plain = prose(self.phrase)
        return (not self.reported and not re.search(_TIME, plain)
                and bool(re.search(r'从来没|从没|从未|压根|根本没', plain)))

    def matches(self, text):
        plain = prose(next(clauses(text))[0])
        return (len(_TITLE.findall(text)) == 1 and titles(text) == {self.work}
                and _actual_playback(text, self.action) and re.search(_JOINT, plain)
                and not (self.finished and negated_claim(text))
                and (not self.finished or (self.verb + '完' in plain and not _SO_FAR.search(plain))))

    def rejects_reply(self, question, answer):
        """A shared title alone cannot disqualify a different conversation about the song or film."""
        if (titles(answer) or titles(question)) != {self.work} or clip_kind(answer):
            return False
        statement = prose(answer).strip()
        if not titles(answer) and clip_kind(question):
            return False
        # A short affirmative can inherit the subject of a yes/no question.
        if re.fullmatch(r'(?:是的?|对的?|嗯嗯?|当然|没错|记得|有)(?:呀|啊|哦|啦|的)?[。！!~～ ]*', statement):
            statement = prose(question)
        if (_OTHERS.search(statement) or re.search(r'彩[叶葉]|[輝辉]夜|不记得|记不清|不确定|只约好|假如|如果|要是', statement)
                or re.search(rf'(?:{_NAY}|不曾)(?:一起|再)?{self.verb}', statement)):
            return False
        return activities(statement) == {self.action} and (not self.finished or (
            self.verb + '完' in statement and not _SO_FAR.search(statement.rstrip('。！!~～ '))))


def event_denial(text):
    """Keep the work, action and degree of completion separate from a denial of attribution."""
    if not text or len(text) > 240 or '《' not in text:
        return None
    plain = prose(text)
    if (_UNCLEAR_DENIAL.search(plain) or disowned(text) or indirect_or_temporary(plain)
            or _OTHERS.search(plain) or len(_TITLE.findall(text)) != 1):
        return None
    for phrase, _ in clauses(text):
        name = _TITLE.search(phrase)
        if not name or not titles(phrase):
            continue
        # The title can precede the subject or follow the verb. Never interpret
        # words such as “没有” inside a title as a denial.
        if name.start() and not re.fullmatch(r'[呀啊哦呢啦]?', phrase[name.end():]):
            continue
        match = _DENIAL.fullmatch(phrase[:name.start()] + phrase[name.end():])
        if match:
            return EventDenial(phrase, next(iter(titles(phrase))), match['verb'],
                               bool(match['done']), bool(match['reported']))
    return None


_CORRECTION = re.compile(r'^(?:我|你|八千代)?(?:好像|可能|大概|也许)?(?:把(?:我俩|咱俩|我们俩)(?:的选择)?)?'
                         r'(?:说|记|搞|弄)(?:反|错)了?[，,。 ]?')
_WHEN = rf'(?:{_TIME}|{_ACTOR}|其实|最后|实际|可能|好像|大概|也许){{1,5}}'
_DID = r'(?P<verb>[看听])(?:完|过)?(?:了|的)?(?:电影|片子|动画|歌|歌曲)?'
_OLD = r'(?P<old>《[^《》\n\r]{1,64}》)'
_NEW = r'(?P<new>《[^《》\n\r]{1,64}》)'
_FIXES = tuple(re.compile(expr) for expr in (
    rf'{_WHEN}{_DID}不是{_OLD}[，,]?(?:而|应该|其实)?是{_NEW}',
    rf'{_WHEN}{_DID}是{_NEW}[，,]?不是{_OLD}',
    rf'不是{_OLD}[，,]?{_WHEN}{_DID}是{_NEW}',
    rf'{_WHEN}(?:不是|没|没有)(?:一起)?{_DID}{_OLD}[，,]?(?:只|而|实际|其实)?(?:是|(?P=verb)(?:了|的是)){_NEW}',
))


def _picks(text):
    """Two distinct titles with both subjects spelled out. Return the user's title first."""
    parts = [phrase for phrase, _ in clauses(text) if phrase]
    if len(parts) != 2 or len(titles(text)) != 2:
        return None
    picks = {}
    for phrase in parts:
        match = _CHOICE.fullmatch(phrase)
        if not match or match['who'] not in ('我', '你', '八千代'):
            return None
        picks[match['who'] == '我'] = _TITLE.search(phrase)[0]
    if len(picks) == 2:
        return picks[True], picks[False]


def event_correction(text):
    """An explicit replacement of one shared title or reversal of two attributed picks."""
    text = text.strip(' 。！!~～')
    marker = _CORRECTION.match(text)
    if marker:
        text = text[marker.end():].strip()
        if not re.search(r'[？?]', prose(text)):
            picks = _picks(text)
            if picks:
                return (*picks, 'choice')
    for pattern in _FIXES:
        match = pattern.fullmatch(text)
        if match and re.search(_ACTOR, prose(text)) and len(titles(text)) == 2:
            return match['old'], match['new'], 'watch' if match['verb'] == '看' else 'listen'
    return None


def corrected_text(row, correction):
    """Preserve the original speaker, date reference and level of completion."""
    if row.kind != 'event' or row.state != 'active' or not row.enabled:
        return ''
    old, new, action = correction
    if action == 'choice':
        prior = _picks(row.text)
        if not prior or (prior[0].casefold(), prior[1].casefold()) != (new.casefold(), old.casefold()):
            return ''
        return _TITLE.sub(lambda m: old if m[0] == prior[0] else new, row.text)
    names = _TITLE.findall(row.text)
    if (len(names) == 1 and names[0].casefold() == old.casefold()
            and re.search(_ACTOR, prose(row.text)) and _actual_playback(row.text, action)):
        return row.text.replace(names[0], new)
    return ''
