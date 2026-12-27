"""Keep an answer on the phone separate from a later admission about dinner."""
from dataclasses import dataclass, replace
import re

from app.ai_contacts import CONTACT


@dataclass(frozen=True)
class Meal:
    reported: str = ''
    then: str = ''
    now: str = ''
    withdrawn: bool = False


_WHO = rf'(?P<who>{CONTACT}|[她他])'
_DETAILS = (
    ('report', r'我(?:跟' + _WHO + r')?说我?(?P<reply>吃了|吃过了|还?没吃)'),
    ('actual', r'(?:其实|实际上)[，, ]*我?(?:当时|那会儿)?(?P<actual>还?没吃|已经吃了|吃了)'),
    ('later', r'(?:后来我|我后来)(?:还是|才|又)?吃(?:了|过了)'),
    ('care', '我(?:就是|只)?不想让' + _WHO + '担心'),
    ('retract', '我只说' + _WHO + r'问我了[，, ]*没说我是?怎么回答的'),
)
_REQUESTS = (
    ('reported', r'(?:你还记得)?我是?怎么跟' + _WHO + r'说的(?:来着)?'),
    ('reported', r'我是?怎么回答的'),
    ('real', r'(?:你知道)?我(?:到底|真的)?(?:吃没吃|吃了没|吃了没有|有没有吃)(?:饭)?'),
    ('earlier', r'我是不是(?:一开始|当时)就吃了'),
    ('current', r'现在呢'),
    ('source', r'你怎么知道我跟' + _WHO + '说吃了'),
    ('sit', r'你(?:能|可以|愿意)?陪我吃(?:点东西|饭|一会儿)'),
)
_SPOKEN = tuple((kind, re.compile(expr)) for kind, expr in _DETAILS)
_ASKS = tuple((kind, re.compile('那?' + expr + '吗?')) for kind, expr in _REQUESTS)


def meal_part(statement, question):
    for patterns, text in ((_SPOKEN, statement), (_ASKS, question)):
        if text:
            for kind, pattern in patterns:
                if hit := pattern.fullmatch(text):
                    return 'dinner', dict(action=kind, **hit.groupdict())
    return None


def meal_turn(call, fields, *, asked_about_food=False):
    meal = call.meal
    action = fields['action']
    if call.connected == '没接':
        return None, ''
    if action == 'report':
        said = '还没吃' if '没' in fields['reply'] else '吃了'
        now = replace(call, meal=replace(meal, reported=said, withdrawn=False), connected='接通了')
        return now, '他刚讲自己是怎么回答的。你还不知道实际情况，轻声说“嗯，我听着呢”，不追问。'
    if not (call.topic == 'meal' or meal.reported or meal.now or meal.withdrawn):
        return None, ''
    if action == 'retract':
        return replace(call, meal=replace(meal, reported='', withdrawn=True)), '他收回了那句回答。只说“对，你还没说怎么回的”。'
    if action == 'actual':
        state = '还没吃' if '没' in fields['actual'] else '吃了'
        now = replace(call, meal=replace(meal, then=state, now=state))
        return now, f'他现在愿意说实际情况了。只轻声说“原来{state}呀”，听他继续。'
    if action == 'later':
        return replace(call, meal=replace(meal, now='后来吃了')), '他后来吃了。只对他说“那我就放心啦”。'
    if action == 'care':
        return call, f'他说自己不想让家里人担心。对他说“你是怕{call.person.name}担心呀”，不追问。'
    if action == 'sit':
        return call, '他想有人陪他吃东西。只说“你慢慢吃，我在这儿陪你”。'
    answer = '我还不知道'
    if action == 'reported' and meal.reported:
        answer = '你说' + meal.reported
    if action == 'earlier' and meal.then:
        answer = '你当时' + meal.then
    if action == 'current' and not asked_about_food:
        return None, ''
    if action in ('real', 'current') and meal.now:
        answer = meal.now if meal.now.startswith('后来') else '你' + meal.now
    if action == 'source' and meal.reported == '吃了':
        answer = '是你说的'
    return call, f'他在问自己刚才说的事。只用他告诉你的内容。只说“{answer}”。'
