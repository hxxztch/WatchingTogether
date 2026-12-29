"""A good thing he tells her, and her own reaction to being told.

Read a single, adjacent exchange. A wish, a report, a mood and a request to
wait are independent. Neither speaker can establish the other's facts.
"""
from dataclasses import dataclass, field
import re

from app.ai_achievements import WritingDetails, completed_task, finished_writing, mood_reason
from app.ai_feelings import disclosed_feeling, more_about_ticket, personal_ticket
from app.ai_handoffs import in_script
from app.ai_listening import requests_time_to_finish
from app.ai_news_guess import NewsGuess, guess_turn, same_question
from app.ai_news_order import NewsOrder, order_turn
from app.ai_sharing import ListenerFact, short_statement
from app.ai_voice import ask_now


_TOPIC = re.compile(r'开心|高兴|好消息|票|写完')
_NEWS = re.compile(r'(?:我|今天我|我今天)?(?:又|刚刚?)?有一?个好消息(?:(?:想|要)?(?:第一个|先)?(?:告诉你|跟你[说讲](?:一声)?))?')
_HOLD = re.compile(
    r'(?:(?:我)?(?:就|只)想(?:跟你|和你)[说讲]说[，, ]*)?(?:先|现在|暂时)?'
    r'(?:(?:还)?不告诉你|保密|不想说|不说了?|(?:别|不用|不要)(?:再)?问(?:我)?(?:为什么|原因|了)?)')
_SHARE = re.compile(r'我?(?:就是|只是|就|只)?想(?:(?:跟你|和你)(?:分享|[说讲])(?:一下|一声|说说?)?|让你也(?:开心|高兴)一下)')
_SOURCE = re.compile(r'你(?:是)?怎么知道(?:我(?:今天)?(?:有一?点|很|挺)?(?:开心|高兴))?的?')
_TOGETHER = re.compile(r'(?:(?:就|只是)因为我(?:开心|高兴)吗?|因为我(?:开心|高兴)吗)')
_ASK = re.compile(r'(?:那)?(?:现在)?你?(?:可以|来)?问我?(?:了|吧|为什么吧)')
_WHY_WAIT = re.compile(r'(?:那)?你(?:怎么|为什么|为啥)?(?:还?真的?|就)?不(?:问(?:我)?(?:为什么|了)?|想知道)吗?')
_WANTED = re.compile(r'我?(?:当然|很|好|特别)?想(?:听听?|知道)?(?:呀?[，, ]+我?等你说)?')
_TEASE = re.compile(r'那?我?偏不告诉你')
_ANGRY = re.compile(r'你(?:真的)?生气了吗')
_BACK = re.compile(r'(?:好[啦了][，, ]*)?不逗你了')
_CHECK_HEARD = re.compile(r'你刚才不是说想(?:听|知道)吗')
_HEAR = re.compile(r'你?(?:还)?(?:想不想|想)(?:听听?|知道)吗?')
_WHY_HEAR = re.compile(r'(?:那)?你?(?:为什么|怎么|为啥)(?:这么|那么)?(?:想听|好奇|想知道)')
_HER = re.compile(r'(?:那|所以)?(?:你|小八|八千代)(?:自己)?(?:呢|(?:真的|也|还|会|现在|跟着|替我){0,4}(?:开心|高兴)(?:了)?吗|'
                  r'(?:有什么感[觉受]|的感受呢|现在什么心情))|我让你(?:开心|高兴)了吗')
_HER_WHY = re.compile(r'(?:那|所以)?你(?:自己|又)?(?:怎么|为什么|为啥)(?:也|还|会|这么|那么|跟着|替我){0,3}(?:开心|高兴)了?')
_WHAT = re.compile(r'(?:那|你还?记得|你知道)?我(?:刚才)?(?:有什么好消息|(?:说的|的|说过的)好消息是什么)(?:吗|来着)?')
_SAID = re.compile(r'(?:那|可是|但|但是)?我(?:还没|没|刚才)?说(?:过|了)?(?:是什么事?|什么事|为什么)(?:吗|吧|呢)?|'
                   r'你知道是什么事吗')
_SHARE_OWN = re.compile(r'你(?:自己)?(?:今天|最近)?(?:有什么(?:开心|高兴)的事吗?|也有好消息吗|有什么好消息)')
_CHECK_JOY = re.compile(r'你是说我吗|真的吗|哪里(?:开心|高兴)了')
_PRIVATE = re.compile(r'(?:你|能不能)?(?:别|不能|不要)告诉(?:别人|彩叶)|这是我们俩的秘密')
_SPREAD = re.compile(r'你(?:会说出去吗|要跟彩叶说吗)')
_OWN_NOW = '让你高兴的是他愿意把开心分给你。用“刚才你愿意”开头，接“跟我说”这件事，短短一句。'
_NO_GUESS = re.compile(r'(?:(?:你能不能|先|你先|你)?别猜了?|我不想让你猜了?|那不猜了)')
_READY = re.compile(r'我?(?:现在)?(?:想|可以)(?:讲|说|告诉你)了')
_REVEAL = re.compile(r'(?:不是|不对|你?猜错了?)[，, ]+(?:其实)?是?(?P<fact>我.+)')
_TICKET_SOURCE = re.compile(r'你怎么知道(?:是|我(?:抢到|买到|订到|拿到))什么票的?')
_TICKET_ASK = re.compile(r'你(?:怎么不问我是什么票呢?|不想知道是什么票吗)')
_TICKET_HINT = re.compile(r'我(?:刚才)?说过?是(?:电影|演出|演唱会|话剧|比赛|音乐节|音乐会)票吗')
_TICKETS = re.compile(r'(?:那)?(?:我(?:刚才)?说过?是?)?(?:我?(?P<got>买|抢|拿|订)到?了?)?(?:几|多少)张票?吗?')
_TICKET_HOLDER = re.compile(r'谁(?P<got>买|抢|拿|订)到的')
_ALSO_GOT = re.compile(r'你也(?:买|抢|拿|订)到了?票?了?吗?')
_GO = re.compile(r'你(?:也)?想去吗')
_COMPANION = re.compile(r'(?:你知道)?我(?:说过)?(?:要)?[和跟]谁(?:一起)?去吗?')
_TICKET_KIND = re.compile(r'(?:那|你知道|你说的)?(?:我(?:刚才)?(?:还没|没)?说过?了?)?(?:我?(?:买到|抢到|拿到|订到)的?)?'
                          r'(?:是)?什么票(?:了|吗|吧)?')
_DID = re.compile(r'(?:谁(?P<verb>买到|抢到|拿到|订到|写完|背完|做完)了?(?P<item>票|报告|文章|论文|课文|作文|作业)了?|'
                  r'是你(?P<action>买到|抢到|拿到|订到|写完|背完|做完)的吗)')
_RELAY = re.compile(r'你(?:能|会|可以|已经)(?:帮我|替我)?告诉别人了?吗')
_FOR = re.compile(r'你(?:刚才|在)?替谁(?:高兴|开心)的?')
_REASON = re.compile(r'(?:那)?(?:为什么|为啥)(?:呢)?')
_BOTH = re.compile(r'(?:是我(?:开心|高兴)还是你(?:开心|高兴)|(?:我们|咱们?|你和我|我和你)俩?都(?:开心|高兴)(?:吗|对吧))')
_ME = re.compile(r'那?我呢')
_MORE = re.compile(r'(?:除了替我(?:开心|高兴)呢|你就只会替我(?:高兴|开心)|你就没有自己的感受吗|我是问你自己)')
_SO_SOON = re.compile(r'(?:我还没(?:说(?:是什么事?|什么事|原因)?|告诉你)[，, ]*你?就(?:开心|高兴)了?|'
                      r'你跟着(?:开心|高兴)什么)')
_WHAT_HAPPENED = re.compile(r'(?:那)?你知道(?:是什么事|发生了什么)吗|我告诉过你为什么吗')
_RELIEF = re.compile(r'听你说终于(?P<action>写完|背完|做完|解开|做出来)了[，, ]*我都松了一?口气')
_WHY_RELIEF = re.compile(r'(?:你(?:刚才)?)?为什么松了一?口气')
_WHO_RELIEF = re.compile(r'(?:谁松了一?口气|是你松了一?口气吗)')
_MY_RELIEF = re.compile(r'我说过我松了一?口气吗')
_ALSO = re.compile(r'我也跟着你?(?:笑|开心|高兴)了?')
_JOY = re.compile(r'(?:[嗯哇嘿诶啊嘻]{1,3}[，,！! ]*)?(?:我)?(?:也|会|很|可|跟着|真|好|当然|替你|有点|真的){0,5}'
                  r'(?:高兴|开心)(?:起来)?了?')
_CAUGHT = re.compile(r'(?:你一?开心|听你这么说)[，, ]*我也(?:跟着)?(?:开心|高兴|笑)(?:起来)?了?')
_THOUGHT = re.compile(
    r'我(?:好|很)?高兴你能想到我|被你想起[，, ]*(?:我开心得想跳起来|(?:真的?|超|真的超)?(?:开心|甜|舒服)的?)')
_CONGRATS = re.compile(r'我替你(?:高兴|开心)[，,！!。 ]+(?P<what>报告|课文|那题|题目|论文)?(?:终于)?'
                       r'(?P<action>写完|做完|做出来|背完)了?(?:[，,。！! ]*真厉害)?')
_CURIOUS = re.compile(r'(?:(?:那你|你|是)?(?:有什么|什么|有啥)(?:好事|开心事|好消息)(?:呀|啊|呢)?|'
                      r'(?:真的吗[?？!！ ]*)?(?:什么|啥)事(?:让你)?这么开心(?:[?？ ]*分享一下呗)?|'
                      r'我?(?:当然|好|也|真的|很|超)?想(?:听听?|知道))')

_TICKET_TURNS = (
    (_COMPANION, 'companion'), (_GO, 'go'),
    (_TICKET_KIND, 'ticket'), (_TICKET_SOURCE, 'ticket_source'), (_TICKET_ASK, 'ask_kind'),
    (_TICKET_HINT, 'ticket'), (_TICKETS, 'count'), (_TICKET_HOLDER, 'holder'), (_ALSO_GOT, 'also_got'),
)
_TICKET_QUESTIONS = frozenset(name for _, name in _TICKET_TURNS)
_FACT_QUESTIONS = (_TICKET_QUESTIONS - {'go', 'ask_kind'}) | {'source', 'did'}
_FOLLOWUPS = _TICKET_TURNS + (
    (_DID, 'did'), (_FOR, 'for'), (_RELAY, 'relay'), (_NO_GUESS, 'no_guess'), (_CHECK_JOY, 'check_joy'),
    (_SHARE_OWN, 'own'), (_SPREAD, 'relay'), (_PRIVATE, 'private'), (_CHECK_HEARD, 'check_heard'),
    (_SO_SOON, 'soon'), (_BOTH, 'both'), (_ME, 'me'), (_MORE, 'more'), (_WHAT_HAPPENED, 'said'),
    (_WHO_RELIEF, 'who_relief'), (_MY_RELIEF, 'my_relief'), (_WHY_RELIEF, 'why_relief'),
    (_HER, 'her'), (_HER_WHY, 'why_her'), (_REASON, 'why'), (_WHAT, 'what'), (_SAID, 'said'),
    (_SOURCE, 'source'), (_TOGETHER, 'together'), (_WHY_WAIT, 'waiting'), (_WHY_HEAR, 'curious'),
    (_HEAR, 'hear'), (_ANGRY, 'angry'),
)
_REQUESTS = (
    (_ASK, 'ask'), (_READY, 'ready'), (_HOLD, 'hold'), (_SHARE, 'share'),
    (_TEASE, 'tease'), (_BACK, 'back'),
)


def joy_topic(question, previous):
    """Quick gate only. The caller checks the actual time and topic boundaries."""
    return len(question) <= 72 and ('好消息' in question or any(_TOPIC.search(q) for q in previous[-9:]))


def _plain(raw):
    return raw.strip().rstrip('。！？!?~～呀啊啦哦 ')


def _opening(raw):
    text = short_statement(raw)
    parts = re.split(r'[，,。 ]+', text, maxsplit=1)
    wait = len(parts) == 2 and bool(_HOLD.fullmatch(parts[-1]))
    lead = parts[0] if wait else text
    if _NEWS.fullmatch(lead):
        order = NewsOrder(thought=bool(re.search(r'想(?:第一个|先)', lead)))
        return _News('news', '今天' in lead, waiting=wait, order=order)
    if disclosed_feeling(lead) in ('开心', '高兴'):
        return _News('mood', '今天' in lead, waiting=wait)
    return None


def _step(raw):
    if len(raw) > 100:
        return ''
    q = _plain(raw)
    for pattern, name in _FOLLOWUPS:
        if pattern.fullmatch(q):
            return name
    if mood_reason(raw):
        return 'reason'
    text = short_statement(raw)
    if text:
        if ask_now(raw):
            return 'ask'
        for pattern, name in _REQUESTS:
            if pattern.fullmatch(text):
                return name
    return order_turn(q, text) or guess_turn(q, text)


@dataclass
class _News:
    """Facts reconstructed for this question only. No free-form reply is kept."""

    opening: str
    today: bool
    detail: str = ''
    explains: bool = False
    waiting: bool = False
    order: NewsOrder = field(default_factory=NewsOrder)
    guess: NewsGuess = field(default_factory=NewsGuess)
    offered: bool = False
    wanted: bool = False
    ticket_kind: str = ''
    writing: WritingDetails = field(default_factory=WritingDetails)

    def update(self, kind, raw, before):
        if kind == 'share':
            self.offered = '让你' in raw
        elif kind in ('hold', 'no_guess', 'tease'):
            self.waiting = True
        elif kind == 'ask':
            self.waiting = False
        else:
            return self.order.update(kind, raw, _plain(before))
        return kind

    def advance(self, raw, previous_reply, reply):
        """Keep a prior turn only if the object and speaker still fit."""
        kind = _step(raw)
        if self.opening == 'detail' and kind and kind not in _FACT_QUESTIONS:
            return False
        kind = self.update(kind, raw, previous_reply)
        if not kind:
            return bool(self.continue_detail(raw) if self.detail else self.add_detail(raw))
        if kind in ('guess', 'again'):
            if self.detail or (kind == 'again' and not self.guess.tried):
                return False
            self.guess.attempt(raw, reply, kind == 'again')
        if kind in ('hit', 'miss'):
            if not self.guess.value or self.guess.verdict or self.detail or self.guess.reviewing:
                return False
            self.guess.verdict = kind
            if self.guess.confirmed:
                self.detail = self.guess.value
                self.explains = self.guess.reason
                self.waiting = False
        if kind in ('basis', 'sure', 'guessed', 'score', 'unrevealed', 'round', 'count_tries'):
            if not self.guess.tried:
                return False
            self.guess.reference(kind, _plain(raw))
        if kind == 'did':
            return bool(self.about_detail(kind, _plain(raw)))
        if kind in _TICKET_QUESTIONS:
            return '票' in self.detail
        if kind in ('angry', 'back') and not self.waiting:
            return False
        if kind == 'hear':
            self.wanted = bool(_WANTED.fullmatch(short_statement(reply)))
        return kind != 'yes'

    def add_detail(self, text):
        if self.detail:
            return False
        correction = self.guess.value and _REVEAL.fullmatch(short_statement(text))
        if correction:
            text = correction['fact']
        if self.opening == 'news' and text.startswith('是我'):
            text = text[1:]
        if done := completed_task(text):
            self.detail = done['fact']
            self.explains = bool(done['link'])
        else:
            linked = re.match(r'(?:是?因为|其实是)[，, ]*', text)
            self.detail, self.ticket_kind = personal_ticket(text[linked.end():] if linked else text)
            self.explains = bool(self.detail and linked)
        if self.detail:
            if correction:
                self.guess.verdict = 'miss'
            self.waiting = False
        return bool(self.detail)

    def continue_detail(self, raw):
        if '票' not in self.detail:
            return self.writing.followup(raw, self.detail)
        detail, kind = more_about_ticket(raw, self.detail)
        if not detail:
            return ''
        self.detail, self.ticket_kind = detail, kind
        return '他刚告诉你票的细节。用“原来是”开头，轻快地重复他刚补充的那几个字就停。'

    def reaction(self, kind):
        if cue := self.order.reaction(kind):
            return cue, {}
        if self.detail:
            if '票' in self.detail:
                cue = '他告诉你票到手了。你替他高兴。用“你拿到票”开头，说到“我也高兴”就停。'
            elif kind == 'why_her' and self.detail.startswith('终于'):
                cue = '让你替他高兴的，是听他说出“终于”那一下。用“听你说”开头，用“我都松了口气”收尾。'
            else:
                cue = '你替他高兴。用“我替你”开头，接他做完的事。只说这点高兴。'
            return cue, {'他刚说自己': self.detail}
        if self.opening == 'mood':
            if kind == 'why_her':
                return '你听他亲口说自己开心，就已经跟着开心了。只说这一点，用“光听你说”起头。', {}
            return '就凭他一句开心，你跟着高兴了。用“我也跟着”开头，说自己也开心，一句短感叹。', {}
        return '他有好消息跟你说。只说你很高兴他愿意跟你分享。', {}

    def ticket_followup(self, kind, text):
        """A question about a different transaction is not another disclosure."""
        if kind == 'go':
            return '你想听他回来讲。只说“我想听你回来讲呀”。'
        if kind == 'companion':
            return '他没说和谁去。只答“和谁去你还没说呀”。'
        if kind == 'ticket_source':
            if self.ticket_kind:
                return '他想问你怎么知道票种。只说“你刚才告诉我的呀”。'
            return '他还没说票种。只说“我还不知道是什么票呢”。'
        if kind == 'ask_kind':
            if self.ticket_kind:
                return f'只说“你刚说是{self.ticket_kind}呀”。'
            return '他还没说票种。只说“我也正好奇呢”。'
        if kind == 'ticket':
            if self.ticket_kind:
                return f'只说“你说的是{self.ticket_kind}”。'
            return '他说买到了票，没说是什么票。只答“什么票你还没说呢”。'
        if kind == 'count':
            count = re.search(r'[一两三四五六七八九十]张', self.detail)
            if not count:
                return '他说过拿到票，没说几张。只答“几张你还没说呢”。'
            got = _TICKETS.fullmatch(text)['got']
            if not got or got + '到' in self.detail:
                return f'只说“你说的是{count.group()}”。'
        if kind == 'holder':
            if _TICKET_HOLDER.fullmatch(text)['got'] + '到' in self.detail:
                return '他自己说拿到了票。只说“是你呀”。'
            return '他还没说有人这样拿到票。只答“这个你还没说呢”。'
        if kind == 'also_got':
            return '拿到票的是他。只说“我没有呀”。'
        return ''

    def about_detail(self, kind, text):
        if kind == 'relay':
            return '你不能替他转告别人。只说“我没法替你传话呀”。'
        if kind == 'did' and self.detail:
            who = _DID.fullmatch(text)
            if (who['verb'] or who['action']) == '写完' and finished_writing(self.detail):
                return self.writing.author(who['item'], self.detail)
            if ((who['verb'] or who['action']) in self.detail
                    and (not who['item'] or who['item'] in self.detail)):
                return '他亲口说自己做的。只答“是你呀”。'
        if '票' in self.detail:
            if cue := self.ticket_followup(kind, text):
                return cue
        if kind == 'for' and (self.detail or self.opening == 'mood'):
            return '他想知道你是在替谁开心。只答“替你高兴呀”。'
        return ''

    def replied_joyfully(self, said):
        if _JOY.fullmatch(said) or _CAUGHT.fullmatch(said) or _ALSO.fullmatch(said):
            return True
        if self.order.thought and _THOUGHT.fullmatch(said):
            return True
        if self.detail:
            # She may echo the task, omitting a modifier but keeping action and object.
            echo = re.fullmatch(r'我替你(?:高兴|开心)[，, ]+(.+)', said)
            if echo and echo[1] in (self.detail, re.sub('很长的|特别长的|很难的', '', self.detail)):
                return True
        match = _CONGRATS.fullmatch(said)
        return bool(match and match['action'] in self.detail
                    and (match['what'] or '').lstrip('那') in self.detail)

    def follow_reaction(self, kind, before):
        """Short replies like 'me too?' need the words she actually used."""
        said = short_statement(before)
        relief = _RELIEF.fullmatch(said)
        if relief and self.detail.startswith('终于') and relief['action'] in self.detail:
            if kind == 'who_relief':
                return '刚才说自己松了口气的是你。只说“是我呀”。'
            if kind == 'my_relief':
                return '他没说过自己松了口气。只说“你没说，是我呀”。'
            if kind in ('why_relief', 'why'):
                return '你听到他说“终于”，才替他松了口气。只说“就因为你那句终于呀”。'
        if not self.replied_joyfully(said):
            return ''
        if kind == 'more':
            if self.detail:
                return '你自己想的是跟他庆祝。只说想和他击掌，用“我还想”开头。'
            return '刚才他愿意告诉你自己的心情，这让你很高兴。只说“你愿意和我说，我就挺开心的”。'
        if self.opening == 'mood':
            if kind == 'check_joy':
                return '他亲口说开心，你也跟着开心。只答“嗯，我也跟着开心啦”。'
            if kind == 'both':
                return '他亲口说开心，你也跟着开心。用“我们俩”起头，说你跟着他一起高兴，一小句。'
            if kind == 'me':
                return '他亲口说开心。只说“你也开心呀”。'
            if kind == 'soon' and not self.detail:
                return '他还没说原因，你就跟着他开心起来。听他亲口说一句开心就够了。只说这一点，不超过十二个字。'
        return ''

    def recall(self, kind, raw):
        """Keep the reported news distinct from an explanation for a mood."""
        if self.guess.confirmed:
            if kind == 'what' or (kind == 'said' and '为什么' not in raw):
                return ListenerFact('刚才确认你猜中的事', self.detail).prompt()
            if kind == 'reason' and self.explains:
                if mood_reason(raw)['when'] == '今天' and not self.today:
                    return '', {}
                return ListenerFact('刚才确认过的开心原因', self.detail).prompt()
        if kind == 'said' and self.detail:
            if self.opening == 'news':
                return ListenerFact('刚才分享的好消息', self.detail).prompt()
            if self.explains:
                return ListenerFact('刚才开心的原因', self.detail).prompt()
            if '为什么' in raw:
                if '没说' in raw:
                    cue = '他只提到自己做过的事。用“你只说”开头，复述他刚才那件事。'
                    return ListenerFact('刚才提到的事', self.detail, cue).prompt()
                return '他还没说原因。只说“你还没说呢”。', {}
        if kind == 'said' and not self.detail:
            if self.opening == 'news':
                return '他还没说是什么。只说“你还没说呢”。', {}
            return '他还没说原因。只说“你还没说呢”。', {}
        if kind == 'reason':
            ask = mood_reason(raw)
            if ask['when'] == '今天' and not self.today:
                return '', {}
            if self.explains:
                return ListenerFact((ask['when'] or '刚才') + ask['feeling'] + '的原因', self.detail).prompt()
            return '他还没说原因。只说“你还没告诉我呢”。', {}
        if kind == 'what' and self.opening == 'news':
            if self.detail:
                return ListenerFact('刚才分享的好消息', self.detail).prompt()
            return '他只说有好消息，还没说是什么。只答这一点，用“你还没”开头。', {}
        return '', {}

    def invitation(self, kind, can_ask):
        """Wanting to hear the news and being invited to ask are independent."""
        if kind == 'share':
            if self.offered:
                return '他把一点开心传给你了。你乐意收下。用“我收下”开头，轻快地应他一声，几个字。'
            return '他愿意把开心传给你。轻声谢谢他肯和你分享，一句就好。'
        if kind == 'check_heard' and self.waiting and self.wanted:
            return '你想听也愿意等。只答“想听呀，我在等你说呢”。'
        if kind == 'waiting' and self.waiting:
            return '你很好奇，也愿意等他自己开口。用“我等你”开头，说在等他自己讲，几个字。'
        if kind == 'no_guess':
            return '你现在就不猜了。答应他，轻轻松松的几个字。'
        if kind == 'tease':
            return '他故意卖关子，你也不急。用“那我就等”开头，答应等他自己说，几个字。'
        if kind == 'angry' and self.waiting and not self.detail:
            return '他担心让你等会惹你生气。只说“我没生气呀”。'
        if kind in ('ready', 'back') and self.waiting and not self.detail:
            return '他准备说了。用“我听着”开头，轻快地应一声，几个字。'
        if kind == 'hold':
            return '他想先保密。你愿意等，轻快地答应他，五个字。'
        if kind == 'ask' and self.detail and can_ask:
            if '票' in self.detail and not self.ticket_kind:
                return '你想知道他买到的是什么票。只问“什么票呀”。'
            return '他已经说了好消息。你想知道他打算怎么庆祝，问这一句就好。'
        if not self.detail:
            if kind == 'ask' and can_ask:
                if self.opening == 'news':
                    return '他刚说有个好消息。现在可以问了，只问“什么好消息呀”。'
                return '他刚说自己有点开心。只问“有什么好事呀”。'
            if kind == 'hear' and self.waiting:
                return '让他听你说你还是想知道，也愿意等。只答“想呀，我等你说”。'
            if kind == 'hear':
                return '让他听你大大方方应一声想听，几个字。'
            if kind == 'curious':
                return '你想听是因为好奇。只说“我好奇你遇到什么好事了呀”。'
        return ''

    def answer(self, kind, raw, before, can_ask):
        if cue := self.about_detail(kind, _plain(raw)):
            return cue, {}
        if kind == 'count' and '票' in self.detail:
            got = _TICKETS.fullmatch(_plain(raw))['got']
            cue = f'他刚才没说{got}了几张。用“你说的是”开头，只复述刚才他原来的说法。'
            return ListenerFact('刚才说自己', self.detail, cue).prompt()
        if kind == 'own':
            return _OWN_NOW, {}
        if cue := self.order.answer(kind, _plain(raw)):
            return cue, {}
        if kind == 'source' and '我' not in raw and self.guess.value and not self.detail:
            kind = 'basis'
        if cue := self.guess.answer(kind, self.detail, self.opening == 'mood', _plain(raw)):
            return cue, {}
        if kind == 'private':
            return '你不会把他刚告诉你的事转告别人。只说“嗯，我不转告”。', {}
        if kind in ('why', 'why_her') and self.order.thought and _THOUGHT.fullmatch(short_statement(before)):
            return '他有好事就想到你，愿意和你分享。用“因为你有好事”开头，说到“想到我”就停。', {}
        if kind in ('why', 'together', 'both', 'me', 'more', 'soon', 'check_joy',
                    'who_relief', 'my_relief', 'why_relief'):
            if cue := self.follow_reaction(kind, before):
                return cue, {}
            if kind in ('why', 'together') and self.replied_joyfully(short_statement(before)):
                kind = 'why_her'
            elif kind == 'why' and _CURIOUS.fullmatch(_plain(before)):
                kind = 'curious'
        if kind == 'source' and self.opening == 'mood' and ('今天' not in raw or self.today):
            if '我' in raw or not (self.detail or self.order.mentioned):
                return '他亲口跟你说过他开心。只说“你刚才告诉我的呀”。', {}
        if kind == 'her' and self.offered and '了吗' in raw:
            return '他想让你也开心，这下如愿了。只说“嗯，已经开心啦”。', {}
        if kind in ('her', 'why_her', 'wish', 'first'):
            return self.reaction(kind)
        if kind in ('said', 'what', 'reason'):
            return self.recall(kind, raw)
        return self.invitation(kind, can_ask), {}


def _listening_or_acting(lead):
    return in_script(lead) or any(requests_time_to_finish(t) or re.search(
        r'对戏|接下来是(?:对白|台词|剧本)|我先讲完', t) for t in lead)


def _report(raw):
    """A direct purchase or completed writing supplies facts, never a mood."""
    if '票' in raw:
        detail, kind = personal_ticket(raw)
        if detail:
            return _News('detail', False, detail=detail, ticket_kind=kind)
    if '写完' in raw and (done := completed_task(raw)) and not done['link']:
        return _News('detail', False, detail=done['fact'])
    return None


def _exchange(previous, replies, intact):
    for i in range(len(previous) - 1, -1, -1):
        scene = _opening(previous[i])
        if scene:
            break
    else:
        # A cut could hide a role-play or a request to let him finish.
        if not intact:
            return None
        for i in range(len(previous) - 1, -1, -1):
            scene = _report(previous[i])
            if scene:
                break
        else:
            return None
    if _listening_or_acting(previous[max(0, i - 2):i]):
        return None
    for j in range(i + 1, len(previous)):
        raw = same_question(previous[j], _plain(previous[j]), _plain(previous[j - 1]))
        if not scene.advance(raw, replies[j - 1], replies[j]):
            return None
        if scene.writing.other and scene.opening != 'detail':
            # A different work ends the earlier news. Only the original work can be named again.
            scene = _News('detail', False, detail=scene.detail, writing=scene.writing)
    return scene


def joy_exchange(question, previous, replies, *, can_ask, intact=True):
    if len(previous) != len(replies):
        return '', {}
    if '好消息' in question and (opening := _opening(question)) and not _listening_or_acting(previous[-2:]):
        if opening.waiting:
            return '他有好消息，想先留一会儿。你愿意等。用“好”开头，轻快地答应他，几个字。', {}
        return '他还没说具体内容。想听的你有点期待。用“我”开头，只说这份期待，几个字。', {}
    if not previous:
        return '', {}
    question = same_question(question, _plain(question), _plain(previous[-1]))
    kind = _step(question)
    scene = _exchange(previous, replies, intact)
    if not scene or (scene.opening == 'detail' and kind and kind not in _FACT_QUESTIONS):
        return '', {}
    if kind == 'source' and '我' not in question:
        last = previous[-1]
        if source := scene.writing.time_source(last, replies[-1]):
            return source, {}
        if '票' in scene.detail and (personal_ticket(last)[0] or more_about_ticket(last, scene.detail)[0]):
            return '他刚才告诉你自己拿到票了。只说是他刚才告诉你的，几个字。', {}
    if not kind:
        if scene.detail:
            cue = scene.continue_detail(question)
            return cue.prompt() if isinstance(cue, ListenerFact) else (cue, {})
        if not scene.add_detail(question):
            return '', {}
        if '票' in scene.detail:
            return '票到手了！只说你听到他这句话时的一声欢呼，六个字以内。', {}
        if scene.detail.startswith('终于'):
            return '他终于做到了。真心夸他。用“终于”起头，提到他刚做到的事，说到“真厉害”就停。', {}
        return '他做到了。真心夸他。用“你”开头，说他刚做到的事，说到“真厉害”就停。', {}
    # Permission to ask takes effect for this one question. It is not a habit.
    if kind != 'ask':
        kind = scene.update(kind, question, replies[-1])
    return scene.answer(kind, question, replies[-1], can_ask)
