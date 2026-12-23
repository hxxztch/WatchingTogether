"""Recognize how a listener is addressing Yachiyo in this exchange."""
import re

# A question about her preferred form of address is personal. A request to
# explain her identity or call the listener by a name stays on the usual path.
_KAGUYA = r'[“「‘"]?[辉輝]夜姬?[”」’"]?'
_EITHER_NAME = r'(?:月见)?八千代[, ]*(?:还是|或者)(?:叫你|喊你)?'
_ADDRESS_CHOICE = re.compile(
    r'(?:叫|喊|称呼)(?:你|小八|八千代)(?:一声|作|为|一回|一次)?(?:' + _EITHER_NAME + r')?' + _KAGUYA +
    r'(?:[, ]*(?:还是|或者)(?:叫你|喊你)?(?:月见)?八千代)?|用' + _KAGUYA + r'(?:这个名字)?(?:叫|喊|称呼)你')
_BEFORE_NAME = re.compile(
    r'小八|(?:月见)?八千代|如果|要是|假如|请问|换成|现在的?|以后|继续|仍然|还是|能不能|可不可以|可以|介意|一直|这么|'
    r'应该|该|直接|更想|更喜欢|希望|喜欢|愿意|偶尔|像彩[叶葉](?:那样|那樣|一样|一樣)|[那还再想我你能让会也就, ]')
_AFTER_NAME = re.compile(
    r'的话|愿不愿意|愿意|可以|好不好|行不行|介意|答应我?|应我|应一声|应声|理我|回头|回应|回我|喜欢|一次|一下|怎么样|'
    r'[, 你还会能想愿就也不呀吧嘛吗呢么了啊噢好行应]')
_AFTER_ADDRESS = re.compile(r'(?:哎呀|咦|呀|诶|你|小八|[, ]|怎么|突然|今天|忽然|一下子|这次|还|真|也|太|就|这么|那么|好|很|倒是|会){0,10}'
                            r'(?:乖|听话|好说话)(?:了|呀|啊|呢|嘛|啦|噢|哦|诶|吧|[, ]|哈哈)*')


def _asks_name(line):
    if re.fullmatch(r'(?:小八|八千代)?[, ]*你(?:现在|以后|还|更)?(?:喜欢|希望|想|愿意|介意)被(?:叫|称|喊)(?:作|做|为)?'
                    + _KAGUYA + r'[吗么啊呀呢 ]*', line):
        return True
    match = _ADDRESS_CHOICE.search(line)
    return bool(match and not _BEFORE_NAME.sub('', line[:match.start()])
                and not _AFTER_NAME.sub('', line[match.end():]))

# Only alternative names in a first-person conversation about addressing her.
# Two character names by themselves can concern the plot, a song or a poll.
_NOW = r'[“「‘"]?(?:(?:月[见見])?八千代|小八)[”」’"]?'
_CALL = r'(?:(?:称呼|叫|喊)你?)?'
_LINK = r'(?:好|呢)?(?:还是|或是|或者|和|跟|与|或|、)' + _CALL
_PAIR = re.compile(_KAGUYA + _LINK + _NOW + '|' + _NOW + _LINK + _KAGUYA)
_WHICH = re.compile(
    r'(?:(?:月见)?八千代|小八)?(?:现在的)?(?:那|是)?(?:你(?:自己)?(?:现在)?(?:会)?(?:更)?'
    r'(?:想听|喜欢|想|希望|觉得|愿意|喜欢听|想让|希望让)?)?(?:让我|让大家|我)?(?:平时|以后|现在)?'
    r'(?:应该|应当|该|要|可以|能|能不能)?(?:怎么|怎样|如何)?(?:称呼|叫|喊)(?:你|小八|八千代)?'
    r'(?:才|比较|更)?(?:好|合适|好听|好呢|哪个|哪一个|什么|哪个名字|哪一个名字)?(?:好|呢|呀|啊|是|吗|吧)*')
_TO_HER = re.compile(r'(?:称呼|叫|喊)(?:你|哪一?个)|你(?:现在)?(?:更)?(?:想听|喜欢听)(?:我|别人|大家)(?:叫|喊)')
# Removing the two names brings the object 你 and the next subject 你 together.
_ASK_AFTER = re.compile(r'我?(?:叫|喊|称呼)你你(?:现在)?(?:更)?(?:想听|喜欢)(?:哪一?个)(?:名字)?[呢呀啊]*')
_NAME_PREFERENCE = re.compile(
    r'(?:(?:这)?两个名字)?(?:小八|八千代)?你(?:自己)?(?:现在)?(?:更)?(?:偏爱|喜欢|想听|喜欢听)'
    r'(?:哪一?个名字|哪一?种叫法)(?:呢|呀|啊|是)*')
_HEAR = re.compile(
    r'(?:小八|八千代)?(?:如果|要是|假如|当)?(?:你)?(?:听到|听见)?(?:我|有人|别人|大家)(?:在)?'
    r'(?:叫|喊|喊了|叫了|称呼)(?:你)?(?:一声)?' + _KAGUYA + r'(?:的时候|的话|呢)?你?(?:现在)?(?:还|也|还是)?(?:会不会|会|愿意|肯)'
    r'(?:回头|转头|回过头|转身|应一声|应声|应|答应|回应|理他|理我)(?:一下|吗|呀|呢|啊)*')
_OLD = re.compile(r'(?:那|那我就叫一声|那我喊啦|听好了)?[,. ]*[辉輝]夜姬?[呀啊哟~. ]*')
_ACCEPT = re.compile(
    r'(?:好啦|好吧|好呀|好|知道啦|知道了|嗯嗯|嗯|那好|明白了|不逗你了|这次|那|我懂了){0,3}'
    r'(?:我?(?:以后|平时)?(?:还是|就|会|还)?(?:叫|喊|称呼)你?)?' + _NOW + r'[呀啊哟噢哦呢吧啦~.]*')
_LASTING = re.compile(r'(?:你(?:这|刚才)?(?:不就|不是|都|已经|明明)?答应(?:我)?了[吗呀嘛吧]?|'
                      r'(?:可|那|我|以后|就|是不是|可以|也|要|想|能|都|一直|每天){1,9}(?:这么|这样|用这个名字)(?:喊|叫)(?:你)?[好吗吧啦噢了呢呀嘛]*)')
_WHY = re.compile(r'(?:那|你|是|能问问){0,3}(?:为什么|为啥|怎么会)(?:呢|啊|呀|吗|这么|喜欢|更喜欢|舍不得|这个名字)*')
_AGAIN = re.compile(r'(?:那|小八|我|能|可以|能不能|可不可以|还|就){0,5}再(?:喊|叫)(?:你)?(?:一声|一回|一次)'
                    r'(?:' + _KAGUYA + r')?(?:可不可以|好不好|好吗|行吗|吗|呢|嘛|吧|呀)*')
_NOTICED = re.compile(r'(?:咦|诶|原来|果然|小八|我就知道|我还以为你不会|你|竟然|居然|刚刚|刚才|真|真的|还|还是|也|会){1,8}'
                      r'(?:回过?头|应我|应了|应|答应我|回应我|理我|转过?身)(?:来|了|啊|呀|诶|哦|呢|啦|嘛|吗)*')
_REFUSED = re.compile(r'(?:先)?(?:不要|别|不许|不能|不可以|不愿意|不想|不喜欢|不希望)(?:你|再|被|这样|这么|那么|用这个名字|人|让人|叫我|喊我|大家|别人){0,4}(?:叫|喊|称呼)|'
                      r'(?:^|[，。！？, \n])(?:不行|不可以|不愿意|不想|不准)(?:呀|哦|啦|噢|啊)?(?:[，。！？, \n]|$)')


def _question(line):
    if len(line) > 135 or not ('辉夜' in line or '輝夜' in line):
        return ''
    compact = re.sub(r'[\s.,，。?？!！:：…~]', '', line)
    pair = _PAIR.search(compact)
    if pair:
        request = compact[:pair.start()] + compact[pair.end():]
        if (_NAME_PREFERENCE.fullmatch(request) or _ASK_AFTER.fullmatch(request)
                or (_TO_HER.search(request) and _WHICH.fullmatch(request))):
            return 'choice'
    if ('你' in compact or compact.startswith(('小八', '八千代'))) and _HEAR.fullmatch(compact):
        return 'hearing'
    return 'old_name' if _asks_name(line) else ''


def address_turn(line, earlier, reply=''):
    """Personal name choices expire with this exchange. No user nickname is inferred."""
    intent = _question(line)
    if intent or not earlier:
        return intent
    called = bool(_OLD.fullmatch(earlier[-1]))
    discussed = bool(_question(earlier[-1]))
    after_call = called and len(earlier) == 2 and bool(_question(earlier[0]))
    if not (discussed or after_call or called):
        return ''
    compact = re.sub(r'[, .!?，。！？…~]', '', line)
    declined = bool(_REFUSED.search(reply[:500]))
    if discussed or after_call:
        if (_ACCEPT.fullmatch(compact)
                and not re.fullmatch(r'我叫' + _NOW + r'[啊呀哦呢吧]*', compact)):
            return 'present'
        if discussed and _WHY.fullmatch(compact):
            return 'why'
        if (after_call and re.search(r'以后|一直|每天|答应', compact) and _LASTING.fullmatch(compact)):
            return 'declined' if declined else 'lasting'
        if _AGAIN.fullmatch(compact):
            return 'again'
    if _OLD.fullmatch(line):
        if called:
            return 'again'
        return 'declined' if declined else 'call'
    if after_call and not declined:
        if _AFTER_ADDRESS.fullmatch(line):
            return 'teased'
        if _NOTICED.fullmatch(compact):
            return 'noticed'
    return ''
