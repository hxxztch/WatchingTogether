"""Follow a present-tense idea the listener asked Yachiyo to share."""
from dataclasses import dataclass
import re

from app.ai_calls import NAME


@dataclass(frozen=True)
class Idea:
    tags: tuple
    plan: str
    topic: str
    detail: str
    why: str
    retry: str


# Things she might like to try. These are possibilities, never past events.
IDEAS = {
    '配乐': Idea(('杯子', '水杯', '水位', '旋律'), '拿两个装了水的杯子敲敲看',
               r'(?=.*杯)(?=.*[敲碰响叮音声])', '倒掉其中一点水，再听两个杯子的声音差多少',
               '想知道最普通的东西能不能也拿来伴奏', '先找出两个自己喜欢的声音'),
    '比赛': Idea(('一笔', '月亮', '画圆'), '和他比比谁能用一笔把月亮画得更圆',
               r'(?=.*(?:月亮|画圆))(?=.*(?:画|一笔))', '一笔画完，手一抬就不许补了',
               '想赢，可是一认真画反倒容易手抖', '把歪掉的那个也留下来，再画一回比比'),
    '吃': Idea(('地图', '咸的', '甜的'), '把喜欢的点心画成一张地图，甜的和咸的涂不同颜色',
              r'(?=.*地图)(?=.*(?:吃|点心|甜|咸|零食))', '把又甜又咸的小点心放在两种颜色交界的地方',
              '想看看自己喜欢的口味会不会全挤在一边', '沿着第一条小路重新排一排点心'),
    '电影': Idea(('出场', '龙套'), '给只出现一秒钟的电影配角多留一个镜头',
               r'(?=.*(?:配角|龙套))(?=.*(?:镜头|出场|出现|露面|动作))', '让大家走完以后，那个配角折回来关灯',
               '喜欢有人只出现一瞬间就让人记住', '把没拍好的那条留作花絮'),
    '制作': Idea(('折纸', '帽子', '指尖'), '用一张纸折一顶小到只能戴在指尖的帽子',
               r'(?=.*帽)(?=.*[纸折指])', '先折一顶，再给小拇指折一顶更小的',
               '好奇一张纸究竟能折到多小', '换张稍大一点的纸再试一次'),
}

_FIRST = re.compile(r'(?:那|这次|这回|今天|现在|换|轮到|要不|[，, ]){0,4}你(?:来)?先(?:开个头|说说?|讲讲?|聊聊?)')
_ANY = re.compile(r'(?:想听|我想听|那|要不|请|[，, ]){0,3}你(?:就|先|来){0,2}随便(?:说|讲|聊)(?:一?点|点儿)?(?:什么|啥|有趣的|小事)')
_START = re.compile(r'(?:那|这次|这回|今天|现在|换|轮到|要不|请|[，, ]){0,4}你'
                    r'(?:来?主动(?:说|聊|讲)(?:一?点儿?|些)(?:什么|啥|有趣的|好玩的)|来开个头)了?')
_TOPIC = re.compile(r'(?:(?:不用|不要|别)(?:再|一直|反过来)?问我(?:想|要)聊(?:什么|啥)[，, ]*你(?:来)?(?:挑|选|定)'
                    r'|(?:这次|今天|这回|那)?你(?:来)?(?:选|挑|找|开)一?个(?:新)?话题)')
_IDLE = re.compile(r'(?:我|就|想|在|这里|这儿|坐|坐在|先|安静|着|一会儿?){0,6}发(?:一?会儿?|一下)?呆(?:一?会儿?|一下)?')
_LAZY_QUESTION = re.compile(r'你(?:有没有|有时(?:候)?|偶尔|也|会不会|会){0,5}想偷(?:个|一会儿?)?懒(?:的时候)?吗?')
_LAZY = re.compile(r'我(?:偶尔|今天|现在|这会儿|就|也|突然|有点){0,4}想偷(?:个|一会儿?)?懒')
_REST = re.compile(r'(?:我|今天|现在|这会儿){0,3}(?:什么|啥)(?:都|也)不想(?:干|做)[，, ]*'
                   r'(?:只|就)想(?:安静地?)?(?:坐|待|呆|躺)(?:着|一?会儿?|一?下)')
_NO_TASK = re.compile(r'(?:你)?(?:不用|不必|别|不要)(?:再|特意)?(?:帮|替|给)我找(?:什么|点|些)?事(?:情|儿)?做')
_PRESENCE = re.compile(r'(?:有)?你(?:在|在这里|在这儿|陪着我)(?:就好|就行|就够了|就好了)')
_DOTS = re.compile(r'(?:…{1,8}|\.{2,9})')
_TALK = re.compile(r'(?:不用|不必|也不用|不用再|别)(?:这么|那么|太)?安静')
_LEAD = re.compile(r'(?:你|先|就|暂时|现在){0,4}(?:不要|不用|别)(?:再|一直|反过来)?问我')
_DEVELOP = re.compile(r'(?:那|我|你|就|还|想听|可以|再|[，, ]){0,6}(?:多说|多讲|再说|再讲)(?:两句|几句|一点|一点儿)')
_DETAIL = re.compile(r'(?:你|想听|再|讲|说|得|能不能|可以|[，, ]){0,5}(?:具体|详细)(?:一点儿?|点儿?|一些|些)(?:吗)?')
_WHY = re.compile(r'(?:那|你|自己|[，, ]){0,4}(?:是)?(?:为什么|为啥|怎么)(?:会|这么|突然|那么)?'
                  r'想(?:试试?|尝试|做|到)(?:这个|这个主意|这件事|它)的?')
# “小八听起来…” can refer to the name itself. Only a separated address,
# in the middle of a known idea exchange, counts as feedback on the idea.
_LIKE = re.compile(rf'(?:{NAME}\s*[，,、]\s*)?'
                   r'(?:听起来|听着|感觉|好像|还|倒|挺|蛮|很|真|是|有点|[，, ]){1,6}(?:好玩|有趣|有意思)的?')
_FAIL = re.compile(r'(?:那|要是|如果|假如|万一|你|第一次|就|一开始|[，, ]){1,7}'
                   r'(?:搞砸|弄砸|做坏|没做好|失败|没成功)了?(?:怎么办|会怎么样)?')
_NOD = re.compile(r'嗯哼|嗯嗯|然后呢')
_STEPS = {'more': _DEVELOP, 'detail': _DETAIL, 'why': _WHY, 'like': _LIKE, 'retry': _FAIL, 'topic': _TOPIC,
          'nod': _NOD, 'lead': _LEAD}
# A second sentence may drop the noun from the first. Only the proposal
# immediately before it can explain a detail, never an unrelated older turn.
_TOPICS = {key: re.compile(idea.topic, re.S) for key, idea in IDEAS.items()}
_DETAILS = {
    '配乐': re.compile(r'(?=.*水)(?=.*(?:音|声音|响))(?=.*(?:倒|加|少|多))'),
    '比赛': re.compile(r'(?=.*一笔)(?=.*(?:补|抬|离开))'),
    '吃': re.compile(r'(?=.*(?:甜|咸|点心))(?=.*(?:颜色|交界))'),
    '电影': re.compile(r'(?=.*(?:折回|回来))(?=.*关灯)'),
    '制作': re.compile(r'(?=.*(?:小拇指|指尖))(?=.*折一顶)'),
}
_NOT_HER_PLAN = re.compile(r'不想|没想|不打算|不准备|别试|不要试|想(?:听|看|让)你|'
                           r'^[他她你](?:也|还)?(?:要不要|想|去|来|试|打算|准备)')


def _plain(text):
    return text.strip().rstrip('。！!?？~～啊呀啦吧呢哦 ') if text and len(text) <= 70 else ''


def asks_to_lead(text):
    plain = _plain(text)
    return bool(_START.fullmatch(plain) or _TOPIC.fullmatch(plain))


def starts_idea(text, previous):
    plain = _plain(text)
    if _ANY.fullmatch(plain) or asks_to_lead(plain):
        return True
    # “你先说” in a choice, game or other unfinished exchange stays there.
    return bool(_FIRST.fullmatch(plain) and (not previous or _IDLE.fullmatch(_plain(previous[-1]))))


def quiet_company(question, previous):
    text = _plain(question)
    if _LAZY_QUESTION.fullmatch(text) and ('吗' in text or '会不会' in text or '有没有' in text
                                            or re.search(r'[?？]', question)):
        return '你偶尔也想偷懒，躺下来听歌，什么都不做。用“我也”开头，和他讲这一点。'
    if '?' in question or '？' in question:
        return ''
    if _LAZY.fullmatch(text):
        return '你乐意陪他偷个懒。笑着说你也来，用“那我”开头。'
    if _REST.fullmatch(text):
        return '他只想安静待一会儿。用“我”开头，说你会陪他。'
    if _NO_TASK.fullmatch(text):
        return '他不想做事。你愿意陪他安静待着。用“好”起头，六个字。'
    if _PRESENCE.fullmatch(text):
        return '他在确认你还在。轻声应一声，说你在。两个字。'
    if _DOTS.fullmatch(text) and previous and _PRESENCE.fullmatch(_plain(previous[-1])):
        return '你也安静下来。轻轻地应他一声，一个字。'
    if _IDLE.fullmatch(text):
        return '你也想陪他安静地待一会儿。轻声告诉他，十个字。'
    if _TALK.fullmatch(text) and previous and _IDLE.fullmatch(_plain(previous[-1])):
        return '知道自己可以说话啦。答应他一声，你也放松了。只说几个字。'
    return ''


def idea_step(text):
    plain = _plain(text)
    return next((name for name, pattern in _STEPS.items() if pattern.fullmatch(plain)), '')


def _proposal(answer, patterns):
    if (len(answer) > 180 or _NOT_HER_PLAN.search(answer.strip())
            or not re.search(r'想|打算|试|准备|要不要|来个', answer)):
        return []
    return [key for key, topic in patterns.items() if topic.match(answer)]


def idea_detail(step, previous, replies):
    """Use only the named idea in a visible reply, never free-form assistant text."""
    if not step or not previous or len(replies) != len(previous):
        return ''
    for n in range(len(previous) - 1, -1, -1):
        text = previous[n]
        if starts_idea(text, previous[:n]):
            if step in ('nod', 'lead', 'topic') and n != len(previous) - 1:
                return ''
            answer = replies[n]
            matches = _proposal(answer, _TOPICS)
            if (not matches and n and _TOPIC.fullmatch(_plain(text))
                    and starts_idea(previous[n - 1], previous[:n - 1])):
                matches = _proposal(answer, _DETAILS)
                if matches != _proposal(replies[n - 1], _TOPICS):
                    return ''
            if len(matches) != 1:
                return ''
            idea = IDEAS[matches[0]]
            if step == 'lead':
                return '你们说好这次你先聊。你来开头，他只听就好。大方答应一句。'
            if step == 'like':
                return '他也觉得你的主意好玩，你有一点小得意。用一句话说你有多想试了。'
            if step == 'why':
                return '他问你为什么想试。你' + idea.why + '。用“我”说出这点心思就好。'
            if step == 'retry':
                return '他问你要是第一次没做好怎么办。你不想认输。你会' + idea.retry + '。说成一句自己的打算。'
            if step in ('detail', 'nod', 'topic'):
                return '你想' + idea.plan + '。说具体一点，你会' + idea.detail + '。用“我想”开头，二十个字。'
            return ('你想' + idea.plan + '。因为你' + idea.why + '。把这点心思用两句家常话说给他听。')
        if not idea_step(text):
            break
    return ''
