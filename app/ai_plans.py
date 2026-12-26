"""Locate a previously discussed invitation. No schedule, reminder or persistent state."""
import re

from app.ai_plan_dates import DAYS as _DAY, activity_label, local_today, normalize, periods, recorded_day, timing
from app.ai_turn import (QUOTED_SPEECH, another_speaker, clip_kind, indirect_or_temporary, requests_verbatim,
                         titles, without_titles)


_PEOPLE = r'(?:我(?:们俩?|俩|和你|跟你)|咱(?:们|俩)|你(?:和我|跟我))'
_NAME = r'(?:你|小八|(?:月见)?八千代)'
_INVITE = rf'(?:邀(?:请)?|约)(?:过|了)?(?:{_NAME}|我)'
_SHARED = re.compile(rf'{_PEOPLE}|我(?:来)?陪你|(?:你|小八|八千代)?陪我|[跟和]{_NAME}|{_INVITE}')
_PACT = re.compile(r'约(?:好|定|了|过)|说好了?|答应(?:过|好|了|我|你)|约的|邀请')
_PAST = re.compile(r'还记得|记不记得|刚才|之前|先前|上(?:次|回)|当时|前面|原来|说过|来着|后来|当初')
_ASK = re.compile(r'[？?]|哪|什么|谁|几[天集话点号日]|多少|啥|什么时候|记得|来着|吗|没取消吧|还算数|还作数|没忘吧')
_TIME = re.compile(r'(?:[早晚]上|上午|中午|下午|傍晚|凌晨)?(?:[一二两三四五六七八九十\d]{1,3}点半?|\d{1,2}[:：]\d{2})')
_FOLLOW = re.compile(r'(?:那|所以|可是|对了|还有|[，, ]){0,3}(?:哪一?天|什么时候|几点|时间|周几|星期几|'
                     r'几集|只看几集|看多少集|看几集|片名|哪一?部|看哪一?部|看什么|谁先约的|后来呢)'
                     r'[呀呢啊吗。？?!！~～ ]*')
_FICTION = re.compile(r'小说|剧本|剧情|原作|假装|假设|假如|如果|要是|比如|做梦|梦到|梦见|编个|开玩笑|'
                      r'翻译|代写|出处|来源|出自|台词|扮演|改写|造句|解释|转述|暗号|昵称|称呼|口令|预约|签约|合约|约束|大约|看医[生师]|看病|看诊|看房|看牙')
_OTHER = re.compile(r'他|她|彩[叶葉]|[辉輝]夜|朋友|同桌|同事|同学|室友|邻居|别人|家人|爸|妈|哥|兄弟|妹|(?<!小)姐|弟|'
                    rf'我(?:跟|和|陪|与)(?!{_NAME})|你(?:跟|和|陪|与)(?!我)|'
                    rf'(?:^|[，,。 ]|[一二三四五六日天末])(?:和|跟|与)(?!{_NAME}|我)')
# A date is not the subject in "周六小林约我". For an invitation *to me*,
# require the actor to be Yachiyo, or absent in a direct request ("有空陪我…").
_TO_ME = re.compile(r'(?:^|[，,。！？!? ])([^，,。！？!? ]*?)(?:陪我|跟我|和我|邀(?:请)?我|约我)')
_ADDRESSEE = re.compile(rf'(?:{_NAME}|我想邀请|我想请你|我想让你|想请你|能|能不能|要不要|愿不愿意|愿意|可以|可不可以|有空|'
                        r'想不想|赏个?脸|下次|回头|周末|当时|之前|上次|刚才|再|来|一起|想|先|晚上|今天|早上|下午|请|呀|那|就|约好了?)*')
_ACTIVITY = (
    ('watch', re.compile(r'看(?!法|起来|样子|见|来)|观影|追剧|追番|几[集话]|第几集')),
    ('listen', re.compile(r'听|音乐|几首')),
    ('play', re.compile(r'游戏|开黑|打一局|玩')),
    ('sing', re.compile(r'合唱|唱歌|一起唱')),
    ('watch', re.compile(r'电影|片子|放映')),
)
_OFFER = re.compile(rf'{_INVITE}|{_PEOPLE}.{{0,10}}(?:一起|要不要|约好|说好|约定|下次)|'
                    rf'陪我|我(?:能|想|可以|要)?请你|我.{{0,8}}陪你|[跟和](?:{_NAME}|我).{{0,10}}一起|一起[看听玩唱]')
_SUGGEST = re.compile(r'可不可以|好不好|要不要|怎么样|可以吗|行不行|能不能|你能陪|愿不愿意|愿意|想不想|有空|'
                      r'(?<!了)吧[呀啊。！？!? ]*$|我想|我能|请你')
_ASK_JOIN = re.compile(r'一起[看听玩唱].{0,15}吗')
_LIMIT = re.compile(r'(?:(?:只|就|最多|说好|咱们|先|只能|答应我|只许|再){1,3}(?:看|追|听|玩)|看完|先说好|就|只|最多)'
                    r'(?:第)?[零一二三四五六七八九十两\d]{1,3}(?:集|话|首|局|分钟)')
_PLAYED = re.compile(r'看过|看完|看到|看了|放过|播了|播放|听过|听完|玩过|玩了|第几集|第几话')
_NO = re.compile(r'别再|不想再|不曾|没有|从没|从来没|没(?:和你|跟你|约|答应|说过)|骗你的|别当真|说着玩')
_REVISE = re.compile(r'改约到|改期到|延期到|推迟到|提前到|调整到|延到|改到|改在|改成|改约|挪到|换到|换成|改看|改期|延期|推迟|推到')
_CHANGE_REQUEST = re.compile(
    rf'(?:能不能|能|可以|可不可以|想不想|不如|要不|要不要|应该|你想|我想|该)(?:把.{{1,18}}?)?(?:{_REVISE.pattern})|'
    rf'(?:{_REVISE.pattern}).{{0,16}}(?:可以吗|可以不|行不行|行吗|好吗|好不好|合适|好呢|怎么样|如何|方便吗)')
_BRIEF_CHANGE = re.compile(
    r'(?:(?:小八|八千代|不好意思|抱歉|对不起|那|我们|咱们|那就|还是|要不|能不能|能|可以|可不可以|这次|先|就|临时|只能|得|[，, ]){0,6})'
    r'(?:改到|改成|挪到|换到|改期|延期|推到|推迟到?|取消|作废|不约|不看|不去|改天)'
    rf'(?:{_DAY.pattern})?'
    r'(?:早上|晚上|上午|中午|下午|傍晚)?(?:[一二两三四五六七八九十\d]{1,3}点半?)?(?:可以吗|好不好|行吗)?[了吧呀啊哦呢啦吗？?。！!~～ ]*')
_TOPICAL = re.compile(r'之前的约|先前的约|上次的约|那(?:个|天的|一场|次)?约|邀约|邀请|一起看|说好|约好|约定|约的')
_CHANGE_QUERY = re.compile(r'你还记得|什么时候|为啥|为什么|来着|有没有|是不是|取消了吗|改了吗|推迟了吗|哪天|几[点集]')
_REFUSE = re.compile(r'别(?:再)?提.{0,8}(?:邀|约|看片|看电影)|不要(?:再)?聊.{0,8}(?:邀|约|看片|看电影)')


def _schedule(text):
    # “只看一集，不然明天起不来” is about a limit, not a meeting tomorrow.
    def timing(segment):
        separator = r'[，,。]\s*'
        if _LIMIT.search(segment):
            separator = r'(?:[，,。]\s*|\s+|(?<=[集话首局钟呀哦啊吧呢]))'
        return re.split(separator + r'(?:不然|要不然|否则|因为|毕竟|免得)', segment, 1)[0]
    return '\n'.join(timing(segment) for segment in without_titles(text).splitlines())


def _days(text):
    return {normalize(day) for day in _DAY.findall(_schedule(text))}


def _periods(text):
    return periods(_schedule(text))


def _activity(text):
    plain = without_titles(text)
    return next((key for key, pattern in _ACTIVITY if pattern.search(plain)), '')


def _other_party(plain):
    return (_OTHER.search(plain) or any(not _ADDRESSEE.fullmatch(prefix)
            for prefix in _TO_ME.findall(_TIME.sub('', _DAY.sub('', plain)))))


def unrelated_plan(text):
    """An unknown name can outrank a shared date or title, e.g. 小林和我约好."""
    plain = without_titles(text)
    return bool(re.search(r'约|邀|说好|陪我|一起.{0,12}还[算作]数', plain) and _other_party(plain))


def _personal(text):
    plain = without_titles(text)
    # “这次换我约你” can name an occasion in this chat. Explicit requests to
    # omit history are still checked on the unmodified text in _usable.
    occasion = re.sub(r'(?:这一次|这次|这回)(?=换我|轮到我|由我|我约|我想约|我来约|咱们只看|我们只看|我们看|我们约)', '', plain)
    return (0 < len(text) <= 240 and not _FICTION.search(plain) and not _other_party(plain)
            and not another_speaker(plain) and not QUOTED_SPEECH.search(plain)
            and not requests_verbatim(plain) and not indirect_or_temporary(occasion))


_NO_PACT = re.compile(
    r'例子|举例|打个比方|练习题|造句|翻译|剧本|台词|小说里|转述|排练|写一段|编的|编个|开玩笑|只是说说|'
    r'别再?提(?:这|了|起|$)|不许提|不要再?提|当我没说|就当没|反悔|没答应|没同意|不同意|不作数|别当真|才怪|'
    rf'(?:说|写|讲|告诉我|转告|问)(?:过|了|的是)?[，,:： ]*{_PEOPLE}.{{0,12}}(?:约好|说好|约定)')
_NOT_SETTLED = re.compile(r'还没定|没定好|还没确定|没说定|暂定|待定|不一定|说不准|备选|可能要改|或者?|二选一')


def unsupported_plan(text):
    """Reject a frame around an apparent promise, even in a later clause."""
    plain = without_titles(text)
    return bool(_PACT.search(plain) and _NO_PACT.search(plain))


def uncertain_plan(text):
    plain = _schedule(text)
    return bool(_NOT_SETTLED.search(plain)
                or timing(plain, local_today()).activity.dates is None)


_DATED_PACT = re.compile(
    rf'(?:{_DAY.pattern}|上次|之前|刚刚?|前天|那天)?'
    rf'(?:{_PEOPLE}|我(?:昨[天晚]|刚才|之前)[跟和]你)'
    rf'(?:{_DAY.pattern}|上次|之前|刚才|那天)?(?:已经|一起|就)?(?:约好|说好|约定好)了?'
    rf'(?:在|等到)?(?:{_DAY.pattern})(?:早上|晚上|下午|上午|中午|傍晚)?(?:{_TIME.pattern})?'
    r'(?:再|一起|一块儿?){0,2}(?P<work>(?:看电影|看动画|看|听歌曲|听|玩游戏|玩|追|(?:只|就|最多)?[看追]一集)…'
    r'(?:[，,](?:这次|咱们|我们)?(?:只看一集|就看一集|最多看一集|不看第二集))?)[了啦啊呀]?')


def dated_agreement(text):
    """A clear agreement is a past fact, although playback is still in the future."""
    line = without_titles(text.strip(' 。！!'))
    return len(titles(text)) == 1 and _personal(text) and bool(_DATED_PACT.fullmatch(line))


def limited_agreement(text):
    """A viewing limit in the next clause belongs to the agreement, never to a general taste."""
    if not re.search(r'[，,]', text):
        return ''
    phrase = re.split(r'[，,](?:不然|否则|免得)', text.strip(' 。！!'), 1)[0]
    if (re.search(r'[，,].*集$', without_titles(phrase)) and dated_agreement(phrase)
            and not re.search(r'没说定|可以吗|好吗|[？?]', without_titles(text))):
        return phrase
    return ''


def plan_question(text, previous=()):
    """Return the original request on an adjacent follow-up, never a guessed plan."""
    if previous and _FOLLOW.fullmatch(text.strip()):
        return plan_question(previous[-1])
    line = without_titles(text)
    if not _personal(text) or _PLAYED.search(line) or _REFUSE.search(line):
        return ''
    if not _ASK.search(line) or _CHANGE_REQUEST.search(line):
        return ''
    if _activity(text) and re.search(r'还算数|还作数|没忘吧|没取消吧', line) and (
            _SHARED.search(line) or _TOPICAL.search(line) or titles(text) or '一起' in line):
        return text
    named_change = len(titles(text)) == 1 and re.search(r'把\s*…\s*(?:改到|改在|挪到|推迟到|提前到)', line)
    if (_SHARED.search(line) and (_activity(text) or _PACT.search(line) or named_change) and _REVISE.search(line)
            and re.search(r'哪天|哪一天|周几|星期几|几点|什么时候|几号|哪晚', line)
            and re.search(r'还记得|记不记得|之前|上次|后来|最后|来着|已经|了[呀呢吗啊？? ]*$', line)
            and not _SUGGEST.search(line) and not re.search(r'好呢|合适|该|想|准备|打算|能改|不如|应该', line)):
        return text
    dated = bool(_days(text))
    if (dated and _activity(text) and not _SUGGEST.search(line)
            and re.search(r'来着|还记得|记不记得|原定', line)
            and (_SHARED.search(line) or re.match(r'^(?:那|小八|八千代|[，, ]){0,3}(?:' + _DAY.pattern
                                                 + r')(?:早上|上午|晚上|下午|中午)?(?:说好|约好|原定)', line))):
        return text
    if not _SHARED.search(line) or (_SUGGEST.search(line) and not _PAST.search(line)):
        return ''
    if not (_PACT.search(line) or (_PAST.search(line) and re.search(_INVITE, line))):
        return ''
    if not (_activity(text) or titles(text) or dated
            or re.search(r'哪天|哪一天|周几|星期几|几点|什么时候|哪晚|时间|见面|约在|做什么|干什么', line)):
        return ''
    return text


def _offer(text):
    plain = without_titles(text)
    if (not _personal(text) or not _activity(text) or _changed(plain)
            or _NOT_AN_INVITE.search(plain) or _PLAYED.search(plain) or _NO.search(plain) or re.search(r'哪|什么|啥|来着|几集|几天|谁|几部', plain)
            or plan_question(text)):
        return False
    if _PACT.search(plain) and _SHARED.search(plain) and not _ASK.search(plain):
        return True
    return bool(_OFFER.search(plain) and (re.search(_INVITE, plain) or _SUGGEST.search(plain)
                                         or _days(text) or _ASK_JOIN.search(plain) or re.search(r'下次|等会儿?|周末', plain)))


def breaks_watch_plan(text):
    """A fresh shared offer or a retraction supersedes an earlier request to stop."""
    return _offer(text) or bool(_personal(text) and _NO_PACT.search(without_titles(text)))


def single_screening(text):
    """A film named in this invitation, without other media or a choice of titles."""
    return len(titles(text)) == 1 and _activity(text) == 'watch' and not clip_kind(text)


def other_screening_change(question, turns):
    """If the only nearby invitation is for another title, don't borrow its date."""
    wanted = titles(question)
    if len(wanted) != 1 or not _REVISE.search(without_titles(question)):
        return False
    return (not any(titles(line) & wanted for line in turns)
            and any(single_screening(line) and _offer(line) for line in turns))


def offers_another_day(text):
    """For a proposed change. Asking which day works still invites a suggestion."""
    plain = without_titles(text)
    return bool(len(titles(text)) == 1 and _REVISE.search(plain) and _days(text)
                and re.search(r'(?:改到|换到|挪到|改在|推迟到|提前到)(?:这|下|本)?' + _DAY.pattern, plain)
                and not re.search(r'哪天|哪一天|几点|什么时候|哪个|或者|还是(?:明天|周|星期)', plain))


def proposed_clock(text):
    """Only a time given after the request to move, not the old appointment."""
    change = _REVISE.split(without_titles(text))[-1]
    return bool(_TIME.search(change))


def _same_activity(question, statement):
    activity = _activity(question)
    return ((not activity or _activity(statement) == activity)
            and clip_kind(question) == clip_kind(statement)
            and titles(question).issubset(titles(statement)))


def saved_timing(statement, recorded):
    return timing(_schedule(statement), recorded_day(recorded))


def planned_day(text, recorded):
    if _PACT.search(without_titles(text)) and _activity(text):
        return saved_timing(text, recorded).activity.single()
    return None


def same_plan(question, statement, *, recorded=None, today=None):
    """Dated notes and the undated chat window have different evidence."""
    if not _same_activity(question, statement):
        return False
    if recorded is not None:
        asked = timing(_REVISE.sub('', _schedule(question)), today or local_today(), question=True)
        return asked.accepts(saved_timing(statement, recorded))
    # Legacy transcripts and public examples can only support matching the words.
    days, slots = _days(question), _periods(question)
    return (not days or bool(days & _days(statement))) and (not slots or bool(slots & _periods(statement)))


_ABANDONED = re.compile(r'取消|作废|不算数|不约了|约.{0,7}算了|推掉|改期|延期|没法去|没空去|没去成|去不了|没看成|没听成|没约成|不去了|'
                         r'不看了|先不看|先不听|先不玩|搁置|鸽了|改天再')
_HESITATE = re.compile(r'可能|似乎|说不定|或许|好像|我想|考虑|想不想|要不要|猜|是不是|听说|以为|记不清|拿不准|'
                       r'大概|打算|谁说|(?:没|(?<!要)不|未|别)(?:有|想|要|用|必|会|曾|打算){0,2}(?:取消|改|推迟|延期|作废|不看)')
_OTHER_CHANGE = re.compile(r'课程?|航班|车票|机票|订单|会员|订阅|作业|上班打卡|放映|上映|片库|收藏|培训|发布|演唱会|首映|看书')


def _changed(plain):
    return _ABANDONED.search(plain) or _REVISE.search(plain) or '改天' in plain


def _clear_change(text):
    plain = without_titles(text)
    if len(titles(text)) > 1 or _HESITATE.search(plain) or _CHANGE_QUERY.search(plain):
        return False
    # A reason can mention a class or a flight. Only its actual cancellation
    # competes with the proposed change of date in the next clause.
    return not any(_OTHER_CHANGE.search(clause) and _changed(clause)
                   for clause in re.split(r'[，,。；;！？!?]', plain))


def rescheduling(text):
    """The answer matters when a new date was proposed but may have been declined."""
    return bool(_REVISE.search(without_titles(text)))


def revised_plan(text):
    """A superseded plan must not be learned just because it precedes a comma."""
    plain = without_titles(text)
    return bool((_PACT.search(plain) or _TOPICAL.search(plain) or (_SHARED.search(plain) and _activity(text)))
                and (_changed(plain) or _NO.search(plain)))


_MOVED_TO = re.compile(
    rf'(?:改约到|改到|改成|改在|挪到|换到|推迟到|提前到|调整到|延到|改期到|延期到)'
    rf'(?P<slot>(?:{_DAY.pattern})(?:早上|晚上|上午|下午|中午|傍晚|凌晨)?(?:{_TIME.pattern})?)'
    r'(?:了|啦|了哦|了呀|了噢|了啊|了哈)?[。！!~～ ]*$')
_OLD_PLAN = re.compile(
    rf'^(?:昨天|昨晚|刚刚?|之前|上次|原来|本来)?{_PEOPLE}'
    rf'(?:之前|早就|原定|本来|先前|原来|昨天|昨晚|上次|已经|刚刚?|原先|定在|约好|说好|约定好?|决定|了|把|将|在|'
    rf'{_DAY.pattern}|早上|晚上|上午|下午|中午|傍晚|凌晨|{_TIME.pattern}|一起|一块儿?){{0,10}}'
    r'(?P<verb>看|听|玩)(?:电影|动画|歌曲|游戏)?…'
    r'(?:的|时间|日期|事[情]?|安排|计划|约定|那一?场|这场|那个约|这次|后来|我们|咱们|已经|现在|刚刚?|确定|'
    r'正式|最后|又|都|双方|商量好|说好|约好|决定|了|[，, ]){0,10}$')
_TIME_SETTLED = re.compile(r'已经|确定|商量好|说定|决定|正式|说好了?把|说好了?(?=改到|挪到|换到|改成)')
_NOT_FINAL = re.compile(r'能不能|可以|好吗|同意吗|不[如行]|要不|能否|会不会|可否|想|能改|请|建议|准备|打算|吧|'
                        r'才怪|开玩笑|算了|取消|不要|没[有说]|不是|不改|能换|先别|别再|暂时|可惜|算不算|再说|尽量')


def changed_booking(text):
    """Return the old reference and a proposed summary, never a calendar action."""
    if not _personal(text):
        return None
    value = text.strip()
    move = _MOVED_TO.search(value)
    if not move:
        return None
    prefix = value[:move.start()]
    title = re.findall(r'《[^《》\r\n]{1,64}》', prefix)
    if len(title) != 1:
        return None
    plain = without_titles(value)
    if (_ASK.search(plain) or _HESITATE.search(plain) or _NOT_FINAL.search(plain)
            or unsupported_plan(value) or _NOT_SETTLED.search(plain)):
        return None
    # A bare “改到明晚” can be a request. Require an explicit report of agreement.
    if not (_TIME_SETTLED.search(plain) or '了' in value[move.end('slot'):]):
        return None
    old = _OLD_PLAN.fullmatch(without_titles(prefix))
    if not old or _REVISE.search(without_titles(prefix)):
        return None
    slot = move['slot']
    concrete = timing(slot, local_today())
    if concrete.activity.dates is None or concrete.minute is None or len(concrete.periods) > 1:
        return None
    return prefix, f"我们约好{slot}一起{old['verb']}{title[0]}"


def rescheduled_text(change, original):
    """Change only the date. Leave complex plans intact until the owner edits them directly."""
    if not change or not dated_agreement(original):
        return ''
    match = _DATED_PACT.fullmatch(without_titles(original.strip(' 。！!')))
    title = re.search(r'《[^《》\r\n]{1,64}》', original)
    new = _DATED_PACT.fullmatch(without_titles(change[1]))
    if not title or not new or match['work'].count('…') != 1:
        return ''
    activity = match['work'].replace('…', title[0])
    return change[1][:new.start('work')] + activity


def duplicate_booking(summary, rows, today):
    """Do not create another copy of an existing screening, even on a stale review."""
    return any(row.kind == 'event' and row.enabled and row.state == 'active'
               and dated_agreement(row.text)
               and same_plan(summary, row.text, recorded=row.first_recorded, today=today)
               for row in rows)


def cancelled_plan(text):
    """Only a short, unambiguous withdrawal can put an existing plan up for review."""
    plain = without_titles(text)
    if (_MOVED_TO.search(text) or not _personal(text) or unsupported_plan(text) or _NOT_SETTLED.search(plain)
            or not _clear_change(text) or _ASK.search(plain) or not _ABANDONED.search(plain)
            or not (_TOPICAL.search(plain) or _SHARED.search(plain))):
        return False
    if len(titles(text)) != 1 and not (not titles(text) and _days(text) and _activity(text)):
        return False
    return bool(_activity(text) or _TOPICAL.search(plain))


def _update(offer, text, direct):
    """Adjacency helps bind an omitted subject. Alone it is not evidence of a change."""
    plain = without_titles(text)
    kind, works, dates = _activity(text), titles(text), _days(text)
    same_title = bool(works & titles(offer))
    same_day = bool(dates & _days(offer))
    if not _clear_change(text) or (kind and kind != _activity(offer)) or (works and clip_kind(text) != clip_kind(offer)):
        return False
    if not _changed(plain) and (_PLAYED.search(plain) or _ASK_LIMIT.search(plain)):
        return False
    if not _REVISE.search(plain):
        if dates and _days(offer) and not same_day:
            return False
        periods = _periods(text)
        if periods and _periods(offer) and not periods.intersection(_periods(offer)):
            return False
    if works and not same_title and (not direct or not _REVISE.search(plain)):
        return False
    if same_title:
        return True
    if direct:
        if _LIMIT.search(plain) or _BRIEF_CHANGE.fullmatch(plain.strip()):
            return True
        tail = re.split(r'[，,]', plain)[-1].strip()
        if same_day and not _OTHER_CHANGE.search(plain) and _BRIEF_CHANGE.fullmatch(tail):
            return True
    return bool((direct or same_day) and (_TOPICAL.search(plain) or (kind and _SHARED.search(plain))))


def local_plan_turn(text):
    """Keep only the local calendar day of a dated invitation in the open window."""
    item = {'role': 'user', 'content': text}
    if _days(text) and _personal(text) and (_offer(text) or _changed(without_titles(text))):
        item['_plan_on'] = local_today().isoformat()
    return item


def _mentioned_time(item, anchor):
    text = _schedule(item['content'])
    # The time *proposed* in “周六不行了，改到周日可以吗” is Sunday.
    # Only the preserved answer can tell us if the proposal was accepted.
    parts = _REVISE.split(text)
    return timing(parts[-1] if len(parts) > 1 and _DAY.search(parts[-1]) else text, anchor)


def mentioned_day(item):
    anchor = recorded_day(item.get('_plan_on'))
    if not anchor:
        return ''
    today = local_today()
    if today == anchor:
        return ''
    return activity_label(_mentioned_time(item, anchor), today)


def _matches_history(history, selected, question, evidence):
    if not any(history[i].get('_plan_on') for i in selected):
        return same_plan(question, evidence)
    if not _same_activity(question, evidence):
        return False
    today = local_today()
    asked = timing(_REVISE.sub('', _schedule(question)), today, question=True)
    for i in selected:
        item = history[i]
        anchor = recorded_day(item.get('_plan_on'))
        if anchor and asked.accepts(_mentioned_time(item, anchor)):
            return True
    return False


def plan_indices(history, question, lower, stop_words, gaps=()):
    """Find one offer, its last limit and the last two changes within the recall window.

    Return indices only. The caller must apply the exact same privacy, rejection
    and visible-history checks as for any other retrieved conversation.
    """
    updates = []
    for index in range(len(history) - 3, lower - 1, -2):
        user, answer = history[index:index+2]
        if user['role'] != 'user' or answer['role'] != 'assistant':
            break
        text = user['content']
        if any(word in text for word in stop_words) or _REFUSE.search(without_titles(text)):
            break
        if len(text) > 240:
            continue
        plain = without_titles(text)
        if _changed(plain) or _LIMIT.search(plain) or revised_plan(text):
            if _personal(text) and _clear_change(text):
                updates.append(index)
            continue
        if not _offer(text):
            continue
        selected = [index]
        evidence = text
        for later in reversed(updates):
            change = history[later]['content']
            if _update(evidence, change, later == selected[-1] + 2 and later // 2 not in gaps):
                selected.append(later)
                evidence += '\n' + change
        # A change belongs to its own preceding offer, never to an older one.
        updates.clear()
        if _matches_history(history, selected, question, evidence):
            # Several changes of date should not displace "only one episode".
            # Retain the previous proposal as well when the last one was declined.
            changes, limits = [], []
            for i in selected[1:]:
                (changes if _changed(without_titles(history[i]['content'])) else limits).append(i)
            return [index] + sorted(changes[-2:] + limits[-1:])
    return []


# These signals are about what the speaker is doing now. A question about
# an old invitation gets a different kind of evidence from plan_indices.
_MEDIA = re.compile(r'一起[看听玩]|看场|看部|看一[场部集]|看个|电影|动画|听歌|听首歌|游戏|追剧|放映|开黑|看片|看剧|合唱|来一局')
_NOT_AN_INVITE = re.compile(r'你(?:来)?[挑选]|推荐|挑哪|选哪|查[查一]|搜[搜一]|联网|播放|打开|帮我|解释|怎么[看做回]|'
                            r'告诉我|说说|讲讲|讲一讲|听听你讲|介绍|谁写|作词|作曲|作者|出处|创作|歌词|'
                            r'你觉得|你知道|为什么|为啥|该不该|建议|(?<!想)不想|(?<!愿)不愿|不约|不能陪|拒绝|'
                            r'看看我|我写的|什么意思|啥意思|一直都是|早就|你.{0,5}能唱吗|能不能唱|来历')
_PAST_OFFER = re.compile(r'还记得|刚才|上次|那时|当时|是我先|说过|说好|约好|答应过|约过|约了|又来')
_ASK_LIMIT = re.compile(r'第几|哪一?集|几集|看到哪|看到了|更新|播到|上次|昨天|看完了|你还记得|能不能看|谁说|来着|我只看了|为什么|取消了吗')


# Conversational hints that have not turned into a promise. Only the user's
# adjacent remarks count. An eager answer from the model cannot confirm a seat.
_TICKET = re.compile(r'电影票|戏票|演出票|场票|音乐会的?票|门票|票.{0,6}买好|买.{0,6}张票|空[位座]|座位|放映厅')
_SPARE = re.compile(r'多(?:余|买|了|出)|空着|还空|空[位座]|留了?一|还剩|剩下|另一张|两张|第二张|没想好.{0,4}给谁')
_TICKET_USE = re.compile(r'退[了张]?票|(?<!演)出票|出售|转让|卖|票价|多少钱|怎么[办用做]|选座|换票|哪[个里]买|怎么[买退]|'
                         r'送给|留给|已经约|有人选|没人要|一个人[看去]|火车|公交|飞机|机票|车票|投票|罚[单票]')
_INVITE_BACK = re.compile(r'(?:不然呢|你猜|猜[中对]了?|被你[发猜]|你都知道|就是这个意思|都这么说了|'
                           r'你.{0,6}(?:理解|觉得|想).{0,7}(?:可以|行|没错)|替你|给你|写.{0,5}名字|名字.{0,7}写|坐.{0,3}排)')
_OFFER_TIME = re.compile(r'(?:赏个?脸(?:陪我)?|有空|能来|一[起块]儿?[去来]|愿意来|要不要来|一起吗|想不想去)'
                         r'[吗呢啊呀哦噢嘛吧？?！!~～。 ]*$')
_MONITOR = re.compile(r'监督我|拦(?:着|住|一下)?我|看(?:着|住)我|管住我|让我停|帮我喊停|提醒我.{0,6}停|别让我.{0,6}(?:继续|再看|点开)')
_LIMIT_WATCH = re.compile(r'(?:只|最多|就|说好|只许|只能)(?:再)?(?:看|追)(?:到)?(?:这|第|最后)?[一二三四五六七八九十两\d]{0,3}集|看完这(?:一)?集就停')
_TEMPTED = re.compile(r'(?:想|忍不住|要是|如果).{0,9}(?:下一?集|再看|点开|继续看)|(?:再|多)看(?:一|下一)集|'
                       r'下一集.{0,8}(?:行吗|可以吗|能看吗|怎么办)')
_OTHER_TIME = re.compile(r'明天|后天|明晚|以后|下次|昨天|上回|那天|上次')
_MOVE_ON = re.compile(r'换个话题|不说这个|算了|不聊|先别|你别管|不用|改主意|别拦|别管|不要[你管]|不需要|不许|没说|没让')
_OPERATE = re.compile(r'搜索|搜一下|查一下|联网|定时|设置|预约|播放|怎么做|提醒功能|自动|闹钟|打开|跳到|切到|替我关')


_SUMMARY_FIELDS = (
    ('title', re.compile(r'哪一?部(?:动画|电影|片子|剧)?|片名|什么片')),
    ('day', re.compile(r'哪一?天|哪晚|星期几|周几|几号')),
    ('clock', re.compile(r'几点(?:钟)?')),
    ('limit', re.compile(r'几集|多少集')),
)
_RECAP_WORDS = re.compile(r'后来|最后|那天|那次|当时|之前|上次|上回|先前|刚才|你|还|记不记得|记得|说好|约好|约定|定好|'
                          r'一次|一回|最多|每次|一起|动画片|动画|电影|片子|把|的|了|是|先|只|要|能|就|想|看|来着|'
                          r'咱们|咱俩|我们俩?|我俩|我和你|我跟你|改到|改在|挪到|推迟到|提前到|换到|'
                          r'[，,。？！!?…~～啊呀吗呢 ]')
_AGREED = re.compile(r'好[呀啊哇呢的哦啦，。！]|行[呀啊哇，。！]|没问题|就这么定|那就|说定|我愿意|可以[呀啊，。！]|约好了')
_UNSETTLED = re.compile(r'不[行能对好]|没(?:空|时间|法)|有事|没(?:有)?(?:答应|同意)|再说|不确定|够呛|不一定|取消|不看|改天|要不|看情况|'
                         r'不过|但是|可是|恐怕|不方便|也许|可能|没定|再商量|再想想|先等等|待定|说不准|不去')


def screening_answer(question, exchanges):
    """Only narrow a recap of a settled screening. Keep uncertain plans intact."""
    plain = without_titles(question)
    if not exchanges or len(plain) > 95:
        return ''
    fields = set()
    for name, pattern in _SUMMARY_FIELDS:
        plain, n = pattern.subn(' ', plain)
        if n:
            fields.add(name)
    if not fields or _RECAP_WORDS.sub('', plain):
        return ''
    original = exchanges[0][0]
    if _activity(original) != 'watch' or clip_kind(original) or len(titles(original)) != 1:
        return ''
    changed = limited = accepted = False
    timed = bool(_TIME.search(without_titles(original)))
    for i, (request, reply) in enumerate(exchanges):
        if cancelled_plan(request):
            return ''
        revised = rescheduling(request)
        if not i or revised:
            answer = without_titles(reply)
            accepted = (_AGREED.search(answer) and not _UNSETTLED.search(answer)
                        and not reply.rstrip().endswith(('?', '？')))
        if revised:
            if titles(request) - titles(original) or not _days(request):
                return ''
            changed = True
            timed = bool(_TIME.search(without_titles(request)))
        if _LIMIT.search(without_titles(request)) and '集' in without_titles(request):
            limited = True
    if not accepted:
        return ''
    intro = '他问的是你们之前的邀约。'
    if changed and limited and (timed or 'clock' not in fields) and {'title', 'day', 'limit'} <= fields:
        return intro + '只报片名、双方改约后的时间和说好的集数。用书名号开头，说完集数就停。'
    if fields == {'title'}:
        return intro + '他只问片名。只说作品名，用书名号。'
    if fields == {'limit'} and limited:
        return intro + '只答说好看几集。说好看几集和实际看到哪儿也要分开。直接报出约定的集数，三个字。'
    if fields == {'clock'} and timed:
        return intro + '他只问几点。只说几点，几个字。'
    if fields == {'day'} and changed:
        return intro + '只说改后的那一天。用最后商定的日期作答，几个字。'
    return ''


def _ticket(plain):
    return bool(_TICKET.search(plain) and not _TICKET_USE.search(plain) and _personal(plain))


def _stop_after(text):
    # The preceding sentence can refer to characters in the episode. The
    # limits and request for help have to come from the speaker themself.
    line = re.split(r'[。！？!?]', without_titles(text).rstrip('。！？!? '))[-1]
    return (_MONITOR.search(line) and _LIMIT_WATCH.search(line) and _personal(line)
            and not _MOVE_ON.search(line) and not _OPERATE.search(line)
            and not _ASK_LIMIT.search(line) and not re.search(r'了吗|上回|还记得|有没有', line))


_EXPECTATION = re.compile(
    rf'(?:小八[，, ]*)?(?:{_NAME})(?:刚才|怎么|听着|听起来|好像|是不是|还|该不会|原来|其实|真的|就|这么|那么|这么一说){{0,5}}'
    r'(?:松了?一?口气|(?:还?挺|有点|很)?期待的?|挺想去的?|盼着呢?|以为我(?:会|要|又)?(?:不去|不来|爽约|放你鸽子))'
    r'[了啦嘛吗呀啊吧呢哦噢诶么！？?。~～ ]*')
_INCONVENIENCE = re.compile(
    r'(?:小八[，, ]*)?(?:对不起|抱歉|不好意思|又要?让你等了|我是不是很麻烦|给你添麻烦了|总让你改时间|又麻烦你了)'
    r'(?:[，,。 ]*(?:又要?让你等了?|让你白等了?|我又改时间了|我老是改时间|总让你改时间|我是不是很麻烦|你会生气吗|给你添麻烦了))?'
    r'[了吧啊呀啦呢哦噢嘛吗！？?。~～ ]*')


def _implicit(text, previous):
    plain = without_titles(text)
    if (_OPERATE.search(plain) or _MOVE_ON.search(plain) or another_speaker(plain)
            or QUOTED_SPEECH.search(plain)):
        return ''
    if _stop_after(text):
        return 'supervise'
    if previous and plain == text and _personal(text) and changed_booking(previous[-1]):
        if _EXPECTATION.fullmatch(plain.strip()):
            return 'relief'
        if _INCONVENIENCE.fullmatch(plain.strip()):
            return 'inconvenience'
    if _NOT_AN_INVITE.search(plain) or _PAST_OFFER.search(plain):
        return ''
    recent = tuple(without_titles(t) for t in previous[-2:])
    last = recent[-1] if recent else ''
    if (_TEMPTED.search(plain) and not _OTHER_TIME.search(plain)
            and _personal(re.sub(r'如果|要是', '', plain))):
        still_watching = _stop_after(last) or (len(recent) == 2 and _stop_after(recent[0]) and _personal(last)
                                              and re.search(r'你|小八|好呀|知道啦|说好', last)
                                              and not _MOVE_ON.search(last))
        if still_watching:
            if re.search(r'(?:你|小八|八千代)(?:自己|还|也|真|其实){0,3}(?:想不想|想|愿不愿意|要不要)', plain):
                return 'her_interest'
            if not re.search(r'你[要愿肯]', plain):
                return 'tempted'
    if not _personal(plain) or _TICKET_USE.search(plain):
        return ''
    if (_OFFER_TIME.search(plain) and not re.search(r'[跟和](?!你|我|小八|八千代)|是不是|不是问', plain) and not _NO.search(plain)
            and (_ticket(last) or (len(recent) == 2 and _ticket(recent[0])
                                   and _INVITE_BACK.search(last) and not _MOVE_ON.search(last)
                                   and not _other_party(last)))):
        return 'invite'
    if (_SPARE.search(plain) and _ticket(plain) and not re.search(r'有没|是不是|吗|有几|还剩几', plain)
            and not _PACT.search(plain) and not re.search(_INVITE, plain)):
        return 'spare'
    return ''


def plan_interaction(text, previous=()):
    """Address a change or an invitation, without treating it as history or a booking."""
    implied = _implicit(text, previous)
    if implied:
        return implied
    if not _personal(text):
        return ''
    plain = without_titles(text)
    if _OPERATE.search(plain) or '帮我' in plain:
        return ''
    if changed_booking(text):
        return 'moved'
    changed = _changed(plain)
    limit = _LIMIT.search(plain)
    if changed or limit:
        last = previous[-1] if previous else ''
        nearby = last if _offer(last) else ''
        if not nearby and len(previous) > 1 and _LIMIT.search(without_titles(last)) and _offer(previous[-2]):
            nearby = previous[-2]
        if changed and _CHANGE_REQUEST.search(plain) and not _PAST.search(plain):
            if (not _OTHER_CHANGE.search(plain) and not _NO.search(plain) and not _NOT_SETTLED.search(plain)
                    and (nearby or (_SHARED.search(plain) and _activity(text) and titles(text)))):
                return 'move'
        if (changed and not plan_question(text) and _clear_change(text)
                and not re.search(r'(?<!可以)(?<!行)(?<!好)吗[？?]*$', plain)):
            direct = nearby and _update(nearby, text, True)
            clear = (_TOPICAL.search(plain) or _SHARED.search(plain)) and (_activity(text) or titles(text))
            if direct or (clear and (_days(text) or titles(text))):
                return 'move' if _REVISE.search(plain) or '改天' in plain else 'cancel'
        if (limit and nearby and not changed and not _ASK_LIMIT.search(plain)
                and _activity(nearby) == 'watch' and _update(nearby, text, True)):
            return 'limit'
        return ''
    if (not _PAST_OFFER.search(plain) and (titles(text) or _MEDIA.search(plain)) and _offer(text)
            and (re.search(_INVITE, plain) or _SUGGEST.search(plain) or re.search(r'好吗|可以不|陪我.{1,30}吗', plain)
                 or _ASK_JOIN.search(plain))):
        return 'invite'
    return ''
