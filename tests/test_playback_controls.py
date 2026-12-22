import queue
import json
import unittest
from unittest.mock import Mock, patch

from app.bilibili import BilibiliClient
from app.media_resolver import MediaResolver
from app.network import NetworkClient
from app.playback import PlaybackController


class PlaybackControls(unittest.TestCase):
    def setUp(self):
        self.player = Mock(duration=1800, position=720, is_playing=True, is_loading=False, has_media=True)
        self.send, self.status = Mock(), Mock()
        self.controller = PlaybackController(self.player, self.send, self.status)
        self.player.reset_mock()

    def test_unready_players_do_not_control_room_or_diverge_locally(self):
        for duration, loading, ready in [(0, False, True), (0, True, True), (1800, True, True),
                                         (1800, False, False), (float("nan"), False, True)]:
            with self.subTest(duration=duration, loading=loading, ready=ready):
                self.player.duration, self.player.is_loading = duration, loading
                for action in ("toggle", "seek", "seek_rel"):
                    self.controller.control(action, 5, in_room=True, ready=ready)
                self.send.assert_not_called()
                self.assertFalse(self.player.method_calls)
        self.assertEqual(self.status.call_count, 15)

    def test_stopped_media_cannot_use_stale_duration_or_receive_old_controls(self):
        self.player.has_media = False
        for action in ("toggle", "seek", "seek_rel"):
            self.controller.control(action, 5, in_room=True, ready=True)
        self.controller.apply({"version": 4, "position": 730, "playing": False})
        self.controller.media_ready()
        self.send.assert_not_called()
        self.assertFalse(self.player.method_calls)
        self.player.has_media = True
        self.player.duration = 0
        self.controller.media_ready()
        self.player.seek.assert_not_called()
        self.player.duration = 1800
        self.controller.media_ready()
        self.player.seek.assert_called_once_with(730)

    def test_controls_use_same_clock_and_bound_seeks(self):
        self.controller.control("toggle", in_room=True, ready=True)
        self.player.pause.assert_called_once()
        self.send.assert_called_with({"type": "pause", "position": 720})
        self.player.is_playing = False
        self.controller.control("toggle", in_room=True, ready=True)
        self.player.play.assert_called_once()
        self.send.assert_called_with({"type": "play", "position": 720})
        self.controller.control("seek", 2000, in_room=True, ready=True)
        self.player.seek.assert_called_once_with(1800)
        self.send.assert_called_with({"type": "seek", "position": 1800})
        self.controller.control("seek_rel", -5, in_room=True, ready=True)
        self.send.assert_called_with({"type": "seek_rel", "duration": 1800, "delta": -5})
        self.player.seek_relative.assert_not_called()
        self.controller.control("seek_rel", -5, in_room=False, ready=False)
        self.player.seek_relative.assert_called_once_with(-5)
        self.assertEqual(self.send.call_count, 4)

    def test_live_local_media_can_still_pause_without_a_duration(self):
        self.player.duration = 0
        self.controller.control("toggle", in_room=False, ready=False)
        self.player.pause.assert_called_once()
        self.send.assert_not_called()

    def test_pending_clock_applies_after_load_and_is_discarded_on_room_change(self):
        self.player.is_loading = True
        self.controller.apply({"version": 2, "position": 730, "playing": False})
        self.controller.apply({"version": 1, "position": 5, "playing": False})
        self.player.seek.assert_not_called()
        self.player.is_loading = False
        self.controller.media_ready()
        self.player.seek.assert_called_once_with(730)
        self.player.is_loading = True
        self.controller.apply({"version": 3, "position": 120, "playing": True})
        self.controller.reset()
        self.player.is_loading = False
        self.controller.media_ready()
        self.player.seek.assert_called_once_with(730)

    def test_network_drops_local_load_metadata_even_for_old_callers(self):
        client = NetworkClient()
        client._ready, client._ws, client._send_queue = True, object(), queue.Queue()
        for value in ("D:/private/video.mp4", "https://cdn.example.test/watch?key=private"):
            client._enqueue_command({"type": "load", "path": value, "url": value}, client._generation)
            _, message = client._send_queue.get_nowait()
            self.assertEqual(set(message), {"type", "id"})
            self.assertEqual(message["type"], "load")


class MediaSelection(unittest.TestCase):
    def test_bilibili_uses_actual_page_number_and_cid(self):
        data = {"code": 0, "data": {"aid": 4, "cid": 21, "title": "影片",
                "pages": [{"page": i, "part": "P" + str(i), "cid": 20 + i} for i in (1, 2, 3)]}}
        with patch("app.media_resolver.urllib.request.urlopen") as api, patch.object(
                BilibiliClient, "fetch_streams", return_value=("video", "audio", 80, {"80": "1080P"})) as fetch:
            api.return_value.__enter__.return_value.read.return_value = json.dumps(data).encode()
            for requested, actual in (("3", 3), ("2", 2), ("0", 1), ("99", 1), ("x", 1)):
                source = MediaResolver().resolve("https://www.bilibili.com/video/BV1mfay6pEti?p=" + requested)
                self.assertEqual(source.bili["page"], actual)
                self.assertEqual(source.bili["cid"], 20 + actual)
                self.assertEqual(fetch.call_args.args[1], 20 + actual)
                self.assertEqual(source.title, "影片 · P" + str(actual))
