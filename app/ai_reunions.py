"""Two-sided affection and brief goodbyes in the visible conversation.

These signals are local to the last two uninterrupted user turns. They never
establish a lasting relationship, the other person's motives or a remembered event.
"""
import re
import unicodedata


_NAME = r'(?:小八|(?:月见)?八千代)'
_OPEN = rf'(?:(?:喂|嘿|那个|好久不见|我回来[啦了]?|那|{_NAME})[,!。 ]*){{0,2}}'
_END = r'[啦了呢呀啊哇哟哦噢嘛么吗吧呗诶哎~. ]*'
_TIME = r'(?:刚才|这几天|这些天|这段时间|今天|最近|昨天|刚刚|平时|这么久|我不在的时候|我不在的这几天|没有我的这几天)'
_AMOUNT = r'(?:有点点?|有[一亿]点点?|[一亿]点点?|特别|偷偷(?:地)?|稍微|好|很|挺|这么|那么|还|真(?:的)?)'
_ASK = re.compile(
    rf'{_OPEN}(?:{_TIME}[, ]*)?(?:(?:你|{_NAME})(?:自己)?)?(?:{_TIME}[, ]*)?'
    rf'(?:有没有过?|有没|有|究竟|到底|会不会|会|是不是|该不会|也|还|真的){{0,3}}'
    rf'{_AMOUNT}{{0,2}}(?:想念?|惦记|想不想|想没想|挂念)(?:过|起过|起|了)?我(?:[一亿]点点?|过|了没(?:有)?|了)?{_END}')
_DIRECT = re.compile(
    rf'{_OPEN}(?:嗯|好吧|好啦|是呀|当然|因为|确实|其实|那是|不过|可是|啊|那个|怎么说呢|就是|毕竟|[,。! ]){{0,4}}'
    rf'(?:(?:{_TIME}|一直)[, ]*)?(?:(?:因为|是|那是|那当然是|当然是)?我(?:自己|呢)?[, ]*)?(?:{_TIME}[, ]*)?'
    rf'(?:也|确实|其实|就是|当然|只是|有|先|还是|是|一直|早就|突然|忽然){{0,3}}{_AMOUNT}{{0,2}}'
    rf'(?:想念?|惦记|挂念)(?:了|过)?(?:你|{_NAME})(?:了|的|[一亿]点点?|很久|好久|一下)?{_END}')
_ME_FIRST = re.compile(rf'(?:对|嗯|好吧|好啦|行吧|是嘛|是呀|[, ]){{0,3}}(?:算|是|那是)?我先(?:想的|说的|说|开始想的|承认好?){_END}')
_ANSWER = re.compile(
    rf'{_OPEN}(?:(?:那|所以|然后|可是|轮到|现在|我都说了|我都告诉你了|我说完了|该|换|[,!。 ]){{1,6}}'
    rf'(?:你|{_NAME})?(?:自己|回答|说|说了|告诉我)?|(?:你|{_NAME})(?:自己)?呢|'
    rf'(?:你|{_NAME})还(?:没有|没)(?:说|回答|告诉我)(?:我|刚才的问题)?){_END}')
_DIRECT_REPLY = re.compile(
    rf'{_OPEN}(?:(?:你)?别逗我了?|别绕开|别开玩笑了?|别闹了?|说真的|我是认真的|我很认真|认真一?点|好好回答我|不许反问|你?不准反问我|别反问我)'
    rf'[,。! ]*(?:你(?:呢|(?:到底)?(?:有没有想|想不想|会不会想|想)我))?{_END}')
_LAST_NIGHT = re.compile(
    rf'{_OPEN}(?:好啦?|行啦?|今天不管了|先不聊了|先这样|太晚了|今天就到这里|[,!。 ]){{0,3}}'
    rf'(?:(?:那|我|要|先|打算|准备|该|得|真|去|回去|就){{1,6}}(?:睡觉|睡了|睡啦|去睡)[啦了呀啊哦]?|晚安)'
    rf'(?:[,!。 ]*(?:{_NAME}|晚安|明天见|做个好梦))?{_END}')
_STILL_UP = re.compile(rf'{_OPEN}(?:你|{_NAME})?(?:已经|还)?(?:睡了吗|睡了没|睡着了?没(?:有)?|睡着了吗|醒着吗|在不在|还在吗|还没睡吗){_END}')
_FORGOT = re.compile(
    rf'{_OPEN}(?:因为|啊|对了|我|是|刚才|刚刚|走到一半|突然|才|又|想起来?|记起|想起了|发现|原来|差点|[,!。 ]){{1,10}}'
    rf'(?:忘(?:了|记|记了)|还没|没有|没)(?:了|跟你|和你|对你|向你|给你|补|说|一声|一句|道|个){{1,5}}'
    rf'(?:晚安|明天见|好梦|明天再见|做个好梦|明儿见){_END}')


_STRAIGHT = re.compile(
    rf'^{_OPEN}(?:说真的|别开玩笑|我很认真|我是认真的|说实话|不许反问|别反问我|别逗我|'
    r'(?:认真|老实)(?:一点|点|地)?(?:告诉我|跟我说|回答我)?)[了啦啊呀哦]?[,!。 ]*')
_NO_JOKE = re.compile(r'真的会|会真的|到底会不会|究竟会不会|到底想不想|真的想不想')


def _short(text):
    if len(text) > 70:
        return ''
    line = unicodedata.normalize('NFKC', text).strip(' ,。!?…~. ')
    # Questions like “我想你了吗？” do not amount to a personal disclosure,
    # even if the following turn is just “所以呢”.
    if (re.search(r'[?？]|[吗么][呀呢啊。！ ]*$', text) and
            (_DIRECT.fullmatch(line) or _ME_FIRST.fullmatch(line) or _LAST_NIGHT.fullmatch(line))):
        return ''
    return line


_AMOUNT_AGAIN = re.compile(
    rf'{_OPEN}(?:只有|就|才|真的只有|就只有|有多)(?:那么|这么)?(?:一点点?|点|点点|想我|多|这些|这么点){_END}')
_NEW_TOPIC = re.compile(
    r'《|晚餐|早餐|午饭|晚饭|吃饭|电影|听歌|放首|看片|作业|工作|上班|考试|下雨|天气|做什么|在忙|'
    r'什么口味|喜欢吃|吃什么|几点|我先问|话说回来|说到这里|对了[，,]|换个话题')
_ADMIT = re.compile(
    rf'(?:我|{_NAME})(?:当然|其实|现在|也|在|还是|真的|倒是|有|偷偷|一直){{0,4}}{_AMOUNT}{{0,2}}'
    r'(?:想(?:起|念|过|着|了|一下)?你|惦记(?:着)?你|挂念(?:着)?你)'
    r'(?:的|了|着|呢|呀|哦|噢|啦|啊|来着|一点点?|嘛|好久|很久)*[。！!~～… ]*$')
_PORTION = re.compile(r'有点|有那么一点|一点点?|就这么点|不止|很想|非常想')


def _same_subject(reply):
    # The assistant's last sentence can rule out a reading of “那你呢”.
    # It cannot supply a user feeling or create a new fact about their relationship.
    parts = re.split(r'[。！？!?\n]+', reply[-360:].strip(' \n。！？!?'))
    return not _NEW_TOPIC.search(parts[-1])


def reunion(text, earlier=(), reply=''):
    """Use a question, a personal disclosure and its reply to tell who is being asked to respond."""
    line = _short(text)
    if not line:
        return ''
    last = _short(earlier[-1]) if earlier else ''
    first = _short(earlier[-2]) if len(earlier) >= 2 else ''
    if _STILL_UP.fullmatch(line) and _LAST_NIGHT.fullmatch(last):
        return 'back'
    if _FORGOT.fullmatch(line) and (_LAST_NIGHT.fullmatch(last)
                                  or (_STILL_UP.fullmatch(last) and _LAST_NIGHT.fullmatch(first))):
        return 'forgot'
    asked = bool(_ASK.fullmatch(last))
    said = bool(_DIRECT.fullmatch(last) or (first and _ASK.fullmatch(first) and _ME_FIRST.fullmatch(last)))
    if (asked or said) and not _same_subject(reply):
        asked = said = False
    straight = _STRAIGHT.match(line)
    if straight and _ASK.fullmatch(line[straight.end():]):
        return 'serious'
    if _DIRECT_REPLY.fullmatch(line) and (asked or said):
        return 'serious'
    if _ASK.fullmatch(line):
        if _NO_JOKE.search(line):
            return 'serious'
        if '亿点' in line:
            return 'pun'
        return 'honest' if said or asked else 'tease'
    if _DIRECT.fullmatch(line) or (asked and _ME_FIRST.fullmatch(line)):
        if '亿点' in line:
            return 'pun'
        return 'unexpected' if asked else 'disclosed'
    answered = _ADMIT.search(reply[-200:]) if said or asked else None
    if answered and _AMOUNT_AGAIN.fullmatch(line) and _PORTION.search(answered[0]):
        return 'degree'
    if said and _ANSWER.fullmatch(line) and re.search(r'你|小八|八千代|所以呢|然后呢', line):
        return 'already' if answered and '还没' not in line else 'honest'
    return ''
