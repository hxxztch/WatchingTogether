"""Real two-client test on loopback only, temporary settings, no model or public tunnel."""
import asyncio
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import queue
import sys
import tempfile
import threading
import time
import traceback
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'windows'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.runtime import configure_runtime
configure_runtime()

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from app import config, hosting
from app.ui.ai_assistant import AIAssistantDialog
from app.ui.ai_actions import AssistantActions
from app.ui.main_window import MainWindow
from server import Server
from websockets.asyncio.server import serve as ws_serve


@contextmanager
def media_endpoint(media):
    class Video(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = media.read_bytes()
            self.send_response(200)
            self.send_header('Content-Length', str(len(payload)))
            self.send_header('Content-Type', 'video/x-yuv4mpeg')
            self.end_headers()
            try:
                self.wfile.write(payload)
            except ConnectionError:
                pass

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(('127.0.0.1', 0), Video) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}/sample.y4m'
        finally:
            server.shutdown()
            thread.join(5)


@contextmanager
def legacy_server():
    ready = queue.Queue()

    async def listen():
        async with Server() as server:
            async with ws_serve(server.handle, '127.0.0.1', 0, close_timeout=.25) as listener:
                done = asyncio.Event()
                ready.put((asyncio.get_running_loop(), done, listener.sockets[0].getsockname()[1]))
                await done.wait()

    thread = threading.Thread(target=lambda: asyncio.run(listen()), daemon=True)
    thread.start()
    loop, done, port = ready.get(timeout=5)
    try:
        yield f'ws://127.0.0.1:{port}'
    finally:
        loop.call_soon_threadsafe(done.set)
        thread.join(5)
        assert not thread.is_alive()


def main():
    app = QApplication([])
    failures = []
    windows = []
    dialogs = []

    def report(kind, value, tb):
        failures.append(kind.__name__)
        traceback.print_exception(kind, value, tb)
    sys.excepthook = report

    def wait(condition, stage, seconds=12):
        deadline = time.monotonic() + seconds
        while not condition():
            app.processEvents()
            assert not failures, failures
            assert time.monotonic() < deadline, stage
            time.sleep(.015)
        app.processEvents()
        assert not failures, failures

    def client(name):
        window = MainWindow()
        windows.append(window)
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.show()
        window._switch_page(2)
        window._shell.profile.nickname.setText(name)
        assert window._shell.profile.save_name()
        settings = window._shell.settings
        assert settings.assistant_owner is window
        dialog = AIAssistantDialog(settings, owner=settings.assistant_owner)
        dialogs.append(dialog)
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        return window, dialog

    def say(dialog, message, expected):
        dialog.message.setPlainText(message)
        dialog.send_button.click()
        assert not dialog.worker and not dialog.history
        wait(lambda: not dialog.local_actions.pending, expected)
        assert expected in dialog.status.text(), (expected, dialog.status.text())

    serve = hosting.serve
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        stack.enter_context(patch.object(config, 'CONFIG_PATH', str(Path(tmp) / 'config.json')))
        stack.enter_context(patch.object(hosting, 'serve', lambda handler, host, *a, **kw:
                                         serve(handler, '127.0.0.1', *a, **kw)))
        stack.enter_context(patch('app.ui.room_share.RoomShareController.check'))
        stack.enter_context(patch('app.ui.settings.SettingsPage.check_updates'))
        stack.enter_context(patch('app.tunnel.PublicTunnel.start', side_effect=AssertionError('public tunnel')))
        address = stack.enter_context(legacy_server())
        api = stack.enter_context(patch('app.ui.ai_assistant.complete', side_effect=AssertionError('model called')))
        stack.enter_context(patch.object(QMessageBox, 'warning', return_value=QMessageBox.Ok))
        original_confirm = AssistantActions.confirm
        approval = stack.enter_context(patch('app.ui.ai_actions.AssistantActions.confirm', return_value=True))
        media = Path(tmp) / 'assistant.y4m'
        media.write_bytes(b'YUV4MPEG2 W160 H160 F25:1 Ip A1:1 C420jpeg\n' +
                          (b'FRAME\n' + bytes([160]) * 25600 + bytes([128]) * 12800) * 500)
        try:
            owner, first = client('owner')
            first.actions_button.menu().actions()[1].trigger()
            assert first.message.toPlainText() == '加入房间 '
            first.actions_button.menu().actions()[0].trigger()
            assert first.message.toPlainText() == '加入房间 '
            first.message.clear()
            for choice in (QMessageBox.Cancel, QMessageBox.Yes):
                QTimer.singleShot(0, lambda: app.activeModalWidget().button(choice).click())
                assert original_confirm(first.local_actions, '临时测试') == (choice == QMessageBox.Yes)
            say(first, '暂停视频', '没有可以暂停')
            say(first, '播放 https://bad:123456/video', '地址无效')
            say(first, '播放 https://user:pass@example.invalid/video', '地址无效')
            with patch.object(owner._room_panel, 'get_name', return_value=''):
                say(first, '创建房间', '保存昵称')
            with patch.object(QFileDialog, 'getOpenFileName', return_value=('', '')):
                say(first, '播放视频', '已取消')
            say(first, '加入房间 1234', '完整邀请')
            say(first, '建个局域网房间', '已创建房间')
            assert owner._room_ready and owner._rooms.host.lan
            say(first, '当前房间号？', owner._room_code)
            say(first, '创建房间', '请先离开')
            host = owner._rooms.host
            invitation = hosting.make_invitation(f'ws://127.0.0.1:{host.port}{host.guest_path}', owner._room_code)
            guest, second = client('guest')
            say(second, invitation, '邀请链接不会发给模型')
            approval.return_value = False
            say(second, '加入房间 ' + invitation, '已取消')
            assert not guest._room_ready
            approval.return_value = True
            say(second, '八千代，帮我加入房间 ' + invitation, '已加入房间')
            wait(lambda: owner._room_panel._member_list.count() == 2, 'two clients')
            assert guest._room_code == owner._room_code
            assert host.guest_path not in second.transcript.toPlainText()
            print('PASS: two clients created and joined a temporary room', flush=True)
            with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(media), '')):
                for dialog in dialogs:
                    say(dialog, '播放本地视频', '视频已加载')
            # Opening media intentionally preserves the room clock. Establish
            # a known playing state for both clients before exercising pause.
            owner._network.send({'type': 'play', 'position': 3})
            wait(lambda: all(w._player.is_playing and w._player.position > 2 for w in windows), 'initial room play')
            say(first, '暂停播放', '已暂停')
            wait(lambda: not guest._player.is_playing, 'remote pause')
            say(first, '暂停播放', '已经暂停')
            say(first, '播放进度', '00:00:')
            say(first, '继续播放', '正在播放')
            wait(lambda: guest._player.is_playing, 'remote resume')
            print('PASS: mpv load, pause, progress and synchronized resume', flush=True)
            approval.return_value = False
            say(first, '离开房间', '已取消')
            assert owner._room_ready and guest._room_ready
            approval.return_value = True
            say(second, '离开房间', '已离开')
            assert not guest._room_ready and owner._room_ready
            say(first, '离开房间', '已离开')
            wait(lambda: not owner._rooms.stopping_hosts, 'host shutdown')
            assert not owner._room_ready
            for window in windows:
                window._room_panel.mode.setCurrentIndex(2)
                window._room_panel._server_input.setText(address)
            say(first, '创建房间', '已创建房间')
            number = owner._room_code
            assert len(number) == 4
            wrong = '1000' if number != '1000' else '1001'
            say(second, '加入房间 ' + wrong, '没有连上')
            assert not guest._room_ready and not guest._room_code
            say(second, '加入房间 ' + number, '已加入房间')
            assert guest._room_ready and guest._room_code == number
            say(second, '离开房间', '已离开')
            say(first, '离开房间', '已离开')
            print('PASS: legacy four-digit room, rejected wrong number, joined correct room', flush=True)
            with patch('app.media_resolver.MediaResolver.resolve', side_effect=ValueError('resolver failed')):
                say(first, '播放 https://example.invalid/movie.mp4?private=abc', '视频没能打开')
                assert 'private=abc' not in first.transcript.toPlainText()
            with media_endpoint(media) as url, patch('app.media_resolver.MediaResolver._resolve_ytdlp', return_value=None):
                say(first, '播放视频链接 ' + url, '正在播放')
                assert owner._player._player.path == url
                wait(lambda: owner._player.position > .1, 'direct URL playback')
                assert url not in first.transcript.toPlainText()
                owner._player.stop()
            print('PASS: rejected bad URL resolver result and played local HTTP stream', flush=True)
            api.assert_not_called()
            print('PASS: host cancellation, guest leave, host leave, no API or invitation in transcript', flush=True)
        finally:
            for dialog in dialogs:
                dialog.close()
            for window in windows:
                window._rooms.cancel()
            wait(lambda: not any(w._rooms.stopping_hosts for w in windows), 'cleanup')
            for window in windows:
                window.close()
            app.processEvents()


if __name__ == '__main__':
    main()
