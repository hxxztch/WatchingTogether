#!/usr/bin/env python3
"""Room server with resumable sessions and an authoritative playback timeline."""
from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from http import HTTPStatus
import json
import logging
import math
import random
import secrets
import time
from app.version import SERVER_VERSION
from app.catalog_protocol import (CAPABILITIES, CAPABILITY, COMMANDS, QUEUE_CAPABILITY,
                                  QUEUE_COMMANDS, command, same_work)
from app.cloud import HOST_PATH, is_guest_path
from app.chat_media import MAX_MESSAGE_BYTES, MAX_HISTORY_BYTES, MAX_OUTBOX_BYTES, wire_size

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s")
log = logging.getLogger("server")


class Peer:
    """A bounded, independent outbox keeps a slow socket off the room's path."""

    def __init__(self, ws, limit=128, send_timeout=5):
        self.ws = ws
        self.protocol = 1
        self.queue = deque()
        self.wakeup = asyncio.Event()
        self.limit = limit
        self.send_timeout = send_timeout
        self.failed = False
        self.large_images = False
        self.catalog = False
        self.catalog_queue = False
        self.queued_bytes = 0

    def send(self, message):
        if self.failed:
            return
        if message.get('image_large') is not None and not self.large_images:
            message = {key: value for key, value in message.items() if key != 'image_large'}
        if (not self.large_images and message.get('type') == 'chat' and message.get('image')
                and wire_size(message) > 64000):
            message = dict(message, message='[图片]')
        # Only unsolicited snapshots are coalesced; replies and chat stay ordered.
        if message.get("type") == "sync_state" and not message.get("request_id"):
            self.queue = deque(item for item in self.queue
                               if item.get("type") != "sync_state" or item.get("request_id"))
            self.queued_bytes = sum(wire_size(item) for item in self.queue)
        size = wire_size(message)
        if len(self.queue) >= self.limit or self.queued_bytes + size > MAX_OUTBOX_BYTES:
            self.failed = True
        else:
            self.queue.append(message)
            self.queued_bytes += size
        self.wakeup.set()

    async def run(self):
        while True:
            await self.wakeup.wait()
            if self.failed:
                raise ConnectionError("Client output queue is full")
            while self.queue:
                if self.failed:
                    raise ConnectionError("Client output queue is full")
                message = self.queue.popleft()
                self.queued_bytes -= wire_size(message)
                timeout = max(20, self.send_timeout) if message.get('image_large') else self.send_timeout
                await asyncio.wait_for(
                    self.ws.send(json.dumps(message, ensure_ascii=False)), timeout)
            self.wakeup.clear()


class Member:
    def __init__(self, name, peer):
        self.name = name
        self.requested_name = name
        self.token = secrets.token_urlsafe(32)
        self.peer = peer
        self.expires = None
        self.seen = OrderedDict()
        self.seen_chats = OrderedDict()
        self.catalog_status = ""
        self.catalog_events = deque()


class Room:
    def __init__(self, code):
        self.code = code
        self.owner_token = None
        # Standalone rooms keep their existing lifetime when the creator leaves.
        self.catalog_owner = None
        self.selection_seq = 0
        self.selection = None
        self.pending = []
        self.queue_revision = 0
        self.from_queue = False
        self.continues_from = 0
        self.started = False
        self.last_selection = -math.inf
        self.guest_path = None
        self.members = {}
        self.position = 0.0
        self.playing = False
        self.updated_at = time.monotonic()
        self.version = 0
        self.chat_seq = 0
        self.history = deque(maxlen=100)
        self.history_sizes = deque()
        self.history_bytes = 0

    def remember_chat(self, token, event, size):
        if len(self.history) == self.history.maxlen:
            self.history.popleft()
            self.history_bytes -= self.history_sizes.popleft()
        self.history.append((token, event))
        self.history_sizes.append(size)
        self.history_bytes += size
        while self.history_bytes > MAX_HISTORY_BYTES:
            self.history.popleft()
            self.history_bytes -= self.history_sizes.popleft()

    @property
    def member_names(self):
        return [member.name for member in self.members.values() if member.peer is not None]

    def available_name(self, requested_name, exclude=None):
        """Only online members reserve display names; tokens identify sessions."""
        names = {member.name for member in self.members.values()
                 if member.peer is not None and member is not exclude}
        name, suffix = requested_name, 1
        while name in names:
            name = f"{requested_name}_{suffix}"
            suffix += 1
        return name

    def snapshot(self):
        now = time.monotonic()
        position = self.position + (now - self.updated_at if self.playing else 0)
        # The host may miss the local EOF while buffering. Only an advancing
        # clock that started before the end can complete this selection.
        duration = self.selection["duration"] if self.selection and self.started else 0
        elapsed = self.playing and self.position < duration <= position
        return {"position": position, "playing": self.playing,
                **({"selection_id": self.selection_seq} if self.selection else {}),
                **({"clock_ended": True} if elapsed else {}),
                "version": self.version, "server_time": now}

    def catalog_snapshot(self, member, include_queue=True):
        online = [person for person in self.members.values() if person.peer is not None]
        queue = {}
        if member.peer and member.peer.catalog_queue:
            queue = dict(queue_revision=self.queue_revision, from_queue=self.from_queue,
                         continues_from=self.continues_from)
            if include_queue:
                queue["queue"] = self.pending
        return {"owner": member.token == self.catalog_owner,
                **queue,
                "revision": self.selection_seq,
                "selection_id": self.selection_seq if self.selection else 0,
                "media": self.selection, "started": self.started,
                "total": len(online), "ready": sum(p.catalog_status == "ready" for p in online),
                "legacy": sum(not p.peer.catalog for p in online),
                "failed": sum(p.catalog_status == "failed" for p in online)}

    def replace_queue(self, items):
        # The outboxes can still reference a previous snapshot. Never mutate in place.
        self.pending = items
        self.queue_revision += 1

    def select(self, media, from_queue=False):
        self.from_queue = from_queue
        self.continues_from = self.selection_seq if from_queue and self.started else 0
        if media:
            self.selection_seq += 1
            self.last_selection = time.monotonic()
            self.update(0, False)
            remaining = [item for item in self.pending if not same_work(media, item)]
            if len(remaining) != len(self.pending):
                self.replace_queue(remaining)
        elif self.catalog_owner is None and self.pending:
            self.replace_queue([])
        self.selection, self.started = media, False
        for member in self.members.values():
            member.catalog_status = ""

    def update(self, position, playing):
        self.position = max(0.0, position)
        self.playing = playing
        self.updated_at = time.monotonic()
        self.version += 1


async def cloud_handshake(connection, request):
    if (request.headers.get_all("Origin") or
            (request.path != HOST_PATH and not is_guest_path(request.path))):
        return connection.respond(HTTPStatus.NOT_FOUND, "Not found\n")


class Server:
    MAX_CLOUD_ROOMS = 32
    MAX_CLOUD_MEMBERS = 24

    def __init__(self, grace_period=60, hosted=False, *, cloud=False):
        self.rooms = {}
        self.cloud = cloud
        self.hosted = hosted or cloud
        self.grace_period = grace_period
        self._maintenance = None

    async def __aenter__(self):
        self._maintenance = asyncio.create_task(self._maintain())
        return self

    async def __aexit__(self, *args):
        self._maintenance.cancel()
        await asyncio.gather(self._maintenance, return_exceptions=True)

    def _expire(self):
        now = time.monotonic()
        for code, room in list(self.rooms.items()):
            for token, member in list(room.members.items()):
                if member.peer is None and member.expires is not None and member.expires <= now:
                    if token == room.owner_token:
                        self.disband(room)
                        break
                    del room.members[token]
                    if token == room.catalog_owner:
                        room.catalog_owner = None
                        room.select(None)
                        self._catalog_changed(room)
            if not room.members:
                self.rooms.pop(code, None)

    def disband(self, room):
        self.broadcast(room, {"type": "room_closed", "message": "房主已离开，房间已解散"})
        self.rooms.pop(room.code, None)
        room.catalog_owner = None
        room.select(None)
        room.members.clear()

    async def _maintain(self):
        while True:
            self._expire()
            await asyncio.sleep(1)

    def _generate_code(self):
        for _ in range(100):
            code = f"{random.randint(0, 9999):04d}"
            if code not in self.rooms:
                return code
        raise ValueError("No available room codes")

    def _create_room(self, peer):
        if self.hosted and (not peer.is_host or (self.rooms and not self.cloud)):
            raise ValueError("Only the host can create this room")
        if self.cloud and len(self.rooms) >= self.MAX_CLOUD_ROOMS:
            raise ValueError("公共通道繁忙，请稍后重试")
        room = Room(self._generate_code())
        if self.cloud:
            room.guest_path = "/room/" + secrets.token_urlsafe(32)
        self.rooms[room.code] = room
        return room

    def _lookup_room(self, peer, code, *, resuming=False):
        room = self.rooms.get(code)
        if self.cloud and room:
            # The four-digit display code alone grants no access.
            if peer.is_host:
                return room if resuming else None
            if peer.ws.request.path != room.guest_path:
                return None
        return room

    def broadcast(self, room, message, exclude=None):
        for member in list(room.members.values()):
            if member.peer is not None and member is not exclude:
                member.peer.send(message)

    @staticmethod
    def _catalog_changed(room, exclude=None, *, queue=False):
        for member in room.members.values():
            if member is not exclude and member.peer and member.peer.catalog:
                member.peer.send({"type": "catalog_state", "room": room.code,
                                  "catalog": room.catalog_snapshot(member, queue or room.catalog_owner is None),
                                  "state": room.snapshot()})

    def _catalog_command(self, room, member, message):
        if not member.peer.catalog:
            raise ValueError("请重新连接支持共同选片的房间")
        msg = command(message)
        kind = msg["type"]
        current = room.selection_seq if room.selection else 0
        if msg["room"] != room.code or msg["selection_id"] != current:
            raise ValueError("选片已变化，请按当前选片重试")
        if kind != "catalog_status" and member.token != room.catalog_owner:
            raise ValueError("仅房主可以更改选片")
        before = room.queue_revision
        if kind in QUEUE_COMMANDS:
            if not member.peer.catalog_queue:
                raise ValueError("请升级客户端以使用房间待播放列表")
            if msg["queue_revision"] != before:
                raise ValueError("房间列表已变化，请重试")
        now = time.monotonic()
        while member.catalog_events and now - member.catalog_events[0] >= 10:
            member.catalog_events.popleft()
        if len(member.catalog_events) >= 24:
            raise ValueError("选片操作过于频繁，请稍后重试")
        member.catalog_events.append(now)
        if kind == "catalog_queue":
            if room.selection and any(same_work(item, room.selection) for item in msg["items"]):
                raise ValueError("当前选片已在播放中")
            room.replace_queue(msg["items"])
        elif kind == "catalog_next":
            if msg["completed"] and (not room.started or not room.playing or member.catalog_status != "ready"
                                     or msg["version"] != room.version):
                raise ValueError("播放进度已变化，请按最新进度重试")
            if room.pending:
                room.select(room.pending[0], from_queue=True)
            elif msg["completed"]:
                room.update(room.selection["duration"] or room.snapshot()["position"], False)
                self.broadcast(room, {"type": "sync_state", "room": room.code, "state": room.snapshot()})
                return
            else:
                raise ValueError("待播放列表为空")
        elif kind == "catalog_select":
            if room.selection and same_work(msg["media"], room.selection):
                raise ValueError("已是房间当前选片，请直接换线")
            if now - room.last_selection < 1:
                raise ValueError("请稍后再换集")
            room.select(msg["media"])
        elif not room.selection:
            raise ValueError("当前没有共同选片")
        elif kind == "catalog_status":
            measured = False
            if "duration" in msg:
                if member.token != room.catalog_owner:
                    raise ValueError("只有房主可以确认选片时长")
                if not room.started and msg["duration"] and msg["duration"] != room.selection["duration"]:
                    room.selection = dict(room.selection, duration=msg["duration"])
                    measured = True
            if not measured and member.catalog_status == msg["status"]:
                return
            member.catalog_status = msg["status"]
        elif kind == "catalog_start":
            if member.catalog_status != "ready" or room.started:
                raise ValueError("请先等待房主影片就绪，已经开始的选片无需重复开始")
            room.started = True
            room.update(0, True)
            # Legacy viewers still receive an ordinary playback transition.
            for person in room.members.values():
                if person.peer and not person.peer.catalog:
                    person.peer.send({"type": "sync_state" if person.peer.protocol >= 2 else "play",
                                      "room": room.code, "position": 0, "state": room.snapshot()})
        elif kind == "catalog_clear":
            room.select(None)
        self._catalog_changed(room, queue=before != room.queue_revision)

    def _detach(self, room, member, peer, intentional=False):
        # An old connection's finally must not remove its resumed replacement.
        if (room is None or member is None or member.peer is not peer or
                self.rooms.get(room.code) is not room):
            return
        if intentional and member.token == room.owner_token:
            self.disband(room)
            member.peer = None
            return
        member.peer = None
        if intentional:
            room.members.pop(member.token, None)
            if member.token == room.catalog_owner:
                room.catalog_owner = None
                room.select(None)
        else:
            member.expires = time.monotonic() + self.grace_period
        self.broadcast(room, {"type": "member_left", "name": member.name,
                              "members": room.member_names})
        self._catalog_changed(room)
        if not room.members:
            self.rooms.pop(room.code, None)

    @staticmethod
    def _position(value):
        value = float(value)
        if not math.isfinite(value):
            raise ValueError("Position must be finite")
        return max(0.0, value)

    async def handle(self, ws, is_host=False):
        peer = Peer(ws)
        peer.is_host = ws.request.path == HOST_PATH if self.cloud else is_host
        peer.send({"type": "hello", "protocol": 2, "capabilities": CAPABILITIES})
        reader = asyncio.create_task(self._receive(peer))
        writer = asyncio.create_task(peer.run())
        try:
            done, _ = await asyncio.wait([reader, writer], return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except (ConnectionClosed, ConnectionError, asyncio.TimeoutError) as exc:
            log.info("Connection ended: %s", type(exc).__name__)
        finally:
            reader.cancel()
            writer.cancel()
            await asyncio.gather(reader, writer, return_exceptions=True)
            await ws.close()

    async def _receive(self, peer):
        room = member = None
        try:
            while True:
                if self.cloud and member is None:
                    raw = await asyncio.wait_for(peer.ws.recv(), timeout=15)
                else:
                    raw = await peer.ws.recv()
                msg = None
                try:
                    msg = json.loads(raw)
                    if not isinstance(msg, dict):
                        raise ValueError("Message must be an object")
                    mtype = msg.get("type")
                    if mtype in ("create_room", "join_room", "resume_room"):
                        self._expire()
                        if member is not None:
                            raise ValueError("Leave the current room first")
                        peer.protocol = 2 if msg.get("protocol") == 2 else 1
                        peer.catalog = (peer.protocol >= 2 and isinstance(msg.get("capabilities"), list)
                                        and CAPABILITY in msg["capabilities"])
                        peer.catalog_queue = peer.catalog and QUEUE_CAPABILITY in msg["capabilities"]
                        peer.large_images = msg.get('chat_media_bytes') == MAX_MESSAGE_BYTES
                        if mtype == "resume_room":
                            candidate = self._lookup_room(peer, msg.get("room"), resuming=True)
                            restored = candidate.members.get(msg.get("token")) if candidate else None
                            if restored is None:
                                peer.send({"type": "session_expired",
                                           "message": "Room session expired or server restarted"})
                                continue
                            if self.hosted and (restored.token == candidate.owner_token) != peer.is_host:
                                raise ValueError("Wrong connection role")
                            cursor = max(0, min(candidate.chat_seq, int(msg.get("chat_seq", 0))))
                            room, member = candidate, restored
                            old_peer = member.peer
                            member.name = room.available_name(member.requested_name, exclude=member)
                            member.peer = peer
                            member.expires = None
                            member.catalog_status = ""
                            if old_peer is not None and old_peer is not peer:
                                old_peer.failed = True
                                old_peer.wakeup.set()
                        else:
                            name = str(msg.get("name", "")).strip()[:64] or "Anonymous"
                            if mtype == "create_room":
                                room = self._create_room(peer)
                            else:
                                room = self._lookup_room(peer, msg.get("room"))
                                if room is None:
                                    raise ValueError("Room not found")
                                if self.cloud and len(room.members) >= self.MAX_CLOUD_MEMBERS:
                                    raise ValueError("房间人数已达上限，请稍后重试")
                            member = Member(name, peer)
                            member.name = room.available_name(member.requested_name)
                            room.members[member.token] = member
                            if mtype == "create_room":
                                room.catalog_owner = member.token
                            if self.hosted and mtype == "create_room":
                                room.owner_token = member.token
                            cursor = room.chat_seq
                        peer.send({"type": "room_created" if mtype == "create_room" else "room_joined",
                                   **({"guest_path": room.guest_path} if self.cloud and peer.is_host else {}),
                                   "room": room.code, "name": member.name,
                                   "token": member.token, "protocol": 2,
                                   "chat_seq": cursor, "chat_images": True, "chat_gifs": True,
                                   "chat_media_bytes": MAX_MESSAGE_BYTES,
                                   "resumed": mtype == "resume_room", "members": room.member_names,
                                   **({"capabilities": CAPABILITIES if peer.catalog_queue else [CAPABILITY],
                                       "catalog": room.catalog_snapshot(member)}
                                      if peer.catalog else {}),
                                   "state": room.snapshot()})
                        if mtype == "resume_room":
                            if room.history and cursor < room.history[0][1]["seq"] - 1:
                                peer.send({"type": "delivery_failed",
                                           "message": "离线期间聊天过多，部分较早记录已过期"})
                            for sender_token, event in room.history:
                                if event["seq"] > cursor and sender_token != member.token:
                                    peer.send(event)
                        self.broadcast(room, {"type": "member_joined", "name": member.name,
                                              "members": room.member_names}, exclude=member)
                        self._catalog_changed(room, exclude=member)
                        continue

                    if mtype == "leave_room":
                        self._detach(room, member, peer, intentional=True)
                        room = member = None
                        peer.send({"type": "left_room"})
                        continue
                    if member is None or member.peer is not peer or self.rooms.get(room.code) is not room:
                        raise ValueError("Join a room first")
                    message_id = msg.get("id")
                    if message_id is not None and (not isinstance(message_id, str) or len(message_id) > 64):
                        raise ValueError("Invalid message ID")
                    seen = member.seen_chats if mtype == "chat" else member.seen
                    if message_id and message_id in seen:
                        peer.send({"type": "ack", "id": message_id})
                        continue

                    if mtype in COMMANDS:
                        self._catalog_command(room, member, msg)
                    elif mtype == "sync_request":
                        # During a stall keep measuring RTT without telling a client to seek
                        # through an empty buffer. A pause, seek or new selection always wins.
                        waiting = (peer.catalog_queue and room.started and room.playing
                                   and msg.get("buffering_at") == [room.selection_seq, room.version])
                        peer.send({"type": "sync_receipt" if waiting else "sync_state", "room": room.code,
                                   "request_id": msg.get("request_id"),
                                   "state": {"server_time": time.monotonic()} if waiting else room.snapshot()})
                        continue
                    elif mtype == "chat":
                        message = str(msg.get("message", ""))[:4000]
                        picture = msg.get('image')
                        if picture is not None:
                            from app.chat_media import image_bytes
                            image_bytes(picture, legacy=True)
                        animation = msg.get('animation')
                        if animation is not None:
                            from app.chat_media import image_bytes
                            if picture is None or not image_bytes(animation, legacy=True).startswith((b'GIF87a', b'GIF89a')):
                                raise ValueError('Invalid GIF attachment')
                        large = msg.get('image_large')
                        if large is not None:
                            from app.chat_media import image_bytes
                            if picture is None or not peer.large_images:
                                raise ValueError('Large image capability required')
                            image_bytes(large)
                        room.chat_seq += 1
                        event = {"type": "chat", "from": member.name,
                                 "message": message, "id": message_id, "seq": room.chat_seq}
                        if picture is not None:
                            event['image'] = picture
                        if animation is not None:
                            event['animation'] = animation
                        if large is not None:
                            event['image_large'] = large
                        size = wire_size(event)
                        if size > MAX_MESSAGE_BYTES:
                            room.chat_seq -= 1
                            raise ValueError('Image message is too large')
                        room.remember_chat(member.token, event, size)
                        self.broadcast(room, event, exclude=member)
                    elif mtype == "load":
                        # Opening each viewer's own media must not reset the shared clock.
                        peer.send({"type": "sync_state", "room": room.code, "state": room.snapshot()})
                    elif mtype in ("play", "pause", "seek", "seek_rel", "sync_push"):
                        if room.selection and not room.started:
                            raise ValueError("请等待房主确认开始")
                        if peer.catalog and (type(msg.get("selection_id", 0)) is not int or
                                msg.get("selection_id", 0) != (room.selection_seq if room.selection else 0)
                                or (room.selection and member.catalog_status != "ready")):
                            raise ValueError("当前选片尚未就绪或已变化")
                        state = room.snapshot()
                        playing = state["playing"]
                        position = state["position"]
                        if mtype == "seek_rel":
                            delta = float(msg.get("delta", 0))
                            if not math.isfinite(delta):
                                raise ValueError("Seek delta must be finite")
                            position = max(0, position + delta)
                            if "duration" in msg:
                                duration = self._position(msg["duration"])
                                if duration > 0:
                                    position = min(position, duration)
                        else:
                            position = self._position(msg.get("position", position))
                        if mtype in ("play", "pause"):
                            playing = mtype == "play"
                        elif mtype == "sync_push":
                            playing = bool(msg.get("playing", False))
                        elif mtype in ("seek", "seek_rel") and room.selection:
                            duration = room.selection["duration"]
                            if duration and position >= duration - .05:
                                position, playing = duration, False
                        room.update(position, playing)
                        state = room.snapshot()
                        event = {"type": "sync_state", "room": room.code, "state": state,
                                 "applied_id": message_id}
                        legacy_type = "seek" if mtype == "seek_rel" else mtype
                        legacy = {"type": "sync_state" if mtype == "sync_push" else legacy_type,
                                  "position": state["position"], "state": state, "from": member.name}
                        for target in room.members.values():
                            if target.peer is not None:
                                if target.peer.protocol >= 2:
                                    target.peer.send(event)
                                elif target is not member:
                                    target.peer.send(legacy)
                    elif mtype == "key_press":
                        self.broadcast(room, {"type": "key_press", "key": msg.get("key", ""),
                                              "from": member.name}, exclude=member)
                    else:
                        raise ValueError("Unknown message type")
                    if message_id:
                        seen[message_id] = True
                        while len(seen) > 512:
                            seen.popitem(last=False)
                        peer.send({"type": "ack", "id": message_id})
                except (ValueError, TypeError, KeyError, OverflowError) as exc:
                    peer.send({"type": "error", "message": str(exc),
                               **({"catalog": True} if isinstance(msg, dict) and msg.get("type") in COMMANDS else {}),
                               "id": msg.get("id") if isinstance(msg, dict) else None})
        finally:
            self._detach(room, member, peer)


async def main(host="0.0.0.0", port=9877, *, cloud=False):
    async with Server(cloud=cloud) as server:
        log.info("server-%s starting on %s:%s", SERVER_VERSION, host, port)
        if not cloud:
            log.info("Clients on this computer: ws://127.0.0.1:%s", port)
            log.info("Other computers: ws://<this PC's LAN or VPN IP>:%s ; Ctrl+C to stop", port)
        async with serve(server.handle, host, port, ping_interval=10,
                         process_request=cloud_handshake if cloud else None,
                         ping_timeout=30, close_timeout=2, max_size=MAX_MESSAGE_BYTES, max_queue=4) as listener:
            await listener.serve_forever()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="WatchingTogether standalone room server")
    parser.add_argument("--version", action="version", version="server-" + SERVER_VERSION)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9877)
    parser.add_argument("--cloud", action="store_true", help="Hosted rooms behind the local TLS proxy")
    args = parser.parse_args()
    if args.cloud and args.host != "127.0.0.1":
        parser.error("--cloud requires --host 127.0.0.1")
    try:
        asyncio.run(main(args.host, args.port, cloud=args.cloud))
    except KeyboardInterrupt:
        pass
