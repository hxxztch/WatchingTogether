"""Who was asked to call a halt at the credits, within this conversation only."""
from dataclasses import dataclass
import re

from app.ai_turn import QUOTED_SPEECH, without_titles


_END = r'(?:等到|到了?|等|在)?(?:片尾|结尾|这集结束)(?:的时候|时)?[，, ]*'
_LEAD = r'(?:先说好|不过|这回|今天|这次|咱们|我们|今晚|那|就|可|啊|只看这一集){0,3}[，, ]*'
_LIMIT = r'(?:只|就|最多|先)看(?:这)?[一二两三四五六七八九十0-9]{1,2}集[噢哦呀啊啦哟吧，, ]*'
_CHANGED = r'(?:(?:改一下|换一下|改主意了|这次换[我你]负责|换[我你]来)[，, ]*)(?:还是)?'
_VERB = r'(?:拦住?|拦着|提醒|叫住)'
_WHAT = r'(?:一下|一声|停下|别再?看了?|记得停|别点下一集|别看下一集)?'
_ACT = rf'(?:来|负责)?{_VERB}'
_REQUEST = re.compile(
    rf'{_LEAD}(?P<limit>{_LIMIT})?(?P<change>{_CHANGED})?(?P<end>{_END})?'
    rf'(?:(?:你(?:可要|可得|可|要|得|负责|记得|来|帮忙){{0,2}}|记得)?{_VERB}(?P<me>我)'
    rf'|我(?:来|负责|会|记得|可要|就|要){{0,2}}{_VERB}(?P<you>你)){_WHAT}')
_RELEASE = re.compile(
    rf'(?:我(?:又)?改主意[啦了]?[，, ]*)?(?P<end>{_END})?'
    rf'(?:你)?(?:还是|真的|先)?(?:别|不用|不用你|不要|别再|不需要你)(?:再)?{_VERB}我了?')
_QUESTION = re.compile(
    r'(?:那|所以|小八|这一次|这次|这回|原来|之前|刚才|我们|咱们|你还记得|记不记得|说好[了的]?|约好了?|[，, ]){0,7}'
    rf'(?P<end>{_END})?(?:该|是|轮到|到底|到底是|要)?'
    rf'(?:谁(?:该|来|要|负责|给)?{_VERB}谁{_WHAT}|谁(?:来|负责)?喊停|'
    rf'我{_ACT}你{_WHAT}(?:[，, ]*还是你{_ACT}我{_WHAT})?|'
    rf'你{_ACT}我{_WHAT}(?:[，, ]*还是我{_ACT}你{_WHAT})?)'
    r'(?:的|来着|的来着)?')
_STILL = re.compile(rf'(?:那|所以)?(?P<end>{_END})?你(?:还要|还会|是不是还要|还打算){_VERB}我')
_KEEP = re.compile(r'(?:不过|但|但是)?[，, ]*(?:之前|原来|先前|先)?(?:说好|约好|商量好)的集数(?:还是)?没(?:有)?改')
_HOLD = re.compile(r'(?:我|咱)(?:们|俩|们俩)总得有一?个(?:人)?(?:能)?忍住')
_RELUCTANT = re.compile(r'(?:(?:真|万一|要是|那)?(?:看到最精彩的地方|到时候|看到一半)?[，, ]*你'
                        r'(?:到时候|也|会|还|真){0,3}舍得(?:停|关)|(?:要是你|你要是)(?:到时候)?也?舍不得(?:停|关))')
# Intervening talk about a different engagement must not cancel the original
# one. A fresh shared offer, a withdrawal, and instructions to forget it do.
_INVALID = re.compile(r'作废|反悔|开玩笑|闹着玩|当我没说|说着玩|不算了?|换人|换成[听玩唱]|不想看了|别管我了|'
                      r'(?:约好|我们|咱们|那次|一起|看).{0,22}(?:取消|不看了)|(?:不让|没让|没叫|不用).{0,6}(?:提醒|拦)|'
                      r'片尾.{0,12}(?:提醒|拦|喊停).{0,6}(?:同学|同桌|朋友|室友|[他她])')
_MOVIE = re.compile(r'剧情|电影里|片子里|片中的|片里|故事里|主角|警察|反派|角色')
_BRIDGE = re.compile(r'我就知道|我猜也是|好[呀啊的吧]|嗯+|你也舍不得|那就这么说定了|好嘛')


@dataclass(frozen=True)
class CreditTurn:
    event: str
    explicit: bool


def credit_turn(raw):
    """Match a complete utterance. Never look inside a film title or reported speech."""
    if not raw or len(raw) > 95 or '\n' in raw or '\r' in raw:
        return None
    text = raw.strip().rstrip('。！!~～… ')
    question = text.endswith(('？', '?', '吗', '呢', '么'))
    line = text.rstrip('吗呢。？！!?呀啊吧啦~～ ')
    if not line or QUOTED_SPEECH.search(line):
        return None
    if not question:
        if event := _REQUEST.fullmatch(line):
            role = 'her' if event['me'] else 'listener'
            return CreditTurn(role, bool(event['end'] or event['limit']))
        if event := _RELEASE.fullmatch(line):
            return CreditTurn('release', bool(event['end']))
        if _KEEP.fullmatch(line):
            return CreditTurn('keep', False)
    if _RELUCTANT.fullmatch(line):
        return CreditTurn('feeling', False)
    if _HOLD.fullmatch(line):
        return CreditTurn('hold', False)
    if event := _STILL.fullmatch(line):
        return CreditTurn('still', bool(event['end']))
    if event := _QUESTION.fullmatch(line):
        if '谁' in line or question or '还是' in line or line.endswith('来着'):
            return CreditTurn('who', bool(event['end'] or '停下' in line))
    return None


def no_longer_applies(raw):
    return _INVALID.search(without_titles(raw))


def about_the_scene(raw):
    return _MOVIE.search(without_titles(raw))


def credit_bridge(raw):
    return _BRIDGE.fullmatch(raw.strip().rstrip('。！？!?呀啊吧呢吗 '))


def credit_reply(event, previous=''):
    """The two roles are always stated from Yachiyo's perspective in the cue."""
    if event == 'hold':
        return '他怕两个人都忍不住。你想跟他一起忍。只说一起忍，带点笑意。' if previous != 'release' else ''
    if event == 'feeling':
        if previous == 'release':
            return ''
        return '他问你自己的舍不得。你会很想看下去，可约定好了你会忍住。用“我也”起头，简短。'
    if event == 'keep':
        return '他仍按原先的集数看。只说你懂了，用“嗯”开头，简短。' if previous == 'release' else ''
    if event in ('her', 'listener', 'release'):
        if event == 'release':
            return '他已改主意。只说这次听他的，答应不拦。用“好”起头，简短。'
        if event == 'her':
            return '他怕自己顺手点开下一集。只在对话里答应到片尾你来喊停。用“好”开头，只说你来喊停。'
        return '只在对话里说好到片尾他来喊停。你乐意让他提醒。用“那就”开头，简短。'
    if previous == 'release':
        return '他已经撤回了提醒。尊重他的意思。只说你不会拦他了，几个字。'
    if previous == 'her':
        return '说好到片尾由你来提醒听众。直接说你负责喊停。用“这次我”开头，几个字。'
    if previous == 'listener':
        return '由听众来提醒你。只告诉他是他负责拦着你。用“你负责”开头，只答谁拦谁。'
    return ''
