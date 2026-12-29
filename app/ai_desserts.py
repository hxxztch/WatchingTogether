"""Compare an explicitly stated dessert with Yachiyo's answer in the same exchange."""
import re

from app.ai_snacks import DESSERT


_STATED = re.compile(
    rf'我(?:也|最|很|平时|平常|一直|特别){{0,2}}(?:爱吃|喜欢吃?)(?P<food>{DESSERT})[呀啦啊哦~～ ]*'
    r'(?:(?P<back>[，,。！! ]+那?你(?:自己)?呢[呀啊？? ]*)|[。！! ]*)')
_HER = re.compile(r'(?:那)?你(?:自己)?呢|(?:那)?你(?:刚才)?(?:说你)?(?:最)?(?:喜欢|爱)吃什么来着'
                  r'|你刚才说你喜欢吃什么')
_ME = re.compile(r'(?:那)?我(?:自己)?呢|(?:你还记得|还记得|记得)?我(?:喜欢吃|爱吃)什么吗?'
                 r'|(?:刚才我说|我刚才说|我说过)我?喜欢(?:吃)?什么|我刚才喜欢的是什么')
_WHO = re.compile(rf'(?:那)?(?:你说谁|(?:我们俩|咱俩)?谁(?:说)?)(?:喜欢吃?|爱吃)(?P<food>{DESSERT})')
_PAIR = r'(?:我们俩?|咱们俩?|咱俩|你和我|我和你)'
_BOTH = re.compile(_PAIR + r'(?:各自|分别)(?:喜欢|爱)吃什么')
_SAME = re.compile(r'那?' + _PAIR + r'(?:的?口味|喜欢吃?的(?:东西)?)?(?:一样|相同)吗')
_SHARED = re.compile(_PAIR + r'都(?:喜欢|爱)吃什么')
_REASON = re.compile(rf'(?:那)?我(?:为什么|为啥)(?:喜欢吃?|爱吃)(?P<food>{DESSERT})')
_ALSO = re.compile(rf'(?:那)?你也(?:喜欢吃?|爱吃)(?P<food>{DESSERT})吗')


def their_dessert(text):
    """Return only the name of a known food. Questions, asides and quotes do not qualify."""
    said = _STATED.fullmatch(text.strip()) if len(text) <= 48 else None
    return said['food'] if said else ''


def compare_desserts(text, food):
    """Both speakers have a local answer. Keep the listener's value in a data message."""
    q = text.strip().rstrip('呀啊哦。？?！!~～ ')
    same = food == '松饼'
    if _HER.fullmatch(q):
        return '你自己喜欢吃松饼。只说“我呀，松饼”。', ''
    if _ME.fullmatch(q):
        if q.endswith('呢'):
            return '他告诉你他喜欢吃什么了。只报点心名。像朋友对暗号，名字说完就停。', food
        return '他告诉你答案了。只说“你喜欢吃”接上听众刚说的点心名。', food
    if _BOTH.fullmatch(q):
        if same:
            return '你们都喜欢吃松饼。只说这个巧合。', ''
        return '你喜欢松饼。先说“你喜欢吃”加他的点心，再说“我喜欢吃松饼”。只要这两半。', food
    if _SAME.fullmatch(q):
        return ('同一种点心。只说“咱俩都喜欢松饼”。' if same else '两样点心不一样。只说“这回咱俩说的不一样”。'), ''
    if _SHARED.fullmatch(q) and same:
        return '你们都喜欢松饼。只说这一个名字。', ''
    if who := _WHO.fullmatch(q):
        if who['food'] == '松饼':
            if same:
                return '你们俩都喜欢松饼。只说“咱俩都喜欢呀”。', ''
            return '说喜欢吃松饼的是你自己。只说“是我呀”。', ''
        if who['food'] == food:
            return '说喜欢吃它的是听众本人。只说“你呀”。', ''
    if (why := _REASON.fullmatch(q)) and why['food'] == food:
        return '他没说过原因。只说“这个你还没告诉我呢”。', ''
    if (also := _ALSO.fullmatch(q)) and also['food'] == food and not same:
        return '只说你现在的感受，像“嗯，听你一说我也想吃一口”。', ''
    return '', ''
