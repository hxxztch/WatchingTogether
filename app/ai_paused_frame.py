"""A viewer talking about a paused frame. No connection to player controls."""
from dataclasses import dataclass
import re

from app.ai_perception import VISUAL_SOURCE, screen_question
from app.ai_sharing import short_statement
from app.ai_turn import QUOTED_SPEECH


_FILM = r'(?:视频|电影|动画|片子|短片|影片|画面|录像|进度条)'
_NUMBER = r'(?:[0-9]{1,3}|[零〇一二两三四五六七八九十百]{1,5})'
_TIME = rf'(?:[0-9]{{1,3}}[:：][0-5][0-9](?:[:：][0-5][0-9])?|(?:{_NUMBER}分(?:钟)?)?{_NUMBER}秒(?:钟)?)'
_START = re.compile(
    rf'(?:(?:刚才|刚刚|现在|刚刚好)[，, ]*)?我(?:刚才|现在|刚刚|刚|已经)?'
    rf'(?:把(?:这[部个段])?{_FILM}|看(?:这[部个段])?{_FILM}(?:时|的时候)?[，, ]*)'
    rf'(?:暂?停在了?|停到了?|定格在了?)(?P<time>{_TIME})(?:那里|这儿|那儿|这里)?')
_CORRECT = re.compile(
    rf'(?:不对|等下|等一下|我记错了|我说错了|刚才说错了|我看错了)[，, ]*(?:是|其实是|应该是|我停在了?)'
    rf'(?P<time>{_TIME})')
_HOLD = re.compile(r'(?:先|你|暂时|现在|还|[，, ]){0,3}(?:别|不要)(?:按|点|按下|给我按)?(?:播放|继续播放|播放键|往下放|动进度条)')
_DISCUSS = re.compile(
    r'(?:先|就|我|只|是|想|跟你|和你|[，, ]){0,6}(?:聊聊|聊一下|说说|讨论一下|聊一聊)(?:这|那)一?(?:帧|幕|个画面|段画面)(?:吧|就好)?')
_FRAME = re.compile(
    r'(?:(?:画面|镜头|视频)(?:里|中)的?|这一帧(?:里|中)?[，, ]*)'
    r'(?P<gone>那个人|人|男孩|女孩|小孩|主角|演员|猫|狗|鸟|小猫|小狗|车|火车|船|灯|雨|雪|风)'
    r'(?:都|明明|已经|刚刚|早就){0,2}(?:走|走远|走过去|离开|消失|跑远|跑掉|飞走|飞远|开走|开过去|开远|熄|灭|停|关)了'
    r'[，, ]*(?P<left>影子|倒影|脚印|足迹|灯光|雨滴|光|水波|波纹|涟漪|烟|门|窗帘|尾灯|树叶|椅子|秋千)'
    r'(?:却|居然|竟然)?还(?:留|映|印|挂|落|停)?在'
    r'(?:门上|墙上|地上|路上|墙角|窗户上|玻璃上|水面上?|雪地里|那里|这儿|原地|动|晃|摇|摇晃|飘|闪|发亮|亮着)?')
_STUCK = re.compile(r'我(?:一开始|刚才|起初|差点|本来)?还?以为(?:是)?(?:画面|视频|播放器|网络)?(?:卡住|卡|停住|没动|卡顿|暂停)了')
_OPINION = re.compile(r'(?:那|所以|你|[，, ]){0,4}(?:觉得|怎么看(?:这一?[幕帧])?|觉得怎么样)(?:呢|呀|啊|吗)?')
_FUTURE = re.compile(
    r'(?:那|所以|[，, ]){0,2}你(?:能|会)?(?:知道|知不知道|看得到|看见)(?:下一秒|下一帧|接下来|下一幕)'
    r'(?:会|要)?(?:发生什么|怎么样|是什么|发生了什么|有什么|演什么|怎样)(?:吗|呢|呀|啊)?')
_NOT_YET = re.compile(r'我(?:也|自己|都|又|还|根本){0,3}没(?:有)?(?:往下看|接着看|看到后面|继续看|看下一秒|看完)')
_POSITION = re.compile(
    r'(?:那|所以|你(?:还)?(?:记得|知道)|[，, ]){0,3}我(?:刚才|刚刚|之前)?(?:说|说过|说我)?'
    rf'(?:把{_FILM})?(?:暂?停在|停到|定格在)(?:了)?(?:哪儿|哪里|几分几秒|多少秒|什么位置|哪个位置|什么时间|哪一秒)'
    r'(?:吗|呢|呀|啊|来着)?')
_RESUME = re.compile(
    r'(?:那|好|好啦|行|[，, ]){0,3}我(?:现在|自己|就|先|还是){0,3}(?:接着看|继续看|往下看|自己看|按播放)(?:了|吧|去|去了)?')


def _text(raw):
    if len(raw) > 72 or '\n' in raw or QUOTED_SPEECH.search(raw):
        return ''
    return raw.strip().rstrip('。？?!！…~～ ')


def frame_followup(question):
    text, line = _text(question), short_statement(question)
    return bool((text and any(p.fullmatch(text) for p in (_OPINION, _FUTURE, _POSITION, VISUAL_SOURCE)))
                or (line and any(p.fullmatch(line) for p in (
                    _HOLD, _CORRECT, _DISCUSS, _FRAME, _STUCK, _NOT_YET, _RESUME))))


@dataclass
class _Frame:
    position: str = ''
    description: str = ''

    def remember(self, raw):
        text, line = _text(raw), short_statement(raw)
        if self.position and (change := _CORRECT.fullmatch(line)):
            self.position = change['time']
            return True
        if _FRAME.fullmatch(line):
            self.description = line
            return True
        return bool(screen_question(text) or _HOLD.fullmatch(line) or _DISCUSS.fullmatch(line)
                    or _STUCK.fullmatch(line) or _OPINION.fullmatch(text) or _FUTURE.fullmatch(text)
                    or _NOT_YET.fullmatch(line) or _POSITION.fullmatch(text) or VISUAL_SOURCE.fullmatch(text))


def _context(previous):
    frame = None
    for raw in previous:
        line = short_statement(raw)
        if start := _START.fullmatch(line):
            frame = _Frame(start['time'])
        elif frame and not frame.remember(raw):
            frame = None
        elif not frame and _DISCUSS.fullmatch(line):
            frame = _Frame()
        elif not frame and _FRAME.fullmatch(line):
            frame = _Frame(description=line)
    return frame


def frame_turn(question, previous, *, can_ask=True):
    line = short_statement(question)
    if _START.fullmatch(line):
        if can_ask:
            return '他暂停了视频。只问为什么停在这里，温柔一点，用“怎么”开头。', {}
        return '他主动停在了这一帧。你也有点好奇，先等他往下讲。只应一声。', {}
    if not frame_followup(question):
        return '', {}
    text = _text(question)
    frame = _context(previous)
    if _DISCUSS.fullmatch(line) and (frame or '我' in line):
        return '他想聊这一帧。你很乐意，等他描述。只说一句好。', {}
    if _FRAME.fullmatch(line):
        return '他讲的镜头里，前后有个反差。你很喜欢。只把那个反差点出来。', {}
    if not frame:
        return '', {}
    if frame.position and _CORRECT.fullmatch(line):
        return '他改了刚才说的时间。轻快地应一声，复述这次的时间。', {}
    if _HOLD.fullmatch(line):
        return '先不往下放，他想在这一帧停一会儿。只说好。你没操作播放器。', {}
    if frame.description and _STUCK.fullmatch(line):
        return '你理解他。用“换我”起头，说换你也会这么想。十个字。', {}
    if frame.description and _OPINION.fullmatch(text):
        return ('随口说个比喻。想象他描述里留下来的东西像在做什么，十来个字。',
                {'他描述的这一帧': frame.description})
    if _FUTURE.fullmatch(text):
        return '你还没看下一帧。你也不知道。只说不知道，三四个字。', {}
    if _NOT_YET.fullmatch(line):
        return '你不催他。说慢慢看，几个字。', {}
    if frame.position and _POSITION.fullmatch(text):
        return '他问自己刚才说过的时间。用“你说”起头，照抄他给的时间。', {'他讲的暂停位置': frame.position}
    if VISUAL_SOURCE.fullmatch(text) and (frame.description or frame.position):
        return '你没看到画面。用“是你”起头，说是他告诉你的。', {}
    if _RESUME.fullmatch(line):
        return '他要自己接着看了。轻快地答应他，一个字。', {}
    return '', {}
