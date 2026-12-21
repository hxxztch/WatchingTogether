"""GUI-thread bridge for local commands. No model response or private note enters it."""
from time import monotonic
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QTimer, Signal, Qt
from PySide6.QtWidgets import QFileDialog, QMessageBox

from app.ai_actions import clock_text
from app.room_share import parse_share


class AssistantActions(QObject):
    finished = Signal(str)
    ROOM_ACTIONS = ('create', 'join', 'invitation', 'leave')

    def __init__(self, owner, dialog):
        super().__init__(dialog)
        self.owner = owner
        self.pending = ''
        self.target_room = ''
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self._check)
        owner._player.media_load_failed.connect(self._media_failed)
        owner._media_task.failed.connect(self._media_failed)

    def confirm(self, text):
        prompt = QMessageBox(self.parent())
        prompt.setTextFormat(Qt.PlainText)
        prompt.setWindowTitle('确认本机操作')
        prompt.setText(text)
        prompt.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
        prompt.setDefaultButton(QMessageBox.Cancel)
        prompt.button(QMessageBox.Yes).setText('确认')
        prompt.button(QMessageBox.Cancel).setText('取消')
        return prompt.exec() == QMessageBox.Yes

    def run(self, action):
        """Return immediate feedback. Only observed state changes finish an async operation."""
        owner = self.owner
        if owner._closing:
            return '客户端正在关闭。'
        if action.kind == 'room':
            if not owner._room_code:
                return '目前没有加入房间。'
            return ('当前房间号是 ' if owner._room_ready else '正在恢复房间 ') + owner._room_code + '。'
        if action.kind == 'position':
            player = owner._player
            if player.is_loading:
                return '视频还在加载。'
            if player.duration <= 0:
                return '目前没有可读取进度的视频。'
            return f'{"播放中" if player.is_playing else "已暂停"}　{clock_text(player.position)} / {clock_text(player.duration)}'
        if self.pending:
            return '上一个操作还在进行中。'
        if action.kind == 'join_help':
            return ('输入“加入房间 1234”，将数字换成你的房间号。' if owner._room_panel.mode.currentIndex() == 2
                    else '请在“加入房间”后粘贴完整的房间邀请。')
        if action.kind in self.ROOM_ACTIONS:
            return self._room(action)
        if action.kind in ('play', 'pause', 'file', 'url'):
            return self._media(action)
        return '没有执行这个操作。'

    def _room(self, action):
        owner = self.owner
        panel = owner._room_panel
        kind = action.kind
        current = owner._room_code
        if kind == 'leave':
            if not current:
                return '目前没有加入房间。'
            if owner._rooms.host is not None:
                host = owner._rooms.host
                if not self.confirm(f'你是房主。离开会解散房间 {current}，其他成员也会离开。确定离开吗？'):
                    return '已取消离开。'
                if host is not owner._rooms.host or current != owner._room_code:
                    return '房间状态已变化，没有执行离开。'
            owner._on_leave_room()
            return self._watch('leave', 8, '正在离开房间…')
        if current:
            return '你已在房间 ' + current + '。请先离开，再创建或加入其他房间。'
        if owner._sharing.busy() or owner._rooms.host is not None:
            return '房间正在连接，请稍后再试。'
        name = panel.get_name()
        if not name:
            return '请先在个人中心保存昵称，再创建或加入房间。'
        mode = panel.mode.currentIndex()
        self.target_room = ''
        invite = None
        if kind == 'invitation':
            try:
                invite = parse_share(action.value)
            except ValueError:
                return '请只粘贴一份完整、有效的房间邀请。'
            self.target_room = invite.room
            prompt = f'以 {name} 加入房间 {invite.room}？\n连接地址　{invite.public_address}'
        elif kind == 'join':
            if len(action.value) != 4:
                return '房间号需要四位数字。'
            if mode != 2:
                return '当前连接方式需要完整邀请。只有原服务器模式可以只输入四位房间号。'
            self.target_room = action.value
            prompt = f'以 {name} 加入已配置服务器的房间 {action.value}？'
        else:
            mode = {'公共通道': 0, '异地': 0, '局域网': 1, '原服务器': 2}.get(action.value, mode)
            prompt = f'以 {name} 创建房间？\n连接方式　{panel.mode.itemText(mode)}'
        network = owner._network
        server = panel.get_server_url()
        if invite is None and mode == 2:
            try:
                parts = urlsplit(server)
                if parts.scheme not in ('ws', 'wss') or not parts.hostname or parts.port == 0:
                    raise ValueError()
            except ValueError:
                return '请先在房间页检查原服务器地址。'
            if network._ws is not None and network.url != server:
                return '当前连接和设置的服务器不一致，请先在房间页刷新连接。'
            prompt += '\n服务器　' + parts.hostname
        if not self.confirm(prompt):
            return '已取消，房间没有变动。'
        if (owner._closing or owner._room_code or owner._rooms.host is not None or owner._sharing.busy()
                or network is not owner._network or panel.get_name() != name
                or (invite is None and mode == 2 and panel.get_server_url() != server)):
            return '房间连接或昵称已变化，请重新操作。'
        if invite is not None:
            owner._sharing.join_confirmed(invite, name)
        elif kind == 'join':
            owner._switch_page(2)
            panel._room_input.setText(action.value)
            owner._on_join_room(action.value, name)
        else:
            owner._switch_page(2)
            panel.mode.setCurrentIndex(mode)
            owner._on_create_room(name)
        return self._watch(kind, 100, '正在创建房间…' if kind == 'create' else '正在加入房间…')

    def _media(self, action):
        owner = self.owner
        player = owner._player
        if owner._room_code and not owner._room_ready:
            return '正在恢复房间，暂时无法同步播放。'
        if player.is_loading or owner._media_task.deadline.isActive():
            return '视频还在加载，请稍等。'
        kind = action.kind
        if kind == 'play' and player.duration <= 0:
            kind = 'file'
        if kind in ('pause', 'play'):
            if player.duration <= 0:
                return '现在没有可以暂停的视频。'
            if player.is_playing == (kind == 'play'):
                return '已经在播放了。' if kind == 'play' else '已经暂停了。'
            if kind == 'play':
                owner._switch_page(1)
            owner._on_toggle_play()
            return self._watch(kind, 5, '正在切换播放状态…')
        room = owner._room_code
        if kind == 'file':
            path, _ = QFileDialog.getOpenFileName(self.parent(), '选择要播放的视频', '',
                                                  '视频文件 (*.mp4 *.mkv *.avi *.flv *.webm *.mov *.m3u8)')
            if not path:
                return '已取消选择视频。'
            if room and not self.confirm(f'播放此视频会向房间 {room} 同步加载信息，包含文件路径。继续吗？'):
                return '已取消播放。'
        else:
            url = action.value
            if not url:
                return '请在“播放”后粘贴完整的视频网址。'
            try:
                parts = urlsplit(url)
                if (parts.scheme not in ('http', 'https') or not parts.hostname or parts.username is not None
                        or parts.password is not None or parts.port == 0):
                    raise ValueError()
            except ValueError:
                return '视频地址无效，请检查网址。'
            scope = f'\n会向房间 {room} 同步加载信息，包含视频链接。' if room else ''
            if not self.confirm(f'从 {parts.netloc} 打开网页视频？' + scope):
                return '已取消播放。'
        if owner._closing or owner._room_code != room or (room and not owner._room_ready):
            return '房间已变化，没有打开视频。'
        owner._switch_page(1)
        if kind == 'file':
            owner._on_load_file(path)
        else:
            owner._on_load_url(url)
        return self._watch(kind, 75, '正在打开视频…')

    def _watch(self, kind, seconds, message):
        self.pending = kind
        self.deadline = monotonic() + seconds
        self.timer.start()
        return message

    def _media_failed(self, *_):
        if self.pending in ('file', 'url', 'play'):
            self._finish('视频没能打开，请检查文件或链接。')

    def stop_observing(self):
        self.timer.stop()
        self.pending = ''

    def _finish(self, text):
        self.stop_observing()
        self.finished.emit(text)

    def _check(self):
        owner = self.owner
        if not self.pending or owner._closing:
            self.timer.stop()
            return
        if monotonic() >= self.deadline:
            return self._finish('还没有确认操作结果，请查看房间或播放器状态。')
        if self.pending == 'leave':
            if not owner._room_code and not owner._room_panel._in_room:
                return self._finish('已离开房间。')
        elif self.pending in self.ROOM_ACTIONS:
            if owner._room_ready and owner._room_code:
                if self.target_room and owner._room_code != self.target_room:
                    return self._finish('当前房间和目标房间不一致，请检查房间页。')
                code = owner._room_code
                if self.pending == 'create':
                    host = owner._rooms.host
                    if host and not owner._room_panel.invitation.text():
                        if owner._rooms.loading is not None:
                            return
                        return self._finish(f'已创建房间 {code}，但邀请链接暂不可用，请查看房间页。')
                    return self._finish(f'已创建房间 {code}。')
                return self._finish(f'已加入房间 {code}。')
            if not owner._sharing.busy() and owner._rooms.host is None and not owner._room_code:
                return self._finish('没有连上房间，操作可能已取消。请检查房间页的连接状态。')
        else:
            player = owner._player
            if not owner._media_task.deadline.isActive() and not player.is_loading and player.duration > 0:
                if self.pending in ('file', 'url') and owner._room_code:
                    return self._finish('视频已加载，播放状态跟随房间。')
                if self.pending == 'pause' and not player.is_playing:
                    return self._finish('已暂停。')
                if self.pending != 'pause' and player.is_playing:
                    return self._finish('正在播放。')
