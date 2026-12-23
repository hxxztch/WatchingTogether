"""Parse only direct, single user commands. Model output is never executable."""
from dataclasses import dataclass
import re

from app.ai_calls import COMMAND_START


@dataclass(frozen=True)
class Action:
    kind: str
    value: str = ''


_PREFIX = re.compile(COMMAND_START + r'(?:麻烦你?|请你?)?(?:帮我|给我|替我)?\s*')
_CREATE = re.compile(r'(?:创建|新建|开|建)(?:一?个|一间)?(局域网|公共通道|异地|原服务器)?(?:房间|房)')
_JOIN = re.compile(r'(?:加入|进入|进)(?:房间号?|房号)?[：:#\s]*([0-9]+)(?:号房间|房间|号房)?')
_INVITE = re.compile(r'(?:wss?|watchingtogether)://', re.I)
_COMMANDS = {
    'leave': ('退出房间', '离开房间', '退出当前房间', '离开当前房间', '退房', '退房间'),
    'room': ('查看房间号', '房间号', '当前房间号', '房间号是多少', '我在哪个房间', '现在在哪个房间', '我在房间里吗'),
    'join_help': ('加入房间', '进入房间', '进房间'),
    'play': ('播放', '继续播放', '恢复播放', '播放视频', '继续播放视频', '开始播放', '继续放', '播放当前视频'),
    'pause': ('暂停', '暂停播放', '暂停视频', '暂停一下', '暂停一下视频', '把视频暂停', '先暂停'),
    'file': ('打开本地视频', '播放本地视频', '选择本地视频', '打开视频文件', '播放本地文件'),
    'url': ('打开网页视频', '播放网页视频', '打开视频链接', '播放视频链接'),
    'position': ('播放进度', '播放到哪了', '播放到哪里了', '现在播到哪了', '视频播放到哪了', '现在播放到哪了'),
}


def parse_action(message):
    raw = _PREFIX.sub('', message.strip(), count=1)
    if _INVITE.search(raw):
        # Even a malformed or quoted invitation must not reach the provider.
        direct = re.match(r'^(?:加入|进入|进)(?:这个|此)?(?:房间)?[：:\s]*', raw)
        if direct:
            target = raw[direct.end():]
            if target.startswith('【超时空会夜机 · 房间邀请】') or _INVITE.match(target):
                return Action('invitation', target)
        return Action('private_link')
    url = re.fullmatch(r'(?:打开|播放)(?:视频链接|视频)?[：:\s]*(https?://\S+)', raw, re.I)
    if url:
        return Action('url', url[1].rstrip('。'))
    if raw.startswith(('播放', '打开')) and re.search(r'[a-zA-Z]:[\\/]|://|\\\\', raw):
        return Action('invalid_media')
    command = raw.rstrip('。！!')
    if command.endswith('吧'):
        command = command[:-1].strip()
    create = _CREATE.fullmatch(command)
    if create:
        return Action('create', create[1] or '')
    join = _JOIN.fullmatch(command)
    if join:
        return Action('join', join[1])
    for kind, forms in _COMMANDS.items():
        candidate = command.rstrip('？?') if kind in ('position', 'room') else command
        if candidate in forms:
            return Action(kind)
    return None


def clock_text(seconds):
    seconds = max(0, int(seconds))
    return f'{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}'
