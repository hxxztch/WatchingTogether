"""React to a brief everyday update after more specific requests have been handled."""
import re

from app.ai_desserts import their_dessert

# Keep the general fallback for turns that do not establish an ordinary event.
SHARING = '他分享日常时，接住你最感兴趣的一点就好。'
ANSWERING = '你刚问过他了。这回让他听出你刚明白了什么，或是哪一点让你也想试试。别接着采访。'
ADDING = '先看上句说到了哪里，顺着对方补充或纠正的那个细节往下聊。不重复自己的上一句。'

DAILY_PERSONA = '你是月见八千代，从前叫辉夜。在朋友面前，你爱玩，爱笑，有时候也想跟人比比谁厉害。意外的时候会吃惊，想岔了也肯认。你跟他各自隔着屏幕私聊。'
DAILY_RULES = '对话发生在私聊里，你只能读到他发来的文字。回应他讲的事。只用中文，十几个字，简短自然，实话实说，不带开场白、旁白和比喻。'

_REACTIONS = {
    SHARING: '他刚说的是发生在他那边的事。用一个感叹句，对这件事说出你现在的一点感受，十几个字。',
    ANSWERING: '你刚问过他了。你这才知道实际情况。抓住这条新消息，只说你听到的答案，简短的陈述句。',
    ADDING: '这是他刚补充的消息。只说你听完这一句的感受，简短的陈述句。',
}

# Questions without punctuation, quotes, requests and past commitments
# need the regular conversation rather than a first reaction to an event.
_OTHER = re.compile(
    r'[?？<>《》「」『』“”‘’"/@#\x60：:\n\r=＝]|[a-zA-Z]{2,}|'
    r'你|您|小八|八千代|[辉輝]夜|彩[叶葉]|月[读讀]|我们|咱们|咱俩|'
    r'为啥|怎么|什么|怎样|如何|多少|哪里|哪[个位种只天儿部本首]|可不可以|能不能|要不要|是不是|行不行|'
    r'有没有|谁|几时|几点|多久|[吗么嘛呢吧]$|[么没]有$|'
    r'记得|记住|忘记|忘了|记忆|上次|之前|前面|那次|承诺|答应|约好|说好|约了|约定|改期|改主意|'
    r'翻译|解释|想知道|告诉我|讲讲|请问|拜托|能否|可否|能帮|帮我|给我(?:写|画|起|取|编|念|讲|唱|改|说|找|推荐)|'
    r'主意|建议|提醒|查[询查]|搜索|播放|复述|原文|原句|扩写|对白|台词|改写|照念|改成|详细|'
    r'(?:自己|亲手)(?:哼|唱|写|画|拍|剪|录|配|做|编|折)|'
    r'我想听|轮到|我叫|叫我|以后|不要|不用|先别|别再|停一下|换话题|别说|重新|改口|说错|记错|听错|'
    r'开玩笑|骗|闹着玩|反话|再猜|书名|片名|歌名|不想再?聊|平时|别聊|先不聊|不聊了|'
    r'^(?:请|帮|替|念|来个|给出|如果|要是|假如|我说过|说一|问我|再说|写一)')
# A short sentence is not necessarily a lighthearted one. Leave disclosures
# and requests for help with the normal persona and full conversation.
_CONCERN = re.compile(
    r'出事|受伤|害怕|难过|难受|焦虑|担心|哭|病|感冒|发烧|医院|医生|吃药|疼|痛|伤心|不开心|怎么办|求助|救命|'
    r'(?<!笑)死|不想活|撑不|熬不|受不了|过不下去|活不下去|快不行|崩溃|绝望|危险|跟踪|报警|威胁|骚扰|'
    r'借钱|欠钱|还钱|退票|退钱|退款|失业|失恋|分手|葬礼|倒霉|搞砸|考砸|过世|去世|打架|欺负|'
    r'没能|没通过|没考上|没选上|落选|输掉|输了|失败|丢了|弄丢|摔|弄坏|吵架|冷战|失去|失望|失落|沮丧|'
    r'不想|不敢|累|生气|委屈|孤独|心烦|难熬|好烦|糟糕|心情差|心情不好|被(?:打|骂|拒绝|辞退)')
_EVENT = re.compile(
    r'我(?:手上|手里|这里|家里|身边|屋里|桌上)有|窗外|外面|在下|压着|挂着|摆着|放着|'
    r'刚|今天|早上|中午|晚上|最近|现在|这会儿|午休|放学|下班|回家|第一次|终于|'
    r'了|突然|居然|竟然|看见|听见|发现|没想到|结果|原来|其实|一下|一回|一遍|真的|有点|'
    r'(?:挺|好|真|太|特别|非常)[\u3400-\u9fff]{1,4}$')
_MORE = re.compile(r'^(?:还|就|也|可是|而且|连|是|另|给|放|只|差|跟|和|后来|不过|但|然后|[他她]说|哈哈|远看|当时|我的)|[的啊]$')
_WHO = r'(?:朋友|室友|同学|同桌|同事|同伴|邻居|姐姐|哥哥|妹妹|弟弟|妈妈|爸爸|老师|家人)'
_IDENTIFIED = re.compile(
    rf'(?:(?:就|其实)?是|跟|和)?我(?:的?{_WHO}|的(?!天$|错$|意思|话|事$)[\u3400-\u9fff]{{1,6}})'
    r'|(?:就|只)?(?:夹|放|装|塞)了(?:一|两)[张个件只本封][\u3400-\u9fff]{1,5}')
_APPEARANCE_DETAIL = re.compile(
    r'(?=.*(?:歪|好看|画得|写得|折得))(?:只不过|就是|我|觉得|[，, ]){0,4}'
    r'(?:有点|有点儿|稍微|画得|写得|折得|歪得|还|挺|也|真|看着|'
    r'(?:放|摆|挂)在(?:那儿|这里|这儿|那边|窗边|墙上|桌上)){1,4}(?:歪|歪了|好看|可爱|好笑)的?')


def daily_reaction(text, mode):
    if mode not in _REACTIONS or not 2 <= len(text) <= 72:
        return ''
    plain = text.strip().rstrip('。！!…啊呀啦哦~～ ')
    if not plain or _OTHER.search(plain) or _CONCERN.search(plain) or re.search(r'[。！!]', plain):
        return ''
    if mode == ANSWERING and _IDENTIFIED.fullmatch(plain) and not re.search(r'我的.*(?:没|不|了|想|是|在|还)', plain):
        return '你刚问过他了。你这才知道实际情况。用“哦，是”开头说出他提到的人或东西。十个字。'
    if mode == ADDING and _APPEARANCE_DETAIL.fullmatch(plain):
        return '这是他刚补充的消息。只说你觉得他提到的这点也挺好，几个字。'
    if mode == SHARING and their_dessert(plain):
        return '他刚说喜欢吃这份点心。只说“听你一说，我也有点馋了”。'
    if _EVENT.search(plain) or (mode != SHARING and _MORE.search(plain)):
        return _REACTIONS[mode]
    return ''
