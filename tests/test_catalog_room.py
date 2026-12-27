"""Real WebSocket compatibility, access control and selection lifetime."""
import asyncio
import json
import unittest

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

from app.catalog_protocol import CAPABILITY, command, selection
from server import Server


MEDIA = dict(title="合成样片", year="2026", kind="剧集", season="1", episode="第2集",
             language="中文", version="正式版", source_hint="演示片库", duration=60)


async def send(ws, kind, **fields):
    await ws.send(json.dumps(dict(type=kind, **fields)))


async def receive(ws, kind, check=lambda msg: True):
    async def read():
        async for raw in ws:
            msg = json.loads(raw)
            if msg["type"] == kind and check(msg):
                return msg
        raise AssertionError("unexpected disconnect")
    return await asyncio.wait_for(read(), 4)


class MetadataTests(unittest.TestCase):
    def test_only_bounded_public_metadata(self):
        self.assertEqual(selection(MEDIA)["episode"], "第2集")
        for extras in ({"url": "x"}, {"api": "x"}, {"headers": {}}, {"vod_id": "private"},
                       {"title": "https://private.invalid/x"}, {"episode": "D:\\private\\path"},
                       {"title": "Cookie: value"}, {"episode": "file:///x"},
                       {"version": "User-Agent: private"}, {"source_hint": "[::1]:443"},
                       {"language": "X-Api-Key: private"}, {"title": "localhost:9877"},
                       {"version": "token=secret"}, {"year": "0000"}, {"language": ["zh"]},
                       {"duration": float("nan")}, {"duration": True}, {"title": "a" * 121},
                       {"title": "127.0.0.1"}, {"source_hint": "private.invalid"},
                       {"title": "a\0b"}, {"public_id": "https://example.invalid/1"}):
            with self.subTest(field=list(extras)), self.assertRaises(ValueError):
                selection(dict(MEDIA, **extras))
        with self.assertRaises(ValueError):
            command(dict(type="catalog_select", room="1234", selection_id=0, media=MEDIA,
                         path="D:\\private\\x.mp4"))


class RoomHarness:
    capabilities = [CAPABILITY]

    async def asyncSetUp(self):
        self.server = await Server().__aenter__()
        self.listener = await serve(self.server.handle, "127.0.0.1", 0, close_timeout=.2)
        self.url = "ws://127.0.0.1:%d" % self.listener.sockets[0].getsockname()[1]
        self.sockets = []
        self.host, info = await self.enter("create_room", name="owner")
        self.code = info["room"]
        self.room = self.server.rooms[self.code]
        self.assertTrue(info["catalog"]["owner"])
        self.guest, self.guest_info = await self.enter("join_room", name="guest", room=self.code)
        self.assertFalse(self.guest_info["catalog"]["owner"])

    async def asyncTearDown(self):
        for client in self.sockets:
            await client.close()
        self.listener.close()
        await self.listener.wait_closed()
        await self.server.__aexit__()

    async def enter(self, kind, capable=True, **fields):
        ws = await connect(self.url, close_timeout=.2)
        self.sockets.append(ws)
        self.assertIn(CAPABILITY, (await receive(ws, "hello"))["capabilities"])
        caps = fields.pop("capabilities", self.capabilities if capable else [])
        await send(ws, kind, protocol=2, capabilities=caps, **fields)
        return ws, await receive(ws, "room_created" if kind == "create_room" else "room_joined")

    async def select(self, previous=0, episode="第2集"):
        await send(self.host, "catalog_select", room=self.code, selection_id=previous,
                   media=dict(MEDIA, episode=episode))
        chosen = await receive(self.host, "catalog_state",
                               lambda msg: msg["catalog"]["selection_id"] > previous)
        return chosen["catalog"]["selection_id"]

    async def start(self, number):
        await send(self.host, "catalog_status", room=self.code, selection_id=number, status="ready")
        await send(self.host, "catalog_start", room=self.code, selection_id=number)
        started = await receive(self.host, "catalog_state", lambda msg: msg["catalog"]["started"])
        self.assertEqual(started["state"]["selection_id"], number)
        self.assertTrue(started["state"]["playing"])
        self.assertLess(started["state"]["position"], .25)


class RoomTests(RoomHarness, unittest.IsolatedAsyncioTestCase):
    async def test_mixed_room_unready_does_not_block_late_join_and_reconnect(self):
        legacy, info = await self.enter("join_room", capable=False, room=self.code, name="old")
        self.assertNotIn("catalog", info)
        number = await self.select()
        self.assertEqual(number, 1)
        await send(self.guest, "catalog_status", room=self.code, selection_id=number, status="failed")
        state = await receive(self.host, "catalog_state", lambda msg: msg["catalog"]["failed"] == 1)
        self.assertEqual(state["catalog"]["legacy"], 1)
        await self.start(number)
        self.assertTrue((await receive(legacy, "sync_state"))["state"]["playing"])
        await send(self.host, "pause", selection_id=number, position=41)
        await receive(self.host, "sync_state")
        await send(legacy, "load", path="local-only")
        self.assertEqual((await receive(legacy, "sync_state", lambda m: m["state"]["position"] == 41))
                         ["state"]["position"], 41)
        self.assertEqual(self.room.position, 41)
        late, info = await self.enter("join_room", name="late", room=self.code)
        self.assertEqual(info["catalog"]["media"]["episode"], "第2集")
        self.assertEqual(info["state"]["position"], 41)
        self.assertEqual(info["state"]["selection_id"], 1)
        await self.guest.close()
        resumed, restored = await self.enter("resume_room", room=self.code, token=self.guest_info["token"])
        self.assertTrue(restored["resumed"])
        self.assertEqual(restored["catalog"]["selection_id"], number)
        self.assertEqual(restored["state"]["position"], 41)
        await send(resumed, "catalog_status", room=self.code, status="ready", selection_id=number)
        await receive(resumed, "catalog_state", lambda m: m["catalog"]["ready"] == 2)
        await send(resumed, "seek", selection_id=number, position=44)
        self.assertEqual((await receive(late, "sync_state"))["state"]["position"], 44)

    async def test_room_owner_validation_stale_controls_and_rate_limit(self):
        for target, options in ((self.guest, {}), (self.host, {"room": "wrong"}),
                                (self.host, {"media": dict(MEDIA, url="private")}),
                                (self.host, {"cookie": "private"})):
            fields = dict(room=self.code, selection_id=0, media=MEDIA)
            fields.update(options)
            await send(target, "catalog_select", **fields)
            error = await receive(target, "error")
            self.assertNotIn("private", repr(error))
            self.assertIsNone(self.room.selection)
        number = await self.select()
        for target in (self.host, self.guest):
            await send(target, "catalog_start", room=self.code, selection_id=number)
            await receive(target, "error")
            self.assertFalse(self.room.started)
        await send(self.host, "catalog_select", room=self.code, selection_id=number,
                   media=dict(MEDIA, episode="第3集"))
        await receive(self.host, "error")
        await self.start(number)
        self.room.last_selection -= 2
        second = await self.select(number, "第3集")
        self.assertEqual(second, 2)
        await send(self.guest, "catalog_status", room=self.code, selection_id=number, status="ready")
        await receive(self.guest, "error")
        self.assertEqual(self.room.catalog_snapshot(next(iter(self.room.members.values())))["ready"], 0)
        await self.start(second)
        for fields in ({}, {"selection_id": number}, {"selection_id": True}):
            await send(self.host, "pause", position=999, **fields)
            await receive(self.host, "error")
            self.assertTrue(self.room.playing)
        await send(self.host, "catalog_start", room=self.code, selection_id=second)
        await receive(self.host, "error")
        await send(self.host, "catalog_clear", room=self.code, selection_id=second)
        await receive(self.host, "catalog_state", lambda msg: not msg["catalog"]["media"])
        self.assertIsNone(self.room.selection)

    async def test_measured_duration_only_from_ready_owner_before_start(self):
        number = await self.select()
        fields = dict(room=self.code, selection_id=number, status="ready", duration=65)
        await send(self.guest, "catalog_status", **fields)
        await receive(self.guest, "error")
        self.assertEqual(self.room.selection["duration"], MEDIA["duration"])
        await send(self.host, "catalog_status", **dict(fields, status="loading"))
        await receive(self.host, "error")
        await send(self.host, "catalog_status", **fields)
        updated = await receive(self.guest, "catalog_state", lambda m: m["catalog"]["ready"] == 1)
        self.assertEqual(updated["catalog"]["media"]["duration"], 65)
        await self.start(number)
        await send(self.host, "catalog_status", **dict(fields, duration=90))
        await send(self.host, "load")
        await receive(self.host, "sync_state")
        self.assertEqual(self.room.selection["duration"], 65)

    async def test_no_capability_and_creator_leave(self):
        old, _ = await self.enter("join_room", capable=False, name="old", room=self.code)
        await send(old, "catalog_select", media=MEDIA, room=self.code, selection_id=0)
        await receive(old, "error")
        number = await self.select()
        await receive(self.guest, "catalog_state", lambda m: m["catalog"]["selection_id"] == number)
        await send(self.host, "leave_room")
        await receive(self.guest, "catalog_state", lambda m: not m["catalog"]["media"])
        self.assertIsNone(self.room.catalog_owner)
        await send(self.guest, "seek", position=4)
        self.assertEqual((await receive(self.guest, "sync_state"))["state"]["position"], 4)
