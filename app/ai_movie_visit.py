"""A trip to a film with a particular companion, told in the current chat."""
from dataclasses import dataclass, field
import re
from typing import Dict, Optional, Set

from app.ai_contacts import CONTACT, Contact, contact_name, person_answer
from app.ai_end_credits import LastMinutes, ending_followup, ending_start, new_screening
from app.ai_handoffs import in_script
from app.ai_sharing import short_statement
from app.ai_turn import pair_reversal


_WHEN = r'(?:今天|昨天|昨晚|刚刚?|刚才|下午|晚上|早上)?'
_BEFORE = _WHEN + r'[，, ]*'
_WATCHED = (r'(?:一起)?(?:去)?(?:看(?:完了?|了)(?:一?[场部])?电影了?|看电影了|看完了?一?[部场]片子了?)')
_TOGETHER = re.compile(_BEFORE + '我' + _WHEN + rf'(?P<verb>陪|和|跟)(?P<peer>{CONTACT})' + _WHEN + _WATCHED)
_WITH_ME = re.compile(_BEFORE + rf'(?P<peer>{CONTACT})' + _WHEN + '陪我' + _WATCHED)
_ACTOR = rf'(?P<who>我|[她他]|{CONTACT})'
_START = r'(?:那|所以|刚才|刚刚|你还记得|还记得|你记得|[，, ]){0,4}'
_MOVIE = r'(?:电影|片子|影片|片)'
_WHO = re.compile(_START + r'(?P<which>我(?:刚才)?(?:跟|和)谁|我陪谁|谁陪我|谁陪谁)(?:一起)?(?:去)?'
                  r'(?:看(?:完了?|的|了)?)?' + _MOVIE + r'?了?(?:来着|吗)?')
_TITLE = re.compile(_START + r'(?:我|我俩|我们俩?)(?:看了?|看的(?:是)?|刚看了?)(?:哪部|什么)' + _MOVIE + '了?')
_SLEPT = re.compile(r'(?:后来|结果)?' + _ACTOR + r'(?:居然|竟然|看着看着|看了一半|看到一半|居然还|也)?'
                    r'(?:就|又)?(?P<first>先)?(?P<what>睡着|醒)(?:了|的)')
_ASLEEP = re.compile(r'(?:结果)?(?:我俩|我们俩?)(?:居然|竟然)?都睡着了')
_WHO_SLEPT = re.compile(_START + r'(?:是)?谁(?P<first>先)?(?P<what>睡着|醒)(?:的|了)?(?:来着)?')
_CORRECT = re.compile(rf'不是(?P<wrong>我|[她他]|{CONTACT})[，,。 ]*是(?P<right>我|[他她]|{CONTACT})'
                      r'(?:先(?P<what>睡着|醒)(?:了|的))?')
_SLEEPY = re.compile(r'(?:其实)?' + _ACTOR + '昨晚没睡好')
_AWAKE = re.compile(_ACTOR + r'(?:刚)?醒来(?:时|的时候)?(?:就|正好)散场了?')
_STAYED = re.compile(_ACTOR + r'(?:一直)?看到(?:了)?最后了?')
_NAP = re.compile(r'(?:那|换成)?你也?会睡着吗')
_CRY = re.compile(_ACTOR + r'(?:也|还|却)?(?P<no>没(?:有)?)?哭了?')
_CRY_TOGETHER = re.compile(rf'(?:(?:我俩|我们俩?)|我[跟和](?P<other>[他她]|{CONTACT})|'
                           rf'(?P<first>[他她]|{CONTACT})[跟和]我)都(?P<no>没(?:有)?)?哭了?')
_JOIN = re.compile(r'(?:[，,。 ]+(?:但是|可是|但|可|而)?|但是|可是|但|可|而)')
_RUN_ON = re.compile(r'(?:(?<=哭了)|(?<=没哭)|(?<=喜欢)|(?<=好看))(?=我|他|她)')
_TEARS = re.compile(_START + r'是?谁哭(?:了|的)?')
_CRYING = re.compile(_START + _ACTOR + r'哭了?吗')
_BUT = re.compile(r'我?没哭(?:也)?不代表我不喜欢(?:这部电影)?')
_ASK = re.compile(_START + r'(?:你觉得|你知道|你说)?' + _ACTOR +
                  r'(?:是不是|会不会|到底|也)?(?:不?喜欢(?:这部电影|它)?|觉得(?:这部电影)?(?:好看|不好看))吗?')
_OPINION = _ACTOR + r'(?:也|却|其实|倒是|倒)?'
_VIEW = re.compile(_OPINION + r'(?:说(?:(?P<subject>我|她|他)?觉得)?|觉得)(?:这部电影|电影)?'
                   r'(?:很|挺)?(?P<rating>好看|不好看|不太好看)的?')
_TASTE = re.compile(_OPINION + r'(?:说(?P<subject>我|她|他)?)?(?P<feeling>(?:很|挺|特别|不太|不)?喜欢)'
                    r'(?:这部电影|它|的)?')
_NEXT = re.compile(r'那' + _ACTOR + '呢')
_SILENCE = re.compile(r'(?:看完(?:电影)?(?:以后|之后)?|散场(?:后|以后)?)[，, ]*(?:我俩|我们俩?)(?:一路上?)?都没(?:有)?说话')
_THOUGHT = re.compile(r'你觉得' + _ACTOR + r'在想什么')
_LAST = re.compile(r'(?:其实)?我还?在想(?:那个|电影的?)?结尾')
_OFFER = re.compile(r'(?:那)?你想听(?:那个|电影的?)?结尾吗')
_QUIET = re.compile(r'(?:你)?先别猜(?:了)?')
_SIGNAL = re.compile(r'电影|什么片|哪部片|谁|睡|醒|看完|最后|好看|散场|喜欢|哭|结尾|在想|那.+呢|先别猜|不是|说反|说颠倒')


def _clauses(text):
    parts = _JOIN.split(text)
    return _RUN_ON.split(text) if len(parts) == 1 else parts


def visit_followup(line):
    return len(line) <= 72 and bool(_SIGNAL.search(line))


def movie_visit(line):
    if '电影' not in line and '片子' not in line:
        return None
    text = short_statement(line).rstrip('.')
    if match := _TOGETHER.fullmatch(text):
        return Visit(Contact(contact_name(match['peer'])), 'you' if match['verb'] == '陪' else '')
    if match := _WITH_ME.fullmatch(text):
        return Visit(Contact(contact_name(match['peer'])), 'peer')
    return None


@dataclass
class Visit:
    person: Contact
    companion: str
    slept: Set[str] = field(default_factory=set)
    first: Dict[str, str] = field(default_factory=dict)
    tears: Dict[str, bool] = field(default_factory=dict)
    opinions: Dict[str, str] = field(default_factory=dict)
    focus: str = ''
    reported: Set[str] = field(default_factory=set)

    @property
    def peer(self):
        return self.person.name

    def actor(self, who):
        if who == '我':
            return '你'
        return self.peer if self.person.matches(who) else ''

    def with_whom(self, kind):
        if kind == '谁陪谁':
            if self.companion == 'you':
                return '你陪' + self.peer
            if self.companion == 'peer':
                return self.peer + '陪你'
            return '你只说和' + self.peer + '一起看'
        if ((kind == '我陪谁' and self.companion != 'you')
                or (kind == '谁陪我' and self.companion != 'peer')):
            return self.with_whom('谁陪谁')
        return self.peer

    def correct_sleeper(self, change):
        wrong, right = self.actor(change['wrong']), self.actor(change['right'])
        if not wrong or not right or wrong == right:
            return ''
        if self.focus in self.first and self.focus == (change['what'] or self.focus):
            # Corrections to the order leave the other event and viewer alone.
            if self.focus == '睡着' and len(self.slept) == 1:
                self.slept = {right}
            self.first[self.focus] = right
            return _say('哦，是' + right + '先' + self.focus + '的')
        if self.focus == 'sleep' and not change['what'] and len(self.slept) == 1:
            self.slept = {right}
            self.first.pop('睡着', None)
            return f'他刚纠正睡着的人。只说“哦，是{right}睡着了”。'
        return ''

    def sleep(self, text, q):
        if _ASLEEP.fullmatch(text):
            self.slept = {'你', self.peer}
            self.focus = 'sleep'
            return '他俩看着看着都睡着了。只说你没想到他俩连打盹都这么默契，不追问。'
        if (m := _SLEPT.fullmatch(text)) and (actor := self.actor(m['who'])):
            what = m['what']
            self.focus = 'sleep' if what == '睡着' else ''
            if m['first']:
                self.focus = what
                self.first[what] = actor
            if what == '睡着':
                self.slept.add(actor)
                if actor == '你':
                    return '他说自己看电影时睡着了。只说“换成我，醒来准得找人补剧情”。'
                return f'他在讲一起看电影的事。{actor}睡着了。你不想吵醒旁边的人。只说“换成我，连笑都得小点声”。'
            return '他说起醒来。你想听听后面发生了什么。只说“嗯，你接着说”。'
        if m := _CORRECT.fullmatch(text):
            return self.correct_sleeper(m)
        if m := _WHO_SLEPT.fullmatch(q):
            self.focus = 'sleep'
            if m['first']:
                what = m['what']
                self.focus = what
                first = self.first.get(what)
                return _say(first + '先' + what + '的' if first else '我还不知道谁先' + what)
            if m['what'] == '睡着' and self.slept:
                who = '你俩都' if len(self.slept) == 2 else next(iter(self.slept))
                return _say(who + '睡着了')
        if (m := _SLEEPY.fullmatch(text)) and self.actor(m['who']) in self.slept:
            self.focus = ''
            return '他告诉你昨晚没睡好。轻轻应一句“原来昨晚就没睡好呀”。'
        if (m := _AWAKE.fullmatch(text)) and self.actor(m['who']) in self.slept:
            self.focus = ''
            return '听到有人醒来正好散场。你觉得时机实在太巧。只说“这也醒得太准了吧”。'
        if self.slept and _NAP.fullmatch(q):
            self.focus = ''
            return '他问你会不会打盹。嘴硬一下，说你那叫闭眼听配乐。十几个字，不追问。'
        return ''

    def crying(self, text):
        if both := _CRY_TOGETHER.fullmatch(text):
            if self.person.matches(both['other'] or both['first']):
                return {'你': not both['no'], self.peer: not both['no']}
            return {}
        claims = [_CRY.fullmatch(x) for x in _clauses(text)]
        if len(claims) <= 2 and all(claims):
            reports = {self.actor(m['who']): not m['no'] for m in claims}
            if '' not in reports and len(reports) == len(claims):
                return reports
        return {}

    def reviews(self, text):
        reports = {}
        for clause in _clauses(text):
            m = _TASTE.fullmatch(clause) or _VIEW.fullmatch(clause)
            if not m:
                return {}
            actor = self.actor(m['who'])
            if not actor or actor in reports or (m['subject'] and self.actor(m['subject']) != actor):
                return {}
            reports[actor] = m['feeling'] if m.re is _TASTE else '觉得' + m['rating']
        return reports

    def correct_reaction(self, line, text, reported):
        if not reported or self.focus not in ('tears', 'opinion'):
            return ''
        tears = self.focus == 'tears'
        facts = self.tears if tears else self.opinions
        if flip := pair_reversal(line):
            if len(reported) != 2 or facts['你'] == facts[self.peer]:
                return ''
            # A question checks the record. Only a statement swaps the two entries.
            checking = flip['ask'] or not text
            if checking:
                self.reported = reported
            else:
                facts['你'], facts[self.peer] = facts[self.peer], facts['你']
            if tears:
                who = '你' if facts['你'] else self.peer
                return _say(('你刚说' if checking else '哦，是') + who + '哭了')
            reviews = '你' + facts['你'] + '，' + self.peer + facts[self.peer]
            if checking:
                return f'他想让你复述刚才的两种感想。只说“你刚说{reviews}”。'
            return _say('哦，' + reviews)
        change = _CORRECT.fullmatch(text)
        if not change or change['what'] or len(reported) != 1:
            return ''
        old, new = self.actor(change['wrong']), self.actor(change['right'])
        if old not in reported or not new or old == new:
            return ''
        if tears:
            if not self.tears[old]:
                return ''
            self.tears[old], self.tears[new] = False, True
            return _say('哦，是' + new + '哭了')
        # "不是我，是她" reassigns a review. It does not imply I disliked the film.
        self.opinions[new] = self.opinions.pop(old)
        return _say('哦，是' + new + self.opinions[new])

    def reactions(self, text, q):
        if '哭' in text:
            if reports := self.crying(text):
                self.reported = set(reports)
                self.tears.update(reports)
                self.focus = 'tears'
                return '他说起看电影时有没有哭。你更在意能让自己落泪的那一刻。用“我有时候”开头，说你听到音乐一响就忍不住的事，十几个字，不追问。'
            if self.tears and _BUT.fullmatch(text):
                return '他说没哭也不代表不喜欢。你赞同。只说“嗯，眼泪又不是评分”。'
        if _TEARS.fullmatch(q) and self.tears:
            self.focus = 'tears'
            who = [k for k, value in self.tears.items() if value]
            if who:
                return _say(('你俩都' if len(who) == 2 else who[0]) + '哭了')
            return _say('你俩都没哭' if len(self.tears) == 2 else '我只知道' + next(iter(self.tears)) + '没哭')
        other = _NEXT.fullmatch(q)
        if (m := _CRYING.fullmatch(q)) or (self.focus == 'tears' and (m := other)):
            self.focus = 'tears'
            if (who := self.actor(m['who'])) in self.tears:
                answer = who + ('哭了' if self.tears[who] else '没哭')
                owner = f'说的是对方{who}的反应。' if who != '你' else ''
                return f'这是他刚才讲过的事。{owner}直接回答他。只说“{answer}”。用陈述句。'
            return _say('你还没说呢') if who else ''
        if (m := _STAYED.fullmatch(text)) and self.actor(m['who']):
            self.focus = ''
            return '他说起有人一直看到最后。只说“我有时也舍不得走呢”，不追问。'
        # Keep a stated preference distinct from a question or a guess about it.
        if reports := self.reviews(text):
            self.focus = 'opinion'
            self.reported = set(reports)
            self.opinions.update(reports)
            if len(self.opinions) == 2:
                a, b = self.opinions['你'], self.opinions[self.peer]
                if ('不' in a) != ('不' in b):
                    return f'他说自己{a}，{self.peer}{b}。你喜欢听两种不同的电影感想。用“这下”起头，感叹一句散场有得聊了。十来个字，不追问。'
                if len(reports) == 2:
                    return '两个人都说了自己怎么看电影。你也喜欢有人一起聊电影。只说这个感受，不追问。'
            actor, feeling = next(iter(reports.items()))
            return _say('原来' + actor + feeling + '呀')
        if (m := _ASK.fullmatch(q)) or (self.focus == 'opinion' and (m := other)):
            actor = self.actor(m['who'])
            if not actor:
                return ''
            self.focus = 'opinion'
            if actor in self.opinions:
                answer = actor + self.opinions[actor]
                viewer = '自己' if actor == '你' else actor
                return f'这是对方{viewer}对电影的评价。直接回答他。只说“{answer}”。用陈述句。'
            if actor == '你':
                return _say('你还没说呢')
            return '对方喜不喜欢，你拿不准。只说“这个得问问本人呀”。'
        return ''

    def follow(self, line):
        if not visit_followup(line):
            return ''
        text = short_statement(line).rstrip('.')
        q = line.strip().rstrip('？?。.!！呀啊吧~～ ')
        reported, self.reported = self.reported, set()
        if cue := self.correct_reaction(line, text, reported):
            return cue
        if m := _WHO.fullmatch(q):
            self.focus = ''
            answer = self.with_whom(m['which'])
            return person_answer(answer) if answer == self.peer else _say(answer)
        if _TITLE.fullmatch(q):
            self.focus = ''
            return _say('片名我还不知道')
        if _SILENCE.fullmatch(text):
            self.focus = 'walk'
            return '看完电影两个人都没说话。你有时也想静一静。只说“我有时也想先安静地走一段”，不追问。'
        if self.focus == 'walk' and (m := _THOUGHT.fullmatch(q)) and self.actor(m['who']) == self.peer:
            return '他在请你猜同行人的想法。拿不准，试着猜“也许还在想电影里的事吧”。'
        if _LAST.fullmatch(text):
            self.focus = 'ending'
            return '他说还在想结尾。只说“嗯，好像还没从电影里走出来呢”。'
        if self.focus == 'ending' and _OFFER.fullmatch(q):
            return '他问你想不想听结尾。你想听。只说“想啊，你讲”。'
        if self.focus == 'ending' and _QUIET.fullmatch(text):
            return '他想自己讲。只说“好，你说”。'
        return self.sleep(text, q) or self.reactions(text, q)


def _say(answer):
    return f'你在听他讲看电影的事。只说“{answer}”。'


def _together(visit, finished, can_ask):
    cue = f'他说起和{visit.peer}一起看电影。'
    if not finished:
        return cue + '你也喜欢有人陪，笑起来更起劲。用“我也”起头，十几个字，不追问。'
    if can_ask:
        if visit.companion == 'peer':
            return cue + '他刚说的是对方陪他。你很好奇散场时谁先说话。只问“你俩谁先开口的呀？”'
        if visit.companion == 'you':
            return cue + '他陪对方看的。只问一句两个人散场后感觉一不一样，用“你俩”起头。'
        return cue + f'你好奇两个人散场后聊的第一件事。只问“你跟{visit.peer}出来先聊的什么呀？”'
    return cue + '有人能一起分享感想真好。只说这个念头，不追问。'


@dataclass
class Screening:
    """A viewer can keep talking about their companion while the credits roll."""
    visit: Optional[Visit] = None
    credits: Optional[LastMinutes] = None

    def turn(self, line, *, can_ask=False):
        if visit := movie_visit(line):
            finished = '看完' in line or '看了' in line
            self.visit = visit
            self.credits = LastMinutes() if finished else None
            return _together(visit, finished, can_ask)
        text = short_statement(line).rstrip('.')
        if cue := ending_start(text, can_ask):
            if new_screening(text) or (self.credits and self.credits.leaving):
                self.visit = self.credits = None
            if self.visit:
                self.visit.focus = ''
            self.credits = self.credits or LastMinutes()
            self.credits.focus = ''
            return cue
        if self.visit and (cue := self.visit.follow(line)):
            if self.credits:
                self.credits.focus = ''
            return cue
        if self.credits and (cue := self.credits.follow(line, can_ask=can_ask)):
            if self.credits.leaving:
                self.visit = None
            elif self.visit:
                self.visit.focus = ''
            return cue
        return ''


def screening_turn(question, previous, *, can_ask):
    if not (visit_followup(question) or ending_followup(question)) or in_script(previous[-1:]):
        return ''
    scene = Screening()
    for i, line in enumerate(previous):
        if in_script(previous[max(0, i-1):i]) or not scene.turn(line):
            scene = Screening()
    return scene.turn(question, can_ask=can_ask)
