"""Main application window."""
import logging
from pathlib import Path
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QSplitter, QMessageBox,
    QApplication, QLabel, QPushButton, QFileDialog,
)
from PySide6.QtCore import Qt, QEvent, QTimer, QRect, QPoint
from PySide6.QtGui import QIcon

from app.player import MpvWidget
from app.network import NetworkClient
from app.playback import PlaybackController
from app.ui.media_session import MediaSession
from app.ui.catalog import CatalogController
from app.ui.chat_upload import ChatUpload, chat_payload
from app.ui.room_panel import RoomPanel
from app.ui.controls import ControlsBar
from app.ui.danmaku import DanmakuOverlay
from app.version import CLIENT_NAME
from app.diagnostics import record_action
from app.ui.shell import DesktopShell, MiniPlayer, WARM_STYLE, label

logging.basicConfig(level=logging.INFO)

_ASSETS = Path(__file__).resolve().parents[2] / "assets"


class MainWindow(QMainWindow):
    def __init__(self, legacy_autoconnect=False):
        super().__init__()
        self.setWindowTitle(CLIENT_NAME)
        self.resize(1440, 900)
        self.setMinimumSize(1120, 720)
        self.setStyleSheet(WARM_STYLE)
        self.setWindowIcon(QIcon(str(_ASSETS / "app_icon.ico")))

        self._room_code = ""
        self._closing = False
        self._shutdown_complete = False
        self._quit_after_close = False
        self._room_ready = False
        self._my_name = ""

        from app.ui.text_menus import install_edit_menus
        install_edit_menus()
        self._room_panel = RoomPanel()
        self._emoji_popup = None
        self._upload = ChatUpload(self)
        self._upload.prepared.connect(self._on_chat_image)
        self._upload.feedback.connect(self._room_panel.set_status)
        from app.room_controller import RoomController
        self._rooms = RoomController(self)
        self._room_panel.cancel_requested.connect(self._rooms.cancel)
        self._room_panel.lan_address.currentIndexChanged.connect(self._rooms.update_lan_invitation)
        self._room_panel.create_requested.connect(self._on_create_room)
        self._room_panel.join_requested.connect(self._on_join_room)
        self._room_panel.leave_requested.connect(self._on_leave_room)
        self._room_panel.chat_message.connect(self._on_chat)
        self._room_panel.emoji_requested.connect(self._choose_emoji)
        self._room_panel.refresh_connection.connect(self._reconnect_network)
        self._controls = ControlsBar()
        self._controls.bili_login_requested.connect(self._on_bili_login)
        self._controls.bili_logout_requested.connect(self._on_bili_logout)
        self._controls.danmaku_sent.connect(self._on_chat)
        self._controls.play_toggled.connect(self._on_toggle_play)
        self._controls.seek_requested.connect(self._on_seek)
        self._controls.volume_changed.connect(self._player_volume)
        self._controls.file_selected.connect(self._on_load_file)
        self._controls.url_submitted.connect(self._on_load_url)
        self._controls.stop_requested.connect(self._on_stop)
        self._restore_bili_login()
        self._controls.fullscreen_toggled.connect(self._on_fullscreen)
        self._controls.subtitle_requested.connect(self._choose_subtitle)
        self._controls.subtitle_undo_requested.connect(self._undo_subtitle)

        self._network = self._make_network(self._room_panel.get_server_url())
        if legacy_autoconnect:
            self._room_panel.mode.setCurrentIndex(2)
            self._network.start()

        self._player = MpvWidget()
        self._playback = PlaybackController(
            self._player, lambda message: self._catalog.room.send_control(message), self._room_panel.set_status)
        self._player.media_ready.connect(self._sync_loaded_media)
        self._player.duration_changed.connect(self._sync_loaded_media)
        self._media = MediaSession(self._player, self._controls, self._room_panel.set_status, self)
        self._catalog = CatalogController(self)
        self._media.opened.connect(self._media_opened)
        self._media.stopped.connect(self._clear_surface)
        self._player.subtitles_changed.connect(self._controls._subtitle_undo.setEnabled)
        self.setAcceptDrops(True)
        self._progress_timer = QTimer(self, interval=50, singleShot=True)
        self._progress_timer.timeout.connect(self._paint_progress)
        self._player.position_changed.connect(self._on_position)
        self._player.playback_started.connect(lambda: self._controls.set_playing(
            self._player.has_media or self._player.is_loading))
        self._player.playback_paused.connect(lambda: self._controls.set_playing(False))

        self._danmaku = DanmakuOverlay(self)
        self._catalog.playback.indicator_changed.connect(
            lambda text: self._danmaku.show_buffer(text, cover=not self._catalog.playback.stalled))
        self._controls.danmaku_visibility_changed.connect(self._danmaku.set_enabled)
        self._chat_images_supported = False
        self._chat_gifs_supported = False
        self._chat_large_images_supported = False
        self._danmaku.track(self._player)

        center = QWidget()
        hlayout = QHBoxLayout(center)
        hlayout.setContentsMargins(0, 0, 0, 0)
        hlayout.setSpacing(0)

        left = QWidget()
        left.setObjectName("roomCard")
        l2 = QVBoxLayout(left)
        l2.setContentsMargins(0, 0, 0, 0)
        side_content = QWidget()
        self._right_content = side_content
        side_content.setObjectName('sideContent')
        side_content.setStyleSheet('#sideContent { background: #fff; }')
        side_layout = QVBoxLayout(side_content)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(0)
        side_layout.addWidget(self._controls.media_panel)
        self._media_fold = QPushButton('收起视频功能  ▴')
        self._media_fold.setCheckable(True)
        self._media_fold.setToolTip('收起登录、音轨、分 P 和字幕功能，为聊天腾出空间')
        self._media_fold.toggled.connect(self._fold_media_details)
        side_layout.addWidget(self._media_fold)
        side_layout.addWidget(self._room_panel, 1)
        # Only chat history scrolls. An outer scroll area uses the wrapped
        # labels' preferred height and pushes the chat composer off-screen.
        l2.addWidget(side_content)
        left.setFixedWidth(300)

        right = QWidget()
        r2 = QVBoxLayout(right)
        r2.setContentsMargins(0, 0, 0, 0)
        r2.setSpacing(0)
        r2.addWidget(self._player, stretch=1)
        self._video_layout = r2
        # A translucent owned tool window composites over mpv's native HWND.
        # A regular sibling QWidget would blend against Qt's backing store,
        # hiding the video behind a solid rectangle on Windows.
        self._controls.setParent(self, Qt.Tool | Qt.FramelessWindowHint)
        self._controls.setAttribute(Qt.WA_TranslucentBackground, True)
        self._controls.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._controls.setObjectName("controlsBar")
        self._controls.setAttribute(Qt.WA_StyledBackground, True)
        self._controls.setStyleSheet(WARM_STYLE + "\n#controlsBar { background: transparent; border: none; }")
        self._player_container = right

        s = QSplitter(Qt.Horizontal)
        s.addWidget(right)
        s.addWidget(left)
        s.setChildrenCollapsible(False)
        s.setStretchFactor(0, 1)
        s.setStretchFactor(1, 0)
        s.setSizes([1000, 280])
        self._splitter = s
        hlayout.addWidget(s)
        self._left_panel = left
        self._pip = MiniPlayer(self)
        self._controls.media_title_changed.connect(self._pip.refresh_title)
        self._pip.return_requested.connect(lambda: self._switch_page(1))
        self._empty_stage = QWidget(right)
        self._empty_stage.setObjectName("emptyStage")
        self._empty_stage.setAttribute(Qt.WA_StyledBackground, True)
        self._empty_stage.setStyleSheet("#emptyStage { background: #f0f1f2; border-top-left-radius: 14px; border-top-right-radius: 14px; }")
        empty_layout = QVBoxLayout(self._empty_stage)
        empty_layout.setContentsMargins(28, 28, 28, 28)
        empty_layout.addStretch()
        mark = QLabel()
        mark.setPixmap(self.windowIcon().pixmap(64, 64))
        empty_layout.addWidget(mark, alignment=Qt.AlignCenter)
        empty_layout.addSpacing(16)
        empty_layout.addWidget(label("银幕就绪，等你开场", "heading"), alignment=Qt.AlignCenter)
        empty_layout.addWidget(label("打开一部影片，再邀请朋友一起看。", "subtle"), alignment=Qt.AlignCenter)
        empty_layout.addSpacing(16)
        open_row = QHBoxLayout()
        open_row.addStretch()
        self._empty_open = QPushButton("打开本地视频")
        self._empty_open.setObjectName("primary")
        self._empty_open.clicked.connect(self._controls._on_open_file)
        self._empty_url = QPushButton("粘贴视频链接")
        self._empty_url.clicked.connect(self._controls._on_url_dialog)
        self._empty_catalog = QPushButton("打开影视库")
        self._empty_catalog.clicked.connect(lambda: self._catalog_button.setChecked(True))
        open_row.addWidget(self._empty_open)
        open_row.addWidget(self._empty_url)
        open_row.addWidget(self._empty_catalog)
        open_row.addStretch()
        empty_layout.addLayout(open_row)
        empty_layout.addStretch()
        self._shell = DesktopShell(self, center)
        self._catalog.playback.changed.connect(self._shell.refresh_status)
        self._catalog_button = QPushButton("影视库")
        self._catalog_button.setCheckable(True)
        self._catalog_button.toggled.connect(self._show_catalog)
        self._catalog.panel.collapse.clicked.connect(lambda: self._catalog_button.setChecked(False))
        self._shell.theatre_header.layout().insertWidget(2, self._catalog_button)
        self._queue_button = QPushButton(self._catalog.queue_view.caption())
        self._queue_button.clicked.connect(lambda: self._switch_page(5, queue=True))
        self._shell.theatre_header.layout().insertWidget(3, self._queue_button)
        self._shell.settings.exit_requested.connect(self._exit_for_update)
        self._room_panel.sticker_added.connect(self._refresh_sticker_library)
        self._shell.page_requested.connect(self._switch_page)
        self.setCentralWidget(self._shell)

        self._surface_timer = QTimer(self, interval=0, singleShot=True)
        self._surface_timer.timeout.connect(self._position_controls)
        self._fs_timer = QTimer(self)
        self._fs_timer.setSingleShot(True)
        self._fs_timer.timeout.connect(self._hide_fs_controls)
        self._fs_mouse_timer = QTimer(self)
        self._fs_mouse_timer.timeout.connect(self._check_fs_mouse)
        self._fs_mouse_timer.start(100)
        self._controls_hide_delay = 1800

        from app.ui.room_share import RoomShareController
        self._sharing = RoomShareController(self)
        app = QApplication.instance()
        if app:
            app.installEventFilter(self)

    def _make_network(self, url):
        network = NetworkClient(url, recovery_timeout=90 if self._rooms.integrated else None)
        network.signals.connected.connect(self._on_connected)
        network.signals.disconnected.connect(self._on_disconnected)
        network.signals.message_received.connect(self._on_message)
        network.signals.error_occurred.connect(self._on_net_error)
        network.signals.latency_updated.connect(self._on_latency)
        return network

    def _reconnect_network(self, url: str):
        """Stop current connection and reconnect to a new server URL."""
        self._room_panel.set_status("正在连接...", "#FFD54F")
        if hasattr(self, '_network') and self._network:
            if not self._network.stop():
                self._room_panel.set_status("连接仍在关闭，请稍后重试", "#f44336")
                return False
            self._network.deleteLater()
        self._clear_room()
        self._network = self._make_network(url)
        self._network.start()
        return True

    def _player_volume(self, vol):
        if hasattr(self, "_player"):
            self._player.set_volume(vol)

    def _on_stop(self):
        self._catalog.queue.stop()
        self._catalog.room.detach()
        self._catalog.playback.reset()
        self._media.stop()

    def _return_surface(self):
        self._danmaku.track(None)
        self._pip.hide()
        self._pip.body.removeWidget(self._player)
        self._video_layout.insertWidget(0, self._player, 1)
        self._player.setUpdatesEnabled(True)
        self._player.show()
        self._player_container.update()

    def _clear_surface(self):
        if self._closing:
            return
        self._progress_timer.stop()
        self._danmaku.show_buffer("")
        self._danmaku.clear()
        self._controls.hide()
        self._controls._vol_popup.hide()
        if self._player.parentWidget() is self._pip:
            self._return_surface()
        self._danmaku.track(self._player)
        self._empty_stage.setGeometry(self._player_container.rect())
        self._empty_stage.show()
        self._empty_stage.raise_()
        self._empty_stage.update()
        self._shell.refresh_status()

    def _show_catalog(self, visible):
        self._switch_page(5 if visible else 1)

    def _on_connected(self):
        if not self._current_network_event() or self._network._stopping.is_set():
            return
        self._rooms.connected()
        self._room_panel.set_status("正在恢复房间..." if self._room_code else "已连接", "#4CAF50")
        self._room_panel.update_server_label(self._room_panel.get_server_url())

    def _on_disconnected(self):
        if not self._current_network_event():
            return
        if self._network._stopping.is_set():
            return
        self._room_ready = False
        self._playback.reset()
        self._catalog.room.disconnected()
        self._room_panel.set_latency(None)
        self._room_panel.set_status("连接中断，正在自动重连...", "#FFD54F")

    def _on_latency(self, milliseconds):
        if not self._current_network_event():
            return
        if self._room_ready:
            self._room_panel.set_latency(milliseconds)

    def _clear_room(self):
        """Discard room-owned UI only on leaving, never on a temporary disconnect."""
        self._catalog.room.reset()
        self._room_code = ""
        self._room_ready = False
        self._playback.reset()
        self._room_panel.set_in_room(False)
        self._upload.cancel()
        self._controls.clear_danmaku()
        self._danmaku.clear()
        if self._emoji_popup is not None:
            self._emoji_popup.close()

    def _apply_room_state(self, state, force=False):
        if self._room_ready:
            state = self._catalog.room.filter_state(state)
            # While the decoder is starved, chasing each periodic snapshot
            # discards data on the way in. Still accept pause and explicit seeks.
            if (self._catalog.room.bound and state and state.get("playing") and not force
                    and self._catalog.playback.stalled and state.get("version") == self._playback.sync.version):
                return
            if not self._media.gateway or self._catalog.room.bound:
                self._playback.apply(state, force=force)

    def _current_network_event(self):
        source = self.sender()
        return source is None or source is self._network.signals

    def _on_net_error(self, err):
        if self._current_network_event() and not self._network._stopping.is_set():
            logging.warning("Network UI error: %s", err)
            self._room_panel.set_status(err, "#f44336")

    def _on_message(self, msg):
        if not self._current_network_event():
            return
        if self._closing or (self._network._stopping.is_set() and msg.get('type') not in ('room_closed', 'left_room')):
            return
        self._rooms.message(msg)
        mtype = msg.get("type", "")
        if (self._catalog.room.number or self._media.gateway) and mtype in ("play", "pause", "seek", "seek_rel"):
            return  # An active catalog timeline is driven only by numbered snapshots.
        if mtype in ("room_created", "room_joined"):
            self._chat_images_supported = bool(msg.get('chat_images'))
            self._chat_gifs_supported = bool(msg.get('chat_gifs'))
            from app.chat_media import MAX_MESSAGE_BYTES
            self._chat_large_images_supported = msg.get('chat_media_bytes') == MAX_MESSAGE_BYTES
            if self._room_code and self._room_code != msg["room"]:
                self._clear_room()
            self._room_code = msg["room"]
            self._room_ready = True
            self._playback.reset()
            self._my_name = msg.get("name", self._my_name)
            self._room_panel.set_in_room(True, self._room_code, msg.get("members", []))
            self._room_panel.set_status(
                ("已恢复房间 " if msg.get("resumed") else "已加入房间 ") + self._room_code,
                "#4CAF50")
            self._catalog.room.joined(msg)
            self._apply_room_state(msg.get("state", {}), force=True)
        elif mtype == "left_room":
            self._clear_room()
            self._room_panel.set_status("已离开房间", "#999")
        elif mtype in ("session_expired", "room_closed"):
            self._clear_room()
            self._room_panel.set_status(msg.get('message', "房主已离开，房间已解散") if mtype == "room_closed" else
                                        "房间已过期或服务端已重启，请重新创建或加入", "#95724f")
        elif mtype == "delivery_failed":
            self._room_panel.add_chat("系统", msg["message"])
        elif mtype == "member_joined":
            self._room_panel.add_chat("系统", msg["name"] + " 加入了")
            self._room_panel.update_members(msg.get("members", []))
        elif mtype == "member_left":
            self._room_panel.add_chat("系统", msg["name"] + " 离开了")
            self._room_panel.update_members(msg.get("members", []))
        elif mtype == "load":
            self._room_panel.add_chat("系统", msg.get("from", "") + " 加载了文件")
        elif mtype == "play":
            target = msg.get("position", 0)
            if abs(target - self._player.position) > 1.0:
                self._player.seek(target)
            self._player.play()
        elif mtype == "pause":
            self._player.pause()
            self._player.set_speed(1.0)
            if "position" in msg:
                self._player.seek(msg["position"])
        elif mtype == "seek_rel":
            self._player.seek_relative(msg.get("delta", 0))
        elif mtype == "seek":
            pos = msg.get("position", 0)
            self._player.seek(pos)
        elif mtype == "chat":
            picture = msg.get('image_large') or msg.get('animation') or msg.get('image')
            self._room_panel.add_chat(msg.get("from", ""), msg.get("message", ""), picture)
            self._danmaku.show_danmaku(msg.get("from", ""), msg.get("message", ""), picture)
        elif mtype == "sync_state":
            if msg.get("room", self._room_code) == self._room_code:
                self._apply_room_state(msg.get("state", {}))
        elif mtype == "error" and not msg.get("catalog"):
            QMessageBox.warning(self, "错误", msg.get("message", ""))

    def _on_create_room(self, name):
        record_action("room.create", mode=self._room_panel.mode.currentIndex())
        self._my_name = name
        if self._room_panel.mode.currentIndex() != 2:
            self._rooms.create(name)
            return
        if self._network._ws is None:
            self._rooms.connect(self._room_panel.get_server_url(), {'type': 'create_room', 'name': name})
            return
        self._network.send({"type": "create_room", "name": name})

    def _on_join_room(self, room, name):
        record_action("room.join", mode=self._room_panel.mode.currentIndex())
        self._my_name = name
        if self._room_panel.mode.currentIndex() != 2:
            self._rooms.join(room, name)
            return
        if self._network._ws is None:
            self._rooms.connect(self._room_panel.get_server_url(), {'type': 'join_room', 'room': room, 'name': name})
            return
        self._network.send({"type": "join_room", "room": room, "name": name})

    def _on_leave_room(self):
        record_action("room.leave")
        if self._rooms.host is not None or self._rooms.integrated:
            self._rooms.cancel()
            return
        self._network.send({"type": "leave_room"})
        self._clear_room()

    def _on_bili_login(self):
        record_action("account.login")
        from app.ui.bili_login_dialog import BiliLoginDialog
        from PySide6.QtWidgets import QDialog
        dialog = BiliLoginDialog(self)
        if dialog.exec() == QDialog.Accepted and dialog.login_result:
            name = dialog.login_result["bili_uname"]
            self._controls.set_bili_status(True, name)
            self._room_panel.set_status("bilibili\u767b\u5f55\u6210\u529f: " + name, "#4CAF50")
        dialog.deleteLater()

    def _on_bili_logout(self):
        record_action("account.logout")
        from app.config import save as _cfg_save
        if not _cfg_save(bili_cookie="", bili_uid="", bili_uname=""):
            message = '退出登录未保存，请检查配置目录的写入权限后重试。'
            self._room_panel.set_status(message, '#b36b4a')
            if hasattr(self, '_shell'):
                self._shell.profile.feedback.setText(message)
            return
        self._media.cancel()
        self._controls.set_bili_status(False)

    def _restore_bili_login(self):
        """Restore bilibili login status from config on startup."""
        try:
            from app.config import load as _cfg_load
            cfg = _cfg_load()
            cookie = cfg.get("bili_cookie", "")
            uname = cfg.get("bili_uname", "")
            if cookie and uname:
                self._controls.set_bili_status(True, uname)
            else:
                self._controls.set_bili_status(False)
        except Exception:
            logging.exception("Could not restore account state")
            self._controls.set_bili_status(False)

    def _on_chat(self, text):
        if self._room_code:
            self._network.send({"type": "chat", "message": text})
            self._room_panel.add_chat("我", text)
            self._danmaku.show_danmaku("我", text)

    def _fold_media_details(self, collapsed):
        self._controls.media_details.setVisible(not collapsed)
        self._media_fold.setText('展开视频功能  ▾' if collapsed else '收起视频功能  ▴')

    def _insert_chat_emoji(self, text):
        self._room_panel._chat_input.insert(text)
        self._room_panel._chat_input.setFocus()

    def _choose_emoji(self):
        from app.ui.chat_images import EmojiPicker
        if self._emoji_popup is not None and self._emoji_popup.isVisible():
            self._emoji_popup.close()
            return
        if self._emoji_popup is not None:
            self._emoji_popup.deleteLater()
        dialog = EmojiPicker(self)
        self._emoji_popup = dialog
        dialog.text_chosen.connect(self._insert_chat_emoji)
        dialog.image_chosen.connect(self._on_chat_image)
        dialog.upload_requested.connect(self._upload.choose)
        chat_list = self._room_panel._chat_list
        input_field = self._room_panel._chat_input
        position = chat_list.mapToGlobal(QPoint(0, 0))
        input_top = input_field.mapToGlobal(QPoint(0, 0)).y()
        screen = self._room_panel._emoji_button.screen().availableGeometry()
        x = max(screen.left(), min(position.x(), screen.right() - dialog.width() + 1))
        y = max(screen.top(), min(input_top - dialog.height() - 6,
                                  screen.bottom() - dialog.height() + 1))
        dialog.move(x, y)
        dialog.show()

    def _refresh_sticker_library(self):
        manager = self._shell.sticker_manager
        manager.browser.reload()
        manager.update_actions()

    def _on_chat_image(self, image, variants=None):
        if not self._room_ready:
            QMessageBox.information(self, '发送图片', '请先加入房间并等待连接恢复。')
            return
        if not self._chat_images_supported:
            QMessageBox.information(self, '发送图片', '此服务器尚不支持图片，请使用 beta0.1.3 或更新版本的房主创建房间。')
            return
        from app.ui.chat_images import image_pixmap
        try:
            image_pixmap(image)
            payload, image, notice = chat_payload(
                image, variants, getattr(self, '_chat_large_images_supported', False),
                self._chat_gifs_supported)
        except ValueError:
            self._room_panel.set_status("图片无法解码，请重新选择。")
            return
        if notice:
            self._room_panel.set_status(notice)
        self._network.send(payload)
        self._room_panel.add_chat('我', '[图片]', image)
        self._danmaku.show_danmaku('我', '[图片]', image)

    def _control_playback(self, action, value=None):
        catalog = self._catalog.room
        if catalog.following and not (catalog.bound and catalog.started):
            self._catalog.panel.message("请等待影片就绪并由房主确认开始。")
            return
        shared = bool(self._room_code) and (catalog.bound or not (catalog.number or self._media.gateway))
        self._playback.control(action, value, in_room=shared, ready=self._room_ready)

    def _on_toggle_play(self):
        self._control_playback("toggle")

    def _on_seek(self, pos):
        self._control_playback("seek", pos)

    def _sync_loaded_media(self):
        if not self._closing and self._player.has_media:
            self._on_position(self._player.position)
        if (self._room_ready and not self._closing
                and (not self._media.gateway or self._catalog.room.bound)):
            self._playback.media_ready()

    def _media_opened(self):
        self._progress_timer.stop()
        self._controls.set_position(0, 0)
        self._danmaku.clear()
        self._empty_stage.hide()
        if self._media.gateway:
            self._playback.reset()
        elif self._room_ready and not self._catalog.room.number:
            self._network.send({"type": "load"})

    def _on_load_file(self, path):
        self._media.open_file(path)

    def _on_load_url(self, url, quality=120):
        self._media.open_url(url, quality)

    def _on_position(self, pos):
        if self._closing or not self._player.has_media:
            return
        # If Qt fell behind, draw only the newest progress value on the next tick.
        self._latest_position = pos
        if not self._progress_timer.isActive():
            self._progress_timer.start()

    def _paint_progress(self):
        if not self._closing and self._player.has_media:
            self._controls.set_position(self._latest_position, self._player.duration)

    def _on_hotkey(self, action):
        if action in ("left", "right"):
            self._control_playback("seek_rel", -5.0 if action == "left" else 5.0)
        elif action == "esc" and self.isFullScreen():
            self._exit_fullscreen()

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.MouseButtonPress and self._emoji_popup is not None
                and self._emoji_popup.isVisible() and hasattr(event, 'globalPosition')):
            point = event.globalPosition().toPoint()
            if not self._emoji_popup.frameGeometry().contains(point):
                button = self._room_panel._emoji_button
                clicked_button = QRect(button.mapToGlobal(QPoint(0, 0)), button.size()).contains(point)
                self._emoji_popup.close()
                if clicked_button:
                    return True
        if obj is self and event.type() in (QEvent.Move, QEvent.Resize, QEvent.Show, QEvent.WindowStateChange):
            if event.type() == QEvent.WindowStateChange:
                QTimer.singleShot(0, self._sync_minimized_player)
            self._surface_timer.start()
        if event.type() == QEvent.KeyPress:
            # Navigation on Home must not issue playback commands to the room.
            in_pip = hasattr(self, '_pip') and isinstance(obj, QWidget) and obj.window() is self._pip
            if hasattr(self, '_shell') and self._shell.pages.currentIndex() != 1 and not in_pip:
                return super().eventFilter(obj, event)
            # Don't steal keys from text input widgets
            from PySide6.QtWidgets import QLineEdit
            if isinstance(obj, QLineEdit) or isinstance(QApplication.focusWidget(), QLineEdit):
                return super().eventFilter(obj, event)
            if isinstance(obj, QWidget) and self._catalog.panel.isAncestorOf(obj):
                return super().eventFilter(obj, event)
            # A global filter must not process another window's keys or steal
            # navigation from an open dialog/menu.
            if isinstance(obj, QWidget) and obj.window() not in (self, self._controls) and not in_pip:
                return super().eventFilter(obj, event)
            if QApplication.activeModalWidget() or QApplication.activePopupWidget():
                return super().eventFilter(obj, event)
            k = event.key()
            if k in (Qt.Key_Left, Qt.Key_Right):
                if not event.isAutoRepeat():
                    self._on_hotkey("left" if k == Qt.Key_Left else "right")
                return True
            elif k == Qt.Key_Space:
                if not event.isAutoRepeat():
                    self._on_toggle_play()
                return True
            elif k == Qt.Key_Escape and self.isFullScreen():
                self._exit_fullscreen()
                return True
        if obj is self._player and event.type() == QEvent.Resize:
            self._danmaku.track(self._player)
            self._surface_timer.start()
        if hasattr(self, '_player_container') and obj is self._player_container and event.type() == QEvent.Resize:
            self._surface_timer.start()
        return super().eventFilter(obj, event)

    def _on_fullscreen(self):
        if self.isFullScreen():
            self._exit_fullscreen()
        else:
            self._enter_fullscreen()

    def _enter_fullscreen(self):
        self._switch_page(1)
        self._was_maximized = self.isMaximized()
        self._shell.fullscreen(True)
        self._left_panel.hide()
        self._controls.hide()
        self._fs_timer.stop()
        # Save splitter sizes and give all space to player
        self._saved_sizes = self._splitter.sizes()
        self._splitter.setSizes([self._splitter.width(), 0])
        self.showFullScreen()
        self._position_controls()
        # Force mpv to fill the entire window (fixes black bar at top on Windows)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(100, lambda: self._player.update())

    def _exit_fullscreen(self):
        self._shell.fullscreen(False)
        self._left_panel.show()
        self._fs_timer.stop()
        self.showMaximized() if getattr(self, '_was_maximized', False) else self.showNormal()
        self._position_controls()
        # Restore splitter sizes
        if hasattr(self, '_saved_sizes'):
            self._splitter.setSizes(self._saved_sizes)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(100, lambda: self._player.update())

    def _position_controls(self):
        """Follow the native video surface with a genuinely transparent overlay."""
        if self._closing:
            return
        if hasattr(self, '_empty_stage'):
            self._empty_stage.setGeometry(self._player.geometry())
        if not hasattr(self, '_shell'):
            return
        if self._shell.pages.currentIndex() != 1 or not self.isVisible() or self.isMinimized() or self._pip.isVisible():
            self._controls.hide()
            self._controls._vol_popup.hide()
            return
        origin = self._player.mapToGlobal(self._player.rect().topLeft())
        compact = self._player.width() < 680
        self._controls.layout().setSpacing(4 if compact else 10)
        margin = 8 if compact else 14
        self._controls.layout().setContentsMargins(margin, 10, margin, 12)
        for button in (self._controls._play_btn, self._controls._stop_btn,
                       self._controls._vol_btn, self._controls._fs_btn):
            button.setFixedWidth(28 if compact else 38)
        self._controls._bar_danmaku_input.setMinimumWidth(56 if compact else 80)
        self._controls._seek_bar.setMinimumWidth(40 if compact else 60)
        self._controls._bar_danmaku_btn.setFixedWidth(32 if compact else 46)
        ch = self._controls.sizeHint().height()
        self._controls.setGeometry(origin.x(), origin.y() + self._player.height() - ch,
                                   self._player.width(), ch)
        if self._controls._vol_popup.isVisible():
            self._controls._show_vol_popup()

    def _controls_hovered(self):
        from PySide6.QtGui import QCursor
        if not self._player.isVisible():
            return False
        origin = self._player.mapToGlobal(self._player.rect().topLeft())
        zone = QRect(origin.x(), origin.y() + max(0, self._player.height() - 76),
                     self._player.width(), min(76, self._player.height()))
        if not zone.contains(QCursor.pos()):
            return False
        under_pointer = QApplication.widgetAt(QCursor.pos())
        if under_pointer is not None:
            return under_pointer.window() in (self, self._controls, self._danmaku)
        # Native mpv HWNDs / input-transparent overlays aren't always mapped by
        # widgetAt on Windows. Only use this fallback while our window is active.
        return QApplication.activeWindow() in (self, self._controls)

    def _controls_interacting(self):
        return (self._controls._bar_danmaku_input.hasFocus() or
                self._controls.is_editing_time or self._controls._dragging_seek or
                self._controls._seek_bar.isSliderDown() or self._controls._vol_slider_v.isSliderDown() or
                self._controls._vol_popup.isVisible())

    def _show_mini_player(self):
        self._danmaku.track(None)
        if self._player.parentWidget() is not self._pip:
            # mpv paints into its own native child. A pending Qt backing-store
            # update for this widget can outlive the floating window on Windows.
            # Keep Qt painting the toolbar and overlay, never the PiP video HWND.
            self._player.setUpdatesEnabled(False)
            self._video_layout.removeWidget(self._player)
            self._pip.body.insertWidget(0, self._player, 1)
            self._player.show()
            screen = self.screen().availableGeometry()
            self._pip.move(screen.right() - self._pip.width() - 24,
                           screen.bottom() - self._pip.height() - 24)
        self._controls.hide()
        self._controls._vol_popup.hide()
        self._pip.show()
        self._danmaku.track(self._player)

    def _sync_minimized_player(self):
        if self._closing or not hasattr(self, '_pip'):
            return
        if self.isMinimized():
            if self._pip.isVisible() or (self._shell.pages.currentIndex() == 1 and self._player.duration > 0):
                self._show_mini_player()
        elif self._shell.pages.currentIndex() == 1 and self._player.parentWidget() is self._pip:
            self._switch_page(1)

    def _switch_page(self, index, *, queue=False):
        if self._shell.pages.currentIndex() == 5 and index != 5:
            self._catalog.leave()
        self._danmaku.track(None)
        if index == 1 and self.isMinimized():
            self.showNormal()
            self.raise_()
            self.activateWindow()
        if index != 1 and self.isFullScreen():
            self._exit_fullscreen()
        if index != 1 and self._player.is_playing and self._player.duration > 0:
            self._show_mini_player()
        elif index == 1 and self._player.parentWidget() is self._pip:
            self._return_surface()
        self._shell.set_page(index)
        self._catalog_button.blockSignals(True)
        self._catalog_button.setChecked(index == 5)
        self._catalog_button.blockSignals(False)
        if index == 5:
            self._catalog.enter(queue)
        self._shell.pages.currentWidget().update()
        if index != 1:
            self._controls.hide()
            self._controls._vol_popup.hide()
            if self._emoji_popup is not None:
                self._emoji_popup.close()
        self._shell.refresh_status()
        self._surface_timer.start()
        self._danmaku.track(self._player)
        if index == 1:
            self._player.setFocus()

    def _hide_fs_controls(self):
        if self._controls_interacting() or self._controls_hovered():
            return
        self._controls.hide()

    def _check_fs_mouse(self):
        if self._closing or QApplication.activeModalWidget():
            self._controls.hide()
            self._controls._vol_popup.hide()
            return
        if not hasattr(self, '_shell'):
            return
        if (self._shell.pages.currentIndex() != 1 or not self.isVisible() or
                self.isMinimized() or self._pip.isVisible()):
            self._fs_timer.stop()
            self._controls.hide()
            self._controls._vol_popup.hide()
            return
        if self._controls_hovered() or self._controls_interacting():
            self._position_controls()
            if not self._controls.isVisible():
                self._controls.show()
                self._controls.raise_()
            self._fs_timer.stop()
        elif self._controls.isVisible() and not self._fs_timer.isActive():
            self._fs_timer.start(self._controls_hide_delay)

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if path.lower().endswith((".srt", ".ass", ".ssa", ".sub", ".vtt", ".txt")):
                event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if path.lower().endswith((".srt", ".ass", ".ssa", ".sub", ".vtt", ".txt")):
                self._import_subtitle(path)
                event.acceptProposedAction()

    def _choose_subtitle(self):
        if self._player.duration <= 0 or self._player.is_loading:
            self._room_panel.set_status('请先打开视频，再导入字幕。', '#95724f')
            return
        path, _ = QFileDialog.getOpenFileName(self, '导入外挂字幕', '',
            '字幕文件 (*.srt *.ass *.ssa *.sub *.vtt *.txt)')
        if path:
            self._import_subtitle(path)

    def _import_subtitle(self, path):
        record_action("subtitle.import")
        try:
            self._player.load_subtitle(path)
            self._room_panel.set_status('已导入字幕：' + Path(path).name, '#95724f')
            self._room_panel.add_chat('系统', '外挂字幕已在本机加载；右侧可撤销。')
        except Exception:
            logging.exception("Subtitle import failed")
            self._room_panel.set_status('字幕未能加载，请确认视频已打开、字幕文件格式有效。', '#b36b4a')

    def _undo_subtitle(self):
        record_action("subtitle.undo")
        try:
            removed = self._player.undo_subtitle()
            self._room_panel.set_status('已撤销最近导入的外挂字幕，原文件保留。' if removed else
                                        '没有可以撤销的手动外挂字幕。', '#95724f')
        except Exception:
            logging.exception("Subtitle undo failed")
            self._room_panel.set_status('字幕移除失败，请稍后重试。', '#b36b4a')

    def _exit_for_update(self):
        self._quit_after_close = True
        self.close()

    def closeEvent(self, event):
        if self._shutdown_complete:
            super().closeEvent(event)
            return
        if not self._closing:
            self._closing = True
            self._progress_timer.stop()
            self._surface_timer.stop()
            record_action("client.close")
            self._sharing.stop()
            self._catalog.close()
            self._rooms.cancel(closing=True)
            self._shell.timer.stop()
            self._pip.timer.stop()
            self._pip.hide()
            self.setEnabled(False)
        # All exits, including both update helpers, wait for the same shutdown.
        settings_done = self._shell.settings.stop(wait=False)
        stickers_done = self._shell.sticker_manager.shutdown(wait=False)
        media_done = self._media.shutdown()
        if (self._rooms.stopping_hosts or self._network.isRunning() or self._upload.isRunning()
                or not (settings_done and stickers_done and media_done)):
            event.ignore()
            self._room_panel.set_status("正在关闭房间和后台任务…")
            QTimer.singleShot(100, self.close)
            return
        self._controls._vol_popup.hide()
        self._controls.hide()
        self._controls._vol_hide_timer.stop()
        self._fs_timer.stop()
        self._fs_mouse_timer.stop()
        QApplication.instance().removeEventFilter(self)
        self._danmaku.close()
        self._danmaku._timer.stop()
        self._player.stop()
        self._player.shutdown()
        # These are independent native windows while playing. The mini player
        # can still own mpv's widget at exit. Give both a deterministic lifetime
        # after libmpv stops, before Qt tears down its windowing backend.
        self._danmaku.track(None)
        self._danmaku.setParent(self)
        self._pip.setParent(self)
        self._shutdown_complete = True
        super().closeEvent(event)
        if event.isAccepted() and self._quit_after_close:
            self._quit_after_close = False
            QTimer.singleShot(0, QApplication.quit)
