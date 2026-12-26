"""A passing wish on the way home is not an account of what happened next."""
import re

from app.ai_sharing import ListenerFact
from app.ai_support import ACTION_QUERY


_WISH = re.compile(
    r'(?:今天|刚才|刚刚|回家路上|一路上?|路上|回来的时候|骑车回来|骑车回家|骑车回去|[，, ]){0,4}'
    r'(?:(?:顺风|逆风|风很舒服|风挺舒服)(?:的时候|那会儿)?[，, ]*)?我?'
    r'(?:刚才|刚刚?)?(?:骑|走|跑)?到(?:了)?(?:家门口|家|楼下)(?:的时候|那会儿|时|了)?[，, ]*我?'
    r'(?:还|又|突然|有点|真){0,3}想(?:要)?(?:再|多)?(?:绕|转|骑|跑|走)一圈(?:呢|了)?')
_ASK = re.compile(
    r'(?:那|你说|你觉得|小八你说|所以|[，, ]){0,3}我(?:现在|刚才|那会儿)?(?:要不要|该不该|要|该|应该)'
    r'(?:再|多)?(?:绕|转|骑|跑|走)一圈(?:呢|吗|呀)?')
_BED = re.compile(
    r'(?:哈{1,6}|其实|现在|可是|不过|但是|[，, ]){0,4}我(?:都|早就|已经|现在|这会儿){0,3}'
    r'(?:躺(?:在|到)?床上|躺下|钻进被窝|进被窝)了?(?:呀|啦|啊)?')
_THEN = re.compile(
    r'(?:那|我说的是|我问的是|我是说|我指的是|就说|[，, ]){0,3}(?:你|我)?刚?(?:骑|走|跑)?到(?:家|家门口|楼下)'
    r'(?:的时候|那会儿?|那时|那一刻)(?:呢|啊|呀)?')
_HER = re.compile(
    r'(?:那|所以|说说|换成|如果是|就问|[，, ]){0,4}你(?:自己|到底|究竟|那会儿|会|还|想|再|要){0,5}'
    r'(?:呢|(?:(?:绕不绕|转不转|走不走|骑不骑|跑不跑)(?:一圈)?|(?:绕|转|走|骑|跑)一圈吗)(?:呢|呀|啊)?)')
_DID = re.compile(
    r'(?:然后|后来|最后|结果|其实|到头来|我|还是|真的?|[，, ]){1,6}(?:又|再|多)?'
    r'(?:(?P<no>没(?:有)?(?:再|去)?(?:绕|转|骑|走|跑)(?:一圈)?)|(?:绕|转|骑|走|跑)了一圈)(?:了|呢)?')
_RECALL = re.compile(
    r'(?:那|所以|你记得|还记得|刚才|后来|最后|我|到底|真的?|[，, ]){1,6}'
    r'(?:有没(?:有)?|是(?:不是)?)?(?:再|又|多|去)?(?:绕|转|骑|走|跑)(?:了|过)?(?:一圈)?(?:了没|了吗|了没有|没|吗|来着)?')


def _part(raw):
    if len(raw) > 72:
        return None
    text = raw.strip().rstrip('。？！!?…~～ ')
    if not raw.rstrip().endswith(('?', '？')):
        for pattern in (_WISH, _BED, _DID):
            if result := pattern.fullmatch(text):
                return result
    for pattern in (_ASK, _HER, _THEN):
        if result := pattern.fullmatch(text):
            return result
    if '我' in text and ('吗' in text or '没' in text or '是不是' in text or '来着' in text):
        if result := _RECALL.fullmatch(text):
            return result
    action = ACTION_QUERY.fullmatch(raw.strip())
    if action and action['self']:
        return action
    return None


def detour_followup(question):
    return _part(question) is not None


def detour_opening(question):
    return bool((part := _part(question)) and part.re is _WISH)


def detour_turn(question, previous, *, can_ask):
    current = _part(question)
    if not current:
        return ''
    if current.re is _WISH:
        return '他刚到家还想再绕一圈。你听出来他还没尽兴。用“还没”开头，短短一声。'
    wish = decision = None
    reported = ''
    in_bed = then = False
    for line in previous[-6:]:
        item = _part(line)
        if not item:
            wish = None
        elif item.re is _WISH:
            wish = item
            decision = None
            in_bed = then = False
        elif item.re is _BED:
            in_bed, then = True, False
        elif item.re is _THEN:
            then = True
        elif item.re is _DID:
            decision, reported = item, line
    if not wish:
        return ''
    if current.re is _RECALL:
        if not decision:
            return '他只说自己想再绕一圈。你还不知道他绕没绕。回答他还没说。'
        if decision['no']:
            return ListenerFact('听众说', reported, '他后来明确说没绕。只答他没绕。')
        return ListenerFact('听众说', reported, '他后来明确说又绕了一圈。只答他绕了。')
    if current.re is _DID:
        if current['no']:
            return '他想过，最后没绕。你觉得也挺好。简短一声。'
        return '原来他真又绕了一圈。接住他这点兴致，短短一声。'
    if current.re is _BED:
        return '他已经躺下了。你才听明白。直接说他动作真快。'
    if current.re is _ASK:
        if decision:
            return ''
        if in_bed and not then:
            return '他已经躺下了。歇着挺好。只用几个字说这句话。'
        return '他问要不要再绕一圈。你不在现场。用“你”起头把决定留给他。'
    if current.re is _THEN:
        last = _part(previous[-1])
        if not last or last.re not in (_HER, ACTION_QUERY):
            return '他说的是刚到家时想再绕一圈的兴致。只说你听明白了，别替他猜结果。'
    if in_bed and not then and current.re is not _THEN:
        return '你已经躺下就不绕了。用“我不绕”起头，直接说自己的选择。'
    return ('他问刚到家那会儿换成你会不会再绕一圈。你愿意。用“我会”起头直接答绕。'
            '是假设，只说自己的选择，没在现场。')
