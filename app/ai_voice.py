"""Bounded conversational habits, kept separate from identity and story facts."""
import re

from app.ai_experiences import clauses, disowned
from app.ai_habit_context import SCOPES, UNASSIGNED, scoped_clauses, voice_scopes
from app.ai_knowledge import invited_history, wants_sources
from app.ai_naming import shorter_name_at
from app.ai_taste import separate_requests, work_invitation
from app.ai_turn import (CREDIT_TERM, LIST_CREDITS, PAIRS, QUOTED_SPEECH, active_request, another_speaker, asked_back,
                         assigned_pair, before_example, chat_form, delivery_complaint, indirect_or_temporary, invites_guess,
                         length_complaint, length_request, masked_wording, mistaken_listener, requests_verbatim,
                         timed_sections, titles, without_approved_delivery, without_titles)

HABIT_NAMES = {
    'no_questions': '少用反问和连续追问',
    'one_question': '每次只问一个问题',
    'brief': '平常一次只说一句',
    'present': '闲聊时少讲角色往事',
    'first_person': '用“我”自称',
    'plain': '少用撒娇、拖长音和省略号',
    'listen': '倾诉时先听，不急着提建议',
    'natural': '用日常口语，少用套话',
    'own_opinion': '有自己的看法，不一味附和',
    'no_assumptions': '少揣测我和别人的心思',
    'no_credits': '聊作品时少主动报署名和制作资料',
    'direct': '直接说到正题，少用固定开场',
}

HABIT_LABELS = dict(HABIT_NAMES)
_SCOPED_NAMES = dict(HABIT_NAMES, brief='一次只说一句', present='少讲角色往事', listen='先听，不急着提建议',
                     no_credits='少主动报署名和制作资料')
HABIT_LABELS.update({scope + '/' + key: label + ' · ' + title for scope, label in SCOPES.items()
                     for key, title in _SCOPED_NAMES.items()})


def scoped_key(scope, name):
    return scope + '/' + name if scope else name


def split_key(key):
    scope, _, name = key.rpartition('/')
    return scope, name


def habit_label(key, enabled=True):
    scope, name = split_key(key)
    if scope == UNASSIGNED and name in HABIT_NAMES:
        return '场合待确认 · ' + ('' if enabled else '取消 · ') + _SCOPED_NAMES[name]
    if enabled:
        return HABIT_LABELS.get(key, '旧版习惯')
    if key.endswith('/brief') and key in HABIT_LABELS:
        return SCOPES[split_key(key)[0]] + ' · 可以多说几句'
    return '取消 · ' + HABIT_LABELS.get(key, '旧版习惯')


def setting_lines(profile):
    active = [habit_label(k) + ('（加强）' if k in profile.get('refined', []) else '') for k in profile['habits']]
    return active + [habit_label(k, False) for k in profile.get('disabled', [])]


def setting_changes(current, candidate):
    def labels(profile):
        keys = [*profile['habits'], *profile.get('disabled', [])]
        return dict(zip(keys, setting_lines(profile)))
    before, after = labels(current), labels(candidate)
    return ([line for key, line in after.items() if before.get(key) != line]
            + ['移除“%s”' % line for key, line in before.items() if key not in after])


# Only these prewritten hints may travel beyond the recent transcript. Never
# turn an arbitrary message, quoted text or search result into an instruction.
_HINTS = {
    'no_questions': '把自己的反应说出来就停，别接问题，也别让他接着讲。',
    'one_question': '如果有想问的，只问一件事，等他回答。平常接着聊就好。',
    'brief': '他喜欢一次只听一句。把最想说的那一点用一句话说完整就停。',
    'present': '他想聊眼前的生活。只谈这件事和你此刻的想法，别引到过去的人和事。',
    'first_person': '说自己时直接用我。',
    'plain': '像平常发消息一样说。省掉拖长音、撒娇、频繁的省略号和刻意的语气词。',
    'listen': '他只是在讲自己的处境时，先听他说完。他开口要办法时再一起想。',
    'natural': '用平时聊天顺口会说的词，省掉套话。',
    'own_opinion': '他愿意听你的不同意见。说清自己实际喜欢或在意的一点，不用刻意唱反调。',
    'no_assumptions': '他和旁人各自怎么想，听本人说的。你可以说自己的感受。',
    'no_credits': '等他问起署名或制作资料再介绍。',
    'direct': '第一句就聊他问的事。少用固定的开场白，自己的故事自己讲。',
}
_REFINED = {
    'no_questions': '他不想总被问回去。如果想追问，就说你听到这里的第一反应，到这里停。',
    'one_question': '真想知道时，选最想知道的一件问完就停。别把几个问题用逗号串在一起。',
    'brief': '这次只发一句，像平常聊天那样说清你自己的意思，主语和缘由都可以留着。别把好几件事挤在一起。',
    'present': '只接眼前的细节。让以前的经历影响你的判断，别把故事讲出来。',
    'first_person': '说自己的想法时用“我”把话说完整，别让他猜这是谁的感受。',
    'plain': '平声说这句。省掉尾音、撒娇、省略号、感叹号和为了装可爱加的词。',
    'listen': '他在倾诉时，先接最让他难受的那件小事。等他主动问怎么办，再提建议。',
    'natural': '像私下发消息那样说第一反应。省掉客套开场、动作、复述和整齐的对句，别替两个人分配台词。',
    'own_opinion': '先想清你自己的判断。和他不同就说不同，同意也说一个你自己在意的原因。',
    'no_assumptions': '只接他讲明的那部分。别推断他或旁人心里在想什么、知道多少，也不用特意声明猜不到。',
    'no_credits': '顺着他提到的那一点聊。把词曲、声优和制作名单留到他专门问起时再讲。',
    'direct': '把开场的客套话省掉，从你在意的一个细节讲起。他已经想听了，不用再让他选一段或来替你讲。',
}
_PREFERENCES = (
    ('no_questions', ('反问', '反问我', '问我问题', '用问句结尾', '用问题结尾',
                      '问句收尾', '把问题抛给我', '把话题丢给我', '把问题丢给我'),
                     ('可以问我了', '可以反问了', '可以追问了', '想问就问', '随便问我', '可以用问句了')),
    ('brief', ('说那么长', '说这么长', '长篇大论', '发一大段', '写小作文', '一大段一大段',
               '一口气说这么多', '一口气说那么多', '一口气发那么多', '一口气说一堆', '一口气发一堆',
               '解释那么多', '解释这么多', '说一长串'),
              ('不用那么短了', '不用这么短了', '不用只说一句了', '想说多少说多少', '不用再简短', '可以多说点了')),
    ('present', ('提彩叶', '提到彩叶', '提起彩叶', '说彩叶', '聊彩叶', '提辉夜', '提起辉夜', '提八千年',
                 '讲你以前', '讲过去', '讲往事', '聊过去', '提以前', '提你的过去', '讲你的故事'),
                ('可以提彩叶了', '可以聊过去了', '可以提以前了', '想讲往事就讲',
                 '可以讲你的过去了', '可以聊你的过去了', '可以讲往事了', '可以聊以前的事了')),
    ('first_person', ('自称八千代', '叫自己八千代', '用第三人称', '拿名字自称', '用名字自称'),
                     ('可以自称八千代了', '可以用第三人称了', '想怎么自称就怎么自称')),
    ('plain', ('撒娇', '拖长音', '用波浪号', '故意卖萌', '卖萌', '加语气词', '加那么多语气词',
               '用点语气词', '用语气词', '用那么多语气词', '加省略号', '用省略号', '用那么多省略号', '用这么多省略号'),
              ('可以撒娇了', '可以卖萌了', '可以用波浪号了', '可以用语气词了')),
    ('listen', ('给建议', '给我建议', '帮我分析', '讲道理', '讲大道理', '给我讲道理', '替我分析',
                '急着出主意', '给我出主意', '急着给建议', '急着给我建议', '急着分析', '急着提建议', '教育我',
                '急着给我讲道理', '急着讲道理', '急着帮我分析', '急着给我出主意', '给我上价值', '上价值', '说教'),
               ('可以主动提建议了', '可以主动给我建议了', '可以多提建议了')),
    ('natural', ('写动作', '动作描写', '写旁白', '说套话', '这么官方', '像客服', '背台词', '念原文',
                 '复读我的话', '重复我的话', '像个机器人', '像个客服', '客服腔', '官腔', '动作描述',
                 '说得生硬', '生硬', '像机器人', '用这种客服', '来这种客服', '来这种客服式的结尾',
                 '用这种客服式的结尾', '来一句你挑我放', '说你挑我放这种话'),
                ('恢复默认口吻',)),
    ('own_opinion', ('顺着我', '迁就我', '附和我', '迎合我', '同意我', '赞同我', '都说我对', '什么都顺着我'),
                    ('按我的喜好来吧',)),
    ('no_assumptions', ('替我下结论', '替别人下结论', '替别人猜心思', '揣测我的心思', '揣测别人的心思',
                        '猜我的心思', '猜别人的心思', '猜我在想什么', '猜别人在想什么', '替我脑补',
                        '替别人脑补', '替别人决定他们怎么想', '替我决定我怎么想', '替我定义感受'),
                       ('可以猜我的心思了', '可以猜别人的心思了')),
    ('no_credits', ('主动报署名', '主动介绍作者', '主动介绍制作人员', '报演职员表', '念演职员表',
                    '念制作名单', '念百科', '背百科', '像百科一样'),
                   ('可以主动介绍作者了', '可以介绍制作资料了', '可以报署名了', '不用刻意避开署名了')),
    ('direct', (), ('不用每次都直奔主题了', '可以慢慢铺垫了', '不用总是直奔主题了', '可以卖关子了')),
)
_DIRECT = re.compile(r'^(?:但是|可是|不过|但|也|另外|还有|对了|而且)?(?:八千代[呀啊]?[，、, ]*)?(?:我?希望|我想让|我觉得|麻烦|请|能不能请|能不能)?'
                     r'(?:你)?(?:以后|之后|今后|接下来|接着聊天|和我聊天时|跟我聊天时|平时|从现在起)?[，, ]*'
                     r'(?:说话|讲话|(?:和我|跟我)?聊天|回答|回复|你|能不能|可不可以|每次|老是|总是|再)?'
                     r'(?:能不能|可不可以|尽量|最好|以后|请){0,2}')
_LESS = re.compile(r'^(?:不要|别|不用|不必|不需要|少(?:一点|点)?|怎么又|怎么老是?|怎么总是?)'
                   r'(?:再|老是?|总是?|每(?:次|句话?)(?:说完)?都?|一直都?|动不动就?|又|那么|这么|爱|要|先|那些){0,3}')
_OLD_STORIES = re.compile(r'(?:跟我|和我|给我)?(?:说起?|讲起?|聊起?|提起?|提到|回忆)'
                          r'(?:(?:你(?:自己)?|自己)的?)?(?:往事|过去|以前的|从前的|过去的|小时候的)'
                          r'(?:那些|那点|那段)?(?:事情?|故事|经历)?[了啦呀啊哦吧]*')
_FORMULA = re.compile(r'(?:一上来就|上来就|先|在|又在|用|以|说|来一句|拿){0,3}'
                      r'(?:谢谢(?:我|你(?:的)?喜欢)?|感谢(?:我|你(?:的)?喜欢)?|道谢|卖关子|绕弯子|'
                      r'同一(?:句(?:话)?|套话|个开场白)|一样的开场白|固定的开场白|'
                      r'自我介绍|介绍(?:一遍|一下)?(?:你自己|你是谁)|'
                      r'从(?:你的?)?出道曲(?:开始讲|讲起)|(?:念|背)(?:你的?)?出道曲的介绍|'
                      r'把(?:你自己|你)?的?故事(?:推|丢|抛|扔)(?:回来?|给我)(?:让?我)?(?:来)?讲|'
                      r'让我(?:来)?讲你(?:自己)?的故事)(?:来?开(?:头|场))?[了呀吧啊啦哦]*')
_FIXED_THANKS = re.compile(r'(?<=[说用以拿])(?:“谢谢你(?:的)?喜欢(?:它)?[呀啊。！!]*”|「谢谢你(?:的)?喜欢(?:它)?[呀啊。！!]*」)')
_ONGOING = re.compile(r'以后|今后|平时|从现在起|往后|下次|每次|老是?|总是?|一直|动不动|不喜欢你|讨厌你|受不了你')
LISTEN_FIRST = re.compile(r'(?:你)?(?:都)?(?:先)?(?:听我|让我)(?:把话)?(?:说|讲)完(?:再回答|再给建议|就好|就行|吧|好吗|行吗)?')


def _delayed_answer(request):
    request = re.sub(r'^怎么每次都?', '怎么总是', request)
    directive = _LESS.match(request)
    return bool(directive and _FORMULA.fullmatch(request[directive.end():].strip()))


def direct_retry(text):
    """A request to tell the story now can stand alone without becoming a habit."""
    text = _FIXED_THANKS.sub('道谢', text.strip(' 。!！?？~～'))
    if any(w in text for w in ('以后', '今后', '平时', '从现在起', '下次', '往后')):
        return False
    # A polite reply to thanks does not ask for the previous answer again.
    if (any(w in text for w in ('谢谢', '道谢', '感谢')) and not _ONGOING.search(text)
            and not any(w in text for w in ('开头', '开场', '一上来', '先', '怎么又'))):
        return False
    return _delayed_answer(_DIRECT.sub('', re.sub(r'^(?:(?:就)?这(?:次|回|一句))?先?', '', text), count=1))


_BRIEF = ('短一点', '简短一点', '说短点', '说短一点', '简洁点', '一句一句说', '一句一句来', '一次说一句',
          '一次只说一句', '简短些', '简短点')
_SHORT_TURNS = r'(?:一句一句|一句句)地?(?:和我|跟我|对我|给我)?(?:说|讲|聊|发|回)(?:话|天|给我听)?'
PRAISED_PACING = re.compile(_SHORT_TURNS + r'(?=$|[，,。、]|这种|这样|的(?:方式|感觉|样子)|就好|挺好|真好|很好|很自然|也不|'
                            r'我也?(?:很|挺|特别|非常|比较|就)?喜欢)')
_ASK_PACING = re.compile(r'(?:可以|就|都|还是)?(?:像(?:个)?(?:正常)?人一样)?(?:跟我|和我)?(?:' + _SHORT_TURNS +
                         r'|一句一句来|一次(?:只|就)?(?:回|发|讲|说)?一句话?)(?:就好|就行|[吗嘛吧呀啊哦呢了])*')
_TOO_LONG = re.compile(r'(?:(?:一连串|连续|一口气|一次性?|一下子?|连着)(?:输出|发|说|写|讲|回)'
                       r'(?:很长|一大段|一长串|一堆|(?:那么|这么|太)(?:长|多))|'
                       r'(?:一个人(?:说|讲|发|写)|一(?:聊|说|发|回)就(?:是)?)(?:一大段|一长串|一堆))'
                       r'(?:的?(?:文本|字|文字|话|句子|消息|回复|一段话))?[了吧呀啊哦吗呢]*')
_AI_TONE = re.compile(r'(?:像(?:个|是)?\s*(?:ai|人工智能)(?:一样(?:回答|说话|聊天)?)?|有?\s*ai\s*[味腔]儿?)[啊呀吧了呢嘛吗～~ ]*$', re.I)
_NARRATING = re.compile(r'(?:(?:用括号|在括号里|在回复里|用星号)?(?:写|加上?|带上?|描写|描述|搞|来)(?:这种|这些|一堆|那么多|这么多)?'
                        r'(?:小?动作(?:描写|描述)?|旁白|表情描写|心理活动|内心独白)|'
                        r'(?:这种|这些|那种)?(?:动作描写|动作描述|旁白))[了吧呀啊哦吗呢]*')
_MORE_NATURAL = re.compile(
    r'(?:(?:说得|说话|聊得)?(?:再|更)?(?:日常|自然|口语|像(?:个)?(?:正常)?人)(?:一点|点|一些|些)|'
    r'(?:说得|说话|聊得)?像(?:平时|平常|日常)(?:和我|跟我)?聊天(?:那样|一样)(?:说话?|聊|回复|回答)?)(?:就好|就行)?[儿吧啊呀吗]*')
_ASSUMING = re.compile(r'(?:替(?:我|她|他|别人|对方)(?:脑补|下结论|猜心思|决定(?:我|她|他)喜欢什么)|'
                       r'(?:猜|揣测)(?:我|她|他|别人|对方)(?:的(?:心思|想法|心情)|在想什么|怎么想的?))[了吧呀啊哦吗呢]*')
_PAIR_OBJECT = (r'(?:用|(?:跟我|对我|给我|向我)?(?:讲|说)|写|来|搞|拿|回)?(?:这种|那种|什么|一句)?(?:你…我…|我…你…)'
                r'(?:(?:的|这种|那种|这样)?(?:不符合[^，。！？]{1,14}的)?(?:对仗(?:句式|句)?|句式|说法|话术|分工|话|台词)(?:来?安排我)?)?')
_PAIRING = re.compile(r'(?:(?:用|说|写|来|搞)(?:这种|那种|什么)?(?:你什么我什么|你挑我放|…)的?(?:这种|那种)?'
                      r'(?:对仗(?:句式|句)?|句式|说法|话术|分工|话)|(?:用|说|写|来|搞)(?:这种|那种|什么)?'
                      r'对仗的?(?:短句|句式|句)|给我(?:俩|们)?分工|' + _PAIR_OBJECT + r')[了吧呀啊哦吗呢]*')
_PAIR_CRITIQUE = re.compile(r'(?:你…我…|我…你…)[，,。 ]*(?:这[么样]说|这[个种]说法|这句话|听起来|听着)'
                            r'(?:真的|实在|有点|太|很|好){0,3}(?:别扭|生硬|不自然|像个?机器人)[啊呀了吧。！!]*')
_RESET = ('恢复默认语气', '恢复原来的说话方式', '还是按原来的方式聊', '之前的聊天偏好作废')
_ASK_AGAIN = re.compile(r'你?可以(?:再|继续)?(?:反问|追问|问)我(?:问题)?了?[吧呀啊啦哦～~]*')
QUESTION_BURST = (r'(?:一次性?|一口气|一下子?|一句话|连续|接连)(?:连问|问)了?我?'
                  r'(?:(?:那么多|这么多|太多)(?:个?问题)?|(?:好几|一堆|一串|两|三|[2-9])个?问题)')
_SINGLE_QUESTION = re.compile(
    r'(?:(?:每次|一次|一回|一轮)?(?:只|就|最多)?问我?一个问题|问题一个一个(?:地)?问|一个问题一个问题(?:地)?问|'
    r'(?:别|不要)(?:再|总是?|老是?)?' + QUESTION_BURST + r')(?:就行|就好|就够了?)?')
_ALLOW_SEVERAL = re.compile(
    r'(?:不用|不必)(?:再|每次|一次)?只问我?一个问题了?|'
    r'(?:可以|允许你)(?:一次性?|一口气|连续)(?:多问|问)我?(?:几个|多个|好几个)问题了?')


def _question_pace(command):
    if _SINGLE_QUESTION.fullmatch(command):
        return True
    if _ALLOW_SEVERAL.fullmatch(command):
        return False
    return None


def slow_questions(text):
    """A request to ease off now does not by itself establish a saved habit."""
    command = text.strip().rstrip('吧呀啊啦哦～~。！! ')
    return command.startswith(('别', '不要')) and _question_pace(command) is True


_CHECK_PERMISSION = re.compile(r'\s*(?:[?？]|[，,]\s*(?:对吗|对吧|对不对|是吗|是吧|是不是|真的|难道|可以吗|行吗))')
_SKIP = ('原话', '原文', '原句', '台词', '造句', '我说过', '怎么回', '怎么答')

# The subject in “我不喜欢这种客服腔” is the way we talk. Keep it apart
# from ordinary tastes or the contents of a story, even when “你” is omitted.
_DISLIKE = re.compile(
    r'^(?:但是|可是|不过|但|也)?我也?(?:不(?:太|怎么)?喜欢|讨厌|受不了)'
    r'(?P<context>(?:你(?!…)|这[种样些]|那[种样些]|平时|聊天时?|说话时?|回复时?|回答时?|每次|每句话?|都|总是?|老是?|一直|刚才){0,6})'
    r'(?P<what>.+?)[了啊呀啦哦]*$')
_TO_YOU = re.compile(
    r'^(?:但是|可是|不过|但|另外|还有|而且)?(?:我也?|也)?(?:不(?:太|怎么)?喜欢|讨厌|受不了|不爱听)你'
    r'(?:说话|回复|聊天|回答)?(?:总是?|老是?)?在?')
_ARTWORK = re.compile(r'(?:的(?:这|那)?|这|那)一?(?:首歌|部电影|部动画|个角色|句台词|段台词|段歌词|句歌词)(?!的' + CREDIT_TERM + r')|'
                      r'的(?:歌曲|歌词|角色|台词)|(?:电影|动画|歌词|小说|台词)里')
_OBJECTIONS = {
    'natural': re.compile(r'(?:在|先|加|写|带|带着|加上|用|这么|那么|太|这么多|那么多){0,3}'
                          r'(?:(?:括号里的?)?动作(?:描写|描述)?|描写动作|旁白|套话|客服腔|客服式的?回复|官腔|客套|端着|像客服|像机器人|'
                          r'(?:这种|那种)?(?:像)?(?:客服|机器人|AI)(?:一样)?的?(?:语气|口吻|说法)|'
                          r'复述(?:一遍)?我的(?:原话|话|问题)|…这种(?:句式|说法|安排|话)|一问一答像做问卷|' + _PAIR_OBJECT + r')'),
    'brief': re.compile(r'(?:一次|一口气|连着)?(?:说|写|回|发|输出)?(?:这么长|那么长|一大段|一长串|大段|长篇大论)(?:的?(?:话|文字|回复|回答|消息))?'),
    'no_questions': re.compile(r'(?:最后|末尾)?(?:要|在|又|用){0,2}(?:反问|追问|问我问题|问句结尾|问题结尾|把问题丢给我)(?:我)?'),
    'listen': re.compile(r'(?:一上来就|上来就|刚说两句就|急着|先)(?:给我?建议|提建议|讲道理|帮我分析|给我出主意)'),
    'no_credits': re.compile(r'(?:听你?|报|念|介绍|讲|说)(?:作词作曲|作曲作词|词曲作者|制作名单|演职员表)(?:这些现实信息|这些资料)?'),
}


def ordinary_voice_request(text):
    """A direct request to speak normally, with no future condition or new subject."""
    plain = text.strip(' 。！!？?')
    if re.search(r'以后|今后|从现在起|往后|下次|(?<!像)平时', plain):
        return False
    return bool(_MORE_NATURAL.fullmatch(_DIRECT.sub('', plain, count=1)))


def about_work(sentence):
    """A quality of a song or performance need not be a preference about chat."""
    return bool(_ARTWORK.search(sentence))


def speech_objection(sentence):
    """Return a bounded habit and whether a bare dislike still needs clarification."""
    match = _DISLIKE.fullmatch(sentence)
    if not match:
        return None
    for name, pattern in _OBJECTIONS.items():
        if pattern.fullmatch(match['what']):
            directed = match['context'] or re.search(r'回复|回答|聊天|我的(?:原话|问题)|给我|问我|一上来就|…这种|这些现实信息', match['what'])
            return name, not directed
    return None


def review_style_only(text):
    """An already identified correction can refer to several aspects of the same delivery.

    Use full clauses here. Habit extraction may otherwise accept just the beginning
    of a request that also introduces a different question.
    """
    masked = masked_wording(text)
    if _PAIR_CRITIQUE.fullmatch(masked):
        return True
    # These short corrections belong to a retry in the author review. They
    # grant no permission to fetch private information for a new subject.
    if re.fullmatch(r'(?:我问的是你(?:自己)?[，,。 ]+你?(?:怎么|干嘛|为什么)又问我|'
                    r'别背(?:台词|原文)[，,。 ]+重(?:新)?[讲说](?:一次|一遍))[了啊呀。！？!? ]*', masked):
        return True
    if ('…' in masked.replace('你…我…', '').replace('我…你…', '')
            or any(w in masked for w in ('以后', '今后', '平时', '从现在起', '下次', '往后'))):
        return False
    found = False
    # Keep explicit conditions like “聊电影时” intact. They can refer to
    # future conversations and need not be asking for this answer again.
    for sentence, _ in clauses(masked):
        if not sentence:
            continue
        if speech_objection(sentence) == ('natural', False):
            found = True
            continue
        rest = _DIRECT.sub('', sentence, count=1)
        directive = _LESS.match(rest)
        if directive:
            what = rest[directive.end():].strip().rstrip('了吧呀啊哦')
            if any(rule.fullmatch(what) for rule in (_NARRATING, _PAIRING, _AI_TONE, LIST_CREDITS, _TOO_LONG)):
                found = True
                continue
        if _MORE_NATURAL.fullmatch(rest):
            found = True
            continue
        if re.fullmatch(r'(?:你|现在|经常|总是|很多时候|会|又|直接){0,6}(?:套用|复读|照搬)了?(?:原文的)?(?:原话|原文|台词)', sentence):
            found = True
            continue
        if not (rest in ('保持日常感', '对话就是对话', '像平常聊天那样', '正常说话')
                or re.fullmatch(r'(?:太|很|有点)(?:生硬|别扭|不自然)|(?:说|讲|答|回)(?:一遍|一下|一次)', rest)):
            return False
    return found


def _request(sentence, scope, evidence):
    if _TO_YOU.match(sentence) and about_work(sentence):
        return
    objection = speech_objection(sentence)
    if objection:
        if not objection[1]:
            yield objection[0], True
        return
    sentence = _TO_YOU.sub('别总', sentence, count=1)
    rest = _DIRECT.sub('', sentence, count=1)
    if scope:
        rest = re.sub(r'^(?:都|才|也)(?=别|不要|不要再|不用|可以|少|先听|说短|一次|只说)', '', rest)
    if rest.rstrip('了吧呀啊啦哦～~') in ('就这样一句一句说', '像刚才那样一句一句说'):
        yield 'brief', True
        return
    if re.fullmatch(r'(?:别|不要|不用)(?:总是?|每次都?|老是?|一直)(?:只说一句话?|只回一句话?|一句话就打发我)[了吧啊呀]*', rest):
        yield 'brief', False
        return
    if scope:
        expanded = re.sub(r'^(?:就|你|可以|还是|尽量|请|再){0,3}', '', rest)
        if re.fullmatch(r'(?:多说|多聊|多讲|多讲讲|多说说|展开讲)(?:一点|点|几句|两句|一些|一会儿)?[了啊吧呀]*', expanded):
            yield 'brief', False
            return
        # Keep the release phrases "可以反问了" and "可以撒娇了" intact.
        if rest.startswith(('就', '尽量')):
            rest = rest[1:] if rest.startswith('就') else rest[2:]
    # A question about reverting a preference must never reset every stored habit.
    command = rest.rstrip('吧呀啊啦哦～~')
    pace = _question_pace(command)
    if command in _RESET:
        yield 'reset', False
    elif pace is not None and (scope or _ONGOING.search(evidence)):
        # “问我一个问题” by itself hands over this turn, not future ones.
        yield 'one_question', pace
    elif (scope or _ONGOING.search(evidence)) and (_delayed_answer(rest) or command in (
            '直接说重点', '开门见山', '直奔主题', '直接说正事', '直接回答正题')):
        yield 'direct', True
    elif _ASK_AGAIN.fullmatch(rest) and (
            scope or command.endswith('了') or any(w in evidence for w in ('以后', '平时', '从现在起', '今后', '之后'))):
        yield 'no_questions', False
    elif _MORE_NATURAL.fullmatch(rest):
        yield 'natural', True
    elif re.fullmatch(r'(?:别|不用|不要|不必)(?:再|这么|那么|太){0,3}(?:客套|端着|见外)[了啦啊呀哦]*', rest):
        yield 'natural', True
    elif (command.rstrip('了') in _BRIEF
          or ((scope or _ONGOING.search(evidence)) and command in (
              '一句就好', '一句就行', '一句话就好', '一次一句就好', '只说一句', '只回一句', '只说一句话', '只回一句话'))
          or _ASK_PACING.fullmatch(rest)):
        yield 'brief', True
    elif command.rstrip('了') in ('自称我', '用我自称', '还是自称我', '用第一人称', '说自己就用我'):
        yield 'first_person', True
    elif _ONGOING.search(evidence) and LISTEN_FIRST.fullmatch(rest):
        yield 'listen', True
    elif scope == 'vent' and (LISTEN_FIRST.fullmatch(rest) or command in (
            '先听着就好', '听我说就好', '听我说就行', '听我讲就好', '听我讲就行')):
        yield 'listen', True
    else:
        directive = _LESS.match(rest)
        objection = rest[directive.end():].strip() if directive else ''
        if _OLD_STORIES.fullmatch(objection):
            yield 'present', True
            return
        if any(rule.fullmatch(objection) for rule in (_AI_TONE, _NARRATING, _PAIRING)):
            yield 'natural', True
            return
        if (_TOO_LONG.fullmatch(objection) or (_ONGOING.search(evidence)
                and re.fullmatch(r'(?:一口气|一次性?)[说讲发]完[吧啊了呀]*', objection))):
            yield 'brief', True
            return
        if _ASSUMING.fullmatch(objection):
            yield 'no_assumptions', True
            return
        # “别反问我是不是喜欢这首歌” concerns a specific question.
        # Do not turn an incomplete match into a permanent habit.
        target = objection.rstrip('了吧呀啊哦啦～~')
        if directive and LIST_CREDITS.fullmatch(re.sub(r'一(?:遍|次)$', '', target)):
            yield 'no_credits', True
            return
        if (directive and target in ('问我', '追问', '追问我', '问问题')
                and (scope or any(w in sentence for w in ('以后', '每次', '总', '老', '一直', '动不动', '平时')))):
            yield 'no_questions', True
            return
        for name, less, release in _PREFERENCES:
            if command in release or rest in release:
                yield name, False
            elif directive and target in less:
                yield name, True


def feedback_details(text):
    """Include the scope prefix with the evidence even if a comma separates it."""
    if disowned(text):
        return
    text = before_example(without_titles(text))
    if not 2 <= len(text) <= 180 or indirect_or_temporary(text) or any(c in text for c in PAIRS):
        return
    if any(w in text for w in _SKIP) and not speech_objection(text.strip(' 。！!')):
        return
    for scope, sentence, evidence in scoped_clauses(text):
        if (speech_objection(sentence) or _TO_YOU.match(sentence)) and ('?' in text or '？' in text):
            continue
        for name, enabled in _request(sentence, scope, evidence):
            if not enabled and (_CHECK_PERMISSION.match(text.partition(sentence)[2])
                                or any(w in sentence for w in ('可不可以', '能不能', '是不是'))):
                continue
            if scope != UNASSIGNED or name != 'reset':
                yield scoped_key(scope, name), enabled, evidence


_STYLE_CRITIQUE = re.compile(
    r'你(?:讲得|说得|回答得|回复得)(?:怎么)?(?:太|这么|那么|好|有点|很|特别)像(?:个)?(?:客服|机器人|\s*ai(?![a-z]))|'
    r'你(?:每次|总是|老是)(?:说话|回复|聊天|回答)(?:都)?(?:带着?|加上?|写)(?:一堆|那么多|这么多)?(?:动作描写|旁白)'
    r'[，, ]*(?:我不(?:太)?喜欢|太奇怪|好怪|很怪|好生硬)|'
    r'(?:你(?:刚才|又|一直|每次|有时|这句|的回答|说话|的语气|说的|这么说|这样|今天说)|刚才那句|这句话|这样的回答).{0,12}'
    r'(?:有ai味|有点生硬|太生硬|很生硬|像(?:个)?机器人|太像ai|像客服|客服腔|官方腔|套话|太官方|好机械|有点机械)|'
    r'(?:别|不要|不用|少|不喜欢你).{0,9}(?:旁白|动作描写|动作描述|描写动作|套话|念台词|背台词|套台词|像机器人|照搬原文|'
    r'复述(?:一遍|一次)?我的(?:原话|话|问题)|(?:用|拿|说)…这种(?:句式|说法|话术|腔调|话来?安排)|套用?原话)|'
    r'(?:你怎么(?:老是?|总是?|又)|别|不要|不用|不喜欢你)(?:再|先|要先|总是?){0,3}复述(?:一遍|一次)?'
    r'(?:我的(?:原话|话|问题)|我(?:刚才)?说的话)|'
    r'(?:每次|总是?|老是?)都?是?(?:先|要先)?复述(?:一遍|一次)?(?:我的(?:原话|话|问题)|我(?:刚才)?说的话)'
    r'.{0,10}(?:生硬|别扭|不喜欢|很怪|奇怪|烦|像客服|像机器人)|'
    r'(?:你(?:干嘛|怎么|为什么)(?:老是?|又|总是?)?|别|不要|不用)(?:老是?|再|总是?)?给我(?:安排|分配)任务|'
    r'^(?:你挑我放|你…我…|我…你…|…)这[种句](?:对仗|句式|说法|话).{0,7}(?:别扭|生硬|很怪|好怪|不自然)|'
    r'你(?:怎么)?(?:又|总是|老是|每次都)(?:在|开始)?(?:念|套|背)(?:台词|原话|原文)|'
    r'(?:套用|照搬|复读)(?:了|原文的)?(?:原话|原文|台词).{0,10}(?:生硬|不自然)', re.I)


def _critique(message):
    signals = {}
    if re.search(r'(?:不是|没(?:有)?)没|(?:我|^)(?:也|并|可|从来|从)?(?:不觉得|不认为|不是说|没(?:有)?说过?|没(?:有)?觉得)'
                 r'|我也?(?:很|挺|非常|还挺|比较|特别)?喜欢(?:听)?你', message):
        return signals
    if not any(c in message for c in '“「『"') and len(message) <= 90 and not any(
            w in message for w in ('她说', '他说', '朋友说', '我说过', '怎么回', '怎么答', '假如', '演得', '演的')):
        if not re.search(r'不(?:太|那么|怎么)?像(?:个)?\s*(?:客服|机器人|ai)|不生硬|没(?:有)?\s*(?:ai\s*味|套话)', message, re.I) and (
                delivery_complaint(message) or _STYLE_CRITIQUE.search(message) or _PAIR_CRITIQUE.fullmatch(message)
                or any(w in message for w in (
                '你像客服', '你太像客服', '你又在背台词', '别写动作', '你这话很生硬', '说话再自然点',
                '你又开始复读了', '像平时说话那样就好', '日常聊就好', '像平常聊天那样', '说话自然一点',
                '说话像个活人', '像平常朋友一样', '正常点说话', '说话正常点', '你是不是又在背台词'))):
            signals['natural'] = True
        if asked_back(message, repeated=True) or any(w in message for w in ('你又在反问', '别每次都用问题结尾')):
            signals['no_questions'] = True
        if re.fullmatch(r'你(?:总是?|老是?|每次都|怎么又|又在)' + QUESTION_BURST + r'[了啊呀呢]*', message):
            signals['one_question'] = True
        if length_complaint(message) or any(w in message for w in ('你每次说得太长', '你说得太长了', '以后简短点', '回复短一些')):
            signals['brief'] = True
    return signals


def style_evidence(parts):
    # scoped_clauses repeats a shared prefix on later clauses so each can stand alone.
    return '，'.join(clause if index and evidence.endswith('，' + clause) else evidence
                    for index, (_, clause, evidence) in enumerate(parts))


def separate_turn_habit(message):
    """Isolate an explicit standing manner of speech, not a plan, taste or reported remark."""
    usual, current = timed_sections(message)
    if not usual or disowned(message) or wants_sources(message):
        return '', message
    # Every substantive part of the usual clause has to name a supported
    # speech adjustment. A free-text instruction cannot ride along with it.
    parts = tuple(scoped_clauses(without_titles(usual)))
    if not parts or any(not list(feedback_details(evidence)) for _, _, evidence in parts):
        return '', message
    return usual, current


def habit_feedback(message, *, personal_clause=None):
    """Use one reading for immediate feedback and the evidence kept in the habit book."""
    message = chat_form(message)
    if disowned(message) or wants_sources(message):
        return {}
    usual, _ = separate_turn_habit(message)
    if usual:
        message = usual
    message = before_example(without_titles(separate_requests(message)))
    if (indirect_or_temporary(message) or requests_verbatim(message)
            or any(w in message for w in ('示例', '例句', '举例', '举个例', '举一个', '演一下', '造句'))):
        return {}
    text = without_approved_delivery(masked_wording(_FIXED_THANKS.sub('道谢', message)))
    result = {k: (v, evidence) for k, v, evidence in feedback_details(text)}
    scopes = set()
    related = []
    parts = list(scoped_clauses(text))
    for scope, clause, evidence in parts:
        if personal_clause and personal_clause(clause):
            continue
        related.append((scope, clause, evidence))
        scopes.add(scope)
        for key, enabled in _critique(clause).items():
            result[scoped_key(scope, key)] = (enabled, evidence)
    if len(scopes) == 1 and len(related) > 1:
        scope = scopes.pop()
        # Some criticisms need two clauses. Keep their evidence local to the
        # criticism, and retain the full-message checks for negation and praise.
        combined = _critique(style_evidence(related))
        if combined:
            for left, right in zip(parts, parts[1:]):
                if left not in related or right not in related:
                    continue
                evidence = style_evidence((left, right))
                for key, enabled in _critique(evidence).items():
                    if combined.get(key) == enabled:
                        result.setdefault(scoped_key(scope, key), (enabled, evidence))
    return result


def feedback(text):
    """Read short direct requests only. A one-off request stays in its turn."""
    for key, (enabled, _) in habit_feedback(text).items():
        if split_key(key)[0] != UNASSIGNED:
            yield key, enabled


_TEMPORARY_REQUEST = re.compile(
    r'^(?:八千代[，, ]*)?(?:就这次|这一次|这次|这一回|这回|这一句)(?:你|麻烦你?|请你?|先|就){0,3}'
    r'(?P<request>[^，,。！？?!；;“”「」《》\n]{2,25})[。！!~～]*$')
_LAST_REPLY_PRAISE = (
    r'(?:(?:你)?(?:刚才|刚刚)?(?:[这那]一?句(?:话)?|这样|这么说|这个语气|这个回答|这个说法)'
    r'(?:听起来|听着|就|还){0,2}(?:很|挺|蛮|真|特别)?(?:好|自然|舒服|像八千代|像在聊天)的?|'
    r'这(?:一?句(?:话)?|样说)?(?:才|就|真)像(?:你|八千代)(?:嘛|呀|啊|呢|了|啦)?)')
_VAGUE_MANNER = re.compile(
    r'(?:' + _LAST_REPLY_PRAISE + r'|我(?:很|挺|真|非常|比较|特别|就|更|最|还挺)?(?:不太|不)?(?:喜欢|讨厌)(?:你)?'
    r'(?:[这那](?:样|么)(?:说|讲|聊(?:天)?|回(?:复)?|说话|回答)|[这那](?:种|个)(?:聊法|说法|聊天方式|语气)))'
    r'[了啊呀吧。！!~～]*')
_KEEP_STYLE = re.compile(
    r'^(?:(?:嗯|对|好|很好|不错|就这么聊|' + _LAST_REPLY_PRAISE + r')[，,。！! ]*)?'
    r'(?:(?:以后|今后)(?:你|也|都|就|还|说话){0,4}(?:(?:像刚才(?:那样|一样)|这样|这么|那样)(?:说话?|聊(?:天)?|回(?:答|复)?)?|'
    r'保持(?:这样|这个语气|这种说法))|保持这个语气)(?:就好|就行|吧|啊|呀)*[。！!~～]*$')


def vague_manner(text):
    """This is about our exchange but names no habit to learn."""
    return bool(_VAGUE_MANNER.fullmatch(text.strip()))


def keep_style(text):
    """Approval with no named quality cannot by itself establish a preference."""
    return bool(_KEEP_STYLE.fullmatch(text.strip()))


def temporary_habit(text):
    """One explicit style instruction, with no topic or dialogue attached."""
    match = _TEMPORARY_REQUEST.fullmatch(text.strip())
    if not match:
        return None
    request = match['request']
    if re.fullmatch(r'(?:用一句话(?:回答|回复|说)?|只(?:说|回)一句|一句话就好)[啊呀吧]*', request):
        return 'brief', True
    if re.fullmatch(r'(?:先)?听我(?:说|讲)完(?:就好|就行|吧)*', request):
        return 'listen', True
    if _ASK_AGAIN.fullmatch(request):
        return 'no_questions', False
    # Only accept one self-contained directive. Prefix matches such as
    # “别反问我今天看了什么” cannot become a permanent speaking preference.
    simple = request.rstrip('吧呀啦啊哦')
    pace = _question_pace(simple)
    if pace is not None and (simple.startswith(('别', '不要')) or not pace):
        return 'one_question', pace
    if simple in _BRIEF:
        return 'brief', True
    if _MORE_NATURAL.fullmatch(simple):
        return 'natural', True
    directive = _LESS.match(simple)
    rest = simple[directive.end():] if directive else ''
    if _OLD_STORIES.fullmatch(rest):
        return 'present', True
    if rest in ('反问我', '追问', '追问我'):
        return 'no_questions', True
    if _NARRATING.fullmatch(rest) or _AI_TONE.fullmatch(rest):
        return 'natural', True
    if LIST_CREDITS.fullmatch(rest):
        return 'no_credits', True
    if _delayed_answer(simple) or simple in ('直接说重点', '开门见山', '直奔主题'):
        return 'direct', True
    for name, less, release in _PREFERENCES:
        if simple in release:
            return name, False
        if rest in less:
            return name, True
    return None


def session_changes(history, *, gaps=()):
    """When growth is paused, remember contextual directions only in this chat."""
    changes = {}
    for i, turn in enumerate(history):
        if turn.get('role') != 'user':
            continue
        if i + 1 < len(history) and (history[i+1].get('web_search') or history[i+1].get('local_reference')):
            continue
        if shorter_name_at(history, i, gaps):
            continue
        for key, enabled in feedback(turn.get('content', '')):
            scope, name = split_key(key)
            if name == 'reset':
                changes = {k: v for k, v in changes.items() if scope and split_key(k)[0] != scope}
            changes[key] = enabled
    return changes


def resolve_habits(defaults, personal, changes, scopes):
    """Apply each layer's global choices first, then its more specific choices."""
    applied = {}
    if 'reset' in changes:
        personal = {}
    elif any(k.endswith('/reset') for k in changes):
        personal = {k: v for k, v in personal.items() if scoped_key(split_key(k)[0], 'reset') not in changes}
    for layer in (defaults, personal, changes):
        for scope in ('', *scopes):
            for name in HABIT_NAMES:
                key = scoped_key(scope, name)
                if key in layer:
                    applied[name] = (key, layer[key])
    return applied


def voice_preferences(history, question, *, learned=(), defaults=None):
    """Current explicit requests take precedence over defaults and prior habits."""
    stored = {key: True for key in learned}
    initial = stored if defaults is None else {key: True for key in defaults}
    _, current = separate_turn_habit(question)
    applied = resolve_habits(initial, stored, session_changes(history), voice_scopes(current))
    return for_this_turn(applied, current)


_INVITE_LEAD = (r'(?:八千代[，,、 ]*)?(?:(?:那|要不|好吧|嗯|就?这一次|就?这次|这回|这一回|现在|今天|今晚|接下来|'
                r'换|轮到|我来回答|我来答)[，, ]*){0,4}')
_INVITE_END = r'[啊呀吧吗嘛呢哦啦～~。！？!? ]*'
_ONE_AT_A_TIME = (r'(?:[，,。 ]*(?:(?:别|不要)(?:一次|一口气|一下子?|一句话)?'
                  r'(?:连问|问(?:好多|好几|两|三|那么多|这么多)个?(?:问题)?)|一次一个(?:问题)?)[啊呀吧。！!]*)?')
_PRIVATE_TOPIC = re.compile(r'密码|证件|手机号|电话号码|银行卡|信用卡|身份证|家庭住址|验证码|密钥|隐私|口令|邀请链接|api[ _-]?key', re.I)
_ASK_SET = re.compile(
    _INVITE_LEAD + r'(?:我想让你|请你?|你|麻烦你)?(?:可以|来|先|直接|一次性?|一口气|同时|连续|一起){0,3}'
    r'(?:问我|向我提)(?:几|两|[二三四五六七八九十]|[2-9]|10|一组)个?(?:关于[^，,。！？?!]{1,12}的)?问题' + _INVITE_END)
_QUESTION_LIST = re.compile(
    _INVITE_LEAD + r'(?:请你?|你|麻烦你?|帮我|替我|给我|能不能|能否|可以|先|来|一起|再|一次性?|一口气){0,4}'
    r'(?:(?:问我?|提|出|列出?|给我|写|想|准备|设计)(?:几个|一组|一套|一串|一堆|[两二三四五六七八九十2-9]+[个道条句]?)'
    r'(?:不同的|关于[^，,。！？?!]{1,12}的)?(?:问题|面试题|提问|题目|题|问句)|'
    r'(?:写|列出?|给我|准备|生成|做|设计)(?:一份|一个)?(?:问题清单|问卷|调查表|采访提纲)|'
    r'(?:来玩|玩个?|来一轮)?快问快答|(?:连问|问我?)[两二三四五六七八九十2-9]+(?:个|句|次|道))'
    + _INVITE_END)
_ASK_INVITE = re.compile(
    _INVITE_LEAD +
    r'(?:(?:今天|今晚|这会儿)?(?:聊下来|聊到现在|聊了这么久)[，, ]*你(?:有没有|有)?(?:什么|啥)?想问我的?(?:问题)?|'
    r'你(?:有没有|有)?(?:什么问题|什么|啥)?想问(?:我什么|我|什么|啥)的?(?:问题)?|'
    r'你对我(?:今天|最近)?(?:有|有没有)什么(?:好奇|想知道)的?(?:事|地方)?|'
    r'你?(?:倒是|也|先|来|要不要|能不能|可以|主动|随便|再|继续){0,3}'
    r'(?:(?:反问|追问|问问?)我(?:点什么|些什么|什么|点啥|一句|一?些问题|问题|一?个(?:你想知道的)?(?:问题)?|'
    r'(?:一?个)?关于[^，,。！？?!]{1,12}的问题|(?:平时|最|想|喜欢|爱|最近|今天|昨天|刚才){1,3}'
    r'(?:看|听|吃|玩)?了?(?:什么(?:电影|歌|游戏)?|哪一?(?:部电影|首歌|款游戏)))?|'
    r'问一个你想知道的(?:问题)?)|你(?:来|先|继续)?提问|'
    r'你?(?:再问一?个(?:问题)?|继续问)|'
    r'你(?:先|来|先来)问|你(?:来)?问(?:一个|个问题|吧|了|[，, ]*我(?:来)?回?答)|'
    r'你?(?:一次)?只问我?一(?:个问题|句)(?:就好|就行)?|'
    r'(?:请|让)?你(?:先|来|先来|可以|可以来)?采访我(?:一下)?|采访我一下)'
    + _INVITE_END + r'(?:[，, ]*我(?:来)?回?答[啊呀吧啦。！! ]*)?' + _ONE_AT_A_TIME)
_TAKE_TURNS_INVITE = re.compile(
    _INVITE_LEAD + r'(?=我们|咱们|我想|想和你|跟我|和我|陪我|先|来|一起|玩|一问一答[，,。 ]*你先)'
    r'(?:我们|咱们|我想和你|想和你|我想跟你|跟我|和我|陪我)?(?:先|来|一起|想|玩|玩个|玩一轮|玩一次){0,3}'
    r'(?:一问一答(?:的游戏)?|轮流(?:提问|问问题))'
    r'(?:吧|呀|啊)?(?:[，,。！! ]*(?:这次|换)?你(?:先|来|先来)(?:问我?|提问)?)?' + _INVITE_END)


def requests_question_set(question):
    """One clear request for several questions, not an enduring invitation."""
    text = question.strip()
    return bool(len(text) <= 90 and not _PRIVATE_TOPIC.search(text) and not disowned(text)
                and not any(c in text for c in '“「『"‘《') and _ASK_SET.fullmatch(text))


def requests_question_list(question):
    """A direct invitation, questionnaire or requested list can require several questions at once."""
    if requests_question_set(question):
        return True
    plain = QUOTED_SPEECH.sub('', without_titles(question))
    return bool(len(plain) <= 100 and not _PRIVATE_TOPIC.search(plain) and not disowned(plain)
                and _QUESTION_LIST.fullmatch(plain.strip()))


_ASK_NOW = re.compile(
    r'(?:(?:好[啊啦了]?|那)[，, ]*)?(?:(?:现在你?|你现在)(?:可以问我?了|问我?吧)|你(?:可以问了|问吧))[呀啊啦。！!~～ ]*')


def ask_now(question):
    """An explicit invitation for this reply, never a new standing preference."""
    return bool(_ASK_NOW.fullmatch(question.strip()))


def invites_question(question):
    """A direct hand-off for this reply only. Quoting or declining an invitation is not one."""
    text = question.strip()
    if len(text) > 90 or disowned(text) or _PRIVATE_TOPIC.search(text) or any(c in text for c in '“「『"‘《'):
        return False
    return bool(ask_now(text) or work_invitation(text) or _ASK_INVITE.fullmatch(text) or _TAKE_TURNS_INVITE.fullmatch(text)
                or _ASK_SET.fullmatch(text) or _ASK_AGAIN.fullmatch(text.strip(' 。！!')))


_TAKING_TURNS = re.compile(r'轮流(?:来|讲|说|聊|提?问|猜|答)|一问一答|你问我答|互相提问|猜谜|猜一猜|考考我|问答游戏|采访我|'
                          r'(?:再|继续|接着|然后|顺便|能不能|可以|主动|随便|也|来)(?:反问|追问|问问?)我|'
                          r'你来提问|你也问|你问一个|给我出(?:一|个|题)|(?:让我|我来)选一段')
_NOT_INVITING = re.compile(r'别|不用|不要|不是|不需要|不想|不准|不许|没说|没有|没让|没叫|'
                           r'他(?:们)?说|她(?:们)?说|例如|比如|假如|要是|如果|怎么又|为什么又')
_TELL = re.compile(r'讲一?讲|说一?说|想听你|告诉我|说给我听|讲给我听|介绍一下|这首歌.{0,8}来历|'
                   r'为什么是听我说|我问的?是你|换成你现在自己想说的')
_RETURN = re.compile(
    r'你(?:还|也|更|最|是|自己|有|会|比较){0,3}想(?:听|知道|了解)(?:哪|什么|从哪)|'
    r'你(?:来|先|自己)(?:说说|讲讲|选一段)|(?:等|等到|哪天)你.{0,18}(?:听你|再讲|再说)|'
    r'想听的话.{0,8}(?:再|接着|继续)(?:讲|说)|'
    r'(?:你听(?:着|起来|它|这首歌|的时候)|在你(?:那儿|听来)|对你来说).{0,30}[？?]\s*$')


def _taking_turns(question):
    plain = QUOTED_SPEECH.sub('…', without_titles(active_request(question)))
    if disowned(plain):
        return False
    if invites_question(plain):
        return True
    for part, _ in clauses(plain):
        if _NOT_INVITING.search(part):
            continue
        if _TAKING_TURNS.search(part) or ('问' in part and invites_question(part)):
            return True
    return False


_HER_PICK = re.compile(r'你(?:自己|来|更|最|比较|会|想){0,3}(?:选|挑|决定|想看|喜欢哪)(?!的|过|了)|'
                       r'你(?:自己)?(?:更|比较)喜欢.{1,32}还是')
_HER_VIEW = re.compile(r'你(?:自己)?(?:觉得|怎么看|怎么想|喜欢(?:吃|喝|听|玩|看)?什么|最喜欢|的看法|的想法)')
_OFFER_BACK = re.compile(
    r'(?:那|要不|还是|不如|先听听|我想听听)?你(?:自己|更|比较|来|先|想){0,3}'
    r'(?:(?:选|挑|决定|定|说说|讲讲|呢)(?:一个|一部|一首|吧|呀|嘛|啊)?(?:[，, ]*我(?:来)?放)?|'
    r'(?:呢|选|挑|想看|想听|喜欢|觉得|怎么看|怎么想|看哪|听哪|说说|讲讲)'
    r'[^。！？!?…\n]{0,28}(?:[？?]|哪[个部首种]|什么|怎么样))'
    r'[。！？!?…~～ ]*')
_MY_PICK = re.compile(r'^(?:那|就|我|还是|我想|我更想|我喜欢|我更喜欢|我要){0,3}(?:看|听|选|挑|投)?…(?:[呀啊吧啦了！!，,。 ]|$)')


def floor_reply(question, answer):
    """Distinguish a bare counterquestion from a choice followed by one.

    Only the adjacent exchange can supply this evidence. A recommendation for
    the listener may legitimately need clarification about their taste.
    """
    if not question or not answer or max(len(question), len(answer)) > 240:
        return ''
    plain = QUOTED_SPEECH.sub(' ', without_titles(active_request(question)))
    pick = _HER_PICK.search(plain)
    if (another_speaker(question) or requests_verbatim(plain) or assigned_pair(plain)
            or re.search(r'帮我|替我|给我推荐|适合我|我适合|猜我|按我的|翻译|假如|如果你|不(?:用|要)你|别让|没让', plain)):
        return ''
    # A response in quoted speech or a work title cannot itself be a handoff.
    reply = QUOTED_SPEECH.sub('…', without_titles(answer)).strip()
    if pick and titles(question) & titles(answer) and _MY_PICK.match(reply):
        tail = re.split('[，,。！!\n]', reply)[-1].strip()
        return 'chosen' if _OFFER_BACK.fullmatch(tail) else ''
    story = story_handoff(question, answer)
    if _OFFER_BACK.fullmatch(reply) and (story or (pick or _HER_VIEW.search(plain)) and not _taking_turns(question)):
        return 'pick' if pick else 'question'
    return 'story' if story else ''


def story_handoff(question, answer):
    """A request for her story is different from an invitation to interview the listener."""
    plain = QUOTED_SPEECH.sub('', without_titles(active_request(question)))
    if re.search(r'(?:我想|我要|我来|我先|让我|想跟你|想和你|想给你)(?:给你|跟你|和你|来)?(?:说一?说|讲一?讲|讲给你听)', plain):
        return False
    if not (_TELL.search(plain) or mistaken_listener(plain)) or _taking_turns(question):
        return False
    reply = QUOTED_SPEECH.sub('', without_titles(answer))
    return bool(_RETURN.search(reply))


def consecutive_questions(history, question):
    """A brief change of pace after two questions, not a new personal preference."""
    if (len(history) < 5 or _taking_turns(question) or requests_verbatim(question)
            or length_request(question) in ('whole', 'detail')):
        return False
    for index in (-5, -3):
        before, answer = history[index], history[index + 1]
        if (before.get('role') != 'user' or answer.get('role') != 'assistant'
                or answer.get('web_search') or answer.get('local_reference')):
            return False
        text = answer.get('content', '').strip()
        if not text.endswith(('？', '?')) or _taking_turns(before.get('content', '')):
            return False
    return True


def for_this_turn(applied, question, *, subject=None, previous=()):
    active = {key for key, (_, enabled) in applied.items() if enabled}
    requests = {split_key(key)[1]: value for key, value in feedback(question)}
    # A specific invitation supersedes a habit only for this reply.
    if 'brief' not in requests:
        delivery = length_request(question)
        if delivery == 'brief':
            active.add('brief')
        elif delivery:
            active.discard('brief')
    several = requests_question_list(question)
    if not requests.get('no_questions') and (invites_question(question) or several):
        active.discard('no_questions')
    if 'no_questions' in active or several:
        active.discard('one_question')
    if several and length_request(question) != 'brief':
        active.discard('brief')
    if 'no_assumptions' in active and not requests.get('no_assumptions') and invites_guess(question):
        active.discard('no_assumptions')
    if 'present' in active and not requests.get('present') and invited_history(subject or question, previous):
        active.discard('present')
    return active


def current_habits(preferences, question, previous=(), *, scopes=None):
    if ('no_credits' in preferences and '《' not in question
            and not {'music', 'film', 'story'}.intersection(scopes if scopes is not None else voice_scopes(question, previous))
            and not re.search(r'作品|这部剧|动画|专辑|演出|歌手|署名|制作资料', question)):
        preferences = set(preferences) - {'no_credits'}
    plain = QUOTED_SPEECH.sub('', without_titles(question))
    if question and not any(w in plain for w in ('你呢', '你自己', '你觉得', '你怎么看', '你认为', '你想', '选',
                                                  '挑', '有什么想法', '不同意', '同意吗', '顺着我', '附和', '你的看法')):
        preferences = set(preferences) - {'own_opinion'}
    return preferences


def voice_hint(preferences, *, refined=()):
    return ''.join(_REFINED[name] if name in refined else line
                   for name, line in _HINTS.items() if name in preferences)


def describe_turn(applied, active, reinforced, *, expand=True):
    """Use the same resolved choices for the prompt and the local reference view."""
    keys = {name: applied.get(name, (name, True))[0] for name in active}
    stronger = {name for name, key in keys.items() if key in reinforced}
    hint = voice_hint(active, refined=stronger)
    used = []
    for name in HABIT_NAMES:
        key, enabled = applied.get(name, (name, False))
        if name in active:
            used.append((habit_label(key) if enabled else '仅本轮 · ' + _SCOPED_NAMES[name])
                        + ('（加强）' if name in stronger else ''))
        elif not enabled and '/' in key:
            if name == 'brief' and expand:
                hint += '聊到这个话题，他愿意多听几句。有想法就顺着多讲一点，别硬压成一句。'
            if name != 'brief' or expand:
                used.append(habit_label(key, False))
    return hint, tuple(used)
