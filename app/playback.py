"""Shared transport controls and room timeline correction, independent of Qt."""
import logging
import math

from app.sync import PlaybackSynchronizer


class PlaybackController:
    def __init__(self, player, send, status):
        self.player = player
        self.send = send
        self.status = status
        self.reset()

    def reset(self):
        self.sync = PlaybackSynchronizer()
        self.pending = None
        self.player.set_speed(1.0)

    def control(self, action, value=None, *, in_room, ready):
        """Only a usable local clock can drive the room, including keyboard seeks."""
        player = self.player
        if in_room and not ready:
            self.status("正在恢复房间，请稍后再操作", "#FFD54F")
            return
        try:
            duration = player.duration
            timed = math.isfinite(duration) and duration > 0
            # Standalone live sources may support pause without reporting a duration.
            if player.is_loading or not player.has_media or not (
                    timed or (action == "toggle" and not in_room)):
                self.status("请先打开视频并等待加载完成", "#FFD54F")
                return
            if action == "toggle":
                position = player.position
                if not math.isfinite(position):
                    return
                if player.is_playing:
                    player.pause()
                    message = {"type": "pause", "position": position}
                else:
                    player.play()
                    message = {"type": "play", "position": position}
            elif action == "seek":
                if not math.isfinite(value):
                    return
                position = max(0.0, min(value, duration))
                player.seek(position)
                message = {"type": "seek", "position": position}
            elif action == "seek_rel":
                if not math.isfinite(value):
                    return
                # Let the server order rapid key presses on the shared clock.
                if not in_room:
                    player.seek_relative(value)
                    return
                message = {"type": "seek_rel", "delta": value, "duration": duration}
            else:
                raise ValueError("Unknown playback action")
            if in_room:
                self.send(message)
        except (TypeError, ValueError, RuntimeError, OverflowError):
            self.status("播放操作未完成，请稍后重试", "#b36b4a")

    def apply(self, state, force=False):
        if not isinstance(state, dict):
            return
        player = self.player
        try:
            duration = player.duration
            if player.is_loading or not player.has_media or not math.isfinite(duration) or duration <= 0:
                # A load reply can arrive before mpv's file-loaded event.
                if self.pending is None or int(state.get("version", 0)) >= int(self.pending.get("version", 0)):
                    self.pending = state
                return
            plan = self.sync.plan(state, player.position, duration, force=force)
            if plan is None:
                return
            self.pending = None
            player.set_speed(plan["speed"])
            if plan["seek"] is not None:
                player.seek(plan["seek"])
            if plan["playing"]:
                player.play()
            else:
                player.pause()
        except (TypeError, ValueError, RuntimeError, OverflowError):
            logging.exception("Could not apply room playback state")

    def media_ready(self):
        if self.pending is not None:
            self.apply(self.pending, force=True)
