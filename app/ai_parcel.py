"""A parcel can contain one half of a pair. Suggesting a reply is not sending it."""
from dataclasses import dataclass
import re

from app.ai_sharing import refers_to_contact, short_statement
from app.ai_turn import QUOTED_SPEECH


_PEER = r'(?:妹妹|弟弟|姐姐|哥哥|朋友|同学|室友|同桌|妈妈|爸爸|外婆|奶奶|爷爷|同事)'
_BOX = r'(?:小?包裹|快递|小?盒子|小?纸箱)'
_ITEM = r'(?:手套|袜子|毛线袜|耳环|耳坠|耳钉|耳机|筷子|球鞋|鞋子?|拖鞋|靴子|袖套|护腕)'
_WHO = rf'(?:他|她|我?{_PEER})'
_OPEN = re.compile(
    rf'(?:(?:今天|刚才|昨天|早上|下午)[，, ]*)?我(?:今天|刚刚?|刚才|昨天|早上|才|终于){{0,2}}'
    rf'(?:收到|拿到|取回)(?:了(?:一?[个件])?|一?[个件])(?:我?(?P<sender>{_PEER})(?:给我)?(?:寄来|寄给我|寄回来)的)?{_BOX}')
_FROM = re.compile(rf'(?:这个|这件|{_BOX}|原来|其实|[，, ]){{0,3}}是我?(?P<sender>{_PEER})(?:给我)?寄(?:给我|来|回来|过来)的')
_GUESS = re.compile(
    rf'(?:那|你|来|[，, ]){{0,3}}猜(?:猜|一下|一猜)?(?:{_BOX})?里(?:面)?(?:装|放|藏)?(?:着|了|的)?'
    r'(?:是|有)?(?:什么|啥)(?:东西|呀|啊|呢|吧)?')
_CONTENT = re.compile(
    rf'(?:其实|猜错了|不对|{_BOX}|里(?:面)?|[，, ]){{0,4}}(?:是|装着|装了|有|放着|只有)'
    r'(?P<lost>(?:我|我把)?(?:以前|上次|之前|上回|原来|不小心)?(?:落|忘|留|丢)在(?:老家|家里|学校|宿舍|那儿|她家|他家)的)?'
    rf'(?P<number>一只|一双|一对|一副|两只|一根)(?P<item>{_ITEM})')
_JUST = re.compile(rf'(?:真的|还|就|确实|[，, ]){{0,2}}(?:只有|就|只寄了)(?P<number>一只|一根)(?P<item>{_ITEM})?')
_OTHER = re.compile(
    r'你(?:是不是|难道|该不会)?(?:又|还|就)?(?:想|要)问(?:我)?另一(?P<unit>只|根)(?:在|去)哪(?:里|儿)?了?[吗吧呢]*')
_LOCATION = re.compile(
    rf'(?:其实|对了|[，, ]){{0,3}}另(?:外)?一(?P<unit>只|根)(?P<item>{_ITEM})?(?:原来|一直|还|就|都|本来){{0,3}}'
    r'在(?P<where>我这里|我这儿|我手上|我身边|我这边|我手里|我的包里|我家|我自己这儿)')
_WHERE = re.compile(
    rf'(?:那|所以|[，, ]){{0,3}}另一(?P<unit>只|根)(?P<item>{_ITEM})?(?:原来|之前|一直)?在哪(?:里|儿)?(?:呢|呀|来着)?')
_PAIR = re.compile(
    r'(?:这下|就|终于|现在|总算|又|也|才|刚好|正好|[，, ]){0,5}(?:凑|配|合)(?:齐|够|成|回)(?:了)?'
    r'(?P<pair>一双|一对|一副)了?')
_RECEIVED = (rf'(?:所以|那|刚才|[，, ]){{0,2}}(?P<who>{_WHO})?(?:到底|当时|这次|实际|刚才)?'
             rf'(?:寄给我|给我寄|寄来|寄回来|寄过来)(?:的|了)?')
_WHAT = re.compile(_RECEIVED + r'(?:是)?(?:什么|啥)(?:来着|呢|呀)?')
_ASK = re.compile(
    _RECEIVED + rf'(?P<item>{_ITEM})?(?:是|有)?'
    r'(?:(?P<a>一只|一根|一副|一双|一对|两只)[，, ]*还是(?P<b>一只|一根|一副|一双|一对|两只)|几只|几根|多少)(?:呢|呀|啊|来着)?')
_NOW = re.compile(rf'(?:那|所以|我|现在|手上|一共|加起来|[，, ]){{1,5}}(?:是|有|算是)?(?:几只|几根|一只还是一双)(?P<item>{_ITEM})?(?:了|呢|呀|来着)?')
_THANKS = re.compile(
    rf'我(?:想|打算|得|准备|还是想)(?:给|回|跟|向)(?P<who>{_WHO})(?:回|说|道|发)?'
    r'(?:一?句|一?声|个)?(?:谢谢|谢|谢谢你|感谢)')
_DRAFT = re.compile(
    r'(?:那|能不能|可以|你|请|小八|[，, ]){0,4}(?:帮我|替我|给我)(?:想|写|拟)(?:一?句)(?:话|谢谢|道谢的话|感谢的话)?'
    r'(?:[，, ]*(?:别太(?:郑重|正式|客气|严肃|肉麻)|随意一点|轻松点|简单点|口语一点|短一点|自然点))?[吧吗呀啊]*')
_SEND_SELF = re.compile(
    r'(?:好|行|嗯|那|就|这句|这一句|这条|消息|用这句|[，, ]){0,7}我(?:就|来)?自己(?:来)?(?:回|发|发出去|发给她|发给他)')


def _text(raw):
    if len(raw) > 70 or '\n' in raw or QUOTED_SPEECH.search(raw):
        return ''
    return raw.strip().rstrip('。！!？?…~～ ')


def parcel_followup(raw):
    q, line = _text(raw), short_statement(raw)
    return bool((q and any(p.fullmatch(q) for p in (_ASK, _WHAT, _WHERE, _NOW, _OTHER, _GUESS, _DRAFT)))
                or (line and any(p.fullmatch(line) for p in (_FROM, _CONTENT, _JUST, _LOCATION, _PAIR, _THANKS, _SEND_SELF))))


@dataclass
class _Parcel:
    sender: str = ''
    item: str = ''
    number: str = ''
    together: str = ''
    other: str = ''
    thanking: bool = False

    def one(self, match):
        return (self.number in ('一只', '一根') and self.number.endswith(match['unit'])
                and match.groupdict().get('item') in (None, self.item))

    def step(self, raw):
        """Stop at the first unrelated or conflicting statement."""
        q, line = _text(raw), short_statement(raw)
        if origin := _FROM.fullmatch(line):
            if self.item or (self.sender and origin['sender'] != self.sender):
                return ''
            self.sender = origin['sender']
            return 'from'
        if _GUESS.fullmatch(q) and not self.item:
            return 'guess'
        if not self.item and (content := _CONTENT.fullmatch(line)):
            self.item, self.number = content['item'], content['number']
            return 'return' if content['lost'] else 'item'
        if not self.item:
            return ''
        if just := _JUST.fullmatch(line):
            return 'one' if just['number'] == self.number and just['item'] in (None, self.item) else ''
        if (asking := _OTHER.fullmatch(q)) and self.one(asking) and not self.other:
            return 'curious'
        if (other := _LOCATION.fullmatch(line)) and self.one(other):
            self.other = other['where']
            return 'other'
        if (where := _WHERE.fullmatch(q)) and self.one(where):
            return 'where'
        if self.other and (found := _PAIR.fullmatch(line)):
            self.together = found['pair']
            return 'pair'
        if ask := _ASK.fullmatch(q) or _WHAT.fullmatch(q):
            if ask['who'] and not refers_to_contact(ask['who'], self.sender):
                return ''
            if ask.re is _WHAT:
                return 'what'
            return 'count' if ask['item'] in (None, self.item) else ''
        if (now := _NOW.fullmatch(q)) and self.together and now['item'] in (None, self.item):
            return 'now'
        if (thanks := _THANKS.fullmatch(line)) and refers_to_contact(thanks['who'], self.sender):
            self.thanking = True
            return 'thanks'
        if self.thanking and _DRAFT.fullmatch(q):
            return 'draft'
        return ''


def _parcel(previous):
    item = None
    for raw in previous:
        line = short_statement(raw)
        if first := _OPEN.fullmatch(line):
            item = _Parcel(first['sender'] or '')
        elif item:
            if not item.step(raw):
                item = None
        elif origin := _FROM.fullmatch(line):
            # The opening can have scrolled out of view; require the
            # identification of the contents before using a sender alone.
            item = _Parcel(origin['sender'])
    return item


def parcel_turn(question, previous, *, can_ask=True):
    line = short_statement(question)
    if found := _OPEN.fullmatch(line):
        if can_ask and not found['sender']:
            return '听众说收到了一个包裹。直接问他是谁寄来的。', {}
        return '他收到一个小包裹了，轻轻感叹一声。', {}
    if not previous or not parcel_followup(question):
        return '', {}
    if (_SEND_SELF.fullmatch(line) and len(previous) >= 2 and _DRAFT.fullmatch(_text(previous[-1]))
            and _THANKS.fullmatch(short_statement(previous[-2]))):
        return '他把消息留给自己发。轻轻应个好，一个字。', {}
    box = _parcel(previous)
    if not box or not (step := box.step(question)):
        return '', {}
    if step == 'from':
        if can_ask:
            return f'听到是他{box.sender}寄来的包裹。你想知道里面装着什么，只问这一句。', {}
        return '你有点期待他打开包裹的那一刻。用“我也”起头，只说你也开始期待了。', {}
    if step == 'guess':
        return '他在邀你猜包裹里的东西。猜一样随身用的小物件。用“我猜”起头，十个字以内。', {}
    if step == 'return':
        return '他原来落下的东西被寄回来了。你也松了口气。只说终于找回来了。', {}
    if step == 'item':
        return '他揭晓包裹里是什么了。只就这件东西感叹一句。', {}
    if step == 'one':
        return '让你有点意外的是数量。只重复这个数，带一点惊讶。', {'寄来的是': box.number + box.item}
    if step == 'curious':
        return '他猜到你想问什么了。用“被你”开头，承认猜中了。', {}
    if step == 'other':
        return '你刚刚才知道另一件在哪儿。只说原来如此，三四个字。', {}
    if step == 'where':
        if box.other:
            return '他告诉过你另一件在哪儿。用“在你”起头，只说那个地方。', {'另一件的位置': box.other}
        return '他还没说另一件在哪儿。你不知道，先别猜。', {}
    if step == 'pair':
        return '终于凑好一对了，你跟着开心起来。用“这下”起头，说终于齐了。', {'他凑齐了': box.together + box.item}
    if step == 'count':
        return f'他问寄给他的数量。用“{box.number}”开头，只报数量。', {'这次寄来': box.number + box.item}
    if step == 'what':
        return '他问收到的是哪件东西。只答寄来的东西。', {'这次寄来': box.number + box.item}
    if step == 'now':
        total = '两根' if box.number == '一根' else '两只'
        return f'现在有{total}。只说总数，几个字。', {'现在合起来': box.together + box.item}
    if step == 'thanks':
        return '他准备给寄包裹的人道谢。你赞成。短短回应一下，不用替他写。', {}
    facts = {'他收到': box.number + box.item, '寄件人': '他的' + box.sender}
    if box.together:
        facts['他终于凑齐了'] = box.together + box.item
    return '他要发给寄包裹的人。只写一句简短的感谢消息，带上收到的东西，用“谢谢”开头。', facts
