"""Short check-ins after someone explicitly asks for company, never a stored mood."""
import re

from app.ai_persona import asked_for_company


_NOT_LOOKING = re.compile(r'(?:先|现在|这次|也)?(?:别|不用|不必|不要)(?:急着)?(?:给我|帮我|替我)?(?:出主意|想办法|提建议|给建议|安慰我)')
_PAUSE = re.compile(r'(?:[嗯唔]{1,2}[.… ]*|…{1,10}|\.{2,12})')
_HERE = re.compile(r'(?:你|小八|八千代)?(?:还在吗|还在不在|还在听吗|还在这[里儿]吗|没走吧)')
_STAYED = re.compile(r'我(?:也|其实|一直)?(?:都|还|一直)?(?:没走|没离开|在这儿|在这[里边]|在)')
_THOUGHT = re.compile(r'(?:刚才|刚刚|方才)?我(?:刚才|刚刚)?想了(?:好久|很久|半天|好一会儿?)')
_READY = re.compile(r'我(?:现在|这会儿?|终于|又)?(?:想[说讲]了|想开口了|可以说了|想好怎么[说讲]了)')
_SMALL = re.compile(r'(?:好像|其实|想想|说起来|现在想想|[，, ]){0,3}(?:也|都)?(?:没什么|没啥|不是什么)(?:大)?事儿?')
_DAWN = re.compile(r'(?:我|今晚|今天|就是|只是|其实|也|现在|[，, ]){0,5}(?:就|只)?想(?:有个人|有人|你)陪我(?:安静地|静静地)?(?:坐|待|呆|聊)到天亮')
_GREET = re.compile(r'(?:天[快都已经就要]{0,3}亮了|早上了|新的一天到了)[，,。 ]*(?:能不能|可以|请)?(?:跟|对|和|给)我(?:说|道)一?声早安(?:吧|好吗|吗)?')
_CHECKS = (_NOT_LOOKING, _PAUSE, _HERE, _STAYED, _THOUGHT, _READY, _SMALL, _DAWN, _GREET)


def _step(raw):
    if not raw or len(raw) > 52:
        return None
    plain = raw.strip().rstrip('呀啊啦哦呢。！!？?～~ ')
    for item in _CHECKS:
        if item not in (_HERE, _GREET) and re.search('[?？]', raw):
            continue
        if item.fullmatch(plain):
            return item
    return None


def company_followup(question):
    return bool(_step(question))


def _together(previous):
    for row in reversed(previous[-9:]):
        step = _step(row)
        if step is _DAWN or asked_for_company(row):
            return True
        if step is None:
            return False
    return False


def company_turn(question, previous, last_reply):
    step = _step(question)
    if step is _GREET:
        return '天已经亮了。跟他道早安。只说一声早安，带一点轻快的笑意。'
    if step is _DAWN:
        return '你眼下愿意陪他。只说一声你在这里，用“我在”开头，三个字。'
    if not step or not previous or not _together(previous):
        return ''
    if step is _HERE:
        return '他想确认你还在。用“在”开头，两个字。'
    if step is _STAYED and _step(previous[-1]) is _HERE:
        return '原来两个人都还在。你有点高兴。只感叹你们都在，用“我们”起头。'
    if step is _PAUSE:
        # A direct acknowledgement of the request belongs to feeling_turn.
        # Later pauses can respond to the last audible reply instead.
        if asked_for_company(previous[-1]) and question.strip().rstrip('。！!~～ ') in ('嗯', '嗯嗯', '唔'):
            return ''
        if re.fullmatch(r'[嗯唔好哦]+[。！!…~～ ]*', last_reply.strip()):
            return '你们正安静地待着。轻轻告诉他你还在。只说三个字。'
        return '你们正安静地待着。轻轻应一声就好，只回一个语气词。'
    if step is _NOT_LOOKING:
        return '他想让你陪着，办法可以先不想。轻声答应他，只说愿意陪他。'
    if step is _THOUGHT:
        return '他花了些时间想事情。你不急。只说慢慢来就好，不猜他想了什么。'
    if step is _READY:
        return '他这回愿意开口了。你很想听。用“说吧”开头，轻声告诉他你在听。'
    if step is _SMALL and _step(previous[-1]) is _READY:
        return '他觉得也许只是小事。小事也想听。用“小事”开头，八个字。'
    return ''
