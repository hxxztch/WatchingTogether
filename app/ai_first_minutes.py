"""Keep guessing how soon one will know apart from actually seeing a film."""
import re

from app.ai_movie_choice import film_invitation


_TIME = r'(?:[一二三四五六七八九十两]{1,3}|[1-9]\d?)分钟'
_FIT = r'(?:合不合(?:我的?)?胃口|合不合口味|喜不喜欢|好不好看)'
_NONE = re.compile(
    r'(?:先说好[啊呀哦]?[，, ]*)?(?P<film>这部(?:片子?|电影|动画))?(?:我们|咱们|我俩|咱俩)(?:俩|两个)?'
    r'(?:谁都|都|一个也)还?没(?:有)?看过')
_GUESS = re.compile(
    rf'我(?:觉得|猜|估计)(?:看个?|用|只要)?(?:前)?{_TIME}(?:大概)?(?:就|也)?(?:能|可以)?'
    rf'(?:看出来|看得出|知道|知道了|看出)(?P<what>{_FIT})?了?')
_CLARIFY = re.compile(rf'(?:我是说|就是说|我说的是)[，, ]*{_FIT}')
_SAW = re.compile(
    rf'我(?:刚才|刚刚?|自己|已经|一个人|先|也|后来){{0,4}}看[了过](?:这部片子?的?)?前(?P<time>{_TIME})了?')
_ASK = re.compile(
    rf'(?:现在|那|所以|那现在|刚才)?(?:'
    rf'(?P<guess>(?:这|那)?是?我?猜的(?:[，, ]*对)?)|'
    rf'(?P<end>我(?:有|刚才)?说过?看完了?)|'
    rf'(?:前{_TIME})?(?P<who>你|谁|我)(?:是|到底|真的|已经|刚才|刚刚?){{0,3}}'
    rf'(?:看[过了]?)(?:开头|片头|前?{_TIME})?了?)(?:没|没有|对吗|吧|么|吗|呀|啊|呢|来着)*')
_OPTION = re.compile(r'(?:那|要不|今晚|我们|咱们|不如|你|先|想不想|要不要|一起|[，, ]){1,7}(?:看|选|挑)'
                     r'一?部(?:电影|动画|片子?)')


def _turn(text):
    if not text or len(text) > 72:
        return None
    line = text.strip().rstrip('。！!～~呀啊啦 ')
    if ask := _ASK.fullmatch(line.rstrip('？? ')):
        # Bare "你看" is a discourse marker. A declarative statement about
        # either speaker does not ask to be corrected.
        doubt = ask['who'] == '你' and '真的' in line and re.search(_TIME, line)
        if ask['who'] in (None, '谁') or doubt or re.search(r'吗|么|没|[？?]', line):
            return ask
    if not line.endswith(('？', '?', '吗', '吧')):
        for kind in (_NONE, _GUESS, _CLARIFY, _SAW):
            if item := kind.fullmatch(line):
                return item
    return None


def opening_guess(text):
    """This is a conversational guess, not a request for a fact."""
    item = _turn(text)
    return bool(item and item.re is _GUESS)


def opening_followup(text):
    return _turn(text) is not None


def _context(previous):
    facts = {}
    for text in reversed(previous):
        item = _turn(text)
        if item and item.re is _ASK:
            continue
        if item:
            if item.re in facts:
                break
            facts[item.re] = item
            if item.re is _NONE and item['film']:
                return facts
            continue
        if film_invitation(text) or _OPTION.fullmatch(text.strip().rstrip('。？！!?吧 ')):
            return facts
        break
    return None


def opening_turn(text, previous, *, can_ask):
    item = _turn(text)
    if not item:
        return ''
    facts = _context(previous)
    if item.re is _NONE and (item['film'] or facts is not None):
        return '双方都没看过。只说那就正好，一起从开头看。'
    if facts is None:
        return ''
    if item.re is _GUESS:
        if can_ask and not item['what']:
            return '他在估计需要多久。问问看出来什么。只问这一句。'
        return '他在估计需要多久。只感叹他很有把握，不报数字，几个字。'
    if item.re is _CLARIFY and _GUESS in facts:
        return '他是想知道合不合他口味。短短接一句你懂了，他还没告诉你结果。'
    if item.re is _SAW:
        if can_ask and (_CLARIFY in facts or (_GUESS in facts and facts[_GUESS]['what'])):
            return '他自己刚看了开头。你好奇他喜欢不喜欢。轻快地问一句合不合他的胃口。'
        return '听众自己刚看了开头。告诉他你想听他的感受，几个字。'
    if item.re is not _ASK:
        return ''
    if item['guess']:
        return '是他猜的。只说刚才是他猜的，用“是你”开头，简短。' if _GUESS in facts else ''
    viewed = facts.get(_SAW)
    if item['end']:
        return f'没提看完。只说他自己看了前{viewed["time"]}。用“你只说”开头，简短。' if viewed else ''
    if _NONE not in facts:
        return ''
    if item['who'] == '你':
        return '你没看过。只说你还没看，用“我还没”开头，简短。'
    if not viewed:
        return '双方都还没看过。猜想不算看过。只说你俩都还没看。'
    duration = re.search(_TIME, item[0])
    if duration and duration[0] != viewed['time']:
        return ''
    return '只有听众自己看过开头。你没看。用“只有你”开头，只说谁看过。'
