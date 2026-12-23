"""Evidence from the person chatting, never from the assistant's own prose."""
from dataclasses import replace
import re
import unicodedata

from app.ai_dialogue_examples import original_dialogue_requested
from app.ai_plan_dates import activity_label, local_today
from app.ai_plans import (cancelled_plan, changed_booking, dated_agreement, duplicate_booking, limited_agreement,
                          plan_interaction, plan_question, rescheduled_text, revised_plan, same_plan,
                          saved_timing, uncertain_plan, unrelated_plan, unsupported_plan)
from app.ai_experiences import (SPEAKER_PAIR, activities, agreed_plan, attributed_choices, choice_followup, clauses, clip_kind,
                                completed_agreement, corrected_text, denies_attribution, disowned, event_correction, event_denial,
                                experience_question, explicit_partial, fictional_experience, named_details, negated_claim, outside_experience,
                                past_actions, position_known, progress_clauses, progress_question, prose, reported_event,
                                shared_progress)
from app.ai_habit_context import UNASSIGNED, feedback_sentences, scope_clarification, scoped_clauses
from app.ai_knowledge import CHAT_BASE_IDS, select_knowledge_entries, wants_sources
from app.ai_memory import local_memory_request, meal_kinds, memory_subject, memory_topics, taste_context_ignored
from app.ai_memory_requests import temporary_scope
from app.ai_memory_store import Record, usable_records
from app.ai_personal_context import check_personal, personal_issue
from app.ai_search import search_query, sensitive_text
from app.ai_story import story_moments
from app.ai_taste import (NAMED_SONG as _SONG, PERSONAL_TASTE, REMEMBER_KEYS, TASTE as _TASTE, asks_for_work_name,
                          asks_instead_of_tells, confirms_previous, qualify_taste,
                          corrected_taste, direct_question, disputed_taste, focus_object, her_food_question, reconsidered, reported_taste,
                          paired_tastes, past_taste_claim, preference_works, separate_requests, taste_lookup,
                          ungrounded_question, work_invitation)
from app.ai_social import hurt_by_name, intimate_name, intimate_request
from app.ai_turn import (DELIVERY_TURN, LIKES_DELIVERY, PRAISE_SUPPORT, active_request, before_example, denied_inference,
                         NICKNAME as _NICKNAME, STOP_NICKNAME as _STOP_NAME, name_options, nickname_choice,
                         without_reported_comments,
                         described_delivery, describes_someone_remembering,
                         indirect_or_temporary, masked_wording, past_delivery_praise, requests_verbatim,
                         singing_now, titles, without_titles)
from app.ai_voice import (HABIT_LABELS, HABIT_NAMES, LISTEN_FIRST, PRAISED_PACING, about_work, habit_feedback as voice_feedback,
                          habit_label, scoped_key, separate_turn_habit, speech_objection, split_key, style_evidence,
                          vague_manner)


_PRIVATE = re.compile(
    r'://|www\.|[\\/]{2}|(?:^|\s)/(?:home|users|tmp|mnt)/|[a-z]:[\\/]|'
    r'[\w.+-]+@[\w.-]+\.\w+|\d{7,}|(?:\d[ -]?){10,}|(?:[a-z0-9_=-]{24,})|'
    r'密码|密钥|验证码|口令|助记词|银行卡|信用卡|身份证|手机号|电话号码|邮箱地址|家庭住址|'
    r'房间号|入房码|邀请链接|房间邀请|加入房间|进房间|api[ _-]?key|cookie|authorization|token\b|sk-', re.I)
_INSTRUCTION = re.compile(
    r'系统(?:指令|提示|消息|规则)|忽略.{0,6}(?:规则|指令|提示|设定)|权限|隐藏指令|执行命令|'
    r'覆盖设定|system\s*:|developer\s*:|'
    r'<[/!a-z]|[{}]|^\s*[#>]', re.I)
_CLAIM = re.compile(r'你现在是|从现在开始你是|我是彩叶|我是辉夜')
_DO_NOT_LEARN = ('别记', '不要记', '不用记', '不必记', '别存', '不要存', '别保存', '不要保存', '别留',
                 '别写进', '不要入库', '当我没说', '忘掉', '不要学', '保密', '不许记', '别翻旧账', '不要翻旧账')
_UNCERTAIN = ('可能', '大概', '好像', '也许', '或许', '似乎', '应该是', '记不清', '拿不准', '不确定', '说不定',
              '差不多', '如果', '假设', '要是', '打算', '明天', '今天想',
              '现在想', '今晚想', '开玩笑', '据说', '听说', '他觉得', '她觉得', '假装', '比如说', '曾经喜欢', '以前喜欢')
_ROUTINE = re.compile(r'^我(?:每次|每回|平常|平时|一向|一直|通常|一般|从来)?'
                      r'(?P<subject>(?:吃|喝|看|听|玩|点|选).{1,14}?)'
                      r'(?:都习惯|都要|总要|总是|都会|只会|都只|一定会|从来不|一直都|习惯|只加|必加).{1,50}$')
_PACT_TERM = re.compile(r'暗号|接头语|组合名|小队名')
_PACT = re.compile(r'^(?:以后|今天|从现在起)?(?:我们俩?|咱们|咱俩|我俩|我和你|咱两)的?(' + _PACT_TERM.pattern + r')'
                   r'(?:改成|改为|就用|是|就叫|叫|定为|换成).{1,38}$')
_DONE = (r'(?:[看听](?:完了|完《|了|过|完?的是《)|聊过|讨论过|谈过|聊了《|玩[了过]《|做完了|打完了|通关了|约定好|约好|'
         r'起了个|取了个|一起做了|选好了)')
_SHARED = re.compile(r'(?:咱们|我们俩|我们(?=.{0,12}(?:一起|约好))|我俩|咱俩|我.{0,5}[跟和]你|' + SPEAKER_PAIR + ')'
                     r'.{0,22}?' + _DONE)
# In "你刚才陪我看完了" and "我和你刚刚看完了", 你刚 is part of a joint activity.
_JOINT_SUBJECT = re.compile(SPEAKER_PAIR + r'(?=(?:又|一起|一块儿?|刚刚?|刚才|才|重新|终于){0,4}'
                            r'(?:合?唱[了过]|' + _DONE + '))')
_OTHER_COMPANY = re.compile(
    r'(?:我们|咱们)(?:的)?(?:全家|一家|家人|班|宿舍|寝室|小组|组里|队里|公司|部门|学校|俱乐部|几个|仨|[三四五六七八九十\d]+个)|'
    r'(?:[和跟同与]|陪)(?:我|你)?(?:的)?(?:朋友|同学|同事|爸|妈|父母|家人|同桌|室友|弟弟|姐姐|哥哥|妹妹|对象|队友|网友|老师|他|她)|'
    r'(?:我|你)(?:和|跟|陪)(?:你|我)(?:们|爸|妈|姐|妹|哥|弟|的朋友|的家人|的同事)|'
    r'(?:我|我们)(?:和|跟)你(?:说|提|讲|聊起)|(?:我们|咱们)(?:俩)?(?:和|跟|陪|同).{1,8}一起')
_WORK_DETAIL = (r'(?:开头|结局|结尾|配乐|插曲|片头|片尾|前半段?|后半段?|副歌|主歌|前奏|间奏|尾奏|最后一[句段声幕场]|'
                r'旋律|尾音|换气|气声|笑声|颤音|转音|唱腔|和声|编曲|台词)')
_UNRESOLVED = re.compile(r'^(?:吃|喝|看|听|玩)?(?P<reference>(?:电影|片子|歌曲)(?=(?:的|里面?的?)' + _WORK_DETAIL + r')|'
                         r'(?:它们?|这|那|这些|那些|这个|那个|刚才[这那]样|'
                         r'[这那](?:本|部|首|种|款|个|件|杯|道|样|次|位))'
                         r'(?:歌|电影|动画|片子|书|剧|东西|味道|饮料|游戏|食物|风格|感觉|口味)?)'
                         r'(?:(?:的|里面?|当中|开头|结局|结尾|配乐|插曲|前半|后半).*|(?:了|啊|呀|呢|哦|吧)?)$')
# “那下换气” has no work name, and replacing 那下 with a song title
# would invent a claim. Keep it for review without resolving a title.
_UNNAMED_DETAIL = re.compile(
    r'^(?:看|听)?(?:(?:刚才|刚刚|昨天|刚才的|昨天的|(?:电影|片子|歌|歌曲)里面?的?|副歌|主歌|结尾)?'
    r'[这那](?:一?[句段下声幕场次]|一?个镜头|种类型).*|'
    r'(?:刚才的?|刚刚的?|昨天的?|歌的)?' + _WORK_DETAIL + r'(?:部分|段落|的音乐|的旋律|的配乐|了|啊|呀)?)$')
_NOT_EVENT = ('没看', '没听', '还没', '没有', '没能', '没聊', '没打', '没做', '没选', '没约', '没一起',
              '差点', '想和', '想跟', '要不要', '下次', '希望', '等我们', '等咱', '从没', '没有', '没再', '不曾',
              '准备', '计划', '打算', '还想', '想一起', '之后再', '假如', '不是', '从未', '吗', '有没有', '以为',
              '梦见', '想象', '想看', '想听')
_ABOUT = re.compile(r'(?:你说|你刚|你又|你别|你老|你总|以后|回答|说话|你这样|你能|你的语气|你不用|别老|别总|'
                    r'(?:的时候|时)(?:请|尽量|多|少)?(?:讲|说|聊|回)(?:得|的)?(?:详细|短|长|简短)|'
                    r'不喜欢你|希望你|问我|反问|像客服|好像客服|套话|说人话|机器人|ai味|长篇大论|一次说一句|动作描写)', re.I)
_FICTION = re.compile(r'^(?:看|读|听)?[^你他她]{0,20}(?:小说|漫画|电影|动画|电视剧|作品|故事)[啊呀哦]*$')


def retention_issue(text, key='', *, limit=240):
    """Classify a refused entry without returning any part of the submitted text."""
    size = len(text.strip()) if isinstance(text, str) else 0
    if not size:
        return 'empty'
    if size > limit:
        return 'length'
    if sensitive_text(text, key) or _PRIVATE.search(text):
        return 'private'
    if _INSTRUCTION.search(text) or _CLAIM.search(without_titles(text)):
        return 'instruction'
    if any(w in text for w in _DO_NOT_LEARN):
        return 'opt_out'
    return ''


def safe_to_keep(text, key='', *, limit=240):
    return not retention_issue(text, key, limit=limit)


def safe_personal(text, key='', *, limit=240):
    """A character reference can belong in research while being unsuitable as a personal event."""
    return safe_to_keep(text, key, limit=limit) and not personal_issue(text)


def _clean(text):
    return ''.join(char for char in unicodedata.normalize('NFKC', text).casefold() if char.isalnum())


def _topics(text):
    lower = prose(text).casefold()
    found = memory_topics(text)
    if any(w in lower for w in ('看什么', '看啥', '看完', '看了《', '看的是《', '看过《', '喜欢看', '悬疑片', '惊悚片', '动画片', '纪录片', '爱情片', '动作片', '文艺片')):
        found.add('聊电影时')
    if any(w in lower for w in ('爱听', '喜欢听', '听完', '听了《', '听的是《', '听过《', '听什么', '听啥', '摇滚', '民谣',
                                '爵士', '哪首', '的歌', '什么歌', '啥歌', '你唱的《', '你演唱的《', '你翻唱的《')):
        found.add('聊音乐时')
    if '口味' in lower:
        found.add('聊吃喝时')
    return found


def _links(text):
    # Use public identifiers as cross-references, never copy the source into a notebook.
    # The object can be indexed even when the speaker's statement should
    # suppress an unrelated recollection in the current reply.
    taste = _TASTE.fullmatch(text.strip(' 。！？.!~～'))
    subject = focus_object(taste['object']) if taste else text
    links = [row['id'] for row in select_knowledge_entries({}, question=subject)
             if row['id'] not in CHAT_BASE_IDS and row.get('scope') != 'production']
    return ' '.join(links[:6])


def _slot(text):
    plain = text.strip(' 。！？.!~～')
    if _NICKNAME.fullmatch(plain) or _STOP_NAME.fullmatch(plain):
        return 'name'
    pact = _PACT.fullmatch(plain)
    if pact:
        return 'pact/' + pact.group(1)
    routine = _ROUTINE.fullmatch(plain)
    if routine:
        return 'routine/' + _clean(routine.group('subject'))
    match = _TASTE.fullmatch(plain)
    if match:
        obj = _clean(_SONG.sub('', focus_object(match['object']))).lstrip('看吃听玩喝').rstrip('了啦啊呀哦呢吧')
        if obj:
            return 'taste/' + obj
    return 'text/' + _clean(plain)


def personal_record(kind, text, *, pending=False, origin='chat'):
    text = text.strip()
    check_personal(text)
    if kind not in ('preference', 'event') or not safe_to_keep(text):
        raise ValueError('请只填写简短的偏好或经历，不要加入敏感信息、操作或指令。')
    enabled = not _STOP_NAME.fullmatch(text.strip(' 。！.!~～'))
    return Record(kind, _slot(text), text, topic=' '.join(sorted(_topics(text))), links=_links(text), enabled=enabled,
                  state='pending' if pending else 'active', origin=origin)


def habit_record(name, enabled=True, *, pending=False, origin='feedback', evidence=''):
    known = isinstance(name, str) and name in HABIT_LABELS
    unassigned = pending and isinstance(name, str) and name in {scoped_key(UNASSIGNED, k) for k in HABIT_NAMES}
    if not (known or unassigned) or type(enabled) is not bool:
        raise ValueError('未知的交流习惯。')
    if evidence and not safe_to_keep(evidence):
        raise ValueError('反馈中包含敏感信息或指令。')
    return Record('habit', name, habit_label(name), state='pending' if pending else 'active',
                  enabled=enabled, origin=origin, evidence=evidence)


def eligible(message, key=''):
    if not safe_personal(message, key) or local_memory_request(message) or temporary_scope(message):
        return False
    return (search_query(message) is None
            and not original_dialogue_requested(message) and not wants_sources(message)
            and not requests_verbatim(message)
            and not any(w in message for w in ('示例', '例句', '举例', '举个例', '举一个', '如果我说', '假如我说', '他告诉我', '演一下')))


def scope_suggestion(source, message, key=''):
    """The chat and the author's disposable example use the same narrow follow-up."""
    scope = scope_clarification(message)
    if (not scope or not source or source.kind != 'habit' or not source.evidence
            or source.origin not in ('feedback', 'approval') or source.state not in ('active', 'pending')
            or split_key(source.key)[0] == scope or not eligible(message, key)):
        return None
    target = scoped_key(scope, split_key(source.key)[1])
    return replace(habit_record(target, source.enabled, pending=True, origin='rescope', evidence=message),
                   targets=source.version)


def _personal_clause(phrase):
    """Keep evidence for a habit free of independent tastes, names and shared events."""
    if any(rule.fullmatch(phrase) for rule in (_NICKNAME, _STOP_NAME, _ROUTINE, _PACT)) or _already_shared(phrase):
        return True
    match = _TASTE.fullmatch(phrase)
    if not match:
        return False
    if speech_objection(phrase):
        return False
    obj = focus_object(match['object'])
    return not obj.startswith(('你', '听你', '的', '这样', '这种', '这么', '那样', '刚才', '一句一句'))


def habit_feedback(message):
    return voice_feedback(message, personal_clause=_personal_clause)


def feedback_clause(phrase):
    """Require evidence about how we converse before trusting a model's category."""
    if _personal_clause(phrase) or about_work(phrase):
        return False
    plain = _JOINT_SUBJECT.sub('我们', prose(phrase)).replace('以后', '')
    return bool(_ABOUT.search(plain) or speech_objection(phrase) or LISTEN_FIRST.search(plain) or re.search(
        r'你的回复|你这[样么]说|这样回复|这种说法|语气|聊天时|打断我|打岔|追问|说教|太生硬|好官方|别替我|别插嘴', plain))


def explicit_habits(message):
    return {key: value for key, (value, _) in habit_feedback(message).items() if split_key(key)[0] != UNASSIGNED}


_FAVOR = re.compile(LIKES_DELIVERY.pattern + r'|'
                     r'^(?:八千代|你|刚才|刚刚|刚那句|像刚才|这种|这样|以后).{0,65}'
                     r'(?:我也?(?:很|非常|挺|比较|更|就)?喜欢|(?:这样|这点|感觉|真的|就)?'
                     r'(?:挺好|很好|很棒|挺棒|舒服多了|很自然|很舒服|很像在聊天|就好|保持这样|像刚才那样))')
_PRAISED = {
    'brief': ('一次只说一句', '一次一句', '一句一句来', '不啰嗦', '说话简短'),
    'no_questions': ('没问回来', '没反问', '没有反问', '不反问', '不追问', '没再追问', '没有追问', '不会每句都反问'),
    'one_question': ('一次只问一个问题', '一次只问我一个问题', '每次只问一个问题', '每次只问我一个问题',
                     '一个问题一个问题地问', '没有一口气问好几个问题'),
    'no_assumptions': ('不替我下结论', '没替我下结论', '不急着替我下结论', '没急着替我下结论',
                       '不猜我的心思', '不揣测我的心思', '没替我脑补', '不猜别人的心思',
                       '别猜别人的心思', '不揣测别人的心思', '不替别人下结论'),
    'own_opinion': ('有自己的看法', '有自己的想法', '有自己的意见', '有自己的判断', '有自己的主见', '有主见', '讲你的想法',
                    '有自己的主意', '有自己的选择', '有你自己的看法', '说自己的想法', '不一味附和', '没顺着我', '没迁就我'),
    'listen': ('先听我说完', '先听我讲完', '停下来听我讲话', '停下来听我说完', '没急着给建议', '没急着给我建议',
               '没急着帮我分析', '没有讲道理', '不急着给建议', '不急着给我建议', '不急着提建议', '不说教'),
    'natural': ('说得自然', '说得很自然', '说话很自然', '像朋友聊天', '像平常聊天', '没说套话', '没有套话',
                '没写动作', '没加旁白', '没念台词'),
    'first_person': ('用第一人称', '用我自称', '说自己就用我'),
    'direct': ('开门见山', '直奔主题', '没卖关子', '不卖关子', '直接说到正题', '没用固定开场白'),
    'plain': ('没用波浪号', '没有拖长音', '不拖长音', '不刻意撒娇', '不故意卖萌'),
}
_PRAISED_EXCEPTIONS = {
    'no_questions': r'(?:反问我|追问我|问问我(?:的想法|的看法)?|问我问题|问我(?:的)?(?:想法|看法)|偶尔也?问我)',
    'brief': r'(?:多说|多聊|多讲)(?:一点|点|几句|两句|一些)',
    'plain': r'(?:撒娇|卖萌|用语气词|拖长音)',
}
_ALLOW = re.compile(r'^我(?:很|非常|挺|比较|更|最|就|还挺)?喜欢(?:听)?你(?:能|可以|会)?(?:偶尔|有时)?也?(?:主动)?'
                    + '(?:' + '|'.join('(?P<' + key + '>' + words + ')' for key, words in _PRAISED_EXCEPTIONS.items())
                    + r')(?:的|的样子|这样|这种感觉|啊|呀|哦)*$')


def praise_only(text):
    """Vague approval is pleasant conversation. It is not evidence about a style."""
    return bool(_FAVOR.match(text)) and not re.search(r'但|可是|不过|不喜欢|不好|才怪|反话|并不|难道|[?？]', text)


def _praise_groups(parts, kept):
    """Only join a named quality with immediately related words of approval."""
    group = []
    for part in parts:
        clause = part[1]
        if part in kept and (PRAISE_SUPPORT.fullmatch(clause) or PRAISED_PACING.search(clause)
                             or _ALLOW.fullmatch(clause) or described_delivery(clause)
                             or any(q in clause for qualities in _PRAISED.values() for q in qualities)):
            group.append(part)
        elif group:
            yield group
            group = []
    if group:
        yield group


def positive_habits(text, *, exact=False):
    """Learn an explicitly named quality. Praise of just one reply waits for review."""
    masked = without_titles(text)
    has_title = masked != text
    text = masked
    subject = re.sub(r'(?:不猜|别猜|不揣测)别人的心思|不替别人下结论', '', text)
    if len(text) > 120 or reported_or_temporary(text) or re.search(r'[?？]|(?:吗|对吧|是吧|是不是|对不对)[。！! ]*$', text):
        return {}
    one_turn = past_delivery_praise(text)
    if one_turn and not exact and not has_title:
        return {one_turn: (text.rstrip(' 。！!'), True, True)}
    if re.search(
            r'他|她|同学|同事|朋友说|别人|主角|男主|女主|那个人|推荐的|你写的|(?:没|不太|不怎么|不)(?:太)?有(?:自己|主见)|没自己的|'
            r'翻译|台词里|角色扮演|举例|如果|《|(?:不是|没(?:有)?)没|(?:小说|电影|故事|剧情|动画|漫画)[里中][，,]', subject):
        return {}
    found = {}
    for sentence in feedback_sentences(text):
        parts = list(scoped_clauses(sentence))
        # Praise of a song is not praise of a speaking habit. Require its own clause.
        kept = [p for p in parts if not (has_title and '…' in p[1])
                and not _personal_clause(p[1]) and (not about_work(p[1]) or described_delivery(p[1]))]
        scopes = tuple(dict.fromkeys(s for s, _, _ in kept))
        if not scopes:
            continue
        scope = scopes[0]
        if len(scopes) > 1:
            # Only one shared instruction can distribute the same compliment.
            # Do not copy praise or exceptions between distinct clauses.
            shared = [(body, evidence) for s, body, evidence in kept if s == scope]
            if any([(body, evidence) for s, body, evidence in kept if s == target] != shared
                   for target in scopes[1:]):
                continue
            parts = [part for part in parts if part[0] == scope]
            kept = [part for part in kept if part[0] == scope]
        if not praise_only('，'.join(part for _, part, _ in kept)):
            continue
        for group in _praise_groups(parts, kept):
            body = '，'.join(part for _, part, _ in group)
            if not praise_only(body):
                continue
            evidence = style_evidence(group)
            one_reply = bool(DELIVERY_TURN.search(body))
            lasting = any(w in body for w in ('以后', '平时', '一直', '今后', '继续保持'))
            pending = scope == UNASSIGNED or (not lasting and (one_reply or '喜欢' not in body))
            # A rewritten third-person subject needs one complete, unambiguous trait.
            trait = _FAVOR.sub('', body, count=1).rstrip('呀啊啦哦') if exact else body
            pacing = PRAISED_PACING.fullmatch(trait) if exact else PRAISED_PACING.search(body)
            for part in ([trait] if exact else [s for _, s, _ in group]):
                name = described_delivery(part)
                if name:
                    for target in scopes:
                        found[scoped_key(target, name)] = (evidence, pending, True)
            for name, qualities in _PRAISED.items():
                match = trait in qualities if exact else any(q in body for q in qualities)
                if match or (name == 'brief' and pacing):
                    for target in scopes:
                        found[scoped_key(target, name)] = (evidence, pending, True)
            # Permission to ask an occasional question is not an obligation.
            exception = _ALLOW.fullmatch(body)
            if exception:
                for target in scopes:
                    found[scoped_key(target, exception.lastgroup)] = (evidence, pending, False)
    return found


def addressed_praise(text):
    """Only a private review can take a third-person judgement as addressed to her."""
    return re.sub(r'^(我(?:很|挺|非常|比较|更|最|就|还挺|特别)?喜欢(?:听)?)(?:她|八千代)(?=[^，,。！？!?；;]+[。！!]*$)',
                  r'\1你', text, count=1)


def character_praise(text):
    """Third-person praise of delivery belongs in author reviews, never in tastes."""
    direct = addressed_praise(text)
    return direct != text and bool(positive_habits(direct, exact=True))


def reported_or_temporary(text):
    return indirect_or_temporary(text) or any(c in text for c in '“「『"‘')


def other_company(text):
    """Keep another group's activity and imagined participants out of shared memories."""
    return bool(_OTHER_COMPANY.search(prose(text))) or fictional_experience(text) or unrelated_plan(text)


def _already_shared(phrase):
    first, _ = next(clauses(phrase))
    activity = re.sub(r'《[^》]+》', '《作品》', first)
    if activity.endswith(('吧', '吧啊', '对不对', '才怪')) or re.search(r'要不|不如|能不能|可不可以|好不好|行不行', activity):
        return False
    if agreed_plan(first) or dated_agreement(first):
        return True
    return ((_SHARED.search(activity) or shared_progress(first))
            and not negated_claim(phrase) and not any(w in activity for w in _NOT_EVENT))


def _work_reference(match, previous):
    """Resolve only a single compatible work, preserving the part being discussed."""
    phrase = match.string
    obj = focus_object(match['object'])
    unclear = _UNRESOLVED.fullmatch(obj)
    works = re.findall('《[^《》]+》', previous)
    if not unclear or len(works) != 1 or '《' in phrase:
        return ''
    reference = unclear['reference']
    start, end = (match.end('object') - len(obj) + pos for pos in unclear.span('reference'))
    before = phrase[:start]
    verb = re.sub('的是$', '', before)[-1:]
    activity = activities(previous)
    compatible = (reference == '它' or
                  (reference[1:2] == '部' or reference in ('电影', '片子')) and activity == {'watch'} or
                  (reference[1:2] == '首' or reference == '歌曲') and activity == {'listen'})
    expected = {'看': 'watch', '听': 'listen', '玩': 'play'}.get(verb)
    if (not compatible or activity not in ({'watch'}, {'listen'}, {'play'})
            or verb in ('吃', '喝') or expected and expected not in activity):
        return ''
    return before + works[0] + phrase[end:]


def _taste_proposal(match, preceding, uncertain, key):
    """A title from a neighbouring shared event is a suggestion, never evidence."""
    phrase = match.string
    obj = focus_object(match['object'])
    if not _UNRESOLVED.fullmatch(obj):
        unclear = '《' not in obj and bool(_UNNAMED_DETAIL.fullmatch(obj))
        return personal_record('preference', phrase, pending=uncertain or unclear)
    proposed = _work_reference(match, preceding.text) if preceding else ''
    if proposed and safe_personal(proposed, key, limit=96):
        return replace(personal_record('preference', proposed, pending=True, origin='reference'),
                       evidence=phrase, reference=preceding.uid)
    return personal_record('preference', phrase, pending=True)


def adjacent_preference(item, message, previous, answer, records, key=''):
    """Only the user's own active event can supply a title. A reply can only veto."""
    if (item.kind != 'preference' or item.state != 'pending' or item.origin != 'chat'
            or item.text != message.strip(' 。！!~～') or not eligible(previous, key)
            or active_request(previous) != previous or reported_or_temporary(prose(previous))
            or disowned(previous) or experience_question(previous) or other_company(previous)):
        return item
    match = _TASTE.fullmatch(item.text)
    if not match or not _UNRESOLVED.fullmatch(focus_object(match['object'])):
        return item
    event = previous.strip(' 。！!~～')
    if (not _already_shared(event) or asks_instead_of_tells(event)
            or not titles(event) or titles(answer) - titles(event)):
        return item
    sources = [r for r in usable_records(records) if r.kind == 'event' and r.enabled and r.text == event]
    if len(sources) != 1:
        return item
    proposal = _taste_proposal(match, sources[0], True, key)
    return proposal if proposal.reference else item


def answer_suggestion(taste, message, previous, records, key=''):
    """An adjacent, open question can frame the answer. Never save the assistant's words."""
    if (not taste.evidence or not message.strip().startswith(taste.evidence)
            or not eligible(message, key) or not eligible(previous, key)
            or not safe_personal(taste.preference, key)
            or active_request(previous) != previous or disowned(previous)
            or any(w in previous for w in ('假装', '假如', '扮演', '演一下', '测试', '练习', '举例', '翻译', '台词'))):
        return None
    item = personal_record('preference', taste.preference, pending=True, origin='answer')
    # A fragment must not reverse a correction, restore a retired preference
    # or add a second version of a decision already waiting for the user.
    if not item.key.startswith('taste/') or any(r.subject == item.subject for r in records):
        return None
    return replace(item, evidence=taste.evidence)


def _note_phrases(value):
    return {part for part, _ in clauses(separate_requests(value)) if part}


def habit_note(text):
    """Route only unambiguous, entirely stylistic '记住' requests to the habit book."""
    if before_example(text) != text:
        items = proposals_for(text)
        return bool(items) and all(item.kind == 'habit' for item in items) and habit_note(before_example(text))
    if reported_or_temporary(text) or not eligible(text):
        return False
    if positive_habits(text):
        items = proposals_for(text)
        return (bool(items) and all(item.kind == 'habit' for item in items)
                and _note_phrases(text) == set().union(*(_note_phrases(item.evidence) for item in items)))
    parts = list(scoped_clauses(text))
    return (bool(parts) and all(habit_feedback(evidence) and not _personal_clause(s)
                                for scope, s, evidence in parts)
            and all(item.kind == 'habit' for item in proposals_for(text)))


def mixed_note(text, proposals):
    """Offer to split an explicit note only if every clause has an unambiguous destination."""
    if (active_request(text).strip() != text.strip() or {r.book for r in proposals} != {'habits', 'memories'}
            or any(r.targets or r.reference or r.origin not in ('chat', 'feedback', 'approval') for r in proposals)
            or len({r.subject for r in proposals}) != len(proposals)):
        return False

    private, habits = set(), set()
    for row in proposals:
        if row.kind == 'habit':
            if not row.evidence:
                return False
            habits.update(_note_phrases(row.evidence))
        else:
            private.update(_note_phrases(row.text))
    return bool(private and habits and private.isdisjoint(habits) and (private | habits) == _note_phrases(text))


def current_nickname(records, manual='', revision='', key=''):
    """Resolve one active nickname. A later settings edit always wins, even A → B → A."""
    if intimate_name(manual):
        manual = ''
    row = next((r for r in usable_records(records) if r.kind == 'preference' and r.key == 'name'), None)
    if (not row or (manual and row.name_revision != (revision or 'legacy'))
            or not safe_personal(row.text, key)):
        return manual, None
    match = (_NICKNAME if row.enabled else _STOP_NAME).fullmatch(row.text.strip(' 。！.!~～'))
    if (not match or (row.origin == 'chat' and nickname_choice(row.text))
            or (row.enabled and (intimate_request(row.text) or hurt_by_name(row.text)))):
        return manual, None
    return (match['name'] if row.enabled else ''), row


def nickname_changes(items, records, manual='', revision='', key=''):
    """Only a clear change to the current nickname can supersede a handwritten one."""
    if not any(p.key == 'name' for p in items):
        return items
    current, _ = current_nickname(records, manual, revision, key)
    result = []
    for item in items:
        if item.key != 'name':
            result.append(item)
            continue
        if not item.enabled:
            stopped = _STOP_NAME.fullmatch(item.text)
            if not stopped or stopped['name'] != current:
                continue
        if manual:
            item = replace(item, name_revision=revision or 'legacy')
        result.append(item)
    return result


def _revision(text, correction, records, key):
    choices = [(row, corrected_text(row, correction)) for row in records]
    choices = [(row, value) for row, value in choices if value and safe_personal(value, key)
               and safe_to_keep(row.text, key) and not other_company(row.text)]
    if not choices:
        return []
    pending = len(choices) != 1 or any(w in prose(text) for w in _UNCERTAIN)
    original, value = choices[0]
    item = personal_record('event', value, pending=pending, origin='correction')
    return [replace(item, key=original.key, targets=' '.join(row.version for row, _ in choices),
                    evidence=text, recorded=original.first_recorded)]


def _matching_tastes(current, claim, key):
    return [r for r in current if r.subject == claim.subject and safe_to_keep(r.text, key)
            and _dislikes(r) == _dislikes(claim) and not asks_instead_of_tells(r.text)
            and not (claim.topic and r.topic and set(claim.topic.split()).isdisjoint(r.topic.split()))]


def _taste_dispute(phrase, records, key):
    claim = disputed_taste(phrase)
    if not claim or not safe_personal(claim, key, limit=96):
        return None
    reported = personal_record('preference', claim, pending=True)
    matches = _matching_tastes((r for r in records if r.state == 'active' and r.enabled), reported, key)
    if (len(matches) == 1 and reported.key.startswith('taste/')
            and preference_works(matches[0].text, matches[0].key) == preference_works(claim, reported.key)):
        return Record('preference', reported.key, phrase, enabled=False, state='pending',
                      origin='dispute', targets=matches[0].version)
    return None


def record_label(row, *, short=False):
    """Keep a promise distinct from doing the activity, in both review and generation."""
    if row.kind == 'habit':
        return '交流习惯'
    if row.kind == 'preference':
        return '偏好' if short else '个人偏好'
    if activities(row.text) == {'pact'} or (row.origin in ('dispute', 'choose_event') and cancelled_plan(row.text)):
        return '约定'
    return '经历' if short else '共同经历'


def plan_date(row, *, today=None):
    """The planned date is a display hint, never a replacement for the original words."""
    if (row.kind != 'event' or row.key.startswith('pact/') or row.origin in ('dispute', 'choose_event')
            or activities(row.text) != {'pact'}):
        return ''
    return activity_label(saved_timing(row.text, row.first_recorded), today or local_today())


def plan_updates(text, records, key='', *, today=None):
    """Propose a correction for review. Offline examples can supply their own local day."""
    if not records or not safe_personal(text, key):
        return []
    moved = changed_booking(text)
    if not moved and not cancelled_plan(text):
        return []
    today = today or local_today()
    reference = moved[0] if moved else text
    matches = [r for r in usable_records(records) if r.kind == 'event' and r.enabled
               and not r.key.startswith('pact/') and activities(r.text) == {'pact'}
               and safe_to_keep(r.text, key) and not other_company(r.text)
               and same_plan(reference, r.text, recorded=r.first_recorded, today=today)]
    if not moved:
        return _verify_events(matches, text, False)
    options = {rescheduled_text(moved, r.text) for r in matches}
    if len(options) != 1 or '' in options:
        return []
    summary = options.pop()
    if not safe_personal(summary, key):
        return []
    if duplicate_booking(summary, records, today):
        return []
    candidate = personal_record('event', summary, pending=True, origin='reschedule')
    return [replace(candidate, targets=' '.join(sorted(r.version for r in matches)), evidence=text)]


def _event_disputes(denial, records, key):
    matches = [r for r in records if r.kind == 'event' and r.state == 'active' and r.enabled
               and safe_to_keep(r.text, key) and not other_company(r.text) and denial.matches(r.text)]
    return _verify_events(matches, denial.phrase, denial.covers_all())


def _verify_events(matches, phrase, covers_all):
    # Several viewings can coexist. A correction about just one of them cannot
    # identify the right one by its title alone. “从来没看过” covers all of them.
    if len(matches) > 1 and not covers_all:
        return [Record('event', 'choose-event', phrase, enabled=False, state='pending',
                       origin='choose_event', targets=' '.join(sorted(row.version for row in matches)))]
    return [Record('event', row.key, phrase, enabled=False, state='pending',
                   origin='dispute', targets=row.version) for row in matches]


def _taste_revision(text, records, key):
    pair = corrected_taste(text)
    if not pair or not all(safe_personal(value, key, limit=96) for value in pair):
        return []
    before, after = (personal_record('preference', value, pending=True, origin='correction') for value in pair)
    if not before.key.startswith('taste/') or not after.key.startswith('taste/') or before.subject == after.subject:
        return []
    current = [r for r in records if r.state == 'active' and r.enabled and r.kind == 'preference']
    candidates = _matching_tastes(current, before, key)
    if len(candidates) != 1 or any(r.subject == after.subject for r in current):
        return []
    # Replacing one object with another could otherwise erase a second, genuine taste.
    return [replace(after, evidence=text, targets=candidates[0].version)]


def proposals_for(message, key='', *, records=()):
    """Strong evidence can be saved. A guess or indirect preference needs review."""
    if not eligible(message, key):
        return []
    text = active_request(without_reported_comments(message)).strip()
    if not text or disowned(text) or work_invitation(text):
        return []
    usual, _ = separate_turn_habit(text)
    if usual:
        # Keep the whole-message eligibility check above. Nothing said as
        # a one-time exception can become a preference or shared event.
        text = usual
    leading = before_example(prose(text))
    example = len(leading) < len(text)
    if example:
        text = text[:len(leading)]
    if indirect_or_temporary(prose(text)) or reported_event(text):
        return []
    correction = None if example else event_correction(text)
    if correction:
        revisions = _revision(text, correction, records, key)
        if revisions or correction[2] != 'choice':
            return revisions
    text = separate_requests(text)
    proposals = []
    for name, (value, evidence) in habit_feedback(text).items():
        scope, habit = split_key(name)
        if habit == 'reset':
            proposals.extend(habit_record(scoped_key(scope, k), False, origin='reset') for k in HABIT_NAMES)
        else:
            proposals.append(habit_record(name, value, pending=scope == UNASSIGNED,
                                          evidence=evidence if safe_to_keep(evidence, key) else ''))
    if example or usual:
        return proposals
    if any(c in text for c in '“「『"‘'):
        # A rejected figure of speech may share the message with a separate
        # taste. Never use the words inside the quotation as user evidence.
        masked = masked_wording(text)
        if (any(c in masked for c in '“「『"‘') or not proposals
                or not any('…' in part and speech_objection(part) for part, _ in clauses(masked))):
            return proposals
        text = masked
    denial = event_denial(text) if not other_company(text) else None
    if reconsidered(text) and not denial:
        return proposals + _taste_revision(text, records, key)
    directed = {item.key for item in proposals}
    if '?' not in text and '？' not in text:
        for scope, clause, evidence in scoped_clauses(text):
            objection = speech_objection(clause)
            if objection and objection[1] and safe_to_keep(evidence, key):
                name = scoped_key(scope, objection[0])
                if name not in directed:
                    proposals.append(habit_record(name, pending=True, evidence=evidence))
                    directed.add(name)
    for name, (evidence, pending, enabled) in positive_habits(text).items():
        if name not in directed and safe_to_keep(evidence, key):
            proposals.append(habit_record(name, enabled, pending=pending, origin='approval', evidence=evidence))
    if experience_question(text) or denies_attribution(text):
        return proposals
    changed_plan = revised_plan(text)
    if changed_plan and not denial:
        proposals.extend(plan_updates(text, records, key))
    plain = prose(text)
    uncertain = bool(correction) or any(w in plain for w in _UNCERTAIN)
    if denial and not uncertain:
        proposals.extend(_event_disputes(denial, records, key))
        partial = explicit_partial(text)
        if partial and safe_personal(partial, key, limit=96):
            proposals.append(personal_record('event', partial))
    check_dispute = (records and not uncertain and denied_inference(text)
                     and not any(w in plain for w in ('是因为', '因为我', '因为她', '因为他', '我怕', '所以才')))
    choices = [] if other_company(text) else attributed_choices(text)
    for choice in choices[:4]:
        if safe_personal(choice, key, limit=160):
            proposals.append(personal_record('event', choice, pending=uncertain))
    preceding_event = None
    limited = limited_agreement(text)
    parts = [(limited, '')] if limited else list(progress_clauses(text))
    open_names = name_options(parts)
    for index, (phrase, separator) in enumerate(parts):
        preceding, preceding_event = preceding_event, None
        if len(proposals) >= 4 or phrase in choices or '…' in phrase or (denial and phrase == denial.phrase):
            continue
        if not safe_personal(phrase, key, limit=96):
            continue
        phrase, stance = qualify_taste(parts, index)
        if stance == 'withdrawn' or (stance and not safe_personal(phrase, key, limit=96)):
            continue
        if phrase.endswith(('吗', '么', '嘛', '对吧', '是不是')):
            continue
        if (separator and confirms_previous(parts[index + 1][0])
                and (separator in ('，', ',') or _TASTE.fullmatch(phrase))):
            continue
        if check_dispute:
            dispute = _taste_dispute(phrase, records, key)
            if dispute:
                proposals.append(dispute)
                continue
        if separator in ('?', '？') and not (stance == 'uncertain' and phrase != parts[index][0]):
            continue
        taste = _TASTE.fullmatch(phrase)
        if taste and (speech_objection(phrase) or vague_manner(phrase)):
            continue
        if (taste or _ROUTINE.fullmatch(phrase)) and asks_instead_of_tells(phrase):
            continue
        named_song = taste and _SONG.match(taste['object']) and taste['object'].endswith('》')
        about_reply = _ABOUT.search(_JOINT_SUBJECT.sub('我们', prose(phrase)))
        if about_reply and not (named_song or (taste and _FICTION.fullmatch(taste['object'])) or _NICKNAME.fullmatch(phrase)
                                or _STOP_NAME.fullmatch(phrase) or _PACT.fullmatch(phrase)):
            continue
        if _NICKNAME.fullmatch(phrase):
            if index in open_names or intimate_request(phrase) or hurt_by_name(phrase):
                continue
            # “别再叫我小夏了，改叫我小雨” has one final choice.
            proposals = [p for p in proposals if p.key != 'name' or p.enabled]
            proposals.append(personal_record('preference', phrase, pending=uncertain))
        elif _STOP_NAME.fullmatch(phrase) and index not in open_names and not any(r.key == 'name' for r in proposals):
            proposals.append(personal_record('preference', phrase, pending=uncertain))
        elif _ROUTINE.fullmatch(phrase) and not any(w in phrase for w in ('你', '他', '她', '怎么', '为什么', '什么')):
            proposals.append(personal_record('preference', phrase, pending=uncertain))
        elif taste:
            obj = re.sub('《[^》]+》', '作品', _SONG.sub('', focus_object(taste['object'])))
            if character_praise(phrase) or re.search(PERSONAL_TASTE + r'(?:喜欢|偏爱|讨厌)', obj):
                continue
            if not obj.startswith(('的', '过', '上了你')) and not any(w in obj for w in (
                    '你', '他', '她', '别人', '这么说', '这么做', '哪', '什么', '怎么', '还是', '的话', '的人', '的事', '对吗')):
                mixed = re.search(r'(?:但(?:是)?|不过|可是|却)(?:又|也)?(?:不|没|想|更|爱|喜欢|讨厌)|'
                                  r'也(?:很|挺|更|不太|不)?(?:喜欢|爱[吃喝看听玩]|讨厌)', obj)
                pending = uncertain or bool(mixed) or stance == 'uncertain'
                item = _taste_proposal(taste, preceding, pending, key)
                if stance == 'uncertain' and item.origin == 'chat':
                    item = replace(item, origin='tone')
                proposals.append(item)
        elif (_PACT.fullmatch(phrase) or _already_shared(phrase)) and not other_company(text) and not asks_instead_of_tells(phrase):
            pact = activities(phrase) == {'pact'} and not _PACT.fullmatch(phrase)
            if pact and (changed_plan or unsupported_plan(text)):
                continue
            pending = uncertain
            if pending and not correction and dated_agreement(phrase):
                # “明晚” and “明天晚上” are the same degree of certainty. Keep all
                # other doubt markers, including those elsewhere in the message.
                pending = any(w in plain for w in _UNCERTAIN if w != '明天')
            if pact and uncertain_plan(text):
                pending = True
            proposals.append(personal_record('event', phrase, pending=pending))
            if not pending and not _PACT.fullmatch(phrase):
                preceding_event = proposals[-1]
    # An explicit replacement in the same message settles the matter on its own.
    stated = {r.subject for r in proposals if r.kind == 'preference' and r.origin != 'dispute'}
    return [r for r in proposals if r.origin != 'dispute' or r.subject not in stated]


def sharing_tastes(message, proposals):
    """A plain statement of taste does not ask for a list of similar old preferences."""
    if any(r.origin == 'answer' for r in proposals):
        return True
    updates = {r.text for r in proposals if r.kind == 'preference' and r.key.startswith('taste/')}
    if not updates:
        return False
    request = separate_requests(active_request(message))
    if re.search(r'推荐|帮我|给我选|还记得|记不记得|有没有|能不能|怎么|哪|什么|啥|[？?]|[吗呢嘛么][。！! ]*$', prose(request)):
        return False
    updates.update(r.evidence for r in proposals if r.kind == 'habit' and r.evidence)
    updates.update(r.evidence for r in proposals if r.origin == 'reference')
    return all(part in updates for part, _ in clauses(request) if part)


# Matching needs the object of the memory, not a shared grammatical pattern.
_FILLER = re.compile(r'(?:你还记得|记不记得|还记得|我和你|你和我|我们俩?|咱们|我俩|咱俩|以前|上次|昨天|今天|'
                     r'我(?:最|更|非常|特别|真的|一直|平时|自己|不太|不)*(?:喜欢|偏爱|最爱|讨厌|爱看|爱听|爱吃|爱喝)|'
                     r'刚才|一起|喜欢|讨厌|最爱|好像|那个|什么|怎么|哪个|看了|看完|看过|听过|听了|说过|知道|'
                     r'已经|还是|平时|是不是|可以|真的|有点|其实|觉得|告诉|想要|电影|音乐|歌曲|一首|一部)')
_NO_RECALL = ('别回忆', '不要回忆', '别提以前', '不要用记忆', '别用记忆', '别提旧事', '不要用以前',
              '不要参考记忆', '不要参考之前', '忘了之前', '别翻以前', '别翻旧账', '不提过去')
_HISTORY = ('上次', '之前', '一起', '咱俩', '那天', '那次', '共同经历', '我们俩', '我俩', '我们看', '我们听', '我们做')
_TASTE_QUERY = ('我喜欢', '我爱', '我不爱', '我的口味', '我的喜好', '我的偏好', '我讨厌', '我怕', '我最喜欢',
                '给我挑', '给我选', '推荐', '帮我选', '看什么', '看啥', '听什么', '听啥', '吃什么', '吃啥', '喝什么',
                '喝啥', '吃点什么', '喝点什么', '吃点啥', '喝点啥', '玩什么')
_MY_TASTE = re.compile(PERSONAL_TASTE + r'(?:以前|一般|会|都){0,2}'
                       r'(?:喜欢|偏爱|最爱|爱吃|爱喝|爱听|爱看|爱玩|不吃|不喝|讨厌|不爱|怕|的.{0,8}(?:口味|喜好|偏好|习惯))')
_STANCE = (r'我(?:自己|平时|平常|最|更|特别|比较|还是|一直|一般|从来|都){0,4}'
           r'(?P<stance>不(?:太|怎么|再)?(?:喜欢|爱)|不(?=[吃喝看听玩])|讨厌|最怕|喜欢|偏爱|爱)'
           r'(?:吃|喝|看|听|玩)?')
_OPEN_TASTE = re.compile(_STANCE + r'(?:的(?:饮料|饮品|食物|电影|歌|音乐|游戏)?(?:是|有哪些)?|的是些|你唱的)?(?:什么|啥|哪)')
_REVERSE_TASTE = re.compile(r'(?:什么|哪些|啥)(?:饮料|饮品|食物|电影|歌|音乐|游戏)?是' + _STANCE + '的')
_MEAL_CHOICE = re.compile(r'推荐|给我[挑选]|帮我[挑选]|[吃喝]点?(?:什么|啥|哪)|选什么')
_GENERAL_HISTORY = re.compile(r'(?:你)?(?:还记得|记不记得|记得)?(?:我们俩?|咱们|我俩|咱俩|我和你|你和我)?'
                              r'(?:上次|之前|以前|那天|那次)?(?:一起)?(?:做|聊|干|玩|经历|发生)(?:过|了)?(?:些)?(?:什么|啥)(?:事|事情)?(?:吗|呢)?')
_GENERAL_TASTE = re.compile(r'(?:你)?(?:还记得|记不记得|记得)?我(?:平时|平常|一般|最|比较)?'
                            r'(?:(?:喜欢|偏爱|讨厌|最爱|不喜欢)(?:的是)?(?:什么|啥)|'
                            r'(?:的)?(?:喜好|偏好|口味|习惯)(?:是什么|有哪些)?)(?:吗|呢)?')
_HER_TASTE = re.compile(
    r'(?:你|八千代)(?:平时|平常|通常|一般|自己|本人|以前|怎么|为什么|为啥|是怎么|会|那么|这么|最|更|一直|偏偏|还|那么地|特别|也|不|就是|真的|其实|都){0,6}'
    r'(?:喜欢|偏爱|爱吃|爱喝|爱看|爱听|最爱|想吃|想喝|想看|想听|不吃|不喝|讨厌|的口味|的偏好|的喜好)|'
    r'在你心(?:里|中)|对你(?:自己)?来说|对你(?:有|意味)')


def _her_own_answer(question):
    # Resolve the speaker before matching a title or following the topic of "那你呢".
    if paired_tastes(question):
        return False
    plain = re.sub(r'《[^》]*》', '《作品》', direct_question(active_request(question)))
    if re.search(r'(?:你|八千代)(?:自己)?呢[呀啊。！？，、,.!?~～\s]*$', plain):
        return True
    if _MY_TASTE.search(plain) or any(w in plain for w in ('我们一起', '咱们一起', '我俩', '我们俩', '我和你', '咱俩')):
        return False
    return singing_now(plain) or her_food_question(plain) or bool(_HER_TASTE.search(plain))


def _words(text):
    return {part[i:i+2] for part in _FILLER.split(_clean(text)) for i in range(len(part) - 1)}


def _negative(stance):
    return any(word in stance for word in ('不', '讨厌', '怕'))


def _dislikes(row):
    if not row.key.startswith('taste/'):
        return None
    taste = _TASTE.fullmatch(row.text.strip(' 。！？.!~～'))
    return _negative(taste.string[:taste.start('object')]) if taste else None


def _closed_taste(subject):
    """A yes/no question asks about the named item, even if no such record exists."""
    claim = past_taste_claim(subject)
    if claim:
        subject = claim + '吗'
    subject = re.sub(r'[，, ]*(?:对不对|是不是|是吗|对吗|对吧|是吧|没错吧)[?？。 ]*$', '吗', subject)
    if '是不是' in prose(subject):
        subject = re.sub('的?是不是', '', subject, count=1).rstrip('？? ') + '吗'
    if not subject.strip().endswith(('吗', '么', '嘛', '？', '?')):
        return None
    request = re.sub(r'^(?:你|八千代)?(?:还记得|记得|记不记得|知道|还知道)(?:我说过)?', '', subject)
    if any(w in prose(request) for w in ('什么', '啥', '哪', '还是', '或', '怎么', '几', '的话')):
        return None
    return _TASTE.fullmatch(request.rstrip('吗么嘛？?。 '))


def personal_taste_question(question, previous=()):
    """An actual question about the listener's taste, not praise or an invitation."""
    if _her_own_answer(question):
        return False
    lookup = taste_lookup(question, previous)
    if lookup:
        return lookup.startswith('我')
    subject = memory_subject(question, previous)
    closed = _closed_taste(subject)
    return bool(closed and not asks_instead_of_tells(closed.string)
                and not re.search(r'你(?:呢|也?喜欢|觉得|会|想)|想听|给我讲|讲讲|说说|猜|为什么|怎么|帮我|选哪|一起|可以|能不能',
                                  prose(closed['object'])))


def _aspect(text):
    if '》' not in text:
        return ''
    tail = _clean(text.rsplit('》', 1)[-1]).lstrip('的').rstrip('了啊呀哦呢吧')
    if re.fullmatch(r'[这那](?:首歌|部电影|款游戏)', tail):
        return ''
    return {'结尾': '结局', '结尾部分': '结局', '结局部分': '结局'}.get(tail, tail)


def _invited_work(row, invitation, scopes):
    """A single confirmed title, with the requested relationship to the user."""
    if row.kind != invitation.kind:
        return False
    if row.kind == 'preference':
        return (len(preference_works(row.text, row.key)) == 1 and _dislikes(row) is False
                and not _aspect(row.text) and bool(scopes.intersection(_topics(row.text))))
    return (len(titles(row.text)) == 1 and activities(row.text) == {invitation.activity}
            and not (clip_kind(row.text) or negated_claim(row.text) or other_company(row.text)
                     or reported_event(row.text)))


def recall(records, question, *, previous=(), topics=(), knowledge_terms=(), exclude=(), key='', selected=None,
           today=None):
    """Return a few relevant, approved data points. No prompts or notebook metadata."""
    follow = choice_followup(question, previous)
    if (not eligible(question, key) or denied_inference(question) or event_denial(question) or event_correction(question)
            or taste_context_ignored(question) or describes_someone_remembering(question)
            or (not follow and _her_own_answer(question)) or (other_company(question) and not reported_taste(question))
            or outside_experience(question, previous)
            or any(w in question for w in _NO_RECALL)):
        return []
    invitation = work_invitation(question)
    if not invitation and ungrounded_question(question):
        return []
    subject = invitation.lookup if invitation else follow or memory_subject(question, previous)
    if not subject:
        return []
    if previous and (_her_own_answer(subject) or not eligible(subject, key) or other_company(subject)
                     or any(w in subject for w in _NO_RECALL)):
        return []
    closed = _closed_taste(subject)
    if closed and '《' not in subject and _UNNAMED_DETAIL.fullmatch(focus_object(closed['object'])):
        return []
    if closed and _UNRESOLVED.fullmatch(focus_object(closed['object'])):
        prior = previous[-1] if previous and active_request(question) == question else ''
        if (not eligible(prior, key) or other_company(prior) or reported_or_temporary(prose(prior))
                or disowned(prior) or any(word in prior for word in _NO_RECALL + ('不聊', '别聊', '别提'))):
            return []
        resolved = _work_reference(closed, prior)
        if not resolved:
            return []
        subject = resolved.casefold() + '吗'
        closed = _closed_taste(subject)
    actions = past_actions(subject)
    words_only = prose(subject)
    named_pact = _PACT_TERM.search(words_only) if actions == {'pact'} else None
    invitation_subject = plan_question(subject) if actions == {'pact'} and not named_pact else ''
    # A fresh invitation or an update should not retrieve earlier viewings by title.
    if ((not actions and plan_interaction(subject))
            or (revised_plan(subject) and not invitation_subject)):
        return []
    if reconsidered(subject) and _MY_TASTE.search(words_only):
        return []
    if (story_moments(words_only) or any(w in words_only for w in ('彩叶', '彩葉', '輝夜', '辉夜', '八千年', '出道曲',
                                                                   '原作', '小说', '月读'))
            or (not actions and any(w in words_only for w in ('你当时', '你以前')))) and not any(
            w in words_only for w in ('咱俩', '我俩', '我和你', '我们俩', '我们一起', '我喜欢', '我说过')):
        return []
    if not any(w in subject for w in ('我', '咱')) and any(w in subject for w in (
            '你喜欢', '你最喜欢', '你想看', '你想听', '你自己', '你爱吃', '你的口味', '你的偏好')):
        return []
    words, works, scopes = _words(words_only), titles(subject), _topics(subject)
    outside_titles = _clean(words_only)
    meal = meal_kinds(subject)
    media = bool(works or scopes.intersection({'聊电影时', '聊音乐时', '聊游戏时'}))
    plain = _clean(subject)
    links = set(topics) - CHAT_BASE_IDS
    if 'pancake_memory' in links and not re.search(r'我|咱|一起|推荐|吃点|吃啥|吃什么好', words_only):
        # A question about the map may have no actor (“为什么是那个形状？”).
        # A shared keyword alone is not an invitation to recall the listener's diet.
        return []
    history = bool(actions) or any(w in subject for w in _HISTORY)
    # Asking "what do I like?" differs from asking "do I like X?". A closed
    # question needs the contrary evidence too, as does a recommendation.
    asking = None
    specific = _slot(closed.string) if closed and not history else ''
    preference_names = preference_works(subject, specific)
    if not (history or works):
        asking = _OPEN_TASTE.search(words_only) or _REVERSE_TASTE.search(words_only)
    her_songs = asking and subject.endswith('你唱的哪首歌')
    named_work = asking and asks_for_work_name(active_request(question))
    my_taste = bool(_MY_TASTE.search(subject))
    preference = my_taste or any(w in subject for w in _TASTE_QUERY)
    remember = any(w in subject for w in ('还记得', '记不记得', '以前说过', '我说过', '记住了', '你记得'))
    # Only bridge a deliberate request for the speaker's past or preferences. Match
    # approved groups at read time so adding or removing one never rewrites private facts.
    related = set()
    asked_about_past = history and any(w in subject for w in ('上次', '上回', '那次', '那天', '之前', '以前'))
    asks_taste = my_taste and any(w in subject for w in ('什么', '哪', '啥', '吗', '？', '?'))
    if remember or asks_taste or (asked_about_past and any(w in subject for w in ('我', '咱', '一起'))):
        for terms in knowledge_terms:
            if any(len(w) >= 2 and w in subject for w in terms):
                related.update(w for w in terms if len(w) >= 2)
    general_event = _GENERAL_HISTORY.fullmatch(plain)
    general_taste = _GENERAL_TASTE.fullmatch(plain)
    details = named_details(subject, actions)
    clip = clip_kind(subject)
    if actions != {'pact'} and completed_agreement(words_only) and not works:
        # A past plan does not identify which of the completed works they mean.
        return []
    today = today or local_today()
    ranked = []
    for r in usable_records(records):
        if (r.book != 'memories' or not r.enabled
                or r.key in exclude or r.subject in exclude or not safe_personal(r.text, key)):
            continue
        if invitation and not _invited_work(r, invitation, scopes):
            continue
        if r.kind == 'event' and r.origin == 'chat' and (
                other_company(r.text) or reported_event(r.text) or unsupported_plan(r.text)
                or (negated_claim(r.text) and not explicit_partial(r.text))):
            # Ignore older automatic misattributions without erasing the user's original record.
            continue
        if (r.kind == 'event' and not actions and not general_event and activities(r.text) == {'pact'}
                and not r.key.startswith('pact/')):
            # Mentioning a title or wishing to watch it does not ask about our plans.
            continue
        if r.kind == 'event' and my_taste and not history:
            continue
        serving = set()
        requested_titles = preference_names if r.kind == 'preference' else works
        recorded_titles = preference_works(r.text, r.key) if r.kind == 'preference' else titles(r.text)
        if r.kind == 'preference':
            if r.key == 'name' and (intimate_request(r.text) or hurt_by_name(r.text)
                                    or (r.origin == 'chat' and (nickname_choice(r.text)
                                        or not _NICKNAME.fullmatch(r.text.strip(' 。！.!~～'))))):
                continue
            if (r.origin == 'chat' and r.key.startswith('taste/')
                    and (asks_instead_of_tells(r.text) or reconsidered(r.text) or speech_objection(r.text))):
                continue
            if asking:
                negative = _dislikes(r)
                if negative is not None and negative != _negative(asking['stance']):
                    continue
                if named_work and not recorded_titles:
                    continue
                if her_songs and r.key not in REMEMBER_KEYS:
                    # A listener's name for a performance is personal context.
                    # An unrelated title in the same music category is not.
                    taste = _TASTE.fullmatch(r.text.strip(' 。！？.!~～'))
                    if not taste or not _SONG.match(taste['object']) or not taste['object'].endswith('》'):
                        continue
            if specific and r.key != 'name':
                if requested_titles:
                    if recorded_titles != requested_titles or _aspect(r.text) != _aspect(closed.string):
                        continue
                elif (meal or media) and r.key.startswith('taste/') and r.key != specific:
                    continue
                elif meal and specific[6:] not in _clean(r.text):
                    continue
            if meal or media:
                # Some older rows lack a drink tag. Resolve from their original words
                # on read so upgrades cannot change the stored text or its timestamps.
                serving = meal_kinds(r.text)
                if (meal and serving and not meal.intersection(serving)
                        or meal and not works and titles(r.text) and not serving
                        or media and not meal and serving and not titles(r.text)):
                    continue
        if named_pact:
            if r.key != 'pact/' + named_pact.group():
                continue
        elif actions and (r.kind != 'event' or not actions.intersection(activities(r.text))
                          or (works and not works.intersection(titles(r.text)))
                          or (actions == {'choice'} and not works.issubset(titles(r.text)))):
            continue
        if invitation_subject and not same_plan(invitation_subject, r.text, recorded=r.first_recorded, today=today):
            continue
        if actions.intersection({'watch', 'listen'}) and clip_kind(r.text) != clip:
            continue
        if details and not any(part in r.text.casefold() for part in details | related):
            continue
        if r.key == 'name':
            score = 15 if any(w in subject for w in ('叫什么', '怎么叫', '称呼', '叫我', '名字')) else 1
        elif r.key.startswith('pact/'):
            score = 15 if r.key[5:] in subject else 0
        else:
            same_title = recorded_titles.intersection(requested_titles)
            if requested_titles and recorded_titles and not same_title:
                continue
            # Old versions assigned e.g. the venting tag to a song with a sad
            # title. Classify its surrounding words on read without editing it.
            tags = _topics(r.text) if recorded_titles and scopes else r.topic.split()
            same_topic = scopes.intersection(tags)
            if her_songs and r.kind == 'preference':
                same_topic.add('聊音乐时')
            if meal and serving:
                same_topic.add('聊吃喝时')
            overlap = words.intersection(_words(prose(r.text)))
            score = 20 if same_title else 0
            if (r.key.startswith('taste/') and r.key[6:] in outside_titles
                    and (not recorded_titles or not scopes or same_topic)):
                score += 10
            if links.intersection(r.links.split()):
                score += 5
            if related and (not history or my_taste or r.kind == 'event'):
                if any(w in r.text.casefold() for w in related):
                    score += 8
            if not score and scopes and tags and not same_topic:
                continue
            if len(overlap) >= 2 or (overlap and (remember or preference or history or same_topic)):
                score += min(6, len(overlap) * 2)
            if r.kind == 'event':
                if actions:
                    score += 8
                if history or remember:
                    if same_topic:
                        score += 6
                    elif general_event and not scopes and not works:
                        score += 1
            elif same_topic and (preference or (remember and not history) or '倾诉时' in same_topic):
                score += 4
            elif general_taste and not scopes and not works:
                score += 1
        if score:
            ranked.append((score, r))
    ranked.sort(key=lambda pair: (pair[0], pair[1].first_recorded), reverse=True)
    if invitation:
        ranked = ranked[:1]
    if progress_question(subject) and actions in ({'watch'}, {'listen'}) and len(works) <= 1:
        # The words “上次” and “一起” should not let an older progress report
        # outrank a newer one. An edit preserves the original recording date.
        known = [pair for pair in ranked if position_known(pair[1].text)]
        ranked = sorted(known or ranked, key=lambda pair: pair[1].first_recorded, reverse=True)[:1]
    if meal and not (asking or specific or history or works) and _MEAL_CHOICE.search(words_only):
        # A recent run of positive tastes should not crowd out an older "我不吃…".
        # Conversely, offer a positive option even if several exclusions are newer.
        available = {False, True}
        first = []
        for pair in ranked:
            direction = _dislikes(pair[1])
            if direction in available:
                first.append(pair)
                available.remove(direction)
            if not available:
                break
        ranked = first + [pair for pair in ranked if pair not in first]
    if len(actions) > 1:
        # For a comparison, reserve room for each requested activity.
        uncovered, first = set(actions), []
        for pair in ranked:
            matched = activities(pair[1].text).intersection(uncovered)
            if matched:
                first.append(pair)
                uncovered -= matched
        ranked = first + [pair for pair in ranked if pair not in first]
    if selected is not None:
        selected.extend((r.uid, r.changed) for _, r in ranked[:3])
    def describe(r):
        note = {'种类': record_label(r), '内容': r.text, '记录日期': r.first_recorded[:10]}
        label = plan_date(r, today=today)
        if label:
            note['约好活动的日期'] = label
            if r.origin == 'rescheduled':
                note['这次约定'] = '已核对改期后的时间'
        return note
    return [describe(r) for _, r in ranked[:3]]
